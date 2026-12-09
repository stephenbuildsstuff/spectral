# SPDX-License-Identifier: GPL-3.0-or-later
"""satlib on its own (off the kit, made-up orbits): TLE checksums and names, the passes (order, times,
elevation, direction, day or night), the orbit data's age, and fetch_tle keeping the last file when fetching fails.
Run: python3 test/sat/test_satlib.py (needs the ephem module)"""
import os
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the checkout this test is in
import os
import sys
import tempfile
import time

sys.path.insert(0, (REPO + '/share'))
sys.path.insert(0, os.path.join(REPO, 'test'))
import needs  # noqa: E402
needs.module('ephem')
import satlib  # noqa: E402

fails = 0


def ok(cond, what):
    global fails
    print(('  ok   ' if cond else '  FAIL ') + what)
    fails += 0 if cond else 1


now = time.time()
t4 = satlib.made_up_tle('METEOR-M2 4', 59051, now - 2 * 86400)
t3 = satlib.made_up_tle('METEOR-M 2-3', 57166, now - 86400, raan=170.0)
tn = satlib.made_up_tle('NOAA 19', 33591, now)
ok(all(len(l) == 69 and int(l[68]) == satlib.tle_checksum(l) for l in t4[1:] + t3[1:]), 'made-up TLE lines: 69 columns, checksums right')
d = tempfile.mkdtemp()
path = os.path.join(d, 'w.tle')
open(path, 'w').write('\n'.join(tn + t4 + t3) + '\n')
tl = satlib.read_tle(path)
ok(sorted(tl) == ['Meteor-M2 3', 'Meteor-M2 4'], 'found by name (and the other spelling by its number): %s' % sorted(tl))
ok(abs(satlib.tle_epoch_age(tl['Meteor-M2 4'][1], now) - 2.0) < 0.01, 'orbit data age: %.3f days' % satlib.tle_epoch_age(tl['Meteor-M2 4'][1], now))
ps = satlib.passes(tl, 39.74, -104.99, start=now, hours=24, min_el=10)
ok(len(ps) >= 6 and all(ps[i]['aos'] <= ps[i + 1]['aos'] for i in range(len(ps) - 1)), '%d passes in a day, in time order' % len(ps))
ok(all(p['aos'] < p['tca'] < p['los'] and 300 < p['secs'] < 1200 and 10 <= p['max_el'] <= 90 for p in ps), 'times and elevations make sense')
ok(set(p['dir'] for p in ps) == {'north to south', 'south to north'} and any(p['day'] for p in ps) and any(not p['day'] for p in ps),
   'both directions, day and night')
ok(all(p['freq'] == 137900000 and p['pipeline'] == 'meteor_m2-x_lrpt' and p['id'].startswith('meteor-m2') for p in ps), 'frequency, pipeline, id')
ok(all(p['note'] for p in ps if p['sat'] == 'Meteor-M2 3'), 'N2-3 carries its "weak" note')
hi = satlib.passes(tl, 39.74, -104.99, start=now, hours=24, min_el=40)
ok(0 < len(hi) < len(ps) and all(p['max_el'] >= 40 for p in hi), 'min_el filters: %d over 40' % len(hi))
far = satlib.passes(tl, 70.0, 20.0, start=now, hours=24, min_el=10)
ok(len(far) > len(ps), 'more passes near the pole (%d) than in Texas (%d)' % (len(far), len(ps)))
ok([satlib.compass(a) for a in (0, 44, 46, 180, 359)] == ['N', 'NE', 'NE', 'S', 'N'], 'compass points')
# fetching: a fresh file is used as it is; a failing fetch keeps the last; nothing at all says so
p2, age, how = satlib.fetch_tle(path, url='http://127.0.0.1:9/none', max_age=3600)
ok(p2 == path and how == 'cached', 'a fresh file is not fetched again (%s)' % how)
os.utime(path, (now - 90000, now - 90000))
p2, age, how = satlib.fetch_tle(path, url='http://127.0.0.1:9/none', max_age=3600, timeout=2)
ok(p2 == path and how.startswith('kept the last') and age > 80000, 'fetching fails: the last file is kept (%s)' % how)
p2, age, how = satlib.fetch_tle(os.path.join(d, 'none.tle'), url='http://127.0.0.1:9/none', timeout=2)
ok(p2 is None and how.startswith('no orbit data'), 'no file and no fetch: %s' % how)
print('FAILED %d' % fails if fails else 'all passed')
sys.exit(1 if fails else 0)
