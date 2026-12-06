#!/usr/bin/env bash
# SilkSight 环境预检（Linux / systemd）
# 确保 lceda-pro 桥接在线；未在线时经 systemd 用户服务拉起 headless 编辑器
# （LimitCORE=0，崩溃零 coredump）。
#
# ⚠️ 危险红线：严禁在沙箱/无显示环境直接拉起编辑器 GUI——Chromium 崩溃可能
#    触发超大 coredump 磁盘风暴。需要窗口请用 `main.py --visible`。
#
# Windows / macOS 用户不需要本脚本：直接打开嘉立创EDA 专业版客户端，
# 然后运行 `lceda-pro doctor` 确认输出 "connected":true 即可。
#
# 可选环境变量：
#   SILKSIGHT_HOME  非空时覆盖 HOME（把编辑器数据目录固定在可写位置，
#                   沙箱里常用；不设置则沿用当前系统的 $HOME）
#   TMPDIR          编辑器日志落盘位置（默认 /tmp）
set -u

# 仅在显式设置且非空时覆盖 HOME——默认保留当前系统 $HOME，避免换机路径不匹配
if [ -n "${SILKSIGHT_HOME:-}" ]; then
    export HOME="$SILKSIGHT_HOME"
    export XDG_DOCUMENTS_DIR="${XDG_DOCUMENTS_DIR:-$HOME/文档}"
    export XDG_CONFIG_HOME="${XDG_CONFIG_HOME:-$HOME/.config}"
    export XDG_CACHE_HOME="${XDG_CACHE_HOME:-$HOME/.cache}"
fi
export PATH="$HOME/.local/bin:$PATH"
# 崩溃零 coredump（失败时静默，不影响预检）
ulimit -c 0 2>/dev/null || true

# ---- 动态定位 lceda-pro：PATH 优先，其次常见安装位置 ----
LCEDA_PRO="$(command -v lceda-pro 2>/dev/null || true)"
if [ -z "$LCEDA_PRO" ]; then
    for candidate in /opt/apps/lceda-pro/lceda-pro /opt/lceda-pro/lceda-pro; do
        if [ -x "$candidate" ]; then
            LCEDA_PRO="$candidate"
            break
        fi
    done
fi
if [ -z "$LCEDA_PRO" ]; then
    echo "LCEDA_PRO_NOT_FOUND: 未找到 lceda-pro。" >&2
    echo "请安装嘉立创EDA 专业版，并确保 lceda-pro 在 PATH 中" >&2
    echo "（或存在于 /opt/apps/lceda-pro/lceda-pro、/opt/lceda-pro/lceda-pro）" >&2
    exit 127
fi

LOG="${TMPDIR:-/tmp}/lceda-headless.log"

R=$(timeout 20 "$LCEDA_PRO" doctor 2>/dev/null | tr -d '\n')
echo "$R"
echo "$R" | grep -q '"connected":true' && exit 0

# 未在线 → 优先 systemd 用户服务（开机自启、崩溃自动重启）；否则后台拉起
systemctl --user start lceda-headless 2>/dev/null || {
    setsid nohup "$LCEDA_PRO" open --headless --gtk-version=3 \
        > "$LOG" 2>&1 &
}
for _ in $(seq 1 10); do
    sleep 3
    R=$(timeout 20 "$LCEDA_PRO" doctor 2>/dev/null | tr -d '\n')
    echo "$R"
    echo "$R" | grep -q '"connected":true' && exit 0
done
echo "BRIDGE_OFFLINE: 请检查 systemctl --user status lceda-headless（或查看 $LOG）" >&2
exit 1
