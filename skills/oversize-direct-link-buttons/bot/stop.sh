#!/bin/bash
cd "$(dirname "$0")"
pkill -f "supervisor.py" ; pkill -f "main.py" ; echo "已停止"
