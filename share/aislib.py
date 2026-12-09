# SPDX-License-Identifier: GPL-3.0-or-later
"""AIS for the radio app's Ships screen: what ships, aids to navigation and base stations broadcast on 161.975 and
162.025 MHz, as the NMEA lines (!AIVDM) a decoder such as AIS-catcher writes. Receive only. Sentences (checksum,
multi-part reassembly), the 6-bit payload, message types 1-3 and 18/19 (positions), 5 and 24 (names, call signs,
types, sizes, destination), 4 (base stations), 21 (aids to navigation), 27 (long-range position); the table of
vessels heard (Ships). The encoder makes made-up traffic for the tests."""
import time

NAV_STATUS = ['under way (engine)', 'at anchor', 'not under command', 'restricted manoeuvrability',
              'constrained by draught', 'moored', 'aground', 'fishing', 'under way (sailing)', '', '', 'towing astern',
              'pushing ahead', '', 'AIS-SART active', '']
SPECIAL = {30: 'fishing', 31: 'towing', 32: 'towing (large)', 33: 'dredging', 34: 'diving', 35: 'military',
           36: 'sailing', 37: 'pleasure craft', 50: 'pilot', 51: 'search and rescue', 52: 'tug', 53: 'port tender',
           54: 'anti-pollution', 55: 'law enforcement', 58: 'medical', 59: 'noncombatant'}
AID_TYPE = {1: 'reference point', 2: 'RACON', 3: 'fixed structure', 5: 'light', 6: 'light (sectors)',
            9: 'beacon', 20: 'buoy', 21: 'buoy', 22: 'buoy', 23: 'buoy', 24: 'buoy', 25: 'buoy', 26: 'buoy',
            27: 'buoy', 28: 'buoy', 29: 'buoy', 30: 'buoy', 31: 'buoy'}


def ship_kind(t):
    """The ship type code's group: (short word for colours and filters, text)."""
    if t is None or t <= 0:
        return 'other', ''
    if t in SPECIAL:
        w = SPECIAL[t]
        return ('fishing' if t == 30 else 'pleasure' if t in (36, 37) else 'special'), w
    d = t // 10
    return {2: ('special', 'wing in ground'), 4: ('passenger', 'high-speed craft'), 6: ('passenger', 'passenger'),
            7: ('cargo', 'cargo'), 8: ('tanker', 'tanker'), 9: ('other', 'other type')}.get(d, ('other', ''))


def nmea_ok(line):
    """The sentence between ! and *, if its checksum is right."""
    line = line.strip()
    if not line or line[0] not in '!$' or '*' not in line:
        return None
    body, _, cs = line[1:].rpartition('*')
    x = 0
    for ch in body:
        x ^= ord(ch)
    try:
        return body if int(cs[:2], 16) == x else None
    except ValueError:
        return None


def checksum(body):
    x = 0
    for ch in body:
        x ^= ord(ch)
    return '%02X' % x


def unarmor(payload, fill=0):
    """The 6-bit armoured payload as one big integer and its bit length."""
    v, n = 0, 0
    for ch in payload:
        c = ord(ch) - 48
        if c > 40:
            c -= 8
        if not 0 <= c < 64:
            raise ValueError('bad payload character')
        v = (v << 6) | c
        n += 6
    if fill:
        v >>= fill
        n -= fill
    return v, n


class Bits:
    def __init__(self, v, n):
        self.v, self.n = v, n

    def u(self, start, width):
        if start + width > self.n:
            return None
        return (self.v >> (self.n - start - width)) & ((1 << width) - 1)

    def s(self, start, width):
        x = self.u(start, width)
        if x is None:
            return None
        return x - (1 << width) if x >> (width - 1) else x

    def text(self, start, width):
        out = []
        for k in range(start, min(start + width, self.n - 5), 6):
            c = self.u(k, 6)
            out.append(chr(c + 64) if c < 32 else chr(c))
        return ''.join(out).split('@')[0].strip()


def position(b, lon_at, lat_at, lon_w=28, lat_w=27, scale=600000.0):
    lon, lat = b.s(lon_at, lon_w), b.s(lat_at, lat_w)
    if lon is None or lat is None:
        return None, None
    lon, lat = lon / scale, lat / scale
    if not (-180 <= lon <= 180 and -90 <= lat <= 90) or (lon == 0 and lat == 0):
        return None, None                         # 181 / 91: not available
    return round(lat, 6), round(lon, 6)


def decode(v, n):
    """One message (payload bits) as a dict: type, mmsi and what that type carries (None where not available)."""
    b = Bits(v, n)
    t, mmsi = b.u(0, 6), b.u(8, 30)
    if t is None or mmsi is None:
        return None
    m = {'type': t, 'mmsi': mmsi}
    if t in (1, 2, 3) and n >= 168:
        sp, cog, hdg, st = b.u(50, 10), b.u(116, 12), b.u(128, 9), b.u(38, 4)
        lat, lon = position(b, 61, 89)
        rot = b.s(42, 8)
        m.update({'status': st, 'sog': None if sp == 1023 else sp / 10.0, 'lat': lat, 'lon': lon,
                  'cog': None if cog is None or cog >= 3600 else cog / 10.0, 'hdg': None if hdg is None or hdg >= 360 else hdg,
                  'turn': None if rot in (None, -128) else rot})
    elif t == 18 and n >= 168:
        sp, cog, hdg = b.u(46, 10), b.u(112, 12), b.u(124, 9)
        lat, lon = position(b, 57, 85)
        m.update({'sog': None if sp == 1023 else sp / 10.0, 'lat': lat, 'lon': lon, 'class_b': True,
                  'cog': None if cog is None or cog >= 3600 else cog / 10.0, 'hdg': None if hdg is None or hdg >= 360 else hdg})
    elif t == 19 and n >= 312:
        sp, cog, hdg = b.u(46, 10), b.u(112, 12), b.u(124, 9)
        lat, lon = position(b, 57, 85)
        m.update({'sog': None if sp == 1023 else sp / 10.0, 'lat': lat, 'lon': lon, 'class_b': True,
                  'cog': None if cog is None or cog >= 3600 else cog / 10.0, 'hdg': None if hdg is None or hdg >= 360 else hdg,
                  'name': b.text(143, 120), 'shiptype': b.u(263, 8), 'length': (b.u(271, 9) or 0) + (b.u(280, 9) or 0),
                  'beam': (b.u(289, 6) or 0) + (b.u(295, 6) or 0)})
    elif t == 5 and n >= 420:
        m.update({'imo': b.u(40, 30) or None, 'callsign': b.text(70, 42), 'name': b.text(112, 120), 'shiptype': b.u(232, 8),
                  'length': (b.u(240, 9) or 0) + (b.u(249, 9) or 0), 'beam': (b.u(258, 6) or 0) + (b.u(264, 6) or 0),
                  'draught': (b.u(294, 8) or 0) / 10.0 or None, 'dest': b.text(302, 120)})
        mo, d, h, mi = b.u(274, 4), b.u(278, 5), b.u(283, 5), b.u(288, 6)
        if mo and d and h is not None and h < 24 and mi is not None and mi < 60:
            m['eta'] = '%02d-%02d %02d:%02d' % (mo, d, h, mi)
    elif t == 24 and n >= 160:
        part = b.u(38, 2)
        if part == 0:
            m.update({'part': 0, 'name': b.text(40, 120)})
        elif part == 1 and n >= 162:
            m.update({'part': 1, 'shiptype': b.u(40, 8), 'callsign': b.text(90, 42),
                      'length': (b.u(132, 9) or 0) + (b.u(141, 9) or 0), 'beam': (b.u(150, 6) or 0) + (b.u(156, 6) or 0)})
        m['class_b'] = True
    elif t == 4 and n >= 168:
        lat, lon = position(b, 79, 107)
        m.update({'lat': lat, 'lon': lon, 'base': True})
    elif t == 21 and n >= 272:
        lat, lon = position(b, 164, 192)
        m.update({'aid': b.u(38, 5), 'name': b.text(43, 120), 'lat': lat, 'lon': lon})
        if n >= 272 + 6:
            ext = b.text(272, (n - 272) // 6 * 6)
            if ext:
                m['name'] = (m['name'] + ext).strip()
    elif t == 27 and n >= 96:
        lat, lon = position(b, 44, 62, 18, 17, 600.0)
        sp, cog = b.u(79, 6), b.u(85, 9)
        m.update({'status': b.u(40, 4), 'lat': lat, 'lon': lon, 'sog': None if sp == 63 else float(sp),
                  'cog': None if cog is None or cog >= 511 else float(cog)})
    return m


class Assembler:
    """NMEA lines in, whole messages out (multi-part sentences put back together)."""

    def __init__(self):
        self.parts = {}
        self.bad = self.good = 0

    def line(self, line, now=None):
        now = time.time() if now is None else now
        body = nmea_ok(line)
        if body is None:
            if line.strip():
                self.bad += 1
            return None
        f = body.split(',')
        if len(f) < 7 or f[0][2:5] not in ('VDM', 'VDO'):     # VDO: a transponder's own reports
            return None
        try:
            count, num, fill = int(f[1]), int(f[2]), int(f[6] or 0)
        except ValueError:
            self.bad += 1
            return None
        seq, ch, payload = f[3], f[4], f[5]
        if count == 1:
            return self.done(payload, fill, ch)
        key = (seq, ch)
        p = self.parts.get(key)
        if p is None or now - p['t'] > 4 or num == 1:
            p = self.parts[key] = {'t': now, 'n': count, 'got': {}}
        p['got'][num] = (payload, fill)
        if len(p['got']) == p['n'] and all(k in p['got'] for k in range(1, p['n'] + 1)):
            del self.parts[key]
            return self.done(''.join(p['got'][k][0] for k in range(1, p['n'] + 1)), p['got'][p['n']][1], ch)
        for k in [k for k, q in self.parts.items() if now - q['t'] > 4]:
            del self.parts[k]
        return None

    def done(self, payload, fill, ch):
        try:
            v, n = unarmor(payload, fill)
            m = decode(v, n)
        except ValueError:
            self.bad += 1
            return None
        if m is None:
            self.bad += 1
            return None
        self.good += 1
        m['ch'] = ch
        return m


class Ships:
    """The vessels (and aids, and base stations) heard, by MMSI."""
    KEEP = 1800                                   # seconds a vessel stays on the list after it was last heard

    def __init__(self):
        self.v = {}
        self.msgs, self.started, self.types = 0, time.time(), {}

    def add(self, m, now=None):
        now = time.time() if now is None else now
        self.msgs += 1
        self.types[m['type']] = self.types.get(m['type'], 0) + 1
        s = self.v.setdefault(m['mmsi'], {'mmsi': m['mmsi'], 'first': now, 'msgs': 0})
        s['msgs'] += 1
        s['last'] = now
        for k in ('lat', 'lon', 'sog', 'cog', 'hdg', 'status', 'turn', 'name', 'callsign', 'shiptype', 'length', 'beam',
                  'draught', 'dest', 'eta', 'imo', 'class_b', 'base', 'aid', 'ch'):
            if m.get(k) is not None and m.get(k) != '':
                s[k] = m[k]
        if m.get('lat') is not None:
            s['pos_at'] = now
        if len(self.v) > 3000:                    # a very busy port: keep the newest
            for k in sorted(self.v, key=lambda x: self.v[x]['last'])[:500]:
                del self.v[k]

    def snapshot(self, now=None):
        now = time.time() if now is None else now
        for k in [k for k, s in self.v.items() if now - s['last'] > self.KEEP]:
            del self.v[k]
        out = []
        for s in sorted(self.v.values(), key=lambda x: -x['last']):
            d = dict(s)
            kind, text = ship_kind(s.get('shiptype'))
            d['kind'] = 'base' if s.get('base') else 'aid' if s.get('aid') is not None else kind
            d['type_text'] = 'base station' if s.get('base') else AID_TYPE.get(s.get('aid'), 'aid to navigation') if s.get('aid') is not None else text
            d['status_text'] = NAV_STATUS[s['status']] if s.get('status') is not None and s['status'] < 16 else ''
            d['seen'] = round(now - s['last'], 1)
            d['pos_age'] = round(now - s['pos_at'], 1) if s.get('pos_at') else None
            for k in ('first', 'last', 'pos_at'):
                d.pop(k, None)
            out.append(d)
        return {'now': now, 'ships': out, 'msgs': self.msgs, 'types': {str(k): v for k, v in sorted(self.types.items())},
                'since': self.started}


# --------------------------------------------------------------------------------------------- made-up traffic
def armor(bits):
    """A bit string ('0'/'1') as the 6-bit payload and its fill bits."""
    fill = (-len(bits)) % 6
    bits += '0' * fill
    out = []
    for k in range(0, len(bits), 6):
        c = int(bits[k:k + 6], 2)
        out.append(chr(c + 48 if c < 40 else c + 56))
    return ''.join(out), fill


def _u(x, w):
    return format(x & ((1 << w) - 1), '0%db' % w)


def _t(s, w):
    out = ''
    for ch in (s.upper() + '@' * (w // 6))[:w // 6]:
        c = ord(ch)
        c = c - 64 if 64 <= c < 96 else c if 32 <= c < 64 else 32
        out += _u(c, 6)
    return out


def encode(m):
    """A message dict (as decode() gives) as payload bits, for the types the tests make: 1, 4, 5, 18, 21, 24."""
    t, mmsi = m['type'], m['mmsi']
    lat = int(round((91 if m.get('lat') is None else m['lat']) * 600000))
    lon = int(round((181 if m.get('lon') is None else m['lon']) * 600000))
    sog = 1023 if m.get('sog') is None else int(round(m['sog'] * 10))
    cog = 3600 if m.get('cog') is None else int(round(m['cog'] * 10))
    hdg = 511 if m.get('hdg') is None else int(m['hdg'])
    head = _u(t, 6) + _u(0, 2) + _u(mmsi, 30)
    if t in (1, 2, 3):
        b = head + _u(m.get('status', 0), 4) + _u(-128 if m.get('turn') is None else m['turn'], 8) + _u(sog, 10) + '0' + \
            _u(lon, 28) + _u(lat, 27) + _u(cog, 12) + _u(hdg, 9) + _u(30, 6) + '00' + '000' + '0' + _u(0, 19)
    elif t == 18:
        b = head + _u(0, 8) + _u(sog, 10) + '0' + _u(lon, 28) + _u(lat, 27) + _u(cog, 12) + _u(hdg, 9) + _u(30, 6) + \
            _u(0, 2) + '1' + '0' + '1' + '1' + '1' + '0' + '0' + _u(0, 20)
    elif t == 5:
        L, B = m.get('length', 0), m.get('beam', 0)
        eta = m.get('eta_parts', (0, 0, 24, 60))
        b = head + _u(0, 2) + _u(m.get('imo') or 0, 30) + _t(m.get('callsign', ''), 42) + _t(m.get('name', ''), 120) + \
            _u(m.get('shiptype', 0), 8) + _u(L // 2, 9) + _u(L - L // 2, 9) + _u(B // 2, 6) + _u(B - B // 2, 6) + _u(1, 4) + \
            _u(eta[0], 4) + _u(eta[1], 5) + _u(eta[2], 5) + _u(eta[3], 6) + _u(int(round((m.get('draught') or 0) * 10)), 8) + \
            _t(m.get('dest', ''), 120) + '0' + '0'
    elif t == 24:
        if m.get('part', 0) == 0:
            b = head + _u(0, 2) + _t(m.get('name', ''), 120) + _u(0, 8)
        else:
            L, B = m.get('length', 0), m.get('beam', 0)
            b = head + _u(1, 2) + _u(m.get('shiptype', 0), 8) + _t('ABC', 18) + _u(0, 4) + _u(0, 20) + _t(m.get('callsign', ''), 42) + \
                _u(L // 2, 9) + _u(L - L // 2, 9) + _u(B // 2, 6) + _u(B - B // 2, 6) + _u(0, 6)
    elif t == 4:
        b = head + _u(2026, 14) + _u(11, 4) + _u(17, 5) + _u(10, 5) + _u(0, 6) + _u(0, 6) + '1' + _u(lon, 28) + _u(lat, 27) + \
            _u(7, 4) + _u(0, 10) + '0' + _u(0, 19)
    elif t == 21:
        b = head + _u(m.get('aid', 20), 5) + _t(m.get('name', ''), 120) + '1' + _u(lon, 28) + _u(lat, 27) + _u(0, 9) + \
            _u(0, 9) + _u(0, 6) + _u(0, 6) + _u(7, 4) + _u(60, 6) + '0' + _u(0, 8) + '0' + '0' + '0' + '0'
    else:
        raise ValueError('type %d is not made here' % t)
    return b


def sentences(m, ch='A', seq=0):
    """A message as !AIVDM lines (two for a type 5)."""
    payload, fill = armor(encode(m))
    chunks = [payload[k:k + 60] for k in range(0, len(payload), 60)] or ['']
    out = []
    for k, c in enumerate(chunks, 1):
        body = 'AIVDM,%d,%d,%s,%s,%s,%d' % (len(chunks), k, (str(seq % 10) if len(chunks) > 1 else ''), ch, c,
                                            fill if k == len(chunks) else 0)
        out.append('!%s*%s' % (body, checksum(body)))
    return out
