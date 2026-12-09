# SPDX-License-Identifier: GPL-3.0-or-later
"""SSTV: the timings against pysstv, segment for segment, and the picture back out of our own samples.

pysstv is a separate implementation of the same published modes. It is not on the kit, so the comparison here
is the cloud half; the picture-back-out-of-the-samples half runs anywhere and is what the kit checks.
"""
import os
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the checkout this test is in
import sys
sys.path.insert(0, (REPO + '/share'))
import numpy as np
import txmodes as tm
ok = True


def check(n, c, i=''):
    global ok
    ok = ok and bool(c)
    print(('PASS ' if c else 'FAIL ') + n + (' | ' + str(i) if i != '' else ''))


def refused(fn):
    try:
        fn()
        return ''
    except tm.Refused as exc:
        return str(exc)


# ---------------------------------------------------------------- the published numbers
check('five modes', sorted(tm.SSTV_MODES) == ['martin1', 'martin2', 'scottie1', 'scottie2', 'scottiedx'])
check('black is 1500 Hz and white 2300', (tm.sstv_level(0), tm.sstv_level(255)) == (1500.0, 2300.0))
check('...and the scale is linear in between', abs(tm.sstv_level(128) - 1901.5) < 1.0, tm.sstv_level(128))
vis = tm.sstv_vis(0x2C)
check('the VIS header is the published shape: leader, break, leader, start, seven bits, parity, stop',
      len(vis) == 13 and vis[0] == (1900.0, 300.0) and vis[1] == (1200.0, 10.0)
      and vis[3] == (1200.0, 30.0), (len(vis), vis[:4]))
check('...with even parity over the seven bits (Martin M1 has three ones, Scottie S1 four)',
      tm.sstv_vis(0x2C)[-2][0] == 1100.0 and tm.sstv_vis(0x3C)[-2][0] == 1300.0,
      (tm.sstv_vis(0x2C)[-2], tm.sstv_vis(0x3C)[-2]))
check('...and a stop bit at the sync tone', vis[-1] == (1200.0, 30.0), vis[-1])
for key, secs in (('martin1', 115.2), ('martin2', 59.0), ('scottie1', 110.5), ('scottie2', 72.0),
                  ('scottiedx', 269.8)):
    plan = tm.sstv_plan(key, tm.sstv_card(key, 'T'))
    got = sum(ms for _, ms in plan) / 1000.0
    check('%-10s takes %.1f s, and sstv_secs agrees' % (key, got),
          abs(got - secs) < 0.1 and abs(tm.sstv_secs(key) - got) < 0.05, (got, tm.sstv_secs(key)))

# ---------------------------------------------------------------- pysstv, a separate implementation
try:
    from pysstv.color import MartinM1, MartinM2, ScottieS1, ScottieS2, ScottieDX
    from PIL import Image
    have = True
except ImportError:
    have = False
if not have:
    print('SKIP pysstv is not here (it is not on the kit), so the segment comparison cannot run')
else:
    CLS = {'martin1': MartinM1, 'martin2': MartinM2, 'scottie1': ScottieS1, 'scottie2': ScottieS2,
           'scottiedx': ScottieDX}
    for key, cls in CLS.items():
        rows = tm.sstv_card(key, 'TEST')
        w, h = len(rows[0]), len(rows)
        im = Image.new('RGB', (w, h))
        im.putdata([rows[y][x] for y in range(h) for x in range(w)])
        ref = list(cls(im, 22050, 16).gen_freq_bits())
        ours = tm.sstv_plan(key, rows)
        same = len(ref) == len(ours) and all(abs(a[0] - b[0]) < 0.01 and abs(a[1] - b[1]) < 1e-9
                                             for a, b in zip(ref, ours))
        bad = next((i for i, (a, b) in enumerate(zip(ref, ours))
                    if abs(a[0] - b[0]) >= 0.01 or abs(a[1] - b[1]) >= 1e-9), None)
        check('%-10s matches pysstv segment for segment (%d of them)' % (key, len(ours)), same,
              '' if same else 'first difference at %s: ours %s, pysstv %s' % (bad, ours[bad], ref[bad]))
        check('...and the VIS code is the published one', cls.VIS_CODE == tm.SSTV_MODES[key][0],
              (hex(cls.VIS_CODE), hex(tm.SSTV_MODES[key][0])))

# ---------------------------------------------------------------- the picture back out of our own samples
for key in ('martin2', 'martin1', 'scottie2'):
    rows = tm.sstv_card(key, 'OK')
    want = np.array(rows, dtype=int)
    for rate in (22050, 48000):
        au = tm.sstv_audio(key, pixels=rows, rate=rate)
        got = np.array(tm.sstv_read(au, key, rate=rate), dtype=int)
        err = np.abs(got - want)
        inside = (err.max(axis=2) <= 32).mean()
        check('%-9s at %5d: the picture comes back (mean error %.2f of 255, %.1f%% of pixels inside 32)'
              % (key, rate, err.mean(), 100 * inside), err.mean() < 3.0 and inside > 0.98,
              (err.mean(), inside))

# ---------------------------------------------------------------- eight lines, which is what the kit does
import txlib
for key in ('martin1', 'scottiedx'):
    rows = tm.sstv_card(key, 'DIGI')
    au = tm.sstv_audio(key, pixels=rows, lines=(0, 8))
    got = np.array(tm.sstv_read(au, key, lines=(0, 8)), dtype=int)
    err = np.abs(got[:8] - np.array(rows, dtype=int)[:8])
    check('%-9s: eight lines alone come back, from under 2 MB of samples' % key,
          err.mean() < 3.0 and (err.max(axis=2) <= 32).mean() > 0.98 and au.nbytes < 2e6,
          (err.mean(), au.nbytes))
check('eight lines is a fraction of the segments', len(tm.sstv_segments('martin1', (0, 8))) <
      len(tm.sstv_segments('martin1')) / 20,
      (len(tm.sstv_segments('martin1', (0, 8))), len(tm.sstv_segments('martin1'))))

# ---------------------------------------------------------------- the memory guard that was missing
check('every SSTV mode fits at the modulation rate it is built at',
      all(txlib.check_size(int(tm.sstv_secs(k) * tm.FM_RATE)) for k in tm.SSTV_MODES))
try:
    txlib.check_size(int(59 * txlib.DEFAULT_RATE), 'an SSTV picture at a megasample a second')
    check('a picture at a megasample a second is refused now', False)
except txlib.Refused as exc:
    check('a picture at a megasample a second is refused now, in megabytes', 'MB of samples' in str(exc),
          str(exc)[:80])
check('...and the modes are modulated at 48 kS/s, which carries all of them',
      tm.FM_RATE == 48000 and tm.FM_RATE > 2 * tm.PAINT_SPAN_HZ,
      (tm.FM_RATE, tm.PAINT_SPAN_HZ))

# the card itself, and the refusals
card = tm.sstv_card('martin1', 'SPECTRAL')
check('the test card is the mode\'s own size', (len(card), len(card[0])) == (256, 320), (len(card), len(card[0])))
check('...it has colour bars', len({card[0][x] for x in range(320)}) == 8, len({card[0][x] for x in range(320)}))
check('...and the text is drawn on it', any(card[y][x] != card[0][x] for y in range(100, 160)
                                            for x in range(100, 220)))
check('a mode that does not exist is refused', 'the modes are' in refused(lambda: tm.sstv_audio('fast9')))
check('a picture of the wrong size is refused',
      '320 by 256' in refused(lambda: tm.sstv_plan('martin1', [[(0, 0, 0)] * 10] * 10)))
check('the encoder and the measurement share one segment list',
      len(tm.sstv_segments('martin2')) == len(tm.sstv_plan('martin2', tm.sstv_card('martin2', 'T'))))
check('...and only pixel segments carry a pixel',
      sum(1 for _, what, _ in tm.sstv_segments('martin2') if what is not None) == 160 * 256 * 3)

print('ALL PASS' if ok else 'SOME FAILED')
sys.exit(0 if ok else 1)
