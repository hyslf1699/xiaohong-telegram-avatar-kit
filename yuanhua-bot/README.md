# 原画下载工

只会工作的死机器人：纯程序自己跑，不聊天、不思考、不依赖 AI。
发链接解析下载最高档，发文件按钮转换，其他文字只回固定话术。

## 文件
- `main.py` 长轮询主程序（菜单/白名单/配额/文件转换）
- `tg.py` Telegram Bot API 客户端
- `parse_lane.py` 26 平台解析流水线（求原图优先路由、缓存、最高档、真实规格标注）
- `yuanbao.py` 视频号原画模块（主人元宝登录态）
- `runtime/` 运行时数据：offset.json / whitelist.json / bot.log / 缓存

## 第一次启动
1. Telegram 里找 BotFather，`/newbot`，名字填「原画下载工」，用户名填你自己的（被占用就加数字），并设环境变量 `YUANHUA_BOT_USERNAME`。
2. 拿到 Token 后填环境变量（不要发聊天、不要写进代码）：
   `export YUANHUA_BOT_TOKEN=<你的Token>`
3. 启动：`./start.sh`；停止：`./stop.sh`；日志：`tail -f runtime/bot.log`
4. 在 Telegram 打开机器人发 `/start`，第一个发的人自动成为主人。
5. 开通客人：主人发 `/allow <客人ID>`，客人每日解析配额 30 条。

## 视频号原画（可选）
主人链接想拿原画档，把元宝登录 cookie 存进 `runtime/yuanbao_cookie.txt`
（权限设 600）。没配置时自动走匿名最高档，不影响其他功能。
cookie 过期后状态页会显示未配置/解析失败，重新登录元宝换一份即可。

## 依赖
- Python 3.10+，Pillow（图片转换/适配），ffmpeg/ffprobe（转换/规格）
- 求原图本地服务（127.0.0.1:18000）和 ParseHub 解析脚本：本机已有，
  parse_lane 会自动拉起求原图。搬服务器时这两个也要一起搬，
  或改 parse_lane.py 里的路径指向新位置。
- 网络需要能访问 api.telegram.org；走代理时设 https_proxy 环境变量。

## 搬到独立服务器
1. 整个 `yuanhua-bot/` 文件夹打包搬过去（runtime/whitelist.json 带上，
   主人客人不用重新开通）。
2. 装好上面依赖，求原图和 ParseHub 一并部署。
3. 设 `YUANHUA_BOT_TOKEN` 环境变量，`./start.sh`。
4. 旧机器先 `./stop.sh` 再开新机器，避免两个程序抢同一机器人消息。

## 规矩
- Token 和 cookie 只放环境变量/runtime 文件，绝不进代码库。
- 客人解析走匿名档，不用主人的元宝账号。
- 解析只拿最高档，说明里标真实分辨率/大小。
