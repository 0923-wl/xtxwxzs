#!/usr/bin/env python3
"""Discover case inputs, read Word targets, and write a single work JSON.

Usage:
  python3 inspect_inputs.py --root /app --out /app/work/inputs.json

Only the standard library is used. The script never edits source material.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from docx_read import read_docx  # noqa: E402

SKIP_DIRS = {".git", "node_modules", "__pycache__", ".tools", "site-packages"}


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
    return None, "not_found"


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

    case = {
        "case_id": case_id,
        "difficulty": data.get("difficulty", ""),
        "input_json": str(case_json),
        "case_specific_instruction": data.get("case_specific_instruction", ""),
        "instruction": data.get("instruction", ""),
        "common_task": _read_text(common_task),
        "common_output": _read_text(common_output),
        "common_task_path": str(common_task) if common_task else "",
        "common_output_path": str(common_output) if common_output else "",
        "material": {
            "filename": material.get("filename", ""),
            "relative_path": material.get("path", ""),
            "expected_sha256": material.get("sha256", ""),
            "resolved_path": str(docx_path) if docx_path else "",
            "resolution": resolution,
            "actual_sha256": _sha256(docx_path) if docx_path else "",
            "available": bool(docx_path),
        },
        "targets": [],
        "paragraph_count": 0,
        "unnumbered_paragraphs": 0,
    }
    if docx_path is None:
        case["error"] = "Word material not found; targets cannot be extracted"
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

    for p in book["targets"]:
        idx = p["index"]
        before = [x["text"] for x in paras[max(0, idx - 2):idx] if x["text"].strip()]
        after = [x["text"] for x in paras[idx + 1:idx + 3] if x["text"].strip()]
        attached = []
        for cid in p["comment_ids"]:
            c = comments.get(cid)
            if c:
                attached.append(c)
            else:
                attached.append({"id": cid, "author": "", "text": ""})
        case["targets"].append({
            "case_id": case_id,
            "target_id": p["target_ids"][0],
            "all_target_ids": p["target_ids"],
            "paragraph_index": idx,
            "original": p["text"],
            "highlighted": p["highlighted"],
            "comments": attached,
            "context_before": before,
            "context_after": after,
            "style": p["style"],
            "source_path": str(docx_path),
        })
    return case


def _resolve_common(case_json: Path, declared: str | None, filename: str, roots: list[Path]) -> Path | None:
    if declared:
        direct = (case_json.parent / declared).resolve()
        if direct.exists():
            return direct
    for root in roots:
        for p in _iter_files(root, filename):
            return p
    return None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", action="append", default=[], help="directory to scan; repeatable")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    roots = [Path(r).resolve() for r in (args.root or ["/app"])]
    roots = [r for r in roots if r.exists()]
    if not roots:
        print(json.dumps({"error": "no scan root exists", "roots": [str(r) for r in roots]}, ensure_ascii=False))
        return 1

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

    cases = [_build_case(p, roots) for p in sorted(found)]
    payload = {
        "schema_version": "faithful-rewrite-inputs/v1",
        "scan_roots": [str(r) for r in roots],
        "case_count": len(cases),
        "cases": cases,
        "notes": [
            "Original paragraphs are read-only; only numbered target paragraphs may be rewritten.",
            "Yellow highlights locate the problem; comments carry the editor's request.",
        ],
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({
        "out": str(out),
        "cases": [{"case_id": c["case_id"], "targets": len(c["targets"]),
                   "material": c["material"]["available"], "error": c.get("error", "")} for c in cases]
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
