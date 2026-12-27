#!/usr/bin/env python3
"""原画下载工常驻守候：main.py 一停立刻拉起，退避防疯狂重启。

只守原画下载工，不碰小红机器人。Token 不经过这里（main.py 走保险箱 surrogate）。
撤回：运行 stop.sh 停掉守候+机器人；或恢复 *.bak-pre-supervisor-20261227 并删本文件。
"""
import fcntl
import os
import signal
import subprocess
import sys
import time

BASE = os.path.dirname(os.path.abspath(__file__))
RUNTIME = os.path.join(BASE, "runtime")
os.makedirs(RUNTIME, exist_ok=True)
SUP_PID = os.path.join(RUNTIME, "supervisor.pid")
BOT_PID = os.path.join(RUNTIME, "bot.pid")
LOCK = os.path.join(RUNTIME, "supervisor.lock")

_child = None
_stopping = False


def log(text):
    line = time.strftime("%Y-%m-%dT%H:%M:%S%z ") + "[supervisor] " + str(text)
    print(line, flush=True)


def _write_pid(path, pid):
    tmp = path + ".tmp"
    with open(tmp, "w") as fh:
        fh.write(str(pid) + "\n")
    os.replace(tmp, path)


def _on_signal(signum, _frame):
    global _stopping
    _stopping = True
    log(f"收到信号 {signum}，停守候并带停机器人")
    if _child is not None and _child.poll() is None:
        _child.terminate()


def main():
    global _child
    # 单实例锁：已有守候在跑就直接退出，避免双开抢 getUpdates
    lock_fh = open(LOCK, "w")
    try:
        fcntl.flock(lock_fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        log("已有常驻守候在运行，本实例退出")
        return 0
    _write_pid(SUP_PID, os.getpid())
    signal.signal(signal.SIGTERM, _on_signal)
    signal.signal(signal.SIGINT, _on_signal)

    backoff = 2
    try:
        while not _stopping:
            started = time.monotonic()
            _child = subprocess.Popen(
                [sys.executable, os.path.join(BASE, "main.py")],
                cwd=BASE)
            _write_pid(BOT_PID, _child.pid)
            log(f"机器人已拉起 pid={_child.pid}")
            rc = _child.wait()
            lived = time.monotonic() - started
            if _stopping:
                break
            # 活过60秒算稳定，退避归零；连环秒死才逐级退避，封顶30秒
            if lived >= 60:
                backoff = 2
            log(f"机器人退出 rc={rc} 存活{lived:.0f}秒，{backoff}秒后拉起")
            # 可被信号打断的等待
            end = time.monotonic() + backoff
            while not _stopping and time.monotonic() < end:
                time.sleep(0.2)
            backoff = min(backoff * 2, 30)
    finally:
        if _child is not None and _child.poll() is None:
            _child.terminate()
            try:
                _child.wait(timeout=10)
            except subprocess.TimeoutExpired:
                _child.kill()
        for path in (SUP_PID, BOT_PID):
            try:
                os.remove(path)
            except OSError:
                pass
        log("守候已停止")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
