#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Stephen Paul
"""The native Network screen against the stand-in server (tests/fakehub.py). Made-up links, devices and a
made-up draft. Nothing is scanned: there is no network behind the server, and what the screen asks is read back.
The point of most checks: every scan asks first and says what it will do, and nothing goes out before that.

  python3 tests/check_net.py /path/to/spectral-native [SHOTS_DIR]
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
PORT = 18102
T = tempfile.mkdtemp()
STATE, ACTIONS = T + "/state.json", T + "/actions.jsonl"
os.makedirs(SHOTS, exist_ok=True)
fails = 0
now = time.time()


def check(name, ok, detail=""):
    global fails
    print("%s  %s%s" % ("PASS" if ok else "FAIL", name, ("  (" + str(detail) + ")") if detail and not ok else ""))
    fails += 0 if ok else 1


LINKS = [{"iface": "wlan0", "kind": "wifi", "label": "Wi-Fi", "name": "made-up-net", "scope": "10.0.0.0/24", "net": "10.0.0.0/24", "addr": "10.0.0.5", "gw": "10.0.0.1", "capped": False},
         {"iface": "eth0", "kind": "eth", "label": "Ethernet", "name": "", "scope": "10.0.1.0/24", "net": "10.0.1.0/24", "addr": "10.0.1.5", "gw": "10.0.1.1", "capped": False}]
DEVICES = [{"ip": "10.0.0.1", "label": "router · Made-up Routers", "flags": 2, "deep": False, "kit": False, "looked": True, "other": False},
           {"ip": "10.0.0.5", "label": "this kit", "flags": 0, "deep": False, "kit": True, "looked": True, "other": False},
           {"ip": "10.0.0.22", "label": "Made-up Printers", "flags": 0, "deep": False, "kit": False, "looked": True, "other": False},
           {"ip": "10.0.9.3", "label": "in 10.0.9.0/24", "flags": 1, "deep": False, "kit": False, "looked": True, "other": True, "net": "10.0.9.0/24"}]
CASE = {"id": "case-1", "rev": 3, "where": "memory", "counts": {"devices": 3, "flagged": 2, "deep": 0},
        "devices": DEVICES, "others": {"answering": [{"net": "10.0.9.0/24", "answered": ["10.0.9.1"], "inside": {"hosts": ["10.0.9.3"]}}]}, "left_out": ["10.0.0.99"]}
DEVS = {"10.0.0.1": {"ip": "10.0.0.1", "guess": "a router", "confidence": "likely", "router": True, "maker": "Made-up Routers", "names": ["made-up-gw"], "flags": ["its admin page answers without a password", "an old firmware"],
                     "ports": [{"port": 80, "proto": "tcp", "name": "http", "product": "Made-up httpd", "version": "1.0"}], "says": ["Made-up Router v1"], "deep": False},
        "10.0.0.22": {"ip": "10.0.0.22", "guess": "a printer", "confidence": "guess", "maker": "Made-up Printers", "names": [], "flags": [], "ports": [], "says": [], "deep": False}}
REPORT = "<h1>Network check: draft</h1><h2>In short</h2><p>3 devices found on 10.0.0.0/24, 2 flagged.</p><h2>Devices that deserve attention</h2><h3>10.0.0.1 · a router</h3><p>Made-up.</p>"


def state(case=True, run=None, vault="closed", lab=False, never_err="", links=None, held=0):
    n = {"links": links if links is not None else LINKS, "sel": "wlan0", "case": {"id": CASE["id"], "rev": CASE["rev"], "counts": CASE["counts"], "where": CASE["where"]} if case else None,
         "run": run, "vault": vault, "held": held, "lab": lab, "rate": [500, 100], "max_deep": 16, "never": 4, "never_err": never_err}
    s = {"mode": {"mode": "idle", "detail": "", "since": now}, "running": [], "now": time.time(), "data": None, "net": n,
         "kit": {"t": now, "rails": {"SDR": True}, "mesh": "off", "wifi": {}, "bat": {}}}
    json.dump(s, open(STATE, "w"))
    json.dump(CASE, open(STATE + ".netcase", "w"))
    json.dump(DEVS, open(STATE + ".netdevs", "w"))
    open(STATE + ".netreport", "w").write(REPORT)


def lines(path):
    try:
        return [x.strip() for x in open(path) if x.strip()]
    except OSError:
        return []


def actions():
    return [json.loads(x) for x in lines(ACTIONS)]


def forget():
    for p in (ACTIONS, STATE + ".netasked"):
        try:
            os.remove(p)
        except OSError:
            pass


def run_(steps):
    cmd = ["xvfb-run", "-a", "-s", "-screen 0 1280x720x16", APP, "--hub", "127.0.0.1:%d" % PORT, "--scale", "1.5", "--screen", "net", "--run", ";".join(steps + ["quit"])]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    return r.returncode, r.stderr


def shot(name):
    return "shot %s/%s.png" % (SHOTS, name)


def clean(err):
    return "TypeError" not in err and "ReferenceError" not in err and "qrc:/" not in err


YES = ["key right", "key a", "wait 500"]
def down(n):                             # the highlight starts on "1 · Quick scan"
    return ["key down"] * n + ["wait 200"]
R_PROFILE, R_DEEP, R_OTHERS, R_SPEED, R_REACH, R_REPORT, R_VAULT, R_LAB = 1, 2, 3, 4, 5, 6, 7, 8
ASK = ["key a", "wait 400", "key a", "wait 400", "key a", "wait 300"]      # open the box, A on Cancel, open it again
hub = subprocess.Popen([sys.executable, HERE + "/fakehub.py", str(PORT), STATE, ACTIONS])
time.sleep(0.8)
try:
    # 1. it opens on Quick scan, asks for this link's case, and sends nothing by itself
    state(); forget()
    rc, err = run_(["wait 3500", shot("net")])
    check("the program runs", rc == 0 and clean(err), err[-600:])
    check("the link is named with the state (net=wlan0) and the case is read", open(STATE + ".query").read() == "net=wlan0" and any("case?iface=wlan0" in x for x in lines(STATE + ".netasked")),
          (open(STATE + ".query").read(), lines(STATE + ".netasked")[:3]))
    check("looking sends nothing", actions() == [], actions())

    # 2. the quick scan asks first and names the network; Cancel sends nothing
    state(); forget()
    rc, err = run_(["wait 3000"] + ASK[:1] + [shot("net-quick-ask")] + ASK[1:] + YES)
    check("Quick scan: Cancel sends nothing, Yes starts it on this link", actions() == [{"a": "net_scan", "kind": "quick", "iface": "wlan0", "gentle": False}], actions())

    # 3. Speed: gentle goes with the scan
    state(); forget()
    rc, err = run_(["wait 3000"] + down(R_SPEED) + ["key a", "wait 300", shot("net-gentle")] + ["key up"] * R_SPEED + ["wait 200"] + ASK[:1] + ASK[1:] + YES)
    check("Speed gentle: the scan carries it", actions() == [{"a": "net_scan", "kind": "quick", "iface": "wlan0", "gentle": True}], actions())

    # 4. Other subnets: Reach is stepped, and both it and the typed ranges go with the ask
    state(); forget()
    rc, err = run_(["wait 3000"] + down(R_REACH) + ["key a", "wait 300", "key a", "wait 300", shot("net-reach"),
                    "key up", "key up", "wait 200", "key a", "wait 500", shot("net-others-ask"), "key text 1", "key text 0", "key a", "wait 500"])
    a = actions()
    check("Other subnets: Reach 3 and the typed range go with it", a == [{"a": "net_scan", "kind": "others", "iface": "wlan0", "gentle": False, "reach": 3, "also": ["10"]}], a)

    # 5. a device's details are read by its address; A marks it for the deep scan, A again unmarks it
    state(); forget()
    rc, err = run_(["wait 3500", "key right", "wait 1200", shot("net-device"), "key down", "wait 1200", shot("net-device-2"), "key a", "wait 300", "key a", "wait 300", "key left"])
    check("a device's details come from the server, and marking it sends nothing", any("dev?iface=wlan0&ip=10.0.0.1" in x for x in lines(STATE + ".netasked")) and actions() == [] and clean(err),
          (lines(STATE + ".netasked")[-3:], actions(), err[-300:]))

    # 6. the deep scan takes the marked devices; with none marked it says so
    state(); forget()
    rc, err = run_(["wait 3500"] + down(R_DEEP) + ASK[:1] + ASK[1:] + YES)
    a = actions()
    check("Deep scan: the flagged devices are marked for it and go out as its targets",
          a == [{"a": "net_scan", "kind": "deep", "iface": "wlan0", "gentle": False, "targets": ["10.0.0.1", "10.0.9.3"]}], a)
    state(); forget()
    rc, err = run_(["wait 3500", "key right", "wait 800", "key a", "wait 300", "key down", "key down", "key down", "key down", "key a", "wait 300", "key left"] + down(R_DEEP) + ["key a", "wait 500", "key a", "wait 400"])
    check("with both flagged devices unmarked, the deep scan asks for nothing", actions() == [], actions())

    # 7. a scan running: its own row stops it, the others refuse
    state(run={"state": "running", "kind": "profile", "pct": 42, "label": "looking at 10.0.0.22", "task": "ports", "found": 3, "steps": 2, "step": 1, "rate": 500, "net": "10.0.0.0/24"}); forget()
    rc, err = run_(["wait 3000", shot("net-running"), "key down", "key a", "wait 400", "key up", "key a", "wait 400"])
    check("the running scan's row stops it; another row sends nothing", actions() == [{"a": "net_stop"}], actions())

    # 8. looking inside another network asks first
    state(); forget()
    rc, err = run_(["wait 3500", "key right", "key down", "key down", "key down", "wait 300", shot("net-other-net"), "key a", "wait 400", "key a", "wait 400", "key a", "wait 300"] + YES)
    a = actions()
    check("Look inside: Cancel sends nothing, Yes searches that range only",
          a == [{"a": "net_scan", "kind": "inside", "iface": "wlan0", "gentle": False, "reach": 1, "range": "10.0.9.0/24"}], a)

    # 9. the draft report: it is asked for, shown, and closed
    state(); forget()
    rc, err = run_(["wait 3000"] + down(R_REPORT) + ["key a", "wait 1200", shot("net-report"), "key down", "key b", "wait 300", shot("net-after-report")])
    a = actions()
    check("Report: the kit writes it, the screen reads it back and B closes it",
          a == [{"a": "net_report", "iface": "wlan0"}] and any("report?iface=wlan0" in x for x in lines(STATE + ".netasked")) and clean(err), (a, err[-300:]))

    # 10. the job vault and the lab link
    state(vault="closed"); forget()
    rc, err = run_(["wait 3000"] + down(R_VAULT) + ["key a", "wait 400"])
    check("Job vault closed: A unlocks it", actions() == [{"a": "net_vault"}], actions())
    state(vault="open", held=2, lab=False); forget()
    rc, err = run_(["wait 3000"] + down(R_VAULT) + ["key a", "wait 400", "key down", "key a", "wait 400", shot("net-lab-ask"), "key a", "wait 400", "key a", "wait 300"] + YES)
    check("Job vault open with results held: A keeps them; the lab link asks first", actions() == [{"a": "net_keep"}, {"a": "net_lab", "on": True}], actions())

    # 11. a kit whose never-touch list is broken starts nothing
    state(never_err="the never-touch list could not be read"); forget()
    rc, err = run_(["wait 3000", shot("net-never"), "key down", "key a", "wait 400", "key a", "wait 400", "key down", "key a", "wait 400", "key a", "wait 400"])
    check("with the never-touch list broken, no scan is asked for or started", not any(x.get("a") == "net_scan" for x in actions()) and clean(err), (actions(), err[-300:]))
finally:
    hub.terminate()
print("%d failed" % fails if fails else "all passed")
sys.exit(1 if fails else 0)
