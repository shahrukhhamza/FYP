"""Escalation hub (F5): ack timeout, next person, channel fallback, no duplicates, police only after confirm.
Channels are simulated (no real SMS sent). Replace send() with Twilio/Telegram later."""
import asyncio, time
from . import playbook as pbmod

CHANNELS = ["sms", "telegram", "call"]


class Hub:
    def __init__(self, log, playbook=None, sleep=asyncio.sleep):
        self.log = log                    # callable(kind, data)
        self.up = {"sms": True, "telegram": True, "call": True}
        self.sent = set()                 # idempotency keys
        self.acked = {}                   # incident id -> person
        self.playbook = playbook or pbmod.fresh()
        self.police_sent = set()
        self.sleep = sleep
        self.retry_wait = 1.0

    async def send(self, iid, person, channel):
        key = (iid, person, channel)
        if key in self.sent:
            self.log("escalation", {"incident": iid, "to": person, "via": channel, "result": "duplicate_skipped"})
            return False
        if not self.up[channel]:
            self.log("escalation", {"incident": iid, "to": person, "via": channel, "result": "FAILED"})
            return False
        self.sent.add(key)
        self.log("escalation", {"incident": iid, "to": person, "via": channel, "result": "delivered"})
        return True

    def police_alert(self, inc, confirmed_by):
        """Only reachable through a human confirm. Simulated."""
        if inc["id"] in self.police_sent:
            return False
        self.police_sent.add(inc["id"])
        self.log("police", {"incident": inc["id"], "site": "Demo Mall", "summary": inc["title"],
                            "level": inc["level"], "clip": f"incident_{inc['id']}.jpg", "confirmed_by": confirmed_by,
                            "result": "police alert sent (simulated)"})
        return True

    async def run(self, iid, ack_timeout=None):
        """Returns 'acknowledged', 'unacknowledged' or 'not_delivered'."""
        any_delivered = False
        for step in self.playbook["steps"]:
            person, timeout = step["who"], ack_timeout if ack_timeout is not None else step["ack_seconds"]
            delivered = False
            if any(k[0] == iid and k[1] == person for k in self.sent):
                self.log("escalation", {"incident": iid, "to": person, "result": "duplicate_skipped"})
                delivered = True                  # already alerted once: never send the same person a second time
            else:
                for ch in step["channels"]:
                    if await self.send(iid, person, ch):
                        delivered = True
                        break
            if not delivered:
                continue
            any_delivered = True
            t0 = time.time()
            while time.time() - t0 < timeout:
                if iid in self.acked:
                    self.log("escalation", {"incident": iid, "result": f"acknowledged by {self.acked[iid]}"})
                    return "acknowledged"
                await self.sleep(0.2)
            self.log("escalation", {"incident": iid, "to": person, "result": "no ack, next person"})
        if not any_delivered:
            self.log("escalation", {"incident": iid, "result": "NOT DELIVERED: all channels failed, will retry"})
            for n in range(1, 4):               # every retry is logged
                await self.sleep(self.retry_wait)
                self.log("escalation", {"incident": iid, "result": f"retry {n}"})
            return "not_delivered"
        self.log("escalation", {"incident": iid, "result": "UNACKNOWLEDGED: list exhausted, repeating on the next channel"})
        return "unacknowledged"
