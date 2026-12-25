"""Drives the installed app on an emulator against the real CamGuard server: connect, sign in, ring while closed and locked, answer.
Usage (from the repository root, with one emulator running): python android/test/drive.py app.apk"""
import html, http.cookiejar, json, os, re, signal, subprocess, sys, tempfile, time, urllib.parse, urllib.request
import uiautomator2

APK = sys.argv[1]; OUT = "out"; PKG = "pk.camguard.app"; HOME = "http://127.0.0.1:8000"
os.makedirs(OUT, exist_ok=True); DATA = tempfile.mkdtemp(); PW = "Night-Watch#2741"; server = None; shots = 0; phone = None


def sh(*a, ok=False):
    r = subprocess.run(["adb", "shell", *a], capture_output=True, text=True, timeout=90)
    if ok and r.returncode: raise SystemExit(f"adb shell {a}: {r.stdout}{r.stderr}")
    return r.stdout


def shot(name):
    global shots; shots += 1
    with open(f"{OUT}/{shots:02d}-{name}.png", "wb") as f: f.write(subprocess.run(["adb", "exec-out", "screencap", "-p"], capture_output=True).stdout)


def screen():
    global phone; out = []; x = ""
    for _ in range(3):                                     # `adb shell uiautomator dump` waits for a still screen, and the live pages are never still
        try:
            if phone is None: phone = uiautomator2.connect(); phone.settings["wait_timeout"] = 5; phone.jsonrpc.setConfigurator({"waitForIdleTimeout": 0})
            x = phone.dump_hierarchy(); break
        except Exception as e: print("reading the screen again:", type(e).__name__, e, flush=True); phone = None; time.sleep(2)
    for n in re.findall(r"<node [^>]*>", x):
        a = dict(re.findall(r'([\w-]+)="([^"]*)"', n)); b = [int(v) for v in re.findall(r"-?\d+", a.get("bounds", "0 0 0 0"))]
        out.append({"t": html.unescape(a.get("text") or a.get("content-desc") or ""), "c": a.get("class", ""), "id": a.get("resource-id", ""), "x": (b[0] + b[2]) // 2, "y": (b[1] + b[3]) // 2})
    return out


def find(pat, wait=40, cls="", must=True):
    end = time.time() + wait
    while time.time() < end:
        for n in screen():
            if (re.search(pat, n["t"]) or re.search(pat, n["id"])) and cls in n["c"]: return n
        time.sleep(1)
    if must: shot("missing"); raise SystemExit(f"NOT FOUND on screen: {pat}\n" + "\n".join(n["t"] for n in screen() if n["t"]))


def tap(pat, **k): n = find(pat, **k); sh("input", "tap", str(n["x"]), str(n["y"])); time.sleep(1); return n
PASSED = []
def ok(what): PASSED.append(what); print("PASS", what, flush=True)
def notes(): return sh("dumpsys", "notification", "--noredact")
def ringing():
    n = notes(); live = n.split("mArchive")[0]                # Android's own "ranker_group" header is not an alert; the sound key says what is really playing
    shown = any("channel=alarm" in r and "ranker_group" not in r.split("Notification(")[0] for r in live.split("NotificationRecord(")[1:])
    return shown or bool(re.search(r"mSoundNotificationKey=\S*" + re.escape(PKG), n))
def until(f, what, wait=40):
    end = time.time() + wait
    while time.time() < end:
        if f(): return ok(what)
        time.sleep(1)
    shot("failed"); open(f"{OUT}/notes.txt", "w").write(notes()); raise SystemExit("FAILED: " + what + "\nNotifications:\n" + "\n".join(x.strip()[:160] for x in notes().split("mArchive")[0].splitlines() if "NotificationRecord(" in x and PKG in x or "android.t" in x)[:1200] + "\nScreen: " + " | ".join(n["t"] for n in screen() if n["t"])[:900])


jar = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
def call(path, **form): return json.load(jar.open(HOME + path, urllib.parse.urlencode(form).encode() if form else None, timeout=60))
def start():
    global server
    server = subprocess.Popen(["nice", "-n", "15", sys.executable, "app.py"], env={**os.environ, "DATA_DIR": DATA, "OMP_NUM_THREADS": "1"}, stdout=open(f"{OUT}/server.log", "a"), stderr=subprocess.STDOUT)
    for _ in range(120):
        try: return call("/api/me")
        except Exception: time.sleep(1)
    raise SystemExit("server did not start")
def stage(iid): return next(i for i in call("/api/state")["incidents"] if i["id"] == iid)["response"]["stage"]


def sign_in(user):
    find("[Uu]sername|^Sign in$"); e = [n for n in screen() if "EditText" in n["c"]][:2]
    for n, v in zip(e, (user, PW)): sh("input", "tap", str(n["x"]), str(n["y"])); time.sleep(1); sh("input", "text", "'" + v + "'"); time.sleep(1)
    sh("input", "keyevent", "66"); time.sleep(4)


def main():
    sh("settings", "put", "global", "hide_error_dialogs", "1"); start(); call("/api/setup", username="sara", full_name="Sara Khan", password=PW)
    print(call("/api/users", username="ali", full_name="Ali Raza", role="guard", password=PW))
    print(call("/api/camera", name="Main gate", source="samples/cam1.mp4"))
    print(call("/api/guards", name="Ali Raza", username="ali", zone="Main gate", status="On shift", step="1", cams="Main gate"))
    subprocess.run(["adb", "install", "-r", APK], check=True); sh("settings", "put", "system", "screen_off_timeout", "1800000")
    api = int(sh("getprop", "ro.build.version.sdk")); print("Android API", api, sh("dumpsys", "package", "com.google.android.webview").split("versionName=")[-1][:20])
    sh("am", "start", "-n", f"{PKG}/.MainActivity")

    find("Connect to CamGuard"); time.sleep(12); find("Connect to CamGuard"); shot("connect")
    tap(":id/addr"); sh("input", "text", "example.com"); tap("^Connect$", cls="Button")
    find("No CamGuard server answered", wait=60); ok("another website is refused")
    tap(":id/addr"); sh("input", "keycombination", "113", "29") if api >= 31 else [sh("input", "keyevent", "67") for _ in range(12)]; sh("input", "keyevent", "67")
    sh("input", "text", "10.0.2.2"); tap("^Connect$", cls="Button")
    find("[Uu]sername", wait=60); ok("typing only the IP finds the server and opens the sign-in page"); shot("sign-in")

    sign_in("ali")
    if api >= 33:
        find("^Allow$")
        for _ in range(4):                                  # Android ignores a press made while the question is still opening
            time.sleep(1.5); n = find("^Allow$", wait=2, must=False)
            if not n: break
            sh("input", "tap", str(n["x"]), str(n["y"]))
        ok("asks to allow notifications")
    n = find("Let alerts ring while", wait=40, must=False)
    if n: shot("battery"); tap("^(ALLOW|Allow)$"); time.sleep(2); tap("^(ALLOW|Allow)$", wait=10, must=True)
    find("Now|All clear|History"); shot("guard-home"); ok("guard signed in")
    until(lambda: PKG in sh("dumpsys", "deviceidle", "whitelist"), "battery exemption granted", 10)
    until(lambda: "On shift. This phone rings" in notes(), "watching for alerts")

    iid = call("/api/sim/drill", cam="")["id"]; until(lambda: stage(iid) == "dispatched", "drill 1 sent to the guard")
    find("DRILL"); time.sleep(6); shot("guard-alert-open"); assert not ringing(); ok("app on screen: the page shows it, no second ring")
    sh("input", "keyevent", "3"); until(ringing, "app left without answering: the phone rings"); time.sleep(1); shot("rings-over-home")
    call(f"/api/incident/{iid}/stage", stage="acknowledged"); until(lambda: not ringing(), "answered elsewhere: ringing stops")

    sh("locksettings", "set-pin", "1234"); sh("input", "keyevent", "223"); time.sleep(3)
    iid = call("/api/sim/drill", cam="")["id"]; t = time.time(); until(ringing, "locked phone rings"); print("rang after", round(time.time() - t, 1), "s")
    find("on my way", wait=20); time.sleep(1); shot("locked-alarm"); ok("alarm screen over the lock screen")
    tap("on my way"); until(lambda: stage(iid) == "acknowledged", "I'm on my way reaches the server from the lock screen"); until(lambda: not ringing(), "ringing stops")
    sh("input", "keyevent", "224"); sh("wm", "dismiss-keyguard"); time.sleep(1); sh("input", "text", "1234"); sh("input", "keyevent", "66"); sh("locksettings", "clear", "--old", "1234"); time.sleep(2)

    sh("input", "keyevent", "223"); sh("dumpsys", "battery", "unplug"); print("doze:", sh("dumpsys", "deviceidle", "force-idle").strip()); time.sleep(5)
    iid = call("/api/sim/drill", cam="")["id"]; until(ringing, "rings in deep sleep (Doze)", 60)
    sh("dumpsys", "deviceidle", "unforce"); sh("dumpsys", "battery", "reset"); sh("input", "keyevent", "224"); sh("wm", "dismiss-keyguard"); call(f"/api/incident/{iid}/stage", stage="acknowledged"); until(lambda: not ringing(), "stops")

    server.send_signal(signal.SIGINT); server.wait(20); until(lambda: "New alerts cannot reach this phone" in notes(), "server down: the phone says so", 90)
    sh("am", "start", "-n", f"{PKG}/.MainActivity"); time.sleep(3); shot("server-down"); start(); call("/api/login", username="sara", password=PW)
    until(lambda: "On shift. This phone rings" in notes(), "server back: watching again, still signed in", 60)

    sh("am", "force-stop", PKG); sh("am", "start", "-n", f"{PKG}/.MainActivity"); find("Now|History"); ok("still signed in after the app is killed")
    tap("^Report$"); time.sleep(2); shot("report"); tap("photo"); time.sleep(4); shot("photo-chooser"); sh("input", "keyevent", "4"); time.sleep(2)
    if not find("^Report$", wait=5, must=False): sh("input", "keyevent", "4")
    tap("^Me$"); time.sleep(2); shot("me"); n = find("Sign out", wait=5, must=False)
    if not n: sh("input", "swipe", "500", "1600", "500", "300"); time.sleep(1)
    tap("Sign out"); until(lambda: "On shift. This phone rings" not in notes(), "signing out stops the alerts", 30)
    sign_in("sara"); time.sleep(6); shot("admin-home"); until(lambda: "New alerts show here" in notes(), "administrator signed in and watching", 60)
    sh("input", "keyevent", "3"); time.sleep(9); iid = call("/api/sim/drill", cam="")["id"]; until(lambda: "channel=news" in notes(), "administrator gets a notification", 40); shot("admin-notification")
    print("ALL PASSED")


def health():
    """What was alive when the test failed: the emulator, the app, the server."""
    def run(*a):
        try: r = subprocess.run(a, capture_output=True, text=True, errors="replace", timeout=20); return (r.stdout + r.stderr).strip()
        except Exception as e: return type(e).__name__
    log = [x for x in open(f"{OUT}/logcat.txt", errors="replace") if re.search(r"FATAL|Fatal signal|lowmemorykiller|am_crash|ANR in|WATCHDOG|Process .* has died|" + re.escape(PKG), x)]
    return "\n".join(["adb: " + run("adb", "devices")[-60:], "emulator: " + run("sh", "-c", "ps axo pid,stat,rss,comm | grep -i qemu"), "memory: " + run("sh", "-c", "free -m | sed -n 2p"), "app: " + run("adb", "shell", "pidof", PKG),
        "server exit: " + str(server and server.poll()), "log:"] + [x.strip()[:170] for x in log[-12:]])


def note(kind, text): print(f"::{kind} title=Phone test::" + text[-3500:].replace("%", "%25").replace("\r", "").replace("\n", "%0A"), flush=True)      # shown on the run's summary page


def stuck(*_): raise TimeoutError("the test took more than 15 minutes; the last step above is where it stopped")


logcat = subprocess.Popen(["adb", "logcat"], stdout=open(f"{OUT}/logcat.txt", "w"), stderr=subprocess.DEVNULL)
signal.signal(signal.SIGALRM, stuck); signal.alarm(900)
try: main(); note("notice", "ALL PASSED\n" + "\n".join(PASSED))
except BaseException as e: note("warning", health()); note("error", f"{type(e).__name__}: {e}\nPassed before that:\n" + "\n".join(PASSED)); raise
finally:
    signal.alarm(0)
    logcat.kill()
    if server: server.kill()
