from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sqlite3
import sys
import uuid
import base64


def now():
    return datetime.now(timezone.utc).isoformat()


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


PRIVATE = {"ai_cache", "applications", "documents", "facts", "mail", "sources"}


def encode(kind, item):
    data = json.dumps(item, ensure_ascii=False)
    if sys.platform != "win32" or kind not in PRIVATE:
        return data
    import win32crypt
    encrypted = win32crypt.CryptProtectData(data.encode("utf-8"), "Orbit", None, None, None, 1)
    return "dpapi:" + base64.b64encode(encrypted).decode("ascii")


def decode(data):
    if data.startswith("dpapi:"):
        import win32crypt
        encrypted = base64.b64decode(data.removeprefix("dpapi:"))
        return json.loads(win32crypt.CryptUnprotectData(encrypted, None, None, None, 1)[1])
    return json.loads(data)


class Store:
    def __init__(self, home: Path):
        self.home = home.resolve()
        self.home.mkdir(parents=True, exist_ok=True)
        with self.transaction() as db:
            db.executescript("""
            CREATE TABLE IF NOT EXISTS objects (
                kind TEXT, id TEXT, body TEXT NOT NULL, PRIMARY KEY (kind,id)
            );
            CREATE TABLE IF NOT EXISTS events (
                id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT, category TEXT, reference TEXT
            );
            PRAGMA user_version=1;
            """)
        with sqlite3.connect(self.home / "orbit.sqlite3") as db:
            db.execute("PRAGMA journal_mode=WAL")

    @contextmanager
    def transaction(self):
        db = sqlite3.connect(self.home / "orbit.sqlite3", timeout=10)
        try:
            db.execute("BEGIN IMMEDIATE")
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()

    @staticmethod
    def read(db, kind, key):
        row = db.execute("SELECT body FROM objects WHERE kind=? AND id=?", (kind, key)).fetchone()
        return decode(row[0]) if row else None

    @staticmethod
    def save(db, kind, item):
        db.execute("INSERT OR REPLACE INTO objects VALUES (?,?,?)",
                   (kind, item["id"], encode(kind, item)))

    @staticmethod
    def event(db, category, reference=""):
        db.execute("INSERT INTO events(at,category,reference) VALUES (?,?,?)", (now(), category, reference))

    def get(self, kind, key):
        with self.transaction() as db:
            return self.read(db, kind, key)

    def all(self, kind):
        with self.transaction() as db:
            return [decode(row[0]) for row in db.execute(
                "SELECT body FROM objects WHERE kind=? ORDER BY rowid DESC", (kind,))]

    def put(self, kind, item):
        item = {"id": uuid.uuid4().hex, **item}
        with self.transaction() as db:
            self.save(db, kind, item)
            self.event(db, kind, item["id"])
        return item

    def events(self, after=0):
        with self.transaction() as db:
            db.row_factory = sqlite3.Row
            return [dict(row) for row in db.execute(
                "SELECT * FROM events WHERE id>? ORDER BY id LIMIT 200", (after,))]
