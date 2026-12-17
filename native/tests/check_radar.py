#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Stephen Paul
"""The native Radar screen against the stand-in server (tests/fakehub.py). Made-up devices, tags and movement;
what the screen asks of the server is read back. Nothing here can transmit: there is no radio behind the server.
The point of most checks: what sends anything, or takes the Wi-Fi off its network, asks first and opens on Cancel.

  python3 tests/check_radar.py /path/to/spectral-native [SHOTS_DIR]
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
PORT = 18096
T = tempfile.mkdtemp()
STATE, ACTIONS = T + "/state.json", T + "/actions.jsonl"
os.makedirs(SHOTS, exist_ok=True)
fails = 0


def check(name, ok, detail=""):
    global fails
    print("%s  %s%s" % ("PASS" if ok else "FAIL", name, ("  (" + str(detail) + ")") if detail and not ok else ""))
    fails += 0 if ok else 1


def state(radar, tags=None):
    now = time.time()
    s = {"mode": {"mode": "idle", "detail": "", "since": now}, "running": [], "now": now, "data": None, "radar": radar,
         "tags": tags if tags is not None else {"ok": True, "state": "idle", "secs": [5, 30, 12]},
         "kit": {"t": now, "rails": {"SDR": True}, "mesh": "off", "wifi": {"conn": "made-up-net"}, "bat": {}}}
    with open(STATE + ".tmp", "w") as f:
        json.dump(s, f)
    os.replace(STATE + ".tmp", STATE)


def forget():
    for p in (ACTIONS, STATE + ".asked"):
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


def run(steps):
    cmd = ["xvfb-run", "-a", "-s", "-screen 0 1280x720x16", APP, "--hub", "127.0.0.1:%d" % PORT, "--scale", "1.5", "--screen", "radar", "--run", ";".join(steps + ["quit"])]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    return r.returncode, r.stderr


def shot(name):
    return "shot %s/%s.png" % (SHOTS, name)


def clean(err):
    return "TypeError" not in err and "ReferenceError" not in err and "qrc:/" not in err


def go(n):                                   # the buttons, in order: 0 Link, 1 Bluetooth, 2 Sensing, 3 Tags only, 4 Wi-Fi, 5 Sound,
    return ["key right"] * n                 # 6 Flock, 7 Wi-Fi scan, 8 Monitor, 9 Sensitivity, 10 Beep, 11 Ring all, 12 Boost, 13 Relearn


YES = ["key right", "key a", "wait 400"]     # a yes/no box opens on Cancel: Right, then A, is Yes
TO_LIST = go(13) + ["key down", "wait 200"]

SEP = {"key": "b-sep", "id": "c3a1", "k": "find-my", "m": 1.4, "r": -58, "age": 1, "n": "", "h": "Apple", "tag": {"sep": True, "proto": "find-my", "bw": "full"}}
OWN = {"key": "b-own", "id": "77f0", "k": "find-my", "m": 4.0, "r": -70, "age": 2, "n": "", "h": "Apple", "tag": {"sep": False, "proto": "find-my"}}
BLE = {"key": "b-ble", "id": "5d20", "k": "ble", "m": 2.2, "r": -63, "age": 0, "n": "Made-up Buds", "h": ""}
AP = {"key": "w-ap", "id": "aa01", "k": "wifi", "m": 8.0, "r": -72, "age": 3, "n": "made-up-net", "h": "Made-up Networks"}
FLK = {"key": "w-flk", "id": "fl01", "k": "wifi", "m": 22.0, "r": -84, "age": 2, "n": "", "h": "", "fl": {"lv": "high", "s": 9, "p": "aa:bb:cc"}}
MOTION = {"state": "still", "sens": "normal", "use": {"wifi": True, "ble": True}, "by": {}, "wifi": {"level": -52.0}, "ble": {"steady": 3}, "score": 0, "boost": False,
          "spark": [-52, -53, -52, -51, -52, -54, -52], "moving": [[20, "w"], [21, "wb"]], "events": [], "ble_hits": []}
CSI = {"installed": True, "state": "off", "other": "the USB network adapter"}
FLOCK = {"ok": True, "on": False, "probe_on": False, "probe": {"installed": True, "state": "off", "hits": []}}
MON = {"on": False, "state": "off", "devs": []}


def radar(devs=None, **over):
    r = {"on": True, "info": "listening", "devs": sorted(devs if devs is not None else [SEP, BLE, OWN, AP], key=lambda d: d["m"]),
         "motion": MOTION, "csi": CSI, "flock": FLOCK, "mon": MON}
    r.update(over)
    return r


CARD = {"who": "Apple Find My tag", "prefix": "c3", "id": "a1", "seen_secs": 5400, "count": 41, "here": True, "away": "2 h", "places": 3, "spread_m": 2400, "batt": "full",
        "conf": "high", "conf_word": "FOLLOWING YOU", "why": ["away from its owner for 2 h", "heard at 3 places"], "maybe": "it says it is separated", "rssi": -58, "trend": "steady",
        "watched": False, "ignored": False, "snoozed": 0}
with open(STATE + ".devs", "w") as f:
    json.dump({"b-sep": {"title": "FIND MY TAG", "name": "AirTag c3a1", "k": "find-my", "tagcard": CARD, "hist": [[50, -60], [30, -57], [10, -58], [1, -58]],
                         "sections": [["Signal", [["Now", "-58 dBm"], ["Distance", "about 1.4 m"]]], ["Advertisement", [["Status", "separated"], ["Data", "07 19 " * 12]]]]},
               "b-ble": {"title": "BLUETOOTH", "name": "Made-up Buds", "k": "ble", "hist": [], "sections": [["Signal", [["Now", "-63 dBm"]]]]}}, f)

hub = subprocess.Popen([sys.executable, HERE + "/fakehub.py", str(PORT), STATE, ACTIONS])
time.sleep(0.8)
try:
    # 1. it opens, asks for the radar with the state, and the plain buttons
    state(radar()); forget()
    rc, err = run(["wait 3000", shot("radar")] + go(3) + ["key a", "wait 300", shot("radar-tags-only"), "key a", "key right", "key a", "wait 300", shot("radar-wifi"), "key right", "key right", "key right", "key a", "wait 300",
                   "key right", "key right", "key a", "wait 300"] + go(4) + ["key a", "wait 400"])
    a = actions()
    check("the program runs", rc == 0 and clean(err), err[-600:])
    check("the radar is asked for with the state (radar=1)", open(STATE + ".query").read() == "radar=1", open(STATE + ".query").read())
    check("Tags only and Wi-Fi ask the server nothing; Wi-Fi scan, Sensitivity (normal to high) and Relearn do",
          a == [{"a": "radar_wifi"}, {"a": "radar_motion", "sens": "high"}, {"a": "radar_motion", "relearn": True}], a)

    # 1b. Sound: the window's own beeps, so the server is never asked anything; it says what it will do
    state(radar()); forget()
    rc, err = run(["wait 2500"] + go(5) + [shot("radar-sound-off"), "key a", "wait 600", shot("radar-sound-on"), "key a", "wait 400"])
    check("Sound is the window's own: switching it on and off sends the server nothing, and draws clean",
          rc == 0 and clean(err) and actions() == [], (actions(), err[-400:]))

    # 2. the movement methods: Link and Bluetooth switch at once; Sensing takes the Wi-Fi off its network, so it asks first
    state(radar()); forget()
    rc, err = run(["wait 2500", "key a", "wait 300", "key right", "key a", "wait 300", "key right", "key a", "wait 400", shot("radar-sensing-ask"), "key a", "wait 400", "key a", "wait 300"] + YES)
    a = actions()
    check("Link off, Bluetooth off; Sensing asks first (Cancel sends nothing), then Yes turns it on",
          a == [{"a": "radar_motion", "use": {"wifi": False}}, {"a": "radar_motion", "use": {"ble": False}}, {"a": "radar_motion", "csi": True}], a)

    # 3. Flock: the plain option at once; the probe watch (monitor mode) asks first
    state(radar()); forget()
    rc, err = run(["wait 2500"] + go(6) + ["key a", "wait 400", shot("radar-flock-menu"), "key down", "key a", "wait 400", "key a", "wait 400", "key a", "wait 400", shot("radar-probe-ask"), "key a", "wait 400",
                                            "key a", "wait 300", "key a", "wait 300"] + YES)
    a = actions()
    check("Flock on (Bluetooth + addresses); the probe watch asks first (Cancel sends nothing), then Yes starts it",
          a == [{"a": "radar_flock", "on": True}, {"a": "radar_flock", "probe": True}], a)

    # 4. Monitor asks first; Boost asks first
    state(radar()); forget()
    rc, err = run(["wait 2500"] + go(8) + ["key a", "wait 400", shot("radar-monitor-ask"), "key a", "wait 400", "key a", "wait 300"] + YES + go(4) + ["key a", "wait 400", "key a", "wait 400", "key a", "wait 300"] + YES)
    a = actions()
    check("Monitor and Boost each ask first: Cancel sends nothing, Yes sends it", a == [{"a": "radar_monitor", "on": True}, {"a": "radar_motion", "boost": True}], a)

    # 5. Beep a tag: with nothing picked it aims at the separated one and says so; it asks, and opens on Cancel
    state(radar()); forget()
    rc, err = run(["wait 2500"] + go(10) + [shot("radar-beep-button"), "key a", "wait 400", shot("radar-beep-ask"), "key a", "wait 500", "key a", "wait 300"] + YES)
    a = actions()
    check("Beep: A in the box (Cancel) sends nothing; only Right then A (Yes) sends one command to the separated tag", a == [{"a": "tag_sound", "key": "b-sep"}], a)

    # 6. the selection wins: a picked row that is not a tracker is never swapped for another one
    state(radar()); forget()
    rc, err = run(["wait 2500"] + TO_LIST + ["key down", "wait 200", "key left", "wait 300", shot("radar-beep-not"), "key a", "wait 400", "key right", "key a", "wait 400"])
    check("with the earbuds picked, Beep refuses and sends nothing (no silent retargeting)", actions() == [] and clean(err), (actions(), err[-300:]))

    # 7. a picked tag that says it is with its owner: tried when chosen, and the box says it will probably refuse
    state(radar()); forget()
    rc, err = run(["wait 2500"] + TO_LIST + ["key down", "key down", "wait 200", "key left", "wait 300", "key a", "wait 400", shot("radar-beep-owner-ask")] + YES)
    check("the picked with-owner tag is the one the command goes to", actions() == [{"a": "tag_sound", "key": "b-own"}], actions())

    # 8. Ring all: asks first; while it works the button is the stop
    state(radar()); forget()
    rc, err = run(["wait 2500"] + go(11) + ["key a", "wait 400", shot("radar-ringall-ask"), "key a", "wait 400", "key a", "wait 300"] + YES)
    check("Ring all: Cancel sends nothing, Yes starts it", actions() == [{"a": "tag_ring_all"}], actions())
    state(radar(), {"ok": True, "state": "working", "secs": [5, 30, 12], "sweep": {"done": 1, "total": 2, "lines": ["AirTag c3a1: ringing"]}}); forget()
    rc, err = run(["wait 2500"] + go(11) + [shot("radar-ringing"), "key a", "wait 400"])
    check("while it rings, the button stops it at once (no box)", actions() == [{"a": "tag_ring_all", "stop": True}], actions())

    # 9. a kit without the tracker tools: no Beep and no Ring all buttons at all
    state(radar(), {"ok": False}); forget()
    rc, err = run(["wait 2500"] + go(10) + ["key a", "wait 400", "key a", "wait 400", "key right", "key a", "wait 400"])
    check("without the tracker tools there is no Beep or Ring all: the next button is Boost (asks; Cancel), then Relearn", actions() == [{"a": "radar_motion", "relearn": True}], actions())

    # 10. a row's details: asked of the server; a tracker's card; what to do with it
    state(radar()); forget()
    rc, err = run(["wait 2500"] + TO_LIST + ["key a", "wait 1500", shot("radar-detail-tag"), "key down", "wait 300", shot("radar-detail-scrolled"), "key a", "wait 400", shot("radar-tag-menu"),
                                              "key down", "key a", "wait 500", "key a", "wait 300", "key down", "key down", "key down", "key a", "wait 400", shot("radar-ignore-ask"), "key a", "wait 400",
                                              "key right", "wait 1200", shot("radar-detail-ble"), "key a", "wait 300", "key b", "wait 300"])
    a = actions()
    asked = lines(STATE + ".asked")
    check("the details are asked for by the row's key, and again for the next device", "b-sep" in asked and "b-ble" in asked, asked)
    check("WATCH is sent at once; IGNORE asks first and Cancel sends nothing; A on a plain device only closes", a == [{"a": "tag_set", "key": "b-sep", "cmd": "watch"}], a)
    check("no QML errors with the details open", rc == 0 and clean(err), err[-600:])

    # 11. RING from a tracker's card goes through the same box as the Beep button
    state(radar()); forget()
    rc, err = run(["wait 2500"] + TO_LIST + ["key a", "wait 1200", "key a", "wait 400", "key a", "wait 500", shot("radar-ring-from-card"), "key a", "wait 400", "key a", "wait 300", "key a", "wait 400"] + YES)
    check("RING on the card asks first (Cancel sends nothing); Yes sends one command to that tag", actions() == [{"a": "tag_sound", "key": "b-sep"}], actions())

    # 12. everything on: Flock matches first in the list, the router, movement, Monitor's devices
    hits = [{"key": "p-1", "id": "pr01", "s": 6, "lv": "probable", "m": None, "r": -80, "p": "dd:ee:ff", "src": "probe", "n": ""}]
    busy = radar([SEP, BLE, OWN, AP, FLK],
                 motion=dict(MOTION, state="moving", by={"wifi": True, "csi": True}, score=2, events=[[time.time() - 30, 0, 0, "wc", False]], ble_hits=["5d20"], csi={"rate": 48}, cspark=[1, 2, 5, 3, 2]),
                 csi=dict(CSI, state="on", rate=50, router={"m": 6.0, "r": -55}),
                 flock=dict(FLOCK, on=True, probe_on=True, probe={"installed": True, "state": "on", "rate": 120, "hop": [1, 6, 11], "hits": hits}),
                 mon={"on": True, "state": "on", "rate": 300, "devs": [{"key": "m-1", "id": "ph01", "k": "wifi-dev", "m": 3.0, "r": -60, "age": 1, "n": "", "h": "Made-up Phones"}]})
    state(busy); forget()
    rc, err = run(["wait 3000", shot("radar-busy"), "key right", "key right", "key right", "key right", "key a", "wait 500", shot("radar-busy-wifi")] + go(4) + ["key a", "wait 400"])
    check("the full screen draws without errors; Monitor on is switched off at once", rc == 0 and clean(err) and actions() == [{"a": "radar_monitor", "on": False}], (actions(), err[-600:]))

    # 13. nothing yet, and B goes back
    state(None); forget()
    rc, err = run(["wait 2000", shot("radar-starting"), "key a", "key b", "wait 300"])
    check("before the first answer nothing breaks", rc == 0 and clean(err), err[-600:])
finally:
    hub.terminate()
print("%d failed" % fails if fails else "all passed")
sys.exit(1 if fails else 0)
