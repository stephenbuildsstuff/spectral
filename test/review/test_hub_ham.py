# SPDX-License-Identifier: GPL-3.0-or-later
"""The page server's HAM key and a few request checks, end to end over HTTP (review, 9 Dec 2026).

The fault this is here for lived in the page server, not in a library: it started the microphone capture, then asked
the stream to start, and when the stream refused it stopped the PREVIOUS reader - so every refused key press left a
capture process holding the microphone. This runs the real page server in this process on a spare port, with a
stand-in capture command and (for part of it) a stand-in radio. Nothing is transmitted; no real microphone is opened.
Run: python3 test/review/test_hub_ham.py
"""
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
SHARE = os.path.join(ROOT, 'share')
tmp = tempfile.mkdtemp(prefix='spectral-hub-')
rt = os.path.join(tmp, 'rt', 'digi-radio')
os.makedirs(rt)
os.environ.update(HOME=tmp, DIGI_FILES_HOME=tmp, XDG_RUNTIME_DIR=os.path.join(tmp, 'rt'),
                  DIGI_TX_AUDIT=os.path.join(tmp, 'tx-audit.log'), DIGI_PHONE_RUN=os.path.join(tmp, 'phone-run'),
                  DIGI_PHONE_STATE=os.path.join(tmp, 'phone-state'), DIGI_HAM_MIC='sleep 321')
sys.path.insert(0, SHARE)
sys.path.insert(0, HERE)
import radio_hub                                                                         # noqa: E402

ok = True


def check(name, cond, detail=''):
    global ok
    ok = ok and bool(cond)
    print('%s %s%s' % ('PASS' if cond else 'FAIL', name, '' if cond else '  <- %s' % (detail,)))


s = socket.socket()
s.bind(('127.0.0.1', 0))
PORT = s.getsockname()[1]
s.close()
state = lambda: {'mode': {'mode': 'idle', 'detail': '', 'since': None}, 'running': [], 'now': time.time(), 'data': None, 'log': []}
threading.Thread(target=radio_hub.serve, daemon=True, args=(
    state, PORT, SHARE, os.path.join(tmp, 'no-leaflet'), rt, '/bin/true', {}, dict(os.environ), {}, PORT + 1, '',
    os.path.join(tmp, 'browser'))).start()
HOST = '127.0.0.1:%d' % PORT


def get(path):
    return urllib.request.urlopen(urllib.request.Request('http://%s%s' % (HOST, path), headers={'Host': HOST}), timeout=20).read()


for _ in range(100):
    try:
        page = get('/').decode()
        break
    except OSError:
        time.sleep(0.1)
TOKEN = page.split('name="digi-token" content="', 1)[1].split('"', 1)[0]


def do(obj, raw=None):
    req = urllib.request.Request('http://%s/api/do' % HOST, data=(raw or json.dumps(obj)).encode(),
                                 headers={'Host': HOST, 'X-Digi-Token': TOKEN, 'Content-Type': 'application/json'})
    return json.loads(urllib.request.urlopen(req, timeout=30).read())


def captures():
    """The stand-in microphone captures this process has running."""
    out = subprocess.run(['pgrep', '-P', str(os.getpid()), '-f', 'sleep 321'], capture_output=True, text=True).stdout
    return len(out.split())


def settle(n, secs=3.0):
    end = time.time() + secs
    while time.time() < end and captures() != n:
        time.sleep(0.05)
    return captures()


# no transmit radio at all: the state of every kit today
for i in (1, 2, 3):
    r = do({'a': 'ham_ptt', 'on': True})
    check('key press %d with no radio: refused, and no capture left running' % i,
          r['ok'] is False and 'no radio' in r['msg'] and settle(0) == 0, (r, captures()))

# a transmit radio (a stand-in), on the 2 m band
import fake_soapy                                                                        # noqa: E402
seen = fake_soapy.install()
r = do({'a': 'ham_ptt', 'on': True})
check('with a radio: the key goes down and the microphone opens', r['ok'] is True and settle(1) == 1, (r, captures()))
time.sleep(0.5)
check('...and samples reach the radio', seen['samples'] > 0, dict(seen))
r2 = do({'a': 'ham_ptt', 'on': True})
time.sleep(0.4)
check('a second key press while it is down is refused, opens no second capture and leaves the first one running',
      r2['ok'] is False and captures() == 1, (r2, captures()))
import txlib                                                                             # noqa: E402


def idle(secs=3.0):
    """Wait for the worker to close the radio and give the transmitter back (a moment after the key comes up)."""
    end = time.time() + secs
    while time.time() < end and txlib._busy[0]:
        time.sleep(0.02)
    return not txlib._busy[0]


t0 = time.time()
do({'a': 'ham_ptt', 'on': False})
check('key-up: the capture is stopped, the radio closed and the transmitter free (%.2f s)' % (time.time() - t0),
      settle(0) == 0 and idle() and seen['closed'] >= 1, (captures(), dict(seen)))

# off the ham bands: what pressing the key on a weather channel does once a transmit radio is fitted
check('tune to 162.400 (not a ham band)', do({'a': 'ham_tune', 'mhz': 162.4})['ok'])
for i in (1, 2):
    r = do({'a': 'ham_ptt', 'on': True})
    check('key press %d off the ham bands: refused, and no capture left running' % i,
          r['ok'] is False and 'amateur' in r['msg'] and settle(0) == 0, (r, captures()))
do({'a': 'ham_tune', 'mhz': 146.52})

# the dead-man over HTTP: key down, never send a heartbeat
r = do({'a': 'ham_ptt', 'on': True})
t0 = time.time()
left = settle(0, 5.0)
check('key down and the page goes away: the over ends by itself and the microphone is released (%.1f s)' % (time.time() - t0),
      r['ok'] and left == 0, (r, left))
check('...and the transmitter is free again', idle())

# request checks
r = do(None, raw='{"a":"ham_set","k":"tone","v":NaN}')
check('a CTCSS tone of NaN is refused', r['ok'] is False, r)
check('...and a real one is kept', do({'a': 'ham_set', 'k': 'tone', 'v': 100.0})['ok'] and
      json.load(open(os.path.join(tmp, '.config', 'digi-radio', 'ham.json')))['tone'] == 100.0)
do({'a': 'ham_set', 'k': 'tone', 'v': 0})
for raw in ('{"a":5}', '{"x":1}', '{"a":""}', '{"a":["tune"]}'):
    r = do(None, raw=raw)
    check('%s is "not an action", not a Python error' % raw, r['ok'] is False and r['msg'] == 'that is not an action', r)
r = do({'a': 'tx_send', 'kind': 'tone', 'mhz': 147.9, 'offset': 400000, 'secs': 0.2})
check('a bench tone that would land outside the band is refused (147.9 MHz + 400 kHz)', r['ok'] is False and 'band' in r['msg'], r)
r = do({'a': 'tx_send', 'kind': 'tone', 'mhz': 146.0, 'offset': 400000, 'secs': 0.2})
check('...the same offset in the middle of the band is sent', r['ok'] is True, r)
r = do({'a': 'tx_send', 'kind': 'paint', 'mhz': 433.92, 'text': 'X', 'span': 4000000, 'secs': 1})
check('a picture painted wider than the band allows is refused', r['ok'] is False, r)
subprocess.run(['pkill', '-P', str(os.getpid()), '-f', 'sleep 321'])
import shutil                                                                            # noqa: E402
shutil.rmtree(tmp, ignore_errors=True)
print('ALL PASS' if ok else 'SOME FAILED')
os._exit(0 if ok else 1)
