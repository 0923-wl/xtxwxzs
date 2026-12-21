#!/usr/bin/env python3
"""Assemble /app/output/result.json from model-authored rewrites.

Usage:
  python3 build_result.py --inputs inputs.json --template work/rewrites.json
  python3 build_result.py --inputs inputs.json --rewrites work/rewrites.json --out /app/output/result.json
"""
from __future__ import annotations

import argparse
import datetime
import json
import re
from pathlib import Path

ID_PREFIX_RE = re.compile(r"^\s*[【\[]?E0[1-9][】\]]?\s*(?:[:：、.．\-—]\s*|\s+)?")

PASSAGE_FIELDS = ["original", "replacement", "editor_request", "ledger",
                  "fidelity_checklist", "changes", "notes"]
STATUS_MAP = {
    "answered": "success", "input_error": "undetermined",
    "unable_to_determine": "undetermined", "partial": "partial",
    "success": "success", "undetermined": "undetermined", "failed": "failed",
}


def _strip_prefix(text: str) -> str:
    if not isinstance(text, str):
        return text
    return ID_PREFIX_RE.sub("", text, count=1)


def _norm_rewrites(obj, inputs):
    cases = inputs.get("cases", [])
    if isinstance(obj, list):
        return {"case_id": cases[0]["case_id"] if cases else "", "passages": obj,
                "evidence": [], "status": "success", "uncertainties": []}
    if isinstance(obj, dict) and "passages" in obj:
        return obj
    if isinstance(obj, dict) and len(obj) == 1:
        key = next(iter(obj))
        val = obj[key]
        if isinstance(val, dict) and "passages" in val:
            out = dict(val)
            out.setdefault("case_id", key)
            return out
    if isinstance(obj, dict) and any(k.startswith("E0") for k in obj):
        return {"case_id": cases[0]["case_id"] if cases else "",
                "passages": [dict(v, target_id=k) if isinstance(v, dict) else {"target_id": k}
                             for k, v in obj.items()],
                "evidence": [], "status": "success", "uncertainties": []}
    return {"case_id": "", "passages": [], "evidence": [], "status": "failed",
            "uncertainties": ["rewrites JSON has an unrecognised shape"]}


def _template(inputs):
    cases = inputs.get("cases", [])
    out = []
    for c in cases:
        out.append({
            "case_id": c.get("case_id", ""),
            "evidence": [],
            "status": "success",
            "uncertainties": [],
            "passages": [{
                "target_id": t["target_id"],
                "original": t["original"],
                "replacement": "",
                "editor_request": " | ".join(x.get("text", "") for x in t.get("comments", [])),
                "ledger": [],
                "fidelity_checklist": [],
                "changes": [],
                "notes": "",
            } for t in c.get("targets", [])],
        })
    return out[0] if len(out) == 1 else out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--inputs", required=True)
    ap.add_argument("--rewrites")
    ap.add_argument("--template")
    ap.add_argument("--out", default="/app/output/result.json")
    args = ap.parse_args()

    inputs = json.loads(Path(args.inputs).read_text(encoding="utf-8"))
    if args.template:
        Path(args.template).parent.mkdir(parents=True, exist_ok=True)
        Path(args.template).write_text(
            json.dumps(_template(inputs), ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps({"template": str(args.template)}, ensure_ascii=False))
        return 0

    if not args.rewrites:
        ap.error("provide --rewrites or --template")
    raw = json.loads(Path(args.rewrites).read_text(encoding="utf-8"))
    spec = _norm_rewrites(raw, inputs)
    cases = inputs.get("cases", [])
    case = cases[0] if cases else {}
    source = {t["target_id"]: t for t in case.get("targets", [])}

    result = {}
    fidelity_table = []
    warnings = []
    for p in spec.get("passages", []):
        tid = str(p.get("target_id") or p.get("id") or "")
        if not tid:
            warnings.append("passage without target_id skipped")
            continue
        item = {}
        for field in PASSAGE_FIELDS:
            val = p.get(field)
            if field == "original" and not val and tid in source:
                val = source[tid]["original"]
            if val is None:
                val = "" if field in ("original", "replacement", "editor_request", "notes") else []
            item[field] = val
        if tid in source and item["original"] != source[tid]["original"]:
            warnings.append(f"{tid}: original differs from Word; using Word text")
            item["original"] = source[tid]["original"]

        rep = p.get("replacement") or p.get("rewrite") or ""
        if isinstance(rep, str):
            cleaned = _strip_prefix(rep)
            if cleaned != rep:
                warnings.append(f"{tid}: removed numbered prefix from replacement")
            item["replacement"] = cleaned
        item["rewrite"] = item["replacement"]
        item["id"] = tid
        item["kept_unchanged"] = bool(p.get("kept_unchanged", False))
        item["issue"] = p.get("issue", "")
        item["change"] = p.get("change", "")
        item["change_note"] = p.get("change_note") or item["notes"] or item["change"]
        item["features_fixed"] = p.get("features_fixed", [])
        item["guard_points"] = p.get("guard_points") or item["ledger"]
        item["location"] = p.get("location") or (source[tid].get("location") if tid in source else "")
        item["review_flag"] = p.get("review_flag", "")

        if isinstance(item["fidelity_checklist"], list):
            for row in item["fidelity_checklist"]:
                if isinstance(row, dict):
                    fidelity_table.append({
                        "id": tid,
                        "item": row.get("item", ""),
                        "status": row.get("status", ""),
                        "original_quote": row.get("original_quote", ""),
                        "revised_quote": row.get("revised_quote", ""),
                    })
        result[tid] = item

    missing = [tid for tid in source if tid not in result]
    if missing:
        warnings.append("missing target ids: " + ",".join(missing))

    status = STATUS_MAP.get(str(spec.get("status", "success")).lower(), "partial")
    uncertainties = list(spec.get("uncertainties", [])) + warnings
    payload = {
        "case_id": spec.get("case_id") or case.get("case_id", ""),
        "status": status,
        "result": result,
        "evidence": spec.get("evidence", []),
        "uncertainties": uncertainties,
        "fidelity_table": fidelity_table,
        "run_record": {
            "schema_version": "faithful-rewrite-run/v1",
            "built_at": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
            "inputs": str(args.inputs),
            "case_candidates": inputs.get("case_candidates", []),
            "ambiguous": bool(inputs.get("ambiguous", False)),
            "selected_case_id": inputs.get("selected_case_id", ""),
            "docx_sha256": (case.get("material", {}).get("actual_sha256") or "")[:16],
            "sha256_match": case.get("material", {}).get("sha256_match", False),
            "target_count": len(result),
            "warnings": warnings,
        },
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"out": str(out), "case_id": payload["case_id"],
                      "targets": sorted(result), "warnings": warnings}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
