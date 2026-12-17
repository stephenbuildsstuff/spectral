#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Stephen Paul
"""The four recording readers and the trim, on Listen's Rec tab, against the stand-in server (tests/fakehub.py).
Every recording, beacon and packet below is made up.

The point of all of it: a reader READS a recording that is already on the kit. None of them transmits, none of
them saves anything by itself, and the trim writes a new file beside the original and never touches it.

  python3 tests/check_readers.py /path/to/spectral-native [SHOTS_DIR]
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
PORT = 18107
T = tempfile.mkdtemp()
STATE, ACTIONS = T + "/state.json", T + "/actions.jsonl"
os.makedirs(SHOTS, exist_ok=True)
fails = 0
now = time.time()


def check(name, ok, detail=""):
    global fails
    print("%s  %s%s" % ("PASS" if ok else "FAIL", name, ("  (" + str(detail) + ")") if detail and not ok else ""))
    fails += 0 if ok else 1


IQ = "baseband_433920000Hz_20261213_141500.cs16"
WAV = "20261213_141500_433.92MHz_NFM.wav"
RECS = {"ok": True, "playing": None,
        "items": [{"name": IQ, "kind": "iq", "secs": 30, "bytes": 123000000},
                  {"name": WAV, "kind": "audio", "secs": 12, "bytes": 1150000}]}
LOOK = {"ok": True, "name": IQ, "kind": "iq", "secs": 30.0, "bytes": 123000000, "floor": -74, "peak": -31,
        "over": 10, "pad_ms": 250, "sampled": True, "all_quiet": False, "t0": 11.2, "t1": 13.8,
        "keep_secs": 3.1, "keep_bytes": 12700000, "saves_bytes": 110300000,
        "db": [-74, -73, -72, -70, -55, -33, -31, -36, -60, -72, -73, -74]}

READS = {
    "iqread": {"name": IQ, "running": False, "at": now, "summary": "3 packages, 2 with a frame",
               "named": [{"model": "Secplus-v1", "count": 2, "remote_id": 1234, "button_id": "left", "fixed": 987654, "rolling": 120}],
               "records": [{"bits": "101010101100", "code": "ABC", "family": "EV1527", "family_key": "ev1527"},
                           {"bits": "", "code": "", "family": ""}]},
    "signals": {"name": IQ, "running": False, "summary": "one page and one tone sequence",
                "pagers": [{"standard": "POCSAG512", "address": 1234567, "function": 3, "message": "TABLE 12 READY", "count": 1}],
                "tones": [{"digits": "12345", "standards": ["ZVEI1", "CCIR"]}], "mdc": [], "flex": [], "twotone": [], "alerts": []},
    "epirb": {"name": IQ, "running": False, "summary": "one beacon",
              "beacons": [{"self_test": True, "format": "long", "country": 232, "protocol": "standard location",
                           "hex_id": "ADCE00000000001", "at": 4.2, "bch1": {"ok": True, "corrected": []},
                           "position": {"lat": 51.4702, "lon": -0.4541, "resolution": "4 s", "from": "the message"}}],
              "skipped": [{"at": 9.0, "secs": 0.4, "why": "the frame did not start with the sync pattern"}]},
    "tetra": {"name": IQ, "running": False, "summary": "bits recovered, 12 rows",
              "signal": {"bits": 25000, "offset_hz": 12500, "residual_hz": 40, "quality": 0.18},
              "rows": [{"channel": "BSCH", "tn": 1, "fn": 7, "mn": 12, "detail": "made-up network"}],
              "have_decoder": True, "checked": "a recording made by tetra-kit's own test signal"}}


def state(block=None, kind=None, running=False):
    data = {"f": 433920000, "mode": "NFM", "modes": ["NFM", "WFM", "AM"], "bw": 12500, "step": 1000, "sql": -60,
            "lv": 0.0, "level": -58, "g": {"id": "fav", "name": "Favourites"}, "gains": [0, 20, 40], "zoom": 1, "scan": False, "holding": False,
            "rec": {"audio": False, "iq": False}, "srcfile": None, "remote": {"rig": "off", "stream": None},
            "name": "", "near": [], "opts": {}, "rate": 1024000, "centre": 433920000, "dev": "rtl", "direct": False,
            "err": "", "hung": False, "i": 0, "locked": False, "rds": None, "src": "sdr", "t": now}
    s = {"mode": {"mode": "listen", "detail": "433.920 MHz", "since": now}, "running": ["listen"],
         "now": time.time(), "data": data,
         "kit": {"t": now, "rails": {"SDR": True}, "bat": {"pct": 70, "status": "discharging"}, "temp_c": 40.0},
         "tx": {"radios": [], "cap_secs": 30, "max_repeats": 20, "gain": 0, "log": []}}
    if kind:
        b = dict(READS[kind])
        b["running"] = running
        if block:
            b.update(block)
        s[kind] = b
    json.dump(s, open(STATE, "w"))
    json.dump(RECS, open(STATE + ".recs", "w"))
    json.dump(LOOK, open(STATE + ".iqlook", "w"))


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
           "--screen", "listen", "--run", ";".join(steps + ["quit"])]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=180, env=dict(os.environ, SPECTRAL_NATIVE_AWAKE="1"))
    return r.returncode, r.stderr


def shot(name):
    return "shot %s/%s.png" % (SHOTS, name)


def clean(err):
    return "TypeError" not in err and "ReferenceError" not in err and "qrc:/" not in err


# Tune → Rec is two tabs on; then down into the rows and down again into the recordings. A on the first one
# (the raw recording) opens its menu. No row is ever pressed on the way: pressing "Sound" would start a recording.
REC = ["key tab", "key tab", "wait 400", "key down", "key down", "key down", "wait 300", "key a", "wait 500"]
TRIM, REMOTE, SIG, BEACON, TETRA = 1, 2, 3, 4, 5      # the rows of a raw recording's menu, after "Open it in the receiver"


def pick(n):
    return ["key down"] * n + ["wait 200", "key a", "wait 800"]


hub = subprocess.Popen([sys.executable, HERE + "/fakehub.py", str(PORT), STATE, ACTIONS])
time.sleep(0.8)
try:
    # 1. a raw recording's menu has the four readers and the trim
    state(); forget()
    rc, err = run_(["wait 2500"] + REC + [shot("read-menu")])
    check("the program runs and a recording's menu opens", rc == 0 and clean(err), err[-700:])
    check("opening the menu sends nothing", actions() == [], actions())

    # 2. read it as a remote: it asks the kit to read, and the box shows what was named
    state(kind="iqread"); forget()
    rc, err = run_(["wait 2500"] + REC + pick(REMOTE) + [shot("read-remote")])
    a = actions()
    check("Read it as a remote asks the kit to read that recording, and nothing else", a == [{"a": "rec_remote", "name": IQ}], a)

    # 3. a frame can be saved as a capture; that is the only thing this box writes
    state(kind="iqread"); forget()
    rc, err = run_(["wait 2500"] + REC + pick(REMOTE) + ["key a", "wait 500", shot("read-save"), "key a", "wait 600"])
    a = [x for x in actions() if x["a"] != "rec_remote"]
    check("Save one as a capture saves the frame, with the recording as its label", len(a) == 1 and a[0]["a"] == "rm_save" and a[0]["src"] == "file", a)

    # 4. a Security+ press read here opens Remotes' own tool, and sends nothing on the way
    state(kind="iqread"); forget()
    rc, err = run_(["wait 2500"] + REC + pick(REMOTE) + ["key down", "wait 200", "key a", "wait 900", shot("read-secplus")])
    a = [x for x in actions() if x["a"] != "rec_remote"]
    check("the Security+ press opens the transmit tool and sends nothing by itself", a == [] and clean(err), (a, err[-300:]))

    # 5. the other three readers
    state(kind="signals"); forget()
    rc, err = run_(["wait 2500"] + REC + pick(SIG) + [shot("read-signals")])
    check("pagers and signalling: it reads, and only reads", actions() == [{"a": "rec_signals", "name": IQ}], actions())
    state(kind="epirb"); forget()
    rc, err = run_(["wait 2500"] + REC + pick(BEACON) + [shot("read-beacon")])
    check("a distress beacon: it reads, and there is no transmit side to it at all", actions() == [{"a": "rec_beacon", "name": IQ}], actions())
    state(kind="tetra"); forget()
    rc, err = run_(["wait 2500"] + REC + pick(TETRA) + [shot("read-tetra")])
    check("a TETRA downlink: it reads, and shows metadata rather than voice", actions() == [{"a": "rec_tetra", "name": IQ}], actions())

    # 6. while a read is still running the box says so and keeps itself up to date
    state(kind="tetra", running=True); forget()
    rc, err = run_(["wait 2500"] + REC + pick(TETRA) + ["wait 1500", shot("read-running")])
    check("a running read says what it is doing", clean(err) and actions() == [{"a": "rec_tetra", "name": IQ}], (actions(), err[-300:]))

    # 7. the trim: the envelope is drawn, and writing the copy is one action that keeps the original
    state(); forget()
    rc, err = run_(["wait 2500"] + REC + pick(TRIM) + [shot("read-trim")])
    check("the trim measures the recording and sends the kit no action at all", actions() == [], actions())
    state(); forget()
    rc, err = run_(["wait 2500"] + REC + pick(TRIM) + ["key up"] * 12 + ["wait 200", "key a", "wait 700"])   # the box opens on the setting in use
    a = actions()
    check("writing the trimmed copy names the recording and the stretch to keep", a == [{"a": "rec_trim", "name": IQ, "t0": 11.2, "t1": 13.8}], a)
    state(); forget()
    rc, err = run_(["wait 2500"] + REC + pick(TRIM) + ["key down", "key down", "wait 200", "key a", "wait 800", shot("read-trim-again")])
    check("a different threshold measures again and still writes nothing", actions() == [] and clean(err), (actions(), err[-300:]))

    # 8. a sound recording has the trim but not the four readers (they want raw samples)
    state(); forget()
    rc, err = run_(["wait 2500"] + REC[:-2] + ["key down", "wait 300", "key a", "wait 600", shot("read-wav")])
    check("a sound recording's menu opens and sends nothing", actions() == [] and clean(err), (actions(), err[-300:]))
finally:
    hub.terminate()
print("%d failed" % fails if fails else "all passed")
sys.exit(1 if fails else 0)
