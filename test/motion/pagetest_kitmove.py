# SPDX-License-Identifier: GPL-3.0-or-later
"""Job 359 on the kit's page size (off the kit): the radar's MOVEMENT line when the kit itself moves. The real page with
made-up movement-layer states rendered directly (the server side is test_kitmove.py). Run with the page server up."""
import os
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the checkout this test is in
import sys, time
from playwright.sync_api import sync_playwright
SHOT = (REPO + '/test/motion/shots/')
ok = True
def check(n, c, i=''):
    global ok; ok = ok and bool(c); print(('PASS ' if c else 'FAIL ') + n + (' ' + str(i) if i != '' else ''))
BASE = "{on: true, score: 0, sens: 'normal', boost: false, learn: 0, wifi: null, ble: null, csi: null, spark: [], cspark: null, use: {wifi: true, ble: true}, by: {}, ble_hits: [], moving: []}"
def show(pg, extra):
    return pg.evaluate("""() => { const M = Object.assign(%s, %s); renderMotion(M);
        return {state: $('#m-state').textContent, cls: $('#m-state').className, sum: $('#m-sum').textContent}; }""" % (BASE, extra))
with sync_playwright() as p:
    b = p.chromium.launch(); errs = []
    pg = b.new_page(viewport={'width': 854, 'height': 480}, device_scale_factor=1.5)
    pg.on('pageerror', lambda e: errs.append(str(e)))
    pg.goto('http://127.0.0.1:8090/#radar'); pg.wait_for_timeout(1500)
    t = time.time() - 70
    r = show(pg, "{state: 'kit moving', kit: {state: 'moving', speed: 1.3, gps: true, secs: 12, stops: 0, stopped: null}, events: []}")
    check('the kit carried: KIT MOVING (its own colour), speed from the GPS, its surroundings paused', r['state'] == 'KIT MOVING' and 'kitmov' in r['cls']
          and r['sum'] == '1.3 m/s · surroundings paused', r)
    fits = pg.evaluate("() => { const e = $('#m-sum'); return e.scrollWidth <= e.clientWidth + 1; }")
    check('...the whole line fits at the kit size (no ellipsis)', fits)
    pg.screenshot(path=SHOT + 'kit-moving-854.png')
    r = show(pg, "{state: 'learning', learn: 25, kit: {state: 'still', speed: 0.1, gps: true, secs: 5, stops: 1, stopped: 5}, events: []}")
    fits2 = pg.evaluate("() => { const e = $('#m-sum'); return e.scrollWidth <= e.clientWidth + 1 && e.getBoundingClientRect().right <= e.parentElement.getBoundingClientRect().right + 1; }")
    check('...it fits too', fits2)
    check('set down: learning the new place', r['state'] == 'learning · 25 s' and r['sum'] == 'kit stopped: a new place', r)
    r = show(pg, "{state: 'learning', learn: 28, kit: {state: 'unknown', speed: null, gps: false, secs: 3, stops: 0, stopped: 3}, events: [[%f, %f, 1.4, 'b', true]]}" % (t, t + 20))
    check('no fix, every signal moved: the kit moved, learning a new place', r['sum'] == 'kit moved: a new place', r)
    r = show(pg, "{state: 'still', kit: {state: 'unknown', speed: null, gps: false, secs: 90, stops: 0, stopped: 60}, events: [[%f, %f, 1.4, 'b', true]]}" % (t, t + 20))
    check('later: the last movement was the kit itself, probably', r['state'] == 'STILL' and r['sum'].startswith('the kit itself moved, probably · '), r)
    r = show(pg, "{state: 'still', kit: {state: 'still', speed: 0.1, gps: true, secs: 300, stops: 0, stopped: null}, events: [[%f, %f, 1.4, 'b', false]]}" % (t, t + 20))
    check('a movement around the kit: as before (last <time> · Bluetooth)', r['sum'].startswith('last ') and r['sum'].endswith('Bluetooth'), r)
    r = show(pg, "{state: 'moving', kit: {state: 'still', gps: true}, events: [[%f, null, 1.4, 'w', false]]}" % t)
    check('MOVING itself is unchanged', r['state'] == 'MOVING' and 'mov' in r['cls'], r)
    check('no page errors', not errs, errs[:3])
    b.close()
print('ALL PASS' if ok else 'SOME FAILED'); sys.exit(0 if ok else 1)
