#!/usr/bin/env python3
"""Zero-dependency secret scanner for CI and pre-commit checks."""

from __future__ import annotations

import re
import sys
from pathlib import Path
from typing import List, Tuple

SKIP_DIRS = {".git", "__pycache__", ".venv", "venv", "node_modules"}
SKIP_SUFFIXES = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".pdf", ".zip", ".gz", ".bin", ".pyc"}
PATTERNS: Tuple[Tuple[str, re.Pattern[str]], ...] = (
    ("telegram_bot_token", re.compile(r"\b\d{8,12}:[A-Za-z0-9_-]{30,}\b")),
    ("github_token", re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}\b")),
    ("github_pat", re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}\b")),
    ("openai_or_api_key", re.compile(r"\bsk-[A-Za-z0-9_-]{24,}\b")),
    ("venice_api_key", re.compile(r"\bVENICE_[A-Z0-9_]*KEY_[A-Za-z0-9_-]{12,}\b")),
    ("aws_access_key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("slack_token", re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b")),
    ("private_key_block", re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----")),
    ("hardcoded_url_token", re.compile(r"https://[^/\s:@]+:[^/\s@]{16,}@")),
)


def scan_root(root: Path) -> List[str]:
    hits: List[str] = []
    for p in sorted(root.rglob("*")):
        if not p.is_file():
            continue
        if any(part in SKIP_DIRS for part in p.parts):
            continue
        if p.suffix.lower() in SKIP_SUFFIXES:
            continue
        try:
            text = p.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            continue
        for lineno, line in enumerate(text.splitlines(), start=1):
            for name, pat in PATTERNS:
                if pat.search(line):
                    hits.append(f"{p.relative_to(root)}:{lineno}: {name}")
    return hits


def main() -> int:
    root = Path(sys.argv[1] if len(sys.argv) > 1 else ".").resolve()
    hits = scan_root(root)
    if hits:
        print("SECRET SCAN FAILED:", file=sys.stderr)
        for h in hits:
            print(f"  - {h}", file=sys.stderr)
        return 1
    print(f"SECRET SCAN PASSED ({root.name})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
