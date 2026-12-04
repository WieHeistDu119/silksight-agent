// probe5_export_image.js — 整板 PNG 导出 + 局部区域放大导出
function toB64(b) {
    return new Promise((res) => {
        const fr = new FileReader();
        fr.onload = () => res(String(fr.result).split(',')[1] || '');
        fr.readAsDataURL(b);
    });
}
const out = {};
const pcbUuid = 'b2f4d387989c4c63ac68533b05f0eee3';
const tabId = pcbUuid + '@04bea5e9599dff74ff99b6e2e32c8a21031d56e57f5482ddbfed4f25fc859ca7';

// 1. 整板：缩放到板框后截取当前渲染区域
await eda.pcb_Document.zoomToBoardOutline();
let img = await eda.dmt_EditorControl.getCurrentRenderedAreaImage(tabId);
out.full = img ? { size: img.size, mime: img.type } : null;
out.fullB64 = img ? await toB64(img) : null;

// 2. 局部"显微镜"：放大到指定区域（U1 附近 600x600mil 区域）
await eda.dmt_EditorControl.zoomToRegion({ minX: 100, minY: -1400, maxX: 700, maxY: -800 }, tabId);
img = await eda.dmt_EditorControl.getCurrentRenderedAreaImage(tabId);
out.crop = img ? { size: img.size, mime: img.type } : null;
out.cropB64 = img ? await toB64(img) : null;

// 还原视图
await eda.pcb_Document.zoomToBoardOutline();
return out;
