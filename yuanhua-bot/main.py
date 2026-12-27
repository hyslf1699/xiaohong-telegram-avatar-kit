"""原画下载工：只会工作的死机器人。纯程序长轮询，不依赖 AI/小红。

发链接 -> 解析下载最高档；发文件 -> 按钮选转换；其他文字只回固定话术。
"""
import json
import os
import subprocess
import sys
import threading
import time
import traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import parse_lane
import tg
import yuanbao
import yuanbao_login

BASE = os.path.dirname(os.path.abspath(__file__))
RUNTIME = os.path.join(BASE, "runtime")
os.makedirs(RUNTIME, exist_ok=True)
DAILY_QUOTA = 30
FIXED_REPLY = "发链接给我解析，或点菜单"
MENU = {"keyboard": [[{"text": "📖 解析指南"}, {"text": "🧰 工具箱"}],
                     [{"text": "📊 状态"}, {"text": "🔑 元宝登录"}]],
        "resize_keyboard": True}
YUANBAO_GUIDE = """🔑 元宝登录（只配一次，视频号走原画档）
为什么：视频号匿名解析靠公开接口，背后是别人的元宝账号，挂了就只剩封面。配你自己的登录态后程序直接拿最高档，稳定。
怎么做（手机 Firefox）：
1. 打开 yuanbao.tencent.com 登录你的元宝账号
2. 点 Cookie-Editor 扩展，导出 yuanbao.tencent.com 的 Cookie
3. 把其中 hy_user=...; hy_token=... 这一串发给我
我收到立刻存好并自动删除你那条消息，不进聊天记录。
不想导 Cookie 就发 /yuanbao_login 走手机号验证码（要过滑块）。"""
GUIDE = """👷 嘿！我是原画下载工，专门干活的，不闲聊、出手快！

🔗 解析下载：抖音/小红书/B站/YouTube/X/快手/微博/微信视频号等26个平台，链接丢给我，我解析最高画质发回来，带标题作者。
🎬 视频号：主人链接走元宝原画最高档，客人走匿名最高档。
👥 群里也能干活：拉我进群，@我加链接，我直接解析发回群里；把我设成管理员，群里发链接不用@我也接。
🧰 文件转换：发视频给我转GIF/提取MP3，发音频转MP3，发图片转PNG/压缩，全是按钮点选。
🎵 解析完的视频带「音频」按钮，一键抽MP3；超大视频给直链按钮，点开就能保存。
⚡ 同一条链接发过有缓存，秒回。

来吧，链接丢过来，剩下的交给我！💪"""
_pending = {}  # chat_id -> (path, kind)
_login_state = {}  # chat_id -> {"step":..., "phone":...}


def log(text):
    # 只 print 一份：守候/start.sh 把 stdout 重定向进 runtime/bot.log，
    # 以前 print+写文件双写，每行日志都重复两遍。
    print(time.strftime("%Y-%m-%dT%H:%M:%S%z ") + str(text), flush=True)


def _load(name, default):
    try:
        return json.load(open(os.path.join(RUNTIME, name)))
    except Exception:
        return default


def _save(name, data):
    tmp = os.path.join(RUNTIME, name + ".tmp")
    with open(tmp, "w") as fh:
        json.dump(data, fh, ensure_ascii=False)
    os.replace(tmp, os.path.join(RUNTIME, name))


def whitelist():
    return _load("whitelist.json", {"owner_id": None, "guests": [],
                                     "usage": {}})


def role_of(user_id):
    wl = whitelist()
    if wl.get("owner_id") == user_id:
        return "owner"
    if user_id in (wl.get("guests") or []):
        return "guest"
    return None


def quota_ok(user_id):
    wl = whitelist()
    today = time.strftime("%Y-%m-%d")
    usage = wl.setdefault("usage", {})
    key = f"{user_id}:{today}"
    if usage.get(key, 0) >= DAILY_QUOTA:
        return False
    usage[key] = usage.get(key, 0) + 1
    wl["usage"] = {k: v for k, v in usage.items() if k.endswith(today)}
    _save("whitelist.json", wl)
    return True


def handle_start(chat_id, user_id):
    wl = whitelist()
    if not wl.get("owner_id"):
        wl["owner_id"] = user_id
        _save("whitelist.json", wl)
        log(f"owner claimed: {user_id}")
        tg.send_text(chat_id, "👷 原画下载工就位。你是主人。\n" + GUIDE,
                     reply_markup=MENU)
    elif role_of(user_id):
        tg.send_text(chat_id, "👷 原画下载工就位。发链接给我解析。",
                     reply_markup=MENU)
    else:
        tg.send_text(chat_id, f"未开通。把你的 ID {user_id} 发给主人开通。")


def handle_file(chat_id, msg):
    kind, file_id, name = None, None, "file"
    if msg.get("video"):
        kind, file_id = "video", msg["video"]["file_id"]
        name = msg["video"].get("file_name") or "video.mp4"
    elif msg.get("audio") or msg.get("voice"):
        a = msg.get("audio") or msg.get("voice")
        kind, file_id = "audio", a["file_id"]
        name = a.get("file_name") or "audio.ogg"
    elif msg.get("photo"):
        kind, file_id = "photo", msg["photo"][-1]["file_id"]
        name = "photo.jpg"
    elif msg.get("document"):
        d = msg["document"]
        mime = d.get("mime_type") or ""
        kind = ("video" if mime.startswith("video/")
                else "audio" if mime.startswith("audio/")
                else "photo" if mime.startswith("image/") else None)
        file_id, name = d["file_id"], d.get("file_name") or "file"
    if not kind:
        tg.send_text(chat_id, FIXED_REPLY, reply_markup=MENU)
        return
    outdir = os.path.join(RUNTIME, "inbox", str(chat_id))
    os.makedirs(outdir, exist_ok=True)
    dest = os.path.join(outdir, os.path.basename(name))
    try:
        tg.download_file(file_id, dest)
    except Exception as e:  # noqa: BLE001
        tg.send_text(chat_id, f"文件下载失败（机器人上限20MB）：{e}")
        return
    _pending[chat_id] = (dest, kind)
    buttons = {"video": [("转GIF", "gif"), ("提取音频MP3", "mp3")],
               "audio": [("转MP3", "mp3")],
               "photo": [("转PNG", "png"), ("压缩", "compress")]}[kind]
    markup = {"inline_keyboard": [[{"text": t, "callback_data": f"cv:{c}"}
                                   for t, c in buttons]]}
    tg.send_text(chat_id, "收到文件，选转换方式：", reply_markup=markup)


def convert(chat_id, action):
    pending = _pending.pop(chat_id, None)
    if not pending:
        tg.send_text(chat_id, "文件已过期，重新发一次。")
        return
    src, _kind = pending
    base, _ext = os.path.splitext(src)
    try:
        if action == "gif":
            dest = base + ".gif"
            subprocess.run(
                ["ffmpeg", "-y", "-i", src, "-vf",
                 "fps=12,scale=480:-1:flags=lanczos", "-t", "30", dest],
                capture_output=True, timeout=300, check=True)
            tg.send_document(chat_id, dest, caption="GIF 好了")
        elif action == "mp3":
            dest = base + ".mp3"
            subprocess.run(
                ["ffmpeg", "-y", "-i", src, "-vn", "-codec:a",
                 "libmp3lame", "-q:a", "2", dest],
                capture_output=True, timeout=300, check=True)
            tg.send_document(chat_id, dest, caption="MP3 好了")
        elif action == "png":
            from PIL import Image
            dest = base + ".png"
            Image.open(src).save(dest, "PNG")
            tg.send_document(chat_id, dest, caption="PNG 好了")
        elif action == "compress":
            from PIL import Image
            dest = base + "_small.jpg"
            im = Image.open(src).convert("RGB")
            im.thumbnail((1600, 1600))
            im.save(dest, "JPEG", quality=80)
            tg.send_photo(chat_id, dest, caption="压缩好了")
        log(f"convert ok {action} chat={chat_id}")
    except Exception as e:  # noqa: BLE001
        log(f"convert failed {action}: {e}")
        tg.send_text(chat_id, f"转换失败：{e}")


def handle_message(msg):
    chat = msg.get("chat") or {}
    chat_id = chat["id"]
    user_id = (msg.get("from") or {}).get("id")
    text = (msg.get("text") or "").strip()
    if chat.get("type") in ("group", "supergroup"):
        # 群里只接链接解析，不闲聊不刷屏；主人/已开通客人才接，陌生人忽略防刷。
        # 注意 Telegram 隐私模式开着时机器人只收到 @它/命令/回复它的消息，
        # 要收群里每条链接需 BotFather 关隐私或把机器人设为群管理员。
        role = role_of(user_id)
        url = parse_lane.eligible_url(text)
        mentioned = ("@" + os.environ.get("YUANHUA_BOT_USERNAME", "your_yuanhua_bot")) in text.lower()
        log(f"group msg chat={chat_id} role={role} url={bool(url)} "
            f"mentioned={mentioned} text={text[:60]!r}")
        if mentioned and not url:
            tg.send_text(chat_id, GUIDE)
            return
        if not role or not url:
            return
        if role == "guest" and not quota_ok(user_id):
            tg.send_text(chat_id, f"今日配额{DAILY_QUOTA}条用完了，明天再来。")
            return
        log(f"group parse chat={chat_id} role={role} {url}")
        parse_lane.run_link(chat_id, msg.get("message_id"), url, RUNTIME,
                            log, is_owner=(role == "owner"))
        return
    if chat.get("type") != "private":
        return
    if text.startswith("/start"):
        handle_start(chat_id, user_id)
        return
    role = role_of(user_id)
    if not role:
        tg.send_text(chat_id, f"未开通。把你的 ID {user_id} 发给主人开通。")
        return
    if "hy_user" in text and "hy_token" in text and role == "owner":
        import os as _os
        import re as _re
        pairs = dict(_re.findall(r"(hy_source|hy_user|hy_token)=([^;\s]+)", text))
        if not pairs.get("hy_user") or not pairs.get("hy_token"):
            # Cookie-Editor JSON 导出格式："name":"hy_user","value":"..."
            for name, value in _re.findall(
                    r'"name"\s*:\s*"(hy_source|hy_user|hy_token)"\s*,\s*'
                    r'"value"\s*:\s*"([^"]+)"', text):
                pairs[name] = value
        if not pairs.get("hy_user") or not pairs.get("hy_token"):
            tg.send_text(chat_id, "没认出 hy_user/hy_token，整段导出内容原样发我就行。")
            return
        cookie = "; ".join(f"{k}={pairs[k]}" for k in
                            ("hy_source", "hy_user", "hy_token") if k in pairs)
        path = _os.path.join(RUNTIME, "yuanbao_cookie.txt")
        with open(path, "w") as f:
            f.write(cookie)
        _os.chmod(path, 0o600)
        try:
            tg.call("deleteMessage", {"chat_id": chat_id,
                    "message_id": msg.get("message_id")})
        except Exception:
            pass
        tg.send_text(chat_id, "✅ 元宝登录态已存好，消息已删除。发视频号链接试最高画质。")
        return
    if text.startswith("/yuanbao_login") and role == "owner":
        _login_state[chat_id] = {"step": "phone"}
        tg.send_text(chat_id, "元宝登录：发你的手机号给我（11位）。")
        return
    state = _login_state.get(chat_id)
    if state and role == "owner" and text and not text.startswith("/"):
        if state["step"] == "phone":
            if len(text) == 11 and text.isdigit():
                state.update(step="captcha", phone=text)
                tg.send_text(
                    chat_id,
                    "发短信前腾讯要求过滑块人机验证，程序替不了这一步。\n"
                    "在浏览器打开 yuanbao.tencent.com 点登录、输手机号、"
                    "过滑块后，把 ticket 和 randstr 用空格隔开发我；"
                    "或者直接在网页完成登录后走安全页面填 cookie。")
            else:
                tg.send_text(chat_id, "手机号不对，发11位数字。")
            return
        if state["step"] == "captcha":
            parts = text.split()
            if len(parts) != 2:
                tg.send_text(chat_id, "格式：ticket randstr（空格隔开）。")
                return
            ok, msg = yuanbao_login.send_code(state["phone"], parts[0],
                                              parts[1])
            if ok:
                state["step"] = "code"
                tg.send_text(chat_id, "验证码已发到手机，把验证码发我。")
            else:
                _login_state.pop(chat_id, None)
                tg.send_text(chat_id, f"发验证码失败：{msg}。重新 /yuanbao_login")
            return
        if state["step"] == "code":
            ok, msg = yuanbao_login.login_with_code(
                state["phone"], text, RUNTIME)
            _login_state.pop(chat_id, None)
            tg.send_text(chat_id, ("✅ " if ok else "登录失败：") + msg)
            return
    if text.startswith("/allow") and role == "owner":
        parts = text.split()
        if len(parts) == 2 and parts[1].isdigit():
            wl = whitelist()
            guests = wl.setdefault("guests", [])
            if int(parts[1]) not in guests:
                guests.append(int(parts[1]))
            _save("whitelist.json", wl)
            tg.send_text(chat_id, f"已开通客人 {parts[1]}，每日配额{DAILY_QUOTA}条。")
        else:
            tg.send_text(chat_id, "用法：/allow <客人ID>")
        return
    if text == "🔑 元宝登录":
        if role != "owner":
            tg.send_text(chat_id, "元宝登录只有主人能配。", reply_markup=MENU)
        elif yuanbao.configured(RUNTIME):
            tg.send_text(chat_id, "✅ 元宝原画已配置。发视频号链接直接走最高档；"
                                  "哪天失效了再点这里重配。", reply_markup=MENU)
        else:
            tg.send_text(chat_id, YUANBAO_GUIDE, reply_markup=MENU)
        return
    if text in ("📖 解析指南", "/guide"):
        tg.send_text(chat_id, GUIDE, reply_markup=MENU)
        return
    if text in ("🧰 工具箱", "/tools"):
        tg.send_text(chat_id, "🧰 工具箱\n发视频给我：转GIF/提取音频\n"
                              "发音频给我：转MP3\n发图片给我：转PNG/压缩",
                     reply_markup=MENU)
        return
    if text in ("📊 状态", "/status"):
        wl = whitelist()
        tg.send_text(
            chat_id,
            f"📊 原画下载工运行中\n身份：{'主人' if role == 'owner' else '客人'}\n"
            f"客人数：{len(wl.get('guests') or [])}\n"
            f"元宝原画：{'已配置' if yuanbao.configured(RUNTIME) else '未配置（匿名档）'}",
            reply_markup=MENU)
        return
    if any(msg.get(k) for k in ("video", "audio", "voice", "photo",
                                 "document")):
        handle_file(chat_id, msg)
        return
    url = parse_lane.eligible_url(text)
    if url:
        if role == "guest" and not quota_ok(user_id):
            tg.send_text(chat_id, f"今日配额{DAILY_QUOTA}条用完了，明天再来。")
            return
        parse_lane.run_link(chat_id, msg.get("message_id"), url, RUNTIME,
                            log, is_owner=(role == "owner"))
        return
    tg.send_text(chat_id, FIXED_REPLY, reply_markup=MENU)


def handle_callback(cb):
    chat_id = ((cb.get("message") or {}).get("chat") or {}).get("id")
    data = cb.get("data") or ""
    try:
        tg.call("answerCallbackQuery", {"callback_query_id": cb["id"]})
    except Exception:
        pass
    if chat_id and data.startswith("cv:"):
        threading.Thread(target=convert, args=(chat_id, data[3:]),
                         daemon=True).start()
    elif chat_id and data.startswith("paudio:"):
        threading.Thread(
            target=parse_lane.handle_audio_callback,
            args=(RUNTIME, chat_id, data[7:], log), daemon=True).start()


def main():
    tg.require_token()
    # 启动先 getMe：Token 被拒直接退出（守候退避拉起）；网络断线一行日志退避重试，不刷整页报错
    backoff = 2
    while True:
        try:
            me = tg.call("getMe", timeout=20)
            name = (me.get("result") or {}).get("username")
            log(f"原画下载工启动 @{name}")
            break
        except tg.TelegramError as e:
            log(f"启动失败：Token 无效或被拒（{e}），检查 YUANHUA_BOT_TOKEN")
            raise SystemExit(2) from None
        except Exception as e:  # noqa: BLE001 断线类：RemoteDisconnected/URLError/超时
            log(f"启动连不上 Telegram：{type(e).__name__}: {e}；{backoff}秒后重试")
            time.sleep(backoff)
            backoff = min(backoff * 2, 30)
    offset = _load("offset.json", {}).get("offset")
    backoff = 2
    while True:
        try:
            updates = tg.get_updates(offset=offset, timeout=50)
            backoff = 2  # 成功一轮，退避归零
            for update in updates:
                offset = update["update_id"] + 1
                _save("offset.json", {"offset": offset})
                try:
                    if update.get("message"):
                        handle_message(update["message"])
                    elif update.get("callback_query"):
                        handle_callback(update["callback_query"])
                except Exception:  # noqa: BLE001
                    log("handle failed:\n" + traceback.format_exc())
        except tg.TelegramError as e:
            log(f"getUpdates 被拒：{e}；{backoff}秒后重试")
            time.sleep(backoff)
            backoff = min(backoff * 2, 30)
        except Exception as e:  # noqa: BLE001 断线类只记一行，不再刷整页 traceback
            log(f"getUpdates 断线：{type(e).__name__}: {e}；{backoff}秒后重试")
            time.sleep(backoff)
            backoff = min(backoff * 2, 30)


if __name__ == "__main__":
    main()
