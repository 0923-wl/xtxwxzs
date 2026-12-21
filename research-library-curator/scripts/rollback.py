#!/usr/bin/env python3
"""Roll back copy operations recorded in 00_catalog/operations.jsonl.

Only deletes library copies whose current sha256 equals the journal hash.
Originals were never touched (copy policy), so nothing outside <out>/library
is ever removed. Use --dry-run first.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import sha256_file  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True, help="output dir that contains library/ and 00_catalog/")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    out = Path(args.out)
    lib = out / "library"
    journal = out / "00_catalog" / "operations.jsonl"
    if not journal.exists():
        print(f"journal not found: {journal}", file=sys.stderr)
        return 2

    records = []
    for line in journal.read_text(encoding="utf-8").splitlines():
        if line.strip():
            records.append(json.loads(line))

    removed, skipped = [], []
    for r in reversed(records):
        if r.get("action") != "copy" or not r.get("dst"):
            continue
        p = lib / r["dst"]
        if not p.exists():
            skipped.append({"dst": r["dst"], "reason": "already_gone"})
            continue
        if not p.resolve().is_relative_to(lib.resolve()):
            skipped.append({"dst": r["dst"], "reason": "outside_library_refused"})
            continue
        cur = sha256_file(p)
        if r.get("sha256") and cur != r["sha256"]:
            skipped.append({"dst": r["dst"], "reason": "hash_changed_refused"})
            continue
        if args.dry_run:
            removed.append({"dst": r["dst"], "action": "would_delete"})
        else:
            p.unlink()
            removed.append({"dst": r["dst"], "action": "deleted"})

    print(json.dumps({"removed": len(removed), "skipped": len(skipped),
                      "dry_run": bool(args.dry_run)}, ensure_ascii=False))
    for s in skipped[:10]:
        print("skipped:", s)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
