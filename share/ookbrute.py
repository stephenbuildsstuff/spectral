# SPDX-License-Identifier: GPL-3.0-or-later
"""ookbrute: every value of ONE field of a fixed-code remote - the sums first, then a bounded run at a time.

WHAT THIS IS FOR. A gate or barrier that takes a fixed code from a 12-bit DIP-switch remote has 4,096 possible
codes, and one that takes an HT12E has 256 addresses. Sending them all is not clever; it is arithmetic, and the
arithmetic IS the finding: "your barrier opens to any of 4,096 codes, and a radio tries all of them in under
ten minutes". This module does that sum, shows it, and then sends the codes - for a client's own equipment,
with their say-so, the same footing as everything else on the Transmit menu (see txlib: ungated hand-use, the
authorization is paperwork between stephenbuildsstuff and his client). stephenbuildsstuff approved it on 3 December 2026 on these terms,
and each of them is a line of code below, not a sentence here:

  * THE SUMS COME FIRST. Nothing is sent until a plan has been SHOWN - how many codes, how long one takes, how
    long all of them take, how many runs that is - and the run that follows must quote that plan back. A plan
    goes stale after ten minutes and has to be looked at again.
  * A CAP ON WHAT CAN BE SWEPT. One field, at most 12 bits wide: 4,096 codes. An EV1527's 20-bit factory ID is
    a million codes and half a day; it is refused with that sum, not attempted. A rolling code is refused
    outright - its receiver has moved on, so sweeping it would only be noise on somebody's frequency.
  * ONE PRESS, ONE RUN, AND A RUN IS SHORT. A run is at most RUN_SECS of transmitting (under txlib's own
    30-second limit, which is enforced again there). Then it stops and waits to be pressed again. There is no
    "keep going until done": a person is there for every twenty seconds of it.
  * STOP MEANS STOP. stop() ends the run in progress at the next block of samples and throws the plan away, so
    carrying on means looking at the sums again.
  * EVERY RUN IS WRITTEN DOWN: the family, the field, which values, how many frames each, the frequency - in
    txlib's audit log, so a report can say exactly what left the antenna.
  * The band guard, the gain ceiling and one-transmission-at-a-time are txlib's, and apply here unchanged.

WHAT IT SWEEPS. Only families whose waveform an INDEPENDENT decoder has read back - rtl_433's own decoders for
those chips, written by other people from real remotes, reading our frames with the fields we put in. Today
that is EV1527 and PT2262 (families.py, 3 December 2026, the day this rule was written: the same check found
that both had been built in the wrong keying until then). HT12E and the CAME-style 12-bit code are refused
until they have had that check, because a sweep in a wrong shape opens nothing - and "we tried every code and
nothing opened" would then go into a client's report as a finding that is not true.

  * EV1527: its BUTTON, 16 values. Its 20-bit factory ID is a million values and is refused with that sum.
  * PT2262: its ADDRESS PINS (the DIP switches), 8 pins each 0 or 1: 256 settings - the classic DIP-switch
    gate. Or its four DATA pins, 16. A pin can also be left open (F); those settings are not tried, and the
    sums say so (with them the address is 6,561).

The rest of the frame is held still: sweep an EV1527's button and its factory ID stays as captured; sweep a
PT2262's address and its data pins stay as given. Timing comes from a capture's own measured widths, or from a
unit the operator gives - never from a datasheet figure that could not be read (families.py explains why).

WHAT IS NOT HERE. No De Bruijn sequence (one long stream that covers every code for receivers that do not
frame their input): it is faster, it is also a different thing to explain to a client, and it was not asked
for. No "all families" mode. No sweep across frequencies.

Nothing has been transmitted with this: there is no transmit-capable radio in the kit until the LimeSDR Micro
is fitted. What is tested is that a run's samples, read by rtl_433, come back as exactly the codes the plan
said, in order - and every refusal above.
"""
import secrets
import time

import families
import txlib

RUN_SECS = 20.0                      # the longest one run transmits for; txlib's own limit is 30
MAX_BITS = 12                        # the widest field that may be swept: 4,096 codes
RATE = 100000                        # 100,000 samples a second: a 250 us pulse is still 25 samples, and a
#                                      20-second run is 16 MB rather than the 160 MB a megasample would make it
PER_CODE = 3                         # frames sent for each code: ours, stated as ours. A receiver usually wants
PER_CODE_MAX = 8                     # to see the same code twice running before it acts
PLAN_LIFE = 600.0                    # seconds a plan that has been shown stays good for

Refused = txlib.Refused


def sweepable(key):
    """What this family can be swept through, for the screen: [{field, kind, width, codes}].

    Empty when the family's shape has not been read back by an independent decoder (so it is not swept), or has
    no part small enough. Each entry is a part span() would accept.
    """
    try:
        s = families.shape(key)
    except families.Unknown:
        return []
    if not s.get('verified'):
        return []
    out = []
    for name, lo, hi, _ in list(s.get('fields') or []):
        if hi - lo <= MAX_BITS:
            out.append({'field': name, 'kind': 'bits', 'width': hi - lo, 'codes': 1 << (hi - lo)})
    for name, lo, hi, _ in list(s.get('pins') or []):
        if hi - lo <= MAX_BITS:
            out.append({'field': name, 'kind': 'pins', 'width': hi - lo, 'codes': 1 << (hi - lo)})
    return out


def span(key, field=None):
    """What a sweep goes through: {'lo', 'hi', 'name', 'kind'}.

    kind 'bits': a named field (or the whole code) of the family's bits, lo and hi bit positions.
    kind 'pins': a set of PT2262 pins, lo and hi pin positions; each pin is tried at 0 and at 1.
    """
    s = families.shape(key)
    if not s.get('verified'):
        raise Refused('%s is not swept: no decoder that knows these remotes has read our frames back yet, and a '
                      'sweep in a wrong shape opens nothing - which would read in a report as "not vulnerable". '
                      'EV1527 and PT2262 have been checked that way.' % s['name'])
    pins = s.get('pins') or []
    if field in (None, '', 'code'):
        if s['fields'] or pins:
            raise Refused('say which part of %s to go through: %s'
                          % (s['name'], ', '.join([f[0] for f in s['fields']] + [f[0] for f in pins])))
        lo, hi, name, kind = 0, s['bits'], 'code', 'bits'
    else:
        hit = [f for f in s['fields'] if f[0] == field]
        hitp = [f for f in pins if f[0] == field]
        if hit:
            lo, hi, name, kind = hit[0][1], hit[0][2], hit[0][0], 'bits'
        elif hitp:
            lo, hi, name, kind = hitp[0][1], hitp[0][2], hitp[0][0], 'pins'
        else:
            raise families.Unknown('%s has no part called %r' % (s['name'], str(field)[:20]))
    width = hi - lo
    if width > MAX_BITS:
        raise Refused('the %s of %s is %d bits: %s values. At even a twentieth of a second each that is %s of '
                      'transmitting, so it is not swept. The limit is %d bits (%s values).'
                      % (name, s['name'], width, '{:,}'.format(1 << width), _long((1 << width) * 0.05), MAX_BITS,
                         '{:,}'.format(1 << MAX_BITS)))
    return {'lo': lo, 'hi': hi, 'name': name, 'kind': kind}


def code_bits(p, v):
    """The family's whole frame (its own bits) for value v of a plan: the swept part set, the rest held still."""
    lo, hi, w, base = p['lo'], p['hi'], p['width'], p['base']
    if p['kind'] == 'pins':
        return base[:2 * lo] + families.pin_bits(format(v, '0%db' % w)) + base[2 * hi:]
    return base[:lo] + format(v, '0%db' % w) + base[hi:]


def _long(secs):
    if secs < 90:
        return '%d seconds' % round(secs)
    if secs < 5400:
        return '%d minutes' % round(secs / 60.0)
    if secs < 172800:
        return '%.1f hours' % (secs / 3600.0)
    return '%.1f days' % (secs / 86400.0)


def _frame(key, bits, flex):
    """One code's pulses - exactly what families.build makes, sync and all (or none, on a capture's own gap)."""
    return families.frame_pulses(key, bits, flex)


def plan(key, base=None, field=None, unit_us=None, capture_flex=None, per_code=None, mhz=None, start=0):
    """The sums, and nothing else: what a sweep of one field would be. Builds no samples and sends nothing.

    base   the frame the other bits are held at: the family's own bits (a capture's, read back into the
           chip's bits by families.capture_logical). For a family swept whole it may be left out.
    """
    s = families.shape(key)
    sp = span(key, field)
    lo, hi, name, kind = sp['lo'], sp['hi'], sp['name'], sp['kind']
    n = s['bits']
    whole = kind == 'bits' and (lo, hi) == (0, n)
    if base in (None, ''):
        if not whole:
            raise Refused('going through the %s of %s needs the rest of the frame to hold still: give the frame '
                          '(from a capture, or typed)' % (name, s['name']))
        base = '0' * n
    base = str(base)
    if not families.BITS_RE.match(base) or len(base) != n:
        raise Refused('%s is %d bits; the frame given is not' % (s['name'], n))
    flex, where = families._flex(key, unit_us, capture_flex)
    try:
        per_code = PER_CODE if per_code in (None, '') else int(per_code)
    except (TypeError, ValueError):
        raise Refused('frames per code is a whole number')
    if not 1 <= per_code <= PER_CODE_MAX:
        raise Refused('frames per code is 1 to %d' % PER_CODE_MAX)
    mhz = txlib.check_band(mhz)
    width = hi - lo
    codes = 1 << width
    try:
        start = int(start or 0)
    except (TypeError, ValueError):
        raise Refused('the starting value is a whole number')
    if not 0 <= start < codes:
        raise Refused('the starting value is 0 to %d' % (codes - 1))
    p = {'family': key, 'name': s['name'], 'field': name, 'kind': kind, 'lo': lo, 'hi': hi, 'width': width,
         'codes': codes, 'start': start, 'per_code': per_code, 'mhz': mhz, 'band': txlib.band_of(mhz), 'flex': flex,
         'timing': where, 'base': base, 'run_secs': RUN_SECS, 'rate': RATE, 'verified': s.get('verified')}
    # how long each code takes, measured for every value (a frame's length can depend on its bits)
    us = [txlib.frame_us(_frame(key, code_bits(p, v), flex), flex) * per_code for v in range(codes)]
    if max(us) > RUN_SECS * 1e6:
        raise Refused('one code alone would take %.1f s at that timing, longer than a run' % (max(us) / 1e6))
    runs, at, acc = [], start, 0.0                  # [first value, one past the last, seconds]
    first = start
    while at < codes:
        if acc + us[at] > RUN_SECS * 1e6:
            runs.append([first, at, round(acc / 1e6, 2)])
            first, acc = at, 0.0
        acc += us[at]
        at += 1
    runs.append([first, codes, round(acc / 1e6, 2)])
    total = sum(us[start:]) / 1e6
    if kind == 'pins':
        what = ('the %s pins: %d pins, each tried at 0 and at 1, so %s settings%s (a pin left open, F, is not '
                'tried: with that third position it would be %s)'
                % (name, width, '{:,}'.format(codes), '' if not start else ', starting at %d' % start,
                   '{:,}'.format(3 ** width)))
    else:
        what = ('the %s: %d bits, so %s values%s' % ('whole code' if whole else name, width, '{:,}'.format(codes),
                                                     '' if not start else ', starting at %d' % start))
    p['words'] = ('%s, %s. Each is sent %d times (%.0f to %.0f ms a value), which is %s of transmitting in all, in '
                  '%d run%s of at most %g s - one press each.'
                  % (s['name'], what, per_code, min(us) / 1e3, max(us) / 1e3, _long(total), len(runs),
                     '' if len(runs) == 1 else 's', RUN_SECS))
    p.update(code_ms=[round(min(us) / 1e3, 1), round(max(us) / 1e3, 1)], total_s=round(total, 1), runs=runs, us=us)
    return p


def plan_capture(cap, field=None, per_code=None, start=0, family=None):
    """The sums for sweeping one field of a CAPTURE: its family, its bits, its own measured timing, its frequency.

    A rolling capture is refused, for the reason txlib refuses to replay one and more: its receiver has moved
    past that code, so every one of the values would be noise on somebody's frequency and none would be a test.
    `family` reads the capture as another family it fits (families.could_be): an x1527 remote fits EV1527 and
    PT2262 alike - the same waveform - and they are swept differently (a button; DIP-switch pins).
    """
    if not isinstance(cap, dict):
        raise Refused('that is not a capture')
    if (cap.get('proved') or cap.get('repeats')) == 'rolling':
        raise Refused('this capture is a rolling code: going through its values would open nothing, because its '
                      'receiver has already moved past it. Nothing is swept.')
    key = families.capture_family(cap)
    if family not in (None, ''):
        key = str(family)
    if key not in families.SHAPES:
        raise Refused('this capture was not read as a fixed-code family this kit can build (%s)' % (key or 'none'))
    try:
        bits = families.capture_logical(cap, key)    # the chip's own bits, whatever polarity rtl_433 sliced
    except families.Unknown as exc:
        raise Refused('this capture cannot be read as %s: %s' % (families.SHAPES[key]['name'], exc))
    return plan(key, base=bits, field=field, capture_flex=cap.get('flex'), per_code=per_code, mhz=cap.get('mhz'),
                start=start)


def build_run(p, first):
    """The samples of ONE run of a plan, starting at value `first`: (samples, one past the last value, seconds)."""
    np = txlib._np()
    run = next((r for r in p['runs'] if r[0] == first), None)
    if run is None:
        raise Refused('a run starts where the plan says the last one ended; %r is not such a place' % (first,))
    parts = [txlib.ook_iq(_frame(p['family'], code_bits(p, v), p['flex']), p['flex'],
                          repeats=p['per_code'], rate=p['rate']) for v in range(run[0], run[1])]
    samples = np.concatenate(parts) if parts else np.zeros(0, dtype=np.complex64)
    secs = len(samples) / float(p['rate'])
    if secs > RUN_SECS + 0.5:
        raise Refused('that run came out at %.1f s, over the %g s a run may be' % (secs, RUN_SECS))
    return samples, run[1], secs


class Sweep(object):
    """One sweep at a time: the plan that was shown, and how far through it the runs have got."""

    def __init__(self, clock=time.time, send=None, stop=None):
        self.clock, self._send, self._stop = clock, send or txlib.send, stop or txlib.stop
        self.p, self.id, self.shown, self.at, self.done = None, '', 0.0, 0, []

    def show(self, cap=None, **kw):
        """The sums. Always first: go() takes nothing that has not been through here."""
        self.id = ''                                # whatever was shown before is no longer what is on the screen
        self.p = plan_capture(cap, **kw) if cap is not None else plan(**kw)
        self.id, self.shown, self.at, self.done = secrets.token_hex(8), self.clock(), self.p['start'], []
        return self.state()

    def go(self, plan_id, gain=None, dry_run=False):
        """ONE run of the plan that was shown, from where the last run ended. Then it stops."""
        p = self.p
        if p is None or not plan_id or plan_id != self.id:
            raise Refused('nothing is sent before its sums have been shown: look at the plan first')
        if self.clock() - self.shown > PLAN_LIFE:
            self.id = ''
            raise Refused('that plan was shown more than %d minutes ago: look at it again before sending' % (PLAN_LIFE // 60))
        if self.at >= p['codes']:
            raise Refused('every value of that plan has been sent')
        samples, nxt, secs = build_run(p, self.at)
        detail = ('sweep %s %s%s values %d to %d of %d, %d frames each'
                  % (p['name'], 'code' if p['field'] == 'code' else p['field'], ' pins' if p['kind'] == 'pins' else '',
                     self.at, nxt - 1, p['codes'], p['per_code']))
        r = self._send(samples, p['mhz'], rate=p['rate'], gain=gain, kind='brute', detail=detail,
                       repeats=p['per_code'], dry_run=dry_run)
        out = {'first': self.at, 'last': nxt - 1, 'secs': round(secs, 2), 'sent': bool(r.get('sent')),
               'dry_run': bool(r.get('dry_run')), 'stopped': bool(r.get('stopped')), 'detail': detail}
        if r.get('sent') and not r.get('stopped'):
            self.done.append(out)
            self.at = nxt                           # a preview, or a run cut short, does not move the place on
            self.shown = self.clock()               # the plan is being worked through, so it stays good
        if r.get('stopped'):
            self.id = ''                            # stopped: the sums are looked at again before any more
        return dict(out, state=self.state())

    def stop(self):
        """End the run in progress and throw the plan away."""
        was = self._stop()
        self.id = ''
        return bool(was)

    def state(self):
        p = self.p
        if p is None:
            return {'plan': None}
        nxt = next((r for r in p['runs'] if r[0] == self.at), None)
        live = bool(self.id) and self.clock() - self.shown <= PLAN_LIFE
        return {'plan': {k: p[k] for k in ('family', 'name', 'field', 'kind', 'width', 'codes', 'start', 'per_code', 'mhz',
                                           'band', 'timing', 'code_ms', 'total_s', 'run_secs', 'words', 'verified')},
                'id': self.id if live else '', 'runs': len(p['runs']), 'runs_done': len(self.done), 'at': self.at,
                'left': max(0, p['codes'] - self.at),
                'next': None if nxt is None else {'first': nxt[0], 'last': nxt[1] - 1, 'secs': nxt[2]},
                'finished': self.at >= p['codes'], 'done': self.done[-6:]}
