#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Stephen Paul
"""The native Wi-Fi screen against the stand-in server (tests/fakehub.py). Made-up networks and clients; no Wi-Fi
adapter, no sniffer and no radio is behind the server, so nothing is ever put on the air by this file: what the
screen asks is read back. The point of most checks: what takes the Wi-Fi off its network, starts a sniffer or
TRANSMITS asks first and names what it will do, and a passphrase goes out once and nowhere else.

  python3 tests/check_wifi.py /path/to/spectral-native [SHOTS_DIR]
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
PORT = 18101
T = tempfile.mkdtemp()
STATE, ACTIONS = T + "/state.json", T + "/actions.jsonl"
os.makedirs(SHOTS, exist_ok=True)
fails = 0


def check(name, ok, detail=""):
    global fails
    print("%s  %s%s" % ("PASS" if ok else "FAIL", name, ("  (" + str(detail) + ")") if detail and not ok else ""))
    fails += 0 if ok else 1


now = time.time()
LINKS = [{"iface": "wlan0", "label": "Wi-Fi", "kind": "wifi", "addr": "10.0.0.5"}, {"iface": "eth0", "label": "Ethernet", "kind": "eth", "addr": "10.0.1.5"}]
APS = [{"bssid": "02:00:00:00:00:01", "essid": "made-up-lab", "ch": 6, "band": "2.4 GHz", "pwr": -48, "enc": "WPA2", "cipher": "CCMP", "auth": "PSK", "clients": 2, "beacons": 1200, "data": 340, "first": now - 600, "age": 1, "maker": "Made-up Networks"},
       {"bssid": "02:00:00:00:00:02", "essid": "", "hidden": True, "ch": 36, "band": "5 GHz", "pwr": -71, "enc": "OPN", "cipher": "", "auth": "", "clients": 0, "beacons": 300, "data": 0, "first": now - 500, "age": 200, "maker": ""},
       {"bssid": "02:00:00:00:00:03", "essid": "made-up-old", "ch": 11, "band": "2.4 GHz", "pwr": -60, "enc": "WPA", "cipher": "TKIP", "auth": "PSK", "clients": 0, "beacons": 90, "data": 2, "first": now - 300, "age": 4, "maker": "Made-up Routers"}]
CLIENTS = [{"mac": "02:00:00:00:01:01", "bssid": "02:00:00:00:00:01", "net": "made-up-lab", "pwr": -50, "packets": 800, "probes": [], "first": now - 400, "age": 2, "maker": "Made-up Phones"},
           {"mac": "02:00:00:00:01:02", "bssid": "", "net": "", "pwr": -77, "packets": 12, "probes": ["made-up-home", "made-up-cafe"], "first": now - 100, "age": 9, "maker": "private address"}]


def state(sniff=None, monitor=False, wa=None, heard=None, nosniff=False, audit=True):
    s = {"mode": {"mode": "idle", "detail": "", "since": now}, "running": [], "now": time.time(), "data": None, "sniff": dict({"links": LINKS, "band": "abg", "vault": "closed"}, **(sniff or {})),
         "wd": {"ok": True, "on": False}, "wa": dict({"installed": audit}, **(wa or {})), "kit": {"t": now, "rails": {"SDR": True}, "mesh": "off", "wifi": {"conn": "made-up-net", "monitor": monitor}, "bat": {}}}
    json.dump(s, open(STATE, "w"))
    for name, on, body in ((".sniff", heard is not None, heard), (".nosniff", nosniff, 1)):
        if on:
            json.dump(body, open(STATE + name, "w"))
        elif os.path.exists(STATE + name):
            os.remove(STATE + name)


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
    cmd = ["xvfb-run", "-a", "-s", "-screen 0 1280x720x16", APP, "--hub", "127.0.0.1:%d" % PORT, "--scale", "1.5", "--screen", "wifi", "--run", ";".join(steps + ["quit"])]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    return r.returncode, r.stderr


def shot(name):
    return "shot %s/%s.png" % (SHOTS, name)


def clean(err):
    return "TypeError" not in err and "ReferenceError" not in err and "qrc:/" not in err


YES = ["key right", "key a", "wait 500"]
BOTTOM = ["key down"] * 25               # the list clamps at its last row (Job vault)
def up(n):                               # the audit rows are the last ones, whatever shows above them
    return BOTTOM + ["key up"] * n + ["wait 200"]
VAULT, SAVECAP, BEACON, MDK4D, WIFITE, HSHAKE, DEAUTH = 0, 1, 2, 3, 4, 5, 6      # ups from the bottom
ASK = ["key a", "wait 400", "key a", "wait 400", "key a", "wait 300"]      # open the box, A on Cancel, open it again
RUN = {"running": True, "mode": "wifi", "started": now - 95, "t": now, "counts": {"aps": 3, "clients": 2, "assoc": 1, "probing": 1, "open": 1, "hidden": 1}, "saving": False}
HEARD = {"mode": "wifi", "started": now - 95, "t": now, "channel": None, "counts": RUN["counts"], "aps": APS, "clients": CLIENTS}

hub = subprocess.Popen([sys.executable, HERE + "/fakehub.py", str(PORT), STATE, ACTIONS])
time.sleep(0.8)
try:
    # 1. idle: it opens on the Wi-Fi sniffer's row; the sniffer asks first
    state(); forget()
    rc, err = run(["wait 3000", shot("wifi")] + ASK[:1] + [shot("wifi-sniffer-ask")] + ASK[1:] + YES)
    check("the program runs", rc == 0 and clean(err), err[-600:])
    check("the Wi-Fi sniffer: Cancel sends nothing, Yes starts it", actions() == [{"a": "sniff", "mode": "wifi"}], actions())

    # 2. monitor mode asks first; when on, A gives the Wi-Fi back at once
    state(); forget()
    rc, err = run(["wait 2500", "key up", "key up", "key up", "key up"] + ASK[:1] + [shot("wifi-monitor-ask")] + ASK[1:] + YES)
    check("monitor mode: Cancel sends nothing, Yes switches it on", actions() == [{"a": "monitor", "on": True}], actions())
    state(monitor=True); forget()
    rc, err = run(["wait 2500", "key up", "key up", "key up", "key up", "key a", "wait 400"])
    check("monitor mode on: A gives the Wi-Fi back without asking", actions() == [{"a": "monitor", "on": False}], actions())

    # 3. the packet capture names its link and asks; Link chooses another; Kismet asks; Radar opens the radar; Survey launches the survey
    state(); forget()
    rc, err = run(["wait 2500", "key down", "key a", "wait 400", shot("wifi-capture-ask")] + YES + ["key down", "key a", "wait 300", "key up"] + ASK + YES
                  + ["key down", "key down"] + ASK + YES + ["key up", "key up", "key up", "key up", "key a", "wait 700", shot("wifi-to-radar")])
    a = actions()
    check("capture on the Wi-Fi link, then on Ethernet after Link; Kismet after Yes", a == [{"a": "sniff", "mode": "net", "iface": "wlan0"}, {"a": "sniff", "mode": "net", "iface": "eth0"}, {"a": "kismet", "on": True}] and clean(err), (a, err[-300:]))
    state(); forget()
    rc, err = run(["wait 2500", "key up", "key up", "key up", "key a", "wait 400", "key down", "key a", "wait 400"])
    check("Survey launches the survey program; the survey log is said to be in the other window", actions() == [{"a": "launch", "id": "dw-wifi-survey"}], actions())

    # 4. the sniffer running: the list, a network's details, A locks on its channel; View, Channels, Save (asks), stop
    state(RUN, monitor=True, heard=HEARD); forget()
    rc, err = run(["wait 3500", shot("wifi-running"), "key right", "wait 300", shot("wifi-list"), "key a", "wait 400", "key down", "key down", "key right", "wait 300", shot("wifi-ap-detail"), "key left", "key left",
                   "key down", "key a", "wait 300", "key down", "key a", "wait 500", shot("wifi-clients"), "key down"] + ASK + YES + ["key up", "key up", "key up", "key a", "wait 400"])
    a = actions()
    check("A on the strongest network locks on channel 6; Channels: next band; Save asks first; the sniffer's row stops it",
          a == [{"a": "sniff_cmd", "c": {"cmd": "channel", "ch": 6}}, {"a": "sniff_cmd", "c": {"cmd": "band", "band": "bg"}}, {"a": "sniff_cmd", "c": {"cmd": "save", "on": True}}, {"a": "sniff_stop", "back": True}] and clean(err), (a, err[-400:]))

    # 5. locked: A on that network sweeps again; a searching client has no channel to lock on
    state(dict(RUN, channel=6), monitor=True, heard=dict(HEARD, channel=6)); forget()
    rc, err = run(["wait 3500", "key right", "key a", "wait 400", "key left", "key down", "key down", "key a", "wait 300", "key a", "wait 300", "key a", "wait 300", "key a", "wait 300", "key right", "key down", "wait 300", shot("wifi-client-searching"), "key a", "wait 400"])
    a = actions()
    check("locked on 6: A on that network sweeps; Channels sweeps too; a searching client sends nothing",
          a[:1] == [{"a": "sniff_cmd", "c": {"cmd": "channel", "ch": None}}] and all(x.get("a") == "sniff_cmd" and x["c"].get("cmd") in ("channel", "band") for x in a) and clean(err), (a, err[-300:]))

    # 6. a packet capture's counts
    cap = {"mode": "net", "started": now - 40, "t": now, "packets": 5200, "proto": [["TCP", 3000], ["UDP", 1900], ["ARP", 300]], "apps": [["https", 2500], ["dns", 600]],
           "talkers": [["10.0.0.5", 4000, 3100000], ["10.0.0.1", 1200, 90000]], "recent": ["12:00:01 IP 10.0.0.5 > 10.0.0.1: made-up"] * 5}
    state({"running": True, "mode": "net", "iface": "wlan0", "started": now - 40, "t": now, "packets": 5200, "pps": 130, "saving": True, "size": 2400000, "where": "memory", "saved": "net-20261213-120000.pcap"}, heard=cap); forget()
    rc, err = run(["wait 3500", shot("wifi-capture"), "key a", "wait 400"])
    check("the capture's row stops it; its counts draw without errors", actions() == [{"a": "sniff_stop"}] and rc == 0 and clean(err), (actions(), err[-400:]))

    # 7. an audit run: its countdown shows on its own row, and Stop ends it (asks)
    state(wa={"run": {"action": "handshake", "left": 42, "note": "made-up target"}}); forget()
    rc, err = run(["wait 2500", shot("wifi-audit-running")] + up(2) + ASK + YES)      # a run adds its Stop row above Save capture
    check("Stop audit: Cancel sends nothing, Yes stops it", actions() == [{"a": "wa_stop", "back": True}], actions())

    # 8. deauth: the target comes from the scan, then how long for, and THAT is the confirm; B before it sends nothing
    state(RUN, monitor=True, heard=HEARD); forget()
    rc, err = run(["wait 3500"] + up(DEAUTH) + [shot("wifi-audit-rows"), "key a", "wait 500", shot("wifi-audit-target"), "key b", "wait 300",
                                          "key a", "wait 400", "key a", "wait 500", shot("wifi-audit-duration"), "key b", "wait 400"])
    check("Deauth: the target list and the length list both send nothing when left with B", actions() == [] and clean(err), (actions(), err[-400:]))
    state(RUN, monitor=True, heard=HEARD); forget()
    rc, err = run(["wait 3500"] + up(DEAUTH) + ["key a", "wait 400", "key a", "wait 500", "key a", "wait 500"])
    check("Deauth: the strongest network, then 1 min, sends one run against that network only",
          actions() == [{"a": "wa_run", "action": "deauth", "bssid": "02:00:00:00:00:01", "secs": 60, "essid": "made-up-lab", "channel": 6}], actions())

    # 9. beacon flood: a typed name, not a scanned target; then how long for
    state(RUN, monitor=True, heard=HEARD); forget()
    rc, err = run(["wait 3500"] + up(BEACON) + ["key a", "wait 400", shot("wifi-beacon-name")] + ["key back"] * 14
                  + ["key text m", "key text u", "wait 200", "key a", "wait 500", "key down", "key a", "wait 500"])
    check("Beacon flood: the typed name and the chosen length go out, with no target from the scan",
          actions() == [{"a": "wa_run", "action": "mdk4_beacon", "essid": "mu", "secs": 120}], actions())

    # 10. nothing scanned yet, and one audit at a time
    state(); forget()
    rc, err = run(["wait 3000"] + up(DEAUTH) + ["key a", "wait 500", "key a", "wait 500"])
    check("with no scan behind it, Deauth asks for nothing and sends nothing", actions() == [], actions())
    state(RUN, monitor=True, heard=HEARD, wa={"run": {"action": "deauth", "left": 30}}); forget()
    rc, err = run(["wait 3500"] + up(DEAUTH + 1) + ["key a", "wait 500", "key a", "wait 500", "key a", "wait 400"])      # a run adds its Stop row
    check("while one audit runs another cannot be started", not any(x.get("a") == "wa_run" for x in actions()), actions())

    # 11. the job vault: its passphrase is typed into a box that shows dots, goes out once, and is in nothing else
    state({"vault": "closed"}); forget()
    rc, err = run(["wait 3000"] + up(VAULT) + ["key a", "wait 400", shot("wifi-vault-closed"),
                                               "key text v", "key text 9", "key text k", "wait 200", shot("wifi-vault-box"), "key a", "wait 500"])
    a = actions()
    check("Job vault closed: the typed passphrase opens it", a == [{"a": "vault_open", "pass": "v9k"}], a)
    check("the passphrase is in no other request, and in nothing the program printed", open(STATE + ".query").read().find("v9k") < 0 and "v9k" not in err, "it leaked")
    state({"vault": "open"}); forget()
    rc, err = run(["wait 3000"] + up(VAULT) + ASK + YES)
    check("Job vault open: Cancel leaves it open, Yes closes it", actions() == [{"a": "vault_close"}], actions())

    # 12. Save capture with the vault closed asks for the passphrase the same way
    state({"vault": "closed"}, wa={"last": {"action": "handshake", "result": "handshake captured"}}); forget()
    rc, err = run(["wait 3000"] + up(SAVECAP) + ["key a", "wait 400", "key text q", "key a", "wait 500"])
    check("Save capture: with the vault closed it takes the passphrase and copies the capture in", actions() == [{"a": "wa_save", "pass": "q"}] and clean(err), (actions(), err[-300:]))

    # 13. a kit without the sniffers, and one without the audit tools
    state(nosniff=True); forget()
    rc, err = run(["wait 3000", shot("wifi-none"), "key down", "key down", "key down", "key down", "key a", "wait 400"])
    check("without the sniffers there are no sniffer rows to press", not any(x.get("a") in ("sniff", "kismet", "wireshark") for x in actions()) and clean(err), (actions(), err[-300:]))
    state(audit=False); forget()
    steps = ["wait 3000"]
    for i in range(14):
        steps += ["key a", "wait 200", "key a", "wait 200", "key down"]
    rc, err = run(steps)
    bad = [x for x in actions() if x.get("a", "").startswith("wa_") or x.get("a", "").startswith("vault")]
    check("without the audit tools no audit or vault row exists, whatever is pressed", bad == [] and clean(err), (bad, err[-300:]))
finally:
    hub.terminate()
print("%d failed" % fails if fails else "all passed")
sys.exit(1 if fails else 0)
