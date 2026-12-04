"""make_case1_messy.py — 制造冒烟测试用「乱丝印」工程

从纯净 fixture 复制出 case1_messy.eprj2，通过 lceda-pro 打开后，
人为打乱 8 个位号丝印：3 个压焊盘、2 对互叠、2 个旋转混乱、1 个越出板框，
保存后关闭。原 fixture 不动。

用法：.venv/bin/python tests/make_case1_messy.py
"""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.lceda_bridge import LcedaBridge  # noqa: E402

SRC = ROOT / "tests/fixtures/示例工程_快速入门.eprj2"
DST = ROOT / "tests/fixtures/case1_messy.eprj2"
PLAN_PATH = ROOT / "tests/fixtures/case1_messy_plan.json"


def main() -> int:
    shutil.copyfile(SRC, DST)
    bridge = LcedaBridge(_evidence_dir=ROOT / "out/make_messy")
    ctx = bridge.open_pcb(DST, headless=True, js_dir=ROOT / "src/js")
    print("会话:", ctx.describe())
    try:
        raw = bridge.invoke_file(ctx.session_id, ROOT / "src/js/fetch_inventory.js")
        desigs = raw["silkDesignators"]
        by_desig = {d["value"]: d for d in desigs}
        pads = raw["pads"]

        # 取 8 个位号做破坏（挑小的贴片件）
        targets = [d for d in ("R1", "R2", "R3", "C1", "C2", "D1", "R5", "C5")
                   if d in by_desig][:8]
        if len(targets) < 5:
            print("可用位号不足:", sorted(by_desig)[:20])
            return 1

        def pad_bbox_of(comp_id: str):
            for p in pads:
                if p["id"].startswith(comp_id):
                    return p["bbox"], p
            return None, None

        plan = []
        changes = []
        for i, name in enumerate(targets):
            d = by_desig[name]
            w = d["bbox"]["maxX"] - d["bbox"]["minX"]
            h = d["bbox"]["maxY"] - d["bbox"]["minY"]
            comp_id = d["parent"]
            comp = next((c for c in raw["components"] if c["id"] == comp_id), None)
            cb, pad = (None, None)
            if comp:
                cb, pad = pad_bbox_of(comp_id)
            kind = i % 4
            if kind == 0 and pad:
                # 压焊盘：位号中心直接搬到第一个焊盘中心
                px = (pad["bbox"]["minX"] + pad["bbox"]["maxX"]) / 2
                py = (pad["bbox"]["minY"] + pad["bbox"]["maxY"]) / 2
                nx, ny = px - w / 2 + (d["bbox"]["minX"] - d["x"]), \
                         py - h / 2 + (d["bbox"]["minY"] - d["y"])
                note = "silk_over_pad"
            elif kind == 1:
                # 互叠：搬到下一位号的正上方 5mil 处（下一步配对制造互叠）
                nx, ny = d["x"] + i * 3, d["y"]
                note = "silk_over_silk(pending)"
            elif kind == 2:
                # 旋转混乱 + 挪到器件附近偏移位置
                nx, ny = d["x"] - 40, d["y"] - 30
                note = "rotation_weird"
            else:
                # 挪远，稍后配对互叠；部分故意扔到板外
                nx, ny = (d["x"] + 220, d["y"] - 60) if i % 2 else \
                         (d["x"] + 3300, d["y"])  # 越出板框（板宽约 3150）
                note = "moved/silk_out_board"
            # 锚点语义：编辑器 x,y 是文本锚点；我们直接给目标绝对坐标，
            # 位移量按包围盒平移折算：锚点平移 = 包围盒平移（同一线性变换）
            dx = nx - d["bbox"]["minX"]
            dy = ny - d["bbox"]["minY"]
            changes.append({
                "id": d["id"], "kind": "designator",
                "x": round(d["x"] + dx, 2), "y": round(d["y"] + dy, 2),
                "rotation": [90, 270, 135, 45][i % 4] if kind == 2 else d["rotation"] % 360,
            })
            plan.append({"designator": name, "id": d["id"], "note": note,
                         "to": changes[-1]})

        # 制造确定的互叠对：把 C2 的位号搬到 C1 位号旁 5mil
        if "C1" in by_desig and "C2" in by_desig:
            c1, c2 = by_desig["C1"], by_desig["C2"]
            for ch in changes:
                if ch["id"] == c2["id"]:
                    ch["x"] = round(c1["x"] + 10, 2)
                    ch["y"] = round(c1["y"], 2)
                    ch["rotation"] = 0
                    for p in plan:
                        if p["id"] == c2["id"]:
                            p["note"] = "silk_over_silk"
                            p["to"] = ch
        # R5 位号搬到 R1 位号正上方制造第二对互叠
        if "R1" in by_desig and "R5" in by_desig:
            r1, r5 = by_desig["R1"], by_desig["R5"]
            for ch in changes:
                if ch["id"] == r5["id"]:
                    ch["x"] = round(r1["x"], 2)
                    ch["y"] = round(r1["y"] - 20, 2)
                    ch["rotation"] = 0
                    for p in plan:
                        if p["id"] == r5["id"]:
                            p["note"] = "silk_over_silk"
                            p["to"] = ch

        out = bridge.invoke_file(
            ctx.session_id, ROOT / "src/js/apply_silk_changes.js",
            args={"changes": changes, "useCommandGroup": True, "save": True})
        print(f"打乱完成: applied={len(out['applied'])} errors={out['errors']}")
        PLAN_PATH.write_text(json.dumps(plan, ensure_ascii=False, indent=1),
                             encoding="utf-8")
        print("破坏计划:", PLAN_PATH)
    finally:
        bridge.close_pcb(ctx)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
