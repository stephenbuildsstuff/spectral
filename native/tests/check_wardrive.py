#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Stephen Paul
"""The native survey log (wardrive) screen against the stand-in server (tests/fakehub.py). Every network name,
address and position below is made up. The point of most checks: starting a survey asks first in the page's own
words, and nothing else on the screen sends the kit anything.

  python3 tests/check_wardrive.py /path/to/spectral-native [SHOTS_DIR]
"""
import json
import os
import subprocess
import sys
import tempfile
import time

APP = sys.argv[1]
SHOTS = sys.argv[2] if len(sys.argv) > 2 else "/tmp/native-shots"
HERE = os.path.dirname(os.path.abspath(__file__))
PORT = 18105
T = tempfile.mkdtemp()
STATE, ACTIONS = T + "/state.json", T + "/actions.jsonl"
os.makedirs(SHOTS, exist_ok=True)
fails = 0
now = time.time()


def check(name, ok, detail=""):
    global fails
    print("%s  %s%s" % ("PASS" if ok else "FAIL", name, ("  (" + str(detail) + ")") if detail and not ok else ""))
    fails += 0 if ok else 1


FIX = {"lat": 51.47002, "lon": -0.45410, "mode": 3, "sats": 11, "acc": 4.5}
DEVS = [                                              # all made up: no real network, address or place
    {"id": "4f2a1", "p": "a4:2b:8c", "k": "wifi", "n": "Mallard Hall", "sec": "wpa", "ch": 6, "band": "2.4",
     "r": -58, "best_r": -51, "lat": 51.47010, "lon": -0.45399, "rows": 3, "mk": "Ubiquiti", "age": 2.1},
    {"id": "90bd3", "p": "7c:df:a1", "k": "wifi", "n": "", "sec": "open", "ch": 11, "band": "2.4",
     "r": -71, "best_r": -68, "lat": 51.47025, "lon": -0.45440, "rows": 1, "mk": "TP-Link", "age": 5.0},
    {"id": "11c07", "p": "d0:03:4b", "k": "wifi", "n": "Site-Office-5G", "sec": "wpa3", "ch": 44, "band": "5",
     "r": -63, "best_r": -60, "lat": 51.46990, "lon": -0.45470, "rows": 2, "mk": "Cisco", "age": 1.4},
    {"id": "77e55", "p": "4c:11:ae", "k": "ble", "n": "Tile Mate", "sec": "ble", "ch": None, "band": "",
     "r": -79, "best_r": -74, "lat": None, "lon": None, "rows": 0, "mk": "private address", "age": 9.0},
]
TRACK = [[51.46980, -0.45480], [51.46995, -0.45455], [51.47012, -0.45420], [51.47025, -0.45398]]


def state(on=False, ok=True, fix=FIX, err="", last=None, full=False, listening=True, rows=14, nofix=0):
    s = {"mode": {"mode": "idle", "detail": "", "since": now}, "running": [], "now": time.time(), "data": None,
         "pos": {"lat": 51.47, "lon": -0.454},
         "kit": {"t": now, "rails": {"GPS": True}, "bat": {"pct": 70, "status": "discharging"}, "temp_c": 40.0,
                 "gps": fix},
         "wd": {"ok": ok, "on": on, "err": err, "last": last}}
    if on:
        s["wd"].update(secs=742, rows=rows, wifi=3, ble=1, placed=3, fix=bool(fix))
        s["wardrive"] = {"on": True, "ok": ok, "secs": 742, "heard": 61, "nofix": nofix, "full": full,
                         "counts": {"wifi": 3, "ble": 1, "open": 1, "wep": 0, "wpa": 1, "wpa3": 1, "placed": 3, "named": 3},
                         "devs": DEVS, "track": TRACK, "fix": fix, "rows": rows, "file": "survey-20261213.csv",
                         "err": err, "listening": listening, "last": last, "dir": "/home/kali/wardrive", "step_m": 15}
    else:
        s["wardrive"] = {"on": False, "ok": ok, "err": err, "last": last, "fix": fix, "dir": "/home/kali/wardrive", "step_m": 15}
    json.dump(s, open(STATE, "w"))


def actions():
    try:
        return [json.loads(x) for x in open(ACTIONS) if x.strip()]
    except OSError:
        return []


def forget():
    try:
        os.remove(ACTIONS)
    except OSError:
        pass


def run_(steps):
    cmd = ["xvfb-run", "-a", "-s", "-screen 0 1280x720x16", APP, "--hub", "127.0.0.1:%d" % PORT, "--scale", "1.5",
           "--screen", "wardrive", "--run", ";".join(steps + ["quit"])]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=120, env=dict(os.environ, SPECTRAL_NATIVE_AWAKE="1"))
    return r.returncode, r.stderr


def shot(name):
    return "shot %s/%s.png" % (SHOTS, name)


def clean(err):
    return "TypeError" not in err and "ReferenceError" not in err and "qrc:/" not in err


hub = subprocess.Popen([sys.executable, HERE + "/fakehub.py", str(PORT), STATE, ACTIONS])
time.sleep(0.8)
try:
    # 1. before it is started: the GPS line, and looking sends nothing
    state(); forget()
    rc, err = run_(["wait 2500", shot("wardrive-idle")])
    check("the program runs", rc == 0 and clean(err), err[-600:])
    check("looking sends nothing", actions() == [], actions())

    # 2. starting asks first, in the page's words, and Cancel sends nothing
    state(); forget()
    rc, err = run_(["wait 2500", "key a", "wait 500", shot("wardrive-ask"), "key a", "wait 400"])
    check("A on Start asks first; the box opens on Cancel, so A again sends nothing", actions() == [], actions())
    state(); forget()
    rc, err = run_(["wait 2500", "key a", "wait 500", "key right", "key a", "wait 500"])
    check("Yes starts the survey", actions() == [{"a": "wardrive", "cmd": "on"}], actions())

    # 3. no fix: it says so, and the start box says it will write nothing down
    state(fix=None); forget()
    rc, err = run_(["wait 2500", shot("wardrive-nofix"), "key a", "wait 500", shot("wardrive-nofix-ask"), "key a", "wait 300"])
    check("with no GPS fix the screen says nothing is written down, and still sends nothing by itself", actions() == [] and clean(err), (actions(), err[-300:]))

    # 4. not installed: it says so and A starts nothing
    state(ok=False); forget()
    rc, err = run_(["wait 2500", shot("wardrive-missing"), "key a", "wait 500", "key a", "wait 300"])
    check("not installed: A starts nothing", actions() == [], actions())

    # 5. the logs button goes to Files and sends nothing
    state(); forget()
    rc, err = run_(["wait 2500", "key down", "wait 200", "key a", "wait 700", shot("wardrive-logs")])
    check("The logs opens Files and sends nothing", actions() == [] and clean(err), (actions(), err[-300:]))

    # 6. running: the map, the counts, the list
    state(on=True, last={"words": "9 networks and 2 Bluetooth devices, 7 placed"}); forget()
    rc, err = run_(["wait 3000", shot("wardrive-run")])
    check("the running screen draws", rc == 0 and clean(err), err[-600:])
    check("looking at a running survey sends nothing", actions() == [], actions())

    # 7. walking the list and the map keys send nothing; A on a device only moves the map
    state(on=True); forget()
    rc, err = run_(["wait 3000", "key down", "key down", "wait 200", "key a", "wait 400", shot("wardrive-centred"),
                    "key right", "key right", "key left", "wait 300", "key down", "wait 200", "key a", "wait 400"])
    check("▲▼ and ◀▶ and A on a device send the kit nothing", actions() == [] and clean(err), (actions(), err[-400:]))

    # 8. a device with no position says so rather than moving the map
    state(on=True); forget()
    rc, err = run_(["wait 3000"] + ["key down"] * 5 + ["wait 200", "key a", "wait 500", shot("wardrive-noplace")])
    check("a device heard with no fix of its own says so", actions() == [], actions())

    # 9. Stop is the first row: A on it stops the survey
    state(on=True); forget()
    rc, err = run_(["wait 3000", "key a", "wait 600"])
    check("A on Stop stops the survey", actions() == [{"a": "wardrive", "cmd": "off"}], actions())

    # 10. the trouble lines: no fix while running, a full file, an error, a listener that stopped
    state(on=True, fix=None, nofix=47, rows=0); forget()
    rc, err = run_(["wait 3000", shot("wardrive-run-nofix")])
    check("running with no fix: it says what was heard and that nothing was written down", clean(err) and actions() == [], (actions(), err[-300:]))
    state(on=True, full=True, listening=False, err="the disk is full"); forget()
    rc, err = run_(["wait 3000", shot("wardrive-trouble")])
    check("full, the listener stopped and an error all show", clean(err) and actions() == [], (actions(), err[-300:]))

    # 11. B goes back without stopping the survey (it keeps running while other screens are used)
    state(on=True); forget()
    rc, err = run_(["wait 3000", "key b", "wait 500"])
    check("B leaves the screen and stops nothing", actions() == [], actions())

    # 12. Y is the radio's own stop, as everywhere else
    state(on=True); forget()
    rc, err = run_(["wait 3000", "key y", "wait 500"])
    check("Y stops the radio, not the survey", actions() == [{"a": "quiet"}], actions())
finally:
    hub.terminate()
print("%d failed" % fails if fails else "all passed")
sys.exit(1 if fails else 0)
