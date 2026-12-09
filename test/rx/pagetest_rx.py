# SPDX-License-Identifier: GPL-3.0-or-later
"""The Listen screen v2 at the kit's page size (off the kit, the made-up receiver): it opens straight on the
receiver, the Tune rows, typing a frequency, the mode menu, the Lists panel (tune, edit, ★ add, other list), the
Settings rows, the waterfall, and the keys."""
import os
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the checkout this test is in
import time
from playwright.sync_api import sync_playwright
SHOT = (REPO + '/test/rx/shots/')
CHECK = """() => { const out = [];
  for (const el of document.querySelectorAll('.view.on *')) { if (!el.offsetParent || el.closest('#rl-items') || el.closest('.rxpane')) continue;
    const r = el.getBoundingClientRect(); if (r.width === 0 || r.height === 0) continue;
    if (r.bottom > innerHeight - 22 + 1 || r.right > innerWidth + 1) out.push((el.id || el.className || el.tagName) + ' ' + Math.round(r.right) + 'x' + Math.round(r.bottom)); }
  return [...new Set(out)].slice(0, 8); }"""
ok = True


def check(name, cond, info=''):
    global ok
    ok = ok and bool(cond)
    print('%s %s %s' % ('PASS' if cond else 'FAIL', name, info))


def focus(pg):
    return pg.evaluate("() => { const e = document.activeElement; return e.id || (e.dataset && e.dataset.key) || e.tagName; }")


def L(pg, k):
    return pg.evaluate("k => st && st.data ? st.data[k] : null", k)


def wait(pg, js, secs=8):
    t = time.time()
    while time.time() - t < secs:
        if pg.evaluate(js):
            return True
        pg.wait_for_timeout(200)
    return False


import os
os.makedirs(SHOT, exist_ok=True)
with sync_playwright() as p:
    b = p.chromium.launch()
    errs = []
    pg = b.new_page(viewport={'width': 854, 'height': 480}, device_scale_factor=1.5)
    pg.on('pageerror', lambda e: errs.append(str(e)))
    pg.on('console', lambda m: errs.append('console: ' + m.text) if m.type == 'error' else None)
    pg.goto('http://127.0.0.1:8090/#home'); pg.wait_for_timeout(1500)
    check('home tile text', 'Any frequency' in pg.evaluate("() => $('#tile-listen').textContent"))
    pg.evaluate("() => show('listen')"); pg.wait_for_timeout(4000)
    check('Listen opens with the receiver OFF: it never starts by itself (job 353)', not pg.evaluate("() => listenOn()") and pg.evaluate("() => effective()") == 'idle'
          and pg.evaluate("() => $('#rx-wait-lead').textContent") == 'The receiver is off', pg.evaluate("() => $('#rx-wait-lead').textContent"))
    pg.evaluate("() => focusEl($('#rx-start'))"); pg.keyboard.press('Enter')
    check('...A on "Start listening" says it is starting', wait(pg, "() => $('#rx-wait-lead').textContent === 'Starting the receiver…' || listenOn()", 3))
    started = wait(pg, "() => listenOn()", 25)
    check('...and the receiver starts', started, '(view %s, %s)' % (pg.evaluate("() => view"), pg.evaluate("() => $('#rx-wait-lead').textContent")))
    pg.wait_for_timeout(2500)
    check('on NOAA WX7 162.55 NFM (first start)', L(pg, 'f') == 162550000 and L(pg, 'mode') == 'nfm', '(%s %s, group %s)' % (L(pg, 'f'), L(pg, 'mode'), L(pg, 'g')))
    check('no overflow', not pg.evaluate(CHECK), pg.evaluate(CHECK))
    # The receiver's state arrives once a second. Two quick presses on a row whose next value the PAGE works out
    # (the list, remote control) must still step twice - acting on a stale value was a real bug, fixed in job 392.
    gs = pg.evaluate("() => ((RX.favs || {}).groups || []).map(g => g.id)")
    g0 = pg.evaluate("() => st.data.g && st.data.g.id")
    if gs and g0 in gs:
        want = gs[(gs.index(g0) + 2) % len(gs)]
        pg.evaluate("() => { rxGroupStep(1); rxGroupStep(1); }")
        got = None
        for _ in range(10):
            pg.wait_for_timeout(500)
            got = pg.evaluate("() => st.data.g && st.data.g.id")
            if got == want:
                break
        check('two quick presses on the list move two along', got == want, '%s -> %s (wanted %s)' % (g0, got, want))
        pg.evaluate("g => act({a: 'rx_group', g: g})", g0); pg.wait_for_timeout(1200)
    pg.screenshot(path=SHOT + '1-tune.png')
    print('  rows:', pg.evaluate("() => [...document.querySelectorAll('#rxp-tune .row')].map(r => r.querySelector('.k').textContent + '=' + r.querySelector('.v').textContent).join(' | ')"))
    print('  dial:', pg.evaluate("() => $('#ld-freq').textContent + ' | ' + $('#ld-band').textContent + ' | ' + $('#ld-chl').textContent + ' | ' + $('#ld-badges').textContent"))
    wf = pg.evaluate("""() => { const c = $('#ld-wf'), x = c.getContext('2d').getImageData(0, 0, c.width, c.height).data; let lit = 0;
        for (let i = 0; i < x.length; i += 4) if (x[i] + x[i+1] + x[i+2] > 60) lit++; return [c.width, c.height, lit, WF.rows.length]; }""")
    check('waterfall drawn', wf[2] > 1000 and wf[3] > 5, str(wf))
    # the frequency row: right tunes by the step
    print('  focus at start:', focus(pg))
    pg.evaluate("() => focusEl($('#rr-f'))")
    f0 = L(pg, 'f')
    pg.keyboard.press('ArrowRight'); pg.wait_for_timeout(900)
    check('▶ on Frequency tunes up one step (12.5 kHz)', L(pg, 'f') == f0 + 12500, '(%s -> %s)' % (f0, L(pg, 'f')))
    # typing a frequency
    pg.keyboard.type('146.52'); pg.wait_for_timeout(300)
    check('typing opens the entry with the digits', pg.evaluate("() => $('#modal').classList.contains('on') && $('#m-in').value") == '146.52')
    pg.keyboard.press('Enter'); pg.wait_for_timeout(1200)
    check('Enter tunes 146.52 MHz', L(pg, 'f') == 146520000, '(%s)' % L(pg, 'f'))
    pg.keyboard.type('1250k'); pg.keyboard.press('Enter'); pg.wait_for_timeout(1500)
    check('1250k tunes 1.25 MHz (AM broadcast, direct sampling)', L(pg, 'f') == 1250000 and L(pg, 'direct') == 2, '(%s, direct %s)' % (L(pg, 'f'), L(pg, 'direct')))
    pg.keyboard.type('162.475'); pg.keyboard.press('Enter'); pg.wait_for_timeout(1500)
    # the mode: right steps, A opens the menu
    pg.evaluate("() => focusEl($('#rr-mode'))")
    pg.keyboard.press('ArrowRight'); pg.wait_for_timeout(800)
    check('▶ on Mode: NFM -> AM', L(pg, 'mode') == 'am', '(%s)' % L(pg, 'mode'))
    pg.keyboard.press('Enter'); pg.wait_for_timeout(300)
    check('A on Mode opens the menu with AM marked', pg.evaluate("() => $('#menu').classList.contains('on') && document.activeElement.textContent") == 'AM')
    pg.screenshot(path=SHOT + '2-menu.png')
    pg.keyboard.press('ArrowDown'); pg.keyboard.press('ArrowDown'); pg.keyboard.press('Enter'); pg.wait_for_timeout(900)
    check('menu: two down from AM is LSB', L(pg, 'mode') == 'lsb', '(%s)' % L(pg, 'mode'))
    pg.keyboard.press('m'); pg.wait_for_timeout(700)
    check('M key: LSB -> CW', L(pg, 'mode') == 'cw', '(%s)' % L(pg, 'mode'))
    pg.evaluate("() => listenCmd({cmd: 'set', k: 'mode', v: 'nfm'})"); pg.wait_for_timeout(600)
    # bandwidth and zoom
    pg.evaluate("() => focusEl($('#rr-bw'))"); b0 = L(pg, 'bw')
    pg.keyboard.press('ArrowLeft'); pg.wait_for_timeout(700)
    check('◀ on Bandwidth narrows', L(pg, 'bw') < b0, '(%s -> %s)' % (b0, L(pg, 'bw')))
    pg.evaluate("() => focusEl($('#rr-zoom'))")
    for _ in range(4):
        pg.keyboard.press('ArrowRight'); pg.wait_for_timeout(300)
    pg.wait_for_timeout(1200)
    span = pg.evaluate("() => WF.v ? WF.v.hi - WF.v.lo : 0")
    check('zoom in: the waterfall spans 50 kHz', abs(span - 50000) < 1, '(%s)' % span)
    pg.screenshot(path=SHOT + '3-zoom.png')
    pg.evaluate("() => listenCmd({cmd: 'set', k: 'zoom', v: 0})")
    # the Lists panel
    pg.evaluate("() => focusEl($('#rxt-lists'))"); pg.keyboard.press('Enter'); pg.wait_for_timeout(1200)
    check('Lists tab: NOAA weather with 7 channels', pg.evaluate("() => $('#rv-group').textContent") == 'NOAA weather' and pg.evaluate("() => document.querySelectorAll('#rl-items .it').length") == 7,
          '(%s, %s rows)' % (pg.evaluate("() => $('#rv-group').textContent"), pg.evaluate("() => document.querySelectorAll('#rl-items .it').length")))
    pg.screenshot(path=SHOT + '4-lists.png')
    pg.evaluate("() => focusEl($('#rl-add'))"); pg.keyboard.press('ArrowDown'); pg.wait_for_timeout(200)
    check('Down from the buttons: the first channel', focus(pg) == 'i:0', focus(pg))
    pg.keyboard.press('ArrowDown'); pg.keyboard.press('ArrowDown'); pg.keyboard.press('Enter'); pg.wait_for_timeout(1200)
    check('A on WX3 tunes it', L(pg, 'i') == 2 and L(pg, 'f') == 162450000, '(i %s f %s)' % (L(pg, 'i'), L(pg, 'f')))
    pg.keyboard.press('Enter'); pg.wait_for_timeout(400)
    items = pg.evaluate("() => [...document.querySelectorAll('#mch button')].map(b => b.textContent)")
    check('A again: the channel menu', 'Rename' in items and 'Delete' in items, str(items))
    pg.keyboard.press('Enter'); pg.wait_for_timeout(300)     # Rename
    pg.keyboard.type('Coast WX'); pg.keyboard.press('Enter'); pg.wait_for_timeout(1500)
    check('renamed', pg.evaluate("() => $('#rl-items [data-key=\"i:2\"] .n').textContent") == 'Coast WX',
          pg.evaluate("() => $('#rl-items [data-key=\"i:2\"] .n').textContent"))
    # ★ adds to Favorites (NOAA is a preset list)
    pg.evaluate("() => listenCmd({cmd: 'tune', f: 162475000})"); pg.wait_for_timeout(800)
    pg.keyboard.press('f'); pg.wait_for_timeout(1200)
    check('F: ★ asks for a name', pg.evaluate("() => $('#modal').classList.contains('on') && $('#mq').textContent") == 'Name it?')
    pg.keyboard.type('Test fav'); pg.keyboard.press('Enter'); pg.wait_for_timeout(1500)
    favs = pg.evaluate("() => rxGroup('fav').items")
    check('saved in Favorites with its name', favs and favs[-1]['f'] == 162475000 and favs[-1]['n'] == 'Test fav', str(favs))
    # other lists: right on a channel
    pg.evaluate("() => focusEl($('#rl-items .it'))")
    pg.keyboard.press('ArrowLeft'); pg.wait_for_timeout(1500)
    check('◀ on a channel: the list before (Aviation? no: the one before NOAA)', pg.evaluate("() => st.data.g.id") == 'amb', '(%s)' % pg.evaluate("() => st.data.g.id"))
    pg.evaluate("() => act({a: 'rx_group', g: 'air'})"); pg.wait_for_timeout(1500)
    rows = pg.evaluate("() => document.querySelectorAll('#rl-items .it').length")
    check('Aviation (761 channels): drawn in a window', 0 < rows <= 120, '(%d rows, more: %s)' % (rows, pg.evaluate("() => [...document.querySelectorAll('#rl-items .more')].map(e => e.textContent)")))
    pg.evaluate("() => listenCmd({cmd: 'go', i: 0})"); pg.wait_for_timeout(1500)
    pg.evaluate("() => focusEl([...document.querySelectorAll('#rl-items .it')].pop())")
    k0 = focus(pg)
    pg.keyboard.press('ArrowDown'); pg.wait_for_timeout(500)
    check('Down past the window moves it', focus(pg) != k0 and focus(pg).startswith('i:'), '(%s -> %s)' % (k0, focus(pg)))
    pg.evaluate("() => act({a: 'rx_group', g: 'fav'})"); pg.wait_for_timeout(1500)
    check('Favorites list shows the new favorite', pg.evaluate("() => document.querySelectorAll('#rl-items .it').length") == 1)
    pg.evaluate("() => focusEl($('#rl-more'))"); pg.keyboard.press('Enter'); pg.wait_for_timeout(300)
    gm = pg.evaluate("() => [...document.querySelectorAll('#mch button')].map(b => b.textContent)")
    check('⋯ List: the list menu', 'New list' in gm and 'Scan this list' in gm, str(gm))
    pg.keyboard.press('Escape'); pg.wait_for_timeout(200)
    # scan
    pg.evaluate("() => act({a: 'rx_group', g: 'noaa'})"); pg.wait_for_timeout(1200)
    pg.keyboard.press('s'); pg.wait_for_timeout(2500)
    check('S scans the list', L(pg, 'scan') is True, '(holding %s, i %s)' % (L(pg, 'holding'), L(pg, 'i')))
    pg.screenshot(path=SHOT + '5-scan.png')
    pg.keyboard.press('s'); pg.wait_for_timeout(800)
    # settings
    pg.evaluate("() => focusEl($('#rxt-set'))"); pg.keyboard.press('Enter'); pg.wait_for_timeout(600)
    print('  settings:', pg.evaluate("() => [...document.querySelectorAll('#rxp-set .row')].map(r => r.querySelector('.k').textContent + '=' + r.querySelector('.v').textContent).join(' | ')"))
    pg.evaluate("() => focusEl($('#rr-fft'))"); pg.keyboard.press('ArrowRight'); pg.wait_for_timeout(1500)
    check('FFT size up', pg.evaluate("() => st.data.set.fft") == 4096, '(%s)' % pg.evaluate("() => st.data.set.fft"))
    pg.evaluate("() => focusEl($('#rr-wfmax'))"); pg.keyboard.press('ArrowLeft'); pg.wait_for_timeout(1200)
    # The LUT key gained the waterfall palette in job 382, so a palette switch repaints. Check the dB range
    # the row actually set, and that the palette is carried, rather than pinning the whole string.
    lk = pg.evaluate("() => WF.lutKey")
    check('colours to: the LUT follows the row and carries the palette',
          lk.startswith('0|') and lk.endswith('|' + pg.evaluate("() => wfPalette()")),
          '%s (row says %s)' % (lk, pg.evaluate("() => st.data.set.wfmax")))
    pg.evaluate("() => focusEl($('#rr-avg'))")
    for _ in range(12):
        pg.keyboard.press('ArrowDown'); pg.wait_for_timeout(80)
    check('the settings pane scrolls to its last row', focus(pg) == 'rr-wfmax', focus(pg))
    pg.screenshot(path=SHOT + '6-settings.png')
    # keys bar, help, back
    print('  keys:', pg.evaluate("() => $('#keys').textContent"))
    pg.keyboard.press('Escape'); pg.wait_for_timeout(500)
    check('B goes home', pg.evaluate("() => view") == 'home')
    pg.evaluate("() => show('listen')"); pg.wait_for_timeout(1500)
    check('back in Listen: still running, Settings tab kept', L(pg, 'f') is not None and pg.evaluate("() => RX.tab") == 'set')
    # stephenbuildsstuff, 18 Nov: "the radio audibly coming on ... even after I stop it". Stop it (Y), leave, come back: it stays off.
    pg.evaluate("() => act({a: 'quiet'})"); pg.wait_for_timeout(3000)
    check('stopped (Y): the receiver is off', wait(pg, "() => effective() === 'idle'", 10))
    pg.keyboard.press('Escape'); pg.wait_for_timeout(500)
    pg.evaluate("() => show('listen')"); pg.wait_for_timeout(5000)
    check('back in Listen after stopping it: it stays off', pg.evaluate("() => effective()") == 'idle' and not pg.evaluate("() => listenOn()")
          and pg.evaluate("() => $('#rx-wait-lead').textContent") == 'The receiver is off', pg.evaluate("() => [effective(), $('#rx-wait-lead').textContent]"))
    pg.reload(); pg.wait_for_timeout(5000)
    check('a reload on the Listen screen does not start it either', pg.evaluate("() => effective()") == 'idle', pg.evaluate("() => effective()"))
    print('page errors:', errs)
    ok = ok and not errs
    pg.close(); b.close()
print('ALL PASS' if ok else 'SOME FAILED')
