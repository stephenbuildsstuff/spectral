#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Stephen Paul
"""The native Remotes screen against the stand-in server (tests/fakehub.py). Made-up codes, made-up remotes.
Nothing here can reach a radio: the stand-in server has none, and no frame in this file is ever put on the air.
The point of the transmit checks: a send asks first and names the frequency, and checking a frame is not a send.

  python3 tests/check_remotes.py /path/to/spectral-native [SHOTS_DIR]
"""
import json
import os
import subprocess
import sys
import tempfile
import time

now = time.time()
YES = ["key right", "key a", "wait 500"]      # a yes/no box opens on Cancel: Right, then A, is Yes

APP = sys.argv[1]
SHOTS = sys.argv[2] if len(sys.argv) > 2 else "/tmp/native-shots"
HERE = os.path.dirname(os.path.abspath(__file__))
PORT = 18098
T = tempfile.mkdtemp()
STATE, ACTIONS = T + "/state.json", T + "/actions.jsonl"
os.makedirs(SHOTS, exist_ok=True)
fails = 0


def check(name, ok, detail=""):
    global fails
    print("%s  %s%s" % ("PASS" if ok else "FAIL", name, ("  (" + str(detail) + ")") if detail and not ok else ""))
    fails += 0 if ok else 1


BRANDS = {"ok": True, "family_note": "Made-up note about pulse widths.",
          "brands": [{"key": "madeup", "label": "Made-up opener", "mhz": 433.92, "what": "A made-up gate opener.", "source": "a made-up paper", "verified": "a made-up decoder", "pin": True,
                      "options": ["open", "close"], "labels": {"open": "Open", "close": "Close"}}],
          "families": [{"key": "mu1527", "name": "Made-up 1527", "bits": 24, "unit_us": 350, "what": "A made-up learning-code shape.", "source": "a made-up paper", "verified": "a made-up decoder",
                        "fields": [{"key": "address", "bits": 20, "what": "the remote's address"}, {"key": "button", "bits": 4, "what": "which button"}]}]}


def state(mode="idle", data=None, detail="", tx=None):
    now = time.time()
    s = {"mode": {"mode": mode, "detail": detail, "since": now}, "running": [], "now": now, "data": data, "tx": tx or {"radios": []},
         "kit": {"t": now, "rails": {"SDR": True}, "mesh": "off", "wifi": {}, "bat": {}}}
    with open(STATE + ".tmp", "w") as f:
        json.dump(s, f)
    os.replace(STATE + ".tmp", STATE)
    json.dump(BRANDS, open(STATE + ".brands", "w"))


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


def run(steps):
    cmd = ["xvfb-run", "-a", "-s", "-screen 0 1280x720x16", APP, "--hub", "127.0.0.1:%d" % PORT, "--scale", "1.5", "--screen", "remotes", "--run", ";".join(steps + ["quit"])]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    return r.returncode, r.stderr


def shot(name):
    return "shot %s/%s.png" % (SHOTS, name)


def clean(err):
    return "TypeError" not in err and "ReferenceError" not in err and "qrc:/" not in err


FOUND = [{"code_hex": "A5C3F0", "bits": 24, "count": 3, "proved": "fixed", "repeats": "fixed", "summary": "24 bits, the same three times", "family": "EV1527 (made-up)", "confidence": "likely",
          "note": "A learning-code encoder.", "alternatives": ["PT2262"], "fields": {"address": "A5C3F", "button": "0"}, "modulation": "OOK PWM", "pulses": 25, "width_us": 31000, "snr": 21, "flex_spec": "n=made-up,m=OOK_PWM,s=300,l=900,r=9000"},
         {"code_hex": "9F01C2D3E4F5A6B7", "bits": 66, "count": 1, "repeats": "rolling", "family": "", "confidence": "none", "fields": {}, "modulation": "OOK PWM", "pulses": 67, "width_us": 52000, "snr": 14}]

hub = subprocess.Popen([sys.executable, HERE + "/fakehub.py", str(PORT), STATE, ACTIONS])
time.sleep(0.8)
try:
    # 1. idle: Listening starts it on the band shown; the band menu changes only the next start
    state(); forget()
    rc, err = run(["wait 2500", shot("remotes-idle"), "key a", "wait 400", shot("remotes-band-menu"), "key up", "key up", "key a", "wait 300", "key down", "key a", "wait 400"])
    check("the program runs", rc == 0 and clean(err), err[-500:])
    check("idle: choosing 315 MHz sends nothing by itself; Listening then starts there", actions() == [{"a": "tool", "tool": "remotes", "arg": 315.0}], actions())

    # 2. listening: the radio's band wins; a new band retunes at once; Listening stops
    state("remotes", {"packets": 4, "found": FOUND}, "390.00 MHz"); forget()
    rc, err = run(["wait 2500", shot("remotes-heard"), "key a", "wait 400", "key down", "key a", "wait 400", "key down", "key a", "wait 400"])
    check("listening on 390: the menu opens there, the next band (433.92) retunes, Listening stops the radio",
          actions() == [{"a": "tool", "tool": "remotes", "arg": 433.92}, {"a": "quiet"}], actions())

    # 3. the heard list and details; Save keeps the selected one, with its label
    state("remotes", {"packets": 4, "found": FOUND}, "433.92 MHz"); forget()
    rc, err = run(["wait 2500", "key right", "key down", "wait 300", shot("remotes-second"), "key right", "key down", "wait 200", "key left", "key left", "key down", "key down", "key a", "wait 400",
                   "key text g", "key text 8", "wait 200", shot("remotes-save"), "key a", "wait 400"])
    check("Save keeps the selected (second) code with the typed label", actions() == [{"a": "rm_save", "i": 1, "label": "g8"}] and clean(err), (actions(), err[-300:]))

    # 4. Saved captures: Forget is in a menu; Transmit opens the page's menu
    state("remotes", {"packets": 4, "found": FOUND}, "433.92 MHz", {"radios": ["made-up transmitter"], "cap_secs": 30}); forget()
    rc, err = run(["wait 2500", "key down", "key down", "key down", "key a", "wait 400", "key b", "wait 300", "key a", "wait 300", "key a", "wait 400"])
    check("Saved captures: B leaves them; A on the menu's one choice forgets them", actions() == [{"a": "rm_forget"}], actions())

    # 5. a send asks first and names the frequency; leaving the box sends nothing. Checking a frame is not a send.
    state("remotes", {"packets": 4, "found": FOUND}, "433.92 MHz", {"radios": ["made-up transmitter"], "cap_secs": 30, "max_repeats": 20, "gain": 0}); forget()
    rc, err = run(["wait 2500", "key down", "key down", "key down", "key down", "key a", "wait 500", shot("remotes-tx-menu"), "key down", "key a", "wait 500", shot("remotes-tx-ask"),
                   "key a", "wait 400", "key a", "wait 400", "key down", "key a", "wait 500"] + YES)
    a = actions()
    check("Send a tone: the box opens on Cancel and sends nothing; only Yes puts it on the air, on the band shown",
          a == [{"a": "tx_send", "mhz": 433.92, "kind": "tone", "secs": 1, "offset": 0}] and clean(err), (a, err[-400:]))

    # 6. without a transmit radio the kit is asked and refuses: no box, and still nothing on the air
    state("remotes", {"packets": 4, "found": FOUND}, "433.92 MHz"); forget()
    rc, err = run(["wait 2500", "key down", "key down", "key down", "key down", "key a", "wait 500", "key down", "key a", "wait 500"])
    check("with no transmit radio the send goes to the kit, which refuses", actions() == [{"a": "tx_send", "mhz": 433.92, "kind": "tone", "secs": 1, "offset": 0}], actions())

    # 7. checking a frame never sends: it is tx_check, and it opens the server's reading
    state("remotes", {"packets": 4, "found": FOUND}, "433.92 MHz", {"radios": ["made-up transmitter"]}); forget()
    rc, err = run(["wait 2500", "key down", "key down", "key down", "key down", "key a", "wait 500", "key down", "key down", "key down", "key down", "key down", "key a", "wait 500",
                   "key back", "key back", "key back", "key text 1", "key text 0", "key text 1", "wait 200", shot("remotes-check-bits"), "key a", "wait 800", shot("remotes-check-read"), "key a", "wait 300"])
    a = actions()
    check("Check a frame asks the kit to decode it, never to transmit it",
          a == [{"a": "tx_check", "mhz": 433.92, "kind": "frame", "bits": "101", "short": 300, "long": 900, "repeats": 3}] and clean(err), (a, err[-400:]))

    # 8. a named remote: the source and the check are shown; a button asks before it goes out
    state("remotes", {"packets": 4, "found": FOUND}, "433.92 MHz", {"radios": ["made-up transmitter"]}); forget()
    rc, err = run(["wait 2500", "key down", "key down", "key down", "key down", "key a", "wait 500", "key down", "key down", "key down", "key down", "key a", "wait 1200", shot("remotes-brands"),
                   "key a", "wait 600", shot("remotes-brand"), "key down", "key a", "wait 500", "key a", "wait 500"])
    a = actions()
    rc2, err2 = run(["wait 2500", "key down", "key down", "key down", "key down", "key a", "wait 500", "key down", "key down", "key down", "key down", "key a", "wait 1200",
                     "key a", "wait 600", "key down", "key down", "key a", "wait 500"] + YES)
    a += actions()[len(a):]
    err += err2
    check("a named remote: checking a button decodes it; sending one asks first",
          a == [{"a": "tx_check", "mhz": 433.92, "kind": "brand", "brand": "madeup", "which": "open", "pin": 0},
                {"a": "tx_send", "mhz": 433.92, "kind": "brand", "brand": "madeup", "which": "open", "pin": 0}] and clean(err), (a, err[-400:]))

    # 9. a family by its fields: Check and Send are both offered, and only Send asks and transmits
    state("remotes", {"packets": 4, "found": FOUND}, "433.92 MHz", {"radios": ["made-up transmitter"]}); forget()
    rc, err = run(["wait 2500", "key down", "key down", "key down", "key down", "key a", "wait 500", "key down", "key down", "key down", "key down", "key down", "key down", "key a", "wait 1200",
                   "key a", "wait 600", shot("remotes-family"), "key down", "key a", "wait 500", "key text 7", "key a", "wait 400", "key text 1", "key a", "wait 500", shot("remotes-family-ready"), "key a", "wait 600"])
    a = actions()
    check("a family by its fields: the typed values are built and checked, not sent",
          a == [{"a": "tx_check", "mhz": 433.92, "kind": "family", "family": "mu1527", "fields": {"address": 7, "button": 1}}] and clean(err), (a, err[-400:]))

    # 10. the transmit log is only read
    state("remotes", {"packets": 4, "found": FOUND}, "433.92 MHz", {"radios": ["made-up transmitter"], "log": [{"t": now - 60, "kind": "tone", "mhz": 433.92, "secs": 1, "detail": "made-up"}]}); forget()
    rc, err = run(["wait 2500", "key down", "key down", "key down", "key down", "key a", "wait 500", "key up", "key a", "wait 600", shot("remotes-tx-log"), "key a", "wait 300"])
    check("the transmit log opens and sends nothing", actions() == [] and clean(err), (actions(), err[-300:]))

    # 11. nothing heard: Save says so; listening but nothing sliced
    state("remotes", {"packets": 2, "found": []}, "433.92 MHz"); forget()
    rc, err = run(["wait 2500", shot("remotes-none"), "key right", "key down", "key down", "key a", "wait 400", "key y", "wait 300"])
    check("nothing heard: Save asks for nothing; Y stops the radio", actions() == [{"a": "quiet"}] and clean(err), (actions(), err[-300:]))
finally:
    hub.terminate()
print("%d failed" % fails if fails else "all passed")
sys.exit(1 if fails else 0)
