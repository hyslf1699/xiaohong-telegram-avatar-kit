# 最小解析引擎（yt-dlp 版）

给机器人供分档直链，接口与 parse_lane 约定一致。

```bash
pip install yt-dlp
python3 parse_server.py 18000
curl http://127.0.0.1:18000/api/health
```

机器人侧不用改代码：parse_lane 默认就调
http://127.0.0.1:18000/api/parse。只提取公开链接直链，
不绕会员、不下付费内容。

## 平台覆盖表（先说清落差）

本引擎基于 yt-dlp，只提取公开直链。不同平台覆盖差别很大，不要按「26 平台全通」预期：

| 覆盖 | 平台 | 说明 |
|---|---|---|
| 强 | YouTube、X/Twitter、Bilibili、Vimeo 等 yt-dlp 官方支持站 | 分档直链齐全，超限按钮效果最好 |
| 中 | Instagram、Facebook、TikTok 等 | 视公开状态与地区而定，常需登录 Cookie 才稳 |
| 弱/需自备引擎 | 抖音、小红书、微信视频号 | yt-dlp 覆盖差或无；需自备求原图类本地服务或 ParseHub 等引擎，换引擎只改 parse_lane 的 `_qiuyuantu`/`_parsehub` |
| 不需要引擎 | Telegram 公开帖 | parse_lane 直接读 t.me 嵌入页 |

维护者自用版 26 平台靠求原图+ParseHub 双引擎，本最小引擎是独立可跑的下限，不是同等覆盖。
