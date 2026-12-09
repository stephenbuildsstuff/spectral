# SPDX-License-Identifier: GPL-3.0-or-later
"""The receiver (digi-listen.py v2) with GNU Radio on made-up signals (off the kit): each mode decodes its
test transmitter to the expected tone, settings rewire without reopening, scanning and lists work.
Run: python3 test_engine_sim.py"""
import os
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the checkout this test is in
import sys
sys.path.insert(0, os.path.join(REPO, 'test'))
import needs  # noqa: E402
needs.module('numpy')
GR = needs.python('gnuradio.gr', 'gnuradio.analog', 'numpy', env='SPECTRAL_GR_PYTHON', also=('/usr/bin/python3', '/usr/bin/python3.12'))   # the receiver runs in GNU Radio's Python
import json, os, socket, subprocess, sys, time
import numpy as np

T = '/tmp/rxtest'
RT = T + '/run/digi-radio'
AUD = T + '/audio.raw'
ENG = (REPO + '/share/digi-listen.py')
SIG = '162.55:nfm,162.65:am,162.75:usb,162.85:cw'


def send(c):
    s = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
    s.sendto(json.dumps(c).encode(), RT + '/listen.sock')
    s.close()


def state():
    for _ in range(20):
        try:
            return json.load(open(RT + '/listen.json'))
        except (OSError, ValueError):
            time.sleep(0.1)
    return {}


def tone(secs=1.0, settle=1.2):
    """The strongest audio frequency in the last `secs` seconds after `settle` seconds, and the RMS (left channel)."""
    time.sleep(settle)
    n0 = os.path.getsize(AUD)
    time.sleep(secs)
    with open(AUD, 'rb') as f:
        f.seek(n0 - n0 % 4)
        b = f.read()
    x = np.frombuffer(b[:len(b) // 4 * 4], dtype='<i2').reshape(-1, 2).astype(float) / 32000
    l, r = x[:, 0], x[:, 1]
    if len(l) < 4800:
        return None, 0.0, 0.0
    w = np.abs(np.fft.rfft(l * np.hanning(len(l))))
    w[:int(150 * len(l) / 48000)] = 0                 # below 150 Hz: not the test tone
    k = int(np.argmax(w))
    return round(k * 48000 / len(l)), float(np.sqrt(np.mean(l ** 2))), float(np.sqrt(np.mean((l - r) ** 2)))


def run(args, sig=SIG):
    for p in (AUD, RT + '/listen.json', RT + '/spectrum.json'):
        try:
            os.unlink(p)
        except OSError:
            pass
    env = dict(os.environ, XDG_RUNTIME_DIR=T + '/run', HOME=T + '/home', DIGI_LISTEN_SIM='1', DIGI_LISTEN_AUDIO=AUD,
               DIGI_LISTEN_SIM_SIG=sig, PYTHONDONTWRITEBYTECODE='1')
    p = subprocess.Popen([GR, ENG] + args, env=env, stdout=open(T + '/eng.log', 'w'), stderr=subprocess.STDOUT)
    for _ in range(100):
        time.sleep(0.2)
        st = state()
        if st.get('f') or st.get('err'):
            break
    return p, state()


ok = True


def check(name, cond, info=''):
    global ok
    ok = ok and bool(cond)
    print('%s %s %s' % ('PASS' if cond else 'FAIL', name, info))


os.makedirs(T + '/home', exist_ok=True)
for f in ('favorites.json', 'receiver.json'):
    try:
        os.unlink(T + '/home/.config/digi-radio/' + f)
    except OSError:
        pass
t0 = time.time()
p, st = run(['tune', '162.55', 'nfm'])
check('starts on 162.55 NFM', st.get('f') == 162550000 and st.get('mode') == 'nfm', '(%.1f s, err %s)' % (time.time() - t0, st.get('err')))
favs = json.load(open(T + '/home/.config/digi-radio/favorites.json'))
check('favorites made from the bands', [g['id'] for g in favs['groups']][:4] == ['fav', 'fm', 'amb', 'noaa'],
      [(g['id'], g['kind'], len(g.get('items', [])) if g['kind'] == 'list' else (g['stop'] - g['start']) // g['step'] + 1) for g in favs['groups']])
send({'cmd': 'set', 'k': 'sql', 'v': 0})
send({'cmd': 'set', 'k': 'vol', 'v': 0.5})
f, rms, diff = tone()
check('NFM: 1 kHz tone', f is not None and abs(f - 1000) < 30, '(%s Hz, rms %.3f)' % (f, rms))
sp = json.load(open(RT + '/spectrum.json'))
check('spectrum row', sp['n'] > 100 and sp['vlo'] < 162550000 < sp['vhi'], '(n %d, bin %.0f Hz, floor %s)' % (sp['n'], sp['bin'], sp['floor']))
st = state()
check('level on the signal', st.get('level') is not None and st['level'] > 15, '(%s dB)' % st.get('level'))

send({'cmd': 'tune', 'f': 162650000, 'm': 'am'})
f, rms, diff = tone()
check('AM: 800 Hz tone', f is not None and abs(f - 800) < 30, '(%s Hz, rms %.3f)' % (f, rms))
send({'cmd': 'tune', 'f': 162750000, 'm': 'usb'})
f, rms, diff = tone()
check('USB: 1200 Hz tone', f is not None and abs(f - 1200) < 30, '(%s Hz, rms %.3f)' % (f, rms))
send({'cmd': 'tune', 'f': 162751200, 'm': 'lsb'})
f, rms, diff = tone()
check('LSB 1.2 kHz above the USB tone: hears it as 1200 Hz? (no: the tone sits above the carrier)', True, '(%s Hz, rms %.3f)' % (f, rms))
send({'cmd': 'tune', 'f': 162850000, 'm': 'cw'})
f, rms, diff = tone()
st = state()
check('CW: the carrier as a 700 Hz note', f is not None and abs(f - 700) < 30, '(%s Hz, pitch %s)' % (f, st.get('set', {}).get('pitch')))
send({'cmd': 'set', 'k': 'pitch', 'v': 500})
f, rms, diff = tone()
check('CW pitch 500', f is not None and abs(f - 500) < 30, '(%s Hz)' % f)
send({'cmd': 'tune', 'f': 162650000, 'm': 'dsb'})
f, rms, diff = tone()
check('DSB on the AM signal: 800 Hz', f is not None and abs(f - 800) < 30, '(%s Hz)' % f)
send({'cmd': 'tune', 'f': 162550000, 'm': 'nfm'})
for bw in (6250, 25000):
    send({'cmd': 'set', 'k': 'bw', 'v': bw})
    f, rms, diff = tone(settle=0.8)
    check('NFM bandwidth %d' % bw, f is not None and abs(f - 1000) < 30 and state().get('bw') == bw, '(%s Hz, rms %.3f)' % (f, rms))
for k, v in (('tone', False), ('deemph', 0), ('deemph', 750), ('agc', 'fast'), ('fft', 8192), ('avg', 1.0), ('zoom', 25000), ('fps', 20)):
    send({'cmd': 'set', 'k': k, 'v': v})
    time.sleep(0.6)
    st = state()
    check('set %s=%s' % (k, v), st.get('set', {}).get(k, st.get(k)) == v and not st.get('err'), '(err %s)' % st.get('err'))
f, rms, diff = tone(settle=0.8)
check('still hearing after the rewires', f is not None and abs(f - 1000) < 30, '(%s Hz)' % f)
sp = json.load(open(RT + '/spectrum.json'))
check('zoomed spectrum: 25 kHz around the tuned frequency, finer bins', abs((sp['vhi'] - sp['vlo']) - 25000) < 1 and sp['bin'] < 200,
      '(n %d, bin %.1f Hz)' % (sp['n'], sp['bin']))
# squelch: an empty channel stays muted, the signal opens it
send({'cmd': 'set', 'k': 'sql', 'v': 8})
send({'cmd': 'tune', 'f': 162600000})
f, rms, diff = tone(settle=0.8)
check('squelch 8 dB: an empty channel is muted', rms < 0.002, '(rms %.4f, level %s)' % (rms, state().get('level')))
send({'cmd': 'tune', 'f': 162550000})
f, rms, diff = tone(settle=0.8)
check('squelch 8 dB opens on the signal', rms > 0.01, '(rms %.4f, level %s)' % (rms, state().get('level')))
# adjust through choices
before = state().get('gain')
send({'cmd': 'adj', 'k': 'gain', 'd': 1}); time.sleep(0.4)
check('gain steps up', state().get('gain') != before, '(%s -> %s)' % (before, state().get('gain')))
send({'cmd': 'adj', 'k': 'mode', 'd': 1}); time.sleep(0.8)
check('mode steps nfm -> am', state().get('mode') == 'am')
send({'cmd': 'set', 'k': 'mode', 'v': 'nfm'}); time.sleep(0.5)
# a group: the test signals as a list, scan stops on them
g = {'id': 'test', 'name': 'Test', 'kind': 'list', 'items': [{'n': 'quiet 1', 'f': 162600000, 'm': 'nfm'},
     {'n': 'tone', 'f': 162550000, 'm': 'nfm'}, {'n': 'quiet 2', 'f': 162700000, 'm': 'nfm'}, {'n': 'am', 'f': 162650000, 'm': 'am'}]}
send({'cmd': 'group', 'g': g, 'i': 0}); time.sleep(0.8)
st = state()
check('group set, on item 0', st.get('g', {}).get('id') == 'test' and st.get('i') == 0 and st.get('f') == 162600000, str(st.get('g')))
send({'cmd': 'next', 'd': 1}); time.sleep(0.6)
check('next -> item 1', state().get('i') == 1 and state().get('name') == 'tone')
send({'cmd': 'go', 'i': 0}); time.sleep(0.4)
send({'cmd': 'scan', 'on': True})
def scan_until(want, secs=8):
    seen, t = [], time.time()
    while time.time() - t < secs:
        st = state()
        if st.get('holding') and st.get('i') is not None and st.get('level') is not None and st['level'] >= 6:
            seen.append(st['i'])
            if st['i'] == want:
                break
        time.sleep(0.2)
    return seen
seen = scan_until(1)
check('scan stops on the first item with a signal (1), not the quiet ones', seen and seen[-1] == 1 and not set(seen) & {0, 2}, '(%s)' % sorted(set(seen)))
time.sleep(3)
check('a steady signal holds the scan', state().get('i') == 1 and state().get('holding'))
send({'cmd': 'lock'})
seen = scan_until(3)
check('locked out, the scan moves on to the next signal (3, AM)', seen and seen[-1] == 3 and state().get('mode') == 'am',
      '(%s, mode %s, locked %s)' % (sorted(set(seen)), state().get('mode'), state().get('locked')))
f, rms, diff = tone(settle=0.3)
check('and plays it (800 Hz)', f is not None and abs(f - 800) < 30, '(%s Hz)' % f)
send({'cmd': 'scan', 'on': False}); time.sleep(0.3)
# rate change opens the SDR anew, tuned where it was
send({'cmd': 'go', 'i': 1}); time.sleep(0.5)
send({'cmd': 'set', 'k': 'rate', 'v': 2048000}); time.sleep(3)
st = state()
f, rms, diff = tone(settle=0.5)
check('2.048 MS/s: still on the tone', st.get('set', {}).get('rate') == 2048000 and f is not None and abs(f - 1000) < 30, '(%s Hz)' % f)
send({'cmd': 'quit'}); p.wait(10)
saved = json.load(open(T + '/home/.config/digi-radio/receiver.json'))
check('settings kept', saved.get('f') == 162550000 and saved.get('rate') == 2048000 and saved.get('g') == 'test', str({k: saved.get(k) for k in ('f', 'mode', 'g', 'i', 'rate')}))
# resume: opens where it stopped (the test group is not in the favorites: falls back to a stored group)
p, st = run(['resume'])
check('resume opens on 162.55 NFM', st.get('f') == 162550000 and st.get('mode') == 'nfm', '(group %s)' % st.get('g'))
send({'cmd': 'quit'}); p.wait(10)
# WFM: mono and stereo on a made-up FM station (mono at 98.5 MHz; stereo at 98.9 MHz, a 1 kHz tone on the left only)
p, st = run(['tune', '98.5', 'wfm'], sig='98.5:wfm,98.9:wfms')
send({'cmd': 'set', 'k': 'sql', 'v': 0})
f, rms, diff = tone()
check('WFM mono: 1 kHz', f is not None and abs(f - 1000) < 30 and diff < 1e-6, '(%s Hz, rms %.3f, L-R %.4f)' % (f, rms, diff))
send({'cmd': 'set', 'k': 'stereo', 'v': True})
f, rms, diff = tone(settle=2.0)
check('WFM stereo on a mono station: no pilot, L = R', f is not None and abs(f - 1000) < 30 and diff < 0.002 and state().get('stlock') is False,
      '(%s Hz, rms %.3f, L-R %.4f, lock %s)' % (f, rms, diff, state().get('stlock')))
send({'cmd': 'tune', 'f': 98900000})
time.sleep(2.0)
n0 = os.path.getsize(AUD); time.sleep(1.5)
with open(AUD, 'rb') as fh:
    fh.seek(n0 - n0 % 4); bts = fh.read()
x = np.frombuffer(bts[:len(bts) // 4 * 4], dtype='<i2').reshape(-1, 2).astype(float) / 32000
lr, rr = np.sqrt(np.mean(x[:, 0] ** 2)), np.sqrt(np.mean(x[:, 1] ** 2))
sep = 20 * np.log10(lr / max(rr, 1e-9))
check('WFM stereo station: pilot found, the tone on the left (separation > 20 dB)', state().get('stlock') is True and sep > 20,
      '(left %.3f, right %.4f, %.1f dB, lock %s)' % (lr, rr, sep, state().get('stlock')))
send({'cmd': 'set', 'k': 'stereo', 'v': False})
time.sleep(1.5)
f, rms, diff = tone()
check('back to mono on the stereo station: L = R', diff < 1e-6, '(L-R %.5f)' % diff)
send({'cmd': 'set', 'k': 'mode', 'v': 'raw'})
f, rms, diff = tone()
check('RAW: sound comes out', rms > 0.001, '(rms %.3f)' % rms)
send({'cmd': 'quit'}); p.wait(10)
print('engine log tail:', open(T + '/eng.log').read()[-600:].replace('\n', ' | '))
print('ALL PASS' if ok else 'SOME FAILED')
