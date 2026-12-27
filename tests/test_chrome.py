"""Zero-network unit tests for bot chrome, reply keyboards, snooze submenus & pill keepalive."""

from __future__ import annotations

import asyncio
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from hermes_tg_kit import KitConfig
from hermes_tg_kit import chrome as htk_chrome


class TestChromeAndUX(unittest.TestCase):
    def test_commands_and_menu_button(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            cfg = KitConfig(state_dir=Path(td))
            with mock.patch.object(htk_chrome, "_tg_call", return_value={"ok": True}) as m_tg:
                r1 = htk_chrome.setup_commands(cfg, [("/Status", "Show live status"), ("help", "Show help")])
                self.assertTrue(r1["ok"])
                payload = m_tg.call_args.args[2]
                self.assertEqual(payload["commands"][0]["command"], "status")
                r2 = htk_chrome.setup_menu_button(cfg, chat_id="123")
                self.assertTrue(r2["ok"])
                self.assertEqual(m_tg.call_args.args[2]["menu_button"]["type"], "commands")

    def test_reply_keyboard_snooze_and_helpers(self) -> None:
        kb = htk_chrome.build_reply_keyboard([["Status", "Jobs"]], input_field_placeholder="Tap an option")
        self.assertTrue(kb["is_persistent"])
        self.assertEqual(kb["input_field_placeholder"], "Tap an option")
        self.assertEqual(htk_chrome.remove_keyboard_markup(), {"remove_keyboard": True})

        snooze = htk_chrome.build_snooze_rows("rci", "p42", back_callback="rci:view:p42")
        flat = [b["callback_data"] for r in snooze for b in r]
        self.assertIn("rci:snooze:p42:24", flat)
        self.assertIn("rci:snooze:p42:168", flat)
        self.assertIn("rci:view:p42", flat)

        self.assertEqual(htk_chrome.strip_tap_prompt("Summary\nTap ✅ Approve below:"), "Summary")
        self.assertTrue(htk_chrome.matches_configured_bot("@MyBot", "mybot"))
        self.assertFalse(htk_chrome.matches_configured_bot("OtherBot", "mybot"))
        self.assertTrue(htk_chrome.is_retryable_confirm_error("ERR", "HTTP 503 temporarily unavailable"))
        self.assertFalse(htk_chrome.is_retryable_confirm_error("BROADCAST", "HTTP 503", non_retryable_codes=("BROADCAST",)))

    def test_draft_pill_keepalive_and_finalize(self) -> None:
        class FakeBot:
            def __init__(self) -> None:
                self.drafts = 0
                self.actions = 0
                self.sent = []

            async def send_message_draft(self, **kwargs) -> None:
                self.drafts += 1

            async def send_chat_action(self, **kwargs) -> None:
                self.actions += 1

            async def send_message(self, **kwargs) -> None:
                self.sent.append(kwargs["text"])

        status_msg = mock.AsyncMock()
        bot = FakeBot()

        async def _run() -> int:
            val = await htk_chrome.run_with_draft_pill_keepalive(bot, 123, "Working...", lambda x: x * 2, 21, interval_s=1.0)
            await htk_chrome.finalize_pill_card(bot, 123, status_msg, "Done!")
            return val

        self.assertEqual(asyncio.run(_run()), 42)
        self.assertGreaterEqual(bot.drafts, 1)
        self.assertGreaterEqual(bot.actions, 1)
        self.assertEqual(bot.sent, ["Done!"])
        status_msg.delete.assert_awaited_once()


if __name__ == "__main__":
    unittest.main()
