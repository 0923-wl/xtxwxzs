#!/usr/bin/env python3
"""Phase 5b — answer in-library search questions from manifest evidence only."""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import case_id_of, load_case, log_line, normalize_title, read_json, write_json  # noqa: E402


def collect_questions(case: dict, task_text: str):
    qs = []
    for key in ("questions", "queries", "searches", "asks", "tasks", "workorder", "questions_to_answer"):
        v = case.get(key)
        if isinstance(v, list):
            for q in v:
                if isinstance(q, str) and q.strip():
                    qs.append(q.strip())
                elif isinstance(q, dict):
                    t = q.get("question") or q.get("q") or q.get("text") or q.get("query")
                    if t:
                        qs.append(str(t).strip())
    if task_text:
        for line in task_text.splitlines():
            s = line.strip()
            if re.match(r"^\d+[.、)]\s*\S", s) and ("？" in s or "?" in s or
                                                    re.search(r"(?i)which|what|where|how many|find|locate|哪个|哪些|什么|哪里|几个|找出|找到", s)):
                qs.append(re.sub(r"^\d+[.、)]\s*", "", s))
        if not qs:
            for line in task_text.splitlines():
                s = line.strip()
                if ("？" in s or s.endswith("?")) and 6 <= len(s) <= 200:
                    qs.append(s)
    seen, out = set(), []
    for q in qs:
        if q not in seen:
            seen.add(q)
            out.append(q)
    return out


def field_value(m, name):
    f = (m.get("fields") or {}).get(name) or {}
    return f.get("value")


def build_records(meta, placement):
    recs = []
    for m in meta["files"]:
        rel = m["relpath"]
        pl = placement.get("placed", {}).get(rel, {})
        recs.append({
            "relpath": rel,
            "library_path": pl.get("library_path"),
            "disposition": pl.get("disposition"),
            "role": pl.get("role"),
            "family_id": pl.get("family_id"),
            "title": field_value(m, "title"),
            "authors": field_value(m, "authors"),
            "year": field_value(m, "year"),
            "journal": field_value(m, "journal"),
            "doi": field_value(m, "doi"),
            "abstract": field_value(m, "abstract"),
            "keywords": field_value(m, "keywords"),
            "tags": pl.get("tags", []),
        })
    return recs


def match_records(q, recs):
    nq = normalize_title(q)
    tokens = [t for t in re.split(r"\s+", nq) if len(t) >= 2]
    cjk = re.findall(r"[一-鿿]{2,}", q)
    scored = []
    for r in recs:
        score, evid = 0, []
        blob_parts = [str(r.get(k) or "") for k in ("title", "abstract", "journal", "doi")]
        blob_parts += [t.get("tag", "") for t in r.get("tags", [])]
        blob_parts += [str(k) for k in (r.get("keywords") or [])]
        blob = normalize_title(" ".join(blob_parts))
        for t in tokens:
            if t in blob:
                score += 1
                evid.append(f"token:{t}")
        for c in cjk:
            raw = " ".join(str(r.get(k) or "") for k in ("title", "abstract"))
            if c in raw:
                score += 2
                evid.append(f"zh:{c}")
        if score:
            scored.append((score, r, evid))
    scored.sort(key=lambda x: (-x[0], x[1]["relpath"]))
    return scored


def answer_one(q, recs, vg):
    ql = q.lower()
    out = {"question": q, "answer": None, "evidence": [], "confidence": "low", "status": "answered"}

    if re.search(r"(?i)缺|missing|what.*lack|哪些.*没有", q) and re.search(r"(?i)doi|作者|author|年份|year|元数据|metadata", q):
        missing = []
        for r in recs:
            lacks = [k for k in ("doi", "year", "authors", "title") if not r.get(k)]
            if lacks:
                missing.append({"file": r["relpath"], "missing_fields": lacks,
                                "library_path": r["library_path"]})
        out["answer"] = {"count": len(missing), "files": missing[:50]}
        out["evidence"] = [{"file": x["file"], "fields_absent": x["missing_fields"]} for x in missing[:10]]
        out["confidence"] = "high"
        return out

    if re.search(r"(?i)how many|多少|几个|数量|count", q):
        def uniq(records):
            seen, out = set(), []
            for r in records:
                key = r.get("family_id") or r["relpath"]
                if key not in seen:
                    seen.add(key)
                    out.append(r)
            return out

        lit = [r for r in recs if r.get("role") not in {"administrative", None} and
               not (r.get("library_path") or "").startswith(("reference/", "datasets/"))]
        if re.search(r"(?i)preprint|预印本", q):
            hits = uniq([r for r in lit if r.get("role") == "preprint"])
            out["answer"] = {"count": len(hits), "unit": "preprint_works",
                             "files": [h["relpath"] for h in hits],
                             "note": "按版本族去重计数；重复下载副本不计"}
        elif re.search(r"(?i)duplicate|重复", q):
            n = sum(1 for r in recs if r.get("disposition") == "duplicate_of")
            out["answer"] = {"count": n, "unit": "duplicate_copies"}
        elif re.search(r"(?i)supplement|补充", q):
            hits = uniq([r for r in lit if r.get("role") == "supplementary"])
            out["answer"] = {"count": len(hits), "unit": "supplementary_works",
                             "files": [h["relpath"] for h in hits]}
        else:
            out["answer"] = {"count": len(lit), "unit": "literature_files"}
        out["confidence"] = "high"
        out["evidence"] = [{"manifest": "final_manifest.json:files[]"}]
        return out

    if re.search(r"(?i)正式版|最终版|version of record|published version|哪个版本|which version", q):
        scored = match_records(q, recs)
        target_rels = [r["relpath"] for s, r, e in scored[:3]] if scored else []
        fam_hits = []
        if target_rels:
            for f in vg.get("families", []):
                mem_ids = [x["id"] for x in f["members"]]
                if any(t in mem_ids for t in target_rels):
                    fam_hits.append(f)
        answers = []
        for f in fam_hits:
            can = f["canonical"]
            rec = next((r for r in recs if r["relpath"] == can), None)
            if not rec:
                continue
            role = rec.get("role")
            note = ""
            if role == "preprint":
                note = "库内该族最高版本为预印本；正式发表版未入库"
            answers.append({
                "family_id": f["family_id"], "canonical": can,
                "library_path": rec.get("library_path"), "role": role,
                "title": rec.get("title"), "doi": rec.get("doi"),
                "members": [{"id": x["id"], "role": x["role"]} for x in f["members"]],
                "note": note,
            })
        if answers:
            out["answer"] = answers
            out["evidence"] = [{"version_graph": a["family_id"], "canonical": a["canonical"]}
                               for a in answers]
            out["confidence"] = "high"
        else:
            out["status"] = "insufficient_evidence"
            out["answer"] = "库内证据不足：问题指向的文献未在库内形成版本族"
        return out

    scored = match_records(q, recs)
    if not scored:
        out["status"] = "insufficient_evidence"
        out["answer"] = "库内证据不足：没有文件的标题/摘要/关键词命中问题关键词"
        return out
    top = []
    for score, r, evid in scored[:5]:
        top.append({
            "file": r["relpath"], "library_path": r["library_path"],
            "title": r["title"], "doi": r["doi"], "year": r["year"],
            "role": r["role"], "match_score": score, "match_terms": evid[:8],
        })
    out["answer"] = top
    out["evidence"] = [{"file": t["file"], "matched": t["match_terms"]} for t in top]
    out["confidence"] = "high" if scored[0][0] >= 3 else "medium"
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--case", required=False, default=None)
    ap.add_argument("--task-md", required=False, default=None)
    args = ap.parse_args()

    work, out = Path(args.work), Path(args.out)
    cat = out / "00_catalog"
    meta = read_json(cat / "meta.json")
    placement = read_json(cat / "placement.json")
    vg = read_json(cat / "version_graph.json")
    case = load_case(args.case) if args.case else {}

    task_text = ""
    if args.task_md and Path(args.task_md).exists():
        task_text = Path(args.task_md).read_text(encoding="utf-8", errors="replace")
    else:
        for cand in ("/input/task.md", "task.md"):
            if Path(cand).exists():
                task_text = Path(cand).read_text(encoding="utf-8", errors="replace")
                break

    questions = collect_questions(case, task_text)
    if not questions:
        write_json(cat / "answers.json", {
            "case_id": case_id_of(case), "status": "skipped",
            "reason": "no_questions_found_in_case_or_task", "answers": [],
        })
        log_line(work, "- answer_queries: skipped (no questions)")
        print("answer_queries: skipped (no questions)")
        return 0

    recs = build_records(meta, placement)
    answers = [answer_one(q, recs, vg) for q in questions]
    write_json(cat / "answers.json", {
        "case_id": case_id_of(case), "status": "done",
        "question_count": len(answers), "answers": answers,
        "evidence_policy": "只依据 meta/placement/version_graph 中的字段与证据摘录回答；不足则 insufficient_evidence",
    })
    log_line(work, f"- answer_queries: questions={len(answers)} "
                   f"insufficient={sum(1 for a in answers if a['status'] != 'answered')}")
    print(f"answer_queries: {len(answers)} questions")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
