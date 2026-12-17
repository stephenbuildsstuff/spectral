#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Stephen Paul
"""The native Files screen against the stand-in server (tests/fakehub.py). Made-up files; nothing on a disk is
touched: what the screen asks of the server is read back.

  python3 tests/check_files.py /path/to/spectral-native [SHOTS_DIR]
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
PORT = 18099
T = tempfile.mkdtemp()
STATE, ACTIONS = T + "/state.json", T + "/actions.jsonl"
os.makedirs(SHOTS, exist_ok=True)
fails = 0


def check(name, ok, detail=""):
    global fails
    print("%s  %s%s" % ("PASS" if ok else "FAIL", name, ("  (" + str(detail) + ")") if detail and not ok else ""))
    fails += 0 if ok else 1


now = time.time()
FOLDERS = [{"key": "recordings", "what": "sound and I/Q", "files": 3, "bytes": 52428800, "writable": True, "there": True},
           {"key": "captures", "what": "packet captures", "files": 2, "bytes": 204800, "writable": True, "there": True},
           {"key": "wardrive", "what": "survey logs", "files": 0, "bytes": 0, "writable": True, "there": False},
           {"key": "trackers", "what": "tracker flags", "files": 1, "bytes": 900, "writable": True, "there": True},
           {"key": "satellites", "what": "passes", "files": 1, "bytes": 0, "writable": True, "there": True},
           {"key": "notes", "what": "your notes", "files": 2, "bytes": 300, "writable": True, "there": True}]
ITEMS = {"captures": [{"name": "made-up-20261213-101500-01.cap", "dir": False, "bytes": 190000, "mtime": now - 600, "text": False},
                      {"name": "made-up-summary.txt", "dir": False, "bytes": 14800, "mtime": now - 90000, "text": True}],
         "notes": [{"name": "gate.txt", "dir": False, "bytes": 120, "mtime": now - 60, "text": True}, {"name": "todo.txt", "dir": False, "bytes": 180, "mtime": now - 7200, "text": True}],
         "wardrive": [], "satellites": [{"name": "2026-12-12_made-up-pass", "dir": True, "bytes": 0, "mtime": now - 80000, "text": False}]}


def state():
    s = {"mode": {"mode": "idle", "detail": "", "since": now}, "running": [], "now": time.time(), "data": None, "files": {"folders": FOLDERS},
         "kit": {"t": now, "rails": {"SDR": True}, "mesh": "off", "wifi": {}, "bat": {}}}
    json.dump(s, open(STATE, "w"))
    json.dump({k: {"folders": FOLDERS, "key": k, "items": v} for k, v in ITEMS.items()}, open(STATE + ".byfolder", "w"))
    json.dump({"notes/gate.txt": "Made-up note.\nThe side gate is 433.92, fixed code.\n" + "line\n" * 40, "captures/made-up-summary.txt": "made-up summary"}, open(STATE + ".texts", "w"))


def lines(path):
    try:
        return [x.strip() for x in open(path) if x.strip()]
    except OSError:
        return []


def actions():
    return [json.loads(x) for x in lines(ACTIONS)]


def forget():
    for p in (ACTIONS, STATE + ".read"):
        try:
            os.remove(p)
        except OSError:
            pass


def run(steps):
    cmd = ["xvfb-run", "-a", "-s", "-screen 0 1280x720x16", APP, "--hub", "127.0.0.1:%d" % PORT, "--scale", "1.5", "--screen", "files", "--run", ";".join(steps + ["quit"])]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    return r.returncode, r.stderr


def shot(name):
    return "shot %s/%s.png" % (SHOTS, name)


def clean(err):
    return "TypeError" not in err and "ReferenceError" not in err and "qrc:/" not in err


hub = subprocess.Popen([sys.executable, HERE + "/fakehub.py", str(PORT), STATE, ACTIONS])
time.sleep(0.8)
try:
    # 1. it opens on Captures, asked for with the state; a text file is read only when it is the selected one
    state(); forget()
    rc, err = run(["wait 3000", shot("files"), "key right", "wait 300", "key down", "wait 1200", shot("files-text")])
    check("the program runs", rc == 0 and clean(err), err[-500:])
    check("the folder is asked for with the state (files=captures)", open(STATE + ".query").read() == "files=captures", open(STATE + ".query").read())
    check("only the selected text file is read, and looking sends no action", lines(STATE + ".read") == ["captures/made-up-summary.txt"] and actions() == [], (lines(STATE + ".read"), actions()))

    # 2. Delete asks first: Cancel keeps the file, Yes sends the folder and the name
    state(); forget()
    rc, err = run(["wait 2500", "key right", "key a", "wait 400", shot("files-menu"), "key a", "wait 400", shot("files-delete-ask"), "key a", "wait 400", "key a", "wait 300", "key a", "wait 300", "key right", "key a", "wait 400"])
    check("Delete: Cancel sends nothing; Yes sends that file of that folder", actions() == [{"a": "files_shred", "folder": "captures", "name": "made-up-20261213-101500-01.cap"}] and clean(err), (actions(), err[-300:]))

    # 3. another folder: Notes; Read it goes to the text, which scrolls
    state(); forget()
    rc, err = run(["wait 2500", "key down", "key down", "key down", "key down", "key a", "wait 2500", shot("files-notes"), "key right", "key a", "wait 300", "key a", "wait 800", "key down", "key down", "wait 300", shot("files-note-read")])
    check("Notes is asked for (files=notes) and its first note read", open(STATE + ".query").read() == "files=notes" and "notes/gate.txt" in lines(STATE + ".read") and actions() == [],
          (open(STATE + ".query").read(), lines(STATE + ".read"), actions()))

    # 4. New note: a name, then the text. It is the row after the folders, so it moved down one when the
    # Flipper folder was added - the whole point of counting from files.folders.length rather than by hand.
    state(); forget()
    rc, err = run(["wait 2500"] + ["key down"] * 6 + ["key a", "wait 300", "key text d", "key text 1", "key a", "wait 300", "key text h", "key text i", shot("files-new-note"), "key a", "wait 400"])
    check("New note sends the name and the text", actions() == [{"a": "files_note", "name": "d1", "text": "hi"}] and clean(err), (actions(), err[-300:]))

    # 5. a folder that does not exist yet, and one holding a folder
    state(); forget()
    rc, err = run(["wait 2500", "key down", "key a", "wait 2500", shot("files-none"), "key right", "key a", "wait 300", "key down", "key down", "key a", "wait 2500", shot("files-dir"), "key b", "wait 200"])
    check("an empty folder has nothing to press; no errors", actions() == [] and rc == 0 and clean(err), (actions(), err[-300:]))
finally:
    hub.terminate()
print("%d failed" % fails if fails else "all passed")
sys.exit(1 if fails else 0)
