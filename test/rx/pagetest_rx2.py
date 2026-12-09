# SPDX-License-Identifier: GPL-3.0-or-later
"""The Lists panel's editing at the kit's page size (off the kit, the made-up receiver): a new band through the
list menu, a new list, moving a favorite to it, locking out, deleting, renaming and deleting a list, picking the
nearby police list, PageDown and the help."""
import os
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the checkout this test is in
import json, time
from playwright.sync_api import sync_playwright
SHOT = (REPO + '/test/rx/shots/')
FAVS = '/home/kali/.config/digi-radio/favorites.json'
ok = True


def check(name, cond, info=''):
    global ok
    ok = ok and bool(cond)
    print('%s %s %s' % ('PASS' if cond else 'FAIL', name, info))


def L(pg, k):
    return pg.evaluate("k => st && st.data ? st.data[k] : null", k)


def menu_pick(pg, text):
    """A in the open menu on the button whose text starts with `text`."""
    i = pg.evaluate("t => [...document.querySelectorAll('#mch button')].findIndex(b => b.textContent.startsWith(t))", text)
    assert i >= 0, (text, pg.evaluate("() => [...document.querySelectorAll('#mch button')].map(b => b.textContent)"))
    cur = pg.evaluate("() => [...document.querySelectorAll('#mch button')].indexOf(document.activeElement)")
    for _ in range(abs(i - cur)):
        pg.keyboard.press('ArrowDown' if i > cur else 'ArrowUp')
    pg.keyboard.press('Enter'); pg.wait_for_timeout(400)


def prompt(pg, text):
    pg.keyboard.press('Control+a'); pg.keyboard.type(text); pg.keyboard.press('Enter'); pg.wait_for_timeout(500)


with sync_playwright() as p:
    b = p.chromium.launch()
    errs = []
    pg = b.new_page(viewport={'width': 854, 'height': 480}, device_scale_factor=1.5)
    pg.on('pageerror', lambda e: errs.append(str(e)))
    pg.on('console', lambda m: errs.append('console: ' + m.text) if m.type == 'error' else None)
    pg.goto('http://127.0.0.1:8090/#listen'); pg.wait_for_timeout(1500); pg.evaluate("() => { if (!listenOn()) activate($('#rx-start')); }"); pg.wait_for_timeout(6000)   # Listen no longer starts by itself (job 353)
    pg.evaluate("() => rxTab('lists')"); pg.wait_for_timeout(800)
    # a new band: ⋯ List > New band, its name, start, stop, step, mode
    pg.evaluate("() => focusEl($('#rl-more'))"); pg.keyboard.press('Enter'); pg.wait_for_timeout(300)
    menu_pick(pg, 'New band')
    prompt(pg, 'Ham 2 m'); prompt(pg, '144'); prompt(pg, '148'); prompt(pg, '20')
    check('the band asks for a mode', pg.evaluate("() => $('#menu').classList.contains('on') && $('#mq2').textContent") == 'Mode for Ham 2 m')
    menu_pick(pg, 'NFM'); pg.wait_for_timeout(2000)
    g = pg.evaluate("() => st.data.g")
    check('the new band is in use: 201 channels', g['name'] == 'Ham 2 m' and g['n'] == 201, str(g))
    check('its channels listed in a window', 0 < pg.evaluate("() => document.querySelectorAll('#rl-items .it').length") <= 120)
    pg.keyboard.press('PageDown'); pg.wait_for_timeout(800)
    i1 = L(pg, 'i'); f1 = L(pg, 'f')
    pg.keyboard.press('PageDown'); pg.wait_for_timeout(800)
    check('PageDown steps the band by 20 kHz', L(pg, 'f') - f1 == 20000 and L(pg, 'i') == i1 + 1, '(%s -> %s)' % (f1, L(pg, 'f')))
    pg.screenshot(path=SHOT + '7-band.png')
    # a new list, then a favorite moved into it
    pg.evaluate("() => focusEl($('#rl-more'))"); pg.keyboard.press('Enter'); pg.wait_for_timeout(300)
    menu_pick(pg, 'New list'); prompt(pg, 'Repeaters'); pg.wait_for_timeout(1500)
    check('the new list is in use and empty', pg.evaluate("() => st.data.g.name") == 'Repeaters' and pg.evaluate("() => document.querySelectorAll('#rl-items .it').length") == 0,
          pg.evaluate("() => $('#rl-items').textContent"))
    pg.evaluate("() => listenCmd({cmd: 'tune', f: 146940000})"); pg.wait_for_timeout(800)
    pg.evaluate("() => focusEl($('#rl-add'))"); pg.keyboard.press('Enter'); pg.wait_for_timeout(1200)
    prompt(pg, 'Lakeside'); pg.wait_for_timeout(1200)
    its = pg.evaluate("() => rxGroup(st.data.g.id).items")
    check('★ in a list you made adds there', len(its) == 1 and its[0]['n'] == 'Lakeside' and its[0]['f'] == 146940000, str(its))
    pg.evaluate("() => listenCmd({cmd: 'tune', f: 145230000})"); pg.wait_for_timeout(800)
    pg.keyboard.press('f'); pg.wait_for_timeout(1200); prompt(pg, 'Hilltop'); pg.wait_for_timeout(1200)
    pg.evaluate("() => focusEl($('#rl-items [data-key=\"i:1\"]'))"); pg.keyboard.press('Enter'); pg.wait_for_timeout(800)
    check('A on the tuned channel opens its menu', pg.evaluate("() => $('#menu').classList.contains('on')"))
    menu_pick(pg, 'Move up'); pg.wait_for_timeout(1200)
    names = [x['n'] for x in pg.evaluate("() => rxGroup(st.data.g.id).items")]
    check('Move up', names == ['Hilltop', 'Lakeside'], str(names))
    # lock out, and back
    pg.evaluate("() => listenCmd({cmd: 'go', i: 0})"); pg.wait_for_timeout(800)
    pg.evaluate("() => focusEl($('#rl-items [data-key=\"i:0\"]'))"); pg.keyboard.press('Enter'); pg.wait_for_timeout(500)
    menu_pick(pg, 'Lock it out'); pg.wait_for_timeout(1500)
    check('locked out: drawn dim', pg.evaluate("() => $('#rl-items [data-key=\"i:0\"]').classList.contains('lock')") and L(pg, 'locked') == [0])
    pg.evaluate("() => focusEl($('#rl-more'))"); pg.keyboard.press('Enter'); pg.wait_for_timeout(300)
    menu_pick(pg, 'Let every channel back'); pg.wait_for_timeout(1500)
    check('every channel back', L(pg, 'locked') == [])
    # move to Favorites? (Favorites is a list too): move Lakeside there
    pg.evaluate("() => listenCmd({cmd: 'go', i: 1})"); pg.wait_for_timeout(800)
    pg.evaluate("() => focusEl($('#rl-items [data-key=\"i:1\"]'))"); pg.keyboard.press('Enter'); pg.wait_for_timeout(500)
    menu_pick(pg, 'Move to another list'); pg.wait_for_timeout(300)
    menu_pick(pg, 'Favorites'); pg.wait_for_timeout(1500)
    doc = json.load(open(FAVS))
    fav = next(g for g in doc['groups'] if g['id'] == 'fav'); rep = next(g for g in doc['groups'] if g['name'] == 'Repeaters')
    check('moved to Favorites', [x['n'] for x in fav['items']] == ['Lakeside'] and [x['n'] for x in rep['items']] == ['Hilltop'],
          '(fav %s, repeaters %s)' % ([x['n'] for x in fav['items']], [x['n'] for x in rep['items']]))
    # delete a channel, rename and delete the list
    pg.evaluate("() => listenCmd({cmd: 'go', i: 0})"); pg.wait_for_timeout(800)
    pg.evaluate("() => focusEl($('#rl-items [data-key=\"i:0\"]'))"); pg.keyboard.press('Enter'); pg.wait_for_timeout(500)
    menu_pick(pg, 'Delete'); pg.wait_for_timeout(300)
    check('delete asks first', pg.evaluate("() => $('#modal').classList.contains('on') && $('#mq').textContent").startswith('Delete Hilltop'))
    pg.keyboard.press('ArrowRight'); pg.keyboard.press('Enter'); pg.wait_for_timeout(1500)
    check('deleted', pg.evaluate("() => rxGroup(st.data.g.id).items.length") == 0)
    pg.evaluate("() => focusEl($('#rl-more'))"); pg.keyboard.press('Enter'); pg.wait_for_timeout(300)
    menu_pick(pg, 'Rename this list'); prompt(pg, 'Ham repeaters'); pg.wait_for_timeout(1200)
    check('list renamed', pg.evaluate("() => $('#rv-group').textContent") == 'Ham repeaters', pg.evaluate("() => $('#rv-group').textContent"))
    pg.evaluate("() => focusEl($('#rl-more'))"); pg.keyboard.press('Enter'); pg.wait_for_timeout(300)
    menu_pick(pg, 'Delete this list'); pg.keyboard.press('ArrowRight'); pg.keyboard.press('Enter'); pg.wait_for_timeout(2000)
    check('list deleted: back on Favorites', pg.evaluate("() => st.data.g.id") == 'fav' and not any(g['name'] == 'Ham repeaters' for g in json.load(open(FAVS))['groups']))
    # pick the nearby police list
    pg.evaluate("() => focusEl($('#rr-group'))"); pg.keyboard.press('Enter'); pg.wait_for_timeout(400)
    opts = pg.evaluate("() => [...document.querySelectorAll('#mch button')].map(b => b.textContent)")
    check('Pick a list: the bands, the new band and the nearby police list', any(o.startswith('Police, fire, EMS near') for o in opts) and any(o.startswith('Ham 2 m') for o in opts), str(opts))
    menu_pick(pg, 'Police, fire, EMS near'); pg.wait_for_timeout(1500)
    check('the nearby list is in use', pg.evaluate("() => st.data.g.id") == 'ps' and pg.evaluate("() => document.querySelectorAll('#rl-items .it').length") > 10)
    pg.evaluate("() => focusEl($('#rl-items [data-key=\"i:3\"]'))"); pg.keyboard.press('Enter'); pg.wait_for_timeout(1200)
    pg.keyboard.press('Enter'); pg.wait_for_timeout(400)
    po = pg.evaluate("() => [...document.querySelectorAll('#mch button')].map(b => b.textContent)")
    check('a nearby channel can be added to Favorites, not edited', 'Add to Favorites' in po and 'Rename' not in po and 'Delete' not in po, str(po))
    pg.keyboard.press('Escape'); pg.wait_for_timeout(200)
    pg.screenshot(path=SHOT + '8-police.png')
    pg.keyboard.press('?'); pg.wait_for_timeout(300)
    check('? shows the keys', 'Digits type a frequency' in pg.evaluate("() => $('#md').textContent"))
    pg.keyboard.press('Escape')
    print('page errors:', errs)
    ok = ok and not errs
    b.close()
print('ALL PASS' if ok else 'SOME FAILED')
