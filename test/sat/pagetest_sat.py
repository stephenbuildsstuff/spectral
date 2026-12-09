# SPDX-License-Identifier: GPL-3.0-or-later
"""The Satellites screen at the kit's page size (off the kit: made-up orbits, a made-up pass 45 s after the
page server starts, and a SatDump stand-in that writes two small pictures): the tile, the pass list, Auto record and
its elevation, the recording started on its own at the pass, the pictures and the viewer, and deleting them.
Run right after: DIGI_SAT_TEST_PASS=45,60,45 bash test/rx/setup.sh"""
import os
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the checkout this test is in
import glob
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
        pg.wait_for_timeout(300)
    return False


with sync_playwright() as p:
    b = p.chromium.launch()
    errs = []
    pg = b.new_page(viewport={'width': 854, 'height': 480}, device_scale_factor=1.5)
    pg.on('pageerror', lambda e: errs.append(str(e)))
    pg.on('console', lambda m: errs.append('console: ' + m.text) if m.type == 'error' and 'tile.openstreetmap' not in m.text and 'Failed to load resource' not in m.text else None)
    pg.goto('http://127.0.0.1:8090/#home'); pg.wait_for_timeout(2500)
    tiles = pg.evaluate("() => [...document.querySelectorAll('#v-home .tile')].map(t => t.dataset.key)")
    # The count was pinned at 12 "since job 337" and has been wrong since job 397 added the Index tile, so
    # this asserts the Satellites tile is there and that the home screen has a plausible number of tiles,
    # rather than a figure that goes stale every time a screen is added.
    check('the Satellites tile is on the home screen',
          'sat' in tiles and 12 <= len(tiles) <= 20, '%d tiles: %s' % (len(tiles), tiles))
    check('the tile shows the next pass', wait(pg, "() => ($('#tl-sat') || {}).textContent.startsWith('next ')", 15), pg.evaluate("() => ($('#tl-sat') || {}).textContent"))
    pg.screenshot(path=SHOT + 'sat-home.png')
    pg.evaluate("() => { focusEl($('#tile-sat')); $('#tile-sat').click(); }")
    check('the screen lists passes', wait(pg, "() => view === 'sat' && document.querySelectorAll('#sat-list .item').length >= 4", 15),
          str(pg.evaluate("() => document.querySelectorAll('#sat-list .item').length")))
    now_line = pg.evaluate("() => $('#sat-now').textContent")
    check('the next pass: the made-up one, 45 degrees, in under a minute', now_line.startswith('Next: M2-4 at') and '45°' in now_line and '(in ' in now_line, now_line)
    note = pg.evaluate("() => $('#sat-note').textContent")
    check('the note: place, orbit data, SatDump', 'Place:' in note and 'orbit data' in note and 'not installed' not in note, note)
    pg.evaluate("() => $('#sat-auto').click()")
    check('Auto record on', wait(pg, "() => $('#sat-auto').textContent === 'Auto record: on'", 6))
    pg.evaluate("() => { focusEl($('#sat-min')); $('#sat-min').click(); }"); pg.wait_for_timeout(400)
    o = pg.evaluate("() => [...document.querySelectorAll('#mch button')].map(b => b.textContent)")
    check('the elevation choices', o == ['10°', '15°', '20°', '25°', '30°', '40°', '50°'], str(o))
    i = o.index('30°')
    cur = pg.evaluate("() => [...document.querySelectorAll('#mch button')].indexOf(document.activeElement)")
    for _ in range(abs(i - cur)):
        pg.keyboard.press('ArrowDown' if i > cur else 'ArrowUp')
    pg.keyboard.press('Enter')
    check('over 30 degrees', wait(pg, "() => $('#sat-min').textContent === 'Over 30°'", 6))
    pg.screenshot(path=SHOT + 'sat-list.png')
    check('the recording starts on its own at the pass', wait(pg, "() => st.satb && st.satb.rec && $('#sat-now').textContent.startsWith('● Recording')", 75),
          pg.evaluate("() => $('#sat-now').textContent"))
    check('the top bar says SATELLITE', wait(pg, "() => $('#now').textContent.startsWith('▶ SATELLITE Meteor-M2 4')", 10), pg.evaluate("() => $('#now').textContent"))
    pg.screenshot(path=SHOT + 'sat-rec.png')
    args = ''
    for f in glob.glob('/home/kali/Pictures/Satellites/*/args.txt'):
        args = open(f).read()
    check('SatDump got the pass: live, the Meteor pipeline, 137.9 MHz, a timeout', args.startswith('live meteor_m2-x_lrpt ') and '--frequency 137900000' in args and '--timeout' in args and '--source rtlsdr' in args, args)
    check('the pictures show when SatDump is done', wait(pg, "() => document.querySelectorAll('#sat-gal [data-satimg]').length === 2", 40),
          str(pg.evaluate("() => document.querySelectorAll('#sat-gal [data-satimg]').length")))
    check('the radio is free again', wait(pg, "() => effective() !== 'sat'", 20), pg.evaluate("() => st.mode && st.mode.mode"))
    pg.evaluate("() => document.querySelector('#sat-gal [data-satimg]').click()"); pg.wait_for_timeout(600)
    check('a picture opens full screen', pg.evaluate("() => $('#satv').classList.contains('on') && $('#satv-img').naturalWidth > 0"), pg.evaluate("() => $('#satv-cap').textContent"))
    pg.screenshot(path=SHOT + 'sat-view.png')
    pg.keyboard.press('ArrowRight'); pg.wait_for_timeout(300)
    check('◀▶ the next one', '2 of 2' in pg.evaluate("() => $('#satv-cap').textContent"), pg.evaluate("() => $('#satv-cap').textContent"))
    pg.keyboard.press('Escape'); pg.wait_for_timeout(300)
    check('B closes it', not pg.evaluate("() => $('#satv').classList.contains('on')") and pg.evaluate("() => view") == 'sat')
    pg.screenshot(path=SHOT + 'sat-gal.png')
    pg.evaluate("() => document.querySelector('#sat-gal [data-satdel]').click()"); pg.wait_for_timeout(400)
    check('Delete asks first', pg.evaluate("() => $('#modal').classList.contains('on')"), pg.evaluate("() => $('#mq').textContent"))
    pg.evaluate("() => $('#m-yes').click()")
    check('the pictures are gone', wait(pg, "() => !document.querySelector('#sat-gal [data-satimg]')", 10) and not glob.glob('/home/kali/Pictures/Satellites/*/args.txt'))
    check('no page errors', not errs, str(errs[:3]))
    b.close()
print('ALL PASS' if ok else 'SOME FAILED')
