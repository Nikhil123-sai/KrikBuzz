"""Short, transactional writes. A single SQLite WAL database is the source of truth."""
import sqlite3
from backend.krikbuzz.core.config import DATA_DIR, DB_PATH

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
 id INTEGER PRIMARY KEY AUTOINCREMENT, email TEXT UNIQUE NOT NULL,
 name TEXT NOT NULL, password_hash TEXT NOT NULL,
 role TEXT NOT NULL CHECK(role IN ('fan','admin')) DEFAULT 'fan'
);
CREATE TABLE IF NOT EXISTS balls (
 match_id TEXT NOT NULL, seq INTEGER NOT NULL, innings INTEGER NOT NULL,
 over INTEGER NOT NULL, payload TEXT NOT NULL, PRIMARY KEY(match_id,seq)
);
CREATE TABLE IF NOT EXISTS predictions (
 match_id TEXT NOT NULL, user_id INTEGER NOT NULL REFERENCES users(id),
 innings INTEGER NOT NULL, over INTEGER NOT NULL, bucket TEXT NOT NULL
 CHECK(bucket IN ('0-5','6-10','11+')), points INTEGER, voided INTEGER NOT NULL DEFAULT 0,
 PRIMARY KEY(match_id,user_id,innings,over)
);
CREATE TABLE IF NOT EXISTS chat (
 id INTEGER PRIMARY KEY AUTOINCREMENT, match_id TEXT NOT NULL,
 user_id INTEGER NOT NULL REFERENCES users(id), text TEXT NOT NULL, created REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS events (
 id INTEGER PRIMARY KEY AUTOINCREMENT, payload TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS request_limits (
 scope TEXT NOT NULL, subject TEXT NOT NULL, created REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS request_limit_scope ON request_limits(scope,subject,created);
CREATE INDEX IF NOT EXISTS request_limit_time ON request_limits(created);
CREATE TABLE IF NOT EXISTS innings_highlights (
 innings INTEGER PRIMARY KEY, payload TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS push_subscriptions (
 endpoint TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id), payload TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS chat_rate ON chat(user_id,created);
CREATE INDEX IF NOT EXISTS chat_match ON chat(match_id,id);
"""

def connect():
    conn = sqlite3.connect(DB_PATH, timeout=5)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA busy_timeout=5000")
    return conn

def init_db():
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    with connect() as conn:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.executescript(SCHEMA)
        import secrets
        conn.execute("INSERT OR IGNORE INTO meta(key,value) VALUES('epoch',?)",(secrets.token_hex(16),))
        if "voided" not in {r[1] for r in conn.execute("PRAGMA table_info(predictions)")}:
            conn.execute("ALTER TABLE predictions ADD COLUMN voided INTEGER NOT NULL DEFAULT 0")
