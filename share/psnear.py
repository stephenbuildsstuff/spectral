# SPDX-License-Identifier: GPL-3.0-or-later
"""psnear.py: police, fire and EMS radio near the kit, for the radio app's Police screen.   (Spectral, 17 Nov 2026)

The sites come from ps-us.sqlite (or the older ps-tx.sqlite): the FCC's public licence database (ULS, private land
mobile, weekly), cut down to active public-safety licences with fixed transmitter sites in every US state and territory
(build_psdb.py on the shop server). Nothing in here is tied to one place: the position is always the kit's own (GPS).
Given a position it lists:
  - P25 trunked sites that OP25 can follow: trunked licences whose emissions say P25 (or digital of an unknown
    kind), one row per tower location (licences sharing a tower are one row; a simulcast licence is one row at its
    nearest tower), with their frequencies as the control-channel list to try;
  - analog channels: conventional analog FM frequencies of the licences nearby, one row per frequency (the nearest
    licensee named), with a rough kind from the licensee's name and the national interoperability names.
  - digital voice channels: frequencies whose licence says DMR or NXDN, one row per frequency. DMR rows can be
    listened to (OP25 parked on the one frequency, clear calls only); NXDN rows are listed so the screen is honest
    about what is on the air here, and marked as not decodable on this kit. A frequency licensed for analog as well
    says so - such a channel may be either at any moment. A frequency of a TRUNKED licence says that too: its calls
    come and go across the system's channels, and nothing here follows them.
The licence list does not say which channel is dispatch, which carries encryption, or whether it is used at all.
Nothing is sent anywhere; the position is only compared with the list on the kit.
"""
import math
import os
import sqlite3

HERE = os.path.dirname(os.path.abspath(__file__))
DB = next((p for p in (os.path.join(HERE, 'ps-us.sqlite'), os.path.join(HERE, 'ps-tx.sqlite'),
                       '/var/lib/spectral/ps-us.sqlite') if os.path.exists(p)),      # (the package's: spectral-setup --police-list)
          os.path.join(HERE, 'ps-us.sqlite'))
KM_PER_MI = 1.609344
# national interoperability channels (NIFOG): VHF and UHF calling and tactical channels, mutual aid
NATIONAL = {151.1375: 'VTAC11 interop', 154.4525: 'VTAC12 interop', 158.7375: 'VTAC13 interop', 159.4725: 'VTAC14 interop',
            155.7525: 'VCALL10 national calling', 154.2800: 'VFIRE21 fire mutual aid', 154.2650: 'VFIRE22 fire mutual aid',
            154.2950: 'VFIRE23 fire mutual aid', 155.4750: 'VLAW31 law enforcement mutual aid', 155.3400: 'VMED28 hospital/EMS',
            453.2125: 'UCALL40 national calling', 453.4625: 'UTAC41 interop', 453.7125: 'UTAC42 interop', 453.8625: 'UTAC43 interop'}
CATS = [  # (kind, words in the licensee's name), first match wins
    ('police', ('POLICE', 'SHERIFF', 'CONSTABLE', 'MARSHAL', 'PUBLIC SAFETY', 'DEPT OF PUBLIC SAFETY', 'LAW ENFORCEMENT', 'CRIMINAL', 'JAIL', 'CORRECTION')),
    ('fire', ('FIRE', 'EMERGENCY SERVICES DIST', 'E.S.D', ' ESD', 'RESCUE')),
    ('ems', ('EMS', 'AMBULANCE', 'HOSPITAL', 'MEDICAL', 'HEALTH', 'LIFE FLIGHT')),
    ('emergency', ('EMERGENCY MANAGEMENT', 'OFFICE OF EMERGENCY', 'HOMELAND', 'EMERGENCY COMMUNICATION', '911', 'E-911')),
    ('school', ('ISD', 'SCHOOL', 'UNIVERSITY', 'COLLEGE', 'UNIV ', 'ACADEMY')),
    ('city/county', ('CITY OF', ', CITY', 'COUNTY', 'TOWN OF', 'VILLAGE OF', 'STATE OF')),
]
CORE = ('police', 'fire', 'ems', 'emergency', 'city/county', 'national')


def km(lat1, lon1, lat2, lon2):
    p = math.pi / 180
    a = math.sin((lat2 - lat1) * p / 2) ** 2 + math.cos(lat1 * p) * math.cos(lat2 * p) * math.sin((lon2 - lon1) * p / 2) ** 2
    return 6371.0 * 2 * math.asin(math.sqrt(min(1.0, a)))


def kind_of(name):
    u = ' ' + (name or '').upper() + ' '
    for k, words in CATS:
        if any(w in u for w in words):
            return k
    return 'other'


KEEP = {'ISD', 'EMS', 'VFD', 'ECD', 'OEM', 'FD', 'PD', 'ESD', 'DPS', 'MUD', 'LLC', 'USA', 'II', 'III'}


def short(name):
    """A licensee name made shorter for a list row: 'EXAMPLE COUNTY EMERGENCY COMMUNICATIONS DISTRICT' -> 'Example County ECD'."""
    n = ' ' + (name or '').strip() + ' '
    for a, b in ((', CITY OF', ''), (' CITY OF ', ' '), (', COUNTY OF', ' County'), (' COUNTY OF ', ' '), (' VOLUNTEER FIRE DEPARTMENT', ' VFD'),
                 (' VOLUNTEER FIRE DEPT', ' VFD'), (' FIRE DEPARTMENT', ' FD'), (' POLICE DEPARTMENT', ' PD'), (' POLICE DEPT', ' PD'),
                 (' EMERGENCY COMMUNICATIONS DISTRICT', ' ECD'), (' EMERGENCY COMMUNICATION DISTRICT', ' ECD'),
                 (' EMERGENCY SERVICES DISTRICT', ' ESD'), (' UNIVERSAL SERVICES', ''), (' OFFICE OF EMERGENCY MANAGEMENT', ' OEM'),
                 (' - OFFICE OF EMERGEN', ' OEM'), (' INDEPENDENT SCHOOL DISTRICT', ' ISD'), (' DEPARTMENT OF PUBLIC SAFETY', ' DPS')):
        i = n.upper().find(a)
        if i >= 0:
            n = n[:i] + b + n[i + len(a):]
    words = []
    for w in n.replace(' ,', ',').split():
        bare = w.strip(',.-()')
        if bare.isupper() and bare not in KEEP and len(bare) > 2:
            w = w.replace(bare, bare.capitalize())
        elif bare.lower() in ('of', 'and', 'the') and words:
            w = w.lower()
        words.append(w)
    return ' '.join(words).strip(' ,-')[:40]


class Near:
    def __init__(self, path=DB):
        self.path, self._db, self.meta = path, None, {}

    def db(self):
        if self._db is None:
            self._db = sqlite3.connect('file:%s?mode=ro' % self.path, uri=True, check_same_thread=False)
            self.meta = dict(self._db.execute('SELECT k, v FROM meta').fetchall())
        return self._db

    def available(self):
        return os.path.exists(self.path)

    def place(self, lat, lon):
        """The nearest town in the list (a name for the screen instead of coordinates)."""
        d = 0.25
        best = None
        for t_lat, t_lon, city in self.db().execute('SELECT lat, lon, city FROM towers WHERE lat BETWEEN ? AND ? AND lon BETWEEN ? AND ? AND city != ""',
                                                     (lat - d, lat + d, lon - d, lon + d)):
            k = km(lat, lon, t_lat, t_lon)
            if best is None or k < best[0]:
                best = (k, city)
        return best[1] if best else ''

    def query(self, lat, lon, analog_mi=25.0, p25_mi=50.0, scope='core', n_p25=20, n_analog=60, n_digital=40):
        db = self.db()
        reach = max(analog_mi, p25_mi) * KM_PER_MI
        dlat = reach / 111.0
        dlon = dlat / max(0.2, math.cos(lat * math.pi / 180))
        towers = db.execute('''SELECT t.site, t.lat, t.lon, t.city, s.call, s.svc, s.lic, s.trunked, s.kinds, s.towers
                               FROM towers t JOIN sites s ON s.id = t.site
                               WHERE t.lat BETWEEN ? AND ? AND t.lon BETWEEN ? AND ?''',
                            (lat - dlat, lat + dlat, lon - dlon, lon + dlon)).fetchall()
        site_best = {}                                # site -> (km, tower row)
        for row in towers:
            k = km(lat, lon, row[1], row[2])
            if row[0] not in site_best or k < site_best[row[0]][0]:
                site_best[row[0]] = (k, row)
        # P25 trunked: one row per tower (licences sharing it together), a simulcast licence at its nearest tower
        clusters = {}
        for sid, (k, row) in site_best.items():
            _, t_lat, t_lon, city, call, svc, lic, trunked, kinds, ntw = row
            ks = set(kinds.split(','))
            if not trunked or not ks & {'p25', 'digital'} or k > p25_mi * KM_PER_MI:
                continue
            key = 's%d' % sid if ntw > 1 else 't%d_%d' % (round(t_lat / 0.003), round(t_lon / 0.003))
            c = clusters.setdefault(key, {'key': key, 'km': k, 'lics': [], 'calls': [], 'sites': [], 'city': city,
                                          'towers': ntw, 'p25': False})
            c['km'] = min(c['km'], k)
            c['sites'].append(sid)
            if lic not in c['lics']:
                c['lics'].append(lic)
            c['calls'].append(call)
            c['p25'] = c['p25'] or 'p25' in ks
        p25 = sorted(clusters.values(), key=lambda c: c['km'])[:n_p25]
        for c in p25:
            fs = db.execute('SELECT DISTINCT mhz FROM freqs WHERE site IN (%s) ORDER BY mhz' % ','.join('?' * len(c['sites'])),
                            c['sites']).fetchall()
            c['freqs'] = [round(f[0], 5) for f in fs]
            c['name'] = ' + '.join(short(x) for x in c['lics'][:2]) + (' +%d' % (len(c['lics']) - 2) if len(c['lics']) > 2 else '')
            c['mi'] = round(c['km'] / KM_PER_MI, 1)
            c['kind'] = 'P25' if c['p25'] else 'digital (P25?)'
        # analog: conventional licences' analog FM frequencies, one row per frequency
        chans = {}
        near_sites = [sid for sid, (k, row) in site_best.items() if not row[7] and k <= analog_mi * KM_PER_MI]
        if near_sites:
            q = 'SELECT site, mhz, kinds FROM freqs WHERE site IN (%s)' % ','.join('?' * len(near_sites))
            for sid, mhz, kinds in db.execute(q, near_sites):
                if 'analog' not in kinds.split(','):
                    continue
                k, row = site_best[sid]
                mhz = round(mhz, 5)
                nat = NATIONAL.get(round(mhz, 4))
                cat = 'national' if nat else kind_of(row[6])
                ch = chans.get(mhz)
                if ch is None:
                    chans[mhz] = {'mhz': mhz, 'km': k, 'lic': row[6], 'city': row[3], 'cat': cat, 'nat': nat or '', 'others': 0}
                else:
                    ch['others'] += 1
                    if k < ch['km']:
                        ch.update(km=k, lic=row[6], city=row[3], cat=cat if not nat else 'national')
        analog = [c for c in chans.values() if scope == 'all' or c['cat'] in CORE]
        prio = {'national': 0, 'police': 0, 'fire': 0, 'ems': 0, 'emergency': 1, 'city/county': 1}
        analog.sort(key=lambda c: (round(c['km'] / 3), prio.get(c['cat'], 2), c['mhz']))
        analog = analog[:n_analog]
        for c in analog:
            c['mi'] = round(c['km'] / KM_PER_MI, 1)
            c['name'] = short(c['lic'])
        # digital voice: DMR and NXDN frequencies of the licences nearby (the analog list's distance), one row each
        dchans = {}
        dig_sites = [sid for sid, (k, row) in site_best.items() if k <= analog_mi * KM_PER_MI]
        if dig_sites:
            q = 'SELECT site, mhz, kinds FROM freqs WHERE site IN (%s)' % ','.join('?' * len(dig_sites))
            for sid, mhz, kinds in db.execute(q, dig_sites):
                ks = set(kinds.split(','))
                modes = sorted(ks & {'dmr', 'nxdn'})
                if not modes:
                    continue
                k, row = site_best[sid]
                mhz = round(mhz, 5)
                ch = dchans.get(mhz)
                if ch is None:
                    ch = dchans[mhz] = {'mhz': mhz, 'km': k, 'lic': row[6], 'city': row[3], 'cat': kind_of(row[6]),
                                        'modes': set(), 'analog': False, 'trunked': False, 'others': 0}
                else:
                    ch['others'] += 1
                    if k < ch['km']:
                        ch.update(km=k, lic=row[6], city=row[3], cat=kind_of(row[6]))
                ch['modes'].update(modes)
                ch['analog'] = ch['analog'] or 'analog' in ks
                ch['trunked'] = ch['trunked'] or bool(row[7])
        shown = [c for c in dchans.values() if scope == 'all' or c['cat'] in CORE]
        # DMR first (it can be listened to), then by distance like the analog list
        shown.sort(key=lambda c: (0 if 'dmr' in c['modes'] else 1, round(c['km'] / 3), prio.get(c['cat'], 2), c['mhz']))
        digital = shown[:n_digital]
        for c in digital:
            c['mi'] = round(c['km'] / KM_PER_MI, 1)
            c['name'] = short(c['lic'])
            c['modes'] = sorted(c['modes'])
        return {'p25': p25, 'analog': analog, 'digital': digital, 'hidden_digital': len(dchans) - len(shown),
                'hidden': len(chans) - len([c for c in chans.values() if scope == 'all' or c['cat'] in CORE]),
                'source': self.meta.get('file_date', ''), 'built': self.meta.get('built', '')}
