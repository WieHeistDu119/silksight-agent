# SilkSight-Agent

基于「几何硬门禁 + 局部视觉反馈 + 事务回滚」闭环的 PCB 丝印智能精修助手。

参加：嘉立创EDA AI驱动硬件开发 工具生态热身赛（AI Agent 赛道）。

## 架构

```
读取 PCB ──► geometry_gate（确定性硬几何门禁，4 类硬冲突 + 朝向规范化检查）
              │                    │
              │                    └─► header_annotator（排针/接口网络名丝印补全）
              │
              ├─► visual_cropper（局部"显微镜"裁剪 + 编号红框标注 + 图例映射）──► vlm_client（多模态审查）
              │                                                                  │
              └──────────── checkpoint（事务快照）◄── 调整指令（VLM/启发式）◄──────┘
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
  vlm_client / header_annotator / report / workflow）+ `src/js/` 官方扩展 API 片段
- `skills/silksight/SKILL.md` — Agent Skill 定义（DSH / Claude Code / Cursor 可直接调用）
- `scripts/benchmark_models.py` — 多模态模型横向对比（case3）
- `docs/` — API 探针报告（api_probe.md）、阶段报告（phase1_report.md / phase2_report.md）
- `tests/` — 单元测试（`python -m unittest discover -s tests`）+ 测试工程制造脚本
- `tools/` — 开发辅助脚本（磁盘看门狗等）

## 环境

- Fedora Linux + 嘉立创EDA 专业版（lceda-pro CLI）
- Python ≥3.10（项目内 `.venv`）：`pip install -r requirements.txt`

## 快速开始

```bash
# 0) 确认 CLI 桥接在线
lceda-pro doctor

# 1) 制造测试工程（原件永不修改，全部在副本上操作）
.venv/bin/python tests/make_case1_messy.py    # case1：乱丝印（压焊盘/互叠/越框/旋转混乱）
.venv/bin/python tests/make_case2_vias.py     # case2：真实过孔 + 压过孔冲突

# 2) 一键闭环（几何修复 + 朝向精修 + 接口丝印补全）
.venv/bin/python main.py --project tests/fixtures/case1_messy.eprj2 \
    --run-dir out/case1 --no-vlm --polish-pass
.venv/bin/python main.py --project tests/fixtures/case2_vias.eprj2 \
    --run-dir out/case2 --no-vlm --annotate-headers --polish-pass

# 3) 视觉审查闭环（多模态）
.venv/bin/python main.py --project tests/fixtures/case1_messy.eprj2 \
    --run-dir out/vision --prepare-only          # 出基线红框图 + 审查输入
#   → 多模态模型/人按 vlm_review_input.json 的 legend 给出 vlm_review_r1.json
.venv/bin/python main.py --project tests/fixtures/case1_messy.eprj2 \
    --run-dir out/vision --review-dir out/vision --max-rounds 2

# 4) 多模型横评（case3）
.venv/bin/python scripts/benchmark_models.py   # 无 key 自动干跑并列出待填环境变量
```

## 目标验收表

| # | 验收项 | 命令/产物 | 通过标准 | 状态 |
|---|---|---|---|---|
| 1 | API 探针 | `docs/api_probe.md` | 6 大能力均有可运行 JS + 真实返回样本 | ✅ |
| 2 | 4 类硬冲突门禁 | `python -m unittest discover -s tests` | 合成几何全检出（压焊盘/过孔/互叠/越框） | ✅ |
| 3 | 事务回滚 | `out/e2e_heuristic/workflow.log` | 恶化轮自动回滚、丝印零丢失 | ✅（三连回滚实证） |
| 4 | 乱丝印修复 | `main.py … case1_messy --no-vlm` | 冲突清零、退出码 0 | ✅（4→0） |
| 5 | 朝向规范化 | `… --polish-pass` | 180/270/45° 全部规范为 0/90°；引入新冲突被回滚拦截 | ✅ |
| 6 | 真实过孔实测 | `make_case2_vias.py` + `… case2_vias` | vias>0 的 silk_over_via 端到端修复 | ✅（4→0，含 2 压过孔） |
| 7 | 接口丝印补全 | `… --annotate-headers` | 排针网络名标注自动创建且 0 新冲突（fail-safe） | ✅（15 条） |
| 8 | 视觉审查闭环 | `--prepare-only` + `--review-dir` | VLM 建议→执行→复查全链路 + 图例映射防认错邻居 | ✅（4→1→0） |
| 9 | 报告质量 | `report.html` | 段可定制、无断链（硬校验）、JSON 明细折叠 | ✅ |
| 10 | 多模型横评 | `scripts/benchmark_models.py` | ≥2 模型对比表（MD/HTML）；无 key 干跑可用 | ✅（干跑；key 待填） |
| 11 | Agent Skill | `skills/silksight/SKILL.md` | 触发条件/调用/验收三要素完整 | ✅ |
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
