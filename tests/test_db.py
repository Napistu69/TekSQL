"""Database layer: read-only guarantees, counts, search, filters, friendly errors.

Uses a small generated fixture with the real Chroma table layout. If the real mirror database is on this
computer (path in ORACLE_VIEWER_TEST_DB, or the default below) a smoke run against it is included.
"""
from __future__ import annotations

import hashlib
import os
import shutil
import sqlite3
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
sys.path.insert(0, HERE)

from make_fixture import build  # noqa: E402
from oracle_viewer.oracle_db import (DOC_KEY, STANDARD_REL, Filter, FoundDb, MissingFileError,  # noqa: E402
                                     MultipleDatabasesError, NotChromaError, OracleDB, OracleDbError,
                                     find_chroma_db, highlight_spans, inspect_chroma, make_snippet,
                                     scan_for_chroma, skip_dir, split_terms)
from oracle_viewer.describe import describe, details_text, ordered_fields  # noqa: E402

MIRROR = os.environ.get(
    "ORACLE_VIEWER_TEST_DB",
    "/workspace/tektribe/oracle/local_mirror/Overseer/akashic_research/embeddings/chroma/chroma_db/chroma.sqlite3")


def sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def snapshot(path):
    st = os.stat(path)
    return {"sha": sha(path), "mtime_ns": st.st_mtime_ns, "size": st.st_size,
            "dir": sorted(os.listdir(os.path.dirname(path)))}


def raw(path, sql, params=()):
    con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        return con.execute(sql, params).fetchall()
    finally:
        con.close()


class FixtureCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="ov-test-")
        cls.path = os.path.join(cls.tmp, "chroma.sqlite3")
        cls.facts = build(cls.path)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def setUp(self):
        self.db = OracleDB.open(self.path)

    def tearDown(self):
        self.db.close()


class ReadOnlyTests(FixtureCase):
    def test_use_leaves_file_bytes_mtime_and_folder_unchanged(self):
        before = snapshot(self.path)
        time.sleep(0.05)
        db = OracleDB.open(self.path)
        db.search("lantern")
        db.search()
        db.fields()
        db.field_values("status")
        db.close()
        self.assertEqual(snapshot(self.path), before)

    def test_writes_are_refused(self):
        for sql in ("CREATE TABLE evil (a)", "DELETE FROM embeddings", "UPDATE collections SET name='x'",
                    "INSERT INTO tenants VALUES ('t2')", "DROP TABLE embeddings"):
            with self.assertRaises(sqlite3.OperationalError, msg=sql):
                self.db.conn.execute(sql)
        self.assertEqual(self.db.total_count, self.facts["total"])

    def test_source_has_no_write_statements(self):
        """A safety net: the DB layer's source never contains a statement that could change a database."""
        import re
        with open(os.path.join(ROOT, "oracle_viewer", "oracle_db.py"), encoding="utf-8") as fh:
            src = fh.read()
        code = "\n".join(l for l in src.splitlines() if not l.strip().startswith("#"))
        code = re.sub(r'""".*?"""', "", code, flags=re.S)
        for word in ("INSERT ", "UPDATE ", "DELETE ", "DROP ", "ALTER ", "VACUUM", "REINDEX", "CREATE TABLE", "journal_mode",
                     "wal_checkpoint", "commit("):
            self.assertNotIn(word, code, word)

    def test_locked_file_opens_as_snapshot(self):
        """Another program holds the file locked: we fall back to a read-only snapshot instead of failing."""
        path = os.path.join(self.tmp, "locked.sqlite3")
        shutil.copy(self.path, path)
        before = snapshot(path)
        holder = sqlite3.connect(path, isolation_level=None)
        holder.execute("BEGIN EXCLUSIVE")
        try:
            db = OracleDB.open(path)
            try:
                self.assertTrue(db.immutable)
                self.assertTrue(db.maybe_stale)          # the screen will say "snapshot"
                self.assertEqual(db.total_count, self.facts["total"])
                self.assertEqual(db.search("lantern").total, 3)
            finally:
                db.close()
        finally:
            holder.execute("ROLLBACK")
            holder.close()
        self.assertEqual(snapshot(path), before)

    def test_wal_database_opens_read_only(self):
        path = os.path.join(self.tmp, "wal.sqlite3")
        shutil.copy(self.path, path)
        con = sqlite3.connect(path)
        con.execute("PRAGMA journal_mode=WAL")
        con.commit()
        con.close()                      # clean close: no -wal/-shm left, header says WAL
        before = snapshot(path)
        db = OracleDB.open(path)
        try:
            self.assertEqual(db.total_count, self.facts["total"])
            self.assertEqual(db.search("lantern").total, 3)
            self.assertTrue(db.immutable)
            self.assertFalse(db.maybe_stale)          # no side files: nothing can be missing
        finally:
            db.close()
        self.assertEqual(snapshot(path), before)

    def test_wal_database_in_use_is_read_through_its_wal(self):
        """A running program has the WAL file open: we read through it and still create nothing."""
        path = os.path.join(self.tmp, "wal-live.sqlite3")
        shutil.copy(self.path, path)
        writer = sqlite3.connect(path, isolation_level=None)
        writer.execute("PRAGMA journal_mode=WAL")
        writer.execute("PRAGMA wal_autocheckpoint=0")
        writer.execute("INSERT INTO tenants VALUES ('late-arrival')")      # lives only in the -wal file for now
        before = snapshot(path)
        db = OracleDB.open(path)
        try:
            self.assertFalse(db.immutable)
            self.assertEqual(db.total_count, self.facts["total"])
            (n,) = db.conn.execute("SELECT COUNT(*) FROM tenants WHERE id='late-arrival'").fetchone()
            self.assertEqual(n, 1)                      # the newest write is visible
        finally:
            db.close()
        self.assertEqual(snapshot(path), before)
        writer.close()


class CountTests(FixtureCase):
    def test_collection_counts_match_direct_sql(self):
        for c in self.db.collections:
            (n,), = raw(self.path, "SELECT COUNT(*) FROM embeddings e JOIN segments s ON s.id = e.segment_id "
                                   "JOIN collections c ON c.id = s.collection WHERE c.name = ?", (c.name,))
            self.assertEqual(c.count, n, c.name)
        self.assertEqual(self.db.total_count, raw(self.path, "SELECT COUNT(*) FROM embeddings")[0][0])
        self.assertEqual({c.name: c.count for c in self.db.collections},
                         {"akashic_records": self.facts["akashic_records"], "agent_memory": self.facts["agent_memory"]})

    def test_browse_counts_and_paging(self):
        p = self.db.search(limit=10)
        self.assertEqual((p.total, len(p.hits), p.first, p.last), (self.facts["total"], 10, 1, 10))
        self.assertTrue(p.has_next and not p.has_prev)
        last = self.db.search(offset=30, limit=10)
        remain = self.facts["total"] - 30
        self.assertEqual((len(last.hits), last.first, last.last, last.has_next), (remain, 31, 30 + remain, False))
        ids = [h.row_id for h in self.db.search(limit=100).hits]
        self.assertEqual(len(ids), len(set(ids)))
        only = self.db.search(collection="agent_memory", limit=100)
        self.assertEqual(only.total, self.facts["agent_memory"])
        self.assertTrue(all(h.collection == "agent_memory" for h in only.hits))

    def test_documents_come_from_the_document_key_not_metadata(self):
        for h in self.db.search(limit=100).hits:
            self.assertNotIn(DOC_KEY, h.metadata)
            (doc,), = raw(self.path, "SELECT string_value FROM embedding_metadata WHERE id=? AND key=?", (h.row_id, DOC_KEY))
            self.assertEqual(h.document, doc)


class SearchTests(FixtureCase):
    def brute(self, terms, mode="all", collection=None):
        hits = self.db.search(collection=collection, limit=1000).hits
        out = set()
        for h in hits:
            d = h.document.casefold()
            tests = [t.casefold() in d for t in terms]
            if (all(tests) if mode != "any" else any(tests)):
                out.add(h.row_id)
        return out

    def ids(self, query, **kw):
        return {h.row_id for h in self.db.search(query, limit=1000, **kw).hits}

    def test_finds_known_text(self):
        p = self.db.search("lantern keeper")
        self.assertTrue(p.used_index)
        self.assertGreaterEqual(p.total, 1)
        self.assertTrue(any("lantern keeper" in h.document.lower() for h in p.hits))
        self.assertEqual(self.db.search("zzzxqv").total, 0)

    def test_capitals_part_words_and_accents(self):
        self.assertEqual(self.ids("LANTERN"), self.ids("lantern"))
        self.assertTrue(self.ids("lanter"))                  # part of a word
        self.assertEqual(len(self.ids("šárka")), 1)          # accented letters
        self.assertEqual(len(self.ids("ÆLFWYN")), 1)
        self.assertEqual(self.db.search("ælfwyn").hits[0].metadata["title"], "Notes on the River Archive")

    def test_index_and_plain_scan_agree_with_brute_force(self):
        for q, mode in [("river archive", "all"), ("river bell", "any"), ('"salt road"', "all"), ("the", "all"),
                        ("of the", "all"), ("an", "all"), ("an river", "all"), ("an river", "any"), ("keeper's", "all")]:
            terms = split_terms(q, mode)
            self.assertEqual(self.ids(q, mode=mode), self.brute(terms, mode), (q, mode))
        self.assertEqual(self.ids("salt road", mode="phrase"), self.brute(["salt road"]))

    def test_short_words_use_scan_and_still_work(self):
        p = self.db.search("an")
        self.assertFalse(p.used_index)
        self.assertGreater(p.total, 5)

    def test_modes(self):
        both = self.ids("river bell", mode="all")
        either = self.ids("river bell", mode="any")
        self.assertLessEqual(both, either)
        self.assertGreater(len(either), len(both))
        self.assertEqual(self.ids("river archive", mode="phrase"), self.brute(["river archive"]))
        self.assertEqual(self.ids("archive river", mode="phrase"), set())

    def test_quotes_and_odd_characters_do_not_break_the_index(self):
        for q in ['"', '""', "'", "a\"b c", "AND OR NOT", "* ^ -", "lantern OR", "NEAR(", "(((", "x:y"]:
            self.db.search(q)                              # must not raise

    def test_search_inside_one_collection(self):
        mem = self.db.search("overwrite", collection="agent_memory", limit=1000)
        ak = self.db.search("overwrite", collection="akashic_records", limit=1000)
        self.assertGreater(mem.total, 0)
        self.assertEqual(ak.total, 0)

    def test_order(self):
        newest = [h.row_id for h in self.db.search(order="newest", limit=1000).hits]
        oldest = [h.row_id for h in self.db.search(order="oldest", limit=1000).hits]
        self.assertEqual(newest, list(reversed(oldest)))

    def test_without_fulltext_index_results_are_the_same(self):
        path = os.path.join(self.tmp, "nofts.sqlite3")
        shutil.copy(self.path, path)
        con = sqlite3.connect(path)
        con.execute("DROP TABLE embedding_fulltext_search")
        con.commit()
        con.close()
        db2 = OracleDB.open(path)
        try:
            self.assertFalse(db2.fts_ok)
            p = db2.search("lantern")
            self.assertFalse(p.used_index)
            self.assertEqual({h.row_id for h in p.hits}, self.ids("lantern"))
        finally:
            db2.close()


class FilterTests(FixtureCase):
    def test_fields_are_the_real_ones(self):
        ak = dict(self.db.fields("akashic_records"))
        self.assertIn("status", ak)
        self.assertIn("file_name", ak)
        self.assertNotIn(DOC_KEY, ak)
        mem = dict(self.db.fields("agent_memory"))
        self.assertIn("class", mem)
        self.assertNotIn("status", mem)
        allf = dict(self.db.fields())
        self.assertTrue(set(ak) | set(mem) <= set(allf))
        raw_keys = {k for (k,) in raw(self.path, "SELECT DISTINCT key FROM embedding_metadata")} - {DOC_KEY}
        self.assertEqual(set(allf), raw_keys)

    def test_filter_is_matches_direct_sql(self):
        (n,), = raw(self.path, "SELECT COUNT(*) FROM embedding_metadata WHERE key='status' AND string_value='stable'")
        p = self.db.search(filters=[Filter("status", "stable")])
        self.assertEqual(p.total, n)
        self.assertTrue(all(h.metadata["status"] == "stable" for h in p.hits))
        self.assertEqual(self.db.search(filters=[Filter("status", "STABLE")]).total, n)   # capitals don't matter

    def test_filter_contains_and_combined_with_words(self):
        p = self.db.search(filters=[Filter("file_name", "orchard", "contains")], limit=100)
        self.assertEqual(p.total, 3)
        q = self.db.search("frost", filters=[Filter("form", "ledger")], limit=100)
        self.assertEqual(q.total, 1)
        self.assertEqual(self.db.search("frost", filters=[Filter("form", "essay")]).total, 0)

    def test_two_filters_and_blank_filter_ignored(self):
        p = self.db.search(filters=[Filter("status", "stable"), Filter("form", "essay")], limit=100)
        self.assertTrue(p.total > 0 and all(h.metadata["form"] == "essay" and h.metadata["status"] == "stable" for h in p.hits))
        self.assertEqual(self.db.search(filters=[Filter("status", "")]).total, self.facts["total"])

    def test_bool_and_int_fields(self):
        self.assertEqual(self.db.search(filters=[Filter("truncated", "true")]).total, 3)
        h = self.db.search(filters=[Filter("truncated", "true")], limit=5).hits[0]
        self.assertIs(h.metadata["truncated"], True)
        p = self.db.search(filters=[Filter("priority", "2")])
        self.assertGreater(p.total, 0)
        self.assertIsInstance(p.hits[0].metadata["priority"], int)

    def test_field_values_have_counts(self):
        vals, distinct = self.db.field_values("status", "akashic_records")
        self.assertEqual(distinct, len(vals))
        self.assertEqual(sum(n for _, n in vals), self.facts["akashic_records"])

    def test_filter_on_one_collection_only(self):
        self.assertEqual(self.db.search(collection="agent_memory", filters=[Filter("status", "stable")]).total, 0)


class OpenErrorTests(FixtureCase):
    def msg(self, path, exc):
        with self.assertRaises(exc) as cm:
            OracleDB.open(path)
        self.assertIsInstance(cm.exception, OracleDbError)
        return str(cm.exception)

    def test_missing_file_is_friendly(self):
        m = self.msg(os.path.join(self.tmp, "nope", "chroma.sqlite3"), MissingFileError)
        self.assertIn("can't find that file", m)
        self.assertIn("nope", m)
        self.assertNotIn("Traceback", m)
        self.assertNotIn("sqlite3.", m)

    def test_empty_path_is_friendly(self):
        self.assertIn("No database chosen", self.msg("", MissingFileError))

    def test_not_a_database(self):
        p = os.path.join(self.tmp, "notes.txt")
        with open(p, "w") as fh:
            fh.write("hello")
        self.assertIn("isn't a database file I understand", self.msg(p, NotChromaError))
        p2 = os.path.join(self.tmp, "empty.sqlite3")
        with open(p2, "wb"):
            pass
        self.assertIn("isn't a database file I understand", self.msg(p2, NotChromaError))

    def test_other_sqlite_file_is_not_chroma(self):
        p = os.path.join(self.tmp, "other.sqlite3")
        con = sqlite3.connect(p)
        con.execute("CREATE TABLE people (name TEXT)")
        con.commit()
        con.close()
        m = self.msg(p, NotChromaError)
        self.assertIn("not a Chroma one", m)
        self.assertIn("collections", m)

    def test_folder_without_database(self):
        d = os.path.join(self.tmp, "emptydir")
        os.makedirs(d, exist_ok=True)
        self.assertIn("couldn't find", self.msg(d, MissingFileError))

    def test_folder_with_database_is_opened(self):
        db = OracleDB.open(os.path.dirname(self.path))
        self.assertEqual(db.path, self.path)
        db.close()


class FindTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="ov-find-")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def touch(self, *parts):
        p = os.path.join(self.tmp, *parts)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "wb") as fh:
            fh.write(b"x")
        return p

    def test_standard_path_under_overseer_folder(self):
        want = self.touch(STANDARD_REL)
        self.touch("akashic_research", "embeddings", "chroma", "chroma_db", "backup.sqlite3")   # stray, ignored
        self.assertEqual(find_chroma_db(self.tmp), want)

    def test_strays_alone_are_not_found(self):
        self.touch("akashic_research", "embeddings", "chroma", "chroma_db", "chroma_backup.sqlite3")
        self.touch("old", "other.sqlite3")
        self.assertIsNone(find_chroma_db(self.tmp))

    def test_shallower_folders_work_too(self):
        want = self.touch("embeddings", "chroma", "chroma_db", "chroma.sqlite3")
        self.assertEqual(find_chroma_db(os.path.join(self.tmp, "embeddings")), os.path.join(self.tmp, "embeddings", "chroma", "chroma_db", "chroma.sqlite3"))
        self.assertEqual(find_chroma_db(self.tmp), want)

    def test_found_by_search_when_layout_differs(self):
        want = self.touch("somewhere", "else", "chroma.sqlite3")
        self.assertEqual(find_chroma_db(self.tmp), want)

    def test_missing_folder(self):
        self.assertIsNone(find_chroma_db(os.path.join(self.tmp, "gone")))
        self.assertIsNone(find_chroma_db(""))

    def test_picked_file_is_returned_as_is(self):
        p = self.touch("x", "chroma.sqlite3")
        self.assertEqual(find_chroma_db(p), p)



class ScanTests(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="ov-scan-")
        self.tmp = os.path.join(self.home, "tree")
        os.makedirs(self.tmp)
        self.fixture = os.path.join(self.home, "_seed.sqlite3")
        build(self.fixture)

    def tearDown(self):
        shutil.rmtree(self.home, ignore_errors=True)

    def place(self, *parts, src=None, name=None):
        dest_dir = os.path.join(self.tmp, *parts)
        os.makedirs(dest_dir, exist_ok=True)
        dest = os.path.join(dest_dir, name or "chroma.sqlite3")
        shutil.copy(src or self.fixture, dest)
        return dest

    def junk(self, *parts, name="notes.sqlite3"):
        path = os.path.join(self.tmp, *parts, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        con = sqlite3.connect(path)
        con.execute("CREATE TABLE notes (id INTEGER PRIMARY KEY, body TEXT)")
        con.execute("INSERT INTO notes(body) VALUES ('not a chroma database')")
        con.commit()
        con.close()
        return path

    def test_scan_finds_nested_chroma_and_ignores_plain_sqlite(self):
        nested = self.place("docs", "library", "deep", "chroma_db")
        other = self.place("archive", "year-two", name="memory.sqlite3")
        junk = self.junk("docs", "library")
        dummy = os.path.join(self.tmp, "docs", "stray.sqlite3")
        os.makedirs(os.path.dirname(dummy), exist_ok=True)
        with open(dummy, "wb") as fh:
            fh.write(b"x")
        hits = scan_for_chroma(self.tmp)
        paths = {os.path.abspath(h.path) for h in hits}
        self.assertEqual(paths, {os.path.abspath(nested), os.path.abspath(other)})
        self.assertNotIn(os.path.abspath(junk), paths)
        self.assertNotIn(os.path.abspath(dummy), paths)
        for h in hits:
            self.assertTrue(h.collections)
            names = [n for n, _c in h.collections]
            self.assertIn("akashic_records", names)
            self.assertIn("agent_memory", names)
            self.assertGreater(h.total, 0)

    def test_scan_skips_system_and_cache_dirs(self):
        hidden = self.place("project", "node_modules", "pkg")
        visible = self.place("project", "data")
        hits = scan_for_chroma(os.path.join(self.tmp, "project"))
        paths = {os.path.abspath(h.path) for h in hits}
        self.assertEqual(paths, {os.path.abspath(visible)})
        self.assertNotIn(os.path.abspath(hidden), paths)
        self.assertTrue(skip_dir("node_modules"))
        self.assertTrue(skip_dir(".git"))
        self.assertFalse(skip_dir("Documents"))

    def test_inspect_rejects_non_chroma(self):
        self.assertIsNone(inspect_chroma(self.junk("plain")))
        self.assertIsNotNone(inspect_chroma(self.fixture))

    def test_open_folder_with_one_database(self):
        path = self.place("only")
        db = OracleDB.open(os.path.join(self.tmp, "only"))
        try:
            self.assertEqual(os.path.abspath(db.path), os.path.abspath(path))
        finally:
            db.close()

    def test_open_folder_with_several_raises_picker_error(self):
        a = self.place("bundle", "one")
        b = self.place("bundle", "two")
        with self.assertRaises(MultipleDatabasesError) as ctx:
            OracleDB.open(os.path.join(self.tmp, "bundle"))
        err = ctx.exception
        found = {os.path.abspath(f.path) for f in err.found}
        self.assertEqual(found, {os.path.abspath(a), os.path.abspath(b)})
        self.assertIn("2 databases", str(err))

    def test_scan_can_be_cancelled(self):
        self.place("a")
        self.place("b")
        cancel = type("C", (), {"is_set": lambda self: True})()
        self.assertEqual(scan_for_chroma(self.tmp, cancel=cancel), [])


class TextHelperTests(unittest.TestCase):
    def test_split_terms(self):
        self.assertEqual(split_terms('  river  "salt road"  River '), ["river", "salt road"])
        self.assertEqual(split_terms('river "salt road"', "phrase"), ["river salt road"])
        self.assertEqual(split_terms(""), [])

    def test_highlight_ignores_capitals_and_overlaps(self):
        self.assertEqual(highlight_spans("Lantern and lanterns", ["lantern"]), [(0, 7), (12, 19)])
        self.assertEqual(highlight_spans("abcabc", ["abc", "abcabc"]), [(0, 6)])
        self.assertEqual(highlight_spans("x", []), [])

    def test_snippet_has_correct_highlight_offsets(self):
        text = ("word " * 80) + "The Lantern glows " + ("more " * 80)
        snip, spans = make_snippet(text, ["lantern"])
        self.assertTrue(snip.startswith("… ") and snip.endswith(" …"))
        self.assertEqual([snip[s:e].lower() for s, e in spans], ["lantern"])
        self.assertLessEqual(len(snip), 260)

    def test_snippet_without_match_is_the_start(self):
        snip, spans = make_snippet("Hello   world\n\nagain", [])
        self.assertEqual((snip, spans), ("Hello world again", []))


class DescribeTests(FixtureCase):
    def test_headlines(self):
        hits = {h.embedding_id: h for h in self.db.search(limit=100).hits}
        d = describe(hits["ak-00-01"])
        self.assertEqual(d.title, "The Lantern Keeper's Almanac")
        self.assertIn("chunk 2 of 4", d.subtitle)
        self.assertIn("Oracle corpus", d.subtitle)
        self.assertTrue(d.path.endswith("the_lantern_keepers_almanac.md"))
        m = describe(hits["mem-002"])
        self.assertIn("STANDING_DIRECTIVE", m.subtitle)
        self.assertIn("Agent memory", m.subtitle)

    def test_ordered_fields_and_copy_text(self):
        h = self.db.search("lantern", collection="akashic_records").hits[0]
        names = [k for k, _ in ordered_fields(h.metadata)]
        self.assertEqual(names[0], "title")
        self.assertEqual(sorted(names), sorted(h.metadata))
        text = details_text(h)
        self.assertIn(h.document.strip(), text)
        self.assertIn("status: ", text)
        self.assertIn(f"chroma id: {h.embedding_id}", text)


@unittest.skipUnless(os.path.exists(MIRROR), "mirror database not on this computer")
class MirrorSmokeTests(unittest.TestCase):
    """The real Oracle database copy. Read-only: the file is hashed before and after."""

    def test_smoke(self):
        before = snapshot(MIRROR)
        t0 = time.perf_counter()
        db = OracleDB.open(MIRROR)
        open_s = time.perf_counter() - t0
        try:
            self.assertFalse(db.immutable)
            self.assertTrue(db.fts_ok)
            direct = dict(raw(MIRROR, "SELECT c.name, COUNT(*) FROM embeddings e JOIN segments s ON s.id=e.segment_id "
                                      "JOIN collections c ON c.id=s.collection GROUP BY c.name"))
            self.assertEqual({c.name: c.count for c in db.collections}, direct)
            self.assertEqual(db.total_count, raw(MIRROR, "SELECT COUNT(*) FROM embeddings")[0][0])
            self.assertIn("akashic_records", direct)
            self.assertIn("agent_memory", direct)

            t0 = time.perf_counter()
            page = db.search(limit=50)
            browse_s = time.perf_counter() - t0
            self.assertEqual((page.total, len(page.hits)), (db.total_count, 50))

            docs = [r[0] for r in raw(MIRROR, "SELECT string_value FROM embedding_metadata WHERE key=?", (DOC_KEY,))]
            self.assertEqual(len(docs), db.total_count)
            # words taken from the data itself, so the check keeps working when the content changes
            word = next(w for w in docs[0].split() if len(w.strip(".,;:!?()\"'")) >= 5).strip(".,;:!?()\"'")
            for q in (word, word.upper(), word[:4], "an"):
                t0 = time.perf_counter()
                p = db.search(q, limit=50)
                took = time.perf_counter() - t0
                self.assertEqual(p.total, sum(1 for d in docs if q.casefold() in d.casefold()), q)
                self.assertLess(took, 1.5, q)
            self.assertGreater(db.search(word).total, 0)
            fields = dict(db.fields("akashic_records"))
            self.assertIn("file_name", fields)
            vals, _ = db.field_values("status", "akashic_records")
            top, n = vals[0]
            self.assertEqual(db.search(collection="akashic_records", filters=[Filter("status", top)]).total,
                             raw(MIRROR, "SELECT COUNT(*) FROM embedding_metadata m JOIN embeddings e ON e.id=m.id "
                                         "JOIN segments s ON s.id=e.segment_id JOIN collections c ON c.id=s.collection "
                                         "WHERE c.name='akashic_records' AND m.key='status' AND LOWER(m.string_value)=LOWER(?)",
                                         (top,))[0][0])
            self.assertLess(open_s, 2.0)
            self.assertLess(browse_s, 0.5)
        finally:
            db.close()
        self.assertEqual(snapshot(MIRROR), before, "the database file or its folder changed")


if __name__ == "__main__":
    unittest.main()
