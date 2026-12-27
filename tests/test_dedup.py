"""Zero-network unit tests for alert deduplication and throttling."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from hermes_tg_kit import KitConfig
from hermes_tg_kit import dedup as htk_dedup


class TestDedup(unittest.TestCase):
    def test_jitter_normalization_matches_identical_alerts(self) -> None:
        a = "Node down at 2026-12-26T10:15:32Z cid=abcdef123456 ip=10.0.0.5 ping=12.4ms ram=512MB load: 0.12, 0.20, 0.30"
        b = "Node down at 2026-12-27T22:45:01Z cid=112233445566 ip=192.168.1.9 ping=99.1ms ram=640MB load: 1.50, 0.80, 0.40"
        self.assertEqual(htk_dedup.compute_fingerprint(a), htk_dedup.compute_fingerprint(b))

    def test_cooldown_rate_limit_force_and_suppressed_note(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            sd = Path(td)
            cfg = KitConfig(state_dir=sd)
            sent_texts = []

            def fake_send(_cfg, text, **kwargs):
                sent_texts.append(text)
                return {"ok": True, "result": {"message_id": len(sent_texts)}}

            with mock.patch.object(htk_dedup, "send_inline", side_effect=fake_send):
                r1 = htk_dedup.send_deduped(cfg, "API degraded", cooldown_s=300, rate_limit_s=15, state_dir=sd, now=1000.0)
                self.assertTrue(r1["delivered"])

                # Same alert inside cooldown -> suppressed
                r2 = htk_dedup.send_deduped(cfg, "API degraded", cooldown_s=300, rate_limit_s=15, state_dir=sd, now=1010.0)
                self.assertTrue(r2["suppressed"])
                self.assertEqual(r2["reason"], "cooldown")

                r3 = htk_dedup.send_deduped(cfg, "API degraded", cooldown_s=300, rate_limit_s=15, state_dir=sd, now=1050.0)
                self.assertTrue(r3["suppressed"])

                # Different alert inside global burst gap -> rate-limited
                r4 = htk_dedup.send_deduped(cfg, "Disk almost full", cooldown_s=300, rate_limit_s=15, state_dir=sd, now=1005.0)
                self.assertTrue(r4["suppressed"])
                self.assertEqual(r4["reason"], "rate_limit")

                # Force bypasses both
                r5 = htk_dedup.send_deduped(cfg, "Disk almost full", force=True, cooldown_s=300, rate_limit_s=15, state_dir=sd, now=1006.0)
                self.assertTrue(r5["delivered"])

                # After cooldown expires, appends suppressed count summary
                r6 = htk_dedup.send_deduped(cfg, "API degraded", cooldown_s=300, rate_limit_s=15, state_dir=sd, now=1400.0)
                self.assertTrue(r6["delivered"])
                self.assertEqual(r6["suppressed_prior"], 2)
                self.assertIn("2 duplicate status updates suppressed", sent_texts[-1])

            st = htk_dedup.dedup_status(cfg, state_dir=sd)
            self.assertEqual(st["total_sent"], 3)
            self.assertEqual(st["total_suppressed"], 3)
            htk_dedup.reset_dedup(cfg, state_dir=sd)
            self.assertEqual(htk_dedup.dedup_status(cfg, state_dir=sd)["total_sent"], 0)


if __name__ == "__main__":
    unittest.main()
