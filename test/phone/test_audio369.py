# SPDX-License-Identifier: GPL-3.0-or-later
"""Job 369 (off the kit): receiver audio to a browser. The AudioHub turns the receiver's UDP sound into one MP3 stream (ffmpeg)
and fans it out; it runs only while a browser is listening. Also: the companion's stream opener relays a live stream."""
import os
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the checkout this test is in
import sys
sys.path.insert(0, os.path.join(REPO, 'test'))
import needs  # noqa: E402
needs.tool('ffmpeg', 'the stream to the browser is MP3 made by ffmpeg')
import importlib.machinery, importlib.util, json, math, os, socket, struct, sys, tempfile, threading, time

loader = importlib.machinery.SourceFileLoader('rh', (REPO + '/share/radio_hub.py'))
spec = importlib.util.spec_from_loader('rh', loader); RH = importlib.util.module_from_spec(spec); loader.exec_module(RH)
RH.AUDIO_PORT = 38099                                       # a test port
ok = True
def check(n, c, i=''):
    global ok; ok = ok and bool(c); print(('PASS ' if c else 'FAIL ') + n + (' ' + str(i) if i != '' else ''))

# a runtime dir with the receiver's current volume, so the hub can save and restore it (kit-quiet)
RT = tempfile.mkdtemp()
json.dump({'vol': 0.6, 'freq': 101.1, 'mode': 'wfm'}, open(os.path.join(RT, 'listen.json'), 'w'))

# a fake receiver: when the hub asks for the UDP stream on, push s16le 48k mono sine to that port; stop when asked.
# it also records the volume the hub sets (device-specific kit-quiet while a browser listens).
gen = {'on': False, 'dest': None, 'vol': 0.6, 'vols': []}
def fake_lsend(obj):
    if obj.get('cmd') == 'stream':
        gen['dest'] = obj.get('dest')
        gen['on'] = bool(obj.get('dest'))
    if obj.get('cmd') == 'set' and obj.get('k') == 'vol':
        gen['vol'] = obj.get('v'); gen['vols'].append(obj.get('v'))
    return True
def pusher():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); n = 0
    while True:
        if gen['on'] and gen['dest']:
            host, _, port = gen['dest'].rpartition(':')
            buf = b''.join(struct.pack('<h', int(9000 * math.sin(2 * math.pi * 700 * (n + k) / 48000))) for k in range(2400))
            n += 2400
            try: s.sendto(buf, (host, int(port)))
            except OSError: pass
        time.sleep(0.05)
threading.Thread(target=pusher, daemon=True).start()

# Job 385 put a tap between the receiver's UDP sound and whatever consumes it (a browser's MP3, the Morse
# decoder), so the hub is built with one. The test port has to be the tap's too.
tap = RH.SoundTap(fake_lsend, RH.AUDIO_PORT)
hub = RH.AudioHub(fake_lsend, RT, tap)
q1 = hub.add()
check('first listener: the hub started', q1 is not None and gen['on'], gen)
check('kit goes quiet while a browser listens (volume set to 0)', gen['vol'] == 0, gen['vols'])
def drain(q, secs):
    end = time.time() + secs; data = b''
    while time.time() < end:
        try: c = q.get(timeout=secs)
        except Exception: break
        if c is None: break
        data += c
        if len(data) > 2000: break
    return data
d1 = drain(q1, 6)
check('first listener gets MP3 bytes', len(d1) > 500 and (d1[:3] == b'ID3' or d1[0] == 0xFF), (len(d1), d1[:3]))
q2 = hub.add()
d2 = drain(q2, 6)
check('a second listener also gets the stream (fan-out)', len(d2) > 300, len(d2))
check('one ffmpeg for both', hub.proc is not None)
hub.remove(q1)
check('still running with one listener left', hub.proc is not None and gen['on'])
hub.remove(q2)
time.sleep(0.5)
check('last listener left: ffmpeg stopped and the receiver stream turned off', hub.proc is None and not gen['on'], {k: gen[k] for k in ('on', 'dest')})
check('...and the tap let the socket go', tap.sock is None and tap.names() == [], tap.names())
check('the kit volume is restored to what it was (0.6)', gen['vol'] == 0.6, gen['vols'])

# the companion's open_stream relays a live stream
CW = importlib.machinery.SourceFileLoader('pw', (REPO + '/bin/digi-phone-web'))
spec2 = importlib.util.spec_from_loader('pw', CW); W = importlib.util.module_from_spec(spec2); CW.exec_module(W)
import http.server
class S(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200); self.send_header('Content-Type', 'audio/mpeg'); self.end_headers()
        for i in range(5):
            try: self.wfile.write(b'MP3CHUNK%02d' % i); self.wfile.flush()
            except OSError: break
            time.sleep(0.05)
    def log_message(self, *a): pass
srv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), S); port = srv.server_address[1]
threading.Thread(target=srv.serve_forever, daemon=True).start()
W.KIT = ('127.0.0.1', port); W.KIT_HOST = '127.0.0.1:%d' % port
c, r = W.kit.open_stream('/api/audio')
got = b''
while True:
    chunk = r.read(64)
    if not chunk: break
    got += chunk
c.close()
check('the companion relays a streamed response chunk by chunk', r.status == 200 and b'MP3CHUNK00' in got and b'MP3CHUNK04' in got, got[:40])
srv.shutdown()
print('ALL PASS' if ok else 'SOME FAILED'); sys.exit(0 if ok else 1)
