"""Parse lane: deterministic link parsing in the poller (no LLM wake).

Owner sends a supported platform link -> claim immediately, parse in a
thread (qiuyuantu first for douyin/xhs/bili/youtube/x, parsehub for
the other 20 platforms), send media back. This is how the original
ParseHubBot is fast: code, not an agent turn.
"""
import json
import os
import re
import subprocess
import threading
import time
import urllib.request

import telegram

DOMAINS = (
    "douyin.com", "iesdouyin.com", "xiaohongshu.com", "xhslink.com",
    "bilibili.com", "b23.tv", "youtube.com", "youtu.be", "twitter.com",
    "x.com", "weibo.com", "weibo.cn", "kuaishou.com", "zhihu.com",
    "instagram.com", "tiktok.com", "threads.net", "facebook.com",
    "tieba.baidu.com", "mp.weixin.qq.com", "channels.weixin.qq.com",
    "weixin.qq.com",
    "coolapk.com", "pipix.com", "izuiyou.com", "xiaoheihe.cn",
    "snapchat.com", "douban.com", "bgm.tv", "bangumi.tv",
    "toutiao.com", "medium.com", "jandan.net", "t.me", "telegram.me",
    "xiaoyuzhoufm.com",
)
QIUYUANTU_FIRST = ("douyin.com", "iesdouyin.com", "xiaohongshu.com",
                   "xhslink.com", "bilibili.com", "b23.tv",
                   "youtube.com", "youtu.be", "twitter.com", "x.com",
                   "weixin.qq.com", "channels.weixin.qq.com")
URL_RE = re.compile(r"https?://[^\s]+")
HOME = os.path.expanduser("~")


def _cache_key(url):
    """剪掉分享追踪尾巴：X/Twitter 帖子链接只留到帖子号，
    同条帖子不同人分享命中同一份缓存。"""
    m = re.match(r"(https?://(?:www\.)?(?:x|twitter)\.com/[^/]+/status/\d+)", url)
    return m.group(1) if m else url


def _buttons(direct_url=None, orig_url=None, audio_id=None):
    """学 Douyin Downloader 的按钮排布：音频整行在上，
    下载最高画质/原始链接两个外链按钮并排在下。"""
    rows = []
    if audio_id:
        rows.append([{"text": "🎵 音频",
                      "callback_data": f"paudio:{audio_id}"}])
    row = []
    if direct_url:
        row.append({"text": "⬇️ 下载最高画质", "url": direct_url})
    if orig_url:
        row.append({"text": "🔗 原始链接", "url": orig_url})
    if row:
        rows.append(row)
    return {"inline_keyboard": rows} if rows else None


def _register_audio(runtime_dir, src, title):
    """登记音频按钮的来源（本地文件或直链），返回短 id。"""
    aid = str(int(time.time() * 1000))[-10:]
    path = os.path.join(runtime_dir, "parse_audio.json")
    try:
        data = json.load(open(path))
    except Exception:
        data = {}
    data[aid] = {"src": src, "title": (title or "音频")[:120]}
    if len(data) > 100:
        data = dict(list(data.items())[-100:])
    try:
        json.dump(data, open(path, "w"))
    except Exception:
        return None
    return aid


def handle_audio_callback(runtime_dir, chat_id, audio_id, log=lambda t: None):
    """点「🎵 音频」：ffmpeg 抽音频发回，超限降码率。"""
    try:
        entry = json.load(open(os.path.join(
            runtime_dir, "parse_audio.json"))).get(audio_id)
    except Exception:
        entry = None
    if not entry:
        telegram.send_text(chat_id, "这条音频登记过期了，把链接再发我一次。")
        return
    src, title = entry["src"], entry.get("title") or "音频"
    outdir = os.path.join(runtime_dir, "outbox", f"paudio-{audio_id}")
    os.makedirs(outdir, exist_ok=True)
    out = os.path.join(outdir, "audio.mp3")
    try:
        telegram.send_text(chat_id, "🎵 抽音频中…")
        for args in (["-q:a", "2"], ["-b:a", "64k"]):
            subprocess.run(
                ["ffmpeg", "-y", "-i", src, "-vn", "-codec:a",
                 "libmp3lame", *args, out],
                capture_output=True, timeout=600, check=True)
            if os.path.getsize(out) <= 49 * 1024 * 1024:
                break
        telegram.call_multipart(
            "sendAudio", {"chat_id": chat_id, "title": title[:64]},
            "audio", out, timeout=300)
        log(f"parse audio ok {audio_id}")
    except Exception as e:  # noqa: BLE001
        log(f"parse audio failed {audio_id}: {e}")
        telegram.send_text(chat_id, "音频没抽出来 😢 把链接再发我试试。")


def _send_notice(chat_id, text, buttons=None):
    if buttons:
        telegram.send_text(chat_id, text, markup=buttons)
    else:
        telegram.send_text(chat_id, text)


def _domain(url):
    m = re.match(r"https?://([^/]+)", url)
    return m.group(1).lower() if m else ""


def eligible(payload):
    if not isinstance(payload, dict):
        return None
    if payload.get("kind") != "message" or payload.get("origin") != "typed_text":
        return None
    if payload.get("command_class") != "message" or payload.get(
            "chat_type") not in ("private", "group", "supergroup"):
        return None
    text = payload.get("text") or ""
    urls = URL_RE.findall(text)
    for url in urls:
        d = _domain(url)
        if any(d == dom or d.endswith("." + dom) for dom in DOMAINS):
            # Mostly-a-link messages only; long instructions go to Muse.
            rest = URL_RE.sub("", text).strip()
            if len(rest) <= 120:
                return url
    return None


def _qiuyuantu(url, outdir):
    # Ensure local service up (localhost only).
    try:
        urllib.request.urlopen("http://127.0.0.1:18000/api/health", timeout=2)
    except Exception:
        subprocess.Popen(
            ["bash", f"{HOME}/workspace/shizhen-trial/start-local.sh"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(30):
            time.sleep(1)
            try:
                urllib.request.urlopen(
                    "http://127.0.0.1:18000/api/health", timeout=2)
                break
            except Exception:
                continue
    req = urllib.request.Request(
        "http://127.0.0.1:18000/api/parse",
        data=json.dumps({"url": url}).encode(),
        headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=90) as r:
        data = json.loads(r.read())
    return data


def _download(url, dest, referer=None):
    # xhs CDN via proxy truncates urllib downloads mid-body (silently:
    # read() just stops), and Range-resume still left 4/8 imgs short
    # in testing 2026-12-25. Truncated PNG -> sendPhoto rejects ->
    # document fallback -> no preview. curl gets complete files and
    # --fail makes an incomplete transfer an error, never a bad file.
    cmd = ["curl", "-sL", "--fail", "--retry", "5", "--retry-all-errors",
           "--connect-timeout", "15", "--max-time", "300",
           "-A", "Mozilla/5.0"]
    if referer:
        cmd += ["-e", referer]
    cmd += ["-o", dest, url]
    proc = subprocess.run(
        cmd,
        capture_output=True, text=True, timeout=330)
    if proc.returncode != 0 or not os.path.isfile(dest) \
            or os.path.getsize(dest) == 0:
        raise RuntimeError(
            f"download failed rc={proc.returncode}: {proc.stderr[:200]}")
    return dest


def _cache_path(runtime_dir):
    return os.path.join(runtime_dir, "parse_cache.json")


def _cache_get(runtime_dir, url):
    try:
        return json.load(open(_cache_path(runtime_dir))).get(url)
    except Exception:
        return None


def _is_cover_only(url, title, media):
    """视频号只拿到封面是失败结果，不能当成功缓存（2026-12-28 踩坑：
    失败那次的封面被缓存，之后重发永远命中旧封面，像一直解析不了）。"""
    if "weixin.qq.com" not in url:
        return False
    if "未返回可下载视频" in (title or ""):
        return True
    return bool(media) and all(m.get("type") == "photo" for m in media)


def _cache_put(runtime_dir, url, entry):
    try:
        path = _cache_path(runtime_dir)
        data = {}
        try:
            data = json.load(open(path))
        except Exception:
            pass
        data[url] = entry
        if len(data) > 300:
            data = dict(list(data.items())[-300:])
        json.dump(data, open(path, "w"))
    except Exception:
        pass


def _adapt_image(path):
    """ParseHubBot media_processing_unit lite: real-format detect,
    non-jpeg -> jpeg, downscale >2560, recompress >9MB. Returns path."""
    try:
        with open(path, "rb") as fh:
            magic = fh.read(12)
        is_jpeg = magic[:3] == b"\xff\xd8\xff"
        is_img = is_jpeg or magic[:8] == b"\x89PNG\r\n\x1a\n" or \
            (magic[:4] == b"RIFF" and magic[8:12] == b"WEBP")
        if not is_img:
            return path
        from PIL import Image
        im = Image.open(path)
        im.load()
        big = max(im.size) > 2560 or os.path.getsize(path) > 9 * 1024 * 1024
        if is_jpeg and not big:
            return path
        if max(im.size) > 2560:
            im.thumbnail((2560, 2560))
        conv = path + ".conv.jpg"
        im.convert("RGB").save(conv, "JPEG", quality=88)
        return conv
    except Exception:
        return path


def _send_files(chat_id, files, caption, direct_url=None, orig_url=None):
    """Returns (sent_count, cache_media) cache_media=[{type,file_id}]."""
    flat = []
    for path in files:
        if os.path.isdir(path):
            for root, _d, names in os.walk(path):
                flat += [os.path.join(root, n) for n in sorted(names)]
        else:
            flat.append(path)
    flat = [f for f in flat if os.path.isfile(f) and os.path.getsize(f) > 0][:20]
    images, videos, others = [], [], []
    for path in flat:
        ext = os.path.splitext(path)[1].lower()
        if ext in (".jpg", ".jpeg", ".png", ".webp"):
            images.append(_adapt_image(path))
        elif ext in (".mp4", ".mov", ".webm"):
            videos.append(path)
        else:
            others.append(path)
    sent, cache_media = 0, []
    cap = (caption or "")[:900] or None
    # Album first (ParseHubBot media_group): one grouped message.
    if len(images) >= 2:
        try:
            results = telegram.send_album_groups(chat_id, images, caption=cap)
            for r in results:
                for m in (r.get("result") or []):
                    if m.get("photo"):
                        cache_media.append({"type": "photo",
                                            "file_id": m["photo"][-1]["file_id"]})
            sent += len(images)
            images, cap = [], None
        except Exception:
            pass  # fall through to singles
    for path in images:
        try:
            r = telegram.send_photo(chat_id, path, caption=cap)
            ph = (r.get("result") or {}).get("photo")
            if ph:
                cache_media.append({"type": "photo", "file_id": ph[-1]["file_id"]})
        except Exception:
            telegram.send_document(chat_id, path, caption=cap)
        sent += 1
        cap = None
    for path in videos:
        if os.path.getsize(path) > 49 * 1024 * 1024:
            mb = os.path.getsize(path) // 1048576
            if direct_url:
                _send_notice(
                    chat_id,
                    f"此视频 {mb}MB，超过 Telegram 限制，"
                    "点下面按钮在浏览器打开并保存 ⬇️⬇️⬇️",
                    _buttons(direct_url, orig_url))
                sent += 1
            else:
                telegram.send_text(
                    chat_id, f"文件 {mb}MB 超过 Telegram 机器人 50MB 上限，发不了原文件，需要我压缩或分段就说一声。")
            continue
        try:
            r = telegram.call_multipart(
                "sendVideo", {"chat_id": chat_id,
                              "supports_streaming": "true",
                              **({"caption": cap} if cap else {})},
                "video", path, timeout=300)
            vid = (r.get("result") or {}).get("video")
            if vid:
                cache_media.append({"type": "video", "file_id": vid["file_id"]})
        except Exception:
            telegram.send_document(chat_id, path, caption=cap)
        sent += 1
        cap = None
    for path in others:
        if os.path.getsize(path) > 49 * 1024 * 1024:
            if direct_url:
                _send_notice(
                    chat_id,
                    "此文件超过 Telegram 限制，点下面按钮打开保存 ⬇️",
                    _buttons(direct_url, orig_url))
                sent += 1
            continue
        telegram.send_document(chat_id, path, caption=cap)
        sent += 1
        cap = None
    return sent, cache_media


def _real_files(files):
    """展开目录，只留真实存在的非空文件（ParseHub 纯文字帖会回一个空目录）。"""
    flat = []
    for path in files or []:
        if os.path.isdir(path):
            for root, _d, names in os.walk(path):
                flat += [os.path.join(root, n) for n in sorted(names)]
        else:
            flat.append(path)
    return [f for f in flat if os.path.isfile(f) and os.path.getsize(f) > 0]


def _text_body(title):
    """去掉 Source 段和作者/提示行，剩下的才是爬到的正文。"""
    body = re.split(r"\n\s*▎Source\s*\n", title or "")[0]
    lines = [ln for ln in body.splitlines()
             if not ln.strip().startswith(("👤", "ℹ️", "📐"))]
    return "\n".join(lines).strip()


def _send_text_chunks(chat_id, text, orig_url=None):
    """纯文字结果分段发回，最后一块挂原始链接按钮。"""
    text = (text or "").strip() or "解析好了"
    chunks = [text[i:i + 3400] for i in range(0, len(text), 3400)]
    for i, chunk in enumerate(chunks):
        if i == len(chunks) - 1 and orig_url:
            _send_notice(chat_id, chunk, _buttons(None, orig_url))
        else:
            telegram.send_text(chat_id, chunk)
    return len(chunks)


def _send_cached(chat_id, entry):
    media = entry.get("media") or []
    if not media:
        return 0
    cap = (entry.get("title") or "")[:900]
    if len(media) == 1:
        m = media[0]
        method = "sendPhoto" if m["type"] == "photo" else "sendVideo"
        key = "photo" if m["type"] == "photo" else "video"
        telegram.call(method, {"chat_id": chat_id, key: m["file_id"],
                               "caption": cap})
        return 1
    for i in range(0, len(media), 10):
        batch = media[i:i + 10]
        if len(batch) == 1:
            m = batch[0]
            method = "sendPhoto" if m["type"] == "photo" else "sendVideo"
            key = "photo" if m["type"] == "photo" else "video"
            telegram.call(method, {"chat_id": chat_id, key: m["file_id"]})
        else:
            telegram.call("sendMediaGroup", {
                "chat_id": chat_id,
                "media": json.dumps([
                    {"type": m["type"], "media": m["file_id"],
                     **({"caption": cap} if i == 0 and j == 0 else {})}
                    for j, m in enumerate(batch)])})
    return len(media)


def _tg_embed(url, outdir):
    """Telegram post link via public embed page: text + photo/video."""
    import html as _html
    m = re.match(r"https?://t\.me/(?:s/)?([A-Za-z0-9_]+)/(\d+)", url)
    if not m:
        raise RuntimeError("不是帖子链接，要带频道名和帖子号，如 t.me/频道/123")
    embed = f"https://t.me/{m.group(1)}/{m.group(2)}?embed=1"
    req = urllib.request.Request(embed, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=30) as r:
        page = r.read().decode("utf-8", "ignore")
    if "tgme_widget_message" not in page:
        raise RuntimeError("这个频道关了网页预览或帖子不存在，"
                           "要等 MTProto 通道（api_id）才能读")
    text_m = re.search(
        r'tgme_widget_message_text[^>]*>(.*?)</div>', page, re.S)
    text = ""
    if text_m:
        text = _html.unescape(re.sub(r"<br\s*/?>", "\n",
                                     re.sub(r"<[^>]+>", "", text_m.group(1))))
    files = []
    for i, vm in enumerate(re.findall(r'src="(https://[^"]+\.mp4[^"]*)"', page)):
        files.append(_download(_html.unescape(vm),
                               os.path.join(outdir, f"tgvideo{i}.mp4")))
    photos = re.findall(r"background-image:url\('(https://[^']+)'\)", page)
    # Last background is usually the channel avatar; drop duplicates.
    seen = set()
    for i, pm in enumerate(photos):
        if pm in seen:
            continue
        seen.add(pm)
        try:
            files.append(_download(pm, os.path.join(outdir, f"tgimg{i}.jpg")))
        except Exception:
            pass
    if not files and not text.strip():
        raise RuntimeError("帖子里没找到文字或媒体（可能是文件/语音，"
                           "要等 MTProto 通道）")
    direct = None
    vids_src = re.findall(r'src="(https://[^"]+\.mp4[^"]*)"', page)
    if vids_src:
        import html as _h2
        direct = _h2.unescape(vids_src[0])
    return text.strip(), files, direct



def _podcast_xiaoyuzhou(chat_id, url, outdir, runtime_dir, log):
    """小宇宙播客解析：抓单集页 HTML，扒 og 标题/简介/封面 +
    页面内嵌的 m4a 音频直链 + 时长。50MB 内直接发音频文件，
    超限给直链按钮（同超大文件规矩）。"""
    import html as _html
    req = urllib.request.Request(url, headers={
        "User-Agent": "Mozilla/5.0 (Linux; Android 14) "
                      "AppleWebKit/537.36 Chrome/120 Mobile Safari/537.36"})
    page = urllib.request.urlopen(req, timeout=30).read().decode(
        "utf-8", "ignore")
    def _og(prop):
        m = re.search(r'og:%s" content="([^"]+)' % prop, page)
        return _html.unescape(m.group(1)).strip() if m else ""
    title = _og("title")
    desc = _og("description")
    cover = _og("image")
    m = re.search(r'https://media\.xyzcdn\.net/[^" ]+\.m4a', page)
    if not m:
        raise RuntimeError("页面里没找到音频直链")
    audio_url = m.group(0)
    dm = re.search(r'"duration":(\d+)', page)
    duration = int(dm.group(1)) if dm else 0
    size = 0
    try:
        head = urllib.request.urlopen(
            urllib.request.Request(audio_url, method="HEAD"),
            timeout=20)
        size = int(head.headers.get("Content-Length") or 0)
    except Exception:
        pass
    mins = duration // 60
    caption = ("🎙 %s\n⏱ 约%d分钟 · %.0fMB\n\n%s\n\n▎Source\n%s"
               % (title, mins, size / 1048576, desc[:500], url))[:1000]
    buttons = {"inline_keyboard": [[
        {"text": "⬇️ 下载音频", "url": audio_url},
        {"text": "🔗 原始链接", "url": url}]]}
    # Episode cover (单集封面) differs from podcast album cover
    # (专辑封面, the og:image). Send both, episode first.
    ep_cover = ""
    try:
        nd = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>',
                       page, re.S)
        if nd:
            ep = (json.loads(nd.group(1)).get("props", {})
                  .get("pageProps", {}).get("episode", {}))
            ep_cover = ((ep.get("image") or {}).get("picUrl") or "")
            album = (((ep.get("podcast") or {}).get("image") or {})
                     .get("picUrl") or "")
            if album:
                cover = album
    except Exception:
        pass
    main_cover = ep_cover or cover
    if main_cover:
        try:
            telegram.call("sendPhoto", {
                "chat_id": chat_id, "photo": main_cover,
                "caption": caption, "reply_markup": buttons})
        except Exception:
            telegram.send_text(chat_id, caption, markup=buttons)
    else:
        telegram.send_text(chat_id, caption, markup=buttons)
    if ep_cover and cover and ep_cover != cover:
        try:
            telegram.call("sendPhoto", {
                "chat_id": chat_id, "photo": cover,
                "caption": "💿 专辑封面"})
        except Exception:
            pass
    # Full Show Notes text lives in the page's __NEXT_DATA__ JSON.
    shownotes = ""
    try:
        nd = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>',
                       page, re.S)
        if nd:
            data = json.loads(nd.group(1))
            found = []
            def _walk(o):
                if isinstance(o, dict):
                    for k, v in o.items():
                        if k == "shownotes" and isinstance(v, str):
                            found.append(v)
                        else:
                            _walk(v)
                elif isinstance(o, list):
                    for v in o:
                        _walk(v)
            _walk(data)
            if found:
                raw = max(found, key=len)
                raw = re.sub(r"</p>|<br\s*/?>", "\n", raw)
                raw = re.sub(r"<[^>]+>", "", raw)
                shownotes = _html.unescape(raw)
                shownotes = re.sub(r"\n{3,}", "\n\n", shownotes).strip()
    except Exception as exc:  # noqa: BLE001
        log(f"podcast shownotes failed: {exc}")
    if shownotes:
        text = "📝 Show Notes\n\n" + shownotes
        for i in range(0, len(text), 3400):
            telegram.send_text(chat_id, text[i:i + 3400])
    if size and size <= 48 * 1024 * 1024:
        path = _download(audio_url, os.path.join(outdir, "podcast.m4a"))
        telegram.call_multipart(
            "sendAudio",
            {"chat_id": chat_id, "title": title[:64],
             "duration": duration},
            "audio", path, timeout=300)
    elif size:
        telegram.send_text(
            chat_id,
            "此音频 %.0fMB，超过 Telegram 限制，点上面「⬇️ 下载音频」"
            "按钮在浏览器打开并保存 ⬇️⬇️⬇️" % (size / 1048576))
    log(f"parse lane podcast ok {url} size={size}")
    return title

def _run(chat_id, message_id, url, runtime_dir, log):
    t0 = time.time()
    outdir = os.path.join(runtime_dir, "outbox", f"parse-{chat_id}-{message_id}-{int(time.time() * 1000)}")
    os.makedirs(outdir, exist_ok=True)
    try:
        telegram.send_text(chat_id, "🔗👀")
    except Exception:
        pass
    cached = _cache_get(runtime_dir, _cache_key(url))
    if cached and _is_cover_only(url, cached.get("title"),
                                  cached.get("media")):
        log(f"parse lane stale cover-only cache ignored {url}")
        cached = None
    if cached:
        try:
            if cached.get("text_only"):
                _send_text_chunks(chat_id, cached.get("title") or "", url)
                telegram.send_text(chat_id, "⚡ 缓存秒回，纯文字")
            else:
                n = _send_cached(chat_id, cached)
                if len(cached.get("title") or "") > 900:
                    _send_text_chunks(
                        chat_id, "📝 全文\n\n" + cached["title"], url)
                _send_notice(chat_id, f"⚡ 缓存秒回，{n} 个文件",
                             _buttons(cached.get("direct_url"), url))
            log(f"parse lane cache hit {url}")
            return
        except Exception:
            pass
    errors = []
    if _domain(url).endswith("xiaoyuzhoufm.com"):
        engines = ["podcast"]
    elif _domain(url) in ("t.me", "telegram.me"):
        engines = ["tgembed"]
    elif any(d in _domain(url) for d in ("douyin", "xiaohongshu", "xhslink")):
        engines = ["parsehub", "qiuyuantu"]
    elif _domain(url) == "mp.weixin.qq.com":
        engines = ["parsehub", "qiuyuantu"]
    elif any(_domain(url).endswith(d) for d in QIUYUANTU_FIRST):
        engines = ["qiuyuantu", "parsehub"]
    else:
        engines = ["parsehub", "qiuyuantu"]
    text_fallback = None
    for engine in engines:
        direct_url = None
        audio_src = None
        try:
            if engine == "podcast":
                _podcast_xiaoyuzhou(chat_id, url, outdir, runtime_dir, log)
                telegram.send_text(
                    chat_id,
                    f"✅ 解析好了，用时 {time.time()-t0:.0f} 秒")
                return
            if engine == "tgembed":
                text, files, direct_url = _tg_embed(url, outdir)
                title = (text + "\n\n▎Source\n" + url) if text else "▎Source\n" + url
                if not files:
                    telegram.send_text(chat_id, title[:3500])
                    telegram.send_text(
                        chat_id, f"✅ 读好了，纯文字帖，用时 {time.time()-t0:.0f} 秒")
                    log(f"parse lane ok tgembed-text {url}")
                    return
            elif engine == "qiuyuantu":
                resp = _qiuyuantu(url, outdir)
                data = resp.get("data") or resp
                title = data.get("title") or ""
                author = (data.get("author") or {}).get("name")
                if author:
                    title = title + f"\n👤 {author}"
                for _k in ("content", "description", "text", "desc"):
                    _extra = str(data.get(_k) or "").strip()
                    if _extra and _extra not in title:
                        title = (title + "\n\n" + _extra).strip()
                        break
                if data.get("notice"):
                    title = title + f"\nℹ️ {data['notice']}"
                title = title + "\n\n▎Source\n" + url
                files = []
                is_channels = data.get("source") == "wechat-channels"
                referer = (data.get("video_headers") or {}).get("Referer")
                fmts = data.get("formats") or []
                vids = [f for f in fmts if f.get("url")]
                if is_channels and data.get("video_url"):
                    # Primary is H.264 (best phone compatibility); formats
                    # holds only the H.265 backup. Skip the signed direct
                    # link message and the cover image for channels.
                    files.append(_download(
                        data["video_url"],
                        os.path.join(outdir, "video.mp4"),
                        referer=referer))
                    vids = []
                if vids:
                    # 最高档直链挂按钮；文件只下载 50MB 内能发的档。
                    top = max(vids, key=lambda f: f.get("height") or 0)
                    direct_url = top["url"]
                    fits = [f for f in vids
                            if not f.get("filesize")
                            or f["filesize"] <= 45 * 1024 * 1024]
                    if fits:
                        best = max(fits, key=lambda f: f.get("height") or 0)
                        files.append(_download(
                            best["url"], os.path.join(outdir, "video.mp4")))
                        audio_src = files[-1]
                    elif top.get("filesize"):
                        # 已知超限：不下载，学 Douyin Downloader 给直链按钮。
                        mb = top["filesize"] // 1048576
                        aid = _register_audio(runtime_dir, direct_url, title)
                        _send_notice(
                            chat_id,
                            (title or "解析好了")[:900]
                            + f"\n\n此视频 {mb}MB，超过 Telegram 限制，"
                            "点下面按钮在浏览器打开并保存 ⬇️⬇️⬇️",
                            _buttons(direct_url, url, aid))
                        telegram.send_text(
                            chat_id,
                            f"✅ 解析好了，直链到手，用时 {time.time()-t0:.0f} 秒")
                        log(f"parse lane ok oversize-direct {url}")
                        return
                    else:
                        files.append(_download(
                            top["url"], os.path.join(outdir, "video.mp4")))
                        audio_src = files[-1]
                elif data.get("video_url") and not files:
                    if not is_channels:
                        direct_url = data["video_url"]
                    files.append(_download(
                        data["video_url"],
                        os.path.join(outdir, "video.mp4"),
                        referer=referer))
                    audio_src = files[-1]
                img_urls = [] if (is_channels and files) else [
                    (img.get("url") if isinstance(img, dict) else img)
                    for img in (data.get("images") or [])]
                img_urls = [u for u in img_urls if u]
                if img_urls:
                    from concurrent.futures import ThreadPoolExecutor
                    with ThreadPoolExecutor(max_workers=4) as ex:
                        files += list(ex.map(
                            lambda iu: _download(
                                iu[1], os.path.join(outdir, f"img{iu[0]}.jpg")),
                            enumerate(img_urls)))
                # 没媒体不立刻判失败：可能纯文字帖，交给下面文字兜底。
            else:
                proc = subprocess.run(
                    [f"{HOME}/workspace/parse-hub-trial/venv/bin/python",
                     f"{HOME}/workspace/parse-hub-trial/parse_link.py",
                     url, outdir],
                    capture_output=True, text=True, timeout=180)
                info = json.loads(proc.stdout.strip().splitlines()[-1])
                if not info.get("ok"):
                    raise RuntimeError(info.get("error", "parse failed"))
                title = info.get("title") or ""
                content = (info.get("content") or "").strip()
                if content and content not in title:
                    title = (title + "\n\n" + content).strip()
                if info.get("raw_url"):
                    title = title + "\n\n▎Source\n" + info["raw_url"]
                files = info.get("files") or []
                # 空目录/没文件可能是纯文字帖，交给下面文字兜底。
                for f in files:
                    if os.path.splitext(f)[1].lower() in (".mp4", ".mov", ".webm"):
                        audio_src = f
                        break
            if not _real_files(files):
                body = _text_body(title)
                if body and "未返回可下载视频" not in body and \
                        _domain(url) not in ("weixin.qq.com",
                                             "channels.weixin.qq.com"):
                    # 先记下文字、继续试下一个引擎拿媒体；
                    # 全部引擎都没媒体时，文字就是最终结果。
                    if not text_fallback or len(title) > len(text_fallback):
                        text_fallback = title
                    raise RuntimeError("no media, text kept as fallback")
                raise RuntimeError("no media and no text in response")
            n, cache_media = _send_files(
                chat_id, files, (title or "解析好了")[:900],
                direct_url=direct_url, orig_url=url)
            if cache_media and not _is_cover_only(url, title, cache_media):
                _cache_put(runtime_dir, _cache_key(url),
                           {"title": title or "", "media": cache_media,
                            "direct_url": direct_url})
            if n == 0:
                raise RuntimeError("media downloaded but none could be sent")
            if len(title or "") > 900:
                _send_text_chunks(chat_id, "📝 全文\n\n" + title, url)
            aid = (_register_audio(runtime_dir, audio_src or direct_url, title)
                   if (audio_src or direct_url) else None)
            _send_notice(
                chat_id,
                f"✅ 解析好了，{n} 个文件，用时 {time.time()-t0:.0f} 秒",
                _buttons(direct_url, url, aid))
            log(f"parse lane ok {engine} {url} {time.time()-t0:.1f}s")
            return
        except Exception as e:  # noqa: BLE001
            errors.append(f"{engine}: {e}")
            log(f"parse lane {engine} failed {url}: {e}")
    if text_fallback:
        _send_text_chunks(chat_id, text_fallback, url)
        _cache_put(runtime_dir, _cache_key(url),
                   {"title": text_fallback, "media": [],
                    "direct_url": None, "text_only": True})
        telegram.send_text(
            chat_id, f"✅ 读好了，纯文字，用时 {time.time()-t0:.0f} 秒")
        log(f"parse lane ok text-only {url}")
        return
    telegram.send_text(
        chat_id, "这条没解析出来 😢\n" + "\n".join(errors)[:800]
        + "\n换完整分享链接再发我试试。")


def attempt(runtime_dir, handled_path, chat_id, payload, log=lambda t: None):
    if payload.get("kind") == "callback" and \
            (payload.get("data") or "").startswith("paudio:"):
        telegram.mark_handled(
            f"{chat_id}:cb:{payload.get('callback_query_id')}", handled_path)
        try:
            telegram.call("answerCallbackQuery", {
                "callback_query_id": payload.get("callback_query_id")})
        except Exception:
            pass
        threading.Thread(
            target=handle_audio_callback,
            args=(runtime_dir, chat_id, payload["data"][7:], log),
            daemon=True).start()
        return True
    url = eligible(payload)
    if not url:
        return False
    message_id = payload.get("message_id")
    key = f"{chat_id}:{message_id}"
    # Claim now so the hook does not wake the LLM worker for this.
    telegram.mark_handled(key, handled_path)
    try:
        telegram.call("sendMessage", {"chat_id": chat_id,
                                      "text": "🔗 解析中，稍等…",
                                      "reply_to_message_id": message_id})
    except Exception:
        pass
    threading.Thread(target=_run, args=(chat_id, message_id, url,
                                         runtime_dir, log),
                     daemon=True).start()
    return True
