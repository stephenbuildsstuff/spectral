#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Stephen Paul
"""A stand-in for Spectral's page server, for screens the made-up kit has no data for (the scan has no sweep
there). It answers /api/state from a JSON file the test rewrites, hands out a token in its page as the real one
does, and writes every action it is sent to a file, one JSON line each. Nothing behind it: no radio.

  python3 tests/fakehub.py PORT STATE.json ACTIONS.jsonl
"""
import base64
import http.server
import json
import os
import random
import struct
import sys
import time
import zlib

PORT, STATE, ACTIONS = int(sys.argv[1]), sys.argv[2], sys.argv[3]
TOKEN = "0123456789abcdef0123456789abcdef"


def png(w, h, rgb):                          # a plain picture, without needing an imaging library
    def chunk(kind, data):
        body = kind + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body) & 0xffffffff)
    row = b"\0" + bytes(rgb) * w
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(row * h, 9)) + chunk(b"IEND", b"")


TILE = png(256, 256, (40, 120, 110))


class Handler(http.server.BaseHTTPRequestHandler):
    def send(self, code, body, kind="application/json"):
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = self.path.partition("?")[0]
        if path == "/":
            return self.send(200, ('<html><head><meta name="digi-token" content="%s"></head></html>' % TOKEN).encode(), "text/html")
        if path == "/api/state":
            with open(STATE + ".query", "w") as f:       # what the screen asked for beside the state
                f.write(self.path.partition("?")[2])
            if os.path.exists(STATE + ".byfolder"):      # the Files screen: the folder asked for decides what comes back
                import urllib.parse
                want = (urllib.parse.parse_qs(self.path.partition("?")[2]).get("files") or [""])[0]
                try:
                    s = json.load(open(STATE)); s["files"] = json.load(open(STATE + ".byfolder")).get(want) or s.get("files")
                    return self.send(200, json.dumps(s).encode())
                except (OSError, ValueError):
                    return self.send(500, b"{}")
            try:
                return self.send(200, open(STATE, "rb").read())
            except OSError:
                return self.send(500, b"{}")
        if path == "/api/meta":
            meta = {"version": 5, "sniff": not os.path.exists(STATE + ".nosniff"), "rx": {"modes": ["nfm"], "opts": {}, "gains": []}}
            try:                             # STATE.meta: what else this made-up kit says it has (the decoder apps)
                meta.update(json.load(open(STATE + ".meta")))
            except (OSError, ValueError):
                pass
            return self.send(200, json.dumps(meta).encode())
        if path == "/api/scope":             # the sound's shape, from STATE.scope
            try:
                return self.send(200, open(STATE + ".scope", "rb").read())
            except OSError:
                return self.send(200, b'{"env": [], "bars": []}')
        if path == "/api/favs":
            return self.send(200, json.dumps({"seq": 1, "groups": []}).encode())
        if path.startswith("/tiles/"):       # one made-up map tile for every request: plain sea-green, and a note of which was asked
            with open(STATE + ".tiles", "a") as f:
                f.write(path + "\n")
            return self.send(200, TILE, "image/png")
        if path == "/api/sat/img":           # a made-up satellite picture, and a note of which was asked
            with open(STATE + ".imgs", "a") as f:
                f.write(self.path.partition("?")[2] + "\n")
            return self.send(200, TILE, "image/png")
        if path == "/api/radar/dev":         # one radar device's details, from STATE.devs ({key: answer}); a note of which was asked
            import urllib.parse
            key = (urllib.parse.parse_qs(self.path.partition("?")[2]).get("key") or [""])[0]
            with open(STATE + ".asked", "a") as f:
                f.write(key + "\n")
            try:
                one = json.load(open(STATE + ".devs")).get(key)
            except (OSError, ValueError):
                one = None
            return self.send(200 if one else 404, json.dumps(one or {}).encode())
        if path == "/api/file":              # a text file's contents, from STATE.texts ({"folder/name": text}); a note of which was asked
            import urllib.parse
            q = urllib.parse.parse_qs(self.path.partition("?")[2])
            key = (q.get("folder") or [""])[0] + "/" + (q.get("name") or [""])[0]
            with open(STATE + ".read", "a") as f:
                f.write(key + "\n")
            try:
                text = json.load(open(STATE + ".texts")).get(key)
            except (OSError, ValueError):
                text = None
            return self.send(200, json.dumps({"ok": True, "text": text} if text is not None else {"ok": False, "err": "it could not be read"}).encode())
        if path == "/api/mesh" or path.startswith("/api/mesh/"):     # the Mesh screen: STATE.mesh holds each answer by its path and query
            full = self.path
            with open(STATE + ".meshasked", "a") as f:
                f.write(full + "\n")
            try:
                book = json.load(open(STATE + ".mesh"))
            except (OSError, ValueError):
                book = {}
            one = book.get(full, book.get(path))
            return self.send(200 if one is not None else 404, json.dumps(one if one is not None else {}).encode())
        if path == "/api/sniff":             # what the sniffer heard, from STATE.sniff; 204 while the asker has it already
            import urllib.parse
            try:
                d = json.load(open(STATE + ".sniff"))
            except (OSError, ValueError):
                return self.send(204, b"")
            have = float((urllib.parse.parse_qs(self.path.partition("?")[2]).get("t") or ["0"])[0] or 0)
            return self.send(204, b"") if have >= (d.get("t") or 0) else self.send(200, json.dumps(d).encode())
        if path == "/api/net/report":        # the draft the kit's own server writes, as a piece of a page
            with open(STATE + ".netasked", "a") as f:
                f.write(self.path + "\n")
            try:
                return self.send(200, open(STATE + ".netreport", "rb").read(), "text/html")
            except OSError:
                return self.send(404, b"")
        if path.startswith("/api/net/"):     # case and dev, from STATE.net<what>
            import urllib.parse
            q = urllib.parse.parse_qs(self.path.partition("?")[2])
            with open(STATE + ".netasked", "a") as f:
                f.write(self.path + "\n")
            if path == "/api/net/case":
                try:
                    return self.send(200, open(STATE + ".netcase", "rb").read())
                except OSError:
                    return self.send(404, b"{}")
            try:
                one = json.load(open(STATE + ".netdevs")).get((q.get("ip") or [""])[0])
            except (OSError, ValueError):
                one = None
            return self.send(200 if one else 404, json.dumps(one or {}).encode())
        if path == "/api/brands":            # the named remotes and family shapes, from STATE.brands
            try:
                return self.send(200, open(STATE + ".brands", "rb").read())
            except OSError:
                return self.send(200, b'{"ok": false}')
        if path == "/api/recs":              # the recordings, from STATE.recs
            try:
                return self.send(200, open(STATE + ".recs", "rb").read())
            except OSError:
                return self.send(200, b'{"ok": true, "items": []}')
        if path.startswith("/api/iqlook"):   # the trim's measurement, from STATE.iqlook
            try:
                return self.send(200, open(STATE + ".iqlook", "rb").read())
            except OSError:
                return self.send(200, b'{"ok": false, "err": "no measurement here"}')
        if path == "/api/spectrum":
            import urllib.parse
            return self.spectrum(urllib.parse.parse_qs(self.path.partition("?")[2]))
        return self.send(404, b"{}")

    # A made-up spectrum, for a picture of the Listen screen. Off unless STATE.spectrum exists, so no test that
    # does not ask for one sees any change: without the file this answers 204, "nothing newer", as before.
    # The file is {"lo": Hz, "bin": Hz, "n": bins, "vlo": dB, "vhi": dB, "sigs": [[Hz, width Hz, dB], ...]}.
    def spectrum(self, q):
        try:
            with open(STATE + ".spectrum") as f:
                sp = json.load(f)
        except OSError:
            return self.send(204, b"")
        since = int((q.get("since") or ["0"])[0])
        seq = int(time.time() * 8)               # eight rows a second, as the receiver writes them
        if seq <= since:
            return self.send(204, b"")
        lo, bw, n = sp["lo"], sp["bin"], sp["n"]
        vlo, vhi = sp.get("vlo", -110.0), sp.get("vhi", -20.0)
        rnd = random.Random(seq)
        row = bytearray(n)
        for i in range(n):
            f = lo + (i + 0.5) * bw
            v = sp.get("floor", -101.0) + rnd.gauss(0, 1.6)
            for sig in sp.get("sigs", []):
                c, w, pk = sig[0], sig[1], sig[2]
                d = abs(f - c)
                if d < w / 2:
                    v = max(v, pk + rnd.gauss(0, 0.7) - 6 * (d / (w / 2)) ** 4)
                elif d < w:                      # the shoulders, falling away
                    v = max(v, pk - 22 - 30 * (d - w / 2) / (w / 2) + rnd.gauss(0, 1.0))
            row[i] = max(0, min(255, int(round((v - vlo) / (vhi - vlo) * 255))))
        out = {"seq": seq, "lo": lo, "bin": bw, "n": n, "vlo": vlo, "vhi": vhi,
               "q": base64.b64encode(bytes(row)).decode()}
        if sp.get("msg"):
            out["msg"] = [0, sp["msg"]]
        return self.send(200, json.dumps(out).encode())

    def do_POST(self):
        if self.headers.get("X-Digi-Token") != TOKEN:
            return self.send(403, b"forbidden", "text/plain")
        body = self.rfile.read(int(self.headers.get("Content-Length", "0")))
        with open(ACTIONS, "a") as f:
            f.write(body.decode() + "\n")
        ok = True
        try:                                 # STATE.nobeat: the transmitter stopped by itself; a heartbeat is told so
            ok = not (json.loads(body).get("beat") and os.path.exists(STATE + ".nobeat"))
        except ValueError:
            pass
        x = None
        try:                                 # the Mesh screen: starting a direct conversation answers with its thread
            j = json.loads(body)
            if j.get("a") == "mesh_op" and j.get("op") == "dm":
                x = {"thread": "mt:dm:made-up"}
            if j.get("a") == "tx_check":         # a check reads back; nothing is sent anywhere
                if j.get("kind") == "rds":
                    x = {"rds": {"match": True, "read": {"ps": j.get("ps", ""), "rt": j.get("rt", ""), "pi": "2ABC", "ptyn": "Rock", "q": 98, "groups": 42}}}
                else:
                    x = {"words": "made-up frame, 24 bits", "check": {"match": True, "flex": "s=300,l=900", "read": "A5C3F0", "packages": 3, "secs": 0.2}}
            if j.get("a") == "brute_check":      # the next few values, built and read back from a file
                x = {"brute_check": {"match": True, "first": 0, "want": ["0", "1", "2"], "read": ["0", "1", "2"]}}
            if j.get("a") == "keeloq_read":
                x = None
        except ValueError:
            pass
        msg = ""
        try:
            if json.loads(body).get("a") == "keeloq_read":
                msg = "serial 1234567, button 2, hopping 89ABCDEF, battery ok, not a repeat"
        except ValueError:
            pass
        self.send(200, json.dumps({"ok": ok, "msg": msg, "x": x}).encode())

    def log_message(self, *a):
        pass


http.server.ThreadingHTTPServer.daemon_threads = True
http.server.ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
