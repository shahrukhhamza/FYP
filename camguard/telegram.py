"""Rings each guard's own phone through Telegram, so an alert arrives even when the phone is locked.

A guard links their phone once: the guard page shows a link, they press Start in Telegram, and the bot remembers the chat.
An alert is then repeated every few seconds until the guard answers, another guard is sent, or the alert is over.
The buttons under the alert ("On my way", "I'm there") do the same as the ones on the guard page.
The bot asks Telegram for new messages, so the laptop needs internet but no public address."""
import os, secrets, threading, time
import httpx

API = os.environ.get("TELEGRAM_API", "https://api.telegram.org")
RING_EVERY_S, LINK_S = 8, 15 * 60
BUTTON = {"acknowledged": "On my way", "on_scene": "I'm there"}


class GuardBot:
    def __init__(self, token, load, save, on_press):
        """token(): the bot token or ''. load()/save(d): the {guard id: chat id} table. on_press(guard id, incident id, stage) -> text for the guard."""
        self.token, self.load, self.save, self.on_press = token, load, save, on_press
        self.codes = {}; self.offset = 0; self.name = {}; self.error = ""; self.lock = threading.Lock()

    def call(self, method, wait=15, files=None, **data):
        r = httpx.post(f"{API}/bot{self.token()}/{method}", timeout=wait, **({"data": data, "files": files} if files else {"json": data})).json()
        if not r.get("ok"): raise RuntimeError(str(r.get("description") or "refused")[:120])
        return r["result"]

    def username(self):
        t = self.token()
        if t and t not in self.name: self.name = {t: self.call("getMe")["username"]}
        return self.name.get(t, "")

    def linked(self, gid): return self.load().get(str(gid))

    def link(self, gid):
        """A one-time address the guard opens on their phone. It works for 15 minutes."""
        code = secrets.token_urlsafe(18); now = time.time()
        self.codes = {c: v for c, v in self.codes.items() if v[1] > now and v[0] != str(gid)}
        self.codes[code] = (str(gid), now + LINK_S)
        return f"https://t.me/{self.username()}?start={code}"

    def unlink(self, gid):
        with self.lock: d = self.load(); d.pop(str(gid), None); self.save(d)

    # ---------- ringing ----------
    def ring(self, gid, iid, text, photo, waiting):
        """Sends the alert, then repeats a short one while waiting() is true. Returns what happened, in plain words."""
        chat = self.linked(gid)
        if not self.token() or not chat: return None
        keys = lambda stage: {"inline_keyboard": [[{"text": BUTTON[stage], "callback_data": f"{stage}:{iid}"}]]}
        try:
            if photo and os.path.exists(photo):
                import json
                with open(photo, "rb") as f:
                    self.call("sendPhoto", 20, {"photo": f}, chat_id=str(chat), caption=text[:1000], reply_markup=json.dumps(keys("acknowledged")))
            else: self.call("sendMessage", chat_id=chat, text=text, reply_markup=keys("acknowledged"))
        except Exception as e: return f"not sent: {self.plain(e)}"
        def again():
            last = None
            for _ in range(40):
                time.sleep(RING_EVERY_S)
                if not waiting(): break
                try:
                    m = self.call("sendMessage", chat_id=chat, text="STILL WAITING: press On my way", reply_markup=keys("acknowledged"))
                    if last: self.call("deleteMessage", chat_id=chat, message_id=last)       # one reminder on screen, not a pile
                    last = m["message_id"]
                except Exception: pass
        threading.Thread(target=again, daemon=True).start()
        return "sent"

    def tell(self, gid, text):
        chat = self.linked(gid)
        if self.token() and chat:
            try: self.call("sendMessage", chat_id=chat, text=text)
            except Exception: pass

    # ---------- what guards send back ----------
    def handle(self, u):
        m, q = u.get("message"), u.get("callback_query")
        if m and str(m.get("text", "")).startswith("/start") and m["chat"].get("type") == "private":
            chat = m["chat"]["id"]; code = m["text"][6:].strip(); g = self.codes.pop(code, None)
            if g and g[1] > time.time():
                with self.lock:
                    own = g[0].startswith("owner:")                               # one phone can be a guard's and an owner's at the same time
                    d = {k: v for k, v in self.load().items() if v != chat or k.startswith("owner:") != own}; d[g[0]] = chat; self.save(d)
                self.call("sendMessage", chat_id=chat, text="This phone is linked to CamGuard. It will be told if the system was off." if own else "This phone is linked to CamGuard. Alerts will ring here even when the phone is locked. Keep Telegram's sound on, and turn off battery saving for Telegram.")
            else: self.call("sendMessage", chat_id=chat, text="This link is old. Go back to CamGuard and make a new one.")
        elif q:
            chat = ((q.get("message") or {}).get("chat") or {}).get("id"); gid = next((k for k, v in self.load().items() if v == chat and not k.startswith("owner:")), None)
            stage, _, iid = str(q.get("data", "")).partition(":")
            out = self.on_press(gid, int(iid), stage) if gid and stage in BUTTON and iid.isdigit() else "This button no longer works."
            self.call("answerCallbackQuery", callback_query_id=q["id"], text=out[:180])
            if stage in BUTTON and gid:
                nxt = {"inline_keyboard": [[{"text": BUTTON["on_scene"], "callback_data": f"on_scene:{iid}"}]]} if stage == "acknowledged" and out.startswith("OK") else {"inline_keyboard": []}
                try: self.call("editMessageReplyMarkup", chat_id=chat, message_id=q["message"]["message_id"], reply_markup=nxt)
                except Exception: pass
                if stage == "on_scene" and out.startswith("OK"): self.tell(gid, "Now open the guard page and say if it was real or normal.")

    def run(self):
        while True:
            if not self.token(): time.sleep(3); continue
            try:
                for u in self.call("getUpdates", 40, offset=self.offset, timeout=25, allowed_updates=["message", "callback_query"]):
                    self.offset = u["update_id"] + 1
                    try: self.handle(u)
                    except Exception as e: print("telegram:", type(e).__name__)
                self.error = ""
            except Exception as e: self.error = self.plain(e); time.sleep(5)

    @staticmethod
    def plain(e):
        """Never the raw text of a network error: it can hold the bot token."""
        return str(e) if isinstance(e, RuntimeError) else f"{type(e).__name__} (no internet?)"
