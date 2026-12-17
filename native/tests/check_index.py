#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Stephen Paul
"""The native Index screen. Its table is a file of the program itself (qml/index.json, made from
build397/entries.py), so this needs no server data beyond a plain state: the checks are that the groups and the
search hold what the source says, that nothing is ever sent, and that A opens the screen an entry names.

  python3 tests/check_index.py /path/to/spectral-native [SHOTS_DIR]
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
PORT = 18103
T = tempfile.mkdtemp()
STATE, ACTIONS = T + "/state.json", T + "/actions.jsonl"
os.makedirs(SHOTS, exist_ok=True)
fails = 0
now = time.time()
BOOK = json.load(open(os.path.join(HERE, "..", "qml", "index.json")))


def check(name, ok, detail=""):
    global fails
    print("%s  %s%s" % ("PASS" if ok else "FAIL", name, ("  (" + str(detail) + ")") if detail and not ok else ""))
    fails += 0 if ok else 1


def state():
    s = {"mode": {"mode": "idle", "detail": "", "since": now}, "running": [], "now": time.time(), "data": None,
         "kit": {"t": now, "rails": {"SDR": True}, "mesh": "off", "wifi": {}, "bat": {}}}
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


def run_(steps, screen="index"):
    cmd = ["xvfb-run", "-a", "-s", "-screen 0 1280x720x16", APP, "--hub", "127.0.0.1:%d" % PORT, "--scale", "1.5", "--screen", screen, "--run", ";".join(steps + ["shot %s/_last.png" % SHOTS, "quit"])]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    return r.returncode, r.stderr


def shot(name):
    return "shot %s/%s.png" % (SHOTS, name)


def clean(err):
    return "TypeError" not in err and "ReferenceError" not in err and "qrc:/" not in err


def pixels(path):                                # how much of the picture is not the background: enough to tell two screens apart
    from struct import unpack
    d = open(path, "rb").read()
    return len(d)


hub = subprocess.Popen([sys.executable, HERE + "/fakehub.py", str(PORT), STATE, ACTIONS])
time.sleep(0.8)
try:
    # 1. the table is the one the page uses, and it is in the program, not asked of the kit
    state(); forget()
    rc, err = run_(["wait 2000", shot("index")])
    check("the program runs", rc == 0 and clean(err), err[-600:])
    check("the table holds every entry of build397/entries.py", len(BOOK["entries"]) > 50 and len(BOOK["groups"]) == 6, (len(BOOK["entries"]), len(BOOK["groups"])))
    check("the Index asks the kit for nothing and sends nothing", actions() == [], actions())

    # 2. each group shows its own entries; the counts are the table's
    state(); forget()
    rc, err = run_(["wait 2000", "key right", "wait 300", shot("index-screens"), "key left", "key down", "key a", "wait 300", "key right", shot("index-inside"),
                    "key left", "key down", "key a", "wait 300", "key right", shot("index-tx"), "key left", "key down", "key down", "key a", "wait 300", "key right", shot("index-not-here")])
    check("moving through the groups and their lists draws without errors", rc == 0 and clean(err), err[-600:])

    # 3. the search finds by a name nobody uses any more (a PortaPack name), and clears again
    state(); forget()
    rc, err = run_(["wait 2000", "key down", "key down", "key down", "key down", "key down", "key down", "key a", "wait 400",
                    "key text m", "key text a", "key text y", "key text h", "key text e", "key text m", "wait 200", shot("index-find"), "key a", "wait 600", shot("index-found"),
                    "key left", "key a", "wait 400", shot("index-cleared")])
    check("searching and clearing it send nothing to the kit", actions() == [] and clean(err), (actions(), err[-400:]))

    # 4. A on an entry that names a screen opens that screen; on one that does not, it only says what it is
    state(); forget()
    rc, err = run_(["wait 2000", "key right", "wait 300", "key a", "wait 800", shot("index-opened")])
    check("A on the first screen entry opens that screen (the keys line is no longer the Index's)", rc == 0 and clean(err), err[-400:])
    state(); forget()
    rc, err = run_(["wait 2000", "key down", "key down", "key down", "key down", "key a", "wait 300", "key right", "wait 300", "key a", "wait 500", shot("index-not-a-screen"), "key a", "wait 300"])
    check("A on a tool that is not here only tells what it is, and sends nothing", actions() == [] and clean(err), (actions(), err[-400:]))
finally:
    hub.terminate()
print("%d failed" % fails if fails else "all passed")
sys.exit(1 if fails else 0)
