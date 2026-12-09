# SPDX-License-Identifier: GPL-3.0-or-later
"""The transmit rails the review of 9 Dec 2026 found wrong or late. Nothing is transmitted; no radio is opened.

  * the band table allowed 3450-3500 MHz (not amateur since April 2022) and gave 219-220 MHz no warning;
  * the band check looked at the centre frequency only, so a signal could reach past a band edge;
  * RDS accepted a carrier on exactly 88.0 or 108.0, half of which lies outside the FM band;
  * Paint and Voice built their samples before anything checked their size (480 MB and more).
Run: python3 test/review/test_rails.py
"""
import os
import resource
import struct
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, 'share'))
import rdstx                                                                             # noqa: E402
import txlib                                                                             # noqa: E402
import txmodes                                                                           # noqa: E402
import txstream                                                                          # noqa: E402

ok = True


def check(name, cond, detail=''):
    global ok
    ok = ok and bool(cond)
    print('%s %s%s' % ('PASS' if cond else 'FAIL', name, '' if cond else '  <- %s' % (detail,)))


def refused(fn, *a, **k):
    try:
        fn(*a, **k)
        return None
    except (txlib.Refused, txmodes.Refused) as exc:
        return str(exc)


# the band table
check('3440 MHz is in the 9 cm band', txlib.band_of(3440.0) == 'amateur 9 cm', txlib.band_of(3440.0))
for mhz in (3450.5, 3475.0, 3500.0):
    check('%.1f MHz is refused (amateur use of 3450-3500 ended in April 2022)' % mhz, refused(txlib.check_band, mhz), txlib.band_of(mhz))
    check('...by the HAM key too', refused(txstream.check_tx_band, mhz))
name = txlib.band_of(219.5) or ''
check('219-220 MHz is allowed but says what it is for', name.startswith('amateur') and 'digital message forwarding only' in name, name)
check('222-225 MHz carries no such note', txlib.band_of(223.5) == 'amateur 1.25 m', txlib.band_of(223.5))
for mhz in (121.5, 156.8, 155.0, 1090.0, 462.5625, 43.392, float('nan'), float('inf'), 'abc', None):
    check('%r is still refused' % (mhz,), refused(txlib.check_band, mhz))
for mhz in (433.92, 315.0, 915.0, 146.52, 446.0, 144.39, 28.4, 902.0, 928.0):
    check('%g MHz is still allowed' % mhz, refused(txlib.check_band, mhz) is None)

# the edges of what is sent
check('a signal whose edges stay inside the band passes', txlib.check_edges(146.0, 400e3, 400e3) == 146.0)
check('...one that reaches past the top of 2 m is refused', 'outside the band' in (refused(txlib.check_edges, 147.9, 0, 400e3) or ''))
check('...and past the bottom', refused(txlib.check_edges, 144.1, 400e3, 0))
check('only the side it reaches is checked', txlib.check_edges(144.1, 0, 400e3) == 144.1)
check('915 MHz + 600 kHz passes: the edge is in the 33 cm band though outside the ISM slack', txlib.check_edges(915.0, 600e3, 600e3) == 915.0)
check('433.92 MHz +/- 100 kHz passes', txlib.check_edges(433.92, 100e3, 100e3) == 433.92)
check('a centre that is not allowed is refused as before', refused(txlib.check_edges, 121.5, 10e3, 10e3))
check('with its own gate (RDS), the edges are checked against that gate',
      refused(txlib.check_edges, 107.9, 0, 200e3, rdstx.check_fm_band) and txlib.check_edges(98.1, 150e3, 150e3, rdstx.check_fm_band) == 98.1)

# RDS: a carrier is a channel in from each edge
for mhz in (88.0, 108.0, 87.9, 108.1):
    check('an RDS carrier on %.1f MHz is refused' % mhz, refused(rdstx.check_fm_band, mhz))
for mhz in (88.1, 98.1, 107.9):
    check('an RDS carrier on %.1f MHz is allowed' % mhz, rdstx.check_fm_band(mhz) == mhz)

# durations: NaN is not a length of time
for fn in (txlib.check_secs, txstream.check_ptt_secs):
    check('%s refuses NaN and 0, and caps a long one' % fn.__name__, refused(fn, float('nan')) and refused(fn, 0) and fn(1e9) <= 180)

# Paint: both limits before anything is built
rss0 = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
t0 = time.time()
iq = txmodes.paint_text_iq('X', secs=1250, rate=txmodes.FM_RATE)
grew = (resource.getrusage(resource.RUSAGE_SELF).ru_maxrss - rss0) / 1024.0
check('a 1,250 s picture is built as the %g s one run may last: %.1f MB, not 480 (memory grew %.0f MB, %.1f s)'
      % (txlib.HARD_MAX_SECS, iq.nbytes / 1e6, grew, time.time() - t0),
      iq.size <= txlib.HARD_MAX_SECS * txmodes.FM_RATE and grew < 100, (iq.size, grew))
said = refused(txmodes.paint_text_iq, 'X', secs=30, rate=4000000)
check('a picture that would need more than the kit holds is refused before it is built', said and 'million samples' in said, said)

# Voice: a raw I/Q recording is not sound
d = tempfile.mkdtemp(prefix='spectral-rails-')


def wav(name, rate, ch, secs):
    p, n = os.path.join(d, name), int(rate * secs) * ch * 2
    with open(p, 'wb') as f:
        f.write(b'RIFF' + struct.pack('<I', 36 + n) + b'WAVEfmt ' + struct.pack('<IHHIIHH', 16, 1, ch, rate, rate * ch * 2, ch * 2, 16)
                + b'data' + struct.pack('<I', n))
        f.truncate(44 + n)                               # sparse: zeros that use no disk
    return p


rss0 = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
said = refused(txmodes.wav_audio, wav('baseband_433920000Hz_20261209_000000.wav', 1024000, 2, 100))
grew = (resource.getrusage(resource.RUSAGE_SELF).ru_maxrss - rss0) / 1024.0
check('100 s of raw I/Q (a 410 MB file) is refused by the Voice path without being read (memory grew %.0f MB)' % grew,
      said and 'I/Q' in said and grew < 50, (said, grew))
a, r = txmodes.wav_audio(wav('20261209_000000_146.52MHz_NFM.wav', 48000, 2, 100))
check('100 s of 48 kHz stereo sound is read', a.size == 48000 * 100 and r == 48000, (a.size, r))
check('a recording longer than two minutes is refused as before', refused(txmodes.wav_audio, wav('long.wav', 8000, 1, 121)))
import shutil                                                                            # noqa: E402
shutil.rmtree(d, ignore_errors=True)

# the audit tail reads the end of the file, and says the same as reading all of it
p = os.path.join(tempfile.mkdtemp(prefix='spectral-audit-'), 'tx-audit.log')
for i in range(3000):
    txlib.log('test', 433.92, 'line %d %s' % (i, 'x' * 60), 0.1, path=p)
whole = [__import__('json').loads(ln) for ln in open(p)][-8:]
check('audit_tail gives the last lines of a %d KB log without reading all of it' % (os.path.getsize(p) // 1024),
      txlib.audit_tail(8, path=p) == whole and os.path.getsize(p) > txlib.TAIL_BYTES)
check('a short log is returned whole', len(txlib.audit_tail(50, path=os.path.join(ROOT, 'no-such-file'))) == 0)
txlib.log('test', 433.92, 'x', 0.1, path='/proc/no-such-dir/tx.log')
check('a log line that cannot be written is not an error, and is known', txlib.log_ok[0] is False)
txlib.log('test', 433.92, 'x', 0.1, path=p)
check('...and the next good one clears that', txlib.log_ok[0] is True)
print('ALL PASS' if ok else 'SOME FAILED')
sys.exit(0 if ok else 1)
