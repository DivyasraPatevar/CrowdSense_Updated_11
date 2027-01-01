"""Thin thread-safe SQLite wrapper (one short-lived connection per operation)."""
import sqlite3
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

SCHEMA = Path(__file__).with_name("schema.sql")
TIME_FORMAT = "%Y-%m-%d %H:%M:%S"


def now_str(when=None):
    return (when or datetime.now()).strftime(TIME_FORMAT)


class Database:
    def __init__(self, path):
        self.path = str(path)

    @contextmanager
    def connect(self):
        conn = sqlite3.connect(self.path, timeout=15)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        try:
            with conn:  # commit or roll back
                yield conn
        finally:
            conn.close()

    def query(self, sql, args=()):
        with self.connect() as conn:
            return [dict(r) for r in conn.execute(sql, args)]

    def one(self, sql, args=()):
        rows = self.query(sql, args)
        return rows[0] if rows else None

    def execute(self, sql, args=()):
        with self.connect() as conn:
            return conn.execute(sql, args).lastrowid

    def executemany(self, sql, rows):
        with self.connect() as conn:
            conn.executemany(sql, rows)

    def initialise(self, config):
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as conn:
            conn.execute("PRAGMA journal_mode = WAL")
            conn.executescript(SCHEMA.read_text(encoding="utf-8"))
            for key, value in config["DEFAULT_SETTINGS"].items():
                conn.execute("INSERT OR IGNORE INTO settings VALUES (?, ?)", (key, value))
            if not conn.execute("SELECT 1 FROM locations").fetchone():
                for index, name in enumerate(config["LOCATIONS"]):
                    loc = conn.execute("INSERT INTO locations (name) VALUES (?)", (name,)).lastrowid
                    scale = 1.0 if index == 0 else 0.7
                    for zone, capacity, popularity in config["ZONES"]:
                        conn.execute(
                            "INSERT INTO zones (location_id, name, capacity, popularity) VALUES (?,?,?,?)",
                            (loc, zone, int(capacity * scale), popularity))
