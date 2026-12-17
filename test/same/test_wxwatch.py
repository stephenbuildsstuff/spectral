# SPDX-License-Identifier: GPL-3.0-or-later
"""The page server's weather watch (off the kit, no radio): made-up alert sound handed to it as the receiver's
sound tap would. On and off, what its state says, the alerts kept in a private file with the watch's own on/off,
and a new server picking both up. Run: python3 test/same/test_wxwatch.py"""
import os
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the checkout this test is in
import json, sys, tempfile, time
import numpy as np
sys.path.insert(0, REPO + '/share')
sys.path.insert(0, REPO + '/test/same')
import radio_hub as R
import samerx as S

ok = True
def check(name, cond, info=''):
    global ok; ok = ok and bool(cond); print(('PASS ' if cond else 'FAIL ') + name + (' ' + str(info) if info != '' else ''))

class Tap:                                             # the sound tap's face
    port = 0
    def __init__(self): self.fns, self.nudged, self.alive = {}, 0, True
    def add(self, name, fn): self.fns[name] = fn; return True
    def remove(self, name): self.fns.pop(name, None)
    def live(self): return self.alive
    def nudge(self): self.nudged += 1

def sound(text):                                       # three bursts, as test_samerx makes them
    data = b'\xab' * 16 + text.encode()
    bits = [(b >> k) & 1 for b in data for k in range(8)]
    spb = 48000 / S.BAUD
    which = np.minimum((np.arange(int(len(bits) * spb)) / spb).astype(int), len(bits) - 1)
    one = 0.5 * np.sin(2 * np.pi * np.cumsum(np.where(np.array(bits)[which] == 1, S.MARK, S.SPACE)) / 48000)
    x = np.concatenate([np.zeros(24000)] + [np.concatenate((one, np.zeros(48000)))] * 3 + [np.zeros(48000)])
    return (x * 32767).astype('<i2').tobytes()

T = tempfile.mkdtemp()
path = T + '/state/wx-alerts.json'
g = time.gmtime()
now_hdr = '%03d%02d%02d' % (g.tm_yday, g.tm_hour, g.tm_min)
SVR = 'ZCZC-WXR-SVR-008031+0100-%s-KXYZ/NWS-' % now_hdr              # made up, issued now, for an hour
OLD = 'ZCZC-WXR-FFW-008031+0015-%03d0000-KXYZ/NWS-' % (max(1, g.tm_yday - 2))   # two days ago: over

tap = Tap()
w = R.WeatherWatch(tap, path)
st = w.state(None)
check('off at first: nothing watched, nothing heard', st['have'] and not st['on'] and st['active'] == [] and not st['tuned'])
okk, msg = w.on()
check('on: it reads the sound tap', okk and 'wx' in tap.fns and w.state(162.55)['on'], msg)
check('it says whether the receiver is on a weather channel', w.state(162.55)['tuned'] and w.state(162.4)['tuned'] and not w.state(94.5)['tuned'] and not w.state(None)['tuned'])
pcm = sound(SVR) + sound(OLD)
for i in range(0, len(pcm), 8192):
    tap.fns['wx'](pcm[i:i + 8192])
st = w.state(162.55)
check('an alert in the sound is in force', [a['event'] for a in st['active']] == ['SVR'] and st['active'][0]['kind'] == 'warning', [a['raw'] for a in st['active']])
check('one that is over is remembered, not in force', [a['event'] for a in st['recent']] == ['FFW', 'SVR'])
saved = json.load(open(path))
check('alerts and the watch are saved, in a private file', saved['watch'] is True and len(saved['alerts']) == 2 and oct(os.stat(path).st_mode & 0o777) == '0o600')
check('the file holds the header and nothing of the kit', set(saved['alerts'][0]) == {'raw', 'org', 'org_name', 'event', 'event_name', 'kind', 'areas', 'states', 'issued', 'expires', 'station', 'conf', 'heard'}, sorted(saved['alerts'][0]))
check('no station yet: it says so', not w.state(162.55)['station'] and not w.state(94.5, True)['station'])
check('the squelch open for a moment (a retune) is not a station', not w.state(162.55, True)['station'] and not w.state(162.55, False)['station'])
w.state(162.55, True); w.open_from -= 4
check('open for three seconds on a weather channel: a station, and for a minute after', w.state(162.55, True)['station'] and w.state(162.55, False)['station'])
w.opened -= 61
check('...then no longer', not w.state(162.55, False)['station'])
tap.alive = False
check('no sound: it says it hears nothing', w.state(162.55)['on'] and not w.state(162.55)['hearing'])

tap2 = Tap()
w2 = R.WeatherWatch(tap2, path)                        # the server started again
check('a new server keeps watching, with the alerts it had', 'wx' in tap2.fns and [a['event'] for a in w2.state(162.55)['active']] == ['SVR'])
w2.off()
check('off: the tap is let go, and that is remembered', 'wx' not in tap2.fns and json.load(open(path))['watch'] is False)
w3 = R.WeatherWatch(Tap(), path)
check('...so the next server does not watch', not w3.state(162.55)['on'] and len(w3.state(None)['recent']) == 2)

# off the weather band the watch rests: the sound is dropped unread, and read again when the receiver comes back
class Counting:                                        # a decoder that only counts what it is given
    made = 0
    def __init__(self, on_alert=None): self.got, self.calls, self.tone_at = 0, 0, None; Counting.made += 1
    def feed(self, pcm): self.got += len(pcm); self.calls += 1
on = {'f': 94.5}
tap4 = Tap()
w4 = R.WeatherWatch(tap4, T + '/state4/wx-alerts.json', where=lambda: on['f'])
real, R.samerx.Decoder = R.samerx.Decoder, Counting
okk, msg = w4.on()
for i in range(100): tap4.fns['wx'](bytes(1472))
check('on while the receiver is elsewhere: the watch is on and holds the tap, the sound is not decoded', okk and w4.state(94.5)['on'] and 'wx' in tap4.fns and w4.dec.got == 0, msg)
on['f'] = 162.55; w4.tick()
for i in range(100): tap4.fns['wx'](bytes(1472))
check('on a weather channel it is decoded, in blocks of a fifth of a second', w4.dec.got >= 100 * 1472 - R.WeatherWatch.BLOCK and 5 <= w4.dec.calls <= 8, (w4.dec.got, w4.dec.calls))
n = Counting.made
on['f'] = 101.1; w4.tick()
for i in range(100): tap4.fns['wx'](bytes(1472))
check('it leaves: dropped again, with a fresh decoder for the next time', w4.dec.got == 0 and Counting.made == n + 1 and w4.state(101.1)['on'])
on['f'] = None; w4.tick()
for i in range(20): tap4.fns['wx'](bytes(1472))
check('the receiver stops: still resting', w4.dec.got == 0 and w4.state(None)['on'])
R.samerx.Decoder = real
on['f'] = 162.4; w4.tick()
for i in range(0, len(pcm), 1472):                     # the real decoder, the receiver's own packet size
    tap4.fns['wx'](pcm[i:i + 1472])
tap4.fns['wx'](bytes(R.WeatherWatch.BLOCK))            # a little silence pushes the last block through
check('back on the band alerts are heard through the gathered blocks', [a['event'] for a in w4.state(162.4)['active']] == ['SVR'], [a['raw'] for a in w4.state(162.4)['active']])
w4.off(); w4.tick()
check('off: the tap is let go', 'wx' not in tap4.fns and not w4.state(162.4)['on'])
def boom(): raise OSError('no file')
w5 = R.WeatherWatch(Tap(), T + '/state5/wx-alerts.json', where=boom)
w5.on(); real5, R.samerx.Decoder = R.samerx.Decoder, Counting; w5.tick(); w5.dec = Counting()
for i in range(20): w5.tap.fns['wx'](bytes(1472))
R.samerx.Decoder = real5
check('a failing "where" decodes regardless', w5.dec.got > 0)

open(path, 'w').write('{not json')
check('a broken file is not fatal', R.WeatherWatch(Tap(), path).state(None)['recent'] == [])
print('ALL PASS' if ok else 'SOME FAILED'); sys.exit(0 if ok else 1)
