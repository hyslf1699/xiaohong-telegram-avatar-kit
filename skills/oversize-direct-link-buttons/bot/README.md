# 照着跑：最小解析机器人（带超大文件直链按钮）

读完上级目录 SKILL.md 的原理后，按这份清单从零跑起来。

## 文件都有什么

| 文件 | 干什么 |
|---|---|
| main.py | 主程序：收消息、认主人、把链接交给解析、接 🎵音频按钮回调 |
| parse_lane.py | 解析流水线：选引擎、拿分档、超限直链按钮、缓存、抽音频 |
| tg.py | Telegram Bot API 客户端：发消息/文件/音频，Token 只读环境变量 |
| sph_gears.py | 微信视频号多家比档选最高画质（可选，不用视频号可不管） |
| supervisor.py | 守候进程：机器人死了退避 2/4/8…30 秒自动拉起 |
| start.sh / stop.sh | 启动 / 停止 |

## 从零跑起来

1. 装基础工具（Linux）：
   `sudo apt install -y python3 ffmpeg curl`
   图片适配可选：`pip install Pillow`（没有也能跑，只是大图不缩放）。
2. 建机器人：Telegram 里找 @BotFather，发 /newbot，按提示起名，
   拿到 Token（长得像 123456:ABC-DEF…）。Token 是钥匙，不要发给任何人、
   不要写进代码、不要提交到 GitHub。
3. 下载本目录全部文件到一台能连 Telegram 的机器。
4. 设置 Token 并启动：
   `export BOT_TOKEN=你的Token`
   `bash start.sh`
   看日志 `tail -f runtime/bot.log`，出现「机器人上线：@你的机器人名」就是通了。
   国内网络连不上 api.telegram.org 时，先设代理：
   `export https_proxy=http://127.0.0.1:你的代理端口`
5. 给机器人发 /start，第一个发的人自动成为主人，之后只有主人能用。
6. 发一条平台链接验收三条路：正常视频出文件+三颗按钮；
   超过 50MB 的视频出超限提示+⬇️下载最高画质按钮；
   点 🎵音频能抽出 mp3。

## 解析引擎说明（重要）

parse_lane 本身不解析网页，它调用两个解析引擎拿分档直链，
你需要至少备一个，或换成自己的：

- 求原图本地服务：`http://127.0.0.1:18000/api/parse`，
  POST {"url": 链接}，返回 data.formats（每档 url/height/filesize）、
  data.title、data.author.name。抖音/小红书/B站/YouTube/X/视频号优先走它。
- ParseHub：代码里 `_parsehub` 调用的公开解析接口，
  其他平台优先走它，第一家失败自动换第二家。
- Telegram 公开帖不需要引擎，代码直接读 t.me 嵌入页。

换引擎只改 parse_lane.py 里 `_qiuyuantu` / `_parsehub` 两个函数，
只要返回同样的 formats 结构，后面的超限按钮逻辑不用动。

平台覆盖先说清：自带最小引擎（yt-dlp）对 YouTube/X/B站强，对抖音/小红书/微信视频号弱，需自备引擎，详见 ../engine/README.md 平台覆盖表。

## 常见问题

- 发链接没反应：先看日志；多半是解析引擎没起或网络连不上 Telegram。
- 超限只出按钮不出文件：这是设计如此，点按钮在浏览器保存原文件。
- 直链按钮点开失效：源头直链过期，把原链接再发一次重新解析。
- 机器人死了：supervisor 会自动拉起；整机重启后重新 bash start.sh。
