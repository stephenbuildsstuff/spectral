#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Stephen Paul
"""The README's screenshots, taken from the native window against made-up data.

    python3 native/tools/readme_shots.py OUTDIR [screen ...]

OUTDIR gets home.png, listen.png, radar.png, police.png, ships.png and index.png, each 1281x720 - the kit's
854x480 panel at the 1.5 scale its desktop uses - and social-preview.png, 1280x640, for the repository's
Settings > Social preview. pngquant and optipng are used when they are installed.

NOTHING IN THEM IS REAL and nothing may be. Every screen here is drawn against `tests/fakehub.py`, the
stand-in server, with the same invented devices, calls, ships and signals the screen suites use: made-up
trackers, a made-up network, FCC records near a made-up fix, a transport ship called MADE-UP TRADER, and a
spectrum the stand-in generates. No radio is opened, nothing is transmitted, and no screenshot of the owner's
own kit - with the names of real networks, real trackers and a real position on it - goes near this.

The scenes come from the suites in native/tests, which already hold them: this reads each suite's own setup
(everything above the line where it starts the stand-in) rather than keeping a second copy that could drift.
"""
import os
import shutil
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
NATIVE = os.path.dirname(HERE)
TESTS = os.path.join(NATIVE, "tests")
APP = os.environ.get("SPECTRAL_NATIVE", os.path.join(NATIVE, "build-host", "spectral-native"))
PORT = 18777
SCALE = "1.5"

# screen -> (the suite whose scene to borrow, how to build the state, how long to let it settle)
SCENES = {
    "home":   ("check_radar.py", lambda g: g["state"](g["radar"]()), 2600),
    "radar":  ("check_radar.py", lambda g: g["state"](g["radar"]()), 3000),
    "police": ("check_police.py", None, 3000),   # its own setup leaves the screen with calls on it
    "ships":  ("check_tracks.py", lambda g: g["state"]("ais", g["SHIPS"]), 4200),
    "index":  ("check_index.py", None, 2600),
    "listen": ("check_tools.py", lambda g: g["state"](), 3200),
}
# the window's own name for each, where it differs from the picture's
WINDOW = {"ships": "ais"}
# Listen's waterfall: a made-up band, so the picture shows the screen doing its job. 104.1 is a frequency,
# not a station: the stand-in invents the signal and there is no receiver behind it.
SPECTRUM = {"lo": 103588000, "bin": 2440, "n": 420, "vlo": -110.0, "vhi": -20.0, "floor": -101.0,
            "msg": "Tuned to 104.100 MHz",
            "sigs": [[104100000, 180000, -41.0], [103700000, 150000, -63.0], [104500000, 160000, -58.0],
                     [103900000, 22000, -78.0], [104320000, 30000, -72.0]]}


def scene(suite):
    """A suite's made-up world, without running the suite: everything it does before it starts the stand-in."""
    src = open(os.path.join(TESTS, suite)).read().split("hub = subprocess.Popen")[0]
    g = {"__name__": "scene", "__file__": os.path.join(TESTS, suite)}
    old = sys.argv
    sys.argv = [suite, APP, tempfile.mkdtemp()]
    try:
        exec(compile(src, suite, "exec"), g)
    finally:
        sys.argv = old
    return g


def shoot(picture, out):
    suite, build, settle = SCENES[picture]
    g = scene(suite)
    state, actions = g["STATE"], g["ACTIONS"]
    if build:
        build(g)
    elif "state" in g:
        g["state"]()
    if picture == "listen":
        import json
        with open(state + ".spectrum", "w") as f:
            json.dump(SPECTRUM, f)
    hub = subprocess.Popen([sys.executable, os.path.join(TESTS, "fakehub.py"), str(PORT), state, actions])
    time.sleep(1.0)
    try:
        path = os.path.join(out, picture + ".png")
        run = "wait %d;shot %s;quit" % (settle, path)
        cmd = ["xvfb-run", "-a", "-s", "-screen 0 1280x720x24", APP, "--hub", "127.0.0.1:%d" % PORT,
               "--scale", SCALE, "--screen", WINDOW.get(picture, picture), "--run", run]
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=180,
                           env=dict(os.environ, SPECTRAL_NATIVE_AWAKE="1"))
        bad = [l for l in r.stderr.splitlines() if "qrc:/" in l or "TypeError" in l or "ReferenceError" in l]
        ok = os.path.exists(path) and not bad
        print("%-8s %s%s" % (picture, "ok" if ok else "FAILED", ("  " + bad[0]) if bad else ""))
        return ok
    finally:
        hub.terminate()


def squeeze(path):
    for cmd in (["pngquant", "--force", "--skip-if-larger", "--quality", "70-95", "--output", path, path],
                ["optipng", "-quiet", "-o2", path]):
        if shutil.which(cmd[0]):
            subprocess.run(cmd, capture_output=True)


def social(out):
    """1280x640 for the repository's social preview: the home screen, cropped to the tiles."""
    try:
        from PIL import Image
    except ImportError:
        print("social   skipped (no Pillow)")
        return
    src = os.path.join(out, "home.png")
    if not os.path.exists(src):
        return
    im = Image.open(src).convert("RGB")
    w, h = im.size
    top = max(0, (h - 640) // 2)
    im.crop((max(0, (w - 1280) // 2), top, max(0, (w - 1280) // 2) + 1280, top + 640)).save(
        os.path.join(out, "social-preview.png"))
    squeeze(os.path.join(out, "social-preview.png"))
    print("social   ok")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    outdir = sys.argv[1]
    os.makedirs(outdir, exist_ok=True)
    want = sys.argv[2:] or list(SCENES)
    bad = [p for p in want if p not in SCENES]
    if bad:
        sys.exit("not a picture: %s (have: %s)" % (", ".join(bad), ", ".join(SCENES)))
    fails = 0
    for picture in want:
        if shoot(picture, outdir):
            squeeze(os.path.join(outdir, picture + ".png"))
        else:
            fails += 1
    if "home" in want:
        social(outdir)
    print("%d failed" % fails if fails else "all taken; look at every one before publishing it")
    sys.exit(1 if fails else 0)
