#!/usr/bin/env python3
"""Phase 2 — extract metadata from file CONTENT with per-field provenance."""
from __future__ import annotations

import argparse
import hashlib
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import (  # noqa: E402
    DOI_RE,
    JOURNAL_RE,
    VOLPAGES_RE,
    YEAR_RE,
    case_id_of,
    docx_text,
    find_arxiv,
    find_dois,
    load_case,
    log_line,
    pdf_is_encrypted,
    pdf_text,
    read_json,
    looks_garbled,
    title_fingerprint,
    write_json,
)

CJ_RE = re.compile(r"[一-鿿]")
ABSTRACT_RE = re.compile(
    r"(?is)\babstract\b[:.\s]*[:.]?\s*(.+?)(?:\n\s*\n|\bkeywords?\b|\bintroduction\b|\b1\.?\s+introduction\b|摘要)"
)
KEYWORDS_RE = re.compile(
    r"(?is)\b(?:keywords?|key\s*words|关键词)\b[:.\s]*[:.]?\s*(.+?)(?:\n\s*\n|\.\s*\n)"
)
MONTH_RE = re.compile(
    r"\b(?:\d{1,2}\s+)?(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?,?\s+(19|20)\d{2}\b"
)
ARXIV_STAMP_RE = re.compile(
    r"arXiv:\s*\d{4}\.\d{4,5}(?:v\d+)?\s*\[[^\]]+\]\s*(\d{1,2}\s+\w{3}\s+(19|20)\d{2})",
    re.IGNORECASE,
)
CATALOG_NAME_RE = re.compile(r"(?i)(catalog|index|inventory|清单|别名|readme|alias|note)")
FOOTNOTE_RE = re.compile(r"[∗*†‡§¶⁠⁑]+")
NAME_TOKEN_RE = re.compile(r"^[A-ZÀ-ÞŁ][\w'’\-]+$")
INITIAL_TOKEN_RE = re.compile(r"^[A-Z]\.$")
BAD_TITLE_RE = re.compile(
    r"(?i)^(received|accepted|revised|corresponding|available online|https?://|www\.|doi|"
    r"copyright|©|\d+\s*$|vol\.|volume|issue|pp\.|page)"
)
AUTHOR_LINE_RE = re.compile(r"^[A-Z][A-Za-z\-']+(?:\s+[A-Z]\.?)?(?:\s+[A-Z][A-Za-z\-']+)*")
TITLE_SKIP_RE = re.compile(r"(?i)university|institute|department|laboratory|school of|college|@")
AFFIL_RE = re.compile(r"(?i)university|institute|department|laboratory|school of|college|@|google|openai|deepmind|\bresearch\b")
TITLE_CONNECTOR_RE = re.compile(
    r"(?i)\b(for|of|the|and|with|in|on|to|a|an|via|by|from|into|over|under|vs\.?|&)\s*$"
)


def meta_value(value, source, confidence, missing_reason=None):
    return {"value": value, "source": source, "confidence": confidence,
            "missing_reason": missing_reason}


def parse_filename(relpath: str):
    """Fallback-only hints from the file name; always low confidence."""
    stem = Path(relpath).stem
    stem = re.sub(r"[_]+", " ", stem)
    year_m = YEAR_RE.search(stem)
    year = year_m.group(0) if year_m else None
    doi_m = DOI_RE.search(stem)
    doi = doi_m.group(0).lower() if doi_m else None
    arx_m = re.search(r"(\d{4}\.\d{4,5})", stem)
    arx = arx_m.group(1) if arx_m else None
    author = None
    m = re.match(r"^([A-Za-z][A-Za-z\-']{1,20})[ _-](?=(19|20)?\d{2})", stem)
    if m:
        author = m.group(1).lower()
    title_guess = YEAR_RE.sub(" ", stem)
    title_guess = re.sub(r"^[A-Za-z][A-Za-z\-']{1,20}[ _-]", " ", title_guess, count=1)
    title_guess = re.sub(r"\s+", " ", title_guess).strip(" -_")
    return {"year": year, "doi": doi, "arxiv": arx, "author": author,
            "title_guess": title_guess or None}


def looks_like_author_line(ln: str) -> bool:
    """True when a short line is a person-name line (single or space-separated names)."""
    ln = FOOTNOTE_RE.sub("", ln).strip().strip(",")
    if not ln or "@" in ln or TITLE_SKIP_RE.search(ln):
        return False
    tokens = ln.split()
    if len(tokens) < 2 or len(tokens) > 30:
        return False
    nameish = 0
    for t in tokens:
        if NAME_TOKEN_RE.match(t) or INITIAL_TOKEN_RE.match(t) or t.lower() in {"van", "der", "de", "bin", "al"}:
            nameish += 1
        elif t in {",", "，", "、", "&", "and"}:
            continue
        else:
            return False
    return nameish >= 2


def extract_title_from_text(text: str):
    lines = [ln.strip() for ln in (text or "").splitlines() if ln.strip()]
    for i, ln in enumerate(lines[:60]):
        if BAD_TITLE_RE.search(ln):
            continue
        if "@" in ln or TITLE_SKIP_RE.search(ln):
            continue
        letters = [c for c in ln if c.isalpha()]
        if len(ln) < 8 or len(ln) > 300 or len(letters) < 4:
            continue
        if len(ln.split()) > 45:
            continue
        commas = ln.count(",")
        if commas >= 2 and len(ln) < 120:
            continue
        nxt = lines[i + 1] if i + 1 < len(lines) else ""
        if nxt and len(nxt) <= 80 and not nxt.startswith(("Abstract", "ABSTRACT", "摘要")):
            if TITLE_CONNECTOR_RE.search(ln) and "@" not in nxt and not TITLE_SKIP_RE.search(nxt):
                # title line ends with a connector -> unfinished, always merge
                return f"{ln} {nxt}"
            if (not TITLE_CONNECTOR_RE.search(ln)
                    and not looks_like_author_line(nxt)
                    and "@" not in nxt and not TITLE_SKIP_RE.search(nxt)
                    and not BAD_TITLE_RE.search(nxt)
                    and re.match(r"^[A-Z一-鿿]", nxt)
                    and len(ln.split()) + len(nxt.split()) <= 30):
                if sum(1 for w in ln.split() if w[:1].isupper()) >= max(2, len(ln.split()) - 2):
                    return f"{ln} {nxt}"
        return ln
    return None


def parse_author_tokens(line: str):
    """Turn one line of author text into zero or more names."""
    line = FOOTNOTE_RE.sub("", line).strip().strip(",")
    if not line or "@" in line or AFFIL_RE.search(line):
        return []
    if re.match(r"(?i)^(abstract|keywords?|introduction|摘要|关键词)", line):
        return []
    if len(line) > 220:
        return []
    if "," in line or "，" in line or "、" in line:
        parts = re.split(r"\s*[,，、]\s*", line)
        names = []
        for p in parts:
            p = p.strip()
            words = p.split()
            if 1 <= len(words) <= 6 and all(
                NAME_TOKEN_RE.match(w) or INITIAL_TOKEN_RE.match(w) or w.lower() in {"van", "der", "de", "bin", "al"}
                for w in words
            ):
                names.append(re.sub(r"\s+", " ", p))
        return names
    # space-separated names (BERT/GPT-3 style): pair capitalized tokens
    tokens = line.split()
    names, i, n = [], 0, len(tokens)
    while i < n:
        t = tokens[i]
        if not (NAME_TOKEN_RE.match(t) or INITIAL_TOKEN_RE.match(t)):
            i += 1
            continue
        name = t
        j = i + 1
        # single-letter initial(s)
        while j < n and INITIAL_TOKEN_RE.match(tokens[j]):
            name += " " + tokens[j]
            j += 1
        if j < n and NAME_TOKEN_RE.match(tokens[j]):
            name += " " + tokens[j]
            j += 1
            if j < n and NAME_TOKEN_RE.match(tokens[j]) and len(tokens[j]) >= 3 and not INITIAL_TOKEN_RE.match(tokens[j]):
                # third word only when it is lowercase-starting? keep 2-word names; skip
                pass
        if len(name.split()) >= 2:
            names.append(name)
        i = j if j > i else i + 1
    return names


def extract_authors_from_text(text: str, title: str):
    lines = [ln.strip() for ln in (text or "").splitlines() if ln.strip()]
    try:
        idx = next(i for i, ln in enumerate(lines) if title and ln.startswith(title[:40]))
    except StopIteration:
        idx = 0
    start = idx + 1
    # skip residual continuation line of a merged title
    if title and start < len(lines) and lines[start] and lines[start] in title:
        start += 1
    names = []
    for ln in lines[start: start + 12]:
        if re.match(r"(?i)^(abstract|keywords?|introduction|摘要|关键词)", ln):
            break
        got = parse_author_tokens(ln)
        if got:
            names.extend(got)
        if len(names) >= 40:
            break
        if names and (AFFIL_RE.search(ln) or "@" in ln):
            break
    return names or None


def first_author_surname(authors):
    if not authors:
        return None
    a = authors[0]
    parts = a.split()
    if len(parts) == 1:
        return parts[0].lower()
    return parts[-1].lower()


def signals_of(text: str, relpath: str, ftype: str):
    blob = f"{relpath}\n{text[:4000] if text else ''}"
    low = blob.lower()
    return {
        "preprint": bool(re.search(r"arxiv|preprint|under review|biorxiv|medrxiv|ssrn|chemrxiv", low)),
        "thesis": bool(re.search(r"thesis|dissertation|学位论文|硕士|博士|\bphd\b|master", low)),
        "conference": bool(re.search(r"proceedings of|conference|symposium|workshop|会议", low)),
        "supplementary": bool(re.search(
            r"(?i)supplementary|supporting information|补充材料|附录材料", blob))
        or bool(re.search(r"(?i)(^|[^a-z0-9])si([_\-.]|$)", Path(relpath).stem)),
        "erratum": bool(re.search(r"erratum|corrigendum|勘误|更正", low)),
        "accepted_ms": bool(re.search(r"accepted manuscript|author'?s copy|postprint", low)),
        "report": bool(re.search(r"technical report|tech report|技术报告|白皮书|white paper|报告", low)),
        "book": bool(re.search(r"\bisbn\b|第\s*[一二三四五六七八九十\d]+\s*版|\bedition\b", low)) and ftype in {"pdf", "text"},
        "dataset": bool(re.search(r"dataset|数据集", low)) and ftype in {"csv", "text", "xlsx", "zip"},
        "scan": ftype in {"png", "jpeg", "tiff", "gif"},
        "cjk": bool(CJ_RE.search(blob)),
    }


def process_entry(entry: dict, root: Path):
    rel = entry["relpath"]
    path = root / rel
    ftype = entry.get("type", "binary")
    rec = {"relpath": rel, "type": ftype, "sha256": entry.get("sha256"),
           "flags": {}, "fields": {}}

    text, parser = "", None
    if ftype == "pdf":
        if entry.get("pdf_has_text_layer") is False and entry.get("pdf_text_chars", 0) < 40:
            rec["flags"]["no_text_layer"] = True
        if pdf_is_encrypted(path):
            rec["flags"]["encrypted"] = True
            text = ""
            parser = "none:encrypted"
        else:
            text, parser = pdf_text(path, max_chars=20000)
            if looks_garbled(text):
                rec["flags"]["encoding_suspect"] = True
                text = text.replace("�", "")
            if not text.strip() or sum(1 for c in text if c.isalpha()) < 20:
                # distinguish image-only scan from a broken file
                try:
                    import logging
                    import pypdf  # type: ignore

                    logging.getLogger("pypdf").setLevel(logging.ERROR)
                    n_pages = len(pypdf.PdfReader(str(path)).pages)
                    if n_pages == 0:
                        rec["flags"]["unparseable"] = True
                except Exception:
                    rec["flags"]["unparseable"] = True
    elif ftype == "docx":
        text, parser = docx_text(path), "docx-xml"
    elif ftype in {"text", "json", "csv"}:
        try:
            text = path.read_text(encoding="utf-8", errors="replace")[:20000]
            parser = "text"
        except Exception:
            text, parser = "", "unreadable"
    else:
        text, parser = "", "n/a"

    rec["parser"] = parser
    rec["signals"] = signals_of(text, rel, ftype)
    fn = parse_filename(rel)

    # catalog / readme / data-table files are directory inputs, not literature:
    # do not mine them for bibliographic metadata (their text describes other files)
    suffix = Path(rel).suffix.lower()
    is_tabular = suffix in {".csv", ".tsv", ".xlsx", ".xls"}
    is_catalogish = bool(CATALOG_NAME_RE.search(Path(rel).name)) or is_tabular
    if is_catalogish:
        rec["signals"]["catalog_file"] = bool(CATALOG_NAME_RE.search(Path(rel).name))
        rec["signals"]["tabular"] = is_tabular
        rec["fields"]["title"] = meta_value(fn["title_guess"], "filename", "low",
                                           "catalog_file_not_literature")
        rec["fields"]["doi"] = meta_value(None, None, None, "catalog_file_not_literature")
        rec["fields"]["arxiv_id"] = meta_value(None, None, None, "catalog_file_not_literature")
        rec["fields"]["authors"] = meta_value(None, None, None, "catalog_file_not_literature")
        rec["fields"]["first_author_surname"] = meta_value(None, None, None, "catalog_file_not_literature")
        rec["fields"]["year"] = meta_value(fn["year"], "filename" if fn["year"] else None,
                                           "low" if fn["year"] else None,
                                           None if fn["year"] else "catalog_file_not_literature")
        rec["fields"]["journal"] = meta_value(None, None, None, "catalog_file_not_literature")
        rec["fields"]["abstract"] = meta_value(None, None, None, "catalog_file_not_literature")
        rec["fields"]["keywords"] = meta_value(None, None, None, "catalog_file_not_literature")
        rec["fields"]["language"] = meta_value(
            "zh" if rec["signals"].get("cjk") else "en", "text:charset", "medium", None)
        rec["fields"]["title_fingerprint"] = meta_value(
            title_fingerprint(fn["title_guess"]) if fn["title_guess"] else None,
            "derived", "high", None if fn["title_guess"] else "no_title")
        return rec

    # ---- DOI
    doi_v, doi_src, doi_conf, doi_miss = None, None, None, "not_found_in_content"
    if text:
        for d, off in find_dois(text[:6000]):
            doi_v, doi_src, doi_conf, doi_miss = d, f"text:o{off}", "high", None
            break
        if doi_v is None:
            m = re.search(r"(?i)doi\s*[:=]\s*(\S+)", text[:4000])
            if m:
                cand = m.group(1).strip().rstrip(".")
                if DOI_RE.fullmatch(cand) or cand.lower().startswith("10."):
                    doi_v, doi_src, doi_conf, doi_miss = cand.lower(), "text:doi-label", "high", None
    if doi_v is None and fn["doi"]:
        doi_v, doi_src, doi_conf, doi_miss = fn["doi"], "filename", "low", None
    rec["fields"]["doi"] = meta_value(doi_v, doi_src, doi_conf, doi_miss)

    # ---- arXiv
    arx_v, arx_src = None, None
    if text:
        hits = find_arxiv(text[:6000])
        if hits:
            arx_v, arx_src = hits[0][0], f"text:o{hits[0][1]}"
    if arx_v is None and fn["arxiv"]:
        arx_v, arx_src = fn["arxiv"], "filename"
    rec["fields"]["arxiv_id"] = meta_value(
        arx_v, arx_src, "high" if arx_src and arx_src.startswith("text") else ("low" if arx_v else None),
        None if arx_v else "not_found_in_content")

    # ---- title
    t_v, t_src, t_conf = None, None, None
    if text:
        t_v = extract_title_from_text(text)
        if t_v:
            t_src, t_conf = "text:first-lines", "high"
    if t_v is None and fn["title_guess"]:
        t_v, t_src, t_conf = fn["title_guess"], "filename", "low"
    if t_v is None and ftype in {"png", "jpeg", "tiff"}:
        t_v = None
    rec["fields"]["title"] = meta_value(
        t_v, t_src, t_conf, None if t_v else ("no_text_layer" if rec["flags"].get("no_text_layer") else "not_found_in_content"))

    # ---- authors
    a_v, a_src, a_conf = None, None, None
    if text and t_v:
        a_v = extract_authors_from_text(text, t_v)
        if a_v:
            a_src, a_conf = "text:after-title", "medium"
    if a_v is None and fn["author"]:
        a_v, a_src, a_conf = [fn["author"]], "filename", "low"
    rec["fields"]["authors"] = meta_value(
        a_v, a_src, a_conf, None if a_v else "not_found_in_content")
    rec["fields"]["first_author_surname"] = meta_value(
        first_author_surname(a_v), a_src, a_conf, None if a_v else "not_found_in_content")

    # ---- year
    y_v, y_src, y_conf = None, None, None
    if text:
        m = VOLPAGES_RE.search(text[:4000])
        if m:
            y_v = YEAR_RE.search(m.group(0)).group(0)
            y_src, y_conf = "text:volume-pages", "high"
        if y_v is None:
            m = ARXIV_STAMP_RE.search(text[:8000])
            if m:
                y_v = YEAR_RE.search(m.group(1)).group(0)
                y_src, y_conf = "text:arxiv-stamp", "high"
        if y_v is None:
            m = MONTH_RE.search(text[:8000])
            if m:
                y_v = YEAR_RE.search(m.group(0)).group(0)
                y_src, y_conf = "text:date-line", "medium"
        if y_v is None:
            for kw in ("received", "accepted", "copyright", "©", "published"):
                pos = text[:5000].lower().find(kw)
                if pos >= 0:
                    m2 = YEAR_RE.search(text[pos:pos + 120])
                    if m2:
                        y_v, y_src, y_conf = m2.group(0), f"text:near-{kw}", "medium"
                        break
    if y_v is None and fn["year"]:
        y_v, y_src, y_conf = fn["year"], "filename", "low"
    rec["fields"]["year"] = meta_value(
        y_v, y_src, y_conf, None if y_v else "not_found_in_content")

    # ---- journal / venue
    j_v, j_src, j_conf = None, None, None
    if text:
        m = JOURNAL_RE.search(text[:5000])
        if m:
            j_v, j_src, j_conf = m.group(0).strip(), "text:pattern", "medium"
        else:
            m2 = re.search(r"(?im)^\s*(?:published in|in)\s+([A-Z][^\n]{5,80})$", text[:5000])
            if m2:
                j_v, j_src, j_conf = m2.group(1).strip(), "text:published-in", "low"
    rec["fields"]["journal"] = meta_value(
        j_v, j_src, j_conf, None if j_v else "not_found_in_content")

    # ---- abstract
    ab_v, ab_src = None, None
    if text:
        m = ABSTRACT_RE.search(text)
        if m:
            ab_v = re.sub(r"\s+", " ", m.group(1)).strip()[:1200]
            ab_src = "text:abstract-section"
    rec["fields"]["abstract"] = meta_value(
        ab_v, ab_src, "medium" if ab_v else None,
        None if ab_v else "not_found_in_content")

    # ---- keywords
    kw_v, kw_src = None, None
    if text:
        m = KEYWORDS_RE.search(text)
        if m:
            raw = re.split(r"[;；,，]", m.group(1))
            kws = [k.strip() for k in raw if 1 < len(k.strip()) < 60][:12]
            if kws:
                kw_v, kw_src = kws, "text:keywords-section"
    rec["fields"]["keywords"] = meta_value(
        kw_v, kw_src, "medium" if kw_v else None,
        None if kw_v else "not_found_in_content")

    rec["fields"]["language"] = meta_value(
        "zh" if rec["signals"].get("cjk") else "en", "text:charset", "medium", None)
    rec["fields"]["title_fingerprint"] = meta_value(
        title_fingerprint(t_v) if t_v else None, "derived", "high",
        None if t_v else "no_title")
    if text and sum(1 for c in text if c.isalpha()) >= 40:
        rec["fields"]["text_fingerprint"] = meta_value(
            hashlib.md5(re.sub(r"\s+", " ", text).strip().lower().encode("utf-8")).hexdigest()[:16],
            "derived:text-md5", "high", None)
    else:
        rec["fields"]["text_fingerprint"] = meta_value(None, None, None, "no_text_layer")
    return rec


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--input", required=False, default=None)
    ap.add_argument("--case", required=False, default=None)
    args = ap.parse_args()

    work = Path(args.work)
    out = Path(args.out)
    cat = out / "00_catalog"
    inv = read_json(cat / "inventory.json")
    root = Path(inv["input_root"])

    records = []
    for entry in inv["files"]:
        if entry.get("status") != "ok":
            records.append({"relpath": entry["relpath"], "status": entry.get("status", "error"),
                            "error": entry.get("error"), "fields": {}})
            continue
        rec = process_entry(entry, root)
        rec["status"] = "ok"
        records.append(rec)

    case = load_case(args.case) if args.case else {}
    payload = {
        "case_id": case_id_of(case),
        "input_root": str(root),
        "file_count": len(records),
        "extractor": "cascade: PDF_TEXT_TOOL>pdftotext>pypdf>pdfminer>builtin-zlib",
        "files": sorted(records, key=lambda x: x["relpath"]),
        "flagged": sorted(r["relpath"] for r in records if r.get("flags")),
    }
    write_json(cat / "meta.json", payload)

    no_meta = [r["relpath"] for r in records
               if r.get("status") == "ok"
               and not r["fields"].get("title", {}).get("value")
               and not r["fields"].get("doi", {}).get("value")]
    log_line(work, f"- extract_meta: files={len(records)} flagged={len(payload['flagged'])} no_title_no_doi={len(no_meta)}")
    print(f"meta.json: {len(records)} files, flagged={len(payload['flagged'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
