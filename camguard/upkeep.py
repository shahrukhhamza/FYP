"""Two jobs that keep the site honest when nobody is looking.

1. Is CamGuard itself running? A switched-off computer cannot send a message, so CamGuard calls a free outside service
   (for example healthchecks.io) once a minute. When the calls stop, that service warns the owner. CamGuard also writes the
   time to disk, so after a restart it can say how long it was off.
2. Old videos are removed after the number of days the owner picked. Anything in a case is kept."""
import json, os, threading, time
import httpx

BEAT_S, OFF_S = 60, 180                    # call every minute; a gap over three minutes counts as "was off"


def expired(incidents, cases, days, now=None):
    """Incidents whose photo and clip are past their time. Never one in a case. days = 0 means keep everything."""
    if not days or days < 1: return []
    cut = (now or time.time()) - days * 86400; keep = {str(k) for k in cases}
    return [i for i in incidents if i["t"] < cut and str(i["id"]) not in keep and (i.get("snap") or i.get("clip"))]


def remove_media(iid, snaps, clips):
    """Deletes one incident's photo and clip files. Returns how many files went."""
    paths = [f"{snaps}/incident_{iid}.jpg", f"{snaps}/incident_{iid}_b.jpg"]; d = f"{clips}/{iid}"
    if os.path.isdir(d): paths += [os.path.join(d, f) for f in os.listdir(d)]
    n = 0
    for p in paths:
        if os.path.isfile(p): os.remove(p); n += 1
    if os.path.isdir(d) and not os.listdir(d): os.rmdir(d)
    return n


def span(s):
    m = int(s // 60)
    return f"{m} minutes" if m < 120 else f"{m // 60} hours" if m < 2880 else f"{m // 1440} days"


class Heartbeat:
    def __init__(self, path, url, on_back):
        """url(): the outside address to call, or ''. on_back(off_from, off_to) runs once if CamGuard had been off."""
        self.path, self.url, self.on_back = path, url, on_back; self.ok = None; self.error = ""; self.last_ok = None

    def last_seen(self):
        try: return float(json.load(open(self.path))["t"])
        except Exception: return None

    def beat(self):
        tmp = self.path + ".tmp"
        with open(tmp, "w") as f: json.dump({"t": time.time()}, f)
        os.replace(tmp, self.path)

    def call(self, url=None):
        url = url or self.url()
        if not url: self.ok = None; self.error = ""; return None
        try:
            r = httpx.get(url, timeout=10); self.ok = r.status_code == 200
            self.error = "" if self.ok else f"The service answered {r.status_code}. Check the address."
        except Exception as e: self.ok = False; self.error = f"{type(e).__name__} (no internet?)"      # not the raw text: it holds the private address
        if self.ok: self.last_ok = time.time()
        return self.ok

    def run(self):
        was, now = self.last_seen(), time.time(); self.beat()
        if was and now - was > OFF_S:
            try: self.on_back(was, now)
            except Exception as e: print("heartbeat:", type(e).__name__)
        while True:
            try: self.beat(); self.call()
            except Exception as e: print("heartbeat:", type(e).__name__)
            time.sleep(BEAT_S)

    def start(self): threading.Thread(target=self.run, daemon=True).start()
