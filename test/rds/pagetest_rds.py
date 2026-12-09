# SPDX-License-Identifier: GPL-3.0-or-later
"""RDS on the Listen dial at the kit's page size (off the kit, the made-up receiver: its RDS is canned):
the line under the badges in WFM (name, programme type, call letters, text), gone in NFM and when RDS is off in
Settings, and a new favorite named after the station."""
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


def wait(pg, js, secs=8):
    t = time.time()
    while time.time() - t < secs:
        if pg.evaluate(js):
            return True
        pg.wait_for_timeout(200)
    return False


def open_row(pg, rid):
    pg.evaluate("id => focusEl($('#' + id))", rid); pg.keyboard.press('Enter'); pg.wait_for_timeout(400)


def opts(pg):
    return pg.evaluate("() => [...document.querySelectorAll('#mch button')].map(b => b.textContent)")


with sync_playwright() as p:
    b = p.chromium.launch()
    errs = []
    pg = b.new_page(viewport={'width': 854, 'height': 480}, device_scale_factor=1.5)
    pg.on('pageerror', lambda e: errs.append(str(e)))
    pg.on('console', lambda m: errs.append('console: ' + m.text) if m.type == 'error' else None)
    pg.goto('http://127.0.0.1:8090/#listen'); pg.wait_for_timeout(1500); pg.evaluate("() => { if (!listenOn()) activate($('#rx-start')); }"); pg.wait_for_timeout(5000)   # Listen no longer starts by itself (job 353)
    check('the receiver runs', wait(pg, "() => listenOn()"))
    pg.evaluate("() => listenCmd({cmd: 'tune', f: 100100000, m: 'wfm'})")
    check('WFM: the RDS line shows', wait(pg, "() => getComputedStyle($('#ld-rds')).display === 'flex' && $('#ld-ps').textContent === 'DIGI FM '"))
    t = pg.evaluate("() => ({ps: $('#ld-ps').textContent, pty: $('#ld-pty').textContent, call: $('#ld-call').textContent, rt: $('#ld-rt').textContent, q: $('#ld-rq').textContent})")
    check('name, type, call letters, text', t['pty'] == 'Rock' and t['call'].startswith('KKDG · PI 2ABC · TP') and t['rt'] == 'Made-up station for the page tests' and t['q'] == '100%', str(t))
    hw = pg.evaluate("() => { const r = $('#ld-rds').getBoundingClientRect(), w = $('#ld-wf').getBoundingClientRect(); return [Math.round(r.height), Math.round(w.height), Math.round(r.bottom), Math.round(w.top)]; }")
    check('the line sits above the waterfall, which keeps room', hw[0] < 50 and hw[1] > 150 and hw[2] <= hw[3], str(hw))
    pg.screenshot(path=SHOT + 'rds-dial.png')
    pg.evaluate("() => rxTab('set')"); pg.wait_for_timeout(500)
    check('Settings: RDS (WFM) on', pg.evaluate("() => $('#rv-rds').textContent") == 'on')
    open_row(pg, 'rr-rds')
    o = opts(pg)
    check('its choices', o == ['on', 'off'], str(o))
    pg.keyboard.press('ArrowDown'); pg.keyboard.press('Enter')
    check('RDS off: the line goes', wait(pg, "() => getComputedStyle($('#ld-rds')).display === 'none' && $('#rv-rds').textContent === 'off'"))
    pg.evaluate("() => focusEl($('#rr-rds'))"); pg.keyboard.press('ArrowRight')
    check('◀▶ turns it on again', wait(pg, "() => getComputedStyle($('#ld-rds')).display === 'flex' && $('#rv-rds').textContent === 'on'"))
    pg.evaluate("() => listenCmd({cmd: 'tune', f: 162550000, m: 'nfm'})")
    check('NFM: no RDS line', wait(pg, "() => st.data.mode === 'nfm' && getComputedStyle($('#ld-rds')).display === 'none'"))
    pg.evaluate("() => listenCmd({cmd: 'tune', f: 100100000, m: 'wfm'})")
    wait(pg, "() => st.data.mode === 'wfm' && $('#ld-ps').textContent === 'DIGI FM '")
    pg.evaluate("() => rxTab('lists')"); pg.wait_for_timeout(600)
    pg.evaluate("() => rxAddFav()"); pg.wait_for_timeout(1200)
    v = pg.evaluate("() => $('#m-in') && $('#m-in').value")
    check('★ Add: named after the station', v == 'DIGI FM (KKDG)', repr(v))
    pg.screenshot(path=SHOT + 'rds-add.png')
    pg.keyboard.press('Enter'); pg.wait_for_timeout(1000)
    names = pg.evaluate("() => (RX.favs && RX.favs.groups || []).filter(g => g.id === 'fav').map(g => (g.items || []).map(i => i.n))[0]")
    check('the favorite has the name', names and 'DIGI FM (KKDG)' in names, str(names))
    check('the top bar names the station', 'DIGI FM' in pg.evaluate("() => document.body.innerText.slice(0, 200)"), pg.evaluate("() => document.body.innerText.slice(0, 80)"))
    check('no page errors', not errs, str(errs[:3]))
    b.close()
print('ALL PASS' if ok else 'SOME FAILED')
