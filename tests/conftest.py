"""Every run uses its own empty data folder, so the tests never touch real cameras, accounts or clips."""
import os, sys, tempfile
os.environ["DATA_DIR"] = tempfile.mkdtemp(prefix="camguard_test_"); os.environ.pop("DATABASE_URL", None)
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import secrets
import pytest
from fastapi.testclient import TestClient

PASSWORD = "Zx9!" + secrets.token_hex(8)            # made up for this run only


@pytest.fixture(scope="session")
def server():
    import app
    return app


@pytest.fixture(scope="session")
def sign_in(server):
    """sign_in("guard") gives a browser that is signed in with that role."""
    admin = TestClient(server.app); assert admin.post("/api/setup", data={"username": "boss", "full_name": "The Boss", "password": PASSWORD}).status_code == 200
    made = {"admin": admin}

    def get(role):
        if role not in made:
            assert admin.post("/api/users", data={"username": f"test{role}", "full_name": f"Test {role}", "role": role, "password": PASSWORD}).json() == {"ok": True}
            c = TestClient(server.app); assert c.post("/api/login", data={"username": f"test{role}", "password": PASSWORD}).status_code == 200; made[role] = c
        return made[role]
    return get


@pytest.fixture
def alert(server):
    """A new alert on a pretend camera, with a guard already sent."""
    from camguard import response as resp
    inc = server.verifier.new("suspicious", "Gate: Possible fight", "likely", "cam1", "test"); inc["rule"] = "fight"; inc["cam_name"] = "Gate"
    inc["response"] = resp.new(inc); resp.dispatch(inc["response"], {"id": "g1", "name": "Ali"}); return inc
