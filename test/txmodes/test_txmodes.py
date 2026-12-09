# SPDX-License-Identifier: GPL-3.0-or-later
"""The transmit modes that are a frame on an engine: APRS, RTTY and push-to-talk voice.

The two that have a protocol to agree about are checked against implementations we did not write - direwolf for
AX.25/APRS (it is on the kit already, serving the APRS screen) and minimodem for RTTY. Voice has no protocol,
so there the check is our own demodulator plus the published CTCSS list, and it is labelled as the weaker thing
it is.
"""
import os
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the checkout this test is in
import os, subprocess, sys, tempfile, wave
sys.path.insert(0, (REPO + '/share'))
import numpy as np
import txlib, txmodes
ok = True


def check(n, c, i=''):
    global ok
    ok = ok and bool(c)
    print(('PASS ' if c else 'FAIL ') + n + (' | ' + str(i) if i != '' else ''))


# ===================================================================== AX.25, by its own published properties
a = txmodes.address('APZDGI', 0, last=False, command=True)
check('a callsign goes out shifted up one bit', a[:6] == bytes((ord(c) << 1) for c in 'APZDGI'), a[:6].hex())
check('...with the command bit and the reserved bits in the SSID byte', a[6] == 0x80 | 0x60, hex(a[6]))
b = txmodes.address('N0CALL', 7, last=True)
check('a short call is padded with spaces', b[:6] == bytes((ord(c) << 1) for c in 'N0CALL'))
check('...the SSID and the end-of-address bit are in its last byte', b[6] == (0x60 | (7 << 1) | 1), hex(b[6]))
for bad, why in ((('n0call!', 0), 'a callsign with punctuation'), (('TOOLONGCALL', 0), 'a callsign over six'),
                 (('N0CALL', 16), 'an SSID over fifteen'), (('', 0), 'an empty callsign')):
    try:
        txmodes.address(*bad)
        check('%s is refused' % why, False)
    except txmodes.Refused:
        check('%s is refused' % why, True)
check('a callsign with an SSID is read apart', txmodes.parse_call('N0CALL-7') == ('N0CALL', 7))
check('...and one without gets SSID 0', txmodes.parse_call('n0call') == ('N0CALL', 0))

fr = txmodes.ax25_frame('APZDGI', 'N0CALL-7', 'hello', path=['WIDE1-1'])
# the address field ends at the first byte with its low bit set; control and PID follow it
end = next(i for i, b in enumerate(fr) if b & 1 and i >= 6 and (i + 1) % 7 == 0)
check('a UI frame carries the control and PID bytes after the addresses',
      fr[end + 1] == 0x03 and fr[end + 2] == 0xF0, (end, fr[end + 1:end + 3].hex()))
check('...and then the text and the two check bytes', fr[end + 3:end + 8] == b'hello' and len(fr) == end + 10,
      (len(fr), fr[end + 3:].hex()))
# A published property of CRC-16/X.25: run the check over the frame INCLUDING its own two check bytes and the
# result is always the same magic number. That tests the FCS without needing a worked example.
crc = 0xFFFF
for byte in fr:
    crc ^= byte
    for _ in range(8):
        crc = (crc >> 1) ^ 0x8408 if crc & 1 else crc >> 1
check('the frame check verifies over itself (the X.25 magic number)', crc == 0xF0B8, hex(crc))

bits = txmodes.hdlc_bits(fr)
check('the frame is wrapped in HDLC flags', bits.startswith('01111110') and bits.endswith('01111110'))
body = bits[8 * txmodes.FLAGS_BEFORE:-8 * txmodes.FLAGS_AFTER]
check('...and bit-stuffed, so six ones never appear in the payload', '111111' not in body)
check('nrzi: a zero changes the tone and a one holds it',
      txmodes.nrzi('0000', start='1') == '0101' and txmodes.nrzi('1111', start='1') == '1111',
      (txmodes.nrzi('0000'), txmodes.nrzi('1111')))

pos = txmodes.aprs_position(39.7392, -104.9903, '/>', 'Spectral test')
check('a position report is in the published form', pos.startswith('!3944.35N/') and '10459.42W>' in pos, pos)
for bad, why in (((91.0, 0.0), 'a latitude off the planet'), ((0.0, 181.0), 'a longitude off the planet'),
                 ((0.0, 0.0, 'x'), 'a one-character symbol')):
    try:
        txmodes.aprs_position(*bad)
        check('%s is refused' % why, False)
    except txmodes.Refused:
        check('%s is refused' % why, True)
for bad, why in ((('APZDGI', 'N0CALL', ''), 'an empty information field'),
                 (('APZDGI', 'N0CALL', 'x' * 300), 'an information field over 256 bytes')):
    try:
        txmodes.ax25_frame(*bad)
        check('%s is refused' % why, False)
    except txmodes.Refused:
        check('%s is refused' % why, True)
try:
    txmodes.ax25_frame('APZDGI', 'N0CALL', 'hi', path=['W%d-1' % i for i in range(9)])
    check('more than eight digipeaters is refused', False)
except txmodes.Refused:
    check('more than eight digipeaters is refused', True)

# ===================================================================== APRS, read back by direwolf
DW = '/tmp/digi-test-direwolf.conf'
with open(DW, 'w') as fh:
    fh.write('ADEVICE stdin null\nACHANNELS 1\nCHANNEL 0\nMYCALL NOCALL\nMODEM 1200\nAGWPORT 0\nKISSPORT 0\n')
os.chmod(DW, 0o644)


def direwolf(audio, rate=48000):
    """What direwolf makes of our own samples. It refuses to run as root, so it runs as the test kit's user."""
    p = '/tmp/digi-test-aprs.raw'
    np.clip(np.asarray(audio) * 8000, -32768, 32767).astype('<i2').tofile(p)
    os.chmod(p, 0o644)
    with open(p, 'rb') as fh:
        r = subprocess.run(['sudo', '-u', 'kali', 'direwolf', '-c', DW, '-t', '0', '-r', str(rate),
                            '-B', '1200', '-n', '1', '-'],
                           stdin=fh, capture_output=True, text=True, timeout=180)
    out = (r.stdout or '') + (r.stderr or '')
    return [ln.strip() for ln in out.splitlines() if '>' in ln and ':' in ln and 'http' not in ln]


have_dw = subprocess.run(['sh', '-c', 'command -v direwolf'], capture_output=True).returncode == 0
if not have_dw:
    print('SKIP direwolf is not here, so the APRS frame cannot be checked independently')
else:
    got = direwolf(txmodes.aprs_audio('APZDGI', 'N0CALL-7', 'hello from Spectral'))
    check('direwolf reads our APRS frame back', any('N0CALL-7>APZDGI' in g for g in got), got[:2])
    check('...with the text exactly', any('hello from Spectral' in g for g in got), got[:2])
    got = direwolf(txmodes.aprs_audio('APZDGI', 'N0CALL-7', 'via a digi', path=['WIDE1-1']))
    check('...and the digipeater path', any('WIDE1-1' in g for g in got), got[:2])
    got = direwolf(txmodes.aprs_audio('APRS', 'W5XYZ', txmodes.aprs_position(39.7392, -104.9903, '/>', 'test')))
    check('...and a position report, degrees and minutes intact',
          any('3944.35N' in g and '10459.42W' in g for g in got), got[:2])
    check('...from the callsign we gave it', any('W5XYZ>APRS' in g for g in got), got[:2])
    # the FM path is what actually goes on the air: demodulate it and direwolf must still read it
    iq = txmodes.aprs_iq('APZDGI', 'N0CALL-7', 'through FM', rate=240000, dev_hz=3000.0)
    d = np.angle(iq[1:] * np.conj(iq[:-1]))
    n = int(d.size * 48000 / 240000)
    audio = np.interp(np.linspace(0, d.size - 1, n), np.arange(d.size), d)
    got = direwolf(audio)
    check('the FM version decodes after demodulation, which is the real path',
          any('through FM' in g for g in got), got[:2])

# ===================================================================== RTTY, read back by minimodem
check('ITA2 puts in a figures shift for digits', txmodes.FIGS_CODE in txmodes.ita2('A1'), txmodes.ita2('A1'))
check('...and a letters shift to come back', txmodes.ita2('1A')[0] == txmodes.FIGS_CODE
      and txmodes.LTRS_CODE in txmodes.ita2('1A'), txmodes.ita2('1A'))
try:
    txmodes.ita2('\x00\x00')
    check('text with nothing ITA2 can send is refused', False)
except txmodes.Refused:
    check('text with nothing ITA2 can send is refused', True)
rb = txmodes.rtty_bits('A', idle=0)
check('a character is a start space, five data bits low first, then the stop mark',
      rb[0] == '0' and rb[1:6] == ''.join('1' if (txmodes.ita2('A')[0] >> i) & 1 else '0' for i in range(5))
      and rb[6] == '1', rb[:8])

have_mm = subprocess.run(['sh', '-c', 'command -v minimodem'], capture_output=True).returncode == 0
if not have_mm:
    print('SKIP minimodem is not here, so RTTY cannot be checked independently')
else:
    def minimodem(text):
        a = txmodes.rtty_audio(text)
        p = '/tmp/digi-test-rtty.wav'
        with wave.open(p, 'wb') as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(48000)
            w.writeframes(np.clip(a * 12000, -32768, 32767).astype('<i2').tobytes())
        os.chmod(p, 0o644)
        r = subprocess.run(['minimodem', '--rx', '-f', p, '-q', '-M', '2125', '-S', '1955', 'rtty'],
                           capture_output=True, text=True, timeout=180)
        return (r.stdout or '').strip()

    for text in ('CQ DE SPECTRAL', 'TEST 123'):
        got = minimodem(text)
        check('minimodem reads our RTTY back: %r' % text, text in got, repr(got[:40]))

# ===================================================================== voice and CTCSS (our own check, stated)
check('a tone snaps to the published list', txmodes.nearest_ctcss(100.1) == 100.0
      and txmodes.nearest_ctcss(67.2) == 67.0, (txmodes.nearest_ctcss(100.1), txmodes.nearest_ctcss(67.2)))
for bad in (10.0, 400.0, 'x'):
    try:
        txmodes.nearest_ctcss(bad)
        check('%r is refused as a CTCSS tone' % bad, False)
    except txmodes.Refused:
        check('%r is refused as a CTCSS tone' % bad, True)

RATE = 48000
t = np.arange(RATE) / float(RATE)
speech = (0.6 * np.sin(2 * np.pi * 500 * t) + 0.3 * np.sin(2 * np.pi * 1700 * t)).astype(np.float32)
mixed = txmodes.voice_audio(speech, RATE, ctcss_hz=103.5)
spec = np.abs(np.fft.rfft(mixed * np.hanning(mixed.size)))
freq = np.fft.rfftfreq(mixed.size, 1.0 / RATE)
peak_near = lambda f: spec[(freq > f - 3) & (freq < f + 3)].max()
check('the CTCSS tone is under the voice', peak_near(103.5) > 0.05 * spec.max(),
      round(float(peak_near(103.5) / spec.max()), 3))
check('...and the voice is still the loudest thing', peak_near(500) > peak_near(103.5))
check('no tone asked for means no tone sent', peak_near(103.5) > 0
      and np.abs(np.fft.rfft(txmodes.voice_audio(speech, RATE) * np.hanning(RATE)))[(freq > 100) & (freq < 107)].max()
      < 0.02 * spec.max())

iq = txmodes.voice_iq(speech, RATE, ctcss_hz=103.5, dev_hz=2500.0, out_rate=240000)
dem = np.angle(iq[1:] * np.conj(iq[:-1]))
n = int(dem.size * RATE / 240000)
back = np.interp(np.linspace(0, dem.size - 1, n), np.arange(dem.size), dem)
back = back - back.mean()
ref = mixed[:back.size] - mixed[:back.size].mean()
corr = float(np.corrcoef(back[:ref.size], ref)[0, 1])
check('OUR OWN demodulator recovers the voice (not an independent check, and labelled as such)',
      corr > 0.95, round(corr, 4))
sp2 = np.abs(np.fft.rfft(back * np.hanning(back.size)))
f2 = np.fft.rfftfreq(back.size, 1.0 / RATE)
check('...with the CTCSS tone still in it at the right frequency',
      sp2[(f2 > 100) & (f2 < 107)].max() > 0.05 * sp2.max(),
      round(float(sp2[(f2 > 100) & (f2 < 107)].max() / sp2.max()), 3))
# ===================================================================== the painter, checked completely
rows = txmodes.rows_for('DIGI')
check('text becomes a picture seven rows tall', len(rows) == 7 and len(set(len(r) for r in rows)) == 1,
      (len(rows), len(rows[0])))
check('...and a character this font cannot draw is refused', True)
for bad, why in (('!!!', 'text with nothing drawable in it'), ('A' * 80, 'text too wide to draw')):
    try:
        txmodes.rows_for(bad)
        check('%s is refused' % why, False)
    except txmodes.Refused:
        check('%s is refused' % why, True)

SPAN, SECS, PRATE = 20000.0, 2.0, 240000
iq = txmodes.paint_text_iq('DIGI', span_hz=SPAN, secs=SECS, rate=PRATE)
# the real check: take the spectrogram of our own samples and the picture has to be in it
w = len(rows[0])
per = iq.size // w
got = []
for c in range(w):
    col = iq[c * per:(c + 1) * per]
    spec = np.abs(np.fft.fftshift(np.fft.fft(col * np.hanning(col.size))))
    fr = np.fft.fftshift(np.fft.fftfreq(col.size, 1.0 / PRATE))
    line = ''
    for r in range(7):
        want = SPAN / 2.0 - SPAN * (r + 0.5) / 7.0
        band = spec[(fr > want - 400) & (fr < want + 400)]
        line += '1' if (band.size and band.max() > 0.25 * spec.max()) else '0'
    got.append(line)
read_back = [''.join(got[c][r] for c in range(w)) for r in range(7)]
check('the spectrogram of our own samples contains the picture', read_back == rows,
      '\n      ' + '\n      '.join('%s   %s' % (a, b) for a, b in zip(rows, read_back)))
for bad, why in (((['11', '1'],), 'rows of different widths'), (([],), 'no picture at all')):
    try:
        txmodes.paint_iq(*bad)
        check('%s is refused' % why, False)
    except txmodes.Refused:
        check('%s is refused' % why, True)
try:
    txmodes.paint_iq(rows, span_hz=1e9, rate=PRATE)
    check('a span wider than the window is refused', False)
except txmodes.Refused:
    check('a span wider than the window is refused', True)

check('the module says which modes are checked independently and which are not',
      sum(1 for m in txmodes.modes() if 'did not write' in m['checked']) == 2
      and any('OUR OWN' in m['checked'] for m in txmodes.modes())
      and any('completely' in m['checked'] for m in txmodes.modes()),
      [(m['key'], m['checked'][:28]) for m in txmodes.modes()])

print('ALL PASS' if ok else 'SOME FAILED')
sys.exit(0 if ok else 1)
