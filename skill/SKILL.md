---
name: hermes-tg-ux
description: Clean, plain-English Telegram UX patterns for Hermes agents using hermes-tg-kit — silent pinned top status bar, single in-place ETA/control progress cards, state-aware inline buttons, alert deduplication, rich media ordering, HMAC staged approvals, and zero dead text questions.
---

# Hermes Telegram UX (`hermes-tg-kit`)

Use these rules so every Telegram agent stays calm, readable on mobile, and 1-tap actionable.

## 1. Direct-Action Chat Only
- Send chat messages **only** for user-requested actions, answers, and approvals.
- Put platform, API, network, or update health in the **one silent pinned top status bar**:
  `python -m hermes_tg_kit notify banner --section service --headline "🟢 All systems normal" --detail "Online" --severity 0`
- Only recreate/re-pin a banner or progress card when Telegram reports the previous message is missing or uneditable — never on transient HTTP 429/5xx/timeouts.
- Keep replies to **1–4 short plain-English lines**. Never dump raw JSON, full hashes, internal error enums, literal `\n` escapes, or orphan `"What next?"` (`post` without text) messages.
- Route recurring background health alerts through `dedup.py` (jitter-normalized fingerprint, 6h cooldown, 15s burst gap) so cron checks never spam the user.

## 2. Mobile Formatting & Safe Rich Text
- Use emoji visual anchors, short key-value bullets (`• *Label:* value`), and real newlines (run shell-supplied text through `unescape_text()`).
- Prefer safe HTML via `markdown_to_telegram_html()` when identifiers contain underscores (`snake_case` IDs break raw Markdown), and always fall back to plain text on Telegram 400 entity-parse errors.
- Split messages over `3,800` characters on line boundaries (`chunk_text()`) and attach `reply_markup` **only to the final chunk**.
- Always run `redact_secrets()` before sending outbound text or error tails.

## 3. Live Progress, Media Ordering & ETA Cards
- Publish progress from long-running scripts into one shared card edited in-place:
  `python -m hermes_tg_kit jobs record --job "Batch task" --done 12 --total 40 --step "wave 2/4" --update-card --update-banner`
- Check active work and time remaining:
  `python -m hermes_tg_kit jobs status --card` (or `--send-card` / `--edit-card`)
- For visual review gates, upload every preview image with `send_photo_then_message()` — **hard-abort** before sending approval buttons if any photo fails to deliver.
- Automated internal dry-runs **must** pass `--no-stage` (or `no_stage=True` in `stage_pending_action`) so they never clutter the user's Approvals card.

## 4. Never Ask Dead Text Questions
- Whenever asking the user to approve, pause, retry, snooze, or choose direction, attach clickable inline buttons:
  - Dynamic choices: `python -m hermes_tg_kit notify ask-inline --question "How should I proceed?" --option "Launch ready now" --option "Wait for all"`
  - State-aware presets: `confirm-spend`, `confirm-large-spend`, `confirm-batch`, `confirm-key`, `confirm-plan`, `job-running`, `job-paused`, `job-interrupted`, `job-partial-ready`, `job-failed`, `retry`, `approval-expired`.
  - Snooze submenu helper: `chrome.build_snooze_rows(prefix, item_id)` (`+1d` / `+3d` / `+1w` / `« Back`).
- Register bot autocomplete commands (`setup_commands`) and command palette button (`setup_menu_button`), and include `input_field_placeholder` on persistent Kitchen Sink reply keyboards (`build_reply_keyboard`).
- Honor cooperative `pause` (`paused_hold` until `run`) and `stop` (clean exit, clear flag) inside loops via `read_job_control()`.
- Launch multi-minute jobs detached via `launch_detached()` (`systemd-run --user --scope` on Linux) so gateway restarts never terminate active runs.
