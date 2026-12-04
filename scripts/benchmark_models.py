"""benchmark_models.py — 多模态模型横向对比（case3）

读取 config.yaml 中配置的 ≥2 个多模态模型，对同一测试板分别运行完整闭环，
输出 Markdown + HTML 对比表。

用法：
  # 全部配置的模型（有 key 的才真跑 VLM，无 key 的列入待填清单）
  .venv/bin/python scripts/benchmark_models.py

  # 指定模型与工程
  .venv/bin/python scripts/benchmark_models.py --models qwen-vl,glm-4v \
      --project tests/fixtures/case1_messy.eprj2

  # 干跑：只验证脚本逻辑与流水线（--no-vlm 启发式跑通），列出需填的环境变量
  .venv/bin/python scripts/benchmark_models.py --dry

环境变量（在 config.yaml 各模型的 api_key_env 中声明）：
  DASHSCOPE_API_KEY   qwen-vl    https://dashscope.aliyuncs.com/compatible-mode/v1
  ZHIPU_API_KEY       glm-4v     https://open.bigmodel.cn/api/paas/v4
  OPENAI_API_KEY      openai-gpt4o  https://api.openai.com/v1
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import yaml  # noqa: E402


def load_models(config_path: Path) -> tuple[str, dict[str, dict]]:
    cfg = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    return cfg.get("default", ""), cfg.get("models", {})


def key_status(models: dict[str, dict]) -> list[tuple[str, str, bool]]:
    """[(模型名, 需要的环境变量, 是否已设置)]"""
    out = []
    for name, m in models.items():
        env = m.get("api_key_env", "")
        out.append((name, env, bool(env and os.environ.get(env))))
    return out


def run_model(name: str, project: str, run_dir: Path,
              config: Path, max_rounds: int) -> dict:
    """对一个模型跑完整闭环（子进程隔离），返回对比行。"""
    t0 = time.time()
    proc = subprocess.run(
        [sys.executable, str(ROOT / "main.py"),
         "--project", project, "--run-dir", str(run_dir),
         "--vlm-config", str(config), "--vlm-model", name,
         "--max-rounds", str(max_rounds),
         "--json-out", str(run_dir / "upstream_result.json")],
        cwd=ROOT, capture_output=True, text=True, timeout=1800)
    duration = round(time.time() - t0, 1)
    row = {"model": name, "run_dir": str(run_dir), "exit": proc.returncode,
           "duration_s": duration}
    try:
        r = json.loads((run_dir / "upstream_result.json").read_text(encoding="utf-8"))
        b, a = r["before"]["stats"], r["after"]["stats"]
        row.update({
            "before": b["conflicts_total"], "after": a["conflicts_total"],
            "applied": r["applied_total"], "rounds": r.get("rounds"),
            "rollbacks": len(r.get("rollback_notes", [])),
            "improved": r.get("improved"),
            "vlm_suggestions": sum(
                1 for f in sorted(run_dir.glob("vlm_review_r*.json"))
                for it in json.loads(f.read_text(encoding="utf-8")).get("items", [])
                if it.get("verdict") == "conflict"),
        })
    except Exception as e:  # noqa: BLE001
        row["error"] = f"结果解析失败: {e}; stdout 尾部: {proc.stdout[-300:]}"
    return row


def render(rows: list[dict], env_status: list[tuple[str, str, bool]],
           out_md: Path, out_html: Path, dry: bool) -> None:
    """渲染 Markdown + HTML 对比表。"""
    lines = ["# SilkSight-Agent · 多模态模型横向对比",
             "", f"生成时间：{time.strftime('%Y-%m-%d %H:%M:%S')}"
                 f"{'（干跑：--no-vlm 流水线验证，无真实 VLM 调用）' if dry else ''}",
             ""]
    if rows:
        lines += ["| 模型 | 冲突 before→after | 执行修改 | 轮数 | VLM建议数 | 回滚 | 耗时s | 退出码 |",
                  "|---|---|---|---|---|---|---|---|"]
        for r in rows:
            lines.append(
                f"| {r['model']} | {r.get('before', '?')}→{r.get('after', '?')} "
                f"| {r.get('applied', '?')} | {r.get('rounds', '?')} "
                f"| {r.get('vlm_suggestions', '-')} | {r.get('rollbacks', '?')} "
                f"| {r['duration_s']} | {r['exit']} |")
        lines.append("")
        for r in rows:
            if r.get("run_dir"):
                lines.append(f"- `{r['model']}` 报告: `{r['run_dir']}/report.html`")
    else:
        lines.append("（本次没有模型真实运行）")
    lines += ["", "## 环境变量状态", "", "| 模型 | 环境变量 | 状态 |", "|---|---|---|"]
    for name, env, ok in env_status:
        lines.append(f"| {name} | {env or '（未配置）'} | "
                     f"{'✅ 已设置' if ok else '❌ 未设置 —— `export ' + (env or 'ENV') + '=…` 后重跑'} |")
    out_md.write_text("\n".join(lines) + "\n", encoding="utf-8")

    html = ["<!doctype html><meta charset='utf-8'><title>模型横评</title>",
            "<body style='font-family:sans-serif;margin:24px'>",
            "<h1>SilkSight-Agent · 多模态模型横向对比</h1>",
            "<table border='1' cellpadding='6' style='border-collapse:collapse'>",
            "<tr><th>模型</th><th>冲突 before→after</th><th>执行修改</th>"
            "<th>轮数</th><th>VLM建议数</th><th>回滚</th><th>耗时s</th><th>退出码</th></tr>"]
    for r in rows:
        html.append(f"<tr><td>{r['model']}</td>"
                    f"<td>{r.get('before','?')}→{r.get('after','?')}</td>"
                    f"<td>{r.get('applied','?')}</td><td>{r.get('rounds','?')}</td>"
                    f"<td>{r.get('vlm_suggestions','-')}</td>"
                    f"<td>{r.get('rollbacks','?')}</td>"
                    f"<td>{r['duration_s']}</td><td>{r['exit']}</td></tr>")
    html.append("</table><h2>环境变量状态</h2><ul>")
    for name, env, ok in env_status:
        html.append(f"<li>{name}: <code>{env or '未配置'}</code> — "
                    f"{'✅ 已设置' if ok else '❌ 未设置'}</li>")
    html.append("</ul></body>")
    out_html.write_text("\n".join(html), encoding="utf-8")


def main() -> int:
    ap = argparse.ArgumentParser(description="SilkSight 多模型横评（case3）")
    ap.add_argument("--project", default="tests/fixtures/case1_messy.eprj2")
    ap.add_argument("--config", default=str(ROOT / "config.yaml"))
    ap.add_argument("--models", default=None, help="逗号分隔模型名（默认全部）")
    ap.add_argument("--run-root", default=None)
    ap.add_argument("--max-rounds", type=int, default=2)
    ap.add_argument("--dry", action="store_true",
                    help="干跑：不调真实 VLM，用 --no-vlm 验证流水线并列出待填 key")
    args = ap.parse_args()

    config = Path(args.config)
    default_name, models = load_models(config)
    names = ([m.strip() for m in args.models.split(",")] if args.models
             else list(models))
    env_status = key_status(models)
    runnable = [n for n in names
                if models.get(n, {}).get("api_key_env")
                and os.environ.get(models[n]["api_key_env"])]

    ts = time.strftime("%Y%m%d_%H%M%S")
    run_root = Path(args.run_root or f"out/benchmark_{ts}")
    run_root.mkdir(parents=True, exist_ok=True)

    rows: list[dict] = []
    dry = args.dry or not runnable
    if dry:
        # 干跑：启发式流水线验证一次（证明对比表的数据通路可用）
        print("[dry] 无可用 VLM key —— 以 --no-vlm 启发式跑一次验证流水线，"
              "并列出需填的环境变量")
        row = run_model("__heuristic_dry__", args.project,
                        run_root / "_heuristic", config, args.max_rounds)
        row["model"] = "（干跑·启发式基准）"
        rows.append(row)
    for name in names:
        if name in runnable and not args.dry:
            print(f"[run] {name} → {run_root / name}")
            rows.append(run_model(name, args.project, run_root / name,
                                  config, args.max_rounds))
        elif not args.dry:
            env = models.get(name, {}).get("api_key_env", "")
            print(f"[skip] {name}: 环境变量 {env} 未设置")

    render(rows, [(n, e, ok) for n, e, ok in env_status if n in names],
           run_root / "benchmark.md", run_root / "benchmark.html", dry)
    print(f"\n对比表: {run_root/'benchmark.md'} / {run_root/'benchmark.html'}")
    if dry:
        print("待填环境变量：")
        for name, env, ok in env_status:
            if name in names and not ok:
                print(f"  export {env}=…   # {name} @ {models[name]['base_url']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
