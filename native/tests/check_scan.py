#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Stephen Paul
"""The native Scan all screen and its Hunt, against the stand-in server (tests/fakehub.py): the made-up kit has no
sweep. The scan's data is made up here; what the screen asks the server to do is read back from the stand-in.

  python3 tests/check_scan.py /path/to/spectral-native [SHOTS_DIR]
"""
import json
import os
import subprocess
import sys
import tempfile
import threading
import time

APP = sys.argv[1]
SHOTS = sys.argv[2] if len(sys.argv) > 2 else "/tmp/native-shots"
HERE = os.path.dirname(os.path.abspath(__file__))
PORT = 18090
T = tempfile.mkdtemp()
STATE, ACTIONS = T + "/state.json", T + "/actions.jsonl"
os.makedirs(SHOTS, exist_ok=True)
fails = 0


def check(name, ok, detail=""):
    global fails
    print("%s  %s%s" % ("PASS" if ok else "FAIL", name, ("  (" + str(detail) + ")") if detail and not ok else ""))
    fails += 0 if ok else 1


def state(mode, signals=None, **more):
    now = time.time()
    data = None
    if mode == "survey":
        data = {"pass": 3, "current": "70 cm", "sdr": True, "signals": signals or [],
                "wifi": {"total": 12, "bands": {"2.4 GHz": 8, "5 GHz": 4}}, "bt": {"total": 5, "close": 1, "near": 2, "far": 2},
                "lora": {"on": True, "nodes": 3}, "fm": 21, "tv": 4, "cell": 9}
        data.update(more)
    s = {"mode": {"mode": mode, "detail": "", "since": now}, "running": [], "now": now, "data": data,
         "kit": {"t": now, "rails": {"SDR": True}, "mesh": "off", "wifi": {}, "bat": {}}}
    with open(STATE + ".tmp", "w") as f:
        json.dump(s, f)
    os.replace(STATE + ".tmp", STATE)


def sig(f, db, label, age=0, first=600):
    now = time.time()
    return {"f": f, "band": "x", "label": label, "db": db, "max": db, "first": now - first, "last": now - age, "seen": 3}


def forget():
    try:
        os.remove(ACTIONS)
    except OSError:
        pass


def actions():
    try:
        return [json.loads(x) for x in open(ACTIONS) if x.strip()]
    except OSError:
        return []


def run(steps, later=None):
    """later: [(seconds, function)] run beside the program, to change the made-up state while it looks."""
    for secs, fn in later or []:
        threading.Timer(secs, fn).start()
    cmd = ["xvfb-run", "-a", "-s", "-screen 0 1280x720x16", APP, "--hub", "127.0.0.1:%d" % PORT, "--scale", "1.5", "--screen", "scan",
           "--run", ";".join(steps + ["quit"])]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    return r.returncode, r.stderr


def shot(name):
    return "shot %s/%s.png" % (SHOTS, name)


hub = subprocess.Popen([sys.executable, HERE + "/fakehub.py", str(PORT), STATE, ACTIONS])
time.sleep(0.8)
try:
    BASE = [sig(162550000, 14, "NOAA weather radio"), sig(433920000, 31, "433 MHz device"), sig(462562500, 22, "FRS / GMRS", age=90)]

    # 1. not scanning: A starts it
    state("idle")
    rc, err = run(["wait 1500", shot("scan-start"), "key a", "wait 800"])
    check("the program runs against the stand-in", rc == 0 and "TypeError" not in err and "qrc:/" not in err, err[-400:])
    check("Scan all: A starts the scan", {"a": "tool", "tool": "survey"} in actions(), actions())

    # 2. scanning: the list; A on a signal tunes the receiver to it and opens Listen
    state("survey", BASE)
    forget()
    rc, err = run(["wait 2500", shot("scan-list"), "key down", "key down", "key a", "wait 800", shot("scan-to-listen")])
    a = actions()
    check("A on the second signal asks for that frequency", any(x.get("a") == "tune" and abs(x.get("mhz", 0) - 433.92) < 1e-6 for x in a), a)
    check("no QML errors on the list", "TypeError" not in err and "ReferenceError" not in err and "qrc:/" not in err, err[-400:])

    # 3. Hunt: started from its row; a signal that appears afterwards is the only one listed, and is in the log
    state("survey", BASE)
    forget()
    rc, err = run(["wait 2500", "key a", "wait 400", shot("hunt-menu"), "key up", "key up", "key up", "key a", "wait 3500", shot("hunt-on"), "wait 4000", shot("hunt-new"),
                   "key down", "key a", "wait 800"],
                  later=[(9.0, lambda: state("survey", BASE + [sig(146520000, 27, "2 m calling", first=1)]))])
    a = actions()
    check("Hunt on, new only: the one new signal is the first row, and A tunes to it", any(x.get("a") == "tune" and abs(x.get("mhz", 0) - 146.52) < 1e-6 for x in a), a)
    check("no QML errors while hunting", "TypeError" not in err and "ReferenceError" not in err and "qrc:/" not in err, err[-400:])

    # 4. Y stops the radio; B goes back to Home
    forget()
    rc, err = run(["wait 2000", "key y", "wait 600", "key b", "wait 600", shot("scan-back-home")])
    check("Y asks the server to stop the radio", {"a": "quiet"} in actions(), actions())
finally:
    hub.terminate()
print("%d failed" % fails if fails else "all passed")
sys.exit(1 if fails else 0)
