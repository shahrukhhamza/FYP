import time
import pytest
from fastapi.testclient import TestClient
from camguard.auth import MAX_FAILS, Auth, password_problems
from conftest import PASSWORD


@pytest.mark.parametrize("pw", ["short1!A", "alllowercase1!", "ALLUPPERCASE1!", "NoNumbersHere!", "NoSymbolHere12", "MyPassword123!", "Aaaaab1!cdefg"])
def test_weak_passwords_are_refused(pw): assert password_problems(pw)


def test_strong_password_is_accepted(): assert not password_problems("Blue-Kite_4729")


def test_password_with_the_username_is_refused(): assert password_problems("Shahrukh-4729x", "shahrukh")


def test_password_is_not_stored(tmp_path):
    a = Auth(str(tmp_path)); a.create("sara", "Sara", "operator", PASSWORD)
    assert all(PASSWORD.encode() not in p.read_bytes() for p in tmp_path.iterdir() if p.is_file())


def test_guessing_is_stopped_for_that_device_only(tmp_path):
    a = Auth(str(tmp_path)); a.create("sara", "Sara", "operator", PASSWORD)
    for _ in range(MAX_FAILS): assert a.login("sara", "wrong", "thief")[1]
    assert "Too many" in a.login("sara", PASSWORD, "thief")[1]
    assert a.login("sara", PASSWORD, "her laptop")[1] is None


def test_session_cannot_be_forged_and_ends_with_a_new_password(tmp_path):
    a = Auth(str(tmp_path)); u, _ = a.create("sara", "Sara", "operator", PASSWORD); t = a.token(u["id"])
    assert a.user_from_token(t)["username"] == "sara"
    assert a.user_from_token(t[:-1] + ("0" if t[-1] != "0" else "1")) is None and a.user_from_token("rubbish") is None
    a.set_password(u["id"], "Green-Lamp_5813"); assert a.user_from_token(t) is None


def test_setup_works_only_once(server, sign_in):
    sign_in("admin"); assert TestClient(server.app).post("/api/setup", data={"username": "thief", "password": PASSWORD}).status_code == 403


ADMIN_ONLY = [("get", "/api/users"), ("get", "/api/config/export"), ("get", "/api/review/export"), ("post", "/api/models/fight/approve"), ("post", "/api/models/fight/back")]
CONTROL_ROOM = [("get", "/api/state"), ("get", "/api/review"), ("get", "/api/responses"), ("get", "/api/guards")]


@pytest.mark.parametrize("how,url", ADMIN_ONLY + CONTROL_ROOM)
def test_strangers_see_nothing(server, how, url): assert getattr(TestClient(server.app), how)(url).status_code == 401


@pytest.mark.parametrize("how,url", ADMIN_ONLY)
@pytest.mark.parametrize("role", ["operator", "guard"])
def test_only_the_administrator(sign_in, role, how, url): assert getattr(sign_in(role), how)(url).status_code == 403


@pytest.mark.parametrize("how,url", CONTROL_ROOM)
def test_guards_do_not_see_the_control_room(sign_in, how, url):
    assert getattr(sign_in("guard"), how)(url).status_code == 403 and getattr(sign_in("operator"), how)(url).status_code == 200


def test_other_websites_cannot_send_orders(sign_in):
    assert sign_in("admin").post("/api/review/settings", data={"save_unsure": "1"}, headers={"origin": "https://evil.example"}).status_code == 403
