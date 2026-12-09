# SPDX-License-Identifier: GPL-3.0-or-later
"""secplus: Chamberlain / LiftMaster / Craftsman **Security+ 1.0** - the garage-door remote, both directions.

WHERE THIS COMES FROM, and why it is not a port. stephenbuildsstuff's decision of 1 Dec 2026 was to work the protocol out
rather than lift the GPL-3.0 implementation that exists, so Spectral stays Spectral. Two expired Chamberlain
patents - US 6,980,655 B2 and US 8,233,625 B2, "Rolling code security system" (Farris and Fitzgibbon) - give
the carrier side between them:

  * the symbol timings. Each symbol is 2 ms of carrier, split three ways (FIG. 6): symbol 0 is 1.5 ms down then
    0.5 ms up, symbol 1 is 1 ms down then 1 ms up, symbol 2 is 0.5 ms down then 1.5 ms up;
  * the frame. 40 trinary symbols, 20 carrying the fixed code and 20 the rolling code, INTERLEAVED, then split
    into two frames of 20 each. Each frame is announced by its own sync: 0.5 ms for the first, 1.5 ms for the
    second, so a receiver knows which half it has;
  * the rolling counter. It is mirrored (its bits reversed), its most significant bit is cleared, and it goes up
    by THREE on each press - not one;
  * the quiet between frames: 20 to 55 ms, which is also what keeps the average power inside the FCC limit over
    a 100 ms window.

WHAT THE PATENTS DO NOT GIVE: a worked example, and a readable description of the step that hides the fixed
code (steps 510-520 of US 8,233,625 is the one passage that could not be read clearly). So there was nothing
published to check an encoder against - which is what the rule in brands.py demands before a named device
ships - and the identity half was wrong for a day: holding our fixed digits still and moving only the counter,
the `fixed` value rtl_433 reported MOVED.

HOW THE MISSING STEP WAS FOUND, 1 Dec 2026. rtl_433 has carried its own independent Security+ decoder
(`Secplus-v1`) for years and reads from a FILE, so it can be used as an oracle: put chosen symbols on air,
write them to a file, ask it what it read. Three measurements settled it.

  1. With every fixed-slot digit zero, the decoder reported exactly (0 - rolling digit) mod 3 at every one of
     the twenty positions. So the rolling digits are subtracted from the fixed ones somewhere.
  2. Adding the rolling digit to each fixed digit did NOT then come back clean, so the step is not digit-local.
  3. Sweeping ONE digit at a time (twenty runs, each +1 at a single position) showed what it really is: a
     change at position k moves the reported digit at k by +1 AND the one at k+1 by -1 - except at positions 9
     and 19, where only the digit itself moves. That is a first difference, and it restarts at each half of
     ten. The halves are the two frames.

So the decoder differences our digits within each half of ten; the transmitter therefore sends the RUNNING SUM,
mod 3, of (fixed digit + rolling digit), reset at each half:

    acc = 0 at digits 0 and 10;  acc = (acc + fixed[j] + rolling[j]) mod 3;  acc goes on air.

With that in, rtl_433 reads back the exact fixed code and the exact counter for every value tried - including
the same fixed code at three different counters, which is the test that used to fail. This is a stronger check
than a worked example would have been, because it is a whole second implementation written by someone else,
and it runs in test/secplus/test_secplus.py on every build.

THE IDENTITY, also measured from the decoder rather than guessed. The 20-digit fixed code divides up as:

    the top 17 trinary digits   the remote's id      (rtl_433: `remote_id`)
    digit 17                    `id1`                must be 1 or 2 - rtl_433 treats id1 = 0 as not a remote
    digit 18                    `id0`
    digit 19                    the button           0 middle, 1 left, 2 right (rtl_433's own names)

All 27 combinations of those bottom three digits were put on air and read back to get that table, so the
button names here are the decoder's, not ours.

Two things the patents leave ambiguous were settled the same way, by sweeping all eight combinations: the sync
is a carrier-UP pulse (a carrier-down sync of 0.5 ms merges with a symbol's own 0.5 ms of carrier-down, and
decodes unreliably), and the interleave starts with a ROLLING digit, most significant first.

One fact worth stating because it looks like a bug and is not: the counter's lowest bit is not carried. The
patent mirrors the 32-bit counter and then clears the most significant bit of the result - which is the mirror
of the counter's bit 0. So a counter of 1003 goes out, and comes back, as 1002. A +3 press therefore moves the
on-air value by 2, then 4, then 2. The opener compares the on-air value, so this costs nothing, but anything
here that reports a counter reports the even one.

WHAT AN OPENER WILL ACTUALLY ACCEPT. The fixed code must be the one it was programmed to, and the counter must
be AHEAD of the last value it saw, inside its window. So the useful move is: read a press of the client's own
remote (Listen > Record I/Q, then Files > Read it as a remote), take the fixed code and counter it reports, and
send the next press. Typing an invented fixed code opens nothing.

NOTHING HERE TRANSMITS. It builds the keying for txlib, which applies the band guard, the time cap and the
audit log - and which has no transmit-capable radio to use until the LimeSDR Micro is fitted. A Security+
opener is somebody's door: this belongs on a client's own equipment, with their say-so, and nowhere else.
"""

SYMBOL_MS = {0: (1.5, 0.5), 1: (1.0, 1.0), 2: (0.5, 1.5)}   # patent FIG. 6: (carrier down, carrier up)
SYNC_MS = {1: 0.5, 2: 1.5}                                  # which half of the code this frame carries
QUIET_MS = 25.0                                             # the receiver wants 20-55 ms before a frame
SYMBOLS = 40                                                # 20 fixed + 20 rolling, interleaved
HALF = 20
BLOCK = 10                                                  # the running sum restarts here: one frame's worth
INCREMENT = 3                                               # "a rolling code is incremented by three"
FIXED_FIRST = False                                         # the rolling digit comes first (see the docstring)
SYNC_UP = True                                              # the sync is a carrier-UP pulse (see the docstring)
MSB_FIRST = True                                            # most significant trinary digit first
ROLL_MAX = 3 ** HALF - 1
FIXED_MAX = 3 ** HALF - 1
MHZ = (315.0, 390.0)                                        # the bands these openers use
BUTTONS = {0: 'middle', 1: 'left', 2: 'right'}              # rtl_433's own names, measured not guessed


class Refused(Exception):
    """The values do not make a Security+ frame. Nothing is built."""


def trinary(value, n=HALF):
    """`value` as n base-3 digits, most significant first."""
    v = int(value)
    if v < 0:
        raise Refused('a Security+ value cannot be negative')
    out = []
    for _ in range(n):
        out.append(v % 3)
        v //= 3
    if v:
        raise Refused('that value needs more than %d trinary digits' % n)
    return out[::-1] if MSB_FIRST else out


def from_trinary(digits):
    """The inverse of trinary()."""
    ds = list(digits) if MSB_FIRST else list(digits)[::-1]
    v = 0
    for d in ds:
        if d not in (0, 1, 2):
            raise Refused('a trinary digit is 0, 1 or 2, not %r' % (d,))
        v = v * 3 + int(d)
    return v


def mirror32(value):
    """The rolling counter with its 32 bits reversed, as the patent describes before it is sent."""
    return int(format(int(value) & 0xFFFFFFFF, '032b')[::-1], 2)


def rolling_on_air(counter):
    """What actually goes out for a counter: mirrored, then the most significant bit cleared."""
    c = int(counter)
    if not 0 <= c <= 0xFFFFFFFF:
        raise Refused('the rolling counter is a 32-bit number')
    return mirror32(c) & 0x7FFFFFFF


def counter_from_air(value):
    """The inverse: what counter produced this on-air value. The cleared bit cannot be recovered, so the
    counter is returned as the one whose mirror has a zero there - which is what a real transmitter sends."""
    return mirror32(int(value) & 0x7FFFFFFF)


def bump(counter):
    """The next press. Three, not one - the patent is explicit, and a receiver's window is counted in these."""
    return (int(counter) + INCREMENT) & 0xFFFFFFFF


def obfuscate(fixed_digits, rolling_digits):
    """The step the patents do not describe: the running sum, mod 3, of fixed + rolling, reset each half.

    This is the measured inverse of what rtl_433's decoder does (it takes a first difference within each half
    of ten). See the module docstring for the three measurements that establish it.
    """
    f, r = list(fixed_digits), list(rolling_digits)
    if len(f) != HALF or len(r) != HALF:
        raise Refused('both halves are %d trinary digits' % HALF)
    out, acc = [], 0
    for j in range(HALF):
        if j % BLOCK == 0:
            acc = 0
        if f[j] not in (0, 1, 2) or r[j] not in (0, 1, 2):
            raise Refused('a trinary digit is 0, 1 or 2')
        acc = (acc + f[j] + r[j]) % 3
        out.append(acc)
    return out


def deobfuscate(on_air_digits, rolling_digits):
    """The fixed digits back out of what went on air - the first difference, as the decoder does it."""
    a, r = list(on_air_digits), list(rolling_digits)
    if len(a) != HALF or len(r) != HALF:
        raise Refused('both halves are %d trinary digits' % HALF)
    out = []
    for j in range(HALF):
        prev = 0 if j % BLOCK == 0 else a[j - 1]
        out.append((a[j] - prev - r[j]) % 3)
    return out


def identity(fixed_value):
    """The fixed code broken up the way rtl_433 reports it: the remote's id, id1, id0 and the button."""
    v = int(fixed_value)
    if not 0 <= v <= FIXED_MAX:
        raise Refused('a Security+ fixed code is %d trinary digits' % HALF)
    d = trinary(v, HALF)
    id1, id0, switch = d[HALF - 3], d[HALF - 2], d[HALF - 1]
    return {'fixed': v, 'remote_id': v // 27, 'id1': id1, 'id0': id0, 'switch': switch,
            'button': BUTTONS.get(switch, '?'),
            'a_remote': id1 != 0}


def fixed_from(remote_id, button='middle', id0=0, id1=1):
    """A fixed code from its parts. id1 must be 1 or 2: rtl_433 reads id1 = 0 as not a remote at all."""
    rid = int(remote_id)
    if not 0 <= rid < 3 ** (HALF - 3):
        raise Refused('a remote id is %d trinary digits (0 to %d)' % (HALF - 3, 3 ** (HALF - 3) - 1))
    if int(id1) not in (1, 2):
        raise Refused('id1 is 1 or 2 - a Security+ decoder reads id1 = 0 as not a remote')
    if int(id0) not in (0, 1, 2):
        raise Refused('id0 is 0, 1 or 2')
    sw = button
    if isinstance(sw, str):
        found = [k for k, v in BUTTONS.items() if v == sw.strip().lower()]
        if not found:
            raise Refused('the button is %s' % ', '.join(sorted(BUTTONS.values())))
        sw = found[0]
    if int(sw) not in BUTTONS:
        raise Refused('the button is %s' % ', '.join(sorted(BUTTONS.values())))
    return rid * 27 + int(id1) * 9 + int(id0) * 3 + int(sw)


def interleave(fixed_digits, counter):
    """The 40 symbols, and then the two 20-symbol frames they split into."""
    f = list(fixed_digits)
    if len(f) != HALF or any(d not in (0, 1, 2) for d in f):
        raise Refused('the fixed code is %d trinary digits' % HALF)
    r = trinary(rolling_on_air(counter), HALF)
    air = obfuscate(f, r)
    out = []
    for i in range(HALF):
        out += [air[i], r[i]] if FIXED_FIRST else [r[i], air[i]]
    return out, out[:HALF], out[HALF:]


def split(symbols):
    """The on-air fixed digits and the rolling digits back out of 40 interleaved symbols."""
    s = list(symbols)
    if len(s) != SYMBOLS:
        raise Refused('a Security+ code is %d symbols; this is %d' % (SYMBOLS, len(s)))
    a, b = s[0::2], s[1::2]
    return (a, b) if FIXED_FIRST else (b, a)


def levels(fixed_digits, counter, repeats=3, quiet_ms=QUIET_MS):
    """[(carrier on, microseconds), ...] for txlib.keying_iq - the whole burst, both frames, repeated.

    A real remote repeats while the button is held; three is our choice, not the patent's, and it is stated as
    ours on screen.
    """
    if not 1 <= int(repeats) <= 20:
        raise Refused('between 1 and 20 repeats')
    _, first, second = interleave(fixed_digits, counter)
    out = []
    for _ in range(int(repeats)):
        for which, syms in ((1, first), (2, second)):
            if SYNC_UP:
                out.append((1, SYNC_MS[which] * 1000.0))
            else:
                out.append((0, SYNC_MS[which] * 1000.0))
            for s in syms:
                down, up = SYMBOL_MS[s]
                out.append((0, down * 1000.0))
                out.append((1, up * 1000.0))
            out.append((0, float(quiet_ms) * 1000.0))
    return out


def for_press(fixed_value, counter, repeats=3):
    """The keying for one press of a remote whose fixed code and counter you already know."""
    return levels(trinary(int(fixed_value), HALF), int(counter), repeats=repeats)


def read_levels(lv, tol=0.3):
    """The symbols back out of a keying list - our own decoder, so the two halves can check each other.

    `tol` is how far a run may be from its nominal length, as a fraction. Returns one record per complete
    40-symbol code found: {'symbols', 'fixed', 'rolling', 'counter', 'identity'}.

    Two traps, both met on the way in: the quiet between frames is followed by the next frame's sync, which
    together look exactly like one more symbol, so a long run has to be stepped over rather than treated as a
    failed symbol (that wiped the 20 symbols already collected); and a 0.5 ms sync pulse is the same length as
    a symbol's own carrier-up, so a pulse only counts as a sync when a long quiet came before it.
    """
    runs = [(bool(on), float(us) / 1000.0) for on, us in lv if float(us) > 0]
    near = lambda a, b: abs(a - b) <= tol * b
    quiet = lambda r: (not r[0]) and r[1] > 5.0
    out, syms, i = [], [], 0
    while i < len(runs):
        on, ms = runs[i]
        if quiet(runs[i]):                                  # between frames, and between bursts
            i += 1
            continue
        if on and (near(ms, SYNC_MS[1]) or near(ms, SYNC_MS[2])) and (i == 0 or quiet(runs[i - 1])):
            i += 1                                          # the frame's own sync
            continue
        if (not on) and i + 1 < len(runs) and runs[i + 1][0]:
            down, up = ms, runs[i + 1][1]
            got = None
            for sym, (d, u) in SYMBOL_MS.items():
                if near(down, d) and near(up, u):
                    got = sym
                    break
            if got is None:
                syms = []                                   # not a symbol at all: start the code again
                i += 1
                continue
            syms.append(got)
            i += 2
            if len(syms) == SYMBOLS:
                air, r = split(syms)
                airv = from_trinary(r)
                f = deobfuscate(air, r)
                rec = {'symbols': list(syms), 'fixed': f, 'rolling': airv,
                       'counter': counter_from_air(airv)}
                rec['identity'] = identity(from_trinary(f))
                out.append(rec)
                syms = []
            continue
        i += 1
    return out


def words(rec):
    """One line for the screen."""
    if not rec:
        return 'nothing read'
    f = from_trinary(rec.get('fixed') or [0] * HALF)
    idn = rec.get('identity') or identity(f)
    return ('Security+ 1.0: remote %d, %s button, counter %d (on air %d), fixed %d'
            % (idn['remote_id'], idn['button'], rec.get('counter', 0), rec.get('rolling', 0), f))
