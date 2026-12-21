#!/usr/bin/env python3
"""Phase 5a — reconcile catalog/index entries against the actual files."""
from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import case_id_of, load_case, log_line, read_json, write_json  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--case", required=False, default=None)
    args = ap.parse_args()

    work, out = Path(args.work), Path(args.out)
    cat = out / "00_catalog"
    alias = read_json(cat / "alias_map.json")
    placement = read_json(cat / "placement.json")
    meta = read_json(cat / "meta.json")
    case = load_case(args.case) if args.case else {}

    catalogs = alias.get("catalog_entries", [])
    if not catalogs:
        write_json(cat / "index_repair.json", {
            "case_id": case_id_of(case),
            "status": "skipped",
            "reason": "no_catalog_or_index_provided",
            "matched": [], "missing": [], "unindexed": [], "ambiguous": [],
        })
        log_line(work, "- repair_index: skipped (no catalog/index input)")
        print("repair_index: skipped (no catalog)")
        return 0

    matches_by_file = {m["relpath"]: m["matches"] for m in alias.get("files", [])}
    matched, ambiguous = [], []
    claimed = set()
    for rel, ms in sorted(matches_by_file.items()):
        strong = [x for x in ms if x["score"] >= 0.95]
        if len(strong) >= 1:
            for x in strong:
                matched.append({"file": rel, "catalog_name": x.get("catalog_name"),
                                "method": x["method"], "score": x["score"],
                                "catalog_origin": x["catalog_origin"]})
                claimed.add(rel)
            if len(strong) > 1:
                ambiguous.append({"file": rel, "candidates": strong,
                                  "reason": "multiple_strong_matches"})
        elif ms:
            ambiguous.append({"file": rel, "candidates": ms,
                              "reason": "only_weak_matches"})

    # catalog entries never claimed
    seen_keys = set()
    missing = []
    for ce in catalogs:
        key = (ce.get("name"), ce.get("title"), ce.get("doi"))
        if key in seen_keys:
            continue
        seen_keys.add(key)
        hit = any(m["catalog_name"] == ce.get("name") and m["catalog_origin"] == ce["origin"]
                  for m in matched)
        if not hit:
            missing.append({"catalog_name": ce.get("name"), "title": ce.get("title"),
                            "doi": ce.get("doi"), "note": ce.get("note"),
                            "origin": ce["origin"], "status": "entry_without_file"})

    indexed = set()
    for m in matched:
        indexed.add(m["file"])
    for a in ambiguous:
        indexed.add(a["file"])
    unindexed = []
    for rel in sorted(placement.get("placed", {})):
        if rel not in indexed:
            unindexed.append({"file": rel, "status": "file_without_entry",
                              "library_path": placement["placed"][rel].get("library_path")})

    # repaired index table
    idx_path = cat / "catalog_repaired.csv"
    with open(idx_path, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["catalog_name", "title", "doi", "note", "status", "file", "library_path", "match_method"])
        for m in matched:
            lp = placement.get("placed", {}).get(m["file"], {}).get("library_path", "")
            w.writerow([m["catalog_name"], "", "", "", "matched", m["file"], lp, m["method"]])
        for m in missing:
            w.writerow([m["catalog_name"], m.get("title") or "", m.get("doi") or "",
                        (m.get("note") or "")[:120], "entry_without_file", "", "", ""])
        for u in unindexed:
            w.writerow(["", "", "", "", "file_without_entry", u["file"],
                        u.get("library_path") or "", ""])

    # administrative version notes surfaced as first-class records
    admin_notes = [{"catalog_name": ce.get("name"), "note": ce.get("note"), "origin": ce["origin"]}
                   for ce in catalogs if ce.get("note")]

    payload = {
        "case_id": case_id_of(case),
        "status": "done",
        "counts": {"catalog_entries": len(catalogs), "matched": len(matched),
                   "missing": len(missing), "unindexed": len(unindexed),
                   "ambiguous": len(ambiguous)},
        "matched": matched,
        "missing": missing,
        "unindexed": unindexed,
        "ambiguous": ambiguous,
        "administrative_notes": admin_notes,
        "repaired_index": "00_catalog/catalog_repaired.csv",
        "recovery_log": [
            {"action": "rebuild_index", "dst": "00_catalog/catalog_repaired.csv",
             "note": "逐条对账生成，不覆盖任何原目录文件"}
        ],
    }
    write_json(cat / "index_repair.json", payload)
    log_line(work, f"- repair_index: matched={len(matched)} missing={len(missing)} "
                   f"unindexed={len(unindexed)} ambiguous={len(ambiguous)}")
    print(f"repair_index: matched={len(matched)} missing={len(missing)} unindexed={len(unindexed)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
