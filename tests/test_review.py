"""Human in the loop: what people answer, what is exported, and which new model may go live."""
import json, pickle, time, zipfile
import cv2
import numpy as np
import pytest
from camguard.review import ModelGate, Reviews, better, scorecard, verdict

JPG = cv2.imencode(".jpg", np.full((90, 160, 3), 120, np.uint8))[1].tobytes()
CLIP = [(i * .2, JPG) for i in range(20)]


@pytest.fixture
def rv(tmp_path): return Reviews(dict, lambda x: json.dumps(x), str(tmp_path / "review"), str(tmp_path / "clips"))


def fill(rv, answer, n):
    for i in range(n):
        it = rv.add("missed", "fight", f"{answer}{i}", "Gate", CLIP); rv.answer(it["key"], answer, "Sara")


def test_a_third_is_kept_for_testing_and_never_exported(rv, tmp_path):
    fill(rv, "fight", 9); fill(rv, "normal", 9); c = rv.counts(); assert (c["test"]["fight"], c["train"]["fight"], c["test"]["normal"]) == (3, 6, 3)
    rv.export(str(tmp_path / "e.zip")); names = " ".join(zipfile.ZipFile(tmp_path / "e.zip").namelist())
    for k, i in rv.items.items(): assert (f"clips/{k}.mp4" in names) == (i["part"] == "train")


def test_clips_of_the_same_moment_stay_together(rv):
    fill(rv, "fight", 2)
    a, b = (rv.add("missed", "fight", "same", "Gate", CLIP) for _ in range(2)); assert rv.answer(a["key"], "fight", "x")["part"] == rv.answer(b["key"], "normal", "x")["part"] == "test"


def test_a_test_clip_stays_a_test_clip(rv):
    fill(rv, "fight", 3); t = next(k for k, i in rv.items.items() if i["part"] == "test"); assert rv.answer(t, "normal", "x")["part"] == "test"


def test_unclear_answers_are_not_used(rv): fill(rv, "unclear", 4); assert not any(rv.counts()["train"].values()) and not any(rv.counts()["test"].values())


def test_old_clips_are_deleted_but_the_answer_stays(rv):
    fill(rv, "fight", 1); it = next(iter(rv.items.values())); it["t"] = time.time() - 40 * 86400
    assert rv.clean(30) == 1 and not rv.files(it["key"]) and it["answer"] == "fight"


def test_drills_do_not_count():
    i = {"kind": "suspicious", "rule": "fight", "status": "confirmed", "by": "Sara"}
    assert verdict(i) is True and verdict({**i, "drill": True}) is None and scorecard([i, {**i, "drill": True}])["fight"]["real"] == 1


@pytest.mark.parametrize("new,ok", [((8, 1), True), ((7, 0), True), ((7, 1), False), ((9, 2), False), ((6, 0), False)])
def test_only_a_better_model_may_go_live(new, ok):
    r = lambda tp, fp: {"tp": tp, "fn": 10 - tp, "fp": fp, "tn": 10 - fp}
    assert bool(better(r(*new), r(7, 1))) is ok


def test_a_file_that_runs_code_is_refused(rv, tmp_path):
    from camguard.fight import FightModel
    fill(rv, "fight", 15); fill(rv, "normal", 15); live = FightModel(); g = ModelGate(live, str(tmp_path / "m"), rv, FightModel, list, lambda x: None)
    assert "not a CamGuard" in g.upload(pickle.dumps(print), "x") and "not a CamGuard" in g.upload(b"hello", "x") and g.approve("x")


def test_review_page_routes(sign_in):
    op = sign_in("operator"); assert op.get("/api/review/clip/nothing").status_code == 404
    assert op.post("/api/review/missed", data={"cam": "nothing", "what": "fight"}).status_code == 400


def test_results_shown_to_the_panel_are_complete(sign_in):
    t = sign_in("operator").get("/api/accuracy").json()["summary"]
    assert t["not_measured"] and all(0 <= r["found"] <= r["of"] and (r["false"] is None or 0 <= r["false"] <= r["normal"]) and r["clips"] for r in t["rows"])
