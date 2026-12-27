#!/usr/bin/env python3
"""纯文字链接解析测试：没照片/视频、只有文字时也要把文字发回。

跑法：python3 tests/test_text_only_parse.py
全过打印 OK。
"""
import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(
    ROOT, "skills/oversize-direct-link-buttons/bot"))

import parse_lane  # noqa: E402


def test_real_files_ignores_empty_dir():
    with tempfile.TemporaryDirectory() as td:
        empty = os.path.join(td, "empty")
        os.makedirs(empty)
        real = os.path.join(td, "a.txt")
        with open(real, "w") as fh:
            fh.write("x")
        assert parse_lane._real_files([empty]) == []
        assert parse_lane._real_files([empty, real]) == [real]


def test_text_body_strips_source_and_author():
    title = "正文第一句。\n👤 作者\n\n▎Source\nhttps://x.com/a/status/1"
    assert parse_lane._text_body(title) == "正文第一句。"
    assert parse_lane._text_body("👤 作者\n\n▎Source\nhttps://x.com") == ""


def test_text_only_link_sends_text_and_caches():
    sent, cache = [], {}
    parse_lane.telegram.send_text = (
        lambda chat_id, text, **kw: sent.append((text, kw)))
    parse_lane._cache_get = lambda rt, url: None
    parse_lane._cache_put = lambda rt, url, entry: cache.update({url: entry})

    def no_media(url, outdir):
        raise RuntimeError("empty: no photo/video")
    parse_lane._qiuyuantu = no_media

    content = "床上无君子，榻上无淑女。纯文字帖也要爬出来。"

    class Proc:
        pass

    def fake_run(cmd, capture_output=True, text=True, timeout=180):
        empty = os.path.join(cmd[-1], "empty-dir")
        os.makedirs(empty, exist_ok=True)
        proc = Proc()
        proc.stdout = json.dumps({
            "ok": True, "title": "", "content": content,
            "raw_url": "https://x.com/a/status/1",
            "files": [empty]}, ensure_ascii=False) + "\n"
        return proc
    parse_lane.subprocess.run = fake_run

    with tempfile.TemporaryDirectory() as rt:
        parse_lane._run(123, 1, "https://x.com/a/status/1?s=19",
                        rt, lambda t: None, is_owner=True)
    assert any(content in text for text, _ in sent), sent
    assert any("纯文字" in text for text, _ in sent), sent
    assert list(cache.values())[0]["text_only"] is True


if __name__ == "__main__":
    for name, fn in sorted(dict(globals()).items()):
        if name.startswith("test_"):
            fn()
            print("pass", name)
    print("OK")
