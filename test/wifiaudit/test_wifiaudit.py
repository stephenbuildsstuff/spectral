# SPDX-License-Identifier: GPL-3.0-or-later
"""wifiaudit end to end (off the kit, no radio): the ungated run/stop daemon driving stand-in tools. These are stock
Kali tools, ungated for hand-use; the runner keeps the time cap, the on-kit log and a clean stop (tree-kill). There is
no signed-scope gate here any more. Run: python3 test_wifiaudit.py"""
import os
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the checkout this test is in
import json, os, subprocess, sys, tempfile, time
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, (REPO + '/share'))

d = tempfile.mkdtemp()
env = dict(os.environ, DIGI_WA_AUDIT=d + '/audit.log', DIGI_WA_RUN=d + '/run',
           DIGI_WA_MON='wlan0mon', DIGI_WA_NOIFCHECK='1', PATH=HERE + '/stubs:' + os.environ['PATH'],
           PYTHONPATH=(REPO + '/share'))
os.environ.update({k: v for k, v in env.items() if k.startswith('DIGI_WA') or k in ('PATH', 'PYTHONPATH')})
os.makedirs(d + '/run', exist_ok=True)
import wifiaudit as W  # noqa: E402  (imported after env so its paths point at the test files)

ok = True
def check(name, cond, info=''):
    global ok; ok = ok and bool(cond); print(('PASS ' if cond else 'FAIL ') + name + (' ' + info if info else ''))

ENG = ['python3', (REPO + '/share/wifiaudit.py')]
def helper(*a):
    return subprocess.run(ENG + list(a), env=env, capture_output=True, text=True)

# --- build_cmd shapes (unit) ---
_dc = W.build_cmd('deauth', 'wlan0mon', bssid='AA:BB:CC:DD:EE:FF', channel=157, secs=60)
check('deauth is timeout+sh wrapped', _dc[:4] == ['timeout', '60', 'sh', '-c'], str(_dc[:4]))
check('deauth pins the channel and ignores -1', 'set channel 157' in _dc[4] and '--ignore-negative-one' in _dc[4] and 'aireplay-ng --deauth 0' in _dc[4], _dc[4])
check('secs clamp to HARD_MAX', W.build_cmd('deauth', 'wlan0mon', bssid='AA:BB:CC:DD:EE:FF', secs=99999)[1] == str(W.HARD_MAX_SECS))
try:
    W.build_cmd('deauth', 'wlan0mon', secs=10); check('deauth without a BSSID is refused', False)
except W.Denied:
    check('deauth without a BSSID is refused', True)

# --- run / status / stop (daemon drives the stand-ins) ---
r = helper('run', '--action', 'deauth', '--bssid', 'AA:BB:CC:DD:EE:FF', '--channel', '6', '--secs', '8')
check('deauth starts (ungated)', r.returncode == 0 and 'running deauth' in r.stdout, r.stdout.strip())
time.sleep(1.5)
st = json.loads(helper('state').stdout)
check('state shows it running', st.get('state') == 'running' and st.get('action') == 'deauth', str(st))
check('state carries no scope ref', 'ref' not in st, str(st))
left = int(helper('status').stdout.split()[1].rstrip('s'))
check('status counts down', 0 < left <= 8, 'left %ds' % left)
stub = open(d + '/run/stub.log').read()
check('the real argv reached aireplay-ng (right BSSID, ignore -1)', 'aireplay-ng --deauth 0 --ignore-negative-one -a AA:BB:CC:DD:EE:FF wlan0mon' in stub, stub.strip())
check('a second run is refused while one is on', helper('run', '--action', 'deauth', '--bssid', 'AA:BB:CC:DD:EE:FF', '--secs', '5').returncode == 3)
# stop it (tree-kill: timeout puts the tool in its own group)
m = helper('stop')
check('stop kills the run', 'stopped deauth' in m.stdout, m.stdout.strip())
time.sleep(0.5)
check('nothing running after stop', helper('status').stdout.strip() == 'left 0s' and json.loads(helper('state').stdout)['state'] == 'stopped')
check('no aireplay-ng left alive', subprocess.run(['pgrep', '-f', 'aireplay-ng --deauth'], capture_output=True).returncode != 0)

# --- bad shapes are refused, nothing runs ---
r = helper('run', '--action', 'deauth', '--secs', '5')
check('run with no BSSID refused', r.returncode == 3 and 'bad request' in r.stdout.lower(), r.stdout.strip())
r = helper('run', '--action', 'nonsense', '--bssid', 'AA:BB:CC:DD:EE:FF', '--secs', '5')
check('unknown action refused', r.returncode == 3, r.stdout.strip())

# --- handshake writes into an outdir ---
r = helper('run', '--action', 'handshake', '--bssid', 'AA:BB:CC:DD:EE:FF', '--channel', '6', '--secs', '6', '--outdir', d + '/run')
check('handshake capture starts', r.returncode == 0, r.stdout.strip())
time.sleep(1)
check('airodump wrote a capture file', os.path.exists(d + '/run/handshake-01.cap'))
helper('stop')
# beacon flood: just needs an ESSID (ungated)
r = helper('run', '--action', 'mdk4_beacon', '--essid', 'MY-TEST-AP', '--secs', '5')
check('beacon flood runs for an ESSID', r.returncode == 0, r.stdout.strip())
helper('stop')

# --- a run that finishes on its own writes 'done' ---
helper('run', '--action', 'deauth', '--bssid', 'AA:BB:CC:DD:EE:FF', '--secs', '5')
time.sleep(7)
fin = json.loads(helper('state').stdout)
check('a short run finishes by itself as done', fin.get('state') == 'done', str(fin.get('state')))

# --- the status summary (safe: no BSSID/ESSID) ---
check('summarize: clean deauth', W.summarize('deauth', 124, 60, '') == 'deauth transmitted for 60s')
check('summarize: deauth error', 'error' in W.summarize('deauth', 1, 60, 'x'))
check('summarize: captured handshake', 'captured' in W.summarize('handshake', 124, 60, 'WPA handshake: xx'))
dt = W.detail()
check('detail reports the finished run with a result', dt.get('state') == 'done' and bool(dt.get('result')), str(dt))

# --- audit log ---
tail = '\n'.join(W.audit_tail(20, d + '/audit.log'))
check('audit log has start, done and stopped lines', all(w in tail for w in ('start', 'done', 'stopped')), '%d lines' % len(tail.splitlines()))
check('audit log never carries a scope ref column', all(len(l.split('\t')) == 5 for l in tail.splitlines() if l), 'cols ok')
print('ALL PASS' if ok else 'SOME FAILED'); sys.exit(0 if ok else 1)
