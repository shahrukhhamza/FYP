"""Evidence vault: hash-chained event log + snapshot hashes."""
import hashlib, json, os, threading, time
from . import store

GENESIS = "0" * 64


class Vault:
    def __init__(self, path):
        self.path = path
        self.lock = threading.Lock()                  # camera threads and web requests write at the same time
        self.last = GENESIS
        if store.enabled:
            t = store.vault_tail()
            if t: self.last = json.loads(t)["hash"]
            return
        os.makedirs(os.path.dirname(path), exist_ok=True)
        if os.path.exists(path):                      # keep the log across restarts and continue the chain
            recs = [json.loads(l) for l in open(path) if l.strip()]
            if recs: self.last = recs[-1]["hash"]
        else:
            open(path, "w").close()

    def _tail_hash(self):
        """Last hash actually stored. Another process (for example the old app still shutting down during a
        restart) may have appended since our last write; chaining onto our stale value would break the chain."""
        if store.enabled:
            t = store.vault_tail(); return json.loads(t)["hash"] if t else GENESIS
        with open(self.path, "rb") as f:
            f.seek(0, 2); end = f.tell(); f.seek(max(0, end - 65536))
            lines = [l for l in f.read().splitlines() if l.strip()]
        return json.loads(lines[-1])["hash"] if lines else GENESIS

    def add(self, kind, data):
        with self.lock:
            if store.enabled: self.last = self._tail_hash()
            elif os.path.getsize(self.path) != getattr(self, "_size", -1): self.last = self._tail_hash()
            rec = {"t": round(time.time(), 3), "kind": kind, "data": data, "prev": self.last}
            rec["hash"] = hashlib.sha256((rec["prev"] + json.dumps(
                {k: rec[k] for k in ("t", "kind", "data")}, sort_keys=True)).encode()).hexdigest()
            if store.enabled: store.vault_append(json.dumps(rec))
            else:
                with open(self.path, "a") as f:
                    f.write(json.dumps(rec) + "\n")
                self._size = os.path.getsize(self.path)
            self.last = rec["hash"]
            return rec

    def records(self):
        if store.enabled: return [json.loads(l) for l in store.vault_lines() if l.strip()]
        with open(self.path) as f:
            return [json.loads(l) for l in f if l.strip()]

    def verify(self):
        prev = GENESIS
        for i, r in enumerate(self.records()):
            h = hashlib.sha256((prev + json.dumps(
                {k: r[k] for k in ("t", "kind", "data")}, sort_keys=True)).encode()).hexdigest()
            if r["prev"] != prev or r["hash"] != h:
                return {"ok": False, "broken_at": i}
            prev = r["hash"]
        return {"ok": True, "records": i + 1 if self.records() else 0}

    def corrupt(self):
        """Test harness: silently edit one old record to show tamper detection."""
        if store.enabled: return False                 # tests only: the database log is not edited
        lines = open(self.path).read().splitlines()
        if not lines:
            return False
        r = json.loads(lines[0]); r["data"] = {"edited": True}
        lines[0] = json.dumps(r)
        open(self.path, "w").write("\n".join(lines) + "\n")
        return True


def expired_ids(vault):
    """Incidents whose files CamGuard itself removed when their time was up. The log says so, so it is not tampering."""
    return {i for r in vault.records() if r["kind"] == "expired" for i in r["data"]["incidents"]}


def verify_files(vault, data_dir):
    """Clips (here: incident snapshots) are checked against the hash written when the incident opened.
    Returns list of problems: edited or deleted files."""
    import hashlib, os
    problems = []; gone = expired_ids(vault)
    for r in vault.records():
        if r["kind"] == "incident" and r["data"].get("snapshot_sha256") and r["data"]["id"] not in gone:
            path = os.path.join(data_dir, f"incident_{r['data']['id']}.jpg")
            if not os.path.exists(path):
                problems.append({"incident": r["data"]["id"], "problem": "deleted"})
            elif hashlib.sha256(open(path, "rb").read()).hexdigest() != r["data"]["snapshot_sha256"]:
                problems.append({"incident": r["data"]["id"], "problem": "edited"})
    return problems
