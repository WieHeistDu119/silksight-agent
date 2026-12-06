"""SilkSight-Agent · header_annotator.py

排针/接口功能丝印自动补全：
- 找出「接插件类」器件：≥2 个焊盘、且焊盘带真实网络名（过滤 '$1N...' 内部网络名
  与空网络名）的器件（排针 P?/J?/DC? 等天然命中）；
- 在每个有意义的焊盘旁自动创建网络名功能标识丝印（default 字体，0° 正读）；
- 创建后实测包围盒并校正锚点位置 → 复跑几何门禁 → 新丝印若引入冲突，
  先用启发式推离一次，仍冲突则删除该丝印（fail-safe），绝不留烂摊子。

坐标语义（docs/api_probe.md 实测）：文本 create 的 (x,y) 为包围盒左下锚点
（alignMode=3），文本向右、向上延伸；创建后用 getPrimitivesBBox 实测校正。
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from .geometry_gate import PcbInventory, Obstacle, check_conflicts, rect_overlap
from .lceda_bridge import LcedaBridge, SessionContext

# 无意义网络名：内部自动生成（$1Nxxx / $NETxxx）或空
_INTERNAL_NET = re.compile(r"^\$")
# 接插件位号前缀（用于日志/摘要标注，判定仍以"焊盘+真实网络名"为准）
CONNECTOR_PREFIXES = ("P", "J", "CN", "DC", "USB", "TYPE-C", "H")


@dataclass
class Annotation:
    """一条计划创建的功能标识丝印。"""
    text: str
    pad_id: str
    net: str
    component_id: str
    component_desig: str
    x: float                # 期望包围盒左下角
    y: float
    font_size: float = 40.0
    created_id: str | None = None


@dataclass
class AnnotateResult:
    created: list[Annotation] = field(default_factory=list)
    deleted: list[Annotation] = field(default_factory=list)
    repositioned: list[str] = field(default_factory=list)   # 创建后校正过的 text
    errors: list[dict] = field(default_factory=list)

    @property
    def summary(self) -> str:
        kept = [a.text for a in self.created if a.created_id]
        dropped = [a.text for a in self.deleted]
        s = f"创建 {len(kept)} 条功能丝印"
        if dropped:
            s += f"，因冲突放弃 {len(dropped)} 条（{'、'.join(dropped)}）"
        return s


# --------------------------------------------------------------------- #
# 计划：从 inventory 找接插件焊盘 → 计算标注位置
# --------------------------------------------------------------------- #
def plan_annotations(inv: PcbInventory,
                     font_size: float = 40.0,
                     gap: float = 15.0,
                     max_per_component: int = 8,
                     dedup_radius_mil: float = 250.0) -> list[Annotation]:
    """识别接插件焊盘并计算每个网络名文本的目标位置（不落任何修改）。

    接插件判定：位号前缀命中 CONNECTOR_PREFIXES（P/J/H/CN/DC/USB…，排针与
    接口的通用命名；H 是排针 Header 的常用位号），且焊盘带真实网络名。IC（U?/R?/C?）的 VCC/GND 焊盘
    不在此列——只补接口语义标注，不对整板 IC 撒网。

    去重规则：
    1. 同一器件内相同网络名（如两脚均 GND/VO1）只标注一次（按焊盘号自然排序取第一个）；
    2. 计划位置附近（dedup_radius_mil，默认 250mil）已有相同文本内容的丝印
      （含独立文本与位号）→ 跳过，避免 GND GND / VO1 VO1 重复标注；
    3. max_per_component 只统计「真正会新建」的条数——重复网络与已有同文本
      先被剔除，不再占用名额（否则 2×20P 这种重复焊盘会把名额耗尽）。
    """
    comp_by_id = {c["id"]: c for c in inv.components}
    # 器件 → 焊盘分组（焊盘 id 前缀 = 器件 id）
    pads_by_comp: dict[str, list[Obstacle]] = {}
    for p in inv.pads:
        parent = p.parent_component
        if parent:
            pads_by_comp.setdefault(parent, []).append(p)

    # 原板已有丝印文本 → bbox 中心索引（去重用，含独立文本与位号）
    def silk_center(s):
        return ((s.bbox[0] + s.bbox[2]) / 2, (s.bbox[1] + s.bbox[3]) / 2)

    existing: list[tuple[str, tuple]] = []
    for s in inv.all_silks:
        t = (s.text or "").strip()
        if t:
            existing.append((t, silk_center(s)))

    def has_nearby_same_text(text: str, pos: tuple) -> bool:
        for t, c in existing:
            if t.upper() == text.upper():
                if ((c[0] - pos[0]) ** 2 + (c[1] - pos[1]) ** 2) ** 0.5 <= dedup_radius_mil:
                    return True
        return False

    def pad_sort_key(p) -> list:
        """焊盘号自然排序（1,2,10 而非 1,10,2），并保持同号焊盘的稳定顺序。"""
        return [(0, int(t)) if t.isdigit() else (1, t)
                for t in re.split(r"(\d+)", p.pad_number or "")]

    plans: list[Annotation] = []
    seen_texts: set[tuple[str, str]] = set()   # (component_id, net) 已计划
    for comp_id, pads in sorted(pads_by_comp.items()):
        comp = comp_by_id.get(comp_id)
        if not comp:
            continue
        desig = (comp.get("designator") or "").upper()
        if not desig.startswith(CONNECTOR_PREFIXES):
            continue
        named = [p for p in pads
                 if p.net and not _INTERNAL_NET.match(p.net)]
        if len(pads) < 2 or not named:
            continue
        cx = sum(p.x for p in pads) / len(pads)
        cy = sum(p.y for p in pads) / len(pads)
        comp_x, comp_y = comp["x"], comp["y"]   # 器件本体位置（方向基准）
        # 整体布局分类：焊盘 x 跨度 ≥ y 跨度 → 成行；否则成列
        span_x = max(p.x for p in named) - min(p.x for p in named)
        span_y = max(p.y for p in named) - min(p.y for p in named)
        is_row = span_x >= span_y
        planned_here = 0
        for p in sorted(named, key=pad_sort_key):
            # 去重①：同器件相同网络名只标注一次
            key = (comp_id, p.net)
            if key in seen_texts:
                continue
            h = font_size
            est_w = len(p.net) * font_size * 0.62   # 粗估，创建后实测校正
            bb = inv.board_bbox
            if is_row:
                # 成行：优先放在「朝板内」的一侧；无板框时退回器件本体方向
                if bb and bb[3] > bb[1]:
                    above = p.y < (bb[1] + bb[3]) / 2
                else:
                    above = comp_y <= p.y
                ay = (p.bbox[3] + gap) if above else (p.bbox[1] - gap - h)
                ax = p.x - est_w / 2
            else:
                # 成列：排针位号原点常在 1 脚，不能代表本体中心；
                # 有板框时以「板中心」判断内外侧，避免右排针的标注被推到板外。
                if bb and bb[2] > bb[0]:
                    to_right = p.x < (bb[0] + bb[2]) / 2
                else:
                    to_right = comp_x <= p.x
                ax = (p.bbox[2] + gap) if to_right else (p.bbox[0] - gap - est_w)
                ay = p.y - h / 2
            pos = (ax + est_w / 2, ay + h / 2)
            # 去重②：附近已有相同文本的丝印 → 跳过
            if has_nearby_same_text(p.net, pos):
                continue
            # 限额只统计真正会新建的条数：重复网络/已有同文本不占名额
            if planned_here >= max_per_component:
                break
            seen_texts.add(key)
            plans.append(Annotation(
                text=p.net, pad_id=p.id, net=p.net,
                component_id=comp_id,
                component_desig=comp.get("designator") or comp_id,
                x=round(ax, 2), y=round(ay, 2), font_size=h))
            planned_here += 1
    return plans


# --------------------------------------------------------------------- #
# 执行：创建 → 校正 → 门禁 → 推离/删除
# --------------------------------------------------------------------- #
def annotate_headers(bridge: LcedaBridge, ctx: SessionContext,
                     inv: PcbInventory,
                     js_dir: str | Path = "src/js",
                     font_size: float = 40.0) -> AnnotateResult:
    """在当前会话执行功能丝印补全（含冲突自检与 fail-safe 删除）。"""
    js_dir = Path(js_dir)
    result = AnnotateResult()
    plans = plan_annotations(inv, font_size=font_size)
    if not plans:
        return result

    out = bridge.invoke_file(
        ctx.session_id, js_dir / "create_silk_strings.js",
        args={"items": [{"text": a.text, "x": a.x, "y": a.y,
                         "fontSize": a.font_size} for a in plans],
              "save": False, "useCommandGroup": True})
    result.errors += out.get("errors", [])
    created_items = out.get("created", [])
    for a, cre in zip(plans, created_items):
        a.created_id = cre["id"]
        a.x, a.y = cre["requested"]["x"], cre["requested"]["y"]
        result.created.append(a)

    if not created_items:
        return result

    # 重新读取 inventory（新丝印已在场）并校正锚点偏差
    raw = bridge.invoke_file(ctx.session_id, js_dir / "fetch_inventory.js")
    from .geometry_gate import parse_inventory
    inv2 = parse_inventory(raw)
    new_by_id = {s.id: s for s in inv2.silk_strings}
    corrections = []
    for a in result.created:
        s = new_by_id.get(a.created_id or "")
        if s is None:
            continue
        # 期望：包围盒左下角 = (a.x, a.y)；实际偏差则平移锚点
        dx = a.x - s.bbox[0]
        dy = a.y - s.bbox[1]
        if abs(dx) > 1 or abs(dy) > 1:
            corrections.append({"id": s.id, "kind": "string",
                                "x": round(s.x + dx, 2),
                                "y": round(s.y + dy, 2), "rotation": None})
            a.x, a.y = round(s.x + dx, 2), round(s.y + dy, 2)
            result.repositioned.append(a.text)
    if corrections:
        bridge.invoke_file(
            ctx.session_id, js_dir / "apply_silk_changes.js",
            args={"changes": corrections, "save": False, "useCommandGroup": True})
        raw = bridge.invoke_file(ctx.session_id, js_dir / "fetch_inventory.js")
        inv2 = parse_inventory(raw)

    # 门禁自检：新丝印引入的冲突 → 先推离一次
    # 注意：新丝印可能出现在冲突的任意一方（silk_id 或 other_id），
    # 必须两侧都查；推离目标始终是新丝印本身。
    from .adjuster import heuristic_proposals, serialize_proposals
    from .geometry_gate import Conflict

    def own_view(conflicts: list[Conflict]) -> list[Conflict]:
        """把涉及新丝印的冲突统一改写成「新丝印为 silk_id」的视角。"""
        out: list[Conflict] = []
        for c in conflicts:
            if c.silk_id in new_ids:
                out.append(c)
            elif c.other_id in new_ids:
                out.append(Conflict(type=c.type, silk_id=c.other_id,
                                    silk_label=c.silk_label,
                                    other_id=c.silk_id,
                                    overlap_area=c.overlap_area,
                                    detail=c.detail, severity=c.severity))
        return out

    new_ids = {a.created_id for a in result.created if a.created_id}
    conflicts, _stats = check_conflicts(inv2)
    own = own_view(conflicts)
    if own:
        props = [p for p in heuristic_proposals(own, inv2)
                 if p.silk_id in new_ids]
        if props:
            bridge.invoke_file(
                ctx.session_id, js_dir / "apply_silk_changes.js",
                args={"changes": serialize_proposals(props), "save": False,
                      "useCommandGroup": True})
            raw = bridge.invoke_file(ctx.session_id, js_dir / "fetch_inventory.js")
            inv2 = parse_inventory(raw)
            conflicts, _stats = check_conflicts(inv2)
            own = own_view(conflicts)

    # 仍冲突的 → 删除（fail-safe，绝不留引入新冲突的标注）
    still_bad = {c.silk_id for c in own}
    if still_bad:
        doomed = [a for a in result.created if a.created_id in still_bad]
        if doomed:
            out2 = bridge.invoke_file(
                ctx.session_id, js_dir / "create_silk_strings.js",
                args={"items": [], "delete_ids": [a.created_id for a in doomed],
                      "save": False, "useCommandGroup": True})
            result.deleted += doomed
            for a in doomed:
                a.created_id = None
            result.errors += out2.get("errors", [])

    # 只保存功能丝印（全部成功时统一 save）
    bridge.invoke_code(ctx.session_id, "await eda.pcb_Document.save(); return true;")
    return result
