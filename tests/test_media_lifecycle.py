"""Zero-network unit tests for rich media uploads, receipts, ordered delivery & lifecycle notifiers."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from hermes_tg_kit import KitConfig
from hermes_tg_kit import lifecycle as htk_lifecycle
from hermes_tg_kit import media as htk_media


class TestMediaAndLifecycle(unittest.TestCase):
    def test_multipart_photo_receipt_and_ordered_abort(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            sd = Path(td)
            cfg = KitConfig(state_dir=sd)
            img1 = sd / "a.png"
            img2 = sd / "b.png"
            img1.write_bytes(b"\x89PNG\r\n\x1a\n111")
            img2.write_bytes(b"\x89PNG\r\n\x1a\n222")

            body, ctype = htk_media.build_multipart_body({"chat_id": "1"}, file_field="photo", file_name='bad"name.png', file_bytes=b"123")
            self.assertIn("multipart/form-data; boundary=", ctype)
            self.assertIn(b'filename="bad_name.png"', body)

            # Second photo fails -> send_photo_then_message MUST hard-abort without calling send_inline
            seq = [
                {"ok": True, "result": {"message_id": 101}},
                {"ok": False, "error": "timeout"},
            ]
            with mock.patch.object(htk_media, "_post_multipart", side_effect=seq), \
                 mock.patch("hermes_tg_kit.notify.send_inline") as m_msg:
                res = htk_media.send_photo_then_message(
                    cfg,
                    [(img1, "First"), (img2, "Second")],
                    "Approve?",
                    state_dir=sd,
                    bot_token="1:t",
                    chat_id="100",
                )
            self.assertFalse(res["ok"])
            self.assertFalse(res["message_sent"])
            self.assertEqual(res["photos_sent"], 1)
            m_msg.assert_not_called()

            # Receipt recorded for first delivered photo
            lines = (sd / "media_receipts.jsonl").read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(lines), 1)
            self.assertEqual(json.loads(lines[0])["message_id"], 101)

    def test_verify_media_delivered_requires_positive_message_id(self) -> None:
        self.assertEqual(htk_media.verify_media_delivered({"ok": True, "result": {"message_id": 42}}), (True, 42))
        self.assertEqual(htk_media.verify_media_delivered({"ok": True, "result": {}}), (False, None))
        self.assertEqual(htk_media.verify_media_delivered({"ok": False}), (False, None))

    def test_lifecycle_helpers_and_bare_post_suppression(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            cfg = KitConfig(state_dir=Path(td))
            with mock.patch.object(htk_lifecycle, "send_inline", return_value={"ok": True, "result": {"message_id": 1}}) as m_send:
                skipped = htk_lifecycle.send_preset_safe(cfg, "post", text="")
                self.assertTrue(skipped["skipped"])
                m_send.assert_not_called()

                htk_lifecycle.notify_started(cfg, "Batch", actor="w1", eta="~2m left")
                self.assertIn("▶️ Batch (w1) · ~2m left", m_send.call_args.args[1])

                htk_lifecycle.notify_in_flight(cfg, "Transfer")
                self.assertIn("DO NOT RESEND", m_send.call_args.args[1])

                htk_lifecycle.notify_failed(cfg, "Deploy", step="push", error_code="E500", reason="boom")
                self.assertIn("❌ Deploy (push · E500)", m_send.call_args.args[1])

    def test_banner_priority_order(self) -> None:
        hl, sev = htk_lifecycle.select_banner_headline(
            {
                "updates": {"headline": "Update ready", "severity": 1},
                "batch": {"headline": "Batch running", "severity": 1},
                "network": {"headline": "Network paused", "severity": 2},
            }
        )
        self.assertEqual(hl, "Network paused")
        self.assertEqual(sev, 2)


if __name__ == "__main__":
    unittest.main()
