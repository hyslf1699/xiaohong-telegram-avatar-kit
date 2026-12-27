"""Toolbox lane: file conversion + fun tools, owner only for now.

Text: 工具箱 / 骰子 / 抽奖 / 签到 / 二维码 <内容>
Photo caption: 转PDF / 转PNG / 压缩
Document caption: 转PDF(图片) / 转GIF(视频) / 提取音频(视频) / 转MP3(音频)
"""
import json
import os
import random
import subprocess
import sys
import threading
import time

sys.path.insert(0, os.path.expanduser("~/workspace/.pylibs"))
import telegram  # noqa: E402

MENU = (
    "🧰 小红工具箱\n\n"
    "📁 文件转换（发文件时在说明里写）：\n"
    "• 图片 +「转PDF」→ PDF\n"
    "• 图片 +「转PNG」/「压缩」\n"
    "• 视频文件 +「转GIF」/「提取音频」\n"
    "• 音频文件 +「转MP3」\n\n"
    "🎮 好玩：骰子 / 抽奖 / 签到\n"
    "🔳 二维码：发「二维码 内容」\n"
    "🔗 解析：直接发链接（25平台+Telegram帖子）"
)


def _sign_state(runtime_dir):
    path = os.path.join(runtime_dir, "toolbox_sign.json")
    try:
        return path, json.load(open(path, encoding="utf-8"))
    except Exception:
        return path, {}


def _convert(runtime_dir, chat_id, payload, log):
    kind = payload.get("kind")
    caption = (payload.get("caption") or "").strip()
    file_id = payload.get("file_id")
    outdir = os.path.join(runtime_dir, "outbox", f"tool-{payload.get('message_id')}")
    os.makedirs(outdir, exist_ok=True)
    try:
        telegram.send_text(chat_id, "🧰 转换中…")
        dl = os.path.join(runtime_dir, "downloads")
        os.makedirs(dl, exist_ok=True)
        src = os.path.join(dl, f"tool-{payload.get('message_id')}" +
                           os.path.splitext(payload.get("file_name") or ".bin")[1])
        src, _n = telegram.download_file(file_id, src)
        out = None
        if caption == "转PDF":
            from PIL import Image
            out = os.path.join(outdir, "converted.pdf")
            Image.open(src).convert("RGB").save(out, "PDF")
        elif caption == "转PNG":
            from PIL import Image
            out = os.path.join(outdir, "converted.png")
            Image.open(src).convert("RGBA").save(out, "PNG")
        elif caption == "压缩":
            from PIL import Image
            out = os.path.join(outdir, "compressed.jpg")
            img = Image.open(src).convert("RGB")
            img.thumbnail((1280, 1280))
            img.save(out, "JPEG", quality=70)
        elif caption == "转GIF":
            out = os.path.join(outdir, "converted.gif")
            subprocess.run(["ffmpeg", "-y", "-i", src, "-vf",
                            "fps=10,scale=480:-1", "-t", "15", out],
                           capture_output=True, timeout=120, check=True)
        elif caption in ("提取音频", "转MP3"):
            out = os.path.join(outdir, "audio.mp3")
            subprocess.run(["ffmpeg", "-y", "-i", src, "-vn",
                            "-codec:a", "libmp3lame", "-q:a", "2", out],
                           capture_output=True, timeout=180, check=True)
        elif caption == "转JPG":
            from PIL import Image
            out = os.path.join(outdir, "converted.jpg")
            Image.open(src).convert("RGB").save(out, "JPEG", quality=92)
        elif caption == "裁正方形":
            from PIL import Image
            out = os.path.join(outdir, "square.jpg")
            img = Image.open(src).convert("RGB")
            s = min(img.size)
            img.crop(((img.width - s) // 2, (img.height - s) // 2,
                      (img.width + s) // 2, (img.height + s) // 2)).save(
                          out, "JPEG", quality=92)
        elif caption == "黑白":
            from PIL import Image
            out = os.path.join(outdir, "bw.jpg")
            Image.open(src).convert("L").convert("RGB").save(
                out, "JPEG", quality=92)
        elif caption == "提取文字":
            import bailian_core
            reply = bailian_core.vision_reply(
                src, "提取图片里所有文字，原样输出，不要解释", log=log)
            telegram.send_text(chat_id, "📝 提取的文字：\n" + str(reply)[:3000])
            return
        elif caption == "证件照":
            from PIL import Image
            out = os.path.join(outdir, "idphoto.jpg")
            img = Image.open(src).convert("RGB")
            target = 295 / 413
            w, h = img.size
            if w / h > target:
                nw = int(h * target)
                img = img.crop(((w - nw) // 2, 0, (w + nw) // 2, h))
            else:
                nh = int(w / target)
                img = img.crop((0, 0, w, nh))
            img.resize((295, 413)).save(out, "JPEG", quality=95)
        elif caption == "取色":
            from PIL import Image
            img = Image.open(src).convert("RGB")
            img.thumbnail((100, 100))
            colors = img.getcolors(10000) or []
            top = sorted(colors, reverse=True)[:5]
            telegram.send_text(chat_id, "🎨 主色调：\n" + "\n".join(
                f"#{r:02X}{g:02X}{b:02X} ×{n}" for n, (r, g, b) in top))
            return
        elif caption == "加水印":
            from PIL import Image, ImageDraw
            out = os.path.join(outdir, "watermark.jpg")
            img = Image.open(src).convert("RGB")
            d = ImageDraw.Draw(img)
            d.text((img.width - 160, img.height - 40), "Xiaohong",
                   fill=(255, 255, 255))
            img.save(out, "JPEG", quality=92)
        elif caption == "转WAV":
            out = os.path.join(outdir, "audio.wav")
            subprocess.run(["ffmpeg", "-y", "-i", src, out],
                           capture_output=True, timeout=180, check=True)
        elif caption == "转文字":
            proc = subprocess.run(
                [os.path.expanduser("~/workspace/transcribe-venv/bin/python"),
                 "/opt/muse/assets/audio/transcribe_chunks.py",
                 "--model", os.path.expanduser("~/workspace/models/whisper-small"),
                 "--language", "zh", src],
                capture_output=True, text=True, timeout=600)
            txt = (proc.stdout or "").strip()[-3000:]
            telegram.send_text(chat_id, "📝 转文字：\n" + (txt or "没识别出内容"))
            return
        elif caption == "视频压缩":
            out = os.path.join(outdir, "compressed.mp4")
            subprocess.run(["ffmpeg", "-y", "-i", src, "-vf", "scale=854:-2",
                            "-c:v", "libx264", "-crf", "28", "-c:a", "aac", out],
                           capture_output=True, timeout=600, check=True)
        elif caption == "截封面":
            out = os.path.join(outdir, "cover.jpg")
            subprocess.run(["ffmpeg", "-y", "-i", src, "-ss", "1",
                            "-frames:v", "1", out],
                           capture_output=True, timeout=60, check=True)
        elif caption == "转MP4":
            out = os.path.join(outdir, "converted.mp4")
            subprocess.run(["ffmpeg", "-y", "-i", src, "-c:v", "libx264",
                            "-c:a", "aac", out],
                           capture_output=True, timeout=600, check=True)
        if not out or not os.path.exists(out):
            raise RuntimeError("转换没产出文件")
        telegram.send_document(chat_id, out, caption="✅ 转好了")
        log(f"toolbox convert {caption} ok")
    except Exception as exc:  # noqa: BLE001
        telegram.send_text(chat_id, f"转换失败 😢 {exc}"[:500])
        log(f"toolbox convert {caption} failed: {exc}")


def _pending_path(runtime_dir):
    return os.path.join(runtime_dir, "toolbox_pending.json")


def _pending_save(runtime_dir, token, payload):
    path = _pending_path(runtime_dir)
    try:
        data = json.load(open(path, encoding="utf-8"))
    except Exception:
        data = {}
    data[token] = {k: payload.get(k) for k in
                   ("kind", "file_id", "file_name", "mime_type",
                    "message_id", "caption")}
    json.dump(data, open(path, "w", encoding="utf-8"), ensure_ascii=False)


def _pending_pop(runtime_dir, token):
    path = _pending_path(runtime_dir)
    try:
        data = json.load(open(path, encoding="utf-8"))
    except Exception:
        return None
    item = data.pop(token, None)
    json.dump(data, open(path, "w", encoding="utf-8"), ensure_ascii=False)
    return item


CATEGORIES = {
    "query": ("🔍 查询", [("天气", "天气 深圳"), ("汇率", "汇率 100美元"),
                          ("IP查询", "IP查询 8.8.8.8"), ("翻译", "翻译 hello"),
                          ("成语", "成语 一心一意"), ("星座", "星座 白羊座"),
                          ("菜谱", "菜谱 红烧肉"), ("历史今天", "历史今天")]),
    "calc": ("🧮 计算", [("BMI", "BMI 170 65"), ("房贷", "房贷 100 4.1 30"),
                         ("换算", "换算 100斤"), ("进制", "进制 255"),
                         ("理财", "理财 10000 5 3"), ("年龄", "年龄 2000-01-01"),
                         ("倒计时", "倒计时 2027-01-01"), ("时间戳", "时间戳")]),
    "text": ("✍️ 文字", [("金额大写", "金额大写 1234.56"), ("繁体", "繁体 简体字"),
                         ("简体", "简体 簡體字"), ("拼音", "拼音 中国"),
                         ("摩斯", "摩斯 SOS"), ("分词", "分词 我爱北京"),
                         ("摘要", "摘要 粘贴文章"), ("对联", "对联 春")]),
    "image": ("🖼 图片", [("壁纸", "壁纸"), ("头像", "头像 主人"),
                          ("渐变图", "渐变图"), ("表情包", "表情包 哈哈哈"),
                          ("二维码", "二维码 https://example.com")]),
    "fun": ("🎮 好玩", [("骰子", "骰子"), ("抽奖", "抽奖"), ("签到", "签到"),
                        ("抛硬币", "抛硬币"), ("转盘", "转盘 火锅 烧烤"),
                        ("木鱼", "木鱼"), ("摸鱼", "摸鱼"),
                        ("密码生成", "密码生成")]),
    "media": ("📁 媒体转换", []),
}


def _show(chat_id, message_id, text, rows):
    """Edit the menu message in place; fall back to a new message."""
    markup = {"inline_keyboard": rows}
    if message_id:
        try:
            telegram.call("editMessageText", {
                "chat_id": chat_id, "message_id": message_id,
                "text": text, "reply_markup": markup})
            return
        except Exception:
            pass
    telegram.call("sendMessage", {
        "chat_id": chat_id, "text": text, "reply_markup": markup})


def _tool_rows():
    rows = [[{"text": label, "callback_data": f"toolmenu:{key}"}
             for key, (label, _) in list(CATEGORIES.items())[i:i + 2]]
            for i in range(0, len(CATEGORIES), 2)]
    rows.append([{"text": "🏠 返回主菜单", "callback_data": "main:home"}])
    return rows


def send_tool_menu(chat_id, message_id=None):
    _show(chat_id, message_id, "🧰 小红工具箱\n点分类选工具 👇", _tool_rows())


MAIN_MENU = [
    [{"text": "🔗 解析链接", "callback_data": "main:parse"},
     {"text": "🧰 工具箱", "callback_data": "main:tools"}],
    [{"text": "💬 聊天/双脑", "callback_data": "main:chat"},
     {"text": "🎙 语音", "callback_data": "main:voice"}],
    [{"text": "👥 客人权限", "callback_data": "wl:home"},
     {"text": "⚙️ 白名单设置", "callback_data": "wl:home"}],
]

MAIN_PAGES = {
    "parse": "🔗 解析链接\n直接把链接发给我就行：抖音/小红书/B站/YouTube/X等25平台+Telegram帖子，秒解析发回。\n不用记指令，丢链接就好。",
    "chat": "💬 聊天/双脑\n直接打字聊天。难题带上「认真想」三个字，双脑答辩。\n发照片我看图，带「修图」走修图。",
    "voice": "🎙 语音\n发语音我听得懂。说「用语音回复」我用语音回你，「不用语音」关掉。",
    "guest": "👥 客人权限\n点主菜单「客人权限」直接进控制中心：名单、逐人权限、邀请、拉黑全是按钮。",
    "settings": "⚙️ 白名单设置\n点主菜单「白名单设置」直接进控制中心，全是按钮不用打字。",
}


def send_main_menu(chat_id, message_id=None):
    _show(chat_id, message_id, "🌸 小红菜单\n点分区选功能，不用记指令 👇",
          MAIN_MENU)


def attempt(runtime_dir, handled_path, chat_id, payload, log=lambda t: None):
    kind = payload.get("kind")
    if kind == "callback":
        data = payload.get("data") or ""
        if data.startswith("main:"):
            telegram.mark_handled(
                f"{chat_id}:cb:{payload.get('callback_query_id')}",
                handled_path)
            try:
                telegram.call("answerCallbackQuery", {
                    "callback_query_id": payload.get("callback_query_id")})
            except Exception:
                pass
            key = data.split(":", 1)[1]
            if key == "tools":
                send_tool_menu(chat_id, payload.get('message_id'))
            elif key == "home":
                send_main_menu(chat_id, payload.get('message_id'))
            else:
                _show(chat_id, payload.get("message_id"),
                      MAIN_PAGES.get(key, ""),
                      [[{"text": "🏠 返回主菜单",
                         "callback_data": "main:home"}]])
            return True
        if data.startswith("toolmenu:"):
            telegram.mark_handled(
                f"{chat_id}:cb:{payload.get('callback_query_id')}",
                handled_path)
            try:
                telegram.call("answerCallbackQuery", {
                    "callback_query_id": payload.get("callback_query_id")})
            except Exception:
                pass
            parts = data.split(":")
            if len(parts) == 2:
                key = parts[1]
                label, tools = CATEGORIES.get(key, ("工具", []))
                if key == "media":
                    _show(chat_id, payload.get("message_id"),
                          "📁 把图片/视频/音频丢进来，我弹按钮让你选转换，"
                          "点了才处理 🌸",
                          [[{"text": "⬅️ 返回工具箱",
                             "callback_data": "toolmenu:home"},
                            {"text": "🏠 主菜单",
                             "callback_data": "main:home"}]])
                    return True
                rows = [[{"text": name,
                          "callback_data": f"toolmenu:{key}:{i}"}
                         for i, (name, _) in enumerate(tools[j:j + 2], j)]
                        for j in range(0, len(tools), 2)]
                rows.append([{"text": "⬅️ 返回工具箱",
                              "callback_data": "toolmenu:home"},
                             {"text": "🏠 主菜单",
                              "callback_data": "main:home"}])
                _show(chat_id, payload.get("message_id"),
                      f"{label}，点一个 👇", rows)
                return True
            if parts[1] == "home":
                send_tool_menu(chat_id, payload.get("message_id"))
                return True
            label, tools = CATEGORIES[parts[1]]
            name, example = tools[int(parts[2])]
            # No-input tools run immediately on tap, like an App.
            if name in ("壁纸", "头像", "渐变图", "骰子", "抽奖", "签到",
                        "抛硬币", "木鱼", "摸鱼", "密码生成", "历史今天",
                        "时间戳"):
                attempt(runtime_dir, handled_path, chat_id,
                        {"kind": "message", "origin": "typed_text",
                         "text": example, "message_id": 0}, log=log)
                return True
            telegram.send_text(
                chat_id, f"好，用「{name}」🌸\n照这个格式发给我：\n{example}")
            return True
        if not data.startswith("tool:"):
            return False
        telegram.mark_handled(
            f"{chat_id}:cb:{payload.get('callback_query_id')}", handled_path)
        try:
            telegram.call("answerCallbackQuery", {
                "callback_query_id": payload.get("callback_query_id")})
        except Exception:
            pass
        _, token, action = data.split(":", 2)
        item = _pending_pop(runtime_dir, token)
        if action == "none" or not item:
            telegram.send_text(chat_id, "好，不转换 🌸")
            return True
        if action == "vision":
            import bailian_lane
            threading.Thread(
                target=bailian_lane._run_vision,
                args=(chat_id, item.get("message_id"), item.get("file_id"),
                      item.get("caption") or "", runtime_dir, log),
                daemon=True).start()
            return True
        item["caption"] = action
        threading.Thread(target=_convert,
                         args=(runtime_dir, chat_id, item, log),
                         daemon=True).start()
        return True
    caption = (payload.get("caption") or "").strip()
    if kind in ("photo", "document") and payload.get("file_id"):
        # Ask first with buttons; conversion only after the user taps.
        # Edit-intent captions go to the owner agent as before.
        if any(w in caption for w in ("修", "改", "换", "去掉", "加上")):
            return False
        telegram.mark_handled(f"{chat_id}:{payload.get('message_id')}",
                              handled_path)
        token = str(payload.get("message_id"))
        _pending_save(runtime_dir, token, payload)
        mime = payload.get("mime_type") or ""
        if kind == "photo" or mime.startswith("image"):
            rows = [[{"text": "📄 转PDF", "callback_data": f"tool:{token}:转PDF"},
                     {"text": "🖼 转PNG", "callback_data": f"tool:{token}:转PNG"},
                     {"text": "🖼 转JPG", "callback_data": f"tool:{token}:转JPG"}],
                    [{"text": "🗜 压缩", "callback_data": f"tool:{token}:压缩"},
                     {"text": "⬛ 裁正方形", "callback_data": f"tool:{token}:裁正方形"},
                     {"text": "⚫ 黑白", "callback_data": f"tool:{token}:黑白"}],
                    [{"text": "📝 提取文字", "callback_data": f"tool:{token}:提取文字"},
                     {"text": "🎨 取色", "callback_data": f"tool:{token}:取色"},
                     {"text": "💧 加水印", "callback_data": f"tool:{token}:加水印"}],
                    [{"text": "🪪 证件照", "callback_data": f"tool:{token}:证件照"},
                     {"text": "👀 看图", "callback_data": f"tool:{token}:vision"},
                     {"text": "不用了", "callback_data": f"tool:{token}:none"}]]
            ask = "收到图片 🌸 要我做什么？点按钮确认，不点不转换。"
        elif mime.startswith("video"):
            rows = [[{"text": "🎞 转GIF", "callback_data": f"tool:{token}:转GIF"},
                     {"text": "🎵 提取音频", "callback_data": f"tool:{token}:提取音频"},
                     {"text": "🎬 转MP4", "callback_data": f"tool:{token}:转MP4"}],
                    [{"text": "🗜 视频压缩", "callback_data": f"tool:{token}:视频压缩"},
                     {"text": "🖼 截封面", "callback_data": f"tool:{token}:截封面"},
                     {"text": "不用了", "callback_data": f"tool:{token}:none"}]]
            ask = "收到视频 🌸 要做什么？点按钮确认，不点不转换。"
        elif mime.startswith("audio"):
            rows = [[{"text": "🎵 转MP3", "callback_data": f"tool:{token}:转MP3"},
                     {"text": "🎵 转WAV", "callback_data": f"tool:{token}:转WAV"},
                     {"text": "📝 转文字", "callback_data": f"tool:{token}:转文字"}],
                    [{"text": "不用了", "callback_data": f"tool:{token}:none"}]]
            ask = "收到音频 🌸 要做什么？点按钮确认，不点不转换。"
        else:
            rows = [[{"text": "不用了", "callback_data": f"tool:{token}:none"}]]
            ask = "收到文件 🌸 这个格式我暂时转不了，点不用了就行。"
        telegram.call("sendMessage", {
            "chat_id": chat_id, "text": ask,
            "reply_markup": {"inline_keyboard": rows}})
        log(f"toolbox ask {kind} {token}")
        return True
    if kind != "message" or payload.get("origin") != "typed_text":
        return False
    text = (payload.get("text") or "").strip()
    if text in ("菜单", "/menu", "指南", "/guide", "功能", "帮助", "/help",
                "/start") or text.startswith("/start "):
        telegram.mark_handled(f"{chat_id}:{payload.get('message_id')}",
                              handled_path)
        send_main_menu(chat_id)
        return True
    if text.split()[0] in ("壁纸", "头像", "渐变图", "表情包"):
        telegram.mark_handled(f"{chat_id}:{payload.get('message_id')}",
                              handled_path)

        def _img_tool():
            import urllib.request
            outdir = os.path.join(runtime_dir, "outbox")
            os.makedirs(outdir, exist_ok=True)
            try:
                if text.startswith("壁纸"):
                    out = os.path.join(outdir, "wallpaper.jpg")
                    urllib.request.urlretrieve(
                        "https://picsum.photos/1080/1920", out)
                    telegram.send_photo(chat_id, out, caption="🖼 随机壁纸")
                elif text.startswith("头像"):
                    seed = text[2:].strip() or "xiaohong"
                    out = os.path.join(outdir, "avatar.png")
                    urllib.request.urlretrieve(
                        "https://api.dicebear.com/9.x/adventurer/png?seed="
                        + seed, out)
                    telegram.send_photo(chat_id, out, caption="👤 头像好了")
                elif text.startswith("渐变图"):
                    from PIL import Image
                    out = os.path.join(outdir, "gradient.jpg")
                    img = Image.new("RGB", (1080, 1080))
                    px = img.load()
                    for y in range(1080):
                        for x in range(0, 1080, 4):
                            c = (int(255 * x / 1080), int(128 * y / 1080),
                                 int(255 * (1 - y / 1080)))
                            for dx in range(4):
                                px[x + dx, y] = c
                    img.save(out, "JPEG", quality=92)
                    telegram.send_photo(chat_id, out, caption="🌈 渐变图")
                else:
                    from PIL import Image, ImageDraw
                    out = os.path.join(outdir, "meme.jpg")
                    img = Image.new("RGB", (800, 800), (255, 240, 200))
                    d = ImageDraw.Draw(img)
                    d.text((60, 360), text[3:].strip() or "哈哈哈",
                           fill=(60, 40, 20))
                    img.save(out, "JPEG", quality=92)
                    telegram.send_photo(chat_id, out, caption="😂 表情包")
            except Exception as exc:  # noqa: BLE001
                telegram.send_text(chat_id, f"没生成成 😢 {exc}"[:300])
        threading.Thread(target=_img_tool, daemon=True).start()
        return True
    import tools_text
    if text.split()[0] in ("天气", "汇率", "IP查询", "翻译", "成语", "BMI",
                           "房贷", "换算", "进制", "时间戳", "年龄",
                           "金额大写", "繁体", "简体", "拼音", "摩斯",
                           "md5", "base64", "密码生成", "随机数", "UUID",
                           "抛硬币", "转盘", "历史今天", "木鱼", "摸鱼",
                           "倒计时", "日期计算", "理财", "亲戚称呼", "星座",
                           "菜谱", "诗词", "垃圾分类", "对联", "谜语", "缩写",
                           "摘要", "分词", "兽语", "短链", "抓网页", "密码强度") or text in ("工具箱", "/tools", "工具"):
        telegram.mark_handled(f"{chat_id}:{payload.get('message_id')}",
                              handled_path)

        def _run_tool():
            if text in ("工具箱", "/tools", "工具"):
                send_tool_menu(chat_id)
            else:
                telegram.send_text(chat_id, tools_text.handle(text) or tools_text.HELP)
        threading.Thread(target=_run_tool, daemon=True).start()
        return True
    if text in ("工具箱", "/tools", "工具"):
        telegram.mark_handled(f"{chat_id}:{payload.get('message_id')}",
                              handled_path)
        telegram.send_text(chat_id, MENU)
        return True
    if text in ("骰子", "掷骰子", "/dice"):
        telegram.mark_handled(f"{chat_id}:{payload.get('message_id')}",
                              handled_path)
        telegram.call("sendDice", {"chat_id": chat_id, "emoji": "🎲"})
        return True
    if text in ("抽奖", "/lottery"):
        telegram.mark_handled(f"{chat_id}:{payload.get('message_id')}",
                              handled_path)
        telegram.call("sendDice", {"chat_id": chat_id, "emoji": "🎰"})
        return True
    if text in ("签到", "/sign"):
        telegram.mark_handled(f"{chat_id}:{payload.get('message_id')}",
                              handled_path)
        path, state = _sign_state(runtime_dir)
        today = time.strftime("%Y-%m-%d")
        if state.get("last") == today:
            telegram.send_text(chat_id, f"今天签过啦，连续 {state.get('streak', 1)} 天 🌸")
        else:
            streak = state.get("streak", 0) + 1
            pts = state.get("points", 0) + 10 + streak
            json.dump({"last": today, "streak": streak, "points": pts},
                      open(path, "w", encoding="utf-8"))
            telegram.send_text(
                chat_id, f"✅ 签到成功！连续 {streak} 天，积分 {pts} 🌸")
        return True
    if text.startswith("二维码"):
        content = text[3:].strip()
        if not content:
            return False
        telegram.mark_handled(f"{chat_id}:{payload.get('message_id')}",
                              handled_path)

        def _qr():
            import qrcode
            out = os.path.join(runtime_dir, "outbox", "qr.png")
            os.makedirs(os.path.dirname(out), exist_ok=True)
            qrcode.make(content).save(out)
            telegram.send_photo(chat_id, out, caption="🔳 二维码好了")
        threading.Thread(target=_qr, daemon=True).start()
        return True
    return False
