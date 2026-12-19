"""Shared utilities for academic-ppt-evidence-studio.

Pure standard library except optional third-party parsers. Every parser failure is
returned as structured data instead of raising silently.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import sys
import zipfile
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

TEXT_EXT = {".txt", ".md", ".json", ".yaml", ".yml", ".csv", ".xml", ".html"}
DOC_EXT = {".docx", ".pptx", ".xlsx"}
PDF_EXT = {".pdf"}
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".bmp", ".gif", ".tif", ".tiff", ".webp"}


def now_iso() -> str:
    from datetime import datetime, timezone
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def log(msg: str, level: str = "INFO") -> None:
    print(f"[{now_iso()}] {level} {msg}", flush=True)


def write_json(path: str | Path, obj: Any) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")


def read_json(path: str | Path, default: Any = None) -> Any:
    p = Path(path)
    if not p.exists():
        return default
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        log(f"JSON read failed {p}: {exc}", "WARN")
        return default


def read_text(path: str | Path, default: str = "") -> str:
    p = Path(path)
    if not p.exists():
        return default
    for enc in ("utf-8", "utf-8-sig", "gb18030", "latin-1"):
        try:
            return p.read_text(encoding=enc)
        except Exception:  # noqa: BLE001
            continue
    return default


def ensure_dir(path: str | Path) -> Path:
    p = Path(path)
    p.mkdir(parents=True, exist_ok=True)
    return p


def safe_name(name: str, max_len: int = 120) -> str:
    name = re.sub(r"[^\w\u4e00-\u9fff.+-]+", "_", str(name))
    return name[:max_len] or "item"


def discover_material_paths(case: Dict[str, Any], task_text: str, base: Path) -> List[str]:
    """Recursively collect path-like strings that point to existing files."""
    candidates: List[str] = []

    def visit(x: Any) -> None:
        if isinstance(x, dict):
            for k, v in x.items():
                if isinstance(v, (dict, list)):
                    visit(v)
                elif isinstance(v, str) and _looks_like_path(v):
                    candidates.append(v)
        elif isinstance(x, list):
            for v in x:
                visit(v)
        elif isinstance(x, str) and _looks_like_path(x):
            candidates.append(x)

    visit(case)
    for pattern in re.findall(r"[^\s\"'<>，,；;（）()]{2,200}\.(?:pdf|docx|pptx|txt|md|json|xlsx|png|jpg|jpeg)", task_text, re.I):
        candidates.append(pattern)

    out: List[str] = []
    seen = set()
    for raw in candidates:
        raw = raw.strip().strip('"').strip("'")
        if not raw:
            continue
        paths = [Path(raw)]
        if not paths[0].is_absolute():
            paths = [base / raw, Path("/input") / raw, Path("/app/input") / raw, Path.cwd() / raw]
        for p in paths:
            try:
                rp = p.resolve()
            except Exception:  # noqa: BLE001
                continue
            key = str(rp)
            if rp.is_file() and key not in seen:
                seen.add(key)
                out.append(key)
                break
    return out


def _looks_like_path(s: str) -> bool:
    s = s.strip()
    if not s or len(s) > 500 or "\n" in s:
        return False
    return bool(re.search(r"\.(pdf|docx|pptx|txt|md|json|xlsx|png|jpg|jpeg)(?:$|[?#])", s, re.I))


def extract_pdf(path: str | Path, asset_dir: Path) -> Dict[str, Any]:
    result: Dict[str, Any] = {"type": "pdf", "path": str(path), "pages": [], "images": [], "text": "", "notes": []}
    try:
        import fitz  # type: ignore
    except Exception as exc:  # noqa: BLE001
        result["notes"].append(f"PyMuPDF unavailable: {exc}")
        return result
    try:
        doc = fitz.open(str(path))
    except Exception as exc:  # noqa: BLE001
        result["notes"].append(f"PDF open failed: {exc}")
        return result
    for i, page in enumerate(doc):
        try:
            txt = page.get_text("text") or ""
        except Exception as exc:  # noqa: BLE001
            txt = ""
            result["notes"].append(f"page {i+1} text extraction failed: {exc}")
        result["pages"].append({"page": i + 1, "text": txt})
        try:
            imgs = page.get_images(full=True)
            for j, img in enumerate(imgs):
                xref = img[0]
                try:
                    data = doc.extract_image(xref)
                    ext = data.get("ext", "png")
                    out = asset_dir / f"fig_p{i+1:02d}_img{j+1:02d}.{ext}"
                    out.write_bytes(data["image"])
                    rects = page.get_image_rects(xref) or []
                    result["images"].append({
                        "path": str(out),
                        "page": i + 1,
                        "width": data.get("width"),
                        "height": data.get("height"),
                        "rect": [round(rects[0].x0, 1), round(rects[0].y0, 1), round(rects[0].x1, 1), round(rects[0].y1, 1)] if rects else None,
                    })
                except Exception as exc:  # noqa: BLE001
                    result["notes"].append(f"page {i+1} image {j+1} extract failed: {exc}")
        except Exception as exc:  # noqa: BLE001
            result["notes"].append(f"page {i+1} image scan failed: {exc}")
    result["text"] = "\n\n".join(f"[p{p['page']}] {p['text']}" for p in result["pages"] if p["text"])
    if len(result["text"].strip()) < 80 and result["images"]:
        result["notes"].append("possible_scanned_pdf")
    try:
        doc.close()
    except Exception:  # noqa: BLE001
        pass
    return result


def extract_docx(path: str | Path, asset_dir: Path) -> Dict[str, Any]:
    result: Dict[str, Any] = {"type": "docx", "path": str(path), "pages": [], "images": [], "text": "", "notes": []}
    text = ""
    try:
        from docx import Document  # type: ignore
        doc = Document(str(path))
        parts = []
        for p in doc.paragraphs:
            if p.text.strip():
                parts.append(p.text.strip())
        for ti, table in enumerate(doc.tables):
            for row in table.rows:
                parts.append(" | ".join(c.text.strip() for c in row.cells))
        text = "\n".join(parts)
    except Exception as exc:  # noqa: BLE001
        result["notes"].append(f"python-docx unavailable/failed: {exc}")
        try:
            with zipfile.ZipFile(str(path)) as z:
                xml = z.read("word/document.xml").decode("utf-8", "ignore")
                text = re.sub(r"<w:p[^>]*>", "\n", xml)
                text = re.sub(r"<[^>]+>", "", text)
                for name in z.namelist():
                    if name.startswith("word/media/"):
                        out = asset_dir / Path(name).name
                        out.write_bytes(z.read(name))
                        result["images"].append({"path": str(out), "page": None, "width": None, "height": None})
        except Exception as exc2:  # noqa: BLE001
            result["notes"].append(f"OOXML fallback failed: {exc2}")
    result["text"] = text
    result["pages"] = [{"page": 1, "text": text}]
    return result


def extract_pptx(path: str | Path, asset_dir: Path) -> Dict[str, Any]:
    result: Dict[str, Any] = {"type": "pptx", "path": str(path), "pages": [], "images": [], "text": "", "notes": []}
    try:
        from pptx import Presentation  # type: ignore
        prs = Presentation(str(path))
        parts = []
        for i, slide in enumerate(prs.slides):
            texts = []
            for shape in slide.shapes:
                if hasattr(shape, "text") and shape.text.strip():
                    texts.append(shape.text.strip())
                if getattr(shape, "shape_type", None) == 13:  # PICTURE
                    try:
                        img = shape.image
                        out = asset_dir / f"slide{i+1:02d}_img{len(result['images'])+1:02d}.{img.ext}"
                        out.write_bytes(img.blob)
                        result["images"].append({"path": str(out), "page": i + 1, "width": img.size[0], "height": img.size[1]})
                    except Exception:  # noqa: BLE001
                        pass
            note = ""
            try:
                if slide.has_notes_slide:
                    note = slide.notes_slide.notes_text_frame.text.strip()
            except Exception:  # noqa: BLE001
                pass
            pg = {"page": i + 1, "text": "\n".join(texts), "notes": note}
            result["pages"].append(pg)
            parts.append(f"[slide {i+1}] {pg['text']}" + (f"\n[notes] {note}" if note else ""))
        result["text"] = "\n\n".join(parts)
    except Exception as exc:  # noqa: BLE001
        result["notes"].append(f"python-pptx unavailable/failed: {exc}")
    return result


def extract_text_file(path: str | Path) -> Dict[str, Any]:
    text = read_text(path)
    return {"type": Path(path).suffix.lower().lstrip("."), "path": str(path), "pages": [{"page": 1, "text": text}], "images": [], "text": text, "notes": []}


def extract_materials(paths: Iterable[str], asset_dir: Path) -> List[Dict[str, Any]]:
    ensure_dir(asset_dir)
    docs: List[Dict[str, Any]] = []
    for p in paths:
        ext = Path(p).suffix.lower()
        if not Path(p).exists():
            continue
        if ext in PDF_EXT:
            docs.append(extract_pdf(p, asset_dir))
        elif ext == ".docx":
            docs.append(extract_docx(p, asset_dir))
        elif ext == ".pptx":
            docs.append(extract_pptx(p, asset_dir))
        elif ext in TEXT_EXT or ext in IMAGE_EXT:
            docs.append(extract_text_file(p))
        else:
            docs.append({"type": ext or "unknown", "path": str(p), "pages": [], "images": [], "text": read_text(p), "notes": ["unsupported extension; attempted plain text"]})
    return docs


def find_figures(text: str, images: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Bind figure/table captions to extracted images by page proximity."""
    figs: List[Dict[str, Any]] = []
    pattern = re.compile(r"(?:Figure|Fig\.?|图)\s*([0-9]+[A-Za-z]?)\s*[:：.\-–—]?\s*([^\n]{0,220})", re.I)
    for m in pattern.finditer(text or ""):
        label, caption = m.group(1), m.group(2).strip()
        prefix = text[: m.start()]
        page_no = len(re.findall(r"\[p(\d+)\]", prefix))
        page_no = int(re.findall(r"\[p(\d+)\]", prefix)[-1]) if re.findall(r"\[p(\d+)\]", prefix) else None
        candidates = [im for im in images if page_no and im.get("page") == page_no]
        area = lambda im: int(im.get("width") or 0) * int(im.get("height") or 0)
        best = max(candidates, key=area) if candidates else None
        figs.append({
            "label": f"图 {label}",
            "caption": caption[:220],
            "page": page_no,
            "image": best.get("path") if best else None,
            "image_page": best.get("page") if best else None,
            "source_excerpt": m.group(0)[:260],
            "status": "bound" if best else "missing_image",
        })
    # add unlabeled images so figures are not lost
    used = {f.get("image") for f in figs if f.get("image")}
    for im in images:
        if im.get("path") not in used and str(im.get("path", "")).startswith("/") or (im.get("path") and im.get("path") not in used):
            if im.get("path") in used:
                continue
            figs.append({
                "label": f"图（未编号 p{im.get('page') or '?' }）",
                "caption": "图片来自原文，图注未能自动识别",
                "page": im.get("page"),
                "image": im.get("path"),
                "image_page": im.get("page"),
                "source_excerpt": "",
                "status": "unlabeled_image",
            })
    # de-duplicate
    out, seen = [], set()
    for f in figs:
        k = (f.get("label"), f.get("image"), f.get("page"))
        if k not in seen:
            seen.add(k)
            out.append(f)
    return out


NUM_RE = re.compile(r"(?<![A-Za-z])(?:\d+(?:\.\d+)?\s*(?:%|％|nm|μm|um|ms|s|min|h|K|°C|eV|MeV|keV|V|A|mA|m|cm|mm|kg|g|mg|μL|mL|L|mol|M|mM|μM|Hz|THz|GHz|dB|Å|at\.?%|wt\.?%|×|x)?)|(?:[A-Za-z]\d+)(?![A-Za-z])")


def numeric_tokens(text: str) -> List[str]:
    return [re.sub(r"\s+", "", m.group(0)) for m in NUM_RE.finditer(text or "")]


def verify_numeric_claim(claim: str, source_text: str) -> Tuple[bool, List[str]]:
    toks = numeric_tokens(claim)
    if not toks:
        return True, []
    src = re.sub(r"\s+", "", source_text or "")
    bad = [t for t in toks if t not in src]
    return (len(bad) == 0), bad


def strip_unverified_numbers(text: str, source_text: str) -> Tuple[str, List[str]]:
    ok, bad = verify_numeric_claim(text, source_text)
    if ok:
        return text, []
    out = text
    for tok in sorted(set(bad), key=len, reverse=True):
        out = out.replace(tok, "[数值待核对]")
    return out, bad


def find_template_or_deck(case: Dict[str, Any], paths: Iterable[str]) -> Tuple[Optional[str], Optional[str]]:
    """Return (template_path, starting_deck_path)."""
    explicit_tpl = None
    explicit_deck = None

    def visit(x: Any) -> None:
        nonlocal explicit_tpl, explicit_deck
        if isinstance(x, dict):
            for k, v in x.items():
                lk = str(k).lower()
                if isinstance(v, str):
                    if ("template" in lk or "母版" in str(k)) and Path(v).suffix.lower() in {".pptx", ".potx"}:
                        explicit_tpl = v
                    if ("start" in lk or "input_deck" in lk or "source_deck" in lk or "起始" in str(k)) and Path(v).suffix.lower() == ".pptx":
                        explicit_deck = v
                visit(v)
        elif isinstance(x, list):
            for v in x:
                visit(v)

    visit(case)
    pptxs = [p for p in paths if Path(p).suffix.lower() in {".pptx", ".potx"}]
    tpl = explicit_tpl or (pptxs[0] if pptxs else None)
    deck = explicit_deck or (pptxs[1] if len(pptxs) > 1 else (pptxs[0] if explicit_tpl and len(pptxs) == 1 else None))
    return tpl, deck


def get_output_contract(case: Dict[str, Any]) -> Dict[str, Any]:
    oc = case.get("output_contract")
    if isinstance(oc, dict):
        return oc
    if isinstance(oc, list):
        return {str(x): None for x in oc}
    # nested locations
    for k, v in case.items():
        if isinstance(v, dict) and "output_contract" in v:
            inner = v["output_contract"]
            if isinstance(inner, dict):
                return inner
            if isinstance(inner, list):
                return {str(x): None for x in inner}
    return {}


def case_id(case: Dict[str, Any]) -> str:
    for k in ("case_id", "id", "caseId", "case"):
        v = case.get(k)
        if isinstance(v, str) and v.strip():
            return v.strip()
    return "unknown_case"


def compact_source_ref(doc: Dict[str, Any], page: Optional[int] = None) -> str:
    base = Path(doc.get("path", "source")).name
    return f"{base}#p{page}" if page else base
