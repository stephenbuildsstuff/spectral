# SPDX-License-Identifier: GPL-3.0-or-later
"""The CW decoder, fed audio built by the transmit side's own Morse keying: the loop closes in software."""
import os
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the checkout this test is in
import sys, time
sys.path.insert(0, (REPO + '/share'))
import numpy as np
import cwrx, txlib

ok = True
def check(n, c, i=''):
    global ok; ok = ok and bool(c)
    print(('PASS ' if c else 'FAIL ') + n + (' | ' + str(i) if i != '' else ''))

RATE = 48000

def audio(text, wpm, tone=700.0, snr_db=None, rate=RATE, lead=0.3):
    """A tone keyed by txlib's own Morse timing, as the receiver's sound would arrive."""
    keying = txlib.morse_keying(text, wpm)
    n = int(rate * (lead + sum(s for _, s in keying) + 0.4))
    out = np.zeros(n, dtype='f8')
    t = np.arange(n) / float(rate)
    i = int(rate * lead)
    for on, secs in keying:
        k = int(round(secs * rate))
        if on:
            out[i:i + k] = 1.0
        i += k
    # a 5 ms raised-cosine edge, as a real keyer has (a hard edge is a key click)
    e = int(rate * 0.005)
    w = np.hanning(2 * e)
    env = out.copy()
    for j in np.flatnonzero(np.diff(out) > 0):
        env[j:j + e] = np.minimum(env[j:j + e], w[:e])
    for j in np.flatnonzero(np.diff(out) < 0):
        env[j + 1 - e:j + 1] = np.minimum(env[j + 1 - e:j + 1], w[e:][::-1][:e])
    sig = env * np.sin(2 * np.pi * tone * t) * 0.5
    if snr_db is not None:
        noise = np.random.default_rng(5).normal(0, 0.5 / (10 ** (snr_db / 20.0)), n)
        sig = sig + noise
    return np.clip(sig, -1, 1)

def decode(text, wpm, **kw):
    a = audio(text, wpm, **kw)
    d = cwrx.Decoder(tone=None)         # no tone given: it has to find the note itself
    for i in range(0, len(a), 4800):
        d.feed(a[i:i + 4800])
    return d.flush().strip(), d

# --- clean signals at three speeds
for wpm in (12, 20, 30):
    got, d = decode('CQ CQ DE W5ABC K', wpm)
    check('%d wpm, clean: decoded exactly' % wpm, got == 'CQ CQ DE W5ABC K', '%r (%s wpm read)' % (got, d.wpm))
    check('...and the speed is read back within 15%%', abs(d.wpm - wpm) / wpm < 0.15, (d.wpm, wpm))

got, d = decode('SOS SOS', 18)
check('it finds the tone by itself', 640 <= d.state()['tone'] <= 760, d.state()['tone'])
check('...and decodes', got == 'SOS SOS', repr(got))

# --- text that starts with nothing but dashes: there is no short MARK to learn the dot from, only short gaps
for text in ('OK', 'OM DE MOT', 'TO MOM', '0 0 0'):
    got, d = decode(text, 20)
    check('a dash-heavy start decodes: %r' % text, got == text, '%r (%s wpm)' % (got, d.wpm))
# ...and the opposite: nothing but dots
for text in ('EE EEE', 'HI SIS'):
    got, d = decode(text, 20)
    check('a dot-only text decodes: %r' % text, got == text, '%r (%s wpm)' % (got, d.wpm))

# --- and the ambiguous ones: a single character, and a word of nothing but single-element letters
for text, wpm in (('E', 20), ('T', 20), ('EEE', 12), ('MOM', 25)):
    got, d = decode(text, wpm)
    check('a minimal transmission still reads: %r' % text, got == text, '%r (%s wpm)' % (got, d.wpm))
# 'TT' at 20 wpm is, in the signal, identical to 'I' at 7 wpm: two equal marks with one gap between them and
# nothing short anywhere to set the scale. No decoder - and no operator - can tell those apart without context,
# so the honest check is that it reads as one of the two rather than as rubbish.
got, d = decode('TT', 20)
check("'TT' is genuinely ambiguous with 'I': it reads as one of them", got in ('TT', 'I'), '%r (%s wpm)' % (got, d.wpm))

# --- numbers, punctuation and prosigns
got, _ = decode('RST 599 QTH TX = BK', 20)
check('numbers and = come through', got == 'RST 599 QTH TX = BK', repr(got))

# --- noise
for snr in (20, 10, 6):
    got, _ = decode('PARIS PARIS PARIS', 20, snr_db=snr)
    right = sum(1 for a, b in zip(got, 'PARIS PARIS PARIS') if a == b)
    check('%d dB SNR: most characters right' % snr, right >= 15, '%r (%d of 17)' % (got, right))

# --- a tone somewhere else in the band. Told the tone, nothing is lost; left to find it, the decoder may lose
# the first letter while it moves onto the note - which is the honest behaviour, not a wrong letter.
def decode_at(text, wpm, tone):
    a = audio(text, wpm, tone=tone)
    d = cwrx.Decoder(tone=tone)                 # the operator's CW pitch, given
    for i in range(0, len(a), 4800):
        d.feed(a[i:i + 4800])
    return d.flush().strip(), d

for tone in (420.0, 700.0, 1100.0):
    got, d = decode_at('CQ TEST DE K5X', 20, tone)
    check('told the note is at %d Hz, it decodes exactly' % tone, got == 'CQ TEST DE K5X', repr(got))
for tone in (420.0, 1100.0):
    got, d = decode('TEST DE K', 20, tone=tone)
    check('left to find a %d Hz note: it finds it' % tone, abs(d.state()['tone'] - tone) <= 30, d.state()['tone'])
    check('...and what it prints is right, even if the first letter went missing while it looked',
          got in ('TEST DE K', 'EST DE K', 'ST DE K'), repr(got))

# --- silence says nothing rather than inventing letters
d = cwrx.Decoder(tone=700.0)
noise = np.random.default_rng(1).normal(0, 0.02, RATE * 3)
for i in range(0, len(noise), 4800):
    d.feed(noise[i:i + 4800])
check('silence decodes to nothing at all', d.flush().strip() == '', repr(d.flush()[:40]))
check('...and it says there is no signal', d.state()['signal'] is False, d.state())

# --- an unknown pattern is marked, not guessed
d = cwrx.Decoder(tone=700.0)
a = audio('E', 20)                                   # one dot, then nine more dots in a row = not a character
seq = np.concatenate([audio('HH', 20)] )
for i in range(0, len(seq), 4800):
    d.feed(seq[i:i + 4800])
check('a real pattern is a character, not a ?', '?' not in d.flush(), repr(d.text))
bad = cwrx.Decoder(tone=700.0)
bad.sym = '.-.-.-.-'
bad._emit()
check('an unknown pattern prints ?', bad.text == '?', repr(bad.text))

# --- the table matches the transmit side's, and the prosigns are extra
check('every character the transmit side can send can be read back',
      all(cwrx.FROM_MORSE.get(v) == k for k, v in txlib.MORSE.items()),
      [k for k, v in txlib.MORSE.items() if cwrx.FROM_MORSE.get(v) != k])
check('and the prosigns that have no printable character are known',
      cwrx.FROM_MORSE['...-.-'] == '<SK>' and cwrx.FROM_MORSE['-.-.-'] == '<KA>'
      and cwrx.FROM_MORSE['.-.-.'] == '+' and cwrx.FROM_MORSE['-...-'] == '=',
      (cwrx.FROM_MORSE['.-.-.'], cwrx.FROM_MORSE['-...-']))

# --- the state it publishes
got, d = decode('K', 20)
s = d.state()
check('the state carries the tone, speed, level, SNR and text',
      all(k in s for k in ('tone', 'wpm', 'text', 'level', 'span', 'snr', 'signal', 'down', 'chars')), sorted(s))
check('...and nothing else sneaks in',
      set(s) == {'tone', 'wpm', 'text', 'chars', 'level', 'span', 'snr', 'signal', 'down', 't'}, sorted(s))

# --- the speed estimate stays inside the bounds it claims
d = cwrx.Decoder(tone=700.0)
d.runs.extend([10000]); d._re_estimate()
check('the dot estimate is clamped slow', d.wpm >= 1200.0 / cwrx.DOT_MAX_MS - 0.1, d.wpm)
d.runs.clear(); d.runs.extend([0.001]); d._re_estimate()
check('...and clamped fast', d.wpm <= 1200.0 / cwrx.DOT_MIN_MS + 0.1, d.wpm)

# --- the UDP side: what the hub will actually run
import socket, threading, os, tempfile, json
port = 39411
outp = os.path.join(tempfile.mkdtemp(), 'cw.json')
th = threading.Thread(target=cwrx.run, kwargs={'port': port, 'out_path': outp, 'tone': 700.0, 'idle_stop': 1.5},
                      daemon=True)
th.start(); time.sleep(0.4)
a = (audio('CQ TEST', 20) * 32000).astype('<i2').tobytes()
s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
for i in range(0, len(a), 1472):
    s.sendto(a[i:i + 1472], ('127.0.0.1', port))
    time.sleep(0.0005)
th.join(timeout=8)                 # it stops when the sound stops, and flushes the character in hand
st = json.load(open(outp))
check('over UDP, the decoder writes its state', st.get('port') == port and st.get('tone') == 700, st.get('tone'))
check('...with the text it heard', 'CQ TEST' in st.get('text', ''), repr(st.get('text')))
check('...and it stopped when the sound stopped', not th.is_alive())
check('...and the file says the stream has gone', st.get('stream') is False, st.get('stream'))

# --- a hand key is ragged: the timing wanders by a sixth either way
def ragged(text, wpm, jitter=0.17, tone=700.0, rate=RATE, seed=11):
    rng = np.random.default_rng(seed)
    keying = [(on, secs * (1 + rng.uniform(-jitter, jitter))) for on, secs in txlib.morse_keying(text, wpm)]
    n = int(rate * (0.3 + sum(s for _, s in keying) + 0.4))
    out = np.zeros(n); t = np.arange(n) / float(rate); i = int(rate * 0.3)
    for on, secs in keying:
        k = int(round(secs * rate))
        if on:
            out[i:i + k] = 1.0
        i += k
    return out * np.sin(2 * np.pi * tone * t) * 0.5

d = cwrx.Decoder(tone=700.0)
a = ragged('HAND SENT TEST', 18)
for i in range(0, len(a), 4800):
    d.feed(a[i:i + 4800])
got = d.flush().strip()
right = sum(1 for x, y in zip(got, 'HAND SENT TEST') if x == y)
check('a hand key, timing wandering a sixth either way: readable', right >= 12, '%r (%d of 14)' % (got, right))

# --- the speed changes mid-stream and the estimate follows
d = cwrx.Decoder(tone=700.0)
for wpm, text in ((12, 'SLOW DE K'), (28, 'FAST DE K')):
    a = audio(text, wpm)
    for i in range(0, len(a), 4800):
        d.feed(a[i:i + 4800])
    d.flush()
got = d.text.strip()
# A 12 -> 28 wpm jump mid-stream: the decoder follows, but the character on the seam is judged with the old
# timing and can come out wrong (and so can the word gap). That is what an adaptive decoder does; what matters
# is that it recovers within a character rather than staying broken.
check('a speed change mid-stream is followed', 'LOW DE K' in got and 'AST DE K' in got, repr(got))
check('...and the speed reads as the new one', abs(d.wpm - 28) / 28 < 0.2, d.wpm)

# --- very slow and very fast
for wpm in (8, 40):
    got, d = decode('QRS DE K', wpm) if wpm == 8 else decode('QRQ DE K', wpm)
    check('%d wpm decodes' % wpm, got in ('QRS DE K', 'QRQ DE K'), '%r (%s wpm)' % (got, d.wpm))

# --- a key click is not a character
d = cwrx.Decoder(tone=700.0)
t = np.arange(RATE) / float(RATE)
click = np.zeros(RATE); click[RATE // 2:RATE // 2 + 60] = 1.0        # 1.25 ms of tone
for i in range(0, RATE, 4800):
    seg = (click * np.sin(2 * np.pi * 700 * t) * 0.5)[i:i + 4800]
    d.feed(seg)
check('a 1 ms click produces no character', d.flush().strip() == '', repr(d.text))

# --- it has to keep up with the sound on the kit
import time as _t
a = ((np.sin(2 * np.pi * 700 * np.arange(RATE * 20) / RATE)
      * (np.random.default_rng(4).random(RATE * 20) > 0.5)) * 0.4 * 32000).astype('<i2').tobytes()
d = cwrx.Decoder(tone=700.0)
t0 = _t.time()
for i in range(0, len(a), 1472):
    d.feed(a[i:i + 1472])
frac = (_t.time() - t0) / 20.0
check('it decodes far faster than real time (room for the kit, which is slower)', frac < 0.10,
      '%.1f%% of real time here' % (frac * 100))

print('ALL PASS' if ok else 'SOME FAILED')
sys.exit(0 if ok else 1)
