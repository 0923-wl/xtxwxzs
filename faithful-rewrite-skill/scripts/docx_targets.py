#!/usr/bin/env python3
"""从案例 input.json 指向的 Word 原稿中提取编号目标段落。

读取正文段落与表格（按文档顺序）、黄色高亮、原生批注（word/comments.xml），
产出 targets.json 供改写与组装使用。仅依赖 Python 标准库。
"""
import argparse
import hashlib
import json
import os
import re
import sys
import zipfile
import xml.etree.ElementTree as ET

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
EID_RE = re.compile(r"^\s*[【\[]?\s*(E\d{2})\s*[】\]]?\s*(?:[:：.、\-—]|\s|$)")
CITATION_RE = re.compile(r"\[\d+(?:[,，]\s*\d+)*\]|\([^()]{2,60}\d{4}[^()]*\)")


def _local(tag):
    return tag.rsplit("}", 1)[-1] if "}" in tag else tag


def _run_text(r):
    parts = []
    for node in r.iter():
        if _local(node.tag) == "t" and node.text:
            parts.append(node.text)
        elif _local(node.tag) in ("br", "cr"):
            parts.append("\n")
        elif _local(node.tag) == "tab":
            parts.append("\t")
    return "".join(parts)


def _run_highlight(r):
    for node in r.iter():
        if _local(node.tag) == "highlight":
            val = node.get(W + "val", "none")
            if val and val.lower() not in ("none", "off"):
                return val
    return None


def _iter_block_paragraphs(body):
    """按文档顺序遍历正文与表格内的段落。"""
    for p in body.iter(W + "p"):
        yield p


def parse_paragraph(p, comments):
    parts = []
    highlighted = []
    seen_ids = set()
    open_start = {}
    open_end = {}
    for node in p.iter():
        name = _local(node.tag)
        if name == "commentRangeStart":
            cid = node.get(W + "id")
            if cid:
                seen_ids.add(cid)
                open_start[cid] = len("".join(parts))
            continue
        if name == "commentRangeEnd":
            cid = node.get(W + "id")
            if cid:
                open_end[cid] = len("".join(parts))
            continue
        if name == "r":
            text = _run_text(node)
            hl = _run_highlight(node)
            if text:
                parts.append(text)
                if hl:
                    highlighted.append({"text": text, "highlight": hl})
    text = "".join(parts)
    for cid in seen_ids:
        start = open_start.get(cid, 0)
        end = open_end.get(cid, len(text))
        seg = text[start:end]
        if cid in comments and seg.strip():
            comments[cid]["anchor"] = seg.strip()[:200]
    return text, highlighted, seen_ids


def load_comments(zf):
    comments = {}
    try:
        root = ET.fromstring(zf.read("word/comments.xml"))
    except KeyError:
        return comments
    for c in root.findall(W + "comment"):
        cid = c.get(W + "id")
        author = c.get(W + "author", "")
        texts = []
        for p in c.iter(W + "p"):
            t = "".join(x.text or "" for x in p.iter(W + "t"))
            if t.strip():
                texts.append(t.strip())
        comments[cid] = {"author": author, "text": "\n".join(texts), "anchor": ""}
    return comments


def extract(docx_path):
    out = {"paragraphs": [], "targets": []}
    with zipfile.ZipFile(docx_path) as zf:
        doc = ET.fromstring(zf.read("word/document.xml"))
        comments = load_comments(zf)
    body = doc.find(W + "body")
    for p in _iter_block_paragraphs(body):
        text, highlighted, cids = parse_paragraph(p, comments)
        if not text.strip():
            continue
        entry = {
            "index": len(out["paragraphs"]),
            "text": text,
            "highlighted": highlighted,
            "comment_ids": sorted(cids),
        }
        out["paragraphs"].append(entry)
        m = EID_RE.match(text)
        if m:
            tid = m.group(1)
            entry["target_id"] = tid
            ctexts = []
            for cid in sorted(cids):
                c = comments.get(cid, {})
                ctexts.append({"id": cid, "author": c.get("author", ""), "text": c.get("text", "")})
            plain = EID_RE.sub("", text, count=1).strip()
            out["targets"].append({
                "target_id": tid,
                "original": plain,
                "paragraph_index": entry["index"],
                "highlighted": highlighted,
                "comments": ctexts,
            })
    # 上下文
    idx = {t["paragraph_index"]: t for t in out["targets"]}
    for i, para in enumerate(out["paragraphs"]):
        t = idx.get(para["index"])
        if t is None:
            continue
        before = [out["paragraphs"][j]["text"] for j in range(max(0, i - 2), i)]
        after = [out["paragraphs"][j]["text"] for j in range(i + 1, min(len(out["paragraphs"]), i + 3))]
        t["context_before"] = before[-1][:300] if before else ""
        t["context_after"] = after[0][:300] if after else ""
        t["citations_in_original"] = sorted(set(CITATION_RE.findall(para["text"])))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", required=True, help="案例 input.json 路径（或直接给 .docx）")
    ap.add_argument("--out", required=True, help="targets.json 输出路径")
    ap.add_argument("--case-id", default=None, help="多案例目录时指定案例编号")
    args = ap.parse_args()

    docx = args.input
    case_id = None
    sha_expected = None
    if os.path.isdir(args.input):
        candidates = []
        for root, _dirs, files in os.walk(args.input):
            if "input.json" in files:
                try:
                    with open(os.path.join(root, "input.json"), encoding="utf-8") as f:
                        candidates.append((json.load(f).get("case_id"), root))
                except Exception:
                    pass
        if not candidates:
            print(f"ERROR: 目录 {args.input} 下未找到任何 input.json", file=sys.stderr)
            sys.exit(2)
        chosen = [c for c in candidates if c[0] == args.case_id]
        if len(candidates) > 1 and not chosen:
            print(f"AMBIGUOUS: 存在多个案例目录 {[c[0] for c in candidates]}，请用 --case-id 指定", file=sys.stderr)
            sys.exit(4)
        case_id, root = chosen[0] if chosen else candidates[0]
        args.input = os.path.join(root, "input.json")
    if args.input.lower().endswith(".json"):
        with open(args.input, encoding="utf-8") as f:
            cfg = json.load(f)
        case_id = cfg.get("case_id")
        mat = cfg.get("material", {})
        rel = mat.get("path") or mat.get("filename")
        if not rel:
            print("ERROR: input.json 缺少 material.path", file=sys.stderr)
            sys.exit(2)
        docx = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(args.input)), rel))
        sha_expected = (mat.get("sha256") or "").lower()

    if not os.path.exists(docx):
        print(f"ERROR: Word 材料不存在: {docx}", file=sys.stderr)
        sys.exit(3)

    sha = hashlib.sha256(open(docx, "rb").read()).hexdigest()
    sha_match = (sha_expected == sha) if sha_expected else None

    data = extract(docx)
    result = {
        "case_id": case_id,
        "docx_path": docx,
        "sha256": sha,
        "sha256_match": sha_match,
        "paragraph_count": len(data["paragraphs"]),
        "targets": data["targets"],
    }
    os.makedirs(os.path.dirname(os.path.abspath(args.out)) or ".", exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    tids = [t["target_id"] for t in result["targets"]]
    print(f"case={case_id} sha_match={sha_match} paragraphs={result['paragraph_count']} targets={tids}")
    if not tids:
        print("WARNING: 未识别到任何编号目标段，请人工检查 Word 中的编号格式", file=sys.stderr)


if __name__ == "__main__":
    main()
