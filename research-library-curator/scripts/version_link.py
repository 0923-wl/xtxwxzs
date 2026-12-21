#!/usr/bin/env python3
"""Phase 3b — cluster version families, assign roles, pick canonical with evidence."""
from __future__ import annotations

import argparse
import difflib
import hashlib
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import (  # noqa: E402
    case_id_of,
    load_case,
    log_line,
    normalize_title,
    read_json,
    write_json,
)

SUPERSEDE_RE = re.compile(
    r"(?i)(取代|已被|被\s*\S+\s*取代|supersed(?:e|ed)|replaced by|updated by|修订自|revised from|"
    r"取代自|见\s*\S*正式版|正式版见)"
)
ROLE_ORDER = ["published", "accepted_manuscript", "revision", "erratum", "preprint", "supplementary", "unknown"]


def classify_role(m: dict, catalog_notes: list):
    """Role from content signals + catalog notes; never guessed without a signal."""
    sig = m.get("signals") or {}
    evidence = []
    if sig.get("catalog_file") or sig.get("tabular"):
        return "administrative", ["not-literature:catalog-or-table"]
    role = "unknown"
    if sig.get("supplementary"):
        role, _ = "supplementary", evidence.append("content:supplementary-marker")
    elif sig.get("erratum"):
        role, _ = "erratum", evidence.append("content:erratum-marker")
    elif sig.get("accepted_ms"):
        role, _ = "accepted_manuscript", evidence.append("content:accepted-ms-marker")
    elif sig.get("preprint"):
        role, _ = "preprint", evidence.append("content:preprint-marker")
    elif sig.get("conference"):
        role, _ = "published", evidence.append("content:conference-venue")
    elif sig.get("thesis"):
        role, _ = "published", evidence.append("content:thesis-marker")
    else:
        f = m.get("fields") or {}
        j = (f.get("journal") or {}).get("value")
        vol = (f.get("year") or {}).get("source", "")
        if j and (vol.startswith("text:volume") or (f.get("doi") or {}).get("confidence") == "high"):
            role, _ = "published", evidence.append("journal+volume-or-doi")
    for note in catalog_notes:
        if not note:
            continue
        if re.search(r"(?i)preprint|预印本", note):
            role = "preprint" if role == "unknown" else role
            evidence.append(f"catalog-note:preprint:{note[:60]}")
        if re.search(r"(?i)supplement|补充", note):
            role = "supplementary" if role == "unknown" else role
            evidence.append(f"catalog-note:supplementary:{note[:60]}")
        if re.search(r"(?i)revis|修订", note) and role in {"unknown", "published"}:
            if role == "published":
                role = "revision"
            evidence.append(f"catalog-note:revision:{note[:60]}")
        if re.search(r"(?i)正式版|published|version of record", note) and role == "unknown":
            role = "published"
            evidence.append(f"catalog-note:published:{note[:60]}")
    return role, evidence


def supersedes_edges(relpath: str, notes: list):
    edges = []
    for note in notes:
        if note and SUPERSEDE_RE.search(note):
            edges.append({"from": relpath, "note": note[:200], "type": "supersedes_note"})
    return edges


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--case", required=False, default=None)
    args = ap.parse_args()

    work, out = Path(args.work), Path(args.out)
    cat = out / "00_catalog"
    inv = read_json(cat / "inventory.json")
    meta = read_json(cat / "meta.json")
    alias = read_json(cat / "alias_map.json")
    case = load_case(args.case) if args.case else {}

    by_hash = {}
    for e in inv["files"]:
        if e.get("sha256"):
            by_hash.setdefault(e["sha256"], []).append(e["relpath"])

    catalog_notes = {}
    for m in alias.get("files", []):
        ms = [x for x in m.get("matches", [])]
        if not ms:
            continue
        # only the strongest match's note defines version semantics for this file
        best = max(ms, key=lambda x: (x.get("score", 0), x.get("method") == "doi"))
        if best.get("catalog_note"):
            catalog_notes[m["relpath"]] = [best["catalog_note"]]

    nodes = []
    mtime_by_rel = {e["relpath"]: e.get("mtime", 0) for e in inv.get("files", [])}
    for m in meta["files"]:
        if m.get("status") != "ok":
            continue
        f = m.get("fields", {})
        notes = catalog_notes.get(m["relpath"], [])
        role, evid = classify_role(m, notes)
        arx = (f.get("arxiv_id") or {}).get("value") or ""
        mv = re.search(r"v(\d+)$", arx or "")
        # note direction: "已被X取代/superseded by" => older; "取代X/supersedes/最终版" => newer
        superseded_by_note = any(
            n and re.search(r"(?i)已被.{0,12}取代|superseded by|replaced by|取代自", n) for n in notes)
        keeps_note = any(
            n and re.search(r"(?i)(?<!已)取代(?!自)|supersedes\b|replaces\b|最终版|version of record", n)
            and not superseded_by_note for n in notes)
        nodes.append({
            "id": m["relpath"],
            "sha256": m.get("sha256"),
            "doi": (f.get("doi") or {}).get("value"),
            "arxiv_id": (f.get("arxiv_id") or {}).get("value"),
            "arxiv_ver": int(mv.group(1)) if mv else 0,
            "mtime": mtime_by_rel.get(m["relpath"], 0) or 0,
            "title": (f.get("title") or {}).get("value"),
            "normalized_title": normalize_title((f.get("title") or {}).get("value") or ""),
            "first_author": (f.get("first_author_surname") or {}).get("value"),
            "year": (f.get("year") or {}).get("value"),
            "role": role,
            "role_evidence": evid,
            "supersedes_note": keeps_note,
            "superseded_by_note": superseded_by_note,
            "text_fp": (f.get("text_fingerprint") or {}).get("value"),
            "flags": m.get("flags", {}),
        })

    # ---- union-find clustering
    parent = {n["id"]: n["id"] for n in nodes}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    edge_log = []

    def add_edge(a, b, typ, evidence):
        union(a, b)
        edge_log.append({"a": a, "b": b, "type": typ, "evidence": evidence})

    idx = {n["id"]: n for n in nodes}
    # 1 doi
    by_doi = {}
    for n in nodes:
        if n["doi"]:
            by_doi.setdefault(n["doi"], []).append(n["id"])
    for doi, ids in by_doi.items():
        for other in ids[1:]:
            add_edge(ids[0], other, "same_doi", doi)
    # 2 arxiv base id
    by_arx = {}
    for n in nodes:
        if n["arxiv_id"]:
            base = re.sub(r"v\d+$", "", n["arxiv_id"])
            by_arx.setdefault(base, []).append(n["id"])
    for base, ids in by_arx.items():
        for other in ids[1:]:
            add_edge(ids[0], other, "same_arxiv", base)
    # 3 title + author + year
    by_key = {}
    for n in nodes:
        if n["normalized_title"] and n["first_author"]:
            yr = n["year"] or "0000"
            by_key.setdefault((n["normalized_title"], n["first_author"], yr[:3]), []).append(n["id"])
    for key, ids in by_key.items():
        for other in ids[1:]:
            add_edge(ids[0], other, "title+author+year", str(key))
    # 4 fuzzy title (only same first author)
    rich = [n for n in nodes if n["normalized_title"] and n["first_author"]]
    for i in range(len(rich)):
        for j in range(i + 1, len(rich)):
            a, b = rich[i], rich[j]
            if find(a["id"]) == find(b["id"]):
                continue
            if a["first_author"] != b["first_author"]:
                continue
            r = difflib.SequenceMatcher(None, a["normalized_title"], b["normalized_title"]).ratio()
            if r >= 0.92:
                add_edge(a["id"], b["id"], "title-fuzzy", f"ratio={r:.3f}")

    families = {}
    for n in nodes:
        families.setdefault(find(n["id"]), []).append(n["id"])

    # exact duplicates inside family (or across): same hash
    dup_edges = []
    dup_secondaries = set()
    for h, ids in by_hash.items():
        if len(ids) > 1:
            for other in ids[1:]:
                add_edge(ids[0], other, "same_sha256", h[:16])
                dup_edges.append({"canonical": ids[0], "duplicate": other, "sha256": h})
                dup_secondaries.add(other)
    for n in nodes:
        n["is_dup_secondary"] = n["id"] in dup_secondaries

    # near-duplicates: same extracted-text fingerprint, different bytes
    near_edges = []
    by_text = {}
    for n in nodes:
        if n.get("text_fp") and not n.get("is_dup_secondary"):
            by_text.setdefault(n["text_fp"], []).append(n["id"])
    near_secondaries = set()
    for tf, ids in by_text.items():
        ids = sorted(ids)
        if len(ids) > 1:
            for other in ids[1:]:
                near_edges.append({"canonical": ids[0], "near_duplicate": other, "text_fp": tf})
                near_secondaries.add(other)
    for n in nodes:
        n["is_near_dup_secondary"] = n["id"] in near_secondaries

    # near-duplicate: same text fingerprint
    # (recompute cheaply from meta title fingerprint + size? use title_fingerprint+year as weak signal -> skip)
    # ---- canonical selection per family
    fam_out = []
    for fam_id, members in sorted(families.items(), key=lambda kv: sorted(kv[1])[0]):
        mem_nodes = [idx[m] for m in sorted(members)]
        conflicts = []
        # catalog supersede notes
        edges = []
        for m in mem_nodes:
            for note in catalog_notes.get(m["id"], []):
                if note and SUPERSEDE_RE.search(note):
                    edges.append({"type": "supersedes_note", "from": m["id"], "note": note[:200]})
                    m["role_evidence"].append(f"catalog-supersede-note:{note[:60]}")
        ranked = sorted(mem_nodes, key=lambda n: (
            ROLE_ORDER.index(n["role"]) if n["role"] in ROLE_ORDER else 99,
            1 if n.get("is_dup_secondary") else 0,     # exact-copy never canonical
            1 if n.get("is_near_dup_secondary") else 0,
            0 if n.get("supersedes_note") else 1,      # note "取代X" -> keep first
            1 if n.get("superseded_by_note") else 0,   # note "已被X取代" -> keep last
            -n.get("arxiv_ver", 0),                    # later arXiv version first
            -n.get("mtime", 0),                        # later mtime first
            n["id"]))
        canonical = ranked[0]
        fam_key = hashlib.md5("|".join(sorted(members)).encode("utf-8")).hexdigest()[:8]
        fam_out.append({
            "family_id": f"fam-{fam_key}",
            "members": [{"id": n["id"], "sha256": n["sha256"], "role": n["role"],
                         "role_evidence": n["role_evidence"]} for n in mem_nodes],
            "canonical": canonical["id"],
            "canonical_reason": f'role_rank[{canonical["role"]}] by rules/versions.md canonical order',
            "edges": edges,
            "conflicts": conflicts,
        })

    payload = {
        "case_id": case_id_of(case),
        "node_count": len(nodes),
        "family_count": len(fam_out),
        "graph_edges": edge_log,
        "duplicates": dup_edges,
        "near_duplicates": near_edges,
        "families": fam_out,
        "note": "全量保留策略：canonical 入正册，其余角色各留一份或入 _archive/superseded/，同哈希/同文本副本入 _archive/duplicates/。",
    }
    write_json(cat / "version_graph.json", payload)
    log_line(work, f"- version_link: nodes={len(nodes)} families={len(fam_out)} edges={len(edge_log)} duplicates={len(dup_edges)}")
    print(f"version_graph.json: {len(fam_out)} families, {len(dup_edges)} duplicate pairs")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
