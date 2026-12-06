"""SilkSight-Agent · adjuster.py

调整建议生成器：
- heuristic：无 VLM 时的确定性兜底（垂直推开 / 移回板内 / 移到器件上方空白）；
- vlm：把 visual_cropper 的标注图交给多模态模型审查，解析 JSON 建议。

两者统一输出 MoveProposal(id, kind, x, y, rotation)。
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from .geometry_gate import (PcbInventory, Conflict, SilkItem, Obstacle,
                            rect_overlap, shrink)


@dataclass
class MoveProposal:
    silk_id: str
    kind: str                      # string | designator
    x: float
    y: float
    rotation: float | None = None  # None = 不变
    reason: str = ""


# --------------------------------------------------------------------- #
# 启发式建议器
# --------------------------------------------------------------------- #
def heuristic_proposals(conflicts: list[Conflict], inv: PcbInventory) -> list[MoveProposal]:
    """为每类冲突生成确定性调整建议。

    pending：已给出提案的目标包围盒列表，让后续提案把前面的目标位
    也当作占用者（提案互识），避免一轮内互相制造新冲突。
    """
    silk_by_id = {s.id: s for s in inv.all_silks}
    obs_by_id: dict[str, Obstacle] = {o.id: o for o in inv.pads + inv.vias}
    silk_all = [s for s in inv.all_silks if not s.lock]
    proposals: list[MoveProposal] = []
    seen: set[str] = set()
    pending: list[tuple] = []

    for c in conflicts:
        s = silk_by_id.get(c.silk_id)
        if s is None or s.id in seen:
            continue

        if c.type == "silk_over_pad":
            p = obs_by_id.get(c.other_id)
            if p:
                prop = _push_away(s, p.bbox, inv, silk_all, seen, pending)
                if prop:
                    proposals.append(prop)
                    continue

        elif c.type == "silk_over_via":
            v = obs_by_id.get(c.other_id)
            if v:
                prop = _push_away(s, v.bbox, inv, silk_all, seen, pending)
                if prop:
                    proposals.append(prop)
                    continue

        elif c.type == "silk_over_silk":
            other = silk_by_id.get(c.other_id)
            if other and s.kind == "designator":
                # 位号被压：把位号挪到所属器件正上方空白
                prop = _place_above_component(s, inv, silk_all, seen, pending)
                if prop:
                    proposals.append(prop)
                    continue
            # 独立文本互叠：沿两者中心连线推开
            if other:
                prop = _separate(s, other, inv, silk_all, seen, pending)
                if prop:
                    proposals.append(prop)
                    continue

        elif c.type == "silk_out_board":
            prop = _move_into_board(s, inv, silk_all, seen, pending)
            if prop:
                proposals.append(prop)
                continue
    return proposals


def _bbox_of(item) -> tuple:
    return item.bbox if not isinstance(item, SilkItem) else item.bbox


def _try_position(s: SilkItem, x: float, y: float, inv: PcbInventory,
                  silk_all: list[SilkItem], seen: set[str],
                  pending: list[tuple]) -> Optional[MoveProposal]:
    """试算把 s 移到 (x,y)（中心对齐原包围盒中心）后是否清白。"""
    w = s.bbox[2] - s.bbox[0]
    h = s.bbox[3] - s.bbox[1]
    cx, cy = (s.bbox[0] + s.bbox[2]) / 2, (s.bbox[1] + s.bbox[3]) / 2
    dx, dy = x - cx, y - cy
    nb = (s.bbox[0] + dx, s.bbox[1] + dy, s.bbox[2] + dx, s.bbox[3] + dy)
    if not (nb[0] >= inv.board_bbox[0] and nb[1] >= inv.board_bbox[1]
            and nb[2] <= inv.board_bbox[2] and nb[3] <= inv.board_bbox[3]):
        return None
    for o in inv.pads + inv.vias:
        if rect_overlap(shrink(nb, 1), o.bbox) > 25:
            return None
    for other in silk_all:
        if other.id == s.id or other.id in seen:
            continue
        if rect_overlap(shrink(nb, 2), shrink(other.bbox, 2)) > 25:
            return None
    # 提案互识：前面提案的目标位也算占用
    for pb in pending:
        if rect_overlap(shrink(nb, 2), shrink(pb, 2)) > 25:
            return None
    # 保持原锚点语义：编辑器 x,y 是文本锚点；用中心平移量近似
    pending.append(nb)
    return MoveProposal(silk_id=s.id, kind=s.kind, x=s.x + dx, y=s.y + dy,
                        rotation=None, reason="启发式推离")


def _push_away(s: SilkItem, obstacle: tuple, inv: PcbInventory,
               silk_all: list[SilkItem], seen: set[str],
               pending: list[tuple]) -> Optional[MoveProposal]:
    """沿 主轴方向把丝印推到障碍外侧 20mil。"""
    cx = (s.bbox[0] + s.bbox[2]) / 2
    cy = (s.bbox[1] + s.bbox[3]) / 2
    ox = (obstacle[0] + obstacle[2]) / 2
    oy = (obstacle[1] + obstacle[3]) / 2
    h = s.bbox[3] - s.bbox[1]
    w = s.bbox[2] - s.bbox[0]
    # 垂直推开优先（上 / 下），其次左右
    candidates = [
        (cx, obstacle[3] + h / 2 + 20),   # 障碍上方
        (cx, obstacle[1] - h / 2 - 20),   # 障碍下方
        (obstacle[2] + w / 2 + 20, cy),   # 障碍右侧
        (obstacle[0] - w / 2 - 20, cy),   # 障碍左侧
    ]
    for x, y in candidates:
        prop = _try_position(s, x, y, inv, silk_all, seen, pending)
        if prop:
            seen.add(s.id)
            return prop
    # 密集板兜底：四方向都放不下时，在附近做有界网格搜索（由近到远）。
    prop = _search_nearby(s, inv, silk_all, seen, pending)
    if prop:
        seen.add(s.id)
        return prop
    return None


def _separate(s: SilkItem, other: SilkItem, inv: PcbInventory,
              silk_all: list[SilkItem], seen: set[str],
              pending: list[tuple]) -> Optional[MoveProposal]:
    cx = (s.bbox[0] + s.bbox[2]) / 2
    cy = (s.bbox[1] + s.bbox[3]) / 2
    ox = (other.bbox[0] + other.bbox[2]) / 2
    oy = (other.bbox[1] + other.bbox[3]) / 2
    h = s.bbox[3] - s.bbox[1]
    w = s.bbox[2] - s.bbox[0]
    oh = other.bbox[3] - other.bbox[1]
    candidates = [
        (cx, oy + oh / 2 + h / 2 + 20),
        (cx, oy - oh / 2 - h / 2 - 20),
        (ox + w, cy),
        (ox - w, cy),
    ]
    for x, y in candidates:
        prop = _try_position(s, x, y, inv, silk_all, seen, pending)
        if prop:
            seen.add(s.id)
            return prop
    prop = _search_nearby(s, inv, silk_all, seen, pending)
    if prop:
        seen.add(s.id)
        return prop
    return None


def _search_nearby(s: SilkItem, inv: PcbInventory,
                   silk_all: list[SilkItem], seen: set[str],
                   pending: list[tuple],
                   radius: float = 300.0, step: float = 10.0) -> Optional[MoveProposal]:
    """密集板兜底：以原包围盒中心为起点，由近到远做有界网格搜索。

    真实板（如 RP2040/Pico 兼容板）的排针标注常被焊盘与相邻丝印夹死，
    四方向推开候选全部命中占用；此时在 ±radius mil 内找一个最近的清白
    落点，避免整轮停滞。搜索按 |dx|+|dy| 排序，优先小位移。
    """
    cx = (s.bbox[0] + s.bbox[2]) / 2
    cy = (s.bbox[1] + s.bbox[3]) / 2
    n = int(radius // step)
    offsets = [(i * step, j * step)
               for i in range(-n, n + 1) for j in range(-n, n + 1)
               if i or j]
    offsets.sort(key=lambda t: (abs(t[0]) + abs(t[1]),
                                abs(t[1]), abs(t[0])))
    for dx, dy in offsets:
        prop = _try_position(s, cx + dx, cy + dy, inv, silk_all, seen, pending)
        if prop:
            return prop
    # 10mil 网格无解时，在 ±80mil 内用 5mil 细网再试一次
    n2 = int(80 // 5)
    fine = [(i * 5, j * 5) for i in range(-n2, n2 + 1) for j in range(-n2, n2 + 1)
            if i or j]
    fine.sort(key=lambda t: (abs(t[0]) + abs(t[1]), abs(t[1]), abs(t[0])))
    for dx, dy in fine:
        prop = _try_position(s, cx + dx, cy + dy, inv, silk_all, seen, pending)
        if prop:
            return prop
    return None


def _place_above_component(s: SilkItem, inv: PcbInventory,
                           silk_all: list[SilkItem], seen: set[str],
                           pending: list[tuple]) -> Optional[MoveProposal]:
    comp = next((c for c in inv.components if c["id"] == s.parent), None)
    if comp:
        h = s.bbox[3] - s.bbox[1]
        w = s.bbox[2] - s.bbox[0]
        # 器件包围盒近似（±80mil），位号放其上方
        cx, top = comp["x"], comp["y"] + 80
        candidates = [(cx, top + h / 2 + 15), (cx - w, comp["y"]), (cx + w, comp["y"])]
        for x, y in candidates:
            prop = _try_position(s, x, y, inv, silk_all, seen, pending)
            if prop:
                seen.add(s.id)
                return prop
    return None


def _move_into_board(s: SilkItem, inv: PcbInventory,
                     silk_all: list[SilkItem], seen: set[str],
                     pending: list[tuple]) -> Optional[MoveProposal]:
    """越界丝印：钳位到板内边缘。"""
    w = s.bbox[2] - s.bbox[0]
    h = s.bbox[3] - s.bbox[1]
    cx = (s.bbox[0] + s.bbox[2]) / 2
    cy = (s.bbox[1] + s.bbox[3]) / 2
    nx = min(max(cx, inv.board_bbox[0] + w / 2 + 10), inv.board_bbox[2] - w / 2 - 10)
    ny = min(max(cy, inv.board_bbox[1] + h / 2 + 10), inv.board_bbox[3] - h / 2 - 10)
    dx, dy = nx - cx, ny - cy
    if abs(dx) < 1e-6 and abs(dy) < 1e-6:
        return None
    seen.add(s.id)
    return MoveProposal(silk_id=s.id, kind=s.kind, x=s.x + dx, y=s.y + dy,
                        rotation=None, reason="钳位回板内")


# --------------------------------------------------------------------- #
# 提案序列化（workflow / header_annotator 共用）
# --------------------------------------------------------------------- #
def serialize_proposals(props: list[MoveProposal]) -> list[dict]:
    """MoveProposal → apply_silk_changes.js 的 changes 参数（None=不改该项）。"""
    return [{"id": p.silk_id, "kind": p.kind,
             "x": None if p.x is None else round(p.x, 2),
             "y": None if p.y is None else round(p.y, 2),
             "rotation": None if p.rotation is None else round(p.rotation, 2)}
            for p in props]


# --------------------------------------------------------------------- #
# 朝向规范化提案（polish-pass）
# --------------------------------------------------------------------- #
def normalization_proposals(findings: list[dict],
                            inv: PcbInventory | None = None) -> list[MoveProposal]:
    """把 orientation_findings 转成朝向规范化提案。

    纯 180° 翻转（如 -90°→90°）时，编辑器绕文本锚点旋转会把包围盒中心
    甩到锚点另一侧，实测会凭空压到焊盘/过孔并触发回滚。传入 inv 时，
    对 180° 翻转同步补偿 x/y，让包围盒中心保持原位，只改朝向不改占位。
    """
    silk_by_id = {s.id: s for s in inv.all_silks} if inv is not None else {}
    out: list[MoveProposal] = []
    for f in findings:
        x = y = None
        s = silk_by_id.get(f["silk_id"])
        if s is not None:
            delta = (float(f["suggested_rotation"]) - float(f["rotation"])) % 360.0
            if abs(delta - 180.0) < 1e-6:
                cx = (s.bbox[0] + s.bbox[2]) / 2
                cy = (s.bbox[1] + s.bbox[3]) / 2
                # 绕锚点旋转 180° 后中心变为 2a-c；令新锚点 = 2c-a 抵消
                x = round(2 * cx - s.x, 2)
                y = round(2 * cy - s.y, 2)
        out.append(MoveProposal(
            silk_id=f["silk_id"], kind=f.get("kind", "string"),
            x=x, y=y, rotation=f["suggested_rotation"],
            reason=f"朝向规范化: {f.get('reason', '')}"))
    return out


# --------------------------------------------------------------------- #
# VLM 建议 → MoveProposal
# --------------------------------------------------------------------- #
def vlm_proposals(review: dict, inv: PcbInventory) -> list[MoveProposal]:
    """把 VLM 审查 JSON 转成 MoveProposal（仅采纳 verdict=conflict 的项）。"""
    silk_by_id = {s.id: s for s in inv.all_silks}
    out: list[MoveProposal] = []
    for item in review.get("items", []):
        if item.get("verdict") != "conflict":
            continue
        sug = item.get("suggestion") or {}
        sid = sug.get("silk_id")
        if sid not in silk_by_id:
            continue
        s = silk_by_id[sid]
        out.append(MoveProposal(
            silk_id=sid, kind=s.kind,
            x=s.x + float(sug.get("dx_mil") or 0),
            y=s.y + float(sug.get("dy_mil") or 0),
            rotation=sug.get("rotation"),
            reason=f"VLM: {item.get('reason', '')}",
        ))
    return out
