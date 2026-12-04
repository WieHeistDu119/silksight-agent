"""SilkSight-Agent · report.py

生成本地 HTML 前后对比报告：冲突数量变化、整板与局部红框前后图。
图片以相对路径引用（报告与 out/ 运行目录同放）。
"""
from __future__ import annotations

import html
import json
import time
from pathlib import Path

_TEMPLATE = """<!doctype html>
<html lang="zh"><head><meta charset="utf-8">
<title>SilkSight-Agent 丝精修报告</title>
<style>
 body{{font-family:"Noto Sans CJK SC","WenQuanYi Micro Hei",sans-serif;margin:24px;background:#fafafa}}
 h1,h2{{color:#c62828}} table{{border-collapse:collapse;background:#fff}}
 td,th{{border:1px solid #ddd;padding:6px 14px}} th{{background:#eceff1}}
 .imgrow{{display:flex;gap:16px;flex-wrap:wrap}} .imgrow img{{max-width:46%;border:1px solid #ccc}}
 .card{{background:#fff;border:1px solid #e0e0e0;border-radius:8px;padding:16px;margin:14px 0}}
 .good{{color:#2e7d32;font-weight:bold}} .bad{{color:#c62828;font-weight:bold}}
 .rollback{{background:#fff3e0;border-left:4px solid #ef6c00;padding:8px 12px;margin:8px 0}}
 code{{background:#eee;padding:1px 4px}}
</style></head><body>
<h1>SilkSight-Agent · 丝印精修报告</h1>
<p>工程：<code>{project}</code> ｜ 生成时间：{ts} ｜ 轮次：{rounds}</p>

<div class="card"><h2>① 冲突总览</h2>
<table><tr><th>指标</th><th>优化前</th><th>优化后</th></tr>
<tr><td>硬冲突总数</td><td>{b_total}</td><td class="{cls}">{a_total}</td></tr>{type_rows}
</table>
<p>{verdict}</p>{rollback_notes}</div>

<div class="card"><h2>② 整板前后对比</h2>
<div class="imgrow">
 <figure><img src="{b_full}"><figcaption>优化前（{b_total} 冲突）</figcaption></figure>
 <figure><img src="{a_full}"><figcaption>优化后（{a_total} 冲突）</figcaption></figure>
</div></div>

<div class="card"><h2>③ 局部红框对比（显微镜）</h2>{crop_sections}</div>

<div class="card"><h2>④ 明细</h2>
<h3>优化前冲突</h3><pre>{b_detail}</pre>
<h3>优化后冲突</h3><pre>{a_detail}</pre>
<h3>执行的调整（本轮）</h3><pre>{applied}</pre></div>
</body></html>"""


def generate_report(run_dir: str | Path,
                    project: str,
                    before_stats: dict, after_stats: dict,
                    before_conflicts: list[dict], after_conflicts: list[dict],
                    b_full: str, a_full: str,
                    crop_sections: str = "",
                    rounds: int = 1,
                    rollback_notes: list[str] | None = None) -> Path:
    """crop_sections: 预先拼好的 HTML 片段（每簇一行前后对比图）。"""
    # 硬校验：报告引用的每个 <img> 相对路径都必须真实存在（防断链）
    run_dir = Path(run_dir)
    for ref in (b_full, a_full):
        if not (run_dir / ref).is_file():
            raise FileNotFoundError(f"report.html 引用的图片不存在: {run_dir / ref}")
    import re
    for m in re.finditer(r'src="([^"]+)"', crop_sections or ""):
        ref = m.group(1)
        if not ref.startswith(("http:", "https:", "data:")) \
                and not (run_dir / ref).is_file():
            raise FileNotFoundError(f"report.html crop 片段引用的图片不存在: {run_dir / ref}")
    types = sorted(set(before_stats.get("conflicts_by_type", {}) |
                       after_stats.get("conflicts_by_type", {})))
    rows = ""
    for t in types:
        b = before_stats.get("conflicts_by_type", {}).get(t, 0)
        a = after_stats.get("conflicts_by_type", {}).get(t, 0)
        cls = "good" if a < b else ("bad" if a > b else "")
        rows += f"<tr><td>{t}</td><td>{b}</td><td class='{cls}'>{a}</td></tr>\n"

    b_total, a_total = before_stats["conflicts_total"], after_stats["conflicts_total"]
    if a_total < b_total:
        verdict = f"<span class='good'>✔ 冲突 {b_total} → {a_total}，改善 {b_total - a_total} 处</span>"
    elif a_total == b_total:
        verdict = "<span>冲突数持平</span>"
    else:
        verdict = f"<span class='bad'>✘ 冲突 {b_total} → {a_total}，已回滚</span>"

    rb = "".join(f"<div class='rollback'>↩ {html.escape(n)}</div>" for n in (rollback_notes or []))

    out = Path(run_dir) / "report.html"
    out.write_text(_TEMPLATE.format(
        project=html.escape(str(project)), ts=time.strftime("%Y-%m-%d %H:%M:%S"),
        rounds=rounds, b_total=b_total, a_total=a_total, cls="good" if a_total < b_total else "bad",
        type_rows=rows, verdict=verdict, rollback_notes=rb,
        b_full=b_full, a_full=a_full,
        crop_sections=crop_sections or "<p>无</p>",
        b_detail=html.escape(json.dumps(before_conflicts, ensure_ascii=False, indent=1)),
        a_detail=html.escape(json.dumps(after_conflicts, ensure_ascii=False, indent=1)),
        applied="见 out/<run>/changes.json",
    ), encoding="utf-8")
    return out
