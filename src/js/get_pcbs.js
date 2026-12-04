// get_pcbs.js — 列出工程内所有 PCB
return { pcbs: await eda.dmt_Pcb.getAllPcbsInfo() };
