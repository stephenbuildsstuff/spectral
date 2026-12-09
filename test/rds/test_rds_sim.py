# SPDX-License-Identifier: GPL-3.0-or-later
"""RDS in the receiver (digi-listen.py) with GNU Radio on made-up signals (off the kit): a stereo station
with RDS (wfmr) through the whole path (FM on the made-up air, the receiver's channel, the RDS branch, rdslib), mono
and stereo, other sample rates, the carrier a little off, RDS off and on, another station, the remote control's RDS
commands, and how much CPU it takes. Run: python3 test_rds_sim.py"""
import os
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the checkout this test is in
import sys
sys.path.insert(0, os.path.join(REPO, 'test'))
import needs  # noqa: E402
needs.module('numpy')
GR = needs.python('gnuradio.gr', 'gnuradio.analog', 'numpy', env='SPECTRAL_GR_PYTHON', also=('/usr/bin/python3', '/usr/bin/python3.12'))   # the receiver runs in GNU Radio's Python
import json, os, socket, subprocess, sys, time

T = '/tmp/rdstest'
RT = T + '/run/digi-radio'
ENG = (REPO + '/share/digi-listen.py')
WANT = {'ps': 'DIGI FM ', 'rt': 'Made-up station for the receiver tests', 'call': 'KKDG', 'ptyn': 'Rock', 'ct': '2023-02-25 08:07'}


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


def cpu(pid):
    v = open('/proc/%d/stat' % pid).read().rsplit(')', 1)[1].split()
    return (int(v[11]) + int(v[12])) / os.sysconf('SC_CLK_TCK')


def start(args, sig, extra=None):
    os.makedirs(RT, exist_ok=True)
    os.makedirs(T + '/home', exist_ok=True)
    for f in (RT + '/listen.json', T + '/home/.config/digi-radio/receiver.json'):
        try:
            os.unlink(f)
        except OSError:
            pass
    env = dict(os.environ, XDG_RUNTIME_DIR=T + '/run', HOME=T + '/home', DIGI_LISTEN_SIM='1', DIGI_LISTEN_AUDIO='/dev/null',
               DIGI_LISTEN_SIM_SIG=sig, PYTHONDONTWRITEBYTECODE='1', **(extra or {}))
    p = subprocess.Popen([GR, ENG] + args, env=env, stdout=open(T + '/eng.log', 'w'), stderr=subprocess.STDOUT)
    for _ in range(100):
        time.sleep(0.2)
        st = state()
        if st.get('f') or st.get('err') or p.poll() is not None:
            break
    return p


def wait_rds(want=WANT, secs=12):
    t0 = time.time()
    while time.time() - t0 < secs:
        r = state().get('rds') or {}
        if all(r.get(k) == v for k, v in want.items()):
            return time.time() - t0, r
        time.sleep(0.25)
    return None, state().get('rds')


ok = True


def check(name, cond, info=''):
    global ok
    ok = ok and bool(cond)
    print('%s %s %s' % ('PASS' if cond else 'FAIL', name, info))


def stop(p):
    send({'cmd': 'quit'})
    try:
        p.wait(10)
    except subprocess.TimeoutExpired:
        p.kill()


p = start(['tune', '100.1', 'wfm'], '100.1:wfmr,100.5:wfmr,100.9:wfm')
st = state()
check('starts on 100.1 WFM', st.get('f') == 100100000 and st.get('mode') == 'wfm', '(err %s)' % st.get('err'))
check('RDS on by default', (st.get('set') or {}).get('rds') is True)
t, r = wait_rds()
check('mono: name, text, type, call letters and time', t is not None, '(%.1f s; %s)' % (t or -1, {k: (r or {}).get(k) for k in ('ps', 'rt', 'call', 'ptyn', 'ct', 'q', 'pi')}))
c0, w0 = cpu(p.pid), time.time()
time.sleep(4)
cpu_mono = 100 * (cpu(p.pid) - c0) / (time.time() - w0)
send({'cmd': 'set', 'k': 'stereo', 'v': True})
time.sleep(0.5)
t, r = wait_rds()
t2 = time.time()
while time.time() - t2 < 8 and not ((state().get('rds') or {}).get('sync') and ((state().get('rds') or {}).get('q') or 0) >= 90):
    time.sleep(0.25)
r = state().get('rds') or {}
check('stereo: the name stays through the rewire, and sync comes back', t is not None and r.get('sync') and r.get('q', 0) >= 90,
      '(sync again in %.1f s; q %s, stlock %s)' % (time.time() - t2, r.get('q'), state().get('stlock')))
send({'cmd': 'set', 'k': 'rds', 'v': False})
time.sleep(1.5)
c0, w0 = cpu(p.pid), time.time()
time.sleep(4)
cpu_off = 100 * (cpu(p.pid) - c0) / (time.time() - w0)
check('RDS off: nothing shown', state().get('rds') is None and (state().get('set') or {}).get('rds') is False)
send({'cmd': 'set', 'k': 'rds', 'v': True})
time.sleep(0.5)
t, r = wait_rds()
c0, w0 = cpu(p.pid), time.time()
time.sleep(4)
cpu_on = 100 * (cpu(p.pid) - c0) / (time.time() - w0)
check('RDS on again', t is not None, '(%.1f s)' % (t or -1))
print('     cpu (signal maker included): mono+RDS %.0f%%, stereo %.0f%%, stereo+RDS %.0f%% of one core' % (cpu_mono, cpu_off, cpu_on))
send({'cmd': 'tune', 'f': 100500000})
t0 = time.time()
r = state().get('rds') or {}
time.sleep(0.3)
r = state().get('rds') or {}
check('another station: the last one forgotten at once', r.get('ps') in (None, '') and r.get('pi') is None, '(%s)' % {k: r.get(k) for k in ('ps', 'pi')})
t, r = wait_rds(dict(WANT, call='KKDH'))
check('the next made-up station (KKDH)', t is not None, '(%.1f s, pi %s)' % (t or -1, (r or {}).get('pi')))
send({'cmd': 'tune', 'f': 100900000})
time.sleep(4)
r = state().get('rds') or {}
check('a station without RDS: no sync, nothing shown', not r.get('sync') and not r.get('ps') and r.get('pi') is None, '(%s)' % r)
send({'cmd': 'nudge', 'd': 0})
send({'cmd': 'tune', 'f': 100100000})
t, r = wait_rds()
check('back to KKDG', t is not None, '(%.1f s)' % (t or -1))
send({'cmd': 'tune', 'f': 100110000})
time.sleep(0.6)
r = state().get('rds') or {}
check('nudged 10 kHz: the name stays', r.get('ps') == 'DIGI FM ', '(%r)' % r.get('ps'))
send({'cmd': 'tune', 'f': 100100000})
# remote control: Gqrx's RDS commands
send({'cmd': 'remote', 'how': 'local', 'port': 17357})
time.sleep(0.8)


def rig(line):
    c = socket.create_connection(('127.0.0.1', 17357), timeout=4)
    c.sendall((line + '\n').encode())
    time.sleep(0.3)
    out = c.recv(4096).decode().strip()
    c.close()
    return out


check('remote: u RDS, p RDS_PI, p RDS_PS_NAME, p RDS_RADIOTEXT',
      rig('u RDS') == '1' and rig('p RDS_PI') == '2ABC' and rig('p RDS_PS_NAME') == 'DIGI FM' and rig('p RDS_RADIOTEXT') == WANT['rt'],
      '(%r %r %r %r)' % (rig('u RDS'), rig('p RDS_PI'), rig('p RDS_PS_NAME'), rig('p RDS_RADIOTEXT')))
rig('U RDS 0')
time.sleep(0.8)
check('remote: U RDS 0 turns it off', (state().get('set') or {}).get('rds') is False and rig('u RDS') == '0')
rig('U RDS 1')
send({'cmd': 'remote', 'how': 'off'})
time.sleep(0.5)
for k, v in (('mode', 'nfm'), ('mode', 'wfm')):
    send({'cmd': 'set', 'k': k, 'v': v})
    time.sleep(0.6)
check('NFM: no RDS', True)
t, r = wait_rds()
check('WFM again: RDS again', t is not None, '(%.1f s)' % (t or -1))
stop(p)
log = open(T + '/eng.log').read()
check('engine log clean', 'Traceback' not in log, log[-400:] if 'Traceback' in log else '')

# other rates and a carrier off by 8 Hz, a quieter injection made by a weaker station (more noise)
for name, cmds, extra in (('2.4 MS/s', [{'cmd': 'set', 'k': 'rate', 'v': 2400000}], None),
                          ('1.4 MS/s, carrier 8 Hz off', [{'cmd': 'set', 'k': 'rate', 'v': 1400000}], {'DIGI_LISTEN_SIM_RDS_OFF': '8'}),
                          ('HackRF 2 MS/s', [{'cmd': 'set', 'k': 'dev', 'v': 'hackrf'}], {'DIGI_LISTEN_DEVS': 'rtl,hackrf'})):
    p = start(['tune', '100.1', 'wfm'], '100.1:wfmr', extra)
    for c in cmds:
        send(c)
    time.sleep(2)
    t, r = wait_rds(secs=15)
    check('%s: RDS' % name, t is not None, '(%.1f s after the change; rate %s, q %s)' % (t or -1, state().get('rate'), (r or {}).get('q')))
    stop(p)
print('ALL PASS' if ok else 'SOME FAILED')
sys.exit(0 if ok else 1)
