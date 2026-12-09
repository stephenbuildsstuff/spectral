# SPDX-License-Identifier: GPL-3.0-or-later
"""iqread: read a raw recording back as a remote - the analyser and the named decoders, over a file.

WHY THIS EXISTS. The Remotes screen listens live and reports what it hears, but it keeps only the result: the
sliced bits, the flex spec and the pulse histograms. The pulse sequence itself is gone, so a press cannot be
looked at again - and a press you cannot look at again is a dead end the moment a question comes up that you
did not think to ask at the time.

The obvious fix was rtl_433's own `-S`, which keeps the raw samples of every signal. IT WAS MEASURED FIRST, AND
IT IS NOT USABLE HERE: against a receiver on a busy 433 MHz band it wrote **765 files, 353 MB, in six seconds**
- about 59 MB a second. On this kit, with 8.6 GB free, that fills the card in under three minutes, and the write
load would starve the analyser whose pulse timings the whole classification depends on. (rtl_433's own help
calls -S the mode for generating test files, and it writes nothing at all when reading from a file, so it could
not be tested here either.)

So the samples come from where the operator already puts them: **Listen > Record I/Q**, which writes one
continuous 2-channel 16-bit WAV at about 4 MB a second - fifteen times lighter, deliberate, and already there.
This module reads one of those back:

  * the centre frequency comes out of the file NAME (`baseband_<hz>Hz_<when>.wav`, as digi-listen writes it) and
    the sample rate out of the WAV header, so nothing has to be typed or guessed;
  * the samples are converted to the unsigned 8-bit I/Q rtl_433 reads;
  * **two passes** are run over that file, which a live run cannot afford: the pulse analyser (`-R 0 -A`), whose
    output `subghz` reads exactly as it reads a live press, AND every named decoder, so a press that one of
    rtl_433's 354 decoders knows comes back NAMED - a Security+ or Nice Flor-S remote included. On the air the
    Remotes screen runs analyser-only on purpose; on a file there is time for both.

Nothing is transmitted and no radio is opened: this reads a file that is already on the kit. The samples are
the operator's own recording, and the temporary copy this makes is removed whichever way the read goes.
"""
import os
import re
import shutil
import subprocess
import tempfile
import wave

RTL433 = os.environ.get('DIGI_RTL433', 'rtl_433')
MAX_SECS = 180.0                  # a longer recording is refused rather than tying the kit up
MAX_BYTES = 1500 * 1000 * 1000    # and so is a file bigger than this
TIMEOUT = 300
RE_NAME = re.compile(r'baseband_(\d+)Hz', re.I)
RE_HEX = re.compile(r'\{(\d+)\}\s*([0-9a-fA-F]+)')


class Refused(Exception):
    """The file is not a raw recording this can read, or it is too big. Nothing is written."""


def mhz_of(path):
    """The centre frequency from the file name, as digi-listen wrote it. None when the name does not carry one."""
    m = RE_NAME.search(os.path.basename(str(path or '')))
    return (int(m.group(1)) / 1e6) if m else None


def look(path):
    """What the file is: channels, bits, rate, seconds, and the centre frequency from its name."""
    p = str(path or '')
    if not os.path.isfile(p):
        raise Refused('there is no such recording')
    size = os.path.getsize(p)
    if size > MAX_BYTES:
        raise Refused('that recording is %.1f GB; this reads up to %.1f GB'
                      % (size / 2 ** 30, MAX_BYTES / 2 ** 30))
    try:
        with wave.open(p, 'rb') as w:
            ch, sw, rate, n = w.getnchannels(), w.getsampwidth(), w.getframerate(), w.getnframes()
    except (wave.Error, EOFError, OSError) as exc:
        raise Refused('that is not a WAV recording this can read (%s)' % str(exc)[:50])
    secs = n / float(rate or 1)
    if ch != 2 or sw != 2:
        raise Refused('this needs a raw I/Q recording (2 channels, 16-bit); that one is %d channel%s, %d-bit - '
                      'a sound recording cannot be read as a remote' % (ch, '' if ch == 1 else 's', sw * 8))
    if secs > MAX_SECS:
        raise Refused('that recording is %.0f s; this reads up to %.0f s' % (secs, MAX_SECS))
    return {'path': p, 'name': os.path.basename(p), 'channels': ch, 'bits': sw * 8, 'rate': int(rate),
            'frames': int(n), 'secs': round(secs, 2), 'bytes': size, 'mhz': mhz_of(p)}


def to_cu8(info, out_dir):
    """The recording as the unsigned 8-bit I/Q rtl_433 reads, named the way it wants (frequency and rate)."""
    try:
        import numpy as np
    except ImportError:
        raise Refused('numpy is not on this kit, so the samples cannot be converted')
    mhz = info.get('mhz')
    if mhz is None:
        raise Refused('the file name does not say what frequency it was recorded at, so it cannot be read back '
                      '(the receiver names its own recordings baseband_<hz>Hz_<when>.wav)')
    out = os.path.join(out_dir, 'rec_%gM_%gk.cu8' % (float(mhz), info['rate'] / 1000.0))
    with wave.open(info['path'], 'rb') as w, open(out, 'wb') as fh:
        left = info['frames']
        while left > 0:
            take = min(left, 1 << 20)
            raw = w.readframes(take)
            if not raw:
                break
            a = np.frombuffer(raw, dtype='<i2')
            # 16-bit signed to 8-bit unsigned: the same sample in the form rtl_433 expects. The shift keeps the
            # top 8 bits, which is where an RTL-SDR's own 8 bits were before the receiver widened them.
            b = np.clip((a.astype(np.int32) >> 8) + 128, 0, 255).astype(np.uint8)
            fh.write(b.tobytes())
            left -= take
    return out


def analyser_cmd(path):
    return [RTL433, '-r', path, '-R', '0', '-A', '-Y', 'autolevel', '-Y', 'squelch', '-M', 'level', '-M', 'protocol']


def decoder_cmd(path):
    return [RTL433, '-r', path, '-F', 'json', '-M', 'level']


def run_inside(folder, cmd_for, name, timeout):
    """Run rtl_433 on a file from INSIDE its folder, naming the file bare.

    rtl_433 reads format tags out of the whole path it is given, folders included, and a temporary folder's
    random name sometimes carries one (a lone `i`, `q`, `am`, `fm` or `ook` between underscores): the file is
    then taken for something else and nothing is read out of it, with no error. See txcheck.run_inside, where
    this was found and measured (3 December 2026). The same fault was here: about one recording in three
    hundred would have come back "nothing in it".
    """
    return subprocess.run(cmd_for(name), capture_output=True, text=True, timeout=timeout, cwd=folder)


def read(path, timeout=TIMEOUT):
    """Everything in a recording: one record per package, plus whatever a named decoder claimed.

    Returns {'file': ..., 'records': [...], 'named': [...], 'summary': '...'}. `records` are exactly the shape
    the Remotes screen already shows, so nothing downstream has to learn a new form.
    """
    info = look(path)
    d = tempfile.mkdtemp(prefix='digi-iqread-')
    try:
        cu8 = to_cu8(info, d)
        a = run_inside(d, analyser_cmd, os.path.basename(cu8), timeout)
        text = (a.stdout or '') + '\n' + (a.stderr or '')
        records = []
        try:
            import subghz
            records = subghz.analyse_text(text, info['mhz']) or []
        except Exception as exc:
            info['read_err'] = str(exc)[:70]
        named = []
        try:
            import json as _json
            b = run_inside(d, decoder_cmd, os.path.basename(cu8), timeout)
            for line in (b.stdout or '').splitlines():
                line = line.strip()
                if not line.startswith('{'):
                    continue
                try:
                    j = _json.loads(line)
                except ValueError:
                    continue
                if j.get('model'):
                    named.append({k: v for k, v in j.items()
                                  if k not in ('time', 'mod', 'freq', 'rssi', 'snr', 'noise') and v is not None})
        except (OSError, subprocess.TimeoutExpired):
            pass
        return {'file': info, 'records': records, 'named': dedupe(named), 'summary': words(info, records, named)}
    finally:
        shutil.rmtree(d, ignore_errors=True)


def dedupe(named):
    """One row per distinct decode: a burst is the same frame several times over."""
    out, seen = [], set()
    for n in named:
        key = tuple(sorted((k, str(v)) for k, v in n.items() if k != 'count'))
        if key in seen:
            for o in out:
                if tuple(sorted((k, str(v)) for k, v in o.items() if k != 'count')) == key:
                    o['count'] = o.get('count', 1) + 1
                    break
            continue
        seen.add(key)
        n = dict(n)
        n['count'] = 1
        out.append(n)
    return out


def words(info, records, named):
    """One line for the screen."""
    frames = [r for r in (records or []) if r.get('bits')]
    bits = ', '.join(str(r.get('bits')) for r in frames[:4])
    parts = ['%.2f s at %g MHz' % (info['secs'], info['mhz']) if info.get('mhz') else '%.2f s' % info['secs']]
    parts.append('%d package%s' % (len(records or []), '' if len(records or []) == 1 else 's'))
    if frames:
        parts.append('frames of %s bits' % bits)
    else:
        parts.append('nothing sliced')
    if named:
        parts.append('named: ' + ', '.join(sorted({str(n.get('model')) for n in named})[:3]))
    return ' · '.join(parts)
