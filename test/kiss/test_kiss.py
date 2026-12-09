# SPDX-License-Identifier: GPL-3.0-or-later
"""The KISS endpoint, both directions, against kissutil - a client that ships with direwolf and that we did
not write. The framing arithmetic is checked on its own first, because an escaping bug is invisible until a
frame happens to contain 0xC0."""
import os
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the checkout this test is in
import os, sys
sys.path.insert(0, (REPO + '/share'))
import kisstnc as k
import txmodes
ok = True


def check(n, c, i=''):
    global ok
    ok = ok and bool(c)
    print(('PASS ' if c else 'FAIL ') + n + (' | ' + str(i) if i != '' else ''))


def refused(fn):
    try:
        fn()
        return ''
    except k.Refused as exc:
        return str(exc)


# ---------------------------------------------------------------- the framing, on its own
check('a frame is wrapped in 0xC0 with a type byte', k.wrap(b'ab') == bytes([0xC0, 0x00]) + b'ab' + bytes([0xC0]))
check('the port and command go in the type byte', k.wrap(b'', port=9, cmd=6)[1] == 0x96, hex(k.wrap(b'', 9, 6)[1]))
check('0xC0 inside a frame is escaped', k.wrap(bytes([0xC0])) == bytes([0xC0, 0, 0xDB, 0xDC, 0xC0]))
check('0xDB inside a frame is escaped', k.wrap(bytes([0xDB])) == bytes([0xC0, 0, 0xDB, 0xDD, 0xC0]))
for payload in (b'', b'a', bytes(range(256)), bytes([0xC0] * 8), bytes([0xDB, 0xC0, 0xDB, 0xDC])):
    frames, rest = k.unwrap(k.wrap(payload))
    # the leftover always begins with a delimiter, so the next read can be appended to it and parsed again
    check('a payload of %d bytes round-trips' % len(payload),
          frames == [(0, 0, payload)] and rest in (b'', bytes([k.FEND])), (frames, rest))
frames, rest = k.unwrap(k.wrap(b'one') + k.wrap(b'two') + bytes([0xC0, 0]) + b'half')
check('several frames come out of one buffer', [f[2] for f in frames] == [b'one', b'two'],
      [f[2] for f in frames])
check('...and a part frame is kept for the next read', rest.endswith(b'half'), rest)
check('a frame bigger than the limit is refused', 'more than this carries' in refused(lambda: k.wrap(b'x' * 2000)))

# ---------------------------------------------------------------- AX.25, read back out of what we build
f = txmodes.ax25_frame('APZDGI', 'N0CALL-7', 'hello', path=['WIDE1-1'])
r = k.read_ax25(f)
check('an AX.25 frame reads back: who from', r['source'] == 'N0CALL-7', r['source'])
check('...who to', r['dest'] == 'APZDGI', r['dest'])
check('...the path', r['path'] == ['WIDE1-1'], r['path'])
check('...the text', r['info'] == 'hello', r['info'])
check('...and that it is a UI frame', r['ui'] is True, (hex(r['control']), hex(r['pid'])))
check('a monitor line is built from it', k.tnc2(f) == 'N0CALL-7>APZDGI,WIDE1-1:hello', k.tnc2(f))
check('...and a monitor line round-trips through the builder',
      k.tnc2(k.from_tnc2('W5XYZ-1>APZDGI,WIDE2-1:text here')) == 'W5XYZ-1>APZDGI,WIDE2-1:text here',
      k.tnc2(k.from_tnc2('W5XYZ-1>APZDGI,WIDE2-1:text here')))
check('a digipeated hop keeps its callsign and drops the star',
      k.read_ax25(k.from_tnc2('A1B>APRS,WIDE1-1*:x'))['path'] == ['WIDE1-1'])
check('something that is not a monitor line is refused',
      'not a monitor line' in refused(lambda: k.from_tnc2('nonsense')))
check('something too short to be AX.25 is refused', 'too short' in refused(lambda: k.read_ax25(b'abc')))

# ---------------------------------------------------------------- the endpoint
srv = k.Server(port=8098)
okay, msg = srv.start()
check('the endpoint opens on the loopback', okay and srv.state()['running'], msg)
check('...on 127.0.0.1 and nothing else', srv.state()['host'] == '127.0.0.1', srv.state()['host'])
again, msg2 = srv.start()
check('...and will not open twice', again is False and 'already open' in msg2, msg2)
import socket
c = socket.create_connection(('127.0.0.1', 8098), timeout=5)
c.sendall(k.wrap(f))
c.sendall(k.wrap(bytes([30]), cmd=1))            # txdelay, which a program sets before it talks
import time
for _ in range(50):
    if srv.state()['heard'] and srv.state()['counts']['params']:
        break
    time.sleep(0.1)
st = srv.state()
check('a frame sent to it is read as AX.25', st['heard'] and st['heard'][0]['read'] ==
      'N0CALL-7>APZDGI,WIDE1-1:hello', st['heard'][:1])
check('...and counted', st['counts']['in'] == 1, st['counts'])
check('a parameter command is kept rather than dropped', st['params'].get('txdelay') == 30, st['params'])
check('...and counted separately from frames', st['counts']['params'] == 1, st['counts'])
n = srv.push(k.from_tnc2('W5XYZ>APRS:pushed'))
check('a frame can be pushed to the program', n == 1, n)
got = b''
c.settimeout(3)
for _ in range(20):
    try:
        got += c.recv(4096)
    except socket.timeout:
        break
    if got.count(bytes([0xC0])) >= 2:
        break
frames, _ = k.unwrap(got)
check('...and arrives there as a KISS frame', frames and k.tnc2(frames[0][2]) == 'W5XYZ>APRS:pushed',
      [k.tnc2(x[2]) for x in frames][:2] if frames else got[:40])
c.close()
srv.stop()
check('the endpoint closes', not srv.state()['running'])

# ---------------------------------------------------------------- kissutil, which we did not write
if not k.have_kissutil():
    print('SKIP kissutil is not here, so the independent check cannot run')
else:
    r = k.check_kiss(port=8097)
    check('kissutil connects to our endpoint', r['connected'] is True, r)
    check('what kissutil sent arrived here exactly', r['in_match'] is True,
          (r.get('heard') or {}).get('read'))
    check('what we pushed came out of kissutil exactly', r['out_match'] is True, r.get('wrote'))
    check('...and the line for the screen says both', 'arrived exactly' in k.words(r)
          and 'came out of it exactly' in k.words(r), k.words(r))

print('ALL PASS' if ok else 'SOME FAILED')
sys.exit(0 if ok else 1)
