# SPDX-License-Identifier: GPL-3.0-or-later
"""Two MeshCore engines (meshd.py meshcore) talking through the real protocol code (openhop-core) over a made-up air
(UDP on this computer): adverts, contacts, direct messages with ACK, the Public channel, a hashtag channel, a private
channel, the kit rules (no telemetry answers), renaming, going off the air. Off the kit."""
import os
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the checkout this test is in
import json, os, shutil, subprocess, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from req import req
sys.path.insert(0, os.path.join(REPO, 'test'))
import needs  # noqa: E402
import tempfile  # noqa: E402
SRC = needs.path('SPECTRAL_MC_SRC', "meshcore-uconsole's sources (its src folder)")
PY = needs.path('SPECTRAL_MC_PYTHON', "a Python with meshcore-uconsole's dependencies")
B = os.path.join(tempfile.gettempdir(), 'spectral-test-mc-air')
ENG = (REPO + '/share/meshd.py')
ok = True
def check(name, cond, info=''):
    global ok
    ok = ok and bool(cond)
    print('%s %s %s' % ('PASS' if cond else 'FAIL', name, info))
class Sup:
    """Starts an engine again when it ends with exit 3 (as the page server does)."""
    def __init__(self, n, air):
        self.n, self.air, self.p, self.stop_ = n, air, None, False
        self.p, self.rt = start(n, air)
        import threading
        threading.Thread(target=self.watch, daemon=True).start()
    def watch(self):
        while not self.stop_:
            if self.p.poll() == 3:
                self.p, _ = start(self.n, self.air)
            time.sleep(0.3)
def start(n, air):
    d = '%s/%s' % (B, n)
    os.makedirs(d + '/run', exist_ok=True)
    env = dict(HOME=d, XDG_RUNTIME_DIR=d + '/run', PATH='/usr/bin:/bin', PYTHONPATH=SRC, DIGI_MESH_MC_FAKEAIR=air, PYTHONDONTWRITEBYTECODE='1')
    p = subprocess.Popen([PY, ENG, 'meshcore'], env=env, stdout=open(d + '/eng.out', 'w'), stderr=subprocess.STDOUT)
    for _ in range(60):
        time.sleep(0.25)
        if os.path.exists(d + '/run/digi-radio/mesh-mc.sock'):
            break
    return p, d + '/run'
def wait(fn, secs=20):
    t = time.time()
    while time.time() - t < secs:
        try:
            r = fn()
        except (OSError, ValueError, KeyError):
            r = None
        if r:
            return r
        time.sleep(0.3)
    try:
        return fn()
    except (OSError, ValueError, KeyError):
        return None
def result(rt, what, n0):
    st = req(rt, 'mc', {'op': 'state'})
    return next((r for r in st['results'] if r['n'] > n0 and r['what'].startswith(what)), None)
shutil.rmtree(B, ignore_errors=True)
sa_ = Sup('a', '47101:47102')
pa, A = sa_.p, sa_.rt
pb, Bk = start('b', '47102:47101')
sa = req(A, 'mc', {'op': 'state'})
check('engines up, off the air', sa['ok'] and not sa['on'], str({k: sa.get(k) for k in ('on', 'name', 'err')}))
check('settings: position and telemetry locked off', all(r.get('locked') for r in req(A, 'mc', {'op': 'settings'})['rows'] if r['key'] in ('share_position', 'allow_telemetry')))
r = req(A, 'mc', {'op': 'send', 'thread': 'mc:public', 'text': 'hello'})
check('sending while off the air is refused', not r['ok'] and 'not on the air' in r['err'], r.get('err'))
req(A, 'mc', {'op': 'set', 'key': 'node_name', 'value': 'kit-a'})
req(Bk, 'mc', {'op': 'set', 'key': 'node_name', 'value': 'bob'})
for rt in (A, Bk):
    req(rt, 'mc', {'op': 'connect'})
check('both on the air', wait(lambda: req(A, 'mc', {'op': 'state'})['on'] and req(Bk, 'mc', {'op': 'state'})['on'], 40),
      str([req(x, 'mc', {'op': 'state'}).get('err') for x in (A, Bk)]))
check('on-air flag file for the mesh switch', os.path.exists(A + '/digi-radio/mesh-mc.onair'))
for rt in (A, Bk):
    print('  advert:', req(rt, 'mc', {'op': 'advert', 'route': 'flood'}))
na = wait(lambda: [n for n in req(A, 'mc', {'op': 'nodes'})['nodes'] if n['name'] == 'bob'], 20)
nb = wait(lambda: [n for n in req(Bk, 'mc', {'op': 'nodes'})['nodes'] if n['name'] == 'kit-a'], 20)
check('each sees the other from its advert', na and nb, '%s | %s' % (na[:1], nb[:1]))
if na:
    n0 = req(A, 'mc', {'op': 'state'})['res_n']
    th = req(A, 'mc', {'op': 'dm', 'node': na[0]['id']})['thread']
    r = req(A, 'mc', {'op': 'send', 'thread': th, 'text': 'hello bob'})
    check('a direct message goes out', r['ok'], str(r))
    got = wait(lambda: [m for t in req(Bk, 'mc', {'op': 'state'})['threads'] if t['kind'] == 'dm'
                        for m in req(Bk, 'mc', {'op': 'msgs', 'thread': t['id']})['msgs'] if m['text'] == 'hello bob'], 25)
    check('bob gets it', got, str(got[:1]))
    st = wait(lambda: [m for m in req(A, 'mc', {'op': 'msgs', 'thread': th})['msgs'] if m['text'] == 'hello bob' and m['status'] != 'sending'], 40)
    check('delivered (ACK came back)', st and st[0]['status'] == 'delivered', str(st[:1]))
    nb_ = req(Bk, 'mc', {'op': 'state'})
    check('a note for the page on bob\'s side', any(x['text'] == 'hello bob' for x in nb_['notes']), str(nb_['notes'][-1:]))
    bt = next(t for t in nb_['threads'] if t['kind'] == 'dm')
    check('unread counted', bt['unread'] >= 1, str(bt))
    req(Bk, 'mc', {'op': 'read', 'thread': bt['id']})
    check('marked read', next(t for t in req(Bk, 'mc', {'op': 'state'})['threads'] if t['id'] == bt['id'])['unread'] == 0)
    req(Bk, 'mc', {'op': 'send', 'thread': bt['id'], 'text': 'hi kit'})
    check('the reply arrives', wait(lambda: [m for m in req(A, 'mc', {'op': 'msgs', 'thread': th})['msgs'] if m['text'] == 'hi kit'], 30))
r = req(A, 'mc', {'op': 'send', 'thread': 'mc:public', 'text': 'public hello'})
check('the Public channel', r['ok'] and wait(lambda: [m for m in req(Bk, 'mc', {'op': 'msgs', 'thread': 'mc:public'})['msgs'] if 'public hello' in m['text']], 20), str(r))
for rt in (A, Bk):
    req(rt, 'mc', {'op': 'chan_add', 'name': '#Testing'})
req(A, 'mc', {'op': 'send', 'thread': 'mc:testing', 'text': 'hashtag hello'})
check('a hashtag channel', wait(lambda: [m for m in req(Bk, 'mc', {'op': 'msgs', 'thread': 'mc:testing'})['msgs'] if 'hashtag hello' in m['text']], 20))
key = '00112233445566778899aabbccddeeff'
for rt in (A, Bk):
    r = req(rt, 'mc', {'op': 'chan_add', 'name': 'crew', 'secret': key})
check('a private channel (its own key)', r['ok'] and next(t for t in req(A, 'mc', {'op': 'state'})['threads'] if t['id'] == 'mc:crew')['private'], str(r))
req(A, 'mc', {'op': 'send', 'thread': 'mc:crew', 'text': 'private hello'})
check('heard on the private channel', wait(lambda: [m for m in req(Bk, 'mc', {'op': 'msgs', 'thread': 'mc:crew'})['msgs'] if 'private hello' in m['text']], 20))
r = req(A, 'mc', {'op': 'chan_add', 'name': 'dm:bob'})
check('a channel name in the DM namespace is refused', not r['ok'], r.get('err'))
r = req(A, 'mc', {'op': 'send', 'thread': 'mc:public', 'text': 'x' * 140})
check('too long is refused', not r['ok'] and 'too long' in r['err'], r.get('err'))
if na:
    n0 = req(A, 'mc', {'op': 'state'})['res_n']
    req(A, 'mc', {'op': 'telem', 'node': na[0]['id']})
    res = wait(lambda: result(A, 'telem', n0), 25)
    check('telemetry: bob answers none (kit rule on his side too)', res and not res['ok'], str(res))
r = req(A, 'mc', {'op': 'set', 'key': 'share_position', 'value': True})
check('position cannot be switched on', not r['ok'], r.get('err'))
r = req(A, 'mc', {'op': 'set', 'key': 'tx_power', 'value': 17})
check('a radio setting restarts the radio', r['ok'] and 'restarts' in r['msg'], str(r))
check('back on the air after it', wait(lambda: (time.sleep(1) or True) and req(A, 'mc', {'op': 'state'})['on'] and 'connect' not in req(A, 'mc', {'op': 'state'})['busy'], 40))
qr = req(A, 'mc', {'op': 'qr'})
check('contact QR (SVG)', qr['ok'] and qr['svg'].startswith('<?xml') and qr['text'].startswith('meshcore://contact?name=kit-a&key='), qr.get('text'))
pk = req(A, 'mc', {'op': 'packets', 'limit': 50})
check('packets listed', pk['ok'] and len(pk['packets']) > 0, '%d packets; first %s' % (len(pk['packets']), json.dumps(pk['packets'][:1])[:300]))
sa_.stop_ = True
time.sleep(0.5)
pa = sa_.p
os.kill(pa.pid, 10)   # SIGUSR1: let go of the radio (what digi-mesh and the job guard send)
try:
    code = pa.wait(15)
except subprocess.TimeoutExpired:
    code = None
check('SIGUSR1: the engine lets go and ends (exit 3: started again by the page server), flag gone', code == 3 and not os.path.exists(A + '/digi-radio/mesh-mc.onair'), code)
pa, A = start('a', '47101:47102')
st2 = req(A, 'mc', {'op': 'state'})
check('started again: off the air, history still there', not st2['on'] and len(req(A, 'mc', {'op': 'msgs', 'thread': 'mc:public'})['msgs']) >= 1
      and any(t['kind'] == 'dm' for t in st2['threads']), [t['id'][:20] for t in st2['threads']])
for p in (pa, pb):
    p.terminate()
for p in (pa, pb):
    try:
        p.wait(15)
    except subprocess.TimeoutExpired:
        p.kill(); print('  (killed)')
print('engine logs:', open(A + '/digi-radio/mesh-mc.log').read().strip().replace('\n', ' | ')[:600])
print('ALL PASS' if ok else 'SOME FAILED')
