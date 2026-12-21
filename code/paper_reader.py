"""Bounded, read-only arXiv and PDF/web paper reader for mathematical research workers.

Zero external shell commands; safe HTTPS-only fetching with SSRF protection, local caching,
HTML/LaTeX/PDF text extraction, and offset/substring slicing to protect agent context windows.
"""
from __future__ import annotations

import gzip
from html.parser import HTMLParser
import io
import ipaddress
import json
from pathlib import Path
import re
import socket
import tarfile
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
import zlib

from store import jobs as db

MAX_BYTES = 6 * 1024 * 1024
MAX_SLICE = 10_000
TIMEOUT_SECS = 15
USER_AGENT = "QED-Math-Harness/1.0 (+https://github.com/qed)"

_ARXIV_ID_RE = re.compile(
    r"^(?:arxiv:)?(?:https?://(?:export\.)?arxiv\.org/(?:abs|pdf|html|e-print)/)?"
    r"((?:\d{4}\.\d{4,5}|[a-z-]+(?:\.[A-Z]{2})?/\d{7})(?:v\d+)?)(?:\.pdf)?$",
    re.I,
)


class _TextHTMLParser(HTMLParser):
    """Strip scripts/styles and recover readable mathematical prose from HTML pages."""

    def __init__(self) -> None:
        super().__init__()
        self._skip = 0
        self._parts: list[str] = []

    def handle_starttag(self, tag, attrs):
        t = tag.lower()
        if t in ("script", "style", "noscript", "nav", "footer"):
            self._skip += 1
        elif t in ("p", "div", "section", "article", "h1", "h2", "h3", "h4", "li", "br", "tr"):
            self._parts.append("\n")

    def handle_endtag(self, tag):
        t = tag.lower()
        if t in ("script", "style", "noscript", "nav", "footer") and self._skip:
            self._skip -= 1
        elif t in ("p", "h1", "h2", "h3", "h4", "section", "article"):
            self._parts.append("\n")

    def handle_data(self, data):
        if not self._skip and data:
            self._parts.append(data)

    def text(self) -> str:
        raw = "".join(self._parts)
        raw = re.sub(r"[ \t]+", " ", raw)
        raw = re.sub(r"\n{3,}", "\n\n", raw)
        return raw.strip()


def parse_arxiv_id(token: str) -> str:
    m = _ARXIV_ID_RE.match(str(token or "").strip())
    return m.group(1) if m else ""


def _validate_public_https(url: str) -> str:
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme != "https" or not parsed.hostname:
        raise ValueError("Only public https:// URLs or arXiv IDs are allowed.")
    host = parsed.hostname.strip().lower()
    if host in ("localhost", "localhost.localdomain") or host.endswith(".local"):
        raise ValueError("Refusing to fetch local or private network addresses.")
    try:
        infos = socket.getaddrinfo(host, parsed.port or 443, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise ValueError(f"Could not resolve host {host}: {exc}") from exc
    for _, _, _, _, sockaddr in infos:
        ip = ipaddress.ip_address(sockaddr[0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_reserved or ip.is_unspecified:
            raise ValueError("Refusing to fetch private or loopback IP addresses.")
    return url


def _fetch_bytes(url: str, *, max_bytes: int = MAX_BYTES) -> tuple[bytes, str]:
    _validate_public_https(url)
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT_SECS) as resp:
            ctype = str(resp.headers.get("Content-Type") or "").lower()
            chunks = []
            total = 0
            while True:
                chunk = resp.read(65536)
                if not chunk:
                    break
                total += len(chunk)
                if total > max_bytes:
                    raise ValueError(f"Remote resource exceeded {max_bytes // (1024 * 1024)} MB limit.")
                chunks.append(chunk)
            return b"".join(chunks), ctype
    except urllib.error.HTTPError as exc:
        raise ValueError(f"HTTP {exc.code} fetching {url}") from exc
    except urllib.error.URLError as exc:
        raise ValueError(f"Network error fetching {url}: {exc.reason}") from exc


def extract_pdf_text(data: bytes) -> str:
    """Extract readable text from PDF bytes using pypdf if installed, else a pure-Python Flate stream fallback."""
    try:
        import pypdf  # type: ignore

        reader = pypdf.PdfReader(io.BytesIO(data))
        pages = []
        for idx, page in enumerate(reader.pages, 1):
            body = (page.extract_text() or "").strip()
            if body:
                pages.append(f"[Page {idx}]\n{body}")
        return "\n\n".join(pages).strip()
    except ImportError:
        pass

    # Pure-Python fallback: decompress Flate streams and pull BT...ET text operators
    chunks: list[str] = []
    for match in re.finditer(rb"stream\r?\n(.*?)\r?\nendstream", data, re.S):
        raw = match.group(1)
        try:
            content = zlib.decompress(raw)
        except zlib.error:
            content = raw
        if b"BT" not in content or b"Tj" not in content and b"TJ" not in content:
            continue
        decoded = content.decode("latin-1", errors="ignore")
        for lit in re.findall(r"\(([^()\\]*(?:\\.[^()\\]*)*)\)\s*(?:Tj|'|\"|TJ)?", decoded):
            cleaned = (
                lit.replace(r"\(", "(")
                .replace(r"\)", ")")
                .replace(r"\n", "\n")
                .replace(r"\r", " ")
                .replace(r"\t", " ")
                .replace(r"\\", "\\")
            )
            if cleaned.strip():
                chunks.append(cleaned)
    text = re.sub(r"[ \t]+", " ", " ".join(chunks))
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    return text


def extract_tex_source(data: bytes) -> str:
    """Extract main .tex files from an arXiv e-print archive (tar.gz or single gzipped tex)."""
    bio = io.BytesIO(data)
    tex_files: list[tuple[str, str]] = []
    try:
        with tarfile.open(fileobj=bio, mode="r:*") as tf:
            for member in tf.getmembers():
                if not member.isfile() or not member.name.lower().endswith(".tex") or member.size > 2_000_000:
                    continue
                f = tf.extractfile(member)
                if f is not None:
                    tex_files.append((member.name, f.read().decode("utf-8", errors="replace")))
    except tarfile.TarError:
        try:
            raw = gzip.decompress(data).decode("utf-8", errors="replace")
            if "\\documentclass" in raw or "\\begin{document}" in raw:
                tex_files.append(("main.tex", raw))
        except OSError:
            pass
    if not tex_files:
        return ""
    tex_files.sort(key=lambda item: ("\\begin{document}" not in item[1], -len(item[1])))
    return "\n\n".join(f"% --- {name} ---\n{body}" for name, body in tex_files[:4])


def extract_html_text(data: bytes) -> str:
    parser = _TextHTMLParser()
    parser.feed(data.decode("utf-8", errors="replace"))
    return parser.text()


def _parse_arxiv_feed(xml_bytes: bytes) -> list[dict]:
    root = ET.fromstring(xml_bytes)
    ns = {"a": "http://www.w3.org/2005/Atom"}
    results = []
    for entry in root.findall("a:entry", ns):
        raw_id = (entry.findtext("a:id", "", ns) or "").strip()
        aid = parse_arxiv_id(raw_id) or raw_id.rsplit("/", 1)[-1]
        title = " ".join((entry.findtext("a:title", "", ns) or "").split())
        abstract = " ".join((entry.findtext("a:summary", "", ns) or "").split())
        authors = [
            " ".join((a.findtext("a:name", "", ns) or "").split())
            for a in entry.findall("a:author", ns)
        ][:8]
        published = (entry.findtext("a:published", "", ns) or "")[:10]
        if title:
            results.append(
                dict(
                    id=aid,
                    title=title,
                    authors=authors,
                    published=published,
                    abstract=abstract,
                    abs_url=f"https://arxiv.org/abs/{aid}",
                    pdf_url=f"https://arxiv.org/pdf/{aid}.pdf",
                )
            )
    return results


def search_arxiv(query: str, *, limit: int = 6) -> list[dict]:
    q = " ".join(str(query or "").split())
    if not q:
        raise ValueError("Supply a search query after paper search.")
    cap = max(1, min(int(limit or 6), 12))
    url = (
        "https://export.arxiv.org/api/query?"
        + urllib.parse.urlencode({"search_query": f"all:{q}", "start": 0, "max_results": cap})
    )
    raw, _ = _fetch_bytes(url, max_bytes=1_000_000)
    return _parse_arxiv_feed(raw)


def _slice_text(full_text: str, *, find: str = "", offset: int = 0, limit: int = MAX_SLICE) -> dict:
    cap = max(500, min(int(limit or MAX_SLICE), MAX_SLICE))
    total = len(full_text)
    if find:
        needle = find.strip()
        matches = []
        pos = 0
        low = full_text.casefold()
        nlow = needle.casefold()
        while len(matches) < 5:
            idx = low.find(nlow, pos)
            if idx < 0:
                break
            start = max(0, idx - 350)
            end = min(total, idx + len(needle) + 1250)
            matches.append(dict(offset=start, excerpt=full_text[start:end]))
            pos = idx + len(needle)
        return dict(total_chars=total, query=needle, matches=matches)
    start = max(0, int(offset or 0))
    end = min(total, start + cap)
    return dict(
        total_chars=total,
        offset=start,
        next_offset=end if end < total else None,
        text=full_text[start:end],
    )


def read_paper(out, target: str, *, find: str = "", offset: int = 0, limit: int = MAX_SLICE) -> dict:
    """Fetch and cache an arXiv paper (HTML -> LaTeX source -> PDF) or HTTPS PDF/webpage, returning a bounded slice."""
    token = str(target or "").strip()
    if not token:
        raise ValueError("Supply an arXiv ID (e.g. arxiv:2401.12345) or https:// URL.")
    aid = parse_arxiv_id(token)
    cache_id = "arxiv:" + aid if aid else token
    cache_key = "papers/" + db.key(cache_id)
    cached = db.read(out, cache_key)
    if cached and cached.get("full_text"):
        out_view = {k: v for k, v in cached.items() if k != "full_text"}
        out_view.update(_slice_text(cached["full_text"], find=find, offset=offset, limit=limit))
        out_view["cached"] = True
        return out_view

    meta: dict = {}
    full_text = ""
    source_format = ""
    fetched_url = token

    if aid:
        try:
            meta_xml, _ = _fetch_bytes(
                "https://export.arxiv.org/api/query?" + urllib.parse.urlencode({"id_list": aid}),
                max_bytes=512_000,
            )
            items = _parse_arxiv_feed(meta_xml)
            if items:
                meta = items[0]
        except ValueError:
            pass

        # Prefer arXiv HTML (clean math text), then LaTeX source (exact verbatim theorems), then PDF
        for fmt, url in (
            ("arxiv-html", f"https://arxiv.org/html/{aid}"),
            ("arxiv-tex", f"https://arxiv.org/e-print/{aid}"),
            ("arxiv-pdf", f"https://arxiv.org/pdf/{aid}.pdf"),
        ):
            try:
                blob, ctype = _fetch_bytes(url)
                if fmt == "arxiv-html" and "html" in ctype:
                    candidate = extract_html_text(blob)
                elif fmt == "arxiv-tex":
                    candidate = extract_tex_source(blob)
                else:
                    candidate = extract_pdf_text(blob)
                if len(candidate) >= 200:
                    full_text = candidate
                    source_format = fmt
                    fetched_url = url
                    break
            except ValueError:
                continue
        if not full_text and meta.get("abstract"):
            full_text = f"Title: {meta.get('title','')}\nAbstract:\n{meta['abstract']}"
            source_format = "arxiv-abstract-only"
            fetched_url = meta.get("abs_url", f"https://arxiv.org/abs/{aid}")
    else:
        blob, ctype = _fetch_bytes(token)
        if "pdf" in ctype or token.lower().endswith(".pdf") or blob.startswith(b"%PDF"):
            full_text = extract_pdf_text(blob)
            source_format = "pdf"
        elif "html" in ctype:
            full_text = extract_html_text(blob)
            source_format = "html"
        else:
            full_text = blob.decode("utf-8", errors="replace").strip()
            source_format = "text"

    if not full_text:
        raise ValueError(f"Could not extract readable text from {target}.")

    record = dict(
        id=cache_id,
        url=fetched_url,
        format=source_format,
        title=meta.get("title", ""),
        authors=meta.get("authors", []),
        published=meta.get("published", ""),
        abstract=meta.get("abstract", ""),
        full_text=full_text,
        fetched_at=time.time(),
    )
    db.write(out, cache_key, record)
    view = {k: v for k, v in record.items() if k != "full_text"}
    view.update(_slice_text(full_text, find=find, offset=offset, limit=limit))
    view["cached"] = False
    return view
