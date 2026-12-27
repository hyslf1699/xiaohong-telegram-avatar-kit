"""元宝手机号验证码登录（程序化）。

实测参数（2026-12-27，元宝网页 JS + 假号验证）：
- 发短信 POST /api/login/getverificationcode
  {phoneNumber, captchaTicket, captchaRandstr, businessId:4(LOGIN),
   captchaType:9, v:1}，businessId 是数字枚举，DEFAULT=0/LOGIN=4。
  缺/错滑块票据返回 20006 验证码错误；无票据 50004 验证码服务失败。
  发短信前必须先过腾讯滑块 TencentCaptcha 拿到 ticket+randstr，
  这一步是人机验证，程序不能代替主人完成。
- 登录 POST /api/login/phonelogin {phoneNumber, verificationCode}
  假号假码返回 20007 验证码过期，证明字段正确。
- 登录成功 cookie：响应 Set-Cookie 与响应体 data.hy_user/hy_token
  两处都收集（网页 JS 把 data 里的 hy_user/hy_token 写 cookie，7天）。
"""
import json
import os
import urllib.error
import urllib.request

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36")
BASE = "https://yuanbao.tencent.com"


def _opener():
    proxy = (os.environ.get("https_proxy") or os.environ.get("HTTPS_PROXY")
             or os.environ.get("http_proxy") or os.environ.get("HTTP_PROXY"))
    handlers = [urllib.request.HTTPCookieProcessor()]
    if proxy:
        handlers.append(urllib.request.ProxyHandler(
            {"http": proxy, "https": proxy}))
    return urllib.request.build_opener(*handlers)


def _post(path, payload):
    req = urllib.request.Request(
        BASE + path, data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json", "User-Agent": UA,
                 "Referer": BASE + "/", "Origin": BASE}, method="POST")
    try:
        with _opener().open(req, timeout=30) as r:
            return r.status, r.headers.get_all("Set-Cookie") or [], \
                json.loads(r.read().decode("utf-8", "ignore") or "{}")
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", "ignore")
        try:
            data = json.loads(body or "{}")
        except Exception:
            data = {"message": body[:200]}
        return e.code, e.headers.get_all("Set-Cookie") or [], data


def _err(data):
    err = data.get("error") or {}
    return err.get("message") or data.get("message") or data.get("msg") \
        or "未知错误"


def send_code(phone, captcha_ticket, captcha_randstr):
    """发短信验证码。ticket/randstr 来自主人完成的腾讯滑块验证。"""
    status, _, data = _post("/api/login/getverificationcode", {
        "phoneNumber": phone, "captchaTicket": captcha_ticket,
        "captchaRandstr": captcha_randstr, "businessId": 4,
        "captchaType": 9, "v": 1})
    if status == 200 and not data.get("error"):
        return True, "验证码已发送"
    return False, _err(data)


def login_with_code(phone, code, runtime_dir):
    """验证码登录，成功把 hy_user/hy_token 写 runtime/yuanbao_cookie.txt。"""
    status, set_cookies, data = _post("/api/login/phonelogin", {
        "phoneNumber": phone, "verificationCode": code})
    if status != 200 or data.get("error"):
        return False, _err(data)
    jar = {}
    for header in set_cookies:
        pair = header.split(";", 1)[0]
        if "=" in pair:
            k, v = pair.split("=", 1)
            jar[k.strip()] = v.strip()
    body = data.get("data") or data
    for k in ("hy_user", "hy_token", "hy_source"):
        if isinstance(body, dict) and body.get(k):
            jar[k] = str(body[k])
    if not jar.get("hy_user") or not jar.get("hy_token"):
        return False, "登录响应里没拿到 hy_user/hy_token"
    jar.setdefault("hy_source", "web")
    cookie = "; ".join(f"{k}={jar[k]}"
                        for k in ("hy_source", "hy_user", "hy_token"))
    os.makedirs(runtime_dir, exist_ok=True)
    path = os.path.join(runtime_dir, "yuanbao_cookie.txt")
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(cookie)
    os.chmod(path, 0o600)
    return True, "元宝登录成功，原画档已启用"
