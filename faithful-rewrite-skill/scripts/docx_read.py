#!/usr/bin/env python3
"""Read a .docx with the Python standard library only.

Extracts paragraphs in document order (including tables), yellow highlight
character spans, and native Word comments. No third-party dependency.
"""
from __future__ import annotations

import json
import re
import sys
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
TARGET_RE = re.compile(r"E0[1-9]")


def _local(tag: str) -> str:
    return tag.split("}", 1)[-1] if "}" in tag else tag


def _run_text(run: ET.Element) -> str:
    out = []
    for node in run.iter():
        name = _local(node.tag)
        if name == "t":
            out.append(node.text or "")
        elif name == "tab":
            out.append("\t")
        elif name in ("br", "cr"):
            out.append("\n")
        elif name == "noBreakHyphen":
            out.append("-")
    return "".join(out)


def _is_yellow(run: ET.Element) -> bool:
    rpr = run.find(W + "rPr")
    if rpr is None:
        return False
    for node in rpr.iter():
        name = _local(node.tag)
        if name == "highlight" and (node.get(W + "val") or "").lower() == "yellow":
            return True
        if name == "shd":
            fill = (node.get(W + "fill") or "").lower()
            if fill in ("ffff00", "yellow", "ffffcc"):
                return True
    return False


def _walk(elem: ET.Element, active: set[str], seen: set[str], inherited_hl: bool,
          parts: list[str], spans: list[dict]):
    for child in list(elem):
        name = _local(child.tag)
        if name == "commentRangeStart":
            cid = child.get(W + "id")
            if cid:
                active.add(cid)
                seen.add(cid)
            continue
        if name == "commentRangeEnd":
            cid = child.get(W + "id")
            if cid:
                active.discard(cid)
            continue
        if name == "commentReference":
            continue
        if name == "r":
            text = _run_text(child)
            if not text:
                continue
            hl = inherited_hl or _is_yellow(child)
            start = sum(len(p) for p in parts)
            parts.append(text)
            if hl:
                spans.append({"start": start, "end": start + len(text), "text": text})
            continue
        if name in ("del", "moveFrom"):
            continue
        # containers: hyperlink, ins, smartTag, sdt, pPr-safe skip, etc.
        if child.iter():
            _walk(child, active, seen, inherited_hl, parts, spans)


def _para_record(p: ET.Element, index: int, path: str) -> dict:
    parts: list[str] = []
    spans: list[dict] = []
    active: set[str] = set()
    seen: set[str] = set()
    _walk(p, active, seen, False, parts, spans)
    text = "".join(parts)
    ppr = p.find(W + "pPr")
    style = ""
    if ppr is not None:
        ps = ppr.find(W + "pStyle")
        if ps is not None:
            style = ps.get(W + "val") or ""
    ids = TARGET_RE.findall(text)
    return {
        "index": index,
        "path": path,
        "style": style,
        "text": text,
        "highlighted": spans,
        "comment_ids": sorted(seen),
        "target_ids": ids,
    }


def _comments(xml_bytes: bytes) -> dict[str, dict]:
    try:
        root = ET.fromstring(xml_bytes)
    except Exception:
        return {}
    out: dict[str, dict] = {}
    for c in root.iter(W + "comment"):
        cid = c.get(W + "id") or ""
        parts = []
        for node in c.iter():
            if _local(node.tag) == "t":
                parts.append(node.text or "")
        out[cid] = {
            "id": cid,
            "author": c.get(W + "author") or "",
            "date": c.get(W + "date") or "",
            "text": "".join(parts).strip(),
        }
    return out


def read_docx(path: str | Path) -> dict:
    path = Path(path)
    with zipfile.ZipFile(path) as z:
        names = set(z.namelist())
        if "word/document.xml" not in names:
            raise ValueError("word/document.xml missing; not a valid docx")
        doc = ET.fromstring(z.read("word/document.xml"))
        comments = _comments(z.read("word/comments.xml")) if "word/comments.xml" in names else {}

    paragraphs: list[dict] = []
    body = doc.find(W + "body")
    if body is None:
        body = doc

    def visit(node: ET.Element, trail: str):
        for child in list(node):
            name = _local(child.tag)
            if name == "p":
                paragraphs.append(_para_record(child, len(paragraphs), trail))
            elif name == "tbl":
                for ri, row in enumerate([c for c in list(child) if _local(c.tag) == "tr"], start=1):
                    for ci, cell in enumerate([c for c in list(row) if _local(c.tag) == "tc"], start=1):
                        visit(cell, f"{trail}/table/row{ri}/cell{ci}")

    visit(body, "body")
    return {
        "source": str(path),
        "paragraphs": paragraphs,
        "comments": comments,
        "targets": [
            p for p in paragraphs if p["target_ids"]
        ],
    }


def _main() -> int:
    if len(sys.argv) < 2:
        print("usage: docx_read.py FILE.docx [--json]", file=sys.stderr)
        return 2
    data = read_docx(sys.argv[1])
    print(json.dumps(data, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(_main())
