"""SilkSight-Agent · report.py

生成本地 HTML 前后对比报告（精简可定制）：
- sections 可自由增删：summary / diff / crops / unresolved / details；
- crops 段：局部"显微镜"前（红框=冲突）后（绿框=已解决）并排对比 + 每簇一句话摘要；
- 原始 JSON 明细折叠进 <details>，主视图干净；
- 所有 <img> 引用做存在性硬校验，杜绝断链报告。
图片以相对路径引用（报告与 crops/ 同放运行目录）。
"""
from __future__ import annotations

import html
import json
import re
import time
from dataclasses import dataclass, field
from pathlib import Path

SECTIONS_ALL = ("summary", "diff", "crops", "unresolved", "details")

_TEMPLATE = """<!doctype html>
<html lang="zh"><head><meta charset="utf-8">
<title>SilkSight-Agent 丝印精修报告</title>
<style>
 body{{font-family:"Noto Sans CJK SC","WenQuanYi Micro Hei",sans-serif;margin:24px;background:#fafafa}}
 h1,h2{{color:#c62828}} table{{border-collapse:collapse;background:#fff}}
 td,th{{border:1px solid #ddd;padding:6px 14px}} th{{background:#eceff1}}
 .imgrow{{display:flex;gap:16px;flex-wrap:wrap;align-items:flex-start}}
 .imgrow figure{{margin:0;text-align:center}}
 .imgrow img{{max-width:46%;border:1px solid #ccc}}
 .card{{background:#fff;border:1px solid #e0e0e0;border-radius:8px;padding:16px;margin:14px 0}}
 .good{{color:#2e7d32;font-weight:bold}} .bad{{color:#c62828;font-weight:bold}}
 .rollback{{background:#fff3e0;border-left:4px solid #ef6c00;padding:8px 12px;margin:8px 0}}
 .summary{{color:#455a64;font-style:italic;margin:6px 0 12px}}
 details{{margin:8px 0}} details pre{{background:#f5f5f5;padding:10px;overflow:auto}}
 code{{background:#eee;padding:1px 4px}}
</style></head><body>
<h1>SilkSight-Agent · 丝印精修报告</h1>
<p>工程：<code>{project}</code> ｜ 生成时间：{ts} ｜ 执行轮数：{rounds}</p>
{body}
</body></html>"""


@dataclass
class CropRow:
    """一簇局部对比：before 红框图 / after 绿框图 + 一句话摘要。"""
    no: int
    before_img: str                    # 相对 run_dir 的路径
    after_img: str = ""
    summary: str = ""
    still_conflict: list[str] = field(default_factory=list)  # 仍冲突的丝印 label


def _sec_summary(project, stats0, stats1, verdict, rollback_notes) -> str:
    types = sorted(set(stats0.get("conflicts_by_type", {}) |
                       stats1.get("conflicts_by_type", {})))
    rows = ""
    for t in types:
        b = stats0.get("conflicts_by_type", {}).get(t, 0)
        a = stats1.get("conflicts_by_type", {}).get(t, 0)
        cls = "good" if a < b else ("bad" if a > b else "")
        rows += f"<tr><td>{html.escape(t)}</td><td>{b}</td><td class='{cls}'>{a}</td></tr>\n"
    rb = "".join(f"<div class='rollback'>↩ {html.escape(n)}</div>"
                 for n in (rollback_notes or []))
    return (f"<div class='card'><h2>① 冲突总览</h2>"
            f"<table><tr><th>指标</th><th>优化前</th><th>优化后</th></tr>"
            f"<tr><td>硬冲突总数</td><td>{stats0['conflicts_total']}</td>"
            f"<td class='{verdict[1]}'>{stats1['conflicts_total']}</td></tr>{rows}</table>"
            f"<p>{verdict[0]}</p>{rb}</div>")


def _sec_diff(b_total: int, a_total: int, b_full: str, a_full: str) -> str:
    return ("<div class='card'><h2>② 整板前后对比</h2><div class='imgrow'>"
            f'<figure><img src="{html.escape(b_full)}">'
            f"<figcaption>优化前（{b_total} 冲突）</figcaption></figure>"
            f'<figure><img src="{html.escape(a_full)}">'
            f"<figcaption>优化后（{a_total} 冲突）</figcaption></figure>"
            "</div></div>")


def _sec_crops(crop_rows: list[CropRow]) -> str:
    if not crop_rows:
        return "<div class='card'><h2>③ 局部显微镜前后对比</h2><p>无</p></div>"
    parts = ["<div class='card'><h2>③ 局部显微镜前后对比</h2>",
             "<p>红框=优化前的冲突丝印；绿框=优化后已解决（位置合规）；黄框=仍存在的冲突。</p>"]
    for r in crop_rows:
        parts.append(f"<p class='summary'>簇 {r.no}：{html.escape(r.summary)}</p>")
        parts.append("<div class='imgrow'>")
        parts.append(f'<figure><img src="{html.escape(r.before_img)}">'
                     "<figcaption>优化前（红框）</figcaption></figure>")
        if r.after_img:
            parts.append(f'<figure><img src="{html.escape(r.after_img)}">'
                         "<figcaption>优化后（绿框=已解决）</figcaption></figure>")
        parts.append("</div>")
        if r.still_conflict:
            parts.append("<p class='bad'>仍冲突："
                         + html.escape("、".join(r.still_conflict)) + "</p>")
    parts.append("</div>")
    return "".join(parts)


def _sec_unresolved(after_conflicts: list[dict]) -> str:
    if not after_conflicts:
        return ("<div class='card'><h2>④ 未解决冲突</h2>"
                "<p class='good'>无 —— 硬冲突全部清零 ✔</p></div>")
    rows = "".join(
        f"<tr><td>{html.escape(c.get('type', ''))}</td>"
        f"<td>{html.escape(c.get('silk_label', ''))}</td>"
        f"<td>{html.escape(c.get('detail', ''))}</td></tr>"
        for c in after_conflicts)
    return (f"<div class='card'><h2>④ 未解决冲突（{len(after_conflicts)}）</h2>"
            f"<table><tr><th>类型</th><th>丝印</th><th>说明</th></tr>{rows}</table></div>")


def _sec_details(before_conflicts, after_conflicts, applied_changes) -> str:
    return ("<div class='card'><h2>⑤ 明细（原始 JSON，点击展开）</h2>"
            "<details><summary>优化前冲突 JSON</summary><pre>"
            + html.escape(json.dumps(before_conflicts, ensure_ascii=False, indent=1))
            + "</pre></details>"
            "<details><summary>优化后冲突 JSON</summary><pre>"
            + html.escape(json.dumps(after_conflicts, ensure_ascii=False, indent=1))
            + "</pre></details>"
            "<details><summary>执行的调整（changes.json）</summary><pre>"
            + html.escape(json.dumps(applied_changes, ensure_ascii=False, indent=1))
            + "</pre></details></div>")


def generate_report(run_dir: str | Path,
                    project: str,
                    before_stats: dict, after_stats: dict,
                    before_conflicts: list[dict], after_conflicts: list[dict],
                    b_full: str, a_full: str,
                    crop_rows: list[CropRow] | None = None,
                    rounds: int = 1,
                    rollback_notes: list[str] | None = None,
                    applied_changes: list | None = None,
                    sections: list[str] | tuple = SECTIONS_ALL) -> Path:
    """生成 report.html；sections 决定包含哪些段，顺序固定为 SECTIONS_ALL。"""
    run_dir = Path(run_dir)
    sections = [s for s in SECTIONS_ALL if s in sections]

    # 硬校验：报告引用的每个 <img> 相对路径都必须真实存在（防断链）
    refs = []
    if "diff" in sections:
        refs += [b_full, a_full]
    if "crops" in sections:
        refs += [r.before_img for r in (crop_rows or []) if r.before_img]
        refs += [r.after_img for r in (crop_rows or []) if r.after_img]
    for ref in refs:
        if not ref.startswith(("http:", "https:", "data:")) \
                and not (run_dir / ref).is_file():
            raise FileNotFoundError(f"report.html 引用的图片不存在: {run_dir / ref}")

    b_total, a_total = before_stats["conflicts_total"], after_stats["conflicts_total"]
    if a_total < b_total:
        verdict = (f"<span class='good'>✔ 冲突 {b_total} → {a_total}，"
                   f"改善 {b_total - a_total} 处</span>", "good")
    elif a_total == b_total:
        verdict = ("<span>冲突数持平</span>", "")
    else:
        verdict = (f"<span class='bad'>✘ 冲突 {b_total} → {a_total}，已回滚</span>", "bad")

    builders = {
        "summary": lambda: _sec_summary(project, before_stats, after_stats,
                                        verdict, rollback_notes),
        "diff": lambda: _sec_diff(b_total, a_total, b_full, a_full),
        "crops": lambda: _sec_crops(crop_rows or []),
        "unresolved": lambda: _sec_unresolved(after_conflicts),
        "details": lambda: _sec_details(before_conflicts, after_conflicts,
                                        applied_changes or []),
    }
    body = "".join(builders[s]() for s in sections)

    out = run_dir / "report.html"
    out.write_text(_TEMPLATE.format(
        project=html.escape(str(project)), ts=time.strftime("%Y-%m-%d %H:%M:%S"),
        rounds=rounds, body=body,
    ), encoding="utf-8")
    return out


def extract_img_refs(report_path: str | Path) -> list[str]:
    """从已生成的 report.html 提取全部 <img src>（供外部验证无断链）。"""
    text = Path(report_path).read_text(encoding="utf-8")
    return re.findall(r"""<img src=['"]([^'"]+)['"]""", text)
