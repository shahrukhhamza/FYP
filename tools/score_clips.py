#!/usr/bin/env python3
"""Score CamGuard on labelled clips: how many real events it caught, and how many false alarms it raised.

Usage (the app must be running):
    python tools/score_clips.py clips/labels.csv --user sara --password '...'

labels.csv has one row per event, header: clip,event,start_s,end_s,role,zones
  clip     video file name, relative to the csv file
  event    what happens: climb, loiter, restricted, curfew, entry, fight, unattended, litter, fall,
           asleep, phone, away, looking, robbery, camera_tamper, video_fake, or none (a normal clip)
  start_s, end_s   when it happens in the clip, in seconds (leave empty for none)
  role     scene (default) or desk (Staff Watch clips)
  zones    optional JSON file in the same folder with zones to draw for this clip, in the
           same shape the zone editor saves: {"zones": [...], "lines": [...]}
Several rows may use the same clip. Staff Watch events only show after the limit plus the nudge time,
so an 'asleep' clip should last at least 50 seconds.

Writes score_report.md and score_detail.csv next to the labels.
"""
import argparse, csv, json, os, sys, time
import cv2, httpx


def duration(path):
    cap = cv2.VideoCapture(path); fps = cap.get(cv2.CAP_PROP_FPS) or 12; n = cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0; cap.release()
    return n / fps if n else 0


def name_of(i):
    if i["kind"] == "suspicious": return i.get("rule") or "suspicious"
    if i["kind"] == "staff": return i.get("desk_state") or "staff"
    return i["kind"]


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("labels"); ap.add_argument("--url", default="http://127.0.0.1:8000")
    ap.add_argument("--user", required=True); ap.add_argument("--password", required=True)
    ap.add_argument("--slack", type=float, default=10, help="seconds allowed after an event ends for it to still count (default 10)")
    ap.add_argument("--extra", type=float, default=8, help="seconds to wait after the clip ends")
    a = ap.parse_args()
    base = os.path.dirname(os.path.abspath(a.labels))
    rows = list(csv.DictReader(open(a.labels, newline="", encoding="utf-8")))
    clips = {}
    for r in rows:
        c = clips.setdefault(r["clip"].strip(), {"events": [], "role": (r.get("role") or "scene").strip() or "scene", "zones": (r.get("zones") or "").strip()})
        ev = (r.get("event") or "").strip().lower()
        if ev and ev != "none": c["events"].append((ev, float(r.get("start_s") or 0), float(r.get("end_s") or 1e9)))
    cl = httpx.Client(base_url=a.url, timeout=60)
    if cl.post("/api/login", data={"username": a.user, "password": a.password}).status_code != 200: sys.exit("Sign in failed")
    tp, fn, fp, detail = {}, {}, {}, []
    for clip, c in clips.items():
        path = os.path.join(base, clip); dur = duration(path)
        if not dur: print("skip (cannot read)", clip); continue
        print(f"{clip}: {dur:.0f} s ...", flush=True)
        with open(path, "rb") as fh:
            r = cl.post("/api/upload", data={"name": "SCORE " + clip, "role": c["role"]}, files={"file": (os.path.basename(clip), fh)})
        cid = r.json()["id"]; t0 = time.time()
        if c["zones"]:
            z = json.load(open(os.path.join(base, c["zones"]))); cl.post(f"/api/camera/{cid}/config", json=z)
        time.sleep(dur + a.extra)
        st = cl.get("/api/state").json(); incs = [i for i in st["incidents"] if i["cam"] == cid and i["kind"] != "drill"]
        cl.delete(f"/api/camera/{cid}")
        seen = [(name_of(i), i["t"] - t0) for i in incs]
        used = set()
        for ev, s, e in c["events"]:
            hit = next(((n, t) for n, t in seen if n == ev and (n, t) not in used and s - 3 <= t <= e + a.slack), None)
            if hit: used.add(hit); tp[ev] = tp.get(ev, 0) + 1; detail.append((clip, ev, "caught", f"{hit[1]:.0f}"))
            else: fn[ev] = fn.get(ev, 0) + 1; detail.append((clip, ev, "MISSED", ""))
        for n, t in seen:
            if (n, t) not in used: fp[n] = fp.get(n, 0) + 1; detail.append((clip, n, "FALSE ALARM", f"{t:.0f}"))
    kinds = sorted(set(tp) | set(fn) | set(fp)); out = ["# CamGuard scoring on labelled clips", "", f"Clips: {len(clips)}", "",
                                                       "| Event | Caught | Missed | False alarms | Recall | Precision |", "| --- | --- | --- | --- | --- | --- |"]
    for k in kinds:
        t, f, p = tp.get(k, 0), fn.get(k, 0), fp.get(k, 0)
        rec = f"{t / (t + f):.0%}" if t + f else "n/a"; prec = f"{t / (t + p):.0%}" if t + p else "n/a"
        out.append(f"| {k} | {t} | {f} | {p} | {rec} | {prec} |")
    T, F, P = sum(tp.values()), sum(fn.values()), sum(fp.values())
    out += ["", f"**Overall:** caught {T} of {T + F} real events ({T / (T + F):.0%}); {P} false alarms." if T + F else f"**Overall:** {P} false alarms.",
            "", "Recall is how many real events were caught. Precision is how many alerts were real. Small numbers of clips give rough figures: say how many clips you used."]
    open(os.path.join(base, "score_report.md"), "w", encoding="utf-8").write("\n".join(out) + "\n")
    with open(os.path.join(base, "score_detail.csv"), "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh); w.writerow(["clip", "event", "result", "seconds_into_clip"]); w.writerows(detail)
    print("\n".join(out)); print("\nWrote score_report.md and score_detail.csv in", base)


if __name__ == "__main__":
    main()
