// probe1_inventory.js — 读取副本 PCB 的全量图元清单（文本/焊盘/过孔/器件/板框折线）
const out = {};

// 1. 环境与当前工程
out.client = eda.sys_Environment.isClient();
out.version = eda.sys_Environment.getEditorCurrentVersion();
try { out.project = await eda.dmt_Project.getCurrentProjectInfo(); } catch (e) { out.projectErr = String(e); }

// 2. 各类图元数量
const strings = await eda.pcb_PrimitiveString.getAll();
const pads = await eda.pcb_PrimitivePad.getAll();
const vias = await eda.pcb_PrimitiveVia.getAll();
const comps = await eda.pcb_PrimitiveComponent.getAll();
const polys = await eda.pcb_PrimitivePolyline.getAll();
out.counts = { strings: strings.length, pads: pads.length, vias: vias.length, comps: comps.length, polylines: polys.length };

// 3. 文本图元样例（前 3 个）：状态方法读取
out.stringSamples = [];
for (const s of strings.slice(0, 3)) {
    out.stringSamples.push({
        id: s.getState_PrimitiveId(),
        layer: s.getState_Layer(),
        x: s.getState_X(), y: s.getState_Y(),
        text: s.getState_Text(),
        fontSize: s.getState_FontSize(),
        rotation: s.getState_Rotation(),
        alignMode: s.getState_AlignMode(),
        mirror: s.getState_Mirror(),
        reverse: s.getState_Reverse(),
    });
}

// 4. 焊盘样例（前 3 个）
out.padSamples = [];
for (const p of pads.slice(0, 3)) {
    out.padSamples.push({
        id: p.getState_PrimitiveId(),
        layer: p.getState_Layer(),
        x: p.getState_X(), y: p.getState_Y(),
        padNumber: p.getState_PadNumber(),
        net: p.getState_Net(),
        rotation: p.getState_Rotation(),
        pad: p.getState_Pad(),
        hole: p.getState_Hole(),
        padType: String(p.getState_PadType()),
    });
}

// 5. 过孔样例（前 3 个）
out.viaSamples = [];
for (const v of vias.slice(0, 3)) {
    out.viaSamples.push({
        id: v.getState_PrimitiveId(),
        x: v.getState_X(), y: v.getState_Y(),
        net: v.getState_Net(),
        holeDiameter: v.getState_HoleDiameter(),
        diameter: v.getState_Diameter(),
    });
}

// 6. 器件样例（前 3 个）+ 其位号
out.compSamples = [];
for (const c of comps.slice(0, 3)) {
    const rec = {
        id: c.getState_PrimitiveId(),
        x: c.getState_X(), y: c.getState_Y(),
        rotation: c.getState_Rotation(),
        layer: c.getState_Layer(),
    };
    try { rec.designator = c.getState_Designator(); } catch (e) { rec.designatorErr = String(e); }
    try { rec.value = c.getState_Value(); } catch (e) {}
    try { rec.footprint = c.getState_Footprint(); } catch (e) {}
    out.compSamples.push(rec);
}

// 7. 板框：折线按层统计，找出 layerId==11（BOARD_OUTLINE）的折线
const layerCount = {};
for (const pl of polys) {
    const l = pl.getState_Layer();
    layerCount[l] = (layerCount[l] || 0) + 1;
}
out.polylineLayerCount = layerCount;
out.boardOutline = [];
for (const pl of polys) {
    if (pl.getState_Layer() === 11) {
        let src = null;
        try { src = pl.getSource(); } catch (e) { src = 'srcErr:' + String(e); }
        out.boardOutline.push({ id: pl.getState_PrimitiveId(), source: src });
    }
}
return out;
