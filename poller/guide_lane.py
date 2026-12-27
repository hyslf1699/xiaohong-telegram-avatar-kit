"""Guide lane: instant command guide + buttons (no LLM wake).

/start /help /menu /guide or 指南/菜单 -> guide card with inline buttons.
Buttons explain parse rules, chat, voice, tasks. Pure code, instant.
"""
import re

import telegram
import voice_reply

# Voice is a MODE, not a template (2026-12-24 owner complaint:
# every voice request used to get one hard-coded sentence because
# this lane intercepted the message before Doubao ever saw it).
# Only explicit mode switches / one-off speak requests land here;
# any other message mentioning 语音 (e.g. asking why voice broke)
# falls through to the Doubao fast lane like normal chat.
VOICE_OFF_RE = re.compile(
    r"^(不用语音|别发语音|关(闭)?语音|发文字|用文字回复|文字回复我?)[。！! ]*$")
VOICE_ON_RE = re.compile(
    r"^(用语音回复我?|语音回复我?|开启语音|发语音(给我)?|听语音|"
    r"以后(都)?用语音(回复)?|甜美桃子|更甜一点?)[。！! ]*$|用语音回复|语音回我")
VOICE_SAY_RE = re.compile(r"^(?:用语音说|发语音说|念一下|读一下)[:： ]*(.+)$", re.S)

GUIDE = """👋 主人，我是小红。点下面按钮，或者直接发：

⚡ 秒解析：直接发纯链接（抖音/小红书/B站/微博/微信视频号等26个平台）
   例：把抖音分享文案整段粘贴发我就行
   → 程序直接解析，先发直链，再发文件，不用等我思考

📱 号码查账号：私聊发「查账号 +8613800138000」，查这个号码的 Telegram 昵称和 @用户名（个人账号通道接通后生效，对方关了通过号码查找就查不到）
💬 闲聊：直接打字，豆包快速通道秒回
👥 群聊：把我拉进群，我会主动问启动哪种模式——💬聊天模式每句接话、🔗解析模式只解析链接、🌸两个都开同时进行；发「群聊模式」随时切换，发「关闭群聊」让我安静
🎙 语音：说「用语音回复」开语音模式，我的回复会用甜美桃子声音念出来；说「不用语音」关。也可以发语音给我
🛠 做事：修图/写文案/查资料/做视频，直接说要什么，我本人处理

⚠️ 什么时候不解析：
· 链接后面带长指令（比如「解析完帮我改成GIF再写文案」）→ 走我本人，慢一点但一步到位
· 不支持的网站链接 → 我会告诉你
· 长视频超过50MB → 先发直链，文件换小一档清晰度发"""

PAGES = {
    "guide:parse": """⚡ 秒解析怎么用

直接发纯链接或整段分享文案，什么都不用多说。
支持：抖音、小红书、B站、YouTube、X、微博、快手、知乎、Instagram、微信公众号、微信视频号（sph分享链接）等26个平台。

流程：发链接 → 我回「解析中」→ 先秒发直链（点开就能看）→ 文件随后发到这里。

不要这样发：「帮我看看这个视频讲什么 https://...」——带问题就走聊天通道，慢。
想解析就只发链接；想聊内容，解析完再问我。""",
    "guide:chat": """💬 闲聊怎么用

直接打字就行，豆包快速通道接话，2-3秒回。
聊到要记事、查资料、做东西时，会自动转给我本人处理，你不用管。

想听语音回复就说「用语音回复」开语音模式，我回的话都会念出来；说「不用语音」关。你也可以直接发语音给我。""",
    "guide:work": """🛠 做事怎么用

直接说要什么，例如：
· 「帮我修这张图，不改脸」+ 发图片
· 「把这个链接的视频转成GIF」+ 链接
· 「帮我写一条朋友圈文案，卖产品」
· 「查一下这个GitHub项目能不能装」+ 链接

这类走我本人，会慢一点，但做完直接把成品发这里。""",
    "guide:cmds": """⌨️ 命令一览

/guide 或 /menu — 打开这个指南
/fast — 开关闲聊快速通道
/today — 今天要做的事
/goals — 我的目标
/tasks — 任务清单
/remind — 设提醒
/stop — 停下当前任务

记不住没关系，直接打字说也行。""",
}

BUTTONS = {"inline_keyboard": [
    [{"text": "⚡ 极速模式", "callback_data": "mode:fast"},
     {"text": "🛠 做事模式", "callback_data": "mode:work"}],
    [{"text": "⚡ 秒解析怎么用", "callback_data": "guide:parse"},
     {"text": "💬 闲聊怎么用", "callback_data": "guide:chat"}],
    [{"text": "🛠 做事怎么用", "callback_data": "guide:work"},
     {"text": "⌨️ 命令一览", "callback_data": "guide:cmds"}],
    [{"text": "👥 客人权限", "callback_data": "wl:home"},
     {"text": "⚙️ 白名单设置", "callback_data": "wl:home"}],
]}

MODES = {
    "mode:fast": (True, "⚡ 已切极速模式：纯链接秒解析，闲聊豆包秒回。做事类会自动转我本人，不用你切。"),
    "mode:work": (False, "🛠 已切做事模式：每条都我本人处理，慢一点但能干活、记事。想快就点极速模式。"),
}

INSTANT = {
    "/today": "📅 今天：把你的今日安排写在这里，或在主聊天问本体。",
    "/goals": "🎯 目标：把你的目标写在这里。",
    "/tasks": "✅ 进行中：把你的任务写在这里。",
    "/version": "小红 Telegram 分身 v0.2.0：整个机器人版，2026-12-28。",
    "/mode": None,
}

TRIGGERS = {"/start", "/help", "/menu", "/guide", "指南", "菜单",
            "命令指南", "怎么用"}


def send_guide(chat_id):
    telegram.call("sendMessage", {"chat_id": chat_id, "text": GUIDE,
                                  "reply_markup": BUTTONS})


def attempt(runtime_dir, handled_path, chat_id, payload,
            log=lambda t: None):
    if not isinstance(payload, dict):
        return False
    if payload.get("kind") == "callback":
        data = payload.get("data") or ""
        if data not in PAGES and data not in MODES:
            return False
        telegram.mark_handled(
            f"{chat_id}:cb:{payload.get('callback_query_id')}",
            handled_path)
        try:
            telegram.call("answerCallbackQuery", {
                "callback_query_id": payload.get("callback_query_id")})
        except Exception:
            pass
        if data in MODES:
            fast, text = MODES[data]
            telegram.settings_set(fast_lane=fast,
                                  runtime_dir=runtime_dir)
        else:
            text = PAGES[data]
        telegram.call("sendMessage", {
            "chat_id": chat_id, "text": text,
            "reply_markup": BUTTONS})
        log(f"guide lane button {data}")
        return True
    if payload.get("kind") != "message" \
            or payload.get("origin") != "typed_text":
        return False
    raw = (payload.get("text") or "").strip()
    text = raw.lower().split("@")[0].strip()
    say = VOICE_SAY_RE.match(raw)
    if say and say.group(1).strip():
        telegram.mark_handled(
            f"{chat_id}:{payload.get('message_id')}", handled_path)
        voice_reply.speak_async(chat_id, say.group(1).strip(),
                                runtime_dir, log)
        log("guide lane voice say")
        return True
    if VOICE_OFF_RE.match(text):
        telegram.mark_handled(
            f"{chat_id}:{payload.get('message_id')}", handled_path)
        voice_reply.set_enabled(runtime_dir, False)
        telegram.send_text(chat_id, "好，语音模式关了，以后打字回你。想听再说「用语音回复」。")
        log("guide lane voice off")
        return True
    if VOICE_ON_RE.match(text):
        telegram.mark_handled(
            f"{chat_id}:{payload.get('message_id')}", handled_path)
        voice_reply.set_enabled(runtime_dir, True)
        voice_reply.speak_async(
            chat_id,
            "好，语音模式开了。接下来我回你的话，都会用这个声音念一遍，"
            "念的是我真正回你的内容。想关就说不用语音。",
            runtime_dir, log)
        log("guide lane voice on")
        return True
    if text.startswith("/start "):
        text = "/start"
    if text not in TRIGGERS and text not in INSTANT:
        return False
    telegram.mark_handled(
        f"{chat_id}:{payload.get('message_id')}", handled_path)
    if INSTANT.get(text):
        telegram.call("sendMessage", {
            "chat_id": chat_id, "text": INSTANT[text],
            "reply_markup": BUTTONS})
        log(f"guide lane instant {text}")
        return True
    send_guide(chat_id)
    log("guide lane sent")
    return True
