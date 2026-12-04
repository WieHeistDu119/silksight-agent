# SilkSight-Agent 阶段二报告：精修能力扩展与工程化

日期：2026-12-05　基于：第一阶段验收通过（架构 / API 探针 / 事务回滚）
环境：Fedora · lceda-pro CLI（headless）· Python .venv · 磁盘看门狗启用 · 原工程零修改

---

## 1. 第一阶段审阅问题修复（4/4）

| # | 问题 | 修复 | 验证 |
|---|---|---|---|
| 1 | `report.html` 整板图断链（`b_full.name` 缺 `crops/` 前缀） | workflow 统一传 `crops/before_full.png` 等相对路径；report.py 对所有 `<img>` 引用（含 crop 片段）做存在性**硬校验**，缺失即抛错 | case1/case2 报告 10/8 个 img 引用 0 缺失 |
| 2 | 轮次统计 `len(rollback_notes)+1` 不准 | 改为 `len(all_changes)`（实际执行轮数），result 同步加 `rounds` 字段 | case1 报告显示 2 轮（1 修复 + 1 polish） |
| 3 | 报告不可定制、JSON 明细喧宾夺主 | report.py 重构为段寄存器式：`--sections summary,diff,crops,unresolved,details` 自由增删；③ 局部显微镜补齐 **after 侧绿框对比**（同取景重截、绿框=已解决、黄框=仍冲突、每簇一句话摘要）；原始 JSON 折叠进 `<details>`；`--no-report` 只改板不出网页 | 17 个单测含 sections/断链/折叠用例 |
| 4 | VLM 认错邻居（R1 误述为 D1） | `legend_for_crops()`/`legend_text()`：每张标注图的 编号→silk_id/位号/所属器件/当前角度/检出问题 映射表，随 `vlm_review_input.json` 落盘并拼进提示词；config.yaml 审查提示词加「silk_id 必须逐字取自映射表」 | prepare-only 输出含 legend；单测覆盖 |

## 2. 精修能力扩展

### 2.1 朝向规范化 + polish-pass（`--polish-pass`）

- `normalize_rotation()`：任意角度规范到 0°/90°——180°/270° 倒置翻正、45°/135° 斜角就近取整（mod-180 平局规则 45→0、135→90；1080≡0 这类未归一化存储值先取模再判）。
- `orientation_findings()`：非 0/90 朝向检出，**不算硬冲突、不参与回滚判定**（与安全冲突严格分离）。
- polish 轮：硬冲突清零后追加 1 轮 = 朝向规范化（确定性）+ VLM 整板可读性审查（可选，附全丝印花名册）；**引入任何新硬冲突由既有 should_rollback 事务机制自动拦截**。
- case1 实测：修复 4→0 后 polish 规范化 1 条（R3 135°→90°），采纳无回滚。

### 2.2 排针/接口功能丝印自动补全（`--annotate-headers`）

- **接插件判定**：位号前缀命中 P/J/CN/DC/USB 且焊盘带真实网络名——`$1N...` 内部网络名与空网络名自动跳过，IC/阻容不撒网（开发中发现宽松版一次误标 42 条，已收紧并写回归测试）。
- **放置规则**：焊盘成行→文本统一放器件本体另一侧；成列→放列外侧竖直居中；杜绝相邻标注互叠（单焊盘 dx/dy 判向的中间缺陷已修）。
- **创建实测**：`pcb_PrimitiveString.create` 官方 13 参签名（layer 首参 + 字体名第 5 参，BETA），锚点左下对齐——创建后实测 bbox 校正。
- **fail-safe**：创建→校正→复跑门禁→冲突先启发式推离→仍冲突则删除，**绝不留引入冲突的标注**；冲突自检双侧查（新丝印可能在 other_id 一方）。
- case2 实测：15 条功能丝印（P1~P6/DC 等）创建后 **0 新冲突**。

## 3. 工程化

- **退出码契约**：0=清零通过（含 prepare-only）·1=失败·2=遗留冲突·3=看门狗截停；`--json-out` 落结构化结果供上游 Agent/CI 串联。
- **Agent Skill**：`skills/silksight/SKILL.md`（AgentSkills 标准 frontmatter），触发条件/7 种调用姿势/输出物/验收方式/安全机制。
- **unittest 化**：`python -m unittest discover -s tests` 发现 17 个用例全过
  （test_geometry_gate 8 + test_phase2 9：朝向表 / 接插件过滤 / 行列布局 / 内部网络名过滤 / 序列化 / 报告段与断链）。

## 4. 三个测试案例

| 案例 | 工程 | 内容 | 结果 |
|---|---|---|---|
| case1 基础冲突+朝向 | `case1_messy.eprj2`（8 位号打乱） | 压焊盘/互叠/越框/旋转混乱清零 + polish | **4→0**，5 条修改（含 1 朝向），退出码 0（`out/phase2_case1`） |
| case2 真实过孔+接口补全 | `case2_vias.eprj2`（真实插入 4 过孔 + 2 压过孔） | vias>0 端到端 + `--annotate-headers` | **4→0**（含 2 silk_over_via）+ 15 条标注 0 新冲突，退出码 0（`out/case2_e2e`） |
| case3 多模型横评 | `scripts/benchmark_models.py` | ≥2 模型同板对比，MD/HTML 表 | 干跑通过（流水线数据通路验证）；**待填环境变量：`DASHSCOPE_API_KEY`（qwen-vl）、`ZHIPU_API_KEY`（glm-4v）、`OPENAI_API_KEY`（gpt-4o）**，填后 `python scripts/benchmark_models.py` 即出真跑对比表（`out/benchmark_*/benchmark.md`） |

## 5. 提交清单（本阶段）

```
fa0c429 fix(report)   断链修复 + 轮次统计
b5782fd feat(report)  可定制报告 + after 绿框对比 + details 折叠
d962303 feat(vlm)     编号→图元映射表防认错邻居
d9c39e3 feat(polish)  朝向规范化 + --polish-pass
53220d2 feat(cli)     退出码契约 + --json-out + SKILL.md
9200d98 fix(headers)  header_annotator 模块（含布局分类修复）
2a104ed feat(case2)   真实过孔端到端 + 接口补全验证（含 JS 创建脚本与两处 fail-safe 修复）
f735112 feat(case3)   benchmark_models.py
dac92b4 docs(phase2)  README 验收表 + unittest 化 + 本报告
```

## 6. 已知边界

- case3 真跑对比需外部 VLM key（本机未配置，脚本干跑通路已验证并列出待填变量）。
- VLM 实时审查路径与 legend 映射已就绪，但真模型表现需 case3 真跑后评估。
- 过孔样本为脚本插入（net 沿用邻近焊盘），非原始走线产物——语义真实、拓扑人工。
