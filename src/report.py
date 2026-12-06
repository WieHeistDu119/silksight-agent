"""SilkSight-Agent · report.py

生成本地 HTML 验收报告（精致、克制、信息饱满；100% 离线单文件，零外部 CDN）：
- sections 可自由增删：summary / diff / crops / annotations / unresolved / details；
- summary：4 张 KPI 卡 + 每轮迭代轨迹条 + 冲突类型表 + 回滚提示；
- diff：整板 Before/After 拖动对比帘 + 并排切换 + 点击灯箱放大；
- crops：局部显微镜「红框 → 绿框 + 诊断/动作」三联卡；
- annotations：接口功能丝印徽章 + 朝向规范化清单（无产出则不占位）；
- details：原始 JSON 折叠；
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

SECTIONS_ALL = ("summary", "diff", "crops", "annotations", "unresolved", "details")

# --------------------------------------------------------------------- #
# 样式（纯内联，零外部依赖）
# --------------------------------------------------------------------- #
_CSS = """
:root{
  --bg:#f6f8fa; --card:#ffffff; --ink:#1f2937; --muted:#6b7280;
  --line:#e6eaef; --ok:#16a34a; --bad:#dc2626; --info:#2563eb; --warn:#d97706;
}
*{box-sizing:border-box}
body{
  margin:0;padding:32px 20px 56px;background:var(--bg);color:var(--ink);
  font:14px/1.6 -apple-system,"Segoe UI","Noto Sans CJK SC","WenQuanYi Micro Hei",
       "PingFang SC","Microsoft YaHei",sans-serif;
  -webkit-font-smoothing:antialiased;
}
.wrap{max-width:1180px;margin:0 auto}
.eyebrow{font-size:11px;letter-spacing:.14em;text-transform:uppercase;color:var(--muted);font-weight:600}
h1{font-size:25px;font-weight:680;margin:6px 0 4px;letter-spacing:-.01em}
.sub{color:var(--muted);font-size:13px}
.sub code{background:#eef1f5;border-radius:5px;padding:1px 6px;font-size:12px}
.card{
  background:var(--card);border:1px solid var(--line);border-radius:14px;
  padding:20px 22px;margin:18px 0;box-shadow:0 1px 2px rgba(16,24,40,.04),
  0 8px 24px -18px rgba(16,24,40,.18);
}
.card>h2{font-size:15px;font-weight:660;margin:0 0 14px;display:flex;align-items:center;gap:9px}
.card>h2 .idx{
  display:inline-flex;align-items:center;justify-content:center;width:22px;height:22px;
  border-radius:7px;background:#eef2f7;color:#475569;font-size:12px;font-weight:700;
}
.hint{color:var(--muted);font-size:12.5px;margin:-6px 0 14px}

/* ---- KPI ---- */
.kpis{display:grid;grid-template-columns:repeat(4,1fr);gap:14px}
.kpi{
  background:var(--card);border:1px solid var(--line);border-radius:14px;padding:16px 18px;
  box-shadow:0 1px 2px rgba(16,24,40,.04)
}
.kpi .k{font-size:12px;color:var(--muted);font-weight:600;letter-spacing:.01em}
.kpi .v{font-size:26px;font-weight:680;letter-spacing:-.02em;margin:7px 0 3px;line-height:1.15}
.kpi .v small{font-size:14px;font-weight:600;color:var(--muted);margin:0 2px}
.kpi .s{font-size:12px;color:var(--muted)}
.v.ok{color:var(--ok)} .v.bad{color:var(--bad)} .v.info{color:var(--info)} .v.warn{color:var(--warn)}
.v.zero{color:#9aa4b2}

/* ---- 轨迹 ---- */
.traj{display:flex;align-items:stretch;gap:0;flex-wrap:wrap;margin:4px 0 2px}
.step{
  flex:1 1 150px;min-width:132px;border:1px solid var(--line);border-radius:11px;
  padding:11px 13px;background:#fbfcfd;position:relative
}
.step+.step{margin-left:10px}
.step .r{font-size:11px;font-weight:700;color:#94a3b8;letter-spacing:.06em}
.step .n{font-size:19px;font-weight:680;letter-spacing:-.01em;margin:2px 0}
.step .n small{font-size:12px;font-weight:600;color:var(--muted)}
.step .m{font-size:11.5px;color:var(--muted)}
.step.ok{border-color:#bbe6c8;background:#f2fbf4}
.step.ok .n{color:var(--ok)}
.step.bad{border-color:#f5c2c0;background:#fdf3f3}
.step.bad .n{color:var(--bad)}
.step.warn{border-color:#f3d9a8;background:#fffaf0}
.step.warn .n{color:var(--warn)}
.badge{
  display:inline-block;font-size:10.5px;font-weight:650;padding:2px 7px;border-radius:999px;
  background:#eef2f7;color:#475569;letter-spacing:.01em
}
.badge.vlm{background:#eff6ff;color:var(--info)}
.badge.heur{background:#f1f5f9;color:#475569}
.badge.rb{background:#fffbeb;color:var(--warn)}
.badge.ok{background:#f0fdf4;color:var(--ok)}
.badge.bad{background:#fef2f2;color:var(--bad)}

/* ---- 表格 ---- */
table{width:100%;border-collapse:collapse;font-size:13px}
th{
  text-align:left;font-size:11px;letter-spacing:.06em;text-transform:uppercase;
  color:var(--muted);font-weight:650;padding:7px 10px;border-bottom:1px solid var(--line)
}
td{padding:9px 10px;border-bottom:1px solid #f1f4f7}
tr:last-child td{border-bottom:none}
td.num{font-variant-numeric:tabular-nums;font-weight:650}
.good{color:var(--ok);font-weight:650}
.bad{color:var(--bad);font-weight:650}
.mut{color:var(--muted)}
.mono{font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;font-size:12px}

/* ---- 对比 ---- */
.toolbar{display:flex;gap:8px;margin:0 0 14px}
.tbtn{
  font:inherit;font-size:12.5px;font-weight:600;padding:6px 14px;border-radius:9px;
  border:1px solid var(--line);background:#fff;color:#475569;cursor:pointer
}
.tbtn.on{background:#111827;border-color:#111827;color:#fff}
.cmp{
  position:relative;border-radius:12px;overflow:hidden;background:#eef1f5;
  cursor:ew-resize;touch-action:none;user-select:none;border:1px solid var(--line)
}
.cmp-base{display:block;width:100%;height:auto}
.cmp-top{position:absolute;inset:0;clip-path:inset(0 50% 0 0)}
.cmp-top img{position:absolute;inset:0;width:100%;height:100%;object-fit:fill;display:block}
.cmp-handle{position:absolute;top:0;bottom:0;left:50%;width:2px;background:#fff;
  box-shadow:0 0 0 1px rgba(15,23,42,.28);pointer-events:none;z-index:3}
.cmp-handle::after{
  content:"";position:absolute;top:50%;left:50%;width:34px;height:34px;margin:-17px 0 0 -17px;
  border-radius:50%;background:#fff;border:1px solid #d8dee7;
  box-shadow:0 3px 10px rgba(15,23,42,.22)
}
.cmp-handle::before{
  content:"⇆";position:absolute;top:50%;left:50%;transform:translate(-50%,-50%);
  z-index:4;font-size:15px;color:#475569;pointer-events:none
}
.cmp-tag{
  position:absolute;top:10px;font-size:11px;font-weight:650;padding:3px 9px;border-radius:7px;
  background:rgba(17,24,39,.72);color:#fff;z-index:2;pointer-events:none;backdrop-filter:blur(2px)
}
.cmp-tag.l{left:10px} .cmp-tag.r{right:10px}
.side{display:grid;grid-template-columns:1fr 1fr;gap:14px}
.side figure{margin:0}
.side img{width:100%;border:1px solid var(--line);border-radius:12px;display:block}
figcaption{font-size:12px;color:var(--muted);margin-top:7px}
[data-zoom]{cursor:zoom-in}

/* ---- 三联卡 ---- */
.cluster{border:1px solid var(--line);border-radius:13px;padding:15px;margin:0 0 14px;background:#fcfdfe}
.cluster:last-child{margin-bottom:0}
.cluster-h{display:flex;align-items:center;gap:9px;margin:0 0 11px}
.cluster-h .no{
  width:24px;height:24px;border-radius:8px;background:#111827;color:#fff;
  display:flex;align-items:center;justify-content:center;font-size:12px;font-weight:700
}
.cluster-h .t{font-weight:650;font-size:13.5px}
.tri{display:grid;grid-template-columns:1fr 1fr 1.08fr;gap:12px;align-items:start}
.tri figure{margin:0}
.tri img{width:100%;border:1px solid var(--line);border-radius:9px;display:block}
.tri .cap{font-size:11.5px;color:var(--muted);margin-top:6px}
.side-note{background:#fff;border:1px solid var(--line);border-radius:9px;padding:11px 13px;
  font-size:12.5px;height:100%}
.side-note h4{margin:0 0 7px;font-size:11px;letter-spacing:.07em;text-transform:uppercase;color:var(--muted)}
.side-note ul{margin:0 0 9px;padding-left:16px}
.side-note li{margin:3px 0}
.side-note .diag{border-left:2px solid var(--info);padding-left:9px;color:#334155;font-style:italic;margin:7px 0}
.side-note .act{color:#0f172a}

/* ---- 徽章区 ---- */
.chips{display:flex;flex-wrap:wrap;gap:8px}
.chip{
  display:inline-flex;align-items:center;gap:6px;font-size:12.5px;padding:5px 11px;
  border-radius:9px;background:#eff6ff;color:#1e40af;border:1px solid #dbeafe;font-weight:600
}
.chip .d{font-size:11px;color:#64748b;font-weight:700;letter-spacing:.03em}
.chip.rot{background:#f0fdf4;color:#166534;border-color:#dcfce7}
.rot-list{display:flex;flex-wrap:wrap;gap:8px;margin-top:8px}

/* ---- 提示块 ---- */
.note{border-radius:11px;padding:11px 14px;margin:10px 0 0;font-size:13px}
.note.rb{background:#fffbeb;border-left:3px solid var(--warn);color:#7c4a03}
.note.ok{background:#f0fdf4;border-left:3px solid var(--ok);color:#14532d}
.note.bad{background:#fef2f2;border-left:3px solid var(--bad);color:#7f1d1d}

/* ---- details ---- */
details{border:1px solid var(--line);border-radius:10px;margin:8px 0;background:#fbfcfd}
details summary{cursor:pointer;padding:10px 14px;font-weight:600;font-size:13px;color:#334155}
details pre{
  margin:0;padding:12px 14px;border-top:1px solid var(--line);background:#fff;
  overflow:auto;font-size:11.5px;line-height:1.55;max-height:420px;
  font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace
}
footer{margin-top:26px;color:#9aa4b2;font-size:12px;text-align:center}

/* ---- 灯箱 ---- */
.lb{position:fixed;inset:0;background:rgba(15,23,42,.9);z-index:99;display:flex;
  align-items:center;justify-content:center;padding:28px}
.lb[hidden]{display:none}
.lb img{max-width:100%;max-height:100%;border-radius:10px;box-shadow:0 24px 70px rgba(0,0,0,.5)}
.lb-close{position:absolute;top:18px;right:22px;width:38px;height:38px;border-radius:50%;
  border:none;background:rgba(255,255,255,.14);color:#fff;font-size:20px;cursor:pointer}
.lb-close:hover{background:rgba(255,255,255,.26)}

@media(max-width:900px){
  .kpis{grid-template-columns:1fr 1fr}
  .tri{grid-template-columns:1fr}
  .side{grid-template-columns:1fr}
}
@media(max-width:560px){
  .kpis{grid-template-columns:1fr}
  .step+.step{margin-left:0;margin-top:8px}
}
"""

_JS = """
(function(){
  function each(sel, fn){ Array.prototype.forEach.call(document.querySelectorAll(sel), fn); }

  // 对比模式：滑块 / 并排
  each('[data-cmp-toggle]', function(btn){
    btn.addEventListener('click', function(){
      var root = btn.closest('[data-cmp-root]');
      var mode = btn.getAttribute('data-cmp-toggle');
      each('[data-cmp-mode]', function(){});
      Array.prototype.forEach.call(root.querySelectorAll('[data-cmp-mode]'), function(el){
        el.hidden = el.getAttribute('data-cmp-mode') !== mode;
      });
      Array.prototype.forEach.call(root.querySelectorAll('[data-cmp-toggle]'), function(b){
        b.classList.toggle('on', b === btn);
      });
    });
  });

  // 拖动对比帘
  each('[data-slider]', function(box){
    var top = box.querySelector('.cmp-top');
    var handle = box.querySelector('.cmp-handle');
    var pct = 50;
    function apply(p){
      pct = Math.max(0, Math.min(100, p));
      top.style.clipPath = 'inset(0 ' + (100 - pct) + '% 0 0)';
      handle.style.left = pct + '%';
    }
    apply(50);
    function at(e){
      var rect = box.getBoundingClientRect();
      var cx = (e.touches && e.touches[0]) ? e.touches[0].clientX : e.clientX;
      apply((cx - rect.left) / rect.width * 100);
    }
    var dragging = false, moved = false, startX = 0;
    box.addEventListener('pointerdown', function(e){
      dragging = true; moved = false; startX = e.clientX;
      box.dataset.dragged = '0';
      at(e);
      if (box.setPointerCapture) { try { box.setPointerCapture(e.pointerId); } catch(_){} }
    });
    box.addEventListener('pointermove', function(e){
      if (!dragging) return;
      if (Math.abs(e.clientX - startX) > 4) moved = true;
      at(e);
    });
    box.addEventListener('pointerup', function(){
      dragging = false;
      if (moved) box.dataset.dragged = '1';
      setTimeout(function(){ if (!dragging) box.dataset.dragged = '0'; }, 0);
    });
    box.addEventListener('pointercancel', function(){
      dragging = false; box.dataset.dragged = '0';
    });
  });

  // 灯箱
  var lb = document.getElementById('lightbox');
  if (lb) {
    var lbImg = lb.querySelector('img');
    each('[data-zoom]', function(img){
      img.addEventListener('click', function(e){
        var slider = img.closest('[data-slider]');
        if (slider && slider.dataset.dragged === '1') { e.preventDefault(); return; }
        lbImg.src = img.getAttribute('src');
        lb.hidden = false;
        document.body.style.overflow = 'hidden';
      });
    });
    lb.addEventListener('click', function(e){
      if (e.target === lb || (e.target.className || '').indexOf('lb-close') >= 0) {
        lb.hidden = true; document.body.style.overflow = '';
      }
    });
    document.addEventListener('keydown', function(e){
      if (e.key === 'Escape' && !lb.hidden) {
        lb.hidden = true; document.body.style.overflow = '';
      }
    });
  }
})();
"""


# --------------------------------------------------------------------- #
# 数据结构
# --------------------------------------------------------------------- #
@dataclass
class CropRow:
    """一簇局部对比：before 红框图 / after 绿框图 + 明细/诊断/动作。"""
    no: int
    before_img: str                    # 相对 run_dir 的路径
    after_img: str = ""
    summary: str = ""
    still_conflict: list[str] = field(default_factory=list)  # 仍冲突的丝印 label
    details: list[str] = field(default_factory=list)         # 该簇硬冲突明细
    diagnosis: list[str] = field(default_factory=list)       # 视觉子代理/VLM 的 reason
    actions: list[str] = field(default_factory=list)         # 实际执行的位移/旋转


def _esc(s) -> str:
    return html.escape(str(s), quote=True)


def _dedupe(seq):
    """保序去重：同一丝印压多个障碍时，诊断语/动作会被重复收集。"""
    seen: set = set()
    out: list = []
    for item in seq:
        key = item if isinstance(item, str) else str(item)
        if key in seen:
            continue
        seen.add(key)
        out.append(item)
    return out


def _cls_for(delta: int) -> str:
    return "good" if delta < 0 else ("bad" if delta > 0 else "")


# --------------------------------------------------------------------- #
# ① summary：KPI + 轨迹 + 类型表
# --------------------------------------------------------------------- #
def _kpis(b_total: int, a_total: int, polish_n: int, header_n: int,
          rounds: int, rb_n: int) -> str:
    # 冲突卡
    if a_total == 0 and b_total == 0:
        cv, ccls, cs = "0", "ok", "板面本就干净，无需修复"
    elif a_total < b_total:
        cv = f"{b_total} <small>→</small> {a_total}"
        ccls = "ok"
        rate = f"{(b_total - a_total) / b_total:.0%}" if b_total else "—"
        cs = f"已清零 · 改善 {b_total - a_total} 处（{rate}）" if a_total == 0 \
            else f"改善 {b_total - a_total} 处（{rate}）"
    elif a_total == b_total:
        cv, ccls, cs = f"{b_total} <small>→</small> {a_total}", "zero", "冲突数持平"
    else:
        cv, ccls, cs = f"{b_total} <small>→</small> {a_total}", "bad", "恶化（事务已回滚）"

    pc = f"{polish_n}<small> 处</small>" if polish_n else "0"
    pcls = "ok" if polish_n else "zero"
    ps = "倒置/斜角位号已翻正" if polish_n else "无需要规范的朝向"

    hc = f"+{header_n}<small> 条</small>" if header_n else "0"
    hcls = "info" if header_n else "zero"
    hs = "接口网络名功能丝印" if header_n else "未启用或无可补全项"

    rc = f"{rounds}<small> 轮</small>"
    rcls = "warn" if rb_n else "zero"
    rs = f"{rb_n} 次事务回滚保护" if rb_n else "0 次回滚 · 无恶化"

    def card(k, v, cls, s):
        return (f'<div class="kpi"><div class="k">{k}</div>'
                f'<div class="v {cls}">{v}</div><div class="s">{s}</div></div>')

    return ('<div class="kpis">'
            + card("硬冲突变化", cv, ccls, cs)
            + card("朝向规范化", pc, pcls, ps)
            + card("接口丝印补全", hc, hcls, hs)
            + card("闭环与保护", rc, rcls, rs)
            + '</div>')


def _trajectory(traj: list[dict] | None, b_total: int, a_total: int,
                rounds: int, rb_n: int) -> str:
    if not traj:
        traj = []
        base = {"round": "R0", "label": "基线", "conflicts": b_total,
                "score": None, "source": "几何门禁", "applied": 0, "rollback": False}
        traj.append(base)
        if rounds:
            traj.append({"round": f"R{rounds}", "label": "收尾", "conflicts": a_total,
                         "score": None, "source": "—", "applied": 0,
                         "rollback": bool(rb_n)})
    parts = []
    for i, t in enumerate(traj):
        rb = bool(t.get("rollback"))
        n = t.get("conflicts")
        cls = "warn" if rb else ("ok" if n == 0 else ("bad" if n and n > b_total else ""))
        score = t.get("score")
        src = t.get("source") or "—"
        bcls = "vlm" if ("视觉" in src or "VLM" in src) else ("rb" if rb else "heur")
        applied = t.get("applied") or 0
        meta = []
        if score is not None:
            meta.append(f"score {score}")
        if applied:
            meta.append(f"改 {applied} 条")
        parts.append(
            f'<div class="step {cls}">'
            f'<div class="r">{_esc(t.get("round", ""))} · {_esc(t.get("label", ""))}</div>'
            f'<div class="n">{n} <small>冲突</small></div>'
            f'<div class="m"><span class="badge {bcls}">{_esc(src)}</span>'
            + (f' · {" · ".join(_esc(m) for m in meta)}' if meta else "")
            + "</div></div>")
    return '<div class="traj">' + "".join(parts) + "</div>"


def _sec_summary(stats0, stats1, traj, polish_n, header_n, rounds,
                 rollback_notes) -> str:
    b_total, a_total = stats0["conflicts_total"], stats1["conflicts_total"]
    types = sorted(set(stats0.get("conflicts_by_type", {}) |
                       stats1.get("conflicts_by_type", {})))
    rows = ""
    for t in types:
        b = stats0.get("conflicts_by_type", {}).get(t, 0)
        a = stats1.get("conflicts_by_type", {}).get(t, 0)
        rows += (f'<tr><td class="mono">{_esc(t)}</td>'
                 f'<td class="num">{b}</td>'
                 f'<td class="num {_cls_for(a - b)}">{a}</td>'
                 f'<td class="mut">{_esc(_TYPE_CN.get(t, ""))}</td></tr>')

    type_table = ""
    if rows:
        type_table = (
            '<table style="margin-top:18px">'
            '<tr><th>冲突类型</th><th>优化前</th><th>优化后</th><th>说明</th></tr>'
            + rows + "</table>")

    rb_n = len(rollback_notes or [])
    notes = "".join(
        f'<div class="note rb">↩ {_esc(n)}</div>' for n in (rollback_notes or []))

    if a_total == 0 and b_total > 0:
        head = (f'<div class="note ok">✔ 硬冲突 <b>{b_total} → 0</b>，'
                f'全部清零；几何门禁复查通过。</div>')
    elif a_total < b_total:
        head = (f'<div class="note ok">✔ 硬冲突 <b>{b_total} → {a_total}</b>，'
                f'仍有 {a_total} 处遗留（见下方明细）。</div>')
    elif a_total == b_total == 0:
        head = '<div class="note ok">✔ 基线即无硬冲突，本次为增强/精修运行。</div>'
    else:
        head = (f'<div class="note bad">✘ 硬冲突 <b>{b_total} → {a_total}</b>，'
                f'恶化轮已被事务回滚拦截。</div>')

    return ('<h2><span class="idx">①</span>总览与迭代轨迹</h2>'
            + _kpis(b_total, a_total, polish_n, header_n, rounds, rb_n)
            + '<div style="margin-top:20px"></div>'
            + '<div class="hint" style="margin:0 0 8px">每轮迭代（冲突数 / score / 建议来源）</div>'
            + _trajectory(traj, b_total, a_total, rounds, rb_n)
            + head + type_table + notes)


_TYPE_CN = {
    "silk_over_pad": "丝印压焊盘",
    "silk_over_via": "丝印压过孔",
    "silk_over_silk": "丝印互叠",
    "silk_out_board": "越出板框",
}


# --------------------------------------------------------------------- #
# ② diff：拖动对比帘 + 并排切换
# --------------------------------------------------------------------- #
def _sec_diff(b_total: int, a_total: int, b_full: str, a_full: str) -> str:
    b, a = _esc(b_full), _esc(a_full)
    return (
        '<h2><span class="idx">②</span>整板前后对比</h2>'
        '<div class="hint">拖动中间滑块对比丝印变化；或切换并排模式；点击任意图片可全屏放大。</div>'
        '<div data-cmp-root>'
        '<div class="toolbar">'
        '<button class="tbtn on" type="button" data-cmp-toggle="slider">滑块对比</button>'
        '<button class="tbtn" type="button" data-cmp-toggle="side">并排对比</button>'
        '</div>'
        f'<div data-cmp-mode="slider">'
        f'<div class="cmp" data-slider>'
        f'<img class="cmp-base" src="{a}" alt="优化后整板" data-zoom>'
        f'<div class="cmp-top"><img src="{b}" alt="优化前整板" data-zoom></div>'
        f'<div class="cmp-handle"></div>'
        f'<span class="cmp-tag l">优化前（{b_total} 冲突）</span>'
        f'<span class="cmp-tag r">优化后（{a_total} 冲突）</span>'
        '</div></div>'
        '<div data-cmp-mode="side" hidden>'
        '<div class="side">'
        f'<figure><img src="{b}" alt="优化前整板" data-zoom>'
        f'<figcaption>优化前 —— {b_total} 处硬冲突</figcaption></figure>'
        f'<figure><img src="{a}" alt="优化后整板" data-zoom>'
        f'<figcaption>优化后 —— {a_total} 处硬冲突</figcaption></figure>'
        '</div></div>'
        '</div>'
    )


# --------------------------------------------------------------------- #
# ③ crops：三联卡
# --------------------------------------------------------------------- #
def _sec_crops(rows: list[CropRow]) -> str:
    if not rows:
        return ('<h2><span class="idx">③</span>局部显微镜对比</h2>'
                '<p class="mut">本次没有检出冲突簇，无局部对比图。</p>')
    parts = ['<h2><span class="idx">③</span>局部显微镜「红框 → 绿框」</h2>',
             '<div class="hint">红框=优化前的冲突丝印，黄框=被压对象，'
             '绿框=优化后已解决；右栏为该簇的诊断与动作证据。</div>']
    for r in rows:
        still = bool(r.still_conflict)
        tone = "bad" if still else "ok"
        parts.append('<div class="cluster">')
        parts.append(
            f'<div class="cluster-h"><span class="no">{r.no}</span>'
            f'<span class="t">{_esc(r.summary or "本簇处理记录")}</span>'
            + ('<span class="badge vlm">视觉子代理</span>'
               if r.diagnosis else '')
            + f'<span class="badge {tone}">'
            f'{"仍有冲突" if still else "已解决"}</span></div>')
        parts.append('<div class="tri">')
        parts.append(f'<figure><img src="{_esc(r.before_img)}" data-zoom>'
                     '<div class="cap">Before · 红框标注</div></figure>')
        if r.after_img:
            parts.append(f'<figure><img src="{_esc(r.after_img)}" data-zoom>'
                         '<div class="cap">After · 绿框=已解决</div></figure>')
        else:
            parts.append('<figure><div class="cap mut">（无 After 图）</div></figure>')

        note = ['<div class="side-note">']
        if r.details:
            note.append('<h4>检出冲突</h4><ul>')
            note += [f"<li>{_esc(d)}</li>" for d in r.details]
            note.append("</ul>")
        if r.diagnosis:
            note.append('<h4>视觉诊断</h4>')
            note += [f'<div class="diag">“{_esc(d)}”</div>'
                     for d in _dedupe(r.diagnosis)]
        if r.actions:
            note.append('<h4>执行动作</h4><ul>')
            note += [f'<li class="act mono">{_esc(a)}</li>'
                     for a in _dedupe(r.actions)]
            note.append("</ul>")
        if r.still_conflict:
            note.append('<div class="note bad" style="margin:6px 0 0">仍冲突：'
                        + _esc("、".join(r.still_conflict)) + "</div>")
        if len(note) == 1:
            note.append('<div class="mut">本簇无可展示的明细。</div>')
        note.append("</div>")
        parts.append("".join(note))
        parts.append("</div></div>")
    return "".join(parts)


# --------------------------------------------------------------------- #
# ④ annotations：接口徽章 + 朝向清单（无产出不占位）
# --------------------------------------------------------------------- #
def _sec_annotations(header_items: list[dict] | None,
                     polish_items: list[dict] | None) -> str:
    header_items = header_items or []
    polish_items = polish_items or []
    if not header_items and not polish_items:
        return ""
    parts = ['<h2><span class="idx">④</span>增值产出</h2>']
    if header_items:
        chips = []
        for g in header_items:
            texts = " · ".join(_esc(t) for t in g.get("texts", []))
            chips.append(f'<span class="chip"><span class="d">'
                         f'{_esc(g.get("desig", "?"))}</span>{texts}</span>')
        parts.append('<div class="hint" style="margin:0 0 8px">'
                     '接口功能丝印（按器件分组，去重后新增）</div>')
        parts.append('<div class="chips">' + "".join(chips) + "</div>")
    if polish_items:
        rot = []
        for it in polish_items:
            rot.append(f'<span class="chip rot"><span class="d">'
                       f'{_esc(it.get("label", "?"))}</span>'
                       f'{_esc(it.get("from", "?"))}° → {_esc(it.get("to", "?"))}°</span>')
        parts.append('<div class="hint" style="margin:14px 0 8px">'
                     '朝向规范化（polish 轮翻正）</div>')
        parts.append('<div class="rot-list">' + "".join(rot) + "</div>")
    return "".join(parts)


# --------------------------------------------------------------------- #
# ⑤ unresolved
# --------------------------------------------------------------------- #
def _sec_unresolved(after_conflicts: list[dict]) -> str:
    if not after_conflicts:
        return ('<h2><span class="idx">⑤</span>未解决冲突</h2>'
                '<div class="note ok">无 —— 硬冲突全部清零 ✔</div>')
    rows = "".join(
        f'<tr><td class="mono">{_esc(c.get("type", ""))}</td>'
        f'<td>{_esc(c.get("silk_label", ""))}</td>'
        f'<td class="mut">{_esc(c.get("detail", ""))}</td></tr>'
        for c in after_conflicts)
    return (f'<h2><span class="idx">⑤</span>未解决冲突（{len(after_conflicts)}）</h2>'
            '<table><tr><th>类型</th><th>丝印</th><th>说明</th></tr>'
            + rows + "</table>")


# --------------------------------------------------------------------- #
# ⑥ details
# --------------------------------------------------------------------- #
def _sec_details(before_conflicts, after_conflicts, applied_changes) -> str:
    def block(title, obj):
        return ('<details><summary>' + _esc(title) + "</summary><pre>"
                + _esc(json.dumps(obj, ensure_ascii=False, indent=1))
                + "</pre></details>")

    return ('<h2><span class="idx">⑥</span>原始明细</h2>'
            '<div class="hint">以下为结构化 JSON，供复核与二次处理。</div>'
            + block("优化前冲突 JSON", before_conflicts)
            + block("优化后冲突 JSON", after_conflicts)
            + block("执行的调整（changes.json）", applied_changes))


# --------------------------------------------------------------------- #
# 页面装配
# --------------------------------------------------------------------- #
def _page(project: str, ts: str, rounds: int, body: str) -> str:
    return (
        '<!doctype html><html lang="zh"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        '<title>SilkSight-Agent · 丝印精修验收报告</title>'
        f"<style>{_CSS}</style></head><body><div class=\"wrap\">"
        '<div class="eyebrow">SilkSight-Agent · PCB Silkscreen Report</div>'
        "<h1>丝印精修验收报告</h1>"
        f'<div class="sub">工程 <code>{_esc(project)}</code>'
        f' ｜ 生成于 {_esc(ts)} ｜ 执行 {rounds} 轮</div>'
        + body
        + '<footer>SilkSight-Agent —— 几何硬门禁 + 局部视觉反馈 + 事务回滚'
          ' ｜ 本报告为离线单文件，无外部依赖</footer>'
        "</div>"
        '<div class="lb" id="lightbox" hidden><button class="lb-close" '
        'type="button" aria-label="关闭">×</button><img alt="放大查看"></div>'
        f"<script>{_JS}</script></body></html>"
    )


def generate_report(run_dir: str | Path,
                    project: str,
                    before_stats: dict, after_stats: dict,
                    before_conflicts: list[dict], after_conflicts: list[dict],
                    b_full: str, a_full: str,
                    crop_rows: list[CropRow] | None = None,
                    rounds: int = 1,
                    rollback_notes: list[str] | None = None,
                    applied_changes: list | None = None,
                    sections: list[str] | tuple = SECTIONS_ALL,
                    trajectory: list[dict] | None = None,
                    polish_items: list[dict] | None = None,
                    header_items: list[dict] | None = None) -> Path:
    """生成 report.html；sections 决定包含哪些段，顺序固定为 SECTIONS_ALL。

    trajectory: 每轮迭代轨迹 [{round,label,conflicts,score,source,applied,rollback}]
    polish_items: 朝向规范化 [{label, from, to}]
    header_items: 接口功能丝印分组 [{desig, texts:[...]}]
    """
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

    b_total = before_stats["conflicts_total"]
    a_total = after_stats["conflicts_total"]
    polish_n = len(polish_items or [])
    header_n = sum(len(g.get("texts", [])) for g in (header_items or []))

    builders = {
        "summary": lambda: _sec_summary(
            before_stats, after_stats, trajectory,
            polish_n, header_n, rounds, rollback_notes),
        "diff": lambda: _sec_diff(b_total, a_total, b_full, a_full),
        "crops": lambda: _sec_crops(crop_rows or []),
        "annotations": lambda: _sec_annotations(header_items, polish_items),
        "unresolved": lambda: _sec_unresolved(after_conflicts),
        "details": lambda: _sec_details(before_conflicts, after_conflicts,
                                        applied_changes or []),
    }
    body = "".join(builders[s]() for s in sections)

    out = run_dir / "report.html"
    out.write_text(_page(str(project), time.strftime("%Y-%m-%d %H:%M:%S"),
                         rounds, body), encoding="utf-8")
    return out


def extract_img_refs(report_path: str | Path) -> list[str]:
    """从已生成的 report.html 提取全部 <img src>（供外部验证无断链）。"""
    text = Path(report_path).read_text(encoding="utf-8")
    return re.findall(r"""<img [^>]*src=['"]([^'"]+)['"]""", text)
