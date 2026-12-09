# SPDX-License-Identifier: GPL-3.0-or-later
"""cwrx: read Morse off the receiver's sound.

Mayhem has a Morse RX app; the kit can do better than port it, because the receiver here already produces a
sound stream (48 kHz, 16-bit mono, tapped before the volume) and this decodes *that*. So it decodes whatever is
tuned, on any band and in any mode the receiver can hear, without taking the SDR for itself.

How it works, in order:

  1. **Find the tone.** Every second or so a 4096-point FFT picks the strongest bin between 300 and 1200 Hz. A
     CW note is a single steady tone, so this is reliable; if nothing stands out, the last tone is kept.
  2. **Follow its level.** Each 10 ms frame is measured at that tone with a Goertzel filter (one bin of a DFT,
     cheap enough to run forever) and turned into dB.
  3. **Decide key-down.** A slow floor and peak are tracked, and the key is down above 55% of the way from
     floor to peak and up below 35% - hysteresis, so a fading signal does not chatter.
  4. **Measure the timing.** Marks and gaps are counted in frames. A mark is a dash when it is longer than
     twice the current dot estimate; a gap ends a character past twice a dot and a word past five. The dot
     estimate follows what arrives (a dash counts as three dots), bounded to 5-60 wpm, so the operator does not
     have to set the speed.
  5. **Decode.** The symbols are looked up in the same Morse table the transmit side uses, inverted here.

What it is honest about, measured rather than assumed (`test/cwrx/test_cwrx.py`):

  - Clean signals at 8 to 40 wpm decode exactly, and so does a hand key whose timing wanders a sixth either way.
  - Broadband noise down to 6 dB SNR still decodes exactly, because the tone filter is narrow.
  - Left to find the note itself it can lose the FIRST letter of a transmission while it moves onto the tone.
    Give it the tone (the CW pitch you are using) and nothing is lost.
  - A big speed change mid-stream costs the character on the seam, and sometimes the word gap with it, before
    the estimate catches up.
  - An unrecognised pattern prints `?`. It is never guessed.
  - Some short transmissions are ambiguous in the signal itself: `TT` at 20 wpm is identical to `I` at 7 wpm -
    two equal marks, one gap, and nothing short to set the scale. Neither a decoder nor an operator can tell
    those apart without context, and this one does not pretend to.
  - Noise alone produces nothing: the loudest bin of a few thousand bins of noise sits about 10-12 dB above the
    median by chance, so the bar for "there is a note here" is 16 dB.

Nothing is saved - the text is on screen only - and nothing is transmitted.
"""
import collections
import json
import math
import os
import socket
import time

RATE = 48000
FRAME = 240                   # 5 ms: fine enough for a 30 ms dot (40 wpm) and still cheap
# The spectrum window has to be long enough to contain some key-down time whatever the speed and however the
# look lands: at 20 wpm a dot is 60 ms, and a dot-only text (EEE) is key-down less than a tenth of the time.
FFT_N = 8192                  # 170 ms at 48 kHz
TONE_LO, TONE_HI = 300.0, 1200.0
TONE_MOVED = 25.0             # a note this far from the one being measured is a different note, not drift
DOT_MIN_MS, DOT_MAX_MS = 20.0, 240.0      # 60 wpm down to 5 wpm
DOT_START_MS = 60.0                        # 20 wpm until the signal says otherwise
DOT_FOLLOW = 0.25                          # how fast the dot estimate follows what arrives
UP, DOWN = 0.55, 0.35                      # key-down above this much of floor..peak, key-up below
FLOOR_FOLLOW, PEAK_FALL = 0.02, 0.004
MAX_TEXT = 1200                            # characters kept for the screen
# How far the strongest bin must stand above the median of the spectrum before any of this counts as a note.
# This has to clear what NOISE ALONE does: over a few thousand bins of Rayleigh-distributed noise the loudest
# bin sits about 10-12 dB above the median by chance, so a 6 dB bar would call noise a signal and invent
# letters. A real CW note is 25-40 dB above the median, so 16 dB separates them with room to spare.
MIN_SNR_DB = 16.0
# These are times, in seconds, turned into frame counts in __init__ - so the frame length can change without
# quietly changing what they mean.
LOOK_SECS = 0.2                            # how often the spectrum is looked at (in AUDIO time, not clock time)
SNR_HOLD_SECS = 5.0                        # once a note stands out, keep decoding this long
DARK_CLEAR_SECS = 1.0                      # this long with no note at all: forget the half-made character
QUIET_SECS = 3.0                           # ...and close off the character in hand
SMOOTH = 0.45                              # the level is smoothed over a frame or two before the key decision
DESPIKE = 0.45                             # a mark shorter than this many dots does not move the dot estimate
BLIP = 0.25                                # ...and shorter than this is a click, not an element at all
PRIME_RUNS = 4                             # runs are held until the dot length is known from this many runs
RUN_MEMORY = 18                            # recent runs the dot estimate is taken from (short, so a speed
                                           # change is followed within a word or two)
RUN_PCTL = 0.2                             # the dot is the 20th percentile of them
TRUST_RATIO = 2.5                          # ...and it is only believed once short AND long elements have been
TRUST_RUNS = 24                            # seen; after this many runs, decode with whatever there is
LONG_GAP = 10                              # a silence longer than this many dots is not part of the rhythm

MORSE = {
    'A': '.-', 'B': '-...', 'C': '-.-.', 'D': '-..', 'E': '.', 'F': '..-.', 'G': '--.', 'H': '....',
    'I': '..', 'J': '.---', 'K': '-.-', 'L': '.-..', 'M': '--', 'N': '-.', 'O': '---', 'P': '.--.',
    'Q': '--.-', 'R': '.-.', 'S': '...', 'T': '-', 'U': '..-', 'V': '...-', 'W': '.--', 'X': '-..-',
    'Y': '-.--', 'Z': '--..', '0': '-----', '1': '.----', '2': '..---', '3': '...--', '4': '....-',
    '5': '.....', '6': '-....', '7': '--...', '8': '---..', '9': '----.', '.': '.-.-.-', ',': '--..--',
    '?': '..--..', "'": '.----.', '/': '-..-.', '(': '-.--.', ')': '-.--.-', ':': '---...', '=': '-...-',
    '+': '.-.-.', '-': '-....-', '"': '.-..-.', '@': '.--.-.',
}
FROM_MORSE = {v: k for k, v in MORSE.items()}
# The prosigns an operator hears, sent as one character with no gaps. Only the ones that do not collide with a
# printable character: AR is the same as '+' and BT the same as '=', so those print as the character.
FROM_MORSE.update({'...-.-': '<SK>', '-.-.-': '<KA>', '........': '<ERR>'})


_TWIDDLE = {}                 # (tone, length) -> the complex exponential, so it is built once per note


def _goertzel(buf, tone, rate=RATE):
    """The magnitude of one frequency in a block of samples: a single-bin DFT.

    With numpy it is a dot product against a cached exponential, which is what makes this cheap enough to run
    continuously on the kit. Without numpy it falls back to Goertzel's recurrence, which needs no array library
    at all - the same answer, slower.
    """
    n = len(buf)
    if not n:
        return 0.0
    try:
        import numpy as np
    except ImportError:
        w = 2.0 * math.cos(2.0 * math.pi * tone / rate)
        s1 = s2 = 0.0
        for x in buf:
            s0 = x + w * s1 - s2
            s2, s1 = s1, s0
        return math.sqrt(max(0.0, s1 * s1 + s2 * s2 - w * s1 * s2)) / n
    key = (round(tone, 1), n)
    e = _TWIDDLE.get(key)
    if e is None:
        if len(_TWIDDLE) > 64:
            _TWIDDLE.clear()
        e = np.exp(-2j * np.pi * round(tone, 1) * np.arange(n) / rate)
        _TWIDDLE[key] = e
    return float(abs(np.dot(np.asarray(buf, dtype='f8'), e))) / n


class Decoder:
    """Feed it 16-bit mono PCM; read `.text`, `.wpm` and `.tone` as it goes."""

    def __init__(self, rate=RATE, frame=FRAME, tone=None):
        self.rate, self.frame = int(rate), int(frame)
        fps = self.rate / float(self.frame)                # frames a second
        self.look_every = max(1, int(LOOK_SECS * fps))
        self.hold_frames = max(1, int(SNR_HOLD_SECS * fps))
        self.dark_clear = max(1, int(DARK_CLEAR_SECS * fps))
        self.quiet_frames = max(1, int(QUIET_SECS * fps))
        self.tone = float(tone) if tone else 700.0
        self.locked = tone is not None            # a tone the operator set is not searched for
        self.buf = []                             # samples not yet a whole frame
        self.fftbuf = collections.deque(maxlen=FFT_N)
        self.next_look = 0                        # the frame number of the next tone/SNR look
        self.snr = 0.0                            # how far the tone stands out of the noise, dB
        self.hold = 0                             # frames left in which the note counts as present
        self.dark = 0                             # frames since a note last stood out of the noise
        self.floor_db, self.peak_db = None, None        # set from the first frame, not guessed
        self.level_db = -90.0
        self.smooth_db = None
        self.down = False
        self.run = 0                              # frames in the current mark or gap
        self.dot = DOT_START_MS / 1000.0 * self.rate / self.frame      # dot length, in frames
        # Recent run lengths - MARKS AND GAPS BOTH - in frames. Both, because the shortest element in Morse is
        # one dot whichever it is: a character like O (three dashes) has no short mark at all, and estimating the
        # dot from marks alone made "OK" undecodable. The gaps inside a character are exactly one dot.
        self.runs = collections.deque(maxlen=RUN_MEMORY)
        self.pending = []                         # runs held until the dot length is known
        self.primed = False
        self.sym = ''                             # the character being received
        self.text = ''
        self.chars = 0
        self.quiet = 0
        self.frames = 0
        self.t = time.time()

    # -- the tone ---------------------------------------------------------------------------------------
    def _look(self):
        """Look at the spectrum: how far the strongest note in the CW range stands out of the noise, and (unless
        the operator fixed the tone) where it is. The SNR is what decides whether to decode at all - a decoder
        that chews on noise invents letters, which is worse than saying nothing."""
        if len(self.fftbuf) < FFT_N:
            return
        try:
            import numpy as np
        except ImportError:
            self.snr = MIN_SNR_DB                  # without numpy there is nothing to measure: carry on
            return
        a = np.asarray(self.fftbuf, dtype='f8')
        a = a - a.mean()
        spec = np.abs(np.fft.rfft(a * np.hanning(len(a))))
        freqs = np.fft.rfftfreq(len(a), 1.0 / self.rate)
        band = (freqs >= TONE_LO) & (freqs <= TONE_HI)
        if not band.any():
            return
        sb, fb = spec[band], freqs[band]
        med = float(np.median(spec)) or 1e-12
        if self.locked:                            # measure the note the operator chose, wherever it sits
            i = int(np.abs(fb - self.tone).argmin())
        else:
            i = int(sb.argmax())
        snr = 20 * math.log10(max(float(sb[i]), 1e-12) / med)
        self.snr = round(snr, 1)
        if snr >= MIN_SNR_DB:
            self.hold = self.hold_frames       # a gap between elements is not the note going away
            if not self.locked and abs(float(fb[i]) - self.tone) > TONE_MOVED:
                # The note is somewhere else: everything measured so far was measured at the wrong frequency, so
                # the element in flight is half-measured. Drop it and start clean - a lost first letter is better
                # than a wrong one. (Give the decoder the tone instead and nothing is lost.)
                self.tone = float(fb[i])
                self.smooth_db = None          # the next frame re-reads the level, and the floor and peak with it
                self.sym, self.pending, self.run, self.down = '', [], 0, False
                self.runs.clear()
            elif not self.locked:
                self.tone = float(fb[i])

    # -- the level and the key --------------------------------------------------------------------------
    def _frame(self, block):
        mag = _goertzel(block, self.tone, self.rate)
        db = 20 * math.log10(max(mag, 1e-9))
        self.level_db = db
        if self.smooth_db is None:                           # the first frame sets the starting point
            self.smooth_db, self.floor_db, self.peak_db = db, db - 1.0, db + 10.0
        self.smooth_db += (db - self.smooth_db) * SMOOTH     # a frame or two of smoothing: noise spikes are not keying
        db = self.smooth_db
        self.frames += 1
        if self.frames >= self.next_look:
            self.next_look = self.frames + self.look_every
            self._look()
        self.hold = max(0, self.hold - 1)
        if self.hold:
            self.dark = 0
        else:
            self.dark += 1
            if self.dark == self.dark_clear:      # nothing out there: drop whatever was half-received
                self.sym, self.pending = '', []
                self.runs.clear()
        if db < self.floor_db:
            self.floor_db = db
        else:
            self.floor_db += (db - self.floor_db) * FLOOR_FOLLOW
        if db > self.peak_db:
            self.peak_db = db
        else:
            self.peak_db -= (self.peak_db - self.floor_db) * PEAK_FALL
        span = max(6.0, self.peak_db - self.floor_db)
        up, dn = self.floor_db + span * UP, self.floor_db + span * DOWN
        # The key decision is NOT gated on the SNR: the spectrum is only looked at every 200 ms, and gating here
        # would chop the front off the first element of a transmission and turn a dash into a dot. Instead the
        # runs are decoded only while a note is actually standing out of the noise - see _run_ended.
        if self.peak_db - self.floor_db < 6.0:                     # nothing but noise
            key = False
        else:
            key = db >= up if not self.down else db > dn
        if key != self.down:
            self._run_ended(self.run, self.down)
            self.down, self.run = key, 1
        else:
            self.run += 1
        if not self.down:
            self.quiet += 1
            if self.quiet == self.quiet_frames and (self.sym or self.pending):
                self._settle(force=True)
                self._emit()
        else:
            self.quiet = 0

    # -- the timing -------------------------------------------------------------------------------------
    def _bounds(self):
        return (DOT_MIN_MS / 1000.0 * self.rate / self.frame, DOT_MAX_MS / 1000.0 * self.rate / self.frame)

    def _re_estimate(self):
        """The dot length from the recent runs: their 20th percentile. One-dot elements (the short marks and the
        gaps inside a character) are the commonest thing in any Morse text, so the low end of the distribution
        is the dot. Bounded to 5-60 wpm."""
        if not self.runs:
            return
        srt = sorted(self.runs)
        est = srt[min(len(srt) - 1, int(len(srt) * RUN_PCTL))]
        lo, hi = self._bounds()
        self.dot = min(hi, max(lo, float(est)))

    def _run_ended(self, frames, was_down):
        """One mark or gap has just finished. Runs are held in `pending` until the dot length is known, so the
        first characters are decoded with the right timing instead of whatever the estimate started at."""
        if frames <= 0:
            return
        if was_down:
            if self.pending and self.pending[-1][0] is False and self.pending[-1][1] < self.dot * DESPIKE:
                gap = self.pending.pop()                    # a blip of silence inside a mark: join them up
                prev = self.pending.pop() if self.pending and self.pending[-1][0] else (True, 0)
                frames += gap[1] + prev[1]
            elif frames < self.dot * BLIP:
                return                                      # a click, not a dit
            if frames >= self.dot * DESPIKE:
                self.runs.append(frames)                    # short marks still count as dots, but do not
        elif self.runs and frames <= self.dot * LONG_GAP:   # drag the dot estimate down
            # Gaps count, but only once a mark has been heard: the silence BEFORE the first mark is not part of
            # the rhythm, and letting it in made the first character of a dash-heavy text (TO MOM) unreadable.
            self.runs.append(frames)
        if len(self.runs) >= PRIME_RUNS:
            self._re_estimate()
        self.pending.append((bool(was_down), frames))
        self._settle()

    def _trusted(self):
        """Is the dot estimate worth acting on yet?

        A run of 36 frames is a dash at 20 wpm and a dot at 7 wpm, and nothing in the signal says which until
        BOTH short and long elements have been heard. So the first runs are held until the recent ones span a
        factor of 2.5 - which happens inside the first character or two of ordinary text - rather than decoded
        against a guess. (A transmission too short to ever show both is decoded anyway once it ends.)
        """
        if len(self.runs) < PRIME_RUNS:
            return False
        if len(self.runs) >= TRUST_RUNS:
            return True
        srt = sorted(self.runs)
        lo = srt[min(len(srt) - 1, int(len(srt) * RUN_PCTL))]
        hi = srt[min(len(srt) - 1, int(len(srt) * 0.8))]
        return lo > 0 and hi / float(lo) >= TRUST_RATIO

    def _settle(self, force=False):
        """Turn held runs into symbols, once there is a dot length to judge them by and a note to believe in."""
        if not self.hold:
            return
        if not force and not self._trusted():
            return
        self.primed = True
        runs, self.pending = self.pending, []
        for down, frames in runs:
            if down:
                self.sym += '-' if frames > self.dot * 2 else '.'
            elif frames > self.dot * 5:
                self._emit()
                if self.text and not self.text.endswith(' '):
                    self.text += ' '
            elif frames > self.dot * 2:
                self._emit()

    def _emit(self):
        if not self.sym:
            return
        self.text += FROM_MORSE.get(self.sym, '?')
        self.chars += 1
        self.sym = ''
        if len(self.text) > MAX_TEXT:
            self.text = self.text[-MAX_TEXT:]

    # -- feeding ----------------------------------------------------------------------------------------
    def feed(self, pcm):
        """`pcm`: bytes of 16-bit little-endian mono, or a list of numbers already scaled -1..1."""
        if isinstance(pcm, (bytes, bytearray, memoryview)):
            n = len(pcm) - (len(pcm) % 2)
            try:
                import numpy as np
                vals = (np.frombuffer(bytes(pcm[:n]), dtype='<i2') / 32768.0).tolist()
            except ImportError:
                import array
                a = array.array('h')
                a.frombytes(bytes(pcm[:n]))
                vals = [v / 32768.0 for v in a]
        else:
            vals = list(pcm)
        self.buf += vals
        self.fftbuf.extend(vals[-FFT_N:])
        now = time.time()
        while len(self.buf) >= self.frame:
            self._frame(self.buf[:self.frame])
            del self.buf[:self.frame]
        self.t = now
        return self.text

    def flush(self):
        """End the character in hand - used when the stream stops, and by the tests.

        A break in the sound is at least a word gap, so the text gets a space: two transmissions either side of
        a pause read as two words rather than running together.
        """
        self._run_ended(self.run, self.down)
        self._settle(force=True)
        self._emit()
        self.run = 0
        if self.text and not self.text.endswith(' '):
            self.text += ' '
        return self.text

    @property
    def wpm(self):
        ms = self.dot * self.frame / float(self.rate) * 1000.0
        return round(1200.0 / ms, 1) if ms > 0 else None

    def state(self):
        # Before the first frame there is no level at all: say so rather than arithmetic on nothing.
        if self.floor_db is None or self.peak_db is None:
            return {'tone': round(self.tone), 'wpm': self.wpm, 'text': self.text, 'chars': self.chars,
                    'level': None, 'span': 0.0, 'snr': round(self.snr, 1), 'signal': False,
                    'down': False, 't': round(self.t, 2)}
        span = round(self.peak_db - self.floor_db, 1)
        return {'tone': round(self.tone), 'wpm': self.wpm, 'text': self.text, 'chars': self.chars,
                'level': round(self.level_db, 1), 'span': span, 'snr': round(self.snr, 1),
                'signal': span >= 6.0 and self.hold > 0,
                'down': bool(self.down), 't': round(self.t, 2)}


def run(port, out_path, tone=None, rate=RATE, idle_stop=0.0, max_secs=0.0):
    """Listen on 127.0.0.1:<port> for the receiver's sound and keep `out_path` up to date. Writes nothing else."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 1 << 20)
    s.bind(('127.0.0.1', int(port)))
    s.settimeout(0.5)
    d = Decoder(rate=rate, tone=tone)
    started, last_write, last_pkt = time.time(), 0.0, time.time()
    while True:
        try:
            pkt = s.recv(65536)
            last_pkt = time.time()
            d.feed(pkt)
        except socket.timeout:
            pass
        except OSError:
            break
        now = time.time()
        if now - last_write >= 0.4:
            last_write = now
            st = dict(d.state(), port=int(port), since=round(started, 2),
                      stream=round(now - last_pkt, 1) < 3.0)
            tmp = out_path + '.tmp'
            try:
                with open(tmp, 'w') as fh:
                    json.dump(st, fh)
                os.replace(tmp, out_path)
            except OSError:
                pass
        if idle_stop and now - last_pkt > idle_stop:
            break
        if max_secs and now - started > max_secs:
            break
    s.close()
    d.flush()                                  # the character in hand when the sound stopped
    try:
        with open(out_path + '.tmp', 'w') as fh:
            json.dump(dict(d.state(), port=int(port), since=round(started, 2), stream=False), fh)
        os.replace(out_path + '.tmp', out_path)
    except OSError:
        pass
    return d
