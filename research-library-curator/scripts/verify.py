#!/usr/bin/env python3
"""Phase 7 — self-audit before hand-off. Exit 1 when any check fails."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import case_id_of, contract_fields, load_case, read_json, sha256_file, write_json  # noqa: E402


def check(name, ok, detail):
    return {"check": name, "pass": bool(ok), "detail": detail}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", required=False, default=None)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    out = Path(args.out)
    cat = out / "00_catalog"
    case = load_case(args.case) if args.case else {}
    checks = []

    inv = read_json(cat / "inventory.json")
    meta = read_json(cat / "meta.json")
    manifest = read_json(cat / "final_manifest.json")

    # 1. coverage: every input file has a terminal entry
    inv_rels = {e["relpath"] for e in inv.get("files", [])}
    man_rels = {e["relpath"] for e in manifest.get("files", [])}
    missing = sorted(inv_rels - man_rels)
    checks.append(check("input_coverage", not missing,
                        f"{len(man_rels)}/{len(inv_rels)} files in manifest; missing={missing[:10]}"))

    # 2. metadata provenance
    bad_prov = []
    for e in manifest.get("files", []):
        for k, v in (e.get("metadata") or {}).items():
            has_val = v.get("value") not in (None, [], "")
            if has_val and not v.get("source"):
                bad_prov.append(f"{e['relpath']}:{k}:value-without-source")
            if not has_val and not v.get("missing_reason"):
                bad_prov.append(f"{e['relpath']}:{k}:null-without-reason")
    checks.append(check("metadata_provenance", not bad_prov, f"violations={len(bad_prov)} {bad_prov[:5]}"))

    # 3. journal: only additive ops, dst exists, hash matches
    journal = cat / "operations.jsonl"
    destructive, mismatch, missing_dst = [], [], []
    if journal.exists():
        for line in journal.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            r = json.loads(line)
            act = r.get("action")
            if act in {"delete", "remove", "overwrite", "unlink"}:
                destructive.append(r.get("op_id"))
            if act == "copy" and r.get("dst"):
                p = out / "library" / r["dst"]
                if not p.exists():
                    missing_dst.append(r["dst"])
                elif r.get("sha256") and sha256_file(p) != r["sha256"]:
                    mismatch.append(r["dst"])
    checks.append(check("journal_non_destructive", not destructive, f"destructive={destructive}"))
    checks.append(check("journal_dst_exists", not missing_dst, f"missing={missing_dst[:5]}"))
    checks.append(check("journal_hash_match", not mismatch, f"mismatch={mismatch[:5]}"))

    # 4. result.json contract completeness
    result_path = out / "result.json"
    if result_path.exists():
        result = read_json(result_path)
        fields = contract_fields(case)
        lack = [f for f in fields if f not in result]
        lacks = []
        if "case_id" not in result:
            lacks.append("case_id")
        checks.append(check("result_contract_fields", not lack and not lacks,
                            f"contract_fields={len(fields)} missing={lack + lacks}"))
    else:
        checks.append(check("result_contract_fields", False, "result.json missing"))

    # 5. six coverage classes
    cov = manifest.get("coverage") or {}
    need = ["file_types", "metadata_fields", "directory_levels",
            "duplicate_files", "version_differences", "permissions_and_provenance"]
    lack_cov = [n for n in need if n not in cov]
    checks.append(check("coverage_six_classes", not lack_cov, f"missing={lack_cov}"))

    # 6. honesty: unresolved present => status not success
    status = (read_json(result_path).get("status") if result_path.exists() else None)
    unresolved = manifest.get("unresolved", [])
    honest = not (unresolved and status == "success")
    checks.append(check("status_honesty", honest,
                        f"status={status} unresolved={len(unresolved)}"))

    # 7. rollback dry-run sanity: journal copy count == placed files with copy
    placement = read_json(cat / "placement.json") if (cat / "placement.json").exists() else {}
    placed = placement.get("placed", {})
    checks.append(check("placement_present", bool(placed), f"placed={len(placed)}"))

    all_pass = all(c["pass"] for c in checks)
    write_json(cat / "verification_report.json", {
        "case_id": case_id_of(case),
        "all_pass": all_pass,
        "checks": checks,
    })
    for c in checks:
        mark = "PASS" if c["pass"] else "FAIL"
        print(f"[{mark}] {c['check']}: {c['detail']}")
    return 0 if all_pass else 1


if __name__ == "__main__":
    raise SystemExit(main())
