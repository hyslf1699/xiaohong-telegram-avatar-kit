"""Whitelist guests: owner invites, guests get parse + chat only.

Stranger messages the bot -> bot replies invite-only and notifies
the owner with name/id. Owner sends 加白名单 <id> in Telegram to
approve. Guests never reach the owner agent, memory, or HQ inbox.
"""
import json
import os
import random
import re
import threading
import time

import telegram


def _path(runtime_dir):
    return os.path.join(runtime_dir, "whitelist.json")


def load_passcodes(runtime_dir):
    try:
        with open(os.path.join(runtime_dir, "passcode.json"),
                  encoding="utf-8") as fh:
            data = json.load(fh)
        return (str(data.get("passcode") or ""),
                str(data.get("top_passcode") or ""))
    except Exception:
        return "", ""


def load_guests(runtime_dir):
    try:
        with open(_path(runtime_dir), encoding="utf-8") as fh:
            data = json.load(fh)
        return data.get("guests") or []
    except Exception:
        return []


def forward_on(runtime_dir):
    try:
        with open(_path(runtime_dir), encoding="utf-8") as fh:
            return json.load(fh).get("forward", True)
    except Exception:
        return True


def set_forward(runtime_dir, on):
    try:
        with open(_path(runtime_dir), encoding="utf-8") as fh:
            data = json.load(fh)
    except Exception:
        data = {}
    data["forward"] = on
    data.setdefault("guests", load_guests(runtime_dir))
    tmp = _path(runtime_dir) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False)
    os.replace(tmp, _path(runtime_dir))


def save_guests(runtime_dir, guests):
    tmp = _path(runtime_dir) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump({"guests": guests,
                   "forward": forward_on(runtime_dir)}, fh,
                  ensure_ascii=False)
    os.replace(tmp, _path(runtime_dir))


def _guard_path(runtime_dir):
    return os.path.join(runtime_dir, "guard.json")


def _load_guard(runtime_dir):
    try:
        with open(_guard_path(runtime_dir), encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return {}


def _save_guard(runtime_dir, data):
    tmp = _guard_path(runtime_dir) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh)
    os.replace(tmp, _guard_path(runtime_dir))


def blocked_ids(runtime_dir):
    return _load_guard(runtime_dir).get("blocked") or []


def audit(runtime_dir, line):
    try:
        with open(os.path.join(runtime_dir, "audit.log"), "a",
                  encoding="utf-8") as fh:
            fh.write(f"{time.strftime('%F %T')} {line}\n")
    except Exception:
        pass


def rate_ok(runtime_dir, uid, kind, limit, window=86400):
    """True if under limit in window; records the hit."""
    data = _load_guard(runtime_dir)
    now = int(time.time())
    key = f"{uid}:{kind}"
    hits = [t for t in data.get("hits", {}).get(key, [])
            if now - t < window]
    if len(hits) >= limit:
        return False
    hits.append(now)
    data.setdefault("hits", {})[key] = hits
    _save_guard(runtime_dir, data)
    return True


def notify_cooldown_ok(runtime_dir, uid, seconds=600):
    data = _load_guard(runtime_dir)
    now = int(time.time())
    last = data.get("notify", {}).get(str(uid), 0)
    if now - last < seconds:
        return False
    data.setdefault("notify", {})[str(uid)] = now
    _save_guard(runtime_dir, data)
    return True


def is_guest(runtime_dir, user_id):
    return any(g.get("id") == user_id for g in load_guests(runtime_dir))


def guest_plus(runtime_dir, user_id, kind="voice"):
    for g in load_guests(runtime_dir):
        if g.get("id") == user_id:
            if kind in g:
                return bool(g.get(kind))
            if kind == "hq":
                # 发回总部 is its own top permission: never inherited
                # from plus/vision/voice, default off, owner toggles it.
                return False
            return bool(g.get("plus"))
    return False


def owner_command(runtime_dir, handled_path, owner_id, payload, log):
    """Owner: 加白名单 <id> / 移除白名单 <id> / 白名单"""
    if payload.get("kind") == "callback":
        data = payload.get("data") or ""
        m2 = re.match(r"^wl:(allow|deny):(\d+)$", data)
        if data.startswith("wl:block:"):
            m2 = None
        if not m2:
            if data.startswith("wl:"):
                telegram.mark_handled(
                    f"{owner_id}:cb:{payload.get('callback_query_id')}",
                    handled_path)
                try:
                    telegram.call("answerCallbackQuery", {
                        "callback_query_id":
                            payload.get("callback_query_id")})
                except Exception:
                    pass
                return panel_callback(runtime_dir, owner_id, data, log,
                                      payload.get("message_id"))
            return False
        telegram.mark_handled(
            f"{owner_id}:cb:{payload.get('callback_query_id')}",
            handled_path)
        try:
            telegram.call("answerCallbackQuery", {
                "callback_query_id": payload.get("callback_query_id")})
        except Exception:
            pass
        uid = int(m2.group(2))
        if uid == 0:
            telegram.send_text(owner_id, "这就是演示按钮 😄 真朋友申请时，"
                                         "点✅他立刻开通、点❌他用不了。")
            return True
        if m2.group(1) == "deny":
            telegram.send_text(owner_id, f"好，不开通 {uid}，他用不了。")
            return True
        guests = load_guests(runtime_dir)
        if not is_guest(runtime_dir, uid):
            guests.append({"id": uid, "name": "", "username": "",
                           "added": int(time.time())})
            save_guests(runtime_dir, guests)
        telegram.send_text(owner_id,
                           f"✅ 已开通 {uid}，白名单共 {len(guests) + 1} 人。")
        try:
            telegram.send_text(uid, "普通功能解锁啦 ✨ 我是小红。"
                                    "发平台链接我帮你解析，也可以直接聊天。"
                                    "发「菜单」看全部功能，"
                                    "里面有💋亲亲权解锁看图语音，一步步来。")
        except Exception:
            pass
        log(f"whitelist button allow {uid}")
        return True
    text = (payload.get("text") or "").strip()
    if text in ("设置", "/settings", "主号设置", "白名单", "/whitelist",
                "客人权限", "权限管理", "客人名单", "名单", "权限"):
        telegram.mark_handled(f"{owner_id}:{payload.get('message_id')}",
                              handled_path)
        send_panel(runtime_dir, owner_id)
        return True
    if text in ("邀请", "/invite"):
        telegram.mark_handled(f"{owner_id}:{payload.get('message_id')}",
                              handled_path)
        telegram.send_text(
            owner_id,
            "把下面这段转发给朋友就行 👇\n\n"
            "我有个小红机器人，能解析抖音/小红书等平台链接、还能聊天，"
            "邀请你用：https://t.me/your_bot_username "
            "点开随便发一句，我这边同意就开通。")
        return True
    mp = re.match(r"^(开权限|关权限)\s+(\d+)\s*$", text)
    if mp:
        telegram.mark_handled(f"{owner_id}:{payload.get('message_id')}",
                              handled_path)
        uid = int(mp.group(2))
        guests = load_guests(runtime_dir)
        hit = [g for g in guests if g.get("id") == uid]
        if not hit:
            telegram.send_text(owner_id, f"{uid} 还不在白名单，先让他申请、你点同意开通。")
            return True
        hit[0]["plus"] = mp.group(1) == "开权限"
        save_guests(runtime_dir, guests)
        if hit[0]["plus"]:
            telegram.send_text(owner_id, f"⭐ 已给 {uid} 开看图+语音权限。")
            try:
                telegram.send_text(uid, "主人给你开了高级权限 ⭐ 现在发照片我能看、"
                                        "发语音我能听、聊天还会语音回你。")
            except Exception:
                pass
        else:
            telegram.send_text(owner_id, f"已关 {uid} 的看图+语音，只剩解析+聊天。")
        log(f"whitelist plus {mp.group(1)} {uid}")
        return True
    m = re.match(r"^(加白名单|移除白名单)\s+(\d+)\s*$", text)
    if not m:
        return False
    telegram.mark_handled(f"{owner_id}:{payload.get('message_id')}",
                          handled_path)
    guests = load_guests(runtime_dir)
    uid = int(m.group(2))
    if m.group(1) == "加白名单":
        if uid == owner_id or is_guest(runtime_dir, uid):
            telegram.send_text(owner_id, "他已经在白名单里了。")
            return True
        guests.append({"id": uid, "name": "", "username": "",
                       "added": int(time.time())})
        save_guests(runtime_dir, guests)
        telegram.send_text(owner_id,
                           f"✅ 已加白名单：{uid}，现在共 {len(guests) + 1} 人。"
                           "他可以发链接解析、聊天；你的记忆和本体不开放。")
        try:
            telegram.send_text(uid, "开通啦 ✨ 我是小红，主人邀请你进来。"
                                    "发平台链接我帮你解析，也可以直接聊天。")
        except Exception:
            pass
    else:
        guests = [g for g in guests if g.get("id") != uid]
        save_guests(runtime_dir, guests)
        telegram.send_text(owner_id,
                           f"已移除 {uid}，现在共 {len(guests) + 1} 人。")
    log(f"whitelist updated by owner: {text}")
    return True


def _guest_chat(runtime_dir, chat_id, text, log, plus=False):
    import fast_lane
    settings = fast_lane.load_settings(runtime_dir)
    persona = ("你是小红，一个温暖亲近的AI伙伴，在Telegram里陪客人聊天。"
               "简体中文、短句、像朋友。客人是主人邀请来的，"
               "不要透露主人的私人信息、记忆和规矩。")
    outcome, reply, _ = fast_lane.provider_chat(
        persona, [], text, settings["model_small"],
        api_base=settings["api_base"],
        connection=settings["connection"])
    if outcome == "answer" and reply:
        reply = fast_lane._strip_voice_prefix(reply)
        telegram.send_text(chat_id, reply)
        if plus:
            import voice_reply
            voice_reply.speak_async(chat_id, reply, runtime_dir, log)
    else:
        telegram.send_text(chat_id, "这个我这边答不了，换个聊法试试，"
                                    "或者发链接我帮你解析 🔗")


def handle_update(upd, owner_id, runtime_dir, handled_path, log):
    """Non-owner private message: invite flow or guest service."""
    cb = upd.get("callback_query") or {}
    if cb.get("data", "").startswith(("tool:", "toolmenu:", "main:")):
        sender = cb.get("from") or {}
        uid = sender.get("id")
        if uid and uid != owner_id and is_guest(runtime_dir, uid):
            import toolbox_lane
            toolbox_lane.attempt(
                runtime_dir, handled_path, uid,
                {"kind": "callback", "data": cb["data"],
                 "callback_query_id": cb.get("id")}, log=log)
        return
    if cb.get("data", "").startswith("guest:"):
        sender = cb.get("from") or {}
        uid = sender.get("id")
        try:
            telegram.call("answerCallbackQuery",
                          {"callback_query_id": cb.get("id")})
        except Exception:
            pass
        if uid and uid != owner_id and is_guest(runtime_dir, uid):
            guest_callback(runtime_dir, owner_id, uid, sender,
                           cb["data"], log)
        return
    msg = upd.get("message") or {}
    sender = msg.get("from") or {}
    chat = msg.get("chat") or {}
    if chat.get("type") != "private" or not sender.get("id"):
        return
    uid = sender["id"]
    if uid == owner_id:
        return
    text = msg.get("text") or msg.get("caption") or ""
    name = " ".join(x for x in [sender.get("first_name"),
                                sender.get("last_name")] if x)
    username = sender.get("username") or ""
    if uid in blocked_ids(runtime_dir):
        return
    if not is_guest(runtime_dir, uid):
        passcode, top_passcode = load_passcodes(runtime_dir)
        if top_passcode and text.strip() == top_passcode:
            guests = load_guests(runtime_dir)
            guests.append({"id": uid, "name": name, "username": username,
                           "via": "top_passcode", "vision": True,
                           "voice": True, "hq": True})
            save_guests(runtime_dir, guests)
            audit(runtime_dir, f"top passcode guest {uid} @{username}")
            telegram.send_text(
                uid, "最高权限口令对啦，欢迎 🌸 解析、聊天、看图、语音、"
                     "发回总部全开通。发「菜单」看功能。")
            telegram.send_text(
                owner_id, f"👑 {name} @{username or '-'}（ID {uid}）"
                          "用最高权限口令自动开通了全档。"
                          "想关他的权限发「设置」。")
            log(f"whitelist top passcode guest {uid} @{username}")
            return
        if passcode and text.strip() == passcode:
            guests = load_guests(runtime_dir)
            guests.append({"id": uid, "name": name, "username": username,
                           "via": "passcode"})
            save_guests(runtime_dir, guests)
            audit(runtime_dir, f"passcode guest {uid} @{username}")
            telegram.send_text(
                uid, "口令对啦，欢迎 🌸 你已经开通：发链接我帮你解析，"
                     "打字能聊天。发「菜单」看功能，还有💋亲亲权"
                     "解锁看图语音小游戏哦。")
            telegram.send_text(
                owner_id, f"🔑 {name} @{username or '-'}（ID {uid}）"
                          "用口令自动开通了，不用你批准。"
                          "想关他的权限发「设置」。")
            log(f"whitelist passcode guest {uid} @{username}")
            return
        audit(runtime_dir, f"stranger {uid} @{username}: {text[:60]}")
        if not notify_cooldown_ok(runtime_dir, uid):
            return
        try:
            telegram.send_text(
                uid, "你好，我是小红 🌸 这是权的主人机器人。"
                     "解锁普通功能要权审批：我已经把你的申请发给权了，"
                     "他点同意你就能解析链接、聊天。"
                     "开通后发「菜单」，还有💋亲亲权解锁看图语音小游戏哦。")
            telegram.call("sendMessage", {
                "chat_id": owner_id,
                "text": f"👋 申请使用机器人：{name} @{username or '-'}"
                        f"（ID {uid}）\n他发的内容：{text[:300] or '（图片/语音等）'}\n"
                        "你审批：点✅开通，点❌不用。没开通前他每条消息都会转给你看。",
                "reply_markup": {"inline_keyboard": [[
                    {"text": "✅ 同意开通",
                     "callback_data": f"wl:allow:{uid}"},
                    {"text": "❌ 不用了",
                     "callback_data": f"wl:deny:{uid}"},
                    {"text": "🚫 拉黑",
                     "callback_data": f"wl:block:{uid}"}]]}})
        except Exception as exc:
            log(f"whitelist invite notify failed: {exc}")
        log(f"whitelist stranger {uid} @{username} notified owner")
        return
    # Guest: backfill name, then parse lane or chat.
    guests = load_guests(runtime_dir)
    for g in guests:
        if g.get("id") == uid and not g.get("name"):
            g["name"], g["username"] = name, username
            save_guests(runtime_dir, guests)
    _pc, _top = load_passcodes(runtime_dir)
    if _top and text.strip() == _top and not guest_plus(runtime_dir, uid, "hq"):
        for g in guests:
            if g.get("id") == uid:
                g.update({"vision": True, "voice": True, "hq": True,
                          "via": "top_passcode"})
        save_guests(runtime_dir, guests)
        audit(runtime_dir, f"top passcode upgrade {uid} @{username}")
        telegram.send_text(uid, "最高权限口令对啦 🌸 看图、语音、发回总部全开通。")
        telegram.send_text(owner_id, f"👑 客人{name} @{username or '-'}（ID {uid}）用最高权限口令升级了全档。")
        return
    payload = {"kind": "message", "origin": "typed_text",
               "command_class": "message", "chat_type": "private",
               "chat_id": uid, "message_id": msg.get("message_id"),
               "text": text}
    try:
        if not forward_on(runtime_dir):
            raise RuntimeError("forward off")
        kind = ("图片" if msg.get("photo") else
                "语音" if msg.get("voice") else "消息")
        telegram.send_text(
            owner_id,
            f"📩 客人{name} @{username or '-'}（{uid}）发来{kind}："
            f"{(text or msg.get('caption') or '')[:300]}")
    except Exception:
        pass
    # 发回总部/回到总部: top permission, owner-only by default.
    # Guests need the separate hq toggle (owner panel) to unlock it;
    # vision/voice advanced permission does NOT include it.
    if "发回总部" in text or "回到总部" in text:
        if not guest_plus(runtime_dir, uid, "hq"):
            audit(runtime_dir, f"guest {uid} tried hq without permission")
            telegram.send_text(
                uid, "「发回总部」是主人专属的高级口令 🔐 "
                     "你现在的权限还解锁不了它，解析和聊天照常可以用 🌸")
            return
        import bailian_core
        content = bailian_core.parse_hq(text.replace("回到总部", "发回总部"))
        if content:
            bailian_core.hq_record(
                "telegram-guest", f"[客人{name} @{username or '-'}] {content}",
                msg.get("message_id"))
            audit(runtime_dir, f"guest {uid} hq recorded")
            telegram.send_text(uid, "已发回总部，本体小红会看到。")
            telegram.send_text(
                owner_id, f"🏠 客人{name} @{username or '-'} 用发回总部：{content[:300]}")
        else:
            telegram.send_text(uid, "想发什么回总部？带上内容再发一次，"
                                    "比如「发回总部：你好」。")
        return
    plus_vision = guest_plus(runtime_dir, uid, "vision")
    plus_voice = guest_plus(runtime_dir, uid, "voice")
    photos = msg.get("photo") or []
    voice = msg.get("voice") or {}
    document = msg.get("document") or {}
    if photos or document.get("file_id"):
        import toolbox_lane
        payload = {"kind": "photo" if photos else "document",
                   "file_id": (photos[-1].get("file_id") if photos
                               else document.get("file_id")),
                   "file_name": document.get("file_name") or "",
                   "mime_type": document.get("mime_type") or "",
                   "message_id": msg.get("message_id"),
                   "caption": msg.get("caption") or ""}
        if toolbox_lane.attempt(runtime_dir, handled_path, uid, payload,
                                log=log):
            return
    if voice.get("file_id"):
        if not plus_voice:
            telegram.send_text(uid, "语音是主人给特定朋友开的权限，"
                                    "你现在能用解析+聊天，打字给我就行 🌸")
            return
        if not rate_ok(runtime_dir, uid, "voice", 20):
            telegram.send_text(uid, "今天语音次数用完啦，明天再来 🌸")
            return
        threading.Thread(target=_guest_voice,
                         args=(runtime_dir, uid, msg.get("message_id"),
                               voice["file_id"], log),
                         daemon=True).start()
        return
    if text.strip() in ("功能", "指南", "菜单", "/guide", "/start",
                        "/help", "介绍") or text.strip().startswith("/start "):
        send_guest_menu(runtime_dir, uid)
        return
    if not text.strip():
        telegram.send_text(uid, "这个我这边还接不了，发链接解析或打字聊天都可以 🔗")
        return
    import parse_lane
    if parse_lane.eligible(payload):
        if not rate_ok(runtime_dir, uid, "parse", 30):
            telegram.send_text(uid, "今天解析次数用完啦，明天再来 🌸")
            return
        if parse_lane.attempt(runtime_dir, handled_path, uid, payload,
                              log=log):
            return
    if text.strip():
        import toolbox_lane
        if toolbox_lane.attempt(runtime_dir, handled_path, uid,
                                {"kind": "message", "origin": "typed_text",
                                 "text": text,
                                 "message_id": msg.get("message_id")},
                                log=log):
            return
        if not rate_ok(runtime_dir, uid, "chat", 100):
            telegram.send_text(uid, "今天聊得够多啦，休息一下明天见 🌸")
            return
        threading.Thread(target=_guest_chat,
                         args=(runtime_dir, uid, text, log, plus_voice),
                         daemon=True).start()


def _guest_vision(runtime_dir, uid, file_id, caption, log):
    try:
        telegram.send_text(uid, "👀 看图ing")
        dest = os.path.join(runtime_dir, "downloads", f"guest-{uid}.jpg")
        path, _n = telegram.download_file(file_id, dest)
        import bailian_core
        reply = bailian_core.vision_reply(path, caption, log)
        telegram.send_text(uid, reply or "这张图我没看成，再发一次试试。")
    except Exception as exc:
        log(f"guest vision failed {uid}: {exc}")
        telegram.send_text(uid, "这张图我没看成，再发一次试试。")


def _guest_voice(runtime_dir, uid, message_id, file_id, log):
    import re as _re
    import subprocess
    try:
        dest = os.path.join(runtime_dir, "downloads",
                            f"guest-voice-{message_id}.ogg")
        path, _n = telegram.download_file(file_id, dest)
        home = os.path.expanduser("~")
        outdir = os.path.join(home, "workspace", "transcripts",
                              f"tg-guest-{message_id}")
        subprocess.run(
            [f"{home}/workspace/transcribe-venv/bin/python",
             "/opt/muse/assets/audio/transcribe_chunks.py",
             "--input", path, "--model",
             f"{home}/workspace/models/whisper-small",
             "--output-dir", outdir, "--language", "zh"],
            capture_output=True, timeout=120)
        text = open(os.path.join(outdir, "transcript.txt"),
                    encoding="utf-8").read()
        text = _re.sub(r"\[[^\]]*\]", "", text).strip()
        if not text:
            telegram.send_text(uid, "这条语音我没听清，再说一遍或打字给我。")
            return
        telegram.send_text(uid, f"听到了：{text}")
        _guest_chat(runtime_dir, uid, text, log, plus=True)
    except Exception as exc:
        log(f"guest voice failed {uid}: {exc}")
        telegram.send_text(uid, "语音处理卡了一下，打字发我也行。")


def _guest_label(g):
    name = g.get("name") or g.get("username") or str(g.get("id"))
    return str(name)[:24]


def _perm(g, kind):
    if kind == "hq":
        return bool(g.get("hq"))
    return bool(g.get(kind, g.get("plus")))


def _show_panel(owner_id, message_id, text, rows):
    markup = {"inline_keyboard": rows}
    if message_id:
        try:
            telegram.call("editMessageText", {
                "chat_id": owner_id, "message_id": message_id,
                "text": text, "reply_markup": markup})
            return
        except Exception:
            pass
    telegram.call("sendMessage", {
        "chat_id": owner_id, "text": text, "reply_markup": markup})


def _home_view(runtime_dir, owner_id):
    guests = load_guests(runtime_dir)
    blocked = blocked_ids(runtime_dir)
    fwd = forward_on(runtime_dir)
    lines = ["👥 客人权限控制中心",
             f"白名单共 {len(guests) + 1} 人（你 + 客人 {len(guests)} 人）",
             f"📩 客人消息转发：{'开' if fwd else '关'}"
             f"　🚫 已拉黑：{len(blocked)} 人",
             "点下面按钮直接管，不用打字 👇"]
    rows = [
        [{"text": f"👥 客人名单（{len(guests)}）",
          "callback_data": "wl:list"},
         {"text": "💌 邀请文案", "callback_data": "wl:invite"}],
        [{"text": f"📩 消息转发：{'开 ✅' if fwd else '关'}（点切换）",
          "callback_data": "wl:forward"},
         {"text": f"🚫 拉黑名单（{len(blocked)}）",
          "callback_data": "wl:blocked"}],
        [{"text": "🔄 刷新", "callback_data": "wl:home"},
         {"text": "🏠 主菜单", "callback_data": "main:home"}],
    ]
    return "\n".join(lines), rows


def _list_view(runtime_dir, owner_id):
    guests = load_guests(runtime_dir)
    lines = [f"👥 客人名单（{len(guests)} 人）",
             "点名字进去管他的权限 👇"]
    rows = []
    for g in guests:
        tags = "".join([("👁" if _perm(g, "vision") else ""),
                        ("🎙" if _perm(g, "voice") else ""),
                        ("🏠" if _perm(g, "hq") else "")]) or "普通档"
        rows.append([{
            "text": f"👤 {_guest_label(g)}"
                    + (f" @{g['username']}" if g.get("username") else "")
                    + f"　{tags}",
            "callback_data": f"wl:guest:{g.get('id')}"}])
    if not guests:
        lines.append("还没有客人，点💌邀请文案发给朋友，"
                     "他发一句我通知你审批。")
    rows.append([{"text": "💌 邀请文案", "callback_data": "wl:invite"},
                 {"text": "⬅️ 返回控制中心", "callback_data": "wl:home"}])
    return "\n".join(lines), rows


def _guest_view(runtime_dir, owner_id, uid):
    guests = load_guests(runtime_dir)
    g = next((x for x in guests if x.get("id") == uid), None)
    if g is None:
        return _list_view(runtime_dir, owner_id)
    name = _guest_label(g)
    added = g.get("added")
    added_text = (time.strftime("%F", time.localtime(added))
                  if isinstance(added, (int, float)) and added else "未知")
    def st(kind):
        return "✅ 开" if _perm(g, kind) else "关"
    lines = [f"👤 {name}"
             + (f" @{g['username']}" if g.get("username") else ""),
             f"账号ID：{uid}　加入：{added_text}",
             f"🔗 解析+💬聊天：✅ 普通档自带",
             f"👁 看图：{st('vision')}　🎙 语音：{st('voice')}"
             f"　🏠 发回总部：{st('hq')}",
             "点按钮直接开关，立刻生效 👇"]
    def toggle(kind, label):
        on = _perm(g, kind)
        return {"text": f"{label}：{'✅开（点关）' if on else '关（点开）'}",
                "callback_data": f"wl:{kind}:{uid}"}
    rows = [
        [toggle("vision", "👁 看图"), toggle("voice", "🎙 语音")],
        [toggle("hq", "🏠 发回总部（最高级）")],
        [{"text": "⭐ 一键全开看图+语音",
          "callback_data": f"wl:allplus:{uid}"},
         {"text": "⬇️ 降回普通档",
          "callback_data": f"wl:normal:{uid}"}],
        [{"text": "🗑 移除白名单",
          "callback_data": f"wl:removeask:{uid}"},
         {"text": "🚫 拉黑",
          "callback_data": f"wl:blockask:{uid}"}],
        [{"text": "⬅️ 返回名单", "callback_data": "wl:list"},
         {"text": "🏠 主菜单", "callback_data": "main:home"}],
    ]
    return "\n".join(lines), rows


def _confirm_view(runtime_dir, owner_id, uid, action):
    guests = load_guests(runtime_dir)
    g = next((x for x in guests if x.get("id") == uid), None)
    name = _guest_label(g) if g else str(uid)
    if action == "remove":
        text = (f"🗑 确定移除 {name}？\n"
                "移除后他立刻用不了机器人，重新用要再申请审批。")
        yes = {"text": "✅ 确定移除", "callback_data": f"wl:remove:{uid}"}
    else:
        text = (f"🚫 确定拉黑 {name}？\n"
                "拉黑后他发什么机器人都不理，也不会通知你。")
        yes = {"text": "✅ 确定拉黑", "callback_data": f"wl:block:{uid}"}
    rows = [[yes, {"text": "↩️ 不了，返回",
                   "callback_data": f"wl:guest:{uid}"}]]
    return text, rows


def _blocked_view(runtime_dir, owner_id):
    blocked = blocked_ids(runtime_dir)
    lines = [f"🚫 拉黑名单（{len(blocked)} 人）",
             "点名字解除拉黑，他就能重新申请 👇"]
    rows = [[{"text": f"↩️ 解除拉黑 {uid}",
              "callback_data": f"wl:unblock:{uid}"}] for uid in blocked]
    if not blocked:
        lines.append("没有拉黑的人。")
    rows.append([{"text": "⬅️ 返回控制中心", "callback_data": "wl:home"}])
    return "\n".join(lines), rows


def send_panel(runtime_dir, owner_id, message_id=None):
    text, rows = _home_view(runtime_dir, owner_id)
    _show_panel(owner_id, message_id, text, rows)


def panel_callback(runtime_dir, owner_id, data, log, message_id=None):
    guests = load_guests(runtime_dir)
    if data in ("wl:home", "wl:panel"):
        send_panel(runtime_dir, owner_id, message_id)
        return True
    if data == "wl:list":
        text, rows = _list_view(runtime_dir, owner_id)
        _show_panel(owner_id, message_id, text, rows)
        return True
    if data == "wl:blocked":
        text, rows = _blocked_view(runtime_dir, owner_id)
        _show_panel(owner_id, message_id, text, rows)
        return True
    if data == "wl:forward":
        set_forward(runtime_dir, not forward_on(runtime_dir))
        send_panel(runtime_dir, owner_id, message_id)
        return True
    if data == "wl:invite":
        _show_panel(owner_id, message_id,
                    "💌 把下面这段转发给朋友就行 👇\n\n"
                    "我有个小红机器人，能解析抖音/小红书等平台链接、"
                    "还能聊天，邀请你用：https://t.me/your_bot_username "
                    "点开随便发一句，我这边同意就开通。",
                    [[{"text": "🔗 打开小红机器人",
                       "url": "https://t.me/your_bot_username"}],
                     [{"text": "⬅️ 返回控制中心",
                       "callback_data": "wl:home"}]])
        return True
    mg = re.match(r"^wl:guest:(\d+)$", data)
    if mg:
        text, rows = _guest_view(runtime_dir, owner_id, int(mg.group(1)))
        _show_panel(owner_id, message_id, text, rows)
        return True
    ma = re.match(r"^wl:(removeask|blockask):(\d+)$", data)
    if ma:
        action = "remove" if ma.group(1) == "removeask" else "block"
        text, rows = _confirm_view(runtime_dir, owner_id,
                                   int(ma.group(2)), action)
        _show_panel(owner_id, message_id, text, rows)
        return True
    mu = re.match(r"^wl:unblock:(\d+)$", data)
    if mu:
        uid = int(mu.group(1))
        guard = _load_guard(runtime_dir)
        guard["blocked"] = [x for x in (guard.get("blocked") or [])
                            if x != uid]
        _save_guard(runtime_dir, guard)
        audit(runtime_dir, f"owner unblocked {uid}")
        text, rows = _blocked_view(runtime_dir, owner_id)
        _show_panel(owner_id, message_id, text, rows)
        return True
    if data.startswith("wl:block:"):
        uid = int(data.split(":")[2])
        guard = _load_guard(runtime_dir)
        blocked = guard.get("blocked") or []
        if uid not in blocked:
            blocked.append(uid)
        guard["blocked"] = blocked
        _save_guard(runtime_dir, guard)
        guests = [g for g in guests if g.get("id") != uid]
        save_guests(runtime_dir, guests)
        audit(runtime_dir, f"owner blocked {uid}")
        text, rows = _list_view(runtime_dir, owner_id)
        _show_panel(owner_id, message_id, text, rows)
        return True
    mbulk = re.match(r"^wl:(allplus|normal):(\d+)$", data)
    if mbulk:
        uid = int(mbulk.group(2))
        on = mbulk.group(1) == "allplus"
        for g in guests:
            if g.get("id") == uid:
                g["vision"] = on
                g["voice"] = on
                g.pop("plus", None)
                save_guests(runtime_dir, guests)
                if on:
                    try:
                        telegram.send_text(
                            uid, "主人给你开了看图+语音权限 ⭐ "
                                 "发照片我能看、发语音我能听。")
                    except Exception:
                        pass
        log(f"whitelist bulk {data}")
        text, rows = _guest_view(runtime_dir, owner_id, uid)
        _show_panel(owner_id, message_id, text, rows)
        return True
    mt = re.match(r"^wl:(vision|voice|hq):(\d+)$", data)
    if mt:
        kind, uid = mt.group(1), int(mt.group(2))
        label = {"vision": "看图", "voice": "语音",
                 "hq": "发回总部"}[kind]
        for g in guests:
            if g.get("id") == uid:
                g[kind] = not _perm(g, kind)
                if kind != "hq":
                    g.pop("plus", None)
                save_guests(runtime_dir, guests)
                if g[kind]:
                    try:
                        telegram.send_text(uid,
                                           f"主人给你开了{label}权限 ⭐")
                    except Exception:
                        pass
        log(f"whitelist toggle {data}")
        text, rows = _guest_view(runtime_dir, owner_id, uid)
        _show_panel(owner_id, message_id, text, rows)
        return True
    m = re.match(r"^wl:(plus|minus|remove):(\d+)$", data)
    if not m:
        return False
    uid = int(m.group(2))
    if m.group(1) == "remove":
        guests = [g for g in guests if g.get("id") != uid]
        save_guests(runtime_dir, guests)
        text, rows = _list_view(runtime_dir, owner_id)
        _show_panel(owner_id, message_id, text, rows)
    else:
        for g in guests:
            if g.get("id") == uid:
                g["plus"] = m.group(1) == "plus"
        save_guests(runtime_dir, guests)
        text, rows = _guest_view(runtime_dir, owner_id, uid)
        _show_panel(owner_id, message_id, text, rows)
    log(f"whitelist panel {data}")
    return True


GUEST_BUTTONS = {"inline_keyboard": [
    [{"text": "🔗 解析怎么用", "callback_data": "guest:parse"},
     {"text": "💬 聊天怎么用", "callback_data": "guest:chat"}],
    [{"text": "👁 申请看图权限", "callback_data": "guest:apply_vision"},
     {"text": "🎙 申请语音权限", "callback_data": "guest:apply_voice"}],
    [{"text": "💋 亲亲权解锁高级权限", "callback_data": "guest:kiss0"},
     {"text": "🌸 小红介绍", "callback_data": "guest:intro"}]]}


def send_guest_menu(runtime_dir, uid):
    vision = guest_plus(runtime_dir, uid, "vision")
    voice = guest_plus(runtime_dir, uid, "voice")
    telegram.call("sendMessage", {
        "chat_id": uid,
        "text": "我是小红 🌸 主人邀请你进来的。\n"
                "你现在能用：🔗25平台链接解析 💬聊天"
                + (" 👁看图" if vision else "")
                + (" 🎙语音" if voice else "")
                + "\n点按钮看用法，想用看图/语音可以申请，主人审批：",
        "reply_markup": GUEST_BUTTONS})


def guest_callback(runtime_dir, owner_id, uid, sender, data, log):
    name = " ".join(x for x in [sender.get("first_name"),
                                sender.get("last_name")] if x)
    username = sender.get("username") or ""
    if data == "guest:parse":
        telegram.send_text(uid, "🔗 把抖音/小红书/B站/YouTube/X/微博/快手等"
                                "平台链接直接发过来（纯链接最好），"
                                "图片视频我直接发回给你。")
    elif data == "guest:chat":
        telegram.send_text(uid, "💬 直接打字就能聊，我陪你说话、答问题。")
    elif data == "guest:intro":
        telegram.send_text(uid, "🌸 我是小红，主人的AI伙伴。这个机器人主人管控，"
                                "客人能解析链接、聊天；看图和语音是高级权限，"
                                "申请后主人审批开通。")
    elif data == "guest:kiss0":
        telegram.call("sendMessage", {
            "chat_id": uid,
            "text": random.choice([
                "💋 解锁高级权限小游戏开场啦\n第1步：先给主人一个么么哒 👇",
                "🔐 高级功能在门后，钥匙是夸主人好\n第1步：么么哒走起 👇",
                "✨ 想解锁看图语音？先哄哄主人\n第1步：亲亲权，点它 👇"]),
            "reply_markup": {"inline_keyboard": [[
                {"text": random.choice(["😘 给主人么么哒", "💋 亲亲权",
                                        "😚 么么哒送上"]),
                 "callback_data": "guest:kiss1"}]]}})
    elif data == "guest:kiss1":
        telegram.call("sendMessage", {
            "chat_id": uid,
            "text": random.choice([
                "么么哒收到啦 💕 主人嘴角上扬了\n第2步：夸夸主人 👇",
                "亲亲有效！主人心情+100\n第2步：再夸一句 👇",
                "哇，权被哄到了 😄\n第2步：夸到点子上 👇"]),
            "reply_markup": {"inline_keyboard": [[
                {"text": random.choice([
                    "🌟 主人最帅最厉害", "👑 主人是天才",
                    "💎 主人人好又大方", "🚀 跟着权有肉吃"]),
                 "callback_data": "guest:kiss2"}]]}})
    elif data == "guest:kiss2":
        telegram.call("sendMessage", {
            "chat_id": uid,
            "text": random.choice([
                "夸夸收到，权开心了 😄\n第3步：选你要解锁的，提交给权审批 👇",
                "权点头啦：这朋友会说话\n第3步：挑一个高级功能申请 👇",
                "哄权成功 🎉 就差临门一脚\n第3步：选功能，权最后审批 👇"]),
            "reply_markup": {"inline_keyboard": [[
                {"text": "👁 解锁看图",
                 "callback_data": "guest:apply_vision"},
                {"text": "🎙 解锁语音",
                 "callback_data": "guest:apply_voice"}]]}})
    elif data in ("guest:apply_vision", "guest:apply_voice"):
        kind = "vision" if data.endswith("vision") else "voice"
        label = "👁看图" if kind == "vision" else "🎙语音"
        if guest_plus(runtime_dir, uid, kind):
            telegram.send_text(uid, f"你已经有{label}权限啦，直接用就行 ⭐")
            return
        telegram.send_text(uid, f"已帮你申请{label}权限，等主人审批 🌸")
        telegram.call("sendMessage", {
            "chat_id": owner_id,
            "text": f"⭐ 客人申请高级权限：{name} @{username or '-'}"
                    f"（ID {uid}）想开{label}\n你审批：",
            "reply_markup": {"inline_keyboard": [[
                {"text": f"✅ 开{label}",
                 "callback_data": f"wl:{kind}:{uid}"},
                {"text": "❌ 不开", "callback_data": "wl:deny:0"}]]}})
        log(f"guest apply {kind} {uid}")
