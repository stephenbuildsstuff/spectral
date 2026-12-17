#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Stephen Paul
"""The native Satellites and Sensors screens against the stand-in server (tests/fakehub.py). Made-up passes,
pictures and sensors; what the screens ask of the server is read back.

  python3 tests/check_more.py /path/to/spectral-native [SHOTS_DIR]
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
PORT = 18095
T = tempfile.mkdtemp()
STATE, ACTIONS = T + "/state.json", T + "/actions.jsonl"
os.makedirs(SHOTS, exist_ok=True)
fails = 0


def check(name, ok, detail=""):
    global fails
    print("%s  %s%s" % ("PASS" if ok else "FAIL", name, ("  (" + str(detail) + ")") if detail and not ok else ""))
    fails += 0 if ok else 1


def state(mode="idle", data=None, sat=None, detail=""):
    now = time.time()
    s = {"mode": {"mode": mode, "detail": detail, "since": now}, "running": [], "now": now, "data": data, "sat": sat,
         "satb": {"installed": True, "rec": None, "next": (sat or {}).get("passes", [None])[0] if sat else None},
         "kit": {"t": now, "rails": {"SDR": True}, "mesh": "off", "wifi": {}, "bat": {}}}
    with open(STATE + ".tmp", "w") as f:
        json.dump(s, f)
    os.replace(STATE + ".tmp", STATE)


def forget():
    for p in (ACTIONS, STATE + ".imgs"):
        try:
            os.remove(p)
        except OSError:
            pass


def lines(path):
    try:
        return [x.strip() for x in open(path) if x.strip()]
    except OSError:
        return []


def actions():
    return [json.loads(x) for x in lines(ACTIONS)]


def run(screen, steps):
    cmd = ["xvfb-run", "-a", "-s", "-screen 0 1280x720x16", APP, "--hub", "127.0.0.1:%d" % PORT, "--scale", "1.5", "--screen", screen, "--run", ";".join(steps + ["quit"])]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    return r.returncode, r.stderr


def shot(name):
    return "shot %s/%s.png" % (SHOTS, name)


def clean(err):
    return "TypeError" not in err and "ReferenceError" not in err and "qrc:/" not in err


now = time.time()
PASSES = [{"id": "p1", "sat": "Meteor-M2 3", "aos": now + 1800, "los": now + 2700, "max_el": 47.0, "secs": 900, "dir": "south to north", "day": True, "note": "", "mark": None},
          {"id": "p2", "sat": "Meteor-M2 4", "aos": now + 9000, "los": now + 9800, "max_el": 18.0, "secs": 800, "dir": "north to south", "day": False, "note": "weak", "mark": "picked"}]
SAT = {"auto": False, "min_el": 25, "can_record": True, "passes": PASSES, "satdump": True, "tle": {"age": 3600, "state": "ok", "src": "gps"},
       "gallery": [{"dir": "cap1", "sat": "Meteor-M2 3", "start": now - 86400, "imgs": [{"f": "cap1/a.png"}, {"f": "cap1/b.png"}, {"f": "cap1/c.png"}]}]}

hub = subprocess.Popen([sys.executable, HERE + "/fakehub.py", str(PORT), STATE, ACTIONS])
time.sleep(0.8)
try:
    # 1. Satellites: asked for only here; A on a pass picks it, on a picked one lets it go
    state(sat=SAT); forget()
    rc, err = run("sat", ["wait 3000", shot("sat"), "key a", "wait 300", "key down", "key a", "wait 400"])
    a = actions()
    check("the program runs", rc == 0 and clean(err), err[-500:])
    check("the passes are asked for with the state (sat=1)", open(STATE + ".query").read() == "sat=1", open(STATE + ".query").read())
    check("A on a pass asks to record it; on one already picked, not to", a == [{"a": "sat_pick", "id": "p1", "on": True}, {"a": "sat_pick", "id": "p2", "on": False}], a)
    check("the pictures' thumbnails come from the server", len(lines(STATE + ".imgs")) >= 3, lines(STATE + ".imgs"))

    # 2. the buttons: auto, the height menu, the next pass
    state(sat=SAT); forget()
    rc, err = run("sat", ["wait 2500", "key up", "key a", "wait 300", "key right", "key a", "wait 400", shot("sat-min"), "key down", "key a", "wait 400", "key right", "key a", "wait 400"])
    a = actions()
    check("Auto record, the height (30° from the menu) and Record the next pass", a == [{"a": "sat_auto", "on": True}, {"a": "sat_min", "v": 30}, {"a": "sat_pick", "id": "p1", "on": True}], a)

    # 3. the pictures: looked at one by one; Delete asks first
    state(sat=SAT); forget()
    rc, err = run("sat", ["wait 2500", "key right", "key a", "wait 300", shot("sat-capture-menu"), "key a", "wait 1200", shot("sat-picture"), "key right", "wait 800", "key b", "wait 300",
                          "key a", "wait 300", "key down", "key a", "wait 300", shot("sat-delete-ask"), "key a", "wait 300", "key a", "wait 300", "key down", "key a", "wait 300", "key right", "key a", "wait 400"])
    a = actions()
    check("looking at pictures asks nothing; Delete asks first (Cancel keeps them), then Yes deletes", a == [{"a": "sat_del", "dir": "cap1"}], a)
    check("no QML errors on Satellites", clean(err), err[-500:])

    # 4. a kit that cannot record: pass times only, nothing to press
    state(sat=dict(SAT, can_record=False)); forget()
    rc, err = run("sat", ["wait 2500", shot("sat-times-only"), "key up", "key a", "wait 400"])
    check("a kit that cannot record: A on a pass asks for nothing", actions() == [], actions())

    # 5. Sensors: a frequency starts it; the list shows what was heard
    state(); forget()
    rc, err = run("sensors", ["wait 2000", shot("sensors-start"), "key right", "key a", "wait 500"])
    check("Sensors: the second frequency starts rtl_433 on 315 MHz", actions() == [{"a": "tool", "tool": "sensors", "arg": 315.0}], actions())
    devs = {"packets": 57, "devices": [{"model": "Made-up-TH", "last": now - 4, "count": 12, "fields": {"temperature_C": 21.5, "humidity": 40, "battery_ok": 1}},
                                        {"model": "Made-up-TPMS", "last": now - 70, "count": 3, "fields": {"pressure_kPa": 230, "temperature_C": 30}}]}
    state("sensors", devs, detail="433.92 MHz"); forget()
    rc, err = run("sensors", ["wait 2500", shot("sensors-list"), "key a", "key y", "wait 400"])
    check("Sensors running: A does nothing, Y stops the radio", actions() == [{"a": "quiet"}] and clean(err), (actions(), err[-400:]))
finally:
    hub.terminate()
print("%d failed" % fails if fails else "all passed")
sys.exit(1 if fails else 0)
