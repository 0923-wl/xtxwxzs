"""One-command orchestrator for academic-ppt-evidence-studio."""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import traceback
from pathlib import Path
from typing import Any, Dict

from common import (case_id, ensure_dir, get_output_contract, log, now_iso,
                    read_json, write_json)

HERE = Path(__file__).resolve().parent


def run_script(name: str, args: list[str]) -> None:
    cmd = [sys.executable, str(HERE / name)] + args
    log("RUN " + " ".join(cmd))
    subprocess.run(cmd, check=True)


def fill_contract(contract: Dict[str, Any], values: Dict[str, Any], uncertainties: list[str]) -> Dict[str, Any]:
    """Fill every original output_contract field; unknown fields stay null with a note."""
    aliases = {
        "presentation": "presentation", "pptx": "presentation", "slide_deck": "presentation",
        "editable_presentation": "presentation", "presentation_file": "presentation",
        "evidence_map": "evidence_map", "page_evidence": "evidence_map", "evidence": "evidence_map",
        "slides": "slides", "slide_plan": "slide_plan", "render": "render", "preview": "render",
        "pdf_preview": "render.pdf", "png_preview": "render.pngs", "checks": "checks",
        "version_log": "version_log", "changes": "changes", "change_records": "changes",
        "sources": "sources", "uncertainty": "uncertainties", "uncertainties": "uncertainties",
        "status": "status", "case_id": "case_id", "result": "result", "output": "output",
    }

    def get(path: str) -> Any:
        cur: Any = values
        for part in path.split("."):
            if not isinstance(cur, dict):
                return None
            cur = cur.get(part)
        return cur

    filled: Dict[str, Any] = {}
    for k in contract.keys():
        key = str(k)
        target = aliases.get(key.lower())
        val = get(target) if target else None
        if val is None and key in values:
            val = values[key]
        if val is None:
            uncertainties.append(f"output_contract field '{key}' has no deterministic mapping; set to null.")
        filled[key] = val
    return filled


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", default="/input/case.json")
    ap.add_argument("--task", default="/input/task.md")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--out", default="/app/output")
    args = ap.parse_args()

    work = ensure_dir(args.work)
    out = ensure_dir(args.out)
    run_log: list[Dict[str, Any]] = []
    status = "failed"
    values: Dict[str, Any] = {}

    try:
        # preserve previous version for rollback
        prev = out / "presentation.pptx"
        if prev.exists():
            shutil.copy2(prev, out / "presentation.bak.pptx")
            run_log.append({"time": now_iso(), "event": "backup", "path": str(out / "presentation.bak.pptx")})

        run_script("parse_inputs.py", ["--case", args.case, "--task", args.task, "--work", str(work)])
        run_script("slide_planner.py", ["--summary", str(work / "input_summary.json"), "--work", str(work)])
        run_script("build_deck.py", ["--plan", str(work / "slide_plan.json"), "--summary", str(work / "input_summary.json"), "--out", str(out)])
        run_script("render_preview.py", ["--model", str(out / "slide_model.json"), "--pptx", str(out / "presentation.pptx"), "--out", str(out)])
        run_script("validate_outputs.py", ["--model", str(out / "slide_model.json"), "--plan", str(work / "slide_plan.json"),
                                            "--summary", str(work / "input_summary.json"), "--pptx", str(out / "presentation.pptx"),
                                            "--render", str(out / "render_info.json"), "--out", str(out)])

        summary = read_json(work / "input_summary.json", {}) or {}
        plan = read_json(work / "slide_plan.json", {}) or {}
        checks = read_json(out / "checks.json", {}) or {}
        render = read_json(out / "render_info.json", {}) or {}
        build = read_json(out / "build_info.json", {}) or {}
        version = read_json(out / "version_log.json", {}) or {}
        evidence_map = read_json(out / "evidence_map.json", []) or []
        uncertainties: list[str] = list(plan.get("uncertainties") or [])
        if not checks.get("all_ok"):
            uncertainties.append("Some automated checks failed; see checks.json.")

        sources = [d.get("path") for d in (summary.get("docs") or []) if d.get("path")]
        values = {
            "case_id": summary.get("case_id", "unknown_case"),
            "status": "completed" if checks.get("all_ok") else "partial",
            "presentation": build,
            "evidence_map": evidence_map,
            "slides": plan.get("slides", []),
            "slide_plan": plan,
            "render": render,
            "checks": checks.get("checks", []),
            "version_log": version,
            "changes": version.get("changes", []),
            "sources": sources,
            "uncertainties": uncertainties,
            "result": {"slide_count": len(evidence_map), "all_checks_ok": bool(checks.get("all_ok"))},
            "output": {
                "presentation": str(out / "presentation.pptx"),
                "preview_pdf": render.get("pdf"),
                "previews": render.get("pngs", []),
                "evidence_map": str(out / "evidence_map.json"),
            },
        }
        contract = get_output_contract(summary.get("case", {}) or {})
        values["output_contract"] = fill_contract(contract, values, uncertainties)
        status = values["status"]

    except Exception as exc:  # noqa: BLE001
        err = {"time": now_iso(), "event": "error", "error": str(exc), "traceback": traceback.format_exc()[-1500:]}
        run_log.append(err)
        log(f"Pipeline failed: {exc}", "ERROR")
        values = {
            "case_id": "unknown_case",
            "status": "failed",
            "presentation": None,
            "evidence_map": [],
            "render": {"success": False, "error": str(exc)},
            "checks": [],
            "version_log": {},
            "changes": [],
            "sources": [],
            "uncertainties": [f"pipeline failed: {exc}"],
            "output_contract": {},
        }
        try:
            summary = read_json(work / "input_summary.json", {}) or {}
            values["case_id"] = summary.get("case_id", "unknown_case")
            values["output_contract"] = fill_contract(get_output_contract(summary.get("case", {}) or {}), values, values["uncertainties"])
        except Exception:  # noqa: BLE001
            pass

    run_log.append({"time": now_iso(), "event": "finish", "status": status})
    write_json(out / "run_log.json", run_log)
    write_json(out / "result.json", values)
    log(f"Wrote {out / 'result.json'} with status={status}")


if __name__ == "__main__":
    main()
