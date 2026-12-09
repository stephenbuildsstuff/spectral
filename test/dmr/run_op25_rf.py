# SPDX-License-Identifier: GPL-3.0-or-later
"""The real OP25 again, but this time through its DEMODULATOR, with the configuration digi-radio writes.

run_op25.py hands OP25 a file of symbols, which is exact and repeatable but goes round the part that has to
work on the air: the 4-level FSK demodulator, its filter and its symbol timing, set by the values in
digi-radio's dv_config (fsk4, rrc, 4800 symbols/s, 24 kHz IF). Here the generator's signal is turned into
what an SDR would deliver - one million complex samples a second, frequency-modulated, with noise and with
the tuning error a real receiver has - and OP25 is started on dv_config's OWN output, changed in one place:
the radio is a file of those samples (and there is no sound card, so the test listens on the port itself).

What it answers before anybody stands under a real repeater: does the gate still get its link control when
the signal is noisy or off frequency, and how far off is too far. A kit that is 2 parts per million out is
900 Hz out at 450 MHz, so this matters.

    python3 run_op25_rf.py         (needs run_op25.py make to have been run: it reuses its settings files)
"""
import os
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the checkout this test is in
import importlib.machinery
import importlib.util
import json
import os
import select
import socket
import subprocess
import sys
import time

import numpy as np
from scipy import signal

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import run_op25 as R                                                      # noqa: E402

loader = importlib.machinery.SourceFileLoader('digi_radio', (REPO + '/bin/digi-radio'))
spec = importlib.util.spec_from_loader('digi_radio', loader)
DR = importlib.util.module_from_spec(spec)
loader.exec_module(DR)

W = R.WORK
FS = 1000000                                    # what the kit's SDR is run at
MHZ = 453.2125
DEV_PER_UNIT = 12.5e3 * 0.35                    # OP25's own transmit chain: max_dev 12.5 kHz times its DMR adjustment


def baseband(name):
    """The generator's modulating signal for one of run_op25's settings files: floats at 48 kHz."""
    out = '%s/%s.float' % (W, name)
    r = subprocess.run([R.PY, 'dv_tx.py', '-p', 'dmr', '-c', '%s/%s.dat' % (W, name), '-f', W + '/voice1.raw', '-F', W + '/voice2.raw',
                        '-o', out], cwd=R.APPS + '/tx', env=R.env(), capture_output=True, text=True, timeout=300)
    assert r.returncode == 0 and os.path.getsize(out) > 100000, r.stderr[-300:]
    return np.fromfile(out, dtype='<f4')


def iq(x, off_hz, snr_db, seed):
    """48 kHz baseband -> 1 Msps complex, FM, shifted off frequency by off_hz, with noise at snr_db in 12.5 kHz."""
    up = signal.resample_poly(x.astype(np.float64), 125, 6)                # 48 k -> 1 M
    inst = DEV_PER_UNIT * up + off_hz                                       # instantaneous frequency, Hz
    ph = 2 * np.pi * np.cumsum(inst) / FS
    s = np.exp(1j * ph)
    rng = np.random.default_rng(seed)
    # noise power for the wanted SNR measured in the channel's 12.5 kHz: the full 1 MHz carries 80 times that
    npow = (10 ** (-snr_db / 10.0)) * (FS / 12500.0)
    s = s + np.sqrt(npow / 2) * (rng.standard_normal(len(s)) + 1j * rng.standard_normal(len(s)))
    return (0.25 * s).astype(np.complex64)                                  # well inside an SDR's range


def run(name, cfile, secs):
    state = '%s/rf.state.json' % W
    cfg = DR.dv_config(MHZ, 'bench ' + name)
    asis = json.dumps(cfg, sort_keys=True)
    cfg['devices'][0]['args'] = 'file=%s,rate=%d,freq=%d,repeat=false,throttle=true' % (cfile, FS, int(MHZ * 1e6))
    del cfg['audio']                                                        # no sound card on the bench
    path = '%s/rf.json' % W
    json.dump(cfg, open(path, 'w'), indent=1)
    if os.path.exists(state):
        os.unlink(state)
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.bind(('127.0.0.1', DR.DV_AUDIO))
    s.setblocking(False)
    e = R.env()
    e['PYTHONPATH'] = R.DV + (':' + e['PYTHONPATH'] if e.get('PYTHONPATH') else '')
    e['DIGI_DV_STATE'] = state
    log = open('%s/rf.log' % W, 'w')
    p = subprocess.Popen([R.PY, 'multi_rx.py', '-c', path, '-v', '1'], cwd=R.APPS, env=e, stdout=log, stderr=subprocess.STDOUT,
                         stdin=subprocess.DEVNULL)
    pcm, seen, t0 = [], [], time.time()
    while time.time() - t0 < secs:
        r, _, _ = select.select([s], [], [], 0.05)
        if r:
            try:
                while True:
                    d = s.recv(4096)
                    if len(d) > 2:
                        pcm.append(d)
            except BlockingIOError:
                pass
        try:
            st = json.load(open(state))
            now = tuple((x['state'], x['tg']) for x in st['rx'][0]['slots']) + (st['rx'][0]['cc'], st['errors'])
            if not seen or seen[-1] != now:
                seen.append(now)
        except (OSError, ValueError, KeyError, IndexError):
            pass
    p.terminate()
    try:
        p.wait(8)
    except subprocess.TimeoutExpired:
        p.kill()
    s.close()
    log.close()
    hz = R.pitch(b''.join(pcm))
    return {'packets': len(pcm), 'hz': hz, 'seen': seen, 'log': open(log.name, errors='replace').read(), 'asis': asis}


def main():
    ok, n = True, 0

    def check(what, cond, info=''):
        nonlocal ok, n
        n += 1
        ok = ok and bool(cond)
        print(('ok   ' if cond else 'FAIL ') + what + (' | ' + str(info) if info != '' else ''))

    def who(hz):
        return 'nobody' if hz is None else 'slot 1' if 100 <= hz <= 135 else 'slot 2' if 180 <= hz <= 230 else '? (%s Hz)' % hz

    x = {c: baseband(c) for c in ('clear_enc', 'both_enc')}
    print('baseband: %d samples each at 48 kHz (%.1f s); peak %.2f' % (len(x['clear_enc']), len(x['clear_enc']) / 48000.0,
                                                                     float(np.abs(x['clear_enc']).max())))
    cfile = W + '/rf.cfile'
    table = []
    # (which signal, how far off frequency in Hz, signal-to-noise in dB in the channel)
    for name, off, snr in (('clear_enc', 0, 30), ('clear_enc', 300, 20), ('clear_enc', -300, 20), ('clear_enc', 600, 20),
                           ('clear_enc', -900, 20), ('clear_enc', 1500, 20), ('clear_enc', 0, 12), ('clear_enc', 0, 8),
                           ('clear_enc', 4000, 20), ('clear_enc', 8000, 20), ('clear_enc', 0, 3),
                           ('both_enc', 0, 30), ('both_enc', 600, 15)):
        iq(x[name], off, snr, seed=abs(off) + snr).tofile(cfile)
        r = run(name, cfile, secs=len(x[name]) / 48000.0 + 5.0)
        states = sorted({s[0] for s in r['seen']} | {s[1] for s in r['seen']})
        r.update(name=name, off=off, snr=snr, heard=who(r['hz']))
        table.append(r)
        print('--- %-9s %+5d Hz off, %2d dB: %4d audio packets, heard %-8s slots seen: %s' % (
            name, off, snr, r['packets'], r['heard'], [s for s in states if s[0] != 'idle']))
    os.unlink(cfile)
    by = {(r['name'], r['off'], r['snr']): r for r in table}

    def good(r):
        return r['heard'] == 'slot 1' and r['packets'] > 400 and ('clear', 9001) in [s[0] for s in r['seen']] \
            and ('encrypted', 9002) in [s[1] for s in r['seen']]

    r = by[('clear_enc', 0, 30)]
    check('through the demodulator, on frequency and clean: slot 1 (clear) is heard, slot 2 (encrypted) is labelled and not',
          good(r), (r['heard'], r['packets']))
    check('...and the configuration OP25 was started on is digi-radio-s own, with only the radio swapped and the sound card left out',
          '"module": "tk_digidmr.py"' in r['asis'] and '"demod_type": "fsk4"' in r['asis'] and '"args": "rtl"' in r['asis'])
    for off in (300, -300):
        r = by[('clear_enc', off, 20)]
        check('%+d Hz off frequency at 20 dB: the same' % off, good(r), (r['heard'], r['packets']))
    r = by[('clear_enc', 600, 20)]
    check('+600 Hz off (1.3 parts per million at 450 MHz): the same', good(r), (r['heard'], r['packets']))
    # How far it goes, measured rather than promised (3 December 2026, the bench's OP25 at the kit's commit):
    # it still decodes 4 kHz off frequency and at 8 dB; it has stopped by 8 kHz off, and by 3 dB.
    for key, label in ((('clear_enc', -900, 20), '-900 Hz off (2 parts per million at 450 MHz)'), (('clear_enc', 1500, 20), '+1500 Hz off'),
                       (('clear_enc', 4000, 20), '+4000 Hz off'), (('clear_enc', 0, 12), 'on frequency at 12 dB'),
                       (('clear_enc', 0, 8), 'on frequency at 8 dB')):
        r = by[key]
        check('%s: still the same' % label, good(r), (r['heard'], r['packets']))
    for key, label in ((('clear_enc', 8000, 20), '8 kHz off frequency'), (('clear_enc', 0, 3), 'buried in noise (3 dB)')):
        r = by[key]
        check('%s: too far - and what happens then is NOTHING: no link control, so no slot opens and no sound comes out' % label,
              r['packets'] == 0 and not any(s[0][0] == 'clear' or s[1][0] == 'clear' for s in r['seen']), (r['packets'], r['seen'][-1:]))
    # whatever the signal quality, the one thing that must hold everywhere: the encrypted slot is never the one heard
    check('in EVERY run, whatever the noise or the tuning error, slot 2 (encrypted) was never what was heard',
          all(r['heard'] in ('slot 1', 'nobody') for r in table if r['name'] == 'clear_enc'), [(r['off'], r['snr'], r['heard']) for r in table])
    for key in (('both_enc', 0, 30), ('both_enc', 600, 15)):
        r = by[key]
        check('both slots encrypted, %+d Hz off at %d dB: not one audio packet' % (key[1], key[2]), r['packets'] == 0, r['packets'])
    check('no run raised an error inside the adapter', all('digidmr:' not in r['log'] and 'Traceback' not in r['log'] for r in table),
          [(r['off'], r['snr']) for r in table if 'digidmr:' in r['log'] or 'Traceback' in r['log']])
    check('no run left the gate with an error counted', all(s[3] == 0 for r in table for s in r['seen']))
    print('\n%d checks, %s' % (n, 'ALL PASS' if ok else 'SOMETHING FAILED'))
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
