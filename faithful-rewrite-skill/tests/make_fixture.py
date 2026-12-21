#!/usr/bin/env python3
"""Create a synthetic .docx fixture for offline self-test.

The fixture is NOT a competition case and contains no answer material. It only
exercises paragraph extraction, yellow highlight detection and native comments.
"""
from __future__ import annotations

import argparse
import json
import zipfile
from pathlib import Path

NS_W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"


def esc(s: str) -> str:
    return (s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
             .replace('"', "&quot;"))


def run(text: str, highlight: bool = False) -> str:
    rpr = '<w:rPr><w:highlight w:val="yellow"/></w:rPr>' if highlight else ""
    return f'<w:r>{rpr}<w:t xml:space="preserve">{esc(text)}</w:t></w:r>'


def para(text: str, highlight: bool = False, cid: str | None = None) -> str:
    inner = ""
    if cid:
        inner += f'<w:commentRangeStart w:id="{cid}"/>'
    inner += run(text, highlight)
    if cid:
        inner += f'<w:commentRangeEnd w:id="{cid}"/><w:r><w:commentReference w:id="{cid}"/></w:r>'
    return f"<w:p>{inner}</w:p>"


def comment(cid: str, author: str, text: str) -> str:
    return (f'<w:comment w:id="{cid}" w:author="{esc(author)}" w:date="2026-12-01T00:00:00Z">'
            f'<w:p>{run(text)}</w:p></w:comment>')


def build_docx(path: Path) -> None:
    paragraphs = [
        para("教育学期刊稿自检样例：本段未编号，属于只读上下文，不得改写。"),
        para("E01 随着教育研究的不断发展，相关研究表明回馈评价受到广泛关注，其具有重要意义。", True, "1"),
        para("该段未编号，包含数字 42 与引文 [7]，用于测试锁定文字与跨段上下文。"),
        para("E02 研究结果显示A组高于B组，且这一差异在后续测量中仍表现为A组高于B组，这可能与学习投入有关，这可能与教师反馈有关。", True, "2"),
        para("E09 The result proves that the constructed example is a general finding [3].", True, "3"),
    ]
    document = (
        f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<w:document xmlns:w="{NS_W}"><w:body>{"".join(paragraphs)}'
        f'<w:sectPr/></w:body></w:document>'
    )
    comments = (
        f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<w:comments xmlns:w="{NS_W}">'
        + comment("1", "editor", "请删除无信息量套话，但逐字保留回馈评价这一研究对象。")
        + comment("2", "editor", "趋势重报与套式解释需压缩；保留A高于B的比较方向与两项可能解释。")
        + comment("3", "editor", "Keep the constructed-example status and citation [3].")
        + "</w:comments>"
    )
    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        f'<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
        f'<Override PartName="/word/comments.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.comments+xml"/>'
        "</Types>"
    )
    rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
        "</Relationships>"
    )
    doc_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/comments" Target="comments.xml"/>'
        "</Relationships>"
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", content_types)
        z.writestr("_rels/.rels", rels)
        z.writestr("word/document.xml", document)
        z.writestr("word/comments.xml", comments)
        z.writestr("word/_rels/document.xml.rels", doc_rels)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--case-dir", required=True, help="directory to receive a synthetic input.json")
    args = ap.parse_args()
    out = Path(args.out)
    build_docx(out)
    case_dir = Path(args.case_dir)
    case_dir.mkdir(parents=True, exist_ok=True)
    meta = {
        "schema_status": "synthetic_self_test_only",
        "question_id": "faithful-rewrite",
        "case_id": "P00",
        "difficulty": "自检",
        "material": {"filename": out.name, "path": "../" + out.name, "format": "docx"},
        "instruction": "合成自检样例；非比赛材料。",
        "case_specific_instruction": "按批注委托改写编号段落。",
    }
    (case_dir / "input.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"docx": str(out), "input_json": str(case_dir / "input.json")}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
