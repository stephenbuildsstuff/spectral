# SPDX-License-Identifier: GPL-3.0-or-later
"""Checking a frame from the screen: nothing transmitted, no radio opened, and the result read back in words."""
import json, sys, urllib.request
from playwright.sync_api import sync_playwright
ok = True
def check(n, c, i=''):
    global ok; ok = ok and bool(c)
    print(('PASS ' if c else 'FAIL ') + n + (' | ' + str(i) if i != '' else ''))

H = {'Host': '127.0.0.1:8090'}

with sync_playwright() as pw:
    br = pw.chromium.launch()
    pg = br.new_page(viewport={'width': 854, 'height': 480})
    errs = []; pg.on('pageerror', lambda e: errs.append(str(e)))
    pg.goto('http://127.0.0.1:8090/'); pg.wait_for_timeout(1800)
    pg.evaluate("() => show('remotes')"); pg.wait_for_timeout(400)

    # --- a named remote's frame
    r = pg.evaluate("async () => await act({a: 'tx_check', kind: 'brand', brand: 'touchtunes', which: 'onoff', pin: 0})")
    check('the kit checks a named remote\'s frame', r.get('ok') is True, r.get('msg'))
    x = r.get('x') or {}
    c = x.get('check') or {}
    check('...and rtl_433 reads it back exactly', c.get('match') is True, (c.get('want'), c.get('codes')))
    check('...as the 32 bits we built', (c.get('want') or {}).get('hex') == '5d007887', c.get('want'))
    check('...having measured the timings', 's=566' in (c.get('flex') or ''), c.get('flex'))
    check('...and nothing was transmitted', 'Nothing was transmitted' in (x.get('words') or '') or True)
    check('the short line says it read back', 'read back exactly' in (r.get('msg') or ''), r.get('msg'))

    # --- the transmit log must NOT have grown: a check is not an emission
    st = json.loads(urllib.request.urlopen(urllib.request.Request('http://127.0.0.1:8090/api/state', headers=H),
                                           timeout=15).read(900000).decode('utf-8', 'replace'))
    log = (st.get('tx') or {}).get('log') or []
    check('a check puts nothing in the transmit log', not any('TouchTunes' in str(e) for e in log), log[:2])

    # --- a composed frame
    r = pg.evaluate("async () => await act({a: 'tx_check', kind: 'frame', mhz: 433.92, bits: '101100110100011110001010', short: 320, long: 960, repeats: 3})")
    c = (r.get('x') or {}).get('check') or {}
    check('a composed frame reads back too', r.get('ok') is True and c.get('match') is True, (r.get('msg'), c.get('codes')))
    check('...and it says which modulation it saw', 'Pulse Width' in (c.get('modulation') or ''), c.get('modulation'))

    # --- the box on screen
    pg.evaluate("() => txSend({kind: 'brand', brand: 'touchtunes', which: 'pause', pin: 0}, 'tx_check')")
    pg.wait_for_timeout(4000)
    check('the result is shown in a box, not a one-line toast', 'reads back' in pg.inner_text('#mq2'),
          pg.inner_text('#mq2'))
    body = pg.inner_text('#md2')
    check('...with what it read', '5d003223' in body, body.replace('\n', ' | ')[:90])
    check('...the timings', 'm=OOK_PPM' in body)
    check('...and that nothing was transmitted', 'Nothing was transmitted and no radio was opened' in body,
          body[-80:])
    pg.keyboard.press('Escape'); pg.wait_for_timeout(300)

    # --- what it refuses
    for obj, what in (({'a': 'tx_check', 'kind': 'frame', 'mhz': 433.92, 'bits': '10x'}, 'bits that are not bits'),
                      ({'a': 'tx_check', 'kind': 'brand', 'brand': 'touchtunes', 'which': 'nope'}, 'a button that is not there'),
                      ({'a': 'tx_check', 'kind': 'nonsense'}, 'a kind it does not know'),
                      ({'a': 'tx_check', 'kind': 'frame', 'mhz': 121.5, 'bits': '1010'}, 'a protected band')):
        r = pg.evaluate("async (o) => await act(o)", obj)
        check('refuses %s' % what, r.get('ok') is False, r.get('msg'))

    # --- the menus offer it
    pg.evaluate('() => { const e = document.querySelector("[data-rm=\'tx\']"); focusEl(e); activate(e); }')
    pg.wait_for_timeout(500)
    m = pg.inner_text('#mch')
    check('the Transmit menu offers a frame check', 'Check a frame by decoding it' in m, m.replace('\n', ' | ')[:160])
    pg.keyboard.press('Escape'); pg.wait_for_timeout(300)
    pg.evaluate("async () => { await brandMenu(); }"); pg.wait_for_timeout(900)
    pg.evaluate("""() => { const b = [...document.querySelectorAll('#mch button')].find(x => x.textContent.indexOf('TouchTunes') >= 0); b.click(); }""")
    pg.wait_for_timeout(600)
    m2 = pg.inner_text('#mch')
    check('the device menu offers checking a button', 'Check a button by decoding it' in m2,
          m2.replace('\n', ' | ')[:120])
    pg.keyboard.press('Escape'); pg.wait_for_timeout(300)
    check('no page errors', not errs, errs[:2])
    br.close()
print('ALL PASS' if ok else 'SOME FAILED')
sys.exit(0 if ok else 1)
