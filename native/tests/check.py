#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Stephen Paul
"""The native window, end to end, against the made-up kit (test/rx/setup.sh): never on a real kit.

Each step starts the real program on a 16-bit virtual screen (the kit's depth), presses keys through its own test
script (--run), and then asks the server what the receiver is doing. Nothing here transmits.

  python3 tests/check.py /path/to/spectral-native [SHOTS_DIR]
"""
import json
import os
import subprocess
import sys
import time
import urllib.request

APP = sys.argv[1]
SHOTS = sys.argv[2] if len(sys.argv) > 2 else "/tmp/native-shots"
HUB = os.environ.get("SPECTRAL_HUB", "127.0.0.1:8090")
os.makedirs(SHOTS, exist_ok=True)
fails = 0


def state():
    req = urllib.request.Request("http://%s/api/state" % HUB, headers={"Host": HUB})
    with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=5) as r:
        return json.load(r)


def run(screen, steps, scale="1.5"):
    cmd = ["xvfb-run", "-a", "-s", "-screen 0 1280x720x16", APP, "--hub", HUB, "--scale", scale, "--screen", screen,
           "--run", ";".join(steps + ["quit"])]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    return r.returncode, r.stderr


def check(name, ok, detail=""):
    global fails
    print("%s  %s%s" % ("PASS" if ok else "FAIL", name, ("  (" + str(detail) + ")") if detail and not ok else ""))
    fails += 0 if ok else 1


def keys(*names):
    return ["key " + n for n in names]


def shot(name):
    return "shot %s/%s.png" % (SHOTS, name)


def listen_data():
    s = state()
    return s["mode"]["mode"], (s.get("data") or {})


# 1. Home: Y stops the radio
rc, err = run("home", ["wait 1500"] + keys("y") + ["wait 3000", shot("home-idle")])
check("the program runs and ends cleanly", rc == 0, err[-300:])
# Which renderer it uses is the screen's business, not the test's: the window says so on its first line, and
# SPECTRAL_NATIVE_GPU=1 (what the kit's run script sets when X reports an accelerated GL) asks for OpenGL.
WANT = "OpenGL" if os.environ.get("SPECTRAL_NATIVE_GPU") == "1" else "software"
check("it draws with the renderer it was asked for, at the asked scale", "%s, scale 1.50, screen depth 16" % WANT in err, err[-300:])
check("no QML errors or warnings", "qrc:/" not in err and "TypeError" not in err and "ReferenceError" not in err, err[-600:])
check("Home: Y stops the radio", state()["mode"]["mode"] == "idle", state()["mode"])

# 2. Home: A on a tile that is not built yet says so, and changes nothing
rc, err = run("home", ["wait 1500"] + keys("right", "down", "a") + ["wait 500", shot("home-not-yet")])
check("Home: a tile that is not built yet starts nothing", state()["mode"]["mode"] == "idle")

# 3. Home -> Listen -> start
rc, err = run("home", ["wait 1500"] + keys("a") + ["wait 800", shot("listen-off")] + keys("a") + ["wait 12000", shot("listen-on")])
mode, d = listen_data()
check("Listen: A starts the receiver", mode == "listen" and d.get("f") is not None, mode)
check("no QML errors while listening", "qrc:/" not in err and "TypeError" not in err, err[-600:])

# 4. a typed frequency
rc, err = run("listen", ["wait 2500"] + ["key text " + c for c in "162.4"] + ["wait 300", shot("listen-typing")] + keys("a") + ["wait 3000", shot("listen-typed")])
mode, d = listen_data()
check("Listen: typing 162.4 and A tunes to 162.400 MHz", d.get("f") == 162400000, d.get("f"))

# 5. the frequency row steps by the step
step = d.get("step") or 0
rc, err = run("listen", ["wait 2500"] + keys("right", "right") + ["wait 2500"])
mode, d = listen_data()
check("Listen: right twice on Frequency moves up two steps", d.get("f") == 162400000 + 2 * step and step > 0, (d.get("f"), step))
rc, err = run("listen", ["wait 2500"] + keys("left") + ["wait 2500"])
check("Listen: left moves down one step", listen_data()[1].get("f") == 162400000 + step, listen_data()[1].get("f"))

# 6. squelch (four rows below Frequency)
sql = listen_data()[1].get("sql")
rc, err = run("listen", ["wait 2500"] + keys("down", "down", "down", "down", "right") + ["wait 2500"])
check("Listen: right on Squelch raises it", listen_data()[1].get("sql", 0) > sql, (sql, listen_data()[1].get("sql")))
rc, err = run("listen", ["wait 2500"] + keys("down", "down", "down", "down", "left") + ["wait 2500"])
check("Listen: left on Squelch puts it back", listen_data()[1].get("sql") == sql, (sql, listen_data()[1].get("sql")))

# 7. the Lists tab: another list and back
g0 = (listen_data()[1].get("g") or {}).get("id")
rc, err = run("listen", ["wait 2500"] + keys("tab", "right") + ["wait 5000", shot("listen-next-list")])
g1 = (listen_data()[1].get("g") or {}).get("id")
check("Lists: right on List changes the list", g1 and g1 != g0, (g0, g1))
rc, err = run("listen", ["wait 2500"] + keys("tab", "left") + ["wait 5000"])
check("Lists: left on List comes back", (listen_data()[1].get("g") or {}).get("id") == g0, (g0, (listen_data()[1].get("g") or {}).get("id")))

# 8. PageDown: the next channel; and a channel picked from the list
rc, err = run("listen", ["wait 2500"] + ["key text " + c for c in "162.4"] + keys("a") + ["wait 3000"])
i0 = listen_data()[1].get("i")
rc, err = run("listen", ["wait 2500"] + keys("pgdn") + ["wait 3000"])
i1 = listen_data()[1].get("i")
check("PageDown goes to the next channel", i0 is not None and i1 == i0 + 1, (i0, i1))
rc, err = run("listen", ["wait 2500"] + keys("tab", "down", "down", "down", "down") + ["wait 400", shot("lists-items")] + keys("a") + ["wait 3000"])
check("Lists: A on a channel tunes it", listen_data()[1].get("i") == i1 + 2, (i1, listen_data()[1].get("i")))

# 8b. A on a row lists the choices
rc, err = run("listen", ["wait 2500"] + keys("down", "a") + ["wait 400", shot("menu-mode")] + keys("down", "a") + ["wait 3000"])
check("Tune: A on Mode lists the choices, and the next one down is taken", listen_data()[1].get("mode") == "am", listen_data()[1].get("mode"))
rc, err = run("listen", ["wait 2500"] + keys("down", "a", "up", "a") + ["wait 3000"])
check("...and back", listen_data()[1].get("mode") == "nfm", listen_data()[1].get("mode"))
check("no QML errors with the boxes", "qrc:/" not in err and "TypeError" not in err and "ReferenceError" not in err, err[-600:])


def favs():
    req = urllib.request.Request("http://%s/api/favs" % HUB, headers={"Host": HUB})
    with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=5) as r:
        return {g["id"]: g for g in json.load(r)["groups"]}


def recs():
    req = urllib.request.Request("http://%s/api/recs" % HUB, headers={"Host": HUB})
    with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=5) as r:
        return json.load(r)["items"]


# 8c. a favorite: F adds what is tuned and asks for a name; its own menu deletes it, after asking
n0 = len(favs()["fav"].get("items") or [])
rc, err = run("listen", ["wait 2500", "key text f", "wait 1500", shot("fav-name")] + ["key text " + c for c in "T1"] + keys("a") + ["wait 2500"])
fl = favs()["fav"].get("items") or []
check("F adds a favorite and names it", len(fl) == n0 + 1 and fl[-1].get("n") == "T1" and fl[-1].get("f") == listen_data()[1].get("f"), fl[-1:] )
rc, err = run("listen", ["wait 2500", 'do {"a":"rx_group","g":"fav"}', "wait 2500", 'do {"a":"lcmd","c":{"cmd":"go","i":%d}}' % (len(fl) - 1), "wait 2500"]
              + keys("tab", "down", "down", "a") + ["wait 500", shot("fav-menu")] + keys("pgdn", "a") + ["wait 500", shot("fav-confirm")] + keys("a") + ["wait 2000"])
check("Delete asks first, and Cancel (where it opens) keeps it", len(favs()["fav"].get("items") or []) == n0 + 1)
rc, err = run("listen", ["wait 2500"] + keys("tab", "down", "down", "a") + ["wait 500"] + keys("pgdn", "a") + ["wait 500"] + keys("right", "a") + ["wait 2500"])
check("...and Yes deletes it", len(favs()["fav"].get("items") or []) == n0, favs()["fav"].get("items"))
rc, err = run("listen", ["wait 2000", 'do {"a":"rx_group","g":"noaa"}', "wait 2500"] + ["key text " + c for c in "162.55"] + keys("a") + ["wait 2500"])
check("back on the weather list", (listen_data()[1].get("g") or {}).get("id") == "noaa" and listen_data()[1].get("f") == 162550000)

# 8d. recording the sound: R starts and stops it, the Rec tab lists it, its menu deletes it
r0 = len(recs())
rc, err = run("listen", ["wait 2500", "key text r", "wait 4000"])
check("R starts recording the sound", bool((listen_data()[1].get("rec") or {}).get("audio")), listen_data()[1].get("rec"))
rc, err = run("listen", ["wait 2500", "key text r", "wait 2500"] + keys("tab", "tab") + ["wait 4000", shot("rec-tab")])
check("R again stops it, and the recording is on the kit", not (listen_data()[1].get("rec") or {}).get("audio") and len(recs()) == r0 + 1, len(recs()))
rc, err = run("listen", ["wait 2500"] + keys("tab", "tab") + ["wait 3500"] + keys("down", "down", "down", "a") + ["wait 500", shot("rec-menu")] + keys("down", "down", "a") + ["wait 500"]   # Play it, Trim, Delete
              + keys("right", "a") + ["wait 2500"])
check("Rec: a recording's menu deletes it, after asking", len(recs()) == r0, len(recs()))

# 8e. Settings: a value stepped, and the network remote asks before it opens
agc = (listen_data()[1].get("set") or {}).get("agc")
rc, err = run("listen", ["wait 2500"] + keys("tab", "tab", "tab", "down", "down", "right") + ["wait 2500", shot("settings")])
agc1 = (listen_data()[1].get("set") or {}).get("agc")
check("Settings: right on AGC changes it", agc1 and agc1 != agc, (agc, agc1))
rc, err = run("listen", ["wait 2500"] + keys("tab", "tab", "tab", "down", "down", "left") + ["wait 2500"])
check("...and left puts it back", (listen_data()[1].get("set") or {}).get("agc") == agc)
rc, err = run("listen", ["wait 2500"] + keys("tab", "tab", "tab", "right") + ["wait 2500"] + keys("right") + ["wait 600", shot("remote-ask")] + keys("a") + ["wait 2500"])
check("Remote control: this kit only is set at once; the network asks, and Cancel leaves it", (listen_data()[1].get("remote") or {}).get("rig") == "local", listen_data()[1].get("remote"))
rc, err = run("listen", ["wait 2500"] + keys("tab", "tab", "tab", "left") + ["wait 2500"])
check("...and off again", (listen_data()[1].get("remote") or {}).get("rig") in ("off", None), listen_data()[1].get("remote"))
check("no QML errors in the tabs", "qrc:/" not in err and "TypeError" not in err and "ReferenceError" not in err, err[-600:])

# 9. B goes back to Home, and the receiver keeps running
rc, err = run("listen", ["wait 2500"] + keys("b") + ["wait 800", shot("home-listening")])
check("Listen: B goes back and the receiver keeps running", listen_data()[0] == "listen")

# 10. Home: B closes the window (the proof of concept has no tray to hide in), and the radio is left as it is
rc, err = run("home", ["wait 1500"] + keys("b") + ["wait 60000"])
check("Home: B closes the window, the receiver keeps running", rc == 0 and listen_data()[0] == "listen", rc)

# 11. other sizes: 100% and 200%
rc, err = run("listen", ["wait 5000", shot("listen-100")], scale="1")
check("it runs at 100%", rc == 0 and "scale 1.00" in err, err[-200:])
rc, err = run("listen", ["wait 5000", shot("listen-200")], scale="2")
check("it runs at 200%", rc == 0 and "scale 2.00" in err, err[-200:])

print("%d failed" % fails if fails else "all passed")
sys.exit(1 if fails else 0)
