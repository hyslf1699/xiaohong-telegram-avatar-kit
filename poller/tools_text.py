"""Query + calc + text tools (侠客工具箱三组), local/free APIs only."""
import base64
import datetime
import hashlib
import json
import os
import random
import re
import secrets
import sys
import urllib.parse
import urllib.request
import uuid

sys.path.insert(0, os.path.expanduser("~/workspace/.pylibs"))

HELP = (
    "🧰 工具箱三组\n\n"
    "🔍 查询：天气 深圳 / 汇率 100美元 / IP查询 8.8.8.8 / 翻译 hello / 成语 一心一意\n"
    "🧮 计算：BMI 170 65 / 房贷 100 4.1 30 / 换算 100斤 / 进制 255 / 时间戳 / 年龄 2000-01-01\n"
    "✍️ 文字：金额大写 1234.56 / 繁体 简体字 / 简体 簡體字 / 拼音 中国 / 摩斯 SOS\n"
    "🔐 其他：md5 abc / base64 abc / 密码生成 / 随机数 1 100 / UUID / 抛硬币 / 转盘 火锅 烧烤 面条\n"
    "📁 媒体：丢图片/视频/音频进来点按钮转换"
)


def _ai(prompt):
    import subprocess
    proc = subprocess.run(
        ["python3", os.path.expanduser(
            "~/workspace/custom-connectors/custom.volcengine-ark/bin/ark_chat.py"),
         "--max-tokens", "600", prompt],
        capture_output=True, text=True, timeout=90)
    out = (proc.stdout or "").strip()
    try:
        return json.loads(out).get("content") or out
    except Exception:
        return out


def _get(url, timeout=15):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "ignore")


def _money_upper(n):
    units = ["", "拾", "佰", "仟"]
    big = ["", "万", "亿"]
    digits = "零壹贰叁肆伍陆柒捌玖"
    s = f"{n:.2f}"
    integer, frac = s.split(".")
    out, groups = "", [integer[max(0, len(integer) - 4 * (i + 1)):len(integer) - 4 * i or None]
                        for i in range((len(integer) + 3) // 4)]
    for gi, g in enumerate(groups):
        part, zero = "", False
        for i, ch in enumerate(reversed(g)):
            d = int(ch)
            if d == 0:
                zero = True
            else:
                if zero and part:
                    part = "零" + part
                part = digits[d] + units[i] + part
                zero = False
        if part:
            out = part + big[gi] + out
    out = (out or "零") + "元"
    jiao, fen = int(frac[0]), int(frac[1])
    if jiao == 0 and fen == 0:
        out += "整"
    else:
        if jiao:
            out += digits[jiao] + "角"
        if fen:
            out += digits[fen] + "分"
    return out


MORSE = {c: m for c, m in zip(
    "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789",
    [".-", "-...", "-.-.", "-..", ".", "..-.", "--.", "....", "..", ".---",
     "-.-", ".-..", "--", "-.", "---", ".--.", "--.-", ".-.", "...", "-",
     "..-", "...-", ".--", "-..-", "-.--", "--..", "-----", ".----", "..---",
     "...--", "....-", ".....", "-....", "--...", "---..", "----."])}


def handle(text):
    t = text.strip()
    low = t.lower()
    try:
        if t in ("工具箱", "/tools", "工具", "工具菜单"):
            return HELP
        m = re.match(r"^天气\s*(.+)$", t)
        if m:
            city = urllib.parse.quote(m.group(1))
            fmt = urllib.parse.quote("%l: %c %t 体感%f 湿度%h 风%w")
            page = _get(f"https://wttr.in/{city}?format={fmt}&lang=zh")
            m2 = re.search(r'term-container">(.*?)</div>', page, re.S)
            return "🌦 " + " ".join((m2.group(1) if m2 else page).split())
        m = re.match(r"^汇率\s*([\d.]+)?\s*(美元|人民币|欧元|日元|港币|英镑|USD|CNY|EUR|JPY|HKD|GBP)?$", t, re.I)
        if m and t.startswith("汇率"):
            amount = float(m.group(1) or 1)
            cur = {"美元": "USD", "人民币": "CNY", "欧元": "EUR", "日元": "JPY",
                   "港币": "HKD", "英镑": "GBP"}.get(m.group(2) or "USD",
                                                    (m.group(2) or "USD").upper())
            data = json.loads(_get(f"https://open.er-api.com/v6/latest/{cur}"))
            rates = data["rates"]
            return (f"💱 {amount} {cur} =\n人民币 {amount * rates['CNY']:.2f}\n"
                    f"美元 {amount * rates['USD']:.2f}\n欧元 {amount * rates['EUR']:.2f}\n"
                    f"日元 {amount * rates['JPY']:.0f}\n港币 {amount * rates['HKD']:.2f}")
        m = re.match(r"^IP查询\s*([\d.]+)$", t, re.I)
        if m:
            d = json.loads(_get(f"http://ip-api.com/json/{m.group(1)}?lang=zh-CN"))
            return f"🌐 {m.group(1)}\n{d.get('country')} {d.get('regionName')} {d.get('city')}\n运营商 {d.get('isp')}"
        if t.startswith("翻译"):
            q = t[2:].strip()
            if q:
                tl = "zh-CN" if re.search(r"[A-Za-z]", q) else "en"
                url = ("https://translate.googleapis.com/translate_a/single"
                       "?client=gtx&sl=auto&dt=t&tl=" + tl + "&q="
                       + urllib.parse.quote(q))
                d = json.loads(_get(url))
                return "🌐 " + "".join(seg[0] for seg in d[0] if seg[0])
        if t.startswith("成语"):
            q = t[2:].strip()
            if q:
                _ai_text = _ai(f"解释成语「{q}」：意思、出处、造句，各一行。")
                return "📖 " + (_ai_text or "没查到")
        m = re.match(r"^BMI\s*([\d.]+)\s+([\d.]+)$", t, re.I)
        if m:
            h, w = float(m.group(1)) / 100, float(m.group(2))
            bmi = w / h / h
            label = "偏瘦" if bmi < 18.5 else "正常" if bmi < 24 else "超重" if bmi < 28 else "肥胖"
            return f"🧮 BMI {bmi:.1f}（{label}）"
        m = re.match(r"^房贷\s*([\d.]+)\s+([\d.]+)\s+(\d+)$", t)
        if m:
            principal, rate, years = float(m.group(1)) * 10000, float(m.group(2)) / 100 / 12, int(m.group(3)) * 12
            monthly = principal * rate * (1 + rate) ** years / ((1 + rate) ** years - 1)
            return (f"🏠 贷款 {m.group(1)}万 年利率{m.group(2)}% {m.group(3)}年\n"
                    f"月供 {monthly:.0f} 元\n总利息 {monthly * years - principal:.0f} 元")
        m = re.match(r"^换算\s*([\d.]+)\s*(斤|公斤|千克|kg|公里|km|米|m|厘米|cm|亩|平方米|升|L|毫升|ml)$", t, re.I)
        if m:
            v, u = float(m.group(1)), m.group(2).lower()
            conv = {"斤": f"{v / 2} 公斤", "公斤": f"{v * 2} 斤", "千克": f"{v * 2} 斤",
                    "kg": f"{v * 2} 斤", "公里": f"{v * 1000} 米", "km": f"{v * 1000} 米",
                    "米": f"{v / 1000} 公里", "m": f"{v * 100} 厘米",
                    "厘米": f"{v / 100} 米", "cm": f"{v / 100} 米",
                    "亩": f"{v * 666.67:.1f} 平方米", "平方米": f"{v / 666.67:.3f} 亩",
                    "升": f"{v * 1000} 毫升", "l": f"{v * 1000} 毫升",
                    "毫升": f"{v / 1000} 升", "ml": f"{v / 1000} 升"}
            return f"📏 {v}{m.group(2)} = {conv[u]}"
        m = re.match(r"^进制\s*(\d+)$", t)
        if m:
            n = int(m.group(1))
            return f"🔢 {n}\n二进制 {bin(n)[2:]}\n八进制 {oct(n)[2:]}\n十六进制 {hex(n)[2:].upper()}"
        if t == "时间戳":
            now = datetime.datetime.now()
            return f"⏰ 现在 {now:%Y-%m-%d %H:%M:%S}\n时间戳 {int(now.timestamp())}"
        m = re.match(r"^年龄\s*(\d{4})-(\d{1,2})-(\d{1,2})$", t)
        if m:
            born = datetime.date(*map(int, m.groups()))
            today = datetime.date.today()
            age = today.year - born.year - ((today.month, today.day) < (born.month, born.day))
            return f"🎂 {age} 岁，已活 {(today - born).days} 天"
        m = re.match(r"^金额大写\s*([\d.]+)$", t)
        if m:
            return "💰 " + _money_upper(float(m.group(1)))
        if t.startswith("繁体"):
            import zhconv
            return zhconv.convert(t[2:].strip(), "zh-tw")
        if t.startswith("简体"):
            import zhconv
            return zhconv.convert(t[2:].strip(), "zh-cn")
        if t.startswith("拼音"):
            from pypinyin import lazy_pinyin
            return " ".join(lazy_pinyin(t[2:].strip()))
        if t.startswith("摩斯"):
            return " ".join(MORSE.get(c.upper(), c) for c in t[2:].strip() if c != " ")
        if low.startswith("md5"):
            return hashlib.md5(t[3:].strip().encode()).hexdigest()
        if low.startswith("base64"):
            q = t[6:].strip()
            return base64.b64encode(q.encode()).decode()
        if t == "密码生成":
            alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZabcdefghjkmnpqrstuvwxyz23456789!@#$%"
            return "🔐 " + "".join(secrets.choice(alphabet) for _ in range(16))
        m = re.match(r"^随机数\s*(\d+)\s+(\d+)$", t)
        if m:
            return f"🎲 {random.randint(int(m.group(1)), int(m.group(2)))}"
        if t.upper() == "UUID":
            return str(uuid.uuid4())
        if t == "抛硬币":
            return random.choice(["🪙 正面", "🪙 反面"])
        if t.startswith("转盘"):
            opts = t[2:].strip().split()
            if opts:
                return f"🎡 转盘选中：{random.choice(opts)}"
        if t in ("历史今天", "历史上的今天"):
            d = json.loads(_get("https://v2.xxapi.cn/api/history"))
            return "📜 历史今天\n" + "\n".join(d["data"][:8])
        if t in ("木鱼", "敲木鱼"):
            return "🪵 功德+1 🙏 心静自然凉"
        if t in ("摸鱼",):
            return random.choice(["🐟 摸鱼一时爽，一直摸鱼一直爽",
                                  "🐟 工资是老板的，身体是自己的",
                                  "🐟 今天的鱼，摸得理直气壮"])
        m = re.match(r"^倒计时\s*(\d{4})-(\d{1,2})-(\d{1,2})$", t)
        if m:
            target = datetime.date(*map(int, m.groups()))
            return f"⏳ 距离 {target} 还有 {(target - datetime.date.today()).days} 天"
        m = re.match(r"^日期计算\s*(\d{4}-\d{1,2}-\d{1,2})\s*\+(\d+)$", t)
        if m:
            base = datetime.date.fromisoformat(m.group(1))
            return f"📅 {base} + {m.group(2)}天 = {base + datetime.timedelta(days=int(m.group(2)))}"
        m = re.match(r"^理财\s*([\d.]+)\s+([\d.]+)\s+(\d+)$", t)
        if m:
            p, r, y = float(m.group(1)), float(m.group(2)) / 100, int(m.group(3))
            return f"💹 本金{p}元 年化{m.group(2)}% {y}年\n到期 {p * (1 + r) ** y:.0f} 元，收益 {p * ((1 + r) ** y - 1):.0f} 元"
        if t.startswith("亲戚称呼"):
            q = t[4:].strip()
            table = {"爸爸的爸爸": "爷爷", "爸爸的妈妈": "奶奶", "妈妈的爸爸": "外公",
                     "妈妈的妈妈": "外婆", "爸爸的哥哥": "伯伯", "爸爸的弟弟": "叔叔",
                     "爸爸的姐姐": "姑妈", "爸爸的妹妹": "姑姑", "妈妈的哥哥": "舅舅",
                     "妈妈的弟弟": "舅舅", "妈妈的姐姐": "姨妈", "妈妈的妹妹": "阿姨",
                     "哥哥的妻子": "嫂子", "弟弟的妻子": "弟妹", "姐姐的丈夫": "姐夫",
                     "妹妹的丈夫": "妹夫", "儿子的儿子": "孙子", "女儿的儿子": "外孙"}
            return "👨‍👩‍👧 " + table.get(q, "这个我没收录，试试「亲戚称呼 爸爸的哥哥」")
        if t.startswith("星座"):
            q = t[2:].strip()
            _ai_text = _ai(f"{q}今日运势，简短三行：整体、财运、宜忌。")
            return "🔮 " + (_ai_text or "星座接口忙，稍后再试")
        if t.startswith(("菜谱", "诗词", "垃圾分类", "对联", "谜语", "缩写", "摘要")):
            return _ai(t) or "接口忙，稍后再试"
        if t.startswith("分词"):
            import jieba
            return " / ".join(jieba.cut(t[2:].strip()))
        if t.startswith("兽语"):
            q = t[2:].strip()
            return "".join("嗷" if ord(c) % 2 else "呜" for c in q) + "（兽语加密版）"
        if t.startswith("短链"):
            url = t[2:].strip()
            return "🔗 " + _get("https://is.gd/create.php?format=simple&url="
                                + urllib.parse.quote(url, safe=""))
        if t.startswith("抓网页"):
            url = t[3:].strip()
            page = _get(url)
            title = re.search(r"<title[^>]*>(.*?)</title>", page, re.S | re.I)
            return "🌐 " + (title.group(1).strip() if title else "没抓到标题")
        if t.startswith("密码强度"):
            q = t[4:].strip()
            score = (len(q) >= 8) + (len(q) >= 12) + bool(re.search(r"[A-Z]", q)) \
                + bool(re.search(r"[a-z]", q)) + bool(re.search(r"\d", q)) \
                + bool(re.search(r"[^A-Za-z0-9]", q))
            return f"🔐 强度 {score}/6：" + ["太弱", "弱", "一般", "还行", "强", "很强", "极强"][score]
    except Exception as exc:  # noqa: BLE001
        return f"这个工具没跑成 😢 {exc}"[:300]
    return None
