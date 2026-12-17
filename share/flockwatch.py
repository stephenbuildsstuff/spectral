# SPDX-License-Identifier: GPL-3.0-or-later
"""digi-flock: the radar's Flock probe watch. Listen only: it never transmits.

It puts the built-in Wi-Fi into monitor mode (digi-monitor start; the Wi-Fi leaves its network), hops 2.4 GHz channels
1/6/11 with 5 GHz 149/157 now and then (Monitor: 36/44 too), and reads the management frames it hears. Only frames that match a Flock
signature (flocksig) are passed on; every other frame is dropped as it arrives. Nothing is stored. It stops when its
input says "stop" or closes (the radar stopped or the radio app ended), or after 60 minutes, and switches monitor mode
off again if it was the one that switched it on.

  digi-flock run [--dwell SECS] [--max SECS] [--all]   as root (the radio app: sudo -n digi-flock run); JSON lines:
        {"k":"state","s":"starting|on|stopping|off","n":"..."}  {"k":"info","n":"..."}
        {"k":"rate","n":frames a second,"ch":channel now,"hop":[the channels it was on in the last 5 seconds]}
        {"k":"hit","a":address,"s":score,"lv":"low|probable|high","why":[[text,points],...],"r":dBm,"ch":channel,
         "src":"probe|beacon|answer","n":network name}
        with --all (or "all on" on its input; "all off" ends it), also every device it hears, once a second each:
        {"k":"dev","a":address,"r":dBm,"ch":channel,"t":"ap|client|device","n":network name (access points only),
         "w":{"maker","model","modelno","name","type","serial","state","ver","locked"} (its own WPS description; a
         client's also its Wi-Fi Direct name; serial numbers of access points only; never a UUID),
         "v":[the OUIs of its vendor tags], "x":{what an access point's beacons say about its network: the same keys as
         the scan's list, plus pmf, dtim, up, rm, ft, btm, iw, inet, mbssid, hs20, mbo, owet},
         "p":[the network names a client asks for], "b":the access point a client talks to, "cs":[its Wi-Fi standards],
         "fc":frames heard from it since its last line} -- each sent when it is new or changes
        -- what devices broadcast about themselves, from the frames' headers and management elements only: never any
        content (Monitor, 18 Nov 2026; the details added in jobs 356-358: probe names, the network a
        device is on, device names and access points' serial numbers, on screen only)
  digi-flock status                             whether a watch is running

The radio must be free: not the Wi-Fi sniffer, Kismet, a Wi-Fi audit tool or Wi-Fi sensing."""
import json
import os
import re
import signal
import socket
import subprocess
import sys
import threading
import time
if os.path.dirname(os.path.realpath(__file__)) not in sys.path:     # loaded by its path (a test): its folder too
    sys.path.append(os.path.dirname(os.path.realpath(__file__)))
import digiconf  # noqa: E402  (where this install is, and whose desktop it serves)

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import flocksig as F  # noqa: E402
try:                                      # pwngrid's beacon sender, which only a monitor-mode reader can see
    import devsigs as DS  # noqa: E402
except Exception:
    DS = None

MON = os.environ.get('DIGI_FLOCK_MON') or 'wlan0mon'
MONITOR_TOOL = digiconf.helper('digi-monitor')       # not part of Spectral
FAKE = os.environ.get('DIGI_FLOCK_FAKE')                 # tests only: hex frames from a file instead of the radio
HOP = (1, 6, 11, 1, 6, 11, 149, 157)                     # 2.4 GHz three times as often as 5 GHz
HOP_ALL = (1, 6, 11, 36, 1, 6, 11, 149, 1, 6, 11, 44, 1, 6, 11, 157)   # Monitor: 5 GHz 36/44 too (common router defaults)
WPS_OUI = b'\x00\x50\xf2\x04'                          # the WPS element (Microsoft's OUI, type 4)
WPS_ATTR = {0x1021: 'maker', 0x1023: 'model', 0x1024: 'modelno', 0x1011: 'name'}   # never 0x1047 (UUID)
P2P_OUI = b'\x50\x6f\x9a\x09'                          # Wi-Fi Direct (P2P): its Device Info names the device
CIPHER = {1: 'WEP-40', 2: 'TKIP', 4: 'CCMP', 5: 'WEP-104', 6: 'AES-128-CMAC', 8: 'GCMP', 9: 'GCMP-256', 10: 'CCMP-256',
          11: 'BIP-GMAC-128', 12: 'BIP-GMAC-256', 13: 'BIP-CMAC-256'}
AKM = {1: 'IEEE 802.1X', 2: 'PSK', 3: 'FT/IEEE 802.1X', 4: 'FT/PSK', 5: 'IEEE 802.1X/SHA-256', 6: 'PSK/SHA-256', 7: 'TDLS/TPK',
       8: 'SAE', 9: 'FT/SAE', 11: 'IEEE 802.1X/SUITE-B', 12: 'IEEE 802.1X/SUITE-B-192', 13: 'FT/IEEE 802.1X/SHA-384',
       14: 'FILS/SHA-256', 15: 'FILS/SHA-384', 16: 'FT/FILS/SHA-256', 17: 'FT/FILS/SHA-384', 18: 'OWE', 24: 'SAE-EXT-KEY',
       25: 'FT/SAE-EXT-KEY'}
CAPS = ('ESS', 'IBSS', 'CfPollable', 'CfPollReq', 'Privacy', 'ShortPreamble', 'PBCC', 'ChannelAgility', 'SpectrumMgmt', 'QoS',
        'ShortSlotTime', 'APSD', 'RadioMeasure', 'DSSS-OFDM', 'DelayedBACK', 'ImmediateBACK')


def text(b, n=32):
    """A broadcast name as text: control characters out, spaces tidied, n characters at most."""
    return re.sub(r'\s+', ' ', re.sub(r'[\x00-\x1f\x7f]', ' ', b.decode('utf-8', 'replace'))).strip()[:n]


def wps(elements, ap=True):
    """A device's own WPS description: maker, model name and number, device name, primary device type ("6-0050f204-1"),
    setup state, version, setup locked; an access point's serial number (stephenbuildsstuff: job 358). Never the UUID; never a
    client's serial number. {} when it sends none of these."""
    body = b''.join(v[4:] for t, v in elements if t == 221 and v[:4] == WPS_OUI)   # a long one comes in pieces
    out, i = {}, 0
    while i + 4 <= len(body):
        at, ln = int.from_bytes(body[i:i + 2], 'big'), int.from_bytes(body[i + 2:i + 4], 'big')
        val = body[i + 4:i + 4 + ln]
        if len(val) < ln:
            break
        if at in WPS_ATTR or (at == 0x1042 and ap):
            v = text(val)
            if v:
                out[WPS_ATTR.get(at, 'serial')] = v
        elif at == 0x1054 and ln == 8:
            out['type'] = '%d-%s-%d' % (int.from_bytes(val[:2], 'big'), val[2:6].hex(), int.from_bytes(val[6:8], 'big'))
        elif at == 0x1044 and ln == 1 and val[0] in (1, 2):
            out['state'] = 'configured' if val[0] == 2 else 'not configured'
        elif at == 0x104A and ln == 1:
            out.setdefault('ver', '%d.%d' % (val[0] >> 4, val[0] & 15))
        elif at == 0x1049 and val[:3] == b'\x00\x37\x2a' and len(val) >= 6 and val[3] == 0 and val[4] == 1:
            out['ver'] = '%d.%d' % (val[5] >> 4, val[5] & 15)      # the Wi-Fi Alliance's Version2 (WPS 2.0)
        elif at == 0x1057 and ln == 1 and ap:
            out['locked'] = 'yes' if val[0] else 'no'
        i += 4 + ln
    return out


def p2p_name(elements):
    """The device name a Wi-Fi Direct device (many phones) sends in its probes, or ''."""
    body = b''.join(v[4:] for t, v in elements if t == 221 and v[:4] == P2P_OUI)
    i = 0
    while i + 3 <= len(body):
        at, ln = body[i], int.from_bytes(body[i + 1:i + 3], 'little')
        val = body[i + 3:i + 3 + ln]
        if len(val) < ln:
            break
        if at == 13 and ln >= 17:                        # Device Info: address 6, config methods 2, type 8, n types 1
            j = 17 + 8 * val[16]
            if j + 4 <= len(val) and val[j:j + 2] == b'\x10\x11':
                return text(val[j + 4:j + 4 + int.from_bytes(val[j + 2:j + 4], 'big')])
        i += 3 + ln
    return ''


def suites(v, i, names, oui):
    """A count (2 bytes) and that many 4-byte suites from v at i: (['CCMP', ...], the index after them)."""
    if i + 2 > len(v):
        return [], len(v)
    n, i, out = int.from_bytes(v[i:i + 2], 'little'), i + 2, []
    for _ in range(n):
        if i + 4 > len(v):
            break
        s = v[i:i + 4]
        out.append(names.get(s[3], 'type %d' % s[3]) if s[:3] == oui else '%s:%d' % (s[:3].hex(), s[3]))
        i += 4
    return out, i


def rsn(v, oui=b'\x00\x0f\xac', start=0):
    """An RSN (or old WPA) element as the scan's list shows it: {'Version', 'Group cipher', 'Pairwise ciphers',
    'Authentication suites'}; and its management-frame protection ('required' / 'optional' / '')."""
    v = v[start:]
    if len(v) < 6:
        return {}, ''
    out = {'Version': str(int.from_bytes(v[:2], 'little'))}
    g = v[2:6]
    out['Group cipher'] = CIPHER.get(g[3], 'type %d' % g[3]) if g[:3] == oui else '%s:%d' % (g[:3].hex(), g[3])
    pw, i = suites(v, 6, CIPHER, oui)
    ak, i = suites(v, i, AKM, oui)
    if pw:
        out['Pairwise ciphers'] = ' '.join(pw)[:60]
    if ak:
        out['Authentication suites'] = ' '.join(ak)[:60]
    pmf = ''
    if oui == b'\x00\x0f\xac' and i + 2 <= len(v):
        c = int.from_bytes(v[i:i + 2], 'little')
        pmf = 'required' if c & 0x40 else 'optional' if c & 0x80 else ''
    return out, pmf


def std(elements):
    """The Wi-Fi standards a device says it does: ['HT', 'VHT', 'HE', 'EHT'] (Wi-Fi 4, 5, 6, 7)."""
    out = []
    for t, v in elements:
        k = 'HT' if t in (45, 61) else 'VHT' if t in (191, 192) else 'HE' if t == 255 and v[:1] in (b'\x23', b'\x24') \
            else 'EHT' if t == 255 and v[:1] in (b'\x6c', b'\x6a') else None
        if k and k not in out:
            out.append(k)
    return [k for k in ('HT', 'VHT', 'HE', 'EHT') if k in out]


def ap_info(frame, elements):
    """What an access point's beacon or probe answer says about its network, with the scan list's keys (ch, w, std, sec,
    cc, sta, util, bi, cap) and more: pmf, dtim, up (its clock, seconds), rm/btm/ft (802.11k/v/r), iw + inet
    (interworking: what kind of network), mbssid, hs20 (Passpoint), mbo, owet (OWE transition)."""
    x = {}
    if len(frame) >= 36:
        x['up'] = int.from_bytes(frame[24:32], 'little') // 1000000
        x['bi'] = str(int.from_bytes(frame[32:34], 'little'))
        c = int.from_bytes(frame[34:36], 'little')
        x['cap'] = ' '.join(n for i, n in enumerate(CAPS) if c >> i & 1) + ' (0x%04x)' % c
    w = 20
    for t, v in elements:
        if t == 3 and v:
            x['ch'] = str(v[0])
        elif t == 7 and len(v) >= 2 and v[:2].isalpha():
            x['cc'] = v[:2].decode('ascii').upper()
        elif t == 5 and len(v) >= 2:
            x['dtim'] = v[1]
        elif t == 11 and len(v) >= 3:
            x['sta'], x['util'] = str(int.from_bytes(v[:2], 'little')), str(v[2])
        elif t == 61 and len(v) >= 2:
            x.setdefault('ch', str(v[0]))
            if v[1] & 3 in (1, 3) and v[1] & 4:
                w = max(w, 40)
        elif t == 192 and len(v) >= 3:
            if v[0] == 1:
                w = max(w, 160 if v[2] and abs(v[2] - v[1]) == 8 else 160 if v[2] else 80)
            elif v[0] in (2, 3):
                w = max(w, 160)
        elif t == 255 and len(v) >= 9 and v[0] == 106 and v[1] & 1:       # EHT operation information
            w = max(w, {0: 20, 1: 40, 2: 80, 3: 160, 4: 320}.get(v[6] & 7, 20))
        elif t == 48:
            sec, pmf = rsn(v)
            if sec:
                x.setdefault('sec', {})['RSN'] = sec
                if pmf:
                    x['pmf'] = pmf
        elif t == 221 and v[:4] == b'\x00\x50\xf2\x01':
            sec, _ = rsn(v, b'\x00\x50\xf2', 4)
            if sec:
                x.setdefault('sec', {})['WPA'] = sec
        elif t == 70:
            x['rm'] = True
        elif t == 54:
            x['ft'] = True
        elif t == 127 and len(v) >= 3 and v[2] & 8:
            x['btm'] = True
        elif t == 107 and v:
            x['iw'], x['inet'] = v[0] & 15, bool(v[0] & 16)
        elif t == 71:
            x['mbssid'] = True
        elif t == 221 and v[:4] == b'\x50\x6f\x9a\x10':
            x['hs20'] = True
        elif t == 221 and v[:4] == b'\x50\x6f\x9a\x16':
            x['mbo'] = True
        elif t == 221 and v[:4] == b'\x50\x6f\x9a\x1c':
            x['owet'] = True
    x['w'] = w
    s = std(elements)
    if s:
        x['std'] = s
    return x


def emit(obj):
    try:
        sys.stdout.write(json.dumps(obj, separators=(',', ':')) + '\n')
        sys.stdout.flush()
    except (BrokenPipeError, ValueError):
        pass


def busy():
    """What else is using the Wi-Fi radio, or None."""
    for what, args in (('the Wi-Fi sniffer', ['-x', 'airodump-ng']), ('Kismet', ['-x', 'kismet']),
                       ('a Wi-Fi audit tool', ['-x', 'aireplay-ng']), ('a Wi-Fi audit tool', ['-x', 'mdk4']),
                       ('a Wi-Fi audit tool', ['-f', 'bin/wifite']), ('Wi-Fi sensing', ['-f', 'csisense.py'])):
        try:
            r = subprocess.run(['pgrep'] + args, capture_output=True, text=True, timeout=5)
        except (OSError, subprocess.SubprocessError):
            continue
        if r.returncode == 0 and r.stdout.strip():
            return what
    return None


class Watch:
    def __init__(self, dwell, limit, all_=False):
        self.stop = threading.Event()
        self.dwell, self.limit, self.all, self.dlast, self.wsent, self.vsent = dwell, limit, all_, {}, {}, {}
        self.xsent, self.xt, self.psent, self.bsent, self.csent, self.fc = {}, {}, {}, {}, {}, {}
        self.ch, self.hold, self.seen, self.bad, self.said5 = 0, 0.0, {}, set(), False
        self.frames, self.last, self.took, self.sock = 0, {}, False, None

    def set_channel(self, ch):
        if FAKE:
            return True
        try:
            return subprocess.run(['iw', 'dev', MON, 'set', 'channel', str(ch)], capture_output=True,
                                  timeout=3).returncode == 0
        except (OSError, subprocess.SubprocessError):
            return False

    def hops(self):
        """The channels to hop now (Monitor adds 5 GHz 36/44); a 5 GHz channel the radio refused is left out."""
        return [c for c in (HOP_ALL if self.all else HOP) if c not in self.bad]

    def hopper(self):
        i = fails = 0
        while not self.stop.is_set():
            if time.time() < self.hold:                  # a strong match: stay on its channel for its next frames
                self.stop.wait(0.2)
                continue
            hop = self.hops()
            ch = hop[i % len(hop)]
            i += 1
            if not self.set_channel(ch):
                if ch > 14:
                    self.bad.add(ch)                     # that 5 GHz channel is not allowed here: hop the rest
                    if not self.said5 and not any(c > 14 for c in self.hops()):
                        self.said5 = True
                        emit({'k': 'info', 'n': '5 GHz channels are not available here: 2.4 GHz only'})
                    continue
                fails += 1
                if fails >= 6:                           # the channel cannot be changed at all: stay where the radio is
                    emit({'k': 'info', 'n': 'the channel cannot be changed here: listening on the current channel only'})
                    return
                self.stop.wait(self.dwell)               # never a busy loop of failing channel changes
                continue
            fails, self.ch = 0, ch
            self.seen[ch] = time.time()                  # reported with the rate lines (the screen shows them all)
            self.stop.wait(self.dwell)

    def stdin_watch(self):
        try:
            for line in sys.stdin:
                cmd = line.strip()
                if cmd == 'stop':
                    break
                if cmd in ('all on', 'all off'):         # the radar's Monitor button: every device, or Flock only
                    self.all = cmd == 'all on'
                    self.dlast, self.wsent, self.vsent = {}, {}, {}
                    self.xsent, self.xt, self.psent, self.bsent, self.csent, self.fc = {}, {}, {}, {}, {}, {}
        except (OSError, ValueError):
            pass
        self.stop.set()

    def device(self, buf):
        """Monitor mode's device list: who sent this frame (address, signal, channel) and what it says about itself in
        the frame's header and management elements (see the module help). Never any content."""
        rt = F.radiotap(buf)
        if rt is None or rt[3]:
            return                                       # not radiotap, or damaged
        hlen, dbm, fcs = rt[0], rt[1], rt[2]
        frame = buf[hlen:len(buf) - 4] if fcs and len(buf) - hlen > 4 else buf[hlen:]
        h = F.hdr(frame)
        if h is None:
            return                                       # control frames carry no sender worth listing
        ftype, sub, a1, a2, a3 = h
        if int(a2[:2], 16) & 1:
            return                                       # a group address is never a sender
        now = time.time()
        if len(self.fc) > 5000:
            self.fc = {}
        self.fc[a2] = self.fc.get(a2, 0) + 1
        name, extra, els = None, {}, []
        unicast1 = not int(a1[:2], 16) & 1
        if ftype == 0:
            kind = 'ap' if sub in (1, 3, 5, 8) else 'client' if sub in (0, 2, 4) else 'device'
            m = F.mgmt(frame) if sub in (4, 5, 8) else None
            els = m[4] if m else []
            if sub in (5, 8):
                ssid = next((v for t, v in els if t == 0), b'')
                name = ssid.decode('utf-8', 'replace')[:32]
                if F.hidden(name):
                    name = ''
                self.more(a2, 'w', self.wsent, wps(els, ap=True), extra)
                if now - self.xt.get(a2, 0) >= 5:        # what it says about its network: read every 5 s at most
                    self.xt[a2] = now
                    x = ap_info(frame, els)
                    key = {k: v for k, v in x.items() if k not in ('up', 'sta', 'util')}
                    have = self.xsent.get(a2)
                    if have is None or have[0] != key or now - have[1] >= 30:
                        self.xsent[a2] = (key, now)
                        extra['x'] = x
            elif sub == 4:                               # a probe: the names it asks for, its standards, its own name
                ssid = next((v for t, v in els if t == 0), b'')
                if ssid and not F.hidden(ssid.decode('utf-8', 'replace')):
                    have = self.psent.get(a2, [])
                    nm = text(ssid)
                    if nm and nm not in have and len(have) < 32:
                        self.psent[a2] = extra['p'] = have + [nm]
                cs = std(els)
                if cs and cs != self.csent.get(a2):
                    self.csent[a2] = extra['cs'] = cs
                got = wps(els, ap=False)
                pn = p2p_name(els)
                if pn and not got.get('name'):
                    got['name'] = pn
                self.more(a2, 'w', self.wsent, got, extra)
            elif sub in (0, 2) and unicast1 and a1 != a2:   # (re)joining an access point
                if self.bsent.get(a2) != a1:
                    self.bsent[a2] = extra['b'] = a1
            if els:
                tags = {v[:3].hex() for t, v in els if t == 221 and len(v) >= 3}
                if tags:                                 # the vendor tags' OUIs (who defined them)
                    have = self.vsent.get(a2, [])
                    if not tags <= set(have):
                        self.vsent[a2] = extra['v'] = sorted(tags | set(have))[:16]
        else:
            tods, fromds = frame[1] & 1, frame[1] & 2
            kind = 'ap' if fromds else 'client' if tods else 'device'
            if tods and not fromds and unicast1 and a1 != a2 and self.bsent.get(a2) != a1:
                self.bsent[a2] = extra['b'] = a1         # the access point it talks to
        # pwngrid hard-codes the address it sends its beacons FROM, so the signature is a2 itself rather than
        # anything inside the frame - which is also why nothing in the scan path can see it (a beacon's BSSID
        # is address three, and pwngrid puts a rotating session id there). Only the name is set: filling in
        # `extra` would make every pwnagotchi frame bypass the once-a-second limit below, and they are
        # frequent. See devsigs.read_frame for the source and for why one row covers all of them.
        if DS is not None:
            pg = DS.read_frame(a2, els)
            if pg:
                name = pg['label']

        if not extra and now - self.dlast.get(a2, 0) < 1.0:
            return                                       # once a second per device is plenty
        if len(self.dlast) > 5000:
            self.dlast = {k: v for k, v in self.dlast.items() if now - v < 60}
            for d in (self.wsent, self.vsent, self.xsent, self.xt, self.psent, self.bsent, self.csent):
                if len(d) > 2000:
                    d.clear()
        self.dlast[a2] = now
        o = {'k': 'dev', 'a': a2, 'r': dbm, 'ch': self.ch, 't': kind, 'fc': self.fc.pop(a2, 1)}
        if name is not None:
            o['n'] = name
        o.update(extra)
        emit(o)

    def more(self, a, key, sent, got, extra):
        """A device's description (WPS) goes out when it is new or adds to what was sent for it, all of it each time."""
        if got:
            have = sent.get(a, {})
            if dict(have, **got) != have:
                sent[a] = extra[key] = dict(have, **got)

    def handle(self, buf):
        self.frames += 1
        if self.all:
            self.device(buf)
        r = F.from_radio(buf)
        if r is None:
            return                                       # not a Flock sign: dropped here, as it arrives
        score, why, addr, src, name, dbm = r
        now = time.time()
        if now - self.last.get(addr, 0) < 1.0:           # one line a second per device is plenty
            return
        self.last[addr] = now
        if F.level(score) == 'high':
            self.hold = now + 5
        emit({'k': 'hit', 'a': addr, 's': score, 'lv': F.level(score), 'why': why, 'r': dbm, 'ch': self.ch,
              'src': src, 'n': name})

    def frames_in(self):
        """Captured frames as bytes; None now and then so the loop can look at the time."""
        if FAKE:
            for line in open(FAKE, encoding='ascii'):
                if self.stop.is_set():
                    return
                line = line.strip()
                if line and not line.startswith('#'):
                    yield bytes.fromhex(line)
                    time.sleep(0.02)
            while not self.stop.is_set():
                self.stop.wait(0.3)
                yield None
            return
        while not self.stop.is_set():
            try:
                yield self.sock.recv(4096)
            except socket.timeout:
                yield None
            except OSError:
                emit({'k': 'info', 'n': 'the monitor interface went away'})
                return

    def run(self):
        emit({'k': 'state', 's': 'starting', 'n': 'checking the Wi-Fi radio'})
        who = busy()
        if who:
            emit({'k': 'info', 'n': 'the Wi-Fi radio is in use by %s: stop it first' % who})
            emit({'k': 'state', 's': 'off', 'n': 'not started: the radio is in use'})
            return 3
        if not FAKE and not os.path.exists('/sys/class/net/%s' % MON):
            emit({'k': 'state', 's': 'starting', 'n': 'monitor mode on: the Wi-Fi leaves its network'})
            try:
                r = subprocess.run([MONITOR_TOOL, 'start'], capture_output=True, text=True, timeout=120)
                tail = ((r.stdout or '') + (r.stderr or '')).strip().splitlines()[-1:] or ['']
            except (OSError, subprocess.SubprocessError) as exc:
                r, tail = None, [str(exc)]
            if r is None or r.returncode != 0 or not os.path.exists('/sys/class/net/%s' % MON):
                emit({'k': 'state', 's': 'off', 'n': 'monitor mode did not come on: %s' % tail[0][:120]})
                return 4
            self.took = True
        if not FAKE:
            try:
                self.sock = socket.socket(socket.AF_PACKET, socket.SOCK_RAW, socket.htons(0x0003))
                self.sock.bind((MON, 0))
                self.sock.settimeout(0.3)
            except OSError as exc:
                emit({'k': 'info', 'n': 'cannot listen on %s: %s' % (MON, exc)})
                self.give_back()
                return 4
        for fn in (self.hopper, self.stdin_watch):
            threading.Thread(target=fn, daemon=True).start()
        emit({'k': 'state', 's': 'on', 'n': 'on, listening on 2.4 GHz 1/6/11 and 5 GHz ' +
              ('36/44/149/157 (every device and what it broadcasts)' if self.all else '149/157 (Flock matches only)')})
        t0 = tr = time.time()
        n0 = 0
        for buf in self.frames_in():
            if buf is not None:
                self.handle(buf)
            now = time.time()
            if now - tr >= 2:                            # the channels of the last 5 s: Monitor's round takes 4 s
                hop = sorted(c for c, t in list(self.seen.items()) if now - t < 5)
                emit({'k': 'rate', 'n': round((self.frames - n0) / (now - tr), 1), 'ch': self.ch, 'hop': hop})
                tr, n0 = now, self.frames
            if now - t0 > self.limit:
                emit({'k': 'info', 'n': 'the time limit is up: stopping'})
                break
            if self.stop.is_set():
                break
        self.give_back()
        return 0

    def give_back(self):
        self.stop.set()
        if self.sock is not None:
            try:
                self.sock.close()
            except OSError:
                pass
        if self.took:
            emit({'k': 'state', 's': 'stopping', 'n': 'giving the Wi-Fi back'})
            try:
                subprocess.run([MONITOR_TOOL, 'stop'], capture_output=True, timeout=120)
            except (OSError, subprocess.SubprocessError):
                pass
        emit({'k': 'state', 's': 'off', 'n': 'off'})


def main(argv):
    import argparse
    p = argparse.ArgumentParser(prog='digi-flock', description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest='cmd')
    r = sub.add_parser('run')
    r.add_argument('--dwell', type=float, default=0.25)
    r.add_argument('--max', type=int, default=3600)
    r.add_argument('--all', action='store_true', help='also list every device heard (address, signal, channel)')
    sub.add_parser('status')
    a = p.parse_args(argv)
    if a.cmd == 'run':
        if not 0.1 <= a.dwell <= 2.0 or not 10 <= a.max <= 3600:
            print('--dwell 0.1 to 2 seconds, --max 10 to 3600 seconds')
            return 2
        w = Watch(a.dwell, a.max, a.all)
        signal.signal(signal.SIGTERM, lambda *_: w.stop.set())
        signal.signal(signal.SIGHUP, signal.SIG_IGN)
        return w.run()
    if a.cmd == 'status':
        r = subprocess.run(['pgrep', '-f', 'flockwatch.py run'], capture_output=True, text=True)
        others = [x for x in r.stdout.split() if x != str(os.getpid())]
        print('the probe watch is running' if others else 'the probe watch is off')
        return 0
    p.print_help()
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
