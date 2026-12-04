# SilkSight-Agent 评审导读（给评审模型 / 评审人）· 第二阶段

> 嘉立创EDA AI驱动硬件开发 工具生态热身赛（AI Agent 赛道）参赛项目
> **SilkSight-Agent** 第二阶段交付快照。
> 核心理念：**几何硬门禁 + 局部视觉反馈 + 事务回滚** 的 PCB 丝印精修闭环。
> 第一阶段审阅提出的 4 个问题已全部修复；新增朝向规范化、接口丝印补全、
> Agent Skill 与多模型横评框架。

## 一句话概括

在真实嘉立创 EDA 专业版工程上：`lceda-pro` CLI 桥接读取 PCB 几何 → 确定性
门禁检出丝印压焊盘/压过孔/互叠/越板框 → 局部"显微镜"裁剪编号标注（附
编号→图元映射表防 VLM 认错邻居）→ VLM/启发式修复 → 复查：恶化即**事务回滚**
→ 清零后可选 **polish-pass**（朝向规范化 + 可读性精修）→ 可选 **接口网络名
丝印自动补全** → 段可定制的 HTML 报告。

## 建议评审顺序

1. **docs/phase2_report.md** —— 本阶段主文档：4 项修复、polish/annotate-headers
   实测数据、三个测试案例、提交清单、已知边界。
2. **docs/phase1_report.md** —— 第一阶段冒烟测试（含三连回滚实证）。
3. **README.md** —— 12 项目标验收表（含状态与实测数据）+ 一键复现命令。
4. **代码**（重点）：
   - `src/geometry_gate.py`：4 类硬冲突 + `normalize_rotation()`/`orientation_findings()`
     （朝向问题与安全冲突严格分离，不参与回滚判定）。
   - `src/header_annotator.py`：接插件判定（P/J/CN/DC/USB 前缀，`$1N` 内部名
     跳过）→ 行/列布局放置 → 创建后实测 bbox 校正 → 门禁自检 → 冲突推离或
     删除（fail-safe，绝不留引入冲突的标注）。
   - `src/report.py`：段寄存器式生成 + `<img>` 存在性硬校验。
   - `src/workflow.py`：闭环编排（polish-pass / annotate-headers / prepare-only /
     review-dir 注入 / no_report）。
   - `src/js/create_silk_strings.js`：`pcb_PrimitiveString.create` 官方 13 参
     签名的封装（layer 首参 + 字体名第 5 参，签名已实测并记入 api_probe 探索记录）。
5. **证据**（evidence/）：case1 与 case2 两次端到端的 result/changes/log/JSON
   与关键标注图。

## 关键数据速览

| 验证 | 结果 | 证据 |
|---|---|---|
| case1 乱丝印 + polish | **4 → 0**，含 1 条朝向规范化（135°→90°），退出码 0 | `evidence/phase2_case1/` |
| case2 真实过孔 + 接口补全 | **4 → 0**（含 2 个 silk_over_via，vias=4>0），15 条功能丝印 0 新冲突，退出码 0 | `evidence/case2_e2e/` |
| 第一阶段视觉闭环 | 4 → 1 → 0（VLM 建议 + 启发式兜底） | `evidence/e2e_vision/` |
| 事务回滚实证 | 恶化轮 18→139 被拦截，三连自动回滚 | `evidence/e2e_heuristic/workflow.log` |
| 单元测试 | `python -m unittest discover -s tests` **17 用例全过** | tests/ |
| 报告质量 | case1 10 个 / case2 8 个 `<img>` 引用 0 断链（硬校验） | report.py + 两份 report.html |

## 图片怎么看

- `phase2_case1/crops/baseline_cluster0*_annotated.png`：修复前（红框=冲突丝印、
  黄框=被压对象、编号徽标）。
- `phase2_case1/crops/after_cluster0*_annotated.png`：修复后（**绿框=已解决**），
  与 baseline 同取景，并排看即知每簇改了什么；report.html 里有逐簇一句话摘要。
- `case2_e2e/crops/`：真实过孔冲突修复 + 排针网络名标注（VCC_IN/GND/VO1/VO2…）
  创建后的板面。

## 工程化契约（上游串联）

- 退出码：**0**=硬冲突清零通过（含 prepare-only）·**1**=失败·**2**=仍有遗留·
  **3**=磁盘看门狗截停；`--json-out <path>` 落结构化结果。
- `skills/silksight/SKILL.md`：AgentSkills 标准，DSH / Claude Code / Cursor
  可直接作为 Skill 调用（触发条件 / 7 种调用姿势 / 验收方式齐全）。
- `scripts/benchmark_models.py`：多模态模型横评（case3）。本机未配 VLM key，
  干跑已验证数据通路；待填 `DASHSCOPE_API_KEY`（qwen-vl）、`ZHIPU_API_KEY`
  （glm-4v）、`OPENAI_API_KEY`（gpt-4o）后运行即出 MD/HTML 对比表。

## 已知边界（如实声明）

- case3 真模型对比需外部 VLM key（脚本干跑通过，待填变量已列明）。
- case2 的过孔为脚本插入（net 沿用邻近焊盘，语义真实、拓扑人工）。
- VLM 实时审查路径 + legend 映射已就绪，真模型表现待 case3 真跑评估。

## 安全机制（务必保留）

- 原工程不可变：一切操作针对副本；
- stdout/stderr 严格分离，只解析 stdout JSON 的 `ok` 字段；
- 磁盘看门狗：仓库根创建 `.watchdog/STOP` 即截停一切（低于 15G 自动落标记）；
- 事务回滚 + 标注/精修新增图元的 fail-safe 删除。

## 包内容与版本

git：`e9faaba`(脚手架) → `14c100a`(阶段一探针) → `5e9c8a4`(MVP) →
`b394290`(阶段三冒烟) → `0102a0e`(评审导读) → `fa0c429`…`c56831b`(第二阶段 9 提交)。
未包含：`.venv/`、`.git/`、原始示例工程 fixture、中间裁剪图与 probe 全量产物。
