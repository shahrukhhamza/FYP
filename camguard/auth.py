"""Users, roles, strong-password policy and signed sessions (standard library only)."""
import hashlib, hmac, json, os, re, secrets, sqlite3, threading, time, base64
from . import store

ROLES = {   # three roles only: the person who runs the system, the people who watch it, and the guards who respond
    "admin":    {"label": "Administrator", "perms": {"view", "cameras", "check", "decide", "dispatch", "audit", "settings", "users", "playbooks", "staff"}},
    "operator": {"label": "Control-room operator", "perms": {"view", "cameras", "check", "decide", "dispatch", "audit"}},
    "guard":    {"label": "Security guard (phone app)", "perms": {"respond"}},
}
OLD_ROLES = {"supervisor": "operator", "auditor": "operator"}   # accounts made before the roles were merged
COMMON = {"password", "passw0rd", "qwerty", "letmein", "admin", "welcome", "camguard", "iloveyou", "123456", "12345678", "123456789", "abc123", "pakistan", "cust"}
SESSION_HOURS = 12; MAX_FAILS = 5; LOCK_SECONDS = 300; HARD_FAILS = 50      # many devices guessing one account together still lock it


def password_problems(pw, username=""):
    p = []
    if len(pw) < 12: p.append("at least 12 characters")
    if not re.search(r"[a-z]", pw): p.append("a lowercase letter")
    if not re.search(r"[A-Z]", pw): p.append("an uppercase letter")
    if not re.search(r"\d", pw): p.append("a number")
    if not re.search(r"[^A-Za-z0-9]", pw): p.append("a symbol (! @ # $ ...)")
    low = pw.lower()
    if any(c in low for c in COMMON): p.append("must not contain a common word like 'password' or 'qwerty'")
    if username and len(username) >= 3 and username.lower() in low: p.append("must not contain the username")
    if re.search(r"(.)\1{3,}", pw): p.append("no character repeated 4 times in a row")
    return p


def _hash(pw, salt):
    # PBKDF2-HMAC-SHA256 works on every Python (macOS system Python has no hashlib.scrypt); 600k rounds is the OWASP minimum
    return hashlib.pbkdf2_hmac("sha256", pw.encode(), salt, 600_000, 32)


class _Locked:
    """One SQLite connection shared by many request threads. Without a lock, two requests at the same moment can
    fail inside sqlite3 and a signed-in user is wrongly treated as signed out."""
    def __init__(self, db): self._db, self._lock = db, threading.RLock()

    def execute(self, *a):
        with self._lock:
            cur = self._db.execute(*a)
            return _Rows(cur.fetchall(), cur.lastrowid)

    def commit(self):
        with self._lock: self._db.commit()


class _Rows:
    def __init__(self, rows, lastrowid): self.rows, self.lastrowid = rows, lastrowid
    def fetchone(self): return self.rows[0] if self.rows else None
    def fetchall(self): return self.rows
    def __iter__(self): return iter(self.rows)


class Auth:
    def __init__(self, data_dir):
        self.tries = {}
        os.makedirs(data_dir, exist_ok=True)
        if store.enabled:
            store.init(); self.db = store.PgUsers(); self.IntegrityError = __import__("psycopg").errors.UniqueViolation
            k = os.environ.get("SECRET_KEY", "").strip()
            if k: self.key = hashlib.sha256(k.encode()).digest()
            else:
                v = store.kv_get("secret.key")
                if not v: v = {"k": base64.b64encode(secrets.token_bytes(32)).decode()}; store.kv_set("secret.key", v)
                self.key = base64.b64decode(v["k"])
            return
        self.IntegrityError = sqlite3.IntegrityError
        self.db = _Locked(sqlite3.connect(f"{data_dir}/users.db", check_same_thread=False))
        self.db.execute("""CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, username TEXT UNIQUE, full_name TEXT, role TEXT,
            salt BLOB, pw BLOB, active INTEGER DEFAULT 1, fails INTEGER DEFAULT 0, locked_until REAL DEFAULT 0, created REAL, last_login REAL)""")
        self.db.commit()
        kp = f"{data_dir}/secret.key"
        if not os.path.exists(kp):
            open(kp, "wb").write(secrets.token_bytes(32)); os.chmod(kp, 0o600)
        self.key = open(kp, "rb").read()

    def count(self): return self.db.execute("SELECT COUNT(*) FROM users").fetchone()[0]

    def _row(self, r):
        if not r: return None
        return {"id": r[0], "username": r[1], "full_name": r[2], "role": OLD_ROLES.get(r[3], r[3]), "active": bool(r[6]), "last_login": r[10], "created": r[9]}

    def get(self, uid): return self._row(self.db.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone())

    def list(self): return [self._row(r) for r in self.db.execute("SELECT * FROM users ORDER BY id")]

    def create(self, username, full_name, role, pw):
        username = username.strip().lower()
        if not re.fullmatch(r"[a-z0-9_.-]{3,32}", username): return None, "Username: 3 to 32 letters, numbers, . _ -"
        if role not in ROLES: return None, "Unknown role"
        pr = password_problems(pw, username)
        if pr: return None, "Password needs: " + "; ".join(pr)
        salt = secrets.token_bytes(16)
        try:
            c = self.db.execute("INSERT INTO users(username,full_name,role,salt,pw,created) VALUES(?,?,?,?,?,?)", (username, full_name.strip() or username, role, salt, _hash(pw, salt), time.time()))
            self.db.commit()
        except self.IntegrityError:
            return None, "That username already exists"
        return self.get(c.lastrowid), None

    def login(self, username, pw, where=""):
        """where: the address of the device. Wrong tries are counted per device, so a stranger cannot lock the real person out."""
        key = (username.strip().lower(), where); now = time.time(); self.tries = {k: v for k, v in self.tries.items() if v[1] > now}
        n, until = self.tries.get(key, (0, 0))
        if n >= MAX_FAILS: return None, f"Too many wrong passwords from this device. Try again in {int(until - now) // 60 + 1} minute(s)"
        r = self.db.execute("SELECT * FROM users WHERE username=?", (username.strip().lower(),)).fetchone()
        if not r:
            _hash(pw, b"x" * 16); self.tries[key] = (n + 1, now + LOCK_SECONDS); return None, "Wrong username or password"          # same time cost for unknown users
        if r[8] > now: return None, f"Account locked for {int(r[8] - now) // 60 + 1} more minute(s) after too many wrong passwords"
        if not r[6]: return None, "This account is disabled. Ask an administrator."
        if not hmac.compare_digest(_hash(pw, r[4]), r[5]):
            f = r[7] + 1; self.tries[key] = (n + 1, now + LOCK_SECONDS); left = MAX_FAILS - n - 1
            self.db.execute("UPDATE users SET fails=?, locked_until=? WHERE id=?", (0 if f >= HARD_FAILS else f, now + LOCK_SECONDS if f >= HARD_FAILS else 0, r[0])); self.db.commit()
            return None, "Wrong username or password" + (f" ({left} tries left)" if left > 0 else ": wait 5 minutes before trying again")
        self.tries.pop(key, None)
        self.db.execute("UPDATE users SET fails=0, locked_until=0, last_login=? WHERE id=?", (now, r[0])); self.db.commit()
        return self.get(r[0]), None

    def change_password(self, uid, old, new):
        r = self.db.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
        if not r or not hmac.compare_digest(_hash(old, r[4]), r[5]): return "Current password is wrong"
        return self.set_password(uid, new)

    def set_password(self, uid, new):
        r = self.db.execute("SELECT username FROM users WHERE id=?", (uid,)).fetchone()
        pr = password_problems(new, r[0] if r else "")
        if pr: return "Password needs: " + "; ".join(pr)
        salt = secrets.token_bytes(16)
        self.db.execute("UPDATE users SET salt=?, pw=?, fails=0, locked_until=0 WHERE id=?", (salt, _hash(new, salt), uid)); self.db.commit()

    def update(self, uid, role=None, active=None):
        if role:
            if role not in ROLES: return "Unknown role"
            self.db.execute("UPDATE users SET role=? WHERE id=?", (role, uid))
        if active is not None: self.db.execute("UPDATE users SET active=? WHERE id=?", (1 if active else 0, uid))
        self.db.commit()

    def delete(self, uid): self.db.execute("DELETE FROM users WHERE id=?", (uid,)); self.db.commit()

    def active_admins(self): return self.db.execute("SELECT COUNT(*) FROM users WHERE role='admin' AND active=1").fetchone()[0]

    def _mark(self, uid):
        """Changes when the password does, so changing or resetting a password signs out every other device."""
        r = self.db.execute("SELECT pw FROM users WHERE id=?", (uid,)).fetchone()
        return hmac.new(self.key, bytes(r[0]), hashlib.sha256).hexdigest()[:16] if r else ""

    def token(self, uid):     # signed session token: base64(json).signature
        body = base64.urlsafe_b64encode(json.dumps({"u": uid, "e": time.time() + SESSION_HOURS * 3600, "p": self._mark(uid)}).encode()).decode()
        return body + "." + hmac.new(self.key, body.encode(), hashlib.sha256).hexdigest()

    def user_from_token(self, tok):
        try:
            body, sig = tok.rsplit(".", 1)
            if not hmac.compare_digest(sig, hmac.new(self.key, body.encode(), hashlib.sha256).hexdigest()): return None
            d = json.loads(base64.urlsafe_b64decode(body))
            if d["e"] < time.time(): return None
            u = self.get(d["u"])
            return {**u, "expires": d["e"]} if u and u["active"] and hmac.compare_digest(d.get("p", ""), self._mark(d["u"])) else None
        except Exception:
            return None
