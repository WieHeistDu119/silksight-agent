// probe3_full_inventory.js — 完整清单：逐图元 BBox + 板框多边形 + 过孔 API 验证（创建后即删）
const out = { warnings: [] };

// 1. 板框多边形顶点
const pls = await eda.pcb_PrimitivePolyline.getAll();
const outline = pls.find(p => p.getState_Layer() === 11);
const og = await eda.pcb_PrimitivePolyline.get(outline.getState_PrimitiveId());
const og1 = Array.isArray(og) ? og[0] : og;
out.boardOutlinePolygon = og1.getState_Polygon();
out.boardOutlineBBox = await eda.pcb_Primitive.getPrimitivesBBox([outline.getState_PrimitiveId()]);

// 2. 丝印文本全量：逐个读状态 + 逐个取 BBox（getPrimitivesBBox 数组返回合并框，必须逐个调用）
const strings = await eda.pcb_PrimitiveString.getAll();
out.strings = [];
for (const s of strings) {
    const id = s.getState_PrimitiveId();
    const bb = await eda.pcb_Primitive.getPrimitivesBBox([id]);
    out.strings.push({
        id, layer: s.getState_Layer(),
        x: s.getState_X(), y: s.getState_Y(),
        text: s.getState_Text(),
        fontSize: s.getState_FontSize(),
        rotation: s.getState_Rotation(),
        alignMode: s.getState_AlignMode(),
        mirror: s.getState_Mirror(),
        bbox: bb,
    });
}

// 3. 焊盘全量
const pads = await eda.pcb_PrimitivePad.getAll();
out.pads = [];
for (const p of pads) {
    const id = p.getState_PrimitiveId();
    const bb = await eda.pcb_Primitive.getPrimitivesBBox([id]);
    out.pads.push({
        id, layer: p.getState_Layer(),
        x: p.getState_X(), y: p.getState_Y(),
        padNumber: p.getState_PadNumber(),
        net: p.getState_Net(),
        rotation: p.getState_Rotation(),
        pad: p.getState_Pad(),
        hole: p.getState_Hole(),
        bbox: bb,
    });
}

// 4. 器件全量（位号、坐标）
const comps = await eda.pcb_PrimitiveComponent.getAll();
out.comps = [];
for (const c of comps) {
    out.comps.push({
        id: c.getState_PrimitiveId(),
        x: c.getState_X(), y: c.getState_Y(),
        rotation: c.getState_Rotation(),
        layer: c.getState_Layer(),
        designator: c.getState_Designator(),
    });
}

// 5. 过孔 API 验证：本工程无过孔，创建一个测试过孔读取状态后删除
let testVia = null;
try {
    testVia = await eda.pcb_PrimitiveVia.create('', 1000, -1000, 20, 40);
    const vid = testVia.getState_PrimitiveId();
    out.testVia = {
        id: vid,
        x: testVia.getState_X(), y: testVia.getState_Y(),
        holeDiameter: testVia.getState_HoleDiameter(),
        diameter: testVia.getState_Diameter(),
        net: testVia.getState_Net(),
        bbox: await eda.pcb_Primitive.getPrimitivesBBox([vid]),
    };
    await eda.pcb_PrimitiveVia.delete(vid);
    out.testViaDeleted = true;
} catch (e) { out.warnings.push('via probe: ' + String(e)); }

out.summary = {
    strings: out.strings.length, pads: out.pads.length,
    comps: out.comps.length, viasReal: 0,
    outlinePoints: (out.boardOutlinePolygon || []).length,
};
return out;
