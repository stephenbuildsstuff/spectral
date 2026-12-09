# SPDX-License-Identifier: GPL-3.0-or-later
"""A number that is not a number must not stop the receiver or its remote-control port (review, 9 Dec 2026).

JSON carries infinity (1e999 reads back as inf) and int(round(inf)) raises OverflowError, which neither command loop
caught: one such "tune" ended the receiver, and "F inf" on the rigctl port ended remote control for every client
while the page went on showing it as on. This starts the real receiver with its made-up radio (DIGI_LISTEN_FAKE=1,
nothing is opened) and sends both. Run: python3 test/review/test_listen_numbers.py
"""
import json
import os
import socket
import subprocess
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
ENGINE = os.path.join(ROOT, 'share', 'digi-listen.py')
ok = True


def check(name, cond, detail=''):
    global ok
    ok = ok and bool(cond)
    print('%s %s%s' % ('PASS' if cond else 'FAIL', name, '' if cond else '  <- %s' % (detail,)))


def free_port():
    s = socket.socket()
    s.bind(('127.0.0.1', 0))
    p = s.getsockname()[1]
    s.close()
    return p


d = tempfile.mkdtemp(prefix='spectral-listen-')
rt = os.path.join(d, 'rt')
os.makedirs(os.path.join(rt, 'digi-radio'))
env = dict(os.environ, HOME=d, XDG_RUNTIME_DIR=rt, DIGI_LISTEN_FAKE='1', DIGI_LISTEN_DEVS='rtl')
proc = subprocess.Popen([sys.executable, ENGINE, 'tune', '162.55'], env=env, stdout=subprocess.DEVNULL,
                        stderr=open(os.path.join(d, 'err.log'), 'w'))
sock_path, state_path = os.path.join(rt, 'digi-radio', 'listen.sock'), os.path.join(rt, 'digi-radio', 'listen.json')


def send(obj):
    s = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
    s.sendto(json.dumps(obj).encode(), sock_path)
    s.close()


def state():
    for _ in range(20):
        try:
            return json.load(open(state_path))
        except (OSError, ValueError):
            time.sleep(0.1)
    return {}


def rig(port, line, wait=2.0):
    s = socket.create_connection(('127.0.0.1', port), timeout=3)
    s.settimeout(wait)
    try:
        s.sendall(line.encode() + b'\n')
        try:
            return s.recv(200).decode().strip()
        except socket.timeout:
            return None
    finally:
        s.close()


try:
    for _ in range(100):
        if os.path.exists(sock_path) and state().get('f'):
            break
        time.sleep(0.1)
    check('the receiver started on its made-up radio', proc.poll() is None and state().get('f') == 162550000, state().get('f'))

    # JSON text exactly as a page or a phone could send it: json.loads turns 1e999 into inf
    for label, text in (('tune to 1e999', '{"cmd":"tune","f":1e999}'), ('tune to -1e999 MHz', '{"cmd":"tune","mhz":-1e999}'),
                        ('nudge by 1e999', '{"cmd":"nudge","d":1e999}'), ('volume NaN', '{"cmd":"set","k":"vol","v":NaN}'),
                        ('a list holding infinity', '{"cmd":"group","g":{"id":"x","kind":"list","items":[{"n":"a","f":1e999}]}}')):
        send(json.loads(text))
        time.sleep(0.5)
        st = state()
        check('%s: the receiver is still running and says the command was bad' % label,
              proc.poll() is None and 'bad command' in str(st.get('err')) and st.get('f') == 162550000, (proc.poll(), st.get('err'), st.get('f')))
    send({'cmd': 'tune', 'f': 146520000})
    time.sleep(0.6)
    check('...and an ordinary tune still works afterwards', state().get('f') == 146520000, state().get('f'))

    port = free_port()
    send({'cmd': 'remote', 'how': 'local', 'port': port})
    for _ in range(40):
        if (state().get('remote') or {}).get('rig') == 'local':
            break
        time.sleep(0.1)
    check('remote control answers', rig(port, 'f') == '146520000', rig(port, 'f'))
    for bad in ('F inf', 'F -inf', 'F nan', 'L AF 1e5', 'L SQL nan', 'F 1e400'):
        r = rig(port, bad)
        check('rigctl "%s" is answered, not fatal' % bad, r is not None and r.startswith('RPRT'), r)
    check('remote control still answers a new connection after all of them', rig(port, 'f') == '146520000', rig(port, 'f'))
    check('the receiver never stopped', proc.poll() is None, open(os.path.join(d, 'err.log')).read()[-300:])
finally:
    proc.terminate()
    try:
        proc.wait(5)
    except subprocess.TimeoutExpired:
        proc.kill()
    import shutil
    shutil.rmtree(d, ignore_errors=True)
print('ALL PASS' if ok else 'SOME FAILED')
sys.exit(0 if ok else 1)
