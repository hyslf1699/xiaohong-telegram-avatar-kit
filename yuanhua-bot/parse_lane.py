"""原画下载工解析流水线：纯程序解析下载，不叫醒任何 AI。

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

import tg as telegram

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
        telegram.send_text(chat_id, text, reply_markup=buttons)
    else:
        telegram.send_text(chat_id, text)


def _domain(url):
    m = re.match(r"https?://([^/]+)", url)
    return m.group(1).lower() if m else ""


def eligible_url(text):
    """文本里有支持平台的链接且基本是纯链接时返回 URL，否则 None。"""
    text = text or ""
    for url in URL_RE.findall(text):
        d = _domain(url)
        if any(d == dom or d.endswith("." + dom) for dom in DOMAINS):
            rest = URL_RE.sub("", text).strip()
            if len(rest) <= 120:
                return url
    return None


def video_spec(path):
    """ffprobe 读真实规格（分辨率/时长/大小），失败返回空串不阻断。"""
    try:
        proc = subprocess.run(
            ["ffprobe", "-v", "quiet", "-select_streams", "v:0",
             "-show_entries", "stream=width,height,codec_name",
             "-show_entries", "format=duration",
             "-of", "json", path],
            capture_output=True, text=True, timeout=30)
        info = json.loads(proc.stdout)
        st = (info.get("streams") or [{}])[0]
        w, h = st.get("width"), st.get("height")
        size_mb = os.path.getsize(path) / 1048576
        parts = []
        if w and h:
            parts.append(f"{w}×{h}")
        if st.get("codec_name"):
            parts.append(st["codec_name"].upper())
        dur = float((info.get("format") or {}).get("duration") or 0)
        if dur:
            parts.append(f"{dur:.0f}秒")
        parts.append(f"{size_mb:.1f}MB")
        return "📐 " + " · ".join(parts)
    except Exception:
        return ""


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


def _run(chat_id, message_id, url, runtime_dir, log, is_owner=False):
    t0 = time.time()
    outdir = os.path.join(runtime_dir, "outbox", f"parse-{chat_id}-{message_id}-{int(time.time() * 1000)}")
    os.makedirs(outdir, exist_ok=True)
    try:
        telegram.send_text(chat_id, "🔗👀")
    except Exception:
        pass
    cached = _cache_get(runtime_dir, _cache_key(url))
    # 主人视频号要走原画，不吃客人留下的匿名缓存。
    if is_owner and _domain(url) in ("weixin.qq.com", "channels.weixin.qq.com"):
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
    # 视频号 + 主人 + 已配置元宝 cookie：先拿原画档，失败再走匿名兜底。
    if is_owner and _domain(url) in ("weixin.qq.com", "channels.weixin.qq.com"):
        try:
            import yuanbao
            got = yuanbao.download_original(url, outdir, runtime_dir, log)
            if got:
                path, title = got
                spec = video_spec(path)
                if spec:
                    title = title + "\n" + spec
                n, cache_media = _send_files(chat_id, [path], title[:900])
                if cache_media:
                    _cache_put(runtime_dir, _cache_key(url),
                               {"title": title, "media": cache_media})
                telegram.send_text(
                    chat_id, f"✅ 原画到手，{n} 个文件，用时 {time.time()-t0:.0f} 秒")
                log(f"parse lane ok yuanbao-original {url}")
                return
        except Exception as e:  # noqa: BLE001
            log(f"yuanbao original failed, fallback anonymous: {e}")
    errors = []
    if _domain(url) in ("weixin.qq.com", "channels.weixin.qq.com"):
        # 视频号 parsehub 必报需元宝登录、纯浪费时间，只走求原图+多家比档重试。
        engines = ["qiuyuantu"]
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
                if is_channels and not data.get("video_url"):
                    # 求原图偶发只给封面：直接多家比档拿视频，拿不到就报错重试，
                    # 绝不把封面当解析成功发出去。
                    import sph_gears
                    got = sph_gears.best_gear(url, outdir, log)
                    if not got:
                        raise RuntimeError("视频号只拿到封面，公开接口暂时没给视频")
                    files.append(got[0])
                    vids = []
                if is_channels and data.get("video_url"):
                    # 免登录多家比档选最高（不登元宝）；失败回落 H.264 主版。
                    got = None
                    try:
                        import sph_gears
                        got = sph_gears.best_gear(url, outdir, log)
                    except Exception as e:
                        log(f"sph gears failed: {e}")
                    if got:
                        files.append(got[0])
                    else:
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
            specs = [video_spec(f) for f in files
                     if os.path.splitext(f)[1].lower() in (".mp4", ".mov", ".webm")]
            specs = [sp for sp in specs if sp]
            if specs:
                title = (title or "解析好了") + "\n" + "\n".join(specs)
            n, cache_media = _send_files(
                chat_id, files, (title or "解析好了")[:900],
                direct_url=direct_url, orig_url=url)
            if cache_media:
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
    if _domain(url) in ("weixin.qq.com", "channels.weixin.qq.com"):
        hint = ("\n\n不是链接的问题：视频号匿名解析靠两家公开接口，"
                "它们背后挂的元宝账号挂了就只剩封面（已自动重试两轮）。")
        if is_owner:
            try:
                import yuanbao
                if not yuanbao.configured(runtime_dir):
                    hint += ("\n主人点菜单「🔑 元宝登录」配一次你自己的元宝登录态，"
                             "以后视频号走原画档，不再看公开接口脸色。")
            except Exception:
                pass
        else:
            hint += "\n过会儿再发同一条，公开接口恢复就能出。"
    else:
        hint = "\n换完整分享链接再发我试试。"
    telegram.send_text(
        chat_id, "这条没解析出来 😢\n" + "\n".join(errors)[:800] + hint)


def run_link(chat_id, message_id, url, runtime_dir, log=lambda t: None,
             is_owner=False):
    """线程执行一条链接解析，立即返回。"""
    try:
        telegram.call("sendMessage", {"chat_id": chat_id,
                                      "text": "🔗 解析中，稍等…",
                                      "reply_to_message_id": message_id})
    except Exception:
        pass
    threading.Thread(target=_run,
                     args=(chat_id, message_id, url, runtime_dir, log,
                           is_owner),
                     daemon=True).start()
