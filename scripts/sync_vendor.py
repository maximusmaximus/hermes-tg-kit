#!/usr/bin/env python3
"""Zero-dependency consumer sync helper for hermes-tg-kit (pin or vendored SHA-256 lock).

Modes:
  --mode pin     Update `hermes-tg-kit @ git+https://github.com/<repo>.git@<tag>` in requirements.txt / pyproject.toml
  --mode vendor  Extract `hermes_tg_kit/` from a release tarball into `vendor/hermes_tg_kit/` + write lockfile
  --check        Verify `vendor/hermes_tg_kit.lock.json` SHA-256 hashes match local vendored files
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import re
import shutil
import sys
import tarfile
import urllib.error
import urllib.request
from pathlib import Path
from typing import Dict, List, Optional, Tuple

DEFAULT_REPO = "maximusmaximus/hermes-tg-kit"
LOCK_REL = Path("vendor/hermes_tg_kit.lock.json")
VENDOR_REL = Path("vendor/hermes_tg_kit")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def fetch_latest_tag(repo: str = DEFAULT_REPO, *, token: Optional[str] = None) -> Optional[str]:
    url = f"https://api.github.com/repos/{repo}/releases/latest"
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "hermes-tg-kit-sync/1.0"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            tag = str(data.get("tag_name") or "").strip()
            return tag or None
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return None
        raise


def fetch_release_tarball(repo: str, tag: str, *, token: Optional[str] = None) -> bytes:
    url = f"https://codeload.github.com/{repo}/tar.gz/refs/tags/{tag}"
    headers = {"User-Agent": "hermes-tg-kit-sync/1.0"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=45) as resp:
        return resp.read()


def update_pin_file(path: Path, *, repo: str, tag: str) -> Tuple[bool, str]:
    """Update or insert an immutable git-tag requirement in requirements.txt or pyproject.toml."""
    spec = f"hermes-tg-kit @ git+https://github.com/{repo}.git@{tag}"
    if not path.is_file():
        return False, f"File not found: {path}"
    orig = path.read_text(encoding="utf-8")
    pat = re.compile(r"(?m)^([ \t\"']*)hermes-tg-kit\s*@\s*git\+https://github\.com/[^@\s\"']+@[A-Za-z0-9._-]+")
    if pat.search(orig):
        updated = pat.sub(rf"\1{spec}", orig, count=1)
    elif path.name == "pyproject.toml":
        m = re.search(r"(?m)^dependencies\s*=\s*\[(.*?)\]", orig, re.DOTALL)
        if not m:
            return False, "No dependencies = [...] array found in pyproject.toml"
        inner = m.group(1).strip()
        new_inner = (inner + ",\n" if inner else "\n") + f'    "{spec}",\n'
        updated = orig[: m.start(1)] + "\n" + new_inner + orig[m.end(1) :]
    else:
        sep = "" if (not orig or orig.endswith("\n")) else "\n"
        updated = orig + sep + spec + "\n"
    if updated == orig:
        return False, f"Already pinned to {tag}"
    path.write_text(updated, encoding="utf-8")
    return True, f"Pinned {path.name} to {tag}"


def install_vendor_from_tarball(
    tar_bytes: bytes,
    *,
    root: Path,
    repo: str,
    tag: str,
) -> Dict[str, object]:
    """Safely extract `hermes_tg_kit/*.py` from tarball and write SHA-256 lockfile."""
    dest = root / VENDOR_REL
    tmp_dest = root / "vendor" / ".hermes_tg_kit_tmp"
    if tmp_dest.exists():
        shutil.rmtree(tmp_dest)
    tmp_dest.mkdir(parents=True, exist_ok=True)

    digests: Dict[str, str] = {}
    with tarfile.open(fileobj=io.BytesIO(tar_bytes), mode="r:gz") as tf:
        for member in tf.getmembers():
            if not member.isfile():
                continue
            parts = Path(member.name).parts
            if len(parts) < 3 or parts[1] != "hermes_tg_kit":
                continue
            rel = Path(*parts[2:])
            if ".." in rel.parts or rel.suffix not in (".py", ".pyi"):
                continue
            fh = tf.extractfile(member)
            if fh is None:
                continue
            data = fh.read()
            out_file = tmp_dest / rel
            out_file.parent.mkdir(parents=True, exist_ok=True)
            out_file.write_bytes(data)
            digests[rel.as_posix()] = sha256_bytes(data)

    if not digests or "__init__.py" not in digests:
        shutil.rmtree(tmp_dest, ignore_errors=True)
        raise RuntimeError("Tarball did not contain a valid hermes_tg_kit package")

    if dest.exists():
        shutil.rmtree(dest)
    tmp_dest.replace(dest)

    lock = {
        "repo": repo,
        "tag": tag,
        "tarball_sha256": sha256_bytes(tar_bytes),
        "files": dict(sorted(digests.items())),
    }
    lock_path = root / LOCK_REL
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    lock_path.write_text(json.dumps(lock, indent=2) + "\n", encoding="utf-8")
    return lock


def verify_vendor_lock(root: Path) -> Tuple[bool, List[str]]:
    lock_path = root / LOCK_REL
    if not lock_path.is_file():
        return False, [f"Missing lockfile: {LOCK_REL.as_posix()}"]
    lock = json.loads(lock_path.read_text(encoding="utf-8"))
    files: Dict[str, str] = dict(lock.get("files") or {})
    errors: List[str] = []
    dest = root / VENDOR_REL
    for rel, expected in sorted(files.items()):
        p = dest / rel
        if not p.is_file():
            errors.append(f"missing: {rel}")
            continue
        actual = sha256_bytes(p.read_bytes())
        if actual != expected:
            errors.append(f"mismatch: {rel}")
    return len(errors) == 0, errors


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Sync hermes-tg-kit via immutable release pin or SHA-256 vendor lock")
    parser.add_argument("--repo", default=DEFAULT_REPO)
    parser.add_argument("--tag", default=None, help="Specific release tag (default: latest GitHub release)")
    parser.add_argument("--mode", choices=("pin", "vendor"), default="pin")
    parser.add_argument("--target", default="requirements.txt", help="Pin target file for --mode pin")
    parser.add_argument("--root", default=".", help="Consumer repo root for --mode vendor / --check")
    parser.add_argument("--check", action="store_true", help="Verify vendored SHA-256 lockfile")
    args = parser.parse_args(argv)

    root = Path(args.root).resolve()
    if args.check:
        ok, errs = verify_vendor_lock(root)
        print(json.dumps({"ok": ok, "errors": errs}, indent=2))
        return 0 if ok else 1

    tok = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN") or None
    tag = args.tag or fetch_latest_tag(args.repo, token=tok)
    if not tag:
        print(json.dumps({"ok": True, "skipped": True, "reason": f"No published release yet for {args.repo}"}))
        return 0

    if args.mode == "pin":
        changed, msg = update_pin_file(root / args.target, repo=args.repo, tag=tag)
        print(json.dumps({"ok": True, "mode": "pin", "tag": tag, "changed": changed, "message": msg}, indent=2))
        return 0

    lock_path = root / LOCK_REL
    if lock_path.is_file():
        cur_tag = str((json.loads(lock_path.read_text(encoding="utf-8"))).get("tag") or "")
        if cur_tag == tag:
            ok, errs = verify_vendor_lock(root)
            if ok:
                print(json.dumps({"ok": True, "mode": "vendor", "tag": tag, "changed": False, "message": "Already up to date"}))
                return 0
            print(json.dumps({"ok": False, "errors": errs}), file=sys.stderr)
            return 1
    tar_bytes = fetch_release_tarball(args.repo, tag, token=tok)
    lock = install_vendor_from_tarball(tar_bytes, root=root, repo=args.repo, tag=tag)
    print(json.dumps({"ok": True, "mode": "vendor", "tag": tag, "changed": True, "file_count": len(lock["files"])}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
