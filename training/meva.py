"""MEVA: many hours of ordinary CCTV (Kitware and IARPA, CC BY 4.0). People act out everyday things at a school, a bus station and a hospital,
so every fight or weapon alarm in it is false. Every second camera is for training, the others are only for counting false alarms."""
import os, random, re, subprocess, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor

WEB = "https://mevadata-public-01.s3.amazonaws.com/"
DAYS = ("2018-03-07", "2018-03-11", "2018-03-12", "2018-03-13", "2018-03-15")
cam_of = lambda key: key.split(".")[-3]


def listing(days=DAYS):
    """[(key, size)] of the five-minute recordings."""
    keys = []
    for day in days:
        more = ""
        while True:
            q = urllib.parse.urlencode({"list-type": 2, "prefix": f"drops-123-r13/{day}/", **({"continuation-token": more} if more else {})})
            with urllib.request.urlopen(f"{WEB}?{q}", timeout=60) as r: x = r.read().decode()
            keys += [(k, int(z)) for k, z in re.findall(r"<Key>([^<]*[.]avi)</Key>.*?<Size>(\d+)", x)]
            m = re.search(r"<NextContinuationToken>([^<]*)", x)
            if not m: break
            more = m[1]
    return keys


def cameras(keys): return sorted({cam_of(k) for k, _ in keys})


def training_recordings(d, n, seed):
    """Downloads n recordings of the training cameras one after the other and deletes each when the caller is done with it. Yields (key, file)."""
    keys = listing(); cams = cameras(keys)[::2]; keys = [k for k, z in keys if cam_of(k) in cams and z > 5e6]; random.Random(seed).shuffle(keys); os.makedirs(d, exist_ok=True)

    def fetch(k):
        f = f"{d}/{os.path.basename(k)}"; return k, f if subprocess.run(["curl", "-sf", "--retry", "3", "-o", f, WEB + k]).returncode == 0 else None
    keys = keys[:n]
    with ThreadPoolExecutor(3) as ex:                                             # a few are fetched ahead; the disk never holds more than that
        ahead = [ex.submit(fetch, k) for k in keys[:4]]; nxt = 4
        while ahead:
            k, f = ahead.pop(0).result()
            if nxt < len(keys): ahead.append(ex.submit(fetch, keys[nxt])); nxt += 1
            if f: yield k, f; os.remove(f)
