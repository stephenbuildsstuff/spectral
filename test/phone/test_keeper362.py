# SPDX-License-Identifier: GPL-3.0-or-later
"""Job 362 (off the kit): digi-phone-link's steps with NetworkManager, ip and ping stood in for. Nothing to join without the
connection or with the off switch; joining with the radar told "connecting" first; backing off when the phone is not
there (20 s, 20, 30, 30, 60, 60, then every 2 minutes) and saying so once; linked: "linked" for the radar, a ping every
30 s; the phone silent for 2 minutes: down and join again. --status says the state and the address.

Job 396 split a failed join in two by how long it took, so the joins that fail here are made slow (fail_secs past
QUICK_SECS): this file is the "the phone is not there" half. The refusal half is test_keeper396.py."""
import os
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the checkout this test is in
import importlib.machinery, importlib.util, json, os, subprocess, sys, tempfile
ok = True
def check(n, c, i=''):
    global ok; ok = ok and bool(c); print(('PASS ' if c else 'FAIL ') + n + (' ' + str(i) if i != '' else ''))
d = tempfile.mkdtemp()
os.environ.update(STUBSTATE=d + '/st.json', STUBLOG=d + '/stub.log', LINKSTATE=d + '/run/bt-link',
                  PATH=(REPO + '/test/phone/stubs362:') + os.environ['PATH'])
def setst(**kw):
    st = json.load(open(os.environ['STUBSTATE'])) if os.path.exists(os.environ['STUBSTATE']) else {}
    st.update(kw); json.dump(st, open(os.environ['STUBSTATE'], 'w'))
loader = importlib.machinery.SourceFileLoader('keeper', (REPO + '/bin/digi-phone-link'))
spec = importlib.util.spec_from_loader('keeper', loader); K = importlib.util.module_from_spec(spec); loader.exec_module(K)
K.STATE, K.OFF, K.LOG = os.environ['LINKSTATE'], d + '/phone-link.off', d + '/phone-link.log'
K.WHY, K.JOIN, K.MEMORY = d + '/run/bt-link.why', d + '/run/bt-link.join', d + '/lib/phone-link.json'   # job 396
state = lambda: open(K.STATE).read().strip()
k = K.Keeper()
setst(exists=False, active=False, up_ok=False, ping_ok=True, fail_secs=0.12)
K.QUICK_SECS = 0.05                  # job 396: a join slower than this is the phone being away, not refusing
check('no "iPhone Bluetooth" connection: idle, look again in 30 s', k.step() == 30 and state() == 'idle')
setst(exists=True); open(K.OFF, 'w').close()
check('off switch: idle, nothing tried', k.step() == 30 and state() == 'idle' and 'connection up' not in open(os.environ['STUBLOG']).read())
os.remove(K.OFF)
waits = [k.step() for _ in range(9)]
check('the phone not there: tries with backoff 20, 20, 30, 30, 60, 60, then every 2 minutes', waits == [20, 20, 30, 30, 60, 60, 120, 120, 120], waits)
lg = open(os.environ['STUBLOG']).read()
check('...each try with the radar told "connecting" first', lg.count('connection up iPhone Bluetooth | state file: connecting') == 9, lg.count('connection up'))
check('...and "idle" after a failed try', state() == 'idle')
check('...said once in its log, not nine times', open(K.LOG).read().count('the phone is not there') == 1, open(K.LOG).read())
setst(up_ok=True)
check('the phone back: joined, "linked" for the radar, next look in 30 s', k.step() == 30 and state() == 'linked' and 'joined the phone' in open(K.LOG).read())
check('linked: a ping to the phone every 30 s (keeps iOS from dropping it)', k.step() == 30 and state() == 'linked' and 'ping -n -q -c 1 -W 3 -I bnep0 172.20.10.1' in open(os.environ['STUBLOG']).read())
setst(ping_ok=False)
w = [k.step() for _ in range(4)]
st = json.load(open(os.environ['STUBSTATE']))
check('the phone silent for 4 pings (2 minutes): link taken down to join again', w == [30, 30, 30, 5] and not st['active'] and 'has not answered for 120 s' in open(K.LOG).read(), w)
setst(ping_ok=True)
check('...and joined again at the next step', k.step() == 30 and state() == 'linked')
r = subprocess.run([sys.executable, '-c', ("import importlib.machinery, importlib.util, sys; l = importlib.machinery.SourceFileLoader('k', '" + REPO + "/bin/digi-phone-link'); s = importlib.util.spec_from_loader('k', l); m = importlib.util.module_from_spec(s); l.exec_module(m); m.STATE = %r; sys.exit(m.main(['--status']))") % K.STATE],
                   capture_output=True, text=True)
check('--status: the state and the link', r.stdout.strip() == 'linked (bnep0 172.20.10.14)', r.stdout + r.stderr)
import re
check('its log has states and times, no device address', not re.search(r'([0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}', open(K.LOG).read()) and len(open(K.LOG).read().splitlines()) == 7, open(K.LOG).read())
check('...and every line of it is a time and then words', all(re.match(r'^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ \S', ln) for ln in open(K.LOG).read().splitlines()))
print('ALL PASS' if ok else 'SOME FAILED'); sys.exit(0 if ok else 1)
