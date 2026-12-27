---
name: oversize-direct-link-buttons
description: Telegram 解析机器人超大文件处理技能。视频超过 Bot API 50MB 上限时不判失败、不压缩，把源头 CDN 直链做成「⬇️ 下载最高画质」按钮递给用户，并带 🎵音频抽取按钮和 🔗原始链接按钮，按钮随解析状态变化。适用于任何带链接解析功能的 Telegram 机器人；小权名下每个 Telegram 机器人都要装（名字不变）。
---

# 超大文件直链按钮（技能包）

> 来源：2026-12-27 小权发来 Douyin Downloader 机器人截图，点名
> 「学他的方法照做，按钮也跟着变化」。当天在小红机器人
> （@xiaohong_muse_bot）与原画下载工（@yuanhua_download_bot）
> 同步落地。规矩：小权每个 Telegram 机器人都装这个知识点，名字不变。

## 这技能解决什么问题

Telegram 机器人用 Bot API 发文件，单个文件上限 50MB。
一条 1080p 竖屏视频动不动 100MB，旧逻辑下载下来发现超限，
只能判失败，用户只看到没反应。

本技能的做法：**机器人发不出大文件，不等于用户拿不到大文件。**
解析时本来就先拿到源头直链（CDN 地址），文件只是直链的搬运结果。
超限时不搬运、不失败，把直链做成按钮递给用户，
用户点开浏览器直接从源头保存，最高画质一分不丢，机器人零带宽。

生活类比：代购发现包裹超重寄不了，不退单，
把仓库地址和取货码递给你，你自己去仓库提货，货还是那件货。

## 按钮长什么样、为什么跟着变化

解析结果不是一种状态，按钮按状态排布：

| 状态 | 发什么 | 按钮 |
|---|---|---|
| 正常成功（≤50MB） | 视频文件 + 完成消息 | 🎵 音频（整行）／ ⬇️ 下载最高画质 + 🔗 原始链接（并排） |
| 已知超限（解析时知道大小） | 不下载，直接发超限提示 | 🎵 音频／ ⬇️ 下载最高画质 + 🔗 原始链接 |
| 下载后才发现超限 | 超限提示，不判失败 | ⬇️ 下载最高画质 + 🔗 原始链接 |
| 缓存秒回 | 缓存文件 + 秒回消息 | ⬇️ 下载最高画质 + 🔗 原始链接 |

三颗按钮性质不同：

- **⬇️ 下载最高画质 / 🔗 原始链接** 是外链按钮（inline keyboard 的
  `url` 按钮），点了直接打开网址，不回机器人、不占机器人资源。
- **🎵 音频** 是回调按钮（`callback_data`），点了回到机器人，
  机器人用 ffmpeg 从本地文件或直链抽音频发回。
- 没有直链就不挂下载按钮，不出现点了没反应的空按钮。

超限提示话术（说清大小、限制、下一步）：
「此视频 100MB，超过 Telegram 限制，点下面按钮在浏览器打开并保存 ⬇️⬇️⬇️」

## 用什么

- Python 3 标准库（json/os/re/subprocess/threading/time/urllib），无第三方框架
- Telegram Bot API：sendMessage 带 reply_markup（inline_keyboard）、
  answerCallbackQuery、sendAudio（multipart 上传）
- ffmpeg：抽音频（-vn 去视频轨，libmp3lame 编 mp3）
- curl：下载媒体文件（--fail 保证下不全就报错，不留坏文件）
- 本地 JSON 两份：parse_cache.json（解析缓存）、parse_audio.json（音频登记）

## 工作流（一条链接进来后七步）

1. **认链接**：消息里提取 URL，域名在支持列表内、整条基本就是链接，
   立刻认领，回「🔗 解析中」，开线程解析，不堵主循环。
2. **查缓存**：链接先剪分享尾巴（X 只留到帖子号），
   命中缓存直接发文件，秒回消息带按钮。
3. **选引擎**：按平台选解析引擎，第一家失败自动换第二家。
4. **拿分档**：解析接口返回 formats，每档有 url（直链）、
   height（分辨率）、filesize（大小，可能缺失）。
   最高档直链留下来挂按钮，文件只下载 50MB 内能发的那一档。
5. **分三路**：有能发档 → 下载发文件；已知超限 → 不下载，
   发超限提示 + 直链按钮；大小未知 → 下载后发送环节再判超限给按钮。
   关键顺序：先探大小，再决定下不下载。已知超限还下载是白耗流量。
6. **发结果**：完成消息挂三颗按钮，直链存进缓存，秒回也带按钮。
7. **点音频**：callback 带短 id 回机器人，查登记表拿来源，
   ffmpeg 抽音频（超限降 64k 码率），sendAudio 发回。
   来源是直链时 ffmpeg 流式读取源头，不用先下 100MB 视频。

## 全部代码

完整可运行代码在库里两份（两个机器人各一份，只差发消息时按钮参数名）：

- `poller/parse_lane.py`（小红机器人版，598 行）
- `yuanhua-bot/parse_lane.py`（原画下载工版，643 行）

核心新增代码如下，照抄进任何解析机器人即可。

按钮拼装与缓存键：

```python
def _cache_key(url):
    """剪分享尾巴：X 链接只留到帖子号，同一帖子命中同一缓存。"""
    m = re.match(r"(https?://(?:www\.)?(?:x|twitter)\.com/[^/]+/status/\d+)", url)
    return m.group(1) if m else url


def _buttons(direct_url=None, orig_url=None, audio_id=None):
    """音频整行在上，下载最高画质/原始链接并排在下。"""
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
```

音频登记与回调（callback_data 上限 64 字节塞不下直链，所以只带短 id）：

```python
def _register_audio(runtime_dir, src, title):
    aid = str(int(time.time() * 1000))[-10:]
    path = os.path.join(runtime_dir, "parse_audio.json")
    try:
        data = json.load(open(path))
    except Exception:
        data = {}
    data[aid] = {"src": src, "title": (title or "音频")[:120]}
    if len(data) > 100:
        data = dict(list(data.items())[-100:])
    json.dump(data, open(path, "w"))
    return aid


def handle_audio_callback(runtime_dir, chat_id, audio_id, log=lambda t: None):
    entry = json.load(open(os.path.join(
        runtime_dir, "parse_audio.json"))).get(audio_id)
    if not entry:
        telegram.send_text(chat_id, "这条音频登记过期了，把链接再发我一次。")
        return
    src, title = entry["src"], entry.get("title") or "音频"
    out = os.path.join(runtime_dir, "outbox", f"paudio-{audio_id}", "audio.mp3")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    telegram.send_text(chat_id, "🎵 抽音频中…")
    for args in (["-q:a", "2"], ["-b:a", "64k"]):
        subprocess.run(["ffmpeg", "-y", "-i", src, "-vn", "-codec:a",
                        "libmp3lame", *args, out],
                       capture_output=True, timeout=600, check=True)
        if os.path.getsize(out) <= 49 * 1024 * 1024:
            break
    telegram.call_multipart("sendAudio",
                            {"chat_id": chat_id, "title": title[:64]},
                            "audio", out, timeout=300)
```

分档三路（核心判断）：

```python
top = max(vids, key=lambda f: f.get("height") or 0)  # 最高档挂按钮
direct_url = top["url"]
fits = [f for f in vids
        if not f.get("filesize") or f["filesize"] <= 45 * 1024 * 1024]
if fits:  # 有能发的档：下载发文件
    best = max(fits, key=lambda f: f.get("height") or 0)
    files.append(_download(best["url"], "video.mp4"))
    audio_src = files[-1]
elif top.get("filesize"):  # 已知超限：不下载，给直链按钮
    mb = top["filesize"] // 1048576
    aid = _register_audio(runtime_dir, direct_url, title)
    _send_notice(chat_id,
                 title[:900] + f"\n\n此视频 {mb}MB，超过 Telegram 限制，"
                 "点下面按钮在浏览器打开并保存 ⬇️⬇️⬇️",
                 _buttons(direct_url, url, aid))
    return
else:  # 大小未知：先下载，发送环节再判
    files.append(_download(top["url"], "video.mp4"))
    audio_src = files[-1]
```

发送兜底、完成挂按钮、回调入口：

```python
# 下载后才发现超限：给按钮，算成功不报错
if os.path.getsize(path) > 49 * 1024 * 1024 and direct_url:
    _send_notice(chat_id, "此视频超过 Telegram 限制，点下面按钮打开保存 ⬇️",
                 _buttons(direct_url, orig_url))
    sent += 1

# 完成消息挂三颗按钮，直链进缓存
aid = _register_audio(runtime_dir, audio_src or direct_url, title)
_send_notice(chat_id, f"✅ 解析好了，{n} 个文件",
             _buttons(direct_url, url, aid))
_cache_put(runtime_dir, _cache_key(url),
           {"title": title, "media": cache_media, "direct_url": direct_url})

# 音频回调入口：消息分发最前面先认 paudio:
if payload.get("kind") == "callback" and \
        (payload.get("data") or "").startswith("paudio:"):
    telegram.call("answerCallbackQuery",
                  {"callback_query_id": payload.get("callback_query_id")})
    threading.Thread(target=handle_audio_callback,
                     args=(runtime_dir, chat_id, payload["data"][7:], log),
                     daemon=True).start()
    return True
```

## 装到新机器人上的步骤

1. 解析环节留住最高档直链 `direct_url`，不要用完就扔。
2. 抄入 `_buttons`、`_register_audio`、`handle_audio_callback`、`_cache_key`。
3. 分档改三路判断；发送环节加超限兜底；完成消息挂按钮；直链进缓存。
4. 消息分发最前面认 `paudio:` 回调。
5. 重启机器人，实测三条路：正常视频、已知超限视频、下载后超限文件，
   再点一次 🎵音频确认抽得出来。

## 决策与放弃（为什么这样做）

- **不压缩冒充原画**：超限就给直链，不把 100MB 压成 49MB 糊弄。
- **不自建文件托管**：直链是源头 CDN 的，零存储零带宽；
  代价是直链可能过期，过期了把原链接再发一次重新解析即可。
- **签名直链不挂按钮**：微信视频号直链带签名且需要 Referer，
  浏览器点开大概率打不开，只挂原始链接，不给假按钮。
- **打字命令保留自己的**：原版 Douyin Downloader 只认按钮和链接，
  打字发「音频」回错误；咱们的机器人听得懂打字，这点不学它。

## 实测记录（2026-12-27）

- 60MB 假文件测超限分支：提示和按钮正确，算成功不报错。
- 按钮排布、X 链接剪尾巴单测全过。
- 两个机器人重启加载新代码并确认运行中，待主人用真实 100MB X 链接验收。

## 填空小练习

1. 已知超限时为什么不下载？（省____和____）
2. 音频按钮为什么只带短 id 不带直链？（callback_data 上限____字节）
3. 哪种直链不能挂下载按钮？（带____且需要____的，如视频号）

## 可运行整包（bot/ 目录，2026-12-27 补齐）

技能包内 `bot/` 是能照着跑的最小完整机器人：
main.py（主程序）+ parse_lane.py（解析流水线）+ tg.py（Bot API 客户端）
+ sph_gears.py（视频号比档）+ supervisor.py（守候自愈）
+ start.sh/stop.sh + README.md（从零跑清单）。
Token 只读环境变量 BOT_TOKEN；第一个 /start 的人成为主人。
解析引擎需自备求原图本地服务或 ParseHub，接口格式与换引擎方法
写在 bot/README.md。整包已过语法编译与按钮/缓存键单测。

## 纯文字链接（2026-12-28 补）

链接没有照片/视频、只有文字时也不能判失败：
没媒体先记文字兜底（`text_fallback`），继续试下一个引擎；
全部没媒体就把文字分段发回（`_send_text_chunks`）并缓存
`text_only`。空目录用 `_real_files` 识别，正文用
`_text_body` 拆。原理、改动清单和验证方法见
[docs/纯文字链接解析.md](../../docs/纯文字链接解析.md)，
测试在 `tests/test_text_only_parse.py`。
