#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Stephen Paul
"""The native Mesh screen against the stand-in server (tests/fakehub.py). Made-up meshes, nodes and messages;
there is no radio behind the server, so nothing here is sent anywhere: what the screen asks is read back.

  python3 tests/check_mesh.py /path/to/spectral-native [SHOTS_DIR]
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
PORT = 18100
T = tempfile.mkdtemp()
STATE, ACTIONS = T + "/state.json", T + "/actions.jsonl"
os.makedirs(SHOTS, exist_ok=True)
fails = 0


def check(name, ok, detail=""):
    global fails
    print("%s  %s%s" % ("PASS" if ok else "FAIL", name, ("  (" + str(detail) + ")") if detail and not ok else ""))
    fails += 0 if ok else 1


now = time.time()
MC_T = [{"id": "mc-pub", "mesh": "mc", "kind": "channel", "name": "Public", "last": now - 120, "unread": 0, "prev": "made-up: anyone on?", "fixed": True},
        {"id": "mc-dm-1", "mesh": "mc", "kind": "dm", "name": "Made-up Hill", "last": now - 4000, "unread": 0, "prev": "ok"}]
MT_T = [{"id": "mt-ch-0", "mesh": "mt", "kind": "channel", "name": "LongFast", "last": now - 60, "unread": 2, "prev": "made-up: test"},
        {"id": "mt-dm-1", "mesh": "mt", "kind": "dm", "name": "Made-up Base", "last": now - 9000, "unread": 0, "prev": ""}]
MSGS = {"mc-pub": [{"t": now - 300, "name": "Made-up Hill", "text": "anyone on?", "hops": 1, "snr": 7.25}, {"t": now - 200, "out": True, "text": "here", "status": "heard"}],
        "mt-ch-0": [{"t": now - 500, "name": "Made-up Base", "text": "test from the base", "hops": 0, "snr": 9.5, "pkt": 111}, {"t": now - 400, "out": True, "text": "copy", "status": "delivered", "pkt": 112, "reply": 111},
                    {"t": now - 60, "name": "Made-up Rover", "text": "👍", "emoji": True, "reply": 112, "pkt": 113}]}
MC_N = [{"id": "mc:aa11", "mesh": "mc", "name": "Made-up Hill", "kind": "repeater", "last": now - 100, "hops": 1, "snr": 7.2, "fav": True, "lat": 10.01, "lon": 20.02, "key": "ab" * 32},
        {"id": "mc:bb22", "mesh": "mc", "name": "Made-up Walker", "kind": "chat", "last": now - 5000, "hops": None, "fav": False}]
MT_N = [{"id": "mt:!cc33", "mesh": "mt", "name": "Made-up Base", "short": "MUB", "kind": "CLIENT", "hw": "HELTEC_V3", "last": now - 40, "hops": 0, "snr": 9.5, "rssi": -80, "fav": False, "ignored": False,
         "lat": 10.05, "lon": 20.07, "battery": 88, "voltage": 4.05, "chutil": 3.2, "airtx": 0.4, "uptime": 90000}]
PK = {"mc": [{"t": now - 30, "type": "ADVERT", "from": "aa11", "route": "FLOOD", "snr": 7.0, "hash": "h1"}],
      "mt": [{"t": now - 10, "port": "TEXT_MESSAGE_APP", "from": "!cc33", "to": "^all", "hops": 0, "snr": 9.5, "rssi": -80, "id": 5, "info": {"channel": 0}}]}


ADMIN = {"ok": True, "node": "mc:aa11", "login": None, "saved": False, "log": []}


def book(on="meshcore"):
    e = lambda m, th: {"ok": True, "on": (on == "meshcore") == (m == "mc") and on != "off", "connecting": False, "busy": [], "unread": sum(t["unread"] for t in th), "threads": th,
                       "ver": {"msgs": 1, "nodes": 1, "pk": 1, "cfg": 1}, "max": 133 if m == "mc" else 200, "results": [], "res_n": 0}
    b = {"/api/mesh": {"on": on, "mc": e("mc", MC_T), "mt": e("mt", MT_T)}, "/api/mesh/nodes?m=mc": {"ok": True, "nodes": MC_N}, "/api/mesh/nodes?m=mt": {"ok": True, "nodes": MT_N},
         "/api/mesh/packets?m=mc&limit=200": {"ok": True, "packets": PK["mc"]}, "/api/mesh/packets?m=mt&limit=200": {"ok": True, "packets": PK["mt"]}}
    for th in ("mc-pub", "mc-dm-1", "mt-ch-0", "mt-dm-1", "mt:dm:made-up"):
        b["/api/mesh/msgs?thread=%s&limit=200" % th.replace(":", "%3A")] = {"ok": True, "msgs": MSGS.get(th, [])}
    b["/api/mesh/admin?node=mc%3Aaa11"] = ADMIN
    b["/api/mesh/settings?m=mc"] = {"ok": True, "rows": [{"key": "tx", "label": "TX power (dBm)", "type": "int", "value": 20}, {"key": "name", "label": "Name", "type": "text", "value": "Made-up kit", "max": 30},
                                                          {"key": "advert_loc", "label": "Location in adverts", "type": "bool", "value": False, "locked": True, "note": "adverts carry no location (kit rule)"}]}
    b["/api/mesh/settings?m=mt&section=position"] = {"ok": True, "rows": [{"key": "position.gps_mode", "sec": "position", "label": "GPS", "type": "enum", "value": "DISABLED", "choices": ["DISABLED", "ENABLED"], "locked": True, "note": "the kit sends no position (kit rule)"},
                                                                           {"key": "position.fixed_position", "sec": "position", "label": "Fixed position", "type": "bool", "value": False, "locked": True, "note": "the kit sends no position (kit rule)"}]}
    b["/api/mesh/channels?m=mt"] = {"ok": True, "channels": [{"index": 0, "name": "LongFast", "role": "PRIMARY", "psk": "default", "muted": False}, {"index": 1, "name": "made-up", "role": "SECONDARY", "psk": "set", "muted": False}]}
    b["/api/mesh/qr?m=mt"] = {"ok": True, "text": "made-up link", "svg": "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 4 4'><rect width='4' height='4' fill='white'/><rect width='2' height='2'/><rect x='2' y='2' width='2' height='2'/></svg>"}
    json.dump(b, open(STATE + ".mesh", "w"))
    s = {"mode": {"mode": "idle", "detail": "", "since": now}, "running": [], "now": time.time(), "data": None,
         "kit": {"t": now, "rails": {"SDR": True}, "mesh": on, "wifi": {}, "bat": {}, "gps": {"mode": 3, "lat": 10.0, "lon": 20.0, "sats": 9}}}
    json.dump(s, open(STATE, "w"))


def lines(path):
    try:
        return [x.strip() for x in open(path) if x.strip()]
    except OSError:
        return []


def actions():
    return [json.loads(x) for x in lines(ACTIONS)]


def forget():
    for p in (ACTIONS, STATE + ".meshasked", STATE + ".tiles"):
        try:
            os.remove(p)
        except OSError:
            pass


def run(steps):
    cmd = ["xvfb-run", "-a", "-s", "-screen 0 1280x720x16", APP, "--hub", "127.0.0.1:%d" % PORT, "--scale", "1.5", "--screen", "mesh", "--run", ";".join(steps + ["quit"])]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    return r.returncode, r.stderr


def shot(name):
    return "shot %s/%s.png" % (SHOTS, name)


def clean(err):
    return "TypeError" not in err and "ReferenceError" not in err and "qrc:/" not in err


YES = ["key right", "key a", "wait 500"]
hub = subprocess.Popen([sys.executable, HERE + "/fakehub.py", str(PORT), STATE, ACTIONS])
time.sleep(0.8)
try:
    # 1. it opens on the conversation of the mesh on the air; looking sends nothing
    book(); forget()
    rc, err = run(["wait 3500", shot("mesh-chats")])
    asked = lines(STATE + ".meshasked")
    check("the program runs", rc == 0 and clean(err), err[-600:])
    check("it asks for the meshes and the open conversation's messages", "/api/mesh" in asked and "/api/mesh/msgs?thread=mc-pub&limit=200" in asked, asked[:6])
    check("only looking: nothing is sent, nothing is marked read", actions() == [], actions())

    # 2. a message: A on the conversation, type, A sends that text to that conversation
    book(); forget()
    rc, err = run(["wait 3000", "key a", "wait 300", "key text h", "key text i", "key a  ", "key text x", "key back", "wait 300", shot("mesh-typing"), "key a", "wait 600"])
    check("typing then A sends the text to the open conversation", actions() == [{"a": "mesh_op", "m": "mc", "op": "send", "thread": "mc-pub", "text": "hi"}] and clean(err), (actions(), err[-300:]))

    # 3. a conversation of the mesh that is off the air: it asks before switching the radio, and keeps the text
    book(); forget()
    rc, err = run(["wait 3000", "key up", "wait 200", "key a", "wait 600", "key text y", "key text o", "key a", "wait 500", shot("mesh-air-ask"), "key a", "wait 400", "key a", "wait 400"] + YES + [shot("mesh-kept")])
    a = actions()
    check("opening the unread conversation marks it read, once", a[:1] == [{"a": "mesh_op", "m": "mt", "op": "read", "thread": "mt-ch-0"}] and sum(1 for x in a if x.get("op") == "read") == 1, a)
    check("sending there asks first: Cancel sends nothing, Yes switches the radio and no message goes out yet", a[1:] == [{"a": "mesh", "to": "meshtastic"}], a)

    # 4. the radio button: Off
    book(); forget()
    rc, err = run(["wait 3000", "key up", "key up", "wait 200", "key left", "key a", "wait 400", shot("mesh-air-menu"), "key down", "key down", "key a", "wait 500"])
    check("the radio menu opens on the mesh on the air; Off switches LoRa off", actions() == [{"a": "mesh_op", "m": "mt", "op": "read", "thread": "mt-ch-0"}][:0] + [{"a": "mesh", "to": "off"}], actions())

    # 5. a message's menu: React (Meshtastic) sends the emoji as a reaction to that message; Reply marks the line
    book("meshtastic"); forget()
    rc, err = run(["wait 3500", "key right", "wait 300", "key up", "key up", "key up", "wait 300", shot("mesh-msg-picked"), "key a", "wait 400", shot("mesh-msg-menu"), "key down", "key a", "wait 400", "key a", "wait 500",
                   "key a", "wait 300", "key a", "wait 400", shot("mesh-reply"), "key text k", "key a", "wait 500"])
    a = [x for x in actions() if x.get("op") != "read"]
    check("React sends a reaction to the picked message; Reply then sends with its reference",
          a == [{"a": "mesh_op", "m": "mt", "op": "send", "thread": "mt-ch-0", "text": "👍", "reply": 111, "emoji": True}, {"a": "mesh_op", "m": "mt", "op": "send", "thread": "mt-ch-0", "text": "k", "reply": 111}] and clean(err), (a, err[-300:]))

    # 6. Nodes: the list of both meshes, a node's actions; Remove asks first; asking for a position is its own request
    book("meshtastic"); forget()
    rc, err = run(["wait 3000", "key tab", "wait 2500", shot("mesh-nodes"), "key down", "wait 300", shot("mesh-node-mt"), "key a", "wait 400", shot("mesh-node-menu"), "key down", "key a", "wait 500",
                   "key a", "wait 300", "key down", "key down", "key down", "key down", "key a", "wait 500",
                   "key a", "wait 300", "key down", "key down", "key down", "key down", "key down", "key down", "key down", "key a", "wait 400", "key a", "wait 400",
                   "key a", "wait 300", "key down", "key down", "key down", "key down", "key down", "key down", "key down", "key a", "wait 400"] + YES)
    a = [x for x in actions() if x.get("op") != "read"]
    check("Favourite, Ask for its position, and Remove (Cancel keeps it, Yes removes)",
          a == [{"a": "mesh_op", "m": "mt", "op": "fav", "node": "mt:!cc33", "on": True}, {"a": "mesh_op", "m": "mt", "op": "pos", "node": "mt:!cc33"}, {"a": "mesh_op", "m": "mt", "op": "remove", "node": "mt:!cc33"}] and clean(err), (a, err[-300:]))
    check("nothing the screen sent carries the kit's position", not any(k in json.dumps(actions()) for k in ("lat", "lon", "position", "10.0", "20.0")), actions())

    # 7. Message a node opens its conversation ready to type
    book("meshtastic"); forget()
    rc, err = run(["wait 3000", "key tab", "wait 2500", "key down", "key a", "wait 400", "key a", "wait 1500", "key text o", "key text k", shot("mesh-dm"), "key a", "wait 500"])
    a = [x for x in actions() if x.get("op") != "read"]
    check("Message starts the conversation and the typed text goes to it", a == [{"a": "mesh_op", "m": "mt", "op": "dm", "node": "mt:!cc33"}, {"a": "mesh_op", "m": "mt", "op": "send", "thread": "mt:dm:made-up", "text": "ok"}], a)

    # 8. Map, Packets, and the two tabs that are not here yet
    book(); forget()
    rc, err = run(["wait 3000", "key tab", "key tab", "wait 3000", shot("mesh-map"), "key down", "key a", "wait 1500", "key tab", "wait 2500", shot("mesh-packets"), "key down", "wait 300", shot("mesh-packet-mt"), "key a", "wait 300",
                   "key tab", "wait 500", shot("mesh-repeaters"), "key a", "key tab", "wait 500", "key a", "key tab back", "key tab back", "wait 500", "key b", "wait 300"])
    a = [x for x in actions() if x.get("op") != "read"]
    check("the map asks the server for tiles; Packets and the two unported tabs send nothing", len(lines(STATE + ".tiles")) > 0 and a == [] and rc == 0 and clean(err), (len(lines(STATE + ".tiles")), a, err[-600:]))
    # 9. Repeaters: the password is typed into a box that shows dots, goes out once, and is kept only if asked
    TO_ADMIN = ["wait 3000", "key tab back", "wait 300", "key tab back", "wait 2500"]
    ADMIN.update(login=None, saved=False, log=[]); book(); forget()
    rc, err = run(TO_ADMIN + [shot("mesh-repeaters"), "key a", "wait 1500", shot("mesh-repeater"), "key a", "wait 400", "key text z", "key text q", "key text 7", "wait 300", shot("mesh-password-box"),
                              "key a", "wait 400", shot("mesh-password-keep"), "key down", "key a", "wait 500", "key right", "key a", "wait 500"])
    a = [x for x in actions() if x.get("op") != "read"]
    check("Log in: the typed password goes to the server once, not kept; Guest login sends none",
          a == [{"a": "mesh_op", "m": "mc", "op": "login", "node": "mc:aa11", "how": "password", "password": "zq7", "save": False}, {"a": "mesh_op", "m": "mc", "op": "login", "node": "mc:aa11", "how": "guest"}] and clean(err), (len(a), err[-300:]))
    check("the password is in no other request the screen made", not any("zq7" in x for x in lines(STATE + ".meshasked")) and "zq7" not in err, "it leaked")

    # 10. logged in: a query, a typed command, reboot asks first, log out
    ADMIN.update(login={"admin": True, "since": now - 30}, saved=True, log=[{"cmd": "ver", "ok": True, "reply": "made-up v1"}]); book(); forget()
    rc, err = run(TO_ADMIN + ["key a", "wait 1500", shot("mesh-repeater-in"), "key right", "key right", "key a", "wait 400", "key right", "key right", "key right", "key right", "key right", "key a", "wait 400", "key a", "wait 400", "key a", "wait 300"] + YES
                  + ["key left", "key a", "wait 300", "key text n", "key a", "wait 400", "key left", "key left", "key left", "key left", "key left", "key left", "key a", "wait 400"])
    a = [x for x in actions() if x.get("op") != "read"]
    check("ver; reboot (Cancel keeps it up, Yes sends it); a typed command; Log out",
          a == [{"a": "mesh_op", "m": "mc", "op": "cmd", "node": "mc:aa11", "command": "ver"}, {"a": "mesh_op", "m": "mc", "op": "cmd", "node": "mc:aa11", "command": "reboot"},
                {"a": "mesh_op", "m": "mc", "op": "cmd", "node": "mc:aa11", "command": "n"}, {"a": "mesh_op", "m": "mc", "op": "logout", "node": "mc:aa11"}] and clean(err), (a, err[-300:]))

    # 11. Settings, MeshCore: a number steps with ◀▶; a row a kit rule locks cannot be changed from here
    TO_SET = ["wait 3000", "key tab back", "wait 2500"]
    book(); forget()
    rc, err = run(TO_SET + ["key a", "wait 400", shot("mesh-settings-mc"), "key down", "key down", "key down", "key down", "key right", "wait 400", "key down", "key down", "wait 200", shot("mesh-settings-locked"), "key a", "key left", "key right", "wait 400",
                            "key up", "key up", "key up", "key up", "key up", "key up", "key a", "wait 400"])
    a = [x for x in actions() if x.get("op") != "read"]
    check("TX power one step up; the locked location row sends nothing; an advert through repeaters is its own press",
          a == [{"a": "mesh_op", "m": "mc", "op": "set", "key": "tx", "value": 21}, {"a": "mesh_op", "m": "mc", "op": "advert", "route": "flood"}] and clean(err), (a, err[-300:]))

    # 12. Settings, Meshtastic position: every row is locked by the kit's rule; nothing can be sent to change it
    book("meshtastic"); forget()
    rc, err = run(TO_SET + ["key down", "key down", "key down", "key down", "key down", "key a", "wait 2500", shot("mesh-settings-position"), "key a", "key right", "key left", "key down", "key a", "key right", "key left", "wait 500"])
    a = [x for x in actions() if x.get("op") != "read"]
    check("the position rows are shown locked and no change is sent, whatever is pressed", a == [] and clean(err), (a, err[-300:]))

    # 13. Meshtastic channels: a new random key asks first; the QR code is a picture on this screen
    book("meshtastic"); forget()
    rc, err = run(TO_SET + ["key pgdn", "key pgdn", "key pgdn", "key pgdn", "key up", "key up", "key a", "wait 2500", shot("mesh-settings-channels"), "key down", "key a", "wait 400", shot("mesh-channel-menu"), "key down", "key a", "wait 400", "key a", "wait 400",
                            "key a", "wait 300", "key down", "key a", "wait 300"] + YES + ["key down", "key down", "key down", "key down", "key a", "wait 1500", shot("mesh-qr"), "key a", "wait 300"])
    a = [x for x in actions() if x.get("op") != "read"]
    check("a new key for channel 1: Cancel sends nothing, Yes sends it; the QR code asks only for the picture",
          a == [{"a": "mesh_op", "m": "mt", "op": "chan_set", "index": 1, "key": "psk", "value": "random"}] and "/api/mesh/qr?m=mt" in lines(STATE + ".meshasked") and clean(err), (a, err[-300:]))

    # 14. Chats: Y on a conversation, New channel, a MeshCore hashtag channel
    book(); forget()
    rc, err = run(["wait 3000", "key down", "key y", "wait 400", shot("mesh-thread-menu"), "key down", "key down", "key down", "key a", "wait 400", shot("mesh-new-channel"), "key a", "wait 300", "key text l", "key text a", "key text b", "key a", "wait 500"])
    a = [x for x in actions() if x.get("op") != "read"]
    check("New channel adds the MeshCore hashtag channel that was typed", a == [{"a": "mesh_op", "m": "mc", "op": "chan_add", "name": "lab"}] and clean(err), (a, err[-300:]))
finally:
    hub.terminate()
print("%d failed" % fails if fails else "all passed")
sys.exit(1 if fails else 0)
