"""Voice fast lane: owner voice -> transcribe -> Doubao reply -> TTS."""
import os
import re
import subprocess
import threading

import telegram
import voice_reply

HOME = os.path.expanduser("~")


def transcribe(file_id, message_id, runtime_dir):
    """Download a Telegram voice file and return its transcript."""
    dest = os.path.join(runtime_dir, "downloads",
                        f"voice-{message_id}.ogg")
    path, _n = telegram.download_file(file_id, dest)
    outdir = os.path.join(HOME, "workspace", "transcripts",
                          f"tg-{message_id}")
    subprocess.run(
        [f"{HOME}/workspace/transcribe-venv/bin/python",
         "/opt/muse/assets/audio/transcribe_chunks.py",
         "--input", path, "--model",
         f"{HOME}/workspace/models/whisper-small",
         "--output-dir", outdir, "--language", "zh"],
        capture_output=True, timeout=120)
    text = open(os.path.join(outdir, "transcript.txt"),
                encoding="utf-8").read()
    return re.sub(r"\[[^\]]*\]", "", text).strip()


def _run(chat_id, message_id, file_id, runtime_dir, log):
    try:
        text = transcribe(file_id, message_id, runtime_dir)
        if not text:
            telegram.send_text(chat_id, "这条语音我没听清，你再说一遍或打字给我。")
            return
        telegram.send_text(chat_id, f"听到了：{text}")
        import fast_lane
        settings = fast_lane.load_settings(
            runtime_dir, os.path.join(runtime_dir, "config.json"))
        outcome, reply, _ = fast_lane.provider_chat(
            fast_lane._small_system_prompt(settings["persona"]),
            [], text, settings["model_small"],
            api_base=settings["api_base"],
            connection=settings["connection"])
        if outcome != "answer" or not reply:
            reply = "嗯，我在听，你继续说。"
        telegram.send_text(chat_id, reply)
        voice_reply.speak_async(chat_id, reply, runtime_dir, log)
        log(f"voice lane ok {message_id}: {text[:40]}")
    except Exception as e:
        log(f"voice lane failed {message_id}: {e}")
        try:
            telegram.send_text(chat_id, "语音处理卡了一下，你打字发我也行。")
        except Exception:
            pass


def attempt(runtime_dir, handled_path, chat_id, payload, log=lambda t: None):
    file_id = payload.get("file_id")
    if payload.get("kind") != "voice" or not file_id:
        return False
    telegram.mark_handled(
        f"{chat_id}:{payload.get('message_id')}", handled_path)
    threading.Thread(
        target=_run,
        args=(chat_id, payload.get("message_id"), file_id,
              runtime_dir, log), daemon=True).start()
    log("voice lane claimed")
    return True
