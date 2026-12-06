"""Turn a raw chunk (text + metadata) into the headline, sub-line and ordered field list the screen shows.

Works with whatever fields exist: it prefers the well-known ones (title, file_name, class, source...) and
falls back gracefully, so a new field in the database still shows up without any change here.
"""
from __future__ import annotations

from dataclasses import dataclass

from .oracle_db import FRIENDLY, Hit

PRIORITY = ("title", "file_name", "source_path", "file_path", "origin_file", "chunk_index", "total_chunks", "class", "kind",
            "source", "profile", "session_id", "session", "observer_id", "observed_id", "level", "created_at", "added_at",
            "status", "weave_id", "version", "form", "layer", "register", "part", "tags", "summary", "signal", "lineage",
            "sources")
PATH_KEYS = ("file_path", "source_path", "origin_file")


@dataclass
class Described:
    title: str
    subtitle: str
    path: str


def _s(v) -> str:
    return "" if v is None else str(v).strip()


def _date(v) -> str:
    v = _s(v)
    return v[:10] if len(v) >= 10 and v[4:5] == "-" and v[7:8] == "-" else v


def chunk_label(md: dict) -> str:
    idx, total = _s(md.get("chunk_index")), _s(md.get("total_chunks"))
    if idx.isdigit() and total.isdigit():
        return f"chunk {int(idx) + 1} of {total}"
    if idx.isdigit():
        return f"chunk {int(idx) + 1}"
    return ""


def describe(hit: Hit) -> Described:
    md = hit.metadata
    title = (_s(md.get("title")) or _s(md.get("file_name")) or _s(md.get("origin_file")) or _s(md.get("class"))
             or hit.embedding_id)
    parts = [FRIENDLY.get(hit.collection, hit.collection)]
    if _s(md.get("file_name")) and _s(md.get("file_name")) != title:
        parts.append(_s(md.get("file_name")))
    elif _s(md.get("origin_file")) and _s(md.get("origin_file")) != title:
        parts.append(_s(md.get("origin_file")))
    for key in ("class", "kind", "source"):
        if _s(md.get(key)) and _s(md.get(key)) != title:
            parts.append(_s(md.get(key)))
    cl = chunk_label(md)
    if cl:
        parts.append(cl)
    d = _date(md.get("created_at") or md.get("added_at") or md.get("modification_date"))
    if d:
        parts.append(d)
    path = next((_s(md.get(k)) for k in PATH_KEYS if _s(md.get(k))), "")
    return Described(title, "  ·  ".join(parts), path)


def ordered_fields(md: dict) -> list[tuple[str, str]]:
    """(name, text value) pairs: known important fields first, then the rest A to Z."""
    keys = [k for k in PRIORITY if k in md] + sorted(k for k in md if k not in PRIORITY)
    out = []
    for k in keys:
        v = md[k]
        out.append((k, "" if v is None else (str(v).lower() if isinstance(v, bool) else str(v))))
    return out


def details_text(hit: Hit) -> str:
    """Plain text of everything about a chunk, for the clipboard."""
    d = describe(hit)
    lines = [d.title, d.subtitle, "", hit.document.strip(), "", "---"]
    lines.append(f"collection: {hit.collection}")
    lines.append(f"chroma id: {hit.embedding_id}")
    lines += [f"{k}: {v}" for k, v in ordered_fields(hit.metadata)]
    return "\n".join(lines)
