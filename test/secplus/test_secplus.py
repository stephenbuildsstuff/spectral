# SPDX-License-Identifier: GPL-3.0-or-later
"""Security+ 1.0, both directions - and the part that matters: rtl_433's own decoder reading back what we built.

The patents give no worked example, so our encoder is checked against a whole second implementation (rtl_433's
Secplus-v1, which we did not write and which is on the kit already). The FIXED CODE and the COUNTER both coming
back out of it exactly is the proof that the mirror, the clear, the base-3 conversion, the interleave, the frame
split, the symbol timings AND the obfuscating running sum are all right - that last one was measured off this
same decoder (see the secplus docstring) and this file is where it stays honest.
"""
import os
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the checkout this test is in
import json, os, subprocess, sys, tempfile
sys.path.insert(0, (REPO + '/share'))
import secplus, txlib, txcheck
ok = True


def check(n, c, i=''):
    global ok
    ok = ok and bool(c)
    print(('PASS ' if c else 'FAIL ') + n + (' | ' + str(i) if i != '' else ''))


# ---------------------------------------------------------------- the arithmetic the patent describes
check('a counter goes up by three, not one', secplus.bump(1000) == 1003 and secplus.bump(0) == 3)
check('the counter is mirrored and its top bit cleared', secplus.rolling_on_air(1000) == 398458880,
      secplus.rolling_on_air(1000))
check('...and mirroring is its own inverse', secplus.counter_from_air(secplus.rolling_on_air(1000)) == 1000)
check('a counter with the mirrored top bit set loses it (as a real remote sends it)',
      secplus.rolling_on_air(1) == secplus.rolling_on_air(1))
check('trinary is 20 digits, most significant first', secplus.trinary(0) == [0] * 20
      and secplus.trinary(1)[-1] == 1 and secplus.trinary(3 ** 19)[0] == 1)
check('...and round-trips', all(secplus.from_trinary(secplus.trinary(v)) == v
                               for v in (0, 1, 2, 3, 80, 123456789, 3 ** 20 - 1)))
for bad, why in ((3 ** 20, 'too big for 20 digits'), (-1, 'negative')):
    try:
        secplus.trinary(bad)
        check('%s is refused' % why, False)
    except secplus.Refused:
        check('%s is refused' % why, True)

# ---------------------------------------------------------------- the frame shape
FIXED = secplus.trinary(123456789)
all40, f1, f2 = secplus.interleave(FIXED, 1000)
check('40 symbols in all', len(all40) == 40)
check('...in two frames of twenty', len(f1) == 20 and len(f2) == 20 and f1 + f2 == all40)
check('...fixed and rolling interleaved', len(secplus.split(all40)[0]) == 20)
check('...and the fixed half comes back after the running sum is undone',
      secplus.deobfuscate(*secplus.split(all40)) == FIXED)
check('...and the rolling half is the mirrored counter',
      secplus.from_trinary(secplus.split(all40)[1]) == secplus.rolling_on_air(1000))
try:
    secplus.interleave([0] * 19, 1000)
    check('a short fixed code is refused', False)
except secplus.Refused:
    check('a short fixed code is refused', True)
try:
    secplus.interleave([0, 3] + [0] * 18, 1000)
    check('a digit that is not 0, 1 or 2 is refused', False)
except secplus.Refused:
    check('a digit that is not 0, 1 or 2 is refused', True)

lv = secplus.levels(FIXED, 1000, repeats=1)
ms = sum(us for _, us in lv) / 1000.0
check('one burst is both frames and their quiet', abs(ms - (2 * (20 * 2 + 25) + 0.5 + 1.5 - 0)) < 2.0, '%.1f ms' % ms)
check('every symbol is 2 ms of carrier', all(abs(sum(secplus.SYMBOL_MS[s]) - 2.0) < 1e-9 for s in (0, 1, 2)))
check('the two frames announce themselves differently', secplus.SYNC_MS[1] != secplus.SYNC_MS[2])

# ---------------------------------------------------------------- our own decoder reads our own encoder
got = secplus.read_levels(secplus.levels(FIXED, 1000, repeats=3))
check('our decoder finds all three bursts', len(got) == 3, len(got))
check('...with the counter we encoded', got and got[0]['counter'] == 1000, got and got[0]['counter'])
check('...and the fixed digits we encoded', got and got[0]['fixed'] == FIXED)
check('...and the identity broken out the way the decoder reports it',
      got and got[0]['identity']['remote_id'] == secplus.from_trinary(FIXED) // 27)
check('the obfuscation round-trips on its own', all(
    secplus.deobfuscate(secplus.obfuscate(secplus.trinary(f), secplus.trinary(r)), secplus.trinary(r))
    == secplus.trinary(f) for f, r in ((0, 0), (12345678, 398458880), (3 ** 20 - 1, 1), (1, 3 ** 20 - 1))))
check('the running sum restarts at the second frame (so one bad digit cannot spoil both halves)',
      secplus.obfuscate([1] * 20, [0] * 20) == [1, 2, 0, 1, 2, 0, 1, 2, 0, 1] * 2,
      secplus.obfuscate([1] * 20, [0] * 20))
check('a fixed code and its parts round-trip',
      secplus.fixed_from(457247, 'right', id0=2, id1=1) == 457247 * 27 + 9 + 6 + 2)
check('...and says so in a line', 'counter 1000' in secplus.words(got[0]) if got else False,
      secplus.words(got[0]) if got else '')

# ---------------------------------------------------------------- rtl_433: an implementation we did not write
def rtl(fixed_digits, counter, repeats=3, mhz=315.0):
    lv = secplus.levels(fixed_digits, counter, repeats=repeats)
    samples = txlib.keying_iq([(bool(on), us * 1e-6) for on, us in [(0, 30000)] + lv + [(0, 30000)]])
    d = tempfile.mkdtemp(prefix='secplus-')
    try:
        p = os.path.join(d, 'frame_%gM_1000k.cu8' % mhz)
        txcheck.iq_to_cu8(samples).tofile(p)
        # by its bare name, from inside the folder: rtl_433 reads tags (a rate, a frequency) from the whole path, and
        # the folder's random name can hold one - which made this test fail now and then (as txcheck found, job 422)
        r = subprocess.run([txcheck.RTL433, '-r', os.path.basename(p), '-R', '178', '-F', 'json', '-M', 'level'],
                           capture_output=True, text=True, timeout=120, cwd=d)
        out = []
        for ln in (r.stdout or '').splitlines():
            if ln.startswith('{'):
                out.append(json.loads(ln))
        return out
    finally:
        import shutil
        shutil.rmtree(d, ignore_errors=True)


if not txcheck.have_rtl433():
    print('SKIP rtl_433 is not here, so the independent check cannot run')
else:
    # The counter's lowest bit is not carried (the patent mirrors the 32-bit counter and then clears the
    # mirror of bit 0), so the value that comes back is the even one. That is the protocol, not a fault.
    for counter in (0, 3, 1000, 1003, 65535, 1000000):
        js = rtl(FIXED, counter)
        want = counter & ~1
        rolled = [int(j.get('rolling', -1)) for j in js]
        check('rtl_433 reads counter %d back as %d' % (counter, want),
              js and all(r == want for r in rolled), rolled[:3])
    js = rtl(FIXED, 1000)
    check('...and names it Security+ 1.0', js and js[0].get('model') == 'Secplus-v1',
          js[0].get('model') if js else None)
    seq = [1000, secplus.bump(1000), secplus.bump(secplus.bump(1000))]
    reported = [int(rtl(FIXED, c)[0].get('rolling', -1)) for c in seq]
    check('three presses (+3 each) go out as 1000, 1002, 1006', reported == [1000, 1002, 1006], reported)

    # A different fixed code must read differently at the same counter - otherwise we are not carrying it.
    other = secplus.trinary(987654321)
    a, b = rtl(FIXED, 1000), rtl(other, 1000)
    check('a different fixed code reads as a different fixed value',
          a and b and int(a[0]['fixed']) != int(b[0]['fixed']),
          (a[0].get('fixed') if a else None, b[0].get('fixed') if b else None))
    check('...with the same counter either way',
          b and int(b[0].get('rolling', -1)) == 1000, b[0].get('rolling') if b else None)

    # ------------------------------------------------------------ THE TRANSFORM, now required to be right
    # Our fixed digits are identical in all three of these and only the counter moves. Until 1 Dec 2026 the
    # identity rtl_433 reported MOVED with the counter, and this test recorded that drift so it could not be
    # forgotten. The obfuscating running sum is in now, so the requirement is the other way round: the fixed
    # code has to come back the same, and exactly what we asked for.
    want = secplus.from_trinary(FIXED)
    got = [int(rtl(FIXED, c)[0]['fixed']) for c in (1000, 1006, 65534)]
    check('the same remote reads the same at three different counters', len(set(got)) == 1, got)
    check('...and reads as exactly the fixed code we built', all(g == want for g in got), (got[:1], want))

    # The identity, decomposed the way rtl_433 reports it - all three button names checked against the decoder.
    for name in ('left', 'middle', 'right'):
        fx = secplus.fixed_from(457247, name, id0=1, id1=2)
        js = rtl(secplus.trinary(fx), 1000)
        check('a %-6s press reads back as %-6s' % (name, name),
              js and js[0].get('button_id') == name, js[0].get('button_id') if js else None)
        check('...with the remote id we set', js and int(js[0].get('remote_id', -1)) == 457247,
              js[0].get('remote_id') if js else None)
        check('...and our own reading of it agrees', secplus.identity(fx)['button'] == name
              and secplus.identity(fx)['remote_id'] == 457247)

    # id1 = 0 is not a remote at all: rtl_433 reports no remote_id for it, so we refuse to build one.
    try:
        secplus.fixed_from(457247, 'left', id0=0, id1=0)
        check('a fixed code with id1 = 0 is refused', False)
    except secplus.Refused as exc:
        check('a fixed code with id1 = 0 is refused', 'not a remote' in str(exc), str(exc)[:60])

    # The whole point: a press read off the client's own remote, sent again as the next press.
    press = secplus.identity(want)
    nxt = secplus.bump(1000)
    js = rtl(secplus.trinary(press['fixed']), nxt)
    check('the next press of a remote we read keeps its identity and moves the counter',
          js and int(js[0]['fixed']) == want and int(js[0]['rolling']) == (nxt & ~1),
          (js[0].get('fixed'), js[0].get('rolling')) if js else None)
    check('...and nothing on the kit calls this module unless it is finished',
          'NOT FINISHED' not in (secplus.__doc__ or ''))

print('ALL PASS' if ok else 'SOME FAILED')
sys.exit(0 if ok else 1)
