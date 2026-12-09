# SPDX-License-Identifier: GPL-3.0-or-later
"""digi-tagbench off the kit: reading the room, spotting the flip, and refusing to claim more than it saw.

The tool itself transmits nothing and takes no radio, so what is worth testing hard is the ARITHMETIC and
the WORDS: that a flip is reported as a flip, that a separated tag across the street is not called "on the
bench", that the time limit really ends the watch, and - the one that matters most - that it never says it
has identified WHICH tag separated, because a near-owner advertisement carries nothing to identify.

The room is scripted rather than real: a list of state blocks, handed over one read at a time.
"""
import os
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the checkout this test is in
import importlib.machinery
import importlib.util
import sys

sys.path.insert(0, (REPO + '/share'))

_ld = importlib.machinery.SourceFileLoader('tb', (REPO + '/bin/digi-tagbench'))
_sp = importlib.util.spec_from_loader('tb', _ld)
tb = importlib.util.module_from_spec(_sp)
_sp.loader.exec_module(tb)

ok, n = True, 0


def check(name, cond, info=''):
    global ok, n
    n += 1
    ok = ok and bool(cond)
    print(('ok   ' if cond else 'FAIL ') + name + (' | ' + str(info) if info != '' else ''))


def dev(i, st='near-owner', sep=False, proto='find-my', r=-45, m=1.2, why='', n_=''):
    return {'id': i, 'key': i * 2, 'r': r, 'm': m, 'n': n_,
            'tag': {'st': st, 'sep': sep, 'proto': proto, 'why': why, 'maybe': ''}}


def room(*devs):
    return {'radar': {'on': True, 'devs': list(devs) + [{'id': 'lamp', 'r': -70, 'm': 6.0, 'n': 'Desk lamp'}]}}


# ---------------------------------------------------------------------------- reading the room
t = tb.trackers(room(dev('aaaa'), dev('bbbb', 'separated', True)))
check('only the trackers are read, not every device', sorted(t) == ['aaaa', 'bbbb'], sorted(t))
check('...and the states come straight off the advertisement',
      t['aaaa']['st'] == 'near-owner' and t['bbbb']['sep'] is True, t)
c = tb.counts(t)
check('the three numbers are the ones worth watching', c == {'all': 2, 'sep': 1, 'near': 1}, c)
check('an empty room is an empty room, not an error',
      tb.counts(tb.trackers({})) == {'all': 0, 'sep': 0, 'near': 0})
check('a tracker whose state it cannot tell is counted in neither column',
      tb.counts(tb.trackers(room(dev('cccc', 'unknown', None)))) == {'all': 1, 'sep': 0, 'near': 0})
check('the signal and the distance are carried through for the bench test',
      t['aaaa']['r'] == -45 and t['aaaa']['m'] == 1.2, t['aaaa'])

# ---------------------------------------------------------------------------- what changed
before = tb.trackers(room(dev('aaaa'), dev('bbbb')))
after = tb.trackers(room(dev('aaaa'), dev('bbbb', 'separated', True)))
lines = tb.changes(before, after)
check('a flip is reported as a flip, with both states',
      lines == ['bbbb CHANGED: near-owner -> separated'], lines)
lines = tb.changes(before, tb.trackers(room(dev('aaaa'), dev('bbbb'), dev('cccc'))))
check('a tracker that turns up is reported', len(lines) == 1 and lines[0].startswith('new: cccc'), lines)
lines = tb.changes(before, tb.trackers(room(dev('aaaa'))))
check('...and one that goes is reported too', len(lines) == 1 and lines[0].startswith('gone: bbbb'), lines)
check('nothing changing says nothing at all', tb.changes(before, before) == [])
# the flip is what you are waiting for, so it has to come first in the output
lines = tb.changes(before, tb.trackers(room(dev('aaaa'), dev('bbbb', 'separated', True), dev('cccc'))))
check('a flip is printed before a mere arrival', lines[0].startswith('bbbb CHANGED'), lines)

# ---------------------------------------------------------------------------- "on the bench"
r = tb.ready(tb.trackers(room(dev('aaaa', 'separated', True, r=-40),
                              dev('bbbb', 'separated', True, r=-55))))
check('the close separated tags come back strongest first', [x['id'] for x in r] == ['aaaa', 'bbbb'],
      [(x['id'], x['r']) for x in r])
check('a separated tag across the street is not "on the bench"',
      tb.ready(tb.trackers(room(dev('aaaa', 'separated', True, r=-95)))) == [], 'it counted a far one')
check('...and the line is where the argument says it is', tb.NEAR_DBM == -70, tb.NEAR_DBM)
check('a close tag WITH its owner is not on the bench either, because it has not separated',
      tb.ready(tb.trackers(room(dev('aaaa', 'near-owner', False, r=-40)))) == [])
check('a tag with no signal reading is not guessed at',
      tb.ready(tb.trackers(room(dev('aaaa', 'separated', True, r=None)))) == [])
check('an AirTag the kit cannot WRITE to is still watched, because this only reads',
      len(tb.ready(tb.trackers(room(dev('aaaa', 'separated', True, r=-40,
                                        why='the write is not published'))))) == 1)

# ---------------------------------------------------------------------------- the watch itself
def scripted(rooms):
    """A room that changes between reads, and a count of how many reads were taken."""
    box = {'i': 0}

    def read():
        i = min(box['i'], len(rooms) - 1)
        box['i'] += 1
        return rooms[i]
    return read, box


said = []
read, box = scripted([room(dev('aaaa')), room(dev('aaaa')),
                      room(dev('aaaa', 'separated', True, r=-42))])
res = tb.watch(read, mins=10, every=0, say=said.append, sleep=lambda s: None)
check('the watch ends the moment a close separated tag appears', res['found'] is True, res)
check('...naming it, with its signal', any('aaaa' in x and '-42 dBm' in x for x in said),
      [x for x in said if 'aaaa' in x][:3])
check('...and it stopped reading rather than carrying on', box['i'] == 3, box['i'])
check('...having reported the flip on the way', any('CHANGED: near-owner -> separated' in x for x in said),
      [x for x in said if 'CHANGED' in x])
# THE CLAIM IT MUST NOT MAKE: that it knows which tag that was.
joined = '\n'.join(said)
check('it does NOT claim to have identified which tag separated',
      'YOUR call' in joined and 'not an identification of the tag' in joined, joined[-300:])
check('...and says why: a near-owner advertisement carries no identifier',
      'carries no identifier' in joined, joined[-300:])
# The first version of this advice said "digi-radio stop", which on the kit closes the radio window
# altogether. What actually frees the radio is moving off the Radar screen.
check('...and it points at the tool that takes the radio',
      'digi-tagprobe look' in joined and 'digi-tagprobe shot' in joined, joined[-300:])
check('...telling you to move OFF the Radar screen, which is what frees the radio',
      'Move the kit OFF the Radar screen' in joined and '15 seconds' in joined, joined[-300:])
check('...and warning against the command that closes the window instead',
      'Do NOT' in joined and 'closes the radio window' in joined, joined[-300:])
check('...and says that one reads only', 'nothing is written' in joined.lower(), joined[-200:])

said = []
read, _ = scripted([room(dev('aaaa'))])
res = tb.watch(read, mins=0, every=0, say=said.append, sleep=lambda s: None)
check('the time limit really ends the watch', res['found'] is False, res)
check('...and says what to do about it rather than just stopping',
      any('another half hour' in x for x in said), said[-4:])
check('...and that the tag decides when it switches, not us',
      any('The tag decides when to switch' in x for x in said), said[-4:])
check('...and names the thing that actually goes wrong: one device left on',
      any('a laptop asleep but not off' in x for x in said), said[-4:])

# a far-away separated tag does not end the watch: that is somebody else's lost property
said = []
read, box = scripted([room(dev('zzzz', 'separated', True, r=-98))])
res = tb.watch(read, mins=0, every=0, say=said.append, sleep=lambda s: None)
check('a separated tag too far to be on the bench does not end the watch', res['found'] is False, res)

# an API that is not answering must not kill the watch, and must say so
said = []
calls = {'n': 0}


def flaky():
    calls['n'] += 1
    if calls['n'] == 1:
        raise tb.Refused('the radar-s API did not answer (test)')
    return room(dev('aaaa', 'separated', True, r=-40))


res = tb.watch(flaky, mins=10, every=0, say=said.append, sleep=lambda s: None)
check('a read that fails is reported and the watch carries on', res['found'] is True and calls['n'] == 2,
      (res['found'], calls['n']))
check('...with the failure on the screen rather than swallowed',
      any(x.startswith('! ') and 'did not answer' in x for x in said), said[:2])

# ---------------------------------------------------------------------------- what the tool says it is
src = open((REPO + '/bin/digi-tagbench'), encoding='utf-8').read()
check('it records who asked for it and why',
      'test without needing to\nleave the house' in src or 'leave the house' in src)
check('...and the indoor method, which is the whole point',
      'Bluetooth OFF on every device signed into the same account' in src)
check('...including that other people-s phones do not count',
      'OTHER PEOPLE’S phones' in src or "OTHER PEOPLE'S phones" in src)
check('...and the 30-minute threshold with its citation', '30 minutes' in src and 's3.4.4' in src)
check('it says it takes no radio, which is why it can run while the kit is in use',
      'IT TOUCHES NO RADIO AT ALL' in src and "reads the radar's own API over the loopback" in src)
check('...and that digi-tagprobe is the opposite', 'digi-tagprobe is the opposite' in src)
check('it records the limit honestly: one named tag cannot be followed across the flip',
      'cannot follow ONE NAMED TAG' in src and 're-randomises its address every 15 minutes' in src)
check('...and that the near-owner form carries nothing to identify',
      'carries no identifier whatsoever' in src)
check('it says things as they happen rather than at the end',
      'print(line, flush=True)' in src, 'the output is not flushed')
check('...and nothing in it uses a bare print, which would buffer when redirected',
      len([l for l in src.splitlines() if l.strip().startswith('print(') and 'flush' not in l
           and 'stderr' not in l]) == 0,
      [l.strip()[:48] for l in src.splitlines() if l.strip().startswith('print(')
       and 'flush' not in l and 'stderr' not in l])
check('nothing in it writes, connects or transmits',
      not any(w in src for w in ('try_opcodes', 'OP_SOUND_START', 'gatt.write', 'DbusGatt')),
      [w for w in ('try_opcodes', 'OP_SOUND_START', 'gatt.write', 'DbusGatt') if w in src])
check('...and it only ever GETs', 'urlopen' in src and 'data=' not in src)

print('\n%d checks, %s' % (n, 'ALL PASS' if ok else 'SOMETHING FAILED'))
sys.exit(0 if ok else 1)
