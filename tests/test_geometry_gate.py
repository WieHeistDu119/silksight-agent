"""geometry_gate / checkpoint 单元测试（unittest 标准发现）。

运行方式：
  .venv/bin/python -m unittest discover -s tests -v
  .venv/bin/python tests/test_geometry_gate.py   # 兼容直接执行
"""
import sys
import unittest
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


class TestGeometryGate(unittest.TestCase):

    def test_four_conflict_types(self):
        inv = make_inventory()
        conflicts, stats = check_conflicts(inv)
        types = {c.type for c in conflicts}
        self.assertEqual(types, {"silk_over_pad", "silk_over_via",
                                 "silk_over_silk", "silk_out_board"})
        self.assertEqual(stats["silk_total"], 5)
        self.assertGreaterEqual(stats["conflicts_total"], 4)
        silk_pairs = [(c.silk_id, c.other_id) for c in conflicts
                      if c.type == "silk_over_silk"]
        self.assertIn(("e11", "e12"), silk_pairs + [(b, a) for a, b in silk_pairs])
        pad_conf = next(c for c in conflicts if c.type == "silk_over_pad")
        self.assertEqual(pad_conf.severity, 3)
        self.assertEqual(pad_conf.other_id, "pad1")

    def test_score_monotonic(self):
        conflicts, _ = check_conflicts(make_inventory())
        self.assertGreater(conflicts_score(conflicts[:-1]), 0)
        self.assertGreaterEqual(conflicts_score(conflicts),
                                conflicts_score(conflicts[:-1]))

    def test_clean_board(self):
        inv = PcbInventory()
        inv.board_bbox = (-5, -805, 1005, 5)
        inv.silk_designators.append(SilkItem(
            id="x1", kind="designator", text="C1", x=100, y=-100,
            rotation=0, layer=3, bbox=(80, -120, 120, -80)))
        conflicts, stats = check_conflicts(inv)
        self.assertEqual(stats["conflicts_total"], 0)
        self.assertEqual(conflicts_score(conflicts), 0)

    def test_rollback_decision(self):
        b_stats = {"conflicts_total": 5}
        a_better = {"conflicts_total": 3}
        a_same = {"conflicts_total": 5}
        a_worse = {"conflicts_total": 7}
        c5 = [Conflict(type="silk_over_pad", silk_id="a",
                       silk_label="A", other_id="p")]
        c7 = c5 + c5 + c5
        ok, _ = Checkpoint.should_rollback(b_stats, a_better, c5, [])
        self.assertFalse(ok)
        ok, _ = Checkpoint.should_rollback(b_stats, a_same, c5, c5)
        self.assertFalse(ok)
        ok, why = Checkpoint.should_rollback(b_stats, a_worse, c5, c7)
        self.assertTrue(ok)
        self.assertIn("上升", why)

    def test_parse_inventory_shapes(self):
        raw = {
            "boardOutline": {"id": "OUT", "polygon": ["R", 0, 0, 100, -50, 0, 0],
                             "bbox": {"minX": -5, "minY": -55, "maxX": 105, "maxY": 5}},
            "silkStrings": [{"id": "s1", "layer": 3, "x": 10, "y": -10, "text": "A",
                             "fontSize": 60, "rotation": 720,
                             "bbox": {"minX": 5, "minY": -15, "maxX": 15, "maxY": -5}}],
            "silkDesignators": [{"id": "c1-e1", "parent": "c1", "layer": 3, "x": 20, "y": -20,
                                 "value": "R2", "fontSize": 60, "rotation": 1080,
                                 "bbox": {"minX": 15, "minY": -25, "maxX": 25, "maxY": -15}}],
            "pads": [{"id": "c1e2", "layer": 12, "x": 20, "y": -20, "padNumber": "1",
                      "net": "N1", "rotation": 0, "pad": ["ELLIPSE", 40], "hole": [],
                      "bbox": {"minX": 0, "minY": -40, "maxX": 40, "maxY": 0}}],
            "vias": [], "components": [{"id": "c1", "x": 20, "y": -20, "designator": "R2"}],
        }
        inv = parse_inventory(raw)
        self.assertEqual(inv.silk_strings[0].rotation, 0)       # 720 % 360
        self.assertEqual(inv.silk_designators[0].rotation, 0)   # 1080 % 360
        self.assertEqual(inv.silk_designators[0].parent, "c1")
        self.assertEqual(inv.pads[0].parent_component, "c1")    # 前缀归属
        self.assertEqual(inv.board_bbox, (-5.0, -55.0, 105.0, 5.0))

    def test_rect_helpers(self):
        self.assertTrue(rect_inside((10, -10, 20, -20), (0, -100, 100, 0)))
        self.assertFalse(rect_inside((10, -10, 200, -20), (0, -100, 100, 0)))
        self.assertEqual(rect_overlap((0, 0, 10, 10), (5, 5, 15, 15)), 25.0)
        self.assertEqual(rect_overlap((0, 0, 10, 10), (10, 0, 20, 10)), 0.0)

    def test_annotation_outside_exempt(self):
        """远离板框的独立注释文本不计硬冲突（第一阶段 e2e 的教训）。"""
        inv = PcbInventory()
        inv.board_bbox = (0, -1000, 1000, 0)
        inv.silk_strings.append(SilkItem(
            id="note1", kind="string", text="敷铜说明…",
            x=3000, y=3000, rotation=0, layer=3,
            bbox=(2500, 2500, 3500, 3500)))
        conflicts, stats = check_conflicts(inv)
        self.assertEqual(stats["conflicts_total"], 0)
        conflicts0, stats0 = check_conflicts(inv, annotation_outside_margin=0)
        self.assertEqual(stats0["conflicts_total"], 1)   # 关闭豁免则计冲突


if __name__ == "__main__":
    unittest.main(verbosity=2)
