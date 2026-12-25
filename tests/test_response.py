"""The core loop: detected, guard sent, on the way, on scene, verdict, closed."""
from camguard import response as resp
from camguard.verify import Verifier

GUARDS = [{"id": "a", "name": "Ali", "cams": ["Gate"]}, {"id": "b", "name": "Bilal", "cams": []}, {"id": "c", "name": "Omar", "cams": ["Gate"], "status": "Off duty"}]


def test_nearest_guard_first_then_the_next_and_never_off_duty():
    assert resp.pick_guard(GUARDS, "Gate")["name"] == "Ali" and resp.pick_guard(GUARDS, "Gate", ["a"])["name"] == "Bilal"
    assert resp.pick_guard(GUARDS, "Gate", ["a", "b"]) is None


def test_late_guard_is_noticed():
    r = resp.new({"kind": "robbery", "t": 0}, now=1); resp.dispatch(r, GUARDS[0], now=1)
    assert resp.due(r, 20) is None and resp.due(r, 40) == "ack"
    resp.advance(r, "acknowledged", "Ali", now=41); assert resp.due(r, 60) is None and resp.due(r, 200) == "scene"


def test_fight_has_its_own_advice(): assert "Do not step in" in resp.new({"kind": "suspicious", "rule": "fight", "t": 0}, now=1)["brief"]


def test_verdict_is_given_once():
    r = resp.new({"kind": "suspicious", "t": 0}, now=1); assert resp.set_verdict(r, True, "", "", "Ali") and not resp.set_verdict(r, False, "Other", "", "Omar")
    assert r["verdict"]["real"]


def test_one_weak_sign_is_not_a_robbery_but_two_are():
    v = Verifier(); assert v.signal("posture", "c1", now=100)[0] is None
    inc, level, _ = v.signal("weapon", "c1", now=101); assert inc and level in ("likely", "confirmed")


def test_normal_needs_a_reason_and_closes_the_alert(sign_in, alert):
    op = sign_in("operator"); u = f"/api/incident/{alert['id']}"
    assert op.post(u + "/verdict", data={"real": "0"}).status_code == 400
    assert op.post(u + "/verdict", data={"real": "0", "reason": "Test or drill"}).status_code == 200 and alert["status"] == "rejected" and alert["response"]["closed"]


def test_real_opens_a_case_and_needs_an_action_to_close(server, sign_in, alert):
    op = sign_in("operator"); u = f"/api/incident/{alert['id']}"
    assert op.post(u + "/close", data={"action": "Area secured"}).status_code == 400                 # not before the verdict
    assert op.post(u + "/verdict", data={"real": "1"}).status_code == 200 and str(alert["id"]) in server.cases()
    assert op.post(u + "/close", data={"action": ""}).status_code == 400
    assert op.post(u + "/close", data={"action": "Area secured"}).status_code == 200 and alert["response"]["stage"] == "closed"
