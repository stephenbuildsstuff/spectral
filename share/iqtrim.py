# SPDX-License-Identifier: GPL-3.0-or-later
"""iqtrim: where the signal actually is in a recording, and a trimmed copy of it.

The PortaPack's IQ Trim exists because a capture is mostly silence: you hold the record button, press the fob,
and let go, and the interesting part is a fraction of a second in the middle of a file that costs 4 MB a second.
This does the same job for the recordings the Rec tab already writes - both the raw IQ (`baseband_<Hz>Hz_*.wav`,
16-bit I/Q) and the sound recordings, since trimming those is the same operation.

How it measures. The file is read in slices (240 of them, or fewer for a short file), and each slice's RMS is
turned into dB relative to full scale. The file's own noise floor is the 20th percentile of those slices, so a
recording made in a quiet band and one made in a busy one are judged on their own terms. A slice counts as
active when it is `over` dB above that floor. The suggested cut is the first active slice to the last, with
padding either side.

What it does NOT do: it does not look at frequency, so a strong unwanted signal in the same window counts as
activity, and it does not decide anything about the content. It only finds where the energy is.

Nothing is overwritten. `cut` writes a NEW file beside the original and leaves the original alone.
"""
import os
import re
import struct
import wave

SLICES = 240                  # how many points the envelope has (the page draws one character each)
MIN_SLICES = 24
OVER_DB = 6.0                 # dB over the file's own floor that counts as activity
OVER_MIN, OVER_MAX = 3.0, 30.0
PAD_MS = 250                  # kept either side of the active part
PAD_MAX_MS = 2000
MIN_SECS = 0.05               # a cut shorter than this is refused
FULL = 32768.0                # 16-bit full scale
READ_WHOLE = 600 * 1024 * 1024   # above this, each slice is sampled rather than read entire
SAMPLE_FRAMES = 65536            # ...this many frames from the start of each slice
NAME_OK = re.compile(r'[0-9A-Za-z_.-]{5,120}\.wav')
BARS = ' ▁▂▃▄▅▆▇█'      # the envelope as characters, for a text box


class Refused(Exception):
    """The file cannot be read, or the cut will not be made. Nothing is written."""


def _rms_db(buf):
    """dB relative to full scale of a block of 16-bit samples (both channels together, for IQ both legs)."""
    n = len(buf) // 2
    if not n:
        return None
    try:
        import numpy as np
        a = np.frombuffer(buf[:n * 2], dtype='<i2').astype('f8')
        s = float((a * a).sum())
    except ImportError:                       # no numpy: slower, same answer
        vals = struct.unpack('<%dh' % n, buf[:n * 2])
        s = float(sum(v * v for v in vals))
    rms = (s / n) ** 0.5
    if rms <= 0:
        return -140.0
    import math
    return round(20 * math.log10(rms / FULL), 1)


def look(path, over=OVER_DB, pad_ms=PAD_MS, slices=SLICES):
    """The envelope of a recording and the cut it suggests. Reads the file; writes nothing."""
    if not os.path.isfile(path):
        raise Refused('that recording is gone')
    over = max(OVER_MIN, min(OVER_MAX, float(over)))
    pad = max(0, min(PAD_MAX_MS, int(pad_ms))) / 1000.0
    size = os.path.getsize(path)
    try:
        w = wave.open(path, 'rb')
    except Exception as exc:
        raise Refused('it is not a 16-bit WAV this can read (%s)' % str(exc)[:40])
    with w:
        if w.getsampwidth() != 2:
            raise Refused('only 16-bit recordings can be trimmed')
        rate, ch, frames = w.getframerate(), w.getnchannels(), w.getnframes()
        if not rate or not frames:
            raise Refused('that recording is empty')
        secs = frames / float(rate)
        n = max(MIN_SLICES, min(int(slices), frames))
        fps = max(1, frames // n)
        n = max(1, frames // fps)
        sampled = size > READ_WHOLE
        db = []
        for i in range(n):
            w.setpos(i * fps)
            want = min(fps, SAMPLE_FRAMES) if sampled else fps
            db.append(_rms_db(w.readframes(want)))
    vals = [v for v in db if v is not None]
    if not vals:
        raise Refused('nothing could be measured in that recording')
    srt = sorted(vals)
    floor = srt[max(0, int(len(srt) * 0.2) - 1)]
    peak = srt[-1]
    thr = floor + over
    hot = [i for i, v in enumerate(db) if v is not None and v >= thr]
    slice_secs = fps / float(rate)
    if hot:
        t0 = max(0.0, hot[0] * slice_secs - pad)
        t1 = min(secs, (hot[-1] + 1) * slice_secs + pad)
    else:
        t0 = t1 = 0.0
    span = max(1e-9, peak - floor)
    bars = ''.join(BARS[0] if v is None else
                   BARS[max(0, min(len(BARS) - 1, int((v - floor) / span * (len(BARS) - 1) + 0.5)))] for v in db)
    keep = max(0.0, t1 - t0)
    return {'name': os.path.basename(path), 'kind': 'iq' if os.path.basename(path).startswith('baseband_') else 'audio',
            'rate': rate, 'channels': ch, 'secs': round(secs, 2), 'bytes': size, 'slices': n,
            'floor': floor, 'peak': peak, 'over': over, 'pad_ms': int(pad * 1000), 'sampled': sampled,
            'active': len(hot), 'db': db, 'bars': bars, 't0': round(t0, 2), 't1': round(t1, 2),
            'keep_secs': round(keep, 2), 'keep_bytes': int(size * (keep / secs)) if secs else 0,
            'saves_bytes': int(size * (1 - keep / secs)) if secs else 0,
            'all_quiet': not hot}


def out_name(name):
    """A free name for the trimmed copy, beside the original: <stem>_trim.wav, then _trim2, _trim3..."""
    stem = name[:-4] if name.lower().endswith('.wav') else name
    stem = re.sub(r'_trim\d*$', '', stem)
    for i in range(1, 100):
        cand = '%s_trim%s.wav' % (stem, '' if i == 1 else i)
        if len(cand) <= 120 and NAME_OK.fullmatch(cand):
            yield cand


def cut(path, t0, t1, into=None):
    """Write frames t0..t1 of `path` to a new file beside it. The original is never touched."""
    if not os.path.isfile(path):
        raise Refused('that recording is gone')
    t0, t1 = float(t0), float(t1)
    if t1 - t0 < MIN_SECS:
        raise Refused('that is too short to keep (under %g s)' % MIN_SECS)
    d = into or os.path.dirname(path)
    with wave.open(path, 'rb') as w:
        if w.getsampwidth() != 2:
            raise Refused('only 16-bit recordings can be trimmed')
        rate, ch, frames = w.getframerate(), w.getnchannels(), w.getnframes()
        a = max(0, min(frames, int(round(t0 * rate))))
        b = max(a + 1, min(frames, int(round(t1 * rate))))
        need = (b - a) * ch * 2 + 2048
        try:
            st = os.statvfs(d)
            if st.f_bavail * st.f_frsize < need * 1.2:
                raise Refused('not enough space left for the trimmed copy')
        except OSError:
            pass
        name = None
        for cand in out_name(os.path.basename(path)):
            if not os.path.exists(os.path.join(d, cand)):
                name = cand
                break
        if name is None:
            raise Refused('there are already too many trimmed copies of that one')
        tmp = os.path.join(d, name + '.part')
        w.setpos(a)
        left = b - a
        try:
            with wave.open(tmp, 'wb') as o:
                o.setnchannels(ch)
                o.setsampwidth(2)
                o.setframerate(rate)
                while left > 0:
                    chunk = w.readframes(min(left, 1 << 18))
                    if not chunk:
                        break
                    o.writeframes(chunk)
                    left -= min(left, 1 << 18)
        except Exception as exc:
            if os.path.exists(tmp):
                os.unlink(tmp)
            raise Refused('it could not be written: %s' % str(exc)[:50])
    os.replace(tmp, os.path.join(d, name))
    p = os.path.join(d, name)
    return {'name': name, 'bytes': os.path.getsize(p), 'secs': round((b - a) / float(rate), 2),
            'from': os.path.basename(path), 't0': round(a / float(rate), 2), 't1': round(b / float(rate), 2)}
