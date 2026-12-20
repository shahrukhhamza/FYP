"""Download real sample footage for demos and testing (about 65 MB).

    python tools/get_demo_clips.py

The clips go to samples/real/. They are not part of the repository; run this once on each laptop.
Then add each one in CamGuard: Cameras, Add a camera, and either upload the clip or type its full path
as the video source. Uploaded clips loop and count as test cameras, not real ones.

Sources and licences (say this in the report if you show the footage):
- Intel IoT DevKit sample videos, CC BY 4.0: https://github.com/intel-iot-devkit/sample-videos
- OpenCV sample data (vtest.avi), Apache 2.0: https://github.com/opencv/opencv/tree/4.x/samples/data
"""
import os
import sys
import urllib.request

INTEL = "https://raw.githubusercontent.com/intel-iot-devkit/sample-videos/master/"
CLIPS = [
    # (file name, url, suggested camera name)
    ("gate_street.avi", "https://raw.githubusercontent.com/opencv/opencv/4.x/samples/data/vtest.avi", "Main gate"),
    ("corridor.mp4", INTEL + "face-demographics-walking.mp4", "Block A corridor"),
    ("service_yard.mp4", INTEL + "worker-zone-detection.mp4", "Service yard"),
    ("common_room.mp4", INTEL + "people-detection.mp4", "Common room"),
    ("store_room.mp4", INTEL + "store-aisle-detection.mp4", "Store room"),
    ("control_desk.mp4", INTEL + "classroom.mp4", "Control desk (role Desk)"),
    ("parking.mp4", INTEL + "person-bicycle-car-detection.mp4", "Parking"),
    ("walk_in.mp4", INTEL + "one-by-one-person-detection.mp4", "Entrance"),
]


def main():
    out = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "samples", "real")
    os.makedirs(out, exist_ok=True)
    for name, url, cam in CLIPS:
        path = os.path.join(out, name)
        if os.path.exists(path) and os.path.getsize(path) > 0:
            print(f"have  {name:18} -> {cam}")
            continue
        print(f"get   {name:18} ...", end="", flush=True)
        try:
            urllib.request.urlretrieve(url, path + ".part")
            os.replace(path + ".part", path)
            print(f" {os.path.getsize(path) // 1_000_000} MB -> {cam}")
        except Exception as e:  # keep going so one bad link does not stop the rest
            print(f" failed: {e}")
            if os.path.exists(path + ".part"):
                os.remove(path + ".part")
    print(f"\nDone. Clips are in {out}")
    print("Add them in CamGuard: Cameras, Add a camera, then upload the clip or paste its full path as the source.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
