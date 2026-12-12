# SPDX-License-Identifier: GPL-3.0-or-later
"""Ops mode (made on the kit, 5 Dec 2026): `digi-phone-link --ops N` keeps the tether persistent for N minutes. While
it is on, a phone that refuses its hotspot is tried again every ACTIVE_RETRY seconds and never given up on, a phone
that is away is tried at least that often, and the keeper does not start in its quiet "one try after a restart"
state. When the minutes are up, or with --ops 0, the usual back-off and give-up come back. Off the kit, with the
stubs test_keeper396.py uses; every file the keeper writes stays in a temporary folder.
"""
import os
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the checkout this test is in
import importlib.machinery, importlib.util, io, json, sys, tempfile, time, contextlib
ok = True


def check(n, c, i=''):
    global ok
    ok = ok and bool(c)
    print(('PASS ' if c else 'FAIL ') + n + (' ' + str(i) if i != '' else ''))


d = tempfile.mkdtemp()
os.environ.update(STUBSTATE=d + '/st.json', STUBLOG=d + '/stub.log', LINKSTATE=d + '/run/bt-link',
                  PATH=(REPO + '/test/phone/stubs362:') + os.environ['PATH'])
os.makedirs(d + '/run', exist_ok=True)


def setst(**kw):
    st = json.load(open(os.environ['STUBSTATE'])) if os.path.exists(os.environ['STUBSTATE']) else {}
    st.update(kw)
    json.dump(st, open(os.environ['STUBSTATE'], 'w'))


def load():
    loader = importlib.machinery.SourceFileLoader('keeper', REPO + '/bin/digi-phone-link')
    spec = importlib.util.spec_from_loader('keeper', loader)
    K = importlib.util.module_from_spec(spec)
    loader.exec_module(K)
    K.STATE, K.OFF, K.LOG = os.environ['LINKSTATE'], d + '/phone-link.off', d + '/phone-link.log'
    K.WHY, K.JOIN, K.MEMORY = d + '/run/bt-link.why', d + '/run/bt-link.join', d + '/lib/phone-link.json'
    K.OPS = d + '/run/phone-link.ops'
    K.QUICK_SECS = 0.05
    return K


K = load()
check('ops mode is off when nothing has turned it on', K.ops_secs() == 0)
out = io.StringIO()
with contextlib.redirect_stdout(out):
    rc = K.main(['--ops', '30'])
check('--ops 30 turns it on for 30 minutes', rc == 0 and 1790 <= K.ops_secs() <= 1800, (rc, K.ops_secs(), out.getvalue().strip()))

# the phone is there and refuses its hotspot: in ops mode it is tried every ACTIVE_RETRY seconds, without end
setst(exists=True, active=False, up_ok=False, ping_ok=True, fail_secs=0, bdaddr='aa:bb:cc:dd:ee:ff', bt_connected=False)
k = K.Keeper()
waits = [k.step() for _ in range(8)]
check('a refusing phone is retried every %d s and never given up on' % K.ACTIVE_RETRY,
      waits == [K.ACTIVE_RETRY] * 8 and not k.gave_up, waits)
check('the reason it waits says ops mode', 'ops mode' in open(K.WHY).read(), open(K.WHY).read())
check('the log says it once', open(K.LOG).read().count('ops mode on') == 1)

# the phone is away (the join times out): no wait longer than ACTIVE_RETRY while ops mode is on
setst(exists=True, active=False, up_ok=False, ping_ok=True, fail_secs=0.2, bdaddr='aa:bb:cc:dd:ee:ff', bt_connected=False)
k = K.Keeper()
waits = [k.step() for _ in range(6)]
check('a phone that is away is tried at least every %d s' % K.ACTIVE_RETRY, max(waits) <= K.ACTIVE_RETRY, waits)

# a restart soon after it last gave up: in ops mode it does not start in the quiet one-try state
os.makedirs(os.path.dirname(K.MEMORY), exist_ok=True)
json.dump({'gave_up_at': time.time() - 60}, open(K.MEMORY, 'w'))
k = K.Keeper()
check('after a restart it is persistent from the start', K.remembered() is not None and k.refused == 0, k.refused)

# --ops 0: the usual back-off and give-up come back
with contextlib.redirect_stdout(io.StringIO()):
    K.main(['--ops', '0'])
check('--ops 0 turns it off', K.ops_secs() == 0)
k = K.Keeper()
check('...and a restart soon after giving up is the quiet one-try state again', k.refused == len(K.REFUSED), k.refused)
os.remove(K.MEMORY)
setst(exists=True, active=False, up_ok=False, ping_ok=True, fail_secs=0, bdaddr='aa:bb:cc:dd:ee:ff', bt_connected=False)
k = K.Keeper()
waits = [k.step() for _ in range(5)]
check('without it, the refusing phone backs off and is given up on again', waits == [120, 300, 600, 1800, K.GIVE_UP_LOOK], waits)

# an expired window counts as off
json.dump({'until': time.time() - 5}, open(K.OPS, 'w'))
check('a window that has run out is off', K.ops_secs() == 0)
check('the phone\'s address is not in the log or the reason', 'aa:bb' not in open(K.LOG).read() + open(K.WHY).read())
print('ALL PASS' if ok else 'SOME FAILED'); sys.exit(0 if ok else 1)
