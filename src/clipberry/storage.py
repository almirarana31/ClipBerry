import json
import sqlite3
import time
import uuid
from datetime import datetime, timezone

from .domain import DEFAULTS, TEXT_LIMIT, digest, sensitive

FIELDS = ("id", "type", "text", "image_blob", "sha256", "title", "created_at",
          "last_used_at", "copy_count", "pinned", "is_snippet", "collection_id", "language")


def now():
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


class Storage:
    def __init__(self, path):
        self.db = sqlite3.connect(path, timeout=0.25)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys=ON")
        version = self.db.execute("PRAGMA user_version").fetchone()[0]
        if version not in (0, 1):
            self.db.close()
            raise ValueError("Unsupported database version")
        self.db.executescript("""
            BEGIN;
            CREATE TABLE IF NOT EXISTS collections(id TEXT PRIMARY KEY,name TEXT NOT NULL COLLATE NOCASE UNIQUE,
                color TEXT NOT NULL,created_at TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS clips(id TEXT PRIMARY KEY,type TEXT NOT NULL,text TEXT,image_blob BLOB,
                sha256 TEXT NOT NULL,title TEXT NOT NULL DEFAULT '',created_at TEXT NOT NULL,last_used_at TEXT NOT NULL,
                copy_count INTEGER NOT NULL DEFAULT 1,pinned INTEGER NOT NULL DEFAULT 0,
                is_snippet INTEGER NOT NULL DEFAULT 0,collection_id TEXT REFERENCES collections(id) ON DELETE SET NULL,
                language TEXT NOT NULL DEFAULT '');
            CREATE TABLE IF NOT EXISTS tags(id INTEGER PRIMARY KEY,name TEXT NOT NULL COLLATE NOCASE UNIQUE);
            CREATE TABLE IF NOT EXISTS clip_tags(clip_id TEXT REFERENCES clips(id) ON DELETE CASCADE,
                tag_id INTEGER REFERENCES tags(id) ON DELETE CASCADE,PRIMARY KEY(clip_id,tag_id));
            CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY,value TEXT NOT NULL);
            CREATE UNIQUE INDEX IF NOT EXISTS captured_hash ON clips(type,sha256) WHERE is_snippet=0;
            CREATE INDEX IF NOT EXISTS clips_recent ON clips(last_used_at DESC);
            CREATE INDEX IF NOT EXISTS clips_collection ON clips(collection_id);
            CREATE INDEX IF NOT EXISTS clips_pin ON clips(pinned);
            CREATE INDEX IF NOT EXISTS clips_type ON clips(type);
            PRAGMA user_version=1;
            COMMIT;
        """)

        self.db.create_function("fold", 1, lambda s: (s or "").casefold(), deterministic=True)
        self.db.create_function("looks_sensitive", 1, lambda s: int(bool(s and sensitive(s))), deterministic=True)
        self.fts = self.configure_search()

    def configure_search(self):
        try:
            available = self.db.execute(
                "SELECT 1 FROM sqlite_master WHERE name='clip_search'").fetchone()
            self.db.executescript("""
                BEGIN;
                CREATE VIRTUAL TABLE IF NOT EXISTS clip_search USING fts5(
                    text,title,tokenize='trigram case_sensitive 1',content='',contentless_delete=1);
                CREATE TRIGGER IF NOT EXISTS search_add AFTER INSERT ON clips BEGIN
                    INSERT INTO clip_search(rowid,text,title) VALUES(new.rowid,fold(new.text),fold(new.title));
                END;
                CREATE TRIGGER IF NOT EXISTS search_delete AFTER DELETE ON clips BEGIN
                    DELETE FROM clip_search WHERE rowid=old.rowid;
                END;
                CREATE TRIGGER IF NOT EXISTS search_update AFTER UPDATE OF text,title ON clips
                WHEN old.text IS NOT new.text OR old.title IS NOT new.title BEGIN
                    DELETE FROM clip_search WHERE rowid=old.rowid;
                    INSERT INTO clip_search(rowid,text,title) VALUES(new.rowid,fold(new.text),fold(new.title));
                END;
            """)
            if not available:
                self.db.execute("INSERT INTO clip_search(rowid,text,title) SELECT rowid,fold(text),fold(title) FROM clips")
            self.db.commit()
            return True
        except sqlite3.OperationalError as error:
            self.db.rollback()
            if not any(s in str(error) for s in ("no such module: fts5", "unknown tokenizer", "unrecognized option")):
                raise
            return False

    def settings(self):
        return DEFAULTS | {r["key"]: json.loads(r["value"]) for r in self.db.execute("SELECT * FROM settings")}

    def save_settings(self, settings):
        with self.db:
            self.db.executemany("INSERT OR REPLACE INTO settings VALUES(?,?)",
                                [(k, json.dumps(v)) for k, v in settings.items()])
            return self.prune(settings)

    def prune(self, settings):
        where = "pinned=0 AND is_snippet=0"
        cutoff = datetime.fromtimestamp(time.time() - settings["days"] * 86400, timezone.utc).isoformat()
        self.db.execute(f"DELETE FROM clips WHERE {where} AND last_used_at<?", (cutoff,))
        self.db.execute(f"""DELETE FROM clips WHERE id IN
            (SELECT id FROM clips WHERE {where} ORDER BY last_used_at DESC,id LIMIT -1 OFFSET ?)""",
                        (settings["count"],))
        size = "coalesce(length(CAST(text AS BLOB)),length(image_blob),0)"
        budget = settings["mib"] * 1024**2
        total = self.db.execute(f"SELECT coalesce(sum({size}),0) FROM clips").fetchone()[0]
        if total > budget:
            remove = []
            for row in self.db.execute(f"SELECT id,{size} FROM clips WHERE {where} ORDER BY last_used_at,id"):
                remove.append((row[0],))
                total -= row[1]
                if total <= budget:
                    break
            self.db.executemany("DELETE FROM clips WHERE id=?", remove)
        return total <= budget

    def add(self, kind, payload, *, snippet=False, title="", tags=(), collection=None,
            language="", replace=None, checksum=None):
        timestamp = now()
        values = (payload, None) if isinstance(payload, str) else (None, payload)
        checksum = checksum or digest(kind, payload)
        if replace:
            changed = self.db.execute("""UPDATE clips SET type=?,text=?,image_blob=?,sha256=?,title=?,
                collection_id=?,language=?,last_used_at=? WHERE id=? AND is_snippet=1""",
                (kind, *values, checksum, title, collection, language, timestamp, replace))
            if not changed.rowcount:
                raise ValueError("Only existing snippets can be replaced")
            clip_id = replace
        else:
            clip_id = str(uuid.uuid4())
            row = self.db.execute("""INSERT INTO clips
                (id,type,text,image_blob,sha256,title,created_at,last_used_at,is_snippet,collection_id,language)
                VALUES(?,?,?,?,?,?,?,?,?,?,?)
                ON CONFLICT(type,sha256) WHERE is_snippet=0 DO UPDATE SET
                last_used_at=excluded.last_used_at,copy_count=clips.copy_count+1 RETURNING id""",
                (clip_id, kind, *values, checksum, title, timestamp, timestamp, int(snippet), collection, language))
            clip_id = row.fetchone()[0]
        if snippet:
            self.set_tags(clip_id, tags)
        return clip_id

    def snippet(self, kind, text, **metadata):
        if not text or len(text.encode("utf-8")) > TEXT_LIMIT:
            raise ValueError("Invalid text length")
        with self.db:
            return self.add(kind, text, snippet=True, **metadata)

    def set_tags(self, clip_id, tags):
        self.db.execute("DELETE FROM clip_tags WHERE clip_id=?", (clip_id,))
        for name in tags:
            self.db.execute("INSERT OR IGNORE INTO tags(name) VALUES(?)", (name,))
            self.db.execute("""INSERT OR IGNORE INTO clip_tags SELECT ?,id FROM tags WHERE name=?""",
                            (clip_id, name))

    def metadata(self, clip_id, title, collection, language, tags):
        with self.db:
            self.db.execute("UPDATE clips SET title=?,collection_id=?,language=? WHERE id=?",
                            (title, collection, language, clip_id))
            self.set_tags(clip_id, tags)

    def get(self, clip_id):
        row = self.db.execute("SELECT * FROM clips WHERE id=?", (clip_id,)).fetchone()
        if row is None:
            return None
        result = dict(row)
        result["tags"] = [r[0] for r in self.db.execute(
            "SELECT name FROM tags JOIN clip_tags ON tags.id=tag_id WHERE clip_id=? ORDER BY name", (clip_id,))]
        return result

    def search(self, query="", kind=None, section="History", collection=None, since=None, by_name=False):
        conditions, args = [], []
        if query:
            folded = query.casefold()
            if self.fts and len(folded) >= 3 and "\0" not in folded:
                clip_match = "c.rowid IN (SELECT rowid FROM clip_search WHERE clip_search MATCH ?) OR (instr(c.text,char(0)) AND instr(fold(c.text),?))"
                args.extend(['"' + folded.replace('"', '""') + '"', folded])
            else:
                clip_match = "instr(fold(c.text),?) OR instr(fold(c.title),?)"
                args.extend([folded, folded])
            conditions.append(f"""({clip_match} OR instr(fold(k.name),?) OR
                EXISTS (SELECT 1 FROM clip_tags ct JOIN tags t ON t.id=ct.tag_id
                WHERE ct.clip_id=c.id AND instr(fold(t.name),?)))""")
            args.extend([folded, folded])
        if kind in ("text", "link", "image", "code"):
            conditions.append("c.type=?")
            args.append(kind)
        if kind == "pinned" or section == "Pinned":
            conditions.append("c.pinned=1")
        if section == "Snippets":
            conditions.append("c.is_snippet=1")
        if collection:
            conditions.append("c.collection_id=?")
            args.append(collection)
        if since:
            conditions.append("c.last_used_at>=?")
            args.append(since)
        where = " AND ".join(conditions) or "1"
        order = "coalesce(nullif(c.title,''),substr(c.text,1,300),'Clipboard image') COLLATE NOCASE" if by_name else "c.last_used_at DESC"
        return [dict(row) for row in self.db.execute(f"""SELECT c.id,c.type,c.title,c.pinned,c.is_snippet,
            c.last_used_at,substr(c.text,1,300) AS text,k.name AS collection,looks_sensitive(c.text) AS masked
            FROM clips c LEFT JOIN collections k ON k.id=c.collection_id WHERE {where} ORDER BY {order},c.id""", args)]

    def collections(self):
        return [dict(r) for r in self.db.execute("SELECT * FROM collections ORDER BY name COLLATE NOCASE")]

    def collection(self, name, color, key=None):
        with self.db:
            if any(row['id'] != key and row['name'].casefold() == name.casefold() for row in self.collections()):
                raise ValueError('Collection name already exists')
            if key:
                self.db.execute("UPDATE collections SET name=?,color=? WHERE id=?", (name, color, key))
            else:
                self.db.execute("INSERT INTO collections VALUES(?,?,?,?)", (str(uuid.uuid4()), name, color, now()))

    def change(self, action, key=None):
        commands = {
            "pin": "UPDATE clips SET pinned=1-pinned WHERE id=?",
            "delete": "DELETE FROM clips WHERE id=?",
            "remove_collection": "DELETE FROM collections WHERE id=?",
            "clear": "DELETE FROM clips WHERE pinned=0 AND is_snippet=0",
            "clear_all": "DELETE FROM clips",
        }
        with self.db:
            self.db.execute(commands[action], () if key is None else (key,))

    def copied(self, key):
        with self.db:
            self.db.execute("UPDATE clips SET last_used_at=?,copy_count=copy_count+1 WHERE id=?", (now(), key))

