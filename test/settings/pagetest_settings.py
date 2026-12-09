# SPDX-License-Identifier: GPL-3.0-or-later
"""Job 339: "Kit" renamed "Settings" (stephenbuildsstuff). Off the kit, at the kit's page size (854x480 full screen, 847x424 windowed,
scale 1.5). Checks: the header control reads "⚙ SETTINGS" and fits beside worst-case chips without overflow or wrap;
the status text keeps room; the home footer says "⚙ Settings"; keypad flow unchanged (Up from the top row reaches it,
A/Open opens the Settings screen, B/Cancel returns focus to it); no page errors. Run after test/rx/setup.sh."""
import os
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the checkout this test is in
from playwright.sync_api import sync_playwright

SHOT = (REPO + '/test/rx/shots/')
ok = True


def check(n, c, i=''):
    global ok
    ok = ok and bool(c)
    print(('PASS ' if c else 'FAIL ') + n + (' ' + i if i else ''))


# worst-case chip texts (longest each can be) and a long status line; measured in the same tick
MEASURE = """(label)=>{
  const set=(id,t)=>{$(id).textContent=t;};
  set('#c-sdr','SDR off'); set('#c-mesh','MESH MC \\u270912'); set('#c-gps','GPS 3D 12');
  set('#c-wifi','WIFI ABCDEFGHIJ'); set('#c-bat','\\u26a1 100%'); set('#c-clock','23:59');
  $('#now').textContent='\\u25b6 LISTEN 162.550 MHz NOAA WX1  -12 dB  \\u00b7  \\u25b6 NET discover 42%';
  if (label) $('#hdr-kit').textContent = label;
  const W=innerWidth, hd=document.querySelector('header').getBoundingClientRect();
  const chips=[...document.querySelectorAll('header .chip')].map(c=>{const r=c.getBoundingClientRect();return {id:c.id,t:Math.round(r.top),h:Math.round(r.height),r:r.right};});
  const br=document.querySelector('.brand').getBoundingClientRect(), nw=$('#now').getBoundingClientRect(), s=$('#hdr-kit').getBoundingClientRect();
  return {W, hdrR:hd.right, chips, brandR:br.right, nowL:nw.left, nowW:Math.round(nw.width), sR:s.right, sW:Math.round(s.width), text:$('#hdr-kit').textContent};
}"""

with sync_playwright() as p:
    b = p.chromium.launch()
    for (w, h, name) in ((854, 480, 'full screen'), (847, 424, 'windowed')):
        errs = []
        pg = b.new_page(viewport={'width': w, 'height': h}, device_scale_factor=1.5)
        pg.on('pageerror', lambda e: errs.append(str(e)))
        pg.on('console', lambda m: errs.append('console: ' + m.text) if m.type == 'error' and 'tile.openstreetmap' not in m.text and 'Failed to load resource' not in m.text else None)
        pg.goto('http://127.0.0.1:8090/#home')
        pg.wait_for_timeout(2500)
        old = pg.evaluate(MEASURE, '⚙ KIT')          # the same header with the old label, for comparison
        new = pg.evaluate(MEASURE, '⚙ SETTINGS')
        print('--', name, '%dx%d' % (w, h), '| SETTINGS chip %dpx (KIT was %dpx) | status text room %dpx (was %dpx)' % (new['sW'], old['sW'], new['nowW'], old['nowW']))
        check(name + ': control reads "⚙ SETTINGS" in the page', pg.evaluate("()=>/⚙ SETTINGS<\\/span>/.test(document.documentElement.outerHTML)"))
        check(name + ': fully on screen', new['sR'] <= new['W'] - 7.5, 'right %.1f of %d' % (new['sR'], new['W']))
        check(name + ': all header chips on one line', len({(c['t'], c['h']) for c in new['chips']}) == 1, str({(c['t'], c['h']) for c in new['chips']}))
        check(name + ': brand not overlapped', new['brandR'] <= new['nowL'] + 0.5)
        # job 338 (KIT, full-size tagline) gave the status text 76px (full screen) / 69px (windowed) with worst-case chips
        base = 76 if name == 'full screen' else 69
        check(name + ': status text keeps at least the room it had with KIT (%dpx)' % base, new['nowW'] >= base, str(new['nowW']))
        check(name + ': the brand is the name alone, no tagline', pg.evaluate("()=>document.querySelector('.brand').textContent") == 'Spectral')
        pg.reload()
        pg.wait_for_timeout(2500)
        check(name + ': tooltip says Settings', pg.evaluate("()=>$('#hdr-kit').title").startswith('Settings'), pg.evaluate("()=>$('#hdr-kit').title"))
        foot = pg.evaluate("()=>{const f=$('#keys'),kids=[...f.children];return {t:f.textContent, r:Math.max(...kids.map(k=>k.getBoundingClientRect().right)), W:innerWidth};}")
        # job 340 (stephenbuildsstuff): the top bar says SETTINGS, so the footer no longer carries a Settings hint
        check(name + ': home footer has no Settings/Kit hint', 'Settings' not in foot['t'] and 'Kit' not in foot['t'] and '⚙' not in foot['t'], foot['t'])
        check(name + ': home footer keeps D-pad, A, B, Y', all(x in foot['t'] for x in ('D-pad', 'move', 'A', 'open', 'B', 'hide', 'Y', 'stop radio')), foot['t'])
        check(name + ': footer fits', foot['r'] <= foot['W'], '%.0f of %d' % (foot['r'], foot['W']))
        if name == 'full screen':
            # keypad flow, unchanged: top-row tile -> Up -> Settings control -> A opens -> B returns focus to it
            pg.evaluate("()=>focusEl(document.querySelector('#v-home .f'))")
            pg.keyboard.press('ArrowUp')
            pg.wait_for_timeout(200)
            check('Up from the top row reaches the Settings control', pg.evaluate("()=>document.activeElement && document.activeElement.id") == 'hdr-kit', str(pg.evaluate("()=>document.activeElement && document.activeElement.id")))
            pg.screenshot(path=SHOT + 'settings-header-focus.png')
            pg.evaluate("()=>document.activeElement.dispatchEvent(new KeyboardEvent('keydown',{key:'Open',bubbles:true}))")
            pg.wait_for_timeout(400)
            check('A (Open) opens the Settings screen', pg.evaluate("()=>view") == 'kit' and pg.evaluate("()=>$('#v-kit').classList.contains('on')"))
            check('Settings screen content intact (power, screen, theme)', pg.evaluate("()=>!!$('#kr-GPS') && !!$('#kr-screen') && !!$('#kr-theme')"))
            pg.screenshot(path=SHOT + 'settings-view.png')
            pg.evaluate("()=>document.activeElement.dispatchEvent(new KeyboardEvent('keydown',{key:'Cancel',bubbles:true}))")
            pg.wait_for_timeout(400)
            check('B (Cancel) returns to home', pg.evaluate("()=>view") == 'home')
            check('...with focus back on the Settings control', pg.evaluate("()=>document.activeElement && document.activeElement.id") == 'hdr-kit')
        check(name + ': no page errors', not errs, '; '.join(errs)[:300])
        pg.close()
    b.close()
print('ALL PASS' if ok else 'SOME FAILED')
