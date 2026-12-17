#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Stephen Paul
"""The native Ham radio screen against the stand-in server (tests/fakehub.py). No radio is involved and nothing
can transmit: the stand-in only writes down what the screen asks for. What is checked is the push-to-talk key's
discipline: down only while A is held, up on every way out, and a heartbeat in between.

The screen is the IC-7300 face, and it has THREE ZONES rather than a list of rows: the dial, the soft keys, and
the transmit key, with the up and down arrows moving between them. That is why this suite counts no rows. The
version of it written for the old screen went on passing while pressing A on the transmit key nine times over,
because nine key downs used to walk a list and now walk into the PTT zone and stay there.

  python3 tests/check_ham.py /path/to/spectral-native [SHOTS_DIR]
"""
import json
import os
import subprocess
import sys
import tempfile
import threading
import time

APP = sys.argv[1]
SHOTS = sys.argv[2] if len(sys.argv) > 2 else "/tmp/native-shots"
HERE = os.path.dirname(os.path.abspath(__file__))
PORT = 18091
T = tempfile.mkdtemp()
STATE, ACTIONS = T + "/state.json", T + "/actions.jsonl"
os.makedirs(SHOTS, exist_ok=True)
fails = 0


def check(name, ok, detail=""):
    global fails
    print("%s  %s%s" % ("PASS" if ok else "FAIL", name, ("  (" + str(detail) + ")") if detail and not ok else ""))
    fails += 0 if ok else 1


def state(radio_tx="stand-in", tx_mode="fm", mode="nfm", mems=None):
    now = time.time()
    ham = {"vfo": "A", "vfos": True, "freq": 146520000, "mode": mode, "band": "2 m", "s": 5, "sdbm": -93, "shift": 0, "tone": 0.0, "step": 12500, "sql": 10,
           "vol": 60, "radio_rx": "rtl", "radio_tx": radio_tx, "tx_mode": tx_mode, "max_ptt": 180, "mems": mems or [], "ptt": {"on": False}, "rx": True, "chirp": []}
    s = {"mode": {"mode": "ham", "detail": "", "since": now}, "running": [], "now": now, "data": None, "ham": ham,
         "kit": {"t": now, "rails": {"SDR": True}, "mesh": "off", "wifi": {}, "bat": {}}}
    with open(STATE + ".tmp", "w") as f:
        json.dump(s, f)
    os.replace(STATE + ".tmp", STATE)


def forget():
    for p in (ACTIONS, STATE + ".nobeat"):
        try:
            os.remove(p)
        except OSError:
            pass


def actions():
    try:
        return [json.loads(x) for x in open(ACTIONS) if x.strip()]
    except OSError:
        return []


def ptt():
    return [x for x in actions() if x.get("a") == "ham_ptt"]


def run(steps, later=None):
    for secs, fn in later or []:
        threading.Timer(secs, fn).start()
    cmd = ["xvfb-run", "-a", "-s", "-screen 0 1280x720x16", APP, "--hub", "127.0.0.1:%d" % PORT, "--scale", "1.5", "--screen", "ham", "--run", ";".join(steps + ["quit"])]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    return r.returncode, r.stderr


def shot(name):
    return "shot %s/%s.png" % (SHOTS, name)


# The three zones: 0 the dial, 1 the soft keys, 2 the transmit key. Down moves between them, so the key is two
# presses away wherever this starts, and the soft keys are one press and then along with the arrows.
TO_KEY = ["key down", "key down", "wait 200"]
FKEYS = ["vfo", "mode", "band", "step", "shift", "tone", "sql", "vol", "mem"]


def fk(name):
    return ["key down", "wait 150"] + ["key right"] * FKEYS.index(name) + ["wait 200"]
hub = subprocess.Popen([sys.executable, HERE + "/fakehub.py", str(PORT), STATE, ACTIONS])
time.sleep(0.8)
try:
    # 1. no transmit radio: the key does nothing but say so
    state(radio_tx=None); forget()
    rc, err = run(["wait 2000", shot("ham-no-tx")] + TO_KEY + ["key a", "wait 800", "keyup a", "wait 400"])
    check("the program runs", rc == 0 and "TypeError" not in err and "ReferenceError" not in err and "qrc:/" not in err, err[-500:])
    check("no transmit radio: holding the key asks for nothing", ptt() == [], ptt())

    # 2. a mode that does not transmit: nothing either
    state(tx_mode=None, mode="am"); forget()
    rc, err = run(["wait 2000"] + TO_KEY + ["key a", "wait 600", "keyup a", "wait 400"])
    check("a mode that does not transmit: nothing is asked", ptt() == [], ptt())

    # 3. held and let go: down once, heartbeats while held, up once, in that order
    state(); forget()
    rc, err = run(["wait 2000"] + TO_KEY + ["key a", "wait 300", shot("ham-on-air"), "keyrep a", "keyrep a", "keyrep a", "wait 1300", "keyup a", "wait 700", shot("ham-after")])
    p = ptt()
    downs = [i for i, x in enumerate(p) if x.get("on") is True]
    ups = [i for i, x in enumerate(p) if x.get("on") is False]
    beats = [i for i, x in enumerate(p) if x.get("beat")]
    check("held: the key goes down exactly once, even while A repeats", len(downs) == 1 and downs[0] == 0, p[:3])
    check("...a heartbeat follows about three times a second", 3 <= len(beats) <= 8, len(beats))
    check("...and letting go keys up, once, last", len(ups) == 1 and ups[0] == len(p) - 1, p[-2:])
    check("no QML errors while keyed", "TypeError" not in err and "ReferenceError" not in err and "qrc:/" not in err, err[-500:])

    # 4. the soft keys are not the transmit key: A on one of them never keys
    state(); forget()
    rc, err = run(["wait 2000"] + fk("mode") + ["key a", "wait 400", "key b", "wait 200", "key right", "key a", "wait 400", "key b", "wait 300"])
    check("A on a soft key opens its choices and keys nothing", ptt() == [], ptt())

    # 4b. the two soft keys that are set with the arrows rather than pressed: still not the transmit key
    state(); forget()
    rc, err = run(["wait 2000"] + fk("vol") + ["key a", "wait 300", shot("ham-setting-vol"), "key right", "key right", "wait 300", "key a", "wait 300"])
    adj = [x for x in actions() if x.get("a") == "lcmd" and (x.get("c") or {}).get("cmd") == "adj"]
    check("VOL is set with the arrows: it adjusts and keys nothing",
          ptt() == [] and len(adj) == 2 and all((x["c"]).get("k") == "vol" for x in adj), (ptt(), adj))

    # 5. every way out lets go: B (back), another key, Y
    for name, key in (("B", "key b"), ("an arrow", "key up"), ("Y", "key y")):
        state(); forget()
        rc, err = run(["wait 2000"] + TO_KEY + ["key a", "wait 700", key, "wait 700"])
        p = ptt()
        check("held, then %s: keyed up without waiting for the release" % name, len(p) >= 2 and p[0].get("on") is True and p[-1].get("on") is False
              and sum(1 for x in p if x.get("on") is True) == 1, p[-2:])

    # 6. the server says the over has ended (a heartbeat refused): the screen keys up and stops the heartbeat
    state(); forget()
    rc, err = run(["wait 2000"] + TO_KEY + ["key a", "wait 2600", "keyup a", "wait 300"], later=[(4.2, lambda: open(STATE + ".nobeat", "w").close())])
    p = ptt()
    last_beat = max([i for i, x in enumerate(p) if x.get("beat")] or [-1])
    check("a refused heartbeat: key up is sent and the heartbeat stops", p and p[-1].get("on") is False and sum(1 for x in p if x.get("on") is False) == 1
          and last_beat == len(p) - 2, p[-3:])

    # 7. the program closed while keyed: no more heartbeats (the server's dead-man ends the over within 1.5 s)
    state(); forget()
    rc, err = run(["wait 2000"] + TO_KEY + ["key a", "wait 700"])
    n = len(ptt()); time.sleep(1.2)
    check("closed while keyed: nothing is sent afterwards", len(ptt()) == n and n >= 1, (n, len(ptt())))

    # 8. the knob and the rows
    state(); forget()
    rc, err = run(["wait 2000", "key right", "wait 500"] + fk("mode") + ["key a", "wait 300", shot("ham-mode-menu"), "key down", "key a", "wait 500"]
                  + ["key text " + c for c in "446.0"] + ["key a", "wait 600"])
    a = actions()
    tunes = [round(x.get("mhz", 0), 4) for x in a if x.get("a") == "ham_tune"]
    check("right on the dial tunes one step up", 146.5325 in tunes, tunes)
    check("A on MODE lists the modes; the next one down is set", {"a": "ham_set", "k": "mode", "v": "usb"} in a, [x for x in a if x.get("a") == "ham_set"])
    check("digits type a frequency", 446.0 in tunes, tunes)
    check("...and none of that keyed the transmitter", ptt() == [], ptt())
    # 9. the face says which zone the keys are in, and the transmit key says what it wants
    state(); forget()
    rc, err = run(["wait 2000", "dump " + T + "/dial.json"] + ["key down", "wait 200", "dump " + T + "/keys.json"]
                  + ["key down", "wait 200", "dump " + T + "/ptt.json", "key a", "wait 400", "dump " + T + "/onair.json", "keyup a", "wait 400"])

    def words(which):
        try:
            doc = json.load(open(T + "/" + which + ".json"))
        except Exception:
            return []
        return [i["text"] for i in doc["items"] if i.get("text", "").strip()]

    def said(which, bit):
        return any(bit in w for w in words(which))

    check("the dial zone offers typing a frequency", said("dial", "type MHz"), words("dial")[-8:])
    check("the soft keys zone offers the dial above and the transmit key below",
          said("keys", "dial") and said("keys", "PTT"), words("keys")[-8:])
    check("the transmit key says to hold A, and says so before it is held",
          said("ptt", "hold to talk") and said("ptt", "PTT"), words("ptt")[-8:])
    check("while it is held the face says ON AIR and how to stop",
          said("onair", "ON AIR") and said("onair", "let go"), words("onair")[-8:])
finally:
    hub.terminate()
print("%d failed" % fails if fails else "all passed")
sys.exit(1 if fails else 0)
