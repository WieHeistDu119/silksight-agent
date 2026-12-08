"""SilkSight-Agent · main.py

命令行入口：
  .venv/bin/python main.py --project tests/fixtures/示例工程_快速入门.eprj2

退出码契约（供上游 Agent / CI 串联）：
  0 = 成功且硬冲突清零（含 prepare-only 成功）
  1 = 运行失败（CLI/工程/参数错误）
  2 = 成功执行但仍有遗留冲突
  3 = 磁盘看门狗截停
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from src.workflow import run  # noqa: E402
from src.lceda_bridge import DiskGuardTrip  # noqa: E402

# Windows 控制台/重定向输出默认 gbk，中文日志会 UnicodeEncodeError；统一 UTF-8
for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        try:
            _stream.reconfigure(encoding="utf-8")
        except Exception:  # noqa: BLE001
            pass


def main() -> int:
    ap = argparse.ArgumentParser(description="SilkSight-Agent：PCB 丝印智能精修（几何门禁+视觉审查+事务回滚）")
    ap.add_argument("--project", default="tests/fixtures/示例工程_快速入门.eprj2",
                    help=".eprj2 工程副本路径（不要用原件）")
    ap.add_argument("--run-dir", default=None, help="本轮运行产物目录（默认 out/run_<时间戳>）")
    ap.add_argument("--max-rounds", type=int, default=3, help="优化轮数上限")
    ap.add_argument("--vlm-config", default=None, help="覆盖 config.yaml 路径")
    ap.add_argument("--vlm-model", default=None, help="指定模型名（config.yaml 的 models 键）")
    ap.add_argument("--no-vlm", action="store_true", help="跳过视觉审查，仅用启发式调整")
    ap.add_argument("--cli", default="lceda-pro", help="CLI 可执行名/路径")
    ap.add_argument("--debug", action="store_true", help="打印每次 CLI 调用")
    ap.add_argument("--keep-open", action="store_true", help="调试：结束时保留编辑器会话")
    ap.add_argument("--prepare-only", action="store_true",
                    help="只做基线读取+局部红框图，产出 vlm_review_input.json 供视觉审查")
    ap.add_argument("--review-dir", default=None,
                    help="视觉审查目录：每轮读取其中的 vlm_review_r<N>.json 作为审查建议")
    ap.add_argument("--sections", default="summary,diff,crops,annotations,unresolved,details",
                    help="报告包含的段（逗号分隔，可自由增删）："
                         "summary,diff,crops,annotations,unresolved,details")
    ap.add_argument("--no-report", action="store_true",
                    help="只改板子不出网页报告（仍写 result.json / changes.json / workflow.log）")
    ap.add_argument("--polish-pass", action="store_true",
                    help="硬冲突清零后追加 1 轮朝向规范化 + VLM 可读性精修"
                         "（引入新硬冲突会被事务回滚自动拦截）")
    ap.add_argument("--annotate-headers", action="store_true",
                    help="识别排针/接口器件，按真实网络名自动补全功能标识丝印"
                         "（$1N 内部网络名跳过；新丝印经门禁自检，冲突即推离或放弃）")
    ap.add_argument("--json-out", default=None,
                    help="结构化结果 JSON 输出路径（供上游 Agent/CI 解析）")
    ap.add_argument("--visible", action="store_true",
                    help="显示编辑器窗口（默认 headless）；配 --keep-open 可在"
                         "嘉立创EDA GUI 中实时录屏观察丝印移动过程")
    args = ap.parse_args()

    sections = tuple(s.strip() for s in args.sections.split(",") if s.strip())
    unknown = set(sections) - {"summary", "diff", "crops", "annotations",
                             "unresolved", "details"}
    if unknown:
        print(f"✘ 未知报告段: {', '.join(sorted(unknown))}"
              f"（可选: summary,diff,crops,annotations,unresolved,details）")
        return 1

    run_dir = args.run_dir or f"out/run_{__import__('time').strftime('%Y%m%d_%H%M%S')}"
    try:
        result = run(project=args.project, run_dir=run_dir,
                     max_rounds=args.max_rounds,
                     vlm_config=args.vlm_config, vlm_model=args.vlm_model,
                     no_vlm=args.no_vlm, cli=args.cli,
                     debug=args.debug, keep_open=args.keep_open,
                     prepare_only=args.prepare_only, review_dir=args.review_dir,
                     no_report=args.no_report, sections=sections,
                     polish_pass=args.polish_pass,
                     annotate_headers=args.annotate_headers,
                     headless=not args.visible)
    except DiskGuardTrip as e:
        print(f"\n⛔ 磁盘看门狗截停：{e}")
        return 3
    except Exception as e:  # noqa: BLE001
        print(f"\n✘ 运行失败: {e}")
        return 1

    b, a = result["before"]["stats"], result["after"]["stats"]
    print("\n========== 结果 ==========")
    print(f"冲突: {b['conflicts_total']} → {a['conflicts_total']}"
          f"  改善={result['improved']}  执行修改={result['applied_total']} 条")
    if result.get("header_annotations"):
        print(f"功能丝印补全: {result['header_annotations']}")
    if args.json_out:
        import json
        Path(args.json_out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.json_out).write_text(
            json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"结构化结果: {args.json_out}")
    if result.get("prepare_only"):
        print(f"审查输入: {result['review_input']}")
        return 0
    if result.get("report"):
        print(f"报告: {result['report']}")
    # 退出码契约：0=清零通过；2=仍有遗留冲突
    return 0 if a["conflicts_total"] == 0 else 2


if __name__ == "__main__":
    raise SystemExit(main())
