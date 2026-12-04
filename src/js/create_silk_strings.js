// create_silk_strings.js — 批量创建独立丝印文本（接口功能标注）/ 删除（回滚）
// args: { items: [{ text, x, y, layer?, fontSize?, fontFamily?, lineWidth?,
//                   alignMode?, rotation? }],
//         delete_ids?: [id],     // 回滚：删除已创建的文本
//         save?: bool }
// 官方签名（BETA）：create(layer, x, y, text, fontFamily, fontSize, lineWidth,
//                          alignMode, rotation, reverse, expansion, mirror, lock)
// 注意：锚点为左下对齐（alignMode=3）时，(x,y) 是包围盒左下角。
const A = __CLI__.args;
const items = A.items || [];
const out = { created: [], deleted: 0, errors: [] };

let groupId = null;
if (A.useCommandGroup !== false) {
    const g = await eda.pcb_Document.beginCommandGroup('SilkSight-create-strings');
    groupId = g && g.groupId;
}

for (const it of items) {
    try {
        const r = await eda.pcb_PrimitiveString.create(
            it.layer ?? 3,
            it.x, it.y,
            it.text,
            it.fontFamily ?? 'default',
            it.fontSize ?? 45,
            it.lineWidth ?? 6,
            it.alignMode ?? 3,
            it.rotation ?? 0,
            false, 0, false, false,
        );
        if (!r) throw new Error('create 返回 undefined');
        const g = Array.isArray(r) ? r[0] : r;
        const id = g.getState_PrimitiveId();
        // 实测包围盒（锚点语义与估算有偏差时供上层校正）
        const bbox = await eda.pcb_Primitive.getPrimitivesBBox([id]);
        out.created.push({ id, text: it.text, requested: { x: it.x, y: it.y },
                           bbox });
    } catch (e) {
        out.errors.push({ text: it.text, error: String(e).slice(0, 200) });
    }
}

if (A.delete_ids && A.delete_ids.length) {
    try {
        const ok = await eda.pcb_PrimitiveString.delete(A.delete_ids);
        out.deleted = ok ? A.delete_ids.length : 0;
    } catch (e) {
        out.errors.push({ delete: String(e).slice(0, 200) });
    }
}

if (groupId) await eda.pcb_Document.commitCommandGroup(groupId);
if (A.save !== false && !out.errors.length) await eda.pcb_Document.save();
out.saved = A.save !== false && !out.errors.length;
return out;
