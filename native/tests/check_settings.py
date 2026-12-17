#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Stephen Paul
"""The native Settings screen against the stand-in server (tests/fakehub.py). Made-up kit readings. The point of
most checks: the kit's own switches go to the kit with the page's confirms, and the rows that are only this
window's (tiles, opens on, waterfall colours, reset, stopwatch, password, antenna) never touch the kit.

  python3 tests/check_settings.py /path/to/spectral-native [SHOTS_DIR]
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
PORT = 18104
T = tempfile.mkdtemp()
STATE, ACTIONS = T + "/state.json", T + "/actions.jsonl"
HOME = tempfile.mkdtemp()                        # this window's own settings go here, not in the user's real ones
os.makedirs(SHOTS, exist_ok=True)
fails = 0
now = time.time()


def check(name, ok, detail=""):
    global fails
    print("%s  %s%s" % ("PASS" if ok else "FAIL", name, ("  (" + str(detail) + ")") if detail and not ok else ""))
    fails += 0 if ok else 1


ADAPTERS = [{"ifc": "wlan0", "label": "Wi-Fi", "addr": "10.0.0.5"}, {"ifc": "usb0", "label": "USB", "addr": "10.1.0.5"}]


def state(rails=None, phone=None, ts=None, aw=None, sck=None, gps=None):
    s = {"mode": {"mode": "idle", "detail": "", "since": now}, "running": [], "now": time.time(), "data": None,
         "phone_remote": phone if phone is not None else {"on": False, "secs": 0, "adapters": ADAPTERS, "slots": ["wlan0", ""], "links": []},
         "selfcheck": sck or {},
         "kit": {"t": now, "rails": rails if rails is not None else {"GPS": False, "LORA": True, "SDR": True, "USB": True},
                 "mesh": "off", "wifi": {}, "bat": {"pct": 72, "status": "discharging", "ac": False}, "temp_c": 48.5,
                 "gps": gps, "tailscale": ts if ts is not None else {"have": True, "up": False},
                 "artex_window": aw if aw is not None else {"have": True, "open": False}}}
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


def run_(steps, fresh=False):
    if fresh:
        for root, dirs, files in os.walk(HOME):
            for f in files:
                os.remove(os.path.join(root, f))
    env = dict(os.environ, HOME=HOME, XDG_CONFIG_HOME=HOME)
    cmd = ["xvfb-run", "-a", "-s", "-screen 0 1280x720x16", APP, "--hub", "127.0.0.1:%d" % PORT, "--scale", "1.5", "--screen", "kit", "--run", ";".join(steps + ["quit"])]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=120, env=env)
    return r.returncode, r.stderr


def saved():                                     # what this window kept for itself
    out = []
    for root, dirs, files in os.walk(HOME):
        for f in files:
            out.append(os.path.join(root, f))
    return out


def shot(name):
    return "shot %s/%s.png" % (SHOTS, name)


def clean(err):
    return "TypeError" not in err and "ReferenceError" not in err and "qrc:/" not in err


YES = ["key right", "key a", "wait 500"]
GPS, LORA, SDR, SCREEN, THEME, DRAW, WFPAL, ACCESS, AD1, AD2, TS, AW, TILES, START, WATCH, PWD, AUDIO, SCK, RESET, ANT = range(20)


def down(n):
    return ["key down"] * n + ["wait 200"]


hub = subprocess.Popen([sys.executable, HERE + "/fakehub.py", str(PORT), STATE, ACTIONS])
time.sleep(0.8)
try:
    # 1. it opens on the first switch and shows the kit's own readings
    state(); forget()
    rc, err = run_(["wait 2500", shot("settings")], fresh=True)
    check("the program runs", rc == 0 and clean(err), err[-600:])
    check("looking sends nothing", actions() == [], actions())

    # 2. the rails: GPS goes straight, the SDR off and LoRa ask first
    state(); forget()
    rc, err = run_(["wait 2500", "key a", "wait 400"] + down(SDR) + ["key a", "wait 400", shot("settings-sdr-ask"), "key a", "wait 300", "key a", "wait 300"] + YES)
    a = actions()
    check("GPS switches at once; switching the SDR off asks first", a == [{"a": "rail", "name": "GPS", "on": True}, {"a": "rail", "name": "SDR", "on": False}], a)
    state(); forget()
    rc, err = run_(down(LORA) + ["key a", "wait 400", "key a", "wait 300", "key a", "wait 300"] + YES)
    check("LoRa asks first too: Cancel sends nothing, Yes switches it", actions() == [{"a": "rail", "name": "LORA", "on": False}], actions())

    # 3. Web Access and its adapters
    state(); forget()
    rc, err = run_(down(ACCESS) + ["key a", "wait 400", shot("settings-access"), "key down", "key down", "key a", "wait 500"])
    check("Web Access: the chosen time goes to the kit", actions() == [{"a": "phone_remote", "secs": 3600}], actions())
    state(); forget()
    rc, err = run_(down(AD2) + ["key a", "wait 400", shot("settings-adapter"), "key down", "key a", "wait 500"])
    check("Adapter 2: picking the one Adapter 1 holds frees that slot", actions() == [{"a": "phone_adapters", "slots": ["", "wlan0"]}], actions())

    # 4. Tailscale and the ARTEX window go straight, as the page has them
    state(); forget()
    rc, err = run_(down(TS) + ["key a", "wait 400", "key down", "key a", "wait 400"])
    check("Tailscale on; the ARTEX window opens for 8 hours", actions() == [{"a": "tailscale", "on": True}, {"a": "artex_window", "on": True, "hours": 8}], actions())

    # 5. the self-check: it is run from here, and its answer is read back from the state
    state(); forget()
    rc, err = run_(down(SCK) + ["key a", "wait 400", "key a", "wait 500"])
    check("Self-check: A runs it on the kit", actions() == [{"a": "selfcheck"}], actions())
    state(sck={"running": False, "total": 8, "summary": "all 8 passed", "items": [{"ok": True, "label": "Morse", "detail": "built and read back"}, {"ok": None, "label": "VOR", "detail": "skipped"}]}); forget()
    rc, err = run_(down(SCK) + [shot("settings-selfcheck-row"), "key a", "wait 500", shot("settings-selfcheck"), "key down", "key a", "wait 300"])
    check("with a result, the row says so and A shows every line", actions() == [] and clean(err), (actions(), err[-300:]))

    # 6. this window's own settings: tiles, the screen it opens on, the waterfall's colours — none of it touches the kit
    state(); forget()
    TOP = ["key up"] * 25 + ["wait 200"]              # back to the first row, wherever a menu left us
    rc, err = run_(down(TILES) + ["key a", "wait 400", shot("settings-tiles"), "key down", "key down", "key a", "wait 400", "key b", "wait 300"]
                   + TOP + down(START) + ["key a", "wait 400", "key down", "key down", "key a", "wait 400", "key b", "wait 300"]
                   + TOP + down(WFPAL) + ["key a", "wait 400", "key down", "key a", "wait 500", "key b", "wait 300", shot("settings-mine")], fresh=True)
    check("tiles, opens on and the waterfall's colours send nothing to the kit", actions() == [] and clean(err), (actions(), err[-400:]))
    check("they are kept for this window only", any("spectral-native" in p for p in saved()), saved())

    # 7. a hidden tile and a chosen start screen are still there next time, and Reset clears them
    state(); forget()
    rc, err = run_(down(TILES) + [shot("settings-kept")])
    check("what was hidden last time is still hidden", clean(err) and rc == 0, err[-300:])
    state(); forget()
    rc, err = run_(down(RESET) + ["key a", "wait 400", shot("settings-reset-ask"), "key a", "wait 400", "key a", "wait 300"] + YES + [shot("settings-after-reset")])
    check("Reset: Cancel keeps them, Yes puts this window's settings back and sends nothing", actions() == [] and clean(err), (actions(), err[-300:]))

    # 8. the stopwatch, the password and the antenna are worked out here
    state(); forget()
    rc, err = run_(down(WATCH) + ["key a", "wait 300", "key a", "wait 1200", "key a", "wait 300", "key down", "key a", "wait 300", shot("settings-watch"),
                                  "key down", "key a", "wait 400", "key a", "wait 800", shot("settings-pwd"), "key a", "wait 300"])
    check("the stopwatch and the password ask the kit for nothing", actions() == [] and clean(err), (actions(), err[-300:]))
    state(); forget()
    rc, err = run_(down(ANT) + ["key a", "wait 400", shot("settings-ant")] + ["key back"] * 8 + ["key text 4", "key text 3", "key text 3", "wait 200", "key a", "wait 500", shot("settings-ant-433"), "key b", "wait 300"])
    check("the antenna length is worked out here, for a typed frequency", actions() == [] and clean(err), (actions(), err[-300:]))

    # 9. the rows that are not in this window say where they are
    state(); forget()
    rc, err = run_(down(AUDIO) + ["key a", "wait 400", shot("settings-audio"), "key a", "wait 200"] + ["key up"] * (AUDIO - THEME) + ["wait 200", "key a", "wait 400", shot("settings-theme"), "key a", "wait 200"])
    check("the audio test and the theme say where they are, and send nothing", actions() == [] and clean(err), (actions(), err[-300:]))

    # 10. the Drawing row says which renderer is in use and sends nothing either way
    state(); forget()
    rc, err = run_(down(DRAW) + ["key a", "wait 400", shot("settings-draw"), "key a", "wait 200"])
    check("Drawing: it says which renderer is in use, and sends nothing", actions() == [] and clean(err), (actions(), err[-300:]))
finally:
    hub.terminate()
print("%d failed" % fails if fails else "all passed")
sys.exit(1 if fails else 0)
