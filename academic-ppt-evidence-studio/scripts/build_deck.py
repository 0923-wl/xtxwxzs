"""Build editable PPTX from slide_plan, preserving supplied master/layout when possible."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from common import ensure_dir, log, read_json, write_json

EMU_IN = 914400
SW, SH = 13.333, 7.5


def sha256_file(path: str | Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def pick_layout(prs, role: str):
    name = role.lower()
    wanted = {
        "title": ["title slide", "标题幻灯片", "title"],
        "figure": ["picture with caption", "图片与标题", "picture", "content"],
    }.get(name, ["title and content", "标题和内容", "content", "blank"])
    for layout in prs.slide_layouts:
        lname = (layout.name or "").lower()
        for w in wanted:
            if w.lower() in lname:
                return layout
    return prs.slide_layouts[min(6, len(prs.slide_layouts) - 1)]


def set_shape_text(shape, text: str, font_size: Optional[float] = None, bold: Optional[bool] = None) -> None:
    """Prefer editing existing runs so template formatting survives."""
    tf = shape.text_frame
    if tf.paragraphs and tf.paragraphs[0].runs:
        runs = tf.paragraphs[0].runs
        runs[0].text = text
        for r in runs[1:]:
            r.text = ""
        p = tf.paragraphs[0]
        for extra in tf.paragraphs[1:]:
            for r in extra.runs:
                r.text = ""
        if font_size is not None:
            runs[0].font.size = __import__("pptx").util.Pt(font_size)
        if bold is not None:
            runs[0].font.bold = bold
    else:
        tf.text = text
        for p in tf.paragraphs:
            for r in p.runs:
                if font_size is not None:
                    r.font.size = __import__("pptx").util.Pt(font_size)
                if bold is not None:
                    r.font.bold = bold


def add_textbox(slide, x, y, w, h, text, size=18, bold=False, color=None, align=None):
    from pptx import Presentation  # noqa: F401
    from pptx.util import Inches, Pt
    from pptx.dml.color import RGBColor
    from pptx.enum.text import PP_ALIGN
    box = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = box.text_frame
    tf.word_wrap = True
    tf.margin_left = Inches(0.04)
    tf.margin_right = Inches(0.04)
    tf.margin_top = Inches(0.02)
    tf.margin_bottom = Inches(0.02)
    tf.text = text
    for p in tf.paragraphs:
        p.space_after = Pt(5)
        for r in p.runs:
            r.font.size = Pt(size)
            r.font.bold = bold
            if color:
                r.font.color.rgb = RGBColor(*color)
            if align == "center":
                p.alignment = PP_ALIGN.CENTER
    return box


def add_picture_fit(slide, path: str, x, y, w, h):
    from pptx.util import Inches
    from PIL import Image
    try:
        with Image.open(path) as im:
            iw, ih = im.size
    except Exception:  # noqa: BLE001
        iw, ih = 4, 3
    scale = min(w / iw, h / ih)
    pw, ph = iw * scale, ih * scale
    px = x + (w - pw) / 2
    py = y + (h - ph) / 2
    slide.shapes.add_picture(path, Inches(px), Inches(py), width=Inches(pw), height=Inches(ph))
    return {"x": px, "y": py, "w": pw, "h": ph}


def build_from_plan(plan: Dict[str, Any], summary: Dict[str, Any], out_dir: Path) -> Dict[str, Any]:
    from pptx import Presentation
    from pptx.util import Inches, Pt
    from pptx.dml.color import RGBColor

    template = summary.get("template_path")
    starting = summary.get("starting_deck_path")
    edit_mode = bool(summary.get("task", {}).get("edit_mode"))

    source = None
    if starting and edit_mode and Path(starting).exists():
        source = starting
        mode = "edit_existing"
    elif template and Path(template).exists():
        source = template
        mode = "template"
    else:
        mode = "blank"

    prs = Presentation(source) if source else Presentation()
    if not source:
        prs.slide_width = Inches(SW)
        prs.slide_height = Inches(SH)

    original_hash = sha256_file(source) if source else None
    slide_model: List[Dict[str, Any]] = []
    changes: List[Dict[str, Any]] = []

    if mode == "template":
        # A template may contain sample slides; remove them so the generated deck
        # has exactly the planned page count while retaining master/layout/theme.
        try:
            sldIdLst = prs.slides._sldIdLst
            for sldId in list(sldIdLst):
                sldIdLst.remove(sldId)
        except Exception as exc:  # noqa: BLE001
            log(f"template sample slide cleanup failed: {exc}", "WARN")

    if mode == "edit_existing":
        # Only targeted local edits; preserve all other slides and master.
        edits = plan.get("edit_requests") or []
        for ed in edits:
            if isinstance(ed, dict):
                page = int(ed.get("page") or 0)
                new_text = ed.get("text")
            else:
                m = re.search(r"第\s*(\d{1,2})\s*页", str(ed))
                page = int(m.group(1)) if m else 0
                m2 = re.search(r"(?:改成|改为|替换为|change to|replace with)\s*[:：]?\s*(.{2,200})", str(ed), re.I)
                new_text = m2.group(1).strip() if m2 else None
            if not page or not new_text or page > len(prs.slides):
                continue
            slide = prs.slides[page - 1]
            target = None
            for shape in slide.shapes:
                if getattr(shape, "has_text_frame", False) and shape.text.strip():
                    target = shape  # last text shape is usually the body
            if target is not None:
                before = target.text
                set_shape_text(target, new_text)
                changes.append({"page": page, "type": "local_text_edit", "before": before[:200], "after": new_text[:200]})
        # Ensure notes for edited slides and attach evidence from the planned deck.
        plan_slides = plan.get("slides") or []
        for idx, slide in enumerate(prs.slides, 1):
            try:
                if not slide.has_notes_slide or not slide.notes_slide.notes_text_frame.text.strip():
                    planned_note = ""
                    if idx <= len(plan_slides):
                        planned_note = plan_slides[idx - 1].get("notes", "")
                    slide.notes_slide.notes_text_frame.text = (
                        planned_note or f"第 {idx} 页：局部编辑后保留原始模板与证据定位。"
                    )
            except Exception:  # noqa: BLE001
                pass
            texts = [s.text for s in slide.shapes if getattr(s, "has_text_frame", False) and s.text.strip()]
            planned = plan_slides[idx - 1] if idx <= len(plan_slides) else {}
            slide_model.append({
                "page": idx,
                "role": planned.get("role", "edited"),
                "title": texts[0][:60] if texts else f"Slide {idx}",
                "bullets": texts[1:5] or planned.get("bullets", []),
                "figure": planned.get("figure"),
                "notes": planned.get("notes", ""),
                "evidence": planned.get("evidence") or [{
                    "type": "structure", "source": "starting_deck", "page": None,
                    "locator": f"slide {idx}", "excerpt": "局部编辑页，保留原模板与原有内容", "verbatim": True,
                }],
            })
    else:
        for s in plan.get("slides", []):
            layout = pick_layout(prs, s.get("role", "content"))
            slide = prs.slides.add_slide(layout)
            title = s.get("title", "")
            bullets = s.get("bullets", []) or []
            fig = s.get("figure")

            # Fill placeholders where available; otherwise add text boxes.
            title_done = False
            body_done = False
            for ph in slide.placeholders:
                pht = str(ph.placeholder_format.type).lower()
                if ("title" in pht or ph.placeholder_format.idx == 0) and not title_done:
                    set_shape_text(ph, title, font_size=28, bold=True)
                    title_done = True
                elif ("body" in pht or "content" in pht) and not body_done:
                    set_shape_text(ph, "\n".join("• " + b for b in bullets), font_size=18)
                    body_done = True
            if not title_done:
                add_textbox(slide, 0.55, 0.35, 12.2, 0.75, title, size=28, bold=True, color=(23, 42, 69))
            if not body_done:
                by = 1.35
                bh = 5.3 if not fig else 2.5
                add_textbox(slide, 0.65, by, 12.0, bh, "\n".join("• " + b for b in bullets), size=18, color=(38, 50, 64))

            if fig and fig.get("image") and Path(fig["image"]).exists():
                rect = add_picture_fit(slide, fig["image"], 0.8, 3.6, 7.6, 2.65)
                cap = f"{fig.get('label','图')}：{fig.get('caption','')[:90]}"
                add_textbox(slide, 8.6, 3.75, 4.0, 2.3, cap, size=12, color=(70, 80, 92))
            else:
                rect = None

            # Evidence footer: page-level traceability directly on slide.
            refs = "; ".join(f"{e.get('source','')} {e.get('locator','')}".strip() for e in s.get("evidence", [])[:3])
            add_textbox(slide, 0.55, 6.95, 11.3, 0.35, f"证据：{refs}" if refs else "证据：见 evidence_map.json", size=9, color=(110, 120, 130))
            add_textbox(slide, 12.0, 6.95, 0.75, 0.35, str(s.get("page", "")), size=9, color=(110, 120, 130), align="center")

            try:
                slide.notes_slide.notes_text_frame.text = s.get("notes", "")
            except Exception as exc:  # noqa: BLE001
                log(f"notes write failed on slide {s.get('page')}: {exc}", "WARN")

            slide_model.append({
                "page": s.get("page"),
                "role": s.get("role"),
                "title": title,
                "bullets": bullets,
                "figure": fig,
                "notes": s.get("notes", ""),
                "evidence": s.get("evidence", []),
                "figure_rect": rect,
            })

    out = out_dir / "presentation.pptx"
    prs.save(str(out))
    write_json(out_dir / "slide_model.json", slide_model)
    log(f"Saved {out} with {len(slide_model)} slides (mode={mode}).")
    return {
        "path": str(out),
        "mode": mode,
        "slide_count": len(slide_model),
        "original_hash": original_hash,
        "output_hash": sha256_file(out),
        "changes": changes,
        "slide_model": slide_model,
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--plan", required=True)
    ap.add_argument("--summary", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    out_dir = ensure_dir(args.out)
    plan = read_json(args.plan, {}) or {}
    summary = read_json(args.summary, {}) or {}
    result = build_from_plan(plan, summary, out_dir)
    write_json(out_dir / "build_info.json", {k: v for k, v in result.items() if k != "slide_model"})
    write_json(out_dir / "version_log.json", {
        "source": summary.get("template_path") or summary.get("starting_deck_path"),
        "mode": result["mode"],
        "original_hash": result["original_hash"],
        "output_hash": result["output_hash"],
        "changes": result["changes"],
        "rollback": "复制上一版 presentation.pptx 为 presentation.bak.pptx 后可恢复；逐页 diff 见 changes。",
    })


if __name__ == "__main__":
    main()
