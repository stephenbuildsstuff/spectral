# SPDX-License-Identifier: GPL-3.0-or-later
"""samerx (off the kit, no radio): SAME weather and emergency alert headers read from made-up sound. The test
makes its own bursts (47 CFR 11.31: 520.83 baud, 2083.3/1562.5 Hz, low bit first, sixteen 0xAB then the header,
three times), so the decoder is checked against the rule, and against multimon-ng's EAS decoder where that is
installed (a decoder we did not write reads the same sound). All place codes and the station are made up.
Run: python3 test/same/test_samerx.py"""
import os
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the checkout this test is in
import shutil, subprocess, sys, tempfile, calendar
import numpy as np
sys.path.insert(0, REPO + '/share')
import samerx as S

ok = True
def check(name, cond, info=''):
    global ok; ok = ok and bool(cond); print(('PASS ' if cond else 'FAIL ') + name + (' ' + str(info) if info != '' else ''))

RATE = 48000
def burst(text, rate=RATE, flip=None):
    """One burst as sound. flip: (character index, bit) to send wrong, as a fade would."""
    data = bytearray(b'\xab' * 16 + text.encode('ascii'))
    if flip:
        data[16 + flip[0]] ^= 1 << flip[1]
    bits = [(byte >> k) & 1 for byte in data for k in range(8)]
    spb = rate / S.BAUD
    n = int(len(bits) * spb)
    which = np.minimum((np.arange(n) / spb).astype(int), len(bits) - 1)
    f = np.where(np.array(bits)[which] == 1, S.MARK, S.SPACE)
    return 0.5 * np.sin(2 * np.pi * np.cumsum(f) / rate)
def silence(secs, rate=RATE):
    return np.zeros(int(secs * rate))
def tone(secs, rate=RATE):
    return 0.5 * np.sin(2 * np.pi * S.TONE * np.arange(int(secs * rate)) / rate)
def alert(text, flips=(None, None, None), rate=RATE, eom=True):
    parts = [silence(0.7, rate)]
    for fl in flips:
        parts += [burst(text, rate, fl), silence(1.0, rate)]
    parts += [tone(8, rate), silence(1.0, rate)]
    if eom:
        for _ in range(3):
            parts += [burst('NNNN', rate), silence(1.0, rate)]
    return np.concatenate(parts + [silence(5.0, rate)])
def noisy(x, snr_db, seed=1):
    rng = np.random.default_rng(seed)
    p = np.mean(x[np.abs(x) > 0] ** 2)
    return x + rng.normal(0, np.sqrt(p / 10 ** (snr_db / 10)), len(x))
def run(x, now, chunk=4096):
    got = []
    d = S.Decoder(RATE, on_alert=got.append, clock=lambda: now)
    pcm = (np.clip(x, -1, 1) * 32767).astype('<i2').tobytes()
    for i in range(0, len(pcm), chunk * 2):
        d.feed(pcm[i:i + chunk * 2])
    return d, got

# made up: a tornado warning for two counties of state 08, 45 minutes, day 346 at 18:15 UTC, station KXYZ/NWS
NOW = calendar.timegm((2026, 12, 12, 18, 20, 0))
TOR = 'ZCZC-WXR-TOR-008031-008005+0045-3461815-KXYZ/NWS-'
RWT = 'ZCZC-WXR-RWT-008031+0015-3461810-KXYZ/NWS-'

# --- the header's meaning ---
a = S.parse(TOR, NOW)
check('a header parses: who, what, where', a and (a['org'], a['event'], a['event_name'], a['areas'], a['states'], a['station']) ==
      ('WXR', 'TOR', 'Tornado Warning', ['008031', '008005'], ['CO'], 'KXYZ/NWS'), a)
check('...and when: issued 18:15 UTC that day, in force 45 minutes', a['issued'] == calendar.timegm((2026, 12, 12, 18, 15, 0)) and a['expires'] - a['issued'] == 2700)
check('kinds: warning, watch, statement, test', [S.kind_of(e) for e in ('TOR', 'TOA', 'SVS', 'RWT', 'EVI', 'CAE')] ==
      ['warning', 'watch', 'statement', 'test', 'warning', 'warning'])
check('an unknown event still parses, and says its code', S.parse(TOR.replace('TOR', 'XYW'), NOW)['event_name'] == 'Alert (XYW)')
check('not a header: nothing', all(S.parse(t, NOW) is None for t in ('', 'ZCZC-WXR-TOR-08031+0045-3461815-KXYZ/NWS-', TOR[:-1], TOR.replace('3461815', '3992515'))))
jan = S.parse('ZCZC-WXR-WSW-008031+0600-3652350-KXYZ/NWS-', calendar.timegm((2027, 1, 1, 0, 5, 0)))
check('the year is the one nearest to now (a header has none)', jan['issued'] == calendar.timegm((2026, 12, 31, 23, 50, 0)))

# --- the vote ---
bad1, bad2 = TOR.replace('TOR', 'TOP'), TOR.replace('0045', '0055')
check('two alike win', S.vote([TOR, bad1, TOR]) == ('voted', TOR))
check('three unlike are voted bit by bit', S.vote([bad1, bad2, TOR.replace('KXYZ', 'KXYX')]) == ('voted', TOR))
check('one good burst alone is used, and marked', S.vote(['ZCZC-garbage', TOR]) == ('once', TOR))
check('nothing well formed: nothing', S.vote(['ZCZC-WXR-T', 'x']) == (None, None))

# --- sound ---
d, got = run(alert(TOR), NOW)
check('a clean alert is read, once', len(got) == 1 and got[0]['raw'] == TOR and got[0]['conf'] == 'voted', [g['raw'] for g in got])
check('...its attention tone and its end are noticed', d.tone_at == NOW and d.eom_at == NOW)
check('...and it is in force', [x['event'] for x in d.active(NOW)] == ['TOR'] and d.active(NOW + 3000) == [])
for snr in (20, 10, 6):
    d, got = run(noisy(alert(TOR), snr), NOW)
    check('read through noise at %d dB' % snr, len(got) == 1 and got[0]['raw'] == TOR, [g['raw'] for g in got])
d, got = run(noisy(alert(TOR, flips=((9, 1), (30, 3), (41, 0))), 15), NOW)
check('three bursts each with a different wrong bit: voted right', len(got) == 1 and got[0]['raw'] == TOR, [g['raw'] for g in got])
d, got = run(noisy(alert(TOR, flips=((9, 1), None, None)), 15), NOW)
check('one burst wrong, two right: right', len(got) == 1 and got[0]['raw'] == TOR)
x = np.concatenate([silence(0.5), burst(TOR), silence(16)])
d, got = run(x, NOW)
check('one burst only (the others lost): used, marked "once"', len(got) == 1 and got[0]['conf'] == 'once')
d, got = run(np.concatenate([alert(RWT), alert(TOR)]), NOW)
check('a weekly test and then a warning: both, the warning first in force', [g['event'] for g in got] == ['RWT', 'TOR'] and
      [x['event'] for x in d.active(NOW)] == ['TOR', 'RWT'])
d, got = run(np.concatenate([alert(TOR), alert(TOR)]), NOW)
check('the same alert repeated is one alert', len(got) == 1)
rng = np.random.default_rng(7)
d, got = run(rng.normal(0, 0.3, RATE * 60), NOW)
check('a minute of noise: nothing', got == [] and d.tone_at is None)
t = np.arange(RATE * 30) / RATE
voice = 0.4 * np.sin(2 * np.pi * 180 * t) * (1 + np.sin(2 * np.pi * 3 * t)) + 0.2 * np.sin(2 * np.pi * (700 + 300 * np.sin(2 * np.pi * 0.7 * t)) * t)
d, got = run(voice, NOW)
check('a voice-like sound: nothing, and no attention tone', got == [] and d.tone_at is None)
d, got = run(np.concatenate([silence(1), tone(2), silence(2)]), NOW)
check('a short 1050 Hz note is not the attention tone', d.tone_at is None)
long = 'ZCZC-WXR-SVR-' + '-'.join('0080%02d' % (2 * k + 1) for k in range(31)) + '+0100-3461815-KXYZ/NWS-'
d, got = run(noisy(alert(long), 15), NOW)
check('the longest header, 31 areas', len(got) == 1 and len(got[0]['areas']) == 31)

# --- a decoder we did not write reads the same sound ---
mm = shutil.which('multimon-ng')
if mm:
    tmp = tempfile.mkdtemp()
    x = noisy(alert(TOR, rate=22050), 20)
    open(tmp + '/a.raw', 'wb').write((np.clip(x, -1, 1) * 32767).astype('<i2').tobytes())
    out = subprocess.run([mm, '-q', '-t', 'raw', '-a', 'EAS', tmp + '/a.raw'], capture_output=True, text=True, timeout=60).stdout
    check("multimon-ng's EAS decoder reads our burst the same", TOR in out and 'NNNN' in out, out.strip().splitlines()[:2])
else:
    print('SKIP-PART multimon-ng is not installed: the cross-check was not run')
print('ALL PASS' if ok else 'SOME FAILED'); sys.exit(0 if ok else 1)
