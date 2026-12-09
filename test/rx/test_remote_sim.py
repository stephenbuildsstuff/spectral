# SPDX-License-Identifier: GPL-3.0-or-later
"""Remote control (Gqrx's rigctl subset) and the UDP sound stream, with GNU Radio on made-up signals (cloud workspace
only); Hamlib's own rigctl (model 2, NET rigctl) as the client."""
import os
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the checkout this test is in
import sys
sys.path.insert(0, os.path.join(REPO, 'test'))
import needs  # noqa: E402
needs.module('numpy')
GR = needs.python('gnuradio.gr', 'gnuradio.analog', 'numpy', env='SPECTRAL_GR_PYTHON', also=('/usr/bin/python3', '/usr/bin/python3.12'))   # the receiver runs in GNU Radio's Python
needs.tool('rigctl', 'Hamlib is the remote-control client here')
import json, os, socket, subprocess, time
import numpy as np
T = '/tmp/rxtest'; RT = T + '/run/digi-radio'
ok = True
def check(name, cond, info=''):
    global ok
    ok = ok and bool(cond)
    print('%s %s %s' % ('PASS' if cond else 'FAIL', name, info))
def send(c):
    s = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM); s.sendto(json.dumps(c).encode(), RT + '/listen.sock'); s.close()
def state():
    for _ in range(20):
        try:
            return json.load(open(RT + '/listen.json'))
        except (OSError, ValueError):
            time.sleep(0.1)
    return {}
def raw(line):
    c = socket.create_connection(('127.0.0.1', 7356), timeout=5); c.sendall((line + '\n').encode())
    time.sleep(0.3); out = c.recv(4096).decode(); c.close(); return out.strip()
def rig(*args):
    r = subprocess.run(['rigctl', '-m', '2', '-r', '127.0.0.1:7356'] + list(args), capture_output=True, text=True, timeout=15)
    return (r.stdout.strip(), r.returncode, r.stderr.strip()[-200:])
for f in ('favorites.json', 'receiver.json'):
    try: os.unlink(T + '/home/.config/digi-radio/' + f)
    except OSError: pass
for f in ('listen.json', 'listen.sock'):            # an earlier test's state file made the wait below end at once
    try: os.unlink(RT + '/' + f)
    except OSError: pass
env = dict(os.environ, XDG_RUNTIME_DIR=T + '/run', HOME=T + '/home', DIGI_LISTEN_SIM='1', DIGI_LISTEN_AUDIO='/dev/null',
           DIGI_LISTEN_SIM_SIG='162.55:nfm,162.65:am', PYTHONDONTWRITEBYTECODE='1')
p = subprocess.Popen([GR, (REPO + '/share/digi-listen.py'), 'tune', '162.55', 'nfm'], env=env,
                     stdout=open(T + '/eng.log', 'w'), stderr=subprocess.STDOUT)
for _ in range(100):
    time.sleep(0.2)
    if state().get('f'):
        break
r = rig('f')
check('remote control is off at first: no answer', r[1] != 0, str(r))
send({'cmd': 'remote', 'how': 'local'}); time.sleep(0.5)
check('remote on (this kit)', state().get('remote', {}).get('rig') == 'local', str(state().get('remote')))
r = rig('f'); check('rigctl f', r[0] == '162550000', str(r))
r = rig('F', '162650000'); time.sleep(0.8)
check('rigctl F tunes', r[1] == 0 and state().get('f') == 162650000, '(%s, f %s)' % (r, state().get('f')))
r = rig('M', 'AM', '8000'); time.sleep(0.8)
check('rigctl M AM 8000', r[1] == 0 and state().get('mode') == 'am' and state().get('bw') == 8000, '(%s, %s %s)' % (r, state().get('mode'), state().get('bw')))
r = rig('m'); check('rigctl m', r[0].split() == ['AM', '8000'], str(r))
r = rig('l', 'STRENGTH'); check('rigctl l STRENGTH (dB over the noise - 80)', r[1] == 0 and -80 < float(r[0]) < 0, str(r))
r = rig('L', 'SQL', '-70'); time.sleep(0.5)
check('rigctl L SQL -70 -> squelch 10 dB', r[1] == 0 and abs(state().get('sql') - 10) < 0.01, '(%s, sql %s)' % (r, state().get('sql')))
r = raw('U RECORD 1'); time.sleep(1.5)
check('Gqrx U RECORD 1 records', r == 'RPRT 0' and bool((state().get('rec') or {}).get('audio')), str(r))
r = raw('U RECORD 0'); time.sleep(0.8)
check('Gqrx U RECORD 0 stops', not (state().get('rec') or {}).get('audio'))
r = raw('M WFM_ST 0'); time.sleep(0.8)
check('Gqrx M WFM_ST: wfm with stereo', r == 'RPRT 0' and state().get('mode') == 'wfm' and state().get('set', {}).get('stereo') is True)
r = rig('M', 'WFM', '0'); time.sleep(0.8)
check('rigctl M WFM', r[1] == 0 and state().get('mode') == 'wfm')
check('Gqrx \\dump_state answers', raw('\\dump_state').startswith('0\n2\n2'))
send({'cmd': 'set', 'k': 'mode', 'v': 'nfm'}); send({'cmd': 'tune', 'f': 162550000}); send({'cmd': 'set', 'k': 'sql', 'v': 0}); time.sleep(1)
# the UDP sound stream
u = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); u.bind(('127.0.0.1', 7355)); u.settimeout(3)
send({'cmd': 'stream', 'dest': '127.0.0.1:7355'}); time.sleep(1.0)
buf = b''; t = time.time()
try:
    while len(buf) < 48000 * 2 and time.time() - t < 5:
        buf += u.recv(4096)
except socket.timeout:
    pass
x = np.frombuffer(buf[:len(buf) // 2 * 2], dtype='<i2').astype(float) / 32000
tone = None
if len(x) > 4800:
    w = np.abs(np.fft.rfft(x * np.hanning(len(x)))); w[:int(150 * len(x) / 48000)] = 0; tone = round(int(np.argmax(w)) * 48000 / len(x))
check('UDP stream: 48 kHz 16-bit mono with the 1 kHz tone', tone is not None and abs(tone - 1000) <= 5, '(%d bytes, tone %s, state %s)' % (len(buf), tone, state().get('remote')))
send({'cmd': 'stream', 'dest': None}); time.sleep(0.8)
check('stream off', state().get('remote', {}).get('stream') is None)
send({'cmd': 'remote', 'how': 'off'}); time.sleep(0.5)
r = rig('f'); check('remote off: no answer again', r[1] != 0)
send({'cmd': 'quit'}); p.wait(10)
print('ALL PASS' if ok else 'SOME FAILED')
