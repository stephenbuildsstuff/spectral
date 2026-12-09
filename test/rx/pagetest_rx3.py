# SPDX-License-Identifier: GPL-3.0-or-later
"""The Rec tab at the kit's page size (off the kit, the made-up receiver writes silent WAV files): record sound,
skip silence, the list, play, delete; record IQ, open it in the receiver, back to the SDR."""
import os
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the checkout this test is in
import os, time
from playwright.sync_api import sync_playwright
SHOT = (REPO + '/test/rx/shots/')
REC = '/home/kali/Recordings/Radio'
ok = True
def check(name, cond, info=''):
    global ok
    ok = ok and bool(cond)
    print('%s %s %s' % ('PASS' if cond else 'FAIL', name, info))
def L(pg, k):
    return pg.evaluate("k => st && st.data ? st.data[k] : null", k)
def menu_pick(pg, text):
    i = pg.evaluate("t => [...document.querySelectorAll('#mch button')].findIndex(b => b.textContent.startsWith(t))", text)
    assert i >= 0, (text, pg.evaluate("() => [...document.querySelectorAll('#mch button')].map(b => b.textContent)"))
    cur = pg.evaluate("() => [...document.querySelectorAll('#mch button')].indexOf(document.activeElement)")
    for _ in range(abs(i - cur)):
        pg.keyboard.press('ArrowDown' if i > cur else 'ArrowUp')
    pg.keyboard.press('Enter'); pg.wait_for_timeout(500)
with sync_playwright() as p:
    b = p.chromium.launch()
    errs = []
    pg = b.new_page(viewport={'width': 854, 'height': 480}, device_scale_factor=1.5)
    pg.on('pageerror', lambda e: errs.append(str(e)))
    pg.on('console', lambda m: errs.append('console: ' + m.text) if m.type == 'error' else None)
    pg.goto('http://127.0.0.1:8090/#listen'); pg.wait_for_timeout(1500); pg.evaluate("() => { if (!listenOn()) activate($('#rx-start')); }"); pg.wait_for_timeout(6000)   # Listen no longer starts by itself (job 353)
    pg.evaluate("() => focusEl($('#rxt-rec'))"); pg.keyboard.press('Enter'); pg.wait_for_timeout(1500)
    check('Rec tab: empty list, free space shown', 'No recordings yet' in pg.evaluate("() => $('#rc-items').textContent") and 'free' in pg.evaluate("() => $('#rx-recnote').textContent"),
          pg.evaluate("() => $('#rx-recnote').textContent"))
    pg.screenshot(path=SHOT + '9-rec-empty.png')
    pg.evaluate("() => focusEl($('#rr-recau'))"); pg.keyboard.press('Enter'); pg.wait_for_timeout(2500)
    check('A on Record sound: recording, REC badge and header', bool((L(pg, 'rec') or {}).get('audio')) and 'REC' in pg.evaluate("() => $('#ld-badges').textContent")
          and '● REC' in pg.evaluate("() => $('#now').textContent"), pg.evaluate("() => $('#rv-recau').textContent"))
    pg.screenshot(path=SHOT + '10-recording.png')
    pg.keyboard.press('Enter'); pg.wait_for_timeout(2500)
    check('A again: stopped, one recording listed', not (L(pg, 'rec') or {}).get('audio') and pg.evaluate("() => document.querySelectorAll('#rc-items .it').length") == 1,
          pg.evaluate("() => $('#rc-items').textContent"))
    pg.keyboard.press('r'); pg.wait_for_timeout(1500); pg.keyboard.press('r'); pg.wait_for_timeout(2500)
    check('R key records too: two recordings', pg.evaluate("() => document.querySelectorAll('#rc-items .it').length") == 2)
    pg.evaluate("() => focusEl($('#rr-recskip'))"); pg.keyboard.press('ArrowRight'); pg.wait_for_timeout(1200)
    check('skip silence on', (L(pg, 'rec') or {}).get('skip') is True)
    # IQ: record, then open it in the receiver
    pg.evaluate("() => focusEl($('#rr-reciq'))"); pg.keyboard.press('Enter'); pg.wait_for_timeout(2500)
    check('IQ recording on', bool((L(pg, 'rec') or {}).get('iq')) and 'IQ' in pg.evaluate("() => $('#ld-badges').textContent"))
    pg.keyboard.press('Enter'); pg.wait_for_timeout(2500)
    items = pg.evaluate("() => [...document.querySelectorAll('#rc-items .it')].map(e => e.dataset.rec)")
    check('three recordings, the IQ one first', len(items) == 3 and items[0].startswith('baseband_'), str(items))
    pg.evaluate("() => focusEl($('#rc-items .it'))"); pg.keyboard.press('Enter'); pg.wait_for_timeout(400)
    menu_pick(pg, 'Open it in the receiver'); pg.wait_for_timeout(2500)
    check('the IQ recording is the receiver\'s source', bool(L(pg, 'srcfile')) and 'IQ FILE' in pg.evaluate("() => $('#ld-badges').textContent")
          and pg.evaluate("() => $('#rr-src').style.display") == 'flex', str(L(pg, 'srcfile')))
    pg.screenshot(path=SHOT + '11-iqfile.png')
    pg.evaluate("() => focusEl($('#rr-src'))"); pg.keyboard.press('Enter'); pg.wait_for_timeout(2500)
    check('back to the SDR', not L(pg, 'srcfile'))
    # play and delete a sound recording
    pg.evaluate("() => focusEl([...document.querySelectorAll('#rc-items .it')].find(e => !e.dataset.rec.startsWith('baseband_')))")
    name = pg.evaluate("() => document.activeElement.dataset.rec")
    pg.keyboard.press('Enter'); pg.wait_for_timeout(400)
    opts = pg.evaluate("() => [...document.querySelectorAll('#mch button')].map(b => b.textContent)")
    # job 384 added IQ Trim to this menu - it applies to sound recordings too, so it sits between the two
    check('a sound recording: Play it, Trim, Delete',
          opts == ['Play it', 'Trim the quiet ends off it', 'Delete'], str(opts))
    menu_pick(pg, 'Delete'); pg.wait_for_timeout(300)
    pg.keyboard.press('ArrowRight'); pg.keyboard.press('Enter'); pg.wait_for_timeout(2500)
    check('deleted from the kit', not os.path.exists(os.path.join(REC, name)) and pg.evaluate("() => document.querySelectorAll('#rc-items .it').length") == 2, name)
    print('page errors:', errs)
    ok = ok and not errs
    b.close()
print('ALL PASS' if ok else 'SOME FAILED')
