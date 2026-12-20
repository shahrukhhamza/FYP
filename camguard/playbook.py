"""Response playbook (F5): who is alerted, by which channel, and the safety checks run on save."""
import copy

DEFAULT = {
    "name": "Robbery (confirmed)",
    "steps": [
        {"who": "Guard Ali", "channels": ["sms", "telegram", "call"], "ack_seconds": 8},
        {"who": "Manager Sara", "channels": ["sms", "telegram", "call"], "ack_seconds": 8},
        {"who": "Security HQ", "channels": ["call", "sms"], "ack_seconds": 8},
    ],
    "police": {"after_confirm": True, "automatic": False},
}


def safety_check(pb):
    """A plan without a fallback channel, or with an automatic police call, is rejected."""
    errs = []
    if not pb.get("steps"):
        errs.append("plan has no steps")
    for s in pb.get("steps", []):
        if len(s.get("channels", [])) < 2:
            errs.append(f"step '{s.get('who')}' has no fallback channel")
    if pb.get("police", {}).get("automatic"):
        errs.append("police must not be called automatically; a person must confirm first")
    return errs


def dry_run(pb, incident):
    """Lists what would happen. Contacts nobody."""
    out = [f"Incident #{incident['id']} {incident['title']} ({incident['level']}) is confirmed"]
    for i, s in enumerate(pb["steps"], 1):
        out.append(f"Step {i}: alert {s['who']} by {' then '.join(s['channels'])}, wait {s['ack_seconds']} s for acknowledgement")
    if pb.get("police", {}).get("after_confirm"):
        out.append("Then: police alert with site, time, summary and clip (only after a person confirmed)")
    return out


def fresh():
    return copy.deepcopy(DEFAULT)
