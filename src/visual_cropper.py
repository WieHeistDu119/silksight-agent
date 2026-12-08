"""SilkSight-Agent · visual_cropper.py

局部"显微镜"裁剪标注模块：
- 对每个冲突簇取景（围绕冲突丝印 + 被压对象），用 zoomTo 自校准裁剪；
- 用 PIL 给 PNG 画编号红框标出丝印、黄色框标出对应元器件/焊盘；
- 输出供多模态模型审查的清晰 PNG（mil 坐标 ↔ 像素坐标线性映射）。
"""
from __future__ import annotations

import sys

import base64
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from PIL import Image, ImageDraw, ImageFont

from .geometry_gate import PcbInventory, Conflict, SilkItem, Obstacle
from .lceda_bridge import LcedaBridge


@dataclass
class Crop:
    path: Path
    center: tuple          # (cx, cy) mil
    viewport: tuple        # (minX, minY, maxX, maxY) mil
    label: str = ""


class VisualCropper:
    def __init__(self, bridge: LcedaBridge, ctx, run_dir: str | Path,
                 img_size: tuple = (900, 744)):
        self.bridge = bridge
        self.ctx = ctx
        self.out_dir = Path(run_dir) / "crops"
        self.out_dir.mkdir(parents=True, exist_ok=True)
        self.img_size = img_size

    # ------------------------------------------------------------------ #
    # 裁剪
    # ------------------------------------------------------------------ #
    def crop_region(self, center: tuple, width_mil: float, label: str) -> Crop:
        """围绕 (cx,cy) 截取 width_mil 宽的视图，返回裁剪与其 mil 视口。"""
        out = self.bridge.invoke_file(
            self.ctx.session_id, "src/js/screenshot.js",
            args={"tabId": self.ctx.tab_id, "cx": center[0], "cy": center[1],
                  "widthMil": width_mil, "waitMs": 350},
        )
        png = base64.b64decode(out["b64"])
        path = self.out_dir / f"{label}.png"
        path.write_bytes(png)
        viewport = self._viewport_of(out, center, width_mil)
        return Crop(path=path, center=center, viewport=viewport, label=label)

    def _viewport_of(self, shot: dict, center: tuple, width_mil: float) -> tuple:
        """由返回的 viewport（0.01inch 单位）得到 mil 视口；缺失则按宽估算。"""
        vp = shot.get("viewport") or {}
        if vp.get("right") is not None:
            return (vp["left"] * 10, vp["bottom"] * 10, vp["right"] * 10, vp["top"] * 10)
        w = width_mil
        h = w * self.img_size[1] / self.img_size[0]
        return (center[0] - w / 2, center[1] - h / 2, center[0] + w / 2, center[1] + h / 2)

    # ------------------------------------------------------------------ #
    # 标注
    # ------------------------------------------------------------------ #
    def annotate(self, crop: Crop, conflicts: list[Conflict], inv: PcbInventory,
                 label: str) -> Path:
        """给裁剪图叠加编号红框（丝印）与黄框（对应焊盘/器件）。"""
        img = Image.open(crop.path).convert("RGB")
        draw = ImageDraw.Draw(img)
        font = load_font(18)

        def mil2px(x: float, y: float) -> tuple:
            vx0, vy0, vx1, vy1 = crop.viewport
            px = (x - vx0) / (vx1 - vx0) * img.width
            # 图像 y 向下；mil 视口 top=maxY
            py = (vy1 - y) / (vy1 - vy0) * img.height
            return px, py

        silk_by_id = {s.id: s for s in inv.all_silks}
        obs_by_id = {o.id: o for o in inv.pads + inv.vias}
        comp_by_id = {c["id"]: c for c in inv.components}

        for idx, c in enumerate(conflicts, 1):
            silk = silk_by_id.get(c.silk_id)
            if silk is None:
                continue
            self._draw_box(draw, silk.bbox, mil2px, color=(255, 0, 0), width=3)
            self._tag(draw, mil2px(silk.bbox[0], silk.bbox[3]), idx, (255, 0, 0), font)

            other = obs_by_id.get(c.other_id)
            if other is not None:
                self._draw_box(draw, other.bbox, mil2px, color=(255, 170, 0), width=2)
                self._tag(draw, mil2px(other.bbox[0], other.bbox[3]), idx,
                          (255, 170, 0), font)
            elif c.type == "silk_over_silk":
                other_silk = silk_by_id.get(c.other_id)
                if other_silk:
                    self._draw_box(draw, other_silk.bbox, mil2px,
                                   color=(255, 140, 0), width=3)
                    self._tag(draw, mil2px(other_silk.bbox[0], other_silk.bbox[3]),
                              idx, (255, 140, 0), font)
            elif c.type == "silk_out_board":
                parent = silk.parent and comp_by_id.get(silk.parent)
                if parent:
                    r = (parent["x"] - 60, parent["y"] - 30,
                         parent["x"] + 60, parent["y"] + 30)
                    self._draw_box(draw, r, mil2px, color=(80, 160, 255), width=2)
                    self._tag(draw, mil2px(r[0], r[3]), idx, (80, 160, 255), font)

        out = self.out_dir / f"{label}_annotated.png"
        img.save(out)
        return out

    @staticmethod
    def _draw_box(draw: ImageDraw.ImageDraw, bbox: tuple, mil2px,
                  color: tuple, width: int = 3, pad_px: float = 2.0) -> None:
        x0, y0 = mil2px(bbox[0], bbox[3])   # 左上 = (minX, maxY)
        x1, y1 = mil2px(bbox[2], bbox[1])
        draw.rectangle([x0 - pad_px, y0 - pad_px, x1 + pad_px, y1 + pad_px],
                       outline=color, width=width)

    @staticmethod
    def _tag(draw: ImageDraw.ImageDraw, at: tuple, idx: int,
             color: tuple, font) -> None:
        x, y = at
        draw.rectangle([x, y - 22, x + 26, y], fill=color)
        draw.text((x + 6, y - 20), str(idx), fill="white", font=font)

    def annotate_after(self, crop: Crop, cluster: list[Conflict],
                       current_conflicts: list[Conflict], inv: PcbInventory,
                       label: str) -> Path:
        """after 侧标注：已解决的丝印画绿框，仍冲突的画黄框（红/黄编号同前）。"""
        img = Image.open(crop.path).convert("RGB")
        draw = ImageDraw.Draw(img)
        font = load_font(18)

        def mil2px(x: float, y: float) -> tuple:
            vx0, vy0, vx1, vy1 = crop.viewport
            px = (x - vx0) / (vx1 - vx0) * img.width
            py = (vy1 - y) / (vy1 - vy0) * img.height
            return px, py

        silk_by_id = {s.id: s for s in inv.all_silks}
        still_ids = {c.silk_id for c in current_conflicts}
        for idx, c in enumerate(cluster, 1):
            silk = silk_by_id.get(c.silk_id)
            if silk is None:
                continue
            resolved = silk.id not in still_ids
            color = (0, 170, 0) if resolved else (255, 170, 0)
            self._draw_box(draw, silk.bbox, mil2px, color=color, width=3)
            self._tag(draw, mil2px(silk.bbox[0], silk.bbox[3]), idx, color, font)
        out = self.out_dir / f"{label}_annotated.png"
        img.save(out)
        return out

    # ------------------------------------------------------------------ #
    # 冲突 → 取景中心
    # ------------------------------------------------------------------ #
    def crops_for_conflicts(self, conflicts: list[Conflict], inv: PcbInventory,
                            tag: str) -> list[tuple[Crop, list[Conflict], Path]]:
        """把冲突按簇分组裁剪：每类冲突各自取景，避免一张图过散。"""
        silk_by_id = {s.id: s for s in inv.all_silks}
        obs_by_id = {o.id: o for o in inv.pads + inv.vias}
        comp_by_id = {c["id"]: c for c in inv.components}
        results: list[tuple[Crop, list[Conflict], Path]] = []

        # 簇分组：互相共享丝印或障碍的冲突合并为一簇（简单并查）
        clusters: list[list[Conflict]] = []
        for c in conflicts:
            placed = False
            for cl in clusters:
                if any(x.silk_id == c.silk_id or x.other_id == c.other_id
                       or x.silk_id == c.other_id for x in cl):
                    cl.append(c)
                    placed = True
                    break
            if not placed:
                clusters.append([c])

        for n, cluster in enumerate(clusters, 1):
            # 取景框 = 簇内所有相关图元 bbox 的并集
            pts: list[tuple] = []
            for c in cluster:
                s = silk_by_id.get(c.silk_id)
                if s:
                    pts.append(s.bbox)
                o = obs_by_id.get(c.other_id)
                if o:
                    pts.append(o.bbox)
                elif c.type == "silk_over_silk" and c.other_id in silk_by_id:
                    pts.append(silk_by_id[c.other_id].bbox)
                elif c.type == "silk_out_board" and s and s.parent in comp_by_id:
                    pc = comp_by_id[s.parent]
                    pts.append((pc["x"] - 60, pc["y"] - 60, pc["x"] + 60, pc["y"] + 60))
            if not pts:
                continue
            minX = min(p[0] for p in pts); minY = min(p[1] for p in pts)
            maxX = max(p[2] for p in pts); maxY = max(p[3] for p in pts)
            w = (maxX - minX) * 2.2 + 300       # 留 2.2 倍余量看上下文
            h = (maxY - minY) * 2.2 + 300
            width = max(w, h * self.img_size[0] / self.img_size[1])
            center = ((minX + maxX) / 2, (minY + maxY) / 2)
            crop = self.crop_region(center, width, f"{tag}_cluster{n:02d}")
            annotated = self.annotate(crop, cluster, inv, f"{tag}_cluster{n:02d}")
            results.append((crop, cluster, annotated))
        return results

    # ------------------------------------------------------------------ #
    # 整板
    # ------------------------------------------------------------------ #
    def full_board(self, tag: str) -> Path:
        out = self.bridge.invoke_file(
            self.ctx.session_id, "src/js/screenshot.js",
            args={"tabId": self.ctx.tab_id, "waitMs": 350},
        )
        png = base64.b64decode(out["b64"])
        path = self.out_dir / f"{tag}_full.png"
        path.write_bytes(png)
        return path


# --------------------------------------------------------------------- #
# 编号 → 图元映射（防 VLM 认错相邻器件）
# --------------------------------------------------------------------- #
def legend_for_crops(crops: list[tuple[Crop, list[Conflict], Path]],
                     inv: PcbInventory) -> list[dict]:
    """把每张标注图的编号翻译成结构化映射表：
    no → silk_id / 位号文本 / 所属器件位号 / 当前角度。
    随 vlm_review_input.json 落盘，并拼进 VLM 文字提示词。
    """
    silk_by_id = {s.id: s for s in inv.all_silks}
    comp_by_id = {c["id"]: c for c in inv.components}
    out: list[dict] = []
    for n, (_crop, cluster, annotated) in enumerate(crops, 1):
        items = []
        for idx, c in enumerate(cluster, 1):
            s = silk_by_id.get(c.silk_id)
            if s is None:
                continue
            parent = comp_by_id.get(s.parent or "", {})
            items.append({
                "no": idx,
                "silk_id": s.id,
                "kind": s.kind,
                "label": s.label,
                "parent_component": parent.get("designator") or s.parent or "?",
                "rotation": s.rotation,
                "conflict_type": c.type,
                "conflict_detail": c.detail,
            })
        out.append({
            "image": Path(annotated).name if annotated else "",
            "items": items,
        })
    return out


def legend_text(legend: list[dict], only_image: str | None = None) -> str:
    """把映射表渲染为拼进提示词的文字版；only_image 指定只描述某张图。"""
    lines = ["【图中编号说明】红框=待审丝印，黄框=被压对象，编号对应下表："]
    for entry in legend:
        if only_image and entry.get("image") != only_image:
            continue
        if only_image:
            lines.append(f"图 {entry.get('image', '')}:")
        for it in entry.get("items", []):
            kind_txt = "位号" if it.get("kind") == "designator" else "文本"
            lines.append(
                f"- 编号{it['no']}：丝印 silk_id={it['silk_id']}"
                f"（{kind_txt}「{it['label']}」）"
                f"，所属器件 {it['parent_component']}，当前角度 {it['rotation']}°"
                f"；检出问题：{it.get('conflict_detail', '')}")
    lines.append("建议中的 silk_id 必须逐字使用上表给出的值，不要按相邻器件猜测。")
    return "\n".join(lines)


# 跨平台 CJK 字体候选：命中第一个可用的（标注图上的中文标签靠它）
FONT_CANDIDATES = {
    "linux": [
        "/usr/share/fonts/wqy-microhei/wqy-microhei.ttc",
        "/usr/share/fonts/truetype/wqy/wqy-microhei.ttc",
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/noto-cjk/NotoSansCJK-Regular.ttc",
    ],
    "windows": ["C:/Windows/Fonts/msyh.ttc", "C:/Windows/Fonts/simhei.ttf"],
    "macos": ["/System/Library/Fonts/PingFang.ttc",
              "/System/Library/Fonts/STHeiti Light.ttc"],
}
_font_cache: dict[int, "ImageFont.FreeTypeFont"] = {}


def load_font(size: int = 18):
    """按平台候选列表加载 CJK 字体；全部失败则回退 PIL 默认（中文会显示为方块）。"""
    if size in _font_cache:
        return _font_cache[size]
    font = ImageFont.load_default()
    for path in FONT_CANDIDATES.get(sys.platform, [])             + FONT_CANDIDATES["linux"] + FONT_CANDIDATES["windows"] \
            + FONT_CANDIDATES["macos"]:
        try:
            font = ImageFont.truetype(path, size)
            break
        except OSError:
            continue
    _font_cache[size] = font
    return font
