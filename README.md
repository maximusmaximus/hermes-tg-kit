# hermes-tg-kit

Reusable, **zero-dependency** Python building blocks for clean, reliable Telegram operators running on Hermes Agent (or standalone):

- **Silent pinned top status bar** (`update_status_banner`) — creates and silently pins one status message for service/network/update health, then edits it in-place only when content changes (keeps chat strictly for direct user actions).
- **Single live ETA & control card** (`send_or_edit_progress_card`, `jobs.record_job`) — progress bar, rolling ETA, elapsed time, and cooperative `pause` / `resume` / `stop` buttons edited in-place.
- **Draft status pill** (`send_draft_pill`) — Bot API 9.3+ `sendMessageDraft` with automatic graceful fallback.
- **13 state-aware inline button presets** (`build_inline_presets`, `recommend_inline_rows`) + dynamic direction choices (`ask_inline_buttons`).
- **Fail-closed HMAC approvals & allowlisted staging** (`confirm.py`) — single-use bound `<prefix>1_<32hex>` tokens, `pending_actions/` staging, and `no_stage=True` for automated internal dry-runs.
- **Zero-LLM inline Telegram plugin factory** (`make_inline_plugin`) — fail-closed allowlist auth, chat-wide concurrency lock, 2s post-mutation mis-tap shield, 5s heartbeat, stamped status footers, and detached execution via `systemd-run --user --scope`.
- **Durable HMAC resume queue** (`resume.py`) — survives restarts and reboots with tamper checks and atomic writes.
- **Zero-LLM resumable playbook runner** (`run_playbook`) — executes deterministic multi-step item lists with atomic resume checkpoints, PID tracking, cooperative `pause` / `stop`, and zero LLM tokens.
- **Button-only confirm gate** (`require_button_confirm_enabled`, `public_confirm_fields`) — redacts raw confirm tokens from stdout whenever staged for a Telegram inline button tap.
- **Agent repo sync helper** (`scripts/sync_into_agent.py`) — vendors a pinned snapshot into any agent repo's `vendor/hermes_tg_kit/` and records the exact commit in `hermes_tg_kit.lock.json`.
- **Settings-preserving safe restart & rollback-safe updater** (`scripts/safe_restart.sh`, `scripts/autoupdate.sh`).
- **Secret scanner** (`scripts/secret_scan.py`) & **reusable Hermes UX skill** (`skill/SKILL.md`).

## Quickstart

```python
from pathlib import Path
import hermes_tg_kit as htk

cfg = htk.KitConfig(
    app_name="my-agent",
    callback_prefix="mag",
    token_prefix="mag1_",
    state_dir=Path.home() / ".my-agent",
    allowed_staged_scripts=("worker.py",),
    process_markers=(("worker.py", "Background worker"),),
)

# Register a scoped zero-LLM `mag:*` Telegram CallbackQueryHandler
register, _exec = htk.make_inline_plugin(cfg, script_dir=Path("/path/to/bin"))
```

### CLI

```bash
python -m hermes_tg_kit --app my-agent --prefix mag --state-dir ~/.my-agent jobs status --card
python -m hermes_tg_kit --app my-agent --prefix mag --state-dir ~/.my-agent jobs record --job "Import" --done 10 --total 40 --update-card
python -m hermes_tg_kit --app my-agent --prefix mag --state-dir ~/.my-agent notify banner --section service --headline "🟢 All systems normal" --detail "Online"
python -m hermes_tg_kit --app my-agent --prefix mag --state-dir ~/.my-agent notify ask-inline --question "Proceed?" --option "Run now" --option "Wait"
```

## Environment Variables

- `TELEGRAM_BOT_TOKEN` — Telegram Bot API token (required for live sends).
- `TELEGRAM_HOME_CHANNEL` / `TELEGRAM_CHAT_ID` — target Telegram chat ID.
- `TELEGRAM_ALLOWED_USERS` — comma-separated allowlist for button authorization (fails closed when empty).
- `HERMES_TG_KIT_HOME` — default state directory (`~/.hermes-tg-kit`).
- `HERMES_PROFILE_ENV` — optional path to a profile `.env` file.

## Distribution & CI/CD Auto-Updates

Consumer repos stay pinned to **immutable SemVer release tags** (never `@main`):

- **Package-pin mode** (`requirements.txt` / `pyproject.toml`):
  ```bash
  pip install "hermes-tg-kit @ git+https://github.com/maximusmaximus/hermes-tg-kit.git@v0.2.0"
  ```
- **Vendored SHA-256 lock mode** (zero-install Pi/container repos):
  ```bash
  python scripts/sync_vendor.py --mode vendor --tag v0.2.0 --root /path/to/consumer
  python scripts/sync_vendor.py --check --root /path/to/consumer
  ```
- **Automated consumer PRs**: copy `templates/sync-hermes-tg-kit.yml` into `.github/workflows/sync-hermes-tg-kit.yml` and set `HTK_MODE` (`pin` or `vendor`). Tagging `vX.Y.Z` triggers `.github/workflows/release.yml` to verify tests/secret scan and publish a checksummed GitHub Release.

## Testing

```bash
python -m py_compile hermes_tg_kit/*.py scripts/secret_scan.py tests/test_kit.py
python -m unittest discover -s tests -v
python scripts/secret_scan.py .
```

## License

MIT
