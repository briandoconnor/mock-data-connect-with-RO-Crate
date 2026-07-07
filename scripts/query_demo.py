#!/usr/bin/env python3
"""Drive the mock Data Connect server: run a search, print JSON, save RO-Crate.

Usage:
    python scripts/query_demo.py
    python scripts/query_demo.py --query "SELECT sample_id, population FROM onethousand_genomes_cram WHERE super_population = 'EUR'"
    python scripts/query_demo.py --server http://127.0.0.1:8000 --out out/
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import requests

DEFAULT_QUERY = (
    "SELECT sample_id, population, super_population, sex, mean_coverage, "
    "cram_size_bytes, cram_md5, cram_url "
    "FROM onethousand_genomes_cram "
    "WHERE super_population IN ('EUR', 'AFR') "
    "ORDER BY mean_coverage DESC"
)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--server", default="http://127.0.0.1:8000")
    ap.add_argument("--query", default=DEFAULT_QUERY)
    ap.add_argument("--out", default="out", help="output directory for the crate")
    args = ap.parse_args()

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    # 1. Standard JSON Table response.
    print(f"POST {args.server}/search  (format=json)")
    r = requests.post(f"{args.server}/search", json={"query": args.query}, timeout=30)
    r.raise_for_status()
    table = r.json()
    n = len(table.get("data", []))
    print(f"  -> {n} rows, {len(table['data_model']['properties'])} columns")
    print(json.dumps(table["data"][:2], indent=2))
    (out_dir / "results.json").write_text(json.dumps(table, indent=2))

    # 2. Same query, RO-Crate output.
    print(f"\nPOST {args.server}/search?format=ro-crate")
    r = requests.post(
        f"{args.server}/search",
        params={"format": "ro-crate"},
        json={"query": args.query},
        timeout=30,
    )
    r.raise_for_status()
    crate_path = out_dir / "data-connect-result.crate.zip"
    crate_path.write_bytes(r.content)
    print(f"  -> saved {crate_path} ({len(r.content):,} bytes)")
    print(f"  X-RO-Crate-Profile: {r.headers.get('X-RO-Crate-Profile')}")

    print("\nNext: python scripts/view_rocrate.py", crate_path)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except requests.exceptions.ConnectionError:
        print("Could not reach the server. Start it with ./scripts/run_server.sh", file=sys.stderr)
        sys.exit(1)
