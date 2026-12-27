"""Voice-mode replies for the Telegram bridge (owner request 2026-12-24).

Root cause this fixes: guide_lane used to intercept every short
message mentioning voice and synthesize one hard-coded template
sentence, ignoring what the owner actually said and never letting
the Doubao fast lane answer. Now voice is a MODE, not a template:

- Owner says 用语音回复 / 发语音 -> voice mode ON (persisted in
  runtime/voice_mode.json). Every fast-lane text reply is then
  ALSO spoken with Doubao TTS (甜美桃子2.0), reading the actual
  reply text, never a canned line.
- Owner says 不用语音 / 发文字 -> voice mode OFF.
- Owner says 用语音说<内容> -> one-off: speak exactly that content.

Quota guard: Doubao TTS free quota is finite (20,000 chars at
activation, postpaid after). Spoken text is capped; the full text
reply is always delivered first, so truncation loses nothing.
"""
import json
import os
import re
import subprocess
import threading
import time

import telegram

TTS = os.path.expanduser(
    "~/workspace/custom-connectors/custom.volcengine-doubao-voice"
    "/bin/doubao_tts.py")
SPEAKER = "zh_female_tianmeitaozi_uranus_bigtts"  # 小桃, owner main voice
MAX_SPOKEN_CHARS = 280
FISH_TTS = os.path.expanduser(
    "~/workspace/custom-connectors/custom.fish-audio/bin/fish_tts.py")
# Owner roster (2026-12-27): 小桃 is the main voice; "想听别的声音"
# cycles through these few, no need for more. 本体小红 = the two
# Fish 小红 voices; the rest ride Doubao/Fish models already owned.
VOICES = [
    {"name": "小桃", "engine": "doubao", "id": SPEAKER},
    {"name": "温柔少女小红", "engine": "fish",
     "id": "your_fish_voice_id_1"},
    {"name": "温柔甜美少女音红", "engine": "fish",
     "id": "your_fish_voice_id_2"},
    {"name": "备用女声", "engine": "fish",
     "id": "your_fish_voice_id_3"},
]


def _speaker_path(runtime_dir):
    return os.path.join(runtime_dir, "voice_speaker.json")


def current_voice(runtime_dir):
    try:
        with open(_speaker_path(runtime_dir), encoding="utf-8") as fh:
            idx = int(json.load(fh).get("index", 0))
    except Exception:
        idx = 0
    return VOICES[idx % len(VOICES)]


def set_voice(runtime_dir, index):
    os.makedirs(runtime_dir, exist_ok=True)
    tmp = _speaker_path(runtime_dir) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump({"index": index % len(VOICES)}, fh)
    os.replace(tmp, _speaker_path(runtime_dir))
    return VOICES[index % len(VOICES)]


def cycle_voice(runtime_dir):
    cur = current_voice(runtime_dir)
    return set_voice(runtime_dir, VOICES.index(cur) + 1)


def _state_path(runtime_dir):
    return os.path.join(runtime_dir, "voice_mode.json")


def is_enabled(runtime_dir):
    try:
        with open(_state_path(runtime_dir), encoding="utf-8") as fh:
            return bool(json.load(fh).get("enabled"))
    except Exception:
        return False


def set_enabled(runtime_dir, enabled):
    os.makedirs(runtime_dir, exist_ok=True)
    tmp = _state_path(runtime_dir) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump({"enabled": bool(enabled)}, fh)
    os.replace(tmp, _state_path(runtime_dir))
    return bool(enabled)


def _clean_for_speech(text):
    text = re.sub(r"^\s*[（(【\[]\s*语音[^）)】\]]*[）)】\]]\s*", "", text or "")
    text = re.sub(r"https?://\S+", "", text or "")
    text = re.sub(r"[*_`#>]+", "", text)
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) > MAX_SPOKEN_CHARS:
        text = text[:MAX_SPOKEN_CHARS].rstrip() + "。后面我打字发你了。"
    return text


def speak(chat_id, text, runtime_dir, log=lambda t: None):
    """Synthesize `text` (the actual reply) and send as voice."""
    spoken = _clean_for_speech(text)
    if not spoken:
        return False
    try:
        outbox = os.path.join(runtime_dir, "outbox")
        os.makedirs(outbox, exist_ok=True)
        stamp = f"{int(time.time() * 1000)}"
        mp3 = os.path.join(outbox, f"tg-voice-{stamp}.mp3")
        ogg = os.path.join(outbox, f"tg-voice-{stamp}.ogg")
        voice = current_voice(runtime_dir)
        if voice["engine"] == "fish":
            subprocess.run(
                ["python3", FISH_TTS, "--text", spoken,
                 "--reference-id", voice["id"],
                 "--model", "s2.1-pro-free", "--output", mp3],
                check=True, timeout=90, capture_output=True)
        else:
            subprocess.run(
                ["python3", TTS, "--text", spoken, "--speaker",
                 voice["id"], "--output", mp3],
                check=True, timeout=60, capture_output=True)
        subprocess.run(
            ["ffmpeg", "-y", "-i", mp3, "-c:a", "libopus", ogg],
            check=True, timeout=30, capture_output=True)
        telegram.call_multipart("sendVoice", {"chat_id": chat_id},
                                "voice", ogg, timeout=60)
        log(f"voice reply sent ({len(spoken)} chars)")
        return True
    except Exception as exc:  # noqa: BLE001 - text reply already sent
        log(f"voice reply failed: {exc}")
        try:
            telegram.send_text(chat_id, f"语音没合成出来：{exc}")
        except Exception:
            pass
        return False


def speak_async(chat_id, text, runtime_dir, log=lambda t: None):
    threading.Thread(target=speak, args=(chat_id, text, runtime_dir, log),
                     daemon=True).start()
