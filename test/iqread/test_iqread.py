# SPDX-License-Identifier: GPL-3.0-or-later
"""Reading a raw recording back as a remote: what it accepts, what it refuses, and whether it finds the frame.

The end-to-end check builds a recording that looks exactly like one of the kit's own - the same name shape, the
same 2-channel 16-bit WAV - from a frame whose bits we chose, and requires the read to come back with those
bits. The Security+ case requires rtl_433's own named decoder to claim it, which is the identification that
makes a recorded press worth having.
"""
import os
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the checkout this test is in
import os, shutil, sys, tempfile, wave
sys.path.insert(0, (REPO + '/share'))
import numpy as np
import families, iqread, secplus, txcheck, txlib
ok = True


def check(n, c, i=''):
    global ok
    ok = ok and bool(c)
    print(('PASS ' if c else 'FAIL ') + n + (' | ' + str(i) if i != '' else ''))


D = tempfile.mkdtemp(prefix='iqread-test-')


def write_iq(iq, centre_hz, rate, when='20261201_083000'):
    """A recording in exactly the form digi-listen writes: baseband_<hz>Hz_<when>.wav, 2 channels, 16-bit."""
    p = os.path.join(D, 'baseband_%dHz_%s.wav' % (int(centre_hz), when))
    a = np.empty(iq.size * 2, dtype='<i2')
    a[0::2] = np.clip(np.real(iq) * 32000, -32768, 32767).astype('<i2')
    a[1::2] = np.clip(np.imag(iq) * 32000, -32768, 32767).astype('<i2')
    with wave.open(p, 'wb') as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(int(rate))
        w.writeframes(a.tobytes())
    return p


def quiet(secs, rate):
    return np.zeros(int(rate * secs), dtype=np.complex64)


# ---------------------------------------------------------------- the name carries the frequency
check('the frequency comes out of the file name', iqread.mhz_of('baseband_315000000Hz_20261201_0830.wav') == 315.0,
      iqread.mhz_of('baseband_315000000Hz_20261201_0830.wav'))
check('...and a sound recording has none', iqread.mhz_of('20261201_083000_162.55MHz_NFM.wav') is None)

# ---------------------------------------------------------------- what it refuses, and why
RATE = 1024000
fr = families.build('ev1527', fields={'id': 0xA5A5A, 'button': 1}, unit_us=320)
iq = np.concatenate([quiet(0.2, RATE), txlib.ook_iq(fr['pulses'], fr['flex'], repeats=5, rate=RATE),
                     quiet(0.2, RATE)])
good = write_iq(iq, 433920000, RATE)
info = iqread.look(good)
check('a raw recording is accepted', info['channels'] == 2 and info['bits'] == 16 and info['mhz'] == 433.92,
      {k: info[k] for k in ('channels', 'bits', 'rate', 'secs', 'mhz')})

mono = os.path.join(D, '20261201_083000_433.92MHz_AM.wav')
with wave.open(mono, 'wb') as w:
    w.setnchannels(1); w.setsampwidth(2); w.setframerate(48000)
    w.writeframes(np.zeros(48000, dtype='<i2').tobytes())
for path, why in ((mono, 'a sound recording'), (os.path.join(D, 'nope.wav'), 'a file that is not there')):
    try:
        iqread.look(path)
        check('%s is refused' % why, False)
    except iqread.Refused as exc:
        check('%s is refused, and says why' % why, len(str(exc)) > 20, str(exc)[:70])

noname = os.path.join(D, 'some_recording.wav')
shutil.copy(good, noname)
try:
    iqread.to_cu8(iqread.look(noname), D)
    check('a recording whose name has no frequency is refused', False)
except iqread.Refused as exc:
    check('a recording whose name has no frequency is refused', 'frequency' in str(exc), str(exc)[:60])

# ---------------------------------------------------------------- the conversion
cu8 = iqread.to_cu8(info, D)
check('it converts to the 8-bit I/Q rtl_433 reads', os.path.exists(cu8)
      and os.path.getsize(cu8) == info['frames'] * 2, (os.path.basename(cu8), os.path.getsize(cu8)))
check('...named with the frequency and rate rtl_433 takes from the name', '433.92M' in cu8 and '1024k' in cu8,
      os.path.basename(cu8))

# ---------------------------------------------------------------- the read, end to end
if not txcheck.have_rtl433():
    print('SKIP rtl_433 is not here, so the read cannot run')
else:
    r = iqread.read(good)
    frames = [x for x in r['records'] if x.get('bits')]
    check('the read finds packages in the recording', len(r['records']) >= 1, len(r['records']))
    # EV1527 is pulse-width keyed, so rtl_433 slices the inverse of the chip's bits with the closing sync pulse
    # as a 25th bit (families, 3 Dec 2026). The read must come back NAMED EV1527 with the chip's own ID and
    # button - which is the honest statement of what was recorded, not the raw sliced hex.
    ev = [x for x in frames if x.get('family_key') == 'ev1527']
    check('...read back as an EV1527 remote with the chip\'s own ID and button',
          any(x['fields'].get('id') == format(0xA5A5A, '020b') and x['fields'].get('button') == '0001' for x in ev),
          [(x.get('bits'), x.get('fields')) for x in ev[:3]])
    check('...and a line for the screen', '433.92 MHz' in r['summary'] and 'package' in r['summary'],
          r['summary'])
    check('...and the file it came from', r['file']['name'] == os.path.basename(good))

    # A Security+ press is the case that matters: the named decoder must claim it, because that identification
    # is the whole reason a recorded press is worth keeping.
    lv = []
    for c in (1000, secplus.bump(1000)):
        lv += secplus.levels(secplus.trinary(123456789), c, repeats=3)
    sp = np.concatenate([quiet(0.2, RATE),
                         txlib.keying_iq([(bool(o), us * 1e-6) for o, us in lv], rate=RATE, amp=0.6),
                         quiet(0.2, RATE)])
    spath = write_iq(sp, 315000000, RATE, when='20261201_084500')
    r2 = iqread.read(spath)
    models = sorted({str(n.get('model')) for n in r2['named']})
    check('a Security+ recording comes back NAMED by rtl_433', 'Secplus-v1' in models, models)
    rolls = sorted({int(n['rolling']) for n in r2['named'] if n.get('rolling') is not None})
    check('...with the counter of each press', rolls == [1000, 1002], rolls)
    check('...and the summary says it was named', 'Secplus-v1' in r2['summary'], r2['summary'])
    check('...and the same recording still gets its pulse analysis', len(r2['records']) >= 1, len(r2['records']))
    check('a burst of the same frame is counted, not listed many times',
          all(n.get('count', 1) >= 1 for n in r2['named']) and len(r2['named']) <= 4,
          [(n.get('model'), n.get('rolling'), n.get('count')) for n in r2['named']])

# ---------------------------------------------------------------- a temporary folder named like a format tag
# rtl_433 reads format tags out of the whole path it is given. A temporary folder whose random name carried a
# lone "i" (or q, am, fm, ook) made it read nothing out of a good recording - found in txcheck on 3 Dec 2026,
# and this module made its folder the same way. It runs rtl_433 from inside the folder now.
if txcheck.have_rtl433():
    real_mkdtemp, made = tempfile.mkdtemp, []
    hbase = real_mkdtemp(prefix='iqread-hostile-')
    try:
        for tail in ('6lkqgl_i', 'abcdef_q', 'abc_am_d', 'abcde_fm', 'ab_ook_c'):
            def fake(prefix='', suffix='', dir=None, tail=tail):
                made.append(os.path.join(hbase, prefix + tail + suffix))
                os.mkdir(made[-1])
                return made[-1]
            tempfile.mkdtemp = fake
            rh = iqread.read(good)
            got = [x for x in rh['records'] if x.get('family_key') == 'ev1527']
            check('a temporary folder named ...%s does not stop the recording being read' % tail,
                  any(x['fields'].get('id') == format(0xA5A5A, '020b') for x in got),
                  (made[-1], [x.get('fields') for x in got[:2]]))
    finally:
        tempfile.mkdtemp = real_mkdtemp
    check('...and each of those folders was used and removed', len(made) == 5 and not any(os.path.exists(m) for m in made), made)
    shutil.rmtree(hbase, ignore_errors=True)

shutil.rmtree(D, ignore_errors=True)
print('ALL PASS' if ok else 'SOME FAILED')
sys.exit(0 if ok else 1)
