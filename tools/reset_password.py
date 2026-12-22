"""Set a new password when nobody can sign in. Stop the app (Ctrl+C), then run this in the project folder:

    python tools/reset_password.py

It lists the accounts, asks for a username and a new password, and clears any lock. The change is written in the evidence log.
"""
import getpass, os, socket, sys
BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)
from camguard.auth import Auth, ROLES
from camguard.vault import Vault

DATA = os.environ.get("DATA_DIR") or f"{BASE}/data"


def main():
    with socket.socket() as k:                       # the evidence log must have one writer at a time
        k.settimeout(1)
        if k.connect_ex(("127.0.0.1", int(os.environ.get("PORT", "8000")))) == 0: print("CamGuard is running. Stop it first with Ctrl+C, then run this again."); return
    auth = Auth(DATA); users = auth.list()
    if not users: print("There are no accounts yet. Start the app and create the administrator on the first page."); return
    print("Accounts on this computer:")
    for u in users: print(f"  {u['username']:<16} {ROLES[u['role']]['label']}{'' if u['active'] else '  (turned off)'}")
    name = input("\nUsername: ").strip().lower(); u = next((x for x in users if x["username"] == name), None)
    if not u: print("There is no account with that username."); return
    while True:
        new = getpass.getpass("New password (nothing shows while you type): ")
        if new != getpass.getpass("Type it again: "): print("The two passwords are different. Try again."); continue
        err = auth.set_password(u["id"], new)
        if not err: break
        print(err)
    Vault(f"{DATA}/vault.jsonl").add("account", {"action": "password reset on the computer", "user": name})
    print(f"Done. Start the app again and sign in as {name} with the new password.")


if __name__ == "__main__": main()
