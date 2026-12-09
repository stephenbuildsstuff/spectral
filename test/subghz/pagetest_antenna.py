# SPDX-License-Identifier: GPL-3.0-or-later
"""Antenna length in Settings: the arithmetic, and the row on screen at the kit's size."""
import sys
from playwright.sync_api import sync_playwright
ok = True
def check(n, c, i=''):
    global ok; ok = ok and bool(c)
    print(('PASS ' if c else 'FAIL ') + n + (' | ' + str(i) if i != '' else ''))

with sync_playwright() as pw:
    br = pw.chromium.launch()
    pg = br.new_page(viewport={'width': 854, 'height': 480})
    errs = []; pg.on('pageerror', lambda e: errs.append(str(e)))
    pg.goto('http://127.0.0.1:8090/'); pg.wait_for_timeout(1800)
    pg.evaluate("() => show('kit')"); pg.wait_for_timeout(600)

    check('Settings has an Antenna length row', pg.query_selector('#kr-ant') is not None)
    txt = pg.inner_text('#kr-ant')
    check('...showing a frequency and the quarter-wave', '433.92' in txt and 'quarter' in txt.lower(), txt)

    # the arithmetic: a quarter wave at 433.92 MHz is about 16.4 cm with a 0.95 velocity factor
    q = pg.evaluate("() => antLengths(433.92)[3][1]")
    check('a quarter wave at 433.92 MHz is about 16 cm', '16.' in q, q)
    h = pg.evaluate("() => antLengths(144.39)[3][1]")
    check('a quarter wave at 144.39 MHz (2 m) is about 49 cm', '49.' in h, h)
    full = pg.evaluate("() => antLengths(7.1)[0][1]")
    check('a full wave at 7.1 MHz is about 40 m, shown in metres', ' m (' in full and '40' in full, full)
    check('short lengths are shown in cm, long ones in m',
          'cm' in pg.evaluate("() => antLengths(915)[3][1]") and ' m ' in pg.evaluate("() => antLengths(3.6)[0][1]"),
          (pg.evaluate("() => antLengths(915)[3][1]"), pg.evaluate("() => antLengths(3.6)[0][1]")))
    check('inches are given too, for a tape measure', 'in)' in q, q)
    check('all four lengths are offered', pg.evaluate("() => antLengths(433.92).length") == 4)
    check('the velocity factor of real wire is allowed for', pg.evaluate("() => ANT_VF") == 0.95)

    # opening it
    pg.evaluate("() => { const e = $('#kr-ant'); focusEl(e); activate(e); }")
    pg.wait_for_timeout(500)
    d = pg.inner_text('#md')
    check('A opens a box with all four lengths', 'Quarter wave' in d and 'Half wave' in d
          and 'Five-eighths' in d, d[:120])
    check('...and invites another frequency', 'MHz' in d, d[-60:])
    pg.keyboard.press('Escape'); pg.wait_for_timeout(300)

    sc = pg.evaluate("() => [document.documentElement.scrollTop, document.body.scrollTop]")
    check('Settings still does not scroll the page at 854x480', sc == [0, 0], sc)
    check('no page errors', not errs, errs[:3])
    br.close()
print('\nALL PASS' if ok else '\nSOME FAILED')
sys.exit(0 if ok else 1)
