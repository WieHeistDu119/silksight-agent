// probe5b_crop.js — 局部区域放大导出（zoomToRegion 扁平参数）
function toB64(b) {
    return new Promise((res) => {
        const fr = new FileReader();
        fr.onload = () => res(String(fr.result).split(',')[1] || '');
        fr.readAsDataURL(b);
    });
}
const tabId = 'b2f4d387989c4c63ac68533b05f0eee3@04bea5e9599dff74ff99b6e2e32c8a21031d56e57f5482ddbfed4f25fc859ca7';
const out = {};
const zoomed = await eda.dmt_EditorControl.zoomToRegion(100, 700, -800, -1400, tabId);
out.zoomed = zoomed;
const img = await eda.dmt_EditorControl.getCurrentRenderedAreaImage(tabId);
out.meta = img ? { size: img.size, mime: img.type } : null;
out.cropB64 = img ? await toB64(img) : null;
await eda.pcb_Document.zoomToBoardOutline();
return out;
