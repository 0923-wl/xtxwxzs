#!/usr/bin/env python3
"""Phase 3a — align file names, content titles and catalog aliases."""
from __future__ import annotations

import argparse
import csv
import difflib
import json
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
    title_fingerprint,
    write_json,
)

CATALOG_NAME_RE = re.compile(r"(?i)(catalog|index|inventory|清单|目录|aliases|library_list)")


def discover_catalog_files(root: Path):
    found = []
    for p in sorted(root.rglob("*")):
        if not p.is_file() or p.suffix.lower() in {".pdf", ".png", ".jpg", ".jpeg", ".tiff"}:
            continue
        if CATALOG_NAME_RE.search(p.name):
            found.append(p)
    return found


def parse_catalog_text(text: str, origin: str):
    """Parse a catalog into entry dicts from CSV/TSV/JSON/Markdown-table/line formats."""
    entries = []
    stripped = text.lstrip()
    # JSON
    if stripped[:1] in "[{":
        try:
            data = json.loads(text)
            rows = data if isinstance(data, list) else data.get("entries") or data.get("files") or data.get("items") or []
            for r in rows:
                if isinstance(r, dict):
                    e = normalize_entry(r, origin)
                    if e:
                        entries.append(e)
            if entries:
                return entries
        except Exception:
            pass
    # CSV / TSV
    for delim in (",", "\t"):
        if delim in text.splitlines()[0] if text else "":
            try:
                rows = list(csv.DictReader(text.splitlines(), delimiter=delim))
                for r in rows:
                    e = normalize_entry(r, origin)
                    if e:
                        entries.append(e)
                if entries:
                    return entries
            except Exception:
                pass
    # Markdown / text table rows
    for line in text.splitlines():
        if line.count("|") >= 2:
            cells = [c.strip() for c in line.strip("|").split("|")]
            if not cells or set(cells[0]) <= set("-: "):
                continue
            keys = ["name", "alias", "title", "note"]
            r = {keys[i]: cells[i] for i in range(min(len(keys), len(cells)))}
            e = normalize_entry(r, origin)
            if e:
                entries.append(e)
    if not entries:
        # prose lines: "X（又称 Y）…" / "X (aka Y) …" / "X -- note"
        for line in text.splitlines():
            line = line.strip()
            if len(line) < 6 or line.startswith("#"):
                continue
            m = re.match(r"(.+?)(?:（又[称名]|aka|a\.k\.a\.|—|-{2,}|:)\s*(.+)", line, re.I)
            if m:
                e = normalize_entry({"name": m.group(1), "alias": m.group(2)}, origin)
                if e:
                    entries.append(e)
    return entries


def normalize_entry(r: dict, origin: str):
    if not isinstance(r, dict):
        return None
    lower = {str(k).strip().lower(): v for k, v in r.items()}
    def pick(*names):
        for n in names:
            if n in lower and lower[n]:
                return str(lower[n]).strip()
        return None
    name = pick("name", "file", "filename", "文件名", "文件", "title", "标题", "条目", "entry", "id")
    alias = pick("alias", "aliases", "aka", "别名", "又名", "alternate")
    title = pick("title", "标题", "文献标题", "full title")
    doi = pick("doi")
    note = pick("note", "notes", "remark", "说明", "备注", "version_note", "版本说明", "version")
    if not any([name, alias, title]):
        return None
    return {
        "origin": origin,
        "name": name,
        "aliases": [a.strip() for a in re.split(r"[|;；,，]", alias)] if alias else [],
        "title": title,
        "doi": doi.lower().strip() if doi else None,
        "note": note,
    }


def collect_catalogs(case: dict, root: Path):
    entries = []
    # 1) case.json 自带
    for key in ("catalog", "catalogs", "index", "library", "entries", "aliases", "files", "records"):
        v = case.get(key)
        if isinstance(v, list):
            for r in v:
                if isinstance(r, dict):
                    e = normalize_entry(r, "case.json:" + key)
                    if e:
                        entries.append(e)
        elif isinstance(v, dict):
            for sub in ("entries", "files", "items", "records"):
                if isinstance(v.get(sub), list):
                    for r in v[sub]:
                        if isinstance(r, dict):
                            e = normalize_entry(r, f"case.json:{key}.{sub}")
                            if e:
                                entries.append(e)
    # 2) 材料目录里的清单文件
    for p in discover_catalog_files(root):
        try:
            text = p.read_text(encoding="utf-8", errors="replace")[:200000]
        except OSError:
            continue
        got = parse_catalog_text(text, f"file:{p.relative_to(root).as_posix()}")
        entries.extend(got)
    return entries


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
    root = Path(inv["input_root"])
    case = load_case(args.case) if args.case else {}

    catalogs = collect_catalogs(case, root)
    by_rel = {m["relpath"]: m for m in meta["files"]}

    file_nodes = []
    for rel, m in sorted(by_rel.items()):
        f = m.get("fields", {})
        title = (f.get("title") or {}).get("value")
        doi = (f.get("doi") or {}).get("value")
        file_nodes.append({
            "relpath": rel,
            "title": title,
            "normalized_title": normalize_title(title) if title else "",
            "doi": doi,
            "filename_stem": Path(rel).stem,
        })

    matches = []
    for node in file_nodes:
        ms = []
        nt = node["normalized_title"]
        stem_l = node["filename_stem"].lower()
        for ce in catalogs:
            method, score, evid = None, 0.0, ""
            cand_norm = normalize_title(ce.get("title") or ce.get("name") or "")
            alias_norms = [normalize_title(a) for a in ce.get("aliases", [])]
            if node["doi"] and ce.get("doi") and node["doi"] == ce["doi"]:
                method, score, evid = "doi", 1.0, f'doi={node["doi"]}'
            elif nt and cand_norm and nt == cand_norm:
                method, score, evid = "title-exact", 1.0, f"title={nt[:80]}"
            elif any(nt and nt == a for a in alias_norms):
                method, score, evid = "alias-exact", 1.0, f"alias={nt[:80]}"
            elif stem_l and (
                stem_l == (ce.get("name") or "").lower()
                or any(stem_l == normalize_title(a).replace(" ", "-") for a in ce.get("aliases", []))
            ):
                method, score, evid = "filename-exact", 0.95, f"stem={stem_l[:80]}"
            elif nt and cand_norm:
                r = difflib.SequenceMatcher(None, nt, cand_norm).ratio()
                if r >= 0.92:
                    method, score, evid = "title-fuzzy", round(r, 3), f"ratio={r:.3f}"
            if method:
                ms.append({
                    "catalog_origin": ce["origin"],
                    "catalog_name": ce.get("name"),
                    "catalog_title": ce.get("title"),
                    "catalog_note": ce.get("note"),
                    "method": method,
                    "score": score,
                    "evidence": evid,
                })
        matches.append({"relpath": node["relpath"], "normalized_title": nt,
                        "doi": node["doi"], "matches": ms})

    # 文件间模糊相似（跨文件别名/重复线索）
    pairs = []
    nodes = [n for n in file_nodes if n["normalized_title"]]
    for i in range(len(nodes)):
        for j in range(i + 1, len(nodes)):
            r = difflib.SequenceMatcher(
                None, nodes[i]["normalized_title"], nodes[j]["normalized_title"]).ratio()
            if r >= 0.92:
                pairs.append({"a": nodes[i]["relpath"], "b": nodes[j]["relpath"],
                              "ratio": round(r, 3), "method": "title-fuzzy"})

    payload = {
        "case_id": case_id_of(case),
        "catalog_entries": catalogs,
        "catalog_file_count": len({c["origin"] for c in catalogs}),
        "files": matches,
        "cross_file_similar": sorted(pairs, key=lambda x: (-x["ratio"], x["a"])),
    }
    write_json(cat / "alias_map.json", payload)

    # ---- merge catalog-provided metadata into meta.json (fill gaps only; provenance=catalog)
    ce_by_name = {}
    for ce in catalogs:
        if ce.get("name"):
            ce_by_name.setdefault(ce["name"], ce)
    merged = 0
    for m in meta["files"]:
        rel = m["relpath"]
        best = None
        for x in next((mm["matches"] for mm in matches if mm["relpath"] == rel), []):
            if x["score"] >= 0.95:
                best = ce_by_name.get(x["catalog_name"]) or best
        if not best:
            continue
        fields = m.setdefault("fields", {})

        def fill(key, value, conf):
            nonlocal merged
            if not value:
                return
            cur = fields.get(key) or {}
            if cur.get("value") in (None, [], "") or cur.get("confidence") == "low":
                fields[key] = {"value": value,
                               "source": f'catalog:{best["origin"]}',
                               "confidence": conf,
                               "missing_reason": None}
                merged += 1
        fill("doi", best.get("doi"), "medium")
        fill("title", best.get("title") or best.get("name"), "medium")
        if best.get("title") and not (fields.get("title") or {}).get("value"):
            fields["title_fingerprint"] = {"value": title_fingerprint(best["title"]),
                                           "source": "derived", "confidence": "high",
                                           "missing_reason": None}
    write_json(cat / "meta.json", meta)

    unmatched = [m["relpath"] for m in matches if not m["matches"] and catalogs]
    log_line(work, f"- alias_match: catalog_entries={len(catalogs)} matched={len(matches)-len(unmatched)} unmatched={len(unmatched)} pairs={len(pairs)} catalog_meta_merged={merged}")
    print(f"alias_map.json: catalogs={len(catalogs)} files={len(matches)} similar_pairs={len(pairs)} merged={merged}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
