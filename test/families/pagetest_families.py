# SPDX-License-Identifier: GPL-3.0-or-later
"""The family paths, end to end through the kit's own page server and in a real browser.

Server side: /api/brands carries the family shapes; tx_check builds a frame and lets rtl_433 read it back;
tx_send refuses for the right reason, because there is no transmit-capable radio. Browser side: the Transmit
menu offers both paths and the menus walk through without a page error.
"""
import json, re, subprocess, sys
from playwright.sync_api import sync_playwright
ok = True


def check(n, c, i=''):
    global ok
    ok = ok and bool(c)
    print(('PASS ' if c else 'FAIL ') + n + (' | ' + str(i) if i != '' else ''))


page = subprocess.run(['curl', '-s', '--noproxy', '127.0.0.1', 'http://127.0.0.1:8090/'],
                      capture_output=True, text=True).stdout
m = re.search(r"['\"]([0-9a-f]{32})['\"]", page)
TOKEN = m.group(1) if m else ''
assert TOKEN, 'no page token'


def post(obj):
    out = subprocess.run(['curl', '-s', '--noproxy', '127.0.0.1', '-X', 'POST',
                          '-H', 'Content-Type: application/json', '-H', 'X-Digi-Token: ' + TOKEN,
                          '-d', json.dumps(obj), 'http://127.0.0.1:8090/api/do'],
                         capture_output=True, text=True).stdout
    try:
        return json.loads(out)
    except ValueError:
        return {'raw': out[:160]}


def get(path):
    out = subprocess.run(['curl', '-s', '--noproxy', '127.0.0.1', 'http://127.0.0.1:8090' + path],
                         capture_output=True, text=True).stdout
    try:
        return json.loads(out)
    except ValueError:
        return {'raw': out[:160]}


# ---------------------------------------------------------------- the shapes are served
b = get('/api/brands')
fams = b.get('families') or []
check('/api/brands carries the family shapes', len(fams) == 5, [f.get('key') for f in fams])
check('...each with where its shape came from', all(f.get('source') for f in fams))
check('...and the note about where the timings come from', 'unit' in (b.get('family_note') or '').lower(),
      (b.get('family_note') or '')[:60])
ev = next((f for f in fams if f['key'] == 'ev1527'), {})
check('EV1527 carries its named fields', [x['key'] for x in ev.get('fields') or []] == ['id', 'button'],
      ev.get('fields'))
check('no family claims a published unit (an x1527 unit is set per remote by a resistor)',
      [f['key'] for f in fams if f.get('unit_us')] == [])
check('...and EV1527 and PT2262 say an independent decoder has read them back',
      sorted(f['key'] for f in fams if f.get('verified')) == ['ev1527', 'pt2262'],
      [(f['key'], bool(f.get('verified'))) for f in fams])

# ---------------------------------------------------------------- check: rtl_433 reads back what we built
r = post({'a': 'tx_check', 'kind': 'family', 'family': 'ev1527', 'fields': {'id': 678490, 'button': 1}, 'unit': 320})
check('a typed EV1527 frame is built and checked', r.get('ok') is True, str(r)[:120])
x = (r.get('x') or {})
check('...and rtl_433 read it back exactly', ((x.get('check') or {}).get('match')) is True,
      (x.get('check') or {}).get('codes'))
check('...the words say so', 'read it back exactly' in (x.get('words') or ''), (x.get('words') or '')[:70])
check('...and the detail names the family and the fields',
      'EV1527' in (x.get('detail') or '') and 'button 1' in (x.get('detail') or ''), x.get('detail'))

r = post({'a': 'tx_check', 'kind': 'family', 'family': 'ev1527', 'code': 'a5a5a1', 'unit': 320})
check('the same frame from a hex code', ((r.get('x') or {}).get('check') or {}).get('match') is True)

# ---------------------------------------------------------------- the refusals come back as refusals
for req, why in (({'a': 'tx_check', 'kind': 'family', 'family': 'pt2262', 'code': 'abcdef'},
                  'a family with no published unit and none given'),
                 ({'a': 'tx_check', 'kind': 'family', 'family': 'ev1527', 'code': 'a5a5a1'},
                  'EV1527 too, now that no unit is published'),
                 ({'a': 'tx_check', 'kind': 'family', 'family': 'nosuch', 'code': '1'}, 'a family we do not have'),
                 ({'a': 'tx_check', 'kind': 'family', 'family': 'ev1527', 'code': 'ffffffff', 'unit': 320},
                  'a code too big for the frame'),
                 ({'a': 'tx_check', 'kind': 'family', 'family': 'ev1527', 'fields': {'id': 1, 'button': 99}, 'unit': 320},
                  'a field value too big'),
                 ({'a': 'tx_check', 'kind': 'family', 'family': 'ev1527', 'unit': 320}, 'nothing to build from'),
                 ({'a': 'tx_check', 'kind': 'family', 'family': 'ev1527', 'i': 99, 'unit': 320}, 'a capture that is not there')):
    rr = post(req)
    check('%s is refused, with a reason' % why, rr.get('ok') is False and len(rr.get('msg') or '') > 15,
          str(rr)[:110])

r = post({'a': 'tx_check', 'kind': 'family', 'family': 'pt2262', 'code': 'abcdef', 'unit': 350})
check('...and it builds once a unit is given, and rtl_433 reads it back',
      ((r.get('x') or {}).get('check') or {}).get('match') is True)

# ---------------------------------------------------------------- sending refuses: there is no radio
r = post({'a': 'tx_send', 'kind': 'family', 'family': 'ev1527', 'code': 'a5a5a1', 'unit': 320})
check('sending refuses, because this kit has no transmit radio', r.get('ok') is False
      and ('radio' in (r.get('msg') or '').lower() or 'transmit' in (r.get('msg') or '').lower()),
      str(r)[:120])

# ---------------------------------------------------------------- the screen
with sync_playwright() as pw:
    br = pw.chromium.launch()
    pg = br.new_page(viewport={'width': 854, 'height': 480})
    errs = []
    pg.on('pageerror', lambda e: errs.append(str(e)))
    pg.goto('http://127.0.0.1:8090/')
    pg.wait_for_timeout(1600)
    pg.evaluate("() => show('remotes')")
    pg.wait_for_timeout(500)
    pg.evaluate("() => { const e = document.querySelector('[data-rm=\"tx\"]'); focusEl(e); activate(e); }")
    pg.wait_for_timeout(500)
    menu = pg.inner_text('#mch')
    check('the Transmit menu offers a family and a code', 'A family and a code' in menu,
          menu.replace('\n', ' | ')[:140])
    pg.evaluate("""() => { const b = [...document.querySelectorAll('#mch button')].find(x => x.textContent.indexOf('A family') >= 0); b.click(); }""")
    pg.wait_for_timeout(700)
    fm = pg.inner_text('#mch')
    check('...and it lists the five families', fm.count('bits') >= 5, fm.replace('\n', ' | ')[:140])
    check('...with the note about where the timings come from (no unit is published now)',
          'unit' in pg.inner_text('#md2').lower(), pg.inner_text('#md2')[:80])
    pg.evaluate("""() => { const b = [...document.querySelectorAll('#mch button')].find(x => x.textContent.indexOf('EV1527') >= 0); b.click(); }""")
    pg.wait_for_timeout(600)
    d = pg.inner_text('#mch')
    check('a family offers its fields, its code and its unit',
          'By its fields' in d and 'By its code' in d and 'Short pulse' in d, d.replace('\n', ' | ')[:140])
    check('...and says where its shape came from, and that a decoder has checked it',
          'rtl_433' in pg.inner_text('#md2') and 'Checked' in pg.inner_text('#md2'),
          pg.inner_text('#md2')[:90])
    pg.keyboard.press('Escape')
    pg.wait_for_timeout(300)
    check('no page errors', errs == [], errs[:3])
    br.close()

print('ALL PASS' if ok else 'SOME FAILED')
sys.exit(0 if ok else 1)
