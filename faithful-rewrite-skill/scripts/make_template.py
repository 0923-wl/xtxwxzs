#!/usr/bin/env python3
"""根据 targets.json 生成改写模板 rewrites.json。

original / highlighted / comments 已预填，agent 只需填写
replacement、keep_as_is、change_summary、checklist。
"""
import argparse
import json
import os
import sys


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--targets", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    with open(args.targets, encoding="utf-8") as f:
        targets = json.load(f)

    case_id = targets.get("case_id")
    if not case_id:
        print("ERROR: targets.json 缺少 case_id（多案例时请用 --case-id 重新解析）", file=sys.stderr)
        sys.exit(2)

    passages = []
    for t in targets["targets"]:
        passages.append({
            "target_id": t["target_id"],
            "original": t["original"],
            "highlighted": [h["text"] for h in t.get("highlighted", [])],
            "comments": [c["text"] for c in t.get("comments", [])],
            "replacement": "",
            "keep_as_is": False,
            "change_summary": "",
            "checklist": [],
        })

    out = {
        "case_id": case_id,
        "targets_found": [p["target_id"] for p in passages],
        "passages": passages,
    }
    os.makedirs(os.path.dirname(os.path.abspath(args.out)) or ".", exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)
    print(f"template written: {args.out} ({len(passages)} passages)")


if __name__ == "__main__":
    main()
