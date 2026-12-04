# SilkSight-Agent

基于「几何硬门禁 + 局部视觉反馈 + 事务回滚」闭环的 PCB 丝印智能精修助手。

参加：嘉立创EDA AI驱动硬件开发 工具生态热身赛（AI Agent 赛道）。

## 架构

```
读取 PCB ──► geometry_gate（确定性硬几何门禁，4 类冲突）
              │
              ├─► visual_cropper（局部"显微镜"裁剪 + 编号红框标注）──► vlm_client（多模态审查）
              │                                                          │
              └──────────── checkpoint（事务快照）◄── 调整指令 ────────────┘
                              │
                        lceda_bridge（执行移动/旋转 + 保存）
                              │
                       复查冲突数：下降→继续；上升→自动回滚
                              │
                        report（HTML 前后对比报告）
```

## 目录

- `src/` — Python 闭环引擎（bridge / geometry_gate / checkpoint / visual_cropper / vlm_client / report / workflow）
- `docs/` — API 探针报告（api_probe.md）、阶段报告（phase1_report.md）
- `tests/fixtures/` — 嘉立创EDA 示例工程的副本（勿动原件）
- `tools/` — 开发辅助脚本（磁盘看门狗等）

## 环境

- Fedora Linux + 嘉立创EDA 专业版（lceda-pro CLI，V4.1.123）
- Python 3.14（项目内 `.venv`）

## 运行

```bash
.venv/bin/python main.py --project tests/fixtures/示例工程_快速入门.eprj2 --dry-run
```
