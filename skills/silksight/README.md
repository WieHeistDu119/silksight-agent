SilkSight-Agent · Agent Skill
=============================

PCB 丝印智能精修 Skill：几何硬门禁（压焊盘 / 压过孔 / 互叠 / 越板框）
+ 局部视觉红框标注 + 事务回滚闭环，基于嘉立创EDA专业版 `lceda-pro` CLI。

设计定位：**自身不做 Harness、不强制配 API Key**。
通过标准握手协议（`--prepare-only` / `vlm_review_input.json` / `--review-dir`）
适配任意支持识图与子代理的宿主（DSH / Claude Code / Cursor / OpenCode）。


一、包内文件
------------

    SKILL.md            Agent Skills 标准定义（触发条件 / 调用命令 / 验收方式）
    ensure_editor.sh    环境预检：确保 lceda-pro 桥接在线（防 GUI 崩溃磁盘风暴）
    install.sh          一键安装到任意宿主的 skills 目录（自动改写仓库路径）
    README.md           本文件


二、依赖（必需）
----------------

1. **引擎仓库**：本 Skill 只是"说明书 + 预检脚本"，真正的执行引擎在
   `silksight-agent` 仓库（`main.py` / `src/`）。安装时用 `--repo` 指向它：

       git clone <你的仓库地址> silksight-agent

2. **嘉立创EDA 专业版**（含 `lceda-pro` CLI，实测 4.1.123.e61f456f）
   - Linux：可直接用 `ensure_editor.sh` 做无头预检；
   - Windows / macOS：打开 EDA 客户端后运行 `lceda-pro doctor`，
     确认输出 `"connected":true` 即可，无需该脚本。
3. **Python 依赖**：在仓库内建好 `.venv` 并

       pip install -r requirements.txt


三、安装
--------

    bash install.sh --repo /path/to/silksight-agent

默认装到 `~/.dsh/skills/silksight`。其他宿主用 `--dest` 指定：

    bash install.sh --repo ~/silksight-agent --dest ~/.claude/skills/silksight
    bash install.sh --repo ~/silksight-agent --dest  ~/.cursor/skills/silksight

`install.sh` 会把 SKILL.md 里写死的仓库路径替换成你实际的 `--repo` 路径，
避免"换了机器路径对不上"。安装后可随时重跑（幂等覆盖）。

安装完成后，在宿主里说一句即可触发：

    用 silksight 修一下 <工程副本>.eprj2 的丝印，接口补上网络名标注


四、使用前必读
--------------

- **先跑预检**：`bash ~/.dsh/skills/silksight/ensure_editor.sh`
  期望输出含 `"connected":true`。它经 systemd 用户服务 `lceda-headless`
  拉起 headless 编辑器（LimitCORE=0）。

- **绝对不要在沙箱里直接拉起编辑器 GUI**：Chromium 崩溃会产生约 10GB
  coredump 磁盘风暴。要看窗口请用 `main.py --visible`（由引擎受控打开）。

- **永不修改原始工程**：只对副本操作（`.eprj2` 单文件 / `.eprj3` 文件夹工程）。

- **磁盘看门狗**：仓库根出现 `.watchdog/STOP` 即截停所有任务。


五、默认主流程（零 Key 子代理闭环）
----------------------------------

    1) 主代理：main.py --prepare-only
       → 红框标注图 + vlm_review_input.json（含编号→silk_id/器件/角度 legend）

    2) 视觉审查子代理：读图 + legend → vlm_review_r<N>.json
       （提示词模板见 SKILL.md，强约束 silk_id 逐字取自 legend）

    3) 主代理：main.py --review-dir <run_dir>
       → 执行修改 → 复查硬门禁 → 恶化即回滚 → report.html

详细命令、参数、验收标准与安全机制见 SKILL.md。


六、许可与致谢
--------------

能力来源：嘉立创EDA 专业版扩展 API 与 CLI
（https://prodocs.lceda.cn/api/reference/pro-api.html）。
开发期命令/API 查询参考 easyeda/easyeda-cli-skill 与 easyeda/easyeda-api-skill，
未复制其源码。
