---
name: hermes-tg-ux
description: Clean, plain-English Telegram UX patterns for Hermes agents using hermes-tg-kit — silent pinned top status bar, single in-place ETA/control progress cards, state-aware inline buttons, HMAC staged approvals, and zero dead text questions.
---

# Hermes Telegram UX (`hermes-tg-kit`)

Use these rules so every Telegram agent stays calm, readable on mobile, and 1-tap actionable.

## 1. Direct-Action Chat Only
- Send chat messages **only** for user-requested actions, answers, and approvals.
- Put platform, API, network, or update health in the **one silent pinned top status bar**:
  `python -m hermes_tg_kit notify banner --section service --headline "🟢 All systems normal" --detail "Online" --severity 0`
- Keep replies to **1–4 short plain-English lines**. Never dump raw JSON, full hashes, internal error enums, or `"nothing new to report"` check-ins unless asked.

## 2. Live Progress & ETA Cards
- Publish progress from long-running scripts into one shared card edited in-place:
  `python -m hermes_tg_kit jobs record --job "Batch task" --done 12 --total 40 --step "wave 2/4" --update-card`
- Check active work and time remaining:
  `python -m hermes_tg_kit jobs status --card` (or `--send-card` / `--edit-card`)
- Automated internal dry-runs **must** pass `--no-stage` (or `no_stage=True` in `stage_pending_action`) so they never clutter the user's Approvals card.

## 3. Never Ask Dead Text Questions
- Whenever asking the user to approve, pause, retry, or choose direction, attach clickable inline buttons:
  - Dynamic choices: `python -m hermes_tg_kit notify ask-inline --question "How should I proceed?" --option "Launch ready now" --option "Wait for all"`
  - State-aware presets: `confirm-spend`, `confirm-large-spend`, `confirm-batch`, `confirm-key`, `confirm-plan`, `job-running`, `job-paused`, `job-interrupted`, `job-partial-ready`, `job-failed`, `retry`, `approval-expired`.
- Honor cooperative `pause` (`paused_hold` until `run`) and `stop` (clean exit, clear flag) inside loops via `read_job_control()`.
- Launch multi-minute jobs detached via `launch_detached()` (`systemd-run --user --scope` on Linux) so gateway restarts never terminate active runs.
