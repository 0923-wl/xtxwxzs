#!/usr/bin/env python3
"""Discover the case input, read Word targets, and write one work JSON.

Usage:
  python3 inspect_inputs.py --root /app --case-id C01 --out /app/work/inputs.json

Only the standard library is used. Source material is never modified.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from docx_read import read_docx  # noqa: E402

SKIP_DIRS = {".git", "node_modules", "__pycache__", ".tools", "site-packages"}
CASE_RE = re.compile(r"(?:^|[\\/])([CP]\d{2})(?:[\\/]|$)")
TARGET_RE = re.compile(r"E0[1-9]")
NUM_RE = re.compile(r"(?<![\w])\d+(?:\.\d+)?\s*(?:%|‰|kg|km|cm|mm|m|s|h|℃|°C|年|月|日|个|次|倍)?")
CITE_RE = re.compile(r"\[\s*\d+\s*\]|\(\s*[A-Za-z\u4e00-\u9fff][^()]{0,60}?\d{4}[^()]{0,40}?\)|（[^（）]{0,60}?\d{4}[^（）]{0,40}?）")
LOCK_RE = re.compile(r"逐字|不得修改|keep verbatim|原样保留|锁定|do not (?:change|alter)")
KEEP_RE = re.compile(r"拟|将|计划|预计|待|尚未|plan|will|expected|pending|可能|提示|may|suggest|不|未|无|仅|只|所有|not|only|all", re.I)


def _iter_files(root: Path, pattern: str, limit: int = 4000):
    try:
        paths = root.rglob(pattern)
    except Exception:
        return []
    out = []
    for p in paths:
        if any(part in SKIP_DIRS for part in p.parts):
            continue
        out.append(p)
        if len(out) >= limit:
            break
    return out


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _read_text(path: Path | None) -> str:
    if path is None or not path.exists():
        return ""
    try:
        return path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return path.read_text(encoding="utf-8", errors="replace")


def _resolve_docx(case_json: Path, material: dict, roots: list[Path]) -> tuple[Path | None, str]:
    rel = material.get("path") or material.get("filename") or ""
    if rel:
        direct = (case_json.parent / rel).resolve()
        if direct.exists():
            return direct, "input_json_relative"
    name = material.get("filename") or Path(rel).name
    if name:
        for root in roots:
            for p in _iter_files(root, name):
                return p, "filename_search"
    for root in roots:
        for p in _iter_files(root, "*.docx"):
            if p.parent == case_json.parent or p.parent.parent == case_json.parent:
                return p, "case_directory_search"
    return None, "not_found"


def _resolve_common(case_json: Path, declared, filename: str, roots: list[Path]) -> Path | None:
    if declared:
        direct = (case_json.parent / declared).resolve()
        if direct.exists():
            return direct
    for root in roots:
        for p in _iter_files(root, filename):
            return p
    return None


def _tokens(text: str) -> dict:
    keep = [m.group(0).strip() for m in NUM_RE.finditer(text)]
    keep += [m.group(0).strip() for m in CITE_RE.finditer(text)]
    marks = sorted(set(m.group(0).strip() for m in KEEP_RE.finditer(text)))
    return {"keep_exact": keep, "status_hedge_negation": marks}


def _build_case(case_json: Path, roots: list[Path]) -> dict:
    try:
        data = json.loads(case_json.read_text(encoding="utf-8"))
    except Exception as exc:
        return {"case_id": case_json.parent.name, "input_json": str(case_json),
                "error": f"cannot parse input.json: {exc}", "targets": []}

    case_id = data.get("case_id") or case_json.parent.name
    material = data.get("material") or {}
    docx_path, resolution = _resolve_docx(case_json, material, roots)
    common_task = _resolve_common(case_json, data.get("common_task"), "task-instruction.txt", roots)
    common_output = _resolve_common(case_json, data.get("common_output"), "output-requirements.md", roots)
    actual_sha = _sha256(docx_path) if docx_path else ""
    expected_sha = material.get("sha256", "")

    case = {
        "case_id": case_id,
        "difficulty": data.get("difficulty", ""),
        "input_json": str(case_json),
        "case_path": str(case_json),
        "case_specific_instruction": data.get("case_specific_instruction", ""),
        "instruction": data.get("instruction", ""),
        "common_task": _read_text(common_task),
        "common_output": _read_text(common_output),
        "common_task_path": str(common_task) if common_task else "",
        "common_output_path": str(common_output) if common_output else "",
        "material": {
            "filename": material.get("filename", ""),
            "relative_path": material.get("path", ""),
            "expected_sha256": expected_sha,
            "resolved_path": str(docx_path) if docx_path else "",
            "resolution": resolution,
            "actual_sha256": actual_sha,
            "sha256_match": bool(expected_sha) and actual_sha.lower() == expected_sha.lower(),
            "available": bool(docx_path),
        },
        "targets": [],
        "paragraph_count": 0,
        "unnumbered_paragraphs": 0,
        "locked_paragraphs": [],
        "tables": [],
        "notes": [],
    }
    if docx_path is None:
        case["error"] = "Word material not found; targets cannot be extracted"
        case["notes"].append("未找到 Word；不得按题面描述重建正文，按 undetermined 交付。")
        return case

    try:
        book = read_docx(docx_path)
    except Exception as exc:
        case["error"] = f"cannot read Word material: {exc}"
        return case

    paras = book["paragraphs"]
    comments = book["comments"]
    case["paragraph_count"] = len(paras)
    case["unnumbered_paragraphs"] = sum(1 for p in paras if not p["target_ids"])
    case["tables"] = [p for p in paras if "/table/" in p["path"]]

    for p in paras:
        if not p["target_ids"] and LOCK_RE.search(p["text"]):
            case["locked_paragraphs"].append({"paragraph_index": p["index"], "text": p["text"][:300]})

    for p in book["targets"]:
        idx = p["index"]
        before = [x["text"] for x in paras[max(0, idx - 2):idx] if x["text"].strip()]
        after = [x["text"] for x in paras[idx + 1:idx + 3] if x["text"].strip()]
        attached = []
        for cid in p["comment_ids"]:
            c = comments.get(cid)
            attached.append(c if c else {"id": cid, "author": "", "text": ""})
        comment_text = " ".join(c.get("text", "") for c in attached)
        locked_hints = [m.group(0) for m in LOCK_RE.finditer(p["text"] + " " + comment_text)]
        toks = _tokens(p["text"])
        case["targets"].append({
            "case_id": case_id,
            "target_id": p["target_ids"][0],
            "all_target_ids": p["target_ids"],
            "paragraph_index": idx,
            "location": f"para_idx={idx}",
            "original": p["text"],
            "highlighted": p["highlighted"],
            "comments": attached,
            "context_before": before,
            "context_after": after,
            "style": p["style"],
            "source_path": str(docx_path),
            "keep_exact": toks["keep_exact"],
            "status_hedge_negation": toks["status_hedge_negation"],
            "locked_hints": locked_hints,
            "keep_as_is_hint": bool(re.search(r"已清楚|可保留|原样保留|keep as is", p["text"] + " " + comment_text)),
        })
    if case["material"]["expected_sha256"] and not case["material"]["sha256_match"]:
        case["notes"].append("Word 哈希与 input.json 声明不符；照常处理并写入 uncertainties。")
    return case


def _infer_case_id(roots: list[Path], explicit: str | None) -> tuple[str | None, bool]:
    if explicit:
        return explicit, False
    env = os.environ.get("CASE_ID") or os.environ.get("PLAYGROUND_CASE_ID")
    if env:
        return env, False
    found = set()
    for root in roots:
        for m in CASE_RE.finditer(str(root)):
            found.add(m.group(1))
    if len(found) == 1:
        return found.pop(), False
    return None, len(found) > 1


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", action="append", default=[])
    ap.add_argument("--case-id", default=None)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    roots = [Path(r).resolve() for r in (args.root or ["/app"])]
    roots = [r for r in roots if r.exists()]
    if not roots:
        print(json.dumps({"error": "no scan root exists", "roots": [str(r) for r in roots]}, ensure_ascii=False))
        return 0

    shown_id, inferred_ambiguous = _infer_case_id(roots, args.case_id)

    found = []
    seen = set()
    for root in roots:
        for p in _iter_files(root, "input.json"):
            if p in seen:
                continue
            seen.add(p)
            try:
                obj = json.loads(p.read_text(encoding="utf-8"))
            except Exception:
                continue
            if isinstance(obj, dict) and "material" in obj and ("case_id" in obj or "question_id" in obj):
                found.append(p)

    all_cases = [_build_case(p, roots) for p in sorted(found)]
    candidates = [c.get("case_id", "") for c in all_cases if c.get("targets")]
    ambiguous = inferred_ambiguous or (len(candidates) > 1 and not shown_id)
    if shown_id and shown_id in candidates:
        cases = [c for c in all_cases if c.get("case_id") == shown_id]
    elif shown_id and candidates and shown_id not in candidates:
        cases = all_cases
        ambiguous = True
    else:
        cases = all_cases

    notes = []
    if ambiguous:
        notes.append(f"发现 {len(candidates)} 个候选案例：{candidates}；请用 --case-id 指定编号后重跑，不要静默选用第一个。")
    for c in cases:
        notes.extend(c.get("notes", []))

    payload = {
        "schema_version": "faithful-rewrite-inputs/v2",
        "scan_roots": [str(r) for r in roots],
        "requested_case_id": shown_id or "",
        "case_candidates": candidates,
        "ambiguous": ambiguous,
        "selected_case_id": cases[0]["case_id"] if len(cases) == 1 else "",
        "case_count": len(cases),
        "cases": cases,
        "notes": notes,
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({
        "out": str(out),
        "ambiguous": ambiguous,
        "case_candidates": candidates,
        "cases": [{"case_id": c["case_id"], "targets": len(c["targets"]),
                   "material": c["material"]["available"], "error": c.get("error", "")} for c in cases],
        "notes": notes,
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
