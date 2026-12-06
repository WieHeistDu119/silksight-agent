#!/usr/bin/env bash
# SilkSight-Agent 磁盘看门狗
# 功能：每 20s 检查一次 lceda-pro 数据目录所在分区的可用空间；
#       低于 15GB 时：写入 STOP 标记 -> 杀掉 lceda-pro 相关进程 -> 记录日志后退出。
# 所有长任务脚本在每个关键步骤前检查 STOP 标记（.watchdog/STOP）。
set -u
WS="$(cd "$(dirname "$0")/.." && pwd)"
FLAG_DIR="$WS/.watchdog"
LOG="$FLAG_DIR/watchdog.log"
FLAG="$FLAG_DIR/STOP"
THRESHOLD_GB=15
MONITOR_DIR="${MONITOR_DIR:-$HOME/文档/LCEDA-Pro}"   # 可用环境变量覆盖

mkdir -p "$FLAG_DIR"
echo "$(date '+%F %T') watchdog started (threshold=${THRESHOLD_GB}G, monitor=$MONITOR_DIR) pid=$$" >> "$LOG"

while true; do
    avail_kb=$(df -k "$MONITOR_DIR" 2>/dev/null | awk 'NR==2 {print $4}')
    if [ -z "$avail_kb" ]; then
        echo "$(date '+%F %T') ERROR: cannot stat $MONITOR_DIR" >> "$LOG"
        exit 2
    fi
    avail_gb=$((avail_kb / 1024 / 1024))
    if [ "$avail_gb" -lt "$THRESHOLD_GB" ]; then
        {
            echo "$(date '+%F %T') !!! DISK LOW: ${avail_gb}G free < ${THRESHOLD_GB}G threshold !!!"
            echo "$(date '+%F %T') writing STOP flag and killing lceda-pro processes"
        } >> "$LOG"
        echo "STOPPED_AT=$(date '+%F %T') AVAIL_GB=$avail_gb REASON=disk_below_${THRESHOLD_GB}G" > "$FLAG"
        pkill -f 'lceda-pro' 2>/dev/null
        pkill -f 'easyeda' 2>/dev/null
        echo "$(date '+%F %T') watchdog exit after trip" >> "$LOG"
        exit 3
    fi
    # 已有外部写入的 STOP 标记（人工/其他守护）也生效
    if [ -f "$FLAG" ]; then
        echo "$(date '+%F %T') STOP flag present, watchdog exiting" >> "$LOG"
        exit 0
    fi
    sleep 20
done
