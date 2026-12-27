"""最小可跑的解析机器人主程序（超大文件直链按钮技能包配套）。

纯程序无 AI：收链接 -> parse_lane 解析 -> 发文件/超限直链按钮。
第一个给机器人发 /start 的人自动成为主人，之后只有主人能用
（要开放给客人，自己改 role_of）。
Token 只从环境变量 BOT_TOKEN 读，不写进代码。
"""
import json
import os
import threading
import time
import traceback

import parse_lane
import tg

BASE = os.path.dirname(os.path.abspath(__file__))
RUNTIME = os.path.join(BASE, "runtime")
os.makedirs(RUNTIME, exist_ok=True)


def log(text):
    print(time.strftime("%H:%M:%S"), text, flush=True)


def _wl_path():
    return os.path.join(RUNTIME, "whitelist.json")


def whitelist():
    try:
        return json.load(open(_wl_path()))
    except Exception:
        return {"owner_id": None}


def save_whitelist(wl):
    json.dump(wl, open(_wl_path(), "w"))


def handle_message(msg):
    chat_id = msg["chat"]["id"]
    user_id = (msg.get("from") or {}).get("id")
    text = msg.get("text") or ""
    wl = whitelist()
    if text.startswith("/start"):
        if not wl.get("owner_id"):
            wl["owner_id"] = user_id
            save_whitelist(wl)
            tg.send_text(chat_id, "你已成为主人。把平台链接发我，我解析给你，"
                                  "超大文件给你下载最高画质按钮。")
        else:
            tg.send_text(chat_id, "把平台链接发我就行。")
        return
    if wl.get("owner_id") != user_id:
        return  # 非主人不理（防陌生人白嫖额度）
    url = parse_lane.eligible_url(text)
    if url:
        parse_lane.run_link(chat_id, msg.get("message_id"), url,
                            RUNTIME, log, is_owner=True)
    elif text:
        tg.send_text(chat_id, "发我一条支持平台的链接，我解析给你。")


def handle_callback(cb):
    data = cb.get("data") or ""
    chat_id = cb["message"]["chat"]["id"]
    try:
        tg.call("answerCallbackQuery", {"callback_query_id": cb["id"]})
    except Exception:
        pass
    if data.startswith("paudio:"):
        threading.Thread(
            target=parse_lane.handle_audio_callback,
            args=(RUNTIME, chat_id, data[7:], log), daemon=True).start()


def main():
    tg.require_token()
    me = tg.call("getMe", {})
    log(f"机器人上线：@{me.get('username')}")
    offset = None
    while True:
        try:
            params = {"timeout": 50}
            if offset is not None:
                params["offset"] = offset
            updates = tg.call("getUpdates", params, timeout=60) or []
            for upd in updates:
                offset = upd["update_id"] + 1
                try:
                    if "message" in upd:
                        handle_message(upd["message"])
                    elif "callback_query" in upd:
                        handle_callback(upd["callback_query"])
                except Exception:
                    log(traceback.format_exc())
        except Exception as e:  # noqa: BLE001
            log(f"轮询出错，5 秒后重试：{e}")
            time.sleep(5)


if __name__ == "__main__":
    main()
