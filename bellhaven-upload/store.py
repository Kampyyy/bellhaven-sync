"""Remembers proposals and decisions in a local SQLite file."""
import json
import sqlite3
from datetime import datetime

from config import DB_PATH


def now():
    return datetime.now().strftime("%Y-%m-%d %H:%M")


class Store:
    def __init__(self, path=DB_PATH):
        self.folder = path.parent
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path)
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS proposals(
                key TEXT PRIMARY KEY, body TEXT, status TEXT, first_seen TEXT,
                decided_at TEXT, new_id TEXT, message TEXT);
            CREATE TABLE IF NOT EXISTS runs(id INTEGER PRIMARY KEY, at TEXT, body TEXT);""")

    def sync(self, proposals):
        """Adds new proposals and drops undecided ones that no longer apply. Decisions are never touched."""
        keys = {p["key"] for p in proposals}
        for r in self.db.execute("SELECT key FROM proposals WHERE status='pending'").fetchall():
            if r["key"] not in keys:
                self.db.execute("DELETE FROM proposals WHERE key=?", (r["key"],))
        added = 0
        for p in proposals:
            body = json.dumps(p)
            added += self.db.execute("INSERT OR IGNORE INTO proposals(key,body,status,first_seen) VALUES(?,?,'pending',?)",
                                     (p["key"], body, now())).rowcount
            self.db.execute("UPDATE proposals SET body=? WHERE key=? AND status='pending'", (body, p["key"]))
        self.db.commit()
        return added

    def save_run(self, body):
        self.db.execute("INSERT INTO runs(at,body) VALUES(?,?)", (now(), json.dumps(body)))
        self.db.commit()

    def last_run(self):
        r = self.db.execute("SELECT * FROM runs ORDER BY id DESC LIMIT 1").fetchone()
        return {"at": r["at"], **json.loads(r["body"])} if r else None

    def list(self, *statuses):
        q = f"SELECT * FROM proposals WHERE status IN ({','.join('?' * len(statuses))}) ORDER BY rowid"
        return [self._row(r) for r in self.db.execute(q, statuses)]

    def get(self, key):
        r = self.db.execute("SELECT * FROM proposals WHERE key=?", (key,)).fetchone()
        return self._row(r) if r else None

    @staticmethod
    def _row(r):
        return {**json.loads(r["body"]), **{k: r[k] for k in ("status", "first_seen", "decided_at", "new_id", "message")}}

    def set(self, key, **values):
        cols = ",".join(f"{k}=?" for k in values)
        self.db.execute(f"UPDATE proposals SET {cols} WHERE key=?", (*values.values(), key))
        self.db.commit()
