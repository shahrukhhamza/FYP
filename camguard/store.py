"""Optional Postgres storage (Supabase). Off unless DATABASE_URL is set; then accounts, settings, incidents, cases,
guards, playbooks and the evidence log live in the database instead of files in data/, so a host with no disk survives restarts.
Photos and clip frames still live in data/snaps and data/clips (mount a volume there)."""
import os, threading, time

URL = os.environ.get("DATABASE_URL", "").strip()
enabled = bool(URL)
_lock = threading.RLock(); _conn = None


class Rows:
    def __init__(self, rows, lastrowid=None): self.rows, self.lastrowid = rows, lastrowid
    def fetchone(self): return self.rows[0] if self.rows else None
    def fetchall(self): return self.rows
    def __iter__(self): return iter(self.rows)


def _connect():
    global _conn
    import psycopg
    _conn = psycopg.connect(URL, autocommit=True, connect_timeout=15, prepare_threshold=None)   # prepare_threshold=None: works behind Supabase's pooler
    return _conn


def run(sql, params=()):
    """Run one statement, reconnecting once if the connection went away. Returns Rows."""
    with _lock:
        for attempt in (1, 2):
            try:
                c = _conn if _conn is not None and not _conn.closed else _connect()
                cur = c.execute(sql, params)
                rows = cur.fetchall() if cur.description else []
                return Rows(rows)
            except Exception as e:
                import psycopg
                if attempt == 1 and isinstance(e, (psycopg.OperationalError, psycopg.InterfaceError)):
                    try: _conn.close()
                    except Exception: pass
                    continue
                raise


def init():
    if not enabled: return
    run("CREATE TABLE IF NOT EXISTS kv(key TEXT PRIMARY KEY, value JSONB NOT NULL, updated DOUBLE PRECISION)")
    run("CREATE TABLE IF NOT EXISTS vault(seq BIGSERIAL PRIMARY KEY, line TEXT NOT NULL)")
    run("""CREATE TABLE IF NOT EXISTS users(id SERIAL PRIMARY KEY, username TEXT UNIQUE, full_name TEXT, role TEXT,
        salt BYTEA, pw BYTEA, active INTEGER DEFAULT 1, fails INTEGER DEFAULT 0, locked_until DOUBLE PRECISION DEFAULT 0,
        created DOUBLE PRECISION, last_login DOUBLE PRECISION)""")
    try: run("ALTER TABLE kv ENABLE ROW LEVEL SECURITY"); run("ALTER TABLE vault ENABLE ROW LEVEL SECURITY"); run("ALTER TABLE users ENABLE ROW LEVEL SECURITY")
    except Exception: pass     # the app connects as the table owner and bypasses RLS; this keeps the public Supabase API out of these tables


def kv_get(key, default=None):
    r = run("SELECT value FROM kv WHERE key=%s", (key,)).fetchone()
    return r[0] if r else default


def kv_set(key, obj):
    from psycopg.types.json import Jsonb
    run("INSERT INTO kv(key,value,updated) VALUES(%s,%s,%s) ON CONFLICT(key) DO UPDATE SET value=EXCLUDED.value, updated=EXCLUDED.updated", (key, Jsonb(obj), time.time()))


def vault_append(line): run("INSERT INTO vault(line) VALUES(%s)", (line,))
def vault_lines(): return [r[0] for r in run("SELECT line FROM vault ORDER BY seq").fetchall()]
def vault_tail():
    r = run("SELECT line FROM vault ORDER BY seq DESC LIMIT 1").fetchone()
    return r[0] if r else None


class PgUsers:
    """Same small interface the account code uses on its sqlite connection."""
    def execute(self, sql, params=()):
        sql = sql.replace("?", "%s"); ins = sql.lstrip().upper().startswith("INSERT INTO USERS")
        if ins: sql += " RETURNING id"
        rows = run(sql, tuple(params)).rows
        return Rows(rows, rows[0][0] if ins and rows else None)
    def commit(self): pass
