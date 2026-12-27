"""Owner-only phone-number -> Telegram account lookup lane.

The Bot API has no phone lookup method.  This lane therefore only
becomes live after the owner's own MTProto user session is configured
in ``runtime/phone_lookup.json`` (api_id/api_hash/session, mode 0600)
and Telethon is installed.  Until then it answers honestly that the
personal-account key is still missing instead of pretending to search.

Safety boundaries (deliberate):
- owner private chat only (the poller only feeds owner payloads here,
  and this lane additionally refuses group payloads);
- one number per command, rate limited, no bulk lookup;
- the queried number is never logged or stored (only timestamps for
  the rate limit, and a masked tail in the reply);
- lookup goes through Telegram's own contacts.resolvePhone, so the
  target's "who can find me by my number" privacy setting decides:
  restricted numbers come back as not found, exactly like searching
  in the app.  No leaked databases, no scraping.
"""
import json
import os
import re
import threading
import time

import telegram

COMMAND_RE = re.compile(
    r"^(?:查账号|号码查账号|查号码|/phone(?:@[A-Za-z0-9_]+)?)"
    r"(?:[:：\s]+(.+))?$", re.S)
PHONE_RE = re.compile(r"^\+[1-9]\d{6,14}$")
MAX_PER_DAY = 20
MIN_INTERVAL_SECS = 3

USAGE = ("📱 号码查账号（只限你私聊用）\n"
         "直接把号码发给我就行，比如：+8613800138000\n"
         "国内11位手机号也可以直接发，自动补 +86。\n"
         "对方要是关了「通过号码找到我」，查不到是正常的，"
         "跟在 Telegram 里搜号码一样。")


def normalize_phone(raw):
    """Return E.164 (+...) or None.  China mobiles get +86."""
    if not isinstance(raw, str):
        return None
    text = re.sub(r"[\s\-().]", "", raw.strip())
    if text.startswith("00"):
        text = "+" + text[2:]
    if re.fullmatch(r"1[3-9]\d{9}", text):
        text = "+86" + text
    elif re.fullmatch(r"861[3-9]\d{9}", text):
        text = "+" + text
    if PHONE_RE.fullmatch(text):
        return text
    return None


def mask_phone(phone):
    return "+***" + phone[-4:]


def _config_path(runtime_dir):
    return os.path.join(runtime_dir, "phone_lookup.json")


def load_config(runtime_dir):
    try:
        with open(_config_path(runtime_dir), encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    return data


def readiness(runtime_dir):
    """List of missing pieces before a real lookup can run."""
    missing = []
    cfg = load_config(runtime_dir)
    if not cfg or not cfg.get("api_id") or not cfg.get("api_hash"):
        missing.append("个人账号钥匙 api_id/api_hash")
    session = (cfg or {}).get("session") or "phone_lookup.session"
    session_path = session if os.path.isabs(session) else os.path.join(
        runtime_dir, session)
    if not (os.path.exists(session_path)
            or os.path.exists(session_path + ".session")):
        missing.append("个人账号登录会话")
    try:
        import telethon  # noqa: F401
    except Exception:
        missing.append("Telethon 程序库")
    return missing


def lookup_phone(runtime_dir, phone):
    """Resolve one number via the owner's MTProto session.

    Returns a dict: {status: found|not_found|not_ready|error, ...}.
    Never raises, never logs the number.
    """
    missing = readiness(runtime_dir)
    if missing:
        return {"status": "not_ready", "missing": missing}
    cfg = load_config(runtime_dir)
    session = cfg.get("session") or "phone_lookup.session"
    session_path = session if os.path.isabs(session) else os.path.join(
        runtime_dir, session)
    if session_path.endswith(".session"):
        session_path = session_path[:-len(".session")]
    try:
        from telethon.sync import TelegramClient
        from telethon import functions
        from telethon.errors import (FloodWaitError,
                                     PhoneNotOccupiedError)
    except Exception as exc:  # pragma: no cover - readiness covers it
        return {"status": "error", "kind": type(exc).__name__}
    client = TelegramClient(session_path, int(cfg["api_id"]),
                            str(cfg["api_hash"]))
    try:
        client.connect()
        if not client.is_user_authorized():
            return {"status": "not_ready",
                    "missing": ["个人账号登录会话已失效，要重新登录一次"]}
        result = client(functions.contacts.ResolvePhoneRequest(
            phone=phone))
    except PhoneNotOccupiedError:
        return {"status": "not_found"}
    except FloodWaitError as exc:
        return {"status": "error", "kind": "flood_wait",
                "wait": getattr(exc, "seconds", None)}
    except Exception as exc:
        return {"status": "error", "kind": type(exc).__name__}
    finally:
        try:
            client.disconnect()
        except Exception:
            pass
    users = getattr(result, "users", None) or []
    for user in users:
        if getattr(user, "id", None):
            name = " ".join(part for part in (
                getattr(user, "first_name", "") or "",
                getattr(user, "last_name", "") or "") if part).strip()
            return {"status": "found", "user": {
                "id": user.id,
                "name": name or "（没填昵称）",
                "username": getattr(user, "username", None),
                "bot": bool(getattr(user, "bot", False)),
                "premium": bool(getattr(user, "premium", False)),
            }}
    return {"status": "not_found"}


def format_result(phone, result):
    masked = mask_phone(phone)
    status = result.get("status")
    if status == "found":
        user = result["user"]
        lines = [f"📱 {masked} 查到了：",
                 f"昵称：{user['name']}"]
        if user.get("username"):
            lines.append(f"用户名：@{user['username']}")
            lines.append(f"主页：https://t.me/{user['username']}")
        else:
            lines.append("用户名：没设置（手打 @ 找不到他，"
                         "群里点他头像能艾特）")
        lines.append(f"账号ID：{user['id']}")
        if user.get("bot"):
            lines.append("类型：机器人")
        if user.get("premium"):
            lines.append("会员：Premium")
        return "\n".join(lines)
    if status == "not_found":
        return (f"📱 {masked} 查不到。\n"
                "两种可能：这个号码没注册 Telegram，或者对方把"
                "「谁可以通过手机号码找到我」设成了「我的联系人」，"
                "你不在他联系人里。Telegram 不区分这两种，"
                "我也绕不过去。")
    if status == "not_ready":
        missing = "、".join(result.get("missing") or ["个人账号通道"])
        return (f"📱 {masked} 入口已经装好了，但还查不了：还差{missing}。\n"
                "普通机器人没有按号码查人的权限，必须借你的个人"
                "账号通道。钥匙那步还在冷却，2026-12-28 上午后"
                "只试一次，拿到并登录一次，这个命令就能真查了。\n"
                "现在先别反复点申请，越点冷却越久。")
    if result.get("kind") == "flood_wait":
        wait = result.get("wait")
        tail = f"约 {wait} 秒后再试。" if wait else "过一会儿再试。"
        return f"📱 Telegram 限流了，{tail}不要连着查。"
    return "📱 这次查询失败了（通道异常），过一会儿再试一次。"


def result_markup(result):
    if result.get("status") == "found" \
            and result.get("user", {}).get("username"):
        username = result["user"]["username"]
        return {"inline_keyboard": [[
            {"text": "打开他的主页", "url": f"https://t.me/{username}"},
        ]]}
    return None


def _rate_ok(runtime_dir, now=None):
    now = time.time() if now is None else now
    path = os.path.join(runtime_dir, "phone_lookup_rate.json")
    try:
        with open(path, encoding="utf-8") as f:
            stamps = [float(t) for t in json.load(f)
                      if isinstance(t, (int, float))]
    except (OSError, ValueError, TypeError):
        stamps = []
    stamps = [t for t in stamps if now - t < 86400]
    if stamps and now - max(stamps) < MIN_INTERVAL_SECS:
        return False, "太快了，隔几秒再查。"
    if len(stamps) >= MAX_PER_DAY:
        return False, f"今天已经查了 {MAX_PER_DAY} 次，明天再查，免得账号被限流。"
    stamps.append(now)
    try:
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(stamps, f)
        os.replace(tmp, path)
    except OSError:
        pass
    return True, ""


def attempt(runtime_dir, handled_path, chat_id, payload,
            log=lambda t: None, resolver=None, run_async=True):
    if not isinstance(payload, dict):
        return False
    if payload.get("kind") != "message" \
            or payload.get("origin") != "typed_text":
        return False
    raw = (payload.get("text") or "").strip()
    match = COMMAND_RE.match(raw)
    bare_phone = None
    if not match:
        # Like the reference bots: in owner private chat, a bare phone
        # number alone is the query.  In groups never intercept it.
        if payload.get("chat_type") not in (None, "private"):
            return False
        bare_phone = normalize_phone(raw)
        if bare_phone is None:
            return False
    # Owner private chat only: never answer this in a group, where the
    # number and the result would be visible to everyone.
    if payload.get("chat_type") not in (None, "private") \
            or payload.get("chat_id") not in (None, chat_id):
        telegram.mark_handled(
            f"{chat_id}:{payload.get('message_id')}", handled_path)
        telegram.send_text(chat_id,
                           "📱 号码查账号只在你和我的私聊里用，"
                           "群里不查，免得号码露给别人。")
        log("phone lookup refused in group")
        return True
    telegram.mark_handled(
        f"{chat_id}:{payload.get('message_id')}", handled_path)
    arg = bare_phone or (match.group(1) or "").strip()
    if not arg:
        telegram.send_text(chat_id, USAGE)
        log("phone lookup usage")
        return True
    phone = bare_phone or normalize_phone(arg)
    if phone is None:
        telegram.send_text(
            chat_id,
            "📱 这个号码格式不对。一次只查一个，带国家代码，"
            "比如：查账号 +8613800138000")
        log("phone lookup bad format")
        return True
    ok, why = _rate_ok(runtime_dir)
    if not ok:
        telegram.send_text(chat_id, "📱 " + why)
        log("phone lookup rate limited")
        return True
    resolve = resolver or lookup_phone

    def work():
        try:
            result = resolve(runtime_dir, phone)
        except Exception as exc:  # resolver must not kill the lane
            result = {"status": "error", "kind": type(exc).__name__}
        try:
            telegram.send_text(chat_id, format_result(phone, result),
                               markup=result_markup(result))
        except Exception:
            pass
        log(f"phone lookup {result.get('status')}")

    if run_async:
        threading.Thread(target=work, daemon=True).start()
    else:
        work()
    return True
