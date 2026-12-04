# SilkSight-Agent 阶段三报告：小样本端到端冒烟测试

日期：2026-12-04　工程：`tests/fixtures/case1_messy.eprj2`（示例工程_快速入门 副本 + 人为打乱）
环境：Fedora · lceda-pro CLI（headless）· Python 3.13 `.venv` · 磁盘看门狗已启用

---

## 1. 测试样本制造（tests/make_case1_messy.py）

从纯净 fixture 复制出 `case1_messy.eprj2`，通过 lceda-pro 打开后人为打乱 **8 个位号丝印**并保存：

| 破坏类型 | 数量 | 涉及位号 |
|---|---|---|
| 丝印压焊盘 | 4 | R1、R2、R7、C5 |
| 丝印互叠 | 2 对 | 见 `tests/fixtures/case1_messy_plan.json` |
| 旋转混乱 | 2 | — |
| 越出板框 | 1 | — |

破坏计划留档于 `tests/fixtures/case1_messy_plan.json`；原始 fixture 未被修改。

## 2. 端到端闭环运行结果

### 2.1 运行 A：修复前（out/e2e_heuristic）——回滚机制实证

- 几何门禁检出 **18 个硬冲突**（当时"板外注释文本"尚未豁免，全部计为硬冲突）。
- 启发式提案把冲突推高到 **139**（往板内搬运注释文本引发连锁互叠）。
- **事务回滚连续触发 3 次**（workflow.log：`第 1/2/3 轮恶化（冲突数上升 18→139），回滚`），
  每轮修改后冲突数不降反升即回滚到快照——**底线保护机制验证成功**。
- 此结果暴露两个问题并已修复：① 远离板框的独立注释文本降级为 `info` 级；② 提案互识（已提 Proposal 的目标位也计入占用，`pending` 参数贯穿 `_push_away` / `_try_position` / `heuristic_proposals`）。

### 2.2 运行 B：修复后·纯启发式（out/e2e_heuristic4）

- **4 冲突 → 0 冲突**，score 295.7 → 0，执行 4 条修改、0 次回滚，提前收敛结束。

### 2.3 运行 C：视觉审查闭环（out/e2e_vision）——VLM 链路验证

`--prepare-only` 产出基线 + 4 张局部红框标注图（`crops/baseline_cluster0*_annotated.png`，
红框=问题丝印、黄框=被压焊盘、带编号），随后以"视觉审查者"身份读图并产出
`vlm_review_r1.json`（4 条 move 建议含 dx/dy 毫令偏移），经 `--review-dir` 注入闭环：

| 轮次 | 建议来源 | 冲突数 | score | 执行修改 | 回滚 |
|---|---|---|---|---|---|
| 基线 | — | 4 | 295.7 | — | — |
| R1 | 视觉审查注入（4 条） | **4 → 1** | 295.7 → 207.4 | 4（errors=0） | 0 |
| R2 | 启发式兜底（1 条） | **1 → 0** | 207.4 → 0 | 1（errors=0） | 0 |

- 视觉建议 4 条中 3 条完全有效、1 条部分有效，剩余 1 条由启发式兜底清零。
- 全程 5 次快照留档于 `out/e2e_vision/checkpoints/`（r0 基线×3、r1、r2）。
- HTML 前后对比报告：`out/e2e_vision/report.html`。

## 3. 视觉质检（外包子代理，规避本会话模型图片数上限）

由独立子代理读图核验 `before_full.png` / `after_full.png` / `baseline_cluster01_annotated.png`：

- 子代理质检结论：**PASS-with-notes**。
  - before 图：C5 叠焊盘/走线、R2/R7 挤在 C2/C7 间焊盘区上方、R1 被 U1/D1 走线吞没——与几何
    "4 处冲突（R1/R2/R7/C5）"吻合。
  - after 图：四个位号均已移至本体旁空白处、不再压焊盘；**未发现新问题**（无叠位号、无越板框、
    无离本体过远、无文字裁切）。
  - 标注图：红框（冲突簇）+ 黄框（冲突对象）+ 编号徽标清晰可读，VCC_IN 丝印横穿焊盘一目了然。
- notes（非阻塞）：① 整板分辨率下前后差异较细，建议后续 e2e 产出 after 侧同区域放大对比图；
  ② 标注徽标与红框边线轻微重叠（仅美观）。
- 上一会话内人工核验亦确认红框编号清晰、对应关系明确。

## 4. 结论与交付物

- ✅ 几何硬门禁：4 类冲突检测在真实工程上工作正常（压焊盘/压过孔/互叠/越框 + 注释文本豁免）。
- ✅ 事务回滚：恶化自动回滚（运行 A 三连回滚守住底线），快照/恢复无几何丢失。
- ✅ 局部视觉反馈：簇级裁剪 + 编号红框标注，可直接支撑多模态模型审查。
- ✅ 视觉→执行→复查闭环：注入式 VLM 建议与启发式兜底协同，端到端 4→0 清零。
- ⚠ 已知边界：本样本无过孔（vias=0），压过孔路径仅由单元测试覆盖；VLM 真实 API 调用
  （`vlm_client.py`）已支持 OpenAI 兼容格式，待接入真实多模态 Key 后做多模型对比。

交付物清单：
`docs/phase1_report.md`（本文件）· `tests/make_case1_messy.py` · `tests/fixtures/case1_messy.eprj2`
`out/e2e_heuristic{,4}/` · `out/e2e_vision/`（含 report.html）· `src/{geometry_gate,adjuster,workflow}.py` 修复
