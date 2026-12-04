// screenshot.js — 截取当前 PCB 视图为 PNG（base64）
// args: { tabId, cx?, cy?, widthMil?, waitMs? }
// 不传 cx/cy/widthMil 时先 zoomToBoardOutline 截整板。
function toB64(b){return new Promise((res)=>{const fr=new FileReader();fr.onload=()=>res(String(fr.result).split(',')[1]||'');fr.readAsDataURL(b);});}
const A = __CLI__.args || {};
const tabId = A.tabId;
const out = {};

if (A.cx === undefined) {
    await eda.pcb_Document.zoomToBoardOutline();
} else {
    const targetW = A.widthMil || 800;
    // 两步自校准（见 docs/api_probe.md §5.2）
    const vt = await eda.dmt_EditorControl.zoomTo(A.cx, A.cy, 800, tabId);
    if (vt && vt.right !== undefined) {
        const w0 = (vt.right - vt.left) * 10;          // 返回单位 0.01inch = 10mil
        const s2 = Math.max(1, Math.round(800 * w0 / targetW));
        out.calibratedScale = s2;
        const vt2 = await eda.dmt_EditorControl.zoomTo(A.cx, A.cy, s2, tabId);
        out.viewport = vt2;
    }
}
await new Promise(r => setTimeout(r, A.waitMs || 300));
const img = await eda.dmt_EditorControl.getCurrentRenderedAreaImage(tabId);
if (!img) throw new Error('getCurrentRenderedAreaImage 返回空');
out.meta = { size: img.size, mime: img.type };
out.b64 = await toB64(img);
return out;
