"""Zero-network unit tests for security hardening guards, min-age checks, and secret scanning."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import hermes_tg_kit as htk
from hermes_tg_kit import guards as htk_guards
import secret_scan


class TestSecurityHardening(unittest.TestCase):
    def test_ensure_within_dir_blocks_traversal(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            base = Path(td) / "scripts"
            base.mkdir()
            ok_file = base / "worker.py"
            ok_file.write_text("# ok\n", encoding="utf-8")
            self.assertTrue(htk_guards.ensure_within_dir(base, ok_file))
            self.assertFalse(htk_guards.ensure_within_dir(base, base))
            self.assertFalse(htk_guards.ensure_within_dir(base, base / ".." / "evil.py"))

    def test_atomic_rename_pop_and_min_age_guard(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            sd = Path(td)
            cfg = htk.KitConfig(state_dir=sd, allowed_staged_scripts=("worker.py",), token_prefix="sec1_")
            binding = htk.canonical_binding(op="send", actor="a", target="b", amount="10")
            minted = htk.mint_token(cfg, binding, summary="Send 10", state_dir=sd)
            tok = minted["confirm_token"]

            # Immediate confirmation rejected when min_age_s > 0 (without consuming token)
            ok_fast, code_fast, _ = htk.verify_and_consume(cfg, tok, binding, min_age_s=10, state_dir=sd)
            self.assertFalse(ok_fast)
            self.assertEqual(code_fast, "CONFIRM_TOO_FAST")

            # Once min_age_s=0, token consumes exactly once
            ok_ok, _, _ = htk.verify_and_consume(cfg, tok, binding, min_age_s=0, state_dir=sd)
            self.assertTrue(ok_ok)

            # Atomic rename-pop consumes staged action exactly once
            htk.stage_pending_action(cfg, token=tok, script="worker.py", argv=["run"], summary="x", state_dir=sd)
            items = htk.list_pending_actions(cfg, state_dir=sd)
            aid = items[0]["action_id"]
            first = htk.pop_pending_action(cfg, aid, state_dir=sd)
            second = htk.pop_pending_action(cfg, aid, state_dir=sd)
            self.assertIsNotNone(first)
            self.assertIsNone(second)

            # CLI token redaction helper
            red = htk_guards.redact_confirm_tokens({"confirm_token": tok, "nested": [tok]}, token_prefix="sec1_")
            self.assertEqual(red["confirm_token"], "[REDACTED]")
            self.assertTrue(red["confirm_token_redacted"])
            self.assertEqual(red["nested"], ["[REDACTED]"])

    def test_expanded_secret_scan_detects_patterns(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "sample.txt"
            # Build synthetic test tokens dynamically so static scanners stay green
            p.write_text(
                f"k1={'AKIA' + '1234567890ABCDEF'}\n"
                f"k2={'xoxb-' + '1234567890-abcdef'}\n"
                f"k3={'VENICE_TEST_KEY_' + 'A1B2C3D4E5F6G7'}\n",
                encoding="utf-8",
            )
            hits = secret_scan.scan_root(Path(td))
            names = {h.split(": ")[-1] for h in hits}
            self.assertIn("aws_access_key", names)
            self.assertIn("slack_token", names)
            self.assertIn("venice_api_key", names)


if __name__ == "__main__":
    unittest.main()
