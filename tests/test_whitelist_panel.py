"""Owner whitelist control center: buttons, in-place edits."""
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "poller"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "bin"))
import telegram  # noqa: E402
import whitelist_lane  # noqa: E402

OWNER = 111111111
GUEST = 222222222


class PanelCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = self._tmp.name
        self.handled = os.path.join(self.dir, "handled.txt")
        with open(os.path.join(self.dir, "whitelist.json"), "w") as fh:
            json.dump({"forward": True, "guests": [
                {"id": GUEST, "name": "阿明", "username": "aming",
                 "vision": True, "voice": False, "hq": False,
                 "added": 1798000000}]}, fh)
        self.calls = []
        self.texts = []

        def fake_call(method, params):
            self.calls.append((method, params))
            return {"ok": True, "result": True}

        self._patches = [
            mock.patch.object(telegram, "call", fake_call),
            mock.patch.object(
                telegram, "send_text",
                lambda chat_id, text, **k: self.texts.append(
                    (chat_id, text))),
            mock.patch.object(telegram, "mark_handled",
                              lambda *a, **k: None),
        ]
        for patch in self._patches:
            patch.start()

    def tearDown(self):
        for patch in reversed(self._patches):
            patch.stop()
        self._tmp.cleanup()

    def cmd(self, text):
        return whitelist_lane.owner_command(
            self.dir, self.handled, OWNER,
            {"kind": "message", "text": text, "message_id": 7},
            log=lambda t: None)

    def cb(self, data, mid=50):
        return whitelist_lane.owner_command(
            self.dir, self.handled, OWNER,
            {"kind": "callback", "data": data,
             "callback_query_id": "cb1", "message_id": mid},
            log=lambda t: None)

    def last_markup_buttons(self):
        for method, params in reversed(self.calls):
            if method in ("sendMessage", "editMessageText"):
                return [b for row in
                        params["reply_markup"]["inline_keyboard"]
                        for b in row]
        return []

    def test_whitelist_word_opens_panel_not_text_list(self):
        self.assertTrue(self.cmd("白名单"))
        methods = [m for m, _ in self.calls]
        self.assertIn("sendMessage", methods)
        datas = [b.get("callback_data")
                 for b in self.last_markup_buttons()]
        self.assertIn("wl:list", datas)
        self.assertIn("wl:invite", datas)
        self.assertIn("wl:forward", datas)
        self.assertIn("wl:blocked", datas)

    def test_list_then_guest_detail_in_place(self):
        self.cb("wl:list")
        datas = [b.get("callback_data")
                 for b in self.last_markup_buttons()]
        self.assertIn(f"wl:guest:{GUEST}", datas)
        self.calls.clear()
        self.cb(f"wl:guest:{GUEST}")
        # edited in place, not a new message
        self.assertEqual(self.calls[-1][0], "editMessageText")
        datas = [b.get("callback_data")
                 for b in self.last_markup_buttons()]
        for expected in (f"wl:vision:{GUEST}", f"wl:voice:{GUEST}",
                         f"wl:hq:{GUEST}", f"wl:allplus:{GUEST}",
                         f"wl:normal:{GUEST}",
                         f"wl:removeask:{GUEST}",
                         f"wl:blockask:{GUEST}", "wl:list",
                         "main:home"):
            self.assertIn(expected, datas)

    def test_toggle_voice_persists_and_refreshes_detail(self):
        self.cb(f"wl:voice:{GUEST}")
        guests = whitelist_lane.load_guests(self.dir)
        self.assertTrue(guests[0]["voice"])
        self.assertEqual(self.calls[-1][0], "editMessageText")
        self.cb(f"wl:normal:{GUEST}")
        guests = whitelist_lane.load_guests(self.dir)
        self.assertFalse(guests[0]["vision"])
        self.assertFalse(guests[0]["voice"])

    def test_remove_needs_confirm_then_back_to_list(self):
        self.cb(f"wl:removeask:{GUEST}")
        self.assertTrue(whitelist_lane.is_guest(self.dir, GUEST))
        self.cb(f"wl:remove:{GUEST}")
        self.assertFalse(whitelist_lane.is_guest(self.dir, GUEST))
        text = self.calls[-1][1]["text"]
        self.assertIn("客人名单", text)


if __name__ == "__main__":
    unittest.main()
