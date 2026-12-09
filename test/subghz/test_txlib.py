# SPDX-License-Identifier: GPL-3.0-or-later
"""txlib: the rails, the synthesis, and the round trip from bits to a waveform and back.

No radio is touched: every emission path is exercised with dry_run=True, and `tx_devices()` returns [] in this
container anyway. The round trip tests this module's timing maths and the polarity read from rtl_433's source
(src/pulse_slicer.c, src/devices/flex.c) - it does NOT test rtl_433's real behaviour, which needs an
over-the-air loopback once a transmit-capable radio exists.

Run:  python3 test/subghz/test_txlib.py
"""
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'share'))
import subghz as S                                                            # noqa: E402
import txlib as T                                                             # noqa: E402

EV1527_BLOCK = """Detected OOK package	2026-11-25 06:45:01
Analyzing pulses...
Total count:   50,  width: 25.00 ms		(6250 S)
Pulse width distribution:
 [ 0] count:   19,  width:  320 us [316;324]	(80 S)
 [ 1] count:    6,  width:  960 us [952;968]	(240 S)
Level estimates [high, low]:  15000,     50
RSSI: -0.1 dB SNR: 24.8 dB Noise: -24.9 dB
Guessing modulation: Pulse Width Modulation with sync/delimiter
Use a flex decoder with -X 'n=name,m=OOK_PWM,s=320,l=960,r=964,g=0,t=0,y=0'
bitbuffer:: Number of rows: 1
[00] {24} 8e 1c b4 : 100011100001110010110100
"""

ok = True


def check(name, cond, info=''):
    global ok
    ok = ok and bool(cond)
    print(('PASS ' if cond else 'FAIL ') + name + (' | ' + str(info) if info != '' else ''))


def why(fn, *a, **k):
    """The text of the Refused a call raises, or '' when it does not raise one."""
    try:
        fn(*a, **k)
    except T.Refused as exc:
        return str(exc)
    except Exception:
        return ''
    return ''


def refuses(name, fn, want=''):
    try:
        fn()
    except T.Refused as exc:
        hit = want.lower() in str(exc).lower()
        check(name, hit, str(exc)[:100] if not hit else '')
        return
    except Exception as exc:
        check(name, False, 'raised %s instead of Refused: %s' % (type(exc).__name__, str(exc)[:60]))
        return
    check(name, False, 'it was ALLOWED')


PWM = {'m': 'OOK_PWM', 's': 320, 'l': 960, 'r': 964, 'g': 0}
PPM = {'m': 'OOK_PPM', 's': 400, 'l': 1200, 'r': 1300}
BITS = '100011100001110010110100'                       # the EV1527 capture from test_subghz

# ===========================================================================
# the frequency allow-list: a typo guard
# ===========================================================================
for b in T.BANDS:
    check('%g MHz is allowed' % b, T.check_band(b) == b)
check('a small offset inside a band is allowed', T.check_band(433.80) == 433.80)
refuses('121.5 MHz (aviation distress) is refused', lambda: T.check_band(121.5), 'not a band')
refuses('155 MHz (public safety) is refused', lambda: T.check_band(155.0), 'not a band')
refuses('156.8 MHz (marine ch 16) is refused', lambda: T.check_band(156.8), 'not a band')
refuses('1090 MHz (ADS-B) is refused', lambda: T.check_band(1090.0), 'not a band this tool transmits on')

# the US amateur allocations, opened 1 Dec at stephenbuildsstuff's request so the ham modes can run (no callsign gate)
for f, want in ((144.39, '2 m'), (14.100, '20 m'), (7.040, '40 m'), (29.6, '10 m'), (52.0, '6 m'),
                (446.0, '70 cm'), (2425.0, '13 cm'), (1296.0, '23 cm')):
    check('%g MHz is allowed (amateur %s)' % (f, want), T.check_band(f) == f and want in T.band_of(f),
          T.band_of(f))
check('the band a frequency sits in is named', T.band_of(433.92) == 'ISM 433.92 MHz', T.band_of(433.92))
check('915 ISM and the 33 cm band both resolve', T.band_of(915.0) and T.band_of(905.0), (T.band_of(915.0), T.band_of(905.0)))
# and the bands this guard exists to protect are STILL refused, which is the whole point of listing allocations
for f, what in ((121.5, 'aviation distress'), (156.8, 'marine ch 16'), (155.0, 'public safety'),
                (1090.0, 'ADS-B'), (118.5, 'air traffic'), (162.55, 'NOAA weather'), (462.6, 'GMRS'),
                (43.392, 'a typo for 433.92')):
    refuses('%g MHz (%s) is still refused' % (f, what), lambda f=f: T.check_band(f), 'not a band')
check('no amateur allocation overlaps those', not any(T.band_of(f) for f in
      (121.5, 156.8, 155.0, 1090.0, 118.5, 162.55, 462.6, 43.392)),
      [f for f in (121.5, 156.8, 155.0, 1090.0, 118.5, 162.55, 462.6, 43.392) if T.band_of(f)])
refuses('a typo for 433.92 is refused, not silently retuned', lambda: T.check_band(43.392), 'not a band')
refuses('nonsense is refused', lambda: T.check_band('nope'), 'not a frequency')
msg = why(T.check_band, 121.5)
check('the refusal names the bands it is protecting, so the guard is understandable',
      'public-safety' in msg and 'aviation' in msg, msg[:90])
check('...and lists the bands that ARE allowed', '433.92' in msg, msg[-70:])

# ===========================================================================
# the other rails
# ===========================================================================
check('a run is capped at the hard limit', T.check_secs(99999) == T.HARD_MAX_SECS, T.check_secs(99999))
check('a sane run length passes through', T.check_secs(2.5) == 2.5)
refuses('a zero-length run is refused', lambda: T.check_secs(0), 'positive length')
check('a burst is capped', T.check_repeats(10 ** 6) == T.MAX_REPEATS, T.check_repeats(10 ** 6))
refuses('zero frames is refused', lambda: T.check_repeats(0), 'at least one frame')
check('gain defaults to the bottom', T.check_gain(None) == 0 and T.DEFAULT_GAIN_DB == 0)
refuses('gain above the ceiling is refused', lambda: T.check_gain(999), 'between 0 and')
refuses('negative gain is refused', lambda: T.check_gain(-5), 'between 0 and')
check('the hard cap is short enough for a sub-GHz burst', T.HARD_MAX_SECS <= 30, T.HARD_MAX_SECS)

# ===========================================================================
# bits -> pulses, by rtl_433's own convention
# ===========================================================================
p = T.bits_to_pulses('10', PWM)
check('OOK_PWM: a 1 is a SHORT pulse (rtl_433: "\'Short\' 1 pulse")', p[0] == (320, 960), p[0])
check('OOK_PWM: a 0 is a LONG pulse (rtl_433: "\'Long\' 0 pulse")', p[1] == (960, 320), p[1])
check('OOK_PWM: the gap is the complement, so the bit period is constant',
      p[0][0] + p[0][1] == p[1][0] + p[1][1] == 1280, [sum(x) for x in p])
q = T.bits_to_pulses('01', PPM)
check('OOK_PPM: a 0 is a SHORT gap', q[0] == (400, 400), q[0])
check('OOK_PPM: a 1 is a LONG gap', q[1] == (400, 1200), q[1])
check('OOK_PPM: the pulse width is fixed and carries nothing', q[0][0] == q[1][0] == 400)

# invert: a capture reports post-inversion bits, so they are flipped back before re-modulating
inv = dict(PWM, invert=1)
check('invert flips the bits back before modulating (flex inverts AFTER slicing)',
      T.bits_to_pulses('1', inv) == T.bits_to_pulses('0', PWM), T.bits_to_pulses('1', inv))

refuses('a frame that is not bits is refused', lambda: T.bits_to_pulses('10x1', PWM), '0s and 1s')
refuses('an empty frame is refused', lambda: T.bits_to_pulses('', PWM), '0s and 1s')
refuses('a modulation this kit cannot build is refused',
        lambda: T.bits_to_pulses('101', {'m': 'FSK_PCM', 's': 100, 'l': 200}), 'can synthesise yet')
refuses('a Manchester capture is refused rather than guessed at',
        lambda: T.bits_to_pulses('101', {'m': 'OOK_MC_ZEROBIT', 's': 100, 'l': 200}), 'can synthesise yet')
refuses('a spec with no timings is refused', lambda: T.bits_to_pulses('101', {'m': 'OOK_PWM'}), 'no short/long')
refuses('a spec with short >= long is refused',
        lambda: T.bits_to_pulses('101', {'m': 'OOK_PWM', 's': 900, 'l': 300}), 'make no sense')

# ===========================================================================
# the round trip
# ===========================================================================
for name, flex in (('OOK_PWM', PWM), ('OOK_PPM', PPM), ('OOK_PWM inverted', inv)):
    back = T.pulses_to_bits(T.bits_to_pulses(BITS, flex), flex)
    check('%s: bits survive the round trip' % name, back == BITS, '%s -> %s' % (BITS[:12], back[:12]))
check('a single bit round-trips both ways',
      T.pulses_to_bits(T.bits_to_pulses('1', PWM), PWM) == '1'
      and T.pulses_to_bits(T.bits_to_pulses('0', PWM), PWM) == '0')
long_bits = ('1011' * 20)[:66]
check('a 66-bit frame round-trips', T.pulses_to_bits(T.bits_to_pulses(long_bits, PWM), PWM) == long_bits)

# ===========================================================================
# plan(): a preview that builds nothing
# ===========================================================================
pl = T.plan(BITS, PWM, repeats=3)
check('plan reports the frame and burst length', pl['bits'] == 24 and pl['repeats'] == 3, pl)
check('plan computes a constant-period frame: 24 bits x 1280 us, plus the sync gap',
      pl['frame_us'] == 24 * 1280 + T.inter_frame_us(PWM), (pl['frame_us'], T.inter_frame_us(PWM)))
check('the sync gap EXCEEDS reset_limit, so rtl_433 ends the message between frames',
      T.inter_frame_us(PWM) > PWM['r'], (T.inter_frame_us(PWM), PWM['r']))
check('...and matches what the common OOK encoders actually idle for (about 31 clocks)',
      T.inter_frame_us(PWM) == 31 * PWM['s'], T.inter_frame_us(PWM))
check('an explicit gap in the spec is honoured instead',
      T.inter_frame_us(dict(PWM, g=5000)) == 5000)
check('PPM gets a terminating pulse, so its last bit is not lost', T.term_pulse_us(PPM) == PPM['s'],
      T.term_pulse_us(PPM))
check('PWM needs no terminating pulse', T.term_pulse_us(PWM) == 0)
check('the PPM frame length accounts for it',
      T.plan(BITS, PPM)['frame_us'] == sum(p + g for p, g in T.bits_to_pulses(BITS, PPM))
      + PPM['s'] + T.inter_frame_us(PPM))
check('plan converts to samples at the rate', pl['samples'] == int(round(pl['total_us'] * 1e-6 * pl['rate'])), pl)
check('plan is well under the time cap for a real remote', pl['secs'] < 0.2, pl['secs'])
check('plan caps the burst too', T.plan(BITS, PWM, repeats=10 ** 6)['repeats'] == T.MAX_REPEATS)

# ===========================================================================
# synthesis
# ===========================================================================
try:
    import numpy as np
    have_np = True
except ImportError:
    have_np = False
check('numpy is available for synthesis', have_np)

if have_np:
    iq = T.ook_iq(T.bits_to_pulses(BITS, PWM), PWM, repeats=1, rate=1000000)
    check('the waveform is complex64', iq.dtype == np.complex64, iq.dtype)
    check('its length matches the plan', abs(len(iq) - T.plan(BITS, PWM, 1)['samples']) <= 2,
          (len(iq), T.plan(BITS, PWM, 1)['samples']))
    lv = np.unique(np.abs(iq))
    check('on-off keying really is on and off', len(lv) == 2 and lv[0] == 0 and abs(lv[1] - 0.9) < 1e-6,
          [float(x) for x in lv])
    check('the first bit of %s is a short ON' % BITS[:1],
          np.abs(iq[0]) > 0.5 and np.abs(iq[330]) < 0.1, (abs(iq[0]), abs(iq[330])))
    # a 0 bit's pulse is long, so at 500 us into a leading 0 the carrier is still on
    iq0 = T.ook_iq(T.bits_to_pulses('0', PWM), PWM, rate=1000000)
    check('a 0 bit holds the carrier on for the LONG width', np.abs(iq0[500]) > 0.5 and np.abs(iq0[1000]) < 0.1,
          (abs(iq0[500]), abs(iq0[1000])))
    rep = T.ook_iq(T.bits_to_pulses(BITS, PWM), PWM, repeats=3, rate=1000000)
    check('three repeats are three times as long', abs(len(rep) - 3 * len(iq)) <= 3, (len(rep), len(iq)))
    tone = T.tone_iq(offset_hz=10000, secs=0.01, rate=1000000)
    check('the signal generator makes a steady carrier',
          len(tone) == 10000 and np.allclose(np.abs(tone), 0.5, atol=1e-3), len(tone))
    # Job 404 reworded this refusal to count in millions and to say what the limit is, and this assertion was
    # left asking for the old wording - so it has been red since then while the rail itself worked. What is
    # worth asserting is that it refuses AND tells you both numbers.
    refuses('an absurdly long synthesis is refused rather than eating memory',
            lambda: T.tone_iq(secs=1e9, rate=10 ** 9), 'million samples')
    try:
        T.tone_iq(secs=1e9, rate=10 ** 9)
        check('...and the refusal says what was asked for and what is allowed', False, 'it did not refuse')
    except T.Refused as exc:
        check('...and the refusal says what was asked for and what is allowed',
              'would need' in str(exc) and 'the limit is' in str(exc), str(exc)[:90])

# ===========================================================================
# no transmit-capable radio here: that is the expected state
# ===========================================================================
check('this kit reports no transmit-capable radio', T.tx_devices() == [], T.tx_devices())

if have_np:
    iq = T.ook_iq(T.bits_to_pulses(BITS, PWM), PWM, rate=1000000)
    refuses('a real send refuses with no TX radio, and says why',
            lambda: T.send(iq, 433.92), 'no radio with a transmit channel')
    refuses('an out-of-band send is refused BEFORE the radio is considered',
            lambda: T.send(iq, 121.5), 'not a band')
    d = tempfile.mkdtemp(prefix='tx-test-')
    try:
        T.AUDIT = os.path.join(d, 'tx-audit.log')
        r = T.send(iq, 433.92, dry_run=True, kind='send', detail='24 bits OOK_PWM', repeats=1)
        check('a dry run validates without transmitting', r['sent'] is False and r['dry_run'] is True, r)
        check('a dry run still reports the checked frequency and length',
              r['mhz'] == 433.92 and 0 < r['secs'] < 0.2, r)
        tailed = T.audit_tail(5, path=T.AUDIT)
        check('every emission attempt is in the audit log', len(tailed) == 1, tailed)
        check('the log says what was sent, where, and for how long',
              tailed[0]['kind'] == 'send:dry-run' and tailed[0]['mhz'] == 433.92
              and '24 bits' in tailed[0]['detail'] and tailed[0]['secs'] > 0, tailed[0])
        check('the log is one JSON object per line, so a report can read it',
              open(T.AUDIT).read().count('\n') == 1)

        # replaying a capture
        cap = S.assess(S.parse_analyzer(EV1527_BLOCK))
        cap['mhz'] = 433.92
        rr = T.replay_capture(cap, repeats=3, dry_run=True)
        check('a fixed-code capture can be rebuilt and replayed', rr['dry_run'] is True and rr['mhz'] == 433.92, rr)
        logged = T.audit_tail(5, path=T.AUDIT)[-1]
        check('the replay names the code in the log', '8e 1c b4' in logged['detail'], logged)

        roll = dict(cap, proved='rolling', repeats='rolling')
        refuses('replaying a ROLLING capture is refused as pointless, not attempted',
                lambda: T.replay_capture(roll, dry_run=True), 'rolling code')
        refuses('a capture with no bits is refused',
                lambda: T.replay_capture(dict(cap, rows=[]), dry_run=True), 'no sliced bits')
        refuses('something that is not a capture is refused',
                lambda: T.replay_capture('nope', dry_run=True), 'not a capture')
    finally:
        shutil.rmtree(d, ignore_errors=True)

# ===========================================================================
# what is deliberately absent: the policy is in the docstring, so check the CODE
# ===========================================================================
import ast                                                                    # noqa: E402

tree = ast.parse(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'share', 'txlib.py')).read())
names = {n.name.lower() for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
for bad in ('jam', 'jammer', 'hopper', 'gps_sim', 'gpssim', 'adsb_tx', 'adsbtx', 'epirb', 'same_tx', 'p25_tx',
            'vor_tx', 'brute', 'bruteforce'):
    check('no %s() is built here' % bad, not any(bad in n for n in names), sorted(n for n in names if bad in n))
check('the module defines only the synthesis, the rails and the radio',
      'send' in names and 'ook_iq' in names and 'check_band' in names, sorted(names))
check('replay refuses rolling codes rather than offering a brute force',
      'replay_capture' in names and not any('brute' in n for n in names))

print('\nALL PASS' if ok else '\nSOME FAILED')
sys.exit(0 if ok else 1)
