# SPDX-License-Identifier: GPL-3.0-or-later
"""Recording and IQ playback in the receiver v2 with GNU Radio on made-up signals (off the kit)."""
import os
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the checkout this test is in
import sys
sys.path.insert(0, os.path.join(REPO, 'test'))
import needs  # noqa: E402
needs.module('numpy')
GR = needs.python('gnuradio.gr', 'gnuradio.analog', 'numpy', env='SPECTRAL_GR_PYTHON', also=('/usr/bin/python3', '/usr/bin/python3.12'))   # the receiver runs in GNU Radio's Python
import json, os, socket, subprocess, sys, time, wave
import numpy as np
sys.path.insert(0, (REPO + '/test/rx'))
T = '/tmp/rxtest'
RT = T + '/run/digi-radio'
AUD = T + '/audio.raw'
REC = T + '/home/Recordings/Radio'
ok = True
def check(name, cond, info=''):
    global ok
    ok = ok and bool(cond)
    print('%s %s %s' % ('PASS' if cond else 'FAIL', name, info))
def send(c):
    s = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM); s.sendto(json.dumps(c).encode(), RT + '/listen.sock'); s.close()
def state():
    for _ in range(20):
        try:
            return json.load(open(RT + '/listen.json'))
        except (OSError, ValueError):
            time.sleep(0.1)
    return {}
def tone_of(x, rate):
    w = np.abs(np.fft.rfft(x * np.hanning(len(x)))); w[:int(150 * len(x) / rate)] = 0
    return round(int(np.argmax(w)) * rate / len(x))
def live_tone(settle=1.2, secs=1.0):
    time.sleep(settle); n0 = os.path.getsize(AUD); time.sleep(secs)
    with open(AUD, 'rb') as f:
        f.seek(n0 - n0 % 4); b = f.read()
    x = np.frombuffer(b[:len(b) // 4 * 4], dtype='<i2').reshape(-1, 2).astype(float)[:, 0] / 32000
    return tone_of(x, 48000) if len(x) > 4800 else None, float(np.sqrt(np.mean(x ** 2))) if len(x) else 0.0
import shutil
shutil.rmtree(T + '/home/Recordings', ignore_errors=True)
for f in ('favorites.json', 'receiver.json'):
    try: os.unlink(T + '/home/.config/digi-radio/' + f)
    except OSError: pass
for p_ in (AUD, RT + '/listen.json'):
    try: os.unlink(p_)
    except OSError: pass
env = dict(os.environ, XDG_RUNTIME_DIR=T + '/run', HOME=T + '/home', DIGI_LISTEN_SIM='1', DIGI_LISTEN_AUDIO=AUD,
           DIGI_LISTEN_SIM_SIG='162.55:nfm,162.65:am,162.75:usb', PYTHONDONTWRITEBYTECODE='1')
p = subprocess.Popen([GR, (REPO + '/share/digi-listen.py'), 'tune', '162.55', 'nfm'], env=env,
                     stdout=open(T + '/eng.log', 'w'), stderr=subprocess.STDOUT)
for _ in range(100):
    time.sleep(0.2)
    if state().get('f'):
        break
send({'cmd': 'set', 'k': 'sql', 'v': 8}); time.sleep(0.5)
# sound recording, then skip silence on an empty channel
send({'cmd': 'rec', 'k': 'audio', 'on': True}); time.sleep(3)
st = state()
check('recording sound', st.get('rec', {}).get('audio') and st['rec']['audio']['secs'] >= 2, str(st.get('rec')))
send({'cmd': 'rec', 'k': 'audio', 'on': False}); time.sleep(1)
files = sorted(os.listdir(REC))
check('a WAV file saved', len(files) == 1 and files[0].endswith('_162.55MHz_NFM.wav'), str(files))
with wave.open(os.path.join(REC, files[0])) as w:
    n, rate, ch = w.getnframes(), w.getframerate(), w.getnchannels()
    x = np.frombuffer(w.readframes(n), dtype='<i2').reshape(-1, ch).astype(float)[:, 0] / 32768
check('48 kHz stereo, about 3 s, the 1 kHz tone', rate == 48000 and ch == 2 and 2.5 < n / rate < 4.5 and tone_of(x[len(x)//4:], rate) == 1000,
      '(%d Hz, %d ch, %.1f s, tone %s)' % (rate, ch, n / rate, tone_of(x[len(x)//4:], rate)))
send({'cmd': 'set', 'k': 'recskip', 'v': True}); send({'cmd': 'tune', 'f': 162600000}); time.sleep(0.8)
send({'cmd': 'rec', 'k': 'audio', 'on': True}); time.sleep(3)
send({'cmd': 'rec', 'k': 'audio', 'on': False}); time.sleep(1)
f2 = sorted(set(os.listdir(REC)) - set(files))
with wave.open(os.path.join(REC, f2[0])) as w:
    n2 = w.getnframes()
check('skip silence: 3 s on an empty channel saves (almost) nothing', n2 < 48000 * 0.3, '(%d frames)' % n2)
send({'cmd': 'set', 'k': 'recskip', 'v': False})
# IQ recording: the centre stays put
send({'cmd': 'tune', 'f': 162550000}); time.sleep(0.8)
c0 = state().get('centre')
send({'cmd': 'rec', 'k': 'iq', 'on': True}); time.sleep(0.5)
send({'cmd': 'tune', 'f': 146520000}); time.sleep(0.8)
check('while recording IQ a far frequency is refused', state().get('f') == 162550000 and state().get('centre') == c0, '(f %s)' % state().get('f'))
send({'cmd': 'tune', 'f': 162650000, 'm': 'am'}); time.sleep(0.6)
check('a frequency inside the band is fine', state().get('f') == 162650000)
time.sleep(2.5)
send({'cmd': 'rec', 'k': 'iq', 'on': False}); time.sleep(1)
iq = [f for f in os.listdir(REC) if f.startswith('baseband_')]
info = None
if iq:
    with wave.open(os.path.join(REC, iq[0])) as w:
        info = (w.getframerate(), w.getnchannels(), w.getnframes() / w.getframerate())
check('an IQ file saved: SDR++ naming, the SDR rate, 2 channels', len(iq) == 1 and info and info[0] == 1024000 and info[1] == 2 and info[2] > 2,
      '(%s, %s)' % (iq, info))
# play it back: the source becomes the file; tune the NFM signal inside it
send({'cmd': 'source', 'kind': 'file', 'path': os.path.join(REC, iq[0])}); time.sleep(2)
st = state()
check('playing the IQ file', (st.get('srcfile') or {}).get('rate') == 1024000 and 'IQ recording' in st.get('src', ''), str(st.get('srcfile')))
send({'cmd': 'set', 'k': 'sql', 'v': 0})
send({'cmd': 'tune', 'f': 162550000, 'm': 'nfm'})
f, rms = live_tone(settle=1.5)
check('the recorded NFM signal plays from the file: 1 kHz', f is not None and abs(f - 1000) <= 5, '(%s Hz, rms %.3f)' % (f, rms))
send({'cmd': 'tune', 'f': 146520000}); time.sleep(0.5)
check('outside the recording: refused', state().get('f') == 162550000)
send({'cmd': 'source', 'kind': 'sdr'}); time.sleep(2)
check('back on the SDR', state().get('srcfile') is None and state().get('src') == 'AIO RTL-SDR (made-up signals)')
send({'cmd': 'quit'}); p.wait(10)
print('log tail:', open(T + '/eng.log').read()[-300:].replace('\n', ' | '))
print('ALL PASS' if ok else 'SOME FAILED')
