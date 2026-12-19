"""Parse case.json and task.md into a deterministic input summary."""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any, Dict, List

from common import (discover_material_paths, ensure_dir, extract_materials,
                    find_figures, find_template_or_deck, get_output_contract,
                    log, read_json, read_text, write_json)


def parse_task(task_text: str) -> Dict[str, Any]:
    info: Dict[str, Any] = {
        "slide_count": None,
        "audience": None,
        "duration_min": None,
        "template_hint": None,
        "language": "zh" if re.search(r"[\u4e00-\u9fff]", task_text) else "en",
        "edit_mode": False,
        "edit_targets": [],
        "figure_labels": [],
        "must_keep": [],
        "constraints": [],
    }
    m = re.search(r"(?:共|制作|生成|不超过|至少|控制在)?\s*(\d{1,2})\s*(?:页|张幻灯片|slides?|pages?)", task_text, re.I)
    if m:
        info["slide_count"] = int(m.group(1))
    m = re.search(r"(?:受众|面向|audience|for)\s*[:：]?\s*([^\n。；;]{2,40})", task_text, re.I)
    if m:
        info["audience"] = m.group(1).strip()
    m = re.search(r"(\d{1,3})\s*(?:分钟|min|minutes)", task_text, re.I)
    if m:
        info["duration_min"] = int(m.group(1))
    m = re.search(r"(?:模板|template|母版)\s*[:：]?\s*([^\s，,；;）)]+\.(?:pptx|potx))", task_text, re.I)
    if m:
        info["template_hint"] = m.group(1)
    if re.search(r"(修改|编辑|改第|把第|edit|revise|change slide|replace)", task_text, re.I):
        info["edit_mode"] = True
    for m in re.finditer(r"第\s*(\d{1,2})\s*页[^。；;\n]{0,120}", task_text):
        info["edit_targets"].append({"page": int(m.group(1)), "instruction": m.group(0).strip()})
    for m in re.finditer(r"(?:Figure|Fig\.?|图)\s*([0-9]+[A-Za-z]?)", task_text, re.I):
        info["figure_labels"].append(m.group(1))
    for m in re.finditer(r"(保留|必须|不得|不要|要求)[^。；;\n]{0,80}", task_text):
        info["must_keep"].append(m.group(0).strip())
    info["constraints"] = info["must_keep"][:]
    return info


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", required=True)
    ap.add_argument("--task", required=True)
    ap.add_argument("--work", required=True)
    args = ap.parse_args()

    work = ensure_dir(args.work)
    case = read_json(args.case, {}) or {}
    task_text = read_text(args.task)
    if not task_text.strip():
        # fall back to case description
        task_text = json.dumps(case, ensure_ascii=False)

    base = Path(args.case).parent.resolve()
    paths = discover_material_paths(case, task_text, base)
    task_info = parse_task(task_text)
    tpl, deck = find_template_or_deck(case, paths)
    if isinstance(case.get("slide_count"), int) and case["slide_count"] > 0:
        task_info["slide_count"] = int(case["slide_count"])
    if task_info["edit_mode"] and deck and Path(deck).exists():
        try:
            from pptx import Presentation  # type: ignore
            prs = Presentation(deck)
            task_info["slide_count"] = len(prs.slides)
        except Exception as exc:  # noqa: BLE001
            log(f"cannot read starting deck slide count: {exc}", "WARN")
    if task_info["template_hint"]:
        hint = Path(task_info["template_hint"])
        candidates = [hint, base / hint.name, Path("/input") / hint.name]
        for c in candidates:
            if c.exists():
                tpl = str(c.resolve())
                break

    asset_dir = work / "assets"
    docs = extract_materials(paths, asset_dir)
    all_text = "\n\n".join(d.get("text", "") for d in docs)
    all_images = [im for d in docs for im in d.get("images", [])]
    figures = find_figures(all_text, all_images)

    summary = {
        "case_id": case.get("case_id") or case.get("id") or "unknown_case",
        "task_text": task_text,
        "task": task_info,
        "case": case,
        "material_paths": paths,
        "template_path": tpl,
        "starting_deck_path": deck,
        "output_contract": get_output_contract(case),
        "docs": docs,
        "figures": figures,
        "source_text": all_text,
        "notes": [n for d in docs for n in d.get("notes", [])],
    }
    write_json(work / "input_summary.json", summary)
    log(f"Parsed {len(paths)} material(s), {len(docs)} text source(s), {len(figures)} figure candidate(s).")
    log(f"slide_count={task_info['slide_count']} template={tpl} edit_mode={task_info['edit_mode']}")


if __name__ == "__main__":
    main()
