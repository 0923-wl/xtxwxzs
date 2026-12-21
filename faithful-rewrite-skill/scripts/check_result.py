#!/usr/bin/env python3
"""对 result.json 做确定性自查。

只报告可定位的事实（缺失、逐字不匹配、编号前缀等），不做语义判断。
输出 verdict: pass / review / fail。
"""
import argparse
import json
import re
import sys

ID_PREFIX_RE = re.compile(r"^\s*[【\[]?\s*E\d{2}\s*[】\]]?\s*[:：.、\-—]?\s*")
CITATION_RE = re.compile(r"\[\d+(?:[,，]\s*\d+)*\]|\([^()]{2,60}\d{4}[^()]*\)")
NUM_RE = re.compile(r"\d+(?:\.\d+)?")
VALID_STATUS = {"kept", "preserved", "adjusted", "pending", "dropped"}
OUTER_STATUS = {"成功", "部分完成", "无法判断"}
VALID_OUTER = OUTER_STATUS | {s for s in {"失败及原因"}}


def squash(s):
    return re.sub(r"\s+", "", s or "")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--result", required=True)
    ap.add_argument("--targets", required=True)
    ap.add_argument("--out", default=None, help="可选，把报告写入 JSON 文件")
    args = ap.parse_args()

    result = json.load(open(args.result, encoding="utf-8"))
    targets = json.load(open(args.targets, encoding="utf-8"))

    errors = []
    review = []
    tmap = {t["target_id"]: t for t in targets["targets"]}
    expected = sorted(tmap.keys())
    passages = result.get("result", {}).get("passages", [])
    pmap = {p["target_id"]: p for p in passages}

    # 1. 覆盖完整
    missing = [t for t in expected if t not in pmap]
    extra = [t for t in pmap if t not in tmap]
    if missing:
        errors.append(f"缺少目标段: {missing}")
    if extra:
        errors.append(f"多余目标段: {extra}")

    for tid in expected:
        p = pmap.get(tid)
        if not p:
            continue
        t = tmap[tid]
        rep = p.get("replacement", "").strip()
        orig = t.get("original", "")
        if not rep:
            errors.append(f"{tid}: replacement 为空")
            continue
        if ID_PREFIX_RE.match(rep):
            errors.append(f"{tid}: 替换稿以编号开头")
        # keep_as_is 必须逐字相同且有理由
        if p.get("keep_as_is"):
            if squash(rep) != squash(orig):
                errors.append(f"{tid}: keep_as_is=true 但替换稿与原文不同")
            if not (p.get("change_summary") or "").strip():
                errors.append(f"{tid}: keep_as_is=true 但缺少理由说明")
        else:
            if squash(rep) == squash(orig):
                review.append(f"{tid}: 替换稿与原文逐字相同但未标 keep_as_is")
        # 数字保真（keep_as_is 除外）
        if not p.get("keep_as_is"):
            o_nums = NUM_RE.findall(orig)
            r_nums = NUM_RE.findall(rep)
            missing_nums = [n for n in o_nums if n not in r_nums]
            if missing_nums:
                review.append(f"{tid}: 原文数字未出现在改稿中（若确属删除套话中的数字请在 uncertainties 说明）: {missing_nums}")
            # 引文保真
            o_cit = CITATION_RE.findall(orig)
            r_cit = CITATION_RE.findall(rep)
            if o_cit and len(o_cit) > len(r_cit):
                review.append(f"{tid}: 原文引文数量多于改稿（引文不得删）: 原文{o_cit} 改稿{r_cit}")
            # 未新增拔高强度词
            for w in ("证明", "证实", "显著", "proves", "definitely", "strongly demonstrates"):
                if w.lower() in rep.lower() and w.lower() not in orig.lower():
                    review.append(f"{tid}: 改稿新增力度词 '{w}'（不得增强论断）")
            # 核对表
            cl = p.get("checklist", [])
            if not (3 <= len(cl) <= 6):
                review.append(f"{tid}: 核对表条数 {len(cl)} 不在 3—6")
            rep_sq = squash(rep)
            orig_sq = squash(orig)
            for c in cl:
                st = c.get("status", "")
                if st not in VALID_STATUS:
                    errors.append(f"{tid}: checklist status 非法: {st}")
                qo = squash(c.get("quote_original", ""))
                qr = squash(c.get("quote_rewritten", ""))
                if qo and qo not in orig_sq:
                    errors.append(f"{tid}: quote_original 非逐字（查不到）: {c.get('quote_original','')[:30]}")
                if qr and qr not in rep_sq:
                    errors.append(f"{tid}: quote_rewritten 非逐字（查不到）: {c.get('quote_rewritten','')[:30]}")

    # 2. 外层字段
    if not result.get("case_id"):
        errors.append("缺少 case_id")
    if result.get("status") not in VALID_OUTER:
        errors.append(f"status 非法: {result.get('status')}")
    ev = result.get("evidence", {})
    if not ev.get("material_sha256"):
        review.append("evidence 缺少 material_sha256")

    verdict = "fail" if errors else ("review" if review else "pass")
    report = {"verdict": verdict, "errors": errors, "review": review}
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=2)
    sys.exit(0 if verdict != "fail" else 1)


if __name__ == "__main__":
    main()
