"""Tests for poller/phone_lookup_lane.py (owner-only number lookup)."""
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "poller"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "bin"))
import phone_lookup_lane  # noqa: E402
import telegram  # noqa: E402

OWNER = 111111111


def _payload(text, chat_type="private", chat_id=OWNER, mid=1):
    return {"kind": "message", "origin": "typed_text", "text": text,
            "message_id": mid, "chat_type": chat_type,
            "chat_id": chat_id}


class PhoneLookupCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = self._tmp.name
        self.handled = os.path.join(self.dir, "handled.txt")
        self.sends = []

        def fake_send(chat_id, text, reply_to=None, **kwargs):
            self.sends.append((chat_id, text))
            return [{"ok": True}]

        self._patch = mock.patch.object(telegram, "send_text", fake_send)
        self._patch.start()

    def tearDown(self):
        self._patch.stop()
        self._tmp.cleanup()

    def attempt(self, text, resolver=None, **kw):
        return phone_lookup_lane.attempt(
            self.dir, self.handled, OWNER, _payload(text, **kw),
            resolver=resolver, run_async=False)

    def test_normalize(self):
        self.assertEqual(
            phone_lookup_lane.normalize_phone("13800138000"),
            "+8613800138000")
        self.assertEqual(
            phone_lookup_lane.normalize_phone("+86 138-0013-8000"),
            "+8613800138000")
        self.assertEqual(
            phone_lookup_lane.normalize_phone("008613800138000"),
            "+8613800138000")
        self.assertIsNone(phone_lookup_lane.normalize_phone("12345"))
        self.assertIsNone(
            phone_lookup_lane.normalize_phone("13800138000 13900139000"))
        self.assertIsNone(phone_lookup_lane.normalize_phone("hello"))

    def test_not_ready_is_honest_and_masks_number(self):
        self.assertTrue(self.attempt("查账号 13800138000"))
        text = self.sends[-1][1]
        self.assertIn("还查不了", text)
        self.assertIn("api_id", text)
        self.assertNotIn("13800138000", text)
        self.assertIn("8000", text)

    def test_found_formats_name_and_username(self):
        def fake_resolver(runtime_dir, phone):
            self.assertEqual(phone, "+8613800138000")
            return {"status": "found", "user": {
                "id": 424242, "name": "阿明", "username": "aming",
                "bot": False, "premium": True}}

        self.assertTrue(self.attempt("查账号 +8613800138000",
                                     resolver=fake_resolver))
        text = self.sends[-1][1]
        self.assertIn("阿明", text)
        self.assertIn("@aming", text)
        self.assertIn("424242", text)
        self.assertNotIn("13800138000", text)

    def test_not_found_explains_privacy(self):
        self.assertTrue(self.attempt(
            "号码查账号 13800138000",
            resolver=lambda rd, p: {"status": "not_found"}))
        self.assertIn("查不到", self.sends[-1][1])
        self.assertIn("联系人", self.sends[-1][1])

    def test_group_refused(self):
        self.assertTrue(self.attempt(
            "查账号 13800138000", chat_type="supergroup",
            chat_id=-100999))
        self.assertIn("私聊", self.sends[-1][1])

    def test_bare_number_is_the_query(self):
        self.assertTrue(self.attempt(
            "13800138000",
            resolver=lambda rd, p: {"status": "not_found"}))
        self.assertIn("查不到", self.sends[-1][1])
        # A bare number in a group is normal chat, never intercepted.
        self.assertFalse(self.attempt(
            "13800138000", chat_type="supergroup", chat_id=-100999))

    def test_plain_chat_untouched(self):
        self.assertFalse(self.attempt("我手机号是13800138000"))
        self.assertFalse(self.attempt("查一下天气"))
        self.assertEqual(self.sends, [])

    def test_usage_and_bad_format(self):
        self.assertTrue(self.attempt("查账号"))
        self.assertIn("直接把号码发给我", self.sends[-1][1])
        self.assertTrue(self.attempt("查账号 abc", mid=2))
        self.assertIn("格式不对", self.sends[-1][1])


if __name__ == "__main__":
    unittest.main()
