#!/usr/bin/python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""digi-listen: Spectral's own receiver. Receive only.   (v2 17 Nov 2026)

Started by `digi-radio listen` as the desktop user. One SDR, one channel heard at a time, on any frequency the SDR
tunes: WFM (mono or stereo, with RDS: the station's name, text, programme type and call letters), NFM, AM, USB, LSB,
CW, DSB and raw I/Q, with bandwidth, squelch, gain, AGC, de-emphasis and the tone filter set from the radio app.
Besides the channel it hears, it watches everything the SDR hears with an FFT: that draws the spectrum and waterfall,
opens the squelch, and scans a list (a favorites group or a band): it hops to the next item with a signal, holds while
it talks and moves on after the hang time. Nothing is transmitted. The sound goes straight to PipeWire (pw-cat,
48 kHz stereo).

Lists come from rxlib (~/.config/digi-radio/favorites.json); the page server sends the group in use. The settings
and where it was tuned are kept in ~/.config/digi-radio/receiver.json, so the next start opens where it stopped.

Files in the runtime folder (memory only): listen.json (the state, 4 times a second), spectrum.json (the waterfall:
one row of the spectrum, the part on screen, levels over the noise floor in quarter dB), listen.sock (commands, one
JSON object per datagram), listen.pid.
Commands: {"cmd":"tune","f":Hz} (or "mhz")  {"cmd":"nudge","d":Hz} (or "to":Hz)  {"cmd":"snap"}  {"cmd":"next","d":1}
  {"cmd":"go","i":3}  {"cmd":"group","g":{...},"i":0}  {"cmd":"scan"} (or "on":true)  {"cmd":"lock"}
  {"cmd":"unlock_all"}  {"cmd":"set","k":"mode","v":"usb"}  {"cmd":"adj","k":"bw","d":1}  {"cmd":"quit"}
  Settings: mode bw sql vol gain agc deemph stereo rds tone pitch step zoom rate ppm bias dcblock fft fps avg hang wfmin
  wfmax.
Start: digi-listen.py resume | group GID INDEX | tune MHz [mode] | BAND INDEX (the form before v2).
DIGI_LISTEN_FAKE=1 runs without a radio or GNU Radio on a made-up spectrum (page tests). DIGI_LISTEN_SIM=1 runs GNU
Radio on made-up signals instead of the SDR (DIGI_LISTEN_SIM_SIG="MHz:mode,..."; wfmr: a stereo station with RDS),
and DIGI_LISTEN_AUDIO=file writes
the sound there instead of playing it (receiver tests).
"""
import base64
import bisect
import collections
import gc
import json
import math
import os
import random
import socket
import struct
import subprocess
import sys
import threading
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import rdslib  # noqa: E402
import rxlib  # noqa: E402

FAKE = os.environ.get('DIGI_LISTEN_FAKE') == '1'
SIM = os.environ.get('DIGI_LISTEN_SIM') == '1'
AUDIO_FILE = os.environ.get('DIGI_LISTEN_AUDIO')
AUDIO_RATE = 48000
# How much sound pw-cat holds before it needs the next write. This was 120 ms, which is tight on the CM4: the
# flowgraph writes into a pipe, and anything that keeps its thread off the processor for longer than the buffer
# lasts is heard as a gap. With a browser window open the kit ran at a load of 2.3 and the sound broke up; a
# quarter of a second of buffer rides over that, and a quarter of a second of delay is nothing when listening.
# DIGI_AUDIO_LATENCY overrides it (pw-cat's own syntax, e.g. "120ms" or a sample count) without a rebuild.
AUDIO_LATENCY = os.environ.get('DIGI_AUDIO_LATENCY') or '250ms'
STALE = 4.0                          # seconds without new samples before the SDR counts as hung
WEDGED = 45.0                        # the loop has not come round in this long: it is not coming round
DWELL = 0.15                         # seconds after retuning before the spectrum is judged
EDGE_FRAC = 0.42                     # the part of the band either side of the centre the SDR hears well
# HD Radio's own sample rate. nrsc5 assumes exactly this on its IQ input and has no option to be told
# otherwise, so while the tee is feeding it the dongle runs here and nowhere else. Measured: digirx does
# run at this rate despite the non-integer quarter ("1488375 S/s -> 48000 Hz audio, wide FM").
HD_IQ_RATE = 1488375
MAXBINS = 1200                       # a waterfall row has at most this many values
DC_MASK_HZ = 2500                    # the RTL's DC spike: drawn from its neighbours
TUNER = (24000000, 1766000000)       # the R860 tuner; below it the RTL samples its Q input directly
DIRECT = (500000, 28800000)
LEVEL_FRESH = 0.6
MODES = rxlib.MODES
OPTS = rxlib.OPTS
GAINS = rxlib.RTL_GAINS
SNAP_WIN = {'wfm': 120000, 'nfm': 15000, 'am': 12000, 'dsb': 12000, 'usb': 3000, 'lsb': 3000, 'cw': 1500, 'raw': 20000}
SNAP_ROUND = {'wfm': 100000, 'nfm': 1250, 'am': 100, 'dsb': 100, 'usb': 10, 'lsb': 10, 'cw': 10, 'raw': 100}
DIST_DB = {'wfm': 0.02, 'nfm': 0.5, 'am': 0.5, 'dsb': 0.5, 'usb': 2.0, 'lsb': 2.0, 'cw': 4.0, 'raw': 0.5}
SSB_LOW = 150                        # Hz between the carrier and the sideband's lowest audio
# SoapySDR's name for Lime's radios. Lime Suite NG, the only Lime software that knows the LimeSDR Micro, registers
# 'limesuiteng'; the older Lime Suite (Debian's soapysdr-module-lms7) registers 'lime' and still drives older LimeSDRs.
SOAPY_LIME = 'driver=limesuiteng'
SOAPY_LIME_OLD = 'driver=lime'
DEFAULTS = {
    'f': 162550000, 'mode': 'nfm', 'g': 'noaa', 'i': 6,
    'bw': dict(rxlib.DEF_BW),
    'step': {'wfm': 100000, 'nfm': 12500, 'am': 5000, 'usb': 100, 'lsb': 100, 'cw': 50, 'dsb': 1000, 'raw': 10000},
    'sql': 10.0, 'vol': 0.6, 'gain': 40.2, 'agc': 'med', 'deemph': 75, 'stereo': False, 'tone': True, 'pitch': 700,
    'zoom': 0, 'rate': 1024000, 'ppm': 0, 'bias': False, 'dcblock': False, 'fft': 2048, 'fps': 10, 'avg': 0.35,
    'hang': 2.5, 'wfmin': 0, 'wfmax': 40, 'recskip': False, 'rds': True,
    'engine': 'flowgraph',
    'dev': 'rtl', 'amp': False, 'soapy': SOAPY_LIME, 'devgain': {'hackrf': 40, 'soapy': 36}, 'devrate': {'hackrf': 2000000, 'soapy': 2000000},
}
# the radios the receiver can use (receive only): the AIO's RTL-SDR, a HackRF on USB, any SoapySDR radio (LimeSDR)
DEVICES = {
    'rtl': {'name': 'AIO RTL-SDR', 'usb': ('0bda:2838', '0bda:2832'), 'range': (DIRECT[0], TUNER[1])},
    'hackrf': {'name': 'HackRF', 'usb': ('1d50:6089', '1d50:604b', '1d50:cc15'), 'range': (1000000, 6000000000),
               'rates': [2000000, 2400000, 4000000]},           # more than 4 MHz is too much for the CM4
    'soapy': {'name': 'LimeSDR (SoapySDR)', 'usb': (), 'range': (30000000, 3800000000),
              'rates': [1000000, 2000000, 4000000]},
}
TEST_DEVS = os.environ.get('DIGI_LISTEN_DEVS')       # tests: the radios to take as plugged in (comma separated)
HACKRF_GAINS = [0, 8, 16, 24, 32, 40, 48, 56, 64, 72, 80, 88, 96, 102]   # LNA (0-40, steps of 8) + VGA (0-62, steps of 2)
SOAPY_GAINS = [0, 6, 12, 18, 24, 30, 36, 42, 48, 54, 60, 66, 73]


def usb_ids():
    """vendor:product of every USB device (from /sys, no lsusb needed)."""
    out = set()
    base = '/sys/bus/usb/devices'
    try:
        for d in os.listdir(base):
            try:
                v = open(os.path.join(base, d, 'idVendor')).read().strip()
                pr = open(os.path.join(base, d, 'idProduct')).read().strip()
                out.add('%s:%s' % (v, pr))
            except OSError:
                continue
    except OSError:
        pass
    return out


def hackrf_split(total):
    """A HackRF's total gain as LNA (0-40, steps of 8) and VGA (0-62, steps of 2)."""
    total = max(0, min(102, int(total)))
    lna = min(40, int(round(total * 40.0 / 102 / 8)) * 8)
    return lna, max(0, min(62, (total - lna) // 2 * 2))


RECDIR = os.path.join(os.path.expanduser('~'), 'Recordings', 'Radio')    # recordings stay on this kit
REC_MIN_FREE = 1500 * 2 ** 20                                               # recording stops below this much free space
REC_MAX_BYTES = 3900 * 2 ** 20                                              # a WAV file's limit is 4 GB
CHAIN_KEYS = ('mode', 'bw', 'agc', 'deemph', 'stereo', 'tone', 'pitch', 'rds')   # a change rewires the channel
WIRE_KEYS = ('fft', 'avg', 'dcblock')                                        # a change rewires the spectrum
OPEN_KEYS = ('rate', 'bias')                                                 # a change opens the SDR anew


def all_finite(v):
    """False when a NaN or an infinity hides anywhere in a command. JSON carries both - 1e999 reads back as inf -
    and int(round(inf)) raises an error the command loop did not catch, so one such number ended the receiver."""
    if isinstance(v, float):
        return math.isfinite(v)
    if isinstance(v, dict):
        return all(all_finite(x) for x in v.values())
    if isinstance(v, (list, tuple)):
        return all(all_finite(x) for x in v)
    return True


class SdrHung(Exception):
    """The dongle stopped sending samples, or its flowgraph would not stop: only a power cycle helps."""


def rtdir():
    d = os.path.join(os.environ.get('XDG_RUNTIME_DIR') or '/run/user/%d' % os.getuid(), 'digi-radio')
    os.makedirs(d, mode=0o700, exist_ok=True)
    return d


def wav_info(path):
    """(rate, channels, seconds) of a 16-bit WAV file, or None."""
    import wave
    try:
        with wave.open(path, 'rb') as w:
            if w.getsampwidth() != 2:
                return None
            return w.getframerate(), w.getnchannels(), w.getnframes() / float(w.getframerate())
    except (OSError, EOFError, Exception):
        return None


def iq_centre(path):
    """The centre frequency in an IQ recording's name (SDR++'s form: baseband_<Hz>Hz_...)."""
    import re
    m = re.search(r'_(\d{5,10})Hz[_.]', os.path.basename(path))
    return int(m.group(1)) if m else None


def gap_of(mode):
    """How far a channel keeps from the RTL's DC spike."""
    return 95000 if mode == 'wfm' else 20000


def pick_div(rate, lo, hi, target):
    """(divider, rate/divider) with an integer result between lo and hi, closest to target."""
    best = None
    for d in range(1, 400):
        c = rate / d
        if c < lo:
            break
        if c > hi or c != int(c):
            continue
        if best is None or abs(c - target) < abs(best[1] - target):
            best = (d, int(c))
    return best


def wfm_plan(rate):
    return pick_div(rate, 200000, 340000, 256000) or (max(1, int(rate // 256000)), int(rate // max(1, int(rate // 256000))))


def narrow_plan(rate):
    return pick_div(rate, 24000, 64000, 48000) or (max(1, int(rate // 48000)), int(rate // max(1, int(rate // 48000))))


def plan(freqs, modes, edge):
    """Group a list's frequencies into spans the dongle hears at once: [{'centre': Hz, 'idx': [...]}]."""
    order = sorted(range(len(freqs)), key=lambda i: freqs[i])
    groups, cur = [], []
    for i in order:
        width = 2 * (edge - gap_of(modes[i]) - 10000)
        if cur and freqs[i] - freqs[cur[0]] > width:
            groups.append(cur)
            cur = []
        cur.append(i)
    if cur:
        groups.append(cur)
    spans = []
    for g in groups:
        lo, hi = freqs[g[0]], freqs[g[-1]]
        gap = max(gap_of(modes[i]) for i in g)
        centre = (lo + hi) / 2.0
        for _ in range(60):                       # move the centre off any channel
            if all(abs(freqs[i] - centre) >= gap for i in g):
                break
            centre += gap / 2.0
        if any(abs(freqs[i] - centre) > edge for i in g):
            centre = lo - gap                     # a lone channel or a tight group: sit just below it
        spans.append({'centre': float(centre), 'idx': sorted(g)})
    return spans


# ------------------------------------------------------------------------------------------------ remote control
GQRX_MODES = {'FM': 'nfm', 'WFM': 'wfm', 'WFM_ST': 'wfm', 'WFM_ST_OIRT': 'wfm', 'AM': 'am', 'AMS': 'am', 'LSB': 'lsb',
              'USB': 'usb', 'CW': 'cw', 'CWU': 'cw', 'CWR': 'cw', 'CWL': 'cw', 'RAW': 'raw', 'DSB': 'dsb'}
MODE_GQRX = {'nfm': 'FM', 'wfm': 'WFM', 'am': 'AM', 'lsb': 'LSB', 'usb': 'USB', 'cw': 'CW', 'raw': 'RAW', 'dsb': 'AM'}
DUMP_STATE = """0
2
2
150000.000000 1766000000.000000 0x1ff -1 -1 0x10000003 0x3
0 0 0 0 0 0 0
0 0 0 0 0 0 0
0x1ff 1
0x1ff 0
0 0
0x1e 2400
0x2 500
0x1 8000
0x1 2400
0x20 15000
0x20 8000
0x40 230000
0 0
0
0
0
0
0
0
0
0
0x40000020
0x20
0
0
"""


class RigServer:
    """A small part of Hamlib's rigctld protocol, as Gqrx answers it (port 7356): f, F, m, M, l/L STRENGTH, SQL and AF,
    u/U RECORD and RDS, p RDS_PI, RDS_PS_NAME and RDS_RADIOTEXT, v, V, s, AOS, LOS, \\dump_state, \\chk_vfo,
    \\get_powerstat, q. Clients: Gpredict, SDR++'s rigctl client,
    fldigi, WSJT-X (Hamlib "NET rigctl"). It only tunes the receiver; it never transmits. Off until switched on; on the
    kit only (127.0.0.1) unless "network" is chosen."""

    def __init__(self, rx, bind, port):
        self.rx, self.port, self.q = rx, port, collections.deque(maxlen=200)
        self.ls = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.ls.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.ls.bind((bind, port))
        self.ls.listen(4)
        self.bind, self.clients, self.stop_flag = bind, {}, False
        self.thread = threading.Thread(target=self.loop, daemon=True)
        self.thread.start()

    def close(self):
        """Stop, and wait for the thread: a socket closed while select() still holds it keeps its port busy."""
        self.stop_flag = True
        for c in list(self.clients):
            try:
                c.close()
            except OSError:
                pass
        try:
            self.ls.close()
        except OSError:
            pass
        self.thread.join(1.5)

    def loop(self):
        import select
        while not self.stop_flag:
            try:
                r, _, _ = select.select([self.ls] + list(self.clients), [], [], 0.5)
            except (OSError, ValueError):
                break
            for sock in r:
                if sock is self.ls:
                    try:
                        c, _ = self.ls.accept()
                    except OSError:
                        continue
                    if len(self.clients) >= 4:
                        c.close()
                        continue
                    self.clients[c] = b''
                    continue
                try:
                    data = sock.recv(4096)
                except OSError:
                    data = b''
                if not data:
                    self.drop(sock)
                    continue
                buf = self.clients.get(sock, b'') + data
                while b'\n' in buf:
                    line, buf = buf.split(b'\n', 1)
                    try:
                        out = self.answer(line.decode('ascii', 'replace').strip())
                    except Exception:                 # one bad line ("F inf") must not end remote control for all
                        out = 'RPRT 1\n'
                    if out is None:
                        self.drop(sock)
                        break
                    try:
                        sock.sendall(out.encode())
                    except OSError:
                        self.drop(sock)
                        break
                else:
                    if sock in self.clients:
                        self.clients[sock] = buf[-4096:]

    def drop(self, sock):
        self.clients.pop(sock, None)
        try:
            sock.close()
        except OSError:
            pass

    def answer(self, line):
        rx = self.rx
        if not line:
            return ''
        parts = line.split()
        cmd, args = parts[0], parts[1:]
        if cmd in ('q', 'Q'):
            return None
        if cmd in ('f', '\\get_freq'):
            return '%d\n' % rx.f
        if cmd in ('F', '\\set_freq') and args:
            try:
                f = int(float(args[0]))
            except ValueError:
                return 'RPRT 1\n'
            self.q.append({'cmd': 'tune', 'f': f})
            return 'RPRT 0\n'
        if cmd in ('m', '\\get_mode'):
            return '%s\n%d\n' % (MODE_GQRX.get(rx.mode, 'FM'), int(rx.s['bw'].get(rx.mode, rxlib.DEF_BW[rx.mode])))
        if cmd in ('M', '\\set_mode') and args:
            m = GQRX_MODES.get(args[0].upper())
            if not m:
                return 'RPRT 1\n'
            self.q.append({'cmd': 'set', 'k': 'mode', 'v': m})
            if m == 'wfm':
                self.q.append({'cmd': 'set', 'k': 'stereo', 'v': args[0].upper().startswith('WFM_ST')})
            if len(args) > 1:
                try:
                    bw = int(float(args[1]))
                    if bw > 0:
                        self.q.append({'cmd': 'set', 'k': 'bw', 'v': bw})
                except ValueError:
                    pass
            return 'RPRT 0\n'
        if cmd in ('l', '\\get_level') and args:
            what = args[0].upper()
            if what == 'STRENGTH':
                lv = rx.cur_level()
                return '%.1f\n' % ((lv if lv is not None else 0.0) - 80.0)
            if what == 'SQL':
                return '%.1f\n' % (rx.s['sql'] - 80.0)
            if what == 'AF':
                return '%.1f\n' % (20 * math.log10(max(1e-3, rx.s['vol'])))
            return 'RPRT 1\n'
        if cmd in ('L', '\\set_level') and len(args) > 1:
            what = args[0].upper()
            try:
                v = float(args[1])
            except ValueError:
                return 'RPRT 1\n'
            if what == 'SQL':
                self.q.append({'cmd': 'set', 'k': 'sql', 'v': max(0.0, min(40.0, v + 80.0))})
            elif what == 'AF':
                self.q.append({'cmd': 'set', 'k': 'vol', 'v': max(0.0, min(1.0, 10 ** (v / 20.0)))})
            else:
                return 'RPRT 1\n'
            return 'RPRT 0\n'
        if cmd in ('u', '\\get_func') and args:
            if args[0].upper() == 'RECORD':
                return '%d\n' % (1 if rx.rec['audio'] else 0)
            if args[0].upper() == 'RDS':
                return '%d\n' % (1 if rx.mode == 'wfm' and rx.s.get('rds') else 0)
            return '%d\n' % (1 if args[0].upper() == 'DSP' else 0)
        if cmd in ('U', '\\set_func') and len(args) > 1:
            if args[0].upper() == 'RECORD':
                self.q.append({'cmd': 'rec', 'k': 'audio', 'on': args[1] == '1'})
            elif args[0].upper() == 'RDS':
                self.q.append({'cmd': 'set', 'k': 'rds', 'v': args[1] == '1'})
            return 'RPRT 0\n'
        if cmd in ('p', '\\get_param') and args:
            what = args[0].upper()
            if what == '?':
                return 'RDS_PI RDS_PS_NAME RDS_RADIOTEXT\n'
            r = rx.rds_state() or {}
            if what == 'RDS_PI':
                return '%s\n' % (r.get('pi') or '0000')
            if what == 'RDS_PS_NAME':
                return '%s\n' % (r.get('ps') or '')
            if what == 'RDS_RADIOTEXT':
                return '%s\n' % (r.get('rt') or '')
            return 'RPRT 1\n'
        if cmd in ('v', '\\get_vfo'):
            return 'VFOA\n'
        if cmd in ('V', '\\set_vfo', 'AOS', 'LOS', '\\set_split_vfo'):
            return 'RPRT 0\n'
        if cmd in ('s', '\\get_split_vfo'):
            return '0\nVFOA\n'
        if cmd == '\\dump_state':
            return DUMP_STATE
        if cmd == '\\chk_vfo':
            return '0\n'
        if cmd == '\\get_powerstat':
            return '1\n'
        if cmd == '_':
            return 'Spectral radio receiver (receive only)\n'
        return 'RPRT 1\n'


# ------------------------------------------------------------------------------------------------ fake radio
class FakeFlow:
    """A made-up spectrum for tests without a radio or GNU Radio: noise, a DC spike, now and then an item of the list
    with a signal (a little off), and steady signals at DIGI_LISTEN_FAKE_SIG (MHz[@strength], comma separated)."""
    busy = 0.002

    def __init__(self, p, centre, sink_fd):
        self.p, self.centre, self.offset, self.on = dict(p), centre, 0.0, {}
        self.rate, self.direct = p['rate'], p['direct']
        self.steady = [(float(x.split('@')[0]) * 1e6, float(x.split('@')[1]) if '@' in x else 1.0)
                       for x in os.environ.get('DIGI_LISTEN_FAKE_SIG', '').split(',') if x.strip()]
        self.freqs = []

    def start(self):
        pass

    def stop(self):
        pass

    def wait(self):
        pass

    def disconnect_all(self):
        pass

    def reconfigure(self, p):
        self.p = dict(p)

    def set_centre(self, c):
        self.centre = c

    def set_offset(self, o):
        self.offset = o

    def set_volume(self, v):
        pass

    def set_gate(self, on):
        pass

    def set_gain(self, g):
        pass

    def set_ppm(self, ppm):
        pass

    def stereo_check(self):
        return True if self.p.get('stereo') and self.p.get('mode') == 'wfm' else None

    rec_files = None

    def start_rec(self, kind, path, rate, channels):
        import wave
        self.rec_files = self.rec_files or {}
        w = wave.open(path, 'wb')
        w.setnchannels(channels)
        w.setsampwidth(2)
        w.setframerate(int(rate))
        self.rec_files[kind] = [w, time.time(), int(rate) * channels * 2]

    def stop_rec(self, kind):
        w = (self.rec_files or {}).pop(kind, None)
        if w:
            w[0].writeframes(b'\0' * int((time.time() - w[1]) * w[2] // 4 * 4)) if time.time() - w[1] < 60 else None
            w[0].close()

    def set_rec_gate(self, on):
        pass

    def spectrum(self):
        n, now = self.p['fft'], time.time()
        bin_hz = self.rate / n
        for f in self.freqs:
            if random.random() < self.busy:
                self.on[f] = (now + random.uniform(2, 6), random.choice((0, 0, 1200, -1800, 2500)))
        v = np.random.uniform(0.7e-6, 1.3e-6, n)
        v[n // 2] += 4e-5
        for f, a in [(f + off, 1.0) for f, (until, off) in self.on.items() if until > now] + self.steady:
            c = n // 2 + (f - self.centre) / bin_hz
            w = max(1.0, 5000.0 / bin_hz)
            k = np.arange(max(0, int(c - 4 * w)), min(n, int(c + 4 * w) + 1))
            if len(k):
                v[k] += a * 1e-3 * np.exp(-((k - c) / w) ** 2) * np.random.uniform(0.3, 1.7, len(k))
        return v


# ------------------------------------------------------------------------------------------------ digirx
# Spectral's own receiver: one small C program that takes the dongle's eight-bit samples and does the sound
# and the waterfall in integers. Measured on this kit at 13.8% of a core against the flowgraph's 76.6% for
# the same job - the dongle itself costs 1.2%, so almost all of what the flowgraph spends is arithmetic that
# nothing was vectorising. It covers wide and narrow FM in mono; everything else the flowgraph carries -
# RDS, recording, the other modes - still goes to the flowgraph.
DIGIRX_MODES = {'wfm': 'wbfm', 'nfm': 'fm'}
DIGIRX_MAGIC = 0x44475253                       # 'DGRS' at the head of every spectrum frame
DIGIRX_HDR = 32


def digirx_path():
    """Where the integer receiver is, if it is here at all."""
    p = os.environ.get('DIGI_LISTEN_DIGIRX')
    if p:
        return p if os.access(p, os.X_OK) else None
    # /usr/local before /usr/bin, as PATH has it on Debian: a hand-built one is there because somebody put
    # it there on purpose, and the packaged one should not quietly win. This mattered the moment the IQ tee
    # existed in the source and not yet in the package.
    for p in ('/usr/local/bin/digirx', '/usr/bin/digirx', '/tmp/digirx/digirx'):
        if os.access(p, os.X_OK):
            return p
    return None


def digirx_rds_rate(sdr_rate):
    """How fast digirx hands over the subcarrier. It decides this the same way in C - the composite rate
    divided by whatever is nearest to 16000 - and both sides have to agree, because the decoder sets its
    symbol timing from the number it is given here."""
    demod = float(sdr_rate) / 4.0
    return demod / max(1, int(round(demod / 16000.0)))


def digirx_why_not(p):
    """Why digirx cannot serve these settings, in words for the page, or None when it can."""
    n = int(p['fft'])
    if digirx_path() is None:
        return 'digirx is not installed'
    if p['mode'] not in DIGIRX_MODES:
        return '%s needs the flowgraph' % p['mode'].upper()
    if p.get('file'):
        return 'an IQ recording needs the flowgraph'
    if p.get('dev') != 'rtl':
        return 'only the RTL-SDR'
    if p.get('direct'):
        return 'direct sampling needs the flowgraph'
    if p.get('recording'):
        return 'recording needs the flowgraph'
    if p.get('iq') and p['mode'] not in DIGIRX_MODES:
        return 'the IQ feed needs a mode the lean engine handles'
    if n & (n - 1) or not 64 <= n <= 16384:
        return 'the waterfall size must be a power of two'
    return None


class DigirxFlow:
    """digirx behind the same small interface the flowgraph has, so the receiver above does not need to know
    which one it is driving. The difference that does show: a few settings digirx takes only at start-up, and
    reconfigure() returns False for those so the receiver opens the SDR anew."""

    amp = False
    can_record = False
    FIXED = ('mode', 'rate', 'fft', 'fps', 'rds', 'iq')   # a change in these needs a new process

    def __init__(self, p, centre, sink_fd):
        exe = digirx_path()
        if exe is None:
            raise RuntimeError('digirx is not installed')
        self.p = dict(p)
        self.rate = int(p['rate'])
        self.nfft = int(p['fft'])
        self.alpha = float(p['avg'])
        self.acc = self.latest = self.last_t = None
        self.closing = False
        self.centre = float(centre) if centre else float(p.get('offset') or 0)
        self.offset = float(p.get('offset') or 0)
        rfd, wfd = os.pipe()
        # RDS: digirx brings the 57 kHz subcarrier to zero and writes it here; everything after that is the
        # decoder the app already had, which is why nothing about RDS changes when the engine does.
        self.rds_fd = None
        if p.get('rds') is not None:
            self.rds_fd = p['rds'].fd(digirx_rds_rate(self.rate))
        # The IQ tee: raw cu8 straight out of librtlsdr, before anything this receiver does to it, written
        # to a FIFO that nrsc5 is already reading. That is why HD Radio no longer has to take the dongle --
        # the analogue audio and RDS carry on from the same samples. The reader must already be there: the
        # hub opens the read end first, so this non-blocking open succeeds. If it does not, the tee is
        # simply not armed and the receiver runs on as normal, because losing audio to get metadata would
        # be the wrong trade.
        self.iq_fd = None
        self.iq_why = None
        if p.get('iq'):
            try:
                self.iq_fd = os.open(p['iq'], os.O_WRONLY | os.O_NONBLOCK)
            except OSError as exc:
                self.iq_why = 'the HD Radio feed is not being read (%s)' % exc.strerror
        args = [exe, '-c', '%d' % int(round(self.centre)), '-f', '%d' % int(round(self.centre + self.offset)),
                '-s', '%d' % self.rate, '-M', DIGIRX_MODES[p['mode']],
                '-b', '%d' % int(p.get('bwv') or 0), '-e', '%g' % (int(p.get('deemph') or 0) or 75),
                '-F', '%d' % self.nfft, '-R', '%g' % max(1.0, float(p.get('fps') or 15)), '-S', '%d' % wfd,
                '-V', '%.4f' % float(p.get('vol') or 0), '-2']
        if self.rds_fd is not None:
            args += ['-D', '%d' % self.rds_fd]
        if self.iq_fd is not None:
            args += ['-I', '%d' % self.iq_fd]
        if p.get('stereo'):
            args.append('-T')
        if p.get('stream'):
            args += ['-u', '%s:%d' % tuple(p['stream'])]
        if p.get('agc') and p.get('gain') == 'auto':
            args.append('-A')
        else:
            args += ['-g', '%g' % float(p.get('gain') or 40)]
        if int(p.get('ppm') or 0):
            args += ['-p', '%d' % int(p['ppm'])]
        try:
            keep = [wfd] + [f for f in (self.rds_fd, self.iq_fd) if f is not None]
            # digirx's stderr used to go nowhere, which made one question
            # unanswerable from the app: how much the IQ tee is dropping. It
            # says so on the way out, and that number is the difference
            # between a weak signal and a starved decoder -- two things that
            # look identical from downstream. It writes a handful of lines per
            # run, so a file costs nothing.
            self.log_path = os.path.join(rtdir(), 'digirx.log')
            errfh = subprocess.DEVNULL
            try:
                # A handful of lines per run, in a memory-backed folder: start
                # again once it is big enough to be worth not keeping.
                if os.path.exists(self.log_path) and os.path.getsize(self.log_path) > 65536:
                    os.unlink(self.log_path)
                errfh = open(self.log_path, 'ab', buffering=0)
            except OSError:
                errfh = subprocess.DEVNULL
            self.errfh = errfh if errfh is not subprocess.DEVNULL else None
            self.proc = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=sink_fd,
                                         stderr=errfh, pass_fds=tuple(keep))
        except OSError as exc:
            os.close(rfd)
            os.close(wfd)
            self._close_rds()
            self._close_iq()
            self._close_err()
            raise RuntimeError('digirx did not start: %s' % exc)
        os.close(wfd)
        self._close_rds()                                # the child holds its own copy now
        self._close_iq()
        self._close_err()
        time.sleep(0.3)
        if self.proc.poll() is not None:                 # usually the dongle is still held by the last one
            os.close(rfd)
            raise RuntimeError('digirx stopped at once (exit %s)' % self.proc.returncode)
        self.reader = threading.Thread(target=self._read_frames, args=(rfd,), daemon=True)
        self.reader.start()

    # --- the waterfall ------------------------------------------------------------------------------
    def _read_frames(self, rfd):
        """Frames arrive whole on their own pipe. Only the newest matters: the receiver reads when it draws,
        and digirx drops a frame rather than waiting, so the sound never queues behind the picture."""
        need = DIGIRX_HDR + self.nfft * 4
        buf = b''
        try:
            while not self.closing:
                chunk = os.read(rfd, 65536)
                if not chunk:
                    break
                buf += chunk
                while len(buf) >= DIGIRX_HDR:
                    magic, n, _rate, flags = struct.unpack_from('<IIII', buf, 0)
                    if magic != DIGIRX_MAGIC or n != self.nfft:
                        buf = b''                        # out of step: start again at the next read
                        break
                    if len(buf) < need:
                        break
                    centre, t = struct.unpack_from('<qd', buf, 16)
                    v = np.frombuffer(buf[DIGIRX_HDR:need], dtype=np.float32).astype(np.float64)
                    self.latest = (v, float(centre), float(t), int(flags))   # one store: nothing to lock
                    buf = buf[need:]
        except (OSError, ValueError):
            pass
        finally:
            try:
                os.close(rfd)
            except OSError:
                pass

    def spectrum(self):
        """Power per bin, fftshifted and smoothed over the frames seen - the flowgraph's own contract."""
        got = self.latest
        if got is None:
            return self.acc
        v, _centre, t, _flags = got
        if t == self.last_t:
            return self.acc
        self.last_t = t
        self.acc = v if self.acc is None else self.acc + self.alpha * (v - self.acc)
        return self.acc

    # --- control ------------------------------------------------------------------------------------
    def _say(self, line):
        try:
            self.proc.stdin.write((line + '\n').encode())
            self.proc.stdin.flush()
        except (OSError, ValueError):
            pass

    def start(self):
        pass

    # close_flow() gives the whole shutdown STALE seconds - four - and calls the SDR hung past that, which
    # ends up as an exception the command loop does not catch. So this has a budget and keeps to it: a second
    # and a half, worst case. Being thorough instead of quick is what caused the very crash it was meant to
    # prevent - a mode change took eleven seconds to let go and the receiver died on the deadline.
    STOP_BUDGET = (0.4, 0.6, 0.5)

    def _close_rds(self):
        if self.rds_fd is not None:
            try:
                os.close(self.rds_fd)
            except OSError:
                pass
            self.rds_fd = None

    def _close_err(self):
        fh = getattr(self, 'errfh', None)
        if fh is not None:
            try:
                fh.close()
            except OSError:
                pass
            self.errfh = None

    def _close_iq(self):
        if self.iq_fd is not None:
            try:
                os.close(self.iq_fd)
            except OSError:
                pass
            self.iq_fd = None

    def stop(self):
        """Gone, not merely asked to go - the dongle is only free once the process is reaped, and whatever is
        built next opens it within seconds. Ask, close its input so it sees the end of it, then signal, then
        insist; a killed process releases its USB device at once, so there is nothing to wait around for."""
        self.closing = True
        self._say('q')
        try:
            self.proc.stdin.close()
        except (OSError, ValueError):
            pass
        for nudge, budget in zip((None, self.proc.terminate, self.proc.kill), self.STOP_BUDGET):
            if nudge is not None:
                try:
                    nudge()
                except OSError:
                    pass
            try:
                self.proc.wait(timeout=budget)
                return
            except subprocess.TimeoutExpired:
                continue

    def wait(self):
        try:
            self.proc.wait(timeout=0.5)
        except subprocess.TimeoutExpired:
            try:
                self.proc.kill()
            except OSError:
                pass

    def disconnect_all(self):
        pass

    def reconfigure(self, p):
        """False when the change needs a new process; the receiver opens the SDR anew in that case."""
        for k in self.FIXED:
            if self.p.get(k) != p.get(k):
                return False
        if digirx_why_not(p) is not None:
            return False
        if self.p.get('bwv') != p.get('bwv'):
            self._say('b %d' % int(p['bwv']))
        if self.p.get('deemph') != p.get('deemph'):
            self._say('e %g' % (int(p.get('deemph') or 0) or 75))
        if bool(self.p.get('stereo')) != bool(p.get('stereo')):
            self._say('t %d' % (1 if p.get('stereo') else 0))
        if self.p.get('stream') != p.get('stream'):
            self._say('u %s' % ('%s:%d' % tuple(p['stream']) if p.get('stream') else '-'))
        self.alpha = float(p['avg'])
        self.p = dict(p)
        return True

    def set_centre(self, c):
        self.centre = float(c)
        self._say('c %d' % int(round(self.centre)))
        self.acc = None                                   # the window moved: the old rows mean nothing

    def set_offset(self, o):
        """Moving within the window needs no new tuning at all - only the filter's own coefficients."""
        self.offset = float(o)
        self._say('o %.1f' % self.offset)

    def set_volume(self, v):
        self._say('v %.4f' % max(0.0, min(1.0, float(v))))

    def set_gate(self, on):
        self._say('m %d' % (1 if on else 0))

    def set_gain(self, g):
        self._say('g a' if g == 'auto' else 'g %g' % float(g))

    def set_ppm(self, ppm):
        self._say('p %d' % int(ppm))

    def stereo_check(self):
        """digirx says whether it found the pilot in two bits of every waterfall frame's header, so this
        costs nothing: bit 0 is stereo asked for, bit 1 is the pilot found."""
        got = self.latest
        if got is None or not self.p.get('stereo'):
            return None
        return bool(got[3] & 2)

    def start_rec(self, kind, path, rate, channels):
        raise RuntimeError('digirx cannot record')

    def stop_rec(self, kind):
        pass

    def set_rec_gate(self, on):
        pass


# ------------------------------------------------------------------------------------------------ GNU Radio
def flowgraph_class():
    from gnuradio import analog, blocks, filter, gr
    from gnuradio.filter import firdes

    def resampler(c):
        """A float stream at c Hz to 48 kHz (None when it already is)."""
        g = math.gcd(AUDIO_RATE, int(c))
        i, d = AUDIO_RATE // g, int(c) // g
        return None if i == d else filter.rational_resampler_fff(interpolation=i, decimation=d)

    def tau(p):
        return (p['deemph'] or 75) * 1e-6

    class SimSource(gr.hier_block2):
        """Made-up signals instead of the SDR (receiver tests): noise plus test transmitters at DIGI_LISTEN_SIM_SIG,
        "MHz:mode" items; nfm and wfm carry a 1 kHz tone, am an 800 Hz tone, usb a 1200 Hz tone, cw a carrier; wfms is
        stereo (the tone on the left only), wfmr stereo with RDS (a made-up station: DIGI_LISTEN_SIM_RDS = "PS|text|PTY",
        injection 4 %, the 57 kHz carrier DIGI_LISTEN_SIM_RDS_OFF Hz off)."""

        def __init__(self, rate):
            gr.hier_block2.__init__(self, 'sim', gr.io_signature(0, 0, 0), gr.io_signature(1, 1, gr.sizeof_gr_complex))
            self.rate, self.centre, self.rots = rate, 0.0, []
            spec = os.environ.get('DIGI_LISTEN_SIM_SIG', '162.55:nfm')
            self.add = blocks.add_cc()
            self.noise = analog.noise_source_c(analog.GR_GAUSSIAN, 0.002)
            self.connect(self.noise, (self.add, 0))
            for k, item in enumerate(x for x in spec.split(',') if x.strip()):
                mhz, _, mode = item.partition(':')
                f, mode = float(mhz) * 1e6, mode or 'nfm'
                if mode in ('wfms', 'wfmr'):          # FM stereo: a 1 kHz tone on the left only, pilot and L-R carrier
                    left = analog.sig_source_f(rate, analog.GR_COS_WAVE, 1000, 1.0)
                    pilot = analog.sig_source_f(rate, analog.GR_COS_WAVE, 19000, 0.1)
                    car = analog.sig_source_f(rate, analog.GR_COS_WAVE, 38000, 0.45)
                    dsb, mpx, half = blocks.multiply_ff(), blocks.add_ff(), blocks.multiply_const_ff(0.45)
                    self.connect(left, (dsb, 0))
                    self.connect(car, (dsb, 1))
                    self.connect(left, half, (mpx, 0))
                    self.connect(pilot, (mpx, 1))
                    self.connect(dsb, (mpx, 2))
                    if mode == 'wfmr':               # RDS: the station's data on 57 kHz (3 x the pilot, in step)
                        ps, _, rest = os.environ.get('DIGI_LISTEN_SIM_RDS', 'DIGI FM|Made-up station for the receiver tests|5').partition('|')
                        rt, _, pty = rest.partition('|')
                        pi = 0x1000 + 10 * 676 + 3 * 26 + 6 + k        # KKDG (the next ones KKDH ...)
                        bb = rdslib.baseband(rdslib.groups_for(pi, ps, rt, int(pty or 0), ct=(60000, 14, 7, -12)), rate)
                        data = blocks.vector_source_f(bb, True)
                        c57 = analog.sig_source_f(rate, analog.GR_COS_WAVE, 57000 + float(os.environ.get('DIGI_LISTEN_SIM_RDS_OFF') or 0), 0.04)
                        rds = blocks.multiply_ff()
                        self.connect(data, (rds, 0))
                        self.connect(c57, (rds, 1))
                        self.connect(rds, (mpx, 3))
                    mod = analog.frequency_modulator_fc(2 * math.pi * 75000 / rate)
                    self.connect(mpx, mod)
                    base = mod
                elif mode in ('nfm', 'wfm'):
                    tone = analog.sig_source_f(rate, analog.GR_COS_WAVE, 1000, 1.0)
                    dev = 2500 if mode == 'nfm' else 60000
                    mod = analog.frequency_modulator_fc(2 * math.pi * dev / rate)
                    self.connect(tone, mod)
                    base = mod
                elif mode == 'am':
                    tone = analog.sig_source_f(rate, analog.GR_COS_WAVE, 800, 0.5)
                    off = blocks.add_const_ff(1.0)
                    f2c = blocks.float_to_complex(1)
                    self.connect(tone, off, f2c)
                    base = f2c
                elif mode == 'usb':
                    base = analog.sig_source_c(rate, analog.GR_COS_WAVE, 1200, 1.0)
                else:
                    base = analog.sig_source_c(rate, analog.GR_CONST_WAVE, 0, 1.0)
                rot = blocks.rotator_cc(0.0)
                amp = blocks.multiply_const_cc(0.05)
                self.connect(base, rot, amp, (self.add, k + 1))
                self.rots.append((f, rot, amp))
            self.thr = blocks.throttle(gr.sizeof_gr_complex, rate)
            self.connect(self.add, self.thr, self)

        def set_center_freq(self, c):
            self.centre = c
            for f, rot, amp in self.rots:              # as a tuner would: nothing from outside the band it passes
                rot.set_phase_inc(2 * math.pi * (f - c) / self.rate)
                amp.set_k(0.05 if abs(f - c) < 0.48 * self.rate else 0.0)

        def set_gain(self, g):
            pass

        def set_gain_mode(self, a):
            pass

        def set_freq_corr(self, ppm):
            pass

    class FileSource(gr.hier_block2):
        """An IQ recording (a 2-channel 16-bit WAV, I and Q) played as if it were the SDR, at its own rate, round and round."""

        def __init__(self, path, rate):
            gr.hier_block2.__init__(self, 'iqfile', gr.io_signature(0, 0, 0), gr.io_signature(1, 1, gr.sizeof_gr_complex))
            self.wav = blocks.wavfile_source(path, True)
            f2c = blocks.float_to_complex(1)
            thr = blocks.throttle(gr.sizeof_gr_complex, rate)
            self.connect((self.wav, 0), (f2c, 0))
            self.connect((self.wav, 1), (f2c, 1))
            self.connect(f2c, thr, self)

        def set_center_freq(self, c):
            pass

        def set_gain(self, g):
            pass

        def set_gain_mode(self, a):
            pass

        def set_freq_corr(self, ppm):
            pass

    class Flow(gr.top_block):
        def __init__(self, p, centre, sink_fd):
            gr.top_block.__init__(self, 'digi-listen')
            self.rate, self.direct, self.p = p['rate'], p['direct'], dict(p)
            self.rec_au = self.rec_iq = None
            self.rec_open = True
            if p.get('file'):
                self.src = FileSource(p['file'], self.rate)
            elif SIM:
                self.src = SimSource(self.rate)
            else:
                import osmosdr
                self.dev = p.get('dev', 'rtl')
                if self.dev == 'hackrf':
                    args = 'numchan=1 hackrf=0' + (',bias=1' if p['bias'] else '')
                elif self.dev == 'soapy':
                    args = 'numchan=1 soapy=0,' + p.get('soapy', SOAPY_LIME)
                else:
                    args = 'numchan=1 rtl=0' + (',direct_samp=%d' % self.direct if self.direct else '') + (',bias=1' if p['bias'] else '')
                try:
                    self.src = osmosdr.source(args=args)
                except RuntimeError:
                    # no Lime Suite NG radio answered: an older LimeSDR may still answer to the older Lime Suite's name
                    if self.dev != 'soapy' or p.get('soapy', SOAPY_LIME) != SOAPY_LIME:
                        raise
                    self.src = osmosdr.source(args='numchan=1 soapy=0,' + SOAPY_LIME_OLD)
                self.src.set_sample_rate(self.rate)
                self.src.set_bandwidth(0)
                self.amp = bool(p.get('amp'))
            self.centre = centre
            self.src.set_center_freq(centre)
            self.set_ppm(p['ppm'])
            self.set_gain(p['gain'])
            # the sound: the squelch gates, the volume, then pw-cat (two channels, 16 bits)
            self.gate = [blocks.multiply_const_ff(0.0) for _ in range(2)]
            self.vol = [blocks.multiply_const_ff(p['vol']) for _ in range(2)]
            self.rail = [analog.rail_ff(-1.0, 1.0) for _ in range(2)]
            self.f2s = [blocks.float_to_short(1, 32000) for _ in range(2)]
            self.inter = blocks.interleave(gr.sizeof_short, 1)
            self.sink = blocks.file_descriptor_sink(gr.sizeof_short, sink_fd)
            self.wire(p)

        # --- the graph ----------------------------------------------------------------------------------
        def wire(self, p):
            self.p = dict(p)
            head = self.src
            if p['dcblock']:
                self.dcb = filter.dc_blocker_cc(32, True)
                self.connect(self.src, self.dcb)
                head = self.dcb
            # the spectrum: frames of n samples reach a probe about 25 times a second; numpy does the FFT and the
            # smoothing (GNU Radio's FFT plans its size with FFTW first, which takes the CM4 many seconds per new size)
            n = p['fft']
            self.nfft, self.alpha, self.acc, self.last_raw = n, float(p['avg']), None, None
            k = np.arange(n) * 2 * np.pi / (n - 1)
            self.win = (0.35875 - 0.48829 * np.cos(k) + 0.14128 * np.cos(2 * k) - 0.01168 * np.cos(3 * k)).astype(np.float32)
            keep = max(1, int(round(self.rate / n / 25.0)))
            self.sbuf = blocks.copy(gr.sizeof_gr_complex)        # room for a whole frame (8192 needs more than the default)
            self.sbuf.set_min_output_buffer(max(16384, 4 * n))
            self.s2v = blocks.stream_to_vector(gr.sizeof_gr_complex, n)
            self.keep = blocks.keep_one_in_n(gr.sizeof_gr_complex * n, keep)
            self.probe = blocks.probe_signal_vc(n)
            self.connect(head, self.sbuf, self.s2v, self.keep, self.probe)
            left, right = self.channel(head, p)
            self.connect(left, self.gate[0])
            self.connect(right, self.gate[1])
            for k in (0, 1):
                self.connect(self.gate[k], self.vol[k], self.rail[k], self.f2s[k], (self.inter, k))
            self.connect(self.inter, self.sink)
            if p.get('stream'):                        # the sound to another computer: UDP, 48 kHz, 16-bit mono (as Gqrx)
                from gnuradio import network
                host, port = p['stream']
                mix, half = blocks.add_ff(), blocks.multiply_const_ff(0.5)
                f2s = blocks.float_to_short(1, 32000)
                udp = network.udp_sink(gr.sizeof_short, 1, host, int(port), 0, 1472, False)
                self.connect(self.gate[0], (mix, 0))   # before the volume: the kit's own volume (device-specific) must not change what a browser hears
                self.connect(self.gate[1], (mix, 1))
                self.connect(mix, half, f2s, udp)
            if self.rec_iq is not None:                # the raw signal, as the SDR gives it (I and Q, 16 bits)
                c2f = blocks.complex_to_float(1)
                c2f.set_min_output_buffer(1 << 20)     # about a second of room when the SD card pauses a write
                self.connect(self.src, c2f)
                self.connect((c2f, 0), (self.rec_iq, 0))
                self.connect((c2f, 1), (self.rec_iq, 1))
            if self.rec_au is not None:                # what passes the squelch, before the volume; the copy block
                f2c = blocks.float_to_complex(1)       # holds both channels so "skip silence" drops them together
                self.rec_copy = blocks.copy(gr.sizeof_gr_complex)
                self.rec_copy.set_enabled(self.rec_open)
                c2f = blocks.complex_to_float(1)
                self.connect(self.gate[0], (f2c, 0))
                self.connect(self.gate[1], (f2c, 1))
                self.connect(f2c, self.rec_copy, c2f)
                self.connect((c2f, 0), (self.rec_au, 0))
                self.connect((c2f, 1), (self.rec_au, 1))

        def channel(self, head, p):
            """The channel from the SDR's band to two 48 kHz sound streams (the same block twice when mono)."""
            mode, rate = p['mode'], self.rate
            off = p['offset']
            if mode == 'wfm':
                d, c = wfm_plan(rate)
                bw = min(p['bwv'], int(c * 0.95))
                self.xlate = filter.freq_xlating_fir_filter_ccf(d, firdes.low_pass(1, rate, bw / 2, max(15000, c * 0.06)), off, rate)
                self.connect(head, self.xlate)
                a, ain = pick_div(c, 30000, 66000, 48000)
                if p['stereo']:
                    out = self.stereo(c, a, ain, p)
                else:
                    self.qd = analog.quadrature_demod_cf(c / (2 * math.pi * 75000))
                    parts = [self.xlate, self.qd]
                    if p['deemph']:
                        parts.append(analog.fm_deemph(c, tau(p)))
                    parts.append(filter.fir_filter_fff(a, firdes.low_pass(1, c, 15000, 3000)))
                    r = resampler(ain)
                    if r is not None:
                        parts.append(r)
                    self.connect(*parts)
                    out = parts[-1], parts[-1]
                if p.get('rds') is not None:
                    self.rds(c, p['rds'])
                return out
            d, c = narrow_plan(rate)
            self.xlate = filter.freq_xlating_fir_filter_ccf(d, firdes.low_pass(1, rate, c * 0.42, c * 0.12), off, rate)
            self.connect(head, self.xlate)
            bw = min(p['bwv'], int(c * 0.9))
            if mode == 'raw':
                lp = filter.fir_filter_ccf(1, firdes.low_pass(1, c, c * 0.45, c * 0.05))
                c2f = blocks.complex_to_float(1)
                self.connect(self.xlate, lp, c2f)
                out = []
                for k in (0, 1):
                    m = blocks.multiply_const_ff(4.0)
                    self.connect((c2f, k), m)
                    r = resampler(c)
                    if r is not None:
                        self.connect(m, r)
                    out.append(r if r is not None else m)
                return out[0], out[1]
            if mode == 'nfm':
                parts = [filter.fir_filter_ccf(1, firdes.low_pass(1, c, bw / 2, max(500, bw * 0.15))),
                         analog.quadrature_demod_cf(c / (2 * math.pi * max(1000.0, bw * 0.2)))]
                if p['deemph']:
                    parts.append(analog.fm_deemph(c, tau(p)))
                top = min(3800.0, c * 0.45)
                parts.append(filter.fir_filter_fff(1, firdes.band_pass(1, c, 300, top, 150) if p['tone']
                                                   else firdes.low_pass(1, c, top, 500)))
            else:
                if mode in ('usb', 'lsb', 'cw'):
                    if mode == 'usb':
                        lo, hi = SSB_LOW, SSB_LOW + bw
                    elif mode == 'lsb':
                        lo, hi = -(SSB_LOW + bw), -SSB_LOW
                    else:
                        lo, hi = p['pitch'] - bw / 2.0, p['pitch'] + bw / 2.0
                    parts = [filter.fir_filter_ccc(1, firdes.complex_band_pass(1, c, lo, hi, max(60.0, bw * 0.15))),
                             blocks.complex_to_real(1)]
                    top = min(c * 0.45, max(abs(lo), abs(hi)) + 300)
                elif mode == 'am':
                    parts = [filter.fir_filter_ccf(1, firdes.low_pass(1, c, bw / 2, max(300, bw * 0.15))),
                             blocks.complex_to_mag(1), filter.dc_blocker_ff(max(16, int(c / 200)), True)]
                    top = min(c * 0.45, bw / 2)
                else:                                  # dsb
                    parts = [filter.fir_filter_ccf(1, firdes.low_pass(1, c, bw / 2, max(300, bw * 0.15))),
                             blocks.complex_to_real(1)]
                    top = min(c * 0.45, bw / 2)
                decay = {'fast': 2e-3, 'med': 4e-4, 'slow': 6e-5}.get(p['agc'], 4e-4) * 32000.0 / c
                agc = analog.agc2_ff(0.08, decay, 0.25, 1.0)
                agc.set_max_gain(30000)
                parts += [agc, filter.fir_filter_fff(1, firdes.low_pass(1, c, max(200.0, top), max(100.0, top * 0.15)))]
            r = resampler(c)
            if r is not None:
                parts.append(r)
            self.connect(self.xlate, *parts)
            return parts[-1], parts[-1]

        def stereo(self, c, a, ain, p):
            """FM stereo without FFT filters (GNU Radio's stereo block plans FFTW filters: two minutes on this CM4).
            The multiplex: L+R below 15 kHz, the 19 kHz pilot, L-R on a 38 kHz carrier. Both carriers are brought to 0 Hz
            by frequency-translating filters whose oscillators stay in step (38 = 2 x 19), so the pilot's phase squared
            gives the L-R carrier's phase: L-R = 2 Re(d conj(p^2/|p|^2)). Without a steady pilot (a mono station) the
            L-R part is muted, so no noise is added."""
            qd = self.qd = analog.quadrature_demod_cf(c / (2 * math.pi * 75000))
            taps = list(firdes.low_pass(1, c, 15000, 3000))
            ptaps = list(firdes.low_pass(1, c, 1500, 3000))
            while len(ptaps) < len(taps):              # the same length: the same delay, so the 19 and 38 kHz
                ptaps = [0.0] + ptaps + [0.0]          # oscillators keep their phase relation through both filters
            while len(taps) < len(ptaps):
                taps = [0.0] + taps + [0.0]
            mono = filter.fir_filter_fff(a, taps)
            diff = filter.freq_xlating_fir_filter_fcf(a, taps, 38000, c)
            pil = filter.freq_xlating_fir_filter_fcf(a, ptaps, 19000, c)
            sq, mix = blocks.multiply_cc(), blocks.multiply_cc()
            m = max(64, int(ain * 0.05))               # the pilot squared, averaged over 50 ms: audio leaking in averages out
            smooth = blocks.moving_average_cc(m, 1.0 / m, 4000)
            arg = blocks.complex_to_arg(1)             # its phase, 2 x the pilot's ...
            rot = analog.phase_modulator_fc(-1.0)      # ... as a unit phasor turned back: exp(-j 2 phi)
            re = blocks.complex_to_real(1)
            self.st_blend = blocks.multiply_const_ff(0.0)
            add, sub = blocks.add_ff(), blocks.sub_ff()
            self.connect(self.xlate, qd)
            self.connect(qd, mono)
            self.connect(qd, diff)
            self.connect(qd, pil)
            self.connect(pil, (sq, 0))
            self.connect(pil, (sq, 1))
            self.connect(sq, smooth, arg, rot, (mix, 1))
            self.connect(diff, (mix, 0))
            self.connect(mix, re, self.st_blend)
            self.connect(mono, (add, 0))
            self.connect(self.st_blend, (add, 1))
            self.connect(mono, (sub, 0))
            self.connect(self.st_blend, (sub, 1))
            # is there a steady pilot? |mean of p|^2 against the mean of |p|^2 over about 10 ms: near 1 for a tone
            n = max(64, int(ain / 100))
            self.st_avgc = blocks.moving_average_cc(n, 1.0 / n, 4000)
            self.st_pc = blocks.probe_signal_c()
            self.st_mag = blocks.complex_to_mag_squared(1)
            self.st_avgf = blocks.moving_average_ff(n, 1.0 / n, 4000)
            self.st_pm = blocks.probe_signal_f()
            self.connect(pil, self.st_avgc, self.st_pc)
            self.connect(pil, self.st_mag, self.st_avgf, self.st_pm)
            self.st_lock = False
            out = []
            for k, blk in enumerate((add, sub)):
                parts = [blk]
                if p['deemph']:
                    parts.append(analog.fm_deemph(ain, tau(p)))
                r = resampler(ain)
                if r is not None:
                    parts.append(r)
                if len(parts) > 1:
                    self.connect(*parts)
                out.append(parts[-1])
            return out[0], out[1]

        def rds(self, c, reader):
            """RDS beside the sound: GNU Radio brings the 57 kHz subcarrier to 0 Hz, filtered to 2.6 kHz (about 16000
            samples a second; FIR only, no FFTW), and writes it to rdslib's reader, where numpy does the rest a few
            hundred milliseconds at a time. Two blocks only: on the CM4 each block's thread costs more in wake-ups than
            its work at these rates."""
            d = max(1, int(c // 16000))
            self.rds_blocks = [filter.freq_xlating_fir_filter_fcf(d, firdes.low_pass(1.0, c, 2600, 2000), 57000, c),
                               blocks.file_descriptor_sink(gr.sizeof_gr_complex, reader.fd(c / d))]
            self.connect(self.qd, *self.rds_blocks)

        def stereo_check(self):
            """Stereo on when the pilot is steady (with some hysteresis); returns whether it is."""
            if getattr(self, 'st_pc', None) is None:
                return None
            pm = self.st_pm.level()
            r = abs(self.st_pc.level()) ** 2 / pm if pm > 1e-12 else 0.0
            lock = r > (0.35 if self.st_lock else 0.6)
            if lock != self.st_lock:
                self.st_lock = lock
                self.st_blend.set_k(2.0 if lock else 0.0)
            return lock

        def start_rec(self, kind, path, rate, channels):
            self.rec_spec = getattr(self, 'rec_spec', {})
            self.rec_spec[kind] = (path, channels, int(rate))
            sink = blocks.wavfile_sink(path, channels, int(rate), blocks.FORMAT_WAV, blocks.FORMAT_PCM_16, False)
            if kind == 'iq':
                self.rec_iq = sink
            else:
                self.rec_au = sink
            self.reconfigure(self.p)

        def stop_rec(self, kind):
            sink = self.rec_iq if kind == 'iq' else self.rec_au
            if sink is None:
                return
            if kind == 'iq':
                self.rec_iq = None
            else:
                self.rec_au = None
            getattr(self, 'rec_spec', {}).pop(kind, None)
            self.reconfigure(self.p)
            sink.close()

        def set_rec_gate(self, on):
            """Skip silence: the sound recording takes samples only while the squelch is open."""
            self.rec_open = bool(on)
            if self.rec_au is not None:
                self.rec_copy.set_enabled(self.rec_open)

        def reconfigure(self, p):
            """New channel or spectrum settings while the SDR keeps running (GNU Radio's lock and rewire)."""
            self.lock()
            try:
                self.disconnect_all()
                self.st_pc = None
                # a WAV sink closes its file when the flowgraph stops for a rewire: carry on in the same file (append)
                for kind, attr in (('iq', 'rec_iq'), ('audio', 'rec_au')):
                    old, spec = getattr(self, attr), getattr(self, 'rec_spec', {}).get(kind)
                    if old is not None and spec and getattr(self, 'rec_started', {}).get(kind):
                        old.close()
                        setattr(self, attr, blocks.wavfile_sink(spec[0], spec[1], spec[2], blocks.FORMAT_WAV, blocks.FORMAT_PCM_16, True))
                self.wire(p)
                self.rec_started = {k: getattr(self, a) is not None for k, a in (('iq', 'rec_iq'), ('audio', 'rec_au'))}
            finally:
                self.unlock()

        # --- live settings ------------------------------------------------------------------------------
        def set_centre(self, c):
            self.centre = c
            self.src.set_center_freq(c)

        def set_offset(self, o):
            self.xlate.set_center_freq(o)

        def set_volume(self, v):
            for b in self.vol:
                b.set_k(v)

        def set_gate(self, on):
            for b in self.gate:
                b.set_k(1.0 if on else 0.0)

        def set_gain(self, g):
            dev = getattr(self, 'dev', 'rtl')
            if dev == 'hackrf':                        # RF = the amplifier (0 or 14 dB), IF = LNA, BB = VGA
                lna, vga = hackrf_split(40 if g == 'auto' else g)
                self.src.set_gain_mode(False)
                self.src.set_gain(14 if getattr(self, 'amp', False) else 0, 'RF')
                self.src.set_gain(lna, 'IF')
                self.src.set_gain(vga, 'BB')
            elif self.direct or g == 'auto':
                self.src.set_gain_mode(True)
            else:
                self.src.set_gain_mode(False)
                self.src.set_gain(float(g))

        def set_ppm(self, ppm):
            self.src.set_freq_corr(int(ppm))

        def spectrum(self):
            """Power per bin (fftshifted), smoothed over the frames seen; the same array again when no new frame came."""
            v = np.asarray(self.probe.level(), dtype=np.complex64)
            if len(v) != self.nfft:
                return self.acc
            ends = (complex(v[0]), complex(v[-1]))
            if ends == self.last_raw:
                return self.acc
            self.last_raw = ends
            x = np.fft.fftshift(np.fft.fft(v * self.win))
            pw = (x.real.astype(np.float64) ** 2 + x.imag.astype(np.float64) ** 2)
            self.acc = pw if self.acc is None else self.acc + self.alpha * (pw - self.acc)
            return self.acc

    return Flow


# ------------------------------------------------------------------------------------------------ the receiver
class Receiver:
    def __init__(self, start):
        self.rt = rtdir()
        self.cfg = os.path.join(rxlib.home(), '.config', 'digi-radio', 'receiver.json')
        self.s = self.load_settings()
        self.Flow = FakeFlow if FAKE else flowgraph_class()
        self.engine, self.engine_why = 'flowgraph', None
        self.flow = self.audio = None
        self.err = self.msg = None
        self.scan, self.hold_until, self.vol_on = False, 0.0, None
        self.locked = {}
        self.levels, self.tlv, self.floor = {}, None, None
        self.centre, self.direct, self.retuned = None, 0, 0.0
        self.recent = collections.deque(maxlen=8)
        self.spec_seq, self.spec_at, self.last_v, self.fresh_at = 0, 0.0, None, time.time()
        self.audio_fails, self.save_at = [], None
        self.spans, self.span_of, self.cur_span = [], {}, None
        self.stlock = None
        self.rec = {'audio': None, 'iq': None}       # {'path', 't0', 'size'} while recording
        self.src_file = None                          # {'path', 'name', 'centre', 'rate', 'secs'} while playing IQ back
        self.iq_path = None                           # FIFO the raw IQ is teed to while a decoder reads it
        self.iq_rate = None                           # a rate the reader insists on, or None for ours
        self.rec_check = 0.0
        self.rig = None                               # the remote control server while it is on
        self.devs_cache = None                        # the radios plugged in (read when the Settings tab asks)
        self.stream = None                            # (host, port) while the sound goes out over UDP
        self.rdsr = None if FAKE else rdslib.Reader()  # RDS: the pipe GNU Radio writes into and its decoder
        try:
            self.bands = json.load(open(os.path.join(self.rt, 'listen-bands.json')))
        except (OSError, ValueError):
            self.bands = {}
        self.doc = rxlib.load(self.bands)
        self.f, self.mode = int(self.s['f']), self.s['mode']
        self.group, self.items, self.index = None, [], None
        kind = start[0] if start else 'resume'
        if kind == 'tune':
            mhz = float(start[1])
            mode = start[2] if len(start) > 2 and start[2] in MODES else None
            self.set_group(self.find_group(self.s.get('g')), None, keep=True)
            self.open_at(int(round(mhz * 1e6)), mode or rxlib.guess_mode(mhz))
            self.index = self.match(self.f)
        elif kind == 'resume':
            g = self.find_group(self.s.get('g'))
            self.set_group(g, None, keep=True)
            self.open_at(self.f, self.mode)
            self.index = self.match(self.f)
        else:
            gid, i = (start[1], start[2]) if kind == 'group' else (start[0], start[1])
            mhz = float(start[3]) if kind == 'group' and len(start) > 3 else None     # an old band's channel, by frequency
            self.set_group(self.find_group(gid), None, keep=True)
            i = max(0, min(int(i), len(self.items) - 1)) if self.items else None
            it = self.items[i] if i is not None else None
            if mhz is not None:
                f = int(round(mhz * 1e6))
                self.open_at(f, (it or {}).get('m') or self.group.get('m') or rxlib.guess_mode(mhz))
                i = self.match(f)
            else:
                self.open_at(it['f'] if it else self.f, it['m'] if it else self.mode, it.get('bw') if it else None)
            self.index = i
        if self.index is None:
            self.index = self.match(self.f)

    # --- settings ---------------------------------------------------------------------------------------
    def load_settings(self):
        s = json.loads(json.dumps(DEFAULTS))
        try:
            j = json.load(open(self.cfg))
        except (OSError, ValueError):
            j = {}
        for k, v in j.items():
            if k in ('bw', 'step') and isinstance(v, dict):
                s[k].update({m: x for m, x in v.items() if m in MODES and isinstance(x, (int, float)) and x > 0})
            elif k in s and k not in ('bw', 'step'):
                s[k] = v
        if s['soapy'] == SOAPY_LIME_OLD:              # the old default, saved before Lime Suite NG
            s['soapy'] = SOAPY_LIME
        if s['mode'] not in MODES:
            s['mode'] = 'nfm'
        if s['rate'] not in OPTS['rate']:
            s['rate'] = DEFAULTS['rate']
        if s['fft'] not in OPTS['fft']:
            s['fft'] = DEFAULTS['fft']
        if s['gain'] != 'auto':
            try:
                s['gain'] = min(GAINS, key=lambda x: abs(x - float(s['gain'])))
            except (TypeError, ValueError):
                s['gain'] = DEFAULTS['gain']
        return s

    def dirty(self):
        self.save_at = self.save_at or time.time() + 2.0

    def save_settings(self):
        self.save_at = None
        s = dict(self.s, f=int(self.f), mode=self.mode, g=self.group['id'] if self.group else None, i=self.index)
        try:
            os.makedirs(os.path.dirname(self.cfg), mode=0o700, exist_ok=True)
            with open(self.cfg + '.tmp', 'w') as fh:
                json.dump(s, fh, indent=1)
            os.replace(self.cfg + '.tmp', self.cfg)
        except OSError:
            pass

    def params(self):
        """What the flowgraph is built from."""
        bwv = int(self.s['bw'].get(self.mode, rxlib.DEF_BW[self.mode]))
        sf = self.src_file
        return {'mode': self.mode, 'bwv': bwv, 'agc': self.s['agc'], 'deemph': int(self.s['deemph'] or 0),
                'stereo': bool(self.s['stereo']), 'tone': bool(self.s['tone']), 'pitch': int(self.s['pitch']),
                'rate': int(self.rate()), 'file': sf['path'] if sf else None,
                'ppm': int(self.s['ppm']), 'bias': bool(self.s['bias']),
                'dcblock': bool(self.s['dcblock']), 'fft': int(self.s['fft']), 'avg': float(self.s['avg']),
                'fps': int(self.s['fps']), 'recording': bool(self.rec['audio'] or self.rec['iq']),
                'stream': self.stream,
                'rds': self.rdsr if self.mode == 'wfm' and self.s.get('rds') else None,
                'gain': self.gain(), 'vol': float(self.s['vol']), 'direct': self.direct,
                'dev': self.dev(), 'amp': bool(self.s.get('amp')), 'soapy': str(self.s.get('soapy') or SOAPY_LIME),
                'iq': self.iq_path, 'iqrate': self.iq_rate,
                'offset': self.demod_offset()}

    # --- lists --------------------------------------------------------------------------------------------
    def find_group(self, gid):
        if gid == 'ps':
            return self.ps_group()
        return rxlib.group(self.doc, gid) or rxlib.group(self.doc, 'noaa') or self.doc['groups'][0]

    def ps_group(self):
        try:
            b = json.load(open(os.path.join(self.rt, 'ps-band.json')))
            items = [{'n': str(l)[:48], 'f': int(round(float(f) * 1e6)), 'm': 'nfm'} for f, l in b.get('ch') or []]
            return {'id': 'ps', 'name': str(b.get('label') or 'Police, fire, EMS near here')[:48], 'kind': 'list', 'items': items}
        except (OSError, ValueError, TypeError):
            return {'id': 'ps', 'name': 'Police, fire, EMS near here', 'kind': 'list', 'items': []}

    def set_group(self, g, i=None, keep=False):
        """The list in use: stepping and scanning go through it."""
        if g is None:
            g = {'id': 'fav', 'name': 'Favorites', 'kind': 'list', 'items': []}
        self.group = g
        self.items = [dict(x, m=x.get('m') or g.get('m') or 'nfm') for x in rxlib.expand(g)]
        self.freqs = [x['f'] for x in self.items]
        self.order = sorted(range(len(self.items)), key=lambda k: self.freqs[k])
        self.sorted_f = [self.freqs[k] for k in self.order]
        self.levels, self.spans, self.span_of, self.cur_span = {}, [], {}, None
        if g.get('sql') is not None and not keep:
            self.s['sql'] = float(g['sql'])
        if isinstance(self.flow, FakeFlow):
            self.flow.freqs = self.freqs
        if i is not None and self.items:
            self.go(max(0, min(int(i), len(self.items) - 1)))
        else:
            self.index = self.match(self.f)
        self.dirty()

    def match(self, f):
        """The item tuned exactly, if any."""
        k = bisect.bisect_left(self.sorted_f, f)
        if k < len(self.sorted_f) and self.sorted_f[k] == f:
            return self.order[k]
        return None

    def nearest(self, f):
        if not self.items:
            return None
        k = bisect.bisect_left(self.sorted_f, f)
        return min((self.order[x] for x in (k - 1, k) if 0 <= x < len(self.order)), key=lambda i: abs(self.freqs[i] - f))

    def make_spans(self):
        edge = EDGE_FRAC * self.rate()
        self.spans = plan(self.freqs, [x['m'] for x in self.items], edge) if self.items else []
        self.span_of = {i: k for k, sp in enumerate(self.spans) for i in sp['idx']}

    # --- tuning -------------------------------------------------------------------------------------------
    def dev(self):
        return self.s.get('dev') if self.s.get('dev') in DEVICES else 'rtl'

    def rate(self):
        if self.src_file:
            return self.src_file['rate']
        d = self.dev()
        if self.iq_path and self.iq_rate and d == 'rtl':
            # Only when the reader demands a particular rate. nrsc5 does and has
            # no option to be told otherwise; datvrx resamples whatever it is
            # given, so DATV leaves the user's own choice of rate alone.
            return self.iq_rate
        return self.s['rate'] if d == 'rtl' else int(self.s['devrate'].get(d) or DEVICES[d]['rates'][0])

    def gap(self, mode=None):
        """How far the dongle's centre keeps from the channel.

        Normally 95 kHz on wide FM, to keep the RTL's DC spike off the signal. Zero while the IQ tee is
        feeding nrsc5: HD Radio's sidebands sit either side of the carrier and nrsc5 wants that carrier at
        DC. 95 kHz off is exactly the case measured on 16 December where the audio was fine and nrsc5
        correctly found nothing at all, so this is not a preference.

        The cost is the DC spike landing on the carrier. Measured on 104.1: audio rms 1802 centred against
        2208 offset, so about 2 dB and still clearly there -- digirx already takes the steady part out of
        the discriminator, which is what makes that affordable."""
        return 0 if self.iq_path else gap_of(mode or self.mode)

    def rates(self):
        d = self.dev()
        return OPTS['rate'] if d == 'rtl' else DEVICES[d]['rates']

    def gains(self):
        d = self.dev()
        return ['auto'] + GAINS if d == 'rtl' else HACKRF_GAINS if d == 'hackrf' else ['auto'] + SOAPY_GAINS

    def gain(self):
        d = self.dev()
        return self.s['gain'] if d == 'rtl' else self.s['devgain'].get(d, 40)

    def limits(self):
        if self.src_file:                          # an IQ recording: only what it holds
            c, e = self.src_file['centre'], EDGE_FRAC * self.src_file['rate']
            return (int(c - e), int(c + e))
        return DEVICES[self.dev()]['range']

    def need_direct(self, f):
        return 0 if self.src_file or self.dev() != 'rtl' else 2 if f < TUNER[0] else 0

    def present(self, dev, ids=None):
        """True or False when the radio's USB id says so; None when only opening it tells (SoapySDR)."""
        if TEST_DEVS is not None:
            return dev in TEST_DEVS.split(',')
        d = DEVICES[dev]
        if not d['usb']:
            return None
        ids = usb_ids() if ids is None else ids
        return any(u in ids for u in d['usb'])

    def devices(self):
        ids = usb_ids()
        return [{'id': k, 'name': d['name'], 'present': self.present(k, ids)} for k, d in DEVICES.items()]

    def set_device(self, dev):
        """Open another radio (receive only); back to the RTL-SDR if it does not open."""
        if dev not in DEVICES or dev == self.dev() and not self.src_file:
            return
        if self.present(dev) is False:
            return self.say('No %s is plugged in%s' % (DEVICES[dev]['name'], ' (a PortaPack: put it in HackRF mode first)'
                                                     if dev == 'hackrf' else ''))
        old = self.dev()
        self.stop_rec('iq', 'the radio changed')
        self.src_file = None
        self.s['dev'] = dev
        lo, hi = self.limits()
        if not lo <= self.f <= hi:
            self.f = int(max(lo, min(hi, self.f)))
        self.direct = self.need_direct(self.f)
        self.centre = float(self.f - self.gap(self.mode))
        try:
            self.build()
        except RuntimeError as exc:
            self.s['dev'] = old
            self.direct = self.need_direct(self.f)
            self.say('%s did not open (%s): back on the %s' % (DEVICES[dev]['name'], str(exc)[:80], DEVICES[old]['name']))
            self.build()
        self.place(self.centre)
        self.dirty()
        if self.dev() == dev:
            self.say('Listening with the %s (receive only)' % DEVICES[dev]['name'])

    def centre_fixed(self):
        """Playing an IQ recording, or recording one: the centre cannot move."""
        return self.src_file is not None or self.rec['iq'] is not None

    def demod_offset(self):
        c = self.centre if self.centre is not None else self.f
        return self.f - c - (self.s['pitch'] if self.mode == 'cw' else 0)

    def half(self, mode=None):
        mode = mode or self.mode
        return max(500.0, float(self.s['bw'].get(mode, rxlib.DEF_BW[mode])) / 2)

    def passband(self):
        bw = float(self.s['bw'].get(self.mode, rxlib.DEF_BW[self.mode]))
        if self.mode == 'usb':
            return self.f + SSB_LOW, self.f + SSB_LOW + bw
        if self.mode == 'lsb':
            return self.f - SSB_LOW - bw, self.f - SSB_LOW
        return self.f - bw / 2, self.f + bw / 2

    def open_at(self, f, mode, bw=None):
        """The first flowgraph, tuned to f; on the AIO's RTL-SDR when the radio used last time is not there."""
        d = self.dev()
        if d != 'rtl' and not self.src_file and self.present(d) is False:
            self.s['dev'] = 'rtl'
            self.say('The %s is not plugged in: listening with the %s' % (DEVICES[d]['name'], DEVICES['rtl']['name']))
        lo, hi = self.limits()
        f = int(min(hi, max(lo, f)))
        self.f, self.mode = f, mode if mode in MODES else 'nfm'
        if bw:
            self.s['bw'][self.mode] = rxlib.clean_bw(self.mode, bw)
        self.direct = self.need_direct(f)
        self.centre = float(f - self.gap(self.mode))
        try:
            self.build()
        except RuntimeError as exc:
            if self.dev() == 'rtl' or self.src_file:
                raise
            d = self.dev()
            self.s['dev'] = 'rtl'
            lo, hi = self.limits()
            self.f = int(min(hi, max(lo, self.f)))
            self.direct = self.need_direct(self.f)
            self.centre = float(self.f - self.gap(self.mode))
            self.build()
            self.say('The %s did not open (%s): listening with the %s' % (DEVICES[d]['name'], str(exc)[:80], DEVICES['rtl']['name']))

    def build(self, force_flowgraph=False):
        """A new flowgraph (the SDR opens anew). The dongle can take a moment to be free after the last one."""
        if self.flow is not None and (self.rec['audio'] or self.rec['iq']):
            self.stop_rec('audio', 'the SDR opened anew')
            self.stop_rec('iq', 'the SDR opened anew')
        self.close_flow()
        # digirx where it fits, the flowgraph for everything else. The reason it did not fit goes to the page,
        # so a fallback is never silent.
        self.engine_why = None if FAKE else digirx_why_not(self.params())
        if FAKE:
            cls, self.engine = FakeFlow, 'fake'
        elif self.s.get('engine') == 'digirx' and self.engine_why is None and not force_flowgraph:
            cls, self.engine = DigirxFlow, 'digirx'
        else:
            cls, self.engine = self.Flow, 'flowgraph'
        why = None
        for _ in range(8 if self.dev() == 'rtl' or self.src_file else 2):
            self.audio, fd = self.open_audio()
            try:
                self.flow = cls(self.params(), self.centre, fd)
                break
            except RuntimeError as exc:           # usually "Failed to open rtlsdr device": still held
                why = exc
                self.close_flow()
                time.sleep(0.6)
        else:
            raise RuntimeError('the SDR did not open (%s); is another program using it?' % why)
        if isinstance(self.flow, FakeFlow):
            self.flow.freqs = self.freqs
        self.flow.start()
        self.flow.set_volume(self.s['vol'])
        self.vol_on = None                            # the new flowgraph starts muted: the loop opens it
        self.retuned, self.fresh_at, self.last_v = time.time(), time.time(), None
        self.recent.clear()
        self.cur_span = None
        if self.rdsr is not None:
            self.rdsr.dec.reset()

    def open_audio(self):
        if FAKE:
            return None, None
        if AUDIO_FILE:
            return None, os.open(AUDIO_FILE, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        a = subprocess.Popen(['pw-cat', '--playback', '--raw', '--rate', str(AUDIO_RATE), '--channels', '2', '--format', 's16',
                              '--media-role', 'Music', '--latency', AUDIO_LATENCY, '-'], stdin=subprocess.PIPE,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return a, a.stdin.fileno()

    def close_flow(self):
        hung = False
        if self.flow is not None:
            flow, self.flow, done = self.flow, None, threading.Event()

            def finish():
                try:
                    flow.set_gate(False)
                    flow.stop()
                    flow.wait()
                    flow.disconnect_all()
                except Exception:
                    pass
                done.set()
            threading.Thread(target=finish, daemon=True).start()
            hung = not done.wait(STALE)           # a hung dongle never lets its flowgraph stop
            if not hung:
                del flow
                gc.collect()                      # the source lets go of the dongle when it is freed
        if self.audio is not None:
            try:
                self.audio.stdin.close()
            except OSError:
                pass
            self.audio.terminate()
            self.audio = None
        if hung:
            raise SdrHung('the SDR stopped responding')

    def rebuild_safely(self, force_flowgraph=False):
        """Open the SDR anew without risking the receiver itself.

        build() raises RuntimeError when the dongle will not open and SdrHung when it will not let go, and the
        command loop catches neither - so before this existed, a mode change while digirx was running could end
        the receiver outright. It did, twice, on the kit. A setting change must never do that: if the engine
        will not come back, say so and put the flowgraph up instead."""
        try:
            self.build(force_flowgraph=force_flowgraph)
            return True
        except SdrHung:
            raise                                     # the dongle really is wedged: the loop handles that
        except Exception as exc:
            self.err = str(exc)
        if self.s.get('engine') == 'digirx':
            try:
                self.build(force_flowgraph=True)
                self.say('The flowgraph took over: the engine would not restart (%s)' % self.err)
                self.err = None
                return True
            except SdrHung:
                raise
            except Exception as exc:
                self.err = str(exc)
        return False

    def rewire(self):
        """The channel or spectrum settings changed: rewire while the SDR keeps running. digirx takes a few of
        them only at start-up and says so, and then the SDR has to open anew."""
        if self.flow.reconfigure(self.params()) is False:
            self.rebuild_safely()
        else:
            # keep the page's reason current: it should say what is blocking digirx now, not what was
            # blocking it when the SDR was last opened
            self.engine_why = None if FAKE else digirx_why_not(self.params())
            if self.engine_back_if_free():
                return
            self.recent.clear()
            self.fresh_at = time.time()

    def engine_back_if_free(self):
        """Whatever was keeping the chosen engine out has gone: bring it back.

        Without this it only stepped aside - a turn through AM, or a recording, left the flowgraph running
        for the rest of the session with the page showing one engine wanted and another in use."""
        if FAKE or self.s.get('engine') != 'digirx' or self.engine == 'digirx':
            return False
        if digirx_why_not(self.params()) is not None:
            return False
        return self.rebuild_safely()

    def iq_tee(self, path, on=True, rate=None):
        """Start or stop teeing raw IQ to a FIFO, so a decoder can read the RF without taking the dongle.

        Two readers use this and they want different things:

        HD Radio (nrsc5) insists on 1,488,375 S/s -- it assumes that rate and cannot be told another -- so
        it passes one and the receiver runs there until the tee stops.

        DATV (datvrx) resamples whatever it is given down to two samples per symbol, so it passes no rate
        and the receiver keeps the one the user chose. Its only requirement is that the rate be at least
        twice the symbol rate, which the caller checks.

        Both want the centre ON the signal rather than beside it, because leansdr's carrier recovery and
        nrsc5's sidebands both expect the carrier near DC, and the receiver's usual 20 to 95 kHz gap is not
        a small offset next to a narrowband signal. Both revert when this is switched off.

        The receiver keeps running throughout -- that is the whole point, and the difference from the
        borrow-and-return arrangement this replaces. Only the RTL, and not while playing a recording."""
        if on and not path:
            self.say('No path to tee the IQ to')
            return False
        if on and self.dev() != 'rtl':
            self.say('The IQ feed comes off the RTL-SDR')
            return False
        if on and self.src_file:
            self.say('Playing IQ back: there is no live signal to tee')
            return False
        want = str(path) if on else None
        if want == self.iq_path and (not on or rate == self.iq_rate):
            return True
        self.iq_path = want
        self.iq_rate = float(rate) if (on and rate) else None
        # The rate and the centre both change, so the SDR opens anew: 'iq' and 'rate' are both FIXED.
        if not self.rebuild_safely():
            self.iq_path = self.iq_rate = None
            return False
        self.place(self.f - self.gap())               # dead on the station while teeing, back to the gap after
        self.index = self.match(self.f)
        self.dirty()
        why = getattr(self.flow, 'iq_why', None)
        if on and self.engine != 'digirx':
            # Only digirx has the tee. The flowgraph stepping in here would look like a working feed and
            # deliver nothing, so say which engine is up and why, and put the rate and centre back.
            why = why or ('the HD Radio feed needs the lean engine: %s'
                          % (self.engine_why or digirx_why_not(self.params()) or 'the flowgraph is in use'))
            self.iq_path = self.iq_rate = None
            self.rebuild_safely()
            self.place(self.f - self.gap())
            self.say(why)
            return False
        if why:
            self.say(why)
        elif on:
            self.say('Feeding the decoder from %s' % rxlib.fmt_mhz(int(round(self.f))))
        return True

    def place(self, centre):
        centre = float(centre)
        if centre != self.centre:
            self.centre = centre
            self.flow.set_centre(centre)
            self.retuned = time.time()
            self.recent.clear()
            self.cur_span = None
        self.flow.set_offset(self.demod_offset())

    def retune(self, f, mode=None, bw=None, centre=None, came_from=None):
        """Tune to f Hz (and a mode and bandwidth): the SDR opens anew only between its tuner and its direct input;
        a new mode or bandwidth rewires the channel; the dongle moves only when f leaves what it hears well."""
        lo, hi = self.limits()
        f = int(round(f))
        if not lo <= f <= hi:
            self.say('%s is outside what this SDR tunes (%s to %s)' % (rxlib.fmt_mhz(f), rxlib.fmt_mhz(lo), rxlib.fmt_mhz(hi)))
            return False
        mode = mode if mode in MODES else self.mode
        if self.centre_fixed():
            edge = EDGE_FRAC * self.rate()
            if abs(f - self.centre) > edge - self.half(mode):
                self.say('Recording or playing IQ: the centre stays at %s, so only %s to %s can be heard'
                         % (rxlib.fmt_mhz(int(self.centre)), rxlib.fmt_mhz(int(self.centre - edge)), rxlib.fmt_mhz(int(self.centre + edge))))
                return False
            centre = self.centre
        before, self.f = self.f, f
        chain = mode != self.mode
        if (chain or abs(f - before) >= 100000) and self.rdsr is not None:
            self.rdsr.dec.reset()                     # another station (nudging within one keeps what it said)
        self.mode = mode
        if bw:
            b = rxlib.clean_bw(mode, bw)
            chain = chain or b != self.s['bw'].get(mode)
            self.s['bw'][mode] = b
        if self.need_direct(f) != self.direct:
            self.direct = self.need_direct(f)
            self.centre = float(f - self.gap(mode))
            if not self.rebuild_safely():      # as everywhere else: a refused open must not end the receiver
                return False
            self.index = self.match(f)
            self.dirty()
            return True
        if chain:
            self.rewire()
        if centre is None:
            edge = EDGE_FRAC * self.rate()
            off, gap = f - self.centre, self.gap(mode)
            if not gap <= abs(off) <= edge - self.half(mode):   # the DC spike on the side it came from: room to go on
                ref = came_from if came_from is not None else before
                centre = f - (1 if f >= ref else -1) * gap
        self.place(centre if centre is not None else self.centre)
        self.index = self.match(f)
        self.dirty()
        return True

    def go(self, i):
        """To item i of the list, with its mode and bandwidth."""
        if not self.items:
            return
        self.index = i % len(self.items)
        it = self.items[self.index]
        centre = None
        if self.scan:
            if not self.spans:
                self.make_spans()
            k = self.span_of.get(self.index)
            if k is not None:
                centre, self.cur_span = self.spans[k]['centre'], k
        self.retune(it['f'], it['m'], it.get('bw'), centre=centre)
        self.index = i % len(self.items)
        if centre is not None:
            self.cur_span = self.span_of.get(self.index)

    def step_list(self, d):
        if not self.items:
            return self.say('This list is empty: ★ adds what you hear.')
        if self.index is not None:
            return self.go(self.index + (1 if d > 0 else -1))
        k = bisect.bisect_right(self.sorted_f, self.f) if d > 0 else bisect.bisect_left(self.sorted_f, self.f) - 1
        self.go(self.order[k % len(self.order)])

    def nudge(self, f):
        self.scan = False
        self.retune(f, came_from=self.f)
        self.hold_until = time.time() + self.s['hang']

    def say(self, text):
        self.msg = [round(time.time(), 2), text]

    def snap(self):
        """Centre on the strongest signal near the tuned frequency, from the last half second."""
        if len(self.recent) < 2:
            return self.say('No spectrum yet: try again in a moment.')
        v = np.mean(np.array(self.recent), axis=0)
        n = len(v)
        db, floor, bin_hz = self.to_db(v)
        f0, mode = self.f, self.mode
        win, step = SNAP_WIN[mode], SNAP_ROUND[mode]
        lo_pb, hi_pb = self.passband()
        shift = (lo_pb + hi_pb) / 2 - f0            # USB/LSB: the sideband sits beside the carrier
        w = max(1, int(self.half() / bin_hz))
        edge = EDGE_FRAC * self.rate()
        if mode == 'wfm':
            cands = [k * step for k in range(int((f0 - win) // step) + 1, int((f0 + win) // step) + 1)]
        else:
            stepc = max(bin_hz, 10.0)
            cands = [f0 + k * stepc for k in range(-int(win / stepc), int(win / stepc) + 1)]
        lin = 10 ** (db / 10)
        best = None
        for f in cands:
            fc = f + shift
            if abs(fc - self.centre) > edge:
                continue
            b = n // 2 + int(round((fc - self.centre) / bin_hz))
            if b - w < 0 or b + w >= n:
                continue
            lv = 10 * math.log10(float(np.mean(lin[b - w:b + w + 1]))) - floor
            score = lv - DIST_DB[mode] * abs(f - f0) / 1000
            if best is None or score > best[0]:
                best = (score, lv, f, b)
        if best is None or best[1] < 4:
            return self.say('No signal within %s to snap to.' % khz(win))
        _, lv, f, b = best
        if mode not in ('wfm', 'usb', 'lsb'):        # between the bins: the power centroid of that window
            nf = 10 ** (floor / 10)
            ks = np.arange(b - w, b + w + 1)
            pw = np.maximum(0.0, lin[ks] - nf)
            if pw.sum() > 0:
                f = self.centre + (float((ks * pw).sum() / pw.sum()) - n // 2) * bin_hz - shift
            f = round(f / step) * step
        f = int(f)
        self.nudge(f)
        self.say('On the signal: %s (%+.2f kHz)' % (rxlib.fmt_mhz(f), (f - f0) / 1000))

    # --- measuring ----------------------------------------------------------------------------------------
    def to_db(self, v):
        """Power per bin in dB with the DC spike drawn from its neighbours, the noise floor, the bin width."""
        n = len(v)
        bin_hz = self.rate() / n
        db = 10 * np.log10(v + 1e-20)
        c, m = n // 2, max(1, int(DC_MASK_HZ / bin_hz))
        if c - m - 1 >= 0 and c + m + 1 < n:
            db[c - m:c + m + 1] = np.linspace(db[c - m - 1], db[c + m + 1], 2 * m + 3)[1:-1]
        floor = float(np.median(db))
        return db, floor, bin_hz

    def level_window(self, db, floor, bin_hz, f, half):
        n = len(db)
        b = n // 2 + (f - self.centre) / bin_hz
        k0, k1 = int(math.floor(b - half / bin_hz)), int(math.ceil(b + half / bin_hz))
        k0, k1 = max(0, k0), min(n - 1, k1)
        if k1 < k0:
            return None
        return 10 * math.log10(float(np.mean(10 ** (db[k0:k1 + 1] / 10)))) - floor

    def measure(self):
        now = time.time()
        if now - self.retuned < DWELL:
            return
        v = self.flow.spectrum()
        if v is None or len(v) != self.s['fft']:
            return
        if self.last_v is None or not np.array_equal(v, self.last_v):
            self.last_v, self.fresh_at = v, now
            self.recent.append(v)
        db, floor, bin_hz = self.to_db(v)
        self.floor = floor
        edge = EDGE_FRAC * self.rate()
        lo = bisect.bisect_left(self.sorted_f, self.centre - edge)          # every item the dongle hears from here
        hi = bisect.bisect_right(self.sorted_f, self.centre + edge)
        # Up to 400 channels want the average power over their own slice of the spectrum, and each slice used to
        # be raised out of decibels and averaged on its own: four hundred small pieces of work, every measurement,
        # and all of it growing with the FFT. A running total over the whole line costs one pass and then answers
        # each channel by subtracting two numbers. Same arithmetic, to within a ten-thousandth of nothing.
        idxs = self.order[lo:hi][:400]
        if len(idxs):
            n = len(db)
            fs = np.fromiter((self.freqs[i] for i in idxs), dtype=np.float64, count=len(idxs))
            hs = np.fromiter((self.half(self.items[i]['m']) for i in idxs), dtype=np.float64, count=len(idxs))
            b = n // 2 + (fs - self.centre) / bin_hz
            k0 = np.maximum(0, np.floor(b - hs / bin_hz)).astype(np.int64)
            k1 = np.minimum(n - 1, np.ceil(b + hs / bin_hz)).astype(np.int64)
            run = np.concatenate(([0.0], np.cumsum(10 ** (db / 10))))
            ok = k1 >= k0
            tot = run[np.minimum(k1 + 1, n)] - run[np.minimum(k0, n)]
            with np.errstate(divide='ignore', invalid='ignore'):
                xs = 10 * np.log10(tot / np.maximum(1, k1 - k0 + 1)) - floor
            for j, i in enumerate(idxs):
                if ok[j] and np.isfinite(xs[j]):
                    self.levels[i] = (float(xs[j]), now)
        pa, pb = self.passband()
        x = self.level_window(db, floor, bin_hz, (pa + pb) / 2, (pb - pa) / 2)
        self.tlv = None if x is None else (x, now)
        if now - self.spec_at >= 1.0 / float(self.s['fps']):
            self.write_spectrum(db, floor, bin_hz, now)

    def view(self):
        """The part of the band on screen: all the SDR hears, or the zoom's span around the tuned frequency."""
        edge = EDGE_FRAC * self.rate()
        span = self.s['zoom']
        if not span or span >= 2 * edge:
            return self.centre - edge, self.centre + edge
        return self.f - span / 2.0, self.f + span / 2.0

    def write_spectrum(self, db, floor, bin_hz, now):
        n = len(db)
        vlo, vhi = self.view()
        first = self.centre - (n // 2) * bin_hz                  # the frequency of bin 0
        k0 = max(0, int(math.ceil((vlo - first) / bin_hz)))
        k1 = min(n - 1, int(math.floor((vhi - first) / bin_hz)))
        if k1 < k0:
            return
        seg = db[k0:k1 + 1]
        # Thinning to fit the screen. This used to divide by a whole number, which threw away detail that had
        # already been paid for: a 8192-point FFT gives 1600 bins across a 200 kHz view, and dividing by 2 put
        # 800 on screen - exactly what a 4096-point FFT gives for half the work, so the larger FFT bought
        # nothing at all. Taking the highest of each uneven group instead fills the screen: 1600 bins become
        # 1200 points, which is about one for each pixel the pane has. Still the peak of each group, so a
        # narrow signal between two points is never lost.
        raw = len(seg)
        nout = min(raw, MAXBINS)
        step = raw / float(nout)
        if nout < raw:
            seg = np.maximum.reduceat(seg, (np.arange(nout) * step).astype(np.int64))
        q = np.clip((seg - floor + 10) * 4, 0, 255).astype(np.uint8)
        self.spec_seq, self.spec_at = self.spec_seq + 1, now
        pa, pb = self.passband()
        obj = {'seq': self.spec_seq, 't': round(now, 2), 'g': self.group['id'] if self.group else None, 'mode': self.mode,
               'i': self.index, 'centre': self.centre, 'tuned': self.f, 'pb': [pa, pb], 'vlo': vlo, 'vhi': vhi,
               'lo': first + (k0 + (step - 1) / 2.0) * bin_hz, 'bin': bin_hz * step, 'n': int(len(q)),
               'floor': round(floor, 1), 'msg': self.msg, 'q': base64.b64encode(q.tobytes()).decode('ascii')}
        p = os.path.join(self.rt, 'spectrum.json')
        with open(p + '.tmp', 'w') as fh:
            json.dump(obj, fh, separators=(',', ':'))
        os.replace(p + '.tmp', p)

    def level(self, i, fresh=LEVEL_FRESH):
        x = self.levels.get(i)
        return x[0] if x and time.time() - x[1] < fresh else None

    def cur_level(self):
        x = self.tlv
        return x[0] if x and time.time() - x[1] < LEVEL_FRESH else None

    # --- scanning -----------------------------------------------------------------------------------------
    def locked_set(self):
        return self.locked.setdefault(self.group['id'] if self.group else '', set())

    def threshold(self):
        return max(self.s['sql'], 6.0) if self.scan else self.s['sql']

    def may_stop(self, i):
        return self.freqs[i] not in self.locked_set()

    def step_scan(self):
        if not self.items:
            self.scan = False
            return self.say('Nothing to scan: this list is empty.')
        if not self.spans:
            self.make_spans()
        now = time.time()
        on_item = self.index is not None and self.f == self.freqs[self.index] and self.cur_span == self.span_of.get(self.index)
        if not on_item:                             # tuned by hand, or the dongle moved: back to the list first
            i = self.index if self.index is not None else self.nearest(self.f)
            return self.go(i)
        thr = self.threshold()
        cur = self.level(self.index)
        if cur is not None and cur >= thr and self.may_stop(self.index):
            self.hold_until = now + self.s['hang']
            return
        if now < self.hold_until:
            return
        span = set(self.spans[self.cur_span]['idx'])
        n = len(self.items)
        for k in range(1, n + 1):                   # the next item with a signal in this span, in list order
            i = (self.index + k) % n
            if i in span and self.may_stop(i):
                lv = self.level(i)
                if lv is not None and lv >= thr:
                    self.go(i)
                    self.hold_until = now + 0.3
                    return
        if now - self.retuned < DWELL + 0.1:
            return
        nxt = (self.cur_span + 1) % len(self.spans)  # nothing here: the next span
        free = [i for i in self.spans[nxt]['idx'] if self.may_stop(i)] or self.spans[nxt]['idx']
        self.go(free[0])

    # --- recording and IQ playback ------------------------------------------------------------------------
    def start_rec(self, kind):
        if self.rec[kind]:
            return
        if kind == 'iq' and self.src_file:
            return self.say('This is already an IQ recording')
        try:
            os.makedirs(RECDIR, mode=0o700, exist_ok=True)
            free = os.statvfs(RECDIR)
            if free.f_bavail * free.f_frsize < REC_MIN_FREE * 1.2:
                return self.say('Not enough free space to record (%.1f GB free)' % (free.f_bavail * free.f_frsize / 2 ** 30))
        except OSError as exc:
            return self.say('Cannot record: %s' % exc)
        t = time.strftime('%Y%m%d_%H%M%S')
        if kind == 'iq':
            if self.scan:
                self.scan = False
            path = os.path.join(RECDIR, 'baseband_%dHz_%s.wav' % (int(self.centre), t))
            rate, ch = int(self.rate()), 2
        else:
            fq = ('%gkHz' % (self.f / 1e3)) if self.f < 2e6 else ('%sMHz' % ('%.5f' % (self.f / 1e6)).rstrip('0').rstrip('.'))
            path = os.path.join(RECDIR, '%s_%s_%s.wav' % (t, fq, self.mode.upper()))
            rate, ch = AUDIO_RATE, 2
        if not getattr(self.flow, 'can_record', True):      # digirx cannot: the flowgraph takes over first
            # Asked for by name. build() stops any recording in progress before it chooses an engine, so an
            # entry put in self.rec beforehand is cleared again before params() is ever consulted - which is
            # how the engine stayed in place and the recording walked straight into one that cannot record.
            if not self.rebuild_safely(force_flowgraph=True):   # never let a failed swap end the receiver
                return self.say('Cannot record: the SDR would not open again (%s)' % (self.err or '?'))
            self.flow.set_volume(self.s['vol'])
            if not getattr(self.flow, 'can_record', True):
                return self.say('Cannot record: the engine would not step aside')
        self.rec[kind] = {'path': path, 't0': time.time(), 'rate': rate}
        self.flow.start_rec(kind, path, rate, ch)
        self.vol_on = None                         # the skip-silence gate follows the squelch from the next loop
        self.say('Recording %s: %s' % ('the raw signal (IQ, %s)' % ('%.1f MB a second' % (rate * 4 / 1e6)) if kind == 'iq' else 'what you hear',
                                         os.path.basename(path)))

    def stop_rec(self, kind, why=None):
        r = self.rec.get(kind)
        if not r:
            return
        self.rec[kind] = None
        try:
            self.flow.stop_rec(kind)
        except Exception:
            pass
        size = os.path.getsize(r['path']) if os.path.exists(r['path']) else 0
        self.say('Saved %s (%s, %.0f s)%s' % (os.path.basename(r['path']), mb(size), time.time() - r['t0'], ': ' + why if why else ''))

    def check_rec(self):
        """Every few seconds: enough free space, and the file under the WAV limit."""
        now = time.time()
        if now - self.rec_check < 5 or not (self.rec['audio'] or self.rec['iq']):
            return
        self.rec_check = now
        try:
            st = os.statvfs(RECDIR)
            free = st.f_bavail * st.f_frsize
        except OSError:
            free = 0
        for kind in ('audio', 'iq'):
            r = self.rec[kind]
            if not r:
                continue
            size = os.path.getsize(r['path']) if os.path.exists(r['path']) else 0
            if free < REC_MIN_FREE:
                self.stop_rec(kind, 'the SD card is nearly full')
            elif size > REC_MAX_BYTES:
                self.stop_rec(kind, 'a WAV file holds at most 4 GB')

    def play_file(self, path):
        """An IQ recording as the receiver's source: tune around inside it."""
        path = os.path.realpath(path)
        if os.path.dirname(path) != os.path.realpath(RECDIR) or not path.endswith('.wav'):
            return self.say('Only recordings in %s can be played' % RECDIR)
        info, centre = wav_info(path), iq_centre(path)
        if not info or info[1] != 2 or not centre:
            return self.say('Not an IQ recording (2 channels, 16 bits, the centre frequency in its name)')
        self.stop_rec('iq')
        self.scan = False
        self.src_file = {'path': path, 'name': os.path.basename(path), 'centre': centre, 'rate': info[0], 'secs': round(info[2], 1)}
        self.centre = float(centre)
        e = EDGE_FRAC * info[0]
        if not centre - e < self.f < centre + e:
            self.f = int(centre + min(100000, e / 2))
        self.direct = 0
        if not self.rebuild_safely():
            return
        self.place(self.centre)
        self.index = self.match(self.f)
        self.say('Playing %s round and round: tune inside %s to %s' % (self.src_file['name'], rxlib.fmt_mhz(int(centre - e)), rxlib.fmt_mhz(int(centre + e))))

    def play_sdr(self):
        if not self.src_file:
            return
        self.src_file = None
        self.direct = self.need_direct(self.f)
        self.centre = float(self.f - self.gap(self.mode))
        if not self.rebuild_safely():
            return
        self.place(self.centre)
        self.say('Back on the SDR')

    def rec_state(self):
        out = {}
        for kind in ('audio', 'iq'):
            r = self.rec[kind]
            if r:
                out[kind] = {'name': os.path.basename(r['path']), 'secs': round(time.time() - r['t0'], 1),
                             'bytes': os.path.getsize(r['path']) if os.path.exists(r['path']) else 0}
        try:
            st = os.statvfs(RECDIR if os.path.isdir(RECDIR) else os.path.expanduser('~'))
            out['free'] = st.f_bavail * st.f_frsize
        except OSError:
            pass
        out['skip'] = bool(self.s.get('recskip'))
        return out

    # --- remote control and streaming ---------------------------------------------------------------------
    def set_remote(self, how, port=7356):
        """how: 'off', 'local' (127.0.0.1) or 'net' (every interface)."""
        if self.rig is not None:
            self.rig.close()
            self.rig = None
        if how in ('local', 'net'):
            try:
                self.rig = RigServer(self, '127.0.0.1' if how == 'local' else '0.0.0.0', int(port))
            except OSError as exc:
                return self.say('Remote control did not start: %s' % exc)
            self.say('Remote control on, port %d (%s)' % (port, 'this kit only' if how == 'local' else 'the network can tune this radio'))
        else:
            self.say('Remote control off')

    def set_stream(self, dest):
        """dest: 'host:port', or None to stop."""
        if dest:
            host, _, port = str(dest).rpartition(':')
            try:
                port = int(port)
                socket.getaddrinfo(host, port, socket.AF_INET, socket.SOCK_DGRAM)
                if not 1 <= port <= 65535 or not host:
                    raise ValueError
            except (ValueError, OSError):
                return self.say('Not a host:port to send the sound to: %s' % dest)
            # GNU Radio's network module is the FLOWGRAPH's UDP sink. digirx sends the sound itself, in C, so
            # demanding that module when digirx is the engine refused "Listen here" on a kit that was perfectly
            # able to do it - and the reason given named a library the path does not touch.
            try:
                flowgraph = digirx_why_not(self.params()) is not None
            except Exception:                         # params() should never raise; if it does, ask for the
                flowgraph = True                      # module rather than lose the stream to a traceback
            if not FAKE and flowgraph:
                try:
                    from gnuradio import network  # noqa: F401  (GNU Radio's UDP sink)
                except ImportError:
                    return self.say('No sound stream: GNU Radio here has no network module')
            if self.stream == (host, port):           # asked again for what is already going: nothing to rebuild
                return
            self.stream = (host, port)
        else:
            self.stream = None
        self.rewire()
        self.say(('Sound streaming to %s:%d (UDP, 48 kHz, 16-bit mono)' % self.stream) if self.stream else 'Sound streaming off')

    def remote_state(self):
        r = self.rig
        return {'rig': ('local' if r.bind == '127.0.0.1' else 'net') if r else 'off', 'port': r.port if r else 7356,
                'clients': len(r.clients) if r else 0, 'stream': '%s:%d' % self.stream if self.stream else None}

    # --- settings from the page ---------------------------------------------------------------------------
    def setting(self, k, v):
        """Change one setting; returns True when it was accepted."""
        s = self.s
        if k == 'mode':
            if v not in MODES:
                return False
            if v == 'wfm' and self.need_direct(self.f):
                return self.say('WFM needs 24 MHz or more') and False
            self.mode = v
            self.rewire()
            self.place(self.centre)
        elif k == 'bw':
            b = rxlib.clean_bw(self.mode, v)
            if b is None:
                return False
            s['bw'][self.mode] = b
            self.rewire()
        elif k == 'step':
            if int(v) not in OPTS['step']:
                return False
            s['step'][self.mode] = int(v)
        elif k == 'sql':
            s['sql'] = max(0.0, min(40.0, float(v)))
        elif k == 'vol':
            s['vol'] = max(0.0, min(1.0, float(v)))
            self.flow.set_volume(s['vol'])
        elif k == 'gain':
            lst = self.gains()
            if v != 'auto' or 'auto' not in lst:
                nums = [x for x in lst if x != 'auto']
                v = min(nums, key=lambda x: abs(x - float(v if v != 'auto' else 40)))
            if self.dev() == 'rtl':
                s['gain'] = v
            else:
                s['devgain'][self.dev()] = v
            self.flow.set_gain(v)
        elif k == 'amp':
            s['amp'] = bool(v)
            if self.dev() == 'hackrf' and not FAKE:
                self.flow.amp = s['amp']
                self.flow.set_gain(self.gain())
        elif k == 'dev':
            self.set_device(str(v))
        elif k == 'ppm':
            s['ppm'] = max(-100, min(100, int(v)))
            self.flow.set_ppm(s['ppm'])
        elif k == 'engine':
            if v not in ('flowgraph', 'digirx'):
                return False
            # Not 'if the setting changed': the engine actually running can differ from the one asked for,
            # because anything outside digirx's scope falls back. Asking for digirx when the setting already
            # said digirx has to try again, or clearing what blocked it does nothing and the page goes on
            # showing the stale reason.
            if v != s.get('engine') or self.engine != v:
                s['engine'] = v
                if not self.rebuild_safely():
                    return self.say('The SDR would not open again (%s)' % (self.err or '?'))
                self.flow.set_volume(s['vol'])
                if v == 'digirx' and self.engine != 'digirx' and not FAKE:
                    self.say('Kept the flowgraph: %s' % (self.engine_why or 'these settings need it'))
        elif k == 'recskip':
            s['recskip'] = bool(v)
            self.vol_on = None
        elif k == 'rate' and self.dev() != 'rtl':
            if v not in self.rates():
                return False
            s['devrate'][self.dev()] = v
            self.spans, self.span_of = [], {}
            if not self.src_file:
                self.build_keep()
        elif k in ('agc', 'deemph', 'stereo', 'rds', 'tone', 'pitch', 'zoom', 'fft', 'fps', 'avg', 'hang', 'wfmin', 'wfmax',
                   'rate', 'bias', 'dcblock'):
            if v not in OPTS[k]:
                return False
            s[k] = v
            if k == 'rds' and self.rdsr is not None:
                self.rdsr.dec.reset()
            if k in ('agc', 'deemph', 'stereo', 'rds', 'tone', 'pitch'):
                self.rewire()
                if k == 'pitch':
                    self.place(self.centre)
            elif k in WIRE_KEYS:
                self.rewire()
            elif k in OPEN_KEYS:
                self.spans, self.span_of = [], {}
                if not self.src_file:
                    self.build_keep()
        else:
            return False
        self.dirty()
        return True

    def build_keep(self):
        """The SDR opens anew with the new settings, tuned where it was."""
        f = self.f
        edge = EDGE_FRAC * self.rate()
        if not self.src_file and (abs(f - self.centre) > edge - self.half() or abs(f - self.centre) < self.gap(self.mode)):
            self.centre = float(f - self.gap(self.mode))
        if not self.rebuild_safely():
            return
        self.place(self.centre)

    def adjust(self, k, d):
        """Step a setting through its choices (the D-pad's left and right)."""
        d = 1 if float(d) > 0 else -1
        s = self.s
        if k == 'mode':
            m = list(MODES)
            return self.setting('mode', m[(m.index(self.mode) + d) % len(m)])
        if k in ('bw', 'step'):
            lst = OPTS['bw'][self.mode] if k == 'bw' else OPTS['step']
            cur = s[k].get(self.mode) if k == 'bw' else s['step'].get(self.mode)
            i = min(range(len(lst)), key=lambda j: abs(lst[j] - (cur or 0)))
            return self.setting(k, lst[max(0, min(len(lst) - 1, i + d))])
        if k == 'sql':
            return self.setting('sql', s['sql'] + d)
        if k == 'vol':
            return self.setting('vol', round(s['vol'] + 0.05 * d, 2))
        if k == 'ppm':
            return self.setting('ppm', s['ppm'] + d)
        if k == 'gain':
            lst, cur = self.gains(), self.gain()
            i = lst.index(cur) if cur in lst else 0
            return self.setting('gain', lst[max(0, min(len(lst) - 1, i + d))])
        if k == 'rate':
            lst, cur = self.rates(), self.rate()
            i = lst.index(cur) if cur in lst else 0
            return self.setting('rate', lst[max(0, min(len(lst) - 1, i + d))])
        if k == 'amp':
            return self.setting('amp', not s.get('amp'))
        if k == 'dev':
            ids = [x['id'] for x in self.devices() if x['present'] is not False]
            cur = self.dev()
            i = ids.index(cur) if cur in ids else 0
            return self.setting('dev', ids[(i + d) % len(ids)]) if ids else False
        if k in OPTS and isinstance(OPTS[k], list):
            lst = OPTS[k]
            i = lst.index(s[k]) if s[k] in lst else 0
            cyc = isinstance(lst[0], bool) or k in ('agc',)
            j = (i + d) % len(lst) if cyc else max(0, min(len(lst) - 1, i + d))
            return self.setting(k, lst[j])
        return False

    # --- commands -----------------------------------------------------------------------------------------
    def command(self, c):
        if not all_finite(c):
            raise ValueError('a number in it is not finite')
        cmd = c.get('cmd')
        if cmd == 'tune':
            f = float(c['f']) if 'f' in c else float(c['mhz']) * 1e6
            self.scan = False
            mode = c.get('m') if c.get('m') in MODES else None
            if self.retune(f, mode, c.get('bw')):
                self.say('Tuned to %s' % rxlib.fmt_mhz(int(round(f))))
        elif cmd == 'nudge':
            if 'to' in c:
                self.nudge(float(c['to']))
            elif abs(float(c.get('d', 0))) <= 2e7:
                self.nudge(self.f + float(c.get('d', 0)))
        elif cmd == 'snap':
            self.snap()
        elif cmd == 'iqtee':
            self.iq_tee(c.get('path'), bool(c.get('on', True)), c.get('rate'))
        elif cmd in ('next', 'step'):                # 'step': the form before v2
            self.step_list(float(c.get('d', 1)))
            self.hold_until = time.time() + self.s['hang']
        elif cmd in ('go', 'index'):
            if self.items:
                self.go(int(c.get('i', 0)))
                self.hold_until = time.time() + self.s['hang']
        elif cmd == 'group':
            g = c.get('g')
            if isinstance(g, dict) and g.get('id'):
                if g['id'] == 'ps':                  # the nearby list: its items as the page server made them
                    g = {'id': 'ps', 'name': rxlib.clean_name(g.get('name')) or 'Nearby', 'kind': 'list',
                         'items': [x for x in (rxlib.item(i.get('n'), i.get('f'), 'nfm') for i in g.get('items') or []
                                               if isinstance(i, dict)) if x]}
                else:
                    g = rxlib.clean_group(g)
                if g is not None:
                    self.scan = self.scan and c.get('i') is None
                    self.set_group(g, c.get('i'), keep=bool(c.get('keep')))
        elif cmd == 'band':                          # the form before v2: a group by its id
            g = self.find_group(c.get('band'))
            if c.get('band') == 'ps':
                g = self.ps_group()
            self.set_group(g, int(c.get('index', 0)))
        elif cmd == 'scan':
            self.scan = bool(c['on']) if 'on' in c else not self.scan
            self.hold_until = 0.0
            if self.scan and self.centre_fixed():
                self.scan = False
                self.say('Recording or playing IQ: the centre stays put, so the list cannot be scanned')
            if self.scan:
                self.make_spans()
                if not self.items:
                    self.scan = False
                    self.say('Nothing to scan: this list is empty.')
        elif cmd == 'lock':
            if self.index is not None:
                self.locked_set().symmetric_difference_update({self.freqs[self.index]})
        elif cmd == 'unlock_all':
            self.locked_set().clear()
        elif cmd == 'set':
            if not self.setting(str(c.get('k')), c.get('v')):
                self.err = None
        elif cmd == 'adj':
            self.adjust(str(c.get('k')), c.get('d', 1))
        elif cmd in ('sql', 'vol', 'gain'):          # the form before v2
            if 'v' in c:
                self.setting(cmd, c['v'])
            else:
                self.adjust(cmd, c.get('d', 1))
        elif cmd == 'rec':                           # {"cmd":"rec","k":"audio"|"iq","on":true}
            kind = 'iq' if c.get('k') == 'iq' else 'audio'
            on = bool(c['on']) if 'on' in c else not self.rec[kind]
            if on:
                self.start_rec(kind)
            else:
                self.stop_rec(kind)
                self.engine_back_if_free()        # it only stepped aside to record; let it back
        elif cmd == 'source':                        # {"cmd":"source","kind":"file","path":...} or {"kind":"sdr"}
            if c.get('kind') == 'file' and c.get('path'):
                self.play_file(str(c['path']))
            else:
                self.play_sdr()
        elif cmd == 'remote':                        # {"cmd":"remote","how":"off"|"local"|"net","port":7356}
            how = c.get('how')
            if how in ('off', 'local', 'net'):
                try:
                    port = int(c.get('port') or 7356)
                except (TypeError, ValueError):
                    port = 7356
                self.set_remote(how, port if 1024 <= port <= 65535 else 7356)
        elif cmd == 'stream':                        # {"cmd":"stream","dest":"192.168.1.20:7355"} or {"dest":null}
            self.set_stream(c.get('dest'))
        elif cmd == 'devs':                          # which radios are plugged in (the Settings tab asks)
            self.devs_cache = self.devices()
        elif cmd == 'favs':                          # the favorites file changed: read it again
            self.doc = rxlib.load(self.bands)
        elif cmd == 'quit':
            return False
        return True

    # --- state for the page -------------------------------------------------------------------------------
    def rds_state(self):
        """What the station's RDS says (WFM with RDS on), or None."""
        if self.mode != 'wfm' or not self.s.get('rds'):
            return None
        if FAKE:
            return {'sync': True, 'q': 100, 'groups': 120, 'fresh': True, 'pi': '2ABC', 'call': 'KKDG', 'ps': 'DIGI FM ',
                    'ps_full': True, 'rt': 'Made-up station for the page tests', 'pty': 5, 'ptyn': 'Rock', 'pname': '',
                    'tp': True, 'ta': False, 'ms': 'music', 'stereo': True, 'af': ['101.1'], 'ct': '2026-11-17 08:07'}
        return self.rdsr.dec.snapshot()

    def state(self):
        now = time.time()
        cur = self.cur_level()
        thr = self.threshold()
        active = cur is not None and cur >= thr
        it = self.items[self.index] if self.index is not None and self.index < len(self.items) else None
        near = self.index if self.index is not None else self.nearest(self.f)
        lv = [[i, round(x[0], 1)] for i, x in self.levels.items() if now - x[1] < LEVEL_FRESH][:300]
        locked = self.locked_set()
        pa, pb = self.passband()
        s = self.s
        g = self.group or {}
        return {'t': now, 'v': 2, 'f': self.f, 'freq': self.f / 1e6, 'mode': self.mode,
                'bw': int(s['bw'].get(self.mode, rxlib.DEF_BW[self.mode])), 'pb': [pa, pb],
                'g': {'id': g.get('id'), 'name': g.get('name'), 'kind': g.get('kind'), 'n': len(self.items)},
                'i': self.index, 'near': near, 'name': it['n'] if it else '',
                'level': None if cur is None else round(cur, 1), 'floor': None if self.floor is None else round(self.floor, 1),
                'active': active, 'open': (s['sql'] <= 0 and not self.scan) or active, 'scan': self.scan,
                'holding': self.scan and now < self.hold_until, 'sql': s['sql'], 'vol': round(s['vol'], 2),
                'gain': self.gain(), 'gains': self.gains(), 'rates': self.rates(), 'dev': self.dev(), 'devs': self.devs_cache,
                'amp': bool(s.get('amp')), 'step': s['step'].get(self.mode), 'set': {k: s[k] for k in (
                    'agc', 'deemph', 'stereo', 'rds', 'tone', 'pitch', 'zoom', 'rate', 'ppm', 'bias', 'dcblock', 'fft', 'fps', 'avg',
                    'hang', 'wfmin', 'wfmax', 'engine')}, 'rate': self.rate(), 'rds': self.rds_state(),
                'centre': self.centre, 'direct': self.direct,
                # The IQ tee, so the hub can confirm what it asked for actually happened rather than
                # assuming it: the path while HD Radio is being fed, None otherwise.
                'iq': self.iq_path,
                'engine': self.engine, 'enginewhy': self.engine_why, 'enginewant': s.get('engine'),
                'src': ('IQ recording ' + self.src_file['name']) if self.src_file else DEVICES[self.dev()]['name'] + (' (made-up signals)' if FAKE or SIM else ''),
                'lv': lv, 'locked': [i for i, f in enumerate(self.freqs) if f in locked][:300], 'err': self.err, 'msg': self.msg,
                'favseq': self.doc.get('seq'), 'stlock': self.stlock, 'rec': self.rec_state(), 'remote': self.remote_state(),
                'srcfile': ({k: self.src_file[k] for k in ('name', 'centre', 'rate', 'secs')} if self.src_file else None),
                # the names the page used before v2 (the header line). The band's name is only told when the
                # dial is actually inside it: tuning 162.400 by hand with the FM list still chosen used to put
                # "FM broadcast" in the header beside a weather channel.
                'band': g.get('id'), 'blabel': g.get('name') if self.in_band() else '',
                'chl': it['n'] if it else '', 'index': self.index}

    def in_band(self):
        """Is the dial inside the chosen list? Within half a step of one of its channels counts as inside."""
        if not self.freqs:
            return False
        near = min(abs(f - self.f) for f in self.freqs)
        return near <= max(self.s['step'].get(self.mode) or 0, 1000) / 2.0

    def write_state(self):
        p = os.path.join(self.rt, 'listen.json')
        with open(p + '.tmp', 'w') as fh:
            json.dump(self.state(), fh, separators=(',', ':'))
        os.replace(p + '.tmp', p)


    def watchdog(self):
        """The loop below touches self.beat every pass. If it stops, say so and go.

        GNU Radio allocates each block's buffer by attaching a guard segment of shared memory to find a free
        region, detaching it, and attaching the real one twice inside it - and between the detach and the
        attach the region belongs to nobody. This process runs about sixty threads, so now and then another
        one takes the region first: shmat returns EINVAL, the block throws std::bad_alloc in its own thread,
        and starting the flowgraph never finishes. Measured on the kit at roughly 2% of attempts while sixty
        threads were mapping memory, and never when the machine was quiet. Nothing here can fix the race -
        this build of GNU Radio has no other allocator compiled in - but a receiver that stops answering
        while the page goes on showing its last picture is the worst way to meet it. Better to say what
        happened and stop, so the page says the radio stopped and it can be started again.
        """
        while True:
            time.sleep(min(2.0, WEDGED / 4.0))
            late = time.time() - self.beat
            if late > WEDGED:
                sys.stderr.write(
                    "digi-listen: the receiver stopped answering %.0f s ago, most likely while starting a\n"
                    "flowgraph (GNU Radio's buffer allocation can lose a race on a busy process). Stopping so\n"
                    "it can be started again rather than sitting here looking alive.\n" % late)
                sys.stderr.flush()
                os._exit(3)

    def run(self):
        sock_path = os.path.join(self.rt, 'listen.sock')
        try:
            os.unlink(sock_path)
        except OSError:
            pass
        self.beat = time.time()
        threading.Thread(target=self.watchdog, daemon=True).start()
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
        sock.bind(sock_path)
        os.chmod(sock_path, 0o600)
        sock.settimeout(0.05)
        last_write = 0.0
        try:
            while True:
                try:
                    data = sock.recv(262144)
                    try:
                        if not self.command(json.loads(data.decode('utf-8', 'replace'))):
                            break
                        self.err = None if self.err and self.err.startswith('bad command') else self.err
                    except SdrHung:
                        raise                     # the dongle itself: only a power cycle helps
                    except Exception as exc:      # naming six was a list of the mistakes already made
                        self.err = 'bad command: %s' % exc
                except socket.timeout:
                    pass
                if self.rig is not None:
                    while self.rig.q:
                        try:
                            self.command(self.rig.q.popleft())
                        except SdrHung:
                            raise
                        except Exception as exc:
                            self.err = 'remote: %s' % exc
                self.measure()
                if not FAKE and time.time() - self.fresh_at > STALE:
                    raise SdrHung('the SDR stopped sending samples')
                if self.scan:
                    self.step_scan()
                cur = self.cur_level()
                open_ = (self.s['sql'] <= 0 and not self.scan) or (cur is not None and cur >= self.threshold())
                if open_ != self.vol_on:
                    self.flow.set_gate(open_)
                    self.flow.set_rec_gate(open_ or not self.s.get('recskip'))
                    self.vol_on = open_
                self.check_rec()
                if self.audio is not None and self.audio.poll() is not None:
                    now = time.time()
                    self.audio_fails = [t for t in self.audio_fails if now - t < 60] + [now]
                    if len(self.audio_fails) <= 3:            # PipeWire restarted, or a hiccup: sound again
                        self.build_keep()
                        self.vol_on = None
                    else:
                        self.err = 'the sound output (pw-cat) keeps stopping'
                        self.audio = None
                if self.save_at and time.time() > self.save_at:
                    self.save_settings()
                self.beat = time.time()
                if time.time() - last_write > 0.25:
                    self.stlock = self.flow.stereo_check() if self.flow is not None else None
                    self.write_state()
                    last_write = time.time()
        finally:
            self.save_settings()
            if self.rig is not None:
                self.rig.close()
            for kind in ('audio', 'iq'):
                try:
                    self.stop_rec(kind)
                except Exception:
                    pass
            self.close_flow()
            for f in (sock_path, os.path.join(self.rt, 'spectrum.json')):
                try:
                    os.unlink(f)
                except OSError:
                    pass


def mb(n):
    return '%.1f MB' % (n / 1e6) if n < 1e9 else '%.2f GB' % (n / 1e9)


def khz(hz):
    return ('%g kHz' % (hz / 1000.0)) if hz < 1e6 else ('%g MHz' % (hz / 1e6))


def main():
    rt = rtdir()
    with open(os.path.join(rt, 'listen.pid'), 'w') as fh:
        fh.write(str(os.getpid()))
    try:
        rx = Receiver(sys.argv[1:])
    except Exception as exc:
        with open(os.path.join(rt, 'listen.json'), 'w') as fh:
            json.dump({'t': time.time(), 'err': 'the receiver did not start: %s' % exc}, fh)
        raise
    import signal

    def stop(*_):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, stop)
    try:
        rx.run()
    except KeyboardInterrupt:
        pass
    except SdrHung as exc:                        # tell the page, then leave at once (a stuck flowgraph never ends)
        try:
            os.unlink(os.path.join(rt, 'spectrum.json'))
        except OSError:
            pass
        with open(os.path.join(rt, 'listen.json'), 'w') as fh:
            json.dump({'t': time.time(), 'hung': True, 'band': rx.group['id'] if rx.group else None,
                       'err': '%s. Open Listen again: the kit switches the SDR off and on first.' % exc}, fh)
        os._exit(3)
    return 0


if __name__ == '__main__':
    sys.exit(main())
