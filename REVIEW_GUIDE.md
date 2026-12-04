# SilkSight-Agent 评审导读（给评审模型 / 评审人）

> 本包是「嘉立创EDA AI驱动硬件开发 工具生态热身赛（AI Agent 赛道）」参赛项目
> **SilkSight-Agent** 的阶段性交付快照，供 AI 模型评审。
> 核心理念：**几何硬门禁 + 局部视觉反馈 + 事务回滚** 的 PCB 丝印精修闭环。

## 一句话概括

在真实嘉立创 EDA 专业版工程上，用 `lceda-pro` CLI 桥接读取 PCB 几何 → 确定性几何门禁检出
丝印压焊盘/压过孔/互叠/越板框 4 类硬冲突 → 局部"显微镜"裁剪并编号标注供多模态模型审查 →
执行修改 → 复查冲突数：下降则继续、上升则**自动回滚事务快照** → 输出 HTML 前后对比报告。

## 建议评审顺序

1. **README.md** —— 架构与快速开始。
2. **docs/phase1_report.md** —— 本次冒烟测试的完整报告（数据、三组运行、质检结论、已知边界）。
   *这是评审主文档*。
3. **docs/api_probe.md** —— 阶段一对 lceda-pro 扩展 API 的实测探针记录（可运行 JS 片段 + 真实
   返回 JSON 样本），体现 API 事实核对。
4. **代码**（src/ 共 8 个 Python 模块 + 5 个 JS 片段），重点：
   - `src/geometry_gate.py`：确定性硬门禁。看 4 类冲突判定、注释文本豁免（annotation_outside_margin）、
     可解释的 detail 字符串与 severity 分级。
   - `src/checkpoint.py`：事务快照/回滚判据 `should_rollback`（冲突数与 score 双指标）。
   - `src/adjuster.py`：启发式提案 + 提案互识（`pending` 参数，避免一轮内互造新冲突）。
   - `src/workflow.py`：闭环编排，含 `--prepare-only` / `--review-dir` 注入式视觉审查。
   - `src/lceda_bridge.py`：CLI 封装（stdout/stderr 分离、`ok` 字段校验、磁盘看门狗）。
5. **运行证据**（evidence/）：
   - `e2e_heuristic/`：修复前的失败运行 —— 门禁检出 18 冲突，启发式推高到 139，
     **事务回滚三连触发**（workflow.log），守住底线；这正是回滚机制的价值实证。
   - `e2e_vision/`：视觉审查闭环 —— 注入 4 条视觉建议 4→1，启发式兜底 1→0，全程无回滚。
   - `heuristic4_result.json`：纯启发式 4→0。
   - 图片：`before_full.png` / `after_full.png`（整板前后）+ 4 张 `baseline_cluster0*_annotated.png`
     （红框=冲突丝印、黄框=被压焊盘、带编号徽标）。
   - `report.html`：浏览器打开即见前后对比。

## 关键数据速览

| 运行 | 冲突变化 | score | 执行修改 | 回滚 |
|---|---|---|---|---|
| 修复前启发式（e2e_heuristic） | 18 → 139（恶化，被拦截） | — | 54 | **3 次自动回滚** |
| 修复后纯启发式（e2e_heuristic4） | **4 → 0** | 295.7 → 0 | 4 | 0 |
| 视觉审查闭环（e2e_vision） | **4 → 1 → 0** | 295.7 → 207.4 → 0 | 5 | 0 |

独立子代理视觉质检：**PASS-with-notes**（before 中 R1/R2/R7/C5 叠焊盘与几何数据吻合；
after 无新问题；notes：建议补 after 侧局部放大对比图、标注徽标与框线轻微重叠）。

## 已知边界（如实声明）

- 测试样本无过孔（vias=0），"压过孔"路径目前仅由单元测试覆盖。
- 视觉审查链路本次用"注入式"验证（人工/代理读图产出 `vlm_review_r1.json` 再喂回闭环）；
  `vlm_client.py` 已支持 OpenAI 兼容多模态 API，待接真实 Key 做多模型对比。
- 磁盘看门狗：`src/lceda_bridge.py` 每次 CLI 调用前检查 `.watchdog/STOP` 标记，磁盘低于
  阈值可外部落标记截停一切任务。

## 复现方式（Fedora + lceda-pro）

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python tests/make_case1_messy.py   # 生成乱丝印样本
.venv/bin/python main.py --project tests/fixtures/case1_messy.eprj2 \
    --run-dir out/demo --no-vlm --max-rounds 4   # 纯启发式闭环
.venv/bin/python main.py --project tests/fixtures/case1_messy.eprj2 \
    --run-dir out/demo2 --prepare-only           # 只出基线+红框图，供视觉审查
.venv/bin/python main.py --project tests/fixtures/case1_messy.eprj2 \
    --run-dir out/demo2 --review-dir out/demo2 --max-rounds 2  # 注入审查建议跑闭环
```

## 包内容与版本

- git 提交：`e9faaba`(脚手架) → `14c100a`(阶段一 探针) → `5e9c8a4`(阶段二 MVP) →
  `b394290`(阶段三 冒烟测试+报告)
- 未包含：`.venv/`、`.git/`、原始示例工程 fixture（5.9MB 二进制，非本团队成果）、
  中间裁剪图与 probe 全量产物。
