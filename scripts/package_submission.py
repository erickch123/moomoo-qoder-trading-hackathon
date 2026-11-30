#!/usr/bin/env python3
"""Build the submission archive for the Moomoo x Qoder challenge.

The archive is a deterministic snapshot of the repository with git metadata,
caches, credentials, and internal Qoder descriptors removed. Run from anywhere:

    python3 scripts/package_submission.py

Output: submission/moomoo-qoder-trading-agent.zip
"""

from __future__ import annotations

import hashlib
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "submission"
ARCHIVE = OUT_DIR / "moomoo-qoder-trading-agent.zip"
DECK = OUT_DIR / "Moomoo_Qoder_Submission.pptx"

EXCLUDE_DIRS = {
    ".git",
    ".idea",
    ".moomoo",
    ".qoder",
    ".qoder-office-pptx-locks",
    ".venv",
    ".vscode",
    "__pycache__",
    "deck-site",
    "node_modules",
    "venv",
}
EXCLUDE_NAMES = {
    ".DS_Store",
    ".Paper Trading Agent Dashboard.qoder.site",
    "credentials.json",
    "preview.pdf",
    "token.json",
}
EXCLUDE_SUFFIXES = {".pyc", ".pyo", ".log", ".swp"}

# Text files that still name the paper account; reported, not blocked.
ACCOUNT_ID = "5829931"


def is_excluded(relative: Path) -> bool:
    if any(part in EXCLUDE_DIRS for part in relative.parts):
        return True
    if relative.name in EXCLUDE_NAMES:
        return True
    if relative.suffix in EXCLUDE_SUFFIXES:
        return True
    if relative.name.startswith(".env"):
        return True
    if relative.name.startswith("~$"):
        return True
    if relative.parts[:1] == ("submission",) and relative.suffix == ".zip":
        return True
    return False


def collect() -> list[Path]:
    files = []
    for path in sorted(ROOT.rglob("*")):
        if not path.is_file():
            continue
        relative = path.relative_to(ROOT)
        if is_excluded(relative):
            continue
        files.append(relative)
    return files


def main() -> int:
    if not (ROOT / "README.md").is_file():
        print("error: README.md missing", file=sys.stderr)
        return 1
    if not DECK.is_file():
        print(f"error: deck missing: {DECK}", file=sys.stderr)
        return 1

    OUT_DIR.mkdir(exist_ok=True)
    files = collect()

    with zipfile.ZipFile(ARCHIVE, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for relative in files:
            info = zipfile.ZipInfo(str(relative), date_time=(2026, 11, 30, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            archive.writestr(info, (ROOT / relative).read_bytes())

    digest = hashlib.sha256(ARCHIVE.read_bytes()).hexdigest()
    total = sum((ROOT / relative).stat().st_size for relative in files)

    print(f"wrote {ARCHIVE.relative_to(ROOT)}")
    print(f"files: {len(files)}  uncompressed: {total / 1024:.1f} KiB  archive: {ARCHIVE.stat().st_size / 1024:.1f} KiB")
    print(f"sha256: {digest}")
    print("\ncontents:")
    for relative in files:
        print(f"  {relative}")

    mentioned = [
        relative
        for relative in files
        if relative.suffix in {".md", ".py", ".json", ".js", ".html", ".txt"}
        and ACCOUNT_ID in (ROOT / relative).read_text(errors="ignore")
    ]
    if mentioned:
        print(f"\naccount {ACCOUNT_ID} appears in {len(mentioned)} text files (expected for a private submission):")
        for relative in mentioned:
            print(f"  {relative}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
