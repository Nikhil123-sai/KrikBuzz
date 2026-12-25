"""SQLite for local development; shared PostgreSQL for cloud deployments."""
import sqlite3
from contextlib import contextmanager
from backend.krikbuzz.core.config import DATA_DIR, DB_PATH, DATABASE_URL, VERCEL

IntegrityError = sqlite3.IntegrityError
if DATABASE_URL:
    import psycopg
    from psycopg_pool import ConnectionPool
    IntegrityError = (sqlite3.IntegrityError, psycopg.IntegrityError)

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

# Both dialects share the same tables and application-level transaction boundaries.
PG_SCHEMA = (SCHEMA.replace("INTEGER PRIMARY KEY AUTOINCREMENT", "BIGSERIAL PRIMARY KEY")
             .replace("user_id INTEGER", "user_id BIGINT")
             .replace("seq INTEGER", "seq BIGINT")
             .replace("created REAL", "created DOUBLE PRECISION"))
_pool = None

class Record(dict):
    """Compatibly expose fields by column name or by positional index."""
    def __getitem__(self, key):
        return tuple(self.values())[key] if isinstance(key, int) else super().__getitem__(key)

def row_factory(cursor):
    names = [c.name for c in cursor.description] if cursor.description else []
    return lambda row: Record(zip(names, row))

class PostgresConnection:
    def __init__(self, conn):
        self.conn = conn

    def execute(self, sql, params=()):
        # The same database transaction lock replaces SQLite's single-writer
        # reservation across independent function instances and workers.
        if sql == "BEGIN IMMEDIATE":
            return self.conn.execute("SELECT pg_advisory_xact_lock(47110831)")
        if sql == "BEGIN":
            return self.conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
        if "json_extract(payload,'$.state.ended')=1" in sql:
            sql = sql.replace("json_extract(payload,'$.state.ended')=1",
                              "(payload::jsonb #>> '{state,ended}') = 'true'")
        return self.conn.execute(sql.replace("?", "%s"), params)

@contextmanager
def connect():
    if DATABASE_URL:
        if _pool is None:
            raise RuntimeError("Database pool was not initialized")
        with _pool.connection() as conn:
            yield PostgresConnection(conn)
        return
    conn = sqlite3.connect(DB_PATH, timeout=5)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA busy_timeout=5000")
    try:
        with conn:
            yield conn
    finally:
        conn.close()

def init_db():
    global _pool
    import secrets
    if VERCEL and not DATABASE_URL:
        raise RuntimeError("Configure DATABASE_URL in Vercel before deploying.")
    if DATABASE_URL:
        if _pool is None:
            _pool = ConnectionPool(DATABASE_URL, min_size=0, max_size=5,
                                   kwargs={"row_factory": row_factory, "connect_timeout": 10},
                                   timeout=12, open=True)
        with connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            for statement in PG_SCHEMA.split(";"):
                if statement.strip():
                    conn.execute(statement)
            conn.execute("INSERT INTO meta(key,value) VALUES('epoch',?) ON CONFLICT(key) DO NOTHING",
                         (secrets.token_hex(16),))
        return
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    with connect() as conn:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.executescript(SCHEMA)
        conn.execute("INSERT INTO meta(key,value) VALUES('epoch',?) ON CONFLICT(key) DO NOTHING",
                     (secrets.token_hex(16),))
        if "voided" not in {r[1] for r in conn.execute("PRAGMA table_info(predictions)")}:
            conn.execute("ALTER TABLE predictions ADD COLUMN voided INTEGER NOT NULL DEFAULT 0")

def close_db():
    global _pool
    if _pool is not None:
        _pool.close()
        _pool = None
