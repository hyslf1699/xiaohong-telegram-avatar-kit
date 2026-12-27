#!/bin/bash
# 停原画下载工：先停常驻守候（它会带停机器人、不再拉起）；没有守候时停裸跑的机器人。
cd "$(dirname "$0")" || exit 1
if [ -f runtime/supervisor.pid ] && kill -0 "$(cat runtime/supervisor.pid)" 2>/dev/null; then
  kill "$(cat runtime/supervisor.pid)" 2>/dev/null && echo "常驻守候与原画下载工已停止"
elif [ -f runtime/bot.pid ] && kill -0 "$(cat runtime/bot.pid)" 2>/dev/null; then
  kill "$(cat runtime/bot.pid)" 2>/dev/null && echo "原画下载工已停止（无守候）"
  rm -f runtime/bot.pid runtime/supervisor.pid
else
  echo "没有 pid 文件，未运行"
  rm -f runtime/bot.pid runtime/supervisor.pid
fi
