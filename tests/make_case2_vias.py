"""make_case2_vias.py — 制造 case2 测试工程：真实过孔 + 压过孔冲突

从纯净 fixture 复制出 case2_vias.eprj2：
1. 在焊盘旁真实插入 4 个过孔（net 沿用邻近焊盘，真实走线语义）；
2. 把 2 个位号丝印挪到过孔正上方（制造 silk_over_via 硬冲突）；
3. 保存并关闭，落盘破坏计划 case2_vias_plan.json。原 fixture 不动。

随后可用下面的命令做端到端验证（补齐 vias>0 实测 + 功能丝印补全）：
  .venv/bin/python main.py --project tests/fixtures/case2_vias.eprj2 \
      --run-dir out/case2 --no-vlm --annotate-headers --polish-pass

用法：.venv/bin/python tests/make_case2_vias.py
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
DST = ROOT / "tests/fixtures/case2_vias.eprj2"
PLAN_PATH = ROOT / "tests/fixtures/case2_vias_plan.json"


def main() -> int:
    shutil.copyfile(SRC, DST)
    bridge = LcedaBridge(_evidence_dir=ROOT / "out/make_case2")
    ctx = bridge.open_pcb(DST, headless=True, js_dir=ROOT / "src/js")
    print("会话:", ctx.describe())
    try:
        raw = bridge.invoke_file(ctx.session_id, ROOT / "src/js/fetch_inventory.js")
        assert len(raw["vias"]) == 0, "fixture 应无过孔"
        desigs = {d["value"]: d for d in raw["silkDesignators"]}
        pads = raw["pads"]

        # ---- 1) 真实插入 4 个过孔（取 4 个不同器件的焊盘，旁移 45mil）----
        comp_ids = sorted((c["id"] for c in raw["components"]),
                          key=len, reverse=True)

        def pad_comp(pid: str) -> str:
            for cid in comp_ids:
                if pid.startswith(cid):
                    return cid
            return ""

        via_plan = []
        seen_comps = set()
        for p in pads:
            comp = pad_comp(p["id"])
            if not comp or comp in seen_comps or not p.get("net"):
                continue
            seen_comps.add(comp)
            bb = p["bbox"]
            # 过孔放在焊盘右下方 45mil 处（焊盘间距通常 100mil，避开邻焊盘）
            vx, vy = bb["maxX"] + 45, bb["minY"] - 45
            via_plan.append({"x": round(vx, 2), "y": round(vy, 2),
                             "holeD": 20, "dia": 40, "net": p["net"],
                             "near_pad": p["id"]})
            if len(via_plan) >= 4:
                break
        assert len(via_plan) == 4, f"可用焊盘不足: {len(via_plan)}"
        out = bridge.invoke_file(
            ctx.session_id, ROOT / "src/js/create_vias.js",
            args={"vias": via_plan, "save": False})
        assert not out["errors"], out["errors"]
        via_ids = [c["id"] for c in out["created"]]
        print(f"过孔已插入: {len(via_ids)} 个")

        # ---- 2) 把 2 个位号挪到过孔正上方（压过孔冲突）----
        vias = out["created"]
        targets = [d for d in ("R1", "R2", "R5", "C1") if d in desigs][:2]
        assert len(targets) == 2, "可用位号不足"
        move_plan = []
        changes = []
        for name, via in zip(targets, vias):
            d = desigs[name]
            w = d["bbox"]["maxX"] - d["bbox"]["minX"]
            h = d["bbox"]["maxY"] - d["bbox"]["minY"]
            # 位号包围盒中心 → 过孔中心
            dx = via["x"] - (d["bbox"]["minX"] + w / 2)
            dy = via["y"] - (d["bbox"]["minY"] + h / 2)
            changes.append({"id": d["id"], "kind": "designator",
                            "x": round(d["x"] + dx, 2),
                            "y": round(d["y"] + dy, 2), "rotation": None})
            move_plan.append({"designator": name, "id": d["id"],
                              "note": "silk_over_via", "onto_via": via})
        out2 = bridge.invoke_file(
            ctx.session_id, ROOT / "src/js/apply_silk_changes.js",
            args={"changes": changes, "useCommandGroup": True, "save": True})
        print(f"压过孔冲突已制造: applied={len(out2['applied'])} "
              f"errors={out2['errors']}")

        PLAN_PATH.write_text(json.dumps(
            {"vias": via_plan, "via_ids": via_ids,
             "conflicts": move_plan}, ensure_ascii=False, indent=1),
            encoding="utf-8")
        print("破坏计划:", PLAN_PATH)
    finally:
        bridge.close_pcb(ctx)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
