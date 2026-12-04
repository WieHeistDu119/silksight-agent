// probe4_modify_rollback.js — 属性清单 + 丝印修改/验证/命令组回滚/保存/恢复
const out = { steps: [] };

// 1. 属性图元全量（位号丝印在这里，含父图元=所属器件）
const attrs = await eda.pcb_PrimitiveAttribute.getAll();
out.attrCount = attrs.length;
out.designators = [];
for (const a of attrs) {
    const key = a.getState_Key();
    if (key === 'Designator' && a.getState_ValueVisible() !== false) {
        const id = a.getState_PrimitiveId();
        out.designators.push({
            id, parent: a.getState_ParentPrimitiveId(),
            layer: a.getState_Layer(),
            x: a.getState_X(), y: a.getState_Y(),
            rotation: a.getState_Rotation(),
            fontSize: a.getState_FontSize(),
            value: a.getState_Value(),
            visible: a.getState_ValueVisible(),
            bbox: await eda.pcb_Primitive.getPrimitivesBBox([id]),
        });
    }
}

// 2. 目标文本 e288（VO1），记录原始状态
const targetId = 'e288';
const t0 = await eda.pcb_PrimitiveString.get(targetId);
const orig = { x: t0.getState_X(), y: t0.getState_Y(), rotation: t0.getState_Rotation() };
out.original = orig;

// 3. 原生命令组回滚测试：begin → modify → rollback（不提交，画布应恢复原样）
const grp = await eda.pcb_Document.beginCommandGroup('silksight-rollback-test');
const groupId = grp && grp.groupId;
await eda.pcb_PrimitiveString.modify(targetId, { x: orig.x + 500, y: orig.y - 300, rotation: 45 });
const tMid = await eda.pcb_PrimitiveString.get(targetId);
out.afterModifyNoCommit = { x: tMid.getState_X(), y: tMid.getState_Y(), rotation: tMid.getState_Rotation() };
await eda.pcb_Document.rollbackCommandGroup(groupId);
const tRb = await eda.pcb_PrimitiveString.get(targetId);
out.afterCommandGroupRollback = { x: tRb.getState_X(), y: tRb.getState_Y(), rotation: tRb.getState_Rotation() };
out.steps.push({ step: 'commandGroupRollback', ok: Math.abs(tRb.getState_X() - orig.x) < 0.01 });

// 4. 正式修改 + 保存
await eda.pcb_PrimitiveString.modify(targetId, { x: orig.x + 500, y: orig.y - 300, rotation: 45 });
const save1 = await eda.pcb_Document.save();
out.saveResult = save1;
const tSaved = await eda.pcb_PrimitiveString.get(targetId);
out.afterSavedModify = { x: tSaved.getState_X(), y: tSaved.getState_Y(), rotation: tSaved.getState_Rotation() };
out.steps.push({ step: 'modifyAndSave', ok: Math.abs(tSaved.getState_X() - (orig.x + 500)) < 0.01 && tSaved.getState_Rotation() === 45 });

// 5. 恢复原始坐标与角度 + 保存
await eda.pcb_PrimitiveString.modify(targetId, { x: orig.x, y: orig.y, rotation: orig.rotation });
await eda.pcb_Document.save();
const tRestored = await eda.pcb_PrimitiveString.get(targetId);
out.afterRestore = { x: tRestored.getState_X(), y: tRestored.getState_Y(), rotation: tRestored.getState_Rotation() };
out.steps.push({ step: 'restore', ok: Math.abs(tRestored.getState_X() - orig.x) < 0.01 && Math.abs(tRestored.getState_Rotation() - orig.rotation) < 0.01 });

return out;
