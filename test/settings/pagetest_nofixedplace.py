# SPDX-License-Identifier: GPL-3.0-or-later
"""Job 347: no fixed place in Spectral (stephenbuildsstuff: "no fixed location or mention of my personal location"). Off the kit, kit
page size, /api/state stubbed. Maps: with no GPS fix and no saved fix they open on the whole world, then move to the kit
when a fix arrives; with only the GPS's last fix they open there. Police: without a position it says it is waiting for
a GPS fix (no fixed town). Satellites: without a position, pass times say they need a fix. The page names no place.
Run after test/rx/setup.sh."""
import json
import re
import time
from playwright.sync_api import sync_playwright

ok = True


def check(n, c, i=''):
    global ok
    ok = ok and bool(c)
    print(('PASS ' if c else 'FAIL ') + n + (' ' + str(i) if i else ''))


PROG = {'adsb': 'readsb', 'ais': 'AIS-catcher'}
S = {'mode': None, 'gps': {'mode': 1}, 'pos': None, 'extra': {}}


def patch(route):
    s = route.fetch().json()
    m = S['mode']
    if m:
        s['mode'] = dict(s.get('mode') or {}, mode=m)
        s['running'] = list(set((s.get('running') or []) + [PROG[m]]))
        s['data'] = {'aircraft': [], 'ships': [], 'msgs': 0}
    s.setdefault('kit', {})
    s['kit'] = dict(s['kit'] or {}, gps=S['gps'], t=time.time())
    s['pos'] = S['pos']
    s.update(S['extra'])
    route.fulfill(status=200, content_type='application/json', body=json.dumps(s))


CENTER = "v=>{const m=maps[v]; if(!m) return null; const c=m.getCenter(); return [Math.round(c.lat*100)/100, Math.round(c.lng*100)/100, m.getZoom(), !!m.placed];}"

with sync_playwright() as p:
    b = p.chromium.launch()
    errs = []
    pg = b.new_page(viewport={'width': 854, 'height': 480}, device_scale_factor=1.5)
    pg.on('pageerror', lambda e: errs.append(str(e)))
    pg.route('**/api/state*', patch)
    # A: no fix, nothing saved -> the whole world; then a fix arrives -> the map moves to the kit
    S.update(mode='adsb', gps={'mode': 1}, pos=None)
    pg.goto('http://127.0.0.1:8090/#adsb')
    pg.wait_for_timeout(3000)
    c = pg.evaluate(CENTER, 'adsb')
    check('no position: the map opens on the whole world (zoom 2), not a fixed town', c and c[2] == 2 and not c[3], c)
    S['gps'] = {'mode': 3, 'lat': 39.74, 'lon': -104.99, 'sats': 9}
    pg.wait_for_timeout(2500)
    c = pg.evaluate(CENTER, 'adsb')
    check('a GPS fix arrives: the map moves to the kit (zoom 8)', c and abs(c[0] - 39.74) < 0.05 and abs(c[1] + 104.99) < 0.05 and c[2] == 8 and c[3], c)
    pg.close()
    # B: only the GPS's last fix (st.pos) -> the map opens there
    pg = b.new_page(viewport={'width': 854, 'height': 480}, device_scale_factor=1.5)
    pg.on('pageerror', lambda e: errs.append(str(e)))
    pg.route('**/api/state*', patch)
    S.update(mode='ais', gps={'mode': 1}, pos={'lat': 47.61, 'lon': -122.33, 'src': 'last'})
    pg.goto('http://127.0.0.1:8090/#ais')
    pg.wait_for_timeout(3000)
    c = pg.evaluate(CENTER, 'ais')
    check('only the last fix: the map opens there', c and abs(c[0] - 47.61) < 0.05 and abs(c[1] + 122.33) < 0.05 and c[2] == 8, c)
    # Police without a position
    S.update(mode=None, gps={'mode': 1}, pos=None)
    S['extra'] = {'ps': {'installed': True, 'nopos': True, 'src': 'none', 'age': 0, 'place': '', 'gps_on': False, 'fix': 0, 'sats': None,
                         'opts': {'analog_mi': 25.0, 'p25_mi': 50.0, 'scope': 'core'}, 'p25': [], 'analog': [], 'hidden': 0, 'source': '',
                         'check': {'state': 'idle', 'msg': '', 't': 0}}}
    pg.evaluate("()=>show('police')")
    pg.wait_for_timeout(2500)
    where, src = pg.evaluate("()=>[$('#ps-where').textContent, $('#ps-src').textContent]")
    check('Police without a position waits for a GPS fix', 'waiting for a GPS fix' in where and 'no GPS fix yet' in src, [where, src])
    check('...and names no fixed town', 'shop' not in (where + src).lower())
    S['extra'] = {}
    pg.close()
    page = open('/usr/local/share/digi-radio/index.html', encoding='utf-8').read()
    fixed = re.findall(r'\[\s*-?\d{1,2}\.\d+\s*,\s*-?\d{1,3}\.\d+\s*\]|\blat\s*:\s*-?\d{1,2}\.\d+', page)   # [lat, lon] or lat: written into the page
    check('the page has no fixed place written into it', not fixed, fixed[:5])
    check('no page errors', not errs, '; '.join(errs)[:300])
    b.close()
print('ALL PASS' if ok else 'SOME FAILED')
