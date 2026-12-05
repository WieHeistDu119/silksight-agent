# SilkSight-Agent

**去中心化 · 宿主无关** 的 PCB 丝印智能精修引擎：确定性硬门禁 + 标准视觉握手协议 + 事务回滚。

参加：嘉立创EDA AI驱动硬件开发 工具生态热身赛（AI Agent 赛道）。

## 核心理念：AI 负责看，引擎负责干

本项目**自身不做 Harness、不强制配任何 API Key / base_url**。它交付两样东西：

1. **确定性 EDA 执行引擎**——几何硬门禁（4 类硬冲突）、修改执行、朝向规范化、
   接口丝印补全、事务回滚，全部是规则代码，任何宿主零依赖调用；
2. **标准视觉握手协议**——引擎产出「局部红框标注图 + `vlm_review_input.json`
   （含编号→图元映射表）」，宿主任意具备识图能力的主体（主代理 / 独立子代理 /
   人）填回 `vlm_review_r<N>.json`，引擎负责执行、复查、必要时回滚。

```
  任意宿主（DSH / Claude Code / Cursor / OpenCode / 人）
  ├─ 主代理：跑 main.py --prepare-only
  │            └─► 红框标注图 + vlm_review_input.json（legend 映射表）
  ├─ 视觉审查子代理：读图 + legend ──► vlm_review_r1.json（隔离图像上下文）
  ├─ 主代理：跑 main.py --review-dir
  │            └─► 执行修改 → 复查硬门禁 → 恶化即事务回滚 → report.html
  └─ 重复注入直至冲突清零（每轮一个 vlm_review_r<N>.json）
```

**宿主 = 眼睛 + 手，SilkSight = 确定性引擎 + 安全护栏。**同一套协议在 DSH、
Claude Code、Cursor、OpenCode 上行为一致——这正是「去中心化」的含义：
不把用户锁进任何一家 Agent 平台。

## 架构

```
读取 PCB ──► geometry_gate（确定性硬几何门禁，4 类硬冲突 + 朝向规范化检查）
              │                    │
              │                    └─► header_annotator（排针/接口网络名丝印补全，自动去重）
              │
              ├─► visual_cropper（局部"显微镜"裁剪 + 编号红框标注 + 图例映射）──► 握手协议出料口
              │        └─（可选后端）vlm_client（OpenAI 兼容环内 VLM，CI/横评用）
              │
              └──────────── checkpoint（事务快照）◄── 调整指令（子代理/VLM/启发式）◄──┘
                               │
                         lceda_bridge（执行移动/旋转/创建 + 保存 + 磁盘看门狗）
                               │
                        复查冲突数：下降→继续；上升→自动回滚
                               │
                    （清零后可选）polish-pass：朝向规范化 + 可读性精修
                               │
                         report（HTML 前后对比报告，段可定制）
```

## 目录

- `src/` — Python 闭环引擎（bridge / geometry_gate / checkpoint / visual_cropper /
  vlm_client* / header_annotator / report / workflow）+ `src/js/` 官方扩展 API 片段
  （* 可选后端）
- `skills/silksight/SKILL.md` — Agent Skill 定义（含子代理审查提示词模板），
  DSH / Claude Code / Cursor 等可直接调用
- `scripts/benchmark_models.py` — 多模态模型横向对比（case3，可选后端场景）
- `docs/` — API 探针报告（api_probe.md）、阶段报告（phase1_report.md / phase2_report.md）
- `tests/` — 单元测试（`python -m unittest discover -s tests`）+ 测试工程制造脚本
- `tools/` — 开发辅助脚本（磁盘看门狗等）

## 环境

- Fedora Linux + 嘉立创EDA 专业版（lceda-pro CLI）
- Python ≥3.10（项目内 `.venv`）：`pip install -r requirements.txt`

## 快速开始（默认主流程：零 Key 子代理闭环）

```bash
# 0) 确认 CLI 桥接在线；制造测试工程（原件永不修改）
lceda-pro doctor
.venv/bin/python tests/make_case1_messy.py    # case1：乱丝印（压焊盘/互叠/越框/旋转混乱）

# 1) 主代理：产出审查输入（红框标注图 + legend 映射表）
.venv/bin/python main.py --project tests/fixtures/case1_messy.eprj2 \
    --run-dir out/run1 --prepare-only

# 2) 视觉审查子代理（隔离图像上下文）：读 out/run1/crops/baseline_cluster*_annotated.png
#    + vlm_review_input.json 的 legend_text → 填回 out/run1/vlm_review_r1.json
#    （完整提示词模板见 skills/silksight/SKILL.md）

# 3) 主代理：执行建议 + 复查门禁 + 必要时回滚 + 报告（退出码 0=清零 / 2=遗留）
.venv/bin/python main.py --project tests/fixtures/case1_messy.eprj2 \
    --run-dir out/run1 --review-dir out/run1 --max-rounds 2
```

**没有子代理能力的环境**（纯 CI / 快速验证）可用纯几何模式：

```bash
.venv/bin/python main.py --project tests/fixtures/case1_messy.eprj2 \
    --run-dir out/heuristic --no-vlm --polish-pass        # 4→0，完全零模型
```

## 三个测试案例（一键复现）

| 案例 | 命令 | 预期结果 |
|---|---|---|
| case1 基础冲突+朝向 | `tests/make_case1_messy.py` 后按上面三步跑 | 4 冲突→0，报告无断链，退出码 0 |
| case2 真实过孔+接口补全 | `tests/make_case2_vias.py` 后 `main.py … --no-vlm --annotate-headers` | silk_over_via 修复（vias=4>0），排针网络名标注自动创建且 0 新冲突 |
| case3 多模型横评（可选后端） | `python scripts/benchmark_models.py` | 无 key 自动干跑并列出待填环境变量；配 key 后输出 MD/HTML 对比表 |

## 可选后端：`vlm_client.py` / `config.yaml`

仅两种场景需要它们：① 环境里没有能识图的宿主（纯 CI 流水线想让引擎自己看图）；
② `scripts/benchmark_models.py` 做多厂商兼容性横评（活动加分项）。配法：
`export <config.yaml 中该模型的 api_key_env>=…` 后，`main.py` 不加 `--no-vlm`
即走环内 VLM。**日常使用请走零 Key 子代理主流程**——那才是本项目的主架构。

## 目标验收表

| # | 验收项 | 命令/产物 | 通过标准 | 状态 |
|---|---|---|---|---|
| 1 | API 探针 | `docs/api_probe.md` | 6 大能力均有可运行 JS + 真实返回样本 | ✅ |
| 2 | 4 类硬冲突门禁 | `python -m unittest discover -s tests` | 合成几何全检出（压焊盘/过孔/互叠/越框） | ✅ |
| 3 | 事务回滚 | `docs/phase1_report.md` | 恶化轮自动回滚、丝印零丢失 | ✅（三连回滚实证） |
| 4 | 乱丝印修复 | case1 三步流程 | 冲突清零、退出码 0 | ✅（4→0） |
| 5 | 零 Key 子代理闭环 | `--prepare-only` + `--review-dir` | 无任何 API Key 完成视觉闭环，宿主无关 | ✅ |
| 6 | 朝向规范化 | `… --polish-pass` | 180/270/45° 全部规范为 0/90°；引入新冲突被回滚拦截 | ✅ |
| 7 | 真实过孔实测 | `make_case2_vias.py` + case2 | vias>0 的 silk_over_via 端到端修复 | ✅（4→0，含 2 压过孔） |
| 8 | 接口丝印补全 | `… --annotate-headers` | 排针网络名标注自动创建、去重、0 新冲突（fail-safe） | ✅ |
| 9 | 报告质量 | `report.html` | 段可定制、无断链（硬校验）、JSON 明细折叠 | ✅ |
| 10 | 多模型横评（可选） | `scripts/benchmark_models.py` | ≥2 模型对比表（MD/HTML）；无 key 干跑可用 | ✅（干跑；key 待填） |
| 11 | Agent Skill | `skills/silksight/SKILL.md` | 宿主无关触发/调用/验收三要素完整 | ✅ |
| 12 | 上游可串联 | `--json-out` + 退出码契约 | 0=清零 1=失败 2=遗留 3=看门狗 | ✅ |

## 安全机制

- **原工程不可变**：所有操作针对副本；探针与制造脚本亦不触碰原件。
- **stdout/stderr 严格分离**：lceda-pro 的 Gtk 警告在 stderr，只解析 stdout JSON 的 `ok` 字段。
- **磁盘看门狗**：在仓库根创建 `.watchdog/STOP` 文件即可截停一切任务
  （`tools/` 内有看门狗脚本；磁盘低于 15G 自动落标记）。
- **事务回滚**：每轮修改前快照，冲突数不降反升自动恢复；标注/精修新增图元
  引入冲突即推离或删除，绝不留烂摊子。

## 设计灵感致谢

- 嘉立创EDA 专业版扩展 API 与 CLI（[官方 API 文档](https://prodocs.lceda.cn/api/reference/pro-api.html) /
  [CLI for AI 指南](https://prodocs.lceda.cn/storage/texts/api/guide/cli-for-ai.md)）——本项目的全部"真干活"能力来源；
- [easyeda/easyeda-cli-skill](https://github.com/easyeda/easyeda-cli-skill) 与
  [easyeda/easyeda-api-skill](https://github.com/easyeda/easyeda-api-skill)
  ——开发期命令/API 查询参考（未复制任何源码进本仓库）；
- 「确定性规则打底、多模态模型看图补刀、事务机制兜底」的三层思路，受益于
  形式化验证与 LLM agent 工程的通行实践。
