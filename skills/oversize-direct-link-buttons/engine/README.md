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
