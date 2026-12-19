"""Evidence-first slide planner: one claim per slide, every claim locatable."""
from __future__ import annotations

import argparse
import re
from pathlib import Path
from typing import Any, Dict, List, Tuple

from common import (compact_source_ref, ensure_dir, log, numeric_tokens,
                    read_json, strip_unverified_numbers, verify_numeric_claim,
                    write_json)

ROLE_SEQUENCE = [
    "title", "roadmap", "question", "method", "result", "figure", "discussion", "conclusion", "references"
]
ROLE_CN = {
    "title": "标题", "roadmap": "汇报路线", "question": "研究问题", "method": "方法",
    "result": "结果", "figure": "图表证据", "discussion": "讨论与限制", "conclusion": "结论", "references": "参考文献"
}
ROLE_KEYWORDS = {
    "question": ["问题", "挑战", "目的", "aim", "problem", "challenge", "why", "motivation", "hypothesis", "假设", "研究"],
    "method": ["方法", "提出", "设计", "框架", "算法", "method", "approach", "we propose", "framework", "procedure", "dataset", "实验设置", "步骤"],
    "result": ["结果", "表明", "提高", "达到", "显著", "result", "achieve", "outperform", "improve", "demonstrate", "we find", "准确率"],
    "discussion": ["限制", "不足", "未来", "讨论", "limitation", "however", "future", "caveat", "remain"],
    "conclusion": ["结论", "总结", "综上", "conclusion", "in summary", "overall", "therefore"],
    "figure": ["figure", "fig.", "图", "table", "表", "caption"],
}


def clean_display(s: str) -> str:
    return re.sub(r"^\[p\d+\]\s*", "", str(s or "")).strip()


def sentence_records(source_text: str) -> List[Dict[str, Any]]:
    """Split source text into sentences and attach the correct [pN] page marker."""
    records: List[Dict[str, Any]] = []
    for m in re.finditer(r"\[p(\d+)\]\s*([^\[]+)", source_text or ""):
        page = int(m.group(1))
        chunk = m.group(2)
        for part in re.split(r"(?<=[。！？.!?])\s+|\n+", chunk):
            p = clean_display(part)
            if 12 <= len(p) <= 320 and not re.fullmatch(r"[\d\W_]+", p):
                records.append({"text": p, "page": page, "raw": m.group(0)[:300]})
    # fallback for text without page markers
    if not records:
        for part in re.split(r"(?<=[。！？.!?])\s+|\n+", source_text or ""):
            p = clean_display(part)
            if 12 <= len(p) <= 320 and not re.fullmatch(r"[\d\W_]+", p):
                records.append({"text": p, "page": None, "raw": p})
    return records


def score_sentence(s: str, role: str) -> float:
    low = s.lower()
    score = 0.0
    kws = ROLE_KEYWORDS.get(role, [])
    hits = sum(1 for kw in kws if kw.lower() in low)
    score += hits * 2.5
    if numeric_tokens(s):
        score += 1.2
    if re.search(r"(图|表|Figure|Fig\.|Table)\s*\d", s, re.I):
        score += 1.0
    if 30 <= len(s) <= 180:
        score += 0.8
    if s.startswith(("我们", "本文", "This paper", "We propose", "Our", "结果", "实验")):
        score += 0.5
    return score


def pick_claims(records: List[Dict[str, Any]], role: str, n: int, used: set[str]) -> List[Dict[str, Any]]:
    kws = ROLE_KEYWORDS.get(role, [])
    pool = [r for r in records if r["text"] not in used]
    keyword_pool = [r for r in pool if any(k.lower() in r["text"].lower() for k in kws)]
    chosen_pool = keyword_pool if keyword_pool else pool
    scored = [(score_sentence(r["text"], role), r) for r in chosen_pool]
    scored.sort(key=lambda x: (-x[0], x[1]["page"] or 0, x[1]["text"]))
    out = []
    for score, r in scored:
        if score <= 0:
            continue
        out.append({
            "text": r["text"][:240],
            "score": round(score, 2),
            "page": r["page"],
            "source_excerpt": r["raw"][:240],
        })
        used.add(r["text"])
        if len(out) >= n:
            break
    return out


def extract_paper_title(summary: Dict[str, Any]) -> str:
    case = summary.get("case", {}) or {}
    if isinstance(case.get("title"), str) and case["title"].strip():
        return case["title"].strip()[:70]
    for doc in summary.get("docs", []) or []:
        for line in str(doc.get("text", "")).splitlines():
            if line.strip().startswith("# "):
                return line.strip()[2:].strip()[:70]
    return "学术汇报：证据驱动的页面组织"


def make_title(role: str, claims: List[Dict[str, Any]], task_text: str, paper_title: str) -> str:
    if role == "title":
        return paper_title
    if claims:
        t = clean_display(claims[0]["text"])
        t = re.split(r"[。；;]", t)[0]
        return t[:46]
    m = re.search(r"题目[:：]\s*([^\n。；;]{4,60})", task_text)
    if m:
        return m.group(1).strip()
    return f"{ROLE_CN.get(role, role)}：证据与结论"


def build_plan(summary: Dict[str, Any]) -> Dict[str, Any]:
    source_text = summary.get("source_text", "") or ""
    task = summary.get("task", {}) or {}
    task_text = summary.get("task_text", "") or ""
    figures = summary.get("figures", []) or []
    docs = summary.get("docs", []) or []
    case = summary.get("case", {}) or {}

    n = task.get("slide_count") or 8
    n = max(1, min(int(n), 20))
    roles: List[str] = []
    for i in range(n):
        roles.append(ROLE_SEQUENCE[i] if i < len(ROLE_SEQUENCE) else "result")
    if n > len(ROLE_SEQUENCE):
        roles[-1] = "references"

    records = sentence_records(source_text)
    primary_doc = docs[0] if docs else {"path": "material", "pages": []}
    paper_title = extract_paper_title(summary)
    uncertainties: List[str] = list(summary.get("notes", []) or [])

    labeled_figs = [f for f in figures if f.get("image") and not f.get("label", "").startswith("图（未编号")]
    wanted = set(task.get("figure_labels") or [])
    preferred = [f for f in labeled_figs if any(w in f.get("label", "") for w in wanted)]
    fig_pool = preferred or labeled_figs or [f for f in figures if f.get("image")]

    # Assign claims by narrative priority so the best sentence is not wasted on a wrong role.
    used: set[str] = set()
    claims_by_role: Dict[str, List[Dict[str, Any]]] = {}
    for role in ["question", "method", "result", "discussion", "conclusion", "figure", "roadmap", "references"]:
        count = 1 if role in {"roadmap", "references"} else (3 if role in {"result", "method"} else 2)
        claims_by_role[role] = pick_claims(records, role, count, used)

    # Ensure every content slide has at least two evidence-backed bullets. Reused
    # sentences are explicitly flagged so reviewers can see the evidence is repeated.
    for role, claims in claims_by_role.items():
        if role in {"title", "roadmap", "references"}:
            continue
        have = {c["text"] for c in claims}
        ranked = sorted(records, key=lambda r: -score_sentence(r["text"], role))
        for r in ranked:
            if len(claims) >= 2:
                break
            if r["text"] in have:
                continue
            claims.append({
                "text": r["text"][:240],
                "score": round(score_sentence(r["text"], role), 2),
                "page": r["page"],
                "source_excerpt": r["raw"][:240],
                "reused_evidence": True,
            })
            have.add(r["text"])

    slides: List[Dict[str, Any]] = []
    for i, role in enumerate(roles, start=1):
        claims = claims_by_role.get(role, [])
        bullets: List[str] = []
        ev: List[Dict[str, Any]] = []

        if role == "title":
            bullets = [f"研究主线：问题 → 方法 → 结果 → 限制 → 结论"]
            ev.append({"type": "structure", "source": compact_source_ref(primary_doc), "page": None,
                       "locator": "task.narrative", "excerpt": "结构页，不引入新事实", "verbatim": True})
        elif role == "roadmap":
            bullets = [
                "研究问题与动机",
                "方法与实验设置",
                "关键结果与图表证据",
                "讨论、限制与结论",
            ]
            ev.append({"type": "structure", "source": compact_source_ref(primary_doc), "page": None,
                       "locator": "task.narrative", "excerpt": "结构页，不引入新事实", "verbatim": True})
        else:
            for c in claims:
                clean, bad = strip_unverified_numbers(c["text"], source_text)
                if "[数值待核对]" in clean:
                    uncertainties.append(f"slide {i}: 数字未能在原文逐字匹配，已标记待核对：{', '.join(bad)}")
                bullets.append(clean)
                ev.append({
                    "type": "text",
                    "source": compact_source_ref(primary_doc, c.get("page")),
                    "page": c.get("page"),
                    "locator": f"p{c.get('page')}" if c.get("page") else "section:unknown",
                    "excerpt": c["source_excerpt"][:200],
                    "verbatim": c["text"] in source_text,
                    "reused_evidence": bool(c.get("reused_evidence")),
                })

        if not bullets:
            bullets = [f"原文未抽取到可用于“{ROLE_CN.get(role, role)}”的明确句子，本页仅保留结构占位。"]
            uncertainties.append(f"slide {i}: 无可靠文本证据，使用结构占位而非编造内容。")
            ev.append({"type": "text", "source": compact_source_ref(primary_doc), "page": None,
                       "locator": "unknown", "excerpt": "", "verbatim": False})

        fig = None
        if role == "figure":
            if fig_pool:
                fig = fig_pool[(i - 1) % len(fig_pool)]
                ev.append({
                    "type": "figure",
                    "source": compact_source_ref(primary_doc, fig.get("page")),
                    "page": fig.get("page"),
                    "locator": fig.get("label", "figure"),
                    "excerpt": fig.get("caption", "")[:200],
                    "image": fig.get("image"),
                    "status": fig.get("status"),
                })
                if fig.get("caption"):
                    bullets.insert(0, f"{fig.get('label','图')}：{fig.get('caption','')[:110]}")
            else:
                uncertainties.append(f"slide {i}: 任务/材料未提供可用原图，未生成占位图。")

        notes = f"讲解顺序：{ROLE_CN.get(role, role)} → 证据定位 → 与主线关系。"
        if ev:
            notes += " 证据：" + "; ".join(f"{e.get('source')} {e.get('locator')}" for e in ev[:3])

        slides.append({
            "page": i,
            "role": role,
            "role_cn": ROLE_CN.get(role, role),
            "title": make_title(role, claims, task_text, paper_title),
            "bullets": bullets[:4],
            "evidence": ev,
            "figure": fig,
            "notes": notes,
            "uncertainties": [u for u in uncertainties if u.startswith(f"slide {i}:")],
            "template_layout_hint": role,
        })

    edits = case.get("edits") or task.get("edit_targets") or []
    plan = {
        "case_id": summary.get("case_id"),
        "slide_count": n,
        "language": task.get("language", "zh"),
        "audience": task.get("audience"),
        "duration_min": task.get("duration_min"),
        "paper_title": paper_title,
        "slides": slides,
        "figures": figures,
        "edit_requests": edits,
        "uncertainties": uncertainties,
        "narrative": "问题 → 方法 → 结果 → 图表证据 → 讨论/限制 → 结论",
    }
    return plan


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--summary", required=True)
    ap.add_argument("--work", required=True)
    args = ap.parse_args()
    work = ensure_dir(args.work)
    summary = read_json(args.summary, {}) or {}
    plan = build_plan(summary)
    write_json(work / "slide_plan.json", plan)
    log(f"Planned {len(plan['slides'])} slides; {len(plan['uncertainties'])} uncertainty note(s).")


if __name__ == "__main__":
    main()
