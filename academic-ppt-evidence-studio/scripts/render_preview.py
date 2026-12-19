"""Render layout-faithful PDF/PNG previews from the same slide model used for PPTX.

Tries a native office renderer first when available; otherwise draws the slides with
PyMuPDF (or Pillow as last resort). The preview is a real rendered artifact, not a
placeholder image.
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from common import ensure_dir, log, read_json, write_json

PT_W, PT_H = 960, 540  # 13.333 x 7.5 in at 72 dpi
FONT_CANDIDATES = [
    "C:/Windows/Fonts/simhei.ttf",
    "C:/Windows/Fonts/msyh.ttc",
    "C:/Windows/Fonts/NotoSansSC-VF.ttf",
    "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
    "/System/Library/Fonts/PingFang.ttc",
]


def find_font() -> Optional[str]:
    for p in FONT_CANDIDATES:
        if Path(p).exists():
            return p
    return None


def wrap_cjk(text: str, width: int) -> str:
    out, line = [], ""
    for ch in str(text):
        if ch == "\n":
            out.append(line)
            line = ""
            continue
        line += ch
        if len(line) >= width:
            out.append(line)
            line = ""
    if line:
        out.append(line)
    return "\n".join(out)


def _try_native(pptx: str, out_dir: Path) -> bool:
    exe = shutil.which("soffice") or shutil.which("libreoffice")
    if not exe:
        return False
    try:
        subprocess.run([exe, "--headless", "--convert-to", "pdf", "--outdir", str(out_dir), pptx],
                       check=True, timeout=120, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        pdf = out_dir / (Path(pptx).stem + ".pdf")
        if pdf.exists():
            pdf.replace(out_dir / "presentation_native.pdf")
            return True
    except Exception as exc:  # noqa: BLE001
        log(f"native renderer failed: {exc}", "WARN")
    return False


def render_with_fitz(model: List[Dict[str, Any]], out_dir: Path) -> Dict[str, Any]:
    import fitz  # type: ignore
    doc = fitz.open()
    font_path = find_font()
    font_name = "CJK"
    for s in model:
        page = doc.new_page(width=PT_W, height=PT_H)
        if font_path:
            try:
                page.insert_font(fontname=font_name, fontfile=font_path)
            except Exception as exc:  # noqa: BLE001
                log(f"font embed failed: {exc}", "WARN")
                font_name = "helv"
        else:
            font_name = "helv"

        # background / header band
        page.draw_rect(fitz.Rect(0, 0, PT_W, 8), color=None, fill=(0.09, 0.28, 0.47))
        page.draw_rect(fitz.Rect(0, 8, PT_W, 12), color=None, fill=(0.16, 0.63, 0.60))

        title = str(s.get("title", ""))
        rect = fitz.Rect(36, 24, PT_W - 36, 82)
        rc = page.insert_textbox(rect, wrap_cjk(title, 46), fontname=font_name, fontsize=25,
                                 color=(0.09, 0.16, 0.27), lineheight=1.15)
        if rc < 0:
            page.insert_textbox(rect, wrap_cjk(title, 60), fontname=font_name, fontsize=19,
                                color=(0.09, 0.16, 0.27))

        bullets = s.get("bullets") or []
        if s.get("figure") and s["figure"].get("image") and Path(s["figure"]["image"]).exists():
            body_rect = fitz.Rect(38, 96, 430, 330)
            img_rect = fitz.Rect(455, 96, PT_W - 38, 430)
            cap_rect = fitz.Rect(455, 438, PT_W - 38, 492)
        else:
            body_rect = fitz.Rect(38, 96, PT_W - 38, 470)
            cap_rect = None
        body_text = "\n".join("• " + str(b) for b in bullets)
        rc = page.insert_textbox(body_rect, wrap_cjk(body_text, 52), fontname=font_name, fontsize=16,
                                 color=(0.16, 0.20, 0.26), lineheight=1.35)
        if rc < 0:
            page.insert_textbox(body_rect, wrap_cjk(body_text, 68), fontname=font_name, fontsize=13,
                                color=(0.16, 0.20, 0.26), lineheight=1.25)

        if s.get("figure") and s["figure"].get("image") and Path(s["figure"]["image"]).exists():
            try:
                page.insert_image(img_rect, filename=str(s["figure"]["image"]), keep_proportion=True)
            except Exception as exc:  # noqa: BLE001
                log(f"image insert failed slide {s.get('page')}: {exc}", "WARN")
            if cap_rect:
                cap = f"{s['figure'].get('label','图')}：{s['figure'].get('caption','')[:100]}"
                page.insert_textbox(cap_rect, wrap_cjk(cap, 48), fontname=font_name, fontsize=10,
                                    color=(0.30, 0.34, 0.40))

        refs = "; ".join(f"{e.get('source','')} {e.get('locator','')}".strip()
                         for e in (s.get("evidence") or [])[:3])
        page.insert_textbox(fitz.Rect(38, 500, PT_W - 90, 528), wrap_cjk(f"证据：{refs}", 100),
                            fontname=font_name, fontsize=8.5, color=(0.45, 0.48, 0.52))
        page.insert_text((PT_W - 62, 518), str(s.get("page", "")),
                         fontname=font_name, fontsize=9, color=(0.45, 0.48, 0.52))

    pdf_path = out_dir / "presentation_preview.pdf"
    doc.save(str(pdf_path))
    doc.close()

    preview_dir = ensure_dir(out_dir / "preview")
    pngs = []
    src = fitz.open(str(pdf_path))
    for i, page in enumerate(src):
        pix = page.get_pixmap(matrix=fitz.Matrix(1.5, 1.5), alpha=False)
        p = preview_dir / f"slide-{i+1:02d}.png"
        pix.save(str(p))
        pngs.append(str(p))
    src.close()
    return {"pdf": str(pdf_path), "pngs": pngs, "renderer": "pymupdf-layout-faithful", "success": True}


def render_with_pil(model: List[Dict[str, Any]], out_dir: Path) -> Dict[str, Any]:
    from PIL import Image, ImageDraw, ImageFont
    font_path = find_font()
    try:
        font_title = ImageFont.truetype(font_path, 30) if font_path else ImageFont.load_default()
        font_body = ImageFont.truetype(font_path, 20) if font_path else ImageFont.load_default()
        font_small = ImageFont.truetype(font_path, 12) if font_path else ImageFont.load_default()
    except Exception:  # noqa: BLE001
        font_title = font_body = font_small = ImageFont.load_default()

    preview_dir = ensure_dir(out_dir / "preview")
    pngs, images = [], []
    for s in model:
        im = Image.new("RGB", (PT_W, PT_H), "white")
        d = ImageDraw.Draw(im)
        d.rectangle([0, 0, PT_W, 10], fill=(23, 72, 120))
        d.rectangle([0, 10, PT_W, 14], fill=(41, 161, 153))
        d.text((36, 24), str(s.get("title", ""))[:46], font=font_title, fill=(23, 42, 69))
        y = 96
        for b in (s.get("bullets") or []):
            for line in wrap_cjk("• " + str(b), 70).split("\n"):
                d.text((38, y), line, font=font_body, fill=(38, 50, 64))
                y += 28
        fig = s.get("figure")
        if fig and fig.get("image") and Path(fig["image"]).exists():
            try:
                pic = Image.open(fig["image"]).convert("RGB")
                pic.thumbnail((430, 320))
                im.paste(pic, (470, 100))
                d.text((470, 430), fig.get("caption", "")[:80], font=font_small, fill=(70, 80, 92))
            except Exception:  # noqa: BLE001
                pass
        refs = "; ".join(f"{e.get('source','')} {e.get('locator','')}".strip() for e in (s.get("evidence") or [])[:3])
        d.text((38, 505), f"证据：{refs}"[:120], font=font_small, fill=(110, 120, 130))
        d.text((PT_W - 60, 505), str(s.get("page", "")), font=font_small, fill=(110, 120, 130))
        p = preview_dir / f"slide-{int(s.get('page', len(pngs)+1)):02d}.png"
        im.save(p)
        pngs.append(str(p))
        images.append(im)
    pdf_path = out_dir / "presentation_preview.pdf"
    images[0].save(pdf_path, save_all=True, append_images=images[1:])
    return {"pdf": str(pdf_path), "pngs": pngs, "renderer": "pillow-fallback", "success": True}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True)
    ap.add_argument("--pptx", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    out_dir = ensure_dir(args.out)
    model = read_json(args.model, []) or []
    native = _try_native(args.pptx, out_dir)
    if native:
        # convert native PDF pages to PNG for inspection
        try:
            import fitz  # type: ignore
            preview_dir = ensure_dir(out_dir / "preview")
            doc = fitz.open(str(out_dir / "presentation_native.pdf"))
            pngs = []
            for i, page in enumerate(doc):
                p = preview_dir / f"slide-{i+1:02d}.png"
                page.get_pixmap(matrix=fitz.Matrix(1.5, 1.5), alpha=False).save(str(p))
                pngs.append(str(p))
            doc.close()
            info = {"pdf": str(out_dir / "presentation_native.pdf"), "pngs": pngs, "renderer": "native-office", "success": True}
        except Exception as exc:  # noqa: BLE001
            log(f"native pdf rasterization failed: {exc}", "WARN")
            info = render_with_fitz(model, out_dir)
    else:
        try:
            info = render_with_fitz(model, out_dir)
        except Exception as exc:  # noqa: BLE001
            log(f"PyMuPDF render failed, using Pillow: {exc}", "WARN")
            info = render_with_pil(model, out_dir)
    write_json(out_dir / "render_info.json", info)
    log(f"Rendered {len(info['pngs'])} preview page(s) via {info['renderer']}.")


if __name__ == "__main__":
    main()
