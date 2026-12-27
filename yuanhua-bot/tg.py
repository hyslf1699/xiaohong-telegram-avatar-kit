"""原画下载工 Telegram Bot API 客户端（纯程序，无 AI 依赖）。

Token 只从环境变量 YUANHUA_BOT_TOKEN 读取，绝不写进代码或日志。
网络走系统代理环境变量（https_proxy / HTTPS_PROXY / http_proxy）。
"""
import json
import mimetypes
import os
import urllib.error
import urllib.request
import uuid

API_BASE = "https://api.telegram.org"


class TelegramError(RuntimeError):
    def __init__(self, status, description):
        super().__init__(f"Telegram API {status}: {description}")
        self.status = status
        self.description = description


def get_token():
    # Muse 保险箱优先：surrogate 形式放 URL 路径不编码，出口自动换真钥匙。
    try:
        import sys
        sys.path.insert(0, "/opt/muse/skills/custom-connector-setup/bin")
        from dynamic_credentials import dynamic_credential_entry
        entry = dynamic_credential_entry("custom.telegram-yuanhua")
        return str(entry["surrogate"]).strip()
    except Exception:
        pass
    return (os.environ.get("YUANHUA_BOT_TOKEN") or "").strip()


def require_token():
    token = get_token()
    if not token:
        raise SystemExit(
            "缺机器人钥匙：先去 BotFather 建机器人「原画下载工」拿到 Token 填安全页面，"
            "再 export YUANHUA_BOT_TOKEN=<你的Token> 后启动（见 README.md）。")
    return token


def _opener():
    proxy = (os.environ.get("https_proxy") or os.environ.get("HTTPS_PROXY")
             or os.environ.get("http_proxy") or os.environ.get("HTTP_PROXY"))
    handlers = []
    if proxy:
        handlers.append(urllib.request.ProxyHandler(
            {"http": proxy, "https": proxy}))
    return urllib.request.build_opener(*handlers)


def _request(req, timeout):
    try:
        with _opener().open(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8", "ignore"))
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", "ignore")
        desc = body[:300]
        try:
            desc = json.loads(body).get("description") or desc
        except Exception:
            pass
        raise TelegramError(e.code, desc) from None


def call(method, params=None, timeout=30):
    token = require_token()
    url = f"{API_BASE}/bot{token}/{method}"
    data = json.dumps(params or {}).encode()
    req = urllib.request.Request(
        url, data=data, headers={"Content-Type": "application/json"},
        method="POST")
    result = _request(req, timeout)
    if not result.get("ok"):
        raise TelegramError(result.get("error_code", 0),
                            result.get("description", "unknown error"))
    return result


def call_multipart(method, fields, file_field, file_path, timeout=300):
    token = require_token()
    url = f"{API_BASE}/bot{token}/{method}"
    boundary = "----yuanhua" + uuid.uuid4().hex
    chunks = []
    for key, value in (fields or {}).items():
        chunks.append(
            f"--{boundary}\r\nContent-Disposition: form-data; "
            f"name=\"{key}\"\r\n\r\n{value}\r\n".encode())
    filename = os.path.basename(file_path)
    ctype = mimetypes.guess_type(filename)[0] or "application/octet-stream"
    chunks.append(
        f"--{boundary}\r\nContent-Disposition: form-data; "
        f"name=\"{file_field}\"; filename=\"{filename}\"\r\n"
        f"Content-Type: {ctype}\r\n\r\n".encode())
    with open(file_path, "rb") as fh:
        chunks.append(fh.read())
    chunks.append(f"\r\n--{boundary}--\r\n".encode())
    body = b"".join(chunks)
    req = urllib.request.Request(
        url, data=body,
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        method="POST")
    result = _request(req, timeout)
    if not result.get("ok"):
        raise TelegramError(result.get("error_code", 0),
                            result.get("description", "unknown error"))
    return result


def call_multipart_media(fields, items, timeout=300):
    """sendMediaGroup with local uploads. items=[(attach_name, path)]."""
    token = require_token()
    url = f"{API_BASE}/bot{token}/sendMediaGroup"
    boundary = "----yuanhua" + uuid.uuid4().hex
    chunks = []
    for key, value in (fields or {}).items():
        chunks.append(
            f"--{boundary}\r\nContent-Disposition: form-data; "
            f"name=\"{key}\"\r\n\r\n{value}\r\n".encode())
    for attach, path in items:
        filename = os.path.basename(path)
        ctype = mimetypes.guess_type(filename)[0] or "application/octet-stream"
        chunks.append(
            f"--{boundary}\r\nContent-Disposition: form-data; "
            f"name=\"{attach}\"; filename=\"{filename}\"\r\n"
            f"Content-Type: {ctype}\r\n\r\n".encode())
        with open(path, "rb") as fh:
            chunks.append(fh.read())
        chunks.append(b"\r\n")
    chunks.append(f"--{boundary}--\r\n".encode())
    req = urllib.request.Request(
        url, data=b"".join(chunks),
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        method="POST")
    result = _request(req, timeout)
    if not result.get("ok"):
        raise TelegramError(result.get("error_code", 0),
                            result.get("description", "unknown error"))
    return result


def send_text(chat_id, text, reply_markup=None, reply_to=None):
    params = {"chat_id": chat_id, "text": (text or "")[:4096]}
    if reply_markup is not None:
        params["reply_markup"] = reply_markup
    if reply_to:
        params["reply_to_message_id"] = reply_to
    return call("sendMessage", params)


def send_photo(chat_id, photo_path, caption=None):
    fields = {"chat_id": chat_id}
    if caption:
        fields["caption"] = caption[:1024]
    return call_multipart("sendPhoto", fields, "photo", photo_path)


def send_document(chat_id, document_path, caption=None):
    fields = {"chat_id": chat_id}
    if caption:
        fields["caption"] = caption[:1024]
    return call_multipart("sendDocument", fields, "document", document_path)


def send_video(chat_id, video_path, caption=None):
    fields = {"chat_id": chat_id, "supports_streaming": "true"}
    if caption:
        fields["caption"] = caption[:1024]
    return call_multipart("sendVideo", fields, "video", video_path,
                          timeout=300)


def send_album_groups(chat_id, paths, caption=None):
    """Send photos as media groups of <=10, never a leftover group of 1."""
    paths = list(paths)
    groups = []
    while paths:
        if len(paths) == 11:
            groups.append(paths[:6])
            paths = paths[6:]
        else:
            groups.append(paths[:10])
            paths = paths[10:]
    results = []
    for gi, group in enumerate(groups):
        media, items = [], []
        for i, path in enumerate(group):
            attach = f"photo{i}"
            entry = {"type": "photo", "media": f"attach://{attach}"}
            if gi == 0 and i == 0 and caption:
                entry["caption"] = caption[:1024]
            media.append(entry)
            items.append((attach, path))
        results.append(call_multipart_media(
            {"chat_id": chat_id, "media": json.dumps(media)}, items))
    return results


def get_updates(offset=None, timeout=50):
    params = {"timeout": timeout,
              "allowed_updates": ["message", "callback_query"]}
    if offset is not None:
        params["offset"] = offset
    result = call("getUpdates", params, timeout=timeout + 20)
    return result.get("result") or []


def download_file(file_id, dest):
    """Download a Telegram file (<=20MB Bot API limit) to dest."""
    info = call("getFile", {"file_id": file_id})
    file_path = (info.get("result") or {}).get("file_path")
    if not file_path:
        raise RuntimeError("getFile 没返回 file_path")
    token = require_token()
    url = f"{API_BASE}/file/bot{token}/{file_path}"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with _opener().open(req, timeout=120) as r, open(dest, "wb") as fh:
        while True:
            chunk = r.read(1 << 20)
            if not chunk:
                break
            fh.write(chunk)
    return dest
