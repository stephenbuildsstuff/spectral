# SPDX-License-Identifier: GPL-3.0-or-later
"""selfcheck: the kit proving, on the kit, that its own radio tools still work.

Every decoder and encoder in Spectral has tests - in the cloud, against synthetic signals, before it is deployed.
That says the code was right when it was built. It does not say the kit is right **now**: a module can be half
written by a job that was interrupted, numpy can be upgraded under us, an SD card can rot a file, rtl_433 can go
missing. In the field, before an engagement, the operator wants one press that answers "is this thing working?".

So each check here is a closed loop that needs no radio and no outside signal:

  * **Morse** - the transmit side builds the keying for a phrase and the receive side reads it back. Both halves
    have to agree, and the phrase has to come out exactly.
  * **Noise** - three seconds of noise must decode to NOTHING. A decoder that invents letters is worse than one
    that says nothing, so this check matters as much as the one above.
  * **VOR** - a bearing is synthesised for three known radials and must come back within a degree.
  * **Sub-GHz** - a real captured analyzer output (from the kit, job 374) must still be read as the same
    encoder family and the same bits.
  * **A transmit frame** - the TouchTunes frame is built and handed to rtl_433, which must read back the exact
    32 bits. This is the only check that needs another program, and it is skipped (not failed) if rtl_433 has
    gone away.
  * **The band guard** - the frequencies that must be refused are still refused, and the ones that are allowed
    are still allowed. A guard that has quietly stopped guarding is the worst failure in the set.
  * **The file rails** - the Files screen still refuses a path that climbs out of its folders.

Nothing here transmits, nothing opens a radio, and nothing is written outside a temporary file that is removed.
A check that cannot run says so ("skipped") rather than counting as a pass.
"""
import math
import time

PHRASE = 'CQ DE SPECTRAL K'
RADIALS = (0.0, 137.0, 270.0)
TT_WANT = '5d007887'            # TouchTunes On/off, PIN 000 - see brands.py
# Real rtl_433 analyzer output from the kit (job 374): a 24-bit fixed code from a gate remote.
SUBGHZ_FIXTURE = """Detected OOK package\tat 433.920 MHz
Analyzing pulses...
Total count:   48,  width: 20.00 ms
Pulse width distribution:
 [ 0] count:   36,  width:  320 us [318;322]
 [ 1] count:   12,  width:  960 us [957;963]
Gap width distribution:
 [ 0] count:   12,  width:  320 us [318;322]
 [ 1] count:   35,  width:  960 us [957;963]
Guessing modulation: Pulse Width Modulation with fixed period
Use a flex decoder with -X 'n=name,m=OOK_PWM,s=320,l=960,r=1964,g=0,t=640,y=0'
codes     : {24}8e1cb4
"""


class Skipped(Exception):
    """This check cannot run here (something it needs is absent). Not a failure."""


def _np():
    try:
        import numpy as np
    except ImportError:
        raise Skipped('numpy is not here')
    return np


# ---------------------------------------------------------------- the checks
def check_morse():
    """The transmit side's keying, read back by the receive side. Both halves must agree."""
    np = _np()
    try:
        import cwrx, txlib
    except ImportError as exc:
        raise Skipped('%s is not here' % str(exc).split("'")[-2] if "'" in str(exc) else 'a module is missing')
    rate, tone, wpm = cwrx.RATE, 700.0, 20
    keying = txlib.morse_keying(PHRASE, wpm)
    n = int(rate * (0.3 + sum(s for _, s in keying) + 0.4))
    env = np.zeros(n)
    i = int(rate * 0.3)
    for on, secs in keying:
        k = int(round(secs * rate))
        if on:
            env[i:min(n, i + k)] = 1.0
        i += k
    t = np.arange(n) / float(rate)
    d = cwrx.Decoder(tone=tone)
    audio = env * np.sin(2 * math.pi * tone * t) * 0.5
    for j in range(0, n, 4800):
        d.feed(audio[j:j + 4800])
    got = d.flush().strip()
    return got == PHRASE, '%r at %s wpm' % (got, d.wpm)


def check_morse_noise():
    """Noise must decode to nothing at all."""
    np = _np()
    try:
        import cwrx
    except ImportError:
        raise Skipped('cwrx is not here')
    d = cwrx.Decoder(tone=700.0)
    noise = np.random.default_rng(11).normal(0, 0.05, cwrx.RATE * 3)
    for j in range(0, len(noise), 4800):
        d.feed(noise[j:j + 4800])
    got = d.flush().strip()
    return got == '', 'three seconds of noise read as %r' % got


def check_vor():
    """Three known radials, back within a degree."""
    try:
        import vorrx
    except ImportError:
        raise Skipped('vorrx is not here')
    out = []
    for want in RADIALS:
        r = vorrx.bearing_from_audio(vorrx.synth(want, secs=1.0))
        off = abs((r['radial'] - want + 180) % 360 - 180)
        out.append('%g->%.1f' % (want, r['radial']))
        if off > 1.0:
            return False, 'radial %g read as %.1f (%.1f degrees out)' % (want, r['radial'], off)
    return True, ', '.join(out)


def check_subghz():
    """A real capture from this kit must still be read the same way."""
    try:
        import subghz
    except ImportError:
        raise Skipped('subghz is not here')
    recs = subghz.analyse_text(SUBGHZ_FIXTURE, 433.92) or []
    rec = next((r for r in recs if r.get('bits')), None)
    if not rec:
        return False, 'the stored capture no longer slices at all'
    code = (rec.get('code_hex') or '').replace(' ', '')
    return rec.get('bits') == 24 and code == '8e1cb4', '%s bits, code %s' % (rec.get('bits'), code or 'none')


def check_tx_frame():
    """The TouchTunes frame, decoded back by rtl_433. Needs rtl_433; skipped if it is gone."""
    try:
        import brands, txcheck, txlib
    except ImportError:
        raise Skipped('the transmit modules are not here')
    if not txcheck.have_rtl433():
        raise Skipped('rtl_433 is not here')
    fr = brands.build('touchtunes', 'onoff', pin=0)
    iq = txlib.ook_iq(fr['pulses'], fr['flex'], repeats=2)
    r = txcheck.check(iq, fr['mhz'], bits=fr['bits'])
    got = ', '.join('%d bits %s' % (c['bits'], c['hex']) for c in (r.get('codes') or [])[:1]) or 'nothing'
    return bool(r.get('match')) and (r.get('want') or {}).get('hex') == TT_WANT, 'rtl_433 read %s' % got


def check_band_guard():
    """The frequencies that must be refused are still refused."""
    try:
        import txlib
    except ImportError:
        raise Skipped('txlib is not here')
    must_refuse = (121.5, 118.5, 156.8, 155.0, 162.55, 462.6, 1090.0, 43.392)
    must_allow = (315.0, 433.92, 915.0, 144.39, 7.05)
    for mhz in must_refuse:
        try:
            txlib.check_band(mhz)
            return False, '%g MHz is NOT refused any more' % mhz
        except txlib.Refused:
            pass
    for mhz in must_allow:
        try:
            txlib.check_band(mhz)
        except txlib.Refused:
            return False, '%g MHz is refused but should be allowed' % mhz
    return True, '%d refused, %d allowed, as they should be' % (len(must_refuse), len(must_allow))


def check_files():
    """The Files screen still refuses a path that climbs out of its folders."""
    try:
        import digifiles
    except ImportError:
        raise Skipped('digifiles is not here')
    for name in ('../../etc/passwd', '/etc/passwd', '..', 'x\x00y'):
        try:
            digifiles.safe_path('notes', name)
            return False, '%r is NOT refused any more' % name[:20]
        except digifiles.Denied:
            pass
    return True, 'four ways out of the folder, all refused'


def check_radios():
    """What radios are here - a reading, not a pass or fail, so it never fails the set."""
    try:
        import txlib
    except ImportError:
        raise Skipped('txlib is not here')
    tx = txlib.tx_devices()
    return True, ('transmit: %s' % ', '.join(d['label'] for d in tx)) if tx else 'no transmit-capable radio (expected)'


CHECKS = [
    ('morse', 'Morse: built and read back', check_morse),
    ('noise', 'Morse: noise reads as nothing', check_morse_noise),
    ('vor', 'VOR: three known bearings', check_vor),
    ('subghz', 'Sub-GHz: a stored capture still reads', check_subghz),
    ('txframe', 'Transmit: a frame decoded back by rtl_433', check_tx_frame),
    ('bands', 'The transmit band guard', check_band_guard),
    ('files', 'The Files screen rails', check_files),
    ('radios', 'Radios present', check_radios),
]


def run_all(only=None, report=None):
    """Run every check. `report(item)` is called as each one finishes, for a screen that fills as it goes."""
    out = []
    for key, label, fn in CHECKS:
        if only and key not in only:
            continue
        t0 = time.time()
        try:
            ok, detail = fn()
            item = {'key': key, 'label': label, 'ok': bool(ok), 'detail': str(detail)[:160]}
        except Skipped as exc:
            item = {'key': key, 'label': label, 'ok': None, 'detail': 'skipped: %s' % str(exc)[:80]}
        except Exception as exc:
            item = {'key': key, 'label': label, 'ok': False,
                    'detail': '%s: %s' % (type(exc).__name__, str(exc)[:110])}
        item['secs'] = round(time.time() - t0, 2)
        out.append(item)
        if report:
            try:
                report(item)
            except Exception:
                pass
    return out


def summary(items):
    """One line for the screen."""
    items = items or []
    bad = [i for i in items if i.get('ok') is False]
    skipped = [i for i in items if i.get('ok') is None]
    good = [i for i in items if i.get('ok') is True]
    if bad:
        return '%d of %d FAILED: %s' % (len(bad), len(items), ', '.join(i['label'] for i in bad))
    if skipped:
        return 'all %d that could run passed; %d skipped (%s)' % (
            len(good), len(skipped), ', '.join(i['key'] for i in skipped))
    return 'all %d passed' % len(good)
