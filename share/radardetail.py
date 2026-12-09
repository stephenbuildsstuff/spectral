# SPDX-License-Identifier: GPL-3.0-or-later
"""radardetail.py: what the radar knows about one device, in words, for its details on the kit's screen.
(Spectral, 17 Nov 2026)

The presence listener passes on each Bluetooth beacon's own advertising data (as sent, listen only) and the fields of
the kernel's Wi-Fi list; this turns them into sections of label/value pairs. Names come from radar-names.json (the
Bluetooth SIG's company and service numbers, taken from the MIT-licensed bluetooth-numbers 1.1.2) and Spectral's maker
list, macmakers.tsv.gz (the IEEE's public registers, every block size, matched most specific first: 36-, 28-, then 24-bit;
job 356), else the system's older 24-bit lists. Nothing is saved or sent anywhere.

  note(d, o, now)          keep what a listener line says about device d (counts, signal, history, data)
  hint(d)                  a short word for the list ("away from owner", "AirPods Pro 2", "Windows laptop", "Tile" ...)
  oui(mac)                 the registered maker of an address (None when unknown)
  wps_model(w), wps_rows(w)      an access point's own WPS description: a short model for its row, rows for its details
  ap_maker(mac, tags, sib, name) an access point's maker even on an address it set itself (stephenbuildsstuff's Ubiquiti AP, job 357):
                           its beacons' brand tag, else the maker block its address was made from (unique match)
  describe(addr, d, now, dist)   the device's details: {'title', 'k', 'sections': [[name, [[label, value], ...]]], 'hist'}
  router(csi, now)         the details of the router Sensing listens to
"""
import csv
import gzip
import json
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
MAKERS = os.path.join(HERE, 'macmakers.tsv.gz')      # the IEEE registers, all block sizes (tools/build-macmakers.py)
OUI_FILES = ('/usr/share/ieee-data/oui.csv', '/usr/share/nmap/nmap-mac-prefixes')   # the fallback: 24-bit blocks only
_names, _oui, _mk, _dx = None, None, None, None
# vendor tags (element 221) in beacons that say nothing about the brand: standards, and chip makers' own tags
STD_TAGS = {'0050F2': 'WMM/WPS', '506F9A': 'Wi-Fi Alliance', '000FAC': 'IEEE 802.11'}
CHIP = re.compile(r'broadcom|epigram|qualcomm|atheros|mediatek|ralink|realtek|marvell|quantenna|celeno|airgo|airoha|'
                  r'intel corporate|texas instruments|cypress|infineon|espressif', re.I)
HOTSPOT = re.compile(r"iphone|ipad|android|galaxy|pixel|oneplus|redmi|xiaomi|huawei|oppo|vivo|motorola|\bmoto\b|"
                     r"hotspot|^direct-", re.I)    # network names phones give their hotspots (they use random addresses)

# member services well known on beacons (the SIG list has hundreds; these are the ones a radar meets most)
MEMBER = {0xFEED: 'Tile', 0xFEEC: 'Tile', 0xFD5A: 'Samsung SmartTag', 0xFE95: 'Xiaomi MiBeacon',
          0xFCD2: 'BTHome', 0xFCB2: 'Tracker'}      # 0xFCB2: the Apple/Google open tracker spec
AD = {0x01: 'Flags', 0x02: 'Services (16-bit, more)', 0x03: 'Services (16-bit)', 0x04: 'Services (32-bit, more)',
      0x05: 'Services (32-bit)', 0x06: 'Services (128-bit, more)', 0x07: 'Services (128-bit)', 0x08: 'Short name',
      0x09: 'Name', 0x0A: 'Transmit power', 0x0D: 'Class of device', 0x12: 'Connection interval', 0x14: 'Asks for services',
      0x15: 'Asks for services (128-bit)', 0x16: 'Service data', 0x17: 'Public target address', 0x18: 'Random target address',
      0x19: 'Appearance', 0x1A: 'Advertising interval', 0x1B: 'Device address', 0x1C: 'Role', 0x20: 'Service data (32-bit)',
      0x21: 'Service data (128-bit)', 0x24: 'Web address', 0x29: 'Set identifier', 0x2A: 'Mesh message', 0x2B: 'Mesh beacon',
      0x30: 'Broadcast name', 0xFF: 'Maker data'}
EVENT = {0: 'connectable, answers scans', 1: 'connectable, aimed at one device', 2: 'answers scans, not connectable',
         3: 'beacon only (not connectable)', 4: 'scan answer'}
FLAGS = ['limited discoverable', 'discoverable', 'Bluetooth LE only', 'LE and classic (controller)', 'LE and classic (host)']
APPEAR = ['unknown', 'phone', 'computer', 'watch', 'clock', 'display', 'remote control', 'eyeglasses', 'tag', 'keyring',
          'media player', 'barcode scanner', 'thermometer', 'heart rate sensor', 'blood pressure monitor', 'keyboard, mouse or game input',
          'glucose meter', 'running or walking sensor', 'cycling sensor']
APPEAR_HID = {0x3C1: 'keyboard', 0x3C2: 'mouse', 0x3C3: 'joystick', 0x3C4: 'gamepad', 0x3C5: 'drawing tablet', 0x3C6: 'card reader',
              0x3C7: 'digital pen', 0x3C8: 'barcode scanner'}
APPLE = {0x02: 'iBeacon', 0x03: 'AirPrint', 0x05: 'AirDrop', 0x06: 'HomeKit', 0x07: 'AirPods/Beats (pairing)', 0x08: 'Hey Siri',
         0x09: 'AirPlay (screen or speaker)', 0x0A: 'AirPlay (sender)', 0x0B: 'Watch (Magic Switch)', 0x0C: 'Handoff',
         0x0D: 'Hotspot (looking)', 0x0E: 'Hotspot (offering)', 0x0F: 'Nearby Action', 0x10: 'Nearby Info', 0x12: 'Find My'}
# AirPods and Beats in Apple's pairing message (type 0x07): the product ID after the prefix byte, little-endian. Checked
# against theengs decoder (APPLEAIRPODS_json.h), the myhomeiot ESPHome AirPods example, The Apple Wiki's Beats list
# (Device1,NNNN) and MacRumors (0x2024). Models not in all of those (AirPods 3/4, Pro 3, newer Beats) show their code.
APPLE_MODEL = {0x2002: 'AirPods (1st gen)', 0x200F: 'AirPods (2nd gen)', 0x200E: 'AirPods Pro', 0x2014: 'AirPods Pro 2',
               0x2024: 'AirPods Pro 2 USB-C', 0x200A: 'AirPods Max', 0x2003: 'Powerbeats3', 0x2005: 'BeatsX',
               0x2006: 'Beats Solo3', 0x2009: 'Beats Studio3', 0x200B: 'Powerbeats Pro', 0x200C: 'Beats Solo Pro',
               0x200D: 'Powerbeats (2020)', 0x2010: 'Beats Flex', 0x2011: 'Beats Studio Buds', 0x2012: 'Beats Fit Pro'}
# Microsoft's Connected Devices beacon (maker 0x0006, scenario 1): the device type in the low 5 bits of its second byte
# ([MS-CDP] 2.2.2.2.3). Scenario 3 is Swift Pair (an accessory ready to pair with Windows).
MS_DEVICE = {1: 'Xbox One', 6: 'iPhone', 7: 'iPad', 8: 'Android device', 9: 'Windows desktop', 11: 'Windows phone',
             12: 'Linux device', 13: 'Windows IoT', 14: 'Surface Hub', 15: 'Windows laptop', 16: 'Windows tablet'}
# WPS (Wi-Fi Simple Configuration) primary device type: category, and sub-category under the Wi-Fi Alliance's OUI 0050F204
WPS_CAT = {1: 'computer', 2: 'input device', 3: 'printer, scanner, fax or copier', 4: 'camera', 5: 'storage',
           6: 'network equipment', 7: 'display', 8: 'multimedia device', 9: 'gaming device', 10: 'telephone',
           11: 'audio device', 12: 'docking station', 255: 'other'}
WPS_SUB = {(1, 1): 'PC', (1, 2): 'server', (1, 5): 'notebook', (1, 6): 'desktop', (1, 9): 'tablet',
           (3, 1): 'printer', (3, 2): 'scanner', (3, 5): 'all-in-one printer', (4, 3): 'web camera', (4, 4): 'security camera',
           (5, 1): 'NAS', (6, 1): 'access point', (6, 2): 'router', (6, 3): 'switch', (6, 4): 'gateway', (6, 5): 'bridge',
           (7, 1): 'TV', (7, 3): 'projector', (7, 4): 'monitor', (8, 4): 'set-top box', (8, 5): 'media server or adapter',
           (9, 3): 'PlayStation', (9, 4): 'game console', (11, 2): 'speakers'}
APPLE_HINT = {0x07: 'AirPods/Beats', 0x10: 'iPhone/iPad/Mac', 0x09: 'AirPlay', 0x0A: 'AirPlay', 0x0C: 'Handoff', 0x0E: 'Hotspot',
              0x05: 'AirDrop', 0x0F: 'Nearby Action', 0x02: 'iBeacon', 0x06: 'HomeKit'}
BATTERY = ['full', 'medium', 'low', 'very low']
URL_SCHEME = ['http://www.', 'https://www.', 'http://', 'https://']
URL_CODES = ['.com/', '.org/', '.edu/', '.net/', '.info/', '.biz/', '.gov/', '.com', '.org', '.edu', '.net', '.info', '.biz', '.gov']


def names():
    global _names
    if _names is None:
        try:
            with open(os.path.join(HERE, 'radar-names.json'), encoding='utf-8') as f:
                _names = json.load(f)
        except (OSError, ValueError):
            _names = {}
    return _names


def makers():
    """Spectral's maker list, read once: {6: {...}, 7: {...}, 9: {...}} by prefix length; empty when it is missing."""
    global _mk
    if _mk is None:
        mk, info = {6: {}, 7: {}, 9: {}}, []
        try:
            with gzip.open(MAKERS, 'rt', encoding='utf-8', errors='replace') as f:
                for line in f:
                    if line.startswith('#'):
                        info.append(line[1:].strip())
                        continue
                    p, _, n = line.rstrip('\n').partition('\t')
                    if len(p) in mk and n:
                        mk[len(p)].setdefault(p, n)
        except (OSError, EOFError, ValueError):
            mk = {6: {}, 7: {}, 9: {}}
        mk['info'] = info
        _mk = mk
    return _mk


def makers_date():
    """The maker list's date ('2026-11-18'), or '' when it is missing."""
    m = re.search(r'(\d{4}-\d\d-\d\d)', ' '.join(makers()['info'][:1]))
    return m.group(1) if m else ''


def oui(mac):
    """The registered maker of an address: the most specific IEEE block (36-, 28-, then 24-bit), or None. A 24-bit block
    the IEEE split into smaller ones answers None when the smaller block is not in the list (it is not the maker)."""
    h = re.sub(r'[^0-9A-Fa-f]', '', mac or '').upper()
    mk = makers()
    if mk[6]:
        for n in (9, 7, 6):
            v = mk[n].get(h[:n])
            if v:
                return None if v == 'IEEE Registration Authority' else v
        return None
    return oui_old(h)


def oui_old(h):
    """The system's 24-bit list (/usr/share/ieee-data/oui.csv, else nmap's), when Spectral's own list is missing."""
    global _oui
    if _oui is None:
        _oui = {}
        for p in OUI_FILES:
            try:
                with open(p, encoding='utf-8', errors='replace', newline='') as f:
                    if p.endswith('.csv'):
                        for row in csv.reader(f):
                            if len(row) >= 3 and len(row[1]) == 6:
                                _oui.setdefault(row[1].upper(), row[2].strip())
                    else:
                        for line in f:
                            k, _, v = line.partition(' ')
                            if len(k) == 6 and not k.startswith('#'):
                                _oui.setdefault(k.upper(), v.strip())
            except OSError:
                continue
            if len(_oui) > 1000:                    # the first full list is enough
                break
    return _oui.get(h[:6])


def derived(mac):
    """An address an access point set itself (locally administered) is usually its own address with the first byte
    changed (one per network it runs). The maker's 24-bit block it fits: (prefix 'aa:bb:cc', maker) when exactly one
    block has its next two bytes; None otherwise (no block, several, or a private registration)."""
    global _dx
    h = re.sub(r'[^0-9A-Fa-f]', '', mac or '').upper()
    if len(h) < 9 or not int(h[1], 16) & 2:
        return None
    mk = makers()
    if not mk[6]:
        return None
    if _dx is None:
        dx = {}
        for p in mk[6]:
            if not int(p[1], 16) & 3:                # a maker's block: universal, unicast
                dx.setdefault(p[2:], []).append(p)
        _dx = dx
    c = _dx.get(h[2:6], [])
    if len(c) != 1:
        return None
    p = c[0]
    name = mk[6][p]
    if name == 'IEEE Registration Authority':      # split into smaller blocks: the one the rest of the address fits
        name = mk[9].get(p + h[6:9]) or mk[7].get(p + h[6:7])
    if not name or name.lower() == 'private':
        return None
    return ':'.join((p[0:2], p[2:4], p[4:6])).lower(), name


def tag_list(tags):
    """An access point's vendor tags (OUIs of its element-221 tags) in words: [(oui, name, 'standard'|'chip'|'brand')]."""
    out = []
    for t in tags or ():
        o = re.sub(r'[^0-9A-Fa-f]', '', str(t)).upper()[:6]
        if len(o) != 6:
            continue
        if o in STD_TAGS:
            out.append((o, STD_TAGS[o], 'standard'))
            continue
        n = makers()[6].get(o) or oui_old(o) or 'unknown (%s)' % o.lower()
        out.append((o, n, 'chip' if CHIP.search(n) else 'brand'))
    return out


def ap_maker(mac, tags=(), sib=0, name='', fixed=None):
    """An access point's maker and how it is known: (maker or None, how, sure). A fixed address: its block. An address it
    set itself: a brand's own tag in its beacons; else another network of the same access point on the maker's fixed
    address (fixed; job 358); else the block its address was made from, sure when another network of the same access
    point is heard (sib) and a guess otherwise; nothing for a network named like a phone hotspot."""
    h = re.sub(r'[^0-9A-Fa-f]', '', mac or '').upper()
    if len(h) < 6:
        return None, '', False
    if not int(h[1], 16) & 2:
        m = oui(h)
        return (m, 'from its address', True) if m else (None, '', False)
    d = derived(h)
    fm = oui(fixed) if fixed else None
    if fm and not d:                                  # the block is named by its own other network (several blocks fit)
        f = re.sub(r'[^0-9a-f]', '', fixed.lower())
        d = (':'.join((f[0:2], f[2:4], f[4:6])), fm)
    brands = [n for o, n, k in tag_list(tags) if k == 'brand']
    if brands:
        b = next((n for n in brands if d and short_name(n).lower() == short_name(d[1]).lower()), brands[0])
        if d and short_name(b).lower() == short_name(d[1]).lower():
            return b, 'its beacons carry %s\'s own tag, and its address was made from %s\'s %s block' % (
                short_name(b), short_name(b), d[0]), True
        return b, 'its beacons carry %s\'s own tag' % short_name(b), True
    if fm:
        return fm, 'another network of the same access point uses %s\'s own address (%s)' % (short_name(fm), fixed.lower()), True
    if HOTSPOT.search(name or ''):
        return None, 'a phone hotspot, by its name (phones use random addresses)', False
    if d:
        if sib:
            return d[1], 'its address and another network of the same access point were made from %s\'s %s block' % (
                short_name(d[1]), d[0]), True
        return d[1], 'a guess: its address looks made from %s\'s %s block, but a phone hotspot\'s random address can look ' \
            'like that too' % (short_name(d[1]), d[0]), False
    return None, '', False


def short_name(n):
    """A maker's name for a list row: 'Apple, Inc.' -> 'Apple', 'Liteon Technology Corporation' -> 'Liteon'."""
    words = (n or '').split(' (')[0].replace(',', ' ').split()
    while len(words) > 1 and words[-1].lower() in SUFFIX:
        words.pop()
    out = ' '.join(words)
    return out if len(out) <= 20 else out[:21].rsplit(' ', 1)[0][:20]


def microsoft(v):
    """Microsoft's beacons (the maker data after its ID 0x0006): (short word, line), or None."""
    if len(v) >= 2 and v[0] == 1:
        t = v[1] & 0x1F
        name = MS_DEVICE.get(t)
        return (name or 'Microsoft beacon',
                'Connected Devices beacon: %s (device type %d)' % (name or 'a device type not in the list', t))
    if v and v[0] == 3:
        return 'Swift Pair', 'Swift Pair: an accessory ready to pair with Windows'
    return None


def wps_type(t):
    """A WPS primary device type ('6-0050f204-1') in words ('network equipment: access point'), or ''."""
    m = re.fullmatch(r'\s*(\d{1,3})-([0-9a-fA-F]{8})-(\d{1,3})\s*', t or '')
    if not m:
        return ''
    c, o, sc = int(m.group(1)), m.group(2).lower(), int(m.group(3))
    cat = WPS_CAT.get(c)
    if not cat:
        return ''
    subn = WPS_SUB.get((c, sc)) if o == '0050f204' else None
    return cat + (': ' + subn if subn else '')


def wps_model(w):
    """An access point's own model for its list row, from its WPS description: the model name, else its device name."""
    if not isinstance(w, dict):
        return ''
    for k in ('model', 'name'):
        v = w.get(k)
        if isinstance(v, str) and v.strip() and v.strip().lower() not in ('wps', 'wireless', 'n/a', 'none', '0', '-'):
            return re.sub(r'\s+', ' ', v).strip()[:28]
    return ''


def wps_rows(w):
    """An access point's own WPS description as detail rows (whatever it sends of these)."""
    rows = []
    for key, lbl in (('maker', 'Maker'), ('model', 'Model'), ('modelno', 'Model number'), ('name', 'Device name'),
                     ('serial', 'Serial number'), ('type', 'Device type'), ('state', 'Setup state'), ('ver', 'WPS version'),
                     ('locked', 'Setup locked')):
        v = w.get(key) if isinstance(w, dict) else None
        if v:
            if key == 'type':
                v = wps_type(v) or v
            rows.append([lbl, v])
    return rows


IW_NET = {0: 'private', 1: 'private, with guest access', 2: 'public, paid', 3: 'public, free', 4: 'a personal device',
          5: 'emergency services only', 14: 'test', 15: 'any'}
STD_WORD = {'HT': 'Wi-Fi 4', 'VHT': 'Wi-Fi 5', 'HE': 'Wi-Fi 6', 'EHT': 'Wi-Fi 7'}


def chan_freq(ch):
    """A 2.4 or 5 GHz channel number's frequency in MHz (Monitor does not listen on 6 GHz), or None."""
    try:
        c = int(ch)
    except (TypeError, ValueError):
        return None
    return 2484 if c == 14 else 2407 + 5 * c if 1 <= c <= 13 else 5000 + 5 * c if 32 <= c <= 177 else None


def ap_more(x):
    """What else an access point's beacons say (Monitor reads them itself): rows after the scan list's ones."""
    x = x or {}
    rows = []
    if x.get('pmf'):
        rows.append(['Protected management frames', x['pmf']])
    if isinstance(x.get('dtim'), int):
        rows.append(['DTIM (wake-up beacons)', 'every %d beacon%s' % (x['dtim'], '' if x['dtim'] == 1 else 's')])
    roam = [n for k, n in (('rm', '802.11k (neighbor lists)'), ('btm', '802.11v (steering)'), ('ft', '802.11r (fast roaming)')) if x.get(k)]
    if roam:
        rows.append(['Roaming help', ', '.join(roam)])
    if isinstance(x.get('iw'), int):
        rows.append(['Kind of network', IW_NET.get(x['iw'], 'type %d' % x['iw']) + (', with internet' if x.get('inet') else '')])
    if x.get('hs20'):
        rows.append(['Passpoint (Hotspot 2.0)', 'yes: phones with a provider profile join by themselves'])
    if x.get('owet'):
        rows.append(['Enhanced Open', 'an open network with a hidden encrypted twin (OWE transition)'])
    if x.get('mbo'):
        rows.append(['MBO / OCE', 'yes (it helps phones choose and roam)'])
    if x.get('mbssid'):
        rows.append(['Several networks', 'it announces more networks in the same beacon (multiple BSSID)'])
    if isinstance(x.get('up'), int) and x['up'] > 0:
        d, r = divmod(x['up'], 86400)
        rows.append(['Up for (its clock)', '%s%d h %02d min (some access points start the clock at random)' % (
            '%d day%s ' % (d, '' if d == 1 else 's') if d else '', r // 3600, r % 3600 // 60)])
    return rows


def std_words(cs):
    """['HT', 'VHT', 'HE'] -> 'Wi-Fi 6 (also 5 and 4)'."""
    w = [STD_WORD[k] for k in ('EHT', 'HE', 'VHT', 'HT') if k in (cs or [])]
    if not w:
        return 'older Wi-Fi (a/b/g)'
    return w[0] + (' (also %s)' % ' and '.join(x.split()[1] for x in w[1:]) if len(w) > 1 else '')


def wifi_model(d):
    """The model a scanned access point names in its WPS description ('' when none)."""
    return wps_model((d.get('x') or {}).get('wps'))


def company(cid):
    n = names().get('co', {}).get('%04X' % cid)
    return n or 'company 0x%04X' % cid


SUFFIX = {'inc', 'inc.', 'ltd', 'ltd.', 'co', 'co.', 'corp', 'corp.', 'corporation', 'gmbh', 'ab', 'ag', 'llc', 'limited',
          'electronics', 'technologies', 'technology', 'innovations', 'group', 'company', 'oy', 'sa', 's.a.', 'bv', 'b.v.', 'a/s',
          'd.o.o.', 'plc', 'pty', 'kg', 'srl', 's.r.l.', 'international', 'holdings', 'co.,', 'ltd.,'}


def short_company(cid):
    n = names().get('co', {}).get('%04X' % cid)
    if not n:
        return ''
    words = n.split(' (')[0].replace(',', ' ').split()
    while len(words) > 1 and words[-1].lower() in SUFFIX:
        words.pop()
    return ' '.join(words)[:18]


def service(u):
    if u in MEMBER:
        return MEMBER[u]
    return names().get('svc', {}).get('%04X' % u) or ('member service 0x%04X' % u if u >= 0xFC00 else 'service 0x%04X' % u)


def fields(b):
    """The advertising data's fields: [(type, bytes)]."""
    res, i = [], 0
    while i < len(b):
        ln = b[i]
        if ln == 0 or i + 1 + ln > len(b):
            break
        res.append((b[i + 1], b[i + 2:i + 1 + ln]))
        i += 1 + ln
    return res


def hexs(b):
    return ' '.join('%02X' % x for x in b)


def s8(x):
    return x - 256 if x > 127 else x


def uuid128(b):
    h = b[::-1].hex().upper()
    return '%s-%s-%s-%s-%s' % (h[:8], h[8:12], h[12:16], h[16:20], h[20:])


def apple(v):
    """Apple's own messages inside its maker data: [(type, value)]."""
    res, i = [], 0
    while i + 1 < len(v):
        t, ln = v[i], v[i + 1]
        if i + 2 + ln > len(v):
            break
        res.append((t, v[i + 2:i + 2 + ln]))
        i += 2 + ln
    return res


def eddystone(d):
    if not d:
        return 'Eddystone (empty)'
    t = d[0]
    if t == 0x00 and len(d) >= 18:
        return 'Eddystone UID: namespace %s, instance %s, power at 0 m %d dBm' % (d[2:12].hex().upper(), d[12:18].hex().upper(), s8(d[1]))
    if t == 0x10 and len(d) >= 3:
        url = URL_SCHEME[d[2]] if d[2] < 4 else '?'
        for c in d[3:]:
            url += URL_CODES[c] if c < len(URL_CODES) else (chr(c) if 32 < c < 127 else '?')
        return 'Eddystone URL: %s (power at 0 m %d dBm)' % (url, s8(d[1]))
    if t == 0x20 and len(d) >= 14 and d[1] == 0:
        mv, temp = int.from_bytes(d[2:4], 'big'), int.from_bytes(d[4:6], 'big', signed=True) / 256
        cnt, up = int.from_bytes(d[6:10], 'big'), int.from_bytes(d[10:14], 'big') / 10
        return 'Eddystone telemetry: battery %s, %s, %d beacons sent, on for %s' % (
            '%.2f V' % (mv / 1000) if mv else 'not given', '%.1f °C' % temp if temp != -128 else 'no temperature', cnt, ago(up))
    if t == 0x30:
        return 'Eddystone EID (rotating id)'
    if t in (0x40, 0x41):
        return "Google Find My Device network tracker beacon%s" % (' (tracking protection mode)' if t == 0x41 else '')
    return 'Eddystone frame 0x%02X' % t


def service_data(u, d):
    if u == 0xFEAA:
        return eddystone(d)
    if u == 0xFD6F:
        return 'Exposure Notification (contact-tracing beacon)'
    if u == 0xFE2C:
        return 'Google Fast Pair: model 0x%s (ready to pair)' % d.hex().upper() if len(d) == 3 else 'Google Fast Pair: paired before (not ready to pair)'
    if u == 0xFE95 and len(d) >= 4:
        return 'Xiaomi MiBeacon: product 0x%04X' % int.from_bytes(d[2:4], 'little')
    if u in (0xFEED, 0xFEEC):
        return 'Tile tracker'
    if u == 0xFD5A:
        return 'Samsung SmartTag (Galaxy Find network)'
    if u == 0xFCB2 and len(d) >= 2:
        # draft-ledvina-apple-google-unwanted-trackers-03 s3.4.2/s3.9: network id, then a byte whose least
        # significant bit is 1 near its owner and 0 separated. The open spec Apple and Google wrote
        # together, so a Google tag and a newer third-party one both land here.
        return ('Tracker (the Apple/Google open spec), network 0x%02X: %s' %
                (d[0], 'with its owner' if d[1] & 1 else 'SEPARATED from its owner'))
    if u == 0xFCD2:
        return 'BTHome sensor data'
    return '%s: %s' % (service(u), hexs(d))


def ago(sec):
    sec = int(sec)
    if sec < 90:
        return '%d s' % sec
    if sec < 5400:
        return '%d min' % (sec // 60)
    return '%d h %d min' % (sec // 3600, sec % 3600 // 60)


# ---------------------------------------------------------------- keeping what the listener says

def note(d, o, now):
    r = o.get('r')
    d['cnt'] = d.get('cnt', 0) + 1
    d['rmin'] = min(d.get('rmin', r), r)
    d['rmax'] = max(d.get('rmax', r), r)
    h = d.setdefault('hist', [])
    if not h or now - h[-1][0] >= 0.5:
        h.append((now, r))
        while h and now - h[0][0] > 60:
            h.pop(0)
    if o.get('k') == 'wifi':
        if o.get('f'):
            d['f'] = o['f']
        if isinstance(o.get('x'), dict):
            d['x'] = o['x']
        return
    if 'at' in o:
        d['at'], d['e'] = o.get('at'), o.get('e')
    raw = o.get('d')
    if isinstance(raw, str) and len(raw) <= 64:
        ps = d.setdefault('ads', [])               # the device's different payloads, newest first (up to 4)
        if not ps or ps[0][0] != raw:
            ps[:] = [[raw, now]] + [p for p in ps if p[0] != raw][:3]
            d['_h'] = None                          # the list's short word is worked out again
        else:
            ps[0][1] = now


def hint(d):
    if d.get('_h') is not None:
        return d['_h']
    h = ''
    if d.get('k') == 'wifi':
        d['_h'] = ''
        return ''
    for raw, _ in d.get('ads', []):
        try:
            fs = fields(bytes.fromhex(raw))
        except ValueError:
            continue
        for t, v in fs:
            if t == 0xFF and len(v) >= 2:
                cid = int.from_bytes(v[:2], 'little')
                if cid == 0x004C:
                    for at, av in apple(v[2:]):
                        if at == 0x12:
                            h = 'SEPARATED' if len(av) >= 20 else 'with its owner'
                        elif at == 0x07 and len(av) >= 3 and int.from_bytes(av[1:3], 'little') in APPLE_MODEL:
                            h = APPLE_MODEL[int.from_bytes(av[1:3], 'little')]
                        elif at in APPLE_HINT and not h:
                            h = APPLE_HINT[at]
                elif cid == 0x0006 and microsoft(v[2:]):
                    h = microsoft(v[2:])[0]
                elif not h:
                    h = short_company(cid)
            elif t == 0x16 and len(v) >= 2:
                u = int.from_bytes(v[:2], 'little')
                if u in MEMBER:
                    h = MEMBER[u]
                elif u == 0xFEAA:
                    h = 'Find My Device' if len(v) > 2 and v[2] in (0x40, 0x41) else 'Eddystone'
                elif u == 0xFE2C and not h:
                    h = 'Fast Pair'
                elif u == 0xFD6F and not h:
                    h = 'Exposure Notif.'
            elif t == 0x19 and len(v) == 2 and not h:
                a = int.from_bytes(v, 'little')
                h = APPEAR_HID.get(a) or (APPEAR[a >> 6] if 0 < a >> 6 < len(APPEAR) else '')
            elif t in (0x02, 0x03) and len(v) >= 2 and not h:
                u = int.from_bytes(v[:2], 'little')
                if u in MEMBER:
                    h = MEMBER[u]
        if h:
            break
    d['_h'] = h[:20]
    return d['_h']


# ---------------------------------------------------------------- the details

def address_lines(addr, d):
    at = d.get('at')
    first = int(addr[:2], 16)
    rows = [['Address', addr.upper()]]
    if at == 0:
        rows.append(['Type', "public: the maker's fixed address"])
        rows.append(['Maker (from address)', oui(addr) or 'not in the maker list'])
    elif at == 1:
        top = first >> 6
        rows.append(['Type', {3: 'random, static: fixed until the device restarts or resets',
                              1: 'random, private: changes about every 15 min; only paired devices know it',
                              0: 'random, private, one-off: changes'}.get(top, 'random (reserved kind)')])
    else:
        rows.append(['Type', 'not reported (listener v1)'])
    return rows


def describe(addr, d, now, dist=None):
    k = d.get('k', 'ble')
    r = d.get('r')
    sections = []
    title = {'find-my': 'FIND MY TAG', 'apple': 'APPLE DEVICE', 'beacon': 'BEACON', 'ble': 'BLUETOOTH', 'wifi': 'WI-FI AP'}.get(k, k.upper())
    name = d.get('n', '')
    sig = [['Now', '%d dBm (smoothed)' % round(r) if r is not None else '—']]
    if 'rmin' in d:
        sig.append(['Lowest / highest', '%d / %d dBm' % (d['rmin'], d['rmax'])])
    if dist is not None and r is not None:
        sig.append(['Distance (rough)', '%.1f m' % dist])
    cnt, first, last = d.get('cnt', 0), d.get('first', now), d.get('last', now)
    span = max(1.0, now - first)
    sig.append(['Heard', '%d time%s (%.1f a second)' % (cnt, '' if cnt == 1 else 's', cnt / span) if k != 'wifi'
                else '%d time%s in the Wi-Fi list' % (cnt, '' if cnt == 1 else 's')])
    sig.append(['First heard', ago(now - first) + ' ago'])
    sig.append(['Last heard', '%.1f s ago' % (now - last) if now - last < 90 else ago(now - last) + ' ago'])
    if k == 'wifi':
        sections.append(['Address', wifi_address(addr, d)])
        sections.append(['Network', wifi_lines(d)])
        x = d.get('x') or {}
        if x.get('wps') and wps_rows(x['wps']):
            sections.append(['WPS (the access point says)', wps_rows(x['wps'])])
        sections.append(['Signal', sig])
    else:
        sections.append(['Address', address_lines(addr, d)])
        sections.append(['Signal', sig])
        adv = []
        if d.get('e') is not None:
            adv.append(['Sends', EVENT.get(d['e'], 'event %s' % d['e'])])
        seen = set()
        for raw, t in d.get('ads', []):
            try:
                fs = fields(bytes.fromhex(raw))
            except ValueError:
                continue
            for line in ad_lines(fs):
                if tuple(line) not in seen:
                    seen.add(tuple(line))
                    adv.append(line)
        if adv:
            sections.append(['What it sends', adv])
        rawl = [['%s ago' % ago(now - t) if now - t >= 1 else 'now', hexs(bytes.fromhex(raw)) or '(empty)'] for raw, t in d.get('ads', [])]
        if rawl:
            sections.append(['As sent (bytes)', rawl])
    hist = [[round(now - t, 1), v] for t, v in d.get('hist', [])]
    return {'title': title, 'name': name, 'k': k, 'sections': sections, 'hist': hist}


def ad_lines(fs):
    out = []
    for t, v in fs:
        if t == 0x01 and v:
            out.append(['Flags', ', '.join(n for i, n in enumerate(FLAGS) if v[0] >> i & 1) or 'none'])
        elif t in (0x08, 0x09, 0x30):
            out.append([AD[t], v.decode('utf-8', 'replace')])
        elif t == 0x0A and v:
            out.append(['Transmit power', '%d dBm' % s8(v[0])])
        elif t in (0x02, 0x03, 0x14):
            us = [int.from_bytes(v[i:i + 2], 'little') for i in range(0, len(v) - 1, 2)]
            out.append([AD[t], ', '.join('%s (%04X)' % (service(u), u) for u in us) or 'none'])
        elif t in (0x06, 0x07, 0x15):
            us = [uuid128(v[i:i + 16]) for i in range(0, len(v) - 15, 16)]
            out.append([AD[t], ', '.join('%s (%s)' % (names().get('svc128', {}).get(u, 'service'), u) for u in us) or 'none'])
        elif t == 0x16 and len(v) >= 2:
            out.append(['Service data', service_data(int.from_bytes(v[:2], 'little'), v[2:])])
        elif t == 0x19 and len(v) == 2:
            a = int.from_bytes(v, 'little')
            out.append(['Appearance', '%s (0x%04X)' % (APPEAR_HID.get(a) or (APPEAR[a >> 6] if a >> 6 < len(APPEAR) else 'category %d' % (a >> 6)), a)])
        elif t == 0xFF and len(v) >= 2:
            cid = int.from_bytes(v[:2], 'little')
            out.append(['Maker', '%s (0x%04X)' % (company(cid), cid)])
            if cid == 0x004C:
                for at, av in apple(v[2:]):
                    out.append(['Apple', apple_line(at, av)])
            elif cid == 0x0006 and microsoft(v[2:]):
                out.append(['Microsoft', microsoft(v[2:])[1]])
            elif len(v) > 2:
                out.append(['Maker data', hexs(v[2:])])
        elif t == 0x24 and v:
            out.append(['Web address', v[1:].decode('utf-8', 'replace')])
        elif t in AD:
            out.append([AD[t], hexs(v)])
        else:
            out.append(['Field 0x%02X' % t, hexs(v)])
    return out


def apple_line(t, v):
    name = APPLE.get(t, 'message 0x%02X' % t)
    if t == 0x12:
        # The battery is ONLY in the separated form. Measured on the kit, 2 Dec 2026: the near-owner form is
        # two bytes and its first byte was 0x00 on all 100 advertisements from 7 devices - so reading the top
        # two bits of it as a battery level reported "full" for every Apple device near its owner, off a byte
        # that does not carry one. fmtag.py has the whole note; this line is where it was being said.
        if len(v) >= 20:
            return ('Find My: SEPARATED from its owner - the state a planted tracker is in; battery %s '
                    '(as the beacon says)' % BATTERY[v[0] >> 6 & 3])
        if v:
            return 'Find My: with its owner (the short form, which carries no battery level)'
        return 'Find My'
    if t == 0x02 and len(v) >= 21:
        return 'iBeacon: %s, major %d, minor %d, power at 1 m %d dBm' % (
            uuid128(v[:16][::-1]), int.from_bytes(v[16:18], 'big'), int.from_bytes(v[18:20], 'big'), s8(v[20]))
    if t == 0x07 and len(v) >= 3:
        pid = int.from_bytes(v[1:3], 'little')
        return '%s: %s (model 0x%04X)' % (name, APPLE_MODEL[pid], pid) if pid in APPLE_MODEL \
            else '%s, model 0x%04X (not in the list)' % (name, pid)
    return name


def wifi_address(addr, d=None):
    rows = [['Address (BSSID)', addr.upper()]]
    if int(addr[:2], 16) & 2:
        d = d or {}
        mk, how, sure = ap_maker(addr, (), d.get('_sib', 0), d.get('n', ''), d.get('_fixed'))
        rows.append(['Kind', 'set by the access point itself (one for each network it runs; phone hotspots use random ones)'])
        rows.append(['Maker', mk + ('' if sure else '?') if mk else 'not known from its address'])
        if how:
            rows.append(['How it is known', how])
    else:
        rows.append(['Maker (from address)', oui(addr) or 'not in the maker list'])
    return rows


def wifi_lines(d):
    x, f = d.get('x') or {}, d.get('f')
    rows = [['Network name', d.get('n') or '(hidden)']]
    if f:
        band = '2.4 GHz' if f < 3000 else '5 GHz' if f < 5925 else '6 GHz'
        ch = x.get('ch') or (str((f - 2407) // 5) if f < 3000 else str((f - 5000) // 5) if f < 5925 else str((f - 5950) // 5))
        rows.append(['Channel', '%s (%s, %d MHz)' % (ch, band, f)])
    rows.append(['Width', '%d MHz' % x.get('w', 20)])
    std = x.get('std') or []
    rows.append(['Standard', 'Wi-Fi 7' if 'EHT' in std else 'Wi-Fi 6' + ('E' if f and f >= 5925 else '') if 'HE' in std
                 else 'Wi-Fi 5' if 'VHT' in std else 'Wi-Fi 4' if 'HT' in std else 'older (a/b/g)'])
    rows.append(['Security', security(x)])
    for lbl, key in (('Stations on it', 'sta'), ('Country', 'cc')):
        if x.get(key):
            rows.append([lbl, x[key]])
    if x.get('util'):
        try:
            rows.append(['Channel busy', '%d %%' % round(int(x['util']) * 100 / 255)])
        except ValueError:
            pass
    if x.get('bi'):
        rows.append(['Beacon every', '%s TU (about %d ms)' % (x['bi'], round(int(x['bi']) * 1.024)) if x['bi'].isdigit() else x['bi']])
    if x.get('cap'):
        rows.append(['Capability', x['cap']])
    return rows


def security(x):
    sec = x.get('sec') or {}
    rsn, wpa = sec.get('RSN'), sec.get('WPA')
    if rsn is not None:
        a = rsn.get('Authentication suites', '')
        words = a.split()
        kind = ('WPA2/WPA3-Personal' if 'PSK' in words and 'SAE' in words else 'WPA3-Personal' if 'SAE' in words
                else 'WPA2-Personal' if 'PSK' in words else 'Enterprise (802.1X)' if '802.1X' in a else
                'Enhanced Open (OWE)' if 'OWE' in words else 'WPA2 (%s)' % a if a else 'WPA2')
        if wpa is not None:
            kind += ' + old WPA'
        c = rsn.get('Pairwise ciphers')
        return kind + (', ' + c if c else '')
    if wpa is not None:
        return 'WPA (old), ' + wpa.get('Pairwise ciphers', '')
    return 'WEP (old)' if 'Privacy' in (x.get('cap') or '') else 'open (no password)' if x.get('cap') else 'not known'


def router(csi, now):
    if not csi or csi.get('state') != 'on':
        return None
    rt = csi.get('router') or {}
    rows = [['State', 'on for %s' % ago(csi.get('secs', 0))], ['Channel', csi.get('ch') or '—'],
            ['Reports', '%s a second' % round(csi.get('rate') or 0)]]
    if rt:
        rows += [['Signal', '%s dBm (middle of the last 60 reports)' % rt.get('r')], ['Distance (rough)', '%s m' % rt.get('m')]]
    rows.append(['Listens to', 'this router only (its address is the filter; it stays inside the Sensing tool)'])
    return {'title': 'ROUTER', 'name': 'Sensing listens to it', 'k': 'router', 'sections': [['Wi-Fi sensing', rows]], 'hist': []}
