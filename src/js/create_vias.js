// create_vias.js — 批量创建/删除过孔（case2：真实过孔端到端实测）
// args: { vias: [{ x, y, holeD?, dia?, net? }], delete_ids?: [id], save? }
// 官方签名（BETA）：create(net, x, y, holeDiameter, diameter, ...)
// 已在 docs/api_probe.md §2.4 实测：create('', 1000, -1000, 20, 40)
const A = __CLI__.args;
const out = { created: [], deleted: 0, errors: [] };

let groupId = null;
if (A.useCommandGroup !== false) {
    const g = await eda.pcb_Document.beginCommandGroup('SilkSight-create-vias');
    groupId = g && g.groupId;
}

for (const v of (A.vias || [])) {
    try {
        const r = await eda.pcb_PrimitiveVia.create(
            v.net ?? '', v.x, v.y,
            v.holeD ?? 20, v.dia ?? 40);
        if (!r) throw new Error('create 返回 undefined');
        const g = Array.isArray(r) ? r[0] : r;
        out.created.push({ id: g.getState_PrimitiveId(), x: g.getState_X(),
                           y: g.getState_Y(), net: g.getState_Net() });
    } catch (e) {
        out.errors.push({ via: v, error: String(e).slice(0, 200) });
    }
}

if (A.delete_ids && A.delete_ids.length) {
    try {
        const ok = await eda.pcb_PrimitiveVia.delete(A.delete_ids);
        out.deleted = ok ? A.delete_ids.length : 0;
    } catch (e) {
        out.errors.push({ delete: String(e).slice(0, 200) });
    }
}

if (groupId) await eda.pcb_Document.commitCommandGroup(groupId);
if (A.save !== false && !out.errors.length) await eda.pcb_Document.save();
out.saved = A.save !== false && !out.errors.length;
return out;
