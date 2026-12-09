# SPDX-License-Identifier: GPL-3.0-or-later
"""Fixed-code families: the named-field build and edit, and rtl_433 reading back exactly what we built.

The interesting test is the last block. Our encoder's frames go to a file and rtl_433 - which knows nothing
about this module - slices them: the bits it recovers must be the bits we put in, at every unit a real remote
might use. That is what stands in for a datasheet figure we could not read.
"""
import os
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the checkout this test is in
import os, shutil, subprocess, sys, tempfile
sys.path.insert(0, (REPO + '/share'))
import families, txcheck, txlib
ok = True


def check(n, c, i=''):
    global ok
    ok = ok and bool(c)
    print(('PASS ' if c else 'FAIL ') + n + (' | ' + str(i) if i != '' else ''))


# ---------------------------------------------------------------- the table itself
fams = families.families()
check('five families offered', len(fams) == 5, [f['key'] for f in fams])
check('each says where its shape came from', all(f['source'] for f in fams))
check('NO family claims a published unit any more (an x1527 unit is set per remote by a resistor)',
      [f['key'] for f in fams if f['unit_us']] == [], [(f['key'], f['unit_us']) for f in fams])
check('EV1527 is 24 bits: 20 of ID and 4 of button',
      [(f['key'], f['bits']) for f in fams if f['key'] == 'ev1527'] == [('ev1527', 24)]
      and [x['bits'] for x in next(f for f in fams if f['key'] == 'ev1527')['fields']] == [20, 4])
check('EV1527 and PT2262 are keyed by pulse WIDTH (the 3 Dec 2026 correction)',
      [f['mod'] for f in fams if f['key'] in ('ev1527', 'pt2262')] == ['OOK_PWM', 'OOK_PWM'])
check('...and only those two say an independent decoder has read them back',
      sorted(f['key'] for f in fams if f['verified']) == ['ev1527', 'pt2262'],
      [(f['key'], bool(f['verified'])) for f in fams])

# ---------------------------------------------------------------- building from values
try:
    families.build('ev1527', fields={'id': 0xA5A5A, 'button': 1})
    check('EV1527 with no unit given is refused (nothing is invented)', False)
except families.Unknown as exc:
    check('EV1527 with no unit given is refused (nothing is invented)', 'microseconds' in str(exc), str(exc)[:60])
r = families.build('ev1527', fields={'id': 0xA5A5A, 'button': 1}, unit_us=340)
check('built from named fields', r['bits'] == format(0xA5A5A, '020b') + '0001', r['bits'])
check('...the detail names the family and the fields', 'EV1527' in r['detail'] and 'button 1' in r['detail'],
      r['detail'])
check('...and says where the timing came from', 'unit you gave' in r['timing'], r['timing'])
check('...24 bits and then the closing sync pulse', len(r['pulses']) == 25 and r['pulses'][-1] == (340, 0),
      (len(r['pulses']), r['pulses'][-1]))
check('...a 1 goes out as a LONG pulse and a 0 as a short one ("short pulse is 0, long pulse is 1")',
      r['pulses'][0] == (1020, 340) and r['pulses'][1] == (340, 1020), r['pulses'][:2])
check('...with 31 units of silence after the closing pulse', txlib.inter_frame_us(r['flex']) == 31 * 340,
      txlib.inter_frame_us(r['flex']))
check('...and rtl_433 is expected to slice the inverse, plus the closing pulse as a 25th bit',
      r['slices_as'] == families.flip(r['bits']) + '1', r['slices_as'])
r2 = families.build('ev1527', code='a5a5a1', unit_us=340)
check('the same frame from a hex code', r2['bits'] == r['bits'])
r3 = families.build('ev1527', bits=r['bits'], unit_us=340)
check('...and from the bits themselves', r3['bits'] == r['bits'])

for key, kw, why in (('ev1527', {'code': 'ffffffff', 'unit_us': 340}, 'a code too big for the frame'),
                     ('ev1527', {'bits': '0101', 'unit_us': 340}, 'the wrong number of bits'),
                     ('ev1527', {'fields': {'id': 1}, 'unit_us': 340}, 'a missing field'),
                     ('ev1527', {'fields': {'id': 0, 'button': 99}, 'unit_us': 340}, 'a field value too big'),
                     ('ev1527', {'code': 'zz', 'unit_us': 340}, 'a code that is not hex'),
                     ('nosuch', {'code': '1'}, 'a family we do not have'),
                     ('pt2262', {'code': '1'}, 'a family with no unit given'),
                     ('came12', {'code': '1', 'unit_us': 4}, 'a unit no remote would use')):
    try:
        families.build(key, **kw)
        check('%s is refused' % why, False)
    except families.Unknown:
        check('%s is refused' % why, True)

check('a family with no published unit builds when given one',
      families.build('pt2262', code='abcdef', unit_us=350)['flex']['s'] == 350)

# ---------------------------------------------------------------- the field edit, which is the point
b = r['bits']
f = families.fields_of('ev1527', b)
check('the fields read back out', f['id']['value'] == 0xA5A5A and f['button']['value'] == 1, f)
b2 = families.set_field('ev1527', b, 'button', 8)
check('one field changes and the identity does not',
      families.fields_of('ev1527', b2)['id']['value'] == 0xA5A5A
      and families.fields_of('ev1527', b2)['button']['value'] == 8)
check('...and only those four bits moved', sum(1 for x, y in zip(b, b2) if x != y) <= 4,
      sum(1 for x, y in zip(b, b2) if x != y))
try:
    families.set_field('ev1527', b, 'nosuch', 1)
    check('a field it does not have is refused', False)
except families.Unknown:
    check('a field it does not have is refused', True)

# A capture in the shape the Remotes screen stores one: family NAME in 'family', key in 'family_key', rows in
# rtl_433's polarity (the inverse of the chip's bits, the closing pulse as a 25th bit), flex from the analyser.
CAP = {'family': 'EV1527 / RT1527 / HS1527 (24-bit)', 'family_key': 'ev1527', 'mhz': 433.92, 'proved': 'fixed',
       'rows': [{'bits': 25, 'binary': families.flip(b) + '1'}, {'bits': 24, 'binary': families.flip(b)}],
       'flex': {'m': 'OOK_PWM', 's': 320, 'l': 960, 'g': 961, 'r': 9921}}
check('a real-shaped capture reads back as the chip\'s own bits', families.capture_logical(CAP, 'ev1527') == b,
      families.capture_logical(CAP, 'ev1527'))
c = families.from_capture(CAP)
check('a capture builds with ITS OWN timing', c['flex']['s'] == 320 and 'capture' in c['timing'], c['timing'])
check('...and the same silence after each word that the remote left (r - 1)',
      txlib.inter_frame_us(c['flex']) == 9920, txlib.inter_frame_us(c['flex']))
c2 = families.from_capture(CAP, field='button', value=2)
check('...and one button can be changed on it', families.fields_of('ev1527', c2['bits'])['button']['value'] == 2
      and families.fields_of('ev1527', c2['bits'])['id']['value'] == 0xA5A5A)
check('...which the detail says out loud', 'changed to 2' in c2['detail'], c2['detail'])
check('...keeping the capture\'s timing', c2['flex']['s'] == 320)
check('the same capture could be an EV1527 or a PT2262: the same waveform, and only one has a button',
      families.could_be(CAP) == ['ev1527', 'pt2262'], families.could_be(CAP))
check('...and read as a PT2262 it is the same 24 bits', families.from_capture(CAP, family='pt2262')['bits'] == b)
PPM = dict(CAP, flex={'m': 'OOK_PPM', 's': 320, 'l': 960, 'g': 961, 'r': 9921})
check('a capture keyed by the GAP is not an x1527 remote, whatever its length', families.could_be(PPM) == [],
      families.could_be(PPM))
for bad, why in (({'family_key': 'ev1527', 'rows': [], 'flex': {}}, 'a capture with no sliced bits'),
                 ({'family_key': 'keeloq', 'rows': [{'bits': 66, 'binary': '0' * 66}]},
                  'a family this module cannot build'),
                 (dict(CAP, proved='rolling'), 'a rolling capture'),
                 (PPM, 'a gap-keyed capture read as EV1527'),
                 (dict(CAP, flex={'m': 'OOK_PWM', 's': 320, 'l': 640, 'g': 641, 'r': 9921}),
                  'a 1:2 pulse-width capture read as EV1527 (its long pulse is three short ones)'),
                 (dict(CAP, rows=[{'bits': 25, 'binary': families.flip(b) + '0'}]),
                  'a 25-bit capture whose last bit is not the closing pulse')):
    try:
        families.from_capture(bad)
        check('%s is refused' % why, False)
    except families.Unknown as exc:
        check('%s is refused' % why, True, str(exc)[:70])

# ---------------------------------------------------------------- rtl_433 reads back what we built
def through_rtl(r, mhz=433.92):
    iq = txlib.ook_iq(r['pulses'], r['flex'], repeats=4)
    return txcheck.check(iq, mhz, bits=r['slices_as'])


def named(iq, decoders, mhz=433.92):
    """rtl_433's own NAMED decoders, only the ones asked for, on our samples: [{model, id, cmd, data}, ...]."""
    d = tempfile.mkdtemp(prefix='fam-named-')
    try:
        n = 'frame_%gM_1000k.cu8' % mhz
        txcheck.iq_to_cu8(iq).tofile(os.path.join(d, n))
        cmd = [txcheck.RTL433, '-r', n]
        for k in decoders:
            cmd += ['-R', str(k)]
        out = subprocess.run(cmd + ['-F', 'json'], capture_output=True, text=True, timeout=60, cwd=d).stdout
        import json
        return [json.loads(x) for x in out.splitlines() if x.startswith('{')]
    finally:
        shutil.rmtree(d, ignore_errors=True)


AKHAN, GENERIC = 48, 30          # rtl_433's HS1527 (Akhan 100F14) and SC226x/EV1527 (Generic-Remote) decoders

if not txcheck.have_rtl433():
    print('SKIP rtl_433 is not here, so the independent check cannot run')
else:
    # THE STRONG CHECK. Decoders written by other people from real remotes, told nothing about this module,
    # name the chip and read the fields we put in. Each claims only its own window of timings (Akhan 316 us
    # +/- 80, Generic-Remote 464 +/- 200), so the unit is chosen inside it.
    for unit in (320, 340, 360):
        r = families.build('ev1527', fields={'id': 0x5A3C9, 'button': 2}, unit_us=unit)
        got = named(txlib.ook_iq(r['pulses'], r['flex'], repeats=4), [AKHAN])
        ids = sorted({(g.get('model'), str(g.get('id')), str(g.get('data'))) for g in got})
        check('rtl_433\'s HS1527 decoder reads our EV1527 at %d us as ID 0x5a3c9, button 2' % unit,
              ids == [('Akhan-100F14', '369609', '0x2 (Unlock)')] or ids == [('Akhan-100F14', '0x5a3c9', '0x2 (Unlock)')],
              ids)
    r = families.build('ev1527', fields={'id': 0x5A3C9, 'button': 2}, unit_us=464)
    got = named(txlib.ook_iq(r['pulses'], r['flex'], repeats=4), [GENERIC])
    check('...and its SC226x/EV1527 decoder reads it at 464 us as house code 0x5a3c, command 0x92',
          sorted({(g.get('model'), g.get('id'), g.get('cmd')) for g in got}) == [('Generic-Remote', 0x5A3C, 0x92)],
          [(g.get('model'), g.get('id'), g.get('cmd')) for g in got])
    r = families.build('pt2262', code='abcdef', unit_us=464)
    got = named(txlib.ook_iq(r['pulses'], r['flex'], repeats=4), [GENERIC])
    check('a PT2262 frame is read by the same decoder as house code 0xabcd, command 0xef',
          sorted({(g.get('model'), g.get('id'), g.get('cmd')) for g in got}) == [('Generic-Remote', 0xABCD, 0xEF)],
          [(g.get('model'), g.get('id'), g.get('cmd')) for g in got])
    # A remote keyed by hand from the decoders' own description - NOT by this module - through the analyser and
    # the Remotes screen's reader, at a unit where rtl_433 hears one long package (300 us) and one where it hears
    # a package per word (400 us). The capture must read back as the chip's bits, and a button changed on it
    # must be read by the HS1527 decoder as that remote's ID with the new button.
    import numpy as np, subghz
    chip = format(0x5A3C9, '020b') + '0100'
    for unit in (300, 340, 400):
        k = []
        for _ in range(6):
            k += [(True, unit * 1e-6), (False, 31 * unit * 1e-6)]
            for x in chip:
                k += [(True, (3 if x == '1' else 1) * unit * 1e-6), (False, (1 if x == '1' else 3) * unit * 1e-6)]
        iq = np.concatenate([np.zeros(20000, dtype=np.complex64), txlib.keying_iq(k, amp=0.6),
                             np.zeros(20000, dtype=np.complex64)])
        d = tempfile.mkdtemp(prefix='fam-remote-')
        try:
            txcheck.iq_to_cu8(iq).tofile(os.path.join(d, 'frame_433.92M_1000k.cu8'))
            a = txcheck.run_inside(d, txcheck.analyser_cmd, 'frame_433.92M_1000k.cu8', 60)
        finally:
            shutil.rmtree(d, ignore_errors=True)
        recs = [x for x in subghz.analyse_text((a.stdout or '') + '\n' + (a.stderr or ''), 433.92) if x.get('bits')]
        cap = dict(max(recs, key=lambda x: x['bits']), proved='fixed')
        check('a remote keyed from the published description at %d us is read by the Remotes screen as EV1527'
              % unit, cap.get('family_key') == 'ev1527', (cap.get('family'), cap.get('bits'), cap.get('flex_spec')))
        check('...its capture reads back as the chip\'s own bits', families.capture_logical(cap, 'ev1527') == chip,
              (capture_rows := [x['bits'] for x in cap.get('rows') or []], families.capture_logical(cap, 'ev1527')))
        check('...and the screen shows the chip\'s ID and button, not their inverse',
              cap.get('fields', {}).get('id') == chip[:20] and cap.get('fields', {}).get('button') == '0100',
              cap.get('fields'))
        e = families.from_capture(cap, field='button', value=8)
        if 314 <= e['flex']['s'] <= 366:
            got = named(txlib.ook_iq(e['pulses'], e['flex'], repeats=4), [AKHAN])
            check('...and with its button changed to 8, the HS1527 decoder reads that remote\'s ID with button 8',
                  sorted({(g.get('model'), str(g.get('id')), str(g.get('data'))) for g in got})
                  in ([('Akhan-100F14', '369609', '0x8 (Alarm)')], [('Akhan-100F14', '0x5a3c9', '0x8 (Alarm)')]),
                  [(g.get('model'), g.get('id'), g.get('data')) for g in got])
        got = through_rtl(e)
        check('...and the analyser slices the edited frame exactly as a remote with that button would be sliced',
              got.get('match') is True, [c for c in got.get('codes') or [] if c['bits']][:2])
    # the round trip through the analyser at the units a real remote might use: the weaker check, kept because
    # it runs where no named decoder's window reaches
    for unit in (250, 275, 320, 400, 500):
        r = families.build('ev1527', fields={'id': 0xA5A5A, 'button': 1}, unit_us=unit)
        got = through_rtl(r)
        check('rtl_433 slices our EV1527 back exactly at %d us' % unit, got.get('match') is True,
              [c for c in (got.get('codes') or []) if c['bits'] >= 20][:1])
    r = families.build('pt2262', code='abcdef', unit_us=350)
    got = through_rtl(r)
    check('a PT2262-shaped frame reads back exactly too', got.get('match') is True, got.get('codes'))
    r = families.build('ht12e', code='a5a', unit_us=400)
    got = through_rtl(r)
    check('an HT12E-shaped frame slices back as built (self-consistency only: no decoder that knows HT12E '
          'remotes has read it, and the family says so)', got.get('match') is True and not r['verified'],
          got.get('codes'))

print('ALL PASS' if ok else 'SOME FAILED')
sys.exit(0 if ok else 1)
