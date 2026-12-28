"""SQLite persistence for the experimental Microcoin header chain and peer table."""
import json
import sqlite3
from pathlib import Path


class NodeStorage:
    def __init__(self, path="microcoin-node.sqlite3"):
        self.path = str(Path(path))
        self.db = sqlite3.connect(self.path, check_same_thread=False)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=NORMAL")
        self.db.execute("""CREATE TABLE IF NOT EXISTS headers (
            height INTEGER PRIMARY KEY, hash TEXT NOT NULL UNIQUE, header_json TEXT NOT NULL
        )""")
        self.db.execute("""CREATE TABLE IF NOT EXISTS peers (
            url TEXT PRIMARY KEY, last_seen INTEGER NOT NULL DEFAULT 0
        )""")
        self.db.commit()

    def load_headers(self):
        rows = self.db.execute("SELECT header_json FROM headers ORDER BY height").fetchall()
        return [json.loads(row[0]) for row in rows]

    def save_headers(self, chain):
        with self.db:
            self.db.execute("DELETE FROM headers")
            self.db.executemany(
                "INSERT INTO headers(height, hash, header_json) VALUES (?, ?, ?)",
                [(h["height"], chain.hashes[i], json.dumps(h, sort_keys=True))
                 for i, h in enumerate(chain.headers)]
            )

    def load_peers(self):
        return [row[0] for row in self.db.execute("SELECT url FROM peers ORDER BY url")]

    def add_peer(self, url, now):
        with self.db:
            self.db.execute(
                "INSERT INTO peers(url, last_seen) VALUES (?, ?) "
                "ON CONFLICT(url) DO UPDATE SET last_seen=excluded.last_seen",
                (url, now)
            )

    def close(self):
        self.db.close()
