#!/usr/bin/env python3
"""Phase 6a — assemble final_manifest.json with the six coverage classes."""
from __future__ import annotations

import argparse
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import case_id_of, load_case, log_line, read_json, write_json  # noqa: E402


def field_block(m, name):
    return (m.get("fields") or {}).get(name) or {"value": None, "source": None,
                                                 "confidence": None,
                                                 "missing_reason": "not_extracted"}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--case", required=False, default=None)
    args = ap.parse_args()

    work, out = Path(args.work), Path(args.out)
    cat = out / "00_catalog"
    inv = read_json(cat / "inventory.json")
    meta = read_json(cat / "meta.json")
    placement = read_json(cat / "placement.json")
    vg = read_json(cat / "version_graph.json")
    case = load_case(args.case) if args.case else {}

    entries = []
    for m in sorted(meta["files"], key=lambda x: x["relpath"]):
        rel = m["relpath"]
        pl = placement.get("placed", {}).get(rel, {})
        fb = {k: field_block(m, k) for k in
              ("title", "authors", "year", "journal", "doi", "arxiv_id",
               "abstract", "keywords", "language", "first_author_surname")}
        entries.append({
            "relpath": rel,
            "library_path": pl.get("library_path"),
            "sha256": m.get("sha256"),
            "type": m.get("type"),
            "disposition": pl.get("disposition"),
            "role": pl.get("role"),
            "family_id": pl.get("family_id"),
            "duplicate_of": pl.get("duplicate_of"),
            "naming_rule": "rules/naming.md",
            "taxonomy_rule_no": pl.get("rule_no"),
            "flags": m.get("flags", {}),
            "metadata": fb,
            "tags": pl.get("tags", []),
            "status": m.get("status", "ok"),
        })

    type_counts = Counter(e["type"] for e in entries)
    meta_fields = ["title", "authors", "year", "journal", "doi", "arxiv_id", "abstract", "keywords"]
    meta_coverage = {}
    for k in meta_fields:
        vals = [e["metadata"][k] for e in entries]
        meta_coverage[k] = {
            "total": len(vals),
            "filled": sum(1 for v in vals if v.get("value") not in (None, [], "")),
            "null_with_reason": sum(1 for v in vals if v.get("value") in (None, [], "") and v.get("missing_reason")),
            "by_source": dict(Counter(v.get("source") or "none" for v in vals)),
        }

    dir_levels = sorted({str(Path(e["library_path"]).parent.as_posix())
                         for e in entries if e.get("library_path")})

    dups = [{"file": e["relpath"], "duplicate_of": e["duplicate_of"],
             "library_path": e["library_path"], "sha256": e["sha256"],
             "disposition": e["disposition"]}
            for e in entries if e.get("disposition") in {"duplicate_of", "near_duplicate_of"}]

    version_diff = []
    for fam in vg.get("families", []):
        if len(fam["members"]) > 1:
            version_diff.append({
                "family_id": fam["family_id"],
                "members": [{"id": x["id"], "role": x["role"], "sha256": x["sha256"]} for x in fam["members"]],
                "canonical": fam["canonical"],
                "canonical_reason": fam["canonical_reason"],
                "edges": fam.get("edges", []),
            })

    perm_sources = []
    for e in inv.get("files", []):
        perm_sources.append({
            "relpath": e["relpath"],
            "mode": e.get("mode"),
            "readable": e.get("readable"),
            "writable": e.get("writable"),
            "source_root": inv.get("input_root"),
            "sha256": e.get("sha256"),
        })

    journal_path = cat / "operations.jsonl"
    journal_lines = journal_path.read_text(encoding="utf-8").splitlines() if journal_path.exists() else []

    unresolved = []
    for e in entries:
        if e["status"] != "ok":
            unresolved.append({"item": e["relpath"], "reason": e["status"],
                               "next_step": "人工复核该文件的可解析性后重跑 extract_meta"})
        elif e["disposition"] == "review":
            unresolved.append({"item": e["relpath"], "reason": e.get("flags") or "review",
                               "next_step": "确认类型后移出 _review"})
    for fam in vg.get("families", []):
        for c in fam.get("conflicts", []):
            unresolved.append({"item": fam["family_id"], "reason": f"conflict:{c}",
                               "next_step": "人工裁决 canonical"})

    manifest = {
        "case_id": case_id_of(case),
        "input_root": inv.get("input_root"),
        "counts": {
            "input_files": len(entries),
            "organized": sum(1 for e in entries if e.get("library_path")),
            "ok": sum(1 for e in entries if e["status"] == "ok"),
        },
        "files": entries,
        "coverage": {
            "file_types": {"counts": dict(type_counts), "items": sorted(type_counts)},
            "metadata_fields": meta_coverage,
            "directory_levels": dir_levels,
            "duplicate_files": dups if dups else [],
            "version_differences": version_diff if version_diff else [],
            "permissions_and_provenance": perm_sources,
        },
        "operations": {
            "journal": "00_catalog/operations.jsonl",
            "journal_entries": len(journal_lines),
            "rollback": "python3 scripts/rollback.py --out <output-dir>",
        },
        "unresolved": unresolved,
    }
    write_json(cat / "final_manifest.json", manifest)

    tsv = cat / "manifest.tsv"
    with open(tsv, "w", encoding="utf-8") as f:
        f.write("relpath\tlibrary_path\tdisposition\trole\tsha256\tyear\tdoi\ttitle\n")
        for e in entries:
            f.write("{}\t{}\t{}\t{}\t{}\t{}\t{}\t{}\n".format(
                e["relpath"], e.get("library_path") or "", e.get("disposition") or "",
                e.get("role") or "", e.get("sha256") or "",
                e["metadata"]["year"].get("value") or "",
                e["metadata"]["doi"].get("value") or "",
                (e["metadata"]["title"].get("value") or "").replace("\t", " ")))

    log_line(work, f"- build_manifest: entries={len(entries)} unresolved={len(unresolved)} "
                   f"version_families_multi={len(version_diff)} duplicates={len(dups)}")
    print(f"final_manifest.json: {len(entries)} entries, unresolved={len(unresolved)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
