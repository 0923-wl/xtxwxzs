"""Shared utilities for research-library-curator scripts. Standard library only."""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import unicodedata
import zlib
from pathlib import Path

JUNK_DIRS = {".git", "__pycache__", ".venv", "venv", "node_modules", ".svn", ".hg"}

# ---------------------------------------------------------------- file basics


def sha256_file(path: Path, chunk: int = 1 << 20) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            b = f.read(chunk)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def walk_files(root: Path):
    """Yield (Path, relpath_str) for every regular file under root, skipping junk dirs."""
    root = Path(root)
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in JUNK_DIRS)
        for name in sorted(filenames):
            p = Path(dirpath) / name
            if p.is_symlink():
                continue
            if p.is_file():
                yield p, p.relative_to(root).as_posix()


def sniff_type(path: Path, head: bytes = b"") -> str:
    """Return a coarse content type from magic bytes (not the extension)."""
    if not head:
        try:
            with open(path, "rb") as f:
                head = f.read(512)
        except OSError:
            return "unreadable"
    if head.startswith(b"%PDF-"):
        return "pdf"
    if head.startswith(b"PK\x03\x04"):
        name = path.name.lower()
        if name.endswith(".docx"):
            return "docx"
        if name.endswith(".xlsx"):
            return "xlsx"
        if name.endswith(".pptx"):
            return "pptx"
        return "zip"
    if head.startswith(b"\x89PNG"):
        return "png"
    if head.startswith(b"\xff\xd8\xff"):
        return "jpeg"
    if head.startswith((b"II*\x00", b"MM\x00*")):
        return "tiff"
    if head.startswith(b"GIF8"):
        return "gif"
    if head.startswith(b"{") or head.startswith(b"["):
        try:
            json.loads(Path(path).read_bytes()[:1 << 16])
            return "json"
        except Exception:
            pass
    # text?
    try:
        sample = head + open(path, "rb").read(4096)[:4096]
        sample.decode("utf-8")
        return "text"
    except Exception:
        pass
    try:
        sample = head + open(path, "rb").read(4096)[:4096]
        sample.decode("latin-1")
        printable = sum(1 for c in sample.decode("latin-1") if c.isprintable() or c in "\r\n\t")
        if sample and printable / len(sample) > 0.85:
            return "text"
    except Exception:
        pass
    return "binary"


# ---------------------------------------------------------------- text utils


def nfkc(s: str) -> str:
    return unicodedata.normalize("NFKC", s or "")


def ascii_fold(s: str) -> str:
    s = nfkc(s)
    out = []
    for ch in s:
        de = unicodedata.normalize("NFKD", ch)
        base = "".join(c for c in de if not unicodedata.combining(c))
        if base and all(ord(c) < 128 for c in base):
            out.append(base)
        elif ch.isascii():
            out.append(ch)
    return "".join(out)


_LATEX_RE = re.compile(r"\\[a-zA-Z]+\*?(\[[^\]]*\])?(\{[^{}]*\})?|\{|\}")
_WS_RE = re.compile(r"\s+")
_PUNCT_RE = re.compile(r"[^\w\s]", re.UNICODE)


def normalize_title(s: str) -> str:
    s = nfkc(s)
    s = _LATEX_RE.sub(" ", s)
    s = s.replace("’", "'")
    s = _PUNCT_RE.sub(" ", s)
    s = _WS_RE.sub(" ", s).strip().lower()
    return s


def slugify(s: str, max_len: int = 48) -> str:
    """ASCII slug from a title; may be empty for pure-CJK titles."""
    folded = ascii_fold(normalize_title(s))
    words = [w for w in folded.split() if w]
    slug = "-".join(words)
    if len(slug) > max_len:
        slug = slug[:max_len]
        cut = slug.rfind("-")
        if cut >= 8:
            slug = slug[:cut]
        slug = slug.rstrip("-")
    return slug


def title_fingerprint(s: str) -> str:
    return hashlib.md5(normalize_title(s).encode("utf-8")).hexdigest()[:8]


def mojibake_ratio(s: str) -> float:
    if not s:
        return 0.0
    bad = sum(1 for c in s if c == "�" or (0x80 <= ord(c) <= 0x9F))
    return bad / len(s)


def looks_garbled(s: str) -> bool:
    return mojibake_ratio(s) > 0.05 or "锟斤" in s


# ---------------------------------------------------------------- pdf text


def _pdf_strings_from_content(data: bytes) -> str:
    """Pull literal and hex strings out of PDF content-stream operators."""
    chunks = []
    # literal strings ( ... ) possibly nested
    i, n = 0, len(data)
    while i < n:
        if data[i] == 0x28:  # (
            depth, j, buf = 1, i + 1, bytearray()
            while j < n and depth:
                c = data[j]
                if c == 0x5C and j + 1 < n:  # backslash
                    nxt = data[j + 1]
                    if nxt in b"nrtbf()\\":
                        buf.append({0x6E: 10, 0x72: 13, 0x74: 9, 0x62: 8, 0x66: 12}.get(nxt, nxt))
                        j += 2
                        continue
                    if 0x30 <= nxt <= 0x37:  # octal
                        k = j + 1
                        oct_digits = ""
                        while k < n and k < j + 4 and 0x30 <= data[k] <= 0x37:
                            oct_digits += chr(data[k])
                            k += 1
                        buf.append(int(oct_digits, 8) & 0xFF)
                        j = k
                        continue
                    j += 2
                    continue
                if c == 0x28:
                    depth += 1
                    buf.append(c)
                elif c == 0x29:
                    depth -= 1
                    if depth:
                        buf.append(c)
                else:
                    buf.append(c)
                j += 1
            chunks.append(bytes(buf))
            i = j + 1
        else:
            i += 1
    # hex strings < ... > used as text showings
    for m in re.finditer(rb"<([0-9A-Fa-f\s]+)>", data):
        hx = re.sub(rb"\s", b"", m.group(1))
        if len(hx) % 2:
            hx += b"0"
        try:
            chunks.append(bytes.fromhex(hx.decode()))
        except Exception:
            pass
    text = "\n".join(_decode_pdf_bytes(c) for c in chunks)
    return text


def _decode_pdf_bytes(b: bytes) -> str:
    for enc in ("utf-8", "latin-1"):
        try:
            s = b.decode(enc)
            if mojibake_ratio(s) < 0.05:
                return s
        except Exception:
            pass
    return b.decode("latin-1", errors="replace")


def _inflate_streams(data: bytes) -> list:
    out = []
    pos = 0
    while True:
        s = data.find(b"stream", pos)
        if s < 0:
            break
        # skip "stream" keyword + EOL
        p = s + 6
        if p < len(data) and data[p] == 0x0D:
            p += 1
        if p < len(data) and data[p] == 0x0A:
            p += 1
        e = data.find(b"endstream", p)
        if e < 0:
            break
        blob = data[p:e]
        for candidate in (blob, blob.strip(b"\r\n")):
            try:
                out.append(zlib.decompress(candidate))
                break
            except Exception:
                continue
        pos = e + 9
    return out


def pdf_text_fallback(path: Path, max_chars: int = 20000) -> str:
    """Stdlib-only PDF text harvest: inflate streams, collect string objects."""
    try:
        data = path.read_bytes()
    except OSError:
        return ""
    texts = [_pdf_strings_from_content(data)]
    for stream in _inflate_streams(data):
        texts.append(_pdf_strings_from_content(stream))
        for nested in _inflate_streams(stream)[:4]:
            texts.append(_pdf_strings_from_content(nested))
    joined = "\n".join(t for t in texts if t)
    joined = re.sub(r"[ \t]+", " ", joined)
    return joined[:max_chars]


def pdf_text(path: Path, max_chars: int = 20000):
    """Cascade: PDF_TEXT_TOOL -> pdftotext -> pypdf -> pdfminer -> builtin.
    Returns (text, parser_name)."""
    tool = os.environ.get("PDF_TEXT_TOOL")
    if tool:
        try:
            r = subprocess.run(
                [tool, str(path)], capture_output=True, timeout=60, check=False
            )
            if r.returncode == 0 and r.stdout.strip():
                return r.stdout.decode("utf-8", errors="replace")[:max_chars], "pdf-text-tool"
        except Exception:
            pass
    if shutil.which("pdftotext"):
        try:
            r = subprocess.run(
                ["pdftotext", "-q", "-enc", "UTF-8", str(path), "-"],
                capture_output=True, timeout=60, check=False,
            )
            if r.returncode == 0 and r.stdout.strip():
                return r.stdout.decode("utf-8", errors="replace")[:max_chars], "pdftotext"
        except Exception:
            pass
    try:
        import logging
        import pypdf  # type: ignore

        logging.getLogger("pypdf").setLevel(logging.ERROR)
        reader = pypdf.PdfReader(str(path))
        if getattr(reader, "is_encrypted", False):
            try:
                reader.decrypt("")
            except Exception:
                return "", "pypdf:encrypted"
        parts = []
        for page in reader.pages[: min(len(reader.pages), 30)]:
            parts.append(page.extract_text() or "")
        txt = "\n".join(parts)
        if txt.strip():
            return txt[:max_chars], "pypdf"
    except Exception:
        pass
    try:
        from pdfminer.high_level import extract_text  # type: ignore

        txt = extract_text(str(path), maxpages=30) or ""
        if txt.strip():
            return txt[:max_chars], "pdfminer"
    except Exception:
        pass
    txt = pdf_text_fallback(path, max_chars)
    return txt, "builtin-zlib"


def pdf_is_encrypted(path: Path) -> bool:
    try:
        data = path.read_bytes()[:4096]
    except OSError:
        return False
    try:
        import pypdf  # type: ignore

        r = pypdf.PdfReader(str(path))
        return bool(getattr(r, "is_encrypted", False))
    except Exception:
        pass
    return b"/Encrypt" in data


def pdf_has_text_layer(text: str, page_hint: int = 1) -> bool:
    letters = sum(1 for c in text if c.isalpha())
    return letters >= 40


def docx_text(path: Path, max_chars: int = 20000) -> str:
    try:
        import zipfile
        import re as _re

        with zipfile.ZipFile(path) as z:
            xml = z.read("word/document.xml").decode("utf-8", errors="replace")
        xml = _re.sub(r"</w:p>", "\n", xml)
        txt = _re.sub(r"<[^>]+>", "", xml)
        return txt[:max_chars]
    except Exception:
        return ""


# ---------------------------------------------------------------- metadata regex

DOI_RE = re.compile(r"\b10\.\d{4,9}/[-._;()/:A-Za-z0-9]+", re.UNICODE)
DOI_CLEAN_RE = re.compile(r"[.,;)\]}]+$")
ARXIV_RE = re.compile(
    r"arXiv\s*:\s*(\d{4}\.\d{4,5}(?:v\d+)?|[a-z-]+(?:\.[A-Z]{2})?/\d{7}(?:v\d+)?)",
    re.IGNORECASE,
)
YEAR_RE = re.compile(r"\b(19|20)\d{2}\b")
JOURNAL_RE = re.compile(
    r"(Journal of [A-Z][A-Za-z ]{3,60}|"
    r"Proceedings of [A-Z][A-Za-z ]{3,60}|"
    r"[A-Z][A-Za-z ]{2,40}?(Letters|Review|Reports|Communications|Transactions))",
)
VOLPAGES_RE = re.compile(r"\b\d{1,4}\s*\(\s*(19|20)\d{2}\s*\)\s*\d{1,5}[-–]\d{1,5}")


def find_dois(text: str):
    out, seen = [], set()
    for m in DOI_RE.finditer(text or ""):
        d = DOI_CLEAN_RE.sub("", m.group(0)).lower()
        if d not in seen and len(d) > 6:
            seen.add(d)
            out.append((d, m.start()))
    return out


def find_arxiv(text: str):
    out, seen = [], set()
    for m in ARXIV_RE.finditer(text or ""):
        a = m.group(1).lower()
        if a not in seen:
            seen.add(a)
            out.append((a, m.start()))
    return out


# ---------------------------------------------------------------- json / journal


def write_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2, sort_keys=True)
        f.write("\n")


def read_json(path: Path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def append_journal(path: Path, record: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")


def log_line(work: Path, msg: str) -> None:
    p = Path(work) / "run_log.md"
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "a", encoding="utf-8") as f:
        f.write(msg.rstrip() + "\n")


def load_case(case_path):
    """Load case.json if present; tolerate missing."""
    if not case_path:
        return {}
    p = Path(case_path)
    if not p.exists():
        return {}
    try:
        return read_json(p)
    except Exception:
        return {}


def contract_fields(case: dict) -> list:
    """Find the output-contract field list inside case.json, whatever it is called."""
    for key in (
        "output_contract",
        "output_fields",
        "expected_output",
        "expected_outputs",
        "contract",
        "result_fields",
    ):
        v = case.get(key)
        if isinstance(v, dict):
            return sorted(v.keys())
        if isinstance(v, list) and v and isinstance(v[0], str):
            return sorted(v)
        if isinstance(v, list) and v and isinstance(v[0], dict):
            names = [x.get("name") or x.get("field") or x.get("key") for x in v]
            names = [n for n in names if n]
            if names:
                return sorted(names)
    return []


def case_id_of(case: dict) -> str:
    for key in ("case_id", "id", "caseId", "case"):
        v = case.get(key)
        if isinstance(v, str) and v:
            return v
    return "unknown"
