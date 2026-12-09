# SPDX-License-Identifier: GPL-3.0-or-later
"""Transmit from the Remotes screen. There is no transmit-capable radio on this kit, so the point of this test
is that every path refuses for the right reason, says so plainly, and never pretends something went out."""
import json
import subprocess
import sys

from playwright.sync_api import sync_playwright

ok = True
def check(n, c, i=''):
    global ok; ok = ok and bool(c)
    print(('PASS ' if c else 'FAIL ') + n + (' | ' + str(i) if i != '' else ''))

# --- the server side first, directly. /api/do only takes the token radio_hub puts in its own page, so that
# --- another page in the kit's browser cannot drive the radio; read it out of the page the way the page does.
import re as _re
_page = subprocess.run(['curl', '-s', '--noproxy', '127.0.0.1', 'http://127.0.0.1:8090/'],
                       capture_output=True, text=True).stdout
_m = _re.search(r"[\'\"]([0-9a-f]{32})[\'\"]", _page)
TOKEN = _m.group(1) if _m else ''
assert TOKEN, 'could not read the page token - /api/do cannot be exercised without it'


def post(obj):
    out = subprocess.run(['curl', '-s', '--noproxy', '127.0.0.1', '-X', 'POST',
                          '-H', 'Content-Type: application/json', '-H', 'X-Digi-Token: ' + TOKEN,
                          '-d', json.dumps(obj), 'http://127.0.0.1:8090/api/do'],
                         capture_output=True, text=True).stdout
    try:
        return json.loads(out)
    except ValueError:
        return {'raw': out[:120]}


check('the page carries a token and /api/do needs it',
      bool(TOKEN) and 'forbidden' in subprocess.run(
          ['curl', '-s', '--noproxy', '127.0.0.1', '-X', 'POST', '-H', 'Content-Type: application/json',
           '-d', '{"a":"tx_send","kind":"tone","mhz":433.92}', 'http://127.0.0.1:8090/api/do'],
          capture_output=True, text=True).stdout)

r = post({'a': 'tx_send', 'kind': 'tone', 'mhz': 433.92, 'secs': 1})
check('a tone on an allowed band refuses for want of a radio',
      r.get('ok') is False and 'transmit channel' in str(r.get('msg', '')), r)
r = post({'a': 'tx_send', 'kind': 'tone', 'mhz': 121.5, 'secs': 1})
check('aviation distress is refused by the band guard, not by the missing radio',
      r.get('ok') is False and 'not a band' in str(r.get('msg', '')), r)
r = post({'a': 'tx_send', 'kind': 'morse', 'mhz': 144.39, 'text': 'TEST', 'wpm': 15})
check('Morse on 2 m gets past the band guard (ham bands are open) and stops at the radio',
      r.get('ok') is False and 'transmit channel' in str(r.get('msg', '')), r)
r = post({'a': 'tx_send', 'kind': 'frame', 'mhz': 433.92, 'bits': '10x1'})
check('a frame with junk bits is refused', r.get('ok') is False and '0s and 1s' in str(r.get('msg', '')), r)
r = post({'a': 'tx_send', 'kind': 'tone', 'mhz': 433.92, 'secs': 9999})
check('an over-long run is capped rather than run', r.get('ok') is False, r)
r = post({'a': 'tx_send', 'kind': 'nonsense', 'mhz': 433.92})
check('an unknown kind is refused', r.get('ok') is False and 'nothing of that kind' in str(r.get('msg', '')), r)
r = post({'a': 'tx_send', 'kind': 'replay', 'mhz': 433.92, 'i': 99})
check('replaying a capture that is not there is refused', r.get('ok') is False, r)

st = json.loads(subprocess.run(['curl', '-s', '--noproxy', '127.0.0.1',
                                'http://127.0.0.1:8090/api/state'], capture_output=True, text=True).stdout)
tx = st.get('tx') or {}
check('the state reports no transmit radio', tx.get('radios') == [], tx.get('radios'))
check('...and the rails, so the screen can show them',
      tx.get('cap_secs') == 30 and tx.get('max_repeats') == 20 and tx.get('gain') == 0, tx)
check('...and an audit log', isinstance(tx.get('log'), list), type(tx.get('log')).__name__)

# --- the screen
with sync_playwright() as pw:
    br = pw.chromium.launch()
    pg = br.new_page(viewport={'width': 854, 'height': 480})
    errs = []; pg.on('pageerror', lambda e: errs.append(str(e)))
    pg.goto('http://127.0.0.1:8090/'); pg.wait_for_timeout(1800)
    pg.evaluate("() => show('remotes')"); pg.wait_for_timeout(2400)

    check('Remotes has a Transmit row', pg.query_selector('[data-rm="tx"]') is not None)
    check('...saying there is no radio', 'no radio' in pg.inner_text('#rmv-tx'), pg.inner_text('#rmv-tx'))
    check('the screen no longer claims it never transmits',
          'nothing here transmits' not in pg.inner_text('#rm-note'), pg.inner_text('#rm-note')[:90])
    check('...and says transmit is logged', 'logged' in pg.inner_text('#rm-note'), pg.inner_text('#rm-note')[:120])

    pg.evaluate("() => { const r = document.querySelector('[data-rm=\"tx\"]'); focusEl(r); activate(r); }")
    pg.wait_for_timeout(500)
    d = pg.inner_text('#md2') + ' ' + pg.inner_text('#mch')
    check('the menu states there is no radio', 'no transmit-capable radio' in d, d[:110])
    check('...and the limits', '30 s' in d and '20 frames' in d, d[:200])
    check('...and that emissions are logged', 'logged' in d.lower(), d[:200])
    for want in ('tone', 'Morse', 'Compose', 'What has been sent'):
        check('the menu offers: %s' % want, want in d, d.replace('\n', ' ')[:200])
    pg.keyboard.press('Escape'); pg.wait_for_timeout(300)

    check('no page errors', not errs, errs[:3])
    br.close()
print('\nALL PASS' if ok else '\nSOME FAILED')
sys.exit(0 if ok else 1)
