# SPDX-License-Identifier: GPL-3.0-or-later
"""Job 391: the Mayhem card is gone, and nothing went with it.

Job 373 put the PortaPack's 124 apps on a reference card. The capability has since been built into the real
screens (jobs 378-390) and the app-by-app reference lives in the project docs, so the card was a second copy
with badges that were going stale. This is the test that it left cleanly.
"""
import sys
from playwright.sync_api import sync_playwright
ok = True
def check(n, c, i=''):
    global ok; ok = ok and bool(c)
    print(('PASS ' if c else 'FAIL ') + n + (' | ' + str(i) if i != '' else ''))

SCREENS = ['listen', 'scan', 'radar', 'police', 'adsb', 'ais', 'sat', 'sensors', 'remotes', 'files',
           'aprs', 'mesh', 'wifi', 'net', 'kit', 'home']

with sync_playwright() as pw:
    br = pw.chromium.launch()
    pg = br.new_page(viewport={'width': 854, 'height': 480})
    errs = []
    pg.on('pageerror', lambda e: errs.append(str(e)))
    pg.on('console', lambda m: errs.append('console: ' + m.text) if m.type == 'error' else None)
    pg.goto('http://127.0.0.1:8090/'); pg.wait_for_timeout(1800)

    check('the Mayhem screen is gone', pg.evaluate("() => !!document.getElementById('v-mayhem')") is False)
    check('...its tile too', 'mayhem' not in pg.evaluate("() => TILES.map(t => t[0])"),
          pg.evaluate("() => TILES.map(t => t[0])"))
    check('...and its code', pg.evaluate("() => typeof MAYHEM") == 'undefined'
          and pg.evaluate("() => typeof buildMayhem") == 'undefined')
    check('...and its key hints', pg.evaluate("() => !!KEYS.mayhem") is False)
    # 14 after the card went (job 391), 15 once the Index tile took its place (job 397). The point of this check
    # is that removing the card cost nothing else, so it counts against TILES rather than a number typed twice.
    n = pg.evaluate("() => TILES.length")
    check('the home screen still has every other tile', n == 15, n)
    check('...including the Index that replaced the card', pg.evaluate("() => TILES.some(t => t[0] === 'index')"))
    check('...all of them drawn', pg.evaluate("() => document.querySelectorAll('#v-home .tile').length") == n)
    check('...each with an icon', pg.evaluate("() => [...document.querySelectorAll('#v-home .tile svg')].length") == n)

    # a saved start screen, a bookmark or an old hash pointing at the card must not show an empty page
    check('asking for the screen that is gone goes home',
          pg.evaluate("() => { show('mayhem'); return view; }") == 'home')
    pg.goto('http://127.0.0.1:8090/#mayhem'); pg.wait_for_timeout(1500)
    check('...and so does a stale #mayhem link',
          pg.evaluate("() => view") == 'home' and pg.evaluate("() => $('#v-home').classList.contains('on')"))

    for v in SCREENS:
        pg.evaluate("v => show(v)", v)
        pg.wait_for_timeout(180)
        shown = pg.evaluate("v => { const e = document.getElementById('v-' + v); return !!e && e.classList.contains('on'); }", v)
        check('%s still opens' % v, shown)
    check('no page errors anywhere', not errs, errs[:3])

    # what replaced it is where it should be
    pg.evaluate("() => show('listen')"); pg.wait_for_timeout(500)
    for what, sel in (('Fox hunt', '#rr-fox'), ('Morse', '#rr-cw'), ('Sound shape', '#rr-scope'),
                      ('VOR bearing', '#rr-vor'), ('Decoder apps', '#rr-apps')):
        check('Listen has %s' % what, pg.query_selector(sel) is not None)
    pg.evaluate("() => show('scan')"); pg.wait_for_timeout(400)
    check('Scan all has Hunt', pg.query_selector('#sc-hunt') is not None)
    pg.evaluate("() => show('remotes')"); pg.wait_for_timeout(400)
    check('Remotes has Transmit', pg.query_selector('[data-rm="tx"]') is not None)
    pg.evaluate("() => show('files')"); pg.wait_for_timeout(400)
    check('Files is there', pg.query_selector('#fi-rows') is not None)
    pg.evaluate("() => show('kit')"); pg.wait_for_timeout(400)
    for what, sel in (('hidden tiles', '#kr-tiles'), ('the start screen', '#kr-start'), ('the stopwatch', '#kr-watch'),
                      ('the password tool', '#kr-pwd'), ('antenna lengths', '#kr-ant'),
                      ('waterfall colours', '#kr-wfpal'), ('the audio test', '#kr-audio')):
        check('Settings still has %s' % what, pg.query_selector(sel) is not None)
    br.close()
print('ALL PASS' if ok else 'SOME FAILED')
sys.exit(0 if ok else 1)
