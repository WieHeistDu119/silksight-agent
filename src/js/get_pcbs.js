// get_pcbs.js — 列出工程内所有 PCB（等待工程树就绪，最长 ~45s）
let ready = false;
try { ready = await eda.dmt_Project.waitForReady(); } catch (e) { ready = false; }
let pcbs = null;
for (let i = 0; i < 30; i++) {
    try { pcbs = await eda.dmt_Pcb.getAllPcbsInfo(); } catch (e) { pcbs = null; }
    if (pcbs && pcbs.length) break;
    await new Promise(r => setTimeout(r, 1500));
}
return { pcbs: pcbs || [], ready };
