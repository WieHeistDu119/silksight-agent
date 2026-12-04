// apply_silk_changes.js — 批量修改丝印（独立文本 / 位号属性）坐标与角度
// args: { changes: [{ id, kind: "string"|"designator", x, y, rotation, useCommandGroup?, save? }] }
// 返回逐条修改后的复读验证结果。
const A = __CLI__.args;
const changes = A.changes || [];
const useGroup = A.useCommandGroup !== false;   // 默认包命令组
const doSave = A.save !== false;                // 默认保存
const out = { applied: [], errors: [], groupId: null };

let groupId = null;
if (useGroup) {
    const g = await eda.pcb_Document.beginCommandGroup('SilkSight-apply');
    groupId = g && g.groupId;
    out.groupId = groupId;
}

for (const ch of changes) {
    try {
        const opts = {};
        if (ch.x !== undefined && ch.x !== null) opts.x = ch.x;
        if (ch.y !== undefined && ch.y !== null) opts.y = ch.y;
        if (ch.rotation !== undefined && ch.rotation !== null) opts.rotation = ch.rotation;
        if (ch.fontSize !== undefined && ch.fontSize !== null) opts.fontSize = ch.fontSize;
        if (ch.kind === 'designator') {
            await eda.pcb_PrimitiveAttribute.modify(ch.id, opts);
        } else {
            await eda.pcb_PrimitiveString.modify(ch.id, opts);
        }
        // 复读验证
        const g2 = (ch.kind === 'designator')
            ? await eda.pcb_PrimitiveAttribute.get(ch.id)
            : await eda.pcb_PrimitiveString.get(ch.id);
        const g1 = Array.isArray(g2) ? g2[0] : g2;
        out.applied.push({
            id: ch.id, kind: ch.kind,
            requested: { x: ch.x, y: ch.y, rotation: ch.rotation },
            actual: { x: g1.getState_X(), y: g1.getState_Y(), rotation: g1.getState_Rotation() },
        });
    } catch (e) {
        out.errors.push({ id: ch.id, error: String(e).slice(0, 200) });
    }
}

let committed = false;
if (useGroup && groupId) {
    await eda.pcb_Document.commitCommandGroup(groupId);
    committed = true;
}
if (doSave && !out.errors.length) {
    await eda.pcb_Document.save();
}
out.committed = committed;
out.saved = doSave && !out.errors.length;
return out;
