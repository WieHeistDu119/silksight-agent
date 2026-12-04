// probe1b_open_pcb.js — 找到工程内的 PCB 并打开其文档标签页
const out = {};
const pcbs = await eda.dmt_Pcb.getAllPcbsInfo();
out.pcbs = pcbs;
out.cur = await eda.dmt_Pcb.getCurrentPcbInfo();
// 打开第一个 PCB
if (pcbs && pcbs.length) {
    const info = pcbs[0];
    out.opening = info;
    const r = await eda.dmt_EditorControl.openDocument(info.uuid);
    out.openResult = r;
    if (r) {
        out.ready = await eda.dmt_EditorControl.waitForDocumentReady(info.uuid, 30000).catch(e => String(e));
    }
}
return out;
