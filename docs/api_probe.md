# SilkSight-Agent · 阶段一：lceda-pro 能力探针报告

> 环境：Fedora Linux · 嘉立创EDA 专业版 CLI `lceda-pro` V4.1.123（bridgeVersion `4.1.123.e61f456f`）
> 测试对象：`tests/fixtures/示例工程_快速入门.eprj2`（原件的副本，原件未动）
> 模式：HALF_OFFLINE · 所有命令输出均为统一 JSON 信封 `{ok, value, logs, durationMs}`
> 证据文件：`out/probe/*.json`（每次真实调用的原始返回）

## 0. 本机 Linux 环境注意事项

| 事项 | 结论 |
| --- | --- |
| stderr 噪音 | `lceda-pro` 在 Wayland 下会向 stderr 输出 `drmGetDevices2() has not found any devices` 等警告，**属正常现象**。所有脚本必须分离 stdout/stderr，只解析 stdout 的 JSON，并检查顶层 `ok` 字段 |
| 沙箱 | AI 代理的命令沙箱若对 `/home/wieheistdu/文档/LCEDA-Pro/` 只读，lceda-pro 会因 EROFS 无法写日志而直接退出（exit 1、stdout 为空）。需在可写该目录的环境下运行 |
| 磁盘看门狗 | 项目部署了 `tools/disk_watchdog.sh`：数据盘可用空间 <15GB 时自动写入 `.watchdog/STOP` 并杀掉 lceda-pro 进程，长任务每步前检查该标记 |
| 官方文档 | 本报告全部以**已安装客户端**的 `lceda-pro doc api` 实测输出为准（官方 md 文档可能滞后） |

## 1. 会话管理（打开 → 操作 → 关闭）

### 1.1 探测桥接

```bash
lceda-pro doctor 2>/dev/null
```

```json
{"ok":true,"value":{"endpoint":"JLCEDAProea202e1c","connected":true,
 "bridgeVersion":"4.1.123.e61f456f","versionMatch":true,"resultChannel":true},
 "logs":[],"durationMs":10}
```

- `connected:false` 表示没有编辑器在运行，需要先 `open`。

### 1.2 打开副本工程（headless 隐藏窗口）

```bash
lceda-pro open --path "<绝对路径>/示例工程_快速入门.eprj2" --headless true 2>/dev/null
```

```json
{"ok":true,"value":{"sessionId":"45d8fa02-1eba-467a-8132-51dcc3309b72",
 "renderId":3,"path":".../tests/fixtures/示例工程_快速入门.eprj2","headless":true},
 "logs":[],"durationMs":713}
```

- `.eprj2` 单文件工程支持双向同步：编辑器保存立即落盘。
- **后续所有命令都需要 `--session <sessionId>`**。

### 1.3 打开 PCB 文档标签页（关键前置！）

> ⚠️ **坑 1**：`open` 只打开工程树，不等于打开了 PCB 画布。此时 `pcb_Primitive*.getAll()` 返回 `null`，
> invoke 会报 `Cannot read properties of null (reading 'map')`。必须先打开 PCB 文档：

```javascript
// 1) 找到工程内的 PCB
const pcbs = await eda.dmt_Pcb.getAllPcbsInfo();
// → [{"itemType":"PCB","uuid":"b2f4d387989c4c63ac68533b05f0eee3",
//     "name":"PCB","parentProjectUuid":"04bea5e9...","parentBoardName":"波形变换电路"}]

// 2) 打开其文档标签页（参数是 documentUuid 字符串，不是对象！）
const tabId = await eda.dmt_EditorControl.openDocument(pcbs[0].uuid);
// → "b2f4d387989c4c63ac68533b05f0eee3@04bea5e9599dff74ff99b6e2e32c8a21031d56e57f5482ddbfed4f25fc859ca7"

// 3) 等待文档就绪（参数：documentUuidOrTabId, timeoutMs）
const ready = await eda.dmt_EditorControl.waitForDocumentReady(pcbs[0].uuid, 30000);
// → true
```

### 1.4 关闭会话

```bash
lceda-pro session close --session <sessionId> --destroy 2>/dev/null
# → {"ok":true,"value":{"sessionId":"...","status":"closed","headless":true},...}
```

- CLI 打开的会话务必带 `--destroy`，否则窗口残留。用户自开的会话（`origin:"user"`）不要动。

## 2. 读取 PCB 图元（板框 / 焊盘 / 过孔 / 丝印 / 位号）

> 实测副本工程：**19 个独立丝印文本、83 个焊盘、0 个过孔、33 个器件、24 条折线（1 条板框在 layer 11，23 条丝印线在 layer 3）**。完整清单见 `out/probe/inventory.json`。

### 2.1 各类图元的 getAll 模式（四个类完全同构）

```javascript
const strings = await eda.pcb_PrimitiveString.getAll();   // 独立丝印文本
const pads    = await eda.pcb_PrimitivePad.getAll();      // 焊盘
const vias    = await eda.pcb_PrimitiveVia.getAll();      // 过孔
const comps   = await eda.pcb_PrimitiveComponent.getAll();// 器件
const polys   = await eda.pcb_PrimitivePolyline.getAll(); // 折线（含板框）
```

### 2.2 独立丝印文本（真实返回样本）

```json
{"id":"e288","layer":3,"x":2923.23,"y":-856.30,"text":"VO1","fontSize":100,
 "rotation":0,"alignMode":3,"mirror":false,"reverse":false,
 "bbox":{"minX":2923,"minY":-856,"maxX":3124,"maxY":-744}}
```

- 坐标单位 **mil**；`layer 3` = 顶层丝印（底层丝印为 25 待验证，本项目未用）。
- 状态读取方法：`getState_X/Y/Text/FontSize/Rotation/AlignMode/Mirror/Layer/PrimitiveId`。

### 2.3 焊盘（真实返回样本）

```json
{"id":"e0e14","layer":12,"x":590.2,"y":-1858.3,"padNumber":"1","net":"VCC_IN",
 "rotation":0,"pad":["OVAL",1.999,181.1],"hole":["SLOT",31.5,145.7],
 "bbox":{"minX":551.4,"minY":-1878.7,"maxX":629.0,"maxY":-1837.9}}
```

- `pad: [形状, 宽, 长]`，`hole: [类型, 直径(, 槽长)]`；SMD 焊盘 `hole` 为空数组。
- `layer 12` = 多层/通孔层。

### 2.4 过孔

本工程无过孔（`getAll()` 返回空）。用「创建→读→删」验证了 API 可用：

```javascript
const v = await eda.pcb_PrimitiveVia.create('', 1000, -1000, 20, 40);
// {"id":"10871665a2dfd24d","x":1000,"y":-1000,"holeDiameter":20,"diameter":40,"net":"",
//  "bbox":{"minX":980,"minY":-1020,"maxX":1020,"maxY":-980}}
await eda.pcb_PrimitiveVia.delete(v.getState_PrimitiveId());
```

### 2.5 器件与位号丝印（关键发现）

> ⚠️ **坑 2**：位号丝印**不是独立文本图元**，而是**器件的属性图元（Attribute）**，
> 要从 `pcb_PrimitiveAttribute` 读取，其 `ParentPrimitiveId` 即所属器件——天然支持"丝印↔器件"归属：

```javascript
const attrs = await eda.pcb_PrimitiveAttribute.getAll();   // 全工程 99 个属性
for (const a of attrs) {
    if (a.getState_Key() === 'Designator' && a.getState_ValueVisible() !== false) {
        // 位号丝印：坐标/角度/字号均可读写
    }
}
```

真实样本（注意 rotation 可能是 360/1080 这类归一化前的值，**取模 360 再用**）：

```json
{"id":"e26-e18","parent":"e26","layer":3,"x":490.16,"y":-908.27,
 "rotation":1080,"fontSize":78.74,"value":"D1","visible":true,
 "bbox":{"minX":490.16,"minY":-908.27,"maxX":547.05,"maxY":-865.51}}
```

器件本体（`pcb_PrimitiveComponent`）：

```json
{"id":"e26","x":540.16,"y":-596.87,"rotation":-90,"layer":1,
 "designator":"D1","footprint":{"name":"DO-35_BD2.0-L4.2-P8.20-D0.5-RD", ...}}
```

### 2.6 板框轮廓

```javascript
const polys = await eda.pcb_PrimitivePolyline.getAll();
const outline = polys.find(p => p.getState_Layer() === 11);  // layer 11 = BOARD_OUTLINE
const g = (await eda.pcb_PrimitivePolyline.get(outline.getState_PrimitiveId()));
g.getState_Polygon();
// → {"polygon":["R", 0, 0, 3149.6063, 2362.2047, 0, 0]}
```

- `"R"` = 矩形：`(x1,y1,x2,y2, 圆角?, ?)`，实际几何为 `(0,0)~(3149.6,-2362.2)` mil（Y 向下为负）。
- 非 "R" 开头的是普通顶点路径（`L` + 坐标序列）。几何门禁统一把 R/路径展开成线段列表。
- 包围盒（`getPrimitivesBBox`）：`{"minX":-5,"minY":-2367.2,"maxX":3154.6,"maxY":5}`。

### 2.7 图元包围盒

> ⚠️ **坑 3**：`getPrimitivesBBox(数组)` 返回的是**所有图元合并后的一个大包围盒**，
> 不是逐图元数组！必须逐个调用：

```javascript
// ❌ 错误用法：const [b1,b2] = await eda.pcb_Primitive.getPrimitivesBBox([id1,id2]);
// ✅ 正确：逐个取
const bb = await eda.pcb_Primitive.getPrimitivesBBox([id]);  // {"minX","minY","maxX","maxY"} (mil)
```

## 3. 修改丝印坐标与角度（并保存生效）

```javascript
// 修改（x/y 单位 mil，rotation 度，API 逆时针为正）
await eda.pcb_PrimitiveString.modify('e288', { x: 3423.23, y: -1156.30, rotation: 45 });
const saveResult = await eda.pcb_Document.save();   // .eprj2 立即落盘

// 复读验证（实测通过：修改后 x/y/rotation 与预期完全一致）
const t = await eda.pcb_PrimitiveString.get('e288');
// t.getState_X() === 3423.2284, t.getState_Rotation() === 45
```

- 位号丝印同理：`eda.pcb_PrimitiveAttribute.modify('e26-e18', { x, y, rotation })`。

## 4. 事务回滚的两条路径（均已实测）

### 4.1 路径 A：编辑器原生命令组（推荐短事务）

> ⚠️ **坑 4**：`rollback/commitCommandGroup` 必须传 `begin` 返回的 `groupId`；
> 同一时间只允许一个打开的命令组——**异常退出前务必 rollback，否则残留组会卡死后续写操作**
> （实测报 `[CONFLICT] 已有打开的命令组 apigroup-...`，需手动 rollback 残留 groupId 解锁）。

```javascript
const { groupId } = await eda.pcb_Document.beginCommandGroup('silksight-transaction');
// ... 任意多次 modify ...
await eda.pcb_Document.rollbackCommandGroup(groupId);   // 全部撤销（实测：坐标/角度精确复原）
// 或 await eda.pcb_Document.commitCommandGroup(groupId);   // 固化
```

实测数据（e288）：修改后 `{3423.23, -1156.30, 45}` → rollback 后精确恢复 `{2923.23, -856.30, 0}` ✅

### 4.2 路径 B：JSON 快照 + 手动恢复（跨会话/持久，本项目 checkpoint 模块采用）

修改前把全部丝印（独立文本 + 位号属性）的 `{id,x,y,rotation}` 存 JSON；
检测到冲突数上升时逐条 `modify` 回写并 `pcb_Document.save()`。
实测恢复误差 0 ✅（两条路径均通过，见 `out/probe/probe4_result.json` 的 `steps`）。

## 5. 导出 PCB 视图为 PNG（整板 + 局部"显微镜"）

### 5.1 整板导出（稳定可用）

```javascript
function toB64(b){return new Promise((res)=>{const fr=new FileReader();
    fr.onload=()=>res(String(fr.result).split(',')[1]||'');fr.readAsDataURL(b);});}

await eda.pcb_Document.zoomToBoardOutline();
const img = await eda.dmt_EditorControl.getCurrentRenderedAreaImage(tabId);  // Blob
return { b64: await toB64(img) };   // CLI 侧 base64 解码存为 .png
```

实测 191986 bytes / 737x608 PNG，渲染完整（丝印、位号、网络名清晰）。

### 5.2 局部"显微镜"裁剪

> ⚠️ **坑 5**：`zoomToRegion(left,right,top,bottom,tabId)` 在 headless 会话下行为不稳定
> （两次实测分别得到"更远的全景"与"无变化"）。**改用 `zoomTo` + 缩放比自校准**，稳定可复现：

```javascript
// zoomTo(x, y, scaleRatio, tabId)：x/y 为 mil 中心坐标；
// 返回的 viewport 单位是 0.01inch（=10mil），先探测再校准：
const vt = await eda.dmt_EditorControl.zoomTo(cx, cy, 800, tabId);
const w0 = (vt.right - vt.left) * 10;                       // 当前视口实际宽度(mil)
const s2 = Math.round(800 * w0 / targetWidthMil);           // 校准后的缩放比
await eda.dmt_EditorControl.zoomTo(cx, cy, s2, tabId);
// 实测：目标 800mil 宽 → 校准 s2=9 → 实际视口 819mil ✓
await new Promise(r => setTimeout(r, 300));                 // 等待重渲染
const img = await eda.dmt_EditorControl.getCurrentRenderedAreaImage(tabId);
```

实测局部图（U1/P2/D1 区域）：丝印、焊盘编号、网络名全部清晰可辨，
可直接供多模态模型审查（样本：`out/probe/img/crop.png`、整板 `out/probe/img/full.png`）。

> 本机未装 PDF/SVG 导出专用链路，PNG 直出已满足闭环需求；SVG/PDF 如后续需要可再探
> `PCB_ManufactureData` 的 Gerber/图纸导出族。

## 6. 可复用结论（供阶段二模块设计）

| 模块 | 依赖的已验证 API |
| --- | --- |
| `lceda_bridge.py` | `doctor` / `open --headless` / `invoke --code-file` / `session close --destroy`；只解析 stdout，检查 `ok` |
| `geometry_gate.py` | `pcb_Primitive{String,Pad,Via,Component,Attribute}.getAll()` + 状态方法；`pcb_Primitive.getPrimitivesBBox([单个id])`；板框 `polyline.getState_Polygon()`（layer 11） |
| `checkpoint.py` | JSON 快照 + `modify()` 回写（路径 B），命令组（路径 A）做单轮内原子性 |
| `visual_cropper.py` | `zoomTo` 自校准 + `getCurrentRenderedAreaImage` + base64 |
| `workflow.py` | `dmt_Pcb.getAllPcbsInfo` → `openDocument` → `waitForDocumentReady` → 操作 → `pcb_Document.save()` → `session close --destroy` |

## 7. 坑清单汇总

1. 未打开 PCB 文档标签页时 `getAll()` 返回 null → 先 `openDocument` + `waitForDocumentReady`。
2. 位号丝印在 `pcb_PrimitiveAttribute`（Key=Designator，父图元=器件），rotation 需 `% 360` 归一。
3. `getPrimitivesBBox` 数组入参返回合并包围盒，逐图元需逐个调用。
4. 命令组必须持有 `groupId` commit/rollback；残留未关闭的组会 `[CONFLICT]` 阻塞后续写操作。
5. headless 下 `zoomToRegion` 不可靠；用 `zoomTo(x,y,scale)` + viewport 自校准替代。
6. `openDocument` 参数是 `documentUuid` 字符串；tabId 形如 `<pcbUuid>@<projectUuid>`。
7. 丝印文本含 `\n` 多行与中文字符，bbox 计算与展示时需保留原文（JSON UTF-8）。
