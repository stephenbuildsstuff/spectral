# SPDX-License-Identifier: GPL-3.0-or-later
"""The framed transmit modes through the kit's own page server and screen.

The one that matters: "Check it" for APRS runs direwolf ON THE KIT and reports what it heard, so the frame is
proved where it will be used and not only in the cloud. Everything here is build-and-check; nothing transmits,
because there is no transmit-capable radio.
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
TOKEN = re.search(r"['\"]([0-9a-f]{32})['\"]", page).group(1)


def post(obj):
    out = subprocess.run(['curl', '-s', '--noproxy', '127.0.0.1', '-X', 'POST',
                          '-H', 'Content-Type: application/json', '-H', 'X-Digi-Token: ' + TOKEN,
                          '-d', json.dumps(obj), 'http://127.0.0.1:8090/api/do'],
                         capture_output=True, text=True).stdout
    try:
        return json.loads(out)
    except ValueError:
        return {'raw': out[:200]}


b = json.loads(subprocess.run(['curl', '-s', '--noproxy', '127.0.0.1', 'http://127.0.0.1:8090/api/brands'],
                              capture_output=True, text=True).stdout)
modes = b.get('modes') or []
check('the framed modes are served (SSTV joined them in job 403)',
      [m['key'] for m in modes] == ['aprs', 'rtty', 'paint', 'voice', 'sstv'], [m['key'] for m in modes])
check('...each says how it was checked', all(len(m.get('checked') or '') > 40 for m in modes))
check('...and they do not all claim the same strength',
      sum(1 for m in modes if 'did not write' in m['checked']) == 2
      and any('OUR OWN' in m['checked'] for m in modes) and any('completely' in m['checked'] for m in modes),
      [(m['key'], m['checked'][:26]) for m in modes])
check('the published CTCSS tones come down with them', len(b.get('ctcss') or []) >= 32, len(b.get('ctcss') or []))

# ---------------------------------------------------------------- APRS, checked by direwolf ON THE KIT
r = post({'a': 'tx_check', 'kind': 'aprs', 'source': 'N0CALL-7', 'info': 'hello from the kit',
          'path': 'WIDE1-1'})
x = r.get('x') or {}
heard = ((x.get('direwolf') or {}).get('heard') or [])
check('an APRS frame is built and checked', r.get('ok') is True, (r.get('msg') or '')[:80])
check('...by direwolf, on the kit', (x.get('direwolf') or {}).get('ran') is True, x.get('direwolf'))
check('...which read our callsign, path and text back exactly',
      any('N0CALL-7>APZDGI,WIDE1-1:hello from the kit' in h for h in heard), heard[:2])
r = post({'a': 'tx_check', 'kind': 'aprs', 'source': 'W5XYZ', 'lat': 39.7392, 'lon': -104.9903,
          'comment': 'SPECTRAL'})
heard = (((r.get('x') or {}).get('direwolf') or {}).get('heard') or [])
check('a position report reads back with its degrees and minutes',
      any('3944.35N' in h and '10459.42W' in h for h in heard), heard[:2])

# ---------------------------------------------------------------- the others build and refuse properly
check('RTTY builds', post({'a': 'tx_check', 'kind': 'rtty', 'text': 'CQ DE SPECTRAL',
                           'mhz': 7.04}).get('ok') is True)
check('painting the waterfall builds', post({'a': 'tx_check', 'kind': 'paint', 'text': 'DIGI',
                                             'mhz': 433.92}).get('ok') is True)
for req, why in (({'a': 'tx_check', 'kind': 'aprs', 'source': 'bad!', 'info': 'x'}, 'a callsign with punctuation'),
                 ({'a': 'tx_check', 'kind': 'aprs', 'source': 'N0CALL', 'info': ''}, 'an empty message'),
                 ({'a': 'tx_check', 'kind': 'rtty', 'text': 'hi', 'mhz': 121.5}, 'the emergency frequency'),
                 ({'a': 'tx_check', 'kind': 'rtty', 'text': 'hi'}, 'RTTY with no frequency'),
                 ({'a': 'tx_check', 'kind': 'paint', 'text': '!!!', 'mhz': 433.92}, 'text the font cannot draw'),
                 ({'a': 'tx_check', 'kind': 'voice', 'name': 'nope.wav', 'mhz': 144.39}, 'a recording that is gone'),
                 ({'a': 'tx_check', 'kind': 'nosuch', 'mhz': 433.92}, 'a mode that does not exist')):
    rr = post(req)
    check('%s is refused, with a reason' % why, rr.get('ok') is False and len(rr.get('msg') or '') > 12,
          (rr.get('msg') or '')[:70])
r = post({'a': 'tx_send', 'kind': 'aprs', 'source': 'N0CALL', 'info': 'hi'})
check('sending refuses: there is no transmit radio', r.get('ok') is False
      and 'radio' in (r.get('msg') or '').lower(), (r.get('msg') or '')[:70])

# ---------------------------------------------------------------- the screen
with sync_playwright() as pw:
    br = pw.chromium.launch()
    pg = br.new_page(viewport={'width': 854, 'height': 480})
    errs = []
    pg.on('pageerror', lambda e: errs.append(str(e)))
    pg.goto('http://127.0.0.1:8090/')
    pg.wait_for_timeout(1800)
    pg.evaluate("() => show('remotes')")
    pg.wait_for_timeout(400)
    pg.evaluate("() => { const e = document.querySelector('[data-rm=\"tx\"]'); focusEl(e); activate(e); }")
    pg.wait_for_timeout(400)
    check('the Transmit menu offers the framed modes', 'A mode with a frame' in pg.inner_text('#mch'),
          pg.inner_text('#mch').replace('\n', ' | ')[:140])
    pg.evaluate("""() => { const b = [...document.querySelectorAll('#mch button')].find(x => x.textContent.indexOf('A mode with a frame') >= 0); b.click(); }""")
    pg.wait_for_timeout(700)
    m = pg.inner_text('#mch')
    check('...and lists all four', all(k in m for k in ('APRS', 'RTTY', 'Paint', 'Push-to-talk')),
          m.replace('\n', ' | ')[:140])
    pg.evaluate("""() => { const b = [...document.querySelectorAll('#mch button')].find(x => x.textContent.indexOf('APRS') >= 0); b.click(); }""")
    pg.wait_for_timeout(500)
    d = pg.inner_text('#md2')
    check('APRS says on screen that direwolf checks it', 'direwolf' in d and 'CHECKED' in d, d[:130])
    check('...and asks for a callsign before it will send anything', 'Callsign' in pg.inner_text('#mch'),
          pg.inner_text('#mch').replace('\n', ' | ')[:90])
    pg.keyboard.press('Escape')
    pg.wait_for_timeout(200)
    pg.evaluate("() => modeOpen('voice')")
    pg.wait_for_timeout(400)
    d2 = pg.inner_text('#md2')
    check('voice says its check is only our own demodulator', 'OUR OWN' in d2, d2[:130])
    check('...and offers the published tones', 'CTCSS' in pg.inner_text('#mch'),
          pg.inner_text('#mch').replace('\n', ' | ')[:90])
    pg.keyboard.press('Escape')
    pg.wait_for_timeout(200)
    check('no page errors', errs == [], errs[:3])
    br.close()

print('ALL PASS' if ok else 'SOME FAILED')
sys.exit(0 if ok else 1)
