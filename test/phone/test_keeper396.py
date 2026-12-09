# SPDX-License-Identifier: GPL-3.0-or-later
"""Job 396 (off the kit): the other half of a failed join - the phone is THERE and will not share its hotspot.

That case is the one that shows on screen: the link comes up, the phone drops it a second later, and the desktop
announces a Bluetooth connect and then a disconnect. Every two minutes, all day, that is thirty notices an hour for
something that cannot work - which is what stephenbuildsstuff saw on 1 Dec 2026.

So this checks that a join which fails FAST is told apart from one that times out, that those back off hard (2 min, 5,
10, 30) and then stop altogether, that the radar is left alone while it has stopped (nothing written as "connecting",
no joins tried), and that every way of starting it again works: --join, the phone turning up on Bluetooth, the off
switch going on and off, a restart, and the six-hour safety net. A join that works resets all of it, and the phone's
address stays out of the log and out of the file that says why it is waiting.
"""
import os
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the checkout this test is in
import importlib.machinery, importlib.util, json, os, re, subprocess, sys, tempfile, time
ok = True


def check(n, c, i=''):
    global ok
    ok = ok and bool(c)
    print(('PASS ' if c else 'FAIL ') + n + (' ' + str(i) if i != '' else ''))


d = tempfile.mkdtemp()
os.environ.update(STUBSTATE=d + '/st.json', STUBLOG=d + '/stub.log', LINKSTATE=d + '/run/bt-link',
                  PATH=(REPO + '/test/phone/stubs362:') + os.environ['PATH'])


def setst(**kw):
    st = json.load(open(os.environ['STUBSTATE'])) if os.path.exists(os.environ['STUBSTATE']) else {}
    st.update(kw)
    json.dump(st, open(os.environ['STUBSTATE'], 'w'))


def load():
    """A fresh copy of the keeper, with every file it writes inside the temporary folder."""
    loader = importlib.machinery.SourceFileLoader('keeper', (REPO + '/bin/digi-phone-link'))
    spec = importlib.util.spec_from_loader('keeper', loader)
    K = importlib.util.module_from_spec(spec)
    loader.exec_module(K)
    K.STATE, K.OFF, K.LOG = os.environ['LINKSTATE'], d + '/phone-link.off', d + '/phone-link.log'
    K.WHY, K.JOIN, K.MEMORY = d + '/run/bt-link.why', d + '/run/bt-link.join', d + '/lib/phone-link.json'
    K.QUICK_SECS = 0.05                      # a join slower than this is the phone being away, not refusing
    return K


ups = lambda: open(os.environ['STUBLOG']).read().count('connection up')
state = lambda: open(os.environ['LINKSTATE']).read().strip()
logtext = lambda K: open(K.LOG).read() if os.path.exists(K.LOG) else ''

K = load()
# A phone that is paired and in range, with Personal Hotspot off: the join fails at once.
setst(exists=True, active=False, up_ok=False, ping_ok=True, fail_secs=0, bdaddr='aa:bb:cc:dd:ee:ff', bt_connected=False)
k = K.Keeper()

waits = [k.step() for _ in range(5)]
check('the phone refuses: 2 min, 5, 10, 30, then it stops trying (a minute between looks)',
      waits == [120, 300, 600, 1800, K.GIVE_UP_LOOK], waits)
check('...said once that the phone will not share, once that it stopped',
      logtext(K).count('will not share its hotspot') == 1 and logtext(K).count('stopped trying') == 1, logtext(K))
check('...and it says so where --status can read it', 'stopped trying' in open(K.WHY).read())
check('...five joins tried in all over 47 minutes, then none', ups() == 5, ups())

n, before = ups(), len(logtext(K).splitlines())
quiet = [k.step() for _ in range(6)]
check('having stopped: nothing is tried at all and the radar has the radio',
      quiet == [K.GIVE_UP_LOOK] * 6 and ups() == n and state() == 'idle', quiet)
check('...and it does not say it again every minute', len(logtext(K).splitlines()) == before)

# --join: the one stephenbuildsstuff runs when he has just turned Personal Hotspot on.
r = subprocess.run([sys.executable, '-c',
                    "import importlib.machinery, importlib.util, sys; l = importlib.machinery.SourceFileLoader('k', "
                    "%r); s = importlib.util.spec_from_loader('k', l); "
                    "m = importlib.util.module_from_spec(s); l.exec_module(m); m.JOIN = %r; sys.exit(m.main(['--join']))"
                    % (os.path.join(REPO, 'bin', 'digi-phone-link'), K.JOIN)], capture_output=True, text=True)
check('--join leaves the ask where the service finds it', r.returncode == 0 and os.path.exists(K.JOIN), r.stdout + r.stderr)
n = ups()
w = k.step()
check('...so the next look tries again, and the ask is taken away', ups() == n + 1 and not os.path.exists(K.JOIN))
check('...still refusing: back to the start of the long ladder (2 min)', w == 120, w)

# The phone turning up on Bluetooth by itself, having been away.
for _ in range(4):
    k.step()
check('it stopped again after four refusals', k.step() == K.GIVE_UP_LOOK and 'stopped trying' in open(K.WHY).read())
n = ups()
check('...a look while it is still not on Bluetooth tries nothing', k.step() == K.GIVE_UP_LOOK and ups() == n)
setst(bt_connected=True)
n = ups()
w = k.step()
check('...the phone on Bluetooth again: it tries at once', ups() == n + 1 and w == 120,
      'tried %d, wait %s' % (ups() - n, w))
check('...and its log says why it tried again', 'trying again: the phone is on Bluetooth again' in logtext(K))

# The six-hour safety net, in case nothing at all is noticed.
setst(bt_connected=False)
for _ in range(4):
    k.step()
k.step()
check('stopped once more', k.gave_up)
k.stopped_at = time.time() - K.GIVE_UP_RETRY - 1
n = ups()
k.step()
check('the safety net: after six hours it tries anyway', ups() == n + 1 and '6 hours have passed' in logtext(K))

# The off switch, on and off, is itself a "start over".
open(K.OFF, 'w').close()
check('off switch on: idle, nothing tried, and it says so for --status',
      k.step() == 30 and state() == 'idle' and K.OFF in open(K.WHY).read())
n = ups()
check('...and it stays quiet while it is on', k.step() == 30 and ups() == n)
os.remove(K.OFF)
n = ups()
w = k.step()
check('off switch off: it tries again straight away, from the start of the ladder',
      ups() == n + 1 and w == 120 and 'off switch gone' in logtext(K), w)

# A join that works clears all of it, memory included.
setst(up_ok=True)
check('the hotspot comes on: joined, "linked" for the radar', k.step() == K.KEEPALIVE and state() == 'linked')
check('...and nothing is left remembered about having stopped', not os.path.exists(K.MEMORY) and not os.path.exists(K.WHY))
setst(up_ok=False, active=False)
w = k.step()
check('...a refusal after a good join starts the long ladder over at 2 min', w == 120, w)

# A restart while it had stopped: one try, then it stops again rather than the whole flurry.
for _ in range(4):
    k.step()
check('stopped, and remembered on disk', k.gave_up and os.path.exists(K.MEMORY))
K2 = load()
k2 = K2.Keeper()
n = ups()
w = k2.step()
check('a restart gets ONE try (the hotspot may be on now)', ups() == n + 1)
check('...and then stops again at once, with no flurry', w == K2.GIVE_UP_LOOK and k2.gave_up, w)
j = json.load(open(K2.MEMORY))
check('...the memory holds a time and nothing else', list(j) == ['gave_up_at'] and isinstance(j['gave_up_at'], float), j)
K2.MEMORY = d + '/lib/old.json'
K2.remember(time.time() - K2.GIVE_UP_RETRY - 10)
k3 = K2.Keeper()
check('a stop from long ago is not held against it: the fast ladder is back', k3.refused == 0)

# The phone's address is read from the connection and never written down.
lg = open(os.environ['STUBLOG']).read()
check('it does read the address from the connection', 'bluetooth.bdaddr' in lg and 'bluetoothctl info aa:bb:cc:dd:ee:ff' in lg)
check('...and neither the log nor the reason file has an address in it',
      not re.search(r'([0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}', logtext(K) + logtext(K2)
                    + (open(K.WHY).read() if os.path.exists(K.WHY) else '')))
check('...and nothing was written outside the temporary folder',
      not os.path.exists('/run/digitalis/bt-link.join') and not os.path.exists('/var/lib/digitalis/phone-link.json'))

print('ALL PASS' if ok else 'SOME FAILED')
sys.exit(0 if ok else 1)
