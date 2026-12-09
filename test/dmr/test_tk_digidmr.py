# SPDX-License-Identifier: GPL-3.0-or-later
"""tk_digidmr off the kit: the adapter that sits inside OP25, driven here by a stand-in for OP25.

dmrgate's own tests cover the rule. These cover the part that turns the rule into something that actually
happens inside somebody else's program: that OP25 is told "closed" before it has framed anything, that each
of OP25's message layouts is read the way OP25 builds it, that NOTHING raised in here can leave a slot open,
and that the adapter never sends OP25 any command but the slot mask - no key, ever.

The stand-in records every command it is sent. OP25 itself is run against this file in run_op25.sh.
"""
import os
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the checkout this test is in
import json
import os
import sys
import tempfile
import threading
import time

DV = os.environ.get('DIGI_DV', (REPO + '/share/dv'))            # mutate_tk.py points this at a broken copy
sys.path.insert(0, DV)
import dmrgate as D                                                       # noqa: E402
import tk_digidmr as T                                                    # noqa: E402

ok, n = True, 0
SRC = 0xABCDEF


def check(name, cond, info=''):
    global ok, n
    n += 1
    ok = ok and bool(cond)
    print(('ok   ' if cond else 'FAIL ') + name + (' | ' + str(info) if info != '' else ''))


class Msg(object):
    """A message as OP25's queue hands it over: a packed type, arg1, and a body."""

    def __init__(self, proto, mtype, rx, slot, body=b'', as_str=False, bad=False):
        self._t = ((proto & 0xFFFF) << 16) | (mtype & 0xFFFF)
        self._a, self._b, self._s, self._bad = (rx << 1) + slot, bytes(body), as_str, bad

    def type(self):
        return self._t

    def arg1(self):
        return self._a

    def arg2(self):
        return 0

    def to_string(self):
        if self._bad:
            raise RuntimeError('the body could not be read')
        return self._b.decode('latin-1') if self._s else self._b


def lc9(flco=0, fid=0, so=0, dst=9, src=SRC):
    return bytes([flco & 0x3F, fid, so]) + dst.to_bytes(3, 'big') + src.to_bytes(3, 'big')


def vlc(rx=0, slot=0, cc=5, **kw):                 # voice LC header as OP25 sends it: 9 + 3 of parity + colour code
    return Msg(1, T.M_SLOT_VLC, rx, slot, lc9(**kw) + b'\xAA\xBB\xCC' + bytes([cc]))


def tlc(rx=0, slot=0, cc=5, **kw):
    return Msg(1, T.M_SLOT_TLC, rx, slot, lc9(**kw) + b'\xAA\xBB\xCC' + bytes([cc]))


def elc(rx=0, slot=0, cc=5, **kw):                 # embedded LC as OP25 sends it: 9 + colour code
    return Msg(1, T.M_SLOT_ELC, rx, slot, lc9(**kw) + bytes([cc]))


def pim(rx=0, slot=0, alg=0x21, key=0x05):
    return Msg(1, T.M_SLOT_PI, rx, slot, bytes([alg, 0x10, key, 1, 2, 3, 4, 0, 0, 9]))


class Rig(object):
    """A made-up OP25 around the adapter: a clock that only moves when told, and a record of every command."""

    def __init__(self, receivers=1, state=True, fail=None):
        self.t, self.sent, self.fail, self.aborted = 1000.0, [], fail, []
        self.dir = tempfile.mkdtemp(prefix='dv-')
        self.path = os.path.join(self.dir, 'dv.json') if state else ''
        self.wantf = os.path.join(self.dir, 'dv.want')
        self.ctl = T.rx_ctl(debug=0, frequency_set=self.never, nbfm_ctrl=self.never, fa_ctrl=self.fa, chans=[],
                            clock=lambda: self.t, state_path=self.path, want_path=self.wantf, timer=False,
                            abort=self.aborted.append)
        for i in range(receivers):
            self.ctl.add_receiver(i, config={'name': 'chan %d' % i}, meta_q=None, freq=453212500 + i)
        self.ctl.post_init()

    def never(self, *a, **k):
        raise AssertionError('the adapter retuned or touched the analogue path: it must do neither')

    def fa(self, params):
        self.sent.append(dict(params))
        if self.fail and self.fail(params, len(self.sent)):
            raise OSError('OP25 refused the command')

    def mask(self, rx=0):
        m = [p['slotid'] for p in self.sent if p['tuner'] == rx]
        return m[-1] if m else None

    def state(self):
        self.t += T.PERIOD                       # the file is written at most once a period, by the timer:
        self.ctl._run_once()                     # so let one period pass, as it would, before reading it
        return json.load(open(self.path, encoding='utf-8'))

    def want(self, text):
        """The screen's choice of timeslot, written the way the screen's server writes it."""
        with open(self.wantf, 'w') as f:
            f.write(text)
        os.utime(self.wantf, ns=(int(self.t * 1e9), int(self.t * 1e9) + len(self.sent) + 1))   # a new mtime each time
        self.t += T.PERIOD
        self.ctl._run_once()

    def go(self, *msgs, dt=0.06):
        for m in msgs:
            self.t += dt
            self.ctl.process_qmsg(m)


# ================================================================== OP25's packed message type
check('a DMR voice header unpacks as protocol 1, type 3', T.unpack((1 << 16) | 3) == (1, 3))
check('the type is SIGNED: 0xFFFF is -1, the lost-sync message', T.unpack((1 << 16) | 0xFFFF) == (1, -1))
check('...whichever protocol sent it', T.unpack(0xFFFF) == (0, -1) and T.unpack((2 << 16) | 0xFFFF) == (2, -1))
check('...and -4 (P25 sync established) is not mistaken for it', T.unpack(0xFFFC) == (0, -4))
check('a body handed over as text is read as the same bytes', T.as_bytes('\x00\x10\xff') == b'\x00\x10\xff'
      and T.as_bytes(b'\x01') == b'\x01' and T.as_bytes(None) == b'')

# ================================================================== closed before anything is framed
r = Rig(receivers=2)
check('each receiver is told "both slots closed" as it is added, before OP25 has framed anything',
      [(p['tuner'], p['cmd'], p['slotid']) for p in r.sent[:2]] == [(0, 'set_slotid', 0), (1, 'set_slotid', 0)], r.sent[:2])
check('...and again once everything is built', [(p['tuner'], p['slotid']) for p in r.sent[2:4]] == [(0, 0), (1, 0)], r.sent)
check('the state file is there from the start, with both receivers and no open slot',
      [x['mask'] for x in r.state()['rx']] == [0, 0] and [x['name'] for x in r.state()['rx']] == ['chan 0', 'chan 1'],
      r.state())
check('multi_rx.py finds the receivers it expects to set attributes on',
      all(hasattr(r.ctl.receivers[0], a) for a in ('current_chan', 'current_state', 'current_type', 'tune_time')))
check('the methods OP25-s page would call exist and return JSON', all(isinstance(json.loads(f()), dict) for f in
      (r.ctl.to_json, r.ctl.get_call_log, r.ctl.get_chan_status)) and r.ctl.ui_command('x', 0, 0) is None
      and r.ctl.dump_tgids() is None and r.ctl.set_debug(3) is None)

# ================================================================== each of OP25's layouts
r = Rig()
r.go(vlc(slot=0, dst=9001, cc=5))
check('a clear voice header opens its slot: OP25 is sent mask 1', r.mask() == 1, r.sent[-1])
check('...the colour code is read from byte 12 of a voice header', r.state()['rx'][0]['cc'] == 5, r.state()['rx'][0]['cc'])
r.go(elc(slot=1, dst=9002, cc=7, so=D.SO_PRIVACY))
check('an embedded LC with the privacy bit leaves its slot closed', r.mask() == 1, r.sent[-1])
check('...the colour code is read from byte 9 of an EMBEDDED LC (a different place)', r.state()['rx'][0]['cc'] == 7,
      r.state()['rx'][0]['cc'])
st = r.state()['rx'][0]
check('...and the screen-s file says which slot is which, and why',
      [s['state'] for s in st['slots']] == ['clear', 'encrypted'] and [s['tg'] for s in st['slots']] == [9001, 9002]
      and 'privacy bit' in st['slots'][1]['why'], st['slots'])
r.go(elc(slot=1, dst=9002))
check('a second clear slot does NOT cut in: the one being heard stays, mask 1',
      r.mask() == 1 and r.ctl.gates[0].mask() == 3, (r.mask(), r.ctl.gates[0].mask()))
r.go(tlc(slot=0, dst=9001))
check('the terminator closes its slot, and the other clear one gets its turn: mask 2', r.mask() == 2, r.sent[-1])
r.go(pim(slot=1))
check('a privacy header closes a slot that was open: mask 0', r.mask() == 0, r.sent[-1])
check('...with its algorithm and key numbers shown', (r.state()['rx'][0]['slots'][1]['alg'], r.state()['rx'][0]['slots'][1]['key'])
      == (0x21, 0x05), r.state()['rx'][0]['slots'][1])
r = Rig()
r.go(pim(slot=0))
r.t += 2.0
r.go(elc(slot=0))
check('an embedded LC is handed on AS embedded: it does not start a new call, so the privacy header still stands',
      r.mask() == 0, r.sent[-1])
r = Rig()
r.go(pim(slot=0))
r.t += 5.0
r.go(vlc(slot=0))
check('a voice header is handed on AS a header: it does start one, so a privacy header from 5 s ago is not its own',
      r.mask() == 1, r.sent[-1])
r = Rig()
r.go(vlc(slot=0), elc(slot=1))
r.go(Msg(0, -1, 0, 0))                                 # OP25 sends "lost sync" as protocol P25 when nothing is locked
check('lost sync closes everything, whichever protocol-s timer said so', r.mask() == 0, r.sent[-1])
r.go(vlc(slot=0), Msg(1, -1, 0, 0))
check('...and as protocol DMR', r.mask() == 0, r.sent[-1])
r = Rig()
r.go(vlc(slot=0))
r.go(Msg(1, 5, 0, 0, b'\x00' * 12), Msg(1, 0, 0, 1, b'\x00' * 4), Msg(1, 8, 0, 0, b''), Msg(1, 9, 0, 1, b''))
check('control blocks and short LCs change nothing', r.mask() == 1, r.sent[-1])
r.go(Msg(0, 7, 0, 0, b'\x00' * 20), Msg(0, 5, 0, 1, b'\x00' * 30), Msg(2, 0, 0, 0, b'\x01\x02'), Msg(0, -4, 0, 0))
check('messages of other protocols (P25, Smartnet) on the channel change nothing and raise nothing',
      r.mask() == 1 and r.ctl.errors == 0, (r.mask(), r.ctl.errors))
r.go(elc(rx=3, slot=0), vlc(rx=7, slot=1))
check('a message for a receiver that does not exist is ignored', r.mask() == 1 and r.ctl.errors == 0)
r = Rig()
check('the file does not claim P25 was heard when it was not', r.state()['p25'] is False)
r.go(Msg(0, -1, 0, 0), Msg(0, -4, 0, 0))
check('...and "lost sync" and "sync found", which OP25 also files under P25, are not P25 being heard', r.state()['p25'] is False)
r.go(Msg(0, 5, 0, 0, b'\x00' * 20))
check('a P25 voice frame on the channel is mentioned in the file (the mask is not for P25: OP25 skips its encrypted calls itself)',
      r.state()['p25'] is True and r.mask() == 0, (r.state()['p25'], r.mask()))
r.t += 6
check('...for a few seconds only', r.state()['p25'] is False)
r = Rig()
r.go(Msg(1, T.M_SLOT_VLC, 0, 0, lc9() + b'\x00\x00\x00\x05', as_str=True))
check('a body that arrives as text rather than bytes is read the same', r.mask() == 1, r.sent[-1])
r = Rig(receivers=2)
r.go(vlc(rx=1, slot=1))
check('two receivers keep their own slots: only receiver 1, slot 2 opens', (r.mask(0), r.mask(1)) == (0, 2), (r.mask(0), r.mask(1)))

# ================================================================== one slot at a time
table = [(may, voiced, want, T.pick(may, voiced, want)) for may in range(4) for voiced in (None, 0, 1, 2, 3)
         for want in (0, 1, 2)]
check('the slot picked is always one the gate allows', all(got & ~may == 0 for may, _, _, got in table),
      [x for x in table if x[3] & ~x[0]])
check('...and never both', all(got in (0, 1, 2) for _, _, _, got in table), [x for x in table if x[3] not in (0, 1, 2)])
check('...and never none when the gate allows one and the screen has not narrowed it',
      all(got != 0 for may, _, want, got in table if may and want == 0), [x for x in table if x[0] and not x[2] and not x[3]])
check('the conversation being heard is kept while it is still allowed',
      all(got == voiced for may, voiced, want, got in table if want == 0 and voiced in (1, 2) and may & voiced),
      [x for x in table if x[2] == 0 and x[1] in (1, 2) and x[0] & x[1] and x[3] != x[1]])
check('"slot 1 only" and "slot 2 only" give that slot when the gate allows it and NOTHING when it does not',
      all(got == (may & want) for may, _, want, got in table if want), [x for x in table if x[2] and x[3] != (x[0] & x[2])])
r = Rig()
r.go(elc(slot=1), vlc(slot=0))
check('whichever slot was heard first is the one kept: slot 2 here', r.mask() == 2 and r.ctl.gates[0].mask() == 3,
      (r.mask(), r.ctl.gates[0].mask()))
r.want('1')
check('the screen asks for slot 1 only: OP25 is switched to it', r.mask() == 1 and r.state()['rx'][0]['want'] == 1, r.sent[-1])
r.go(tlc(slot=0))
check('...and when slot 1 goes quiet, slot 2 is NOT voiced instead: "only" means only', r.mask() == 0, r.sent[-1])
r.want('2')
check('asking for slot 2 only switches again', r.mask() == 2, r.sent[-1])
r.go(elc(slot=1, so=D.SO_PRIVACY))
check('...and the choice cannot open a slot the gate has closed', r.mask() == 0, r.sent[-1])
r.go(vlc(slot=0))
check('...nor does it fall back to the other slot', r.mask() == 0, r.sent[-1])
r.want('0')
check('"either" again: the clear slot is heard', r.mask() == 1, r.sent[-1])
for junk in ('3', '12', 'x', '', '2 ; rm -rf /', '\x00\xff'):
    r.want(junk)
    ok_junk = r.ctl.want == 0 and r.mask() == 1 and r.ctl.errors == 0
    check('a choice file holding %r means "either", and raises nothing' % junk[:8], ok_junk, (r.ctl.want, r.mask()))
r.want('2\n')
check('a trailing newline is fine', r.ctl.want == 2 and r.mask() == 0, (r.ctl.want, r.mask()))
os.unlink(r.wantf)
r.t += T.PERIOD
r.ctl._run_once()
check('with the file gone it is "either" again', r.ctl.want == 0 and r.mask() == 1, (r.ctl.want, r.mask()))

# ================================================================== time, with no message to prompt it
r = Rig()
r.go(vlc(slot=0))
r.t += D.HOLD + 0.5                                    # the call just stops being heard; OP25 says nothing
r.ctl._apply(r.t)                                      # what the timer does five times a second
check('an open slot closes when nothing re-confirms it, WITHOUT any message arriving', r.mask() == 0, r.sent[-1])
check('...and the file says it is waiting', r.state()['rx'][0]['slots'][0]['state'] == 'waiting', r.state()['rx'][0]['slots'][0])
r = Rig()
r.go(vlc(slot=0))
before = len(r.sent)
r.t += T.BEAT + 0.1
r.ctl._apply(r.t)
check('the mask is said again once a second even when it has not changed', len(r.sent) == before + 1 and r.mask() == 1,
      r.sent[before:])
r.ctl._apply(r.t + 0.05)
check('...and not more often than that', len(r.sent) == before + 1, len(r.sent) - before)

# the real timer thread, on the real clock
sent, lock = [], threading.Lock()
ctl = T.rx_ctl(fa_ctrl=lambda p: sent.append((time.time(), p['slotid'])), state_path='', timer=True)
ctl.add_receiver(0, config={'name': 'live'}, freq=1)
ctl.post_init()
ctl.gates[0].hold = 0.4
ctl.process_qmsg(vlc(slot=0))
opened = time.time()
time.sleep(1.3)
ctl.stop.set()
closes = [t for t, m in sent if m == 0 and t > opened]
check('the timer thread closes a slot by itself on the real clock', bool(closes) and 0.3 < closes[0] - opened < 1.0,
      round(closes[0] - opened, 2) if closes else sent)
check('...and is a daemon thread, so it cannot keep OP25 from exiting', ctl.thread.daemon is True)

# ================================================================== nothing raised in here leaves a slot open
r = Rig()
r.go(vlc(slot=0), elc(slot=1))
check('(both slots clear, one being heard, before the fault)', r.mask() == 1 and r.ctl.gates[0].mask() == 3)
raised = None
try:
    r.go(Msg(1, T.M_SLOT_ELC, 0, 0, bad=True))         # OP25 hands over something that cannot be read
except Exception as e:                                 # noqa: BLE001
    raised = e
check('a message that cannot be read raises NOTHING back into OP25-s thread', raised is None, raised)
check('...and closes both slots at once', r.mask() == 0, r.sent[-1])
check('...the gate is thrown away for a fresh one', all(s.state == D.IDLE for s in r.ctl.gates[0].slots))
check('...and the screen-s file says what happened', r.state()['errors'] == 1 and 'could not be read' in r.state()['error'],
      r.state()['error'])
check('...without stopping OP25: the mask could still be set', r.aborted == [], r.aborted)
r.go(vlc(slot=1))
check('...and the next good call is heard normally', r.mask() == 2 and r.ctl.errors == 1, r.sent[-1])


class Boom(object):
    def lc(self, *a, **k):
        raise ValueError('a bug in the gate')

    pi = term = other = timeout = lc

    def mask(self, now=None):
        raise ValueError('a bug in the gate')


r = Rig()
r.go(vlc(slot=0))
r.ctl.gates[0] = Boom()
r.go(elc(slot=0))
check('a bug in the gate itself closes the slots too', r.mask() == 0 and r.ctl.errors == 1 and r.aborted == [],
      (r.mask(), r.ctl.errors))
r = Rig()
r.go(vlc(slot=0))
r.ctl.gates[0] = Boom()
r.t += 0.3
r.ctl._run_once()
check('...and so does one that shows up in the timer rather than in a message', r.mask() == 0 and r.ctl.errors == 1,
      (r.mask(), r.ctl.errors))

# ================================================================== the mask cannot be set
r = Rig(fail=lambda p, i: i > 2 and p['slotid'] != 0)  # OP25 starts refusing to OPEN: the close in _trip works
r.go(vlc(slot=0))
check('if OP25 refuses a command, both slots are closed and nothing is raised', r.mask() == 0 and r.ctl.errors == 1
      and r.aborted == [], (r.sent[-2:], r.aborted))
r = Rig(fail=lambda p, i: i > 2)                       # OP25 refuses everything from now on, closes included
r.go(vlc(slot=0))
check('if even "closed" cannot be set, OP25 is stopped: no mask, no sound', r.aborted == [T.EXIT_NO_MASK], r.aborted)
check('...and the file says so, marked dead', r.state()['dead'] is True and 'cannot be set' in r.state()['error'], r.state())
boom = None
try:
    Rig(fail=lambda p, i: True)                        # refused from the very first command
except OSError as e:
    boom = e
check('if the very first "closed" is refused, the adapter does not come up at all - so neither does OP25',
      isinstance(boom, OSError), boom)

# ================================================================== the file
r = Rig()
seen = []
for m in (vlc(slot=0, dst=9001, src=SRC), elc(slot=1, dst=9002, src=SRC, so=D.SO_PRIVACY), elc(slot=0, dst=9001, src=SRC),
          tlc(slot=0, dst=9001, src=SRC), vlc(slot=0, dst=9001, src=SRC, fid=0x10), pim(slot=1)):
    r.go(m)
    r.state()                                          # (lets the file catch up with this very message)
    text = open(r.path, encoding='utf-8').read().lower()
    seen.append(str(SRC) in text or 'abcdef' in text or '%d' % (SRC >> 8) in text)
check('the calling radio-s address is nowhere in the file - looked for after EVERY kind of message that carries it',
      seen == [False] * 6, seen)
r = Rig()
r.go(vlc(slot=0, dst=9001, src=SRC), elc(slot=1, dst=9002, src=SRC, so=D.SO_PRIVACY), pim(slot=1))
check('the file names the frequency, the receiver and when it was written',
      r.state()['rx'][0]['freq'] == 453212500 and r.state()['rx'][0]['n'] == 0 and abs(r.state()['t'] - r.t) < 1, r.state())
check('...and what OP25 was last told, so the screen can show the mask that is really set',
      r.state()['rx'][0]['sent'] == r.mask() == 1, (r.state()['rx'][0]['sent'], r.mask()))
check('it is written whole or not at all: no half-written file is left beside it',
      os.listdir(r.dir) == ['dv.json'], os.listdir(r.dir))
r = Rig()
r.ctl.state_path = os.path.join(r.dir, 'no-such-folder', 'dv.json')
r.go(vlc(slot=0))
r.t += T.PERIOD
r.ctl._run_once()
check('a file that cannot be written costs the screen its picture and the gate NOTHING',
      r.mask() == 1 and r.ctl.errors == 0 and r.aborted == [] and r.ctl.unwritable is True, (r.mask(), r.ctl.errors))
r = Rig(state=False)
r.go(vlc(slot=0))
check('with no file asked for, none is written and nothing changes', r.mask() == 1 and os.listdir(r.dir) == [])

# ================================================================== never a key, never a retune
every = []
for make in (lambda: Rig(), lambda: Rig(receivers=2)):
    r = make()
    r.go(vlc(slot=0), pim(slot=0), elc(slot=1, so=D.SO_PRIVACY), elc(slot=1), tlc(slot=1), Msg(0, -1, 0, 0),
         vlc(slot=1, fid=0x10), Msg(1, T.M_SLOT_ELC, 0, 0, bad=True), vlc(slot=0))
    r.t += 10
    r.ctl._apply(r.t)
    every += r.sent
check('across everything above, the ONLY command OP25 was ever sent is the slot mask',
      {p['cmd'] for p in every} == {'set_slotid'} and all(set(p) == {'tuner', 'cmd', 'slotid'} for p in every),
      sorted({p['cmd'] for p in every}))
check('...and only ever 0, 1 or 2: never both slots at once, never 4 (which would stop OP25 framing at all)',
      {p['slotid'] for p in every} <= {0, 1, 2} and {1, 2} <= {p['slotid'] for p in every},
      sorted({p['slotid'] for p in every}))
src = open(os.path.join(DV, 'tk_digidmr.py'), encoding='utf-8').read()
code = src.split('"""', 2)[2]
check('no line of the adapter-s code names a key command or a key setting',
      not any(w in code for w in ('slotkey', 'crypt_key', 'bp_key', 'crypt_keys', 'set_xormask', 'crypt_reset')),
      [w for w in ('slotkey', 'crypt_key', 'bp_key', 'crypt_keys', 'set_xormask', 'crypt_reset') if w in code])
check('...nor retunes: frequency_set and nbfm_ctrl are taken and never called',
      'frequency_set(' not in code and 'nbfm_ctrl(' not in code and 'self.frequency_set' not in code)
check('it says how it fails, how fast a close bites, and what it never does',
      'HOW IT FAILS' in src and '0.36 s' in src and 'It sets no key, of any kind, ever' in src)
check('...what OP25 hands over, layout by layout', '13 bytes' in src and '10 bytes' in src and '_CRC_CHECK_ is 0' in src)
check('...and under which licence it is offered, and why', 'GNU General Public License version 3 or later' in src
      and 'loaded into OP25' in src)
check('it imports nothing from OP25 or GNU Radio either: OP25 imports IT',
      not any(w in code for w in ('import gnuradio', 'from gnuradio', 'import op25', 'tk_trbo', 'tk_p25')))

print('\n%d checks, %s' % (n, 'ALL PASS' if ok else 'SOMETHING FAILED'))
sys.exit(0 if ok else 1)
