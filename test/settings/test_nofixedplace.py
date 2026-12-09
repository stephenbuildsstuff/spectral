# SPDX-License-Identifier: GPL-3.0-or-later
"""Job 347 unit checks (off the kit): no fixed place in the hub. PsNear.position: GPS fix -> 'gps' (and saved as the last
fix), no fix + a last fix -> 'last', no fix and none saved -> None (was the shop's coordinates). The Police snapshot
without a position says nopos; satellites without a position have no passes and src 'none'; the band table has no
fire band and neutral defaults; psnear names nothing local."""
import os
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the checkout this test is in
import os, sys, tempfile, json, time
sys.path.insert(0, (REPO + '/share'))
sys.path.insert(0, os.path.join(REPO, 'test'))
import needs  # noqa: E402
needs.module('ephem')
os.environ['DIGI_SAT_TLE'] = (REPO + '/test/sat/made.tle')
import radio_hub, psnear
ok = True
def check(n, c, i=''):
    global ok; ok = ok and bool(c); print(('PASS ' if c else 'FAIL ') + n + (' ' + str(i) if i else ''))
tmp = tempfile.mkdtemp()
radio_hub.LASTFIX = os.path.join(tmp, 'last-fix.json')
psn = radio_hub.PsNear(tmp)
if psn.near is None:          # no site list in this checkout: the no-position path below never opens one
    psn.near = object()
check('no fix, nothing saved -> no position', psn.position(None) is None and psn.position({'mode': 1}) is None)
check('no shop constant left', not hasattr(radio_hub, 'SHOP'))
snap = psn.snapshot({'gps': {'mode': 1}, 'rails': {'GPS': True}})
check('Police snapshot without a position: nopos, empty lists', snap.get('nopos') and snap['p25'] == [] and snap['analog'] == [] and snap['src'] == 'none', {k: snap.get(k) for k in ('nopos', 'src', 'gps_on')})
p = psn.position({'mode': 3, 'lat': 39.7392, 'lon': -104.9903})
check('GPS fix -> gps', p and p[2] == 'gps')
check('...and saved as the last fix (rounded 0.01)', json.load(open(radio_hub.LASTFIX))['lat'] == 39.74)
psn2 = radio_hub.PsNear(tmp)
p2 = psn2.position({'mode': 1})
check('no fix + a saved fix -> last', p2 and p2[2] == 'last')
# satellites
sat = radio_hub.SatHub(tmp, lambda *a: None, lambda: True, lambda: None)
sat.refresh()
check('satellites without a position: no passes, src none', sat.passes == [] and sat.tle.get('src') == 'none', sat.tle.get('src'))
sat2 = radio_hub.SatHub(tmp, lambda *a: None, lambda: True, lambda: (39.74, -104.99, 'gps', 0))
sat2.refresh()
check('satellites with a position: passes worked out', len(sat2.passes) > 0 and sat2.tle.get('src') == 'gps', len(sat2.passes))
# bands
CB = {c: 26.965 + 0.01 * c for c in range(1, 41)}; FRS = {c: 462.5625 for c in range(1, 23)}
NOAA = (162.400, 162.425, 162.450, 162.475, 162.500, 162.525, 162.550)   # as in digi-radio
MURS = {c: 151.82 for c in range(1, 6)}
b = radio_hub.make_bands(CB, {9: 'emergency', 19: 'highway'}, FRS, NOAA, MURS)
check('no fire band', 'fire' not in b, sorted(b))
check('neutral defaults: FM and AM at the band start, NOAA on 162.550 (the most common)', b['fm']['def'] == 0 and b['amb']['def'] == 0 and b['noaa']['ch'][b['noaa']['def']][0] == 162.55)
check('AM channels carry no station labels', not any(l for f, l in b['amb']['ch']))
# psnear: nothing local
import re  # noqa: E402
src = open((REPO + '/share/psnear.py')).read()
fixed = re.findall(r'\(\s*-?\d{1,2}\.\d+\s*,\s*-?\d{1,3}\.\d+\s*\)|\blat\w*\s*=\s*-?\d{1,2}\.\d+', src)
check('psnear has no fixed place written into it (no latitude and longitude of its own)', not fixed, fixed[:5])
check('psnear prefers ps-us.sqlite', psnear.DB.endswith(('ps-us.sqlite', 'ps-tx.sqlite')))
print('ALL PASS' if ok else 'SOME FAILED')
