# SPDX-License-Identifier: GPL-3.0-or-later
"""radardetail on the v2 stub's made-up beacons (off the kit): every section line, and the list's short word."""
import os
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the checkout this test is in
import importlib.machinery, importlib.util, sys
sys.path.insert(0, (REPO + '/share'))
import radardetail as R
R.OUI_FILES = ((REPO + '/test/detail/oui-test.csv'),)
open((REPO + '/test/detail/oui-test.csv'), 'w').write('Registry,Assignment,Organization Name,Organization Address\nMA-L,B827EB,Raspberry Pi Foundation,UK\nMA-L,001B66,Sennheiser electronic GmbH & Co. KG,DE\n')
spec = importlib.util.spec_from_loader('stub', importlib.machinery.SourceFileLoader('stub', '/dev/null'))
src = open((REPO + '/test/motion/stubs/digi-presence-listen-v2')).read()
ADS = eval(src[src.index('ADS = [') + 6: src.index('\nAPS = [')].split('#', 1)[0] if False else src[src.index('ADS = [') + 6: src.index(']\nAPS')] + ']', {'FLAGS': '02011a'})
for a, at, et, t, n, data in ADS:
    d = {'k': t, 'n': n, 'r': -60, 'first': 0, 'last': 30}
    for i in range(5):
        R.note(d, {'k': 'ble', 'a': a, 'r': -60 - i, 'n': n, 't': t, 'at': at, 'e': et, 'd': data}, 25 + i)
    p = R.describe(a, d, 30, 2.5)
    sec = dict((nm, rows) for nm, rows in p['sections'])
    what = [v for l, v in sec.get('What it sends', []) if l not in ('Flags', 'Sends')]
    print('%-12s hint=%-16r type=%s' % (p['title'], R.hint(d), dict(sec['Address']).get('Type', '')[:40]))
    print('    maker:', dict(sec['Address']).get('Maker (from address)', '-'), '|', ' | '.join(str(w) for w in what)[:300])
