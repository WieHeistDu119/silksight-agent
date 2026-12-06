---
name: silksight
description: PCB 丝印智能精修：几何硬门禁（压焊盘/压过孔/互叠/越板框）+ 局部视觉红框标注 + 事务回滚闭环，基于嘉立创EDA专业版 lceda-pro CLI。自身不做 Harness、不强制配 API Key——通过标准握手协议（--prepare-only / vlm_review_input.json / --review-dir）适配任意支持识图与子代理的宿主。当需要修复 PCB 丝印冲突、规范化位号朝向、自动补全排针/接口网络名标注、或对丝印做可读性精修时使用。
---

# SilkSight-Agent · PCB 丝印精修 Skill

## 架构定位（去中心化 · 宿主无关）

本项目**不是又一个 Agent 框架**，而是：

- **确定性 EDA 执行引擎**：几何硬门禁、修改执行、事务回滚全部是规则代码，不依赖任何模型；
- **标准视觉握手协议**：引擎产出「红框标注图 + `vlm_review_input.json`（含图例映射表）」，
  宿主任意具备识图能力的主体（主代理本人 / 子代理 / 人）填回 `vlm_review_r<N>.json`，
  引擎负责执行、复查与回滚；
- **零 Key 即可用**：不配任何 API Key、不写 base_url，靠宿主自带的识图能力完成视觉闭环；
  `vlm_client.py` / `config.yaml` 仅为「无宿主 / CI 批量横评」的可选后端。

因此 DSH、Claude Code、Cursor、OpenCode 等宿主一视同仁：**宿主 = 眼睛 + 手，
SilkSight = 确定性引擎 + 安全护栏**。

## 触发条件

- 用户要求「修复/整理/精修 PCB 丝印」「位号压焊盘」「丝印互叠」「位号朝向混乱」
- 用户要求「给排针/接口加网络名标注」「丝印补全」
- 上游 Agent / CI 需要结构化的丝印冲突检查与修复结果（JSON + 退出码）

## 第 0 步：环境预检（必做，防磁盘风暴）

`ensure_editor.sh` 与 `SKILL.md` 同目录（下称 `$SKILL`），Linux 下直接运行：

```bash
bash "$SKILL/ensure_editor.sh"
# 期望输出含 "connected":true 并 exit 0
```

> **平台差异**：`ensure_editor.sh` 是 **Linux（含 systemd）** 的无头防崩溃预检脚本。
> **Windows / macOS** 用户不需要它——直接打开嘉立创EDA 专业版客户端，
> 然后在终端执行 `lceda-pro doctor`，确认输出 `"connected":true` 即可，
> 后续命令照常使用。

⚠️ **危险红线**：严禁在沙箱内直接拉起编辑器 GUI——Chromium 崩溃会触发
~10GB coredump 磁盘风暴（磁盘看门狗只能事后截停）。要用 `ensure_editor.sh`
经 systemd 用户服务 `lceda-headless`（LimitCORE=0，崩溃零 coredump）拉起
headless 实例；想看窗口走 `main.py --visible`（由引擎以受控方式打开）。

已知的三个环境坑（症状 → 处置）：

| 症状 | 根因 | 处置 |
|---|---|---|
| 沙箱内 `doctor` 连不上，宿主机却正常 | 桥接 socket 落在 `os.tmpdir()`，沙箱每命令私有 `/tmp` 看不到 | 用可写目录启动编辑器：`SILKSIGHT_HOME=<可写目录> bash $SKILL/ensure_editor.sh` |
| `open` 卡住/renderer 永不注册命令空间 | Electron profile 被崩溃实例写坏 | 把 `~/.config/LCEDA-Pro` 迁走（如 `.broken.<日期>`）换新 profile，重跑预检 |
| 反复 `open` 超时但 doctor 正常 | 残留会话堆积 | `lceda-pro session list` 清掉非本人会话后重试 |

## 前置条件

1. 第 0 步预检通过（`connected:true`）。
2. **严禁修改原始工程**：只对工程副本操作（`.eprj2` 单文件 / `.eprj3` 文件夹
   工程均可，先 `cp -r` 复制）。
3. Python 依赖：`pip install -r requirements.txt`（openai / pillow / pyyaml）。

## 路径约定

- `$SKILL`：本 Skill 所在目录（含 `SKILL.md`、`ensure_editor.sh`）。
- `$SK`：SilkSight-Agent 引擎仓库根目录 —— `<SILKSIGHT_REPO>`。
  用 `bash install.sh --repo <你的克隆路径>` 安装时，本占位符会被自动替换为
  本机绝对路径；若手工复制本文件，请自行把占位符替换为你的实际克隆路径。
- 虚拟环境：`$SK/.venv`（下述命令统一用 `$SK/.venv/bin/python`）。

## 默认主流程：零 Key 子代理视觉闭环（推荐）

### 第 1 步：主代理产出「审查输入」

```bash
cd "$SK"
"$SK/.venv/bin/python" main.py --project <工程副本.eprj2/.eprj3> \
    --run-dir out/run1 --prepare-only
```

产物（`out/run1/`）：
- `crops/baseline_cluster0*_annotated.png`：局部红框标注图（红框=冲突丝印、
  黄框=被压对象、蓝框=所属器件、编号徽标）
- `vlm_review_input.json`：冲突清单 + **legend 映射表**（编号 → silk_id /
  位号文本 / 所属器件 / 当前角度 / 检出问题）+ 现成的 legend_text

**健康板快路径**：若输出 `冲突: N → N` 且 N=0（board 本来就干净，legend 为空
是正常的），**不要派视觉子代理**（没东西可审，子代理只会得到空 items）——
直接走精修增强：`--no-vlm --annotate-headers --polish-pass`，再可选派子代理
对 `crops/before_full.png` 做一次整体可读性目检即可。

### 第 2 步：主代理派发「视觉审查子代理」

派发一个**独立子代理**（隔离图像上下文，避免污染主代理的推理），
把下面这段提示词模板连同图片路径一起发给它：

> 【视觉审查子代理提示词模板】
>
> 你是 PCB 丝印质量审查专家。请使用你当前可用的图像读取工具依次查看以下图片：
> （逐张列出 out/run1/crops/baseline_cluster0*_annotated.png 的绝对路径）
>
> 【图中编号说明】每张图中：红框=待审丝印，黄框=被压焊盘/过孔或互叠的另一丝印，
> 蓝框=所属元器件；编号徽标（红底/黄底小方块内的数字）对应下面的映射表。
>
> （此处粘贴 vlm_review_input.json 中的 legend_text 字段全文——
>   形如「- 编号1：丝印 silk_id=e30-e13（位号「R1」），所属器件 D1，
>   当前角度 0°；检出问题：…」）
>
> 请逐个编号审查：该丝印是否确实与黄框对象冲突？冲突是否需要修复？
> 只输出 JSON（不要 markdown 代码块），格式：
> {"items": [
>   {"no": 1,
>    "verdict": "conflict",     // conflict=确有冲突 | false_positive=误报 | acceptable=可接受
>    "reason": "一句话理由（请引用你实际看到的红框/黄框内容）",
>    "suggestion": {            // 仅 verdict=conflict 时给出
>       "silk_id": "必须逐字使用映射表中给出的 silk_id，禁止按相邻器件猜测",
>       "action": "move",       // move | rotate | move+rotate
>       "dx_mil": 0, "dy_mil": 0,   // 相对当前位置的位移（mil，板卡单位）
>       "rotation": null}}      // 建议角度（度），null=不变
> ]}
>
> 位移原则：让丝印完整落在空白处，不压焊盘/过孔/其他丝印，不越出板框，
> 且保持紧邻所属器件（不要为了躲开冲突而飘到板子另一头）。
> 把最终 JSON 写入文件：<run_dir>/vlm_review_r1.json（UTF-8）。

子代理产出：`out/run1/vlm_review_r1.json`。

### 第 3 步：主代理执行修改并复查

```bash
"$SK/.venv/bin/python" main.py --project <工程副本.eprj2/.eprj3> \
    --run-dir out/run1 --review-dir out/run1 --max-rounds 2
# 若用户同时要求补全排针功能丝印、或规范位号朝向，
# 直接在上面这条命令后追加：--annotate-headers --polish-pass
```

引擎自动：执行子代理建议 → 复查硬门禁（**恶化即事务回滚**）→ 第 2 轮用
启发式兜底剩余冲突 → 产出 `report.html`（整板前后 + 局部红框→绿框对比）。
退出码：0=冲突清零 · 1=失败 · 2=仍有遗留 · 3=磁盘看门狗截停。

### 多轮注入

若第 1 轮后仍有遗留冲突，主代理再派子代理审查 `crops/r2_cluster*_annotated.png`
（图例映射在 `vlm_review_input.json` 同位置），写 `vlm_review_r2.json`，
再跑一次第 3 步即可。

## 其他常用命令

```bash
# 纯几何修复 + 朝向规范化精修（完全不看图）
"$SK/.venv/bin/python" main.py --project <副本> --run-dir out/run2 --no-vlm --polish-pass

# 排针/接口功能丝印自动补全（$1N 内部网络名跳过，重复网络名/邻近已有同文本自动去重）
"$SK/.venv/bin/python" main.py --project <副本> --run-dir out/run3 --no-vlm --annotate-headers

# 可见编辑器模式（录演示视频用：GUI 实时观察丝印移动，配 --keep-open 不关窗口）
"$SK/.venv/bin/python" main.py --project <副本> --run-dir out/demo --visible --keep-open --no-vlm

# 结构化输出供上游串联
"$SK/.venv/bin/python" main.py --project <副本> --run-dir out/run6 --json-out out/run6/result.json
```

常用参数：`--sections summary,diff,crops,annotations,unresolved,details`（报告段增删）、
`--no-report`（不出网页）、`--max-rounds N`、`--debug`。

## 可选后端：无宿主 / CI 批量横评（不推荐日常使用）

`vlm_client.py` + `config.yaml` 提供 OpenAI 兼容的环内 VLM 调用（不派子代理、
引擎自己看图），仅用于：无交互宿主的 CI 环境、`scripts/benchmark_models.py`
多厂商横评（case3）。需要为某模型 `export` 其 `api_key_env` 声明的环境变量。
日常使用请走上面的零 Key 子代理流程——那才是本项目的主架构。

## 输出物（run-dir 内）

| 文件 | 说明 |
|---|---|
| `result.json` | 结构化结果：before/after 统计、冲突明细、rounds、polish_applied、header_annotations |
| `report.html` | 前后对比报告（整板 + 局部红框→绿框簇对比 + 未解决清单） |
| `crops/` | 局部标注图：baseline_*（红框=冲突）、after_*（绿框=已解决） |
| `vlm_review_input.json` | 审查输入：冲突 + 编号→silk_id/器件/角度映射表（legend） |
| `vlm_review_r<N>.json` | 子代理/人/VLM 填回的审查建议 |
| `changes.json` / `workflow.log` / `checkpoints/` | 修改记录 / 日志 / 事务快照 |

## 验收方式

1. `result.json` 的 `after.stats.conflicts_total == 0`（或退出码 0）；
2. `report.html` 无断链（所有 `<img>` 指向真实文件，report.py 已内置硬校验）；
3. 修复前后的丝印数量不变（`silk_total` 一致——只挪位置/转角度，不删丝印）；
4. 若有 `rollback_notes`：说明某轮恶化被自动回滚，属于事务保护的正常证据；
5. 图形验收：`crops/after_*_annotated.png` 绿框丝印不再压焊盘/过孔。

## 安全机制（务必保留）

- stdout/stderr 严格分离：lceda-pro 的 Gtk 警告在 stderr，只解析 stdout JSON 的 `ok` 字段；
- 磁盘看门狗：任何时刻在仓库根创建 `.watchdog/STOP` 文件即可截停所有任务；
- 事务回滚：每轮修改前快照，冲突数不降反升自动恢复；
- 所有修改仅针对工程副本，原工程文件永不触碰。
