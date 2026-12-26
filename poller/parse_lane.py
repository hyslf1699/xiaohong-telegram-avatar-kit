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
    "coolapk.com", "pipix.com", "izuiyou.com", "xiaoheihe.cn",
    "snapchat.com", "douban.com", "bgm.tv", "bangumi.tv",
    "toutiao.com", "medium.com", "jandan.net",
)
QIUYUANTU_FIRST = ("douyin.com", "iesdouyin.com", "xiaohongshu.com",
                   "xhslink.com", "bilibili.com", "b23.tv",
                   "youtube.com", "youtu.be", "twitter.com", "x.com")
URL_RE = re.compile(r"https?://[^\s]+")
HOME = os.path.expanduser("~")


def _domain(url):
    m = re.match(r"https?://([^/]+)", url)
    return m.group(1).lower() if m else ""


def eligible(payload):
    if not isinstance(payload, dict):
        return None
    if payload.get("kind") != "message" or payload.get("origin") != "typed_text":
        return None
    if payload.get("command_class") != "message" or payload.get("chat_type") != "private":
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


def _download(url, dest):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=120) as r, open(dest, "wb") as f:
        while True:
            chunk = r.read(1 << 20)
            if not chunk:
                break
            f.write(chunk)
    return dest


def _send_files(chat_id, files, caption):
    sent = 0
    for path in files[:10]:
        if not os.path.isfile(path) or os.path.getsize(path) == 0:
            continue
        ext = os.path.splitext(path)[1].lower()
        cap = caption if sent == 0 else None
        if os.path.getsize(path) > 49 * 1024 * 1024:
            telegram.send_text(
                chat_id, f"文件 {os.path.getsize(path)//1048576}MB 超过 Telegram 机器人 50MB 上限，发不了原文件，需要我压缩或分段就说一声。")
            continue
        try:
            if ext in (".jpg", ".jpeg", ".png", ".webp"):
                telegram.send_photo(chat_id, path, caption=cap)
            elif ext in (".mp4", ".mov", ".webm"):
                telegram.call_multipart(
                    "sendVideo", {"chat_id": chat_id,
                                  **({"caption": cap} if cap else {})},
                    "video", path, timeout=300)
            else:
                telegram.send_document(chat_id, path, caption=cap)
            sent += 1
        except Exception:
            telegram.send_document(chat_id, path, caption=cap)
            sent += 1
    return sent


def _run(chat_id, message_id, url, runtime_dir, log):
    t0 = time.time()
    outdir = os.path.join(runtime_dir, "outbox", f"parse-{message_id}")
    os.makedirs(outdir, exist_ok=True)
    errors = []
    engines = (["qiuyuantu", "parsehub"]
               if any(_domain(url).endswith(d) for d in QIUYUANTU_FIRST)
               else ["parsehub", "qiuyuantu"])
    for engine in engines:
        try:
            if engine == "qiuyuantu":
                resp = _qiuyuantu(url, outdir)
                data = resp.get("data") or resp
                title = data.get("title") or ""
                files = []
                fmts = data.get("formats") or []
                vids = [f for f in fmts if f.get("url")]
                if vids:
                    # Bot API cap 50MB: best quality that fits.
                    fits = [f for f in vids
                            if not f.get("filesize")
                            or f["filesize"] <= 45 * 1024 * 1024]
                    best = max(fits or vids,
                               key=lambda f: f.get("height") or 0)
                    try:
                        telegram.send_text(
                            chat_id,
                            "⚡ 解析好了，直链先到（点开就能看）：\n"
                            + best["url"])
                    except Exception:
                        pass
                    files.append(_download(
                        best["url"], os.path.join(outdir, "video.mp4")))
                elif data.get("video_url"):
                    files.append(_download(
                        data["video_url"],
                        os.path.join(outdir, "video.mp4")))
                for i, img in enumerate(data.get("images") or []):
                    u = img.get("url") if isinstance(img, dict) else img
                    if u:
                        files.append(_download(
                            u, os.path.join(outdir, f"img{i}.jpg")))
                if not files:
                    raise RuntimeError(f"no media in response: {str(data)[:200]}")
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
                files = info.get("files") or []
                if not files:
                    raise RuntimeError("no files downloaded")
            n = _send_files(chat_id, files, (title or "解析好了")[:900])
            if n == 0:
                raise RuntimeError("media downloaded but none could be sent")
            telegram.send_text(
                chat_id, f"✅ 解析好了，{n} 个文件，用时 {time.time()-t0:.0f} 秒")
            log(f"parse lane ok {engine} {url} {time.time()-t0:.1f}s")
            return
        except Exception as e:  # noqa: BLE001
            errors.append(f"{engine}: {e}")
            log(f"parse lane {engine} failed {url}: {e}")
    telegram.send_text(
        chat_id, "这条没解析出来 😢\n" + "\n".join(errors)[:800]
        + "\n换完整分享链接再发我试试。")


def attempt(runtime_dir, handled_path, chat_id, payload, log=lambda t: None):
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
