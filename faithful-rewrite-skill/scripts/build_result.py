#!/usr/bin/env python3
"""Assemble /app/output/result.json from model-authored rewrites.

Usage:
  python3 build_result.py --inputs inputs.json --template work/rewrites.json
  python3 build_result.py --inputs inputs.json --rewrites work/rewrites.json --out /app/output/result.json

Rewrites JSON accepted shapes:
  {"case_id":"C01","passages":[{...}],"evidence":[...],"status":"success","uncertainties":[]}
  {"C01": {"passages":[...]}}
  [ {"target_id":"E01", ...}, ... ]
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

PASSAGE_FIELDS = ["original", "replacement", "editor_request", "ledger",
                  "fidelity_checklist", "changes", "notes"]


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
        result[tid] = item

    missing = [tid for tid in source if tid not in result]
    if missing:
        warnings.append("missing target ids: " + ",".join(missing))

    payload = {
        "case_id": spec.get("case_id") or case.get("case_id", ""),
        "result": result,
        "evidence": spec.get("evidence", []),
        "status": spec.get("status", "success"),
        "uncertainties": list(spec.get("uncertainties", [])) + warnings,
        "build_notes": {
            "schema_version": "faithful-rewrite-result/v1",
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
