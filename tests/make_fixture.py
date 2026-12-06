"""Builds a small fake Chroma database with the SAME tables as a real one (checked against a real Oracle
chroma.sqlite3). All text here is invented: it is safe to publish in screenshots and tests.

    python tests/make_fixture.py out.sqlite3
"""
from __future__ import annotations

import os
import sqlite3
import sys
import uuid

SCHEMA = """
CREATE TABLE migrations (dir TEXT NOT NULL, version INTEGER NOT NULL, filename TEXT NOT NULL, sql TEXT NOT NULL, hash TEXT NOT NULL, PRIMARY KEY (dir, version));
CREATE TABLE acquire_write (id INTEGER PRIMARY KEY, lock_status INTEGER NOT NULL);
CREATE TABLE collection_metadata (collection_id TEXT REFERENCES collections(id) ON DELETE CASCADE, key TEXT NOT NULL, str_value TEXT, int_value INTEGER, float_value REAL, bool_value INTEGER, PRIMARY KEY (collection_id, key));
CREATE TABLE segment_metadata (segment_id TEXT REFERENCES segments(id) ON DELETE CASCADE, key TEXT NOT NULL, str_value TEXT, int_value INTEGER, float_value REAL, bool_value INTEGER, PRIMARY KEY (segment_id, key));
CREATE TABLE tenants (id TEXT PRIMARY KEY, UNIQUE (id));
CREATE TABLE databases (id TEXT PRIMARY KEY, name TEXT NOT NULL, tenant_id TEXT NOT NULL REFERENCES tenants(id) ON DELETE CASCADE, UNIQUE (tenant_id, name));
CREATE TABLE collections (id TEXT PRIMARY KEY, name TEXT NOT NULL, dimension INTEGER, database_id TEXT NOT NULL REFERENCES databases(id) ON DELETE CASCADE, config_json_str TEXT, schema_str TEXT, UNIQUE (name, database_id));
CREATE TABLE maintenance_log (id INT PRIMARY KEY, timestamp INT NOT NULL, operation TEXT NOT NULL);
CREATE TABLE segments (id TEXT PRIMARY KEY, type TEXT NOT NULL, scope TEXT NOT NULL, collection TEXT REFERENCES collection(id) NOT NULL);
CREATE TABLE embeddings (id INTEGER PRIMARY KEY, segment_id TEXT NOT NULL, embedding_id TEXT NOT NULL, seq_id BLOB NOT NULL, created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP, UNIQUE (segment_id, embedding_id));
CREATE TABLE embedding_metadata (id INTEGER REFERENCES embeddings(id), key TEXT NOT NULL, string_value TEXT, int_value INTEGER, float_value REAL, bool_value INTEGER, PRIMARY KEY (id, key));
CREATE TABLE max_seq_id (segment_id TEXT PRIMARY KEY, seq_id INTEGER);
CREATE VIRTUAL TABLE embedding_fulltext_search USING fts5(string_value, tokenize='trigram');
CREATE TABLE embedding_metadata_array (id INTEGER NOT NULL REFERENCES embeddings(id), key TEXT NOT NULL, string_value TEXT, int_value INTEGER, float_value REAL, bool_value INTEGER);
CREATE TABLE embeddings_queue (seq_id INTEGER PRIMARY KEY, created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP, operation INTEGER NOT NULL, topic TEXT NOT NULL, id TEXT NOT NULL, vector BLOB, encoding TEXT, metadata TEXT);
CREATE TABLE embeddings_queue_config (id INTEGER PRIMARY KEY, config_json_str TEXT);
"""

# --- invented material ------------------------------------------------------------------------------------------
DOCS = [  # (file title, status, form, layer, [paragraphs])
    ("The Lantern Keeper's Almanac", "stable", "essay", "foundation", [
        "The lantern keeper climbs the stair before dusk and trims each wick by hand. Every flame is a small promise to the ships that cannot yet see the shore.",
        "A lantern does not argue with the dark. It simply stays lit, and the dark learns its shape. Keepers write this on the first page of every almanac.",
        "In the almanac's second chapter the tides are listed by moon, and beside each tide a single word: patience, patience, patience, flood.",
        "When the glass is cracked the keeper does not replace the lamp. The crack is oiled and the light is allowed to scatter, which sailors call the Keeper's Lace.",
    ]),
    ("Notes on the River Archive", "seed", "notes", "working", [
        "The river archive holds seven thousand mussel shells, each labelled with the date it was found and the name of whoever found it.",
        "Ælfwyn the archivist insists that the shells be sorted by colour, then by weight, and never by age. Age, she says, is the least interesting thing about a shell.",
        "A visitor asked whether the river minds being catalogued. The archivist answered that the river has been catalogued by better people and is still flowing.",
    ]),
    ("Orchard Ledger, Year of the Late Frost", "growing", "ledger", "record", [
        "Frost took the plum blossom on the ninth of April. The pears held. The old quince, as always, flowered twice and apologised for neither.",
        "Bee hives were moved to the south wall on the twelfth. Honey is expected to be dark and a little bitter, like the spring that made it.",
        "Šárka counted forty-one apples in the cellar crate and thirty-nine in the ledger. The missing two were found in the pockets of the youngest cousin.",
    ]),
    ("A Short Grammar of Weather", "stable", "essay", "foundation", [
        "Weather has verbs but no nouns. It rains, it clears, it hardens, it softens. Nothing in the sky is ever a thing; it is always happening.",
        "The word for fog in the coastal dialect means 'the sea thinking aloud'. The word for thunder means 'the hill clearing its throat'.",
        "To forecast, one listens for the grammar to change: when verbs begin to hurry, rain is near.",
    ]),
    ("Maps That Were Never Used", "draft", "catalogue", "working", [
        "Catalogue entry 14: a chart of a harbour that was never built, drawn in green ink by someone who had clearly never seen water.",
        "Catalogue entry 15: a map of the moon's near side annotated with the names of cats. Provenance unknown. Condition excellent.",
        "Catalogue entry 16: a plan of a house with no doors, titled simply 'Rest'.",
    ]),
    ("The Bell Foundry Proceedings", "stable", "minutes", "record", [
        "Minutes of the foundry meeting. Item one: the great bell will be cast in autumn, when the air is dry and the metal is patient.",
        "Item two: the apprentices requested a quieter bell for the small chapel. The foundry master replied that every bell is quiet until it is struck.",
        "Item three: a vote on whether to name the new bell. Carried by seven to six. The bell was named Wren, after the smallest voice in the room.",
    ]),
    ("Seed Library Handbook", "seed", "guide", "working", [
        "To lend a seed, write the borrower's name on the envelope and the date on the flap. Return the seed, or its grandchildren, by the next frost.",
        "Beans are the friendliest beginners. Squash is more ambitious. Lettuce wants to be forgotten in a corner and will reward you for it.",
        "Always label the envelope with the soil it prefers. A seed that moves house deserves to know what it is moving into.",
    ]),
    ("Evening Songs of the Salt Road", "stable", "poetry", "foundation", [
        "Walk the salt road slow, the grey road slow, the wheels remember what the horses forget.",
        "At the crossing of three winds the pedlar sets down her pack and sings to the one that listens longest.",
        "Salt is only the sea saving itself for later.",
    ]),
    ("A Plan of the Woven House", "draft", "diagram", "appendix", [
        "The house is drawn as a lattice so the rooms keep their places on the page:",
        ("    +--------+     +--------+\n"
         "    |  Gate  |---->| Hearth |\n"
         "    +--------+     +--------+\n"
         "         |              |\n"
         "         v              v\n"
         "    +--------+     +--------+\n"
         "    |  Well  |---->|  Loft  |\n"
         "    +--------+     +--------+"),
        "Walk the paths in that order and the rooms stay aligned, even when the type is small.",
    ]),
]

MEMORY = [  # (class, source, kind, content)
    ("PREFERENCE", "assistant:alpha", "note", "Prefers answers short and plain, with the result first and the reasoning after."),
    ("PREFERENCE", "assistant:alpha", "note", "Likes the lantern theme for sample data and screenshots."),
    ("STANDING_DIRECTIVE", "assistant:beta", "rule", "Always show file sizes in megabytes, rounded to one decimal place."),
    ("STANDING_DIRECTIVE", "assistant:beta", "rule", "Never overwrite an earlier release; make a new versioned folder instead."),
    ("FACT", "assistant:gamma", "fact", "The river archive was reorganised on the third of March; the shell index was rebuilt that evening."),
    ("FACT", "assistant:gamma", "fact", "The bell named Wren is stored in the east chapel and rung only on feast days."),
    ("FACT", "assistant:alpha", "fact", "Orchard frost dates for the last five years are kept in the ledger, not in the almanac."),
    ("EVENT", "assistant:beta", "event", "On the 12th the hives were moved to the south wall and the entrance was narrowed against wasps."),
    ("EVENT", "assistant:alpha", "event", "A visitor from the coast asked about the grammar of weather and was given the short essay."),
    ("OBSERVATION", "assistant:gamma", "observation", "The seed library is busiest the week after the first warm day. Beans go first."),
    ("OBSERVATION", "assistant:beta", "observation", "Napištu-style names with a háček or an Æ sort correctly when the search ignores capitals."),
]


def build(path: str) -> dict:
    """Create the fixture at `path` (overwrites). Returns the facts the tests check against."""
    if os.path.exists(path):
        os.remove(path)
    con = sqlite3.connect(path)
    con.executescript(SCHEMA)
    tenant, dbid = "default_tenant", str(uuid.UUID(int=1))
    con.execute("INSERT INTO tenants VALUES (?)", (tenant,))
    con.execute("INSERT INTO databases VALUES (?,?,?)", (dbid, "default_database", tenant))
    coll = {"akashic_records": str(uuid.UUID(int=11)), "agent_memory": str(uuid.UUID(int=12))}
    seg_meta = {}
    for name, cid in coll.items():
        con.execute("INSERT INTO collections (id,name,dimension,database_id,config_json_str,schema_str) VALUES (?,?,?,?,?,?)",
                    (cid, name, 384, dbid, "{}", "{}"))
        sv, sm = str(uuid.uuid4()), str(uuid.uuid4())
        con.execute("INSERT INTO segments VALUES (?,?,?,?)", (sv, "urn:chroma:segment/vector/hnsw-local-persisted", "VECTOR", cid))
        con.execute("INSERT INTO segments VALUES (?,?,?,?)", (sm, "urn:chroma:segment/metadata/sqlite", "METADATA", cid))
        seg_meta[name] = sm

    rid = [0]

    def add(seg, emb_id, doc, meta):
        rid[0] += 1
        i = rid[0]
        con.execute("INSERT INTO embeddings (id,segment_id,embedding_id,seq_id) VALUES (?,?,?,?)", (i, seg, emb_id, b"\x00" * 8 + bytes([i % 256])))
        con.execute("INSERT INTO embedding_metadata (id,key,string_value) VALUES (?,?,?)", (i, "chroma:document", doc))
        for k, v in meta.items():
            if isinstance(v, bool):
                con.execute("INSERT INTO embedding_metadata (id,key,bool_value) VALUES (?,?,?)", (i, k, int(v)))
            elif isinstance(v, int):
                con.execute("INSERT INTO embedding_metadata (id,key,int_value) VALUES (?,?,?)", (i, k, v))
            elif isinstance(v, float):
                con.execute("INSERT INTO embedding_metadata (id,key,float_value) VALUES (?,?,?)", (i, k, v))
            elif v is not None:
                con.execute("INSERT INTO embedding_metadata (id,key,string_value) VALUES (?,?,?)", (i, k, v))
        con.execute("INSERT INTO embedding_fulltext_search (rowid, string_value) VALUES (?,?)", (i, doc))

    n_ak = 0
    for fi, (title, status, form, layer, paras) in enumerate(DOCS):
        fname = title.lower().replace(" ", "_").replace("'", "").replace(",", "") + ".md"
        for ci, para in enumerate(paras):
            n_ak += 1
            add(seg_meta["akashic_records"], f"ak-{fi:02d}-{ci:02d}", para, {
                "title": title, "file_name": fname, "file_path": f"Library\\{layer}\\{fname}",
                "source_path": f"Library/{layer}/{fname}", "chunk_index": str(ci), "total_chunks": str(len(paras)),
                "status": status, "form": form, "layer": layer, "tags": f"{form}, {layer}",
                "summary": f"Invented sample text number {fi + 1}.", "weave_id": f"SAMPLE-{fi + 1:04d}",
                "word_count": str(len(para.split())), "priority": (fi % 3) + 1,
            })
    n_mem = 0
    for mi, (klass, source, kind, content) in enumerate(MEMORY):
        n_mem += 1
        add(seg_meta["agent_memory"], f"mem-{mi:03d}", content, {
            "class": klass, "source": source, "kind": kind, "content": content, "profile": "sample",
            "origin_file": f"notes/{kind}s.md", "added_at": f"2026-0{1 + mi % 9}-{10 + mi:02d}T09:30:00",
            "session_id": f"s{mi % 4}", "truncated": mi % 5 == 0,
        })
    con.commit()
    con.close()
    return {"akashic_records": n_ak, "agent_memory": n_mem, "total": n_ak + n_mem}


if __name__ == "__main__":
    out = sys.argv[1] if len(sys.argv) > 1 else "fixture.sqlite3"
    print(build(out))
