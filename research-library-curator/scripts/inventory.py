#!/usr/bin/env python3
"""Phase 1 — inventory every input file: hash, type, permissions, readability."""
from __future__ import annotations

import argparse
import os
import stat
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import (  # noqa: E402
    JUNK_DIRS,
    append_journal,
    log_line,
    pdf_text,
    sniff_type,
    sha256_file,
    walk_files,
    write_json,
)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", required=True, help="materials root directory")
    ap.add_argument("--work", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    root = Path(args.input).resolve()
    work = Path(args.work)
    out = Path(args.out)
    cat = out / "00_catalog"
    cat.mkdir(parents=True, exist_ok=True)
    work.mkdir(parents=True, exist_ok=True)

    if not root.exists():
        print(f"ERROR input root not found: {root}", file=sys.stderr)
        return 2

    entries = []
    excluded = []
    dirs_seen = set()

    for dirpath, dirnames, filenames in os.walk(root):
        rel_dir = Path(dirpath).resolve().relative_to(root).as_posix()
        for d in list(dirnames):
            if d in JUNK_DIRS:
                excluded.append({"path": (Path(rel_dir) / d).as_posix() if rel_dir != "." else d,
                                 "reason": "junk_dir"})
        st = os.stat(dirpath)
        dirs_seen.add(rel_dir if rel_dir != "." else ".")
        if not filenames and not dirnames:
            excluded.append({"path": rel_dir, "reason": "empty_dir"})

    for path, rel in walk_files(root):
        item = {"relpath": rel}
        try:
            st = os.stat(path)
            item["size"] = st.st_size
            item["mtime"] = int(st.st_mtime)
            item["mode"] = stat.filemode(st.st_mode)
            item["readable"] = os.access(path, os.R_OK)
            item["writable"] = os.access(path, os.W_OK)
        except OSError as e:
            item.update({"size": None, "mtime": None, "mode": None,
                         "readable": False, "writable": False,
                         "status": "error", "error": f"stat_failed:{e}"})
            entries.append(item)
            continue

        try:
            item["sha256"] = sha256_file(path)
        except OSError as e:
            item["sha256"] = None
            item["status"] = "error"
            item["error"] = f"hash_failed:{e}"
            entries.append(item)
            continue

        with open(path, "rb") as f:
            head = f.read(512)
        item["type"] = sniff_type(path, head)

        if item["type"] == "pdf":
            try:
                txt, parser = pdf_text(path, max_chars=3000)
                item["pdf_parser"] = parser
                item["pdf_text_chars"] = len(txt.strip())
                item["pdf_has_text_layer"] = len([c for c in txt if c.isalpha()]) >= 40
            except Exception as e:
                item["pdf_has_text_layer"] = False
                item["pdf_text_error"] = str(e)[:200]
        else:
            item["pdf_has_text_layer"] = None

        item.setdefault("status", "ok")
        entries.append(item)

    inventory = {
        "input_root": str(root),
        "file_count": len(entries),
        "directory_count": len(dirs_seen),
        "directories": sorted(dirs_seen),
        "excluded": sorted(excluded, key=lambda x: x["path"]),
        "files": sorted(entries, key=lambda x: x["relpath"]),
    }
    write_json(cat / "inventory.json", inventory)

    # grep-friendly TSV
    tsv = cat / "inventory.tsv"
    with open(tsv, "w", encoding="utf-8") as f:
        f.write("relpath\tsize\tsha256\ttype\treadable\tstatus\n")
        for e in inventory["files"]:
            f.write("{}\t{}\t{}\t{}\t{}\t{}\n".format(
                e.get("relpath"), e.get("size"), e.get("sha256") or "",
                e.get("type"), e.get("readable"), e.get("status", "")))

    errors = [e for e in entries if e.get("status") != "ok"]
    log_line(work, f"- inventory: files={len(entries)} dirs={len(dirs_seen)} errors={len(errors)} root={root}")
    append_journal(cat / "operations.jsonl", {
        "op_id": "inventory-0001", "action": "inventory", "src": str(root),
        "dst": "00_catalog/inventory.json", "reason": "phase1-baseline",
        "rule": "inventory", "ts": _now(), "status": "done",
        "counts": {"files": len(entries), "errors": len(errors)},
    })
    print(f"inventory.json: {len(entries)} files, {len(errors)} errors")
    return 0


def _now():
    import datetime
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


if __name__ == "__main__":
    raise SystemExit(main())
