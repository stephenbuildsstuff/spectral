# SPDX-License-Identifier: GPL-3.0-or-later
"""aislib against pyais (an independent AIS library, off the kit): pyais encodes, aislib decodes, and the
other way round, for the types the Ships screen uses; multi-part sentences, bad checksums, the vessel table.
Run: python3 test/ais/test_aislib.py (needs pyais)"""
import os
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the checkout this test is in
import random
import sys

sys.path.insert(0, (REPO + '/share'))
sys.path.insert(0, os.path.join(REPO, 'test'))
import needs  # noqa: E402
if os.environ.get('PYAIS_PATH'):                      # pyais from a folder of its own, if it is not installed
    sys.path.insert(0, os.environ['PYAIS_PATH'])
needs.module('pyais')
import aislib  # noqa: E402
from pyais import decode as pdecode  # noqa: E402
from pyais.encode import encode_dict  # noqa: E402

fails = 0


def ok(cond, what):
    global fails
    print(('  ok   ' if cond else '  FAIL ') + what)
    fails += 0 if cond else 1


def mine(lines):
    a = aislib.Assembler()
    out = None
    for l in lines:
        m = a.line(l)
        if m is not None:
            out = m
    return out


def close(a, b, tol=1e-4):
    return a is not None and b is not None and abs(a - b) <= tol


random.seed(5)
# pyais -> aislib
cases = [
    ({'type': 1, 'mmsi': 366123456, 'status': 0, 'turn': 0, 'speed': 12.3, 'lon': -122.35123, 'lat': 36.71234, 'course': 211.4,
      'heading': 210}, 'type 1'),
    ({'type': 3, 'mmsi': 538001234, 'status': 1, 'speed': 0.0, 'lon': -122.5, 'lat': 36.6, 'course': 0.0, 'heading': 45}, 'type 3 at anchor'),
    ({'type': 18, 'mmsi': 338234567, 'speed': 6.2, 'lon': -104.8, 'lat': 39.79, 'course': 87.5, 'heading': 511}, 'type 18 class B'),
    ({'type': 5, 'mmsi': 366123456, 'imo': 9301234, 'callsign': 'WDC1234', 'shipname': 'GULF TRADER', 'ship_type': 70,
      'to_bow': 120, 'to_stern': 60, 'to_port': 15, 'to_starboard': 17, 'draught': 9.8, 'destination': 'OAKLAND',
      'month': 11, 'day': 18, 'hour': 6, 'minute': 30}, 'type 5 two parts'),
    ({'type': 24, 'mmsi': 338234567, 'partno': 0, 'shipname': 'SEA BREEZE'}, 'type 24 part A'),
    ({'type': 24, 'mmsi': 338234567, 'partno': 1, 'ship_type': 37, 'callsign': 'WXY9876', 'to_bow': 8, 'to_stern': 4,
      'to_port': 2, 'to_starboard': 2}, 'type 24 part B'),
    ({'type': 4, 'mmsi': 3669999, 'year': 2026, 'month': 11, 'day': 17, 'hour': 10, 'minute': 0, 'second': 0,
      'lon': -122.4, 'lat': 36.7}, 'type 4 base station'),
    ({'type': 21, 'mmsi': 993669001, 'aid_type': 22, 'name': 'CHANNEL BUOY 12', 'lon': -122.3, 'lat': 36.65}, 'type 21 aid'),
]
for d, what in cases:
    lines = encode_dict(dict(d, msg_type=d['type']), radio_channel='B', talker_id='AI')
    m = mine(lines)
    if m is None:
        ok(False, what + ': not decoded (%s)' % lines)
        continue
    good = m['type'] == d['type'] and m['mmsi'] == d['mmsi']
    if 'lat' in d and d['type'] in (1, 3, 18, 4, 21):
        good = good and close(m.get('lat'), d['lat']) and close(m.get('lon'), d['lon'])
    if 'speed' in d:
        good = good and close(m.get('sog'), d['speed'], 0.05)
    if 'course' in d:
        good = good and close(m.get('cog'), d['course'], 0.05)
    if d.get('heading') not in (None, 511):
        good = good and m.get('hdg') == d['heading']
    if d.get('heading') == 511:
        good = good and m.get('hdg') is None
    if 'shipname' in d:
        good = good and m.get('name') == d['shipname']
    if 'name' in d:
        good = good and m.get('name') == d['name']
    if 'callsign' in d:
        good = good and m.get('callsign') == d['callsign']
    if 'ship_type' in d:
        good = good and m.get('shiptype') == d['ship_type']
    if 'destination' in d:
        good = good and m.get('dest') == d['destination'] and m.get('length') == 180 and m.get('beam') == 32 and close(m.get('draught'), 9.8)
        good = good and m.get('eta') == '11-18 06:30' and m.get('imo') == 9301234
    if d['type'] == 24 and d['partno'] == 1:
        good = good and m.get('length') == 12 and m.get('beam') == 4
    ok(good, '%-22s pyais -> aislib %s' % (what, {k: m.get(k) for k in ('lat', 'lon', 'sog', 'cog', 'hdg', 'name', 'callsign', 'shiptype', 'dest', 'eta') if m.get(k) is not None}))

# aislib -> pyais
mine_cases = [
    {'type': 1, 'mmsi': 367000111, 'status': 5, 'sog': 0.0, 'lat': 39.97, 'lon': -104.99, 'cog': 359.9, 'hdg': 359},
    {'type': 18, 'mmsi': 338000222, 'sog': 23.4, 'lat': 36.5, 'lon': -122.2, 'cog': 12.0, 'hdg': None},
    {'type': 5, 'mmsi': 367000111, 'callsign': 'WAB1234', 'name': 'MADE UP ONE', 'shiptype': 80, 'length': 250, 'beam': 44,
     'draught': 12.5, 'dest': 'TEXAS CITY', 'imo': 9123456},
    {'type': 24, 'mmsi': 338000222, 'part': 0, 'name': 'MADE UP TWO'},
    {'type': 24, 'mmsi': 338000222, 'part': 1, 'shiptype': 36, 'callsign': 'WCD5678', 'length': 10, 'beam': 3},
    {'type': 21, 'mmsi': 993660001, 'aid': 20, 'name': 'MADE UP BUOY', 'lat': 36.4, 'lon': -122.1},
    {'type': 4, 'mmsi': 3660002, 'lat': 39.64, 'lon': -104.69},
]
for m in mine_cases:
    lines = aislib.sentences(m, 'A', 3)
    try:
        p = pdecode(*lines).asdict()
    except Exception as exc:
        ok(False, 'type %d: pyais could not decode %s (%s)' % (m['type'], lines, exc))
        continue
    good = p['mmsi'] == m['mmsi'] and p['msg_type'] == m['type']
    if m['type'] in (1, 18, 21, 4):
        good = good and close(p['lat'], m['lat']) and close(p['lon'], m['lon'])
    if m['type'] in (1, 18):
        good = good and close(p['speed'], m['sog'], 0.05) and close(p['course'], m['cog'], 0.05)
        good = good and p['heading'] == (m['hdg'] if m['hdg'] is not None else 511)
    if m['type'] == 5:
        good = good and p['shipname'] == m['name'] and p['callsign'] == m['callsign'] and p['ship_type'] == m['shiptype']
        good = good and p['destination'] == m['dest'] and p['to_bow'] + p['to_stern'] == 250 and p['imo'] == m['imo']
    if m['type'] == 24:
        good = good and (p.get('shipname') == m['name'] if m['part'] == 0 else p.get('callsign') == m['callsign'] and p.get('ship_type') == 36)
    if m['type'] == 21:
        good = good and p['name'] == m['name']
    back = mine(lines)
    good = good and back is not None and back['mmsi'] == m['mmsi']
    ok(good, 'type %-2d aislib -> pyais (%d line%s) and back' % (m['type'], len(lines), 's' if len(lines) > 1 else ''))

# robustness
a = aislib.Assembler()
line = aislib.sentences({'type': 1, 'mmsi': 1, 'lat': 1.0, 'lon': 1.0, 'sog': 1.0, 'cog': 1.0, 'hdg': 1}, 'A')[0]
bad = line[:-2] + ('00' if line[-2:] != '00' else '11')
ok(a.line(bad) is None and a.bad == 1, 'a wrong checksum is refused')
l5 = aislib.sentences({'type': 5, 'mmsi': 7, 'name': 'X', 'callsign': 'Y', 'shiptype': 70, 'dest': 'Z'}, 'B', 4)
ok(a.line(l5[1]) is None and a.line(l5[0]) is None and a.line(l5[1]) is not None, 'parts out of order: put together once both are in')
ok(a.line('garbage') is None and a.line('') is None, 'garbage and empty lines are ignored')
# the table
S = aislib.Ships()
for m in mine_cases:
    S.add(mine(aislib.sentences(m, 'A', 1)), now=1000.0)
snap = S.snapshot(now=1010.0)
byid = {s['mmsi']: s for s in snap['ships']}
s1, s2 = byid[367000111], byid[338000222]
ok(s1['name'] == 'MADE UP ONE' and s1['kind'] == 'tanker' and s1['status_text'] == 'moored' and s1['seen'] == 10.0,
   'table: type 1 + type 5 merged %s' % {k: s1.get(k) for k in ('name', 'kind', 'type_text', 'status_text', 'seen')})
ok(s2['name'] == 'MADE UP TWO' and s2['kind'] == 'pleasure' and s2['type_text'] == 'sailing' and s2.get('class_b'),
   'table: class B position + both static parts %s' % {k: s2.get(k) for k in ('name', 'kind', 'type_text')})
ok(byid[993660001]['kind'] == 'aid' and byid[3660002]['kind'] == 'base', 'table: aid and base station kinds')
snap = S.snapshot(now=1000.0 + aislib.Ships.KEEP + 1)
ok(not snap['ships'], 'table: forgotten after %d s' % aislib.Ships.KEEP)
print('FAILED %d' % fails if fails else 'all passed')
sys.exit(1 if fails else 0)
