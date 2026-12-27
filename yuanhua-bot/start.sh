#!/bin/bash
# 原画下载工启动：起常驻守候 supervisor.py，由它拉起并盯着 main.py（停了立刻拉起）。
# token 只走保险箱 surrogate，不写进任何文件。
cd "$(dirname "$0")" || exit 1
mkdir -p runtime
SUP_PID="$(cat runtime/supervisor.pid 2>/dev/null)"
if [ -n "$SUP_PID" ] && kill -0 "$SUP_PID" 2>/dev/null && grep -q "supervisor.py" "/proc/$SUP_PID/cmdline" 2>/dev/null; then
  echo "原画下载工常驻守候已在运行 supervisor_pid=$(cat runtime/supervisor.pid) bot_pid=$(cat runtime/bot.pid 2>/dev/null)"
  exit 0
fi
nohup python3 supervisor.py >> runtime/bot.log 2>&1 &
echo "原画下载工常驻守候已启动 supervisor_pid=$!"
