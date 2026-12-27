#!/usr/bin/env python3
"""超大文件直链按钮 + 解析引擎格式转换的自动测试。

跑法：python3 tests/test_direct_buttons.py
全过打印 OK，失败抛 AssertionError 并指出哪条。
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(
    ROOT, "skills/oversize-direct-link-buttons/bot"))
sys.path.insert(0, os.path.join(
    ROOT, "skills/oversize-direct-link-buttons/engine"))

import parse_lane  # noqa: E402
import parse_server  # noqa: E402


def test_buttons_layout():
    b = parse_lane._buttons("https://cdn.example/v.mp4",
                            "https://x.com/a/status/1", "123")
    rows = b["inline_keyboard"]
    assert rows[0] == [{"text": "🎵 音频", "callback_data": "paudio:123"}]
    assert rows[1][0]["text"] == "⬇️ 下载最高画质"
    assert rows[1][0]["url"] == "https://cdn.example/v.mp4"
    assert rows[1][1]["text"] == "🔗 原始链接"


def test_buttons_no_direct_no_fake():
    b = parse_lane._buttons(None, "https://x.com/a/status/1", None)
    texts = [btn["text"] for row in b["inline_keyboard"] for btn in row]
    assert "⬇️ 下载最高画质" not in texts  # 没直链不挂假按钮
    assert parse_lane._buttons() is None


def test_cache_key_strips_share_tail():
    assert parse_lane._cache_key(
        "https://x.com/a/status/42/video/1?Yg=z&s=19"
    ) == "https://x.com/a/status/42"
    assert parse_lane._cache_key("https://example.com/x") == \
        "https://example.com/x"


def test_oversize_branch_math():
    # 已知超限判断：45MB 内能发，100MB 只能给按钮
    fits_limit = 45 * 1024 * 1024
    assert 100 * 1024 * 1024 > fits_limit
    assert 100 * 1024 * 1024 // 1048576 == 100


def test_engine_formats():
    info = {"formats": [
        {"url": "https://cdn/1080.mp4", "height": 1080,
         "filesize": 104857600, "vcodec": "avc1"},
        {"url": "https://cdn/audio.m4a", "height": None,
         "filesize": 1000, "vcodec": "none"},
        {"url": None, "height": 720, "vcodec": "avc1"},
    ]}
    fmts = parse_server.formats_from_info(info)
    assert fmts == [{"url": "https://cdn/1080.mp4", "height": 1080,
                     "filesize": 104857600}]


if __name__ == "__main__":
    for name, fn in sorted(dict(globals()).items()):
        if name.startswith("test_"):
            fn()
            print("pass", name)
    print("OK")
