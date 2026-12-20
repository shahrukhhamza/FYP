"""Case management (F6): an incident becomes a case with a timeline; a report is drafted from it."""
import time
from . import vault as vmod


def build_case(vault, incident):
    iid = incident["id"]
    timeline = []
    for r in vault.records():
        d = r["data"]
        if d.get("incident") == iid or d.get("id") == iid and r["kind"] == "incident":
            timeline.append({"t": r["t"], "kind": r["kind"], "data": d, "hash": r["hash"][:12]})
    return {"incident": incident, "timeline": timeline, "chain": vault.verify(),
            "snapshot": f"incident_{iid}.jpg"}


def report(case, files_problems):
    inc = case["incident"]
    lines = [f"INCIDENT REPORT #{inc['id']}: {inc['title']} ({inc['level']})",
             f"Camera: {inc['cam']}   Status: {inc['status']}",
             f"Summary: {inc['detail']}", "", "Timeline:"]
    for e in case["timeline"]:
        lines.append(f"  {time.strftime('%H:%M:%S', time.localtime(e['t']))}  {e['kind']}: {e['data']}  [#{e['hash']}]")
    ok = case["chain"]["ok"] and not files_problems
    lines += ["", f"Integrity check: {'PASSED, log chain and clips untouched' if ok else 'FAILED: ' + str(case['chain']) + ' ' + str(files_problems)}"]
    return "\n".join(lines)
