#!/bin/bash
# 启动机器人（守候进程拉起主程序，死了自动重启）
cd "$(dirname "$0")"
if [ -z "$BOT_TOKEN" ]; then echo "先 export BOT_TOKEN=你的机器人Token"; exit 1; fi
mkdir -p runtime
nohup python3 supervisor.py >> runtime/bot.log 2>&1 &
echo "已启动，日志 runtime/bot.log"
