#!/usr/bin/python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""build_psdb.py: the radio app's list of public-safety radio sites, from the FCC's public licence database.
(Spectral, 17 Nov 2026)

Input: the FCC ULS weekly full file of private land mobile licences (l_LMpriv.zip, data.fcc.gov/download/pub/uls/
complete/), unpacked: HD.dat (licences), EN.dat (licensees), LO.dat (locations), FR.dat (frequencies), EM.dat
(emissions). Pipe-separated, one record per line.
Kept: active licences of the public-safety radio services (PW, YW, GP, YP, GE, YE, GF, YF, SG, SY, SL); fixed
locations with coordinates in the chosen states; the frequencies those locations transmit on as bases or repeaters
(station classes FB*, not mobiles or control stations).
Output: an SQLite file with sites (one per licence location; simulcast towers of a licence with the same frequencies
are one site) and their frequencies, each with what the emissions say (analog FM, P25, DMR, NXDN, other digital).

  python3 build_psdb.py ULS_DIR OUT.sqlite [STATES]       (STATES: two-letter codes, e.g. CO,NM; default every state)
The radio app looks for ps-us.sqlite beside its files (/usr/local/share/digi-radio by hand), or in
/var/lib/spectral (the package: sudo spectral-setup --police-list builds it there).
"""
import collections
import os
import sqlite3
import sys
import time

PS = {'PW', 'YW', 'GP', 'YP', 'GE', 'YE', 'GF', 'YF', 'SG', 'SY', 'SL'}
TRUNKED_SVC = {'YW', 'YP', 'YE', 'YF', 'SY'}


def rows(path):
    with open(path, encoding='latin-1', newline='') as f:
        for line in f:
            yield line.rstrip('\r\n').split('|')


def num(x):
    try:
        return float(x)
    except ValueError:
        return None


def dms(d, m, s, h):
    d, m, s = num(d), num(m), num(s)
    if d is None:
        return None
    v = d + (m or 0) / 60 + (s or 0) / 3600
    return -v if h in ('S', 'W') else v


def mode_of(ems):
    """What the emission designators say: a set of 'analog', 'p25', 'dmr', 'nxdn', 'data', 'digital'.
    P25 phase 1: 8K10F1E/D/W, 8K10F7W; phase 2 (TDMA): 8K70D1W, 8K70D7W, 9K70D1W, 9K80D7W; simulcast LSM: 5K76G1E.
    DMR: 7K60F*. NXDN: 4K00F*, 4K10F*, 8K30F*. Analog FM voice: *F3E. Mixed analog/digital (F9W) and others are
    'digital' (could be P25: some TxWARN sites are licensed 16K0F3E + 16K0F9W)."""
    out = set()
    for e in ems:
        e = e.upper().strip()
        if not e:
            continue
        if e.endswith('F3E') or e.endswith('F3F'):
            out.add('analog')
        elif e.startswith(('8K10F1', '8K10F7', '8K70D', '9K70D', '9K80D7', '5K76G')):
            out.add('p25')
        elif e.startswith('7K60F'):
            out.add('dmr')
        elif e.startswith(('4K00F', '4K10F', '8K30F')):
            out.add('nxdn')
        elif e.endswith(('D', 'B')) and not e.endswith('W'):
            out.add('data')
        else:
            out.add('digital')
    return out


def main():
    src, out = sys.argv[1], sys.argv[2]
    pick = sys.argv[3].upper() if len(sys.argv) > 3 else 'ALL'
    states = None if pick == 'ALL' else set(pick.split(','))
    t0 = time.time()
    lic = {}                                          # usi -> [call, service]
    for r in rows(os.path.join(src, 'HD.dat')):
        if len(r) > 6 and r[0] == 'HD' and r[5] == 'A' and r[6] in PS:
            lic[r[1]] = [r[4], r[6]]
    names = {}
    for r in rows(os.path.join(src, 'EN.dat')):
        if len(r) > 7 and r[0] == 'EN' and r[5] == 'L' and r[1] in lic:
            names[r[1]] = r[7].strip()
    locs = {}                                         # (usi, loc) -> (lat, lon, city, county, state)
    for r in rows(os.path.join(src, 'LO.dat')):
        if len(r) > 26 and r[0] == 'LO' and r[1] in lic and r[6] == 'F' and (states is None or r[14] in states):
            lat, lon = dms(r[19], r[20], r[21], r[22]), dms(r[23], r[24], r[25], r[26])
            if lat is not None and lon is not None and -90 < lat < 90 and -180 < lon < 180:
                locs[(r[1], r[8])] = (lat, lon, r[12].strip().title(), r[13].strip().title(), r[14])
    freqs = collections.defaultdict(dict)             # (usi, loc) -> {MHz: [classes, erp]}
    for r in rows(os.path.join(src, 'FR.dat')):
        if len(r) > 16 and r[0] == 'FR' and (r[1], r[6]) in locs:
            cls = r[8].strip().upper()
            mhz = num(r[10])
            if not mhz or not cls.startswith('FB') or not 25 <= mhz <= 1000:
                continue
            f = freqs[(r[1], r[6])].setdefault(round(mhz, 5), [set(), 0.0])
            f[0].add(cls)
            f[1] = max(f[1], num(r[16]) or 0.0)
    ems = collections.defaultdict(set)                # (usi, loc, MHz) -> emissions
    for r in rows(os.path.join(src, 'EM.dat')):
        if len(r) > 9 and r[0] == 'EM' and (r[1], r[5]) in freqs:
            mhz = num(r[7])
            if mhz:
                ems[(r[1], r[5], round(mhz, 5))].add(r[9])
    # one site per licence and set of frequencies: simulcast towers of a licence carry the same frequencies
    groups = collections.defaultdict(list)
    for (usi, loc), fs in freqs.items():
        groups[(usi, tuple(sorted(fs)))].append(loc)
    if os.path.exists(out):
        os.unlink(out)
    db = sqlite3.connect(out)
    db.executescript('''
      CREATE TABLE sites (id INTEGER PRIMARY KEY, call TEXT, svc TEXT, lic TEXT, city TEXT, county TEXT, state TEXT,
                          lat REAL, lon REAL, towers INTEGER, trunked INTEGER, kinds TEXT);
      CREATE TABLE towers (site INTEGER, lat REAL, lon REAL, city TEXT);
      CREATE TABLE freqs (site INTEGER, mhz REAL, cls TEXT, erp REAL, kinds TEXT, em TEXT);
      CREATE TABLE meta (k TEXT PRIMARY KEY, v TEXT);''')
    n_site = n_freq = 0
    for (usi, fset), loclist in sorted(groups.items()):
        call, svc = lic[usi]
        pts = [locs[(usi, l)] for l in loclist]
        lat = sum(p[0] for p in pts) / len(pts)
        lon = sum(p[1] for p in pts) / len(pts)
        fs = freqs[(usi, loclist[0])]
        kinds_all = set()
        trunked = svc in TRUNKED_SVC or any('FB8' in fs[m][0] for m in fs)
        fr = []
        for mhz in fset:
            e = set()
            for l in loclist:
                e |= ems.get((usi, l, mhz), set())
            k = mode_of(e)
            kinds_all |= k
            fr.append((mhz, ','.join(sorted(fs[mhz][0])), fs[mhz][1], ','.join(sorted(k)), ','.join(sorted(e))[:80]))
        n_site += 1
        cur = db.execute('INSERT INTO sites (call, svc, lic, city, county, state, lat, lon, towers, trunked, kinds) VALUES (?,?,?,?,?,?,?,?,?,?,?)',
                         (call, svc, names.get(usi, ''), pts[0][2], pts[0][3], pts[0][4], round(lat, 5), round(lon, 5),
                          len(pts), int(trunked), ','.join(sorted(kinds_all))))
        sid = cur.lastrowid
        db.executemany('INSERT INTO towers VALUES (?,?,?,?)', [(sid, round(p[0], 5), round(p[1], 5), p[2]) for p in pts])
        db.executemany('INSERT INTO freqs VALUES (?,?,?,?,?,?)', [(sid,) + x for x in fr])
        n_freq += len(fr)
    db.execute('CREATE INDEX sites_lat ON sites(lat)')
    db.execute('CREATE INDEX freqs_site ON freqs(site)')
    counts = open(os.path.join(src, 'counts'), errors='replace').read().strip().splitlines() if os.path.exists(os.path.join(src, 'counts')) else []
    meta = {'source': 'FCC ULS weekly l_LMpriv.zip (public licence database)', 'built': time.strftime('%Y-%m-%d %H:%M:%S'),
            'states': 'ALL' if states is None else ','.join(sorted(states)), 'sites': str(n_site), 'freqs': str(n_freq),
            'licences': str(len({u for (u, _) in groups})), 'file_date': counts[0][:80] if counts else ''}
    db.executemany('INSERT INTO meta VALUES (?,?)', meta.items())
    db.commit()
    db.execute('VACUUM')
    db.close()
    print('licences kept %d (public safety, active); with sites in %s: %d; sites %d; frequencies %d; %.0f s' % (
        len(lic), 'ALL' if states is None else ','.join(sorted(states)), len({u for (u, _) in groups}), n_site, n_freq, time.time() - t0))


if __name__ == '__main__':
    main()
