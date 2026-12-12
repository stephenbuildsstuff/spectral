#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""The Orbiter theme, Spectral's default since 12 Dec 2026 (stephenbuildsstuff: "orbiter should be the standard").
Off the kit, at the kit's page size.
Checks: a new browser gets Orbiter; a browser that had Cyber (or Terminal) stored moves to Orbiter once, and a later
choice then sticks across reloads; Settings > Look > Theme steps Orbiter -> Cyber -> Terminal -> Orbiter with the
right name; resetting the settings comes back to Orbiter; no page errors. Run after test/rx/setup.sh."""
from playwright.sync_api import sync_playwright

ok = True


def check(n, c, i=''):
    global ok
    ok = ok and bool(c)
    print(('PASS ' if c else 'FAIL ') + n + (' ' + i if i else ''))


THEME = "()=>({attr: document.documentElement.getAttribute('data-theme'), stored: localStorage.getItem('spectral-theme'), std: localStorage.getItem('spectral-theme-std'), name: ($('#kv-theme')||{}).textContent, bg: getComputedStyle(document.documentElement).getPropertyValue('--panel').trim()})"
PRESS_A = "()=>{const el=$('#kr-theme'); focusEl(el); el.dispatchEvent(new KeyboardEvent('keydown',{key:'Open',bubbles:true}));}"

with sync_playwright() as p:
    b = p.chromium.launch()

    def page(init=None):
        ctx = b.new_context(viewport={'width': 854, 'height': 480}, device_scale_factor=1.5)
        if init:
            ctx.add_init_script("if(!sessionStorage.getItem('seeded')){sessionStorage.setItem('seeded','1');%s}" % init)
        pg = ctx.new_page()
        errs = []
        pg.on('pageerror', lambda e: errs.append(str(e)))
        pg.goto('http://127.0.0.1:8090/#kit')
        pg.wait_for_timeout(2000)
        return pg, errs

    pg, errs = page()
    t = pg.evaluate(THEME)
    check('a new browser gets Orbiter', t['attr'] == 'orbiter' and t['bg'] == '#060d16', str(t))
    check('...and it is written down as the standard', t['stored'] == 'orbiter' and t['std'] == 'orbiter', str(t))
    check('Settings names it "Orbiter"', t['name'] == 'Orbiter', str(t['name']))
    names = []
    for _ in range(3):
        pg.evaluate(PRESS_A)
        pg.wait_for_timeout(250)
        t = pg.evaluate(THEME)
        names.append((t['name'], t['attr'], t['stored']))
    check('A steps Orbiter -> Cyber -> Terminal -> Orbiter', names == [('Cyber', None, 'cyber'), ('Terminal', 'terminal', 'terminal'), ('Orbiter', 'orbiter', 'orbiter')], str(names))
    pg.evaluate(PRESS_A)                      # Cyber, then a reload: the choice stays
    pg.reload(); pg.wait_for_timeout(2000)
    t = pg.evaluate(THEME)
    check('a choice made after the switch stays after a reload (Cyber)', t['attr'] is None and t['name'] == 'Cyber' and t['bg'] == '#11111d', str(t))
    check('no page errors (new browser)', not errs, '; '.join(errs)[:200])

    for old in ('cyber', 'terminal'):
        pg, errs = page("localStorage.setItem('spectral-theme','%s');" % old)
        t = pg.evaluate(THEME)
        check('a browser that had %s stored moves to Orbiter once' % old, t['attr'] == 'orbiter' and t['stored'] == 'orbiter' and t['std'] == 'orbiter', str(t))
        pg.reload(); pg.wait_for_timeout(1500)
        check('...and stays on Orbiter after a reload (%s)' % old, pg.evaluate(THEME)['attr'] == 'orbiter')

    pg, errs = page("localStorage.setItem('spectral-theme','terminal');localStorage.setItem('spectral-theme-std','orbiter');")
    t = pg.evaluate(THEME)
    check('a browser that chose Terminal after the switch keeps it', t['attr'] == 'terminal' and t['name'] == 'Terminal', str(t))
    pg.evaluate("()=>localStorage.removeItem('spectral-theme')")      # what the settings reset does to the theme
    pg.reload(); pg.wait_for_timeout(1500)
    check('after a settings reset the page is Orbiter again', pg.evaluate(THEME)['attr'] == 'orbiter')
    check('no page errors', not errs, '; '.join(errs)[:200])
    b.close()
print('ALL PASS' if ok else 'SOME FAILED')
