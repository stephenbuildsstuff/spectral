# SPDX-License-Identifier: GPL-3.0-or-later
"""Made-up AIS traffic as NMEA lines with times (seconds, a tab, the line), for the Ships tests: vessels moving along
straight tracks off a made-up coast, their names and types, a buoy and a coast station. No real vessel is meant.
python3 maketraffic.py OUT [seconds] [ships]"""
import os
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the checkout this test is in
import math
import random
import sys

sys.path.insert(0, (REPO + '/share'))
sys.path.insert(0, '/usr/local/share/digi-radio')
import aislib  # noqa: E402

out, secs, n = sys.argv[1], float(sys.argv[2]) if len(sys.argv) > 2 else 120, int(sys.argv[3]) if len(sys.argv) > 3 else 8
rnd = random.Random(11)
LAT0, LON0 = 36.70, -122.30
TYPES = [(70, 'MADEUP CARGO'), (80, 'MADEUP TANKER'), (60, 'MADEUP FERRY'), (30, 'MADEUP FISHER'), (52, 'MADEUP TUG'),
         (37, 'MADEUP YACHT'), (36, 'MADEUP SLOOP'), (90, 'MADEUP OTHER')]
ships = []
for k in range(n):
    t, name = TYPES[k % len(TYPES)]
    cls_b = t in (36, 37)
    ships.append({'mmsi': (338000000 if cls_b else 367000000) + 101 + k, 'name': '%s %d' % (name, k + 1), 'type': t, 'b': cls_b,
                  'lat': LAT0 + rnd.uniform(-0.15, 0.15), 'lon': LON0 + rnd.uniform(-0.25, 0.25),
                  'sog': 0.0 if k % 5 == 4 else rnd.uniform(3, 15), 'cog': rnd.uniform(0, 360),
                  'every': rnd.uniform(3, 10), 'next': rnd.uniform(0, 3), 'static_next': rnd.uniform(0, 8)})
lines = []
seq = 0
t = 0.0
while t < secs:
    for s in ships:
        if t >= s['next']:
            dt = s['every']
            s['lat'] += s['sog'] * dt / 3600 / 60 * math.cos(math.radians(s['cog']))
            s['lon'] += s['sog'] * dt / 3600 / 60 * math.sin(math.radians(s['cog'])) / math.cos(math.radians(s['lat']))
            m = {'type': 18 if s['b'] else 1, 'mmsi': s['mmsi'], 'lat': s['lat'], 'lon': s['lon'], 'sog': s['sog'],
                 'cog': s['cog'], 'hdg': None if s['b'] else int(s['cog']) % 360, 'status': 5 if s['sog'] == 0 else 0}
            for l in aislib.sentences(m, rnd.choice('AB')):
                lines.append((t, l))
            s['next'] = t + s['every']
        if t >= s['static_next']:
            if s['b']:
                ms = [{'type': 24, 'mmsi': s['mmsi'], 'part': 0, 'name': s['name']},
                      {'type': 24, 'mmsi': s['mmsi'], 'part': 1, 'shiptype': s['type'], 'callsign': 'WMU%04d' % (s['mmsi'] % 10000), 'length': 12, 'beam': 4}]
            else:
                ms = [{'type': 5, 'mmsi': s['mmsi'], 'name': s['name'], 'callsign': 'WMU%04d' % (s['mmsi'] % 10000), 'shiptype': s['type'],
                       'length': 120, 'beam': 20, 'draught': 6.5, 'dest': 'MADE UP PORT', 'imo': 9000000 + s['mmsi'] % 1000}]
            for m in ms:
                seq += 1
                for l in aislib.sentences(m, rnd.choice('AB'), seq):
                    lines.append((t, l))
            s['static_next'] = t + 30
    if int(t) % 10 == 0 and t == int(t):
        for m in ({'type': 21, 'mmsi': 993669101, 'aid': 22, 'name': 'MADE UP BUOY 1', 'lat': LAT0 - 0.05, 'lon': LON0 + 0.05},
                  {'type': 4, 'mmsi': 3669102, 'lat': LAT0 + 0.12, 'lon': LON0 - 0.2}):
            for l in aislib.sentences(m, 'A'):
                lines.append((t, l))
    t = round(t + 0.5, 1)
lines.append((t, 'garbage that is not NMEA'))
with open(out, 'w') as f:
    for t, l in lines:
        f.write('%.1f\t%s\n' % (t, l))
print(out, len(lines), 'lines,', n, 'ships,', secs, 's')
