#!/usr/bin/env python3
"""Phase 4 — materialize the organized library: copy, classify, name, tag, journal."""
from __future__ import annotations

import argparse
import datetime
import re
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import (  # noqa: E402
    append_journal,
    ascii_fold,
    case_id_of,
    load_case,
    log_line,
    read_json,
    sha256_file,
    slugify,
    title_fingerprint,
    write_json,
)

JOURNAL = "operations.jsonl"


def now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


def load_vocabulary(skill_root: Path):
    syn = {}
    vocab = skill_root / "rules" / "vocabulary.txt"
    if vocab.exists():
        for line in vocab.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if "\t" not in line:
                continue
            canon, alts = line.split("\t", 1)
            canon = canon.strip().lower()
            syn[canon] = canon
            for a in alts.split("|"):
                syn[a.strip().lower()] = canon
    return syn


def extract_tags(m: dict, syn: dict):
    f = m.get("fields", {})
    out, seen = [], set()

    def add(tag, source_field, evidence):
        if tag in seen or len(out) >= 8:
            return
        seen.add(tag)
        out.append({"tag": tag, "source_field": source_field,
                    "evidence": (evidence or "")[:120]})

    def scan(text, source_field, prefix):
        if not text:
            return 0
        low = text.lower()
        hits = 0
        for surface, canon in sorted(syn.items(), key=lambda kv: -len(kv[0])):
            if surface in low and len(surface) >= 3:
                tag = f"{prefix_for(canon)}:{canon}"
                before = len(out)
                add(tag, source_field, surface)
                if len(out) > before:
                    hits += 1
        return hits

    def prefix_for(canon):
        # vocabulary lines are method/material/domain mixed; use domain defaults
        method_words = {"dft", "molecular-dynamics", "monte-carlo", "machine-learning", "deep-learning",
                        "sem", "tem", "xrd", "xps", "afm", "cyclic-voltammetry", "dsc", "tga", "nmr",
                        "ftir", "raman", "photoluminescence", "absorption-spectrum", "first-principles",
                        "td-dft", "bayesian", "optimization", "molecular-docking", "crispr",
                        "cell-culture", "protein-folding"}
        material_words = {"graphene", "perovskite", "mos2", "silicon", "quantum-dot", "nanowire",
                          "nanoparticle", "thin-film"}
        if canon in method_words:
            return "method"
        if canon in material_words:
            return "material"
        return "domain"

    kw = (f.get("keywords") or {}).get("value") or []
    for k in kw:
        kk = k.lower().strip()
        canon = syn.get(kk)
        if canon:
            add(f"{prefix_for(canon)}:{canon}", "keywords", k)
        else:
            add(f"kw:{kk[:40]}", "keywords", k)
    title = (f.get("title") or {}).get("value") or ""
    scan(title, "title", "")
    ab = (f.get("abstract") or {}).get("value") or ""
    scan(ab[:600], "abstract", "")
    # uncontrolled cap: max 3 kw:
    kw_items = [t for t in out if t["tag"].startswith("kw:")]
    for t in kw_items[3:]:
        out.remove(t)
        seen.discard(t["tag"])
    return out[:8]


def classify(m: dict, vg_node: dict):
    """Return (target_dir_template, rule_no). Template uses placeholders."""
    sig = m.get("signals") or {}
    ftype = m.get("type")
    flags = m.get("flags") or {}
    if sig.get("catalog_file"):
        return "reference", 0
    if flags.get("unparseable"):
        return "_review/unclassified", 0
    if sig.get("supplementary"):
        return "supplements/{family_id}", 1
    if sig.get("dataset") or sig.get("tabular") or ftype in {"csv", "xlsx"}:
        return "datasets/{slug}", 2
    if sig.get("scan") or (ftype == "pdf" and flags.get("no_text_layer")):
        return "scans/{year}", 3
    if sig.get("preprint"):
        return "literature/preprint/{year}", 4
    if sig.get("thesis"):
        return "literature/thesis/{year}", 5
    if sig.get("conference"):
        return "literature/conference/{year}", 6
    if sig.get("book"):
        return "literature/book/{year}", 7
    if sig.get("report"):
        return "literature/report/{year}", 8
    f = m.get("fields", {})
    if (f.get("journal") or {}).get("value") or (
        (f.get("doi") or {}).get("confidence") == "high" and not sig.get("preprint")):
        return "literature/journal/{year}", 9
    return "literature/other/{year}", 10


def build_name(m: dict, taken: set):
    f = m.get("fields", {})
    year = (f.get("year") or {}).get("value") or "0000"
    author = (f.get("first_author_surname") or {}).get("value") or "noauthor"
    author = ascii_fold(str(author)).lower() or "noauthor"
    author = re.sub(r"[^a-z0-9-]", "", author) or "noauthor"
    title = (f.get("title") or {}).get("value") or ""
    slug = slugify(title) if title else ""
    if len(slug) < 3:
        slug = "t" + (title_fingerprint(title) if title else "00000000")
    ext = Path(m["relpath"]).suffix.lower().lstrip(".") or "bin"
    base = f"{year}_{author}_{slug}"
    name = f"{base}.{ext}"
    n = 2
    while name in taken:
        name = f"{base}__{n}.{ext}"
        n += 1
    taken.add(name)
    return name, base, ext


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--case", required=False, default=None)
    ap.add_argument("--skill-root", required=False, default=str(Path(__file__).resolve().parent.parent))
    args = ap.parse_args()

    work, out = Path(args.work), Path(args.out)
    skill_root = Path(args.skill_root)
    cat = out / "00_catalog"
    lib = out / "library"
    lib.mkdir(parents=True, exist_ok=True)

    inv = read_json(cat / "inventory.json")
    meta = read_json(cat / "meta.json")
    vg = read_json(cat / "version_graph.json")
    root = Path(inv["input_root"])
    case = load_case(args.case) if args.case else {}
    syn = load_vocabulary(skill_root)

    fam_of, role_of, dup_of = {}, {}, {}
    for fam in vg.get("families", []):
        for mem in fam["members"]:
            fam_of[mem["id"]] = fam["family_id"]
            role_of[mem["id"]] = mem["role"]
    for d in vg.get("duplicates", []):
        dup_of.setdefault(d["duplicate"], d["canonical"])
    near_of = {}
    for d in vg.get("near_duplicates", []):
        near_of.setdefault(d["near_duplicate"], d["canonical"])

    journal_path = cat / JOURNAL
    taken_names = set()
    placed = {}
    counts = {"copied": 0, "skipped": 0, "duplicates": 0, "superseded": 0, "conflicts": 0, "errors": 0}

    # ---- pass 1: decide disposition for every file (no naming yet)
    plans = []
    for m in sorted(meta["files"], key=lambda x: x["relpath"]):
        rel = m["relpath"]
        if m.get("status") != "ok":
            plans.append({"m": m, "rel": rel, "tpl": "_review/unclassified", "rule": 0,
                          "disposition": "review", "role": "unknown", "fid": "orphan",
                          "dup_canonical": None, "prio": 1})
            continue
        dup_canonical = dup_of.get(rel)
        near_canonical = near_of.get(rel)
        f = m.get("fields", {})
        fid = fam_of.get(rel, "orphan")
        role = role_of.get(rel, "unknown")
        if dup_canonical:
            tpl, rule, disposition, prio = "_archive/duplicates", 0, "duplicate_of", 2
        elif near_canonical:
            tpl, rule, disposition, prio = "_archive/duplicates", 0, "near_duplicate_of", 2
            dup_canonical = near_canonical
        else:
            tpl, rule = classify(m, {"role": role})
            disposition, prio = "shelf", 0
            if tpl.startswith("_review"):
                disposition, prio = "review", 1
            if fid != "orphan":
                fam_canonical = next(
                    (fam["canonical"] for fam in vg["families"] if fam["family_id"] == fid),
                    None)
                canonical_role = role_of.get(fam_canonical or "", role)
                if rel != fam_canonical and role == canonical_role:
                    tpl, disposition, prio = "_archive/superseded", "superseded", 3
        plans.append({"m": m, "rel": rel, "tpl": tpl, "rule": rule,
                      "disposition": disposition, "role": role, "fid": fid,
                      "dup_canonical": dup_canonical, "prio": prio})

    # ---- pass 2: name + copy, shelf entries first so canonicals get clean names
    plans.sort(key=lambda p: (p["prio"], p["rel"]))
    for p in plans:
        m, rel = p["m"], p["rel"]
        f = m.get("fields", {})
        year = (f.get("year") or {}).get("value") or "0000"
        fid, role, disposition = p["fid"], p["role"], p["disposition"]

        filled = p["tpl"].format(year=year, family_id=fid if fid != "orphan" else "orphan",
                                 slug=slugify((f.get("title") or {}).get("value") or "") or "untitled")
        dst_dir = lib / filled
        dst_dir.mkdir(parents=True, exist_ok=True)
        name, base, ext = build_name(m, taken_names)
        dst = dst_dir / name
        src_hash = m.get("sha256")
        if dst.exists():
            if sha256_file(dst) == src_hash:
                counts["skipped"] += 1
                placed[rel] = {"library_path": dst.relative_to(lib).as_posix(),
                               "disposition": "already_organized", "role": role, "family_id": fid}
                continue
            n = 2
            while dst.exists():
                dst = dst_dir / f"{base}__{n}.{ext}"
                n += 1
            counts["conflicts"] += 1
        shutil.copy2(root / rel, dst)
        counts["copied"] += 1
        if disposition in {"duplicate_of", "near_duplicate_of"}:
            counts["duplicates"] += 1
        if disposition == "superseded":
            counts["superseded"] += 1
        if disposition == "review":
            counts["errors"] += 1

        tags = extract_tags(m, syn) if m.get("status") == "ok" else []
        entry = {
            "library_path": dst.relative_to(lib).as_posix(),
            "disposition": disposition,
            "role": role,
            "family_id": fid,
            "rule_no": p["rule"],
            "tags": tags,
            "duplicate_of": p["dup_canonical"],
        }
        placed[rel] = entry
        append_journal(journal_path, {
            "op_id": f"copy-{len(placed):04d}", "action": "copy",
            "src": rel, "dst": entry["library_path"],
            "sha256": src_hash,
            "reason": f"disposition={disposition};role={role};rule={p['rule']}",
            "rule": f"taxonomy#{p['rule']}/naming", "ts": now(), "status": "done",
        })

    write_json(cat / "placement.json", {"case_id": case_id_of(case), "root": "library",
                                        "counts": counts, "placed": placed})
    log_line(work, f"- organize: copied={counts['copied']} skipped={counts['skipped']} "
                   f"dups={counts['duplicates']} superseded={counts['superseded']} "
                   f"conflicts={counts['conflicts']} errors={counts['errors']}")
    print("organize:", counts)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
