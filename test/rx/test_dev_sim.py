# SPDX-License-Identifier: GPL-3.0-or-later
"""Other radios (HackRF, LimeSDR through SoapySDR) with GNU Radio on made-up signals (off the kit): the radio
choice, its rates and gains, tuning past the RTL-SDR's top, a radio that is not plugged in, and the fall back to the
RTL-SDR at the next start. DIGI_LISTEN_DEVS says which radios count as plugged in.
Run: python3 test_dev_sim.py"""
import os
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the checkout this test is in
import sys
sys.path.insert(0, os.path.join(REPO, 'test'))
import needs  # noqa: E402
needs.module('numpy')
GR = needs.python('gnuradio.gr', 'gnuradio.analog', 'numpy', env='SPECTRAL_GR_PYTHON', also=('/usr/bin/python3', '/usr/bin/python3.12'))   # the receiver runs in GNU Radio's Python
import json, os, socket, subprocess, time
import numpy as np

T = '/tmp/rxtest'
RT = T + '/run/digi-radio'
AUD = T + '/audio.raw'
ENG = (REPO + '/share/digi-listen.py')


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
    """The strongest audio frequency in the last `secs` seconds after `settle` seconds, and the RMS (left channel).
    The frequency is the strongest FFT bin of about a second of audio, so it is good to a hertz or two."""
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



SIG = '162.55:nfm,2400.5:nfm,98.1:wfm'
ok = True


def check(name, cond, info=''):
    global ok
    ok = ok and bool(cond)
    print('%s %s %s' % ('PASS' if cond else 'FAIL', name, info))


def start(args, devs):
    for p in (AUD, RT + '/listen.json', RT + '/spectrum.json'):
        try:
            os.unlink(p)
        except OSError:
            pass
    env = dict(os.environ, XDG_RUNTIME_DIR=T + '/run', HOME=T + '/home', DIGI_LISTEN_SIM='1', DIGI_LISTEN_AUDIO=AUD,
               DIGI_LISTEN_SIM_SIG=SIG, DIGI_LISTEN_DEVS=devs, PYTHONDONTWRITEBYTECODE='1')
    p = subprocess.Popen([GR, ENG] + args, env=env, stdout=open(T + '/eng-dev.log', 'w'), stderr=subprocess.STDOUT)
    for _ in range(100):
        time.sleep(0.2)
        st = state()
        if st.get('f') or st.get('err'):
            break
    return p


def wait_for(cond, secs=8):
    t = time.time()
    while time.time() - t < secs:
        st = state()
        if cond(st):
            return st
        time.sleep(0.25)
    return state()


for f in ('favorites.json', 'receiver.json'):
    try:
        os.unlink(T + '/home/.config/digi-radio/' + f)
    except OSError:
        pass
p = start(['tune', '162.55', 'nfm'], 'rtl,hackrf')
st = state()
check('starts on the RTL-SDR', st.get('dev') == 'rtl' and st.get('rate') == 1024000 and st.get('src') == 'AIO RTL-SDR (made-up signals)', '(%s %s %s)' % (st.get('dev'), st.get('rate'), st.get('src')))
send({'cmd': 'devs'})
st = wait_for(lambda s: s.get('devs'))
check('the radios and which are plugged in', [(d['id'], d['present']) for d in st.get('devs') or []] == [('rtl', True), ('hackrf', True), ('soapy', False)], str(st.get('devs')))
send({'cmd': 'set', 'k': 'dev', 'v': 'hackrf'})
st = wait_for(lambda s: s.get('dev') == 'hackrf' and s.get('rate') == 2000000)
check('the HackRF: 2 MHz wide, its gains and rates', st.get('src') == 'HackRF (made-up signals)' and st.get('rate') == 2000000 and st.get('gains', [None])[0] == 0
      and st.get('rates') == [2000000, 2400000, 4000000] and st.get('gain') == 40, '(%s %s %s %s)' % (st.get('src'), st.get('rate'), st.get('rates'), st.get('gain')))
f, rms, _ = tone()
check('the HackRF hears 162.55 (1 kHz)', f is not None and abs(f - 1000) <= 2 and rms > 0.02, '(%s Hz, rms %.3f)' % (f, rms))
send({'cmd': 'tune', 'f': 2400500000, 'm': 'nfm'})
st = wait_for(lambda s: s.get('f') == 2400500000)
f, rms, _ = tone()
check('tunes to 2400.5 MHz (past the RTL-SDR) and hears it', st.get('f') == 2400500000 and f is not None and abs(f - 1000) <= 2 and rms > 0.02, '(%s, %s Hz, rms %.3f)' % (st.get('f'), f, rms))
send({'cmd': 'set', 'k': 'gain', 'v': 33})
st = wait_for(lambda s: s.get('gain') == 32)
check('gain snaps to the HackRF steps', st.get('gain') == 32, str(st.get('gain')))
send({'cmd': 'set', 'k': 'amp', 'v': True})
st = wait_for(lambda s: s.get('amp') is True)
check('the amp switch', st.get('amp') is True)
for r in (2400000, 4000000):
    send({'cmd': 'set', 'k': 'rate', 'v': r})
    st = wait_for(lambda s: s.get('rate') == r)
    f, rms, _ = tone()
    check('%.1f MHz wide: still hears 2400.5' % (r / 1e6), st.get('rate') == r and f is not None and abs(f - 1000) <= 2 and rms > 0.02, '(%s, %s Hz, rms %.3f)' % (st.get('rate'), f, rms))
send({'cmd': 'tune', 'f': 98100000, 'm': 'wfm'})
st = wait_for(lambda s: s.get('mode') == 'wfm' and s.get('f') == 98100000)
f, rms, _ = tone()
check('WFM at 4 MHz wide', f is not None and abs(f - 1000) <= 2 and rms > 0.02, '(%s Hz, rms %.3f)' % (f, rms))
send({'cmd': 'set', 'k': 'dev', 'v': 'soapy'})
st = wait_for(lambda s: 'LimeSDR' in str((s.get('msg') or [0, ''])[1]))
check('a radio that is not plugged in: refused, a message', st.get('dev') == 'hackrf' and 'No LimeSDR' in str((st.get('msg') or [0, ''])[1]), str(st.get('msg')))
send({'cmd': 'tune', 'f': 2400500000, 'm': 'nfm'})
wait_for(lambda s: s.get('f') == 2400500000)
send({'cmd': 'adj', 'k': 'dev', 'd': 1})
st = wait_for(lambda s: s.get('dev') == 'rtl')
check('the arrows step to the next radio plugged in (the RTL-SDR); 2400.5 comes down to its top',
      st.get('dev') == 'rtl' and st.get('rate') == 1024000 and st.get('f') == 1766000000, '(%s %s %s)' % (st.get('dev'), st.get('rate'), st.get('f')))
send({'cmd': 'set', 'k': 'dev', 'v': 'hackrf'})
wait_for(lambda s: s.get('dev') == 'hackrf')
send({'cmd': 'tune', 'f': 2400500000, 'm': 'nfm'})
wait_for(lambda s: s.get('f') == 2400500000)
send({'cmd': 'quit'})
p.wait(15)
saved = json.load(open(T + '/home/.config/digi-radio/receiver.json'))
check('the radio is kept for next time', saved.get('dev') == 'hackrf' and saved.get('devgain', {}).get('hackrf') == 32, str({k: saved.get(k) for k in ('dev', 'devgain', 'devrate', 'amp')}))
p = start(['resume'], 'rtl')
st = wait_for(lambda s: s.get('msg'))
check('next start without the HackRF: on the RTL-SDR, a message', st.get('dev') == 'rtl' and 'not plugged in' in str((st.get('msg') or [0, ''])[1])
      and st.get('f') <= 1766000000, '(%s %s %s)' % (st.get('dev'), st.get('f'), st.get('msg')))
f, rms, _ = tone()
send({'cmd': 'tune', 'f': 162550000, 'm': 'nfm'})
st = wait_for(lambda s: s.get('f') == 162550000)
f, rms, _ = tone()
check('and plays', f is not None and abs(f - 1000) <= 2 and rms > 0.02, '(%s Hz, rms %.3f)' % (f, rms))
send({'cmd': 'quit'})
p.wait(15)
print('ALL PASS' if ok else 'SOME FAILED')
