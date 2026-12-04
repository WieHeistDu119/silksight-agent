"""SilkSight-Agent · lceda_bridge.py

封装 lceda-pro CLI 的命令调用、会话管理与 JSON 解析。

要点（依据 docs/api_probe.md 实测结论）：
- lceda-pro 在 Linux 下 stderr 有 Gtk/Wayland 警告，属正常现象；
  所有调用必须分离 stdout/stderr，只解析 stdout 的 JSON，并检查顶层 ok 字段。
- invoke 的代码通过 --code-file 传入，避免 shell 转义与命令行长度限制。
- 打开 PCB 后必须 openDocument + waitForDocumentReady，否则 getAll() 返回 null。
"""
from __future__ import annotations

import json
import os
import subprocess
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional


class LcedaError(RuntimeError):
    """lceda-pro CLI 调用失败。"""


class DiskGuardTrip(LcedaError):
    """磁盘看门狗已触发（可用空间低于阈值），任务被截停。"""


def check_disk_guard(watchdog_dir: str | os.PathLike = ".watchdog") -> None:
    """检查看门狗 STOP 标记；所有长任务在关键步骤前调用。"""
    flag = Path(watchdog_dir) / "STOP"
    if flag.exists():
        raise DiskGuardTrip(f"磁盘看门狗已截停任务：{flag.read_text(encoding='utf-8')}")


@dataclass
class SessionContext:
    """一次打开的工程会话（编辑器窗口）。"""

    session_id: str
    project_path: str
    pcb_uuid: Optional[str] = None
    tab_id: Optional[str] = None

    def describe(self) -> str:
        return f"session={self.session_id} pcb={self.pcb_uuid} tab={self.tab_id}"


@dataclass
class LcedaBridge:
    """lceda-pro CLI 桥接客户端。"""

    cli: str = "lceda-pro"
    invoke_timeout_ms: int = 120_000
    open_timeout_s: int = 60
    debug: bool = False
    _evidence_dir: Optional[Path] = None

    # ------------------------------------------------------------------ #
    # 底层命令执行
    # ------------------------------------------------------------------ #
    def _run(self, args: list[str]) -> dict[str, Any]:
        """执行 CLI 子命令，分离 stdout/stderr，只解析 stdout JSON。"""
        check_disk_guard()
        cmd = [self.cli, *args]
        if self.debug:
            print(f"[bridge] $ {' '.join(cmd[:6])} ...")
        proc = subprocess.run(
            cmd,
            stdout=subprocess.PIPE,          # 只信 stdout
            stderr=subprocess.PIPE,          # Gtk-ERROR 等噪音在此丢弃
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=max(self.invoke_timeout_ms / 1000 + 30, 90),
        )
        stdout = (proc.stdout or "").strip()
        if not stdout:
            raise LcedaError(
                f"CLI 无 stdout 输出（exit={proc.returncode}）。"
                f"stderr 摘要: {(proc.stderr or '')[:300]}"
            )
        try:
            envelope = json.loads(stdout)
        except json.JSONDecodeError as e:
            raise LcedaError(f"stdout 不是合法 JSON: {stdout[:300]}") from e
        if self._evidence_dir:
            self._save_evidence(args, envelope)
        if not envelope.get("ok"):
            err = envelope.get("error") or {}
            raise LcedaError(
                f"CLI 返回 ok=false: [{err.get('code')}] {err.get('message')}"
            )
        return envelope

    def _save_evidence(self, args: list[str], envelope: dict[str, Any]) -> None:
        assert self._evidence_dir
        self._evidence_dir.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime("%H%M%S")
        tag = args[0].replace("/", "_") if args else "cmd"
        p = self._evidence_dir / f"{stamp}_{tag}.json"
        p.write_text(json.dumps(envelope, ensure_ascii=False, indent=1), encoding="utf-8")

    # ------------------------------------------------------------------ #
    # 基础命令
    # ------------------------------------------------------------------ #
    def doctor(self) -> dict[str, Any]:
        return self._run(["doctor"])["value"]

    def open_project(self, path: str | Path, headless: bool = True) -> str:
        """打开工程，返回 session_id。"""
        p = Path(path).resolve()
        if not p.exists():
            raise LcedaError(f"工程不存在: {p}")
        env = self._run(["open", "--path", str(p), "--headless", str(headless).lower()])["value"]
        return env["sessionId"]

    def close_session(self, session_id: str, destroy: bool = True) -> None:
        args = ["session", "close", "--session", session_id]
        if destroy:
            args.append("--destroy")
        self._run(args)

    def session_list(self) -> list[dict[str, Any]]:
        return self._run(["session", "list"])["value"]

    # ------------------------------------------------------------------ #
    # invoke：在编辑器里执行 JS
    # ------------------------------------------------------------------ #
    def invoke_code(self, session_id: str, code: str, args: dict | None = None,
                    timeout_ms: int | None = None) -> Any:
        """执行 JS 片段（async function body），返回 value 字段。"""
        with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False, encoding="utf-8") as f:
            f.write(code)
            code_path = f.name
        try:
            return self.invoke_file(session_id, code_path, args=args, timeout_ms=timeout_ms)
        finally:
            os.unlink(code_path)

    def invoke_file(self, session_id: str, code_path: str | Path,
                    args: dict | None = None, timeout_ms: int | None = None) -> Any:
        """执行 JS 文件，返回 value 字段。"""
        check_disk_guard()
        cmd = ["invoke", "--session", session_id,
               "--code-file", str(Path(code_path).resolve()),
               "--timeout", str(timeout_ms or self.invoke_timeout_ms)]
        if args:
            cmd += ["--args", json.dumps(args, ensure_ascii=False)]
        return self._run(cmd)["value"]

    # ------------------------------------------------------------------ #
    # 高层：打开 PCB 文档（会话 + tab）
    # ------------------------------------------------------------------ #
    def open_pcb(self, project_path: str | Path, headless: bool = True,
                 js_dir: str | os.PathLike = "src/js") -> SessionContext:
        """打开工程 → 找到 PCB → 打开文档标签页 → 等就绪。"""
        sid = self.open_project(project_path, headless=headless)
        ctx = SessionContext(session_id=sid, project_path=str(Path(project_path).resolve()))
        try:
            js_dir = Path(js_dir)
            value = self.invoke_file(sid, js_dir / "get_pcbs.js")
            pcbs = value.get("pcbs") or []
            if not pcbs:
                raise LcedaError("工程内没有 PCB 文档")
            ctx.pcb_uuid = pcbs[0]["uuid"]
            value = self.invoke_file(sid, js_dir / "open_pcb_doc.js", args={"uuid": ctx.pcb_uuid})
            ctx.tab_id = value.get("tabId")
            if not ctx.tab_id:
                raise LcedaError("openDocument 未返回 tabId")
        except Exception:
            self.close_session(sid, destroy=True)
            raise
        return ctx

    def close_pcb(self, ctx: SessionContext) -> None:
        try:
            self.close_session(ctx.session_id, destroy=True)
        except LcedaError as e:
            print(f"[bridge] 关闭会话警告: {e}")

    # ------------------------------------------------------------------ #
    # 上下文管理器
    # ------------------------------------------------------------------ #
    def session(self, project_path: str | Path, headless: bool = True):
        """用法： with bridge.session(path) as ctx: ..."""
        return _Session(self, project_path, headless)


class _Session:
    def __init__(self, bridge: LcedaBridge, project_path: str | Path, headless: bool):
        self._bridge, self._path, self._headless = bridge, project_path, headless
        self.ctx: Optional[SessionContext] = None

    def __enter__(self) -> SessionContext:
        self.ctx = self._bridge.open_pcb(self._path, headless=self._headless)
        return self.ctx

    def __exit__(self, *exc) -> None:
        if self.ctx:
            self._bridge.close_pcb(self.ctx)
