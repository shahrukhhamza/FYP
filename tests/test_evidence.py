from camguard.vault import Vault


def test_changed_log_is_noticed(tmp_path):
    v = Vault(str(tmp_path / "vault.jsonl"))
    for i in range(5): v.add("incident", {"id": i})
    assert v.verify() == {"ok": True, "records": 5}
    assert v.corrupt() and Vault(v.path).verify() == {"ok": False, "broken_at": 0}


def test_deleted_line_is_noticed(tmp_path):
    p = tmp_path / "vault.jsonl"; v = Vault(str(p))
    for i in range(5): v.add("incident", {"id": i})
    lines = p.read_text().splitlines(); p.write_text("\n".join(lines[:2] + lines[3:]) + "\n")
    assert Vault(str(p)).verify() == {"ok": False, "broken_at": 2}


def test_sign_ins_are_written_down(server, sign_in):
    sign_in("operator"); assert any(r["kind"] == "account" and r["data"].get("user") == "testoperator" for r in server.vault.records()) and server.vault.verify()["ok"]
