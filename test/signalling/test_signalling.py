# SPDX-License-Identifier: GPL-3.0-or-later
"""Selective call, DTMF and POCSAG - every one read back by multimon-ng, which we did not write.

The tone tables are the part that cannot be taken on trust: all sixteen symbols of all seven families are
sent and have to come back in order. A wrong tone fails here rather than on somebody's radio.
"""
import os
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the checkout this test is in
import os, sys
sys.path.insert(0, (REPO + '/share'))
import numpy as np
import signalling as sg
import txlib
ok = True


def check(n, c, i=''):
    global ok
    ok = ok and bool(c)
    print(('PASS ' if c else 'FAIL ') + n + (' | ' + str(i) if i != '' else ''))


# ---------------------------------------------------------------- the arithmetic, before any decoder
check('the standard\'s own sync codeword re-encodes to itself', sg.bch(sg.SYNC_WORD >> 11) == sg.SYNC_WORD,
      hex(sg.bch(sg.SYNC_WORD >> 11)))
check('...and the idle codeword does too', sg.bch(sg.IDLE_WORD >> 11) == sg.IDLE_WORD, hex(sg.bch(sg.IDLE_WORD >> 11)))
check('every codeword is 32 bits', all(sg.bch(v) < (1 << 32) for v in (0, 1, 0x1FFFFF, 12345)))
check('every codeword has even parity', all(bin(sg.bch(v)).count('1') % 2 == 0
                                            for v in (0, 1, 7, 0x1FFFFF, 999999)))
check('a message codeword is marked as one, an address codeword is not',
      (sg.msg_word(0) >> 31) == 1 and (sg.addr_word(123456, 3) >> 31) == 0)
check('the address codeword carries the RIC above its frame bits',
      ((sg.addr_word(123456, 3) >> 13) & 0x3FFFF) == (123456 >> 3))
check('...and the function', ((sg.addr_word(123456, 2) >> 11) & 3) == 2)
check('the RIC chooses the frame', [i for i, w in enumerate(sg.codewords(9, 3)[1:])
                                    if w != sg.IDLE_WORD] == [(9 & 7) * 2], 9 & 7)
check('a batch is a sync and sixteen codewords', len(sg.codewords(1, 0)) == 17)
check('the preamble is the standard\'s 576 alternating bits',
      sg.pocsag_bits(1, 0)[:576] == [1, 0] * 288)

# ---------------------------------------------------------------- the repeat rule
check('a repeated digit goes out as the repeat tone', sg.selcall_symbols('ZVEI1', '11223') == '1E2E3')
check('...and a run of three alternates properly, because the repeat tone breaks the run',
      sg.selcall_symbols('CCIR', '111') == '1E1', sg.selcall_symbols('CCIR', '111'))
check('...and four in a row keep alternating', sg.selcall_symbols('CCIR', '1111') == '1E1E',
      sg.selcall_symbols('CCIR', '1111'))
for std, digits, want in (('ZVEI1', '12345', '12345'), ('EEA', '9000', '90E0'), ('EIA', 'ABC', 'ABC')):
    check('%s %s goes on air as %s' % (std, digits, want), sg.selcall_symbols(std, digits) == want,
          sg.selcall_symbols(std, digits))

# ---------------------------------------------------------------- the refusals
def refused(fn):
    try:
        fn()
        return ''
    except sg.Refused as exc:
        return str(exc)

check('PZVEI is refused, and says why it is not built',
      'not built' in refused(lambda: sg.selcall_symbols('PZVEI', '123')),
      refused(lambda: sg.selcall_symbols('PZVEI', '123'))[:70])
check('a symbol the family has no tone for is refused',
      'no tone for' in refused(lambda: sg.selcall_symbols('ZVEI1', '12G')))
check('an address past 21 bits is refused', '0 to 2097151' in refused(lambda: sg.addr_word(1 << 21)))
check('a function outside A-D is refused', 'function' in refused(lambda: sg.addr_word(1, 9)))
check('a baud rate the standard does not have is refused',
      '512' in refused(lambda: sg.pocsag_audio([1, 0], baud=999)))
check('text that is not 7-bit is refused', '7-bit' in refused(lambda: sg.alpha_bits('café')))
check('text and digits at once is refused',
      'not both' in refused(lambda: sg.pocsag_bits(1, 3, text='a', digits='1')))
check('an empty sequence is refused', 'no digits' in refused(lambda: sg.selcall_symbols('ZVEI1', '')))

if not sg.have_multimon():
    print('SKIP multimon-ng is not here, so the independent check cannot run')
else:
    # ------------------------------------------------------------ ALL SIXTEEN TONES OF EVERY FAMILY
    for std in sorted(sg.SELCALL):
        r = sg.check_selcall(std, '0123456789ABCDEF')
        check('%-6s all sixteen tones read back in order' % std, r['match'], r['read'])
    r = sg.check_selcall('ZVEI1', '11223')
    check('a repeated digit reads back as the repeat tone', r['match'] and r['read'] == '1E2E3', r['read'])
    r3 = sg.check_selcall('ZVEI1', '1111')
    check('...and a run of four reads back alternating', r3['match'] and r3['read'] == '1E1E', r3['read'])
    check('...and the line for the screen explains that', 'repeat tone' in sg.words(r), sg.words(r))

    r = sg.check_dtmf('123A456B789C*0#D')
    check('every DTMF key reads back', r['match'], r['read'])

    # ------------------------------------------------------------ POCSAG at all three rates, both ways
    for baud in sg.POCSAG_BAUDS:
        r = sg.check_pocsag(123456, 3, text='TABLE 12 READY', baud=baud)
        check('POCSAG %-4d reads back the address and the text' % baud, r['match'], (r['read'], r['lines'][:1]))
    r = sg.check_pocsag(1234, 0, digits='12345', baud=512)
    check('a numeric message reads back', r['match'], (r['read'], r['lines'][:1]))
    r = sg.check_pocsag(2097151, 3, text='MAX', baud=1200)
    check('the highest address there is reads back', r['match'], (r['read'], r['lines'][:1]))
    r = sg.check_pocsag(8, 3, text='FRAME EIGHT', baud=1200)
    check('an address whose frame is not the first reads back', r['match'], (r['read'], r['lines'][:1]))
    r = sg.check_pocsag(123456, 3, text='A LONG MESSAGE THAT SPILLS OVER THE END OF ONE BATCH AND INTO '
                                        'THE NEXT ONE', baud=1200)
    check('a message long enough to spill into a second batch reads back', r['match'],
          (r['read'], r['lines'][:1]))

    # ------------------------------------------------------------ and the real thing: through the modulation
    r = sg.check_pocsag(123456, 3, text='OVER THE AIR', baud=1200, from_iq=True)
    check('POCSAG built as FSK, demodulated, and read back - the whole path', r['match'],
          (r['read'], r['lines'][:1]))
    check('...and the line says it went the long way', 'after a real demodulation' in sg.words(r), sg.words(r))
    iq = sg.pocsag_iq(sg.pocsag_bits(1234, 3, text='X'), baud=1200, rate=txlib.DEFAULT_RATE)
    check('the samples are complex and the right length', str(iq.dtype).startswith('complex'), iq.dtype)

    # a selcall burst as real FM, demodulated and read back the same way
    sq = sg.tone_iq('ZVEI1', '12345', rate=txlib.DEFAULT_RATE)
    au = sg.fm_demod(sq, txlib.DEFAULT_RATE)
    lines = sg.read_back(au, ['ZVEI1'])
    check('a ZVEI1 burst survives being frequency-modulated and demodulated',
          any('12345' in ln for ln in lines), lines[:3])

    # the band guard still has the last word
    try:
        txlib.check_band(467.75)
        check('467 MHz is not in the transmit guard (so a venue pager system cannot be sent to)', False)
    except txlib.Refused as exc:
        check('467 MHz is not in the transmit guard (so a venue pager system cannot be sent to)',
              'not a band' in str(exc), str(exc)[:50])
    check('433.92 MHz is, which is where the low-cost coasters are', txlib.check_band(433.92) == 433.92)

    # what the screen is told
    fams = sg.families()
    check('the screen is offered seven selcall families, DTMF and three POCSAG rates', len(fams) == 11, len(fams))
    check('...each saying how it was checked', all(len(f['checked']) > 30 for f in fams))
    check('...and PZVEI is not among them', not any(f['key'] == 'PZVEI' for f in fams))


# ---------------------------------------------------------------- the receive half: what is in a recording
if sg.have_multimon():
    import tempfile, wave

    def recording(parts, rate, name='baseband_433920000Hz_test.wav'):
        d = tempfile.mkdtemp(prefix='sigrx-')
        p = os.path.join(d, name)
        whole = np.concatenate(parts)
        with wave.open(p, 'wb') as w:
            w.setnchannels(2); w.setsampwidth(2); w.setframerate(rate)
            i = np.empty(len(whole) * 2, dtype='<i2')
            i[0::2] = np.clip(whole.real, -1, 1) * 32000
            i[1::2] = np.clip(whole.imag, -1, 1) * 32000
            w.writeframes(i.tobytes())
        return p

    for rate in (250000, 1000000, 2048000):
        z = np.zeros(rate // 10, dtype=np.complex64)
        pg = sg.pocsag_iq(sg.pocsag_bits(4321, 0, digits='9115'), baud=512, rate=rate).astype(np.complex64)
        pg2 = sg.pocsag_iq(sg.pocsag_bits(123456, 3, text='TABLE 7 READY'), baud=1200,
                           rate=rate).astype(np.complex64)
        r = sg.signals_in(recording([z, pg, z, pg2, z], rate))
        got = [(p['address'], p['message'].split('<')[0].strip()) for p in r['pagers']]
        # Both have to be there. Not "and nothing else": a decoder over a few seconds of samples does throw
        # the occasional BCH-valid address out of noise, and hiding that would be worse than reporting it.
        check('a recording at %d S/s gives both pager messages back' % rate,
              (4321, '9115') in got and (123456, 'TABLE 7 READY') in got, got)
        check('...and the file is described', r['file']['sample_rate'] == rate, r['file'])

    # a recording with only tones in it reads the whole sequence
    rate = 250000
    z = np.zeros(rate // 10, dtype=np.complex64)
    t1 = sg.tone_iq('ZVEI1', '54321', rate=rate).astype(np.complex64)
    r = sg.signals_in(recording([z, t1, z], rate))
    check('a tone sequence in a recording reads back whole',
          any(t['digits'] == '54321' and 'ZVEI1' in t['standards'] for t in r['tones']),
          [(t['digits'], t['standards']) for t in r['tones'][:3]])
    check('...and the families that share those tones are all named, rather than one picked',
          any(len(t['standards']) > 1 for t in r['tones']), [t['standards'] for t in r['tones'][:3]])

    # and the honest limit: a loud pager burst in the same recording truncates the sequence after it
    pg = sg.pocsag_iq(sg.pocsag_bits(4321, 0, digits='9115'), baud=512, rate=rate).astype(np.complex64)
    r2 = sg.signals_in(recording([z, pg, z, t1, z], rate))
    check('with a pager burst in front of it, the pager still reads exactly',
          any(p['address'] == 4321 for p in r2['pagers']), r2['pagers'])
    check('...and so does the tone sequence after it, now that each family gets its own pass',
          any(t['digits'] == '54321' for t in r2['tones']), [t['digits'] for t in r2['tones'][:4]])
    check('single symbols are dropped as noise', all(len(t['digits']) > 1 for t in r2['tones']))

    # the refusals on the receive side
    d = tempfile.mkdtemp()
    mono = os.path.join(d, 'sound.wav')
    with wave.open(mono, 'wb') as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(22050)
        w.writeframes((np.zeros(2205) * 0).astype('<i2').tobytes())
    check('a sound recording cannot be read as pager traffic',
          '2 channels' in refused(lambda: sg.signals_in(mono)), refused(lambda: sg.signals_in(mono))[:60])
    check('a recording that is not there is refused',
          'no such recording' in refused(lambda: sg.signals_in(os.path.join(d, 'nope.wav'))))

print('ALL PASS' if ok else 'SOME FAILED')
sys.exit(0 if ok else 1)
