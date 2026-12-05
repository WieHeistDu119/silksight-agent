---
name: silksight
description: PCB 丝印智能精修：几何硬门禁（压焊盘/压过孔/互叠/越板框）+ 局部视觉红框标注 + 事务回滚闭环，基于嘉立创EDA专业版 lceda-pro CLI。当需要修复 PCB 丝印冲突、规范化位号朝向、自动补全排针/接口网络名标注、或对丝印做可读性精修时使用。
---

# SilkSight-Agent · PCB 丝印精修 Skill

## 触发条件

- 用户要求「修复/整理/精修 PCB 丝印」「位号压焊盘」「丝印互叠」「位号朝向混乱」
- 用户要求「给排针/接口加网络名标注」「丝印补全」
- CI/上游 Agent 需要结构化的丝印冲突检查与修复结果（JSON + 退出码）

## 前置条件

1. 本机已安装嘉立创EDA专业版 CLI `lceda-pro`（先跑 `lceda-pro doctor` 确认桥接在线）。
2. **严禁修改原始工程**：只对工程副本操作（先 `cp 原件.eprj2 副本.eprj2`）。
3. Python 依赖：`pip install -r requirements.txt`（openai / pillow / pyyaml）。

## 仓库位置（本机）

仓库根目录：`/home/wieheistdu/Mein/自创项目/嘉立创/silksight-agent`
（下称 `$SK`；下述命令均 `cd "$SK"` 后执行，或用绝对路径调用 `"$SK/main.py"`）。
虚拟环境：`$SK/.venv`（已装好依赖，直接用 `$SK/.venv/bin/python`）。

## 调用命令

全部在 `$SK` 目录下执行：

```bash
# 1) 完整闭环：几何门禁 → 局部红框图 → 修复 → 复查/回滚 → HTML 报告
#    退出码：0=冲突清零 1=运行失败 2=仍有遗留冲突 3=磁盘看门狗截停
"$SK/.venv/bin/python" main.py --project <工程副本.eprj2> --run-dir out/run1 --no-vlm

# 2) 纯几何修复 + 朝向规范化精修（硬冲突清零后追加 polish 轮）
"$SK/.venv/bin/python" main.py --project <副本> --run-dir out/run2 --no-vlm --polish-pass

# 3) 排针/接口功能丝印自动补全（$1N 内部网络名自动跳过）
"$SK/.venv/bin/python" main.py --project <副本> --run-dir out/run3 --no-vlm --annotate-headers

# 4) 只出「基线 + 局部红框标注图 + 审查输入」，供多模态模型/人审查
"$SK/.venv/bin/python" main.py --project <副本> --run-dir out/run4 --prepare-only

# 5) 注入视觉审查建议（vlm_review_r1.json / vlm_review_r2.json 放 review-dir）
"$SK/.venv/bin/python" main.py --project <副本> --run-dir out/run4 --review-dir out/run4 --max-rounds 2

# 6) 真实 VLM 审查（需在环境变量提供 API key，见 config.yaml 各模型的 api_key_env）
"$SK/.venv/bin/python" main.py --project <副本> --run-dir out/run5

# 7) 结构化输出供上游串联
"$SK/.venv/bin/python" main.py --project <副本> --run-dir out/run6 --json-out out/run6/result.json
```

常用参数：`--sections summary,diff,crops,unresolved,details`（报告段增删）、
`--no-report`（不出网页）、`--max-rounds N`、`--debug`。

## 输出物（run-dir 内）

| 文件 | 说明 |
|---|---|
| `result.json` | 结构化结果：before/after 统计、冲突明细、rounds、polish_applied、header_annotations |
| `report.html` | 前后对比报告（整板 + 局部红/绿框簇对比 + 未解决清单） |
| `crops/` | 局部标注图：baseline_*（红框=冲突）、after_*（绿框=已解决） |
| `vlm_review_input.json` | 审查输入：冲突 + 编号→silk_id/器件/角度映射表（legend） |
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
