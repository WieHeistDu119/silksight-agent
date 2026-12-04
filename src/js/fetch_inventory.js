// fetch_inventory.js — 读取当前 PCB 全量丝印/焊盘/过孔/器件/板框（SilkSight 数据源）
// 前置：PCB 文档标签页已打开并就绪。
function toB64(b){return new Promise((res)=>{const fr=new FileReader();fr.onload=()=>res(String(fr.result).split(',')[1]||'');fr.readAsDataURL(b);});}

const out = { warnings: [] };

// 1. 板框轮廓（layer 11）
const polys = await eda.pcb_PrimitivePolyline.getAll();
const outlines = (polys || []).filter(p => p.getState_Layer() === 11);
if (!outlines.length) throw new Error('未找到板框（layer 11 折线）');
const og = await eda.pcb_PrimitivePolyline.get(outlines[0].getState_PrimitiveId());
const og1 = Array.isArray(og) ? og[0] : og;
out.boardOutline = {
    id: outlines[0].getState_PrimitiveId(),
    polygon: og1.getState_Polygon(),
    bbox: await eda.pcb_Primitive.getPrimitivesBBox([outlines[0].getState_PrimitiveId()]),
};

// 2. 独立丝印文本（逐个取 BBox）
const strings = await eda.pcb_PrimitiveString.getAll();
out.silkStrings = [];
for (const s of (strings || [])) {
    const id = s.getState_PrimitiveId();
    out.silkStrings.push({
        id, layer: s.getState_Layer(),
        x: s.getState_X(), y: s.getState_Y(),
        text: s.getState_Text(),
        fontSize: s.getState_FontSize(),
        rotation: s.getState_Rotation(),
        alignMode: s.getState_AlignMode(),
        mirror: s.getState_Mirror(),
        lock: s.getState_PrimitiveLock(),
        bbox: await eda.pcb_Primitive.getPrimitivesBBox([id]),
    });
}

// 3. 位号属性丝印（父图元 = 所属器件）
const attrs = await eda.pcb_PrimitiveAttribute.getAll();
out.silkDesignators = [];
for (const a of (attrs || [])) {
    if (a.getState_Key() !== 'Designator') continue;
    if (a.getState_ValueVisible() === false) continue;
    const id = a.getState_PrimitiveId();
    out.silkDesignators.push({
        id, parent: a.getState_ParentPrimitiveId(),
        layer: a.getState_Layer(),
        x: a.getState_X(), y: a.getState_Y(),
        value: a.getState_Value(),
        fontSize: a.getState_FontSize(),
        rotation: a.getState_Rotation(),
        lock: a.getState_PrimitiveLock(),
        bbox: await eda.pcb_Primitive.getPrimitivesBBox([id]),
    });
}

// 4. 焊盘
const pads = await eda.pcb_PrimitivePad.getAll();
out.pads = [];
for (const p of (pads || [])) {
    const id = p.getState_PrimitiveId();
    out.pads.push({
        id, layer: p.getState_Layer(),
        x: p.getState_X(), y: p.getState_Y(),
        padNumber: p.getState_PadNumber(),
        net: p.getState_Net(),
        rotation: p.getState_Rotation(),
        pad: p.getState_Pad(),
        hole: p.getState_Hole(),
        bbox: await eda.pcb_Primitive.getPrimitivesBBox([id]),
    });
}

// 5. 过孔
const vias = await eda.pcb_PrimitiveVia.getAll();
out.vias = [];
for (const v of (vias || [])) {
    const id = v.getState_PrimitiveId();
    out.vias.push({
        id, x: v.getState_X(), y: v.getState_Y(),
        net: v.getState_Net(),
        holeDiameter: v.getState_HoleDiameter(),
        diameter: v.getState_Diameter(),
        bbox: await eda.pcb_Primitive.getPrimitivesBBox([id]),
    });
}

// 6. 器件（用于位号归属与"显微镜"取景）
const comps = await eda.pcb_PrimitiveComponent.getAll();
out.components = [];
for (const c of (comps || [])) {
    out.components.push({
        id: c.getState_PrimitiveId(),
        x: c.getState_X(), y: c.getState_Y(),
        rotation: c.getState_Rotation(),
        layer: c.getState_Layer(),
        designator: c.getState_Designator(),
    });
}

out.summary = {
    silkStrings: out.silkStrings.length,
    silkDesignators: out.silkDesignators.length,
    pads: out.pads.length,
    vias: out.vias.length,
    components: out.components.length,
};
return out;
