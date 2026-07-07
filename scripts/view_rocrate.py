#!/usr/bin/env python3
"""Render an RO-Crate (.zip or unpacked dir) to a standalone HTML page.

If the crate already contains ro-crate-preview.html it is reused; otherwise the
page is regenerated from ro-crate-metadata.json + results.json.

Usage:
    python scripts/view_rocrate.py out/data-connect-result.crate.zip
    python scripts/view_rocrate.py out/data-connect-result.crate.zip --open
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
import webbrowser
import zipfile
from pathlib import Path

# Allow running from anywhere: put project root on the path for `app.preview`.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.preview import render_html  # noqa: E402


def _load_crate(path: Path) -> dict[str, bytes]:
    """Return a mapping of member name -> bytes for a zip or directory crate."""
    files: dict[str, bytes] = {}
    if path.is_dir():
        for p in path.rglob("*"):
            if p.is_file():
                files[p.relative_to(path).as_posix()] = p.read_bytes()
    else:
        with zipfile.ZipFile(path) as z:
            for name in z.namelist():
                files[name] = z.read(name)
    return files


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("crate", help="path to .crate.zip or unpacked crate dir")
    ap.add_argument("--out", default=None, help="output HTML path")
    ap.add_argument("--open", action="store_true", help="open in a browser")
    args = ap.parse_args()

    crate = Path(args.crate)
    if not crate.exists():
        print(f"Not found: {crate}", file=sys.stderr)
        return 1

    files = _load_crate(crate)

    if "ro-crate-metadata.json" not in files:
        print("No ro-crate-metadata.json in crate", file=sys.stderr)
        return 1
    metadata = json.loads(files["ro-crate-metadata.json"])

    rows = []
    if "results.json" in files:
        payload = json.loads(files["results.json"])
        rows = payload.get("data", payload if isinstance(payload, list) else [])

    # Prefer the crate's own preview if present, else regenerate.
    if "ro-crate-preview.html" in files:
        html = files["ro-crate-preview.html"].decode("utf-8")
    else:
        html = render_html(metadata, rows)

    out = Path(args.out) if args.out else Path(tempfile.gettempdir()) / f"{crate.stem}.html"
    out.write_text(html, encoding="utf-8")
    print(f"Wrote {out}")

    if args.open:
        webbrowser.open(out.as_uri())
    return 0


if __name__ == "__main__":
    sys.exit(main())
