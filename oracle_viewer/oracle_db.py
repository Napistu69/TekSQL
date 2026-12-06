"""Read-only access to a Chroma database file (chroma.sqlite3).

This module only ever READS. The file is opened with SQLite's read-only flag (and "query_only" on top).
If something else (a running Chroma) has it locked, it falls back to SQLite's "immutable" snapshot mode,
which also never writes. Nothing here can change, repair or vacuum the database.

How Chroma stores things (checked against a real Oracle database):
  collections          one row per collection (akashic_records, agent_memory)
  segments             each collection has a VECTOR and a METADATA segment; the METADATA segment id is what
                       embeddings.segment_id points at
  embeddings           one row per chunk (id, embedding_id = Chroma's own id, segment_id)
  embedding_metadata   key/value rows per chunk. The key 'chroma:document' holds the chunk text, every other
                       key is a metadata field (values live in string_value / int_value / float_value / bool_value)
  embedding_fulltext_search   an FTS5 index (trigram) of the chunk text, rowid = embeddings.id
"""
from __future__ import annotations

import os
import re
import sqlite3
from dataclasses import dataclass, field
from pathlib import Path

DOC_KEY = "chroma:document"
STANDARD_REL = os.path.join("akashic_research", "embeddings", "chroma", "chroma_db", "chroma.sqlite3")
DB_NAME = "chroma.sqlite3"
REQUIRED_TABLES = {"collections", "segments", "embeddings", "embedding_metadata"}

# Friendly names for the two collections we know about; any other collection shows under its own name.
FRIENDLY = {"akashic_records": "Oracle corpus", "agent_memory": "Agent memory"}

# One SQL expression that turns any stored metadata value into text.
VALUE_SQL = ("COALESCE(m.string_value, CAST(m.int_value AS TEXT), CAST(m.float_value AS TEXT), "
             "CASE m.bool_value WHEN 1 THEN 'true' WHEN 0 THEN 'false' END)")
DOC_SQL = ("(SELECT d.string_value FROM embedding_metadata d WHERE d.id = e.id AND d.key = '" + DOC_KEY + "')")

MATCH_MODES = ("all", "any", "phrase")   # all words / any word / exact phrase
ORDERS = ("best", "oldest", "newest")


# ------------------------------------------------------------------ errors (the text is shown to the user as is)
class OracleDbError(Exception):
    """Something the user can understand and fix. str(error) is a plain-English sentence or two."""


class MissingFileError(OracleDbError):
    pass


class NotChromaError(OracleDbError):
    pass


class LockedError(OracleDbError):
    pass


# ------------------------------------------------------------------ data
@dataclass
class Collection:
    id: str
    name: str
    count: int
    segment_ids: list = field(default_factory=list)

    @property
    def label(self) -> str:
        nice = FRIENDLY.get(self.name)
        return f"{self.name} · {nice}" if nice else self.name


@dataclass
class Filter:
    key: str
    value: str
    op: str = "is"            # "is" (whole value, any capitals) or "contains"


@dataclass
class Hit:
    row_id: int
    embedding_id: str
    collection: str
    document: str
    metadata: dict


@dataclass
class SearchPage:
    total: int
    hits: list
    offset: int
    limit: int
    terms: list
    used_index: bool          # True when the fast full-text index did the work
    note: str = ""

    @property
    def first(self) -> int:
        return self.offset + 1 if self.total else 0

    @property
    def last(self) -> int:
        return self.offset + len(self.hits)

    @property
    def has_prev(self) -> bool:
        return self.offset > 0

    @property
    def has_next(self) -> bool:
        return self.offset + len(self.hits) < self.total


# ------------------------------------------------------------------ finding and opening the file
def find_chroma_db(folder: str, max_depth: int = 7) -> str | None:
    """Locate chroma.sqlite3 under an Overseer folder (or any folder near it).

    Order: the standard path under the folder, then a few shorter variants (in case the folder picked is
    already deeper), then a bounded search for a file named exactly chroma.sqlite3. Other *.sqlite3 files
    (strays, backups) are ignored on purpose.
    """
    if not folder:
        return None
    base = Path(folder)
    if base.is_file():
        return str(base) if base.name.lower().endswith(".sqlite3") else None
    if not base.is_dir():
        return None
    for rel in (STANDARD_REL, os.path.join("embeddings", "chroma", "chroma_db", DB_NAME),
                os.path.join("chroma", "chroma_db", DB_NAME), os.path.join("chroma_db", DB_NAME), DB_NAME):
        cand = base / rel
        if cand.is_file():
            return str(cand)
    found = []
    root_depth = len(base.parts)
    for dirpath, dirnames, filenames in os.walk(base):
        if len(Path(dirpath).parts) - root_depth >= max_depth:
            dirnames[:] = []
        dirnames[:] = [d for d in dirnames if not d.startswith(".") and d.lower() not in ("node_modules", "__pycache__")]
        if DB_NAME in filenames:
            found.append(os.path.join(dirpath, DB_NAME))
    found.sort(key=lambda p: (len(Path(p).parts), p.lower()))
    return found[0] if found else None


def default_search_roots() -> list[str]:
    """Places worth a quick look the very first time the app runs (only ones that exist are returned)."""
    cands = [r"C:\TekTribe\Overseer", os.path.join(os.path.expanduser("~"), "Overseer")]
    return [c for c in cands if os.path.isdir(c)]


def head_wal_mode(path: str) -> bool:
    """True when the file's header says it is in WAL mode (bytes 18 and 19 are 2)."""
    try:
        with open(path, "rb") as fh:
            h = fh.read(20)
        return len(h) >= 20 and h[18] == 2 and h[19] == 2
    except OSError:
        return False


def _uri(path: str, immutable: bool) -> str:
    return Path(path).resolve().as_uri() + ("?immutable=1" if immutable else "?mode=ro")


def _is_busy(exc: Exception) -> bool:
    msg = str(exc).lower()
    return any(s in msg for s in ("locked", "busy", "unable to open", "disk i/o", "readonly", "read-only"))


class OracleDB:
    """An open, read-only view of one chroma.sqlite3."""

    def __init__(self, path: str, conn: sqlite3.Connection, immutable: bool, maybe_stale: bool = False):
        self.path = path
        self.conn = conn
        self.immutable = immutable          # True = opened as a frozen snapshot (never touches any file)
        self.maybe_stale = maybe_stale      # True = something was using the file, so the newest changes may be missing
        self.collections: list[Collection] = []
        self.fts_ok = False
        self._seg_to_coll: dict[str, str] = {}
        self._field_cache: dict = {}
        self._value_cache: dict = {}
        self._load_structure()

    # ---------------------------------------------------------------- opening
    @classmethod
    def open(cls, path: str) -> "OracleDB":
        path = (path or "").strip().strip('"')
        if not path:
            raise MissingFileError("No database chosen yet. Use “Open database…” or “Open Overseer folder…”.")
        if not os.path.exists(path):
            raise MissingFileError(f"I can't find that file:\n{path}\n\nIt may have moved, or the drive isn't connected. "
                                   "Try “Open Overseer folder…” to find it again.")
        if os.path.isdir(path):
            hit = find_chroma_db(path)
            if hit:
                path = hit
            else:
                raise MissingFileError(f"That's a folder, and I couldn't find a {DB_NAME} inside it:\n{path}\n\n"
                                       "Pick your Overseer folder, or the chroma.sqlite3 file itself.")
        try:
            with open(path, "rb") as fh:
                head = fh.read(16)
        except PermissionError:
            raise LockedError(f"Windows won't let me read this file:\n{path}\n\nIt may be locked by another program. "
                              "Close it there, or copy it somewhere and open the copy.")
        except OSError as exc:
            raise LockedError(f"I couldn't read the file ({exc.strerror or exc}):\n{path}")
        if head != b"SQLite format 3\x00":
            raise NotChromaError(f"This isn't a database file I understand:\n{path}\n\n"
                                 "Oracle Viewer opens Chroma's chroma.sqlite3 file.")

        # A database in WAL mode would make SQLite create -wal / -shm files next to it even for a read-only open.
        # That is a write to the user's folder, so for WAL files we only connect normally when a running program
        # already has them (both side files exist); otherwise we open the frozen snapshot, which creates nothing.
        wal_mode = head_wal_mode(path)
        has_wal, has_shm = os.path.exists(path + "-wal"), os.path.exists(path + "-shm")
        order = (False, True)
        if wal_mode and not (has_wal and has_shm):
            order = (True,)
        in_use = (wal_mode and has_wal) or os.path.exists(path + "-journal")
        immutable = False
        last_exc: Exception | None = None
        conn = None
        for imm in order:
            try:
                conn = sqlite3.connect(_uri(path, imm), uri=True, timeout=1.0, check_same_thread=False)
                conn.execute("PRAGMA query_only = ON")
                tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type IN ('table','view')")}
                immutable = imm
                break
            except sqlite3.DatabaseError as exc:
                last_exc = exc
                if conn is not None:
                    conn.close()
                    conn = None
                if imm or not _is_busy(exc):
                    break
        stale = immutable and (in_use or order == (False, True))     # fell back because the file was busy
        if conn is None:
            if last_exc is not None and _is_busy(last_exc):
                raise LockedError(f"The database is in use and I couldn't open it, even as a snapshot:\n{path}\n\n"
                                  "Close the program using it (or stop Chroma) and try again, "
                                  "or open a copy of the file.")
            raise NotChromaError(f"This file looks damaged or isn't a database:\n{path}\n\n({last_exc})")
        missing = REQUIRED_TABLES - tables
        if missing:
            conn.close()
            raise NotChromaError("This is a database, but not a Chroma one (it has no "
                                 + ", ".join(sorted(missing)) + f" table):\n{path}\n\nOracle Viewer opens chroma.sqlite3.")
        conn.create_function("contains", 2, _contains, deterministic=True)
        return cls(path, conn, immutable, stale)

    def close(self) -> None:
        try:
            self.conn.close()
        except sqlite3.Error:
            pass

    # ---------------------------------------------------------------- structure
    def _load_structure(self) -> None:
        q = self.conn.execute
        segs = q("SELECT id, collection FROM segments").fetchall()
        counts = dict(q("SELECT segment_id, COUNT(*) FROM embeddings GROUP BY segment_id").fetchall())
        by_coll: dict[str, list] = {}
        for sid, cid in segs:
            by_coll.setdefault(cid, []).append(sid)
            self._seg_to_coll[sid] = cid
        self.collections = []
        for cid, name in q("SELECT id, name FROM collections ORDER BY name").fetchall():
            sids = by_coll.get(cid, [])
            self.collections.append(Collection(cid, name, sum(counts.get(s, 0) for s in sids), sids))
        names = {r[0] for r in q("SELECT name FROM sqlite_master WHERE name='embedding_fulltext_search'")}
        self.fts_ok = bool(names) and self._fts_has_rows()

    def _fts_has_rows(self) -> bool:
        try:
            has = self.conn.execute("SELECT 1 FROM embedding_fulltext_search_content LIMIT 1").fetchone()
            return bool(has)
        except sqlite3.Error:
            return False

    @property
    def total_count(self) -> int:
        return sum(c.count for c in self.collections)

    def collection(self, name: str | None) -> Collection | None:
        return next((c for c in self.collections if c.name == name), None)

    def _segments(self, name: str | None) -> list[str]:
        if name is None:
            return [s for c in self.collections for s in c.segment_ids]
        c = self.collection(name)
        return list(c.segment_ids) if c else []

    # ---------------------------------------------------------------- metadata fields (what filters can use)
    def fields(self, collection: str | None = None) -> list[tuple[str, int]]:
        """(field name, how many chunks have it), most common first. Only fields that really exist."""
        key = ("fields", collection)
        if key not in self._field_cache:
            segs = self._segments(collection)
            if not segs:
                self._field_cache[key] = []
            else:
                ph = ",".join("?" * len(segs))
                rows = self.conn.execute(
                    f"SELECT m.key, COUNT(*) FROM embedding_metadata m JOIN embeddings e ON e.id = m.id "
                    f"WHERE e.segment_id IN ({ph}) AND m.key != ? GROUP BY m.key ORDER BY COUNT(*) DESC, m.key",
                    (*segs, DOC_KEY)).fetchall()
                self._field_cache[key] = [(k, n) for k, n in rows]
        return list(self._field_cache[key])

    def field_values(self, key: str, collection: str | None = None, limit: int = 400) -> tuple[list[tuple[str, int]], int]:
        """(value, count) rows for one field, most common first, plus how many different values there are."""
        ck = ("values", collection, key)
        if ck not in self._value_cache:
            segs = self._segments(collection)
            if not segs:
                self._value_cache[ck] = ([], 0)
            else:
                ph = ",".join("?" * len(segs))
                rows = self.conn.execute(
                    f"SELECT {VALUE_SQL} AS v, COUNT(*) FROM embedding_metadata m JOIN embeddings e ON e.id = m.id "
                    f"WHERE e.segment_id IN ({ph}) AND m.key = ? GROUP BY v ORDER BY COUNT(*) DESC, v",
                    (*segs, key)).fetchall()
                rows = [(str(v), n) for v, n in rows if v is not None]
                self._value_cache[ck] = (rows[:limit], len(rows))
        vals, total = self._value_cache[ck]
        return list(vals), total

    # ---------------------------------------------------------------- searching
    def search(self, query: str = "", collection: str | None = None, filters=(), mode: str = "all",
               order: str = "best", offset: int = 0, limit: int = 50) -> SearchPage:
        """Search chunk text (word search) and/or filter on metadata, newest page first as asked.

        An empty query just browses. Words of 3+ letters use Chroma's own full-text index (fast); shorter
        words, or a database without that index, are matched by a plain case-insensitive scan, so the answer is
        the same either way. Matching is "contains", so 'myk' also finds 'Mykes'.
        """
        mode = mode if mode in MATCH_MODES else "all"
        order = order if order in ORDERS else "best"
        terms = split_terms(query, mode)
        segs = self._segments(collection)
        if not segs:
            return SearchPage(0, [], 0, limit, terms, False)

        fts_terms = [t for t in terms if len(t) >= 3] if self.fts_ok else []
        scan_terms = [t for t in terms if t not in fts_terms]
        if mode == "any" and scan_terms:
            fts_terms, scan_terms = [], list(terms)      # an OR with a short word can't be narrowed by the index
        params: list = []
        where = ["e.segment_id IN (" + ",".join("?" * len(segs)) + ")"]
        params += segs
        from_ = "embeddings e"
        used_index = False
        if fts_terms:
            joiner = " OR " if mode == "any" else " AND "
            match = joiner.join('"' + t.replace('"', '""') + '"' for t in fts_terms)
            from_ = "embedding_fulltext_search f JOIN embeddings e ON e.id = f.rowid"
            where.append("embedding_fulltext_search MATCH ?")
            params.append(match)
            used_index = True
        if scan_terms:
            clause = ["contains(" + DOC_SQL + ", ?)" for _ in scan_terms]
            where.append("(" + (" OR ".join(clause) if mode == "any" else " AND ".join(clause)) + ")")
            params += [t.casefold() for t in scan_terms]
        for f in filters:
            if not f.key or f.value is None or str(f.value).strip() == "":
                continue
            val = str(f.value).strip()
            cond = f"{VALUE_SQL} = ? COLLATE NOCASE" if f.op == "is" else f"contains({VALUE_SQL}, ?)"
            where.append(f"EXISTS (SELECT 1 FROM embedding_metadata m WHERE m.id = e.id AND m.key = ? AND {cond})")
            params += [f.key, val if f.op == "is" else val.casefold()]

        where_sql = " AND ".join(where)
        total = self.conn.execute(f"SELECT COUNT(*) FROM {from_} WHERE {where_sql}", params).fetchone()[0]
        if order == "best" and used_index:
            order_sql = "f.rank, e.id"
        elif order == "newest":
            order_sql = "e.id DESC"
        else:
            order_sql = "e.id"
        ids = self.conn.execute(
            f"SELECT e.id FROM {from_} WHERE {where_sql} ORDER BY {order_sql} LIMIT ? OFFSET ?",
            (*params, int(limit), int(max(0, offset)))).fetchall()
        hits = self.load_hits([r[0] for r in ids])
        note = ""
        if terms and not used_index and not self.fts_ok:
            note = "This database has no full-text index, so I scanned the text directly."
        return SearchPage(total, hits, max(0, offset), limit, terms, used_index, note)

    # ---------------------------------------------------------------- reading rows
    def load_hits(self, row_ids: list) -> list[Hit]:
        """Full text and every metadata field for the given embeddings.id values, in the order given."""
        if not row_ids:
            return []
        ph = ",".join("?" * len(row_ids))
        base = {r[0]: r for r in self.conn.execute(
            f"SELECT id, embedding_id, segment_id FROM embeddings WHERE id IN ({ph})", row_ids)}
        meta: dict[int, dict] = {i: {} for i in row_ids}
        for rid, key, s, i, f, b in self.conn.execute(
                f"SELECT id, key, string_value, int_value, float_value, bool_value FROM embedding_metadata "
                f"WHERE id IN ({ph})", row_ids):
            if s is not None:
                val = s
            elif i is not None:
                val = i
            elif f is not None:
                val = f
            elif b is not None:
                val = bool(b)
            else:
                val = None
            meta[rid][key] = val
        names = {c.id: c.name for c in self.collections}
        out = []
        for rid in row_ids:
            if rid not in base:
                continue
            _id, emb_id, seg = base[rid]
            m = meta.get(rid, {})
            doc = m.pop(DOC_KEY, "") or ""
            out.append(Hit(rid, emb_id, names.get(self._seg_to_coll.get(seg), "?"), doc, m))
        return out

    def count_matching_sql(self, sql: str, params=()) -> int:   # used by tests to cross-check counts
        return self.conn.execute(sql, params).fetchone()[0]


# ------------------------------------------------------------------ text helpers
def _contains(doc, term):
    return 1 if doc and term in str(doc).casefold() else 0


_TOKEN = re.compile(r'"([^"]+)"|(\S+)')


def split_terms(query: str, mode: str = "all") -> list[str]:
    """Words the user typed. "quoted text" stays together. In 'phrase' mode the whole query is one term."""
    q = (query or "").strip()
    if not q:
        return []
    if mode == "phrase":
        one = q.replace('"', " ").strip()
        return [" ".join(one.split())] if one else []
    out = []
    for m in _TOKEN.finditer(q):
        t = (m.group(1) or m.group(2) or "").strip()
        t = " ".join(t.split())
        if t and t.casefold() not in [x.casefold() for x in out]:
            out.append(t)
    return out


def highlight_spans(text: str, terms: list[str]) -> list[tuple[int, int]]:
    """(start, end) of every match of any term in text, ignoring capitals, without overlaps."""
    terms = [t for t in terms if t]
    if not terms or not text:
        return []
    rx = re.compile("|".join(re.escape(t) for t in sorted(terms, key=len, reverse=True)), re.IGNORECASE)
    return [(m.start(), m.end()) for m in rx.finditer(text)]


def make_snippet(text: str, terms: list[str], width: int = 240, lead: int = 70) -> tuple[str, list[tuple[int, int]]]:
    """A one-paragraph excerpt around the first match, plus highlight spans inside that excerpt."""
    flat = " ".join((text or "").split())
    if not flat:
        return "", []
    spans = highlight_spans(flat, terms)
    start = max(0, spans[0][0] - lead) if spans else 0
    if start > 0:                                         # begin on a word edge
        sp = flat.find(" ", start)
        start = sp + 1 if 0 <= sp < spans[0][0] else start
    end = min(len(flat), start + width)
    if end < len(flat):
        sp = flat.rfind(" ", start, end)
        end = sp if sp > start + width // 2 else end
    chunk = flat[start:end]
    prefix = "… " if start > 0 else ""
    suffix = " …" if end < len(flat) else ""
    shift = len(prefix) - start
    out = [(max(s, start) + shift, min(e, end) + shift) for s, e in spans if e > start and s < end]
    return prefix + chunk + suffix, out
