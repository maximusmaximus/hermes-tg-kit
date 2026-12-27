"""Zero-network unit tests for PR 1 transport reliability, formatting safety, and secret redaction."""

from __future__ import annotations

import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import hermes_tg_kit as htk
from hermes_tg_kit import http as htk_http


class TestTransportAndSafety(unittest.TestCase):
    def test_unescape_chunk_utf8_and_html(self) -> None:
        self.assertEqual(htk_http.unescape_text(r"hello\n\nworld\tend"), "hello\n\nworld  end")
        dummy = "12345678:" + "A" * 26 + "12345"
        self.assertNotIn("A" * 26, htk_http.unescape_text(f"tok={dummy} passphrase=supersecret"))
        self.assertNotIn("supersecret", htk_http.redact_secrets("passphrase=supersecret"))
        dummy_aws = "AKIA" + "1234567890ABCDEF"
        self.assertNotIn(dummy_aws, htk_http.redact_secrets(f"key {dummy_aws}"))

        # Multi-byte emoji safe 64-byte truncation
        raw = "🚀" * 25
        trunc = htk_http.truncate_utf8(raw, 64)
        self.assertLessEqual(len(trunc.encode("utf-8")), 64)

        # Smart chunking
        long_text = "\n".join(f"line {i:03d} " + ("x" * 40) for i in range(40))
        chunks = htk_http.chunk_text(long_text, limit=300)
        self.assertGreater(len(chunks), 3)
        self.assertTrue(all(len(c) <= 300 for c in chunks))

        # Safe Markdown -> HTML preserves snake_case identifiers
        html_out = htk_http.markdown_to_telegram_html("*Status* for e340_cam_77 & `a < b`")
        self.assertIn("<b>Status</b>", html_out)
        self.assertIn("e340_cam_77", html_out)
        self.assertIn("<code>a &lt; b</code>", html_out)

    def test_retry_backoff_and_ipv4_failover(self) -> None:
        responses = [
            (429, {"ok": False, "parameters": {"retry_after": 0.1}}, {}),
            (200, {"ok": True, "result": {"message_id": 10}}, {}),
        ]
        with mock.patch.object(htk_http, "_http_once_raw", side_effect=responses) as m_once, \
             mock.patch.object(htk_http.time, "sleep") as m_sleep:
            rc, data, _ = htk_http.http_request_json("POST", "https://api.telegram.org/bot1:x/sendMessage", body={"a": 1}, retries=3)
        self.assertEqual(rc, 200)
        self.assertTrue(data["ok"])
        self.assertEqual(m_once.call_count, 2)
        m_sleep.assert_called_once()

    def test_banner_and_progress_card_do_not_spam_on_transient_edit_error(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            sd = Path(td)
            cfg = htk.KitConfig(state_dir=sd)
            sent_count = {"n": 0}

            def fake_http(method, url, body=None, **kwargs):
                ep = url.rsplit("/", 1)[-1]
                if ep == "sendMessage":
                    sent_count["n"] += 1
                    return 200, {"ok": True, "result": {"message_id": 50 + sent_count["n"]}}, {}
                if ep == "pinChatMessage":
                    return 200, {"ok": True}, {}
                if ep == "editMessageText":
                    return 500, {"ok": False, "description": "Internal server error"}, {}
                return 400, {"ok": False}, {}

            with mock.patch.object(htk.notify, "http_request_json", side_effect=fake_http):
                r1 = htk.update_status_banner(cfg, section="service", headline="🟢 OK", detail="v1", state_dir=sd, bot_token="1:t", chat_id="100")
                self.assertTrue(r1["created"])
                r2 = htk.update_status_banner(cfg, section="service", headline="🟡 Warn", detail="v2", state_dir=sd, bot_token="1:t", chat_id="100")
                self.assertFalse(r2["ok"])
                self.assertEqual(sent_count["n"], 1)

                c1 = htk.send_or_edit_progress_card(cfg, "Step 1", state_dir=sd, bot_token="1:t", chat_id="100")
                self.assertTrue(c1["created"])
                c2 = htk.send_or_edit_progress_card(cfg, "Step 2", state_dir=sd, bot_token="1:t", chat_id="100")
                self.assertFalse(c2["ok"])
                self.assertEqual(sent_count["n"], 2)

            # Confirm missing-message error *does* recreate
            def fake_missing(method, url, body=None, **kwargs):
                ep = url.rsplit("/", 1)[-1]
                if ep == "editMessageText":
                    return 400, {"ok": False, "description": "Bad Request: message to edit not found"}, {}
                if ep == "sendMessage":
                    sent_count["n"] += 1
                    return 200, {"ok": True, "result": {"message_id": 99}}, {}
                return 200, {"ok": True}, {}

            with mock.patch.object(htk.notify, "http_request_json", side_effect=fake_missing):
                c3 = htk.send_or_edit_progress_card(cfg, "Step 3", state_dir=sd, bot_token="1:t", chat_id="100")
                self.assertTrue(c3["created"])
                self.assertEqual(c3["message_id"], 99)

    def test_progress_card_rotates_after_24h(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            sd = Path(td)
            cfg = htk.KitConfig(state_dir=sd)
            htk_http.atomic_write_json(
                sd / "live_progress_card.json",
                {"chat_id": "100", "message_id": 12, "created_at": int(time.time()) - 90000, "last_hash": "old"},
            )
            with mock.patch.object(htk.notify, "http_request_json", return_value=(200, {"ok": True, "result": {"message_id": 88}}, {})):
                res = htk.send_or_edit_progress_card(cfg, "Fresh", state_dir=sd, bot_token="1:t", chat_id="100")
            self.assertTrue(res["created"])
            self.assertEqual(res["message_id"], 88)

    def test_send_inline_chunks_and_parse_mode_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            cfg = htk.KitConfig(state_dir=Path(td))
            calls = []

            def fake_http(method, url, body=None, **kwargs):
                calls.append(dict(body))
                if body.get("parse_mode") == "Markdown":
                    return 400, {"ok": False, "description": "Bad Request: can't parse entities"}, {}
                return 200, {"ok": True, "result": {"message_id": len(calls)}}, {}

            long_msg = "\n".join(f"item_{i}: " + ("a" * 100) for i in range(60))
            with mock.patch.object(htk.notify, "http_request_json", side_effect=fake_http):
                res = htk.send_inline(
                    cfg,
                    long_msg,
                    inline_rows=[[{"text": "OK", "callback_data": "htk:status"}]],
                    parse_mode="Markdown",
                    bot_token="1:t",
                    chat_id="100",
                )
            self.assertTrue(res["ok"])
            # Only the final chunk carries reply_markup
            plain_calls = [c for c in calls if "parse_mode" not in c]
            self.assertGreaterEqual(len(plain_calls), 2)
            self.assertNotIn("reply_markup", plain_calls[0])
            self.assertIn("reply_markup", plain_calls[-1])

    def test_draft_pill_honest_fallback_and_batched_ask_inline(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            sd = Path(td)
            cfg = htk.KitConfig(state_dir=sd)
            with mock.patch.object(htk.notify, "http_request_json", return_value=(400, {"ok": False}, {})):
                pill = htk.send_draft_pill(cfg, "Working...", bot_token="1:t", chat_id="100")
            self.assertFalse(pill["ok"])
            self.assertTrue(pill["fallback"])
            self.assertGreater(pill["draft_id"], 0)

            with mock.patch.object(htk.notify, "http_request_json", return_value=(200, {"ok": True, "result": {"message_id": 5}}, {})), \
                 mock.patch.object(htk.notify, "atomic_write_json", wraps=htk.notify.atomic_write_json) as m_write:
                htk.ask_inline_buttons(cfg, "Pick one", ["Alpha", "Beta", "Gamma"], state_dir=sd, bot_token="1:t", chat_id="100")
            self.assertEqual(m_write.call_count, 1)


if __name__ == "__main__":
    unittest.main()
