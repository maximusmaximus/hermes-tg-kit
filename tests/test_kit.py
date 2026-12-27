"""Zero-network unit tests for hermes-tg-kit."""

from __future__ import annotations

import json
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


class TestFormattersAndConfig(unittest.TestCase):
    def test_formatters(self) -> None:
        self.assertEqual(htk.render_progress_bar(5, 10), "█████░░░░░ 50%")
        self.assertEqual(htk.render_progress_bar(0, 0), "")
        self.assertEqual(htk.format_duration_short(45), "45s")
        self.assertEqual(htk.format_duration_short(125), "2m 5s")
        self.assertEqual(htk.format_eta(120), "~2m left")
        self.assertEqual(htk.format_eta(0), "almost done")
        self.assertEqual(htk.short_id("abcdef1234567890"), "abcdef…7890")

    def test_secret_redaction(self) -> None:
        dummy_tok = "12345678:" + "A" * 26 + "12345"
        red = htk_http.redact_secrets("tok " + dummy_tok + " key " + "a" * 64)
        self.assertNotIn("A" * 26, red)
        self.assertNotIn("a" * 64, red)


class TestConfirmAndResume(unittest.TestCase):
    def test_token_lifecycle_and_no_stage(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            sd = Path(td)
            cfg = htk.KitConfig(
                app_name="demo",
                callback_prefix="dmo",
                token_prefix="dmo1_",
                state_dir=sd,
                allowed_staged_scripts=("worker.py",),
            )
            b = htk.canonical_binding(op="transfer", actor="a1", target="b2", amount="500")
            tok = htk.mint_token(cfg, b, summary="Send 500", state_dir=sd)
            self.assertTrue(tok["confirm_token"].startswith("dmo1_"))

            # no_stage=True skips staging
            self.assertIsNone(
                htk.stage_pending_action(
                    cfg,
                    token=tok["confirm_token"],
                    script="worker.py",
                    argv=["run"],
                    summary="Auto",
                    no_stage=True,
                    state_dir=sd,
                )
            )
            # Disallowed script rejected
            self.assertIsNone(
                htk.stage_pending_action(
                    cfg,
                    token=tok["confirm_token"],
                    script="evil.sh",
                    argv=[],
                    summary="Bad",
                    state_dir=sd,
                )
            )
            # Allowed script staged without exposing token in list output
            p = htk.stage_pending_action(
                cfg,
                token=tok["confirm_token"],
                script="worker.py",
                argv=["run"],
                summary="Send 500",
                kind="spend",
                state_dir=sd,
            )
            self.assertIsNotNone(p)
            listed = htk.list_pending_actions(cfg, state_dir=sd)
            self.assertEqual(len(listed), 1)
            self.assertNotIn("token", listed[0])

            # Binding mismatch fails closed without consuming
            ok_bad, code_bad, _ = htk.verify_and_consume(cfg, tok["confirm_token"], htk.canonical_binding(op="transfer", actor="a1", target="b2", amount="999"), state_dir=sd)
            self.assertFalse(ok_bad)
            self.assertEqual(code_bad, "BINDING_MISMATCH")

            # Valid binding consumes once
            ok_ok, _, _ = htk.verify_and_consume(cfg, tok["confirm_token"], b, state_dir=sd)
            self.assertTrue(ok_ok)
            ok_re, _, _ = htk.verify_and_consume(cfg, tok["confirm_token"], b, state_dir=sd)
            self.assertFalse(ok_re)

    def test_resume_queue_hmac_and_tamper_detection(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            sd = Path(td)
            cfg = htk.KitConfig(state_dir=sd, allowed_staged_scripts=("batch.py",))
            b = htk.canonical_binding(op="batch", actor="multi", target="10")
            rec = htk.register_resumable_job(
                cfg,
                job_id="job_1",
                job_label="Batch Run",
                script="batch.py",
                cmd="run",
                binding=b,
                argv=["run"],
                state_file=str(sd / "state.json"),
                total=10,
                done=3,
                pid=99999999,
                state_dir=sd,
            )
            ok, _, _ = htk.verify_resume_record(cfg, rec, b, state_dir=sd)
            self.assertTrue(ok)
            tampered = dict(rec, argv=["evil"])
            ok2, code2, _ = htk.verify_resume_record(cfg, tampered, b, state_dir=sd)
            self.assertFalse(ok2)
            self.assertEqual(code2, "RESUME_TAMPERED")
            info = htk.list_resumable_jobs(cfg, state_dir=sd, pid_checker=lambda _p, _s: False)
            self.assertEqual(len(info["interrupted"]), 1)
            htk.complete_resumable_job(cfg, "job_1", status="done", done=10, total=10, state_dir=sd)
            self.assertEqual(htk.list_resumable_jobs(cfg, state_dir=sd)["interrupted"], [])


class TestJobsNotifyAndPlugin(unittest.TestCase):
    def test_jobs_card_state_buttons_and_inline_plugin(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            sd = Path(td)
            cfg = htk.KitConfig(
                app_name="demo",
                callback_prefix="dmo",
                token_prefix="dmo1_",
                state_dir=sd,
                allowed_staged_scripts=("worker.py",),
            )
            now_s = time.time()
            htk.record_job(cfg, job="Syncing items", done=5, total=10, step="wave 2/4", started_at=now_s - 50, state_dir=sd)
            snap = htk.collect_live_snapshot(cfg, state_dir=sd, now=now_s, scan_procs=False)
            self.assertEqual(snap["primary_state"], "running")
            card = htk.format_jobs_card(snap)
            self.assertIn("Syncing items: 5/10", card)
            self.assertIn("50%", card)
            cbs = [b["callback_data"] for r in htk.recommend_inline_rows(cfg, snap) for b in r]
            self.assertIn("dmo:job:pause", cbs)
            self.assertIn("dmo:job:stop", cbs)

            # Inline plugin callbacks
            register_fn, exec_fn = htk.make_inline_plugin(cfg, script_dir=sd)
            ctx = mock.Mock()
            register_fn(ctx)
            ctx.register_telegram_handler.assert_called_once()
            self.assertTrue(exec_fn("dmo:job:pause", state_dir=sd)["ok"])
            self.assertEqual(htk.read_job_control(cfg, state_dir=sd)["action"], "pause")
            self.assertTrue(exec_fn("dmo:job:resume", state_dir=sd)["ok"])
            self.assertEqual(htk.read_job_control(cfg, state_dir=sd)["action"], "run")
            exp = exec_fn("dmo:confirm:spend", state_dir=sd)
            self.assertFalse(exp["ok"])
            self.assertEqual(exp["inline_rows"], htk.build_inline_presets("dmo")["approval-expired"])

    def test_banner_progress_card_and_draft_pill(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            sd = Path(td)
            cfg = htk.KitConfig(state_dir=sd)
            calls = []

            def fake_http(method, url, body=None, **kwargs):
                ep = url.rsplit("/", 1)[-1]
                calls.append((ep, body))
                if ep == "sendMessage":
                    return 200, {"ok": True, "result": {"message_id": 77}}, {}
                if ep in ("editMessageText", "pinChatMessage"):
                    return 200, {"ok": True, "result": {"message_id": 77}}, {}
                if ep == "sendMessageDraft":
                    return 400, {"ok": False}, {}
                return 400, {"ok": False}, {}

            with mock.patch.object(htk.notify, "http_request_json", side_effect=fake_http):
                r1 = htk.update_status_banner(cfg, section="service", headline="🟢 Online", detail="Healthy", state_dir=sd, bot_token="1:t", chat_id="100")
                self.assertTrue(r1["created"])
                self.assertTrue(r1["pinned"])
                r2 = htk.update_status_banner(cfg, section="service", headline="🟢 Online", detail="Healthy", state_dir=sd, bot_token="1:t", chat_id="100")
                self.assertTrue(r2["unchanged"])
                c1 = htk.send_or_edit_progress_card(cfg, "⏳ Job: 1/4", state_dir=sd, bot_token="1:t", chat_id="100")
                self.assertTrue(c1["created"])
                c2 = htk.send_or_edit_progress_card(cfg, "⏳ Job: 2/4", state_dir=sd, bot_token="1:t", chat_id="100")
                self.assertTrue(c2["edited"])
                pill = htk.send_draft_pill(cfg, "Working...", bot_token="1:t", chat_id="100")
                self.assertTrue(pill["fallback"])

    def test_all_presets_within_64_bytes(self) -> None:
        presets = htk.build_inline_presets("htk")
        for key, rows in presets.items():
            for row in rows:
                for btn in row:
                    self.assertTrue(btn["callback_data"].startswith("htk:"), key)
                    self.assertLessEqual(len(btn["callback_data"].encode("utf-8")), 64, key)

    def test_button_only_gate_dead_pid_eta_cap_and_playbook(self) -> None:
        self.assertEqual(htk.format_eta(400 * 3600), "")
        with tempfile.TemporaryDirectory() as td:
            sd = Path(td)
            cfg = htk.KitConfig(state_dir=sd, allowed_staged_scripts=("w.py",))
            tok = htk.mint_token(cfg, htk.canonical_binding(op="send", amount="10"), state_dir=sd)
            with mock.patch.dict("os.environ", {"HTK_REQUIRE_BUTTON_CONFIRM": "1"}):
                pub = htk.public_confirm_fields(cfg, tok, staged=True, state_dir=sd)
                self.assertNotIn("confirm_token", pub)
                self.assertEqual(pub["confirm_token_redacted"], "staged_for_telegram_button")

            # Dead PID immediately demotes active_job out of running
            htk.record_job(cfg, job="Ghost", done=1, total=5, pid=99999999, state_dir=sd)
            with mock.patch.object(htk.jobs, "is_pid_alive", return_value=False):
                snap = htk.collect_live_snapshot(cfg, state_dir=sd, scan_procs=True)
            self.assertIsNone(snap["active_job"])
            self.assertFalse(snap["has_live_work"])

            # Playbook resumes cleanly & honors cooperative stop
            state_p = sd / "pb.json"
            state_p.write_text(json.dumps({"a": {"status": "done"}}), encoding="utf-8")
            seen = []
            res = htk.run_playbook(
                cfg,
                job_name="Demo PB",
                items=[{"k": "a"}, {"k": "b"}, {"k": "c"}],
                key_fn=lambda it: it["k"],
                step_fn=lambda it, _st: (seen.append(it["k"]) or {"status": "done"}),
                state_path=state_p,
                state_dir=sd,
                control_reader=lambda: "run",
            )
            self.assertTrue(res.ok)
            self.assertEqual(seen, ["b", "c"])
            self.assertEqual(res.done, 3)

            res_stop = htk.run_playbook(
                cfg,
                job_name="Stop PB",
                items=[{"k": "x"}],
                key_fn=lambda it: it["k"],
                step_fn=lambda _it, _st: {"status": "done"},
                state_path=sd / "pb2.json",
                state_dir=sd,
                control_reader=lambda: "stop",
            )
            self.assertEqual(res_stop.status, "stopped")


if __name__ == "__main__":
    unittest.main()
