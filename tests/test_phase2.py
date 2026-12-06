"""第二阶段特性单元测试：朝向规范化 / 功能丝印规划 / 提案序列化 / 报告段。

运行：.venv/bin/python -m unittest discover -s tests -v
"""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.adjuster import MoveProposal, normalization_proposals, serialize_proposals
from src.geometry_gate import (PcbInventory, Obstacle, SilkItem,
                               normalize_rotation, orientation_findings)
from src.header_annotator import plan_annotations
from src.report import CropRow, generate_report, extract_img_refs


def _mk_silk(i, kind, label, rot):
    return SilkItem(id=f"e{i}", kind=kind, text=label, x=0, y=0,
                    rotation=rot, layer=3, designator=label)


class TestOrientation(unittest.TestCase):

    def test_normalize_rotation_table(self):
        cases = {0: 0, 90: 90, 180: 0, 270: 90, -90: 90, 45: 0, 135: 90,
                 1080: 0, 315: 90, 225: 0, 30: 0, 60: 90, 150: 0,
                 46: 90, 134: 90, 136: 0}
        for r, want in cases.items():
            self.assertEqual(normalize_rotation(r), want, f"rotation {r}")

    def test_orientation_findings(self):
        inv = PcbInventory()
        for i, (kind, label, rot) in enumerate([
                ("designator", "R1", 0), ("designator", "R2", 180),
                ("designator", "C1", 270), ("designator", "C2", 45),
                ("designator", "D1", 1080), ("string", "GND", -90),
                ("designator", "OK1", 90), ("designator", "OK2", 0)]):
            inv.all_silks  # noqa: B018
            (inv.silk_designators if kind == "designator"
             else inv.silk_strings).append(_mk_silk(i, kind, label, rot))
        got = {(f["label"], f["suggested_rotation"])
               for f in orientation_findings(inv)}
        self.assertEqual(got, {("R2", 0.0), ("C1", 90.0),
                               ("C2", 0.0), ("GND", 90.0)})
        props = normalization_proposals(orientation_findings(inv))
        self.assertTrue(all(p.x is None and p.rotation is not None
                            for p in props))


class TestHeaderPlanning(unittest.TestCase):

    @staticmethod
    def _column_board():
        inv = PcbInventory()
        inv.components = [{"id": "e70", "x": 500, "y": -550, "designator": "P1"}]
        for i, net in enumerate(["VCC_IN", "GND", "VO1", "VO2"]):
            y = -400 - i * 100
            inv.pads.append(Obstacle(id=f"e70e{i+1}", kind="pad", x=500, y=y,
                                     net=net, pad_number=str(i + 1),
                                     parent_component="e70",
                                     bbox=(480, y - 20, 520, y + 20)))
        return inv

    def test_only_connectors_annotated(self):
        inv = self._column_board()
        # IC 与电阻的焊盘有真实网络名，但不是接插件 → 不标注
        inv.components += [{"id": "e71", "x": 1500, "y": -550, "designator": "U1"},
                           {"id": "e72", "x": 1800, "y": -550, "designator": "R9"}]
        inv.pads.append(Obstacle(id="e71e1", kind="pad", x=1500, y=-500,
                                 net="VCC_IN", pad_number="1",
                                 parent_component="e71",
                                 bbox=(1480, -520, 1520, -480)))
        inv.pads.append(Obstacle(id="e72e1", kind="pad", x=1800, y=-500,
                                 net="SIG", pad_number="1",
                                 parent_component="e72",
                                 bbox=(1780, -520, 1820, -480)))
        plans = plan_annotations(inv)
        self.assertEqual({p.component_desig for p in plans}, {"P1"})
        self.assertEqual(len(plans), 4)

    def test_column_layout_no_overlap(self):
        plans = plan_annotations(self._column_board())
        self.assertEqual(len({p.x for p in plans}), 1)          # 同一列 x 一致
        ys = sorted(p.y for p in plans)
        self.assertEqual(len({y // 100 for y in ys}), 4)        # 逐焊盘错开

    def test_row_layout_away_from_body(self):
        inv = PcbInventory()
        inv.components = [{"id": "e80", "x": 700, "y": -300, "designator": "J1"}]
        for i, net in enumerate(["VCC", "GND", "SIG"]):   # 器件在焊盘上方
            x = 600 + i * 100
            inv.pads.append(Obstacle(id=f"e80e{i+1}", kind="pad", x=x, y=-400,
                                     net=net, pad_number=str(i + 1),
                                     parent_component="e80",
                                     bbox=(x - 20, -420, x + 20, -380)))
        plans = plan_annotations(inv)
        self.assertTrue(all(p.y < -420 for p in plans))   # 文本在焊盘下方（远离本体）
        self.assertEqual(len({p.y for p in plans}), 1)

    def test_header_H_prefix_and_dedup_before_limit(self):
        """真实板排针常用 H 位号；2×20P 重复焊盘不应占满 8 条限额。"""
        inv = PcbInventory()
        inv.board_bbox = (0, -2000, 2000, 0)
        inv.components = [{"id": "eH", "x": 100, "y": -1000, "designator": "H1"}]
        # 9 个不同的网络；前 8 个附近已有同文本丝印，第 9 个才是缺的
        for i in range(9):
            y = -300 - i * 100
            net = f"NEWNET{i}" if i == 8 else f"NET{i}"
            # 每个引脚两块焊盘（通孔排针的上下层重复），验证按网络去重
            for k in range(2):
                inv.pads.append(Obstacle(
                    id=f"eHe{i+1}_{k}", kind="pad", x=200 + k * 30, y=y,
                    net=net, pad_number=str(i + 1), parent_component="eH",
                    bbox=(180 + k * 30, y - 20, 220 + k * 30, y + 20)))
            if i < 8:
                inv.silk_strings.append(SilkItem(
                    id=f"old{i}", kind="string", text=net, x=260, y=y,
                    rotation=0, layer=3, bbox=(250, y - 15, 300, y + 15)))
        plans = plan_annotations(inv)
        self.assertIn("NEWNET8", [p.text for p in plans])
        self.assertEqual(len({p.text for p in plans}), len(plans))
        self.assertTrue(all(p.component_desig == "H1" for p in plans))

    def test_internal_net_filtered(self):
        inv = PcbInventory()
        inv.components = [{"id": "e90", "x": 500, "y": -550, "designator": "P9"}]
        inv.pads.append(Obstacle(id="e90e1", kind="pad", x=500, y=-400,
                                 net="$1N13796", pad_number="1",
                                 parent_component="e90",
                                 bbox=(480, -420, 520, -380)))
        inv.pads.append(Obstacle(id="e90e2", kind="pad", x=500, y=-500,
                                 net="", pad_number="2",
                                 parent_component="e90",
                                 bbox=(480, -520, 520, -480)))
        self.assertEqual(plan_annotations(inv), [])

    def test_same_net_dedup_within_component(self):
        """同一排针两脚均 GND、两脚均 VO1 → 各只标注一次，不出现 GND GND。"""
        inv = self._column_board()
        inv.pads[1].net = "GND"    # e70e2（原 GND，保持）
        inv.pads[2].net = "VO1"
        inv.pads[3].net = "GND"    # 第 4 脚与第 2 脚同网络名
        inv.pads.append(Obstacle(id="e70e5", kind="pad", x=500, y=-750,
                                 net="VO1", pad_number="5",
                                 parent_component="e70",
                                 bbox=(480, -770, 520, -730)))
        plans = plan_annotations(inv)
        texts = [p.text for p in plans]
        self.assertEqual(texts.count("GND"), 1, texts)
        self.assertEqual(texts.count("VO1"), 1, texts)
        self.assertEqual(len(plans), 3)   # VCC_IN + GND + VO1（VCC_IN 唯一网络）

    def test_skip_near_existing_same_text(self):
        """计划位置 250mil 内已有相同文本丝印 → 跳过；远离的不跳。"""
        inv = self._column_board()      # P1 列：VCC_IN/GND/VO1/VO2，列在 x=500
        # 在 GND 焊盘旁放一个已有的 "GND" 丝印（bbox 中心 (560,-500)，距计划位 <250）
        inv.silk_strings.append(SilkItem(
            id="old1", kind="string", text="GND", x=560, y=-500, rotation=0,
            layer=3, bbox=(540, -520, 580, -480)))
        plans = plan_annotations(inv)
        self.assertNotIn("GND", [p.text for p in plans])
        self.assertIn("VCC_IN", [p.text for p in plans])
        # 远处（>250mil）的同文本丝印不拦截
        inv2 = self._column_board()
        inv2.silk_strings.append(SilkItem(
            id="old2", kind="string", text="GND", x=3000, y=2000, rotation=0,
            layer=3, bbox=(2980, 1980, 3020, 2020)))
        plans2 = plan_annotations(inv2)
        self.assertIn("GND", [p.text for p in plans2])

    def test_same_net_across_components_kept(self):
        """不同接插件的同名网络（P1.GND 与 P2.GND）都应各自标注。"""
        inv = PcbInventory()
        for cid, dx in (("e70", 0), ("e71", 2000)):
            inv.components.append({"id": cid, "x": 500 + dx, "y": -550,
                                   "designator": "P1" if cid == "e70" else "P2"})
            for i, net in enumerate(["GND", "VO1"]):
                y = -400 - i * 100
                inv.pads.append(Obstacle(
                    id=f"{cid}e{i+1}", kind="pad", x=500 + dx, y=y, net=net,
                    pad_number=str(i + 1), parent_component=cid,
                    bbox=(480 + dx, y - 20, 520 + dx, y + 20)))
        plans = plan_annotations(inv)
        self.assertEqual(len(plans), 4)
        self.assertEqual(sum(1 for p in plans if p.text == "GND"), 2)


class TestSerialize(unittest.TestCase):

    def test_none_means_untouched(self):
        props = [MoveProposal(silk_id="a", kind="string", x=1.234, y=None,
                              rotation=90.0)]
        c = serialize_proposals(props)[0]
        self.assertEqual(c["x"], 1.23)
        self.assertIsNone(c["y"])
        self.assertEqual(c["rotation"], 90.0)
        props2 = [MoveProposal(silk_id="b", kind="designator", x=None, y=None,
                               rotation=0.0)]
        c2 = serialize_proposals(props2)[0]
        self.assertIsNone(c2["x"])
        self.assertIsNone(c2["y"])


class TestReport(unittest.TestCase):

    def _prep(self, d: Path):
        (d / "crops").mkdir(parents=True, exist_ok=True)
        from PIL import Image
        for n in ("before_full", "after_full", "baseline_cluster01_annotated",
                  "after_cluster01_annotated"):
            Image.new("RGB", (40, 30), "white").save(d / f"crops/{n}.png")

    def test_sections_and_links(self):
        d = Path(tempfile.mkdtemp())
        self._prep(d)
        s1 = {"conflicts_total": 1, "conflicts_by_type": {"silk_over_pad": 1}}
        s0 = {"conflicts_total": 0, "conflicts_by_type": {}}
        rows = [CropRow(no=1, before_img="crops/baseline_cluster01_annotated.png",
                        after_img="crops/after_cluster01_annotated.png",
                        summary="已将 R1 移离冲突区域，本簇冲突清零",
                        details=["位号『R1』压住焊盘 e30e3"],
                        diagnosis=["红框与黄框重叠，丝印遮挡焊盘"],
                        actions=["R1: 位移 Δx=-70 Δy=+50 mil"])]
        p = generate_report(d, "x.eprj2", s1, s0, [], [],
                            "crops/before_full.png", "crops/after_full.png",
                            crop_rows=rows, rounds=2, applied_changes=[{"round": 1}])
        refs = extract_img_refs(p)
        missing = [r for r in refs if not (d / r).is_file()]
        self.assertEqual(missing, [])
        t = p.read_text(encoding="utf-8")
        self.assertIn("已将 R1 移离", t)           # 簇摘要
        self.assertEqual(t.count("<details>"), 3)  # JSON 明细折叠
        self.assertIn("硬冲突全部清零", t)          # unresolved 段清零文案
        # 三联卡：冲突明细 / 视觉诊断 / 执行动作
        self.assertIn("位号『R1』压住焊盘 e30e3", t)
        self.assertIn("红框与黄框重叠", t)
        self.assertIn("Δx=-70", t)

    def test_sections_subset(self):
        d = Path(tempfile.mkdtemp())
        self._prep(d)
        s = {"conflicts_total": 1, "conflicts_by_type": {}}
        p = generate_report(d, "x", s, s, [], [], "crops/before_full.png",
                            "crops/after_full.png", sections=("summary", "diff"))
        t = p.read_text(encoding="utf-8")
        self.assertNotIn("<details>", t)
        self.assertNotIn("③", t)
        self.assertNotIn("④", t)

    def test_broken_link_rejected(self):
        d = Path(tempfile.mkdtemp())
        self._prep(d)
        s = {"conflicts_total": 0, "conflicts_by_type": {}}
        with self.assertRaises(FileNotFoundError):
            generate_report(d, "x", s, s, [], [], "crops/before_full.png",
                            "crops/missing.png")

    def test_kpi_and_trajectory(self):
        """KPI 四卡 + 轨迹条 + 语义色，且离线无 CDN。"""
        d = Path(tempfile.mkdtemp())
        self._prep(d)
        s1 = {"conflicts_total": 4, "conflicts_by_type": {"silk_over_pad": 4}}
        s0 = {"conflicts_total": 0, "conflicts_by_type": {}}
        traj = [
            {"round": "R0", "label": "基线", "conflicts": 4, "score": 295.7,
             "source": "几何门禁", "applied": 0, "rollback": False},
            {"round": "R1", "label": "第 1 轮", "conflicts": 0, "score": 0,
             "source": "视觉子代理", "applied": 4, "rollback": False},
        ]
        p = generate_report(
            d, "x", s1, s0, [], [], "crops/before_full.png",
            "crops/after_full.png", rounds=1,
            trajectory=traj,
            polish_items=[{"label": "R3", "from": 135, "to": 90}],
            header_items=[{"desig": "P1", "texts": ["VBUS_5V", "GND"]}])
        t = p.read_text(encoding="utf-8")
        for k in ("硬冲突变化", "朝向规范化", "接口丝印补全", "闭环与保护"):
            self.assertIn(k, t)
        self.assertIn("视觉子代理", t)        # 轨迹条建议来源
        self.assertIn("295.7", t)             # 轨迹 score
        self.assertIn("135° → 90°", t)        # 朝向规范化徽章
        self.assertIn("VBUS_5V · GND", t)     # 接口徽章分组
        # 语义色与离线约束
        for c in ("#16a34a", "#dc2626", "#2563eb", "#d97706"):
            self.assertIn(c, t)
        self.assertNotIn("http://", t)
        self.assertNotIn("https://", t)

    def test_annotations_absent_when_empty(self):
        """无接口/朝向产出时增值区不占位。"""
        d = Path(tempfile.mkdtemp())
        self._prep(d)
        s = {"conflicts_total": 0, "conflicts_by_type": {}}
        p = generate_report(d, "x", s, s, [], [], "crops/before_full.png",
                            "crops/after_full.png",
                            sections=("summary", "annotations"))
        self.assertNotIn("增值产出", p.read_text(encoding="utf-8"))

    def test_crop_side_lists_deduped(self):
        """同一丝印压多个障碍时，诊断语与执行动作不得重复打印。"""
        d = Path(tempfile.mkdtemp())
        self._prep(d)
        s1 = {"conflicts_total": 2,
              "conflicts_by_type": {"silk_over_via": 2}}
        s0 = {"conflicts_total": 0, "conflicts_by_type": {}}
        rows = [CropRow(
            no=1,
            before_img="crops/baseline_cluster01_annotated.png",
            after_img="crops/after_cluster01_annotated.png",
            summary="已将 RUN 移离冲突区域，本簇冲突清零",
            details=["丝印『RUN』压住过孔 via1",
                     "丝印『RUN』压住过孔 via2"],
            # 同一丝印压两个过孔 → 上游会收集到重复条目
            diagnosis=["丝印压在过孔上，需移开", "丝印压在过孔上，需移开"],
            actions=["RUN: 位移 Δy=+96 mil", "RUN: 位移 Δy=+96 mil"],
        )]
        p = generate_report(d, "x", s1, s0, [], [],
                            "crops/before_full.png", "crops/after_full.png",
                            crop_rows=rows, rounds=1)
        t = p.read_text(encoding="utf-8")
        self.assertEqual(t.count("丝印压在过孔上，需移开"), 1)
        self.assertEqual(t.count("RUN: 位移 Δy=+96 mil"), 1)
        # 不同内容仍逐条保留
        self.assertEqual(t.count("压住过孔 via"), 2)

    def test_diff_slider_markup(self):
        """整板对比段含拖动帘 / 并排切换 / 灯箱钩子。"""
        d = Path(tempfile.mkdtemp())
        self._prep(d)
        s = {"conflicts_total": 1, "conflicts_by_type": {}}
        p = generate_report(d, "x", s, s, [], [], "crops/before_full.png",
                            "crops/after_full.png", sections=("diff",))
        t = p.read_text(encoding="utf-8")
        self.assertIn("data-slider", t)
        self.assertIn("data-cmp-toggle", t)
        self.assertIn("data-zoom", t)
        self.assertIn('id="lightbox"', t)


if __name__ == "__main__":
    unittest.main(verbosity=2)
