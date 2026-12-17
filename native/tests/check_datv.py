#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Stephen Paul
"""Digital television (DVB-S, DVB-S2) on Listen's Settings tab, against the stand-in server (tests/fakehub.py).
Made-up locks, packet counts and pictures; what the screen asks of the server is read back.

The two things this card must get right, and the reasons they are worth a suite:

  IT DOES NOT TAKE THE RADIO. datvrx reads a copy of the receiver's own IQ through digirx's tee, so starting a
  decode must send `datv_on` and NOTHING else - no stopping the receiver, no reopening the dongle. Every other
  decoder on this screen that opens the radio itself says so in its menu; this one must not behave like one.

  RECEIVE ONLY. Nothing here, on any path, may send a transmit action. `datvtx` exists and is not wired to this
  screen on purpose.

It also pins the two drawing faults this strip was fixed for: a bitrate eaten by the verdict's elide, and an
unmeasured MER drawn as "0.0 dB" beside the words saying no reading had been taken.

  python3 tests/check_datv.py /path/to/spectral-native [SHOTS_DIR]
"""
import json
import os
import struct
import subprocess
import sys
import tempfile
import time
import zlib

APP = sys.argv[1]
SHOTS = sys.argv[2] if len(sys.argv) > 2 else "/tmp/native-shots"
HERE = os.path.dirname(os.path.abspath(__file__))
PORT = 18109
T = tempfile.mkdtemp()
STATE, ACTIONS = T + "/state.json", T + "/actions.jsonl"
os.makedirs(SHOTS, exist_ok=True)
fails = 0
now = time.time()


def make_png(path, w, h):
    """The smallest honest PNG: one grey square, with its chunks and checksums as the format asks."""
    raw = b"".join(b"\x00" + bytes([40 + (y * 8) % 160] * (3 * w)) for y in range(h))

    def chunk(kind, body):
        return (struct.pack(">I", len(body)) + kind + body
                + struct.pack(">I", zlib.crc32(kind + body) & 0xffffffff))

    png = (b"\x89PNG\r\n\x1a\n"
           + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(raw, 9))
           + chunk(b"IEND", b""))
    open(path, "wb").write(png)


def check(name, ok, detail=""):
    global fails
    print("%s  %s%s" % ("PASS" if ok else "FAIL", name, ("  (" + str(detail) + ")") if detail and not ok else ""))
    fails += 0 if ok else 1


def state(datv):
    data = {"f": 1255000000, "mode": "nfm", "modes": ["NFM", "AM", "WFM"], "bw": 24000, "step": 1000, "sql": -60,
            "lv": 0.5, "level": 12.0, "g": {"id": "fav", "name": "Favourites"}, "gains": [0, 20],
            "zoom": 1, "scan": False, "holding": False, "rec": {"audio": False, "iq": False}, "srcfile": None,
            "remote": {"rig": "off", "stream": None}, "name": "", "near": [], "opts": {}, "rate": 1024000,
            "centre": 1255000000, "dev": "rtl", "devs": [], "direct": False, "err": "", "hung": False, "i": 0,
            "locked": False, "rds": None, "src": "sdr", "t": now, "set": {"fps": 5, "avg": 0.5}}
    s = {"mode": {"mode": "listen", "detail": "1255.000 MHz", "since": now}, "running": ["listen"],
         "now": time.time(), "data": data, "datv": datv,
         "kit": {"t": now, "rails": {"SDR": True}, "bat": {"pct": 70, "status": "discharging"}, "temp_c": 40.0}}
    json.dump(s, open(STATE, "w"))
    json.dump({"tools": []}, open(STATE + ".meta", "w"))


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


DUMP = T + "/dump.json"


def words(path=DUMP):
    """Every piece of text the window was drawing, in paint order."""
    try:
        doc = json.load(open(path))
    except Exception:
        return []
    return [i["text"] for i in doc["items"] if i.get("text", "").strip()]


def said(bit, path=DUMP):
    return any(bit in w for w in words(path))


def boxes(path=DUMP):
    try:
        doc = json.load(open(path))
    except Exception:
        return []
    return doc["items"]


def clean(err):
    return "TypeError" not in err and "ReferenceError" not in err and "qrc:/" not in err


# Settings is the fourth tab. The row list is reached with one key down (which lands on row 0), so `row(n)`
# arrives at row n+1: Digital TV is row 25 of Settings, which is 24 presses. The five decoders added between
# VOR bearing and Decoder apps moved this list twice, and when it moved, the suites that counted presses went
# on passing while testing the wrong row - so every run here opens the menu and CHECKS ITS TITLE first.
SET = ["key tab", "key tab", "key tab", "wait 500", "key down", "wait 200"]
DATV = 24


def row(n):
    return ["key down"] * n + ["wait 250"]


TO_DATV = SET + row(DATV)

OFF = {"have": True, "on": False, "why_not": None}
HUNTING = {"have": True, "on": True, "lock": False, "nothing": False, "standard": "dvb-s", "symrate": 333000,
           "fec": "1/2", "fec_from": "you", "quality": "Looking for the signal…", "packets": 0, "mer": 0.0,
           "ts_path": "/home/kali/datv/stream.ts"}
LOCKED = {"have": True, "on": True, "lock": True, "nothing": False, "standard": "dvb-s", "symrate": 333000,
          "fec": "1/2", "fec_from": "you", "modulation": "QPSK", "quality": "Locked, the picture should be clean",
          "packets": 1919, "badsync": 0, "warmup": 8, "bitrate": 1_240_000, "cnr": 14.2, "mer": 19.8,
          "ts_path": "/home/kali/datv/stream.ts", "playing": False, "player": None, "player_err": None}


def plus(base, **kw):
    out = dict(base)
    out.update(kw)
    return out


hub = subprocess.Popen([sys.executable, HERE + "/fakehub.py", str(PORT), STATE, ACTIONS])
time.sleep(0.8)
try:
    # ------------------------------------------------------------------ the row, and that it is the right row
    state(OFF); forget()
    rc, err = run_(["wait 2500"] + TO_DATV + [shot("datv-row"), "dump " + DUMP])
    check("the program runs and Settings has the Digital TV row", rc == 0 and clean(err), err[-700:])
    # The row draws its name in capitals, which is also what keeps this check and the one below apart: the
    # row says DIGITAL TV and only the menu's own title says Digital TV.
    check("the row is named for both standards", said("DIGITAL TV (DVB-S, DVB-S2)"),
          [w for w in words() if "DVB" in w])
    check("looking at the row sends the kit nothing", actions() == [], actions())

    state(OFF); forget()
    rc, err = run_(["wait 2500"] + TO_DATV + ["key a", "wait 600", shot("datv-menu-off"), "dump " + DUMP])
    check("A opens Digital TV and not a neighbour of it", said("Digital TV") and clean(err), words()[-14:])
    check("opening the menu still sends nothing", actions() == [], actions())
    check("it says it reads the receiver's own signal, so the waterfall keeps working",
          said("IT READS THE RECEIVER'S OWN SIGNAL"), "")
    check("it says the symbol rate has to be given", said("YOU MUST GIVE IT THE SYMBOL RATE"), "")
    check("it says the stream is written to a file, and receive only", said("Receive only"), "")

    # ------------------------------------------------------------------ starting it
    state(OFF); forget()
    rc, err = run_(["wait 2500"] + TO_DATV + ["key a", "wait 600", "key a", "wait 700"])
    check("Start sends datv_on and NOTHING ELSE: it does not take the radio",
          actions() == [{"a": "datv_on"}], actions())

    # ------------------------------------------------------------------ not installed
    state({"have": False, "on": False, "why_not": "datvrx is not installed", "err": None}); forget()
    rc, err = run_(["wait 2500"] + TO_DATV + ["key a", "wait 600", shot("datv-menu-none"), "dump " + DUMP,
                                              "key a", "wait 500"])
    check("without datvrx it says the kit cannot decode it", said("This kit cannot decode it"), words()[-10:])
    check("and there is nothing to press: A sends nothing", actions() == [] and clean(err), (actions(), err[-300:]))

    state(plus(OFF, why_not="the receiver is not running")); forget()
    rc, err = run_(["wait 2500"] + TO_DATV + ["key a", "wait 600", "dump " + DUMP])
    check("a reason it cannot start yet is shown as things stand",
          said("As things stand: the receiver is not running"), words()[-8:])

    # ------------------------------------------------------------------ while it hunts
    state(HUNTING); forget()
    rc, err = run_(["wait 2800", shot("datv-hunting"), "dump " + DUMP])
    check("hunting: the strip says the standard and the symbol rate", said("DVB-S") and said("333 kS/s"), words())
    check("hunting: it says what it is doing rather than claiming a picture",
          said("Looking for the signal"), words())
    check("an unmeasured MER is not drawn as 0.0 dB", not said("0.0 dB"), [w for w in words() if "dB" in w])
    check("nothing is sent while it hunts", actions() == [] and clean(err), (actions(), err[-300:]))

    # ------------------------------------------------------------------ locked
    state(LOCKED); forget()
    rc, err = run_(["wait 2800", shot("datv-locked"), "dump " + DUMP])
    check("locked: the strip says the verdict, the packets and the bitrate",
          said("Locked") and said("1919 packets") and said("1.24 Mbit/s"), words())
    check("locked: the MER a person turns the antenna by is on the strip", said("19.8 dB"), words())
    check("the counts keep their own room: the bitrate is not eaten by the verdict's elide",
          not any(w.endswith("…") and "Mbit" in w for w in words()), words())

    state(plus(LOCKED, fec_from="the signal", standard="dvb-s2", modulation="8PSK", fec="3/4")); forget()
    rc, err = run_(["wait 2800", shot("datv-s2"), "dump " + DUMP])
    check("DVB-S2: a code rate the SIGNAL gave is news, so it goes on the strip",
          said("DVB-S2  8PSK 3/4"), [w for w in words() if "DVB" in w])

    # ------------------------------------------------------------------ the picture
    # A real picture, built here rather than written out as hex: a hand-made PNG that one libpng accepts and
    # the kit's rejects proves nothing about this screen, and the screen did the right thing with it - said it
    # could not decode it - which the suite then called a fault.
    still = T + "/still.png"
    make_png(still, 16, 16)
    state(plus(LOCKED, still=still, video={"codec": "h264", "width": 352, "height": 288, "fps": 25.0})); forget()
    rc, err = run_(["wait 3000", shot("datv-still"), "dump " + DUMP])
    check("with a picture the strip grows and shows it",
          any(i["class"] == "Image" and i["w"] > 0 and i["h"] > 0 for i in boxes()) and clean(err),
          err[-300:])
    check("it says what was RECEIVED, not what the thumbnail is",
          said("H264  352×288  25 fps"), [w for w in words() if "352" in w])

    state(plus(LOCKED, playing=True, player="mpv", still=still,
               video={"codec": "h264", "width": 352, "height": 288, "fps": 25.0})); forget()
    rc, err = run_(["wait 3000", shot("datv-playing"), "dump " + DUMP])
    check("playing: the strip says so, beside what was received", said("playing in mpv"), words())
    check("playing: looking at it sends nothing", actions() == [] and clean(err), (actions(), err[-300:]))

    # ------------------------------------------------------------------ the two buttons
    state(LOCKED); forget()
    rc, err = run_(["wait 2500"] + TO_DATV + ["key a", "wait 600", shot("datv-menu-on"), "dump " + DUMP,
                                              "key a", "wait 700"])
    check("locked and not playing: it offers to play it full screen, and says it joins in progress",
          said("Watch it full screen") and said("joins the stream in progress"), words()[-12:])
    check("that button asks for the picture and nothing else", actions() == [{"a": "datv_watch_on"}], actions())

    state(LOCKED); forget()
    rc, err = run_(["wait 2500"] + TO_DATV + ["key a", "wait 600", "key down", "wait 250", "key a", "wait 700"])
    check("the second button stops the decode", actions() == [{"a": "datv_off"}], actions())

    state(plus(LOCKED, playing=True, player="mpv")); forget()
    rc, err = run_(["wait 2500"] + TO_DATV + ["key a", "wait 600", shot("datv-menu-playing"), "dump " + DUMP,
                                              "key a", "wait 700"])
    check("while it plays, the first button closes the picture",
          said("Close the picture") and not said("Watch it full screen"), words()[-12:])
    check("and that is all it sends: the decode carries on", actions() == [{"a": "datv_watch_off"}], actions())

    state(plus(LOCKED, playing=True, player="mpv", player_dropped=393216)); forget()
    rc, err = run_(["wait 2500"] + TO_DATV + ["key a", "wait 600", "dump " + DUMP])
    check("a player that cannot keep up says so, and says the decode is not affected",
          said("It is behind: 384 kB") and said("The decode is not affected"), words()[-10:])

    state(plus(LOCKED, playing=False, player_err="mpv is not installed")); forget()
    rc, err = run_(["wait 2500"] + TO_DATV + ["key a", "wait 600", "dump " + DUMP])
    check("a player that would not start is reported", said("The player said: mpv is not installed"), words()[-10:])

    # ------------------------------------------------------------------ off again, and the whole run
    state(OFF); forget()
    rc, err = run_(["wait 2800", shot("datv-off"), "dump " + DUMP])
    check("off: there is no strip at all, and the waterfall keeps the height",
          not said("DVB-S") and not said("kS/s"), [w for w in words() if "DVB" in w or "S/s" in w])

    everything = []
    for d in (OFF, HUNTING, LOCKED, plus(LOCKED, playing=True, player="mpv")):
        state(d); forget()
        rc, err = run_(["wait 2500"] + TO_DATV + ["key a", "wait 600", "key a", "wait 500", "key b", "wait 300"])
        everything += actions()
    check("receive only: nothing this card can be made to send is a transmit action",
          not any("tx" in str(a.get("a", "")) or "ptt" in str(a.get("a", "")) for a in everything), everything)
    check("and every action it sends is one of its own four",
          all(a.get("a") in ("datv_on", "datv_off", "datv_watch_on", "datv_watch_off") for a in everything),
          everything)
finally:
    hub.terminate()
print("%d failed" % fails if fails else "all passed")
sys.exit(1 if fails else 0)
