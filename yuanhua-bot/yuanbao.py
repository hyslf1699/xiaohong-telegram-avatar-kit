"""视频号原画模块：用主人自己的元宝登录态拿最高档。

cookie 放在 runtime/yuanbao_cookie.txt（主人亲手填，0600，不进代码库）。
没配置时明确返回 None，调用方自动走匿名兜底档，绝不假装原画。
"""
import json
import os
import re
import subprocess
import urllib.request

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36")


def _cookie(runtime_dir):
    path = os.path.join(runtime_dir, "yuanbao_cookie.txt")
    try:
        value = open(path).read().strip()
        return value or None
    except Exception:
        return None


def configured(runtime_dir):
    return _cookie(runtime_dir) is not None


def _opener():
    proxy = (os.environ.get("https_proxy") or os.environ.get("HTTPS_PROXY")
             or os.environ.get("http_proxy") or os.environ.get("HTTP_PROXY"))
    handlers = []
    if proxy:
        handlers.append(urllib.request.ProxyHandler(
            {"http": proxy, "https": proxy}))
    return urllib.request.build_opener(*handlers)


def _post_json(url, payload, headers, timeout=30):
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json", "User-Agent": UA,
                 **headers}, method="POST")
    with _opener().open(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8", "ignore"))


def _gear_urls(feed):
    """从 feedInfo 收集全部档位地址，返回 [(预估大小, url)]。"""
    gears = []
    info = feed.get("feedInfo") or feed
    for key in ("h264VideoInfo", "h265VideoInfo"):
        sub = info.get(key) or {}
        url = sub.get("videoUrl") or sub.get("url")
        if url:
            gears.append((sub.get("fileSize") or sub.get("size") or 0, url))
    if info.get("videoUrl"):
        gears.append((info.get("fileSize") or 0, info["videoUrl"]))
    for item in info.get("videoUrlList") or []:
        if isinstance(item, dict) and item.get("url"):
            gears.append((item.get("fileSize") or item.get("size") or 0,
                          item["url"]))
    return gears


def download_original(url, outdir, runtime_dir, log=lambda t: None):
    """成功返回 (文件路径, 标题)，未配置/失败返回 None。"""
    cookie = _cookie(runtime_dir)
    if not cookie:
        log("yuanbao: 未配置 cookie，走匿名档")
        return None
    parsed = _post_json(
        "https://yuanbao.tencent.com/api/weixin/get_parse_result",
        {"type": "video_channel_url", "url": url, "scene": 1},
        {"Cookie": cookie, "Referer": "https://yuanbao.tencent.com/"})
    data = parsed.get("data") or parsed
    playable = data.get("playable_url") or data.get("playableUrl") or ""
    token_m = re.search(r"[?&]token=([^&]+)", playable)
    eid_m = re.search(r"[?&]eid=([^&]+)", playable)
    export_id = data.get("wx_export_id") or (eid_m.group(1) if eid_m else None)
    if not export_id:
        log(f"yuanbao: 解析没拿到 export_id: {str(parsed)[:200]}")
        return None
    feed = _post_json(
        "https://channels.weixin.qq.com/finder-preview/api/feed/get_feed_info",
        {"baseReq": {"generalToken": token_m.group(1) if token_m else ""},
         "exportId": export_id},
        {"Origin": "https://channels.weixin.qq.com",
         "Referer": "https://channels.weixin.qq.com/"})
    feed_data = feed.get("data") or feed
    gears = _gear_urls(feed_data)
    if not gears:
        log(f"yuanbao: feed 没给档位地址: {str(feed)[:200]}")
        return None
    # 最高档：预估大小最大者；大小未知时按顺序取第一个（通常最高）。
    gears.sort(key=lambda g: g[0], reverse=True)
    best_url = gears[0][1]
    dest = os.path.join(outdir, "original.mp4")
    cmd = ["curl", "-sL", "--fail", "--retry", "3", "--retry-all-errors",
           "--connect-timeout", "15", "--max-time", "600",
           "-A", UA, "-e", "https://channels.weixin.qq.com/",
           "-o", dest, best_url]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=630)
    if proc.returncode != 0 or not os.path.isfile(dest) \
            or os.path.getsize(dest) == 0:
        log(f"yuanbao: 原画下载失败 rc={proc.returncode}")
        return None
    info = feed_data.get("feedInfo") or feed_data
    title = info.get("description") or info.get("title") or "视频号原画"
    author = (feed_data.get("authorInfo") or {}).get("nickname")
    if author:
        title += f"\n👤 {author}"
    return dest, title + "\n\n▎Source\n" + url
