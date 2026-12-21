#!/usr/bin/env python3
"""生成合成 Word 测试样例（含黄色高亮与原生批注），用于端到端自检。

产物不含任何真实研究数据，仅供验证 docx_targets.py 解析与全链路组装。
"""
import argparse
import json
import os
import zipfile
from xml.sax.saxutils import escape

CT = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
<Default Extension="xml" ContentType="application/xml"/>
<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>
<Override PartName="/word/comments.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.comments+xml"/>
</Types>"""

RELS = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>
</Relationships>"""

W_NS = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'


def run(text, highlight=None):
    h = f'<w:highlight w:val="{highlight}"/>' if highlight else ""
    rpr = f"<w:rPr>{h}</w:rPr>" if h else ""
    return f'<w:r>{rpr}<w:t xml:space="preserve">{escape(text)}</w:t></w:r>'


def para(content, cstart=None, cend=None):
    s = f'<w:commentRangeStart w:id="{cstart}"/>' if cstart else ""
    e = f'<w:commentRangeEnd w:id="{cend}"/><w:r><w:rPr><w:rStyle w:val="CommentReference"/></w:rPr><w:commentReference w:id="{cend}"/></w:r>' if cend else ""
    return f"<w:p>{s}{content}{e}</w:p>"


def comment(cid, author, text):
    return (f'<w:comment w:id="{cid}" w:author="{escape(author)}" w:date="2026-01-01T00:00:00Z">'
            f"<w:p><w:r><w:t>{escape(text)}</w:t></w:r></w:p></w:comment>")


def build_xml(paras, comments):
    body = "".join(paras)
    return (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            f'<w:document {W_NS}><w:body>{body}<w:sectPr/></w:body></w:document>')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True, help="输出 docx 路径")
    ap.add_argument("--case-dir", required=True, help="写入 input.json 的案例目录")
    ap.add_argument("--case-id", default="P00")
    args = ap.parse_args()

    paras = [
        para(run("本文档为合成测试样例，用于验证解析与组装链路，不含真实研究内容。")),
        para(
            run("E01 ", ) + run("本方案具有重要意义，有望显著提升检测效率", "yellow")
            + run("，同时也能在一定程度上降低成本，值得深入研究。"),
            cstart="1", cend="1"),
        para(run("背景段落：系统此前依赖人工目视检查，周期为每周一次。", )),
        para(
            run("E02 ")
            + run("研究结果显示A组高于B组[1]", "yellow")
            + run("，同时B组也高于A组，这可能与学习投入有关，这可能与教师反馈有关。"),
            cstart="2", cend="2"),
        para(run("结论段落（未编号，不在编辑范围）。")),
    ]
    comments = [
        comment("1", "editor", "请删除无信息量拔高，保留'拟将巡检周期缩短到每日一次'这一待验证事项与未开展状态。"),
        comment("2", "editor", "趋势重报与套式解释需压缩；保留A高于B的比较方向与引文[1]位置。"),
    ]
    os.makedirs(os.path.dirname(os.path.abspath(args.out)) or ".", exist_ok=True)
    with zipfile.ZipFile(args.out, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", CT)
        zf.writestr("_rels/.rels", RELS)
        zf.writestr("word/document.xml", build_xml(paras, comments))
        zf.writestr("word/comments.xml",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            f'<w:comments {W_NS}>{"".join(comments)}</w:comments>')

    import hashlib
    sha = hashlib.sha256(open(args.out, "rb").read()).hexdigest()
    os.makedirs(args.case_dir, exist_ok=True)
    cfg = {
        "case_id": args.case_id,
        "material": {"filename": os.path.basename(args.out),
                     "path": os.path.relpath(args.out, args.case_dir).replace("\\", "/"),
                     "sha256": sha, "format": "docx"},
        "instruction": "合成样例；读取 Word 正文与原生批注执行。",
    }
    with open(os.path.join(args.case_dir, "input.json"), "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)
    print(f"fixture: {args.out}  sha256: {sha[:16]}...")


if __name__ == "__main__":
    main()
