# SPDX-License-Identifier: GPL-3.0-or-later
"""txcheck: decode a frame we are about to transmit, with a receiver that knows nothing about us.

Everything on the transmit side has so far been checked against itself - the published symbol string for
TouchTunes, the timings measured back out of our own samples. That proves the encoder matches the source, not
that a RECEIVER will read it. This closes that loop with the strongest tool on the kit: `rtl_433`, which reads
samples from a FILE (`-r`), so nothing touches the radio and this works while the receiver is listening.

The samples that would go on the air are written to a temporary file in rtl_433's own naming convention, and
rtl_433 is run over them twice:

  1. **the pulse analyzer** (`-R 0 -A`), with every decoder switched off, so it reports the timing distribution,
     the modulation it guesses and the sliced bits - which `subghz` then reads exactly as it reads a real remote;
  2. **every decoder** (354 of them), in case one of them NAMES the protocol.

The frame then either reads back as the bits we built or it does not, and the screen says which. A frame that
cannot be read back is a frame that will not work when there is finally a radio to send it with - and finding
that out before transmitting is the point.

Nothing is transmitted here, nothing is kept: the temporary file is removed whichever way the check goes.
"""
import os
import re
import shutil
import subprocess
import tempfile

RATE = 1000000
MAX_SAMPLES = 30000000          # 60 MB as cu8: a generous ceiling on a frame to check
TIMEOUT = 90
RTL433 = os.environ.get('DIGI_RTL433', 'rtl_433')
RE_HEX = re.compile(r'\{(\d+)\}\s*([0-9a-fA-F]+)')


class Refused(Exception):
    """The check cannot be run, or the samples are not something to check. Nothing is written."""


def have_rtl433():
    return shutil.which(RTL433) is not None


def bits_to_hex(bits):
    """rtl_433 prints a sliced frame as {n}hex, the last nibble padded with zeros. Same form, for comparing."""
    b = ''.join(c for c in str(bits or '') if c in '01')
    if not b:
        return ''
    pad = b + '0' * ((-len(b)) % 4)
    return ''.join('%x' % int(pad[i:i + 4], 2) for i in range(0, len(pad), 4))


def iq_to_cu8(samples):
    """Complex samples (-1..1) as the unsigned 8-bit I/Q an RTL-SDR produces, which is rtl_433's native form."""
    try:
        import numpy as np
    except ImportError:
        raise Refused('numpy is not on this kit, so the samples cannot be written out')
    a = np.asarray(samples)
    if a.size > MAX_SAMPLES:
        raise Refused('that is too long to check (%d samples)' % a.size)
    if not a.size:
        raise Refused('there are no samples to check')
    out = np.empty(a.size * 2, dtype=np.uint8)
    out[0::2] = np.clip(np.real(a) * 127.0 + 128.0, 0, 255).astype(np.uint8)
    out[1::2] = np.clip(np.imag(a) * 127.0 + 128.0, 0, 255).astype(np.uint8)
    return out


def _name(mhz, rate):
    """rtl_433 takes the centre frequency and sample rate from the file name."""
    return 'frame_%gM_%gk.cu8' % (float(mhz), float(rate) / 1000.0)


def analyser_cmd(path):
    return [RTL433, '-r', path, '-R', '0', '-A', '-Y', 'autolevel', '-M', 'level']


def decoder_cmd(path):
    return [RTL433, '-r', path, '-F', 'json', '-M', 'level']


def run_inside(folder, cmd_for, name, timeout):
    """Run rtl_433 on a file FROM INSIDE its folder, naming the file bare - never by its whole path.

    rtl_433 reads the frequency, the sample rate and the sample format out of the file name - and it reads
    them out of the WHOLE path it is given, folders included. A temporary folder has a random name, and about
    one such name in three hundred contains a lone `i`, `q`, `am`, `fm` or `ook` between underscores
    (`digi-txcheck-6lkqgl_i`). rtl_433 then takes a file of complex samples for one channel of something else
    and reads NOTHING out of a perfectly good frame: no error, exit status 0, no packages. On the screen that
    was "rtl_433 read nothing" about one check in three hundred, for no reason anybody could have found by
    looking at the frame.

    Found 3 December 2026 because one test in a set failed about one run in twelve, a different check each
    time, and was not waved through as flaky; then proved by naming folders that way on purpose (all five
    tags read nothing by path, and all read correctly from inside). Given the bare name, the only tags
    rtl_433 can see are the ones this module wrote into it.
    """
    return subprocess.run(cmd_for(name), capture_output=True, text=True, timeout=timeout, cwd=folder)


def check(samples, mhz, rate=RATE, bits=None, timeout=TIMEOUT, expect=None):
    """Write the samples to a temporary file and ask rtl_433 what they say.

    `bits` (optional) is what we believe the frame carries; when given, the result says whether rtl_433 read the
    same thing back.

    `expect` (optional) is for a frame that no analyser can slice because it is not simple on/off bits - a
    rolling-code remote, say. Give the fields one of rtl_433's NAMED decoders should report
    ({'model': 'Secplus-v1', 'fixed': '12345681', 'rolling': '1000'}) and the result carries `named_match`:
    true only when some row it printed has every one of them. That is the real check for anything whose
    identity is transformed on the way out, where a hex frame would say nothing.
    """
    if not have_rtl433():
        raise Refused('rtl_433 is not on this kit, so a frame cannot be checked')
    data = iq_to_cu8(samples)
    d = tempfile.mkdtemp(prefix='digi-txcheck-')
    path = os.path.join(d, _name(mhz, rate))
    try:
        data.tofile(path)
        out = {'mhz': float(mhz), 'rate': int(rate), 'secs': round(len(data) / 2.0 / float(rate), 3),
               'bytes': os.path.getsize(path)}
        try:
            a = run_inside(d, analyser_cmd, os.path.basename(path), timeout)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise Refused('rtl_433 did not run: %s' % str(exc)[:60])
        text = (a.stdout or '') + '\n' + (a.stderr or '')
        out['codes'] = [{'bits': int(n), 'hex': h.lower()} for n, h in RE_HEX.findall(a.stdout or '')]
        m = re.search(r'Use a flex decoder with -X\s+\'([^\']+)\'', text)
        out['flex'] = m.group(1) if m else ''
        m = re.search(r'Guessing modulation:\s*(.+)', text)
        out['modulation'] = m.group(1).strip() if m else ''
        out['packages'] = len(re.findall(r'^Detected (?:OOK|FSK) package', text, re.M))
        try:
            # The same reading the Remotes screen gives a real remote. analyse_text returns one record per
            # package it found, best first; the first is the one worth quoting.
            import subghz
            recs = subghz.analyse_text(text, float(mhz)) or []
            rec = next((x for x in recs if x.get('bits')), recs[0] if recs else None)
            out['read'] = subghz.summary(rec) if rec else None
            out['code'] = (rec or {}).get('code_hex') or ''
            # subghz puts the family's NAME in 'family' and its key in 'family_key'. This read it as a dict and
            # crashed the whole reading - silently, into read_err - the first time a checked frame resembled a
            # family at all (found 1 Dec 2026 building families.py, whose frames do). Both forms are accepted.
            fam = (rec or {}).get('family')
            if isinstance(fam, dict):
                out['family'] = fam.get('name') or fam.get('key') or ''
            else:
                out['family'] = str(fam or '') or str((rec or {}).get('family_key') or '')
        except Exception as exc:
            out['read'], out['family'], out['code'] = None, '', ''
            out['read_err'] = str(exc)[:70]
        try:
            b = run_inside(d, decoder_cmd, os.path.basename(path), timeout)
            named = []
            import json as _json
            for line in (b.stdout or '').splitlines():
                line = line.strip()
                if not line.startswith('{'):
                    continue
                try:
                    j = _json.loads(line)
                except ValueError:
                    continue
                if j.get('model'):
                    # A rolling-code decoder's useful fields are its identity and its counter, not a hex
                    # frame - without these a Security+ reading says only that something was named.
                    # Widened twice now, and for the same reason each time: a field a decoder reports
                    # that is not in this list cannot be checked, and the check then passes for the wrong
                    # reason or fails for no reason. Job 401 added the Security+ fields; job 413 adds
                    # KeeLoq's, where `encrypted` - the hopping code - is the field most worth proving.
                    named.append({k: j[k] for k in ('model', 'id', 'code', 'data', 'channel', 'fixed',
                                                    'rolling', 'counter', 'button_id', 'remote_id',
                                                    'switch_id', 'serial', 'unit', 'button',
                                                    'encrypted', 'learn', 'battery_ok', 'repeat')
                                  if k in j and j[k] is not None})
            out['named'] = named[:6]
        except (OSError, subprocess.TimeoutExpired):
            out['named'] = []
        if expect:
            want_n = {k: str(v) for k, v in dict(expect).items()}
            hits = [n for n in out['named']
                    if all(str(n.get(k, '')) == v for k, v in want_n.items())]
            out['expect'] = want_n
            out['named_match'] = bool(hits)
            out['named_hits'] = len(hits)
        if bits:
            want = bits_to_hex(bits)
            n = len(''.join(c for c in str(bits) if c in '01'))
            out['want'] = {'bits': n, 'hex': want}
            out['match'] = any(c['hex'] == want and c['bits'] == n for c in out['codes'])
        return out
    finally:
        shutil.rmtree(d, ignore_errors=True)


def words(r):
    """The result in a line or two, for the screen."""
    if not r:
        return 'nothing came back'
    bits = ', '.join('%d bits %s' % (c['bits'], c['hex']) for c in (r.get('codes') or [])[:3])
    parts = []
    if r.get('named_match') is True:
        e = r.get('expect') or {}
        said = ', '.join('%s %s' % (k, e[k]) for k in sorted(e) if k != 'model')
        parts.append("%s's own decoder read it back exactly%s"
                     % (e.get('model', 'rtl_433'), (': ' + said) if said else ''))
    elif r.get('named_match') is False:
        e = r.get('expect') or {}
        parts.append('NOT read back as built: no %s row said %s'
                     % (e.get('model', 'named'),
                        ', '.join('%s %s' % (k, e[k]) for k in sorted(e) if k != 'model')))
    if r.get('match') is True:
        parts.append('rtl_433 read it back exactly: %d bits, %s' % (r['want']['bits'], r['want']['hex']))
    elif r.get('match') is False:
        parts.append('rtl_433 did NOT read back what we built (wanted %d bits %s, got %s)'
                     % (r['want']['bits'], r['want']['hex'], bits or 'nothing'))
    elif bits:
        parts.append('rtl_433 read: ' + bits)
    elif not r.get('named_match'):
        # A named decoder answering is the whole point for a frame whose identity is transformed, so the
        # analyser having nothing to slice is not worth reporting as a failure there.
        parts.append('rtl_433 found no frame in it')
    if r.get('modulation') and not r.get('named_match'):
        parts.append('it guessed ' + r['modulation'])
    if r.get('family'):
        parts.append('it looks like ' + r['family'])
    if r.get('named') and not r.get('named_match'):
        parts.append('a decoder named it: ' + ', '.join(str(n.get('model')) for n in r['named']))
    return '. '.join(parts) + '.'
