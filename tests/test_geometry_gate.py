"""geometry_gate 单元测试：用合成几何验证 4 类冲突检测与回滚判定。"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.geometry_gate import (  # noqa: E402
    PcbInventory, SilkItem, Obstacle, Conflict,
    check_conflicts, conflicts_score, parse_inventory, rect_inside, rect_overlap,
)
from src.checkpoint import Checkpoint  # noqa: E402


def make_inventory() -> PcbInventory:
    inv = PcbInventory()
    inv.board_outline_id = "OUT"
    inv.board_polygon = {"polygon": ["R", 0, 0, 1000, -800, 0, 0]}
    inv.board_bbox = (-5, -805, 1005, 5)
    # 位号 R1 在 (200,-200)，bbox 压住焊盘 pad1
    inv.silk_designators.append(SilkItem(
        id="e1-e18", kind="designator", text="R1",
        x=200, y=-200, rotation=0, layer=3, font_size=60,
        parent="e1", designator="R1", bbox=(170, -230, 230, -170)))
    # 独立文本 "GND" 压住过孔 via1
    inv.silk_strings.append(SilkItem(
        id="e10", kind="string", text="GND",
        x=700, y=-500, rotation=0, layer=3, font_size=80,
        bbox=(640, -540, 760, -460)))
    # 两个互叠的丝印
    inv.silk_strings.append(SilkItem(
        id="e11", kind="string", text="AAA",
        x=500, y=-600, rotation=0, layer=3, font_size=80,
        bbox=(460, -640, 580, -560)))
    inv.silk_strings.append(SilkItem(
        id="e12", kind="string", text="BBB",
        x=560, y=-620, rotation=0, layer=3, font_size=80,
        bbox=(520, -660, 640, -580)))
    # 越出板框的丝印
    inv.silk_strings.append(SilkItem(
        id="e13", kind="string", text="OUTSIDE",
        x=1200, y=-400, rotation=0, layer=3, font_size=80,
        bbox=(1100, -440, 1300, -360)))
    # 焊盘 / 过孔
    inv.pads.append(Obstacle(id="pad1", kind="pad", x=200, y=-200,
                             net="VCC", pad_number="1", parent_component="e1",
                             bbox=(180, -220, 220, -180)))
    inv.vias.append(Obstacle(id="via1", kind="via", x=700, y=-500,
                             net="GND", bbox=(690, -510, 710, -490)))
    inv.components = [{"id": "e1", "x": 200, "y": -250, "designator": "R1"}]
    return inv


def test_four_conflict_types():
    inv = make_inventory()
    conflicts, stats = check_conflicts(inv)
    types = {c.type for c in conflicts}
    assert types == {"silk_over_pad", "silk_over_via", "silk_over_silk", "silk_out_board"}, types
    assert stats["silk_total"] == 5
    assert stats["conflicts_total"] >= 4
    # 丝印互叠至少检出 e11/e12 一对
    silk_pairs = [(c.silk_id, c.other_id) for c in conflicts if c.type == "silk_over_silk"]
    assert ("e11", "e12") in silk_pairs or ("e12", "e11") in silk_pairs
    # 严重度排序：压焊盘最重
    pad_conf = next(c for c in conflicts if c.type == "silk_over_pad")
    assert pad_conf.severity == 3 and pad_conf.other_id == "pad1"


def test_score_monotonic():
    inv = make_inventory()
    conflicts, stats = check_conflicts(inv)
    s_all = conflicts_score(conflicts)
    s_part = conflicts_score(conflicts[:-1])
    assert s_all >= s_part > 0


def test_clean_board():
    inv = PcbInventory()
    inv.board_bbox = (-5, -805, 1005, 5)
    inv.silk_designators.append(SilkItem(
        id="x1", kind="designator", text="C1", x=100, y=-100,
        rotation=0, layer=3, bbox=(80, -120, 120, -80)))
    conflicts, stats = check_conflicts(inv)
    assert stats["conflicts_total"] == 0
    assert conflicts_score(conflicts) == 0


def test_rollback_decision():
    b_stats = {"conflicts_total": 5}
    a_better = {"conflicts_total": 3}
    a_same = {"conflicts_total": 5}
    a_worse = {"conflicts_total": 7}
    c5 = [Conflict(type="silk_over_pad", silk_id="a", silk_label="A", other_id="p")]
    c7 = c5 + c5 + c5
    ok, why = Checkpoint.should_rollback(b_stats, a_better, c5, [])
    assert not ok
    ok, why = Checkpoint.should_rollback(b_stats, a_same, c5, c5)
    assert not ok
    ok, why = Checkpoint.should_rollback(b_stats, a_worse, c5, c7)
    assert ok and "上升" in why


def test_parse_inventory_shapes():
    raw = {
        "boardOutline": {"id": "OUT", "polygon": ["R", 0, 0, 100, -50, 0, 0],
                          "bbox": {"minX": -5, "minY": -55, "maxX": 105, "maxY": 5}},
        "silkStrings": [{"id": "s1", "layer": 3, "x": 10, "y": -10, "text": "A",
                          "fontSize": 60, "rotation": 720, "bbox": {"minX": 5, "minY": -15, "maxX": 15, "maxY": -5}}],
        "silkDesignators": [{"id": "c1-e1", "parent": "c1", "layer": 3, "x": 20, "y": -20,
                              "value": "R2", "fontSize": 60, "rotation": 1080,
                              "bbox": {"minX": 15, "minY": -25, "maxX": 25, "maxY": -15}}],
        "pads": [{"id": "c1e2", "layer": 12, "x": 20, "y": -20, "padNumber": "1",
                   "net": "N1", "rotation": 0, "pad": ["ELLIPSE", 40], "hole": [],
                   "bbox": {"minX": 0, "minY": -40, "maxX": 40, "maxY": 0}}],
        "vias": [], "components": [{"id": "c1", "x": 20, "y": -20, "designator": "R2"}],
    }
    inv = parse_inventory(raw)
    assert inv.silk_strings[0].rotation == 0          # 720 % 360 → 0
    assert inv.silk_designators[0].rotation == 0      # 1080 % 360 → 0
    assert inv.silk_designators[0].parent == "c1"
    assert inv.pads[0].parent_component == "c1"       # 前缀归属
    assert inv.board_bbox == (-5.0, -55.0, 105.0, 5.0)


def test_rect_helpers():
    assert rect_inside((10, -10, 20, -20), (0, -100, 100, 0))
    assert not rect_inside((10, -10, 200, -20), (0, -100, 100, 0))
    assert rect_overlap((0, 0, 10, 10), (5, 5, 15, 15)) == 25.0
    assert rect_overlap((0, 0, 10, 10), (10, 0, 20, 10)) == 0.0


if __name__ == "__main__":
    for fn in [test_four_conflict_types, test_score_monotonic, test_clean_board,
               test_rollback_decision, test_parse_inventory_shapes, test_rect_helpers]:
        fn()
        print(f"PASS {fn.__name__}")
    print("全部通过")
