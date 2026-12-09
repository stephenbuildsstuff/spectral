# SPDX-License-Identifier: GPL-3.0-or-later
"""Weather satellites for the radio app's Satellites screen: Meteor-M LRPT (137.9 MHz), the orbit data (Celestrak's
weather group, fetched about once a day and kept in ~/.cache/digi-radio/weather.tle), and the passes over the kit
(python3-ephem). Receive only. NOAA-15/18/19 stopped sending pictures in 2025; Meteor-M N2-4 is the one that works
fully, N2-3 is weak (its antenna did not deploy properly)."""
import math
import os
import re
import time
import urllib.request

TLE_URL = 'https://celestrak.org/NORAD/elements/gp.php?GROUP=weather&FORMAT=tle'
TLE_FILE = os.path.expanduser('~/.cache/digi-radio/weather.tle')
TLE_MAX_AGE = 20 * 3600                      # fetch again after this many seconds (orbit data ages a day or two well)
# (shown name, how Celestrak names it, NORAD number, frequency in Hz, SatDump pipeline, a note)
SATS = [('Meteor-M2 4', r'METEOR[- ]?M2[- ]?4\b', 59051, 137900000, 'meteor_m2-x_lrpt', ''),
        ('Meteor-M2 3', r'METEOR[- ]?M2[- ]?3\b', 57166, 137900000, 'meteor_m2-x_lrpt', 'weak: its antenna did not deploy')]


def fetch_tle(path=TLE_FILE, url=TLE_URL, max_age=TLE_MAX_AGE, timeout=20):
    """The orbit data file, fetched again when older than max_age; the old one is kept if fetching fails.
    Returns (path or None, age in seconds or None, what happened)."""
    try:
        age = time.time() - os.path.getmtime(path)
    except OSError:
        age = None
    if age is not None and age < max_age:
        return path, age, 'cached'
    try:
        req = urllib.request.Request(url, headers={'User-Agent': 'Spectral/1.0 (weather satellite passes)'})
        data = urllib.request.urlopen(req, timeout=timeout).read(400000)
        text = data.decode('ascii', 'replace')
        if text.count('\n1 ') < 3 or text.count('\n2 ') < 3:
            raise ValueError('not orbit data')
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path + '.tmp', 'w') as f:
            f.write(text)
        os.replace(path + '.tmp', path)
        return path, 0.0, 'fetched'
    except (OSError, ValueError) as exc:
        if age is not None:
            return path, age, 'kept the last (%s)' % exc.__class__.__name__
        return None, None, 'no orbit data (%s)' % exc.__class__.__name__


def read_tle(path):
    """{shown name: (title, line1, line2)} for the satellites in SATS found in the file."""
    lines = [l.rstrip() for l in open(path, encoding='ascii', errors='replace')]
    out = {}
    for i in range(len(lines) - 2):
        t, l1, l2 = lines[i], lines[i + 1], lines[i + 2]
        if not (l1.startswith('1 ') and l2.startswith('2 ')) or t.startswith(('1 ', '2 ')):
            continue
        try:
            norad = int(l1[2:7])
        except ValueError:
            continue
        for name, rx, num, _f, _p, _n in SATS:
            if name not in out and (re.search(rx, t.upper()) or norad == num):
                out[name] = (t.strip(), l1, l2)
    return out


def tle_epoch_age(l1, now=None):
    """Days since the orbit data's epoch."""
    now = time.time() if now is None else now
    import calendar
    yy, day = int(l1[18:20]), float(l1[20:32])
    year = 2000 + yy if yy < 57 else 1900 + yy
    epoch = calendar.timegm((year, 1, 1, 0, 0, 0)) + (day - 1) * 86400
    return (now - epoch) / 86400.0


def passes(tles, lat, lon, start=None, hours=24.0, min_el=10.0, alt=10.0):
    """The passes of the satellites over the place in the next `hours`, highest point at least min_el degrees, in time
    order: dicts with sat, aos, tca, los (Unix times), max_el, az_aos, az_los, secs, dir, day, freq, pipeline."""
    import ephem
    start = time.time() if start is None else start
    out = []
    sun = ephem.Sun()
    for name, rx, num, freq, pipe, note in SATS:
        if name not in tles:
            continue
        t, l1, l2 = tles[name]
        sat = ephem.readtle(t, l1, l2)
        obs = ephem.Observer()
        obs.lat, obs.lon, obs.elevation = str(lat), str(lon), alt
        obs.pressure = 0                         # no refraction: the radio horizon is what matters
        obs.date = ephem.Date(start / 86400.0 + 2440587.5 - 2415020.0)
        end = start + hours * 3600
        guard = 0
        while guard < 60:
            guard += 1
            try:
                r = obs.next_pass(sat)
            except (ValueError, TypeError):
                break
            aos, az_a, tca, alt_max, los, az_l = r
            if aos is None or los is None or tca is None:
                break
            ta = (float(aos) + 2415020.0 - 2440587.5) * 86400.0
            tl = (float(los) + 2415020.0 - 2440587.5) * 86400.0
            tc = (float(tca) + 2415020.0 - 2440587.5) * 86400.0
            if ta > end:
                break
            el = math.degrees(float(alt_max))
            if el >= min_el and tl > start:
                o2 = obs.copy()
                o2.date = tca
                sun.compute(o2)
                a1, a2 = math.degrees(float(az_a)), math.degrees(float(az_l))
                north_first = math.cos(math.radians(a1)) > 0
                out.append({'sat': name, 'aos': round(ta), 'tca': round(tc), 'los': round(tl), 'max_el': round(el, 1),
                            'az_aos': round(a1), 'az_los': round(a2), 'secs': round(tl - ta),
                            'dir': 'north to south' if north_first else 'south to north',
                            'day': math.degrees(float(sun.alt)) > -6, 'freq': freq, 'pipeline': pipe, 'note': note,
                            'id': '%s-%d' % (name.replace(' ', '').lower(), round(ta))})
            obs.date = ephem.Date(los + ephem.minute)
    out.sort(key=lambda p: p['aos'])
    return out


def compass(az):
    return ['N', 'NE', 'E', 'SE', 'S', 'SW', 'W', 'NW'][int((az % 360) / 45.0 + 0.5) % 8]


def tle_checksum(line):
    s = 0
    for ch in line[:68]:
        if ch.isdigit():
            s += int(ch)
        elif ch == '-':
            s += 1
    return s % 10


def made_up_tle(name, norad, epoch_unix, incl=98.7, raan=120.0, ecc=0.0005, argp=90.0, ma=0.0, mm=14.21):
    """A made-up orbit (for the tests): two TLE lines with right checksums."""
    tm = time.gmtime(epoch_unix)
    day = tm.tm_yday + (tm.tm_hour * 3600 + tm.tm_min * 60 + tm.tm_sec) / 86400.0
    l1 = '1 %05dU 24001A   %02d%012.8f  .00000000  00000-0  00000-0 0  999' % (norad, tm.tm_year % 100, day)
    l2 = '2 %05d %8.4f %8.4f %07d %8.4f %8.4f %11.8f%5d' % (norad, incl, raan, int(round(ecc * 1e7)), argp, ma, mm, 1)
    l1, l2 = l1[:68], l2[:68]
    return name, l1 + str(tle_checksum(l1)), l2 + str(tle_checksum(l2))
