# SPDX-License-Identifier: GPL-3.0-or-later
"""RDS for the receiver (RBDS, its North American form): what FM broadcast stations send beside their sound, on a
57 kHz subcarrier at 1187.5 bits a second. Receive only. GNU Radio brings the subcarrier down to 0 Hz and filters it
(one block, so the CM4 wakes few threads); the rest is here, with numpy on a few hundred milliseconds at a time
(Demod): the matched filter (root raised cosine, 2375 half-bit symbols a second), the level, the symbol clock (the
2375 Hz line in the signal's power), the carrier phase (the squared symbols, smoothed); then (Decoder) the biphase
pairs, the differential code, block sync with the 10-bit check (one or two wrong bits side by side put right while
in sync), and the groups: 0A/0B (station name, TA, music/speech, other frequencies), 2A/2B (RadioText), 4A (clock
time), 10A (programme type name). The encoder makes test stations for the receiver's made-up signals and for the
tests (no radio involved)."""
import os
import threading
import time

import numpy as np

BITRATE = 1187.5
SYMRATE = 2375.0                       # the half-bit symbols (biphase): what the matched filter and the clock see
POLY = 0x5B9                           # g(x) = x^10 + x^8 + x^7 + x^5 + x^4 + x^3 + 1
OFFSET = (0x0FC, 0x198, 0x168, 0x1B4)  # A, B, C, D
OFFSET_CP = 0x350                      # C' (block 3 of a version B group)
SOFT = 40.0                            # half-bit symbols as signed bytes (feed(), the tests): unit amplitude = 40

# RBDS programme types (NRSC-4-B); stations in Europe use the RDS list, where the numbers mean other things
PTY = ['', 'News', 'Information', 'Sports', 'Talk', 'Rock', 'Classic rock', 'Adult hits', 'Soft rock', 'Top 40',
       'Country', 'Oldies', 'Soft', 'Nostalgia', 'Jazz', 'Classical', 'Rhythm and blues', 'Soft R&B', 'Language',
       'Religious music', 'Religious talk', 'Personality', 'Public', 'College', 'Spanish talk', 'Spanish music',
       'Hip hop', '', '', 'Weather', 'Emergency test', 'Emergency']
# the RDS character table above 0x7F (0x20-0x7E are read as ASCII, as American stations mean them)
HIGH = ('áàéèíìóòúùÑÇŞβ¡Ĳâäêëîïôöûüñçşğıĳªα©‰Ğěňőπ€£$←↑→↓º¹²³±İńűµ¿÷°¼½¾§'
        'ÁÀÉÈÍÌÓÒÚÙŘČŠŽÐĿÂÄÊËÎÏÔÖÛÜřčšžđŀÃÅÆŒŷÝÕØÞŊŔĆŚŹŦðãåæœŵýõøþŋŕćśźŧ ')


def _xpow(n):
    """x^n mod g(x)."""
    r = 1
    for _ in range(n):
        r <<= 1
        if r & 0x400:
            r ^= POLY
    return r


def _crc_tables():
    basis = [_xpow(i + 10) for i in range(16)]    # the check is d(x) x^10 mod g(x): linear in the data bits
    lo, hi = [0] * 256, [0] * 256
    for v in range(256):
        a = b = 0
        for i in range(8):
            if v >> i & 1:
                a ^= basis[i]
                b ^= basis[i + 8]
        lo[v], hi[v] = a, b
    return lo, hi


_LO, _HI = _crc_tables()


def check(data):
    """The 10-bit check of a 16-bit word (before the offset word is added)."""
    return _HI[data >> 8] ^ _LO[data & 0xFF]


def syndrome(word):
    """What a received 26-bit block leaves when its check is taken off: its offset word when it is whole."""
    return check(word >> 10) ^ (word & 0x3FF)


# the errors put right while in sync: one wrong bit, or two side by side (one wrong half-bit pair on the air makes two
# wrong bits through the differential code); an error of pattern e moves the syndrome by syndrome(e)
FIX = {syndrome(e): e for e in [1 << i for i in range(26)] + [3 << i for i in range(25)]}
assert len(FIX) == 51


def char(c):
    if 0x20 <= c <= 0x7E:
        return chr(c)
    if 0x80 <= c <= 0xFF:
        return HIGH[c - 0x80]
    return ' '


def call_sign(pi):
    """The call letters an American station's PI code stands for (RBDS), or None."""
    if pi >> 8 == 0xAF:
        pi = (pi & 0xFF) << 8
    elif pi >> 12 == 0xA:
        pi = ((pi & 0x0F00) << 4) | (pi & 0xFF)
    if 0x1000 <= pi <= 0x54A7:
        n, first = pi - 0x1000, 'K'
    elif 0x54A8 <= pi <= 0x994F:
        n, first = pi - 0x54A8, 'W'
    else:
        return None
    return first + chr(65 + n // 676) + chr(65 + n % 676 // 26) + chr(65 + n % 26)


def mjd_date(mjd):
    """A Modified Julian Day as (year, month, day) (the RDS standard's formula)."""
    yp = int((mjd - 15078.2) / 365.25)
    mp = int((mjd - 14956.1 - int(yp * 365.25)) / 30.6001)
    day = mjd - 14956 - int(yp * 365.25) - int(mp * 30.6001)
    k = 1 if mp in (14, 15) else 0
    return 1900 + yp + k, mp - 1 - k * 12, day


def rrc(fs, rs, n):
    """Root raised cosine taps (roll-off 1, as the RDS standard's), n of them at fs for rs symbols a second, sum 1."""
    t = (np.arange(n) - (n - 1) / 2.0) / fs * rs              # in symbols
    d = 1 - 16 * t ** 2
    near = np.abs(d) < 1e-6
    h = np.where(near, np.pi / 4, 4 * np.cos(2 * np.pi * t) / np.where(near, 1.0, d)) / np.pi
    return (h / h.sum()).astype(np.float32)


class Demod:
    """Complex samples of the subcarrier at 0 Hz (about 16000 a second, filtered to 2.6 kHz) to soft half-bit
    symbols (about +-1). Block by block, with what it needs of the last block kept: the matched filter, the level,
    the symbol instants (the phase of the 2375 Hz line in |y|^2: the power dips between symbols of opposite sign),
    cubic interpolation there, and the carrier phase (the squared symbols' phase over a window, unwrapped, halved;
    the half-turn left over is the differential code's business)."""
    W = 41                                                    # symbols in the carrier window (an odd number)

    def __init__(self, fs):
        self.fs = float(fs)
        self.T = self.fs / SYMRATE
        self.h = rrc(self.fs, SYMRATE, int(8 * self.T) | 1)
        self.reset()

    def reset(self):
        self.tail = np.zeros(len(self.h) - 1, dtype=np.complex64)
        self.n0 = 0                                           # the sample number of y[0] in this block
        self.ytail = np.zeros(0, dtype=np.complex64)          # the last samples, for interpolation across blocks
        self.X = 0j                                           # the 2375 Hz line (smoothed)
        self.next = None                                      # where the next symbol falls (sample number)
        self.lvl = None
        self.stail = np.zeros(0, dtype=np.complex64)          # symbols kept for the carrier window
        self.phi = None                                       # the last carrier phase (doubled, unwrapped)

    def process(self, z):
        x = np.concatenate([self.tail, z.astype(np.complex64)])
        y = np.convolve(x, self.h, mode='valid').astype(np.complex64)
        self.tail = x[len(x) - (len(self.h) - 1):]
        if not len(y):
            return np.zeros(0, dtype=np.float32)
        p = float(np.mean(y.real ** 2 + y.imag ** 2))
        self.lvl = p if self.lvl is None else 0.7 * self.lvl + 0.3 * p
        y = y / np.float32(np.sqrt(self.lvl) + 1e-9)
        n = self.n0 + np.arange(len(y), dtype=np.float64)
        e = y.real.astype(np.float64) ** 2 + y.imag.astype(np.float64) ** 2
        ph = np.mod(n / self.T, 1.0) * 2 * np.pi
        self.X = 0.6 * self.X + complex(np.sum(e * np.exp(-1j * ph)))
        frac = (-np.angle(self.X) / (2 * np.pi)) % 1.0       # the symbol instants: (k + frac) * T
        # the samples at hand: the last block's 4 plus this block's (interpolation needs one before and two after;
        # with 4 the last block's last instant and this block's first meet, so none falls between them)
        yy = np.concatenate([self.ytail, y])
        b0 = self.n0 - len(self.ytail)
        lo, hi = b0 + 1, b0 + len(yy) - 3
        start = lo if self.next is None else max(lo, self.next - self.T / 2)
        k0 = int(np.ceil(start / self.T - frac))
        t = (np.arange(k0, int(np.floor(hi / self.T - frac)) + 1) + frac) * self.T
        self.n0 += len(y)
        self.ytail = yy[-4:]
        if not len(t):
            return np.zeros(0, dtype=np.float32)
        self.next = t[-1] + self.T
        i = np.floor(t - b0).astype(np.int64)
        mu = (t - b0 - i).astype(np.float32)
        s = (yy[i - 1] * (-mu * (mu - 1) * (mu - 2) / 6) + yy[i] * ((mu + 1) * (mu - 1) * (mu - 2) / 2)
             + yy[i + 1] * (-(mu + 1) * mu * (mu - 2) / 2) + yy[i + 2] * ((mu + 1) * mu * (mu - 1) / 6))
        # the carrier: the squared symbols' phase over W symbols around each (centred: the newest W/2 wait)
        S = np.concatenate([self.stail, s.astype(np.complex64)])
        h = self.W // 2
        if len(S) < 2 * h + 1:
            self.stail = S
            return np.zeros(0, dtype=np.float32)
        q = (S * S).astype(np.complex128)
        c = np.concatenate([[0], np.cumsum(q)])
        m = c[2 * h + 1:] - c[:len(c) - 2 * h - 1]            # the sums for symbols h .. len(S)-h-1
        a = np.unwrap(np.angle(m))
        if self.phi is not None:
            a += 2 * np.pi * np.round((self.phi - a[0]) / (2 * np.pi))
        self.phi = float(a[-1])
        out = (S[h:len(S) - h] * np.exp(-0.5j * a)).real.astype(np.float32)
        self.stail = S[len(S) - 2 * h:]
        return out


class Decoder:
    """The station's data out (snapshot()) from complex samples of the subcarrier (feed_iq(), through Demod) or from
    half-bit symbols (feed(): signed bytes, the tests). The feeding runs in the reader thread; reset() and
    snapshot() in the receiver's thread."""

    def __init__(self):
        self.lock = threading.Lock()
        self.gen = 0
        self.demod = None
        self.reset()

    def set_rate(self, fs):
        """The sample rate of what feed_iq() will get (a new one starts the demodulator afresh)."""
        with self.lock:
            if self.demod is None or abs(self.demod.fs - fs) > 1e-6:
                self.demod = Demod(fs)

    def restart(self):
        """A new stream of samples from the same station (the flowgraph was rewired): the demodulator and the block
        sync start again; what the station said stays."""
        with self.lock:
            self._stream()

    def _stream(self):
        self.skip_until = time.time() + 0.4          # samples still on their way from before
        if self.demod is not None:
            self.demod.reset()
        self.buf = np.zeros(0, dtype=np.float32)
        self.pos = 0                                  # where the next pair starts, counted from buf[0]
        self.e = [0.0, 0.0]                           # how well each pairing fits (the right one: opposite halves)
        self.phase = 0
        self.last = 0                                 # the last biphase bit (for the differential code)
        self.reg, self.nbits = 0, 0
        self.cands = []                               # unsynchronised: (bit number, block 0-3) of whole blocks seen
        self.sync, self.blk, self.bitc = False, 0, 0
        self.group = [None] * 4
        self.recent = []                              # the last 50 blocks while in sync: True = good

    def reset(self):
        """Another station (or none): everything starts again."""
        with self.lock:
            self.gen += 1
            self._stream()
            self.good = self.bad = 0
            self.pi_seen, self.pi_count, self.pi = None, 0, None
            self.groups, self.heard_at, self.synced_at = 0, None, None
            self.forget()

    # --- symbols to bits ------------------------------------------------------------------------------------
    def feed(self, raw):
        """raw: one signed byte per half-bit symbol (SOFT = 1.0)."""
        with self.lock:
            if time.time() >= self.skip_until:
                self.symbols(np.frombuffer(raw, dtype=np.int8).astype(np.float32) / SOFT)

    def feed_iq(self, z):
        """z: complex64 samples of the subcarrier at 0 Hz, at the rate set_rate() was told."""
        with self.lock:
            if time.time() >= self.skip_until and self.demod is not None:
                self.symbols(self.demod.process(z))

    def symbols(self, y):
        """Soft half-bit symbols (about +-1) to bits (under the lock)."""
        if not len(y):
            return
        n0 = len(self.buf)
        self.buf = np.concatenate([self.buf, y])
        # which halves belong together: the right pairing has opposite halves every time, the wrong one half
        # the time; compare them over the new symbols (with some memory, and a margin before switching)
        seg = self.buf[max(0, n0 - 1):]
        for ph in (0, 1):
            start = (max(0, n0 - 1) + ph) % 2
            a, b = seg[start::2], seg[start + 1::2]
            k = min(len(a), len(b))
            self.e[ph] = 0.98 ** k * self.e[ph] + float(np.abs(a[:k] - b[:k]).sum())
        # pair phases are counted from buf[0]: phase p means pairs start at even (p=0) or odd (p=1) indexes
        want = self.phase
        if self.e[1 - self.phase] > 1.25 * self.e[self.phase] + 1.0:
            want = 1 - self.phase
        if want != self.phase:
            self.phase = want
            self.pos += 1                         # a half-bit slip: the block sync finds its feet again
        if self.pos % 2 != self.phase:
            self.pos += 1
        m = (len(self.buf) - self.pos) // 2
        bits = []
        if m > 0:
            pair = self.buf[self.pos:self.pos + 2 * m]
            hard = (pair[0::2] > pair[1::2]).astype(np.int8)
            prev = np.concatenate([[self.last], hard[:-1]]).astype(np.int8)
            bits = (hard ^ prev).tolist()             # differential: a change means 1
            self.last = int(hard[-1])
            self.pos += 2 * m
        keep = max(0, self.pos - 2)
        keep -= keep % 2                          # buf[0] stays at an even symbol, so the phase keeps its meaning
        self.buf = self.buf[keep:]
        self.pos -= keep
        for b in bits:
            self.bit(b)

    # --- block sync ---------------------------------------------------------------------------------------
    def bit(self, b):
        self.reg = ((self.reg << 1) | b) & 0x3FFFFFF
        self.nbits += 1
        if not self.sync:
            if self.nbits < 26:
                return
            s = syndrome(self.reg)
            blk = 2 if s == OFFSET_CP else OFFSET.index(s) if s in OFFSET else None
            if blk is None:
                return
            for n, k in self.cands:
                d = self.nbits - n
                if d % 26 == 0 and 0 < d // 26 <= 6 and (k + d // 26) % 4 == blk:
                    self.sync, self.blk, self.bitc = True, blk, 0
                    self.recent, self.group = [], [None] * 4
                    self.synced_at = time.time()
                    self.block(self.reg, blk, True)
                    break
            else:
                self.cands = [(n, k) for n, k in self.cands if self.nbits - n <= 6 * 26] + [(self.nbits, blk)]
            return
        self.bitc += 1
        if self.bitc < 26:
            return
        self.bitc = 0
        self.blk = (self.blk + 1) % 4
        s = syndrome(self.reg)
        want = OFFSET[self.blk]
        ok = s == want or (self.blk == 2 and s == OFFSET_CP)
        word = self.reg
        if not ok and self.recent and self.recent[-1]:    # put it right (not after a bad block: noise would pass)
            for o in ((want, OFFSET_CP) if self.blk == 2 else (want,)):
                e = FIX.get(s ^ o)
                if e is not None:
                    word, ok = self.reg ^ e, True
                    break
        self.block(word if ok else None, self.blk, ok)

    def block(self, word, blk, ok):
        self.recent.append(ok)
        if ok:
            self.good += 1
        else:
            self.bad += 1
        if len(self.recent) >= 50:
            if self.recent.count(False) > 35:         # lost: look for the blocks again
                self.sync, self.cands, self.nbits = False, [], 0
            self.recent = []
        if blk == 0:
            self.group = [None] * 4
        self.group[blk] = (word >> 10) if word is not None else None
        if blk == 0 and word is not None and syndrome(word) == OFFSET[0]:
            pi = word >> 10
            if pi == self.pi_seen:
                self.pi_count += 1
            else:
                self.pi_seen, self.pi_count = pi, 1
            if self.pi_count >= 2 and pi != self.pi:
                if self.pi is not None:               # another station: forget what the last one said
                    self.forget()
                self.pi = pi
        if blk == 3:
            self.parse(self.group)

    def forget(self):
        self.ps, self.ps_got = [' '] * 8, 0
        self.rt, self.rt_ab, self.rt_got, self.rt_len = [' '] * 64, None, 0, 64
        self.ptyn, self.ptyn_ab, self.ptyn_got = [' '] * 8, None, 0
        self.pty = self.tp = self.ta = self.ms = None
        self.af, self.ct, self.di = set(), None, 0

    # --- groups -------------------------------------------------------------------------------------------
    def parse(self, g):
        a, b, c, d = g
        if b is None or self.pi is None:
            return
        ver = b >> 11 & 1
        if a is not None and a != self.pi:
            return
        if ver and c is not None and c != self.pi:
            return
        typ = b >> 12
        self.groups += 1
        self.heard_at = time.time()
        self.tp, self.pty = bool(b >> 10 & 1), b >> 5 & 0x1F
        if typ == 0:
            self.ta, self.ms = bool(b >> 4 & 1), bool(b >> 3 & 1)
            seg = b & 3
            if b >> 2 & 1:
                self.di |= 1 << (3 - seg)
            else:
                self.di &= ~(1 << (3 - seg))
            if d is not None:
                self.ps[2 * seg], self.ps[2 * seg + 1] = char(d >> 8), char(d & 0xFF)
                self.ps_got |= 1 << seg
            if not ver and c is not None:
                for code in (c >> 8, c & 0xFF):
                    if 1 <= code <= 204 and len(self.af) < 25:
                        self.af.add(875 + code)       # in 100 kHz
        elif typ == 2:
            ab = b >> 4 & 1
            if ab != self.rt_ab:                      # the text's A/B flag changed: a new text
                self.rt, self.rt_got, self.rt_len, self.rt_ab = [' '] * 64, 0, 64, ab
            seg = b & 0xF
            chars = [] if ver else ([c >> 8, c & 0xFF] if c is not None else None)
            if chars is not None and d is not None:
                chars += [d >> 8, d & 0xFF]
                at = seg * len(chars)
                for i, ch in enumerate(chars):
                    if ch == 0x0D:                    # the end of a text shorter than the room for it
                        self.rt_len = min(self.rt_len, at + i)
                        break
                    if at + i < 64:
                        self.rt[at + i] = char(ch)
                self.rt_got |= 1 << seg
        elif typ == 4 and not ver and c is not None and d is not None:
            mjd = (b & 3) << 15 | c >> 1
            hour, minute = (c & 1) << 4 | d >> 12, d >> 6 & 0x3F
            off = (d & 0x1F) * (-30 if d >> 5 & 1 else 30)
            if mjd > 15079 and hour < 24 and minute < 60:
                t = (hour * 60 + minute + off) % 1440
                day = mjd + (hour * 60 + minute + off) // 1440
                y, m, dd = mjd_date(day)
                self.ct = '%04d-%02d-%02d %02d:%02d' % (y, m, dd, t // 60, t % 60)
        elif typ == 10 and not ver and c is not None and d is not None:
            ab = b >> 4 & 1
            if ab != self.ptyn_ab:
                self.ptyn, self.ptyn_got, self.ptyn_ab = [' '] * 8, 0, ab
            seg = b & 1
            for i, ch in enumerate((c >> 8, c & 0xFF, d >> 8, d & 0xFF)):
                self.ptyn[4 * seg + i] = char(ch)
            self.ptyn_got |= 1 << seg

    # --- for the page -------------------------------------------------------------------------------------
    def snapshot(self):
        with self.lock:
            now = time.time()
            fresh = self.heard_at is not None and now - self.heard_at < 10
            q = None
            if self.sync and self.recent:
                q = round(100.0 * self.recent.count(True) / len(self.recent))
            out = {'sync': self.sync, 'q': q, 'groups': self.groups, 'fresh': fresh}
            if self.pi is None:
                return out
            rt = ''.join(self.rt[:self.rt_len]).rstrip() if self.rt_got else ''
            out.update({'pi': '%04X' % self.pi, 'call': call_sign(self.pi),
                        'ps': ''.join(self.ps) if self.ps_got else '', 'ps_full': self.ps_got == 15,
                        'rt': rt, 'pty': self.pty, 'ptyn': PTY[self.pty] if self.pty is not None else '',
                        'pname': ''.join(self.ptyn).strip() if self.ptyn_got == 3 else '',
                        'tp': self.tp, 'ta': self.ta, 'ms': None if self.ms is None else ('music' if self.ms else 'speech'),
                        'stereo': bool(self.di & 1) if self.ps_got == 15 else None,
                        'af': ['%.1f' % (x / 10.0) for x in sorted(self.af)][:25], 'ct': self.ct})
            return out


class Reader:
    """The pipe GNU Radio writes the subcarrier's samples into (complex64; each flowgraph's sink gets its own copy of
    the write end, which it closes when it goes) and the thread that decodes them. The receiver keeps the write end,
    so the pipe never ends."""

    def __init__(self):
        self.dec = Decoder()
        self.r, self.w = os.pipe()
        try:
            import fcntl
            fcntl.fcntl(self.w, 1031, 1 << 20)          # F_SETPIPE_SZ: about 8 s of samples
        except (ImportError, OSError):
            pass
        threading.Thread(target=self.loop, daemon=True).start()

    def fd(self, rate):
        """A write end for a new sink, whose samples come at `rate` a second (a new stream: the demodulator and the
        block sync start again; what the station said stays)."""
        self.dec.set_rate(rate)
        self.dec.restart()
        return os.dup(self.w)

    def loop(self):
        rest = b''
        while True:                                     # it must keep reading: a full pipe would stop the flowgraph
            try:
                b = os.read(self.r, 1 << 20)
            except OSError:
                time.sleep(0.1)
                continue
            if not b:
                return
            b = rest + b
            k = len(b) // 8 * 8
            rest = b[k:]
            try:
                self.dec.feed_iq(np.frombuffer(b[:k], dtype=np.complex64))
            except Exception:                           # a bad moment in the decoder must not stop the reading
                self.dec.reset()
            time.sleep(0.2)                             # let a few thousand samples gather: fewer, bigger reads


# --------------------------------------------------------------------------------------------- test stations
def text_bytes(s):
    out = []
    for ch in s:
        o = ord(ch)
        out.append(o if 0x20 <= o <= 0x7E else 0x80 + HIGH.index(ch) if ch in HIGH else 0x20)
    return out


def groups_for(pi, ps, rt, pty=0, tp=False, ct=None, version_b=False, ab=0):
    """A cycle of groups (4 words each) for a made-up station: the name and the text interleaved, then the time."""
    ps = text_bytes((ps + ' ' * 8)[:8])
    rtb = text_bytes(rt[:64])
    if len(rtb) < 64:
        rtb.append(0x0D)
    per = 2 if version_b else 4
    while len(rtb) % per:
        rtb.append(0x20)
    nrt = len(rtb) // per
    head = lambda typ: (typ << 12) | (int(version_b) << 11) | (int(tp) << 10) | (pty << 5)
    out = []
    for i in range(max(4, nrt)):
        seg = i % 4
        c0 = pi if version_b else (0xE0 << 8 | 0xCD)       # 0A: "no other frequencies" with a filler
        out.append((pi, head(0) | 1 << 3 | seg, c0, ps[2 * seg] << 8 | ps[2 * seg + 1]))
        if i < nrt:
            ch = rtb[per * i:per * i + per]
            if version_b:
                out.append((pi, head(2) | ab << 4 | i, pi, ch[0] << 8 | ch[1]))
            else:
                out.append((pi, head(2) | ab << 4 | i, ch[0] << 8 | ch[1], ch[2] << 8 | ch[3]))
    if ct is not None and not version_b:                    # (mjd, hour, minute, offset in half hours)
        mjd, hour, minute, off = ct
        out.append((pi, head(4) | mjd >> 15, (mjd & 0x7FFF) << 1 | hour >> 4,
                    (hour & 0xF) << 12 | minute << 6 | (0x20 if off < 0 else 0) | abs(off)))
    return out


def group_bits(groups):
    """The groups as bits: each 16-bit word with its check and offset word (26 bits a block, first bit first)."""
    bits = []
    for g in groups:
        version_b = g[1] >> 11 & 1
        for k, w in enumerate(g):
            off = OFFSET_CP if (k == 2 and version_b) else OFFSET[k]
            word = w << 10 | (check(w) ^ off)
            bits.extend((word >> (25 - i)) & 1 for i in range(26))
    return bits


def baseband(groups, rate, start=0):
    """One cycle of the station's data as the 57 kHz carrier's amplitude, at `rate` samples a second (to repeat
    without a seam): differential code, biphase, root raised cosine shaping (as the RDS standard's transmitter).
    Peak amplitude 1."""
    bits = group_bits(groups)
    enc, e = [], start
    for b in bits:
        e ^= b
        enc.append(e)
    if e != start:                                  # the code would not meet itself at the seam: send it twice
        for b in bits:
            e ^= b
            enc.append(e)
    n = len(enc)
    g = 16                                          # samples per half-bit while shaping (38 kHz)
    imp = np.zeros(n * 2 * g)
    v = np.array(enc, dtype=float) * 2 - 1
    imp[0::2 * g] = v
    imp[g::2 * g] = -v
    fs = SYMRATE * g
    spec = np.fft.rfft(imp)
    f = np.arange(len(spec)) * fs / len(imp)
    h = np.where(f <= SYMRATE, np.cos(np.pi * f / (2 * SYMRATE)), 0.0)
    m = int(round(len(imp) * rate / fs))
    out = np.fft.irfft(spec * h, n=m) * (m / len(imp))
    return (out / np.max(np.abs(out))).astype(np.float32)
