"""Tests for poller/group_lane.py (owner-approved group chat)."""
import os
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "poller"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "bin"))
import fast_lane  # noqa: E402
import group_lane  # noqa: E402
import parse_lane  # noqa: E402
import record45_lane  # noqa: E402
import voice_reply  # noqa: E402
import telegram  # noqa: E402
import whitelist_lane  # noqa: E402

OWNER = 111111111
GUEST = 222222222
GROUP = -100123456


def _update(mid, uid, text=None, chat_id=GROUP, **msg_extra):
    msg = {"message_id": mid, "date": int(time.time()),
           "from": {"id": uid, "first_name": "主人" if uid == OWNER else "阿明"},
           "chat": {"id": chat_id, "type": "supergroup", "title": "朋友群"}}
    if text is not None:
        msg["text"] = text
    msg.update(msg_extra)
    return {"update_id": mid, "message": msg}


class GroupLaneCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = self._tmp.name
        self.handled = os.path.join(self.dir, "handled.txt")
        self.sends = []
        self.provider_calls = []

        def fake_send(chat_id, text, reply_to=None, **kwargs):
            self.sends.append((chat_id, text, reply_to,
                               kwargs.get("markup")))
            return [{"ok": True}]

        def fake_provider(persona, context, user_text, model, **kwargs):
            self.provider_calls.append((persona, list(context), user_text))
            return "answer", "接住啦：" + user_text, 200

        self._patches = [
            mock.patch.object(telegram, "send_text", fake_send),
            mock.patch.object(telegram, "call",
                              lambda *a, **k: {"ok": True, "result": True}),
            mock.patch.object(fast_lane, "load_settings", lambda runtime_dir: {
                "model_small": "m", "api_base": "https://example.invalid",
                "connection": "custom.test"}),
            mock.patch.object(fast_lane, "provider_chat", fake_provider),
            mock.patch.object(whitelist_lane, "blocked_ids", lambda rd: []),
            mock.patch.object(whitelist_lane, "load_guests",
                              lambda rd: [{"id": GUEST}]),
            mock.patch.object(whitelist_lane, "load_passcodes",
                              lambda rd: ("secret-pass", "top-pass")),
        ]
        for patch in self._patches:
            patch.start()

    def tearDown(self):
        for q in list(group_lane._queues.values()):
            q.put(None)
        for q in list(group_lane._queues.values()):
            q.join()
        group_lane._queues.clear()
        group_lane._workers.clear()
        group_lane._fallback_notice_at.clear()
        for patch in reversed(self._patches):
            patch.stop()
        self._tmp.cleanup()

    def handle(self, update):
        return group_lane.handle_update(
            update, OWNER, self.dir, self.handled, log=lambda text: None)

    def wait_idle(self, chat_id=GROUP):
        q = group_lane._queues.get(chat_id)
        if q is not None:
            q.join()

    def enable(self):
        self.assertTrue(self.handle(_update(1, OWNER, "开启群聊")))
        self.sends.clear()

    def test_owner_enable_then_every_human_text_replies_with_context(self):
        self.enable()
        self.handle(_update(2, GUEST, "今天天气不错"))
        self.handle(_update(3, OWNER, "是啊出去走走"))
        self.wait_idle()
        self.assertEqual(len(self.provider_calls), 2)
        self.assertEqual(self.provider_calls[0][2], "阿明：今天天气不错")
        self.assertEqual(len(self.provider_calls[1][1]), 2)
        self.assertEqual([s[2] for s in self.sends], [2, 3])

    def test_disabled_group_and_non_owner_enable_are_ignored(self):
        self.handle(_update(1, GUEST, "开启群聊"))
        self.handle(_update(2, GUEST, "有人吗"))
        self.wait_idle()
        self.assertEqual(self.provider_calls, [])
        self.assertEqual(self.sends, [])

    def test_owner_adding_bot_auto_enables(self):
        update = _update(1, OWNER, new_chat_members=[
            {"id": group_lane.BOT_ID, "username": group_lane.BOT_USERNAME,
             "is_bot": True}])
        self.handle(update)
        self.assertTrue(group_lane._is_enabled(self.dir, GROUP))
        self.assertIn("启动哪种模式", self.sends[0][1])
        buttons = [b["callback_data"] for row in
                   self.sends[0][3]["inline_keyboard"] for b in row]
        self.assertEqual(buttons, ["gmode:chat", "gmode:parse",
                                   "gmode:both"])

    def test_owner_mention_or_callout_auto_enables_existing_group(self):
        self.handle(_update(1, OWNER, f"@{group_lane.BOT_USERNAME}"))
        self.assertTrue(group_lane._is_enabled(self.dir, GROUP))
        self.assertIn("启动哪种模式", self.sends[0][1])
        self.handle(_update(2, GUEST, "真的每句都回吗"))
        self.wait_idle()
        self.assertEqual(len(self.provider_calls), 1)

    def test_owner_callout_words_enable(self):
        self.handle(_update(1, OWNER, "出来聊天"))
        self.assertTrue(group_lane._is_enabled(self.dir, GROUP))

    def test_owner_first_sentence_auto_enables_and_is_answered(self):
        self.handle(_update(1, OWNER, "大家都在聊啥"))
        self.wait_idle()
        self.assertTrue(group_lane._is_enabled(self.dir, GROUP))
        self.assertEqual(len(self.provider_calls), 1)
        self.assertIn("启动哪种模式", self.sends[0][1])
        self.assertIn("大家都在聊啥", self.sends[1][1])

    def test_owner_closed_group_stays_closed(self):
        self.enable()
        self.handle(_update(2, OWNER, "关闭群聊"))
        self.sends.clear()
        self.handle(_update(3, OWNER, "普通一句话"))
        self.wait_idle()
        self.assertFalse(group_lane._is_enabled(self.dir, GROUP))
        self.assertEqual(self.provider_calls, [])

    def _callback(self, uid, data, mid=99):
        return {"update_id": mid, "callback_query": {
            "id": "cb%d" % mid, "from": {"id": uid}, "data": data,
            "message": {"message_id": 50,
                        "chat": {"id": GROUP, "type": "supergroup",
                                 "title": "朋友群"}}}}

    def test_mode_buttons_owner_only_and_parse_mode_silent(self):
        self.enable()
        self.handle(self._callback(GUEST, "gmode:parse", 90))
        self.assertEqual(group_lane._get_mode(self.dir, GROUP), "both")
        self.handle(self._callback(OWNER, "gmode:parse", 91))
        self.assertEqual(group_lane._get_mode(self.dir, GROUP), "parse")
        self.sends.clear()
        self.handle(_update(2, GUEST, "普通聊天一句"))
        self.wait_idle()
        self.assertEqual(self.provider_calls, [])
        self.assertEqual(self.sends, [])

    def test_chat_mode_link_goes_to_chat_not_parse(self):
        self.enable()
        self.handle(self._callback(OWNER, "gmode:chat", 92))
        with mock.patch.object(parse_lane, "attempt") as attempt:
            self.handle(_update(
                2, GUEST, "https://www.douyin.com/video/123456"))
            self.wait_idle()
        attempt.assert_not_called()
        self.assertEqual(len(self.provider_calls), 1)

    def test_both_mode_link_parses_and_text_chats(self):
        self.enable()
        self.handle(self._callback(OWNER, "gmode:both", 93))
        with mock.patch.object(parse_lane, "attempt",
                               return_value=True) as attempt:
            self.handle(_update(
                2, GUEST, "https://www.douyin.com/video/123456"))
        attempt.assert_called_once()
        self.handle(_update(3, GUEST, "聊一句"))
        self.wait_idle()
        self.assertEqual(len(self.provider_calls), 1)

    def test_mode_word_reopens_picker(self):
        self.enable()
        self.handle(_update(2, OWNER, "群聊模式"))
        self.assertIn("模式", self.sends[-1][1])
        self.assertIsNotNone(self.sends[-1][3])

    def test_owner_45_in_group_records_last_answer(self):
        self.enable()
        self.handle(_update(2, GUEST, "夸一句"))
        self.wait_idle()
        md = os.path.join(self.dir, "record.md")
        with mock.patch.object(record45_lane, "MD_PATH", md), \
                mock.patch.dict(os.environ, {
                    "RECORD45_QUEUE": os.path.join(self.dir, "q.jsonl")}):
            self.handle(_update(3, OWNER, "45"))
            self.handle(_update(4, OWNER, "45"))
        # recorded once, second is duplicate receipt, no provider chat
        self.assertEqual(len(self.provider_calls), 1)
        self.assertIn("45收到，已记录", self.sends[-2][1])
        self.assertIn("已经记录过了", self.sends[-1][1])
        self.assertIn("接住啦", open(md, encoding="utf-8").read())

    def test_owner_voice_mode_in_group(self):
        self.enable()
        self.handle(_update(2, GUEST, "夸一句"))
        self.wait_idle()
        spoken = []
        with mock.patch.object(
                voice_reply, "speak_async",
                lambda chat_id, text, runtime_dir, log=None:
                spoken.append(text)):
            self.handle(_update(3, OWNER, "小红请发语音"))
            # speaks last answer immediately
            self.assertEqual(len(spoken), 1)
            self.assertIn("语音模式开了", self.sends[-1][1])
            self.handle(_update(4, GUEST, "再夸一句"))
            self.wait_idle()
            # chat reply also spoken while mode on
            self.assertEqual(len(spoken), 2)
            self.handle(_update(5, OWNER, "不用语音"))
            self.handle(_update(6, GUEST, "还夸"))
            self.wait_idle()
            self.assertEqual(len(spoken), 2)

    def test_bots_other_commands_hq_and_passcode_do_not_chat(self):
        self.enable()
        bot_msg = _update(2, 333, "机器人说话")
        bot_msg["message"]["from"]["is_bot"] = True
        self.handle(bot_msg)
        self.handle(_update(3, GUEST, "/weather@other_bot 北京"))
        self.handle(_update(4, GUEST, "发回总部：秘密"))
        self.handle(_update(5, GUEST, "secret-pass"))
        self.wait_idle()
        self.assertEqual(self.provider_calls, [])
        self.assertEqual(len(self.sends), 2)
        self.assertNotIn("secret-pass", " ".join(s[1] for s in self.sends))

    def test_group_link_uses_parse_lane(self):
        self.enable()
        with mock.patch.object(parse_lane, "attempt", return_value=True) as attempt:
            self.handle(_update(2, GUEST, "https://v.douyin.com/abc/"))
        attempt.assert_called_once()
        self.assertEqual(attempt.call_args.args[2], GROUP)
        self.assertEqual(attempt.call_args.args[3]["chat_type"], "supergroup")
        self.assertEqual(self.provider_calls, [])

    def test_duplicate_message_replies_once(self):
        self.enable()
        self.handle(_update(2, GUEST, "同一句"))
        self.handle(_update(2, GUEST, "同一句"))
        self.wait_idle()
        self.assertEqual(len(self.provider_calls), 1)

    def test_daily_user_quota(self):
        self.enable()
        with mock.patch.object(group_lane, "USER_DAILY_LIMIT", 1):
            self.handle(_update(2, GUEST, "第一句"))
            self.handle(_update(3, GUEST, "第二句"))
            self.wait_idle()
        self.assertEqual(len(self.provider_calls), 1)
        self.assertTrue(any("今天聊得够多" in s[1] for s in self.sends))

    def test_group_audio_callback_uses_parse_lane(self):
        self.enable()
        update = {"update_id": 9, "callback_query": {
            "id": "cb1", "from": {"id": GUEST}, "data": "paudio:123",
            "message": {"message_id": 8,
                        "chat": {"id": GROUP, "type": "supergroup"}}}}
        with mock.patch.object(parse_lane, "attempt", return_value=True) as attempt:
            self.assertTrue(self.handle(update))
        attempt.assert_called_once()
        self.assertEqual(attempt.call_args.args[2], GROUP)


if __name__ == "__main__":
    unittest.main()
