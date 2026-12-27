"""Record-45 lane: deterministic 好回答记录本 capture (no LLM).

Owner sends exactly "45":
- quoting a bot message -> record the quoted text verbatim
- no quote -> record the last fast-lane answer recorded in inbox
The entry is appended to the md ledger immediately and queued in
runtime/record45_queue.jsonl for space sync by the main agent
(hook: record45-sync-watch). Receipt is sent by code, not a model.
"""
import datetime
import json
import os
import re

import telegram

MD_PATH = os.environ.get(
    "RECORD45_MD",
    os.path.expanduser(
        "~/workspace/your_files/好回答记录本-20261226.md"))
QUEUE_NAME = "record45_queue.jsonl"
CST = datetime.timezone(datetime.timedelta(hours=8))


def _queue_path(runtime_dir):
    return os.environ.get(
        "RECORD45_QUEUE", os.path.join(runtime_dir, QUEUE_NAME))


def _read_queue(runtime_dir):
    path = _queue_path(runtime_dir)
    entries = []
    try:
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    entries.append(json.loads(line))
                except ValueError:
                    continue
    except OSError:
        pass
    return entries


def _inbox_entries(inbox_path):
    entries = []
    try:
        with open(inbox_path, encoding="utf-8", errors="ignore") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    entries.append(json.loads(line))
                except ValueError:
                    continue
    except OSError:
        pass
    return entries


def _quoted_body(entries, message_id):
    """Text/caption of the message this 45 quotes, from raw inbox."""
    for entry in reversed(entries):
        msg = entry.get("message") if isinstance(entry, dict) else None
        if not isinstance(msg, dict):
            continue
        if msg.get("message_id") != message_id:
            continue
        reply = msg.get("reply_to_message")
        if isinstance(reply, dict):
            for field in ("text", "caption"):
                value = reply.get(field)
                if isinstance(value, str) and value.strip():
                    return value.strip(), reply.get("message_id")
        return None, None
    return None, None


def _last_lane_answer(entries):
    """Last fast-lane Q&A answer recorded in inbox (no-quote case)."""
    for entry in reversed(entries):
        if not isinstance(entry, dict):
            continue
        for key, value in entry.items():
            if key.endswith("_lane_record") and isinstance(value, dict):
                answer = value.get("answer")
                if isinstance(answer, str) and answer.strip():
                    return answer.strip()
    return None


def _title_summary(body):
    first = ""
    for line in body.splitlines():
        line = line.strip().lstrip("#>*- ").strip()
        if line:
            first = line
            break
    title = re.sub(r"[*_`]", "", first)[:40] or "好回答"
    summary = re.split(r"[。！？\n]", body.strip())[0].strip()
    summary = re.sub(r"[*_`#>]|^- ", "", summary)[:80] or title
    if not summary.endswith("。"):
        summary += "。"
    return title, summary



def record_body(runtime_dir, chat_id, message_id, body, quoted_id=None,
                source="group", log=lambda t: None, audio_file=None):
    """Append one 45 entry to md ledger + sync queue.

    Returns ("recorded"|"duplicate"|"empty", title)."""
    body = (body or "").strip()
    if not body:
        return "empty", ""
    queue = _read_queue(runtime_dir)
    if any(e.get("chat_id") == chat_id and (
            (quoted_id is not None and e.get("quoted_id") == quoted_id)
            or e.get("body") == body) for e in queue):
        return "duplicate", _title_summary(body)[0]
    now = datetime.datetime.now(CST)
    date = now.strftime("%Y-%m-%d")
    title, summary = _title_summary(body)
    with open(MD_PATH, "a", encoding="utf-8") as fh:
        fh.write(f"\n---\n\n## {title} · {date}\n\n"
                 f"要领：{summary}\n\n{body}\n")
    entry = {
        "ts": now.isoformat(), "channel": "telegram",
        "chat_id": chat_id, "message_id": message_id,
        "quoted_id": quoted_id, "source": source,
        "title": title, "date": date, "summary": summary,
        "body": body, "space_synced": False,
        "audio_file": audio_file,
    }
    with open(_queue_path(runtime_dir), "a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
    log(f"record45: recorded title={title!r} source={source}")
    return "recorded", title



def record_voice(runtime_dir, chat_id, message_id, file_id, quoted_id,
                 source, log=lambda t: None, thread_id=None):
    """Quote-voice + 45: transcript becomes body, original audio is
    stored as mp3 and queued for notebook sync with the record."""
    import subprocess
    import threading

    def _job():
        try:
            import voice_lane
            body = voice_lane.transcribe(file_id, quoted_id, runtime_dir)
            audio_dir = os.path.join(runtime_dir, "record45_audio")
            os.makedirs(audio_dir, exist_ok=True)
            import glob
            hits = glob.glob(os.path.join(
                runtime_dir, "downloads", f"*voice-{quoted_id}.ogg"))
            ogg = hits[0] if hits else os.path.join(
                runtime_dir, "downloads", f"voice-{quoted_id}.ogg")
            mp3 = os.path.join(audio_dir, f"voice-{quoted_id}.mp3")
            subprocess.run(["ffmpeg", "-y", "-i", ogg, mp3],
                           check=True, timeout=60, capture_output=True)
            if not body:
                body = "（语音记录）"
            status, title = record_body(
                runtime_dir, chat_id, message_id, body,
                quoted_id=quoted_id, source=source, log=log,
                audio_file=mp3)
            receipt = {
                "recorded": f"45收到，语音已记录：「{title}」🎒",
                "duplicate": "45收到，这条语音已经记录过了，不重复记 🌸",
                "empty": "45收到，但语音没听清，再发一次试试 🌸",
            }[status]
        except Exception as exc:  # noqa: BLE001
            log(f"record45 voice failed: {exc}")
            receipt = "45收到，但语音打包卡了一下，再引用发一次试试 🌸"
        try:
            params = {"chat_id": chat_id, "text": receipt,
                      "reply_to_message_id": message_id}
            if thread_id:
                params["message_thread_id"] = thread_id
            telegram.call("sendMessage", params)
        except Exception as exc:  # noqa: BLE001
            log(f"record45 voice receipt failed: {exc}")

    threading.Thread(target=_job, daemon=True).start()

def attempt(runtime_dir, handled_path, inbox_path, chat_id, payload,
            log=lambda t: None):
    if not isinstance(payload, dict):
        return False
    if payload.get("kind") != "message" \
            or payload.get("origin") != "typed_text":
        return False
    if (payload.get("text") or "").strip() != "45":
        return False

    message_id = payload.get("message_id")
    entries = _inbox_entries(inbox_path)
    # Quoted voice message: pack transcript + original audio.
    for entry in reversed(entries):
        msg = entry.get("message") if isinstance(entry, dict) else None
        if not isinstance(msg, dict) or msg.get("message_id") != message_id:
            continue
        reply = msg.get("reply_to_message") or {}
        voice = reply.get("voice") or reply.get("audio") or {}
        if voice.get("file_id"):
            telegram.mark_handled(f"{chat_id}:{message_id}", handled_path)
            record_voice(runtime_dir, chat_id, message_id,
                         voice["file_id"], reply.get("message_id"),
                         "quote_voice", log=log)
            return True
        break
    body, quoted_id = _quoted_body(entries, message_id)
    source = "quote"
    if not body:
        body = _last_lane_answer(entries)
        source = "last_answer"

    telegram.mark_handled(f"{chat_id}:{message_id}", handled_path)

    if not body:
        text = "45收到，但没找到上一条原文。引用要记的那条再发45，我就记准。"
        try:
            telegram.call("sendMessage", {
                "chat_id": chat_id, "text": text,
                "reply_to_message_id": message_id})
        except Exception as exc:
            log(f"record45 receipt failed: {exc}")
        log("record45: no body found")
        return True

    queue = _read_queue(runtime_dir)
    if quoted_id is not None and any(
            e.get("quoted_id") == quoted_id
            and e.get("chat_id") == chat_id for e in queue):
        text = "45收到，这条已经记录过了，不重复记。"
        try:
            telegram.call("sendMessage", {
                "chat_id": chat_id, "text": text,
                "reply_to_message_id": message_id})
        except Exception as exc:
            log(f"record45 receipt failed: {exc}")
        log(f"record45: duplicate quoted_id={quoted_id}")
        return True

    now = datetime.datetime.now(CST)
    date = now.strftime("%Y-%m-%d")
    title, summary = _title_summary(body)

    with open(MD_PATH, "a", encoding="utf-8") as fh:
        fh.write(f"\n---\n\n## {title} · {date}\n\n"
                 f"要领：{summary}\n\n{body}\n")

    entry = {
        "ts": now.isoformat(),
        "channel": "telegram",
        "chat_id": chat_id,
        "message_id": message_id,
        "quoted_id": quoted_id,
        "source": source,
        "title": title,
        "date": date,
        "summary": summary,
        "body": body,
        "space_synced": False,
    }
    with open(_queue_path(runtime_dir), "a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry, ensure_ascii=False) + "\n")

    try:
        telegram.call("sendMessage", {
            "chat_id": chat_id,
            "text": f"45收到，已记录：「{title}」",
            "reply_to_message_id": message_id})
    except Exception as exc:
        log(f"record45 receipt failed: {exc}")
    log(f"record45: recorded title={title!r} source={source}")
    return True
