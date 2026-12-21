#!/usr/bin/env python3
"""Deterministic checks on a built result.json.

Reports locatable facts only: ids, fields, numbers, citations, units, negation,
strength, status markers, id prefixes and locked strings. It never decides
semantic fidelity. Exit code is always 0; read `verdict`.
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

OUTER = ["case_id", "result", "evidence", "status", "uncertainties"]
PASSAGE = ["id", "original", "replacement", "rewrite", "issue", "change", "change_note",
           "features_fixed", "guard_points", "ledger", "fidelity_checklist"]
NUM_RE = re.compile(r"(?<![\w])\d+(?:\.\d+)?\s*(?:%|‰|kg|km|cm|mm|m|s|h|℃|°C|年|月|日|个|次|倍)?")
CITE_RE = re.compile(r"\[\s*\d+\s*\]|\(\s*[A-Za-z\u4e00-\u9fff][^()]{0,60}?\d{4}[^()]{0,40}?\)|（[^（）]{0,60}?\d{4}[^（）]{0,40}?）")
REF_RE = re.compile(r"(?:图|表|式|Fig\.?|Table|Eq\.?)\s*[\(（]?\d+[\)）]?")
ID_PREFIX_RE = re.compile(r"^\s*[【\[]?E0[1-9][】\]]?\s*(?:[:：、.．\-—]\s*|\s+)")
NEG_RE = re.compile(r"不(?!断|仅|过)|未|无(?!人机|机|线|论|疑)|仅|只|所有|not|only|all|no\b|never", re.I)
STRONG_RE = re.compile(r"证明|证实|显著|必然|完全|有力地|key determinant|strongly proves|significantly|definitely", re.I)
HEDGE_RE = re.compile(r"可能|提示|部分|尚待|may|might|suggest|appear", re.I)
PLAN_RE = re.compile(r"拟|将|计划|预计|待|尚未|plan|will|expected|pending", re.I)
DONE_RE = re.compile(r"已验证|已确定|已完成|结果显示|证实了|showed|demonstrated|confirmed", re.I)
CHECKLIST_STATUS = {"preserved", "deleted (repeat)", "deleted (stock phrasing)", "bounded", "needs author check"}


def _tokens(text: str) -> list[str]:
    return ([m.group(0).strip() for m in NUM_RE.finditer(text)]
            + [m.group(0).strip() for m in CITE_RE.finditer(text)]
            + [m.group(0).strip() for m in REF_RE.finditer(text)])


def _squash(text: str) -> str:
    return re.sub(r"\s+", "", text).replace("（", "(").replace("）", ")")


def _unique_marks(pattern, text) -> set[str]:
    return {m.group(0).lower() for m in pattern.finditer(text)}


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

    errors, reviews, checked = [], [], []
    add = lambda code, msg, dest=errors: dest.append(f"{code}: {msg}")

    for field in OUTER:
        if field not in result:
            add("missing_field", f"outer field {field} missing")
    if result.get("case_id") and case.get("case_id") and result["case_id"] != case["case_id"]:
        add("case_id_mismatch", f"{result['case_id']} != {case['case_id']}")
    if result.get("status") not in ("success", "partial", "undetermined", "failed"):
        add("bad_status", str(result.get("status")))
    if inputs.get("ambiguous"):
        add("ambiguous_case", "multiple case candidates; rerun with --case-id", reviews)

    res = result.get("result", {})
    if not isinstance(res, dict):
        add("bad_result", "result must be an object keyed by target id")
        res = {}

    for tid, t in source.items():
        if tid not in res:
            add("target_missing", tid)
            continue
        p = res[tid]
        for field in PASSAGE:
            if field not in p:
                add("missing_field", f"{tid}: {field}")
        rep = p.get("replacement", "")
        if not isinstance(rep, str) or not rep.strip():
            add("empty_replacement", tid)
            continue
        orig = p.get("original", "")
        if orig != t.get("original", ""):
            add("original_mismatch", tid)
        if ID_PREFIX_RE.search(rep):
            add("id_prefix_in_rewrite", tid, reviews)
        if p.get("rewrite") and p["rewrite"] != rep:
            add("rewrite_alias_mismatch", tid, reviews)

        repl_squashed = _squash(rep)
        orig_squashed = _squash(t.get("original", ""))
        missing = [tok for tok in _tokens(t.get("original", "")) if _squash(tok) not in repl_squashed]
        if missing:
            add("literal_lost", f"{tid}: {missing}")
        added = [tok for tok in _tokens(rep) if _squash(tok) not in orig_squashed]
        if added:
            add("literal_added", f"{tid}: {added}", reviews)

        # negation, strength, hedging, status
        neg_o, neg_r = _unique_marks(NEG_RE, t.get("original", "")), _unique_marks(NEG_RE, rep)
        if neg_o - neg_r:
            add("negation_lost", f"{tid}: {sorted(neg_o - neg_r)}")
        if neg_r - neg_o:
            add("negation_added", f"{tid}: {sorted(neg_r - neg_o)}", reviews)
        strong_o, strong_r = _unique_marks(STRONG_RE, t.get("original", "")), _unique_marks(STRONG_RE, rep)
        if strong_r - strong_o:
            add("strength_added", f"{tid}: {sorted(strong_r - strong_o)}")
        hedge_o, hedge_r = _unique_marks(HEDGE_RE, t.get("original", "")), _unique_marks(HEDGE_RE, rep)
        if hedge_o - hedge_r:
            add("hedge_lost", f"{tid}: {sorted(hedge_o - hedge_r)}", reviews)
        plan_o, plan_r = _unique_marks(PLAN_RE, t.get("original", "")), _unique_marks(PLAN_RE, rep)
        if plan_o - plan_r:
            add("plan_status_lost", f"{tid}: {sorted(plan_o - plan_r)}")
        done_o, done_r = _unique_marks(DONE_RE, t.get("original", "")), _unique_marks(DONE_RE, rep)
        if done_r - done_o:
            add("done_added", f"{tid}: {sorted(done_r - done_o)}")

        ratio = len(rep) / max(1, len(t.get("original", "")))
        if ratio < 0.45:
            add("too_short", f"{tid}: ratio={ratio:.2f}", reviews)
        if ratio > 1.8:
            add("too_long", f"{tid}: ratio={ratio:.2f}", reviews)

        checklist = p.get("fidelity_checklist", [])
        if not isinstance(checklist, list) or not checklist:
            add("checklist_missing", tid)
        elif len(checklist) < 3:
            add("checklist_thin", f"{tid}: {len(checklist)} rows", reviews)
        else:
            for i, row in enumerate(checklist):
                if not isinstance(row, dict):
                    add("checklist_bad_row", f"{tid}:{i}")
                    continue
                if row.get("status") not in CHECKLIST_STATUS:
                    add("checklist_bad_status", f"{tid}:{i}={row.get('status')}")
                if not row.get("item"):
                    add("checklist_no_item", f"{tid}:{i}", reviews)
                oq, rq = row.get("original_quote", ""), row.get("revised_quote", "")
                if oq and _squash(oq) not in orig_squashed:
                    add("quote_not_in_original", f"{tid}:{i}", reviews)
                if rq and _squash(rq) not in repl_squashed:
                    add("quote_not_in_replacement", f"{tid}:{i}", reviews)
        if not p.get("issue") or not p.get("change"):
            add("diagnosis_missing", tid, reviews)

        for c in t.get("comments", []):
            for m in re.findall(r"[\"'\u201c\u201d\u300c\u300d]([^\"'\u201c\u201d\u300c\u300d]{3,40})[\"'\u201c\u201d\u300c\u300d]", c.get("text", "")):
                if m in t.get("original", "") and _squash(m) not in repl_squashed:
                    add("locked_phrase_lost", f"{tid}: {m}")
        checked.append(tid)

    extra = [k for k in res if k not in source]
    if extra:
        add("extra_target_ids", str(extra), reviews)

    hits = _credential_like(json.dumps(result, ensure_ascii=False))
    if hits:
        add("credential_like", ", ".join(hits))

    verdict = "fail" if errors else ("review" if reviews else "pass")
    report = {
        "schema_version": "faithful-rewrite-validation/v2",
        "verdict": verdict,
        "ok": not errors,
        "checked_targets": checked,
        "errors": errors,
        "review": reviews,
        "note": "Deterministic checks only; semantic fidelity must be judged manually.",
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
