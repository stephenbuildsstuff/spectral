# SPDX-License-Identifier: GPL-3.0-or-later
"""dmrgate off the kit: the gate that decides which DMR timeslot may be heard.

What is worth testing hard here is the direction it fails in. A slot must be CLOSED unless a call has proved
itself clear, so most of these cases are about NOT opening: the privacy bit, a privacy header in either
order, a manufacturer's feature set, a call that has gone quiet, a terminator, lost sync, garbage. The last
block runs a few thousand random events against an independent, deliberately dumb model of the rule and
checks the mask never has a bit set that the rule does not allow - which is the property that matters, and
the one a hand-picked case list would miss.

Every buffer is built here from the published layout; nothing was captured from the air.
"""
import os
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the checkout this test is in
import json
import os
import random
import sys

SHARE = os.environ.get('DIGI_DV', (REPO + '/share/dv'))         # mutate.py points this at a broken copy
sys.path.insert(0, SHARE)
import dmrgate as D                                                       # noqa: E402

ok, n = True, 0
SRC = 0xABCDEF                # a calling-radio address that must never come out the other side


def check(name, cond, info=''):
    global ok, n
    n += 1
    ok = ok and bool(cond)
    print(('ok   ' if cond else 'FAIL ') + name + (' | ' + str(info) if info != '' else ''))


def lc(flco=D.FLCO_GROUP, fid=0, so=0, dst=9, src=SRC):
    """A Full LC's nine information bytes: opcode, feature set, service options, called, calling."""
    return bytes([flco & 0x3F, fid, so]) + dst.to_bytes(3, 'big') + src.to_bytes(3, 'big')


def pi(alg=0x21, key=0x05):
    return bytes([alg, 0x10, key, 1, 2, 3, 4, 0, 0, 9])


def gate(t=1000.0):
    box = {'t': t}
    g = D.Gate(clock=lambda: box['t'])
    return g, box


# ================================================================== it starts closed, and opens only on proof
g, T = gate()
check('it starts with both slots closed', g.mask() == 0 and all(s.state == D.IDLE for s in g.slots), g.mask())
g.lc(0, lc())
check('a standard, clear group call opens its own slot', g.mask() == 1 and g.slots[0].state == D.CLEAR, g.mask())
check('...and only its own', g.slots[1].state == D.IDLE)
g.lc(1, lc(dst=77))
check('the other slot opens the same way', g.mask() == 3, g.mask())
g, T = gate()
g.lc(0, lc(flco=D.FLCO_UNIT, dst=1234))
check('a unit-to-unit call is a call too', g.mask() == 1 and g.slots[0].kind == 'unit', g.slots[0].kind)
check('...filed as "a unit call", with no address at all', g.slots[0].tg is None and g.picture()['calls'][0]['tg'] is None
      and g.picture()['calls'][0]['kind'] == 'unit' and g.picture()['groups'][0]['tg'] is None, g.picture()['calls'])
g.lc(0, lc(dst=9), where='embedded')
check('a group call after a unit call on the same slot is a different call',
      g.slots[0].kind == 'group' and g.slots[0].tg == 9 and len(g.picture()['calls']) == 2, g.picture()['calls'])
g, T = gate()
g.lc(0, lc(flco=D.FLCO_UNIT, dst=1234))
g.pi(0, pi())
T['t'] += 2.0
g.lc(0, lc(dst=9), where='embedded')
check('...so the unit call-s privacy header does not follow it into the group call', g.mask() == 1, g.slots[0].state)
g, T = gate()
g.lc(0, lc(so=0x20))
check('a RESERVED bit set (what Motorola sends on a clear call) still opens: it tests the bit, not the byte',
      g.mask() == 1, g.slots[0].state)
g, T = gate()
g.lc(0, lc(so=D.SO_EMERGENCY))
check('the emergency bit is read, and is not mistaken for privacy',
      g.mask() == 1 and g.slots[0].emergency is True, g.slots[0].picture(T['t']))
g, T = gate()
g.lc(1, lc(), where='embedded', cc=7)
check('tuning in late works: an embedded LC opens an idle slot', g.mask() == 2, g.mask())
check('the colour code is whatever came with the burst, not a byte of the LC', g.cc == 7 and g.picture()['cc'] == 7, g.cc)
g.lc(1, lc() + bytes([0, 0, 0, 5]), where='embedded')
check('...so bytes that follow the nine are never mistaken for one', g.cc == 7, g.cc)

# ================================================================== the privacy bit
g, T = gate()
g.lc(0, lc(so=D.SO_PRIVACY))
check('the privacy bit keeps the slot CLOSED', g.mask() == 0 and g.slots[0].state == D.ENC, g.slots[0].state)
check('...and says why, in words', 'privacy bit' in g.slots[0].why, g.slots[0].why)
g.lc(0, lc(so=D.SO_PRIVACY | 0x20 | 0x03), where='embedded')
check('...whatever else is in the byte', g.mask() == 0, g.mask())
check('the bit is 0x40, the second most significant, as the standard orders them',
      D.SO_PRIVACY == 0x40 and D.SO_EMERGENCY == 0x80)
check('...so the worked example 0x83 is emergency, priority 3, and NOT privacy',
      bool(0x83 & D.SO_EMERGENCY) and not (0x83 & D.SO_PRIVACY))

# ================================================================== the privacy header, in either order
g, T = gate()
g.lc(0, lc())                                  # the LC looks clear...
g.pi(0, pi())                                  # ...and then the privacy header says otherwise
check('a privacy header closes a slot that looked clear', g.mask() == 0 and g.slots[0].state == D.ENC, g.slots[0].state)
check('...showing the algorithm and key NUMBERS as sent',
      g.slots[0].alg == 0x21 and g.slots[0].key == 0x05 and 'algorithm 0x21, key 0x05' in g.slots[0].why,
      g.slots[0].why)
g.lc(0, lc(), where='embedded')
check('...and a clear-looking embedded LC afterwards does NOT reopen it', g.mask() == 0, g.slots[0].state)
leaked = 0
for _ in range(90):                             # half a minute of the same call, one LC a superframe
    T['t'] += 0.36
    g.lc(0, lc(), where='embedded')
    leaked += g.mask() & 1
check('...not even half a minute later in the same call', leaked == 0 and g.slots[0].state == D.ENC, leaked)
g.term(0)
g.lc(0, lc())
check('a NEW call after the terminator is judged afresh', g.mask() == 1, g.slots[0].state)

g, T = gate()
g.pi(0, pi())                                  # the wrong way round: the privacy header first
T['t'] += 0.06
g.lc(0, lc())                                  # then a clear-looking voice header
check('a privacy header that arrives just BEFORE the voice header still closes the call',
      g.mask() == 0 and g.slots[0].state == D.ENC, g.slots[0].state)
g, T = gate()
g.pi(0, pi())
T['t'] += 0.06
g.lc(0, lc(), where='embedded')                # no header at all: the PI, then an embedded LC
check('...and one that arrives before any LC at all is not forgotten when the LC comes',
      g.mask() == 0 and g.slots[0].state == D.ENC and g.slots[0].tg == 9, g.slots[0].picture(T['t']))
g, T = gate()
g.pi(0, pi())
T['t'] += 5.0                                   # a privacy header from a call that is long over
g.lc(0, lc())
check('a privacy header from an OLD call does not taint a new one that starts with its own header',
      g.mask() == 1, g.slots[0].state)
g.pi(1, b'')
check('a privacy header with nothing readable in it still closes its slot',
      g.slots[1].state == D.ENC and not (g.mask() & 2), g.slots[1].state)

# how long a privacy header is remembered: until the call is over, and not a moment less
g, T = gate()
g.pi(0, pi())
for _ in range(3):                              # the call goes on: only talker-alias LCs get through
    T['t'] += D.FADE - 2.0
    g.lc(0, lc(flco=0x04), where='embedded')
T['t'] += 1.0
g.lc(0, lc(), where='embedded')                 # long after the header, a clear-looking voice LC
check('a privacy header is remembered for as long as ANYTHING is still heard from that slot',
      g.mask() == 0 and g.slots[0].state == D.ENC, g.slots[0].state)
g, T = gate()
g.pi(0, pi())
T['t'] += D.FADE - 0.5                          # nothing in between, and nobody called tick() either
g.lc(0, lc(), where='embedded')
check('...and through a silence shorter than the fade, with no tick() in between',
      g.mask() == 0 and g.slots[0].state == D.ENC, g.slots[0].state)
g, T = gate()
g.pi(0, pi())
T['t'] += D.FADE + 0.5                          # six seconds with not one word from that slot: the call is over
g.lc(0, lc(), where='embedded')
check('...but %g s of nothing at all from the slot ends that call: the next LC is a new call, judged afresh'
      % D.FADE, g.mask() == 1 and g.slots[0].state == D.CLEAR, g.slots[0].state)
g, T = gate()
g.lc(0, lc())
T['t'] += D.HOLD + 0.5                          # no tick() at all: just ask for the mask late
check('a mask read late is a mask that is true NOW: it ages the slots itself', g.mask() == 0, g.slots[0].state)

# ================================================================== a manufacturer's feature set
g, T = gate()
g.lc(0, lc(fid=0x10))
check('a manufacturer-specific call stays CLOSED: the standard does not say where its privacy flag is',
      g.mask() == 0 and g.slots[0].state == D.FOREIGN, g.slots[0].state)
check('...and names the feature set it saw', '0x10' in g.slots[0].why, g.slots[0].why)
g.lc(0, lc(fid=0x68, so=0))
check('...whichever manufacturer', g.mask() == 0, g.slots[0].state)

# ================================================================== things that say nothing either way
g, T = gate()
g.lc(0, lc(flco=0x04))                         # talker alias header: not a voice channel user LC
check('an LC that is not a voice-call LC does not open anything', g.mask() == 0 and g.slots[0].state == D.IDLE)
g.lc(0, lc())
T['t'] += D.HOLD - 1.0
g.lc(0, lc(flco=0x08, so=D.SO_PRIVACY))        # position data whose third byte happens to look like privacy
check('...and does not close an open one by accident', g.mask() == 1, g.slots[0].state)
T['t'] += 1.5                                   # past the hold since the last LC that confirmed clear
check('...but it does not count as confirmation either: the hold still runs out', g.mask() == 0, g.slots[0].state)
g, T = gate()
g.lc(0, lc(flco=0x04, fid=0x10))
check('a manufacturer-s signalling on a silent slot is worth a label: it is why the channel stays quiet',
      g.mask() == 0 and g.slots[0].state == D.FOREIGN and '0x10' in g.slots[0].why, g.slots[0].why)
g.lc(0, lc(), where='embedded')
check('...and a standard clear voice LC after it still opens the slot', g.mask() == 1, g.slots[0].state)
g.lc(0, lc(flco=0x04, fid=0x10))
check('...and the same signalling does NOT close a slot that is open', g.mask() == 1, g.slots[0].state)
g, T = gate()
g.lc(0, bytes([0x80]) + lc()[1:])
check('a set protect flag (reserved by the standard) stays CLOSED', g.mask() == 0 and g.slots[0].state == D.FOREIGN
      and 'protect flag' in g.slots[0].why, g.slots[0].why)
for bad in (b'', b'\x00', b'\x00\x00\x00\x00\x00', None):
    g2, _ = gate()
    g2.lc(0, bad)
    g2.pi(1, bad)
    check('a short or empty buffer (%r) opens nothing and throws nothing' % (bad,), g2.mask() == 0)

# ================================================================== closing
g, T = gate()
g.lc(0, lc())
g.lc(1, lc(dst=77))
g.term(0)
check('the terminator closes its slot at once', g.mask() == 2, g.mask())
g.timeout()
check('lost sync closes everything', g.mask() == 0 and not g.sync, g.mask())
g.lc(0, lc())
T['t'] += D.HOLD - 0.1
g.tick()
check('an open slot holds for %g s without a fresh LC' % D.HOLD, g.mask() == 1, g.mask())
T['t'] += 0.2
g.tick()
check('...and then closes by itself', g.mask() == 0 and g.slots[0].state == D.WAIT, g.slots[0].state)
check('...saying that is why', 'no link control' in g.slots[0].why, g.slots[0].why)
g.lc(0, lc(), where='embedded')
check('...and the same call re-opens it by saying it is still clear', g.mask() == 1, g.mask())
g.lc(0, lc(so=D.SO_PRIVACY, dst=555), where='embedded')
check('a DIFFERENT call turning up on an open slot (its header missed) is judged on its own LC',
      g.mask() == 0 and g.slots[0].tg == 555, g.slots[0].picture(T['t']))
g, T = gate()
g.lc(0, lc(so=D.SO_PRIVACY))
T['t'] += D.FADE + 0.1
g.tick()
check('a closed slot-s label fades once nothing more is heard on it', g.slots[0].state == D.IDLE, g.slots[0].state)

# ================================================================== the calls list and the tally
g, T = gate()
g.lc(0, lc(dst=100))
T['t'] += 4
g.term(0)
g.lc(0, lc(dst=200, so=D.SO_PRIVACY))
T['t'] += 2
g.term(0)
g.lc(1, lc(dst=100))
p = g.picture()
check('calls are listed newest first', [c['tg'] for c in p['calls']] == [100, 200, 100], [c['tg'] for c in p['calls']])
check('...each marked clear or encrypted', [c['what'] for c in p['calls']] == ['clear', 'enc', 'clear'],
      [c['what'] for c in p['calls']])
check('...with how long it lasted, and whether it is still going',
      p['calls'][2]['dur'] == 4 and p['calls'][2]['live'] is False and p['calls'][0]['live'] is True, p['calls'])
t100 = next(x for x in p['groups'] if x['tg'] == 100)
t200 = next(x for x in p['groups'] if x['tg'] == 200)
check('the tally counts clear and encrypted calls per group',
      (t100['clear'], t100['enc']) == (2, 0) and (t200['clear'], t200['enc']) == (0, 1), p['groups'])
g, T = gate()
g.lc(0, lc(dst=300))
g.pi(0, pi())
p = g.picture()
t300 = next(x for x in p['groups'] if x['tg'] == 300)
check('a call that looked clear and then sent a privacy header is counted ONCE, as encrypted',
      (t300['clear'], t300['enc']) == (0, 1) and len(p['calls']) == 1 and p['calls'][0]['what'] == 'enc', p)
g.lc(0, lc(dst=300), where='embedded')
t300 = next(x for x in g.picture()['groups'] if x['tg'] == 300)
check('...and is never counted back to clear', (t300['clear'], t300['enc']) == (0, 1), t300)
g, T = gate()
g.lc(0, lc(dst=400))
T['t'] += D.HOLD + 0.5
g.tick()                                        # the call goes quiet for a while...
g.lc(0, lc(dst=400), where='embedded')          # ...and is heard again
p = g.picture()
check('a call that went quiet and came back is still ONE call',
      len(p['calls']) == 1 and (p['groups'][0]['clear'], p['groups'][0]['enc']) == (1, 0), p['calls'])

# one radio answers another on the same group, the other way - and the header and terminator between are missed
g, T = gate()
g.lc(0, lc(dst=500, so=D.SO_PRIVACY))
T['t'] += 3
g.lc(0, lc(dst=500), where='embedded')          # same group, same slot, and now the LC says clear
p = g.picture()
t500 = next(x for x in p['groups'] if x['tg'] == 500)
check('an encrypted call answered in clear on the same group: the slot opens for the clear one',
      g.mask() == 1 and g.slots[0].state == D.CLEAR, g.slots[0].state)
check('...and they are TWO calls, one of each, not one call relabelled',
      [c['what'] for c in p['calls']] == ['clear', 'enc'] and (t500['clear'], t500['enc']) == (1, 1)
      and p['calls'][1]['live'] is False and p['calls'][1]['dur'] == 3, p['calls'])
T['t'] += 5
g.lc(0, lc(dst=500, so=D.SO_PRIVACY), where='embedded')
p = g.picture()
t500 = next(x for x in p['groups'] if x['tg'] == 500)
check('...and the other way round: a clear call answered encrypted closes the slot and is a third call',
      g.mask() == 0 and [c['what'] for c in p['calls']] == ['enc', 'clear', 'enc']
      and (t500['clear'], t500['enc']) == (1, 2), p['calls'])
check('...the clear one keeps its own length', p['calls'][1]['dur'] == 5 and p['calls'][1]['live'] is False, p['calls'][1])

# a privacy header in the middle of a call that had not sent one: another call has begun
g, T = gate()
g.lc(0, lc(dst=600))
T['t'] += 20                                    # (kept alive: an LC a superframe would do the same)
g.slots[0].ok = g.slots[0].seen = T['t']
g.pi(0, pi())
p = g.picture()
t600 = next(x for x in p['groups'] if x['tg'] == 600)
check('a privacy header 20 s into a clear call closes the slot', g.mask() == 0 and g.slots[0].state == D.ENC)
check('...and does NOT relabel the clear call that was heard: it ends as clear',
      (t600['clear'], t600['enc']) == (1, 0) and p['calls'][0]['what'] == 'clear' and p['calls'][0]['live'] is False,
      p['calls'])
g.lc(0, lc(dst=600), where='embedded')
p = g.picture()
t600 = next(x for x in p['groups'] if x['tg'] == 600)
check('...the new call is filed, as encrypted, once an LC says which group it is for',
      [c['what'] for c in p['calls']] == ['enc', 'clear'] and (t600['clear'], t600['enc']) == (1, 1)
      and g.mask() == 0, p['calls'])

# a privacy header belongs to the call it came with
g, T = gate()
g.lc(0, lc(dst=9))
g.pi(0, pi())
T['t'] += 2.0                                   # its terminator is missed, and then somebody else is talking
g.lc(0, lc(dst=77), where='embedded')
check('a privacy header belongs to the call it came with: a DIFFERENT call on that slot is judged afresh',
      g.mask() == 1 and g.slots[0].tg == 77 and g.slots[0].state == D.CLEAR, g.slots[0].picture(T['t']))
g, T = gate()
g.lc(0, lc(fid=0x10, dst=9))
g.pi(0, pi())
check('a privacy header on a manufacturer-s call makes it an encrypted one, counted once',
      g.slots[0].state == D.ENC and [(c['what']) for c in g.picture()['calls']] == ['enc'], g.picture()['calls'])
g.lc(0, lc(fid=0x10, dst=9), where='embedded')
check('...and it stays encrypted when that LC comes round again',
      g.slots[0].state == D.ENC and len(g.picture()['calls']) == 1, g.slots[0].state)

g, T = gate()
for i in range(D.MAX_CALLS + 25):
    g.lc(0, lc(dst=1000 + i))
    g.term(0)
check('the calls list is bounded', len(g.picture()['calls']) == D.MAX_CALLS, len(g.picture()['calls']))
check('the picture is plain JSON', isinstance(json.dumps(g.picture()), str))

# ================================================================== no radio unit IDs, anywhere
g, T = gate()
g.lc(0, lc(dst=9, src=SRC))
g.lc(1, lc(dst=77, src=SRC, so=D.SO_PRIVACY))
g.pi(1, pi())
text = json.dumps(g.picture()) + repr(vars(g.slots[0])) + repr(vars(g.slots[1])) + repr(g.calls) + repr(g.tally)
check('the calling radio-s address is in none of what comes out',
      str(SRC) not in text and '%x' % SRC not in text.lower() and 'abcdef' not in text.lower(), text[:120])
check('...because it is never read: read_lc returns no source field', 'src' not in D.read_lc(lc()) and
      set(D.read_lc(lc())) == {'pf', 'flco', 'fid', 'so', 'dst'}, sorted(D.read_lc(lc())))
CALLED = 0x123456                                 # in a unit-to-unit call the address CALLED is a radio as well
g, T = gate()
g.lc(0, lc(flco=D.FLCO_UNIT, dst=CALLED, src=SRC))
g.lc(1, lc(flco=D.FLCO_UNIT, dst=CALLED, src=SRC, so=D.SO_PRIVACY), where='embedded')
g.pi(1, pi())
g.term(0)
g.lc(0, lc(flco=D.FLCO_UNIT, dst=CALLED + 1, src=SRC))
text = (json.dumps(g.picture()) + repr(vars(g.slots[0])) + repr(vars(g.slots[1])) + repr(g.calls) + repr(g.tally)).lower()
check('in a unit-to-unit call NEITHER radio-s address is in anything that comes out',
      not any(x in text for x in (str(CALLED), str(CALLED + 1), '123456', '123457', str(SRC), 'abcdef')), text[:160])
check('...the called address is not read for such a call', D.read_lc(lc(flco=D.FLCO_UNIT, dst=CALLED))['dst'] is None
      and D.read_lc(lc(dst=9))['dst'] == 9)
p_ = g.picture()
check('...and unit calls are counted together, clear and encrypted', [(x['tg'], x['clear'], x['enc']) for x in p_['groups']]
      == [(None, 2, 1)], p_['groups'])
src_code = open(os.path.join(SHARE, 'dmrgate.py'), encoding='utf-8').read()
code_only = src_code.split('"""', 2)[2]
check('...and no line of the code slices bytes 6 to 8 of the LC',
      'b[6' not in code_only and '[6:9]' not in code_only and "'src'" not in code_only)

# ================================================================== the property, against a dumb model
# The rule, restated without any of the gate's bookkeeping. For each slot remember four things: the last
# voice-call LC (was it standard and privacy-clear, and when), whether a privacy header has been seen since
# the call began, which call it is, and when ANYTHING was last heard from the slot. A bit may be set in the
# mask ONLY IF the last voice LC was clear, came within HOLD, and no privacy header stands against the call.
# A privacy header stops standing on exactly the five things the module's header lists. The gate may be
# stricter than this model (closed where the model would allow open); it must never be looser.
random.seed(20261203)
worst, opened, events = 0, 0, 0


def forget(m):
    m.update(alive=False, clear=False, pi_at=None, tg=None, kind=None)


for run in range(80):
    g, T = gate()
    model = [dict(alive=False, clear=False, pi_at=None, ok=0.0, tg=None, kind=None, heard=0.0) for _ in range(2)]
    ticking = run % 2 == 0                      # half the runs never call tick(): the answer must not depend on it
    for step in range(120):
        T['t'] += random.choice((0.03, 0.06, 0.36, 0.36, 1.0, 2.5, 4.0, 7.0))
        now = T['t']
        sl = random.randrange(2)
        for mm in model:                        # six seconds of nothing from a slot: whatever was there is over
            if mm['alive'] and now - mm['heard'] > D.FADE:
                forget(mm)
        m = model[sl]
        ev = random.choice(('hdr', 'emb', 'emb', 'emb', 'pi', 'term', 'timeout', 'other', 'tick', 'alias', 'alias'))
        events += 1
        if ev in ('hdr', 'emb'):
            fid = random.choice((0, 0, 0, 0, 0x10, 0x68))
            so = random.choice((0, 0, 0x20, 0x80, 0x40, 0x60, 0xC3))
            dst = random.choice((9, 9, 9, 77, 555))
            flco = random.choice((D.FLCO_GROUP, D.FLCO_GROUP, D.FLCO_UNIT))
            pf = random.choice((0, 0, 0, 0, 0, 0x80))
            kind = 'group' if flco == D.FLCO_GROUP else 'unit'
            known = dst if kind == 'group' else None    # a unit call has no address this is allowed to know
            another = m['kind'] is not None and (m['tg'], m['kind']) != (known, kind)
            if ev == 'hdr' or not m['alive'] or another:
                if m['pi_at'] is not None and now - m['pi_at'] > D.PI_NEAR:
                    m['pi_at'] = None           # that privacy header belonged to the call before this one
            m.update(alive=True, tg=known, kind=kind, heard=now,
                     clear=(fid == 0 and not pf and not (so & 0x40) and m['pi_at'] is None))
            if m['clear']:
                m['ok'] = now
            buf = lc(flco=flco, fid=fid, so=so, dst=dst)
            g.lc(sl, bytes([buf[0] | pf]) + buf[1:], where='header' if ev == 'hdr' else 'embedded')
        elif ev == 'pi':
            m.update(alive=True, clear=False, pi_at=now, heard=now)
            g.pi(sl, pi())
        elif ev == 'term':
            forget(m)
            g.term(sl)
        elif ev == 'timeout':
            for mm in model:
                forget(mm)
            g.timeout()
        elif ev == 'alias':
            if m['alive']:
                m['heard'] = now                # proof the transmission goes on; says nothing about clear
            g.lc(sl, lc(flco=random.choice((0x04, 0x05, 0x08)), fid=random.choice((0, 0, 0x10)),
                        so=random.choice((0, 0x40))), where='embedded')
        elif ev == 'other':
            g.other()
        if ticking:
            g.tick()
        mask = g.mask()
        for i in range(2):
            allowed = model[i]['alive'] and model[i]['clear'] and now - model[i]['ok'] <= D.HOLD
            opened += (mask >> i) & 1
            if (mask >> i) & 1 and not allowed:
                worst += 1
check('over %d random events the mask never opened a slot the rule does not allow' % events, worst == 0,
      '%d violations' % worst)
check('...and that was not because it never opened anything', opened > events // 20, '%d slot-openings seen' % opened)

# ================================================================== what the module says it is
check('it says the gate fails closed, and why it has to', 'FAIL-CLOSED, AND WHY IT HAS TO BE' in src_code)
check('...and what it cannot know: a radio that scrambles without saying so',
      'WITHOUT setting the privacy bit' in src_code and 'no key' in src_code)
check('...and that nothing here uses a key', 'shown, never used' in src_code.lower() or 'Shown on the screen; never used' in src_code)
check('...and where each fact came from', 'ETSI TS 102 361-2' in src_code and 'clause 7.2.1' in src_code
      and 'dmrgo' in src_code)
check('...and how the bit order was checked, including the part still worth doing by hand',
      'HOW THOSE FACTS WERE CHECKED' in src_code and 'open the PDF at clause 7.2.1' in src_code)
check('...and the measurement in OP25-s source that made the gate necessary',
      'crypt_behavior reaches only the two P25 framers' in src_code)
check('it imports nothing from OP25 or GNU Radio',
      not any(w in code_only for w in ('import gnuradio', 'op25', 'import gr', 'from gnuradio')),
      [w for w in ('import gnuradio', 'op25', 'import gr', 'from gnuradio') if w in code_only])

print('\n%d checks, %s' % (n, 'ALL PASS' if ok else 'SOMETHING FAILED'))
sys.exit(0 if ok else 1)
