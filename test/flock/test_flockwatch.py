# SPDX-License-Identifier: GPL-3.0-or-later
"""digi-flock (flockwatch.py) on made-up frames (off the kit; DIGI_FLOCK_FAKE replaces the radio): only Flock matches
come out, everything else is dropped; repeats are rate-limited; stop and EOF end it; it refuses a busy radio.
Run: python3 test_flockwatch.py"""
import os
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the checkout this test is in
import json, os, subprocess, sys, tempfile, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from framekit import rt, probe, beacon, data, data_from_ap, data_adhoc, assoc, rts, ie, RATES, WILD, PATTERN  # noqa: E402

ok = True
def check(n, c, i=''):
    global ok; ok = ok and bool(c); print(('PASS ' if c else 'FAIL ') + n + (' ' + str(i) if i != '' else ''))

ENG = ['python3', (REPO + '/share/flockwatch.py')]
d = tempfile.mkdtemp()
frames = os.path.join(d, 'frames.hex')
with open(frames, 'w') as f:
    f.write('# made-up air: a camera probe, a phone, the camera hotspot, a home network, the camera again (rate-limited),\n'
            '# a hidden network on a Flock prefix, traffic from a Flock-prefix module, traffic between ordinary devices\n')
    for b in (rt(-61) + probe('70:c9:4e:11:22:33', PATTERN), rt(-40) + probe('7a:12:34:56:78:9a', WILD),
              rt(-70) + beacon('02:11:22:33:44:55', 'Flock Camera net.'), rt(-50) + beacon('10:20:30:40:50:60', 'MyHomeWiFi'),
              rt(-60) + probe('70:c9:4e:11:22:33', WILD), rt(-72) + beacon('70:c9:4e:aa:bb:01', ''),
              rt(-80) + data('a4:cf:12:01:02:03', '10:20:30:40:50:60'), rt(-55) + data('10:20:30:40:50:61', '10:20:30:40:50:60')):
        f.write(b.hex() + '\n')
env = dict(os.environ, DIGI_FLOCK_FAKE=frames)

def run(stop_with, extra_env=None, secs=1.6, args=()):
    p = subprocess.Popen(ENG + ['run', '--max', '30'] + list(args), stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
                         env=dict(env, **(extra_env or {})))
    time.sleep(secs)
    try:
        if stop_with == 'stop':
            p.stdin.write('stop\n'); p.stdin.flush()
        p.stdin.close()
    except BrokenPipeError:
        pass                                    # it had already ended by itself (e.g. it refused a busy radio)
    out = p.stdout.read(); p.wait(timeout=10)
    return p.returncode, [json.loads(l) for l in out.splitlines() if l.strip()]

rc, lines = run('stop')
states = [l['s'] for l in lines if l['k'] == 'state']
hits = [l for l in lines if l['k'] == 'hit']
check('starts, runs, stops (state starting -> on -> off), rc 0', states[:2] == ['starting', 'starting'] or (states[0] == 'starting' and 'on' in states and states[-1] == 'off') and rc == 0, (states, rc))
check('no "giving the Wi-Fi back" when it did not take it', 'stopping' not in states, states)
check('exactly four Flock matches come out', len(hits) == 4, [(h['a'], h['s']) for h in hits])
byaddr = {h['a']: h for h in hits}
cam = byaddr.get('70:c9:4e:11:22:33')
check('the camera probe: 80, high, with its signal and reasons', cam and cam['s'] == 80 and cam['lv'] == 'high' and cam['r'] == -61 and cam['src'] == 'probe' and len(cam['why']) == 2, cam)
hs = byaddr.get('02:11:22:33:44:55')
check('the "Flock Camera net." hotspot: 57, probable, with its name', hs and hs['s'] == 57 and hs['lv'] == 'probable' and hs['n'] == 'Flock Camera net.' and hs['src'] == 'beacon', hs)
check('the phone, the home network and ordinary traffic never come out', not any(h['a'] in ('7a:12:34:56:78:9a', '10:20:30:40:50:60', '10:20:30:40:50:61') for h in hits))
hd = byaddr.get('70:c9:4e:aa:bb:01')
check('the hidden network on a Flock prefix: 40, probable, no name', hd and hd['s'] == 40 and hd['src'] == 'hidden' and hd['n'] == '', hd)
tr = byaddr.get('a4:cf:12:01:02:03')
check('traffic from a Flock-prefix module: 20, low (a weak sign)', tr and tr['s'] == 20 and tr['lv'] == 'low' and tr['src'] == 'traffic', tr)
check('the camera again within a second is rate-limited (one line)', sum(1 for h in hits if h['a'] == '70:c9:4e:11:22:33') == 1)
check('nothing in the output carries frame bytes', all(set(l) <= {'k', 's', 'n', 'a', 'lv', 'why', 'r', 'ch', 'src', 'hop'} for l in lines), [sorted(l) for l in lines][:3])

rc, lines = run('eof')
check('closing its input stops it too', rc == 0 and [l['s'] for l in lines if l['k'] == 'state'][-1] == 'off')

rc, lines = run('stop', secs=2.4)
check('a rate line every 2 s', any(l['k'] == 'rate' for l in lines), [l for l in lines if l['k'] == 'rate'])
check('...and right after a HIGH match it stays on that channel (5 s): one channel', any(l['k'] == 'rate' and l.get('hop') in ([], [1]) for l in lines), [l for l in lines if l['k'] == 'rate'])
quiet = os.path.join(d, 'quiet.hex')                  # air with nothing Flock in it: no hold, so it hops all the time
with open(quiet, 'w') as f:
    f.write((rt(-50) + beacon('10:20:30:40:50:60', 'MyHomeWiFi')).hex() + '\n')
rc, lines = run('stop', {'DIGI_FLOCK_FAKE': quiet}, secs=2.6)
check('...otherwise every channel it was on since the last rate line (the screen shows them all, not one sampled channel)',
      any(l['k'] == 'rate' and len(l.get('hop', [])) >= 5 and set(l['hop']) <= {1, 6, 11, 149, 157} for l in lines), [l for l in lines if l['k'] == 'rate'])

# a busy radio: a stand-in "airodump-ng" process is running -> it refuses, rc 3, nothing heard
fake = os.path.join(d, 'airodump-ng')
open(fake, 'w').write('#!/bin/sh\nsleep 20\n'); os.chmod(fake, 0o755)
blocker = subprocess.Popen([fake]); time.sleep(0.3)
try:
    rc, lines = run('stop', secs=0.8)
finally:
    blocker.kill(); blocker.wait()              # reaped: a zombie "airodump-ng" would still look busy
info = ' '.join(l.get('n', '') for l in lines if l['k'] == 'info')
check('refuses while the Wi-Fi sniffer holds the radio (rc 3)', rc == 3 and 'in use by the Wi-Fi sniffer' in info and not any(l['k'] == 'hit' for l in lines), (rc, info))

r = subprocess.run(ENG + ['run', '--dwell', '9'], capture_output=True, text=True, env=env)
check('bad settings are refused (rc 2)', r.returncode == 2, r.stdout.strip())
r = subprocess.run(ENG + ['status'], capture_output=True, text=True, env=env)
check('status answers', 'probe watch is' in r.stdout, r.stdout.strip())

# ---------------------------------------------------------------- Monitor (--all): every device, address and signal only
AIR = [rt(-61) + probe('70:c9:4e:11:22:33', PATTERN),                        # the camera's probe: a client (and a Flock match)
       rt(-40) + probe('7a:12:34:56:78:9a', ie(0, b'SecretHomeNet') + RATES),  # a phone asking for its home network BY NAME
       rt(-70) + beacon('02:11:22:33:44:55', 'Flock Camera net.'),            # an access point and its name
       rt(-50) + beacon('10:20:30:40:50:60', 'MyHomeWiFi'),                   # another
       rt(-60) + probe('70:c9:4e:11:22:33', WILD),                            # the camera again within a second
       rt(-72) + beacon('70:c9:4e:aa:bb:01', ''),                             # a hidden network: an access point, no name
       rt(-80) + data('a4:cf:12:01:02:03', '10:20:30:40:50:60'),              # traffic to an access point: a client
       rt(-55) + beacon('10:20:30:40:50:60', 'MyHomeWiFi', sub=0x50, dst='7a:12:34:56:78:9a'),   # a probe answer (same AP)
       rt(-58) + data_from_ap('10:20:30:40:50:70', '3c:22:fb:00:00:01'),      # traffic from an access point that never named itself
       rt(-66) + assoc('3c:22:fb:00:00:02', '10:20:30:40:50:60'),             # a laptop joining: a client
       rt(-67) + data_adhoc('3c:22:fb:00:00:04', '3c:22:fb:00:00:05'),        # neither to nor from an AP: a device
       rt(-66, bad=True) + probe('3c:22:fb:00:00:03', WILD),                  # damaged: never listed
       rt(-30) + rts('3c:22:fb:00:00:06', '10:20:30:40:50:60'),               # a control frame: never listed
       rt(-45) + data('01:00:5e:00:00:01', '10:20:30:40:50:60')]              # a group address as sender: never listed
allf = os.path.join(d, 'all.hex')
with open(allf, 'w') as f:
    for b in AIR:
        f.write(b.hex() + '\n')
rc, lines = run('stop', {'DIGI_FLOCK_FAKE': allf}, args=['--all'])
devs = [l for l in lines if l['k'] == 'dev']
byd = {}
for l in devs:
    byd.setdefault(l['a'], []).append(l)
check('Monitor: every sender listed once (a second per device at most)', sorted(byd) == sorted(['70:c9:4e:11:22:33', '7a:12:34:56:78:9a', '02:11:22:33:44:55',
      '10:20:30:40:50:60', '70:c9:4e:aa:bb:01', 'a4:cf:12:01:02:03', '10:20:30:40:50:70', '3c:22:fb:00:00:02', '3c:22:fb:00:00:04'])
      and all(len(v) == 1 for v in byd.values()), {a: len(v) for a, v in byd.items()})
kinds = {a: v[0]['t'] for a, v in byd.items()}
check('...access points (beacons, a hidden one, traffic from one), clients (probes, joining, traffic to an AP), a device',
      [kinds.get(a) for a in ('02:11:22:33:44:55', '10:20:30:40:50:60', '70:c9:4e:aa:bb:01', '10:20:30:40:50:70')] == ['ap'] * 4
      and [kinds.get(a) for a in ('70:c9:4e:11:22:33', '7a:12:34:56:78:9a', 'a4:cf:12:01:02:03', '3c:22:fb:00:00:02')] == ['client'] * 4
      and kinds.get('3c:22:fb:00:00:04') == 'device', kinds)
names = {a: v[0].get('n') for a, v in byd.items()}
check("an access point's own network name only ('' when hidden; none from traffic)", names['02:11:22:33:44:55'] == 'Flock Camera net.'
      and names['10:20:30:40:50:60'] == 'MyHomeWiFi' and names['70:c9:4e:aa:bb:01'] == '' and names['10:20:30:40:50:70'] is None, names)
check("a client never carries a network name of its own; the names it asks for come as 'p' (stephenbuildsstuff, job 358)", all('n' not in v[0] for a, v in byd.items() if kinds[a] != 'ap')
      and byd['7a:12:34:56:78:9a'][0].get('p') == ['SecretHomeNet'], [v[0] for a, v in byd.items() if kinds[a] != 'ap'][:2])
check('signal and channel with each', byd['70:c9:4e:11:22:33'][0]['r'] == -61 and all(isinstance(v[0]['ch'], int) for v in byd.values()))
check('dev lines carry only the known keys (job 358 adds frames, standards, tags, probe names, the access point, network info)',
      all(set(l) <= {'k', 'a', 'r', 'ch', 't', 'n', 'fc', 'cs', 'v', 'p', 'b', 'x', 'w'} for l in devs), [sorted(l) for l in devs][:2])
check('the damaged frame, the control frame and the group address never listed', not any(a in byd for a in ('3c:22:fb:00:00:03', '3c:22:fb:00:00:06', '01:00:5e:00:00:01')))
check('Flock matches still come out alongside (the camera 80)', any(l['k'] == 'hit' and l['a'] == '70:c9:4e:11:22:33' and l['s'] == 80 for l in lines))
st = [l['n'] for l in lines if l['k'] == 'state' and l['s'] == 'on']
check("the 'on' line says every device and what it broadcasts, and 5 GHz 36/44/149/157", st and '36/44/149/157' in st[0] and 'every device and what it broadcasts' in st[0], st)
rc, lines = run('stop', {'DIGI_FLOCK_FAKE': allf})
check('without --all: no dev lines at all', not any(l['k'] == 'dev' for l in lines) and any(l['k'] == 'hit' for l in lines))

# "all on" / "all off" on its input while it runs (the radar's Monitor button): dev lines only in between
import threading
longf = os.path.join(d, 'long.hex')
with open(longf, 'w') as f:
    for _ in range(25):
        for b in AIR[:4]:
            f.write(b.hex() + '\n')              # 100 frames, 0.02 s apart: 2 s of air
p = subprocess.Popen(ENG + ['run', '--max', '30'], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, env=dict(env, DIGI_FLOCK_FAKE=longf))
got, t0 = [], time.time()
th = threading.Thread(target=lambda: [got.append((time.time() - t0, json.loads(l))) for l in p.stdout if l.strip()], daemon=True); th.start()
time.sleep(0.5); p.stdin.write('all on\n'); p.stdin.flush(); ton = time.time() - t0
time.sleep(0.8); p.stdin.write('all off\n'); p.stdin.flush(); toff = time.time() - t0
time.sleep(0.6); p.stdin.write('stop\n'); p.stdin.flush(); p.stdin.close(); p.wait(timeout=10); th.join(3)
dt = [t for t, l in got if l['k'] == 'dev']
check('"all on" starts the device lines, "all off" ends them (no restart)', dt and min(dt) >= ton - 0.05 and max(dt) <= toff + 0.1
      and sum(1 for t, l in got if l['k'] == 'state' and l['s'] == 'on') == 1, (round(ton, 2), round(toff, 2), [round(t, 2) for t in dt][:12]))

# Monitor's channel round: 2.4 GHz 1/6/11 three times as often, 5 GHz 36/44/149/157 (a 4 s round)
rc, lines = run('stop', {'DIGI_FLOCK_FAKE': quiet}, secs=5.0, args=['--all'])
hl = [l['hop'] for l in lines if l['k'] == 'rate']
check('with --all the rate lines show the whole round: 1/6/11 and 36/44/149/157', any(set(h) == {1, 6, 11, 36, 44, 149, 157} for h in hl), hl)
sys.path.insert(0, (REPO + '/share'))
import flockwatch as FW  # noqa: E402
said = []
FW.emit = said.append
w = FW.Watch(0.1, 30, True)
w.set_channel = lambda ch: ch not in (36, 44)
th = threading.Thread(target=w.hopper, daemon=True); th.start(); time.sleep(2.2); w.stop.set(); th.join(2)
check('a 5 GHz channel the radio refuses is left out; the other 5 GHz channels keep hopping', w.bad == {36, 44} and {149, 157} <= set(w.seen)
      and not ({36, 44} & set(w.seen)) and not any('2.4 GHz only' in str(x) for x in said), (w.bad, sorted(w.seen), said))
said.clear()
w = FW.Watch(0.1, 30, True)
w.set_channel = lambda ch: ch <= 14
th = threading.Thread(target=w.hopper, daemon=True); th.start(); time.sleep(2.2); w.stop.set(); th.join(2)
check('no 5 GHz at all: one "2.4 GHz only" message, 1/6/11 go on', sum('2.4 GHz only' in str(x) for x in said) == 1 and set(w.seen) == {1, 6, 11}, (said, sorted(w.seen)))
said.clear()
w = FW.Watch(0.1, 30, False)
w.set_channel = lambda ch: ch <= 14
th = threading.Thread(target=w.hopper, daemon=True); th.start(); time.sleep(1.2)
w.all = True; time.sleep(1.8); w.stop.set(); th.join(2)
check('...and Monitor switched on later tries 36/44 once, without a second message', sum('2.4 GHz only' in str(x) for x in said) == 1 and w.bad == {36, 44, 149, 157}, (said, w.bad))
print('ALL PASS' if ok else 'SOME FAILED'); sys.exit(0 if ok else 1)
