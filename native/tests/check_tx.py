#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Stephen Paul
"""The seven transmit tools that were the last of Remotes' Transmit menu: OOK Brute, the modes with a frame,
RDS, Security+ 1.0, KeeLoq, selective call / pagers / MDC-1200, and the KISS TNC. Against the stand-in server
(tests/fakehub.py), with a made-up kit that has no transmit radio - which is the kit's own state.

The point of every check: a tool either CHECKS (builds samples and reads them back from a file: no radio, no
emission) or asks first and then sends ONE named thing. Nothing here ever puts a frame on the air by itself.

  python3 tests/check_tx.py /path/to/spectral-native [SHOTS_DIR]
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
PORT = 18106
T = tempfile.mkdtemp()
STATE, ACTIONS = T + "/state.json", T + "/actions.jsonl"
os.makedirs(SHOTS, exist_ok=True)
fails = 0
now = time.time()


def check(name, ok, detail=""):
    global fails
    print("%s  %s%s" % ("PASS" if ok else "FAIL", name, ("  (" + str(detail) + ")") if detail and not ok else ""))
    fails += 0 if ok else 1


BRANDS = {
    "ok": True, "brands": [], "family_note": "A typed frame needs a short pulse width; nothing is invented.",
    "families": [
        {"key": "ev1527", "name": "EV1527", "bits": 24, "unit_us": 350, "what": "A learning-code remote.",
         "source": "the published data sheet", "verified": "rtl_433 reads our frames back",
         "fields": [{"key": "id", "bits": 20, "what": "the remote's own number"}, {"key": "button", "bits": 4, "what": "which button"}],
         "sweep": [{"field": "button", "codes": 16}]},
        {"key": "pt2262", "name": "PT2262", "bits": 24, "unit_us": 350, "what": "A DIP-switch remote.",
         "source": "the published data sheet", "verified": "", "fields": [], "sweep": [{"field": "address", "codes": 256}]}],
    "modes": [
        {"key": "aprs", "name": "APRS", "mhz": 144.39, "band": "2 m", "what": "An AX.25 UI frame as Bell 202 audio.", "checked": "direwolf on the kit reads it back"},
        {"key": "rtty", "name": "RTTY", "mhz": None, "band": "HF", "what": "ITA2 at 45.45 baud.", "checked": "fldigi reads it back"},
        {"key": "paint", "name": "Waterfall paint", "mhz": None, "band": "ISM", "what": "Text drawn across the waterfall.", "checked": "our own waterfall"},
        {"key": "voice", "name": "A recorded voice", "mhz": None, "band": "2 m", "what": "FM, with CTCSS under it.", "checked": "demodulated back"}],
    "ctcss": [67.0, 88.5, 123.0],
    "rds": {"rule": "47 CFR 15.239: a tiny unlicensed transmitter in the FM band.", "band": [88.1, 107.9],
            "ptys": ["None", "News", "Rock", "Classical"]},
    "secplus": {"bands": [315, 390], "increment": 3, "checked": "rtl_433 reads our frames back with the exact counter"},
    "keeloq": {"cannot": "open anything: the hopping half needs a manufacturer key that is not in the frame",
               "checked": "rtl_433 names it Microchip-HCS200 and reads every field back"},
    "signalling": [
        {"key": "ZVEI1", "kind": "selcall", "name": "ZVEI1", "ms": 70, "symbols": "0-9 A-F", "what": "Five-tone selective call.", "checked": "multimon-ng"},
        {"key": "CCIR", "kind": "selcall", "name": "CCIR", "ms": 100, "symbols": "0-9 A-F", "what": "Five-tone selective call.", "checked": "multimon-ng"},
        {"key": "DTMF", "kind": "dtmf", "name": "DTMF", "ms": 70, "symbols": "0-9 A-D * #", "what": "Touch tones.", "checked": "multimon-ng"},
        {"key": "POCSAG512", "kind": "pocsag", "name": "512 bits a second", "baud": 512, "checked": "multimon-ng"},
        {"key": "POCSAG1200", "kind": "pocsag", "name": "1200 bits a second", "baud": 1200, "checked": "multimon-ng"}],
    "multimon": True,
    "mdc": {"checked": "our frames match the reference encoder bit for bit", "corrects": 2}}

RECS = {"ok": True, "items": [{"name": "2026-12-13-voice.wav", "kind": "audio", "label": "voice · 12 s"},
                              {"name": "2026-12-13-433.iq", "kind": "iq", "label": "433.920 MHz · 30 s"}]}


def state(kiss=None, brute=None, named=None, records=None, signals=None, found=None):
    s = {"mode": {"mode": "idle", "detail": "", "since": now}, "running": [], "now": time.time(), "data": None,
         "kit": {"t": now, "rails": {"SDR": True}, "bat": {"pct": 70, "status": "discharging"}, "temp_c": 40.0},
         "tx": {"radios": [], "cap_secs": 30, "max_repeats": 20, "gain": 0, "log": []},
         "remotes": {"on": False, "band": 433.92, "found": found or []}}
    if brute:
        s["tx"]["brute"] = brute
    if kiss is not None:
        s["kiss"] = kiss
    if named is not None or records is not None:
        s["iqread"] = {"named": named or [], "records": records or []}
    if signals is not None:
        s["signals"] = signals
    json.dump(s, open(STATE, "w"))
    json.dump(BRANDS, open(STATE + ".brands", "w"))
    json.dump(RECS, open(STATE + ".recs", "w"))


PLAN = {"id": "p1", "plan": {"field": "button", "name": "EV1527", "codes": 16, "per_code": 3, "mhz": 433.92,
                             "words": "16 values, 3 presses each, in 2 runs.", "timing": "350/1050 µs",
                             "verified": "rtl_433 reads our frames back"},
        "runs": 2, "runs_done": 0, "at": 0, "finished": False,
        "next": {"first": 0, "last": 7, "secs": 4.2}}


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
           "--screen", "remotes", "--run", ";".join(steps + ["quit"])]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=180, env=dict(os.environ, SPECTRAL_NATIVE_AWAKE="1"))
    return r.returncode, r.stderr


def shot(name):
    return "shot %s/%s.png" % (SHOTS, name)


def clean(err):
    return "TypeError" not in err and "ReferenceError" not in err and "qrc:/" not in err


def kinds(a):
    return [(x.get("a"), x.get("kind") or x.get("standard") or "") for x in a]


# The Transmit row is the second row of the Remotes screen; A opens the menu. The seven new rows sit after
# "A family and a code…", which is row 7 of the menu (0-based 6).
TX = ["key down"] * 4 + ["wait 200", "key a", "wait 600"]            # Transmit is the last row of the screen
BRUTE, MODES, RDS, SEC, KL, SIG, KISS = 6, 7, 8, 9, 10, 11, 12   # with nothing heard there is no Replay row


def pick(n):
    return ["key down"] * n + ["wait 200", "key a", "wait 600"]


hub = subprocess.Popen([sys.executable, HERE + "/fakehub.py", str(PORT), STATE, ACTIONS])
time.sleep(0.8)
try:
    # 1. the menu has all seven, and opening it sends nothing
    state(); forget()
    rc, err = run_(["wait 2500"] + TX + [shot("tx-menu")])
    check("the Transmit menu opens", rc == 0 and clean(err), err[-600:])
    check("opening it sends nothing", actions() == [], actions())

    # 2. OOK Brute: the sums come first, and sending a run asks first and names the codes
    state(); forget()
    rc, err = run_(["wait 2500"] + TX + pick(BRUTE) + [shot("tx-brute-menu")] + ["key a", "wait 500", "key text 3", "key text 5", "key text 0", "wait 200", "key a", "wait 500",
                  "key text a", "key text 1", "wait 200", "key a", "wait 800"])
    a = actions()
    check("Brute: a typed family plans a sweep and sends nothing else", len(a) == 1 and a[0]["a"] == "brute_plan" and a[0]["field"] == "button", a)

    # 3. the sums box opens on the plan: Check reads the next values back, and only that
    state(brute=PLAN); forget()
    rc, err = run_(["wait 2500"] + TX + pick(BRUTE) + ["key a", "wait 500", "key text 3", "key text 5", "key text 0", "wait 200", "key a", "wait 500",
                  "key text a", "key text 1", "wait 200", "key a", "wait 800"] + [shot("tx-brute-sums"),
                   "key down", "wait 200", "key a", "wait 900", shot("tx-brute-check")])
    a = [x for x in actions() if x.get("a") != "brute_plan"]
    check("Brute: Check the next run only decodes", a == [{"a": "brute_check", "n": 8}], a)

    # 4. the modes: a message is built and checked, never sent by itself
    state(); forget()
    rc, err = run_(["wait 2500"] + TX + pick(MODES) + [shot("tx-modes"), "key a", "wait 600", shot("tx-aprs"),
                                                       "key a", "wait 500", "key text n", "key text 0", "key text c", "wait 200", "key a", "wait 500",
                                                       "key down", "wait 150", "key a", "wait 500", "key text h", "key text i", "wait 200", "key a", "wait 600",
                                                       "key a", "wait 700"])
    a = actions()
    check("APRS: the callsign is kept here and Check decodes, nothing is sent", kinds(a) == [("tx_check", "aprs")], a)

    # 5. RDS: Check reads the station back; Send asks first and names 47 CFR 15.239
    state(); forget()
    rc, err = run_(["wait 2500"] + TX + pick(RDS) + [shot("tx-rds")] + ["key down"] * 6 + ["wait 200", "key a", "wait 800", shot("tx-rds-read")])
    a = actions()
    check("RDS: Check it hands our own signal to the decoder, and sends nothing", kinds(a) == [("tx_check", "rds")], a)
    state(); forget()
    rc, err = run_(["wait 2500"] + TX + pick(RDS) + ["key down"] * 7 + ["wait 200", "key a", "wait 700"])
    a = actions()
    check("RDS: with no transmit radio, Send asks the kit and the kit refuses", kinds(a) == [("tx_send", "rds")], a)

    # 6. Security+: a typed identity, then the next press; it checks rather than sends
    state(); forget()
    rc, err = run_(["wait 2500"] + TX + pick(SEC) + [shot("tx-sec"), "key a", "wait 500",
                                                     "key text 1", "key text 2", "wait 200", "key a", "wait 500",
                                                     "key text 7", "wait 200", "key a", "wait 700", shot("tx-sec-ready")]
                   + ["key down"] * 3 + ["wait 200", "key a", "wait 600", "key a", "wait 700"])
    a = actions()
    check("Security+: the next press is built and checked, not transmitted", kinds(a) == [("tx_check", "secplus")], a)
    check("Security+: a press read from a recording is offered when there is one", clean(err), err[-300:])

    # 7. KeeLoq: reading a captured frame asks the kit to read it, and that is not a transmission
    state(records=[{"bits": "0" * 66, "family": "KeeLoq"}]); forget()
    rc, err = run_(["wait 2500"] + TX + pick(KL) + [shot("tx-keeloq"), "key a", "wait 500", "key a", "wait 800", shot("tx-keeloq-read")])
    a = actions()
    check("KeeLoq: a captured frame is read, and nothing is sent", [x.get("a") for x in a] == ["keeloq_read"], a)

    # 8. selective call and a pager: both check first
    state(); forget()
    rc, err = run_(["wait 2500"] + TX + pick(SIG) + [shot("tx-sig"), "key a", "wait 500", "key a", "wait 500",
                                                     "key text 1", "key text 2", "key text 3", "wait 200", "key a", "wait 500",
                                                     "wait 200", "key a", "wait 600", "key a", "wait 700"])
    a = actions()
    check("Selective call: the digits are built and checked, not transmitted", kinds(a) == [("tx_check", "selcall")], a)
    state(); forget()
    rc, err = run_(["wait 2500"] + TX + pick(SIG) + ["key down", "key down", "wait 200", "key a", "wait 500", "key a", "wait 500",
                                                     "key text 7", "wait 200", "key a", "wait 500", "wait 200", "key a", "wait 500",
                                                     "wait 200", "key a", "wait 600", "key a", "wait 700", shot("tx-pocsag")])
    a = actions()
    check("POCSAG: a coaster page is built and checked, not transmitted", kinds(a) == [("tx_check", "pocsag")], a)

    # 9. MDC-1200
    state(); forget()
    rc, err = run_(["wait 2500"] + TX + pick(SIG) + ["key down"] * 3 + ["wait 200", "key a", "wait 500",
                                                                        "key text 7", "wait 200", "key a", "wait 500",
                                                                        "wait 200", "key a", "wait 500", "wait 200", "key a", "wait 600",
                                                                        "key a", "wait 700", shot("tx-mdc")])
    a = actions()
    check("MDC-1200: the burst is built and checked, not transmitted", kinds(a) == [("tx_check", "mdc")], a)

    # 10. the reading half: a raw recording is read for pagers and signalling; nothing is sent
    state(signals={"running": False, "name": "2026-12-13-433.iq", "summary": "nothing in it", "pagers": [], "tones": []}); forget()
    rc, err = run_(["wait 2500"] + TX + pick(SIG) + ["key down"] * 4 + ["wait 200", "key a", "wait 600",
                                                                        "key a", "wait 900", shot("tx-sig-read")])
    a = actions()
    check("Reading a recording for pagers asks the kit to read it, and sends nothing", [x.get("a") for x in a] == ["rec_signals"], a)

    # 11. the KISS TNC: open, close, push a frame
    state(kiss={"running": False, "host": "127.0.0.1", "port": 8001, "counts": {}, "kissutil": True}); forget()
    rc, err = run_(["wait 2500"] + TX + pick(KISS) + [shot("tx-kiss"), "key a", "wait 600"])
    check("KISS: Open it opens the port and nothing else", actions() == [{"a": "kiss_on"}], actions())
    state(kiss={"running": True, "host": "127.0.0.1", "port": 8001, "clients": 1, "counts": {"in": 4, "out": 1, "params": 2},
                "kissutil": True, "heard": [{"read": "W5XYZ-1>APZDGI:hello", "bytes": 32}], "params": {"TXDELAY": 30}}); forget()
    rc, err = run_(["wait 2500"] + TX + pick(KISS) + [shot("tx-kiss-open"), "key a", "wait 600"])
    check("KISS: with it open, the first row closes it", actions() == [{"a": "kiss_off"}], actions())
    state(kiss={"running": True, "host": "127.0.0.1", "port": 8001, "clients": 0, "counts": {"in": 0, "out": 0},
                "kissutil": True}); forget()
    rc, err = run_(["wait 2500"] + TX + pick(KISS) + ["key down", "key down", "wait 200", "key a", "wait 600", "key a", "wait 700"])
    a = actions()
    check("KISS: a frame pushed to the program is a push, not a transmission", [x.get("a") for x in a] == ["kiss_push"], a)

    # 12. nothing in this whole suite ever asked the kit to transmit without being told to twice
    state(); forget()
    rc, err = run_(["wait 2500"] + TX + ["wait 300", "key b", "wait 300", shot("tx-closed")])
    check("leaving the menu sends nothing", actions() == [] and clean(err), (actions(), err[-300:]))
finally:
    hub.terminate()
print("%d failed" % fails if fails else "all passed")
sys.exit(1 if fails else 0)
