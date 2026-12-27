"""视频号免登录多家比档：公开解析接口全部档位下载后 ffprobe 核真实规格，选最高档。
不登元宝。接口只收到公开分享链接。"""
import json, os, subprocess, urllib.parse, urllib.request

ENDPOINTS = ("https://api.aiys.net/api/wxsph", "https://api.bugpk.com/api/wxsph")
REFERER = "https://channels.weixin.qq.com/"

def _probe(path):
    try:
        out = subprocess.run(["ffprobe","-v","quiet","-print_format","json",
            "-show_streams", path], capture_output=True, text=True, timeout=30)
        for s in json.loads(out.stdout).get("streams", []):
            if s.get("codec_type") == "video":
                return int(s.get("height") or 0), int(s.get("width") or 0)
    except Exception:
        pass
    return 0, 0

def _download(url, dest):
    cmd = ["curl","-sL","--fail","--retry","3","--connect-timeout","15",
           "--max-time","300","-A","Mozilla/5.0","-e",REFERER,"-o",dest,url]
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=330)
    if p.returncode != 0 or not os.path.isfile(dest) or os.path.getsize(dest) == 0:
        raise RuntimeError(f"gear download failed rc={p.returncode}")
    return dest

def best_gear(share_url, outdir, log=lambda t: None):
    """返回 (path, height, size) 最高档；全部失败返回 None。"""
    candidates = []
    for ep in ENDPOINTS:
        try:
            req = urllib.request.Request(
                ep + "?url=" + urllib.parse.quote(share_url, safe=""),
                headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=25) as r:
                data = (json.loads(r.read()).get("data") or {})
            urls = []
            if data.get("url"):
                urls.append(data["url"])
            if data.get("video_url"):
                urls.append(data["video_url"])
            for f in (data.get("video_backup") or []) + (data.get("formats") or []):
                if f.get("url") and f["url"] not in urls:
                    urls.append(f["url"])
            for u in urls:
                if u not in candidates:
                    candidates.append(u)
            log(f"sph gear {ep} candidates={len(urls)}")
        except Exception as e:
            log(f"sph gear {ep} failed: {e}")
    best = None
    for i, u in enumerate(candidates[:4]):
        dest = os.path.join(outdir, f"gear{i}.mp4")
        try:
            _download(u, dest)
        except Exception as e:
            log(f"sph gear download {i} failed: {e}")
            continue
        h, w = _probe(dest)
        size = os.path.getsize(dest)
        log(f"sph gear {i}: {w}x{h} {size} bytes")
        if size > 49 * 1024 * 1024:
            continue
        if best is None or (h, size) > (best[1], best[2]):
            best = (dest, h, size)
    return best
