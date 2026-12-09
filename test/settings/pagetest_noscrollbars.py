# SPDX-License-Identifier: GPL-3.0-or-later
"""Job 342: scroll bars hidden across Spectral (stephenbuildsstuff: the white bar on Scan all did not fit either theme, then "Maybe
scroll bars aren't really necessary as this is a game controller focused configuration"). Off the kit, at the kit's page
size (854x480, scale 1.5), with Scan all fed a long made-up list through a stubbed /api/state. Checks: every scrolling
element has scrollbar-width:none; the Scan all list takes no scroll-bar gutter; the D-pad still scrolls the list and
keeps the highlighted row fully in view; the wheel still scrolls; both themes; no page errors. Run after test/rx/setup.sh."""
import os
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the checkout this test is in
import json
import time
from playwright.sync_api import sync_playwright

SHOT = (REPO + '/test/rx/shots/')
ok = True


def check(n, c, i=''):
    global ok
    ok = ok and bool(c)
    print(('PASS ' if c else 'FAIL ') + n + (' ' + i if i else ''))


SIGS = [{'f': int((50.1 + i * 0.05) * 1e6), 'db': 10 + (i % 9), 'band': '6 m ham', 'label': '6 m ham', 'last': 0, 'n': 3} for i in range(60)]


def patch_state(route):
    r = route.fetch()
    s = r.json()
    now = time.time()
    s['mode'] = dict(s.get('mode') or {}, mode='survey')
    s['running'] = list(set((s.get('running') or []) + ['digi-survey']))
    s['now'] = now
    s['data'] = {'pass': 7, 'current': 'cellular, 800 MHz radio', 'sdr': True,
                 'signals': [dict(x, last=now - (x['f'] % 7) * 9) for x in SIGS],
                 'wifi': {'total': 46, 'bands': {'2.4 GHz': 30, '5 GHz': 16}, 'named': []},
                 'bt': {'total': 17, 'close': 5, 'near': 7, 'far': 5}, 'lora': {'on': False}, 'fm': 0, 'tv': 0, 'cell': 0}
    route.fulfill(status=200, content_type='application/json', body=json.dumps(s))


with sync_playwright() as p:
    b = p.chromium.launch()
    errs = []
    pg = b.new_page(viewport={'width': 854, 'height': 480}, device_scale_factor=1.5)
    pg.on('pageerror', lambda e: errs.append(str(e)))
    pg.on('console', lambda m: errs.append('console: ' + m.text) if m.type == 'error' and 'tile.openstreetmap' not in m.text and 'Failed to load resource' not in m.text else None)
    pg.route('**/api/state*', patch_state)
    pg.goto('http://127.0.0.1:8090/#scan')
    pg.wait_for_timeout(3000)
    check('Scan all is running with the long list', pg.evaluate("()=>document.querySelectorAll('#scan-list .item').length") == 60, str(pg.evaluate("()=>document.querySelectorAll('#scan-list .item').length")))
    # every element that can scroll uses scrollbar-width:none (the one global rule; no per-element override left)
    bad = pg.evaluate("""()=>[...document.querySelectorAll('*')].filter(e=>{const c=getComputedStyle(e);
        return /(auto|scroll)/.test(c.overflowY+c.overflowX) && c.scrollbarWidth!=='none';}).map(e=>e.id||e.className).slice(0,10)""")
    check('every scrolling element hides its scroll bar', not bad, str(bad))
    g = pg.evaluate("""()=>{const l=$('#scan-list'),c=getComputedStyle(l);
        return {gutter: l.offsetWidth - l.clientWidth - parseFloat(c.borderLeftWidth) - parseFloat(c.borderRightWidth), more: l.scrollHeight > l.clientHeight + 4};}""")
    check('Scan all list has no scroll-bar gutter', abs(g['gutter']) < 0.5, str(g['gutter']))
    check('...and it has more rows than fit (it scrolls)', g['more'])
    pg.screenshot(path=SHOT + 'noscroll-scan-cyber.png')
    # D-pad: move down 25 rows; the list scrolls and the highlighted row is fully visible
    pg.evaluate("()=>focusEl(document.querySelector('#scan-list .item'))")
    for _ in range(25):
        pg.keyboard.press('ArrowDown')
        pg.wait_for_timeout(40)
    vis = pg.evaluate("""()=>{const l=$('#scan-list'),e=document.activeElement,lb=l.getBoundingClientRect(),eb=e.getBoundingClientRect();
        return {idx:[...l.children].indexOf(e), top:l.scrollTop, inside: eb.top>=lb.top-1 && eb.bottom<=lb.bottom+1};}""")
    check('D-pad Down x25 moves the highlight down the list', vis['idx'] >= 20, str(vis['idx']))
    check('...the list scrolled with it', vis['top'] > 0, str(vis['top']))
    check('...and the highlighted row is fully in view', vis['inside'])
    pg.screenshot(path=SHOT + 'noscroll-scan-dpad.png')
    # wheel (trackball) still scrolls
    pg.evaluate("()=>{$('#scan-list').scrollTop=0;}")
    box = pg.evaluate("()=>{const r=$('#scan-list').getBoundingClientRect();return [r.x+r.width/2, r.y+r.height/2];}")
    pg.mouse.move(box[0], box[1])
    pg.mouse.wheel(0, 300)
    pg.wait_for_timeout(400)
    check('the wheel still scrolls the list', pg.evaluate("()=>$('#scan-list').scrollTop") > 0, str(pg.evaluate("()=>$('#scan-list').scrollTop")))
    # Terminal theme: same
    pg.evaluate("()=>setTheme('terminal')")
    pg.wait_for_timeout(300)
    check('Terminal theme: Scan all list hides its scroll bar too', pg.evaluate("()=>getComputedStyle($('#scan-list')).scrollbarWidth") == 'none')
    pg.screenshot(path=SHOT + 'noscroll-scan-terminal.png')
    pg.evaluate("()=>setTheme('cyber')")
    check('no page errors', not errs, '; '.join(errs)[:300])
    b.close()
print('ALL PASS' if ok else 'SOME FAILED')
