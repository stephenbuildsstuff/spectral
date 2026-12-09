# SPDX-License-Identifier: GPL-3.0-or-later
"""Two Meshtastic engines (meshd.py meshtastic), each the one API client of a simulated meshtasticd (-s), with the
simulated radio's packets bridged between them: node info, channel and direct messages with ACK, unread and notes,
node actions, channels, settings and the kit rules. Off the kit."""
import os
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the checkout this test is in
import json, os, shutil, subprocess, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from req import req
sys.path.insert(0, os.path.join(REPO, 'test'))
import needs  # noqa: E402
import tempfile  # noqa: E402
MTD_DIR = needs.path('SPECTRAL_MTD_DIR', 'a meshtasticd built for simulation (see test/README.md)')
needs.rerun_with('meshtastic', env='SPECTRAL_MT_PYTHON')
PY = sys.executable
MTD = MTD_DIR + '/root/usr/bin/meshtasticd'
LIBS = MTD_DIR + '/libs/usr/lib/x86_64-linux-gnu'
B = os.path.join(tempfile.gettempdir(), 'spectral-test-mt')
ENG = (REPO + '/share/meshd.py')
ok = True
def check(name, cond, info=''):
    global ok
    ok = ok and bool(cond)
    print('%s %s %s' % ('PASS' if cond else 'FAIL', name, info))
def node(n, port):
    d = '%s/n%d' % (B, n)
    os.makedirs(d, exist_ok=True)
    return subprocess.Popen([MTD, '-s', '-c', MTD_DIR + '/sim/config.yaml', '-d', d, '-h', '02:00:00:00:00:%02x' % n, '-p', str(port), '-e'],
                            env=dict(os.environ, LD_LIBRARY_PATH=LIBS), stdout=open(d + '.log', 'w'), stderr=subprocess.STDOUT, start_new_session=True)
def engine(n, port, bridge):
    d = '%s/e%s' % (B, n)
    os.makedirs(d + '/run', exist_ok=True)
    env = dict(HOME=d, XDG_RUNTIME_DIR=d + '/run', PATH='/usr/bin:/bin', DIGI_MESH_MT_PORT=str(port), DIGI_MESH_MT_SERVICE='',
               DIGI_MESH_MT_SIMBRIDGE=bridge, PYTHONDONTWRITEBYTECODE='1')
    p = subprocess.Popen([PY, ENG, 'meshtastic'], env=env, stdout=open(d + '/eng.out', 'w'), stderr=subprocess.STDOUT)
    return p, d + '/run'
def wait(fn, secs=20):
    t = time.time()
    while time.time() - t < secs:
        try:
            r = fn()
        except Exception:
            r = None
        if r:
            return r
        time.sleep(0.4)
    try:
        return fn()
    except Exception:
        return None
st = lambda rt: req(rt, 'mt', {'op': 'state'})
shutil.rmtree(B, ignore_errors=True)
n1, n2 = node(1, 4421), node(2, 4422)
time.sleep(4)
pa, A = engine('a', 4421, '47301:47302')
pb, Bk = engine('b', 4422, '47302:47301')
check('both engines connect to their node', wait(lambda: st(A)['on'] and st(Bk)['on'], 40), str([st(x).get('err') for x in (A, Bk)]))
sa = st(A)
check('our node and its primary channel', sa['id'] and any(t['id'] == 'mt:ch:0' for t in sa['threads']), str({k: sa.get(k) for k in ('id', 'name', 'radio')}))
for rt, nm in ((A, 'Kit A'), (Bk, 'Bob B')):
    print('  owner:', req(rt, 'mt', {'op': 'set', 'key': 'owner.long', 'value': nm}).get('msg'))
time.sleep(12)                                       # the node restarts after a new owner name
check('back after the owner change', wait(lambda: st(A)['on'] and st(Bk)['on'], 40) and st(A)['name'] == 'Kit A', str(st(A).get('name')))
for rt in (A, Bk):
    print('  hello:', req(rt, 'mt', {'op': 'hello'}))
nb = wait(lambda: [n for n in req(A, 'mt', {'op': 'nodes'})['nodes'] if n['name'] == 'Bob B'], 30)
check('A sees B by name', nb, str(nb[:1])[:300])
r = req(A, 'mt', {'op': 'send', 'thread': 'mt:ch:0', 'text': 'hello channel'})
check('a channel message goes out', r['ok'], str(r))
got = wait(lambda: [m for m in req(Bk, 'mt', {'op': 'msgs', 'thread': 'mt:ch:0'})['msgs'] if m['text'] == 'hello channel'], 25)
check('B hears it on the primary channel', got, str(got[:1])[:300])
check('B: unread and a note', wait(lambda: next(t for t in st(Bk)['threads'] if t['id'] == 'mt:ch:0')['unread'] >= 1 and any(x['text'] == 'hello channel' for x in st(Bk)['notes']), 5))
if nb:
    th = req(A, 'mt', {'op': 'dm', 'node': nb[0]['id']})['thread']
    r = req(A, 'mt', {'op': 'send', 'thread': th, 'text': 'hello bob'})
    check('a direct message goes out', r['ok'], str(r))
    g2 = wait(lambda: [m for t in st(Bk)['threads'] if t['kind'] == 'dm' for m in req(Bk, 'mt', {'op': 'msgs', 'thread': t['id']})['msgs'] if m['text'] == 'hello bob'], 25)
    check('B gets the direct message', g2, str(g2[:1])[:200])
    dl = wait(lambda: [m for m in req(A, 'mt', {'op': 'msgs', 'thread': th})['msgs'] if m['text'] == 'hello bob' and m['status'] == 'delivered'], 30)
    check('delivered (ACK from B)', dl, str(req(A, 'mt', {'op': 'msgs', 'thread': th})['msgs'][-1:])[:200])
    n0 = st(A)['res_n']
    req(A, 'mt', {'op': 'trace', 'node': nb[0]['id']})
    tr = wait(lambda: next((x for x in st(A)['results'] if x['n'] > n0 and x['what'].startswith('trace')), None), 50)
    check('traceroute answered', tr and tr['ok'], str(tr)[:200])
    n0 = st(A)['res_n']
    req(A, 'mt', {'op': 'telem', 'node': nb[0]['id']})
    te = wait(lambda: next((x for x in st(A)['results'] if x['n'] > n0 and x['what'].startswith('telem')), None), 50)
    check('telemetry asked (an answer or a clear no)', te is not None, str(te)[:200])
    r = req(A, 'mt', {'op': 'fav', 'node': nb[0]['id'], 'on': True})
    check('favourite', r['ok'] and wait(lambda: [n for n in req(A, 'mt', {'op': 'nodes'})['nodes'] if n['name'] == 'Bob B' and n['fav']], 10), str(r))
r = req(A, 'mt', {'op': 'chan_add', 'name': 'crew', 'psk': 'random'})
check('a secondary channel', r['ok'] and wait(lambda: any(c['name'] == 'crew' for c in req(A, 'mt', {'op': 'channels'})['channels']), 15), str(r))
ch = req(A, 'mt', {'op': 'channels', 'url': True})
check('channel link (with keys) for the QR', ch.get('url', '').startswith('https://meshtastic.org/e/'), ch.get('url', '')[:40])
r = req(A, 'mt', {'op': 'set', 'key': 'mqtt.enabled', 'value': True})
check('MQTT stays off (kit rule)', not r['ok'], r.get('err'))
r = req(A, 'mt', {'op': 'set', 'key': 'position.gps_mode', 'value': 'ENABLED'})
check('GPS stays off (kit rule)', not r['ok'], r.get('err'))
r = req(A, 'mt', {'op': 'set', 'key': 'device.role', 'value': 'TRACKER'})
check('a tracker role is refused', not r['ok'], r.get('err'))
r = req(A, 'mt', {'op': 'chan_set', 'index': 0, 'key': 'precision', 'value': 32})
check('channel position precision stays 0', not r['ok'], r.get('err'))
rows = req(A, 'mt', {'op': 'settings'})['rows']
check('settings: all sections as rows', len(rows) > 80 and any(x['key'] == 'lora.region' for x in rows) and any(x['key'] == 'mqtt.enabled' and x.get('locked') for x in rows),
      '%d rows; sections %s' % (len(rows), sorted(set(x['sec'] for x in rows))))
r = req(A, 'mt', {'op': 'set', 'key': 'lora.hop_limit', 'value': 4})
check('a setting saves', r['ok'], str(r))
time.sleep(3)
check('reconnects after the node restarts', wait(lambda: st(A)['on'], 40), str(st(A).get('err')))
time.sleep(2)
hl = next((x['value'] for x in req(A, 'mt', {'op': 'settings', 'section': 'lora'})['rows'] if x['key'] == 'lora.hop_limit'), None)
check('hop limit is 4 now', hl == 4, str(hl))
pk = req(A, 'mt', {'op': 'packets'})
check('packets listed', len(pk['packets']) > 3, str(pk['packets'][-1:])[:200])
r = req(A, 'mt', {'op': 'send', 'thread': 'mt:ch:0', 'text': 'y' * 220})
check('too long is refused', not r['ok'], r.get('err'))
# another API client takes over: the engine notices and backs off
from meshtastic.tcp_interface import TCPInterface
time.sleep(16)                                       # past the window in which a lost connection means "meshtasticd restarted"
x = TCPInterface(hostname='127.0.0.1', portNumber=4421)
time.sleep(3)
check('another client took the API: the engine shows it is off', not st(A)['on'], str(st(A).get('err')))
check('it says another program has the API', 'another program' in (st(A).get('err') or ''), st(A).get('err'))
time.sleep(6)
check('it does not take the API back by itself at once', not st(A)['on'])
x.close()
req(A, 'mt', {'op': 'connect'})
check('Connect takes it back', wait(lambda: st(A)['on'], 30))
# off the air: history stays
for p in (n1,):
    os.killpg(p.pid, 15)
time.sleep(4)
s2 = st(A)
check('node gone: off, history and the cached channels stay', not s2['on'] and any(t['id'] == 'mt:ch:0' for t in s2['threads'])
      and len(req(A, 'mt', {'op': 'msgs', 'thread': 'mt:ch:0'})['msgs']) >= 1, str([t['id'] for t in s2['threads']]))
for p in (pa, pb):
    p.terminate()
for p in (pa, pb):
    try:
        p.wait(15)
    except subprocess.TimeoutExpired:
        p.kill(); print('  (engine killed)')
os.killpg(n2.pid, 15)
print('engine log:', open(A + '/digi-radio/mesh-mt.log').read().strip().replace('\n', ' | ')[:500])
print('ALL PASS' if ok else 'SOME FAILED')
