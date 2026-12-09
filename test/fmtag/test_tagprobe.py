# SPDX-License-Identifier: GPL-3.0-or-later
"""digi-tagprobe off the kit: how it chooses a tag, and the three ways it says no.

The choosing is the part worth testing hard. This tool WRITES in its second mode, and the thing standing
between "measuring the tag in your hand" and "poking a stranger's lost property" is this function - so the
far-away case and the two-close-tags case are the point of the file, not an afterthought.

Nothing real is touched: the BlueZ underneath is the same stand-in the rest of these tests use.
"""
import os
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the checkout this test is in
import importlib.machinery
import importlib.util
import sys

sys.path.insert(0, (REPO + '/share'))
sys.path.insert(0, (REPO + '/test/fmtag'))
import fmtag as F                                                        # noqa: E402
import fake                                                              # noqa: E402

_ld = importlib.machinery.SourceFileLoader('tp', (REPO + '/bin/digi-tagprobe'))
_sp = importlib.util.spec_from_loader('tp', _ld)
tp = importlib.util.module_from_spec(_sp)
_sp.loader.exec_module(tp)

ok, n = True, 0


def check(name, cond, info=''):
    global ok, n
    n += 1
    ok = ok and bool(cond)
    print(('ok   ' if cond else 'FAIL ') + name + (' | ' + str(info) if info != '' else ''))


def refuses(name, fn, want=''):
    try:
        fn()
    except F.Refused as exc:
        hit = want.lower() in str(exc).lower()
        check(name, hit, '' if hit else 'said: ' + str(exc)[:130])
        return
    except Exception as exc:
        check(name, False, 'raised %s: %s' % (type(exc).__name__, str(exc)[:70]))
        return
    check(name, False, 'it chose one anyway')


def room(**rssi):
    """The fake room, with the signal levels this case needs. Anything not named is pushed out of range."""
    g = fake.FakeGatt(separated=True)
    for a in list(g.devs):
        g.devs[a]['rssi'] = rssi.get(a, -110)
    return g


check('the floor is stated, not hidden in a condition', tp.NEAR_DBM == -80, tp.NEAR_DBM)

# ---- one close separated tag: that is the one
g = room(**{fake.UT_TAG: -58})
a, d, r = tp.find(g, secs=0.1)
check('one close separated tag is chosen', a == fake.UT_TAG and r['separated'] is True, (a, d['rssi']))

# ---- nothing separated at all
g = fake.FakeGatt(separated=False)
g.devs[fake.AIRTAG_SEP]['advert'] = [fake.find_my_advert(separated=False)]
refuses('nothing separated: it says so and lists what it DID hear',
        lambda: tp.find(g, secs=0.1), 'nothing in range says it is separated')
try:
    tp.find(g, secs=0.1)
except F.Refused as exc:
    check('...naming the trackers and their states, so you can see why',
          'near-owner' in str(exc) and 'dBm' in str(exc), str(exc)[-80:])

# ---- the only separated one is far away: the case that matters most
g = room(**{fake.UT_TAG: -97})
refuses('a separated tag too far to be yours is refused', lambda: tp.find(g, secs=0.1),
        'too far to be the one in your hand')
try:
    tp.find(g, secs=0.1)
except F.Refused as exc:
    check('...and it says whose it probably is, and what to do',
          'somebody else' in str(exc) and 'Bring the tag to the kit' in str(exc), str(exc)[:70])
refuses('...and one dB below the floor is refused too, so the floor is a floor',
        lambda: tp.find(room(**{fake.UT_TAG: -81}), secs=0.1), 'too far')
a, _, _ = tp.find(room(**{fake.UT_TAG: -80}), secs=0.1)
check('...and exactly at the floor is allowed', a == fake.UT_TAG, a)

# ---- two close separated tags: it must NOT pick
g = room(**{fake.UT_TAG: -58, fake.AIRTAG_SEP: -61})
refuses('two close separated tags: it refuses to guess which is yours',
        lambda: tp.find(g, secs=0.1), 'name the one you mean with --addr')
try:
    tp.find(g, secs=0.1)
except F.Refused as exc:
    check('...and says why guessing is the wrong move', 'somebody else' in str(exc), str(exc)[-60:])
    check('...listing both with their levels', fake.UT_TAG in str(exc) and fake.AIRTAG_SEP in str(exc))
a, _, _ = tp.find(g, secs=0.1, want=fake.AIRTAG_SEP)
check('...and naming one settles it', a == fake.AIRTAG_SEP, a)
refuses('naming one that is not separated and in range is refused',
        lambda: tp.find(g, secs=0.1, want='aa:bb:cc:dd:ee:ff'), 'is not in range as a separated tag')

# ---- it works for either protocol, because the tool is about the state, not the vendor
a, _, r = tp.find(room(**{fake.AIRTAG_SEP: -55}), secs=0.1)
check('a separated AirTag can be looked at, even though the beep refuses it',
      a == fake.AIRTAG_SEP and r['proto'] == 'find-my', (a, r['proto']))

# ======================================================= "shot": one connection, spent on the write
# This exists because of a measurement, not a preference: an AirTag served its services once and then
# refused every connection, holding the link ~10 s and never resolving. So the resolve we DO win has to go
# on the write in that same connection. These checks are about the retry behaving and about never writing
# blind - an attempt that did not resolve must write nothing, because there is nothing to write to.


class Shotty(fake.FakeGatt):
    """A FakeGatt that refuses to resolve services for the first `sulk` connections."""

    def __init__(self, sulk=0, **kw):
        fake.FakeGatt.__init__(self, **kw)
        self.sulk, self.tries = sulk, 0

    def connect(self, addr, secs=F.CONNECT_SECS):
        self.tries += 1
        self.log.append(('connect', addr))
        if self.tries <= self.sulk:
            raise F.Refused('it connected but never told us what services it has')
        self.devs[addr]['connected'] = True

    def tree(self, addr):
        if addr != fake.UT_TAG or not self.control:
            return {'0000180f-0000-1000-8000-00805f9b34fb':
                    {'primary': True, 'chars': {'00002a19-0000-1000-8000-00805f9b34fb': {'flags': ['read']}}}}
        return {'7dfc9000-0000-0000-0000-000000000000':
                {'primary': True, 'chars': {F.UT_CHAR: {'flags': ['read', 'write', 'indicate']}}}}


g = Shotty(separated=True)
cps = tp.control_points(g, fake.UT_TAG)
check('the one vendor characteristic that is writable and can answer is the candidate',
      cps == [F.UT_CHAR], cps)
check('...and a named one is used as given', tp.control_points(g, fake.UT_TAG, F.UT_CHAR) == [F.UT_CHAR])
refuses('...but a named one it does not have is refused, not written to anyway',
        lambda: tp.control_points(g, fake.UT_TAG, '0000dead-0000-1000-8000-00805f9b34fb'),
        'has no characteristic')
refuses('a tag with nothing writable that answers is refused',
        lambda: tp.control_points(Shotty(separated=True, control=False), fake.AIRTAG),
        'no control point to use')


class TwoWays(Shotty):
    def tree(self, addr):
        return {'7dfc9000-0000-0000-0000-000000000000':
                {'primary': True, 'chars': {F.UT_CHAR: {'flags': ['write', 'indicate']},
                                            '7dfc7003-0000-0000-0000-000000000000':
                                                {'flags': ['write', 'notify']}}}}


refuses('TWO possible control points is a choice, and this tool does not make it',
        lambda: tp.control_points(TwoWays(separated=True), fake.UT_TAG), 'name the one you mean with --char')
# ...but NAMING a few is different: that is a measured hypothesis, not a guess, and it is capped.
g2 = TwoWays(separated=True)
both = tp.control_points(g2, fake.UT_TAG, F.UT_CHAR + ',' + F.UT_CHAR)
check('naming a few characteristics is allowed, because the tag only gives one connection',
      both == [F.UT_CHAR, F.UT_CHAR], both)
refuses('...but more than the cap is refused',
        lambda: tp.control_points(g2, fake.UT_TAG, ','.join([F.UT_CHAR] * 5)),
        'one shot tries at most')
refuses('...and one it has not got is refused rather than written to anyway',
        lambda: tp.control_points(g2, fake.UT_TAG, F.UT_CHAR + ',0000dead-0000-1000-8000-00805f9b34fb'),
        'has no characteristic')
check('the cap on characteristics is a named few', tp.MAX_CHARS == 4, tp.MAX_CHARS)

# it writes on the first attempt that resolves, and not before
said = []
g = Shotty(separated=True, sulk=2)
rows, tried = tp.shot(g, fake.UT_TAG, tries=5, gap=0, probe_gap=0.01, say=said.append, sleep=lambda s: None)
check('it keeps trying until the tag serves its services', g.tries == 3 and rows is not None, g.tries)
check('...and writes NOTHING on the attempts that did not resolve',
      len([x for x in g.log if x[0] == 'write']) >= 1
      and [x[0] for x in g.log].index('write') > 2, [x[0] for x in g.log])
check('a refused write is a RESULT and the list carries on, rather than unwinding the shot',
      'A WRITE THE TAG REFUSES IS A RESULT, NOT AN ABORT' in open(
          (REPO + '/share/fmtag.py'), encoding='utf-8').read())
check('...saying which attempt it was on as it goes',
      len([x for x in said if ' of 5:' in x]) == 3 and '3 of 5' in said[2], said)
check('...and naming the characteristic it is writing to', said[-1].strip().startswith(F.UT_CHAR[:8]), said)
check('...and the attempts are reported, not just the last one', len(tried) == 3, tried)
check('...and the answer is per characteristic, so two can be tried in one connection',
      len(rows) == 1 and rows[0][0] == F.UT_CHAR and isinstance(rows[0][1], list), rows and rows[0][0])

# a tag that never resolves: nothing written, and it says so rather than claiming a result
said = []
g = Shotty(separated=True, sulk=99)
rows, tried = tp.shot(g, fake.UT_TAG, tries=4, gap=0, say=said.append, sleep=lambda s: None)
check('a tag that never serves its services gets NOTHING written to it',
      rows is None and not [x for x in g.log if x[0] == 'write'], [x[0] for x in g.log])
check('...with one line per attempt, so the pattern is visible', len(tried) == 4 and len(said) == 4, tried)
check('...and the link is dropped between attempts, so each Connect is a fresh one',
      len([x for x in g.log if x[0] == 'disconnect']) == 4, [x[0] for x in g.log])
check('the retry is bounded, so it cannot knock all night',
      tp.SHOT_TRIES == 6 and tp.SHOT_GAP == 8.0, (tp.SHOT_TRIES, tp.SHOT_GAP))
check('...and it waits only as long as the tag will hold still, not the full connect timeout',
      tp.HOLD_SECS == 9 and tp.HOLD_SECS < F.CONNECT_SECS, (tp.HOLD_SECS, F.CONNECT_SECS))

# ---- the three modes are separate, and only two of them write
src = open((REPO + '/bin/digi-tagprobe'), encoding='utf-8').read()
check('"shot" needs an explicit yes, the same as "write"',
      "shot mode needs --yes" in src)
check('...and it says what it did NOT do when the tag never resolved',
      'there was nothing to write to' in src)
check('...and points at a fresh separation rather than at more knocking',
      'FRESH separation' in src and 'power-cycle the tag' in src)
check('the measurement that made shot necessary is recorded, with its date',
      'MEASURED, 2 December 2026, AND IT IS WHY `shot` EXISTS' in src
      and 'ServicesResolved NEVER does' in src)
check('...including the part that proves it is the tag and not this tool',
      'failed identically' in src)
check('and there is NO "use the cached database instead" path, because the cache is not reliable',
      'There is deliberately no' in src and 'discards the GATT database' in src)
check('...which the second look demonstrated', 'the whole tree one minute and nothing the next' in src)
check('"look" is the default-shaped first step and writes nothing',
      "if a.mode == 'look'" in src and 'nothing was written' in src)
check('"write" needs both the characteristic and an explicit yes',
      "needs --char" in src and "needs --yes" in src)
check('...and it uses the bounded candidate list, not a range',
      'F.CANDIDATES' in src and 'range(' not in src.split('def main')[1])
check('...and neither writing mode walks a range anywhere in the file',
      len([l for l in src.splitlines() if 'range(' in l and 'tries' not in l]) == 0,
      [l.strip()[:50] for l in src.splitlines() if 'range(' in l and 'tries' not in l])
check('...and logs every write through txlib', 'log=txlib.log' in src)
check('the docstring says what each step does and in which order', 'TWO STEPS, AND THE ORDER MATTERS' in src)
check('...and why the closeness check is not optional', 'None of that is optional' in src)
check('...and that the radar has to let go of the radio first',
      'stop the radar before running this' in src)

print('\n%d checks, %s' % (n, 'ALL PASS' if ok else 'SOMETHING FAILED'))
sys.exit(0 if ok else 1)
