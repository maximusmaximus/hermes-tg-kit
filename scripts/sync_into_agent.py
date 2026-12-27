#!/usr/bin/env python3
"""Sync a pinned, clean snapshot of hermes-tg-kit into any agent repository's vendor/ folder."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import time
from pathlib import Path


def main() -> int:
    if len(sys.argv) < 2:
        print("Usage: sync_into_agent.py <target_agent_repo_dir>", file=sys.stderr)
        return 1
    kit_root = Path(__file__).resolve().parent.parent
    target_root = Path(sys.argv[1]).resolve()
    if not target_root.is_dir():
        print(f"Target directory not found: {target_root}", file=sys.stderr)
        return 1

    src_pkg = kit_root / "hermes_tg_kit"
    dst_pkg = target_root / "vendor" / "hermes_tg_kit"
    dst_pkg.parent.mkdir(parents=True, exist_ok=True)
    if dst_pkg.exists():
        shutil.rmtree(dst_pkg)
    shutil.copytree(src_pkg, dst_pkg, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))

    try:
        sha = subprocess.check_output(["git", "-C", str(kit_root), "rev-parse", "HEAD"], text=True).strip()
    except Exception:
        sha = "unknown"

    lock = {
        "repo": "https://github.com/maximusmaximus/hermes-tg-kit",
        "commit": sha,
        "synced_at": int(time.time()),
        "package_path": "vendor/hermes_tg_kit",
    }
    lock_path = target_root / "hermes_tg_kit.lock.json"
    with lock_path.open("w", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(lock, indent=2) + "\n")
    print(json.dumps({"ok": True, "target": str(target_root), "commit": sha}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
