# SPDX-License-Identifier: GPL-3.0-or-later
"""The real OP25, run against the adapter: does what the gate decides actually decide what is HEARD?

Everything else under test/dmr drives the gate and the adapter with stand-ins. This starts OP25's own
multi_rx.py - the build in the rig, at the kit's commit - loads tk_digidmr into it the way the kit does, and
plays it a DMR signal made by OP25's own generator (dv_tx.py -p dmr): symbols in a file, nothing on the air.
It then listens to what OP25 sends out. The two timeslots carry two different voices - a low one (about
118 Hz) on slot 1 and a high one (about 205 Hz) on slot 2 - so the PITCH of what comes out says whose
speech it is. A slot whose call says it is encrypted must not be heard at all; a clear one must be.

Two things about OP25 that this found out and that the adapter's notes record: with a module loaded it sends
both timeslots' sound to ONE port, and it ignores the link control embedded in speech until it has seen a
data burst on that slot to learn the colour code from. The generator sends no data bursts on a talking
slot, so the colour code here is 0 - the one value OP25 accepts without having learned it.

One run, for contrast, loads no gate at all (OP25's stock module), to show what OP25 does left to itself
with a call that says it is encrypted - which is the reason the gate exists.

    python3 run_op25.py            all cases; exits 1 if any expectation is not met
    python3 run_op25.py make       (re)generate the symbol files first

On the bench it needs an OP25 build: set RIG to its folder (test/README.md says what it holds). On the kit, job 424 runs this same
file against the kit's own OP25 (OP25_APPS, PY, DIGI_DV and DV_WORK say where things are; DV_SLOW stretches
the time limits for a slower machine).
"""
import os
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the checkout this test is in
import json
import os
import select
import socket
import subprocess
import sys
import time

RIG = os.environ.get('RIG', '')
if not RIG and not os.environ.get('OP25_APPS'):
    sys.exit('set RIG to an OP25 build (or OP25_APPS, PY, DIGI_DV and DV_WORK one by one): see test/README.md')
APPS = os.environ.get('OP25_APPS', RIG + '/src/op25/gr-op25_repeater/apps')
PY = os.environ.get('PY', '/usr/bin/python3.12')
DV = os.environ.get('DIGI_DV', (REPO + '/share/dv'))
WORK = os.environ.get('DV_WORK', RIG + '/work')
PORT = 23556                                   # NOT the port the kit's player listens on: this is heard by nobody
SLOW = float(os.environ.get('DV_SLOW', '1'))
SRC1, SRC2 = 7654321, 7654322                  # the calling radios' addresses the generator is given: never to be seen


def env():
    e = dict(os.environ)
    if os.path.isdir(RIG + '/prefix'):
        e['PYTHONPATH'] = RIG + '/prefix/lib/python3.12/site-packages'
        e['LD_LIBRARY_PATH'] = RIG + '/prefix/lib/x86_64-linux-gnu'
    return e


def voices(secs=12):
    """Something speech-like for each slot: a buzz with moving formants, low on slot 1 and high on slot 2."""
    import numpy as np
    fs = 8000
    t = np.arange(fs * secs) / fs
    for n, f0 in ((1, 118), (2, 205)):
        rng = np.random.default_rng(n)
        pitch_ = f0 * (1 + 0.08 * np.sin(2 * np.pi * 0.7 * t))
        ph = 2 * np.pi * np.cumsum(pitch_) / fs
        x = sum(np.sin(k * ph) / k for k in range(1, 18))
        x = x * (0.55 + 0.45 * np.sin(2 * np.pi * 2.3 * t + n)) + 0.02 * rng.standard_normal(len(t))
        (x / np.abs(x).max() * 12000).astype('<i2').tofile('%s/voice%d.raw' % (WORK, n))


def make(name, so1, so2, secs=12):
    """A DMR base-station signal, both slots talking: service options so1 and so2, groups 9001 and 9002."""
    base = [ln for ln in open(APPS + '/tx/dmr-cfg.dat').read().splitlines()
            if ln.split('=')[0] not in ('so1', 'so2', 'ga1', 'ga2', 'sa1', 'sa2', 'cc1', 'cc2')]
    base += ['cc1=0', 'cc2=0', 'so1=%d' % so1, 'so2=%d' % so2, 'ga1=9001', 'ga2=9002', 'sa1=%d' % SRC1, 'sa2=%d' % SRC2]
    open('%s/%s.dat' % (WORK, name), 'w').write('\n'.join(base) + '\n')
    if not os.path.exists(WORK + '/voice2.raw'):
        voices()
    r = subprocess.run([PY, 'dv_tx.py', '-p', 'dmr', '-c', '%s/%s.dat' % (WORK, name), '-f', WORK + '/voice1.raw',
                        '-F', WORK + '/voice2.raw', '-k', '%s/%s.sym' % (WORK, name), '-o', '/dev/null'],
                       cwd=APPS + '/tx', env=env(), capture_output=True, text=True, timeout=300 * SLOW)
    n = os.path.getsize('%s/%s.sym' % (WORK, name)) if os.path.exists('%s/%s.sym' % (WORK, name)) else 0
    # The generator stops half a frame early or not, run to run. Cut every file to a whole number of
    # superframes for both slots (12 bursts, 1728 symbols), so that two files joined end to end keep their
    # timeslots and their place in the superframe across the join.
    n -= n % 1728
    os.truncate('%s/%s.sym' % (WORK, name), n)
    print('made %-12s so1=0x%02X so2=0x%02X  %d symbols (%.1f s)%s' % (name, so1, so2, n, n / 4800.0,
                                                                     '' if r.returncode == 0 else '  FAILED: ' + r.stderr[-200:]))
    return n > 0


def pitch(raw):
    """The pitch, in Hz, of what was heard: the strongest repeat between 60 and 400 Hz, taken a quarter of a
    second at a time and the middle value kept. 8 kHz, 16-bit, as OP25 sends it."""
    import numpy as np
    x = np.frombuffer(raw[:len(raw) // 2 * 2], dtype='<i2').astype(float)
    got = []
    for i in range(0, len(x) - 2000, 2000):
        w = x[i:i + 2000] - x[i:i + 2000].mean()
        if np.abs(w).max() < 200:
            continue
        ac = np.correlate(w, w, 'full')[len(w) - 1:]
        lo, hi = 8000 // 400, 8000 // 60
        k = lo + int(np.argmax(ac[lo:hi]))
        if ac[k] > 0.3 * ac[0]:
            got.append(8000.0 / k)
    return round(float(np.median(got)), 1) if got else None


def stamp(line):
    """Seconds since midnight from one of OP25's log lines ('12/03/26 05:00:54.829719 [0] ...'), or None."""
    try:
        h, m, sec = line.split()[1].split(':')
        return int(h) * 3600 + int(m) * 60 + float(sec)
    except (IndexError, ValueError):
        return None


def run(name, gate=True, secs=30, verbosity=1):
    """Play one symbol file through OP25. Returns audio packets per port, the states seen, and the log."""
    state = '%s/%s.state.json' % (WORK, name)
    cfg = {'channels': [{'name': 'loop ' + name, 'device': 'sym0', 'demod_type': 'fsk4', 'filter_type': 'rrc',
                         'excess_bw': 0.2, 'if_rate': 24000, 'symbol_rate': 4800, 'plot': '', 'enable_analog': 'off',
                         'destination': 'udp://127.0.0.1:%d' % PORT, 'frequency': 453212500, 'crypt_behavior': 2,
                         'raw_input': '%s/%s.sym' % (WORK, name)}],
           'devices': [{'args': 'symbols', 'name': 'sym0', 'rate': 24000, 'frequency': 453212500, 'offset': 0, 'ppm': 0.0}]}
    if gate:
        cfg['trunking'] = {'module': 'tk_digidmr.py', 'chans': []}
    path = '%s/%s.%s.json' % (WORK, name, 'gate' if gate else 'stock')
    json.dump(cfg, open(path, 'w'), indent=1)
    for f in (state,):
        if os.path.exists(f):
            os.unlink(f)
    socks = {}
    for off in (0, 1, 2):
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.bind(('127.0.0.1', PORT + off))
        s.setblocking(False)
        socks[s] = off
    e = env()
    e['PYTHONPATH'] = DV + (':' + e['PYTHONPATH'] if e.get('PYTHONPATH') else '')
    e['DIGI_DV_STATE'] = state
    log = open('%s/%s.%s.log' % (WORK, name, 'gate' if gate else 'stock'), 'w')
    p = subprocess.Popen([PY, 'multi_rx.py', '-c', path, '-v', str(verbosity)], cwd=APPS, env=e, stdout=log, stderr=subprocess.STDOUT,
                         stdin=subprocess.DEVNULL)
    audio, flags, first, last, seen, text = {0: 0, 1: 0, 2: 0}, {0: 0, 1: 0, 2: 0}, {}, {}, [], ''
    pcm, when = {0: [], 1: [], 2: []}, []
    t0 = time.time()
    while time.time() - t0 < secs * SLOW:
        r, _, _ = select.select(list(socks), [], [], 0.05)
        for s in r:
            try:
                while True:
                    d = s.recv(4096)
                    off = socks[s]
                    if len(d) > 2:
                        audio[off] += 1
                        pcm[off].append(d)
                        when.append(round(time.time() - t0, 3))
                        first.setdefault(off, round(time.time() - t0, 2))
                        last[off] = round(time.time() - t0, 2)
                    else:
                        flags[off] += 1
            except BlockingIOError:
                pass
        try:
            raw = open(state, encoding='utf-8').read()
            text += raw
            st = json.loads(raw)
            now = tuple((x['state'], x['tg']) for x in st['rx'][0]['slots']) + (st['rx'][0]['mask'], st['rx'][0]['sent'])
            if not seen or seen[-1][1] != now:
                seen.append((round(time.time() - t0, 2), now))
        except (OSError, ValueError, KeyError, IndexError):
            pass
        if p.poll() is not None and time.time() - t0 > 1:
            break
    if p.poll() is None:
        p.terminate()
        try:
            p.wait(5)
        except subprocess.TimeoutExpired:
            p.kill()
    for s in socks:
        s.close()
    log.close()
    return {'audio': audio, 'flags': flags, 'first': first, 'last': last, 'seen': seen, 'rc': p.returncode,
            'pitch': {k: pitch(b''.join(v)) for k, v in pcm.items() if v},
            'chunks': [(when[i], pitch(b''.join(pcm[0][i:i + 15]))) for i in range(0, len(pcm[0]) - 14, 5)],
            'secs': round(time.time() - t0, 1), 'text': text,
            'log': open(log.name, errors='replace').read()}


def main():
    cases = [('clear_enc', 0x00, 0x40), ('enc_clear', 0x40, 0x00), ('both_clear', 0x00, 0x20), ('both_enc', 0x40, 0xC0)]
    if 'make' in sys.argv[1:] or not all(os.path.exists('%s/%s.sym' % (WORK, c[0])) for c in cases):
        for name, so1, so2 in cases:
            make(name, so1, so2)
    ok, n = True, 0
    import hashlib
    print('OP25 at %s; python %s' % (APPS, PY))
    for f in ('dmrgate.py', 'tk_digidmr.py'):
        print('under test: %s/%s sha256 %s' % (DV, f, hashlib.sha256(open(os.path.join(DV, f), 'rb').read()).hexdigest()[:12]))

    def check(what, cond, info=''):
        nonlocal ok, n
        n += 1
        ok = ok and bool(cond)
        print(('ok   ' if cond else 'FAIL ') + what + (' | ' + str(info) if info != '' else ''))

    results = {}
    LOW, HIGH = (100, 135), (180, 230)                 # where voice 1 and voice 2 land once OP25 has decoded them

    def who(hz):
        return 'nobody' if hz is None else 'slot 1' if LOW[0] <= hz <= LOW[1] else 'slot 2' if HIGH[0] <= hz <= HIGH[1] else '?'

    for name, so1, so2 in cases:
        r = results[name] = run(name)
        a = r['audio']
        r['heard'] = who(r['pitch'].get(0))
        print('--- %s (slot 1 options 0x%02X, slot 2 options 0x%02X): audio packets on ports +0/+1/+2 = %d/%d/%d, '
              'pitch %s Hz = %s, %0.1f s, rc %s' % (name, so1, so2, a[0], a[1], a[2], r['pitch'].get(0), r['heard'],
                                                   r['secs'], r['rc']))
        for t, st in r['seen']:
            print('      %5.2f s  slot1 %-22s slot2 %-22s gate allows %d, OP25 told %s' % (t, st[0], st[1], st[2], st[3]))
    one_slot = 12 * 50                                 # packets in 12 s of ONE timeslot: 20 ms each
    for name, want, why in (('clear_enc', 'slot 1', 'slot 1 clear, slot 2 encrypted'),
                            ('enc_clear', 'slot 2', 'slot 1 encrypted, slot 2 clear'),
                            ('both_clear', 'slot 1', 'both clear: one at a time, and slot 1 was first')):
        r = results[name]
        check('%-10s %s -> what is heard is %s, by its pitch' % (name, why, want), r['heard'] == want,
              '%s Hz' % r['pitch'].get(0))
        check('%-10s ...about one timeslot-s worth of sound, not two cut together' % name,
              0.8 * one_slot < r['audio'][0] <= 1.02 * one_slot, r['audio'][0])
    r = results['both_enc']
    check('both_enc   both slots say they are encrypted -> NOTHING is heard: not one audio packet on any port',
          sum(r['audio'].values()) == 0, r['audio'])
    for name in results:
        r = results[name]
        check('%-10s sound only ever comes out of the one port' % name, r['audio'][1] == 0 and r['audio'][2] == 0, r['audio'])
        check('%-10s OP25 ran to the end of the file and exited cleanly' % name, r['rc'] == 0 and r['secs'] < 25 * SLOW, (r['rc'], r['secs']))
        check('%-10s the adapter loaded into OP25' % name, 'Enabled trunking module: tk_digidmr.py' in r['log'], r['log'][-300:])
        check('%-10s no error was raised inside it' % name, 'digidmr:' not in r['log'] and 'Traceback' not in r['log'],
              [ln for ln in r['log'].splitlines() if 'digidmr' in ln or 'Traceback' in ln][:3])
        check('%-10s neither calling radio-s address is anywhere in the state it wrote' % name,
              str(SRC1) not in r['text'] and str(SRC2) not in r['text'] and '%x' % SRC1 not in r['text'].lower(), '')
        check('%-10s OP25 was never told to voice both slots at once' % name, all(st[3] in (0, 1, 2) for _, st in r['seen']),
              sorted({st[3] for _, st in r['seen']}))
    r = results['clear_enc']
    check('the state file names the groups and says which is which',
          any(st[0] == ('clear', 9001) and st[1] == ('encrypted', 9002) for _, st in r['seen']), r['seen'][:4])
    check('...and starts with both slots closed, before OP25 has framed anything',
          bool(r['seen']) and r['seen'][0][1][2] == 0 and r['seen'][0][1][3] == 0, r['seen'][:1])
    r = results['both_clear']
    check('a RESERVED bit set in the options (0x20, as Motorola sends) is still a clear call',
          any(st[1] == ('clear', 9002) for _, st in r['seen']), r['seen'][:4])
    r = results['both_enc']
    check('emergency and privacy together (0xC0) is still encrypted',
          any(st[1] == ('encrypted', 9002) for _, st in r['seen']), r['seen'][:4])

    # A call that changes under the gate with NOTHING to announce it: no terminator, no new header. The first
    # file (slot 1 clear, slot 2 encrypted) runs straight into the second (the other way round), cut so the
    # timeslots and the superframe carry on unbroken. This is the worst case the gate has - the end of one call
    # and the start of the next BOTH missed - and what is measured is how much of slot 1's voice still gets out
    # after its link control starts saying "encrypted". OP25 is run with its own debug lines on, because they
    # are stamped to the microsecond: when it was told to close the slot, and when it actually stopped voicing.
    with open('%s/switch.sym' % WORK, 'wb') as f:
        f.write(open('%s/clear_enc.sym' % WORK, 'rb').read() + open('%s/enc_clear.sym' % WORK, 'rb').read())
    r = run('switch', secs=40, verbosity=10)
    low = [t for t, hz in r['chunks'] if who(hz) == 'slot 1']
    high = [t for t, hz in r['chunks'] if who(hz) == 'slot 2']
    alone = results['clear_enc']['audio'][0]           # what one whole file of slot 1, clear, comes to by itself
    told = [m for i, (_, st) in enumerate(r['seen']) for m in [st[3]] if i == 0 or r['seen'][i - 1][1][3] != m]
    lines = r['log'].splitlines()
    t_close = next((stamp(ln) for ln in lines if 'set_slot_mask: current(1), new(0)' in ln), None)
    t_mute = next((stamp(ln) for ln in lines if 'mute channel(0)' in ln and t_close and (stamp(ln) or 0) >= t_close), None)
    t_open2 = next((stamp(ln) for ln in lines if 'set_slot_mask: current(0), new(2)' in ln), None)
    bite = None if None in (t_close, t_mute) else round(t_mute - t_close, 3)
    n_low = sum(1 for t in r['chunks'] if who(t[1]) == 'slot 1')
    print('--- switch: %d audio packets; slot 1-s voice heard %.2f-%.2f s, slot 2-s %.2f-%.2f s; OP25 told %s'
          % (r['audio'][0], low[0] if low else 0, low[-1] if low else 0, high[0] if high else 0, high[-1] if high else 0, told))
    for t, st in r['seen']:
        print('      %5.2f s  slot1 %-22s slot2 %-22s gate allows %d, OP25 told %s' % (t, st[0], st[1], st[2], st[3]))
    check('switch     slot 1-s voice is heard first, then slot 2-s, and never slot 1-s again',
          bool(low) and bool(high) and max(low) < min(high) + 0.4, (low[-1:], high[:1]))
    check('switch     the gate marks slot 1 encrypted, closes it, and gives the turn to slot 2: OP25 told 0, 1, 0, 2',
          told == [0, 1, 0, 2], told)
    check('switch     from being told to close slot 1 to actually stopping: within one superframe, 0.36 s (+ a frame)',
          bite is not None and 0 <= bite <= 0.40, '%s s' % bite)
    print('      OP25 told to close slot 1, and stopped voicing it %.3f s later; slot 2 opened %.3f s after that'
          % (bite or -1, (t_open2 - t_mute) if t_open2 and t_mute else -1))
    over = round((r['audio'][0] - 2 * alone) / 50.0 + 0, 2)
    spill = None if t_close is None else round(t_mute - t_close, 2)
    lc_at = next((stamp(ln) for ln in lines if 'EMB LC' in ln and 'SVCOPT(40)' in ln and 'Slot(0)' in ln), None)
    first40 = next((stamp(ln) for ln in lines if 'SVCOPT(40)' in ln and 'Slot(0)' in ln), None)
    print('      first link control on slot 1 saying "encrypted": %s; mask closed %.3f s after it'
          % ('seen' if first40 else 'not found', (t_close - first40) if first40 and t_close else -1))
    check('switch     the mask is closed within 50 ms of the link control that says "encrypted"',
          first40 is not None and t_close is not None and 0 <= t_close - first40 <= 0.05, None if not first40 or not t_close else round(t_close - first40, 3))
    check('switch     no error was raised inside the adapter', 'digidmr:' not in r['log'] and 'Traceback' not in r['log'])

    # the contrast: OP25 with no gate, and calls that say they are encrypted
    s = run('both_enc', gate=False)
    a = s['audio']
    print('--- both_enc with NO gate (OP25-s stock module): audio packets %d/%d/%d' % (a[0], a[1], a[2]))
    check('WITHOUT the gate, OP25 voices both "encrypted" slots, cut together on one port: why the gate exists',
          a[0] > 1.8 * one_slot, a)
    print('\n%d checks, %s' % (n, 'ALL PASS' if ok else 'SOMETHING FAILED'))
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
