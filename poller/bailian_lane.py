"""Bailian lane for Telegram: dual-brain debate + photo vision.

Logic shared with the WeChat lane lives in bailian_core.py.
- Debate triggers （认真想/双脑/帮我判断/值不值得/挑毛病/答辩）:
  ack first, then the dual-brain verdict.
- Single photo without edit intent: vision answer. Edit requests
  and albums fall through to the main agent untouched.
"""
import datetime
import os
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "bin"))
import bailian_core  # noqa: E402
import telegram  # noqa: E402
import voice_reply  # noqa: E402

DEBATE_TRIGGERS = bailian_core.DEBATE_TRIGGERS
EDIT_WORDS = bailian_core.EDIT_WORDS


def _notebook(runtime_dir, user_text, reply, tag):
    try:
        nb = os.path.join(runtime_dir, "doubao-notebook.md")
        with open(nb, "a", encoding="utf-8") as fh:
            fh.write(f"\n[{datetime.datetime.now():%m-%d %H:%M}] "
                     f"主人：{user_text}\n{tag}：{reply}\n")
    except Exception:
        pass


def _maybe_speak(chat_id, text, runtime_dir, log):
    try:
        if voice_reply.is_enabled(runtime_dir):
            voice_reply.speak_async(chat_id, text, runtime_dir, log)
    except Exception:
        pass


def _run_debate(chat_id, message_id, text, runtime_dir, log):
    started = time.time()
    try:
        telegram.send_text(
            chat_id, "双脑开会中：豆包先想，千问挑毛病，几秒就好。")
        reply = bailian_core.debate_reply(text, log=log)
        if not reply:
            reply = "双脑这次都没接上，你再发一次，或者我本人来答。"
        telegram.send_text(chat_id, reply)
        _notebook(runtime_dir, text, reply, "双脑")
        _maybe_speak(chat_id, reply, runtime_dir, log)
        log(f"bailian debate ok {message_id} "
            f"{time.time() - started:.1f}s")
    except Exception as exc:  # noqa: BLE001
        log(f"bailian debate failed {message_id}: {exc}")
        try:
            telegram.send_text(chat_id, "双脑卡了一下，你再发一次试试。")
        except Exception:
            pass


def _run_vision(chat_id, message_id, file_id, caption, runtime_dir, log):
    started = time.time()
    try:
        dest = os.path.join(runtime_dir, "downloads",
                            f"photo-{message_id}.jpg")
        path, _n = telegram.download_file(file_id, dest)
        reply = bailian_core.vision_reply(path, caption, log=log)
        if not reply:
            reply = "这张图我没看成，你再发一次，或者打字告诉我想问什么。"
        telegram.send_text(chat_id, reply)
        _notebook(runtime_dir, caption or "[发了一张照片]", reply, "看图")
        _maybe_speak(chat_id, reply, runtime_dir, log)
        log(f"bailian vision ok {message_id} "
            f"{time.time() - started:.1f}s")
    except Exception as exc:  # noqa: BLE001
        log(f"bailian vision failed {message_id}: {exc}")
        try:
            telegram.send_text(chat_id, "看图卡了一下，你再发一次试试。")
        except Exception:
            pass


def attempt(runtime_dir, handled_path, chat_id, payload,
            log=lambda t: None):
    if bailian_core.bailian_chat is None:
        return False
    kind = payload.get("kind")
    if kind == "photo" and payload.get("file_id"):
        if payload.get("media_group_id"):
            return False  # album: main agent merges and answers once
        caption = (payload.get("caption") or "").strip()
        if bailian_core.is_edit_text(caption):
            return False  # edit intent: main agent, lock-face rules
        telegram.mark_handled(
            f"{chat_id}:{payload.get('message_id')}", handled_path)
        threading.Thread(
            target=_run_vision,
            args=(chat_id, payload.get("message_id"),
                  payload["file_id"], caption, runtime_dir, log),
            daemon=True).start()
        log("bailian vision claimed")
        return True
    if kind == "message":
        text = (payload.get("text") or "").strip()
        if not text or payload.get("origin") != "typed_text":
            return False
        hq = bailian_core.parse_hq(text)
        if hq is not None:
            telegram.mark_handled(
                f"{chat_id}:{payload.get('message_id')}", handled_path)
            if hq:
                bailian_core.hq_record(
                    "telegram", hq, payload.get("message_id"))
                ack = "已发回总部，本体小红会看到，处理完回你。"
            else:
                ack = "想发什么回总部？带上内容再发一次，比如「发回总部：明天提醒我交房租」。"
            threading.Thread(
                target=lambda: telegram.send_text(chat_id, ack),
                daemon=True).start()
            _notebook(runtime_dir, text, ack, "发回总部")
            log("hq command claimed")
            return True
        if not bailian_core.is_debate_text(text):
            return False
        telegram.mark_handled(
            f"{chat_id}:{payload.get('message_id')}", handled_path)
        threading.Thread(
            target=_run_debate,
            args=(chat_id, payload.get("message_id"), text,
                  runtime_dir, log),
            daemon=True).start()
        log("bailian debate claimed")
        return True
    return False
