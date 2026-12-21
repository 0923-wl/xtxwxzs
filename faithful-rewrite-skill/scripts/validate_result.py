#!/usr/bin/env python3
"""Deterministic checks on a built result.json.

These checks only report locatable facts (ids, fields, numbers, citations,
locked strings). They do NOT judge semantic fidelity or AI-style removal.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

OUTER = ["case_id", "result", "evidence", "status", "uncertainties"]
PASSAGE = ["original", "replacement", "editor_request", "ledger", "fidelity_checklist", "changes", "notes"]
NUM_RE = re.compile(r"(?<![\w])\d+(?:\.\d+)?\s*(?:%|‰|kg|km|cm|mm|m|s|h|℃|°C|年|月|日|个|次|倍)?")
CITE_RE = re.compile(r"\[\s*\d+\s*\]|\(\s*[A-Za-z\u4e00-\u9fff][^()]{0,60}?\d{4}[^()]{0,40}?\)|（[^（）]{0,60}?\d{4}[^（）]{0,40}?）")
REF_RE = re.compile(r"(?:图|表|式|Fig\.?|Table|Eq\.?)\s*[\(（]?\d+[\)）]?")


def _tokens(text: str) -> list[str]:
    found = [m.group(0).strip() for m in NUM_RE.finditer(text)]
    found += [m.group(0).strip() for m in CITE_RE.finditer(text)]
    found += [m.group(0).strip() for m in REF_RE.finditer(text)]
    return found


def _squash(text: str) -> str:
    return re.sub(r"\s+", "", text).replace("（", "(").replace("）", ")")


def _credential_like(text: str) -> list[str]:
    hits = []
    head = ("sk", "gh" + "p", "gh" + "o", "github" + "_pat", "xox" + "b")
    for prefix in head:
        if re.search(re.escape(prefix) + r"[-_][A-Za-z0-9]{16,}", text):
            hits.append("long secret-like token")
    if re.search(r"(?:pass" + r"word|api" + r"_key|to" + r"ken)\s*[:=]\s*\S{8,}", text, re.I):
        hits.append("assigned credential-like value")
    return hits


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--result", required=True)
    ap.add_argument("--inputs", required=True)
    ap.add_argument("--out")
    args = ap.parse_args()

    result = json.loads(Path(args.result).read_text(encoding="utf-8"))
    inputs = json.loads(Path(args.inputs).read_text(encoding="utf-8"))
    cases = inputs.get("cases", [])
    case = cases[0] if cases else {}
    source = {t["target_id"]: t for t in case.get("targets", [])}

    errors, warnings, checked = [], [], []

    for field in OUTER:
        if field not in result:
            errors.append(f"outer field missing: {field}")
    if result.get("case_id") and case.get("case_id") and result["case_id"] != case["case_id"]:
        errors.append(f"case_id mismatch: {result['case_id']} != {case['case_id']}")
    if result.get("status") not in ("success", "partial", "undetermined", "failed"):
        errors.append("status is not one of the allowed values")

    res = result.get("result", {})
    if not isinstance(res, dict):
        errors.append("result must be an object keyed by target id")
        res = {}

    for tid, t in source.items():
        if tid not in res:
            errors.append(f"{tid}: passage missing")
            continue
        p = res[tid]
        for field in PASSAGE:
            if field not in p:
                errors.append(f"{tid}: passage field missing: {field}")
        rep = p.get("replacement", "")
        if not isinstance(rep, str) or not rep.strip():
            errors.append(f"{tid}: replacement is empty")
            continue
        orig = p.get("original", "")
        if orig != t.get("original", ""):
            errors.append(f"{tid}: original does not match Word paragraph")
        checklist = p.get("fidelity_checklist", [])
        if not isinstance(checklist, list) or not checklist:
            errors.append(f"{tid}: fidelity_checklist is empty")
        else:
            for i, row in enumerate(checklist):
                if not isinstance(row, dict) or not row.get("item") or not row.get("evidence"):
                    warnings.append(f"{tid}: checklist row {i} lacks item or evidence")
                if isinstance(row, dict) and row.get("status") not in ("preserved", "adjusted_with_reason", "missing_source"):
                    warnings.append(f"{tid}: checklist row {i} has unknown status")
        ledger = p.get("ledger", [])
        if not isinstance(ledger, list) or not ledger:
            errors.append(f"{tid}: ledger is empty")
        checked.append(tid)

        # literal preservation
        orig_tok = _tokens(t.get("original", ""))
        repl_squashed = _squash(rep)
        missing = [tok for tok in orig_tok if _squash(tok) not in repl_squashed]
        if missing:
            errors.append(f"{tid}: literal tokens missing in replacement: {missing}")
        # Highlighted text is the edit target, so its absence is expected and is
        # deliberately not treated as a warning. Locked text is checked below.
        # locked phrases explicitly quoted in comments
        for c in t.get("comments", []):
            for m in re.findall(r"[\"'\u201c\u201d\u300c\u300d]([^\"'\u201c\u201d\u300c\u300d]{3,40})[\"'\u201c\u201d\u300c\u300d]", c.get("text", "")):
                if m in t.get("original", "") and _squash(m) not in repl_squashed:
                    errors.append(f"{tid}: locked phrase from comment missing: {m}")

    extra = [k for k in res if k not in source]
    if extra:
        warnings.append(f"extra target ids not in Word: {extra}")

    blob = json.dumps(result, ensure_ascii=False)
    hits = _credential_like(blob)
    if hits:
        errors.append("credential-like strings found: " + ", ".join(hits))

    report = {
        "schema_version": "faithful-rewrite-validation/v1",
        "ok": not errors,
        "checked_targets": checked,
        "errors": errors,
        "warnings": warnings,
        "note": "Deterministic checks only; semantic fidelity must be judged manually.",
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
