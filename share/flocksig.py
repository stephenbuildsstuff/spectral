# SPDX-License-Identifier: GPL-3.0-or-later
"""flocksig: signs of Flock Safety ALPR cameras and their accessories (Raven gunshot sensors, battery modules) in what
they send over the air. Listen only. Used by the radar's Flock option: Bluetooth adverts and Wi-Fi network names come
from the presence listener; Wi-Fi probe requests and beacons come from digi-flock (monitor mode).

The signatures and scores follow the open-source flock-you project as published in Sept-Oct 2026
(colonelpanichacks/flock-you; the field-tested scoring of its simeononsecurity/flock-you-esp32 fork, Apache-2.0):
a wildcard probe request from a Flock prefix is the strong sign. Flock switched its maintenance hotspot off around
Dec 2025, and Bluetooth beaconing was unreliable by spring 2026. These are facts about the cameras' radios,
reimplemented here; no code was copied.

A match is a hint, not proof. Most prefixes belong to radio-module makers (Liteon, Silicon Labs, Espressif,
Raspberry Pi, Qualcomm Atheros) that other products use too. Scores: under 30 low (weak: shown grey, no alert),
30-59 probable, 60+ high. Changes from the published method: a NAMED access point that only has a Flock prefix scores
20 here, not 40, so ordinary smart-home gear on those modules is not flagged, while a HIDDEN network (no name) on a
Flock prefix keeps the published 40; the one prefix registered to Flock Safety itself (b4:1e:52) adds 15; in monitor
mode any other management or data frame from or to a Flock prefix counts as a weak sign (20), like flock-you's MAC
match; damaged frames (bad FCS) are ignored; the probe-request IE pattern is matched approximately (its published
form was not fully documented).

Job 352 (18 Nov 2026), checked against the other open-source detectors (simeononsecurity/flock-you-esp32 fy_detect.h,
flock-finder, FlipDeFlock, RF Sentinel, zmattmanz/flock-detection, datafx/alpr_detector): seven more prefixes
(04:0d:84 f0:82:c0 1c:34:f1 38:5b:44 94:34:69 b4:e3:f9, the "FS Ext Battery" series; e0:0a:f6 a contract maker),
00:f4:8d d0:39:57 e8:d0:fc moved to the maker tier (as upstream); network names "Flock" (any), the provisioning
hotspot's exact "Flock-" + 6 hex and "test_flck" (CVE-2025-59409) scored as strong; Raven services sent as full 128-bit
UUIDs; Bluetooth names "FS-<hex>", "Raven", "DfuTarg"; the "TN" serial in the 0x09C8 maker data; the Nordic update
service; the prefix registered to Flock Safety itself now +40 (alone: high); the third address of a frame checked."""
import re

HIGH, PROBABLE, CAP = 60, 30, 100
CROSS = 20                         # a Bluetooth sign while a Wi-Fi sign (probable or high) was heard in the last minute

# Prefixes seen on Flock cameras' Wi-Fi (flock-you main, Sept 2026). 82:6b:f2 is a locally administered prefix and
# is kept on purpose (as published). b4:1e:52 is the one prefix registered to Flock itself.
OUI_HIGH = frozenset('''70:c9:4e 3c:91:80 d8:f3:bc 80:30:49 b8:35:32 14:5a:fc 74:4c:a1 08:3a:88 9c:2f:9d c0:35:32
94:08:53 e4:aa:ea 24:b2:b9 e0:4f:43 b8:1e:a4 70:08:94 58:8e:81 ec:1b:bd 3c:71:bf 58:00:e3 90:35:ea 5c:93:a2 64:6e:69
48:27:ea a4:cf:12 82:6b:f2 b4:1e:52 04:0d:84 f0:82:c0 1c:34:f1 38:5b:44 94:34:69 b4:e3:f9'''.split())
# The camera radio's module makers (Liteon/USI, Qualcomm Atheros QCA9377): on their own, a weak hint (kept quiet).
OUI_MFR = frozenset('f4:6a:dd f8:a2:d6 14:b5:cd 00:03:7f 00:f4:8d d0:39:57 e8:d0:fc e0:0a:f6'.split())
FACTORY = frozenset(('00:03:7f:50:00:01', '00:03:7f:4f:00:16'))   # the camera radio's factory-default addresses
FLOCK_OWN = 'b4:1e:52'                                            # the one prefix registered to Flock Safety itself

SSID_EXACT = 'flock camera net.'                                  # the newer 5 GHz hotspot (reported 2026)
SSID_STRICT = re.compile(r'^flock-[0-9a-f]{6}$', re.I)              # the provisioning hotspot's exact form (strong)
SSID_RE = re.compile(r'^flock-[0-9a-z]+$', re.I)                   # other "Flock-..." names
SSID_TEST = 'test_flck'                                            # the test network in CVE-2025-59409 (strong)
SSID_SUB = ('fs ext battery', 'pigvision', 'penguin', 'flck', 'flock')   # names found in the firmware; any "flock"

BLE_MAKERS = {0x09C8: 'maker ID 0x09C8 (XUNTONG: the Flock/Raven radio)'}
BLE_NAME_SUB = ('fs ext battery', 'pigvision', 'penguin', 'flock')
RAVEN = {0x3100: 'GPS', 0x3200: 'power', 0x3300: 'network', 0x3400: 'upload', 0x3500: 'error'}   # Raven's services
FLOCK_GATT = 'e8ccbb38'                                            # the Flock accessory service (128-bit, prefix)
SIG_BASE = '00001000800000805f9b34fb'                              # a 16-bit UUID written as a full 128-bit one ends so
NORDIC_DFU = '000015301212efde1523785feabcd123'                    # Nordic's (legacy) firmware-update service
BLE_FS = re.compile(r'^fs-[0-9a-f]{4,}$', re.I)                    # "FS-<hex>": a Flock accessory's name form
TN_SERIAL = re.compile(rb'TN\d{10,16}')                            # a Flock serial ("TN" + digits) in the 0x09C8 data

# The camera's wildcard probe: these IEs appear in this order (a subsequence; vendor IEs by their first bytes).
IE_PATTERN = (127, bytes.fromhex('506f9a16030103'), 45, 191, bytes.fromhex('0050f208000000'))

SRC = {'probe': 'Wi-Fi probe', 'beacon': 'Wi-Fi network', 'hidden': 'hidden Wi-Fi network', 'answer': 'answered by an AP',
       'traffic': 'Wi-Fi traffic', 'ble': 'Bluetooth', 'wifi': 'Wi-Fi network'}


def level(score):
    return 'high' if score >= HIGH else 'probable' if score >= PROBABLE else 'low'


def norm(mac):
    return (mac or '').strip().lower()


def laa(mac):
    """A locally administered (private, made-up) address: the second-lowest bit of the first byte."""
    try:
        return bool(int(norm(mac)[:2], 16) & 0x02)
    except ValueError:
        return False


def _total(why):
    return min(CAP, sum(p for _, p in why))


def hidden(ssid):
    """A hidden network's name: empty, or NUL bytes (raw, or as iw prints them: \\x00)."""
    return not (ssid or '').replace('\x00', '').replace('\\x00', '').strip()


def own(why, addr):
    """+40 when the address prefix is the one registered to Flock Safety itself (not a common module maker): with any
    prefix rule that makes it high on its own (RF Sentinel gives that prefix 75 by itself)."""
    if norm(addr)[:8] == FLOCK_OWN:
        why.append(['address prefix registered to Flock Safety itself (b4:1e:52)', 40])


def with_cross(score, why):
    """A Bluetooth match while a Wi-Fi Flock sign (probable or high) was heard in the last minute: +20 (as published)."""
    if score <= 0:
        return score, why
    why = why + [['a Wi-Fi Flock sign was heard in the last minute', CROSS]]
    return _total(why), why


# ---------------------------------------------------------------- Wi-Fi network names (beacons, the radar's Wi-Fi list)

def ssid_match(ssid, bssid=None):
    """Points for an access point's network name (and its address). Returns (score, [[why, points], ...])."""
    s = (ssid or '').strip()
    low, why = s.lower(), []
    if low == SSID_EXACT:
        why.append(['network name "Flock Camera net."', 45])
    elif SSID_STRICT.match(s):
        why.append(['network name "Flock-" + 6 hex (the provisioning hotspot)', 60])
    elif SSID_TEST in low:
        why.append(['network name "test_flck" (CVE-2025-59409)', 60])
    elif SSID_RE.match(s):
        why.append(['network name like "Flock-XXXXXX"', 32])
    else:
        hit = next((w for w in SSID_SUB if w in low), None)
        if hit:
            why.append(['network name contains "%s"' % hit, 32])
    m = norm(bssid)
    if why and m and laa(m):
        why.append(['private (locally administered) address on that network', 12])
    if m and m[:8] in OUI_HIGH:
        if why:
            why.append(['access point address has a Flock prefix', 12])
        elif hidden(ssid):
            why.append(['hidden network (no name) on a Flock prefix', 40])
        else:
            why.append(['access point address has a Flock prefix', 20])
        own(why, m)
    return _total(why), why


# ---------------------------------------------------------------- Bluetooth adverts (the radar's Bluetooth list)

def ad_fields(raw):
    """A BLE advert's AD structures: [(type, bytes), ...]."""
    out, i = [], 0
    while i < len(raw):
        n = raw[i]
        if n == 0 or i + 1 + n > len(raw):
            break
        out.append((raw[i + 1], bytes(raw[i + 2:i + 1 + n])))
        i += 1 + n
    return out


def ble_match(name, adverts_hex, addr=None, public=False):
    """Points for a Bluetooth device from its name and its adverts (hex strings), and its address when it is a public
    (fixed) one: a random address's prefix means nothing. Returns (score, why)."""
    why, makers, u16, u128, names, mdata = [], set(), set(), set(), [name or ''], []
    for h in adverts_hex or []:
        try:
            raw = bytes.fromhex(h)
        except (TypeError, ValueError):
            continue
        for t, v in ad_fields(raw):
            if t == 0xFF and len(v) >= 2:
                makers.add(int.from_bytes(v[:2], 'little'))
                if int.from_bytes(v[:2], 'little') == 0x09C8:
                    mdata.append(v[2:])
            elif t in (0x02, 0x03):
                u16.update(int.from_bytes(v[i:i + 2], 'little') for i in range(0, len(v) - 1, 2))
            elif t == 0x16 and len(v) >= 2:
                u16.add(int.from_bytes(v[:2], 'little'))
            elif t in (0x06, 0x07):
                u128.update(v[i:i + 16][::-1].hex() for i in range(0, len(v) - 15, 16))
            elif t == 0x21 and len(v) >= 16:
                u128.add(v[:16][::-1].hex())
            elif t in (0x08, 0x09):
                names.append(v.decode('utf-8', 'replace'))
    for u in list(u128):                              # a 16-bit service sent in its full 128-bit form counts the same
        if u.startswith('0000') and u.endswith(SIG_BASE):
            u16.add(int(u[4:8], 16))
    joined = ' '.join(names).lower()
    sub = next((w for w in BLE_NAME_SUB if w in joined), None)
    if sub:
        why.append(['Bluetooth name contains "%s"' % sub, 35])
    elif any(BLE_FS.match(x.strip()) for x in names):
        why.append(['Bluetooth name "FS-<hex>" (a Flock accessory form)', 35])
    elif any(x.strip().lower().startswith('raven') for x in names):
        why.append(['Bluetooth name "Raven" (the Flock gunshot sensor)', 35])
    elif any(re.fullmatch(r'\d{10}', x.strip()) for x in names):
        why.append(['Bluetooth name is a bare 10-digit serial', 20])
    elif any(x.strip() == 'DfuTarg' for x in names):
        why.append(['Bluetooth name "DfuTarg" (a Nordic chip updating its firmware)', 20])
    for cid, text in BLE_MAKERS.items():
        if cid in makers:
            why.append([text, 45])
    if any(TN_SERIAL.search(d) for d in mdata):
        why.append(['a Flock serial ("TN" + digits) in the 0x09C8 maker data', 35])
    raven = sorted(u for u in u16 if u in RAVEN)
    if raven:
        why.append(['Raven sensor service%s %s' % ('s' if len(raven) > 1 else '',
                    ', '.join('0x%04X (%s)' % (u, RAVEN[u]) for u in raven)), 45])
    elif any(0x3100 <= u <= 0x3500 for u in u16):
        why.append(['a service in the Raven range 0x3100-0x3500', 20])
    if any(u.startswith(FLOCK_GATT) for u in u128):
        why.append(['the Flock accessory service', 45])
    if NORDIC_DFU in u128:
        why.append(["Nordic's firmware-update service (Raven updates use it; so do many gadgets)", 20])
    m = norm(addr)
    if public and m[:8] in OUI_HIGH:
        why.append(['Bluetooth address has a Flock prefix', 20])
        own(why, m)
    return _total(why), why


# ---------------------------------------------------------------- monitor mode: radiotap + 802.11 management frames

def radiotap(buf):
    """(header length, signal dBm or None, FCS at the end?, damaged (bad FCS)?) for a radiotap header; None if it
    isn't one."""
    if len(buf) < 8 or buf[0] != 0:
        return None
    hlen = int.from_bytes(buf[2:4], 'little')
    if hlen < 8 or hlen > len(buf):
        return None
    off, words = 4, []
    while True:                                       # the present bitmaps (bit 31: another follows)
        if off + 4 > hlen:
            return None
        w = int.from_bytes(buf[off:off + 4], 'little')
        words.append(w)
        off += 4
        if not w & 0x80000000:
            break
    flags, dbm = 0, None
    for bit, (align, size) in enumerate(((8, 8), (1, 1), (1, 1), (2, 4), (2, 2), (1, 1))):   # TSFT .. antenna signal
        if words[0] & (1 << bit):
            off = (off + align - 1) & ~(align - 1)    # alignment counts from the start of the header
            if off + size > hlen:
                return hlen, None, False, False
            if bit == 1:
                flags = buf[off]
            elif bit == 5:
                dbm = buf[off] - 256 if buf[off] > 127 else buf[off]
            off += size
    return hlen, dbm, bool(flags & 0x10), bool(flags & 0x40)


def mac(b):
    return ':'.join('%02x' % x for x in b)


def ies(b):
    out, i = [], 0
    while i + 2 <= len(b):
        t, n = b[i], b[i + 1]
        if i + 2 + n > len(b):
            break
        out.append((t, bytes(b[i + 2:i + 2 + n])))
        i += 2 + n
    return out


def hdr(frame):
    """A management (0) or data (2) frame's (type, subtype, addr1, addr2, addr3); None otherwise (control frames)."""
    if len(frame) < 24:
        return None
    ftype = (frame[0] >> 2) & 3
    if ftype not in (0, 2):
        return None
    return ftype, (frame[0] >> 4) & 0xF, mac(frame[4:10]), mac(frame[10:16]), mac(frame[16:22])


def mgmt(frame):
    """A probe request (4), probe response (5) or beacon (8): (subtype, addr1, addr2, addr3, ies); None otherwise."""
    if len(frame) < 24 or (frame[0] >> 2) & 3 != 0:
        return None
    sub = (frame[0] >> 4) & 0xF
    if sub == 4:
        body = frame[24:]
    elif sub in (5, 8):
        body = frame[36:]                             # after the timestamp, interval and capability fields
    else:
        return None
    return sub, mac(frame[4:10]), mac(frame[10:16]), mac(frame[16:22]), ies(body)


def ie_pattern(elements):
    """True when the probe's IEs carry the camera's pattern, in order (other IEs may sit between)."""
    i = 0
    for t, v in elements:
        if i == len(IE_PATTERN):
            break
        w = IE_PATTERN[i]
        if (isinstance(w, int) and t == w) or (isinstance(w, bytes) and t == 221 and v.startswith(w)):
            i += 1
    return i == len(IE_PATTERN)


def frame_match(sub, a1, a2, a3, elements):
    """Points for one management frame. Returns (score, why, the device's address, source, network name or '')."""
    ssid = next((v for t, v in elements if t == 0), None)
    name = ssid.decode('utf-8', 'replace')[:32] if ssid else ''
    a1, a2 = norm(a1), norm(a2)
    why = []
    if sub == 4:                                      # a probe request: the device asking is a2
        wild = ssid is not None and len(ssid) == 0
        if a2 in FACTORY:
            why.append(["the camera radio's factory-default address", 55])
        elif a2[:8] in OUI_HIGH:
            if wild:
                why.append(['wildcard probe from a Flock prefix', 62])
                if ie_pattern(elements):
                    why.append(["probe fields match the camera's pattern", 18])
            else:
                why.append(['probe from a Flock prefix', 40])
            own(why, a2)
        elif a2[:8] in OUI_MFR and wild:
            why.append(["wildcard probe from the camera radio maker's prefix", 20])
        return _total(why), why, a2, 'probe', ''
    score, why = ssid_match(name, a2)                 # a beacon or probe response: the access point is a2
    if a2 in FACTORY:
        why.append(["the camera radio's factory-default address", 55])
        score = _total(why)
    if score:
        hid = hidden(name)
        return score, why, a2, 'hidden' if hid else 'beacon', '' if hid else name
    if sub == 5 and a1[:8] in OUI_HIGH:               # an access point answered a device with a Flock prefix
        return 18, [['an access point answered a Flock prefix', 18]], a1, 'answer', ''
    return 0, [], a2, 'beacon', name


def traffic_match(a1, a2, a3=None):
    """Any other management or data frame: a device with a Flock prefix sending it (a2), being sent it (a1, unicast) or
    named in its third address (a3: the access point, or the far end behind it).
    A prefix on its own is the weakest sign (the prefixes belong to common Wi-Fi modules). Returns (score, why,
    address, 'traffic', '')."""
    for addr, what in ((a2, 'from'), (a1, 'to'), (a3, 'naming')):
        m = norm(addr)
        if len(m) == 17 and m[:8] in OUI_HIGH and not int(m[:2], 16) & 1:   # unicast only (a group address is no device)
            why = [['Wi-Fi traffic %s a Flock prefix' % what, 20]]
            own(why, m)
            return _total(why), why, m, 'traffic', ''
    return 0, [], '', 'traffic', ''


def from_radio(buf):
    """One captured frame (radiotap + 802.11) -> (score, why, address, source, name, dBm) or None if nothing."""
    rt = radiotap(buf)
    if rt is None:
        return None
    hlen, dbm, fcs, bad = rt
    if bad:
        return None                                   # a damaged frame: its addresses cannot be trusted
    frame = buf[hlen:len(buf) - 4] if fcs and len(buf) - hlen > 4 else buf[hlen:]
    h = hdr(frame)
    if h is None:
        return None
    if h[0] == 0 and h[1] in (4, 5, 8):               # probe requests, probe responses, beacons
        m = mgmt(frame)
        if m is None:
            return None
        score, why, addr, src, name = frame_match(*m)
    else:                                             # everything else: who is sending or being sent it
        score, why, addr, src, name = traffic_match(h[2], h[3], h[4])
    if score <= 0:
        return None
    return score, why, addr, src, name, dbm
