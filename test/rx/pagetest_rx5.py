# SPDX-License-Identifier: GPL-3.0-or-later
"""The Settings tab's radio choice at the kit's page size (off the kit, the made-up receiver with the HackRF
taken as plugged in): the Radio row and its menu, the HackRF's amp, rates and gains, a radio that is not plugged in,
the arrows back to the RTL-SDR."""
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


def L(pg, k):
    return pg.evaluate("k => st && st.data ? st.data[k] : null", k)


def opts(pg):
    return pg.evaluate("() => [...document.querySelectorAll('#mch button')].map(b => b.textContent)")


def menu_pick(pg, text):
    i = pg.evaluate("t => [...document.querySelectorAll('#mch button')].findIndex(b => b.textContent.startsWith(t))", text)
    assert i >= 0, (text, opts(pg))
    cur = pg.evaluate("() => [...document.querySelectorAll('#mch button')].indexOf(document.activeElement)")
    for _ in range(abs(i - cur)):
        pg.keyboard.press('ArrowDown' if i > cur else 'ArrowUp')
    pg.keyboard.press('Enter'); pg.wait_for_timeout(400)


def open_row(pg, rid):
    pg.evaluate("id => focusEl($('#' + id))", rid); pg.keyboard.press('Enter'); pg.wait_for_timeout(400)


def wait(pg, js, secs=6):
    t = time.time()
    while time.time() - t < secs:
        if pg.evaluate(js):
            return True
        pg.wait_for_timeout(200)
    return False


with sync_playwright() as p:
    b = p.chromium.launch()
    errs = []
    pg = b.new_page(viewport={'width': 854, 'height': 480}, device_scale_factor=1.5)
    pg.on('pageerror', lambda e: errs.append(str(e)))
    pg.on('console', lambda m: errs.append('console: ' + m.text) if m.type == 'error' else None)
    pg.goto('http://127.0.0.1:8090/#listen'); pg.wait_for_timeout(1500); pg.evaluate("() => { if (!listenOn()) activate($('#rx-start')); }"); pg.wait_for_timeout(6000)   # Listen no longer starts by itself (job 353)
    pg.evaluate("() => rxTab('set')")
    check('the Settings tab asks which radios are plugged in', wait(pg, "() => !!(st.data && st.data.devs)"), str(L(pg, 'devs')))
    check('Radio: the AIO RTL-SDR; no amp row', pg.evaluate("() => $('#rv-dev').textContent") == 'AIO RTL-SDR'
          and pg.evaluate("() => getComputedStyle($('#rr-amp')).display") == 'none')
    open_row(pg, 'rr-dev')
    o = opts(pg)
    check('the radio menu', o == ['AIO RTL-SDR', 'HackRF', 'LimeSDR (SoapySDR) (not plugged in)'], str(o))
    menu_pick(pg, 'HackRF')
    check('the HackRF in use', wait(pg, "() => st.data.dev === 'hackrf' && st.data.rate === 2000000"), '(%s %s)' % (L(pg, 'dev'), L(pg, 'rate')))
    pg.wait_for_timeout(600)
    check('its row, amp row and rate', pg.evaluate("() => [$('#rv-dev').textContent, getComputedStyle($('#rr-amp')).display, $('#rv-amp').textContent, $('#rv-rate').textContent]")
          == ['HackRF', 'flex', 'off', '2 MS/s'], str(pg.evaluate("() => [$('#rv-dev').textContent, getComputedStyle($('#rr-amp')).display, $('#rv-amp').textContent, $('#rv-rate').textContent]")))
    check('the source line names it', 'HackRF' in pg.evaluate("() => $('#rx-src').textContent"), pg.evaluate("() => $('#rx-src').textContent"))
    open_row(pg, 'rr-rate')
    o = opts(pg)
    check('the HackRF rates', o == ['2 MS/s', '2.4 MS/s', '4 MS/s'], str(o))
    menu_pick(pg, '4 MS/s')
    check('4 MS/s', wait(pg, "() => st.data.rate === 4000000"))
    pg.evaluate("() => rxTab('tune')"); pg.wait_for_timeout(300)
    open_row(pg, 'rr-gain')
    o = opts(pg)
    check('the HackRF gains (no auto)', len(o) == 14 and not any('auto' in x.lower() for x in o), str(o))
    pg.keyboard.press('Escape'); pg.wait_for_timeout(200)
    pg.evaluate("() => rxTab('set')"); pg.wait_for_timeout(300)
    open_row(pg, 'rr-amp')
    menu_pick(pg, 'on')
    check('the amp on', wait(pg, "() => st.data.amp === true") and pg.evaluate("() => $('#rv-amp').textContent") == 'on (+14 dB)')
    pg.evaluate("() => $('#rr-dev').scrollIntoView()")
    pg.screenshot(path=SHOT + '11-radio.png')
    open_row(pg, 'rr-dev')
    menu_pick(pg, 'LimeSDR')
    check('a radio that is not plugged in: a message, still the HackRF',
          wait(pg, "() => [...document.querySelectorAll('.toast, #toast')].some(t => /No LimeSDR/.test(t.textContent))") and L(pg, 'dev') == 'hackrf',
          str(pg.evaluate("() => [...document.querySelectorAll('.toast, #toast')].map(t => t.textContent)")))
    pg.evaluate("() => focusEl($('#rr-dev'))"); pg.keyboard.press('ArrowLeft')
    check('◀ on Radio: back to the RTL-SDR', wait(pg, "() => st.data.dev === 'rtl' && st.data.rate === 1024000"), '(%s %s)' % (L(pg, 'dev'), L(pg, 'rate')))
    pg.wait_for_timeout(600)
    check('the amp row goes, the rate text', pg.evaluate("() => getComputedStyle($('#rr-amp')).display") == 'none' and pg.evaluate("() => $('#rv-rate').textContent") == '1.024 MS/s',
          pg.evaluate("() => $('#rv-rate').textContent"))
    pg.evaluate("() => rxTab('tune')"); pg.wait_for_timeout(300)
    open_row(pg, 'rr-gain')
    o = opts(pg)
    check('the RTL-SDR gains again (auto first)', o[0].lower().startswith('auto') and len(o) > 20, str(o[:3]))
    pg.keyboard.press('Escape')
    print('page errors:', errs)
    ok = ok and not errs
    b.close()
print('ALL PASS' if ok else 'SOME FAILED')
