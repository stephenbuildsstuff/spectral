# SPDX-License-Identifier: GPL-3.0-or-later
"""The Ships screen at the kit's page size (off the kit; AIS-catcher is a stand-in that prints made-up NMEA):
the home tile, Start ships, the list and the map markers, the top bar, and Y stopping it."""
import os
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the checkout this test is in
import time
from playwright.sync_api import sync_playwright
SHOT = (REPO + '/test/rx/shots/')
ok = True


def check(name, cond, info=''):
    global ok
    ok = ok and bool(cond)
    print('%s %s %s' % ('PASS' if cond else 'FAIL', name, info))


def wait(pg, js, secs=10):
    t = time.time()
    while time.time() - t < secs:
        if pg.evaluate(js):
            return True
        pg.wait_for_timeout(250)
    return False


with sync_playwright() as p:
    b = p.chromium.launch()
    errs = []
    pg = b.new_page(viewport={'width': 854, 'height': 480}, device_scale_factor=1.5)
    pg.on('pageerror', lambda e: errs.append(str(e)))
    pg.on('console', lambda m: errs.append('console: ' + m.text) if m.type == 'error' and 'tile.openstreetmap' not in m.text and 'Failed to load resource' not in m.text else None)
    pg.goto('http://127.0.0.1:8090/#home'); pg.wait_for_timeout(3000)
    tiles = pg.evaluate("() => [...document.querySelectorAll('#v-home .tile')].map(t => t.dataset.key)")
    check('the Ships tile is on the home screen (4 rows)', 'ais' in tiles and len(tiles) >= 13, str(tiles))
    box = pg.evaluate("() => { const r = $('#tile-stop').getBoundingClientRect(), h = $('#v-home').getBoundingClientRect(); return [Math.round(r.height), Math.round(r.bottom), Math.round(h.bottom)]; }")
    check('the tiles fit on the screen', box[0] >= 60 and box[1] <= box[2] + 1, str(box))
    pg.screenshot(path=SHOT + 'ais-home.png')
    pg.evaluate("() => { focusEl($('#tile-ais')); $('#tile-ais').click(); }"); pg.wait_for_timeout(800)
    check('Ships opens on its start screen', pg.evaluate("() => view") == 'ais' and pg.evaluate("() => getComputedStyle($('#ais-start')).display") == 'flex')
    pg.evaluate("() => document.querySelector('#ais-start button.go').click()")
    check('Start ships: the tool runs', wait(pg, "() => effective() === 'ais' && getComputedStyle($('#ais-run')).display === 'flex'", 25), pg.evaluate("() => st && st.mode && st.mode.mode"))
    check('ships arrive in the list', wait(pg, "() => document.querySelectorAll('#t-ais .item').length >= 10 && $('#s-ais').textContent.startsWith('8 ships') && maps.ais && maps.ais.layers.size >= 10", 40), str(pg.evaluate("() => document.querySelectorAll('#t-ais .item').length")))
    rows = pg.evaluate("() => [...document.querySelectorAll('#t-ais .item')].map(e => e.innerText.replace(/\\n/g, ' | '))")
    check('names, speeds and ages in the list', any('MADEUP CARGO 1' in r and 'kn' in r for r in rows) and any('moored' in r for r in rows), str(rows[:4]))
    mk = pg.evaluate("() => maps.ais ? maps.ais.layers.size : -1")
    check('markers on the map (ships, buoy, coast station)', mk >= 10, str(mk))
    head = pg.evaluate("() => $('#s-ais').textContent")
    check('the header counts ships and messages', head.startswith('8 ships · '), head)
    check('the top bar says SHIPS', pg.evaluate("() => $('#now').textContent").startswith('▶ SHIPS 8'), pg.evaluate("() => $('#now').textContent"))
    check('the colour key', 'tanker' in pg.evaluate("() => $('#k-ais').textContent"))
    pg.screenshot(path=SHOT + 'ais-run.png')
    pg.evaluate("() => { const e = document.querySelector('#t-ais .item'); focusEl(e); e.click(); }"); pg.wait_for_timeout(500)
    pg.evaluate("() => show('home')")
    pg.wait_for_timeout(500)
    check('the home tile shows the count', wait(pg, "() => ($('#tl-ais') || {}).textContent === '8 ships'", 5), pg.evaluate("() => ($('#tl-ais') || {}).textContent"))
    pg.evaluate("() => act({a: 'quiet'})")
    check('stopping it ends the tool', wait(pg, "() => effective() !== 'ais'", 20), pg.evaluate("() => st && st.mode && st.mode.mode"))
    check('no page errors', not errs, str(errs[:3]))
    b.close()
print('ALL PASS' if ok else 'SOME FAILED')
