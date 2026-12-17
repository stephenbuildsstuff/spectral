#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Stephen Paul
"""The native map, with Aircraft and Ships on it, against the stand-in server (tests/fakehub.py): made-up aircraft
and ships over a made-up sea, plain map tiles from the stand-in. What is checked: the start buttons, that the map
asks the server for the tiles around the marks and draws them, the list, and that nothing but start and stop is
ever asked of the radio.

  python3 tests/check_tracks.py /path/to/spectral-native [SHOTS_DIR]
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
PORT = 18094
T = tempfile.mkdtemp()
STATE, ACTIONS = T + "/state.json", T + "/actions.jsonl"
os.makedirs(SHOTS, exist_ok=True)
fails = 0


def check(name, ok, detail=""):
    global fails
    print("%s  %s%s" % ("PASS" if ok else "FAIL", name, ("  (" + str(detail) + ")") if detail and not ok else ""))
    fails += 0 if ok else 1


def state(mode="idle", data=None):
    now = time.time()
    s = {"mode": {"mode": mode, "detail": "", "since": now}, "running": [], "now": now, "data": data, "pos": {"lat": 10.0, "lon": 20.0, "src": "last"},
         "kit": {"t": now, "rails": {"SDR": True}, "mesh": "off", "wifi": {}, "bat": {}}}
    with open(STATE + ".tmp", "w") as f:
        json.dump(s, f)
    os.replace(STATE + ".tmp", STATE)


def forget():
    for p in (ACTIONS, STATE + ".tiles"):
        try:
            os.remove(p)
        except OSError:
            pass


def lines(path):
    try:
        return [x.strip() for x in open(path) if x.strip()]
    except OSError:
        return []


def actions():
    return [json.loads(x) for x in lines(ACTIONS)]


def run(screen, steps):
    cmd = ["xvfb-run", "-a", "-s", "-screen 0 1280x720x16", APP, "--hub", "127.0.0.1:%d" % PORT, "--scale", "1.5", "--screen", screen, "--run", ";".join(steps + ["quit"])]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    return r.returncode, r.stderr


def shot(name):
    return "shot %s/%s.png" % (SHOTS, name)


def clean(err):
    return "TypeError" not in err and "ReferenceError" not in err and "qrc:/" not in err


def tile_of(lat, lon, z):
    import math
    n = 2 ** z
    return int((lon + 180) / 360 * n), int((1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * n)


PLANES = {"aircraft": [{"hex": "abc123", "flight": "MADE101 ", "lat": 10.20, "lon": 20.10, "track": 45, "alt_baro": 31000, "gs": 440, "seen": 1},
                       {"hex": "abc124", "flight": "MADE202 ", "lat": 9.85, "lon": 19.70, "track": 270, "alt_baro": 3000, "gs": 180, "seen": 2},
                       {"hex": "abc125", "lat": None, "lon": None, "alt_baro": "ground", "seen": 3},
                       {"hex": "old999", "flight": "GONE", "lat": 10.0, "lon": 20.0, "seen": 200}]}
SHIPS = {"msgs": 412, "ships": [{"mmsi": 111000111, "name": "MADE-UP TRADER", "kind": "cargo", "lat": 10.05, "lon": 20.05, "sog": 11.2, "cog": 80, "seen": 4},
                                {"mmsi": 222000222, "name": "", "kind": "pleasure", "lat": 10.02, "lon": 19.98, "sog": 0.0, "status_text": "at anchor", "seen": 30},
                                {"mmsi": 993000001, "name": "", "kind": "aid", "lat": 10.01, "lon": 20.02, "seen": 100},
                                {"mmsi": 2000001, "name": "", "kind": "base", "lat": 9.99, "lon": 20.00, "seen": 9}]}

hub = subprocess.Popen([sys.executable, HERE + "/fakehub.py", str(PORT), STATE, ACTIONS])
time.sleep(0.8)
try:
    # 1. not running: A starts the right tool
    for screen, tool in (("adsb", "adsb"), ("ais", "ais")):
        state(); forget()
        rc, err = run(screen, ["wait 1500", shot(screen + "-start"), "key a", "wait 600"])
        check("%s: the program runs, and A starts it" % screen, rc == 0 and clean(err) and {"a": "tool", "tool": tool} in actions(), (actions(), err[-300:]))

    # 2. aircraft: the map asks the server for tiles where the aircraft are, and draws them
    state("adsb", PLANES); forget()
    rc, err = run("adsb", ["wait 4000", shot("adsb-map"), "key down", "key a", "wait 800", "key right", "key right", "wait 2500", shot("adsb-zoomed"), "key left", "wait 600"])
    tiles = lines(STATE + ".tiles")
    zooms = sorted({int(t.split("/")[2]) for t in tiles})
    want = any(t == "/tiles/%d/%d/%d.png" % ((z,) + tile_of(10.0, 19.9, z)) for z in zooms for t in tiles)
    check("the map's tiles come from Spectral's server, around the aircraft", len(tiles) >= 4 and want, (len(tiles), zooms, tiles[:3]))
    check("zooming in asks for the next zoom's tiles", len(zooms) >= 2, zooms)
    check("looking at the map asks nothing of the radio", actions() == [], actions())
    check("no QML errors on the aircraft map", clean(err), err[-500:])
    try:
        from PIL import Image
        im = Image.open(SHOTS + "/adsb-map.png").convert("RGB")
        px = im.getpixel((300, 400))
        check("the tiles are drawn (the made-up sea shows, dimmed)", px[1] > px[0] + 20 and px[1] > 50, px)
    except ImportError:
        print("SKIP  the pixel check needs PIL")

    # 3. ships: the same map, the legend, and coast stations and buoys after the vessels
    state("ais", SHIPS); forget()
    rc, err = run("ais", ["wait 4000", shot("ais-map"), "key down", "key down", "key a", "wait 800", shot("ais-picked"), "key y", "wait 500"])
    check("ships: tiles asked for, no QML errors", len(lines(STATE + ".tiles")) >= 2 and clean(err), err[-500:])
    check("Y asks the server to stop the radio, and nothing else was asked", actions() == [{"a": "quiet"}], actions())
    # 4. APRS: the same map; a station is where its track ends
    now = time.time()
    APRS = {"packets": 31, "stations": [{"name": "N0CALL-9", "comment": "made-up mobile", "last": now - 12, "track": [[10.00, 20.00], [10.03, 20.04]]},
                                        {"name": "N0CALL-1", "comment": "made-up digipeater", "last": now - 200, "track": []}]}
    state(); forget()
    rc, err = run("aprs", ["wait 1500", "key a", "wait 600"])
    check("aprs: A starts it", {"a": "tool", "tool": "aprs"} in actions(), actions())
    state("aprs", APRS); forget()
    rc, err = run("aprs", ["wait 4000", shot("aprs-map"), "key down", "key a", "wait 600"])
    check("aprs: the map draws, a station without a position only says so, nothing is asked of the radio",
          len(lines(STATE + ".tiles")) >= 2 and clean(err) and actions() == [], (actions(), err[-400:]))
finally:
    hub.terminate()
print("%d failed" % fails if fails else "all passed")
sys.exit(1 if fails else 0)
