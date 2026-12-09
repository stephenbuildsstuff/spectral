# SPDX-License-Identifier: GPL-3.0-or-later
"""ookbrute off the kit: the sums, the cap, one-press-one-run, stop, and what actually goes to the radio.

There is no transmit-capable radio here or on the kit, so the radio is a stand-in that keeps every sample it
is handed. Those samples are then given to rtl_433 - the same program the Remotes screen reads real remotes
with - and what it reads back has to be exactly the codes the plan said, in order, each the number of times
the plan said. That is the check that a run sends what the screen says it sends.

The rest is refusals, because for this tool the refusals are the design: nothing before the sums, nothing
wider than twelve bits, nothing rolling, nothing after stop, never two runs for one press.
"""
import os
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the checkout this test is in
import sys
sys.path.insert(0, os.path.join(REPO, 'test'))
import needs  # noqa: E402
needs.tool('rtl_433', 'what a run sends is read back by rtl_433')
import json
import os
import sys
import tempfile
import types

SHARE = os.environ.get('DIGI_SHARE', (REPO + '/share'))
sys.path.insert(0, SHARE)
AUDIT = os.path.join(tempfile.mkdtemp(prefix='brute-'), 'tx-audit.log')
os.environ['DIGI_TX_AUDIT'] = AUDIT

# ---- a stand-in radio, in place of SoapySDR: one transmit channel, and it keeps what it is given
RADIO = {'on': True, 'got': [], 'settings': {}, 'opens': 0, 'closed': 0, 'each': None}
fake = types.ModuleType('SoapySDR')
fake.SOAPY_SDR_TX, fake.SOAPY_SDR_CF32 = 0, 'CF32'


class Device(object):
    @staticmethod
    def enumerate():
        return [{'driver': 'stand-in', 'label': 'stand-in radio'}] if RADIO['on'] else []

    def __init__(self, kw):
        pass

    def getNumChannels(self, d):
        return 1

    def setSampleRate(self, d, ch, v):
        RADIO['settings']['rate'] = v

    def setFrequency(self, d, ch, v):
        RADIO['settings']['hz'] = v

    def setGain(self, d, ch, v):
        RADIO['settings']['gain'] = v

    def setupStream(self, d, fmt, chans):
        RADIO['opens'] += 1
        return 'st'

    def activateStream(self, st):
        pass

    def writeStream(self, st, bufs, n, timeoutUs=0):
        RADIO['got'].append(bufs[0][:n].copy())
        if RADIO['each']:
            RADIO['each'](len(RADIO['got']))
        return types.SimpleNamespace(ret=n)

    def deactivateStream(self, st):
        pass

    def closeStream(self, st):
        RADIO['closed'] += 1


fake.Device = Device
sys.modules['SoapySDR'] = fake

import numpy as np                                                        # noqa: E402
import families                                                           # noqa: E402
import ookbrute as B                                                      # noqa: E402
import txcheck                                                            # noqa: E402
import txlib                                                              # noqa: E402

ok, n = True, 0


def check(name, cond, info=''):
    global ok, n
    n += 1
    ok = ok and bool(cond)
    print(('ok   ' if cond else 'FAIL ') + name + (' | ' + str(info) if info != '' else ''))


def refused(fn, *a, **k):
    try:
        fn(*a, **k)
    except (B.Refused, families.Unknown) as e:
        return str(e)
    return None


def sent():
    x = np.concatenate(RADIO['got']) if RADIO['got'] else np.zeros(0, dtype=np.complex64)
    RADIO['got'] = []
    return x


def log_lines():
    try:
        return [json.loads(ln) for ln in open(AUDIT)]
    except OSError:
        return []


T = [5000.0]
MHZ = 433.92
U = 350                                    # a unit inside the range real x1527 remotes use (rtl_433: 316 to 568)
DATA = '1010'                              # PT2262 data pins held still while the address is swept
BASE_PT = families.pin_bits('0' * 8 + DATA)
ID = 0x5A3C9


def pt_tristate(v, data=DATA):
    """What rtl_433's Generic-Remote prints as 'tristate' for PT2262 address value v (pins A0..A7 = v's bits)."""
    return format(v, '08b') + data


def named(x, decoders, rate=B.RATE):
    """rtl_433's own NAMED decoders, only the ones asked for, on samples the stand-in radio was given."""
    import shutil
    import subprocess
    d = tempfile.mkdtemp(prefix='brute-named-')
    try:
        nm = 'run_%gM_%gk.cu8' % (MHZ, rate / 1000.0)
        txcheck.iq_to_cu8(x).tofile(os.path.join(d, nm))
        cmd = [txcheck.RTL433, '-r', nm]
        for k in decoders:
            cmd += ['-R', str(k)]
        out = subprocess.run(cmd + ['-F', 'json'], capture_output=True, text=True, timeout=120, cwd=d).stdout
        return [json.loads(ln) for ln in out.splitlines() if ln.startswith('{')]
    finally:
        shutil.rmtree(d, ignore_errors=True)


GENERIC = 30                               # rtl_433's SC226x/EV1527 decoder: 16-bit house code, 8-bit command

# ================================================================== the sums
p = B.plan('pt2262', base=BASE_PT, field='address', unit_us=U, mhz=MHZ)
check('a PT2262 address is 8 pins, each 0 or 1: 256 settings', (p['width'], p['codes'], p['kind']) == (8, 256, 'pins'),
      (p['width'], p['codes'], p['kind']))
one = txlib.frame_us(B._frame('pt2262', B.code_bits(p, 0), p['flex']), p['flex'])
check('each value takes (frames per code) times one measured frame', abs(p['code_ms'][0] - one * B.PER_CODE / 1e3) < 0.11
      and p['code_ms'][0] == p['code_ms'][1], (p['code_ms'], one * B.PER_CODE / 1e3))
check('...one x1527 word being 24 bits of 4 units, then the closing pulse and 31 units of silence: 128 units',
      one == 128 * U, (one, 128 * U))
check('the total is the values times that', abs(p['total_s'] - 256 * one * B.PER_CODE / 1e6) < 0.06, p['total_s'])
check('the runs are whole values, end to end, covering every value once',
      p['runs'][0][0] == 0 and p['runs'][-1][1] == 256 and all(p['runs'][i][1] == p['runs'][i + 1][0] for i in range(len(p['runs']) - 1)),
      p['runs'])
check('no run is longer than %g s' % B.RUN_SECS, all(r[2] <= B.RUN_SECS for r in p['runs']), [r[2] for r in p['runs']])
check('...and the runs add up to the total', abs(sum(r[2] for r in p['runs']) - p['total_s']) < 0.1, sum(r[2] for r in p['runs']))
check('the sums are said in words: settings, time for each, time in all, how many runs',
      all(w in p['words'] for w in ('256 settings', 'sent 3 times', 'ms a value', 'runs')) and 'one press each' in p['words'], p['words'])
check('...and they say what is NOT tried: a pin left open, and how many settings that would make',
      'not tried' in p['words'] and '6,561' in p['words'], p['words'])
check('the plan says where its timing came from', p['timing'] == 'the unit you gave', p['timing'])
check('the address value v sets pins A0..A7 to v\'s bits and holds the data pins',
      families.pins_of(B.code_bits(p, 0b10100101)) == '10100101' + DATA, families.pins_of(B.code_bits(p, 0b10100101)))
pd = B.plan('pt2262', base=BASE_PT, field='data', unit_us=U, mhz=MHZ)
check('its four data pins are 16 settings', pd['codes'] == 16 and pd['kind'] == 'pins', pd['codes'])
check('starting part way through shortens the sums accordingly',
      abs(B.plan('pt2262', base=BASE_PT, field='address', unit_us=U, mhz=MHZ, start=128)['total_s'] - sum(p['us'][128:]) / 1e6) < 0.06)
pb = B.plan('ev1527', base=format(ID, '020b') + '0000', field='button', unit_us=U, mhz=MHZ)
check('an EV1527 button is 4 bits: 16 values', pb['codes'] == 16 and pb['kind'] == 'bits', pb['codes'])

# ================================================================== the cap, and the other refusals
r = refused(B.plan, 'ev1527', base='1' * 24, field='id', unit_us=U, mhz=MHZ)
check('an EV1527 factory ID (20 bits) is REFUSED, with its own sum', r is not None and '1,048,576 values' in r and '12 bits' in r, r)
check('the cap is twelve bits', B.MAX_BITS == 12)
# the verified-shape rule: only families an independent decoder has read our frames back from are swept
for key, kw in (('ht12e', {'base': '0' * 12, 'field': 'address', 'unit_us': 400}), ('came12', {'unit_us': 320}),
                ('wide24', {'unit_us': 320})):
    r = refused(B.plan, key, mhz=MHZ, **kw)
    check('%s is REFUSED: its waveform has not been read back by a decoder that knows those remotes' % key,
          r is not None and 'not swept' in r and 'not vulnerable' in r, r)
check('a family with parts will not be swept whole by leaving the part out',
      'say which part' in (refused(B.plan, 'pt2262', unit_us=U, mhz=MHZ) or '')
      and 'say which part' in (refused(B.plan, 'ev1527', base='0' * 24, unit_us=U, mhz=MHZ) or ''))
check('a part needs the rest of the frame to hold still', 'hold still' in (refused(B.plan, 'pt2262', field='address', unit_us=U, mhz=MHZ) or ''))
check('a frame of the wrong length is refused', refused(B.plan, 'pt2262', base='0' * 23, field='data', unit_us=U, mhz=MHZ) is not None)
check('no unit and no capture is refused (no unit is published for an x1527 remote)',
      'no published timing' in (refused(B.plan, 'pt2262', base=BASE_PT, field='address', mhz=MHZ) or ''))
check('an unknown family or part is refused', refused(B.plan, 'nosuch', mhz=MHZ) is not None
      and refused(B.plan, 'pt2262', base=BASE_PT, field='nosuch', unit_us=U, mhz=MHZ) is not None)
for bad_mhz, why in ((121.5, 'the aviation distress frequency'), (155.0, 'public safety'), (1090.0, 'ADS-B'), (43.392, 'a slipped decimal point')):
    check('%s (%g MHz) is refused by the band guard at the sums, before anything is built' % (why, bad_mhz),
          'not a band' in (refused(B.plan, 'pt2262', base=BASE_PT, field='data', unit_us=U, mhz=bad_mhz) or ''))
check('frames per code is 1 to %d' % B.PER_CODE_MAX, refused(B.plan, 'pt2262', base=BASE_PT, field='data', unit_us=U, mhz=MHZ, per_code=0) is not None
      and refused(B.plan, 'pt2262', base=BASE_PT, field='data', unit_us=U, mhz=MHZ, per_code=B.PER_CODE_MAX + 1) is not None
      and B.plan('pt2262', base=BASE_PT, field='data', unit_us=U, mhz=MHZ, per_code=B.PER_CODE_MAX)['per_code'] == B.PER_CODE_MAX)
check('a starting value outside the part is refused', refused(B.plan, 'pt2262', base=BASE_PT, field='address', unit_us=U, mhz=MHZ, start=256) is not None
      and refused(B.plan, 'pt2262', base=BASE_PT, field='address', unit_us=U, mhz=MHZ, start=-1) is not None)
# no legal x1527 unit makes one value outlast a 20 s run (the slowest, 5000 us x 8 frames, is about 5 s), so
# the guard is exercised by shortening the run to less than one value's time - the same comparison plan() makes.
_rs = B.RUN_SECS
B.RUN_SECS = 0.05
check('a timing so slow that one value outlasts a run is refused',
      'longer than a run' in (refused(B.plan, 'pt2262', base=BASE_PT, field='data', unit_us=U, mhz=MHZ) or ''))
B.RUN_SECS = _rs
# from a capture, in the shape the Remotes screen stores one: rtl_433's polarity, the closing pulse as a 25th bit
chip = format(ID, '020b') + '0100'
cap = {'family': 'EV1527 / RT1527 / HS1527 (24-bit)', 'family_key': 'ev1527', 'mhz': 433.92, 'proved': 'fixed',
       'rows': [{'bits': 25, 'binary': families.flip(chip) + '1'}],
       'flex': {'m': 'OOK_PWM', 's': 340, 'l': 1020, 'g': 1021, 'r': 10541}}
pc = B.plan_capture(cap, field='button')
check('from a capture: its family, the CHIP\'s bits (not rtl_433\'s inverse), its OWN timing and its frequency',
      pc['base'] == chip and pc['flex']['s'] == 340 and pc['mhz'] == 433.92 and 'capture' in pc['timing'], (pc['base'], pc['timing']))
pp = B.plan_capture(cap, field='address', family='pt2262')
check('...or read as a PT2262 - the same waveform - its address pins', pp['codes'] == 256 and pp['base'] == chip, pp['codes'])
r = refused(B.plan_capture, dict(cap, proved='rolling'), field='button')
check('a ROLLING capture is refused outright, and says why', r is not None and 'rolling code' in r and 'Nothing is swept' in r, r)
check('...whichever way the capture records it', refused(B.plan_capture, dict(cap, proved=None, repeats='rolling'), field='button') is not None)
check('a capture not read as one of the fixed-code families is refused',
      refused(B.plan_capture, dict(cap, family_key='keeloq'), field='button') is not None
      and refused(B.plan_capture, dict(cap, family_key=None), field='button') is not None and refused(B.plan_capture, 'x') is not None)
check('a capture that is not an x1527 waveform is refused as one, and says why',
      'keys the pulse WIDTH' in (refused(B.plan_capture, dict(cap, flex=dict(cap['flex'], m='OOK_PPM')), field='button') or ''))

# ================================================================== nothing before the sums
sw = B.Sweep(clock=lambda: T[0])
check('with no plan shown, nothing is sent', 'sums have been shown' in (refused(sw.go, 'anything') or '') and not RADIO['got'])
st = sw.show(key='pt2262', base=BASE_PT, field='data', unit_us=U, mhz=MHZ)
check('showing the plan sends nothing', not RADIO['got'] and RADIO['opens'] == 0 and st['plan']['codes'] == 16, RADIO['opens'])
check('...and gives the id the run must quote back', len(st['id']) == 16 and st['next'] == {'first': 0, 'last': 15, 'secs': st['next']['secs']}, st['next'])
for wrong in ('', None, 'x' * 16, st['id'][:-1], st['id'] + '0'):
    check('a run quoting %r instead of the plan that was shown is refused' % (wrong if wrong is None else str(wrong)[:6]),
          refused(sw.go, wrong) is not None and not RADIO['got'])
old_id = st['id']
st2 = sw.show(key='pt2262', base=BASE_PT, field='address', unit_us=U, mhz=MHZ)
check('showing a DIFFERENT plan makes the old id worthless', st2['id'] != old_id and refused(sw.go, old_id) is not None and not RADIO['got'])
T[0] += B.PLAN_LIFE + 1
check('a plan shown more than ten minutes ago is stale: look again', 'look at it again' in (refused(sw.go, st2['id']) or '') and not RADIO['got'])
check('...and stays refused afterwards, until shown again', refused(sw.go, st2['id']) is not None)
live = sw.show(key='pt2262', base=BASE_PT, field='data', unit_us=U, mhz=MHZ)       # a good plan, shown just now
bad = refused(sw.show, key='ev1527', base='1' * 24, field='id', unit_us=U, mhz=MHZ)           # then one that is refused
check('asking for a plan that is refused leaves NOTHING that can be run - not even the good one shown before it',
      bad is not None and refused(sw.go, live['id']) is not None and sw.state()['id'] == '' and not RADIO['got'], sw.state()['id'])

# ================================================================== one press, one run - and what the radio got
sw = B.Sweep(clock=lambda: T[0])
st = sw.show(key='ev1527', base=format(ID, '020b') + '0000', field='button', unit_us=464, mhz=MHZ)
r = sw.go(st['id'])
x = sent()
check('one press sends one run: values 0 to 15, and says so', (r['first'], r['last'], r['sent']) == (0, 15, True), r)
check('...at the plan-s frequency, and at the bottom of the gain range unless raised',
      abs(RADIO['settings']['hz'] - MHZ * 1e6) < 1 and RADIO['settings']['gain'] == txlib.DEFAULT_GAIN_DB and RADIO['settings']['rate'] == B.RATE,
      RADIO['settings'])
check('...and the radio got exactly the run-s length of samples', abs(len(x) / B.RATE - r['secs']) < 0.01 and r['secs'] <= B.RUN_SECS, (len(x) / B.RATE, r['secs']))
check('...and the stream was opened once and closed once', (RADIO['opens'], RADIO['closed']) == (1, 1), (RADIO['opens'], RADIO['closed']))
back = txcheck.check(x, MHZ, rate=B.RATE)
# rtl_433 slices the inverse of the chip's bits with the closing sync pulse as a 25th bit (families.slices_as)
want = [txcheck.bits_to_hex(families.flip(format(ID, '020b') + format(v, '04b')) + '1') for v in range(16)]
got = [c['hex'] for c in back['codes'] if c['bits'] == 25]
check('rtl_433\'s analyser, reading only those samples, finds every one of the 16 codes the plan said',
      sorted(set(got)) == sorted(set(want)), (sorted(set(got))[:4], sorted(set(want))[:4], back.get('flex')))
order = [h for i, h in enumerate(got) if i == 0 or got[i - 1] != h]
check('...in the plan-s order, lowest value first', order == want, order[:6])
check('...and nothing else: no code the plan did not name', set(got) <= set(want), sorted(set(got) - set(want)))
# the strong check: rtl_433's own EV1527 decoder names the chip and reads each button, the factory ID held still
gen = named(x, [GENERIC])
cmds = [g.get('cmd') for g in gen if g.get('model') == 'Generic-Remote']
check('rtl_433\'s own EV1527 decoder reads the SAME remote (house code 0x5a3c) through all 16 buttons, in order',
      {g.get('id') for g in gen} == {0x5A3C} and [c for i, c in enumerate(cmds) if i == 0 or cmds[i - 1] != c]
      == [0x90 + v for v in range(16)], ([hex(c) for c in cmds[:8]], {g.get('id') for g in gen}))
check('the plan is finished, and a further press is refused', sw.state()['finished'] and 'every value' in (refused(sw.go, st['id']) or '') and not RADIO['got'])
line = log_lines()[-1]
check('the run is written to the audit log: what, which values, how many frames each, the frequency',
      line['kind'] == 'brute' and 'values 0 to 15 of 16' in line['detail'] and 'EV1527' in line['detail'] and '3 frames each' in line['detail']
      and line['mhz'] == MHZ and abs(line['secs'] - r['secs']) < 0.01, line)

# a sweep that needs several runs: each press is one of them, and they join up
sw = B.Sweep(clock=lambda: T[0])
st = sw.show(key='pt2262', base=BASE_PT, field='address', unit_us=464, mhz=MHZ, per_code=2)
runs, heard, presses = st['runs'], [], 0
check('a PT2262 address sweep at this timing is more than one run', runs >= 2, runs)
for _ in range(runs):
    r = sw.go(st['id'])
    presses += 1
    x = sent()
    check('press %d: one run only, %g s or less, picking up where the last ended' % (presses, B.RUN_SECS),
          r['secs'] <= B.RUN_SECS and (r['first'] == (heard[-1][1] + 1 if heard else 0)) and sw.state()['runs_done'] == presses, (r['first'], r['last'], r['secs']))
    heard.append((r['first'], r['last'], x))
first, last, x = heard[1]
# rtl_433's analyser keeps 50 rows to a package, and a run is hundreds of frames with remote-sized gaps between
# them - so it is read back ten values at a time. The cut points are where the plan says each value ends, which
# is itself checked: they have to add up to exactly what the radio was given.
STEP = 10
flex = sw.p['flex']
lens = [len(txlib.ook_iq(B._frame('pt2262', B.code_bits(sw.p, v), flex), flex, repeats=2, rate=B.RATE)) for v in range(first, last + 1)]
check('the run is exactly its values end to end: their lengths add up to what the radio got', sum(lens) == len(x), (sum(lens), len(x)))
got, at, wrong_order = [], 0, 0
for i in range(0, len(lens), STEP):
    piece = x[at:at + sum(lens[i:i + STEP])]
    at += len(piece)
    here = [c['hex'] for c in txcheck.check(piece, MHZ, rate=B.RATE)['codes'] if c['bits'] == 25]
    uniq = [h for j, h in enumerate(here) if j == 0 or here[j - 1] != h]
    wrong_order += uniq != [txcheck.bits_to_hex(families.flip(B.code_bits(sw.p, v)) + '1')
                            for v in range(first + i, min(first + i + STEP, last + 1))]
    got += here
want = [txcheck.bits_to_hex(families.flip(B.code_bits(sw.p, v)) + '1') for v in range(first, last + 1)]
check('the second run, read back by rtl_433, is exactly its own values and no others (%d to %d)' % (first, last),
      sorted(set(got)) == sorted(set(want)), (len(set(got)), len(set(want)), sorted(set(got) ^ set(want))[:5]))
# rtl_433's analyser clips the first frame of each package it slices, so a value sent twice is usually read once
# or twice, never more - what matters is the order is right and every value is read at least once (set equality,
# checked just above). Asserting an exact 2x count would be asserting a quirk of the slicer, not our output.
check('...in the plan-s order, each read at least once and at most the twice it was sent',
      wrong_order == 0 and len(want) <= len(got) <= 2 * len(want), (wrong_order, len(got), len(want), 2 * len(want)))
# the strong check on a run in the middle of a sweep: rtl_433's PT2262 decoder reads every DIP-switch setting
gen = named(x, [GENERIC])
tri = [g.get('tristate') for g in gen if g.get('model') == 'Generic-Remote']
tri = [t for i, t in enumerate(tri) if i == 0 or tri[i - 1] != t]
check('...and rtl_433\'s own PT2262 decoder reads every DIP-switch setting of that run, in order, with the data pins held',
      tri == [pt_tristate(v) for v in range(first, last + 1)], (tri[:3], [pt_tristate(v) for v in range(first, first + 3)]))
check('the presses covered every setting and the sweep is finished', sw.state()['finished'] and sw.state()['left'] == 0, sw.state()['left'])
check('...and one log line per press', [l['kind'] for l in log_lines()[-presses:]] == ['brute'] * presses
      and 'address pins values 0 to %d of 256' % heard[0][1] in log_lines()[-presses]['detail'], log_lines()[-presses]['detail'])

# ================================================================== a preview, and no radio
sw = B.Sweep(clock=lambda: T[0])
st = sw.show(key='pt2262', base=BASE_PT, field='data', unit_us=U, mhz=MHZ)
r = sw.go(st['id'], dry_run=True)
check('a preview transmits nothing and does not move the place on', r['dry_run'] and not r['sent'] and not RADIO['got'] and sw.state()['at'] == 0, r)
check('...and is logged as a preview, not as a transmission', log_lines()[-1]['kind'] == 'brute:dry-run', log_lines()[-1]['kind'])
RADIO['on'] = False
r = refused(sw.go, st['id'])
check('with no transmit-capable radio (the kit today), a run is refused and says why', r is not None and 'no radio with a transmit channel' in r, r)
check('...and the place has not moved', sw.state()['at'] == 0)
RADIO['on'] = True

# ================================================================== stop
sw = B.Sweep(clock=lambda: T[0])
st = sw.show(key='pt2262', base=BASE_PT, field='address', unit_us=U, mhz=MHZ)
RADIO['each'] = lambda blocks: sw.stop() if blocks == 5 else None      # somebody presses Stop while it is going out
r = sw.go(st['id'])
RADIO['each'] = None
x = sent()
check('stop ends the run in progress within one block of samples', r['stopped'] and len(x) == 5 * 16384, (r['stopped'], len(x)))
check('...the stream is still closed properly', RADIO['opens'] == RADIO['closed'], (RADIO['opens'], RADIO['closed']))
check('...what DID go out is in the log, as stopped, with how long it really was',
      log_lines()[-1]['kind'] == 'brute:stopped' and abs(log_lines()[-1]['secs'] - 5 * 16384 / B.RATE) < 0.01, log_lines()[-1])
check('...the place has not moved on: a run cut short is not a run done', sw.state()['at'] == 0 and sw.state()['runs_done'] == 0)
check('...and the plan is thrown away: nothing more goes out until the sums are shown again',
      sw.state()['id'] == '' and refused(sw.go, st['id']) is not None and not RADIO['got'])
st = sw.show(key='pt2262', base=BASE_PT, field='address', unit_us=U, mhz=MHZ)
check('...after which it can', sw.go(st['id'])['sent'] and len(sent()) > 0)
sw.stop()
check('stop with nothing going out still throws the plan away', refused(sw.go, st['id']) is not None and not RADIO['got'])
st = sw.show(key='pt2262', base=BASE_PT, field='address', unit_us=U, mhz=MHZ)
RADIO['each'] = lambda blocks: txlib.stop() if blocks == 3 else None   # the ENGINE is stopped by something else on the page
r = sw.go(st['id'])
RADIO['each'] = None
check('a run the engine cut short for any reason throws the plan away too', r['stopped'] and len(sent()) == 3 * 16384
      and sw.state()['id'] == '' and refused(sw.go, st['id']) is not None, (r['stopped'], sw.state()['id']))

# ================================================================== the engine's own limits still stand
check('a run is shorter than the engine-s own limit', B.RUN_SECS < txlib.HARD_MAX_SECS, (B.RUN_SECS, txlib.HARD_MAX_SECS))
sw = B.Sweep(clock=lambda: T[0])
st = sw.show(key='pt2262', base=BASE_PT, field='data', unit_us=U, mhz=MHZ)
check('the gain ceiling is the engine-s', 'gain must be between' in (refused(sw.go, st['id'], gain=99) or '') and not RADIO['got'])
r = sw.go(st['id'], gain=10)
check('...and a gain inside it is passed on', RADIO['settings']['gain'] == 10 and r['sent'] and len(sent()) > 0)
src = open(os.path.join(SHARE, 'ookbrute.py'), encoding='utf-8').read()
code = src.split('"""', 2)[2]
check('it says what it is for, and on whose equipment', 'for a client\'s own equipment' in src and 'with their say-so' in src)
check('...each of the five terms it was approved on', all(w in src for w in ('THE SUMS COME FIRST', 'A CAP ON WHAT CAN BE SWEPT',
                                                                            'ONE PRESS, ONE RUN', 'STOP MEANS STOP', 'EVERY RUN IS WRITTEN DOWN')))
check('...what it leaves out, and that nothing has been transmitted with it', 'No De Bruijn' in src and 'Nothing has been transmitted with this' in src)
check('there is no loop in it that sends more than one run', code.count('self._send(') == 1 and 'while' not in code.split('class Sweep')[1])

print('\n%d checks, %s' % (n, 'ALL PASS' if ok else 'SOMETHING FAILED'))
sys.exit(0 if ok else 1)
