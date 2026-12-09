# SPDX-License-Identifier: GPL-3.0-or-later
"""kisstnc: the kit pretending to be a TNC, so a program on another machine can hand it AX.25 frames.

WHAT KISS IS, and what was actually missing. KISS is the thin wrapper every packet program speaks to its
modem: a frame between two 0xC0 bytes, with 0xC0 and 0xDB escaped inside it, and a leading byte that says
which port and which command. That is the whole protocol - it carries AX.25 and knows nothing about it.
Job 400 built APRS transmit and left this one, correctly: "a port and a protocol rather than a frame, and
nothing has asked for it yet." stephenbuildsstuff asked for it on 1 Dec 2026.

WHAT THIS SHIPS. A KISS endpoint on the kit's own loopback that an external program connects to:

  * frames the program sends arrive here, are unwrapped, and are READ as AX.25 - the callsigns, the digipeater
    path and the text are shown on screen, so the operator can see exactly what the program asked to send;
  * frames can be pushed the other way, to the program, which is the half a receive TNC exists for;
  * and the parameter commands a program sends first (txdelay, persistence, slot time, full duplex, hardware)
    are accepted and shown rather than silently dropped, because a program that cannot set them often will
    not talk at all.

WHAT IT DOES NOT DO, stated because the gap matters. Nothing is transmitted: a frame handed to this endpoint
is read, counted and logged, and would go out through txlib - with the band guard, the time cap and the audit
log - when there is a transmit-capable radio on this kit. And it does not forward LIVE received traffic:
the APRS screen reads direwolf's decoded CSV log, which has the fields of a packet but not its bytes, so
rebuilding a faithful AX.25 frame from it is not possible. For live receive the honest answer is that
DIREWOLF IS ALREADY A KISS TNC - it has a KISS port of its own, and a program wanting the kit's received
traffic should be pointed at that rather than at a reimplementation of it here.

HOW IT IS CHECKED: kissutil, which ships with direwolf, is a KISS client written by somebody else. The test
starts this endpoint, points kissutil at it, drops a frame in kissutil's transmit directory, and requires the
callsigns, path and text to arrive here exactly; then it pushes a frame the other way and requires kissutil to
write out the same callsigns, path and text. Both directions, against an implementation we did not write.

ONE THING TO KNOW ABOUT THE SOCKET. It binds the loopback only (127.0.0.1) and it is OFF until someone turns
it on. A program on another machine does not reach it at all: Web Access carries the page, not this port. To use
it from elsewhere, forward the port yourself (ssh -L 8001:127.0.0.1:8001), which keeps the choice with you.
"""
import os
import re
import socket
import threading
import time

FEND, FESC, TFEND, TFESC = 0xC0, 0xDB, 0xDC, 0xDD
HOST = '127.0.0.1'
PORT = 8001                        # the conventional KISS-over-TCP port, which is what programs try first
MAX_FRAME = 1024                   # an AX.25 frame is 256 bytes of information plus addresses; this is ample
MAX_CLIENTS = 4
KEEP = 20                          # how many frames each way the screen remembers
CMDS = {0: 'data', 1: 'txdelay', 2: 'persistence', 3: 'slottime', 4: 'txtail', 5: 'fullduplex',
        6: 'hardware', 0x0F: 'return'}
RE_TNC2 = re.compile(r'^([A-Z0-9-]{1,9})>([A-Z0-9-]{1,9})((?:,[A-Z0-9*-]{1,9})*):(.*)$', re.S)


class Refused(Exception):
    """The request will not be served. Nothing is opened."""


def wrap(data, port=0, cmd=0):
    """One KISS frame: the type byte, the payload with 0xC0 and 0xDB escaped, between two 0xC0 bytes."""
    b = bytes(data)
    if len(b) > MAX_FRAME:
        raise Refused('a frame of %d bytes is more than this carries (%d)' % (len(b), MAX_FRAME))
    out = bytearray([FEND, ((int(port) & 0x0F) << 4) | (int(cmd) & 0x0F)])
    for v in b:
        if v == FEND:
            out += bytes([FESC, TFEND])
        elif v == FESC:
            out += bytes([FESC, TFESC])
        else:
            out.append(v)
    out.append(FEND)
    return bytes(out)


def unwrap(buf):
    """Every complete frame in a buffer, and whatever is left over.

    Returns ([(port, cmd, payload), ...], rest), where rest always begins with a delimiter so the next read
    can be appended to it and parsed the same way.

    A sender may put 0xC0 in front of every frame as well as behind it, so a stream has runs of them and the
    gap between two is an empty frame to be skipped. Skipping one by hand ate the frame AFTER it the first
    time round - the parameter command a program sends before it will talk, which is exactly the frame whose
    loss makes a program sit silent. Runs of delimiters are now consumed as a run, before a frame is read.
    """
    out = []
    rest = bytes(buf)
    a = rest.find(bytes([FEND]))
    if a < 0:
        return out, b''
    rest = rest[a:]                                 # anything before the first delimiter is not a frame
    while True:
        i = 0
        while i < len(rest) and rest[i] == FEND:
            i += 1
        if i >= len(rest):
            return out, bytes([FEND])               # only delimiters left: keep one, as the next opener
        rest = rest[i:]
        j = rest.find(bytes([FEND]))
        if j < 0:
            return out, bytes([FEND]) + rest        # a part frame, kept whole for the next read
        body, rest = rest[:j], rest[j:]
        t = body[0]
        data = bytearray()
        esc = False
        for v in body[1:]:
            if esc:
                data.append(FEND if v == TFEND else FESC if v == TFESC else v)
                esc = False
            elif v == FESC:
                esc = True
            else:
                data.append(v)
        out.append(((t >> 4) & 0x0F, t & 0x0F, bytes(data)))


def read_call(raw):
    """One AX.25 address field back into a callsign with its SSID, and whether it was the last one."""
    if len(raw) != 7:
        raise Refused('an AX.25 address is seven bytes')
    call = ''.join(chr(c >> 1) for c in raw[:6]).strip()
    ssid = (raw[6] >> 1) & 0x0F
    return (call + ('-%d' % ssid if ssid else ''), bool(raw[6] & 1), bool(raw[6] & 0x80))


def strip_fcs(frame):
    """A frame without its two-byte frame check, if it has one.

    KISS carries AX.25 WITHOUT the frame check - the modem is what adds it going out and removes it coming in.
    Our own builder (txmodes.ax25_frame) appends it, because it builds for the air, so a frame handed straight
    from there to here arrived with two extra bytes on the end of the text. They are recognised rather than
    chopped blindly: the check is recomputed over what is in front of them and the bytes are only removed when
    it matches.
    """
    b = bytes(frame)
    if len(b) < 17:
        return b
    try:
        import txmodes
        if int(txmodes.fcs(b[:-2])) == (b[-2] | (b[-1] << 8)):
            return b[:-2]
    except Exception:
        pass
    return b


def read_ax25(frame):
    """An AX.25 UI frame as its parts: who to, who from, the path, and the text."""
    b = strip_fcs(frame)
    if len(b) < 15:
        raise Refused('that is too short to be an AX.25 frame (%d bytes)' % len(b))
    addrs, i = [], 0
    while i + 7 <= len(b):
        call, last, hbit = read_call(b[i:i + 7])
        addrs.append((call, hbit))
        i += 7
        if last:
            break
        if len(addrs) > 10:
            raise Refused('more than ten addresses: that is not an AX.25 frame')
    if len(addrs) < 2 or i + 2 > len(b):
        raise Refused('that frame has no control and PID after its addresses')
    ctrl, pid = b[i], b[i + 1]
    info = b[i + 2:]
    return {'dest': addrs[0][0], 'source': addrs[1][0],
            'path': [c for c, _ in addrs[2:]],
            'digipeated': [c for c, h in addrs[2:] if h],
            'control': ctrl, 'pid': pid,
            'info': info.decode('utf-8', 'replace'),
            'ui': ctrl == 0x03 and pid == 0xF0, 'bytes': len(b)}


def tnc2(frame):
    """An AX.25 frame in the form every monitor prints: SOURCE>DEST,PATH:text."""
    r = read_ax25(frame)
    return '%s>%s%s:%s' % (r['source'], r['dest'],
                           (',' + ','.join(r['path'])) if r['path'] else '', r['info'])


def from_tnc2(text):
    """The inverse: a monitor line back into AX.25 bytes, through the same builder APRS transmit uses."""
    import txmodes
    m = RE_TNC2.match(str(text).strip())
    if not m:
        raise Refused('that is not a monitor line (SOURCE>DEST,PATH:text)')
    source, dest, path, info = m.group(1), m.group(2), m.group(3), m.group(4)
    hops = [p for p in path.split(',') if p]
    # without the frame check: that is what KISS carries (see strip_fcs)
    return strip_fcs(txmodes.ax25_frame(dest, source, info, path=[h.rstrip('*') for h in hops]))


class Server:
    """The endpoint itself: a thread with a loopback listener, counting both directions."""

    def __init__(self, port=PORT, host=HOST, on_frame=None):
        self.port, self.host, self.on_frame = int(port), str(host), on_frame
        self.sock = None
        self.clients = []
        self.lock = threading.Lock()
        self.running = False
        self.err = ''
        self.since = 0.0
        self.counts = {'in': 0, 'out': 0, 'bad': 0, 'params': 0, 'connected': 0}
        self.heard = []                      # what the program asked us to send
        self.sent = []                       # what we pushed to the program
        self.params = {}

    def start(self):
        if self.running:
            return False, 'the KISS endpoint is already open on %s:%d' % (self.host, self.port)
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            s.bind((self.host, self.port))
            s.listen(MAX_CLIENTS)
            s.settimeout(0.5)
        except OSError as exc:
            self.err = 'could not open %s:%d (%s)' % (self.host, self.port, str(exc)[:50])
            return False, self.err
        self.sock, self.running, self.err, self.since = s, True, '', time.time()
        threading.Thread(target=self._accept, daemon=True).start()
        return True, 'KISS endpoint open on %s:%d' % (self.host, self.port)

    def stop(self):
        self.running = False
        with self.lock:
            socks = list(self.clients)
            self.clients = []
        for c in socks:
            try:
                c.close()
            except OSError:
                pass
        if self.sock:
            try:
                self.sock.close()
            except OSError:
                pass
        self.sock = None
        return True, 'KISS endpoint closed'

    def _accept(self):
        while self.running and self.sock:
            try:
                c, _ = self.sock.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            with self.lock:
                if len(self.clients) >= MAX_CLIENTS:
                    try:
                        c.close()
                    except OSError:
                        pass
                    continue
                self.clients.append(c)
                self.counts['connected'] += 1
            threading.Thread(target=self._serve, args=(c,), daemon=True).start()

    def _serve(self, c):
        buf = b''
        c.settimeout(0.5)
        try:
            while self.running:
                try:
                    chunk = c.recv(4096)
                except socket.timeout:
                    continue
                except OSError:
                    break
                if not chunk:
                    break
                buf += chunk
                frames, buf = unwrap(buf)
                if len(buf) > MAX_FRAME * 4:
                    buf = b''                      # a sender that never sends 0xC0 is not speaking KISS
                for port, cmd, data in frames:
                    self._got(port, cmd, data)
        finally:
            with self.lock:
                if c in self.clients:
                    self.clients.remove(c)
            try:
                c.close()
            except OSError:
                pass

    def _got(self, port, cmd, data):
        with self.lock:
            if cmd != 0:
                self.counts['params'] += 1
                self.params[CMDS.get(cmd, 'cmd%d' % cmd)] = (data.hex() if cmd == 6 else
                                                             (data[0] if data else None))
                return
            self.counts['in'] += 1
        row = {'at': round(time.time(), 1), 'port': port, 'bytes': len(data)}
        try:
            row['read'] = tnc2(data)
            row.update({k: v for k, v in read_ax25(data).items() if k in ('source', 'dest', 'path', 'ui')})
        except Exception as exc:
            with self.lock:
                self.counts['bad'] += 1
            row['err'] = str(exc)[:70]
        with self.lock:
            self.heard = ([row] + self.heard)[:KEEP]
        if self.on_frame:
            try:
                self.on_frame(row, data)
            except Exception:
                pass

    def push(self, frame, port=0):
        """Hand a frame to every connected program. Returns how many got it."""
        b = wrap(frame, port=port, cmd=0)
        with self.lock:
            socks = list(self.clients)
        n = 0
        for c in socks:
            try:
                c.sendall(b)
                n += 1
            except OSError:
                pass
        if n:
            with self.lock:
                self.counts['out'] += 1
                try:
                    self.sent = ([{'at': round(time.time(), 1), 'read': tnc2(frame),
                                   'bytes': len(frame), 'to': n}] + self.sent)[:KEEP]
                except Exception:
                    self.sent = ([{'at': round(time.time(), 1), 'read': '(%d bytes)' % len(frame),
                                   'bytes': len(frame), 'to': n}] + self.sent)[:KEEP]
        return n

    def state(self):
        with self.lock:
            return {'running': self.running, 'host': self.host, 'port': self.port,
                    'clients': len(self.clients), 'counts': dict(self.counts), 'err': self.err,
                    'since': round(self.since, 1), 'heard': list(self.heard), 'sent': list(self.sent),
                    'params': dict(self.params)}


def have_kissutil():
    from shutil import which
    return bool(which('kissutil'))


def check_kiss(port=8099, timeout=25):
    """Both directions against kissutil, which we did not write. Returns what each direction carried."""
    import shutil
    import subprocess
    import tempfile
    if not have_kissutil():
        raise Refused('kissutil is not on this kit, so the KISS endpoint cannot be checked against it')
    d = tempfile.mkdtemp(prefix='digi-kiss-')
    txd, rxd = os.path.join(d, 'tx'), os.path.join(d, 'rx')
    os.makedirs(txd)
    os.makedirs(rxd)
    srv = Server(port=port)
    okay, msg = srv.start()
    if not okay:
        shutil.rmtree(d, ignore_errors=True)
        raise Refused(msg)
    proc = None
    try:
        proc = subprocess.Popen(['kissutil', '-h', HOST, '-p', str(port), '-f', txd, '-o', rxd],
                                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        t0 = time.time()
        while time.time() - t0 < timeout and not srv.state()['clients']:
            time.sleep(0.2)
        connected = bool(srv.state()['clients'])
        # the program's direction: drop a frame in kissutil's transmit directory
        line = 'N0CALL-7>APZDGI,WIDE1-1:kiss from the program'
        with open(os.path.join(txd, 'one.txt'), 'w', encoding='utf-8') as fh:
            fh.write(line + '\n')
        got = None
        t0 = time.time()
        while time.time() - t0 < timeout:
            h = srv.state()['heard']
            if h:
                got = h[0]
                break
            time.sleep(0.2)
        # our direction: push a frame and let kissutil write it out
        import txmodes
        back = 'W5XYZ-1>APZDGI,WIDE2-1:kiss to the program'
        frame = from_tnc2(back)
        pushed = srv.push(frame)
        wrote = ''
        t0 = time.time()
        while time.time() - t0 < timeout:
            names = sorted(os.listdir(rxd))
            if names:
                with open(os.path.join(rxd, names[0]), encoding='utf-8', errors='replace') as fh:
                    wrote = fh.read().strip()
                break
            time.sleep(0.2)
        return {'ran': True, 'connected': connected, 'sent_line': line, 'heard': got,
                'in_match': bool(got and got.get('read') == line),
                'pushed_line': back, 'pushed_to': pushed, 'wrote': wrote,
                'out_match': back in wrote.replace('\n', ' '),
                'counts': srv.state()['counts']}
    finally:
        if proc is not None:
            try:
                proc.terminate()
                proc.wait(timeout=5)
            except Exception:
                pass
        srv.stop()
        shutil.rmtree(d, ignore_errors=True)


def words(r):
    """One line for the screen."""
    if not r or not r.get('ran'):
        return 'the check did not run'
    parts = []
    parts.append('kissutil connected' if r.get('connected') else 'kissutil did NOT connect')
    parts.append('what it sent arrived exactly (%s)' % r['sent_line'] if r.get('in_match')
                 else 'what it sent did NOT arrive as built (%s)' % ((r.get('heard') or {}).get('read')
                                                                     or 'nothing'))
    parts.append('what we pushed came out of it exactly' if r.get('out_match')
                 else 'what we pushed did NOT come out of it (%s)' % (r.get('wrote') or 'nothing')[:60])
    return '. '.join(parts) + '.'
