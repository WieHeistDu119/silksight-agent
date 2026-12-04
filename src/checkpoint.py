"""SilkSight-Agent · checkpoint.py

事务快照与回滚：每轮修改前把全部丝印（独立文本 + 位号属性）的坐标/角度
存为 JSON 快照；若修改后几何门禁冲突数不降反升，自动回滚到上一快照。

快照文件布局（JSON）：
{
  "project": "...", "session": "...", "saved_at": "ISO 时间",
  "round": 1,
  "silks": [ {"id","kind","x","y","rotation"}, ... ],
  "stats": {...}          # 快照时刻的门禁统计（可选）
}
"""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Optional

from .geometry_gate import PcbInventory, Conflict, conflicts_score
from .lceda_bridge import LcedaBridge


class Checkpoint:
    """一轮优化的事务边界。"""

    def __init__(self, bridge: LcedaBridge, ctx, run_dir: str | Path):
        self.bridge = bridge
        self.ctx = ctx
        self.run_dir = Path(run_dir)
        self.snapshots_dir = self.run_dir / "checkpoints"
        self.snapshots_dir.mkdir(parents=True, exist_ok=True)
        self.current: Optional[Path] = None

    # ------------------------------------------------------------------ #
    def capture(self, inv: PcbInventory, round_no: int = 0,
                stats: dict | None = None) -> Path:
        """保存当前全部丝印状态为 JSON 快照。"""
        silks = [{
            "id": s.id, "kind": s.kind,
            "x": s.x, "y": s.y, "rotation": s.rotation,
        } for s in inv.all_silks]
        payload = {
            "project": self.ctx.project_path,
            "session": self.ctx.session_id,
            "saved_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "round": round_no,
            "silks": silks,
            "stats": stats or {},
        }
        p = self.snapshots_dir / f"snapshot_r{round_no}_{time.strftime('%H%M%S')}.json"
        p.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
        self.current = p
        return p

    # ------------------------------------------------------------------ #
    def rollback(self, snapshot: Path | None = None) -> dict:
        """把全部丝印恢复到快照状态（逐条 modify 回写 + save）。"""
        snap_path = Path(snapshot) if snapshot else self.current
        if not snap_path or not Path(snap_path).exists():
            raise FileNotFoundError(f"快照不存在: {snap_path}")
        payload = json.loads(Path(snap_path).read_text(encoding="utf-8"))
        changes = payload["silks"]
        # 分批（每批 20 条，避免 invoke 超时）
        results = {"restored": 0, "errors": []}
        for i in range(0, len(changes), 20):
            batch = changes[i:i + 20]
            out = self.bridge.invoke_file(
                self.ctx.session_id, "src/js/apply_silk_changes.js",
                args={"changes": batch, "useCommandGroup": True, "save": False},
            )
            results["restored"] += len(out.get("applied", []))
            results["errors"] += out.get("errors", [])
        # 最后统一保存
        self.bridge.invoke_code(self.ctx.session_id, "await eda.pcb_Document.save(); return true;")
        return results

    # ------------------------------------------------------------------ #
    @staticmethod
    def should_rollback(before_stats: dict, after_stats: dict,
                        before_conflicts: list[Conflict],
                        after_conflicts: list[Conflict]) -> tuple[bool, str]:
        """判定：修改后冲突是否恶化。冲突数不降或总分上升即回滚。"""
        b_n, a_n = before_stats["conflicts_total"], after_stats["conflicts_total"]
        b_s = conflicts_score(before_conflicts)
        a_s = conflicts_score(after_conflicts)
        if a_n > b_n:
            return True, f"冲突数上升 {b_n}→{a_n}"
        if a_n == b_n and a_s > b_s + 1e-6:
            return True, f"冲突数持平但总分上升 {b_s}→{a_s}"
        return False, f"改善 {b_n}→{a_n} (score {b_s}→{a_s})"
