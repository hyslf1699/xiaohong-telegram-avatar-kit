#!/usr/bin/env python3
"""最小解析引擎：给 parse_lane 的 _qiuyuantu 接口供数。

接口与机器人约定一致：
  GET  /api/health          -> {"ok": true}
  POST /api/parse {"url": 链接}
       -> {"data": {"title":..., "author":{"name":...},
                    "formats":[{"url":直链,"height":高,"filesize":字节}]}}

底层用开源 yt-dlp（pip install yt-dlp）提取分档直链，
支持 YouTube/B站/X/抖音等 yt-dlp 覆盖的平台。
只提取公开链接的媒体直链，不绕会员、不下付费内容。
"""
import json
import subprocess
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer


def formats_from_info(info):
    """yt-dlp info dict -> parse_lane 约定的 formats 列表（纯函数，可测）。"""
    out = []
    for f in info.get("formats") or []:
        url = f.get("url")
        if not url:
            continue
        if f.get("vcodec") in (None, "none"):
            continue  # 只要带视频轨的档
        out.append({
            "url": url,
            "height": f.get("height") or 0,
            "filesize": f.get("filesize") or f.get("filesize_approx"),
        })
    if not out and info.get("url"):
        out.append({"url": info["url"], "height": info.get("height") or 0,
                    "filesize": info.get("filesize")})
    return out


def parse(url):
    proc = subprocess.run(
        [sys.executable, "-m", "yt_dlp", "-J", "--no-playlist", url],
        capture_output=True, text=True, timeout=120)
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr.strip()[-300:] or "yt-dlp 解析失败")
    info = json.loads(proc.stdout)
    return {"data": {
        "title": info.get("title") or "",
        "author": {"name": info.get("uploader") or ""},
        "formats": formats_from_info(info),
    }}


class Handler(BaseHTTPRequestHandler):
    def _json(self, obj, code=200):
        body = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/api/health":
            self._json({"ok": True})
        else:
            self._json({"ok": False}, 404)

    def do_POST(self):
        if self.path != "/api/parse":
            self._json({"ok": False}, 404)
            return
        try:
            length = int(self.headers.get("Content-Length") or 0)
            req = json.loads(self.rfile.read(length) or b"{}")
            self._json(parse(req["url"]))
        except Exception as e:  # noqa: BLE001
            self._json({"ok": False, "error": str(e)}, 500)

    def log_message(self, fmt, *args):
        print(fmt % args, flush=True)


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 18000
    print(f"解析引擎启动 http://127.0.0.1:{port}（先 pip install yt-dlp）")
    HTTPServer(("127.0.0.1", port), Handler).serve_forever()
