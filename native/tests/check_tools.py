#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Stephen Paul
"""The five tools that read the receiver's own sound, on Listen's Settings tab: the fox hunt, Morse, the sound
shape, the VOR bearing and the door to the decoder apps. Against the stand-in server (tests/fakehub.py).

The point of all of it: four of them only READ what the receiver is already playing - they open no radio of
their own, transmit nothing and save nothing - and the fox hunt is worked out in the window itself, so it asks
the kit for nothing at all.

  python3 tests/check_tools.py /path/to/spectral-native [SHOTS_DIR]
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
PORT = 18108
T = tempfile.mkdtemp()
STATE, ACTIONS = T + "/state.json", T + "/actions.jsonl"
os.makedirs(SHOTS, exist_ok=True)
fails = 0
now = time.time()


def check(name, ok, detail=""):
    global fails
    print("%s  %s%s" % ("PASS" if ok else "FAIL", name, ("  (" + str(detail) + ")") if detail and not ok else ""))
    fails += 0 if ok else 1


TOOLS = [{"id": "dw-fldigi", "name": "fldigi"}, {"id": "dw-wsjtx", "name": "WSJT-X"}]
SCOPE = {"env": [-60, -42, -30, -28, -35, -50, -61, -44], "bars": [-55, -40, -33, -38, -47, -58, -64, -70]}


def state(cw=None, scope=None, vor=None, level=18.0, mode="am", bw=24000, freq=113500000, tools=True):
    data = {"f": freq, "mode": mode, "modes": ["NFM", "AM", "WFM"], "bw": bw, "step": 1000, "sql": -60,
            "lv": 0.5, "level": level, "g": {"id": "fav", "name": "Favourites"}, "gains": [0, 20],
            "zoom": 1, "scan": False, "holding": False, "rec": {"audio": False, "iq": False}, "srcfile": None,
            "remote": {"rig": "off", "stream": None}, "name": "", "near": [], "opts": {}, "rate": 1024000,
            "centre": freq, "dev": "rtl", "devs": [], "direct": False, "err": "", "hung": False, "i": 0,
            "locked": False, "rds": None, "src": "sdr", "t": now, "set": {"fps": 5, "avg": 0.5}}
    s = {"mode": {"mode": "listen", "detail": "113.500 MHz", "since": now}, "running": ["listen"],
         "now": time.time(), "data": data,
         "kit": {"t": now, "rails": {"SDR": True}, "bat": {"pct": 70, "status": "discharging"}, "temp_c": 40.0}}
    if cw is not None:
        s["cw"] = cw
    if scope is not None:
        s["scope"] = scope
    if vor is not None:
        s["vor"] = vor
    json.dump(s, open(STATE, "w"))
    json.dump({"tools": TOOLS if tools else []}, open(STATE + ".meta", "w"))
    json.dump(SCOPE, open(STATE + ".scope", "w"))


def actions():
    """What the kit was asked for, less the one the Settings tab always asks: which radios it has."""
    try:
        out = [json.loads(x) for x in open(ACTIONS) if x.strip()]
    except OSError:
        return []
    return [x for x in out if not (x.get("a") == "lcmd" and (x.get("c") or {}).get("cmd") == "devs")]


def forget():
    try:
        os.remove(ACTIONS)
    except OSError:
        pass


def run_(steps):
    cmd = ["xvfb-run", "-a", "-s", "-screen 0 1280x720x16", APP, "--hub", "127.0.0.1:%d" % PORT, "--scale", "1.5",
           "--screen", "listen", "--run", ";".join(steps + ["quit"])]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=180, env=dict(os.environ, SPECTRAL_NATIVE_AWAKE="1"))
    return r.returncode, r.stderr


def shot(name):
    return "shot %s/%s.png" % (SHOTS, name)


def clean(err):
    return "TypeError" not in err and "ReferenceError" not in err and "qrc:/" not in err


# Settings is the fourth tab; the five tools are rows 16 to 20 of it (0-based 16), after Smoothing.
SET = ["key tab", "key tab", "key tab", "wait 500", "key down", "wait 200"]
FOX, CW, SCOPEROW, VOR, APPS = 16, 17, 18, 19, 25


def row(n):
    return ["key down"] * n + ["wait 250"]


TOP = ["key up"] * 8 + ["wait 200"]       # a menu opens on the choice in use, so start from its first row


hub = subprocess.Popen([sys.executable, HERE + "/fakehub.py", str(PORT), STATE, ACTIONS])
time.sleep(0.8)
try:
    # 1. the rows are there and say what is off
    state(); forget()
    rc, err = run_(["wait 2500"] + SET + row(FOX) + [shot("tools-rows")])
    check("the program runs and the Settings tab has the five rows", rc == 0 and clean(err), err[-700:])
    check("looking at them sends nothing", actions() == [], actions())

    # 2. the fox hunt is worked out here: it asks the kit for nothing, ever
    state(level=24.5); forget()
    rc, err = run_(["wait 2500"] + SET + row(FOX) + ["key a", "wait 500", shot("tools-fox-menu"), "key a", "wait 900", shot("tools-fox"),
                                                     "key a", "wait 400", "key down", "wait 150", "key a", "wait 500"])
    check("Fox hunt: on, the peak reset, and not one word to the kit", actions() == [] and clean(err), (actions(), err[-400:]))

    # 3. Morse: on, the note, clearing - each one action and nothing else
    state(cw={"on": False}); forget()
    rc, err = run_(["wait 2500"] + SET + row(CW) + ["key a", "wait 500", "key a", "wait 600"])
    check("Morse: A turns it on", actions() == [{"a": "cw_on"}], actions())
    state(cw={"on": True, "tone": 700, "fixed": False, "wpm": 18, "signal": True, "snr": 11, "text": "CQ CQ DE N0CALL K"}); forget()
    rc, err = run_(["wait 2500"] + SET + row(CW) + [shot("tools-cw"), "key a", "wait 500", shot("tools-cw-menu")]
                   + TOP + ["key down", "wait 150", "key a", "wait 600"])
    check("Morse: with it on, the second row clears what it has read", actions() == [{"a": "cw_clear"}], actions())
    state(cw={"on": True, "tone": 700, "fixed": False, "signal": False, "text": ""}); forget()
    rc, err = run_(["wait 2500"] + SET + row(CW) + ["key a", "wait 500"] + TOP + ["key down"] * 3 + ["wait 200", "key a", "wait 600"])
    check("Morse: a note can be chosen, and that is all it sends", actions() == [{"a": "cw_on", "tone": 400}], actions())

    # 4. the sound shape: on and off go to the kit, the view is this window's own
    state(scope={"on": False}); forget()
    rc, err = run_(["wait 2500"] + SET + row(SCOPEROW) + ["key a", "wait 500", "key a", "wait 600"])
    check("Sound shape: A turns it on", actions() == [{"a": "scope_on"}], actions())
    state(scope={"on": True}); forget()
    rc, err = run_(["wait 2500"] + SET + row(SCOPEROW) + [shot("tools-scope"), "key a", "wait 500",
]
                   + TOP + ["key down", "key down", "wait 200", "key a", "wait 800", shot("tools-scope-bars")])
    check("Sound shape: choosing a view is kept here and sends nothing", actions() == [] and clean(err), (actions(), err[-400:]))
    state(scope={"on": True}); forget()
    rc, err = run_(["wait 2500"] + SET + row(SCOPEROW) + ["key a", "wait 500"] + TOP + ["key a", "wait 600"])
    check("Sound shape: with it on, A turns it off", actions() == [{"a": "scope_off"}], actions())

    # 5. the VOR bearing: on and off, and the warnings when the receiver is set wrong for it
    state(vor={"on": False}); forget()
    rc, err = run_(["wait 2500"] + SET + row(VOR) + ["key a", "wait 500", "key a", "wait 600"])
    check("VOR: A turns it on", actions() == [{"a": "vor_on"}], actions())
    state(vor={"on": True, "radial": 237.4, "to": 57.4, "spread": 0.8, "readings": 9, "ident": "DUB",
               "ref_dev_hz": 478, "var_db": 14, "block_secs": 1, "band": [108, 117.95]}); forget()
    rc, err = run_(["wait 2500"] + SET + row(VOR) + [shot("tools-vor")])
    check("VOR: the radial, the reciprocal and the ident are shown, and nothing is sent", actions() == [] and clean(err), (actions(), err[-400:]))
    state(vor={"on": True, "readings": 0, "band": [108, 117.95]}, mode="nfm", bw=12500, freq=145000000); forget()
    rc, err = run_(["wait 2500"] + SET + row(VOR) + [shot("tools-vor-warn")])
    check("VOR: set wrong for it, the row says what is wrong rather than a bearing", actions() == [] and clean(err), (actions(), err[-400:]))

    # 6. the decoder apps: only what is installed, and launching one is the only thing it sends
    state(); forget()
    rc, err = run_(["wait 2500"] + SET + row(APPS) + [shot("tools-apps"), "key a", "wait 600", shot("tools-apps-menu"), "key a", "wait 600"])
    check("Decoder apps: it lists what the kit has, and A launches that one", actions() == [{"a": "launch", "id": "dw-fldigi"}], actions())
    state(tools=False); forget()
    rc, err = run_(["wait 2500"] + SET + row(APPS) + ["key a", "wait 600", shot("tools-apps-none"), "key a", "wait 400"])
    check("Decoder apps: with none installed it says so and launches nothing", actions() == [], actions())

    # 7. the four panels together: they stack over the spectrum and the waterfall keeps what is left
    state(cw={"on": True, "tone": 600, "fixed": True, "wpm": 20, "signal": True, "text": "TEST DE M0ABC"},
          scope={"on": True}, vor={"on": True, "radial": 101.2, "to": 281.2, "readings": 3, "ident": "ABC", "band": [108, 117.95]}); forget()
    rc, err = run_(["wait 3000", shot("tools-all")])
    check("all of them at once: the strips stack and nothing is sent", actions() == [] and clean(err), (actions(), err[-400:]))
finally:
    hub.terminate()
print("%d failed" % fails if fails else "all passed")
sys.exit(1 if fails else 0)
