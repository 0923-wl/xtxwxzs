#!/usr/bin/env python3
"""组装 result.json：targets.json + rewrites.json -> 统一外层字段结果。"""
import argparse
import json
import os
import re
import sys

ID_PREFIX_RE = re.compile(r"^\s*[【\[]?\s*E\d{2}\s*[】\]]?\s*[:：.、\-—]?\s*")

STATUS_OK = "成功"
STATUS_PARTIAL = "部分完成"
STATUS_FAIL = "失败及原因"
STATUS_UNK = "无法判断"
VALID_STATUS = {STATUS_OK, STATUS_PARTIAL, STATUS_FAIL, STATUS_UNK}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--targets", required=True)
    ap.add_argument("--rewrites", required=True)
    ap.add_argument("--out", default="/app/output/result.json")
    args = ap.parse_args()

    with open(args.targets, encoding="utf-8") as f:
        targets = json.load(f)
    with open(args.rewrites, encoding="utf-8") as f:
        rw = json.load(f)

    case_id = rw.get("case_id") or targets.get("case_id")
    tmap = {t["target_id"]: t for t in targets["targets"]}
    warnings = []

    passages = []
    for p in rw.get("passages", []):
        tid = p["target_id"]
        item = {
            "target_id": tid,
            "replacement": (p.get("replacement") or "").strip(),
            "keep_as_is": bool(p.get("keep_as_is")),
            "change_summary": p.get("change_summary", ""),
            "checklist": p.get("checklist", []),
        }
        orig = tmap.get(tid, {}).get("original", "")
        item["original_excerpt"] = orig[:120]
        stripped = ID_PREFIX_RE.sub("", item["replacement"])
        if stripped != item["replacement"]:
            warnings.append(f"{tid}: 替换稿带编号前缀，已剥离（请以后直接写纯正文）")
            item["replacement"] = stripped
        passages.append(item)

    result = {
        "case_id": case_id,
        "result": {"passages": passages},
        "evidence": {
            "material_file": os.path.basename(targets.get("docx_path", "")),
            "material_sha256": targets.get("sha256", ""),
            "sha256_match": targets.get("sha256_match"),
            "targets_found": [p["target_id"] for p in passages],
            "source": "Word 正文+原生批注，经 scripts/docx_targets.py 解析",
        },
        "status": rw.get("status") or STATUS_OK,
        "uncertainties": rw.get("uncertainties", []),
    }
    if result["status"] not in VALID_STATUS:
        warnings.append(f"status 不在约定取值内: {result['status']}")

    out_path = args.out
    os.makedirs(os.path.dirname(os.path.abspath(out_path)) or ".", exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    print(f"result written: {out_path} ({len(passages)} passages)")
    for w in warnings:
        print(f"WARNING: {w}", file=sys.stderr)


if __name__ == "__main__":
    main()
