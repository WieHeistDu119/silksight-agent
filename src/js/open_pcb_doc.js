// open_pcb_doc.js — 打开 PCB 文档标签页并等待就绪。args: {uuid}
const uuid = __CLI__.args.uuid;
const tabId = await eda.dmt_EditorControl.openDocument(uuid);
if (!tabId) return { tabId: null, ready: false };
const ready = await eda.dmt_EditorControl.waitForDocumentReady(uuid, 30000).catch(e => 'waitErr:' + String(e));
return { tabId, ready: ready === true };
