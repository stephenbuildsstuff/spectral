# SPDX-License-Identifier: GPL-3.0-or-later
"""Job 362 (off the kit): digi-presence-listen v3 with a stand-in HCI socket and a made-up clock. It scans all the time
with no phone link, half the time when the keeper says "linked", pauses while "connecting" (but not on a stale file), sets
its scan up again after 10 s without a beacon (as when the kernel switched it off), keeps passing beacons on, and switches
scanning off when its input closes. The v1/v2 output stays as it was."""
import os
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the checkout this test is in
import importlib.machinery, importlib.util, io, json, os, struct, sys, tempfile, time, types
ok = True
def check(n, c, i=''):
    global ok; ok = ok and bool(c); print(('PASS ' if c else 'FAIL ') + n + (' ' + str(i) if i != '' else ''))
loader = importlib.machinery.SourceFileLoader('listen', (REPO + '/bin/digi-presence-listen'))
spec = importlib.util.spec_from_loader('listen', loader); L = importlib.util.module_from_spec(spec); loader.exec_module(L)

# scan_mode from the keeper's file
d = tempfile.mkdtemp(); f = os.path.join(d, 'bt-link')
check('no file: all the time', L.scan_mode(f) == 'full')
open(f, 'w').write('linked\n'); check('"linked": half the time', L.scan_mode(f) == 'half')
open(f, 'w').write('connecting\n'); check('"connecting" (fresh): paused', L.scan_mode(f) == 'off')
check('"connecting" written 31 s ago: all the time again (the keeper may have died)', L.scan_mode(f, now=time.time() + 31) == 'full')
open(f, 'w').write('idle\n'); check('"idle": all the time', L.scan_mode(f) == 'full')
open(f, 'w').write('x' * 500); check('garbage: all the time', L.scan_mode(f) == 'full')

# the main loop with a stand-in socket, stdin and clock
class Clock:
    t = 1000.0
clk = Clock()
def adv(addr):
    data = b'\x02\x01\x06'
    body = bytes([0x00, 0x01]) + bytes(addr[::-1]) + bytes([len(data)]) + data + struct.pack('b', -60)
    p = bytes([0x02, 1]) + body
    return bytes([0x04, 0x3E, len(p)]) + p
class Sock:
    def __init__(s, *a): s.sent, s.queue = [], []
    def bind(s, *a): pass
    def setsockopt(s, *a): pass
    def send(s, b): s.sent.append((round(clk.t, 1), b))
    def recv(s, n): return s.queue.pop(0)
    def close(s): pass
sock = Sock()
script = []                                                     # (from time, to time, beacons on?, state file)
def state_at(t):
    for a, b, beac, st in script:
        if a <= t < b:
            return beac, st
    return False, None
class Stdin:
    def readline(self): return ''                                # EOF: the display went away
stdin = Stdin()
END = 1100.0
def fake_select(r, w, x, timeout):
    clk.t += 0.5
    beac, st = state_at(clk.t)
    if st is None:
        if os.path.exists(f): os.remove(f)
    else:
        if not os.path.exists(f) or open(f).read().strip() != st:
            open(f, 'w').write(st + '\n')
        os.utime(f, (clk.t, clk.t))
    if clk.t >= END:
        return [stdin], [], []
    if beac:
        sock.queue.append(adv(bytes([0xaa, 1, 2, 3, 4, 5])))
        return [sock], [], []
    return [], [], []
outs = []
L.socket = types.SimpleNamespace(socket=lambda *a: sock, AF_BLUETOOTH=31, SOCK_RAW=3, BTPROTO_HCI=1, SOL_HCI=0, HCI_FILTER=2)
L.select = types.SimpleNamespace(select=fake_select)
L.time = types.SimpleNamespace(time=lambda: clk.t, sleep=lambda s: None)
L.sys = types.SimpleNamespace(stdin=stdin, stdout=io.StringIO(), exit=sys.exit)
L.signal = types.SimpleNamespace(signal=lambda *a: None, SIGINT=2, SIGTERM=15, default_int_handler=None)
L.out = lambda o: outs.append((round(clk.t, 1), o))
L.wifi = lambda: None
L.LINK = f
L.scan_mode.__defaults__ = (f, None)
script[:] = [(0, 1020, True, None),            # no phone link, beacons
             (1020, 1040, True, 'linked'),     # the phone linked
             (1040, 1050, True, 'connecting'), # rejoining
             (1050, 1060, True, None),         # link gone
             (1060, 1080, False, None),        # the kernel switched the scan off: no beacons for 20 s
             (1080, 1100, True, None)]
L.main()
def scans():
    """[(time, 'off' | window)] from the HCI commands sent."""
    res, pending = [], None
    for t, b in sock.sent:
        ocf = struct.unpack('<H', b[1:3])[0] & 0x3FF
        if ocf == 0x000B:
            pending = struct.unpack('<BHHBB', b[4:])[2]
        elif ocf == 0x000C:
            res.append((t, ('on %d ms' % (pending * 0.625)) if b[4] == 1 else 'off'))
    return res
sc = scans()
ons = [(t, s) for t, s in sc if s != 'off']
check('starts scanning all the time (100 ms of 100 ms), passive', ons[0] == (1000.0, 'on 100 ms') and all(b[4 + 0] == 0 for t, b in sock.sent if (struct.unpack('<H', b[1:3])[0] & 0x3FF) == 0x0B), ons[:3])
check('the phone linked: half the time (50 ms of 100) within 2 s', any(1020 <= t <= 1022.5 and s == 'on 50 ms' for t, s in ons), ons)
check('rejoining: scanning paused (no "on" while connecting)', not any(1040.5 < t < 1050 for t, s in ons) and any(1040 <= t <= 1042.5 and s == 'off' for t, s in sc), [x for x in sc if 1038 < x[0] < 1052])
check('link gone: all the time again', any(1050 <= t <= 1052.5 and s == 'on 100 ms' for t, s in ons))
heal = [t for t, s in ons if 1060 < t < 1080]
check('no beacon for 10 s: set up again (and again 10 s later while still quiet)', len(heal) >= 1 and 1070 <= heal[0] <= 1073, heal)
check('...and not while beacons come in', not any(1000 < t < 1020 or 1081 < t < 1100 for t, s in ons), ons)
infos = [o['n'] for t, o in outs if o['k'] == 'info']
check('its notes all start with "listening" (the radar shows none of them)', infos and all(n.startswith('listening') for n in infos), infos)
check('...and say so: half the time, paused, set up again', any('half the time' in n for n in infos) and any('paused' in n for n in infos) and any('set up again 1 times' in n for n in infos), infos)
bl = [o for t, o in outs if o['k'] == 'ble']
check('beacons still passed on as before (v2 fields)', bl and set(bl[0]) == {'k', 'a', 'r', 'n', 't', 'at', 'e', 'd'} and bl[0]['a'] == 'aa:01:02:03:04:05', bl[0] if bl else None)
check('input closed: scanning switched off last', sc[-1][1] == 'off' and sc[-1][0] >= END)
# v3.1: a real process, started with SIGINT ignored (as the page server does), stops on SIGTERM and on SIGINT with
# scanning switched off last
import signal, subprocess, textwrap
child = textwrap.dedent(("""
    import importlib.machinery, importlib.util, json, sys, time, types
    loader = importlib.machinery.SourceFileLoader('listen', '""" + REPO + """/bin/digi-presence-listen')
    spec = importlib.util.spec_from_loader('listen', loader); L = importlib.util.module_from_spec(spec); loader.exec_module(L)
    sent = []
    class Sock:
        def bind(s, *a): pass
        def setsockopt(s, *a): pass
        def send(s, b): sent.append(b.hex()); open(sys.argv[1], 'w').write(json.dumps(sent))
        def recv(s, n): return b''
    L.socket = types.SimpleNamespace(socket=lambda *a: Sock(), AF_BLUETOOTH=31, SOCK_RAW=3, BTPROTO_HCI=1, SOL_HCI=0, HCI_FILTER=2)
    L.select = types.SimpleNamespace(select=lambda r, w, x, t: (time.sleep(0.2), ([], [], []))[1])
    L.out = lambda o: None
    L.wifi = lambda: None
    L.scan_mode.__defaults__ = ('/nonexistent', None)
    L.main()
"""))
for sig, name in ((signal.SIGTERM, 'SIGTERM'), (signal.SIGINT, 'SIGINT')):
    log = tempfile.mktemp()
    pr = subprocess.Popen([sys.executable, '-c', child, log], preexec_fn=lambda: signal.signal(signal.SIGINT, signal.SIG_IGN))
    time.sleep(1.0)
    pr.send_signal(sig)
    try:
        rc = pr.wait(5)
    except subprocess.TimeoutExpired:
        pr.kill(); rc = 'still running'
    sent = json.load(open(log)) if os.path.exists(log) else []
    check('started with SIGINT ignored, stops on %s with scanning switched off last' % name, rc == 0 and sent and sent[-1] == '010c200200' + '00', (rc, sent[-2:]))
print('ALL PASS' if ok else 'SOME FAILED'); sys.exit(0 if ok else 1)
