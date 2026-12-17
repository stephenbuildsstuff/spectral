#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Stephen Paul
"""The native Police screen against the stand-in server (tests/fakehub.py): the nearby list and its buttons, the P25
face and the DMR face. Everything is made up here; what the screen asks the server for is read back.

  python3 tests/check_police.py /path/to/spectral-native [SHOTS_DIR]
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
PORT = 18093
T = tempfile.mkdtemp()
STATE, ACTIONS = T + "/state.json", T + "/actions.jsonl"
os.makedirs(SHOTS, exist_ok=True)
fails = 0


def check(name, ok, detail=""):
    global fails
    print("%s  %s%s" % ("PASS" if ok else "FAIL", name, ("  (" + str(detail) + ")") if detail and not ok else ""))
    fails += 0 if ok else 1


PS = {"installed": True, "err": None, "age": 120, "nopos": False, "place": "Madeupville", "src": "gps", "sats": 9, "gps_on": True, "fix": 3,
      "opts": {"analog_mi": 25, "p25_mi": 50, "scope": "core"}, "check": {}, "hidden": 4, "hidden_digital": 0,
      "p25": [{"key": "sys1", "mi": 3.2, "name": "Made-up Regional", "city": "Madeupville", "towers": 2, "n": 9, "kind": "P25", "heard": 14.0},
              {"key": "sys2", "mi": 21.7, "name": "County Simulcast", "city": "Elsewhere", "towers": 1, "n": 5, "kind": "P25", "heard": 2.0}],
      "analog": [{"mhz": 155.34, "nat": "VMED28", "name": "hospital/EMS", "city": "Madeupville", "cat": "ems", "others": 2, "mi": 1.1},
                 {"mhz": 154.755, "nat": "", "name": "State of Nowhere", "city": "Madeupville", "cat": "police", "others": 0, "mi": 4.0}],
      "digital": [{"mhz": 453.2125, "name": "City works", "city": "Madeupville", "cat": "city/county", "modes": ["dmr"], "analog": False, "trunked": False, "others": 0, "mi": 2.5}]}


def state(mode="idle", data=None, ps=PS):
    now = time.time()
    s = {"mode": {"mode": mode, "detail": "Made-up Regional" if mode != "idle" else "", "since": now}, "running": [], "now": now, "data": data, "ps": ps,
         "kit": {"t": now, "rails": {"SDR": True, "GPS": True}, "mesh": "off", "wifi": {}, "bat": {}}}
    with open(STATE + ".tmp", "w") as f:
        json.dump(s, f)
    os.replace(STATE + ".tmp", STATE)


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


def run(steps):
    cmd = ["xvfb-run", "-a", "-s", "-screen 0 1280x720x16", APP, "--hub", "127.0.0.1:%d" % PORT, "--scale", "1.5", "--screen", "police", "--run", ";".join(steps + ["quit"])]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    return r.returncode, r.stderr


def shot(name):
    return "shot %s/%s.png" % (SHOTS, name)


def clean(err):
    return "TypeError" not in err and "ReferenceError" not in err and "qrc:/" not in err


hub = subprocess.Popen([sys.executable, HERE + "/fakehub.py", str(PORT), STATE, ACTIONS])
time.sleep(0.8)
try:
    # 1. the nearby list: asked for only on this screen; the range button; the check asks first
    state(); forget()
    rc, err = run(["wait 2500", shot("police-start"), "key right", "key a", "wait 400", "key right", "key right", "key right", "key a", "wait 400", shot("police-check-ask"),
                   "key a", "wait 400", "key a", "wait 300", "key right", "key a", "wait 500"])
    a = actions()
    check("the program runs", rc == 0 and clean(err), err[-500:])
    check("the nearby list is asked for with the state (ps=1)", open(STATE + ".query").read() == "ps=1", open(STATE + ".query").read())
    check("the analog range button steps 25 -> 50 mi", {"a": "ps_opts", "analog_mi": 50} in a, a)
    check("'On the air?' asks first: Cancel (where it opens) checks nothing", a.count({"a": "ps_check"}) == 1, a)
    check("...and Yes starts the check", {"a": "ps_check"} in a)

    # 2. the list: a P25 site, an analog channel (opens Listen), a DMR channel
    state(); forget()
    rc, err = run(["wait 2500", "key down", "wait 200", shot("police-list"), "key a", "wait 300", "key down", "key down", "key down", "key a", "wait 600", shot("police-to-listen")])
    a = actions()
    check("A on the first P25 site follows it", {"a": "ps_p25", "key": "sys1"} in a, a)
    check("A on the second analog channel plays it (its index, not its row)", {"a": "ps_play", "i": 1} in a, a)
    state(); forget()
    rc, err = run(["wait 2500", "key down", "key pgdn", "key a", "wait 400"])
    check("A on the DMR channel listens to it", {"a": "ps_dv", "i": 0} in actions(), actions())
    check("no QML errors on the list", clean(err), err[-500:])

    # 3. P25 running: hold, skip, stop
    now = time.time()
    p25 = {"cur": {"tgid": 4101, "tag": "Fire dispatch", "enc": False, "system": "Made-up Regional", "freq": 851062500},
           "calls": [{"t0": now - 20, "tag": "Police north", "tgid": 1201, "enc": False, "dur": 7}, {"t0": now - 90, "tgid": 1305, "enc": True, "dur": 0}],
           "groups": [{"tgid": 4101, "tag": "Fire dispatch", "clear": 5, "enc": 0}, {"tgid": 1305, "clear": 0, "enc": 3}, {"tgid": 1201, "tag": "Police north", "clear": 2, "enc": 1}]}
    state("p25", p25); forget()
    rc, err = run(["wait 2500", shot("police-p25"), "key a", "wait 300", "key right", "key a", "wait 300", "key right", "key right", "key a", "wait 400"])
    a = actions()
    check("P25: Hold, Skip and Stop ask for exactly that", [x for x in a if x.get("a") in ("p25", "quiet")] == [{"a": "p25", "cmd": "hold"}, {"a": "p25", "cmd": "skip"}, {"a": "quiet"}], a)
    check("no QML errors on the P25 face", clean(err), err[-500:])

    # 4. DMR running: the slots, slot 2 only
    dv = {"ok": True, "sync": True, "voiced": 1, "want": 0, "cc": 3, "slots": [{"slot": 1, "state": "clear", "kind": "group", "tg": 9, "secs": 12}, {"slot": 2, "state": "encrypted", "why": "its link control says encrypted"}],
          "calls": [{"t0": now - 5, "kind": "group", "tg": 9, "slot": 1, "what": "clear", "dur": 12}], "groups": [{"tg": 9, "clear": 4, "enc": 0}]}
    state("dv", dv); forget()
    rc, err = run(["wait 2500", shot("police-dmr"), "key right", "key right", "key a", "wait 400"])
    check("DMR: 'Slot 2 only' asks for slot 2", {"a": "dv_slot", "want": 2} in actions(), actions())
    check("no QML errors on the DMR face", clean(err), err[-500:])
finally:
    hub.terminate()
print("%d failed" % fails if fails else "all passed")
sys.exit(1 if fails else 0)
