# SPDX-License-Identifier: GPL-3.0-or-later
"""Job 344: maps that only partly load (stephenbuildsstuff's photo: Aircraft showed one corner tile until he backed out and reopened).
Cause: show() makes the Leaflet map 30 ms after the screen opens; if the tool is not running yet, the map's box is hidden
(display:none) and Leaflet records a size of 0, so when the tool starts and the box appears it lays out tiles for the old
size. Off the kit, kit page size (854x480, scale 1.5), /api/state stubbed: open each map screen with its tool stopped, then
start it, and check that Leaflet's size matches its box and the visible area is covered with tiles; also after a window
size change. Run after test/rx/setup.sh."""
import json
import time
from playwright.sync_api import sync_playwright

ok = True


def check(n, c, i=''):
    global ok
    ok = ok and bool(c)
    print(('PASS ' if c else 'FAIL ') + n + (' ' + i if i else ''))


PROG = {'adsb': 'readsb', 'aprs': 'direwolf', 'ais': 'AIS-catcher'}
STATE = {'mode': None}


def patch_state(route):
    r = route.fetch()
    s = r.json()
    m = STATE['mode']
    if m:
        s['mode'] = dict(s.get('mode') or {}, mode=m)
        s['running'] = list(set((s.get('running') or []) + [PROG[m]]))
        s['data'] = {'aircraft': [], 'stations': [], 'packets': [], 'ships': [], 'msgs': 0}
    else:
        s['mode'] = dict(s.get('mode') or {}, mode='idle')
        s['running'] = [x for x in (s.get('running') or []) if x not in PROG.values()]
    s['now'] = time.time()
    route.fulfill(status=200, content_type='application/json', body=json.dumps(s))


MEASURE = """(v)=>{const m=maps[v], el=$('#m-'+v); if(!m) return null; const s=m.getSize(), r=el.getBoundingClientRect();
  const tiles=[...el.querySelectorAll('.leaflet-tile')].filter(t=>{const b=t.getBoundingClientRect();
    return b.right>r.left && b.left<r.right && b.bottom>r.top && b.top<r.bottom;});
  // how much of the box the tiles cover (union by a 16 px grid)
  let cov=0, all=0; for(let x=r.left+8;x<r.right;x+=16) for(let y=r.top+8;y<r.bottom;y+=16){ all++;
    if(tiles.some(t=>{const b=t.getBoundingClientRect();return x>=b.left&&x<b.right&&y>=b.top&&y<b.bottom;})) cov++; }
  return {lw:s.x, lh:s.y, bw:el.clientWidth, bh:el.clientHeight, tiles:tiles.length, cover:all?cov/all:0};}"""

with sync_playwright() as p:
    b = p.chromium.launch()
    for v in ('adsb', 'aprs', 'ais'):
        errs = []
        pg = b.new_page(viewport={'width': 854, 'height': 480}, device_scale_factor=1.5)
        pg.on('pageerror', lambda e: errs.append(str(e)))
        pg.route('**/api/state*', patch_state)
        STATE['mode'] = None
        pg.goto('http://127.0.0.1:8090/#' + v)
        pg.wait_for_timeout(2500)
        check(v + ': start screen showing (tool stopped)', pg.evaluate("v=>getComputedStyle($('#'+v+'-start')).display", v) != 'none')
        STATE['mode'] = v                      # the tool starts: the run layout (with the map) appears on the next tick
        pg.wait_for_timeout(2500)
        check(v + ': run layout showing', pg.evaluate("v=>getComputedStyle($('#'+v+'-run')).display", v) == 'flex')
        pg.wait_for_timeout(800)
        r = pg.evaluate(MEASURE, v)
        check(v + ': map size matches its box', r and abs(r['lw'] - r['bw']) <= 1 and abs(r['lh'] - r['bh']) <= 1, str(r))
        check(v + ': tiles cover the whole box', r and r['cover'] > 0.98, str(r and round(r['cover'], 3)))
        pg.set_viewport_size({'width': 847, 'height': 424})   # full screen -> window
        pg.wait_for_timeout(800)
        r2 = pg.evaluate(MEASURE, v)
        check(v + ': after the window size changes, still matches and covered', r2 and abs(r2['lw'] - r2['bw']) <= 1 and abs(r2['lh'] - r2['bh']) <= 1 and r2['cover'] > 0.98, str(r2))
        check(v + ': no page errors', not errs, '; '.join(errs)[:200])
        pg.close()
    b.close()
print('ALL PASS' if ok else 'SOME FAILED')
