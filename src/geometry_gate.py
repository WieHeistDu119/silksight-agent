"""SilkSight-Agent · geometry_gate.py

确定性硬几何门禁：检测 4 类丝印硬冲突，输出结构化冲突列表与统计。

4 类冲突（坐标单位 mil，来源均为编辑器实测的图元包围盒）：
  1. silk_over_pad   丝印压焊盘
  2. silk_over_via   丝印压过孔
  3. silk_over_silk  丝印互叠（含位号与独立文本）
  4. silk_out_board  丝印越出板框

几何口径：
- 一切以编辑器返回的图元包围盒（IPCB_PrimitiveBBox）为准，不自算文字宽度。
- 相交判定用矩形相交面积（mil²），小于 min_overlap_area 视为擦边噪声。
- 越出板框用板框包围盒 + tolerance（板框折线线宽的一半默认忽略）。
"""
from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import Any, Iterable, Optional


# --------------------------------------------------------------------- #
# 数据结构
# --------------------------------------------------------------------- #
@dataclass
class SilkItem:
    """一个可移动的丝印元素（独立文本或位号属性）。"""
    id: str
    kind: str            # "string" | "designator"
    text: str
    x: float
    y: float
    rotation: float
    layer: int
    font_size: float = 0.0
    parent: Optional[str] = None       # 位号所属器件 id
    designator: Optional[str] = None   # 位号文本
    bbox: tuple = (0.0, 0.0, 0.0, 0.0)  # (minX, minY, maxX, maxY)
    lock: bool = False

    @property
    def label(self) -> str:
        return self.designator or self.text.replace("\n", " ")[:24]


@dataclass
class Obstacle:
    """静态障碍（焊盘/过孔）。"""
    id: str
    kind: str           # "pad" | "via"
    x: float
    y: float
    net: str = ""
    pad_number: str = ""
    parent_component: Optional[str] = None
    layer: int = 0       # 1=顶层铜, 2=底层铜, 12=多层(通孔)，0=未知
    bbox: tuple = (0.0, 0.0, 0.0, 0.0)


@dataclass
class Conflict:
    type: str            # silk_over_pad | silk_over_via | silk_over_silk | silk_out_board
    silk_id: str
    silk_label: str
    other_id: str        # 对方图元 id（板框时为 outline id）
    overlap_area: float = 0.0
    detail: str = ""
    severity: int = 1    # 1=轻微 2=中等 3=严重


@dataclass
class PcbInventory:
    """一次读取得到的 PCB 全量几何快照。"""
    silk_strings: list[SilkItem] = field(default_factory=list)
    silk_designators: list[SilkItem] = field(default_factory=list)
    pads: list[Obstacle] = field(default_factory=list)
    vias: list[Obstacle] = field(default_factory=list)
    components: list[dict] = field(default_factory=list)
    board_outline_id: str = ""
    board_polygon: Any = None
    board_bbox: tuple = (0.0, 0.0, 0.0, 0.0)

    @property
    def all_silks(self) -> list[SilkItem]:
        return self.silk_designators + self.silk_strings


# --------------------------------------------------------------------- #
# inventory 解析
# --------------------------------------------------------------------- #
def parse_inventory(raw: dict[str, Any]) -> PcbInventory:
    """把 fetch_inventory.js 的返回解析为 PcbInventory。"""
    inv = PcbInventory()
    for s in raw.get("silkStrings", []):
        inv.silk_strings.append(SilkItem(
            id=s["id"], kind="string", text=s.get("text", ""),
            x=s["x"], y=s["y"], rotation=_norm_rot(s.get("rotation", 0)),
            layer=s.get("layer", 3), font_size=s.get("fontSize", 0),
            bbox=_bbox(s.get("bbox")), lock=bool(s.get("lock")),
        ))
    for s in raw.get("silkDesignators", []):
        inv.silk_designators.append(SilkItem(
            id=s["id"], kind="designator", text=s.get("value", ""),
            x=s["x"], y=s["y"], rotation=_norm_rot(s.get("rotation", 0)),
            layer=s.get("layer", 3), font_size=s.get("fontSize", 0),
            parent=s.get("parent"), designator=s.get("value"),
            bbox=_bbox(s.get("bbox")), lock=bool(s.get("lock")),
        ))
    # 器件 id → 位号 反查表（供焊盘归属）
    comp_desig = {c["id"]: c.get("designator") for c in raw.get("components", [])}
    for p in raw.get("pads", []):
        # 焊盘 id 形如 "<组件id>e14"（同层前缀），据前缀归属器件
        parent = _pad_parent(p["id"], comp_desig)
        inv.pads.append(Obstacle(
            id=p["id"], kind="pad", x=p["x"], y=p["y"],
            net=p.get("net", ""), pad_number=p.get("padNumber", ""),
            parent_component=parent, layer=int(p.get("layer") or 0),
            bbox=_bbox(p.get("bbox")),
        ))
    for v in raw.get("vias", []):
        inv.vias.append(Obstacle(
            id=v["id"], kind="via", x=v["x"], y=v["y"], layer=12,
            net=v.get("net", ""), bbox=_bbox(v.get("bbox")),
        ))
    inv.components = raw.get("components", [])
    outline = raw.get("boardOutline") or {}
    inv.board_outline_id = outline.get("id", "")
    inv.board_polygon = outline.get("polygon")
    bb = outline.get("bbox") or {}
    inv.board_bbox = (bb.get("minX", 0), bb.get("minY", 0),
                      bb.get("maxX", 0), bb.get("maxY", 0))
    return inv


def _pad_parent(pad_id: str, comp_desig: dict[str, str]) -> Optional[str]:
    # 焊盘 id 前缀匹配器件 id（器件 id 较短时优先最长匹配）
    best = None
    for cid in comp_desig:
        if pad_id.startswith(cid) and (best is None or len(cid) > len(best)):
            best = cid
    return best


def _bbox(b: Any) -> tuple:
    if not b:
        return (0.0, 0.0, 0.0, 0.0)
    return (float(b["minX"]), float(b["minY"]),
            float(b["maxX"]), float(b["maxY"]))


def _norm_rot(r: float) -> float:
    """角度归一化到 (-180, 180]。"""
    r = float(r) % 360.0
    if r > 180.0:
        r -= 360.0
    return r


# --------------------------------------------------------------------- #
# 几何工具
# --------------------------------------------------------------------- #
def rect_overlap(a: tuple, b: tuple) -> float:
    """两包围盒相交面积（mil²），不相交返回 0。"""
    w = min(a[2], b[2]) - max(a[0], b[0])
    h = min(a[3], b[3]) - max(a[1], b[1])
    if w <= 0 or h <= 0:
        return 0.0
    return w * h


def rect_inside(a: tuple, box: tuple, tol: float = 0.0) -> bool:
    """a 是否完全在 box 内（容差 tol）。"""
    return (a[0] >= box[0] - tol and a[1] >= box[1] - tol
            and a[2] <= box[2] + tol and a[3] <= box[3] + tol)


def expand(r: tuple, m: float) -> tuple:
    return (r[0] - m, r[1] - m, r[2] + m, r[3] + m)


def shrink(r: tuple, m: float) -> tuple:
    return (r[0] + m, r[1] + m, r[2] - m, r[3] - m)


# --------------------------------------------------------------------- #
# 门禁检测
# --------------------------------------------------------------------- #
def _layers_compatible(silk_layer: int, obstacle_layer: int) -> bool:
    """丝印与障碍的层别判定：只有同一面（或通孔/未知层）才可能物理冲突。

    嘉立创 EDA 层号：1=顶层铜，2=底层铜，3=顶层丝印，4=底层丝印，
    12=多层（通孔焊盘/过孔）。底层丝印压顶层 SMD 焊盘只是 2D 视图里的
    跨面投影，实物不在同一面，不算硬冲突；顶层丝印压底层焊盘同理。
    """
    if obstacle_layer in (0, 12):
        return True
    if silk_layer == 3:
        return obstacle_layer == 1
    if silk_layer == 4:
        return obstacle_layer == 2
    return True


def check_conflicts(inv: PcbInventory,
                    min_overlap_area: float = 25.0,
                    board_tol: float = 1.0,
                    annotation_outside_margin: float = 100.0,
                    ) -> tuple[list[Conflict], dict]:
    """跑 4 类硬门禁。返回 (冲突列表, 统计)。

    annotation_outside_margin：独立注释文本（kind=string）整体在板框外且距板框
    超过该 margin(mil) 时，视为"有意放在板外的说明文字"，不记入硬冲突
    （设计意图明确；位号 designator 永远视为冲突）。设为 0 可全部记为冲突。
    """
    conflicts: list[Conflict] = []
    silks = [s for s in inv.all_silks if not s.lock]

    # 1. 丝印压焊盘
    for s in silks:
        for p in inv.pads:
            if not _layers_compatible(s.layer, p.layer):
                continue
            area = rect_overlap(shrink(s.bbox, 1), p.bbox)
            if area > min_overlap_area:
                conflicts.append(Conflict(
                    type="silk_over_pad", silk_id=s.id, silk_label=s.label,
                    other_id=p.id, overlap_area=round(area, 1),
                    detail=f"位号/文本『{s.label}』压住焊盘 {p.id}"
                           f"（{p.pad_number or '-'}@{p.net or '-'}，器件 {p.parent_component or '?'}）",
                    severity=3,
                ))

    # 2. 丝印压过孔
    for s in silks:
        for v in inv.vias:
            area = rect_overlap(shrink(s.bbox, 1), v.bbox)
            if area > min_overlap_area:
                conflicts.append(Conflict(
                    type="silk_over_via", silk_id=s.id, silk_label=s.label,
                    other_id=v.id, overlap_area=round(area, 1),
                    detail=f"丝印『{s.label}』压住过孔 {v.id}（net {v.net or '-'}）",
                    severity=2,
                ))

    # 3. 丝印互叠
    for i in range(len(silks)):
        for j in range(i + 1, len(silks)):
            a, b = silks[i], silks[j]
            if a.layer and b.layer and a.layer != b.layer:
                continue
            area = rect_overlap(shrink(a.bbox, 2), shrink(b.bbox, 2))
            if area > min_overlap_area:
                conflicts.append(Conflict(
                    type="silk_over_silk", silk_id=a.id, silk_label=a.label,
                    other_id=b.id, overlap_area=round(area, 1),
                    detail=f"丝印『{a.label}』与『{b.label}』互叠 {area:.0f} mil²",
                    severity=2,
                ))

    # 4. 越出板框
    for s in silks:
        if rect_inside(s.bbox, inv.board_bbox, tol=board_tol):
            continue
        # 独立注释文本整体远离板框 → 降级为 info（不计硬冲突）
        if (annotation_outside_margin > 0 and s.kind == "string"
                and not rect_overlap(s.bbox,
                                     expand(inv.board_bbox, annotation_outside_margin))):
            continue
        conflicts.append(Conflict(
                type="silk_out_board", silk_id=s.id, silk_label=s.label,
                other_id=inv.board_outline_id, overlap_area=0.0,
                detail=f"丝印『{s.label}』越出板框 "
                       f"(silk=({s.bbox[0]:.0f},{s.bbox[1]:.0f})~({s.bbox[2]:.0f},{s.bbox[3]:.0f}), "
                       f"board=({inv.board_bbox[0]:.0f},{inv.board_bbox[1]:.0f})~"
                       f"({inv.board_bbox[2]:.0f},{inv.board_bbox[3]:.0f}))",
                severity=1,
            ))

    stats = {
        "silk_total": len(inv.all_silks),
        "silk_strings": len(inv.silk_strings),
        "silk_designators": len(inv.silk_designators),
        "pads": len(inv.pads),
        "vias": len(inv.vias),
        "components": len(inv.components),
        "conflicts_total": len(conflicts),
        "conflicts_by_type": {},
    }
    for c in conflicts:
        stats["conflicts_by_type"][c.type] = stats["conflicts_by_type"].get(c.type, 0) + 1
    return conflicts, stats


def conflicts_score(conflicts: Iterable[Conflict]) -> float:
    """冲突总分：类别严重度 × 面积开方（面积越大越严重），用于优化前后的总评。"""
    sev = {"silk_over_pad": 3, "silk_over_via": 2, "silk_over_silk": 2, "silk_out_board": 1}
    return round(sum(sev.get(c.type, 1) * (c.overlap_area ** 0.5 if c.overlap_area > 0 else 1)
                     for c in conflicts), 1)


def conflicts_to_json(conflicts: list[Conflict]) -> list[dict]:
    return [asdict(c) for c in conflicts]


# --------------------------------------------------------------------- #
# 朝向规范化（不属硬冲突，供 polish-pass 精修轮使用）
# --------------------------------------------------------------------- #
def normalize_rotation(r: float) -> float:
    """把任意角度规范到 0°/90°（正读方向）。

    规则（按 r mod 180 的就近轴取整）：≤45° 取 0（含 180° 倒置、45° 平局）；
    45°~135° 取 90（含 270°/-90° 倒置、135° 平局）；>135° 取 0。
    """
    m = float(r) % 180.0
    if m <= 45.0:
        return 0.0
    if m <= 135.0:
        return 90.0
    return 0.0


def orientation_findings(inv: PcbInventory,
                         tol: float = 0.5) -> list[dict]:
    """检出不规范朝向（非 0°/90°，含倒置 180°/270° 与斜角 45°/135° 等）。

    返回 [{silk_id, kind, label, rotation, suggested_rotation, reason}]。
    这是可读性精修建议（polish-pass），不算硬冲突、不参与回滚判定。
    """
    findings: list[dict] = []
    for s in inv.all_silks:
        if s.lock:
            continue
        r = s.rotation % 360.0
        if abs(r) <= tol or abs(r - 90.0) <= tol:
            continue  # 0° 或 90°：已规范（-90/270 属倒置，另行规范为 90）
        findings.append({
            "silk_id": s.id,
            "kind": s.kind,
            "label": s.label,
            "rotation": s.rotation,
            "suggested_rotation": normalize_rotation(s.rotation),
            "reason": f"朝向 {s.rotation:g}° 不规范（应为 0°/90°）",
        })
    return findings
