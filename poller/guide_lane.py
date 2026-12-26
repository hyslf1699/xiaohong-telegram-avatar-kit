"""Guide lane: instant command guide + buttons (no LLM wake).

/start /help /menu /guide or 指南/菜单 -> guide card with inline buttons.
Buttons explain parse rules, chat, voice, tasks. Pure code, instant.
"""
import telegram

GUIDE = """👋 主人，我是小红。点下面按钮，或者直接发：

⚡ 秒解析：直接发纯链接（抖音/小红书/B站/微博等25个平台）
   例：把抖音分享文案整段粘贴发我就行
   → 程序直接解析，先发直链，再发文件，不用等我思考

💬 闲聊：直接打字，豆包快速通道秒回
🎙 语音：发语音给我，我听懂后回你；想听我说话就说「发语音」
🛠 做事：修图/写文案/查资料/做视频，直接说要什么，我本人处理

⚠️ 什么时候不解析：
· 链接后面带长指令（比如「解析完帮我改成GIF再写文案」）→ 走我本人，慢一点但一步到位
· 不支持的网站链接 → 我会告诉你
· 长视频超过50MB → 先发直链，文件换小一档清晰度发"""

PAGES = {
    "guide:parse": """⚡ 秒解析怎么用

直接发纯链接或整段分享文案，什么都不用多说。
支持：抖音、小红书、B站、YouTube、X、微博、快手、知乎、Instagram、微信公众号等25个平台。

流程：发链接 → 我回「解析中」→ 先秒发直链（点开就能看）→ 文件随后发到这里。

不要这样发：「帮我看看这个视频讲什么 https://...」——带问题就走聊天通道，慢。
想解析就只发链接；想聊内容，解析完再问我。""",
    "guide:chat": """💬 闲聊怎么用

直接打字就行，豆包快速通道接话，2-3秒回。
聊到要记事、查资料、做东西时，会自动转给我本人处理，你不用管。

想听语音回复就说「发语音」；你也可以直接发语音给我。""",
    "guide:work": """🛠 做事怎么用

直接说要什么，例如：
· 「帮我修这张图，不改脸」+ 发图片
· 「把这个链接的视频转成GIF」+ 链接
· 「帮我写一条朋友圈文案，卖修图」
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
]}

MODES = {
    "mode:fast": (True, "⚡ 已切极速模式：纯链接秒解析，闲聊豆包秒回。做事类会自动转我本人，不用你切。"),
    "mode:work": (False, "🛠 已切做事模式：每条都我本人处理，慢一点但能干活、记事。想快就点极速模式。"),
}

INSTANT = {
    "/today": "📅 今天：Telegram小红加速中；细节在主聊天问我。",
    "/goals": "🎯 目标：把小红分身在Telegram练顺。",
    "/tasks": "✅ 进行中：解析快车道、模式切换。卡住的我会主动说。",
    "/version": "小红 Telegram 分身 v2：秒解析+豆包极速闲聊+模式按钮，2026-12-24。",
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
    text = (payload.get("text") or "").strip().lower()
    text = text.split("@")[0]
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
