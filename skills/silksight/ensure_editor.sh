#!/bin/bash
# SilkSight 环境预检：确保 lceda-pro 桥接在线。
# 未在线时经 systemd 用户服务（LimitCORE=0，崩溃零 coredump）自动拉起 headless 编辑器。
# ⚠️ 严禁在沙箱内直接拉起编辑器 GUI——必崩并触发 ~10GB coredump 磁盘风暴。
SILKSIGHT_HOME="${SILKSIGHT_HOME:-/home/wieheistdu/Mein/自创项目/嘉立创/.lceda_home}"
export HOME="$SILKSIGHT_HOME"
export XDG_DOCUMENTS_DIR="${XDG_DOCUMENTS_DIR:-$HOME/文档}"
export XDG_CONFIG_HOME="$HOME/.config"
export XDG_CACHE_HOME="$HOME/.cache"
ulimit -c 0
export PATH="$HOME/.local/bin:$PATH"

R=$(timeout 20 lceda-pro doctor 2>/dev/null | tr -d '\n')
echo "$R"
echo "$R" | grep -q '"connected":true' && exit 0

# 未在线 → systemd 用户服务拉起（开机自启、崩溃自动重启）
systemctl --user start lceda-headless 2>/dev/null || {
  setsid nohup /opt/apps/lceda-pro/lceda-pro open --headless --gtk-version=3 \
    > /tmp/lceda-headless.log 2>&1 &
}
for i in $(seq 1 10); do
  sleep 3
  R=$(timeout 20 lceda-pro doctor 2>/dev/null | tr -d '\n')
  echo "$R"
  echo "$R" | grep -q '"connected":true' && exit 0
done
echo "BRIDGE_OFFLINE: 请检查 systemctl --user status lceda-headless" >&2
exit 1
