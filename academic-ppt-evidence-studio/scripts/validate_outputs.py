"""Validate deliverables and emit page-level evidence_map.json + checks.json."""
from __future__ import annotations

import argparse
import json
import re
import zipfile
from pathlib import Path
from typing import Any, Dict, List

from common import (ensure_dir, log, numeric_tokens, read_json, write_json,
                    verify_numeric_claim)


def pptx_zip_check(path: str | Path) -> Dict[str, Any]:
    p = Path(path)
    out: Dict[str, Any] = {"exists": p.exists(), "size": p.stat().st_size if p.exists() else 0, "valid_zip": False, "slide_count": 0, "notes_count": 0, "errors": []}
    if not p.exists():
        out["errors"].append("presentation.pptx missing")
        return out
    try:
        with zipfile.ZipFile(p) as z:
            names = z.namelist()
            out["valid_zip"] = z.testzip() is None
            # Count slides actually referenced by presentation.xml, not orphaned
            # template parts that may remain after sample-slide cleanup.
            import xml.etree.ElementTree as ET
            root = ET.fromstring(z.read("ppt/presentation.xml"))
            ns = {"p": "http://schemas.openxmlformats.org/presentationml/2006/main"}
            out["slide_count"] = len(root.findall(".//p:sldIdLst/p:sldId", ns))
            out["notes_count"] = len([n for n in names if re.fullmatch(r"ppt/notesSlides/notesSlide\d+\.xml", n)])
            for n in names:
                if n.startswith("ppt/") and n.endswith(".xml"):
                    z.read(n)
    except Exception as exc:  # noqa: BLE001
        out["errors"].append(f"zip read failed: {exc}")
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True)
    ap.add_argument("--plan", required=True)
    ap.add_argument("--summary", required=True)
    ap.add_argument("--pptx", required=True)
    ap.add_argument("--render", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    out_dir = ensure_dir(args.out)
    model = read_json(args.model, []) or []
    plan = read_json(args.plan, {}) or {}
    summary = read_json(args.summary, {}) or {}
    render = read_json(args.render, {}) or {}
    source_text = summary.get("source_text", "") or ""

    checks: List[Dict[str, Any]] = []

    zc = pptx_zip_check(args.pptx)
    checks.append({"name": "pptx_open", "ok": zc["valid_zip"] and zc["exists"], "detail": zc})
    expected = int(plan.get("slide_count") or len(model) or 0)
    checks.append({"name": "slide_count", "ok": expected > 0 and zc["slide_count"] == expected,
                   "detail": {"expected": expected, "actual": zc["slide_count"]}})
    checks.append({"name": "speaker_notes", "ok": zc["notes_count"] >= max(1, expected // 2),
                   "detail": {"notes_count": zc["notes_count"], "expected_at_least": max(1, expected // 2)}})
    checks.append({"name": "render_preview", "ok": bool(render.get("success") and Path(render.get("pdf", "")).exists() and len(render.get("pngs", [])) >= expected),
                   "detail": {"renderer": render.get("renderer"), "pdf": render.get("pdf"), "png_count": len(render.get("pngs", []))}})

    evidence_map = []
    numeric_fail = []
    overflow = []
    for s in model:
        page = s.get("page")
        ev = s.get("evidence") or []
        all_text = " ".join([str(s.get("title", ""))] + [str(b) for b in (s.get("bullets") or [])])
        ok_nums, bad = verify_numeric_claim(all_text, source_text)
        if not ok_nums:
            numeric_fail.append({"page": page, "tokens": bad})
        lines = sum(len(str(b)) // 55 + 1 for b in (s.get("bullets") or []))
        if lines > 12:
            overflow.append({"page": page, "estimated_lines": lines})
        evidence_map.append({
            "page": page,
            "role": s.get("role"),
            "title": s.get("title"),
            "claims": [{"text": b, "verbatim_numeric": verify_numeric_claim(str(b), source_text)[0]} for b in (s.get("bullets") or [])],
            "evidence": ev,
            "notes": s.get("notes", ""),
            "figure": s.get("figure"),
            "checks": {"numeric_ok": ok_nums, "estimated_lines": lines},
        })

    checks.append({"name": "numeric_traceability", "ok": not numeric_fail, "detail": numeric_fail})
    checks.append({"name": "text_overflow_estimate", "ok": not overflow, "detail": overflow})
    checks.append({"name": "evidence_coverage", "ok": all(bool(e.get("evidence")) for e in evidence_map),
                   "detail": {"pages_without_evidence": [e["page"] for e in evidence_map if not e.get("evidence")]}})

    write_json(out_dir / "evidence_map.json", evidence_map)
    write_json(out_dir / "checks.json", {
        "case_id": summary.get("case_id"),
        "all_ok": all(c["ok"] for c in checks),
        "checks": checks,
        "pptx": zc,
        "evidence_map": evidence_map,
    })
    log(f"Validation: {sum(1 for c in checks if c['ok'])}/{len(checks)} checks passed.")
    for c in checks:
        if not c["ok"]:
            log(f"FAIL {c['name']}: {json.dumps(c['detail'], ensure_ascii=False)[:300]}", "WARN")


if __name__ == "__main__":
    main()
