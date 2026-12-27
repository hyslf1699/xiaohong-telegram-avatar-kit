"""Shared Bailian dual-brain + vision core (Telegram and WeChat lanes).

Owner request 2026-12-24: 先接百炼双脑+看图 (Telegram), then
微信的那个小红也要升级 (WeChat). Both lanes share this logic so the
triggers, prompts and models stay identical across channels.

- Debate: Doubao （思考组） first opinion, Bailian qwen4-max （答辩组，
  enable_thinking off, ~3s measured) critiques and verdicts.
  GLM-5.4 is not used: thinking cannot be disabled (API restricts
  enable_thinking=True) and one sentence took 57s in testing.
- Vision: qwen3-vl-plus describes / OCRs / answers about a photo
  (~3s measured).
Free-quota guard: Bailian 用完即停 is on; max_tokens capped.
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "bin"))
sys.path.insert(0, os.path.expanduser(
    "~/workspace/custom-connectors/custom.aliyun-bailian/bin"))

try:
    import bailian_chat
except Exception:  # noqa: BLE001 - core unavailable, lanes fall through
    bailian_chat = None

DEBATE_MODEL = "qwen4-max"
VISION_MODEL = "qwen3-vl-plus"
# DeepSeek via Volcengine Ark free quota (activated 2026-12-25,
# Safe Experience gate). Verdict fallback while Bailian is in arrears.
DEEPSEEK_MODEL = "deepseek-v4-1-flash-economy-261214"
ARK_HELPER = os.path.expanduser(
    "~/workspace/custom-connectors/custom.volcengine-ark/bin/ark_chat.py")
DEBATE_TRIGGERS = ("认真想", "双脑", "帮我判断", "值不值得",
                   "挑毛病", "答辩一下", "辩论一下",
                   "问DeepSeek", "问deepseek")
EDIT_WORDS = ("修图", "改图", "p图", "P图", "换脸", "去掉", "去除",
              "加上", "换成", "生成一张", "画一张", "做成视频",
              "动起来", "比手势", "换衣服", "换背景")
TG_RUNTIME = os.path.expanduser("~/workspace/muse-telegram-bridge/runtime")
HQ_INBOX = os.path.expanduser("~/workspace/hq-inbox.jsonl")
HQ_TRIGGER = "发回总部"


def parse_hq(text):
    """「发回总部：内容」-> 内容；无触发词 -> None；只有触发词 -> ''。"""
    if not text or HQ_TRIGGER not in text:
        return None
    after = text.split(HQ_TRIGGER, 1)[1].strip()
    return after.lstrip("：:，,。 ").strip()


def hq_record(channel, content, message_id=None):
    """Append to the HQ inbox (watched by the hq-inbox hook)."""
    import datetime
    import json
    entry = {"ts": datetime.datetime.now().astimezone().isoformat(),
             "channel": channel, "content": content,
             "message_id": str(message_id or "")}
    with open(HQ_INBOX, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
    return entry


def is_debate_text(text):
    return bool(text) and any(t in text for t in DEBATE_TRIGGERS)


def is_edit_text(text):
    return bool(text) and any(w in text for w in EDIT_WORDS)


def deepseek_chat(prompt, log=lambda t: None):
    """One DeepSeek verdict call via the Ark helper; text or None."""
    import json
    import subprocess
    try:
        proc = subprocess.run(
            ["python3", ARK_HELPER, "--model", DEEPSEEK_MODEL,
             "--max-tokens", "500", prompt],
            capture_output=True, text=True, timeout=90)
        result = json.loads(proc.stdout.strip().splitlines()[-1])
        if result.get("content"):
            return result["content"].strip()
        log(f"deepseek debate failed: {str(result)[:200]}")
    except Exception as exc:  # noqa: BLE001
        log(f"deepseek debate failed: {exc}")
    return None


def debate_reply(text, log=lambda t: None):
    """Return the dual-brain verdict text, or None if all brains fail."""
    started = time.time()
    opinion = None
    try:
        import fast_lane
        settings = fast_lane.load_settings(
            TG_RUNTIME, os.path.join(TG_RUNTIME, "config.json"))
        outcome, reply, _ = fast_lane.provider_chat(
            "你是小红的思考组。针对用户的问题给初步判断，"
            "150字以内，直接给结论和理由，不要寒暄，"
            "不要提模型和通道。",
            [], text, settings["model_small"],
            api_base=settings["api_base"],
            connection=settings["connection"])
        if outcome == "answer" and reply:
            opinion = reply.strip()
    except Exception as exc:  # noqa: BLE001
        log(f"bailian debate doubao failed: {exc}")
    prompt = (
        "你是小红的答辩组，负责挑毛病并给最终判断。"
        "用户问题：%s\n思考组的初步判断：%s\n"
        "请输出三段，每段一行：\n结论：...\n为什么：...\n"
        "风险/下一步：...\n总共250字以内，中文，短句直接，"
        "像朋友说话。初步判断有问题就直说并纠正；"
        "不要提模型名、通道、答辩组这些内部词。"
        % (text, opinion or "（思考组没接上，你独立判断）"))
    # Owner 2026-12-25: DeepSeek is the primary debate brain,
    # Bailian qwen4-max is the fallback.
    verdict = deepseek_chat(prompt, log=log)
    if verdict:
        return (verdict
                + f"\n（双脑用时{time.time() - started:.0f}秒）")
    if bailian_chat is not None:
        result = bailian_chat.chat(
            DEBATE_MODEL, prompt, max_tokens=500,
            extra={"enable_thinking": False})
        if result.get("ok") and result.get("text"):
            return (result["text"].strip()
                    + f"\n（双脑用时{time.time() - started:.0f}秒）")
        log(f"bailian debate bailian failed: {result.get('status')} "
            f"{str(result.get('error'))[:200]}")
    if opinion:
        return opinion + "\n（答辩组这次没接上，先给你思考组的判断）"
    return None


def vision_reply(image_path, caption="", log=lambda t: None):
    """Return the vision answer text, or None on failure."""
    if bailian_chat is None or not image_path:
        return None
    if caption:
        prompt = ("用户发来这张图并问：%s\n用中文简短回答，"
                  "只说图里能确认的，不猜。图上有文字就提取出来。"
                  % caption)
    else:
        prompt = ("用中文简短说清这张图：主要内容是什么、"
                  "图上有文字就提取出来、有没有值得注意的点。"
                  "只说能确认的，不猜人物身份。150字以内。")
    result = bailian_chat.chat(
        VISION_MODEL, prompt, image_path=image_path, max_tokens=500,
        extra={"enable_thinking": False})
    if result.get("ok") and result.get("text"):
        return result["text"].strip()
    log(f"bailian vision failed: {result.get('status')} "
        f"{str(result.get('error'))[:200]}")
    return None
