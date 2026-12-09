# SPDX-License-Identifier: GPL-3.0-or-later
"""RDS TX on the kit's own page server and in a real browser at the kit's size (854x480).

Server side: /api/brands carries the RDS band, PTY list and the 15.239 rule; tx_check builds the station and reads
it back with rdslib (the decode loopback); tx_send refuses because there is no transmit radio, and the FM band is
open for RDS alone (a generic tone there is still refused). Browser side: Remotes -> Transmit offers it; the form
edits the fields; Check shows what rdslib read; Send asks first and then refuses; no page errors; the box fits.

Run after  bash test/rx/setup.sh
"""
import json
import re
import subprocess
import sys

from playwright.sync_api import sync_playwright

ok, n = True, 0


def check(name, cond, info=''):
    global ok, n
    n += 1
    ok = ok and bool(cond)
    print(('PASS ' if cond else 'FAIL ') + name + (' | ' + str(info) if info != '' else ''))


def curl(a):
    return subprocess.run(['curl', '-s', '--noproxy', '127.0.0.1'] + a, capture_output=True, text=True).stdout


TOKEN = re.search(r"['\"]([0-9a-f]{32})['\"]", curl(['http://127.0.0.1:8090/'])).group(1)


def post(obj):
    out = curl(['-X', 'POST', '-H', 'Content-Type: application/json', '-H', 'X-Digi-Token: ' + TOKEN,
                '-d', json.dumps(obj), 'http://127.0.0.1:8090/api/do'])
    try:
        return json.loads(out)
    except ValueError:
        return {'raw': out[:160]}


# ================================================================== the server
b = json.loads(curl(['http://127.0.0.1:8090/api/brands']))
rds = b.get('rds')
check('/api/brands carries the RDS band, the PTY list and the 15.239 rule',
      rds and rds['band'] == [88.0, 108.0] and len(rds['ptys']) == 32 and '250 microvolts' in rds['rule']
      and 'not calibrated' in rds['rule'], rds and {'band': rds['band'], 'ptys': len(rds['ptys']), 'gain': rds['max_gain_db']})

r = post({'a': 'tx_check', 'kind': 'rds', 'pi': 0x2ABC, 'ps': 'DIGI FM', 'rt': 'Bench RDS transmitter', 'pty': 5,
          'tp': True, 'mhz': 98.1})
x = (r.get('x') or {}).get('rds') or {}
check('tx_check builds the station and rdslib reads it back (the decode loopback)',
      r.get('ok') is True and x.get('match') is True and (x.get('read') or {}).get('ps', '').strip() == 'DIGI FM'
      and (x.get('read') or {}).get('rt') == 'Bench RDS transmitter', str(r)[:150])
check('...at full quality', (x.get('read') or {}).get('q') == 100, (x.get('read') or {}).get('q'))

r = post({'a': 'tx_send', 'kind': 'rds', 'pi': 0x2ABC, 'ps': 'DIGI FM', 'rt': 'x', 'pty': 5, 'mhz': 98.1})
check('a real send refuses: there is no transmit radio on this kit',
      r.get('ok') is False and 'no radio with a transmit channel' in (r.get('msg') or ''), str(r)[:110])
r = post({'a': 'tx_send', 'kind': 'rds', 'pi': 0x2ABC, 'ps': 'X', 'rt': 'x', 'mhz': 150.0})
check('an out-of-band frequency is refused by RDS\'s own gate', r.get('ok') is False
      and 'FM broadcast band' in (r.get('msg') or ''), str(r)[:110])
r = post({'a': 'tx_send', 'kind': 'tone', 'secs': 1, 'mhz': 98.1})
check('the FM band opened for RDS ALONE: a generic tone at 98.1 MHz is still refused',
      r.get('ok') is False and 'not a band' in (r.get('msg') or ''), str(r)[:90])
for req, why in (({'a': 'tx_check', 'kind': 'rds', 'pi': 0x12345, 'ps': 'X', 'rt': 'x', 'mhz': 98.1}, 'a PI over 16 bits'),
                 ({'a': 'tx_check', 'kind': 'rds', 'pi': 1, 'ps': '', 'rt': 'x', 'mhz': 98.1}, 'no station name')):
    rr = post(req)
    check('%s is refused, with a reason' % why, rr.get('ok') is False and len(rr.get('msg') or '') > 10, str(rr)[:90])

# ================================================================== the screen
def menu_items(pg):
    return pg.evaluate("() => [...document.querySelectorAll('#mch button')].map(b => b.textContent)")


def pick(pg, text):
    return pg.evaluate("""(t) => { const b = [...document.querySelectorAll('#mch button')].find(x => x.textContent.indexOf(t) >= 0);
                                   if (b) { b.click(); return true; } return false; }""", text)


with sync_playwright() as pw:
    br = pw.chromium.launch()
    pg = br.new_page(viewport={'width': 854, 'height': 480}, device_scale_factor=1)
    errs = []
    pg.on('pageerror', lambda e: errs.append(str(e)))
    pg.goto('http://127.0.0.1:8090/')
    pg.wait_for_timeout(1200)
    pg.evaluate("() => show('remotes')")
    pg.wait_for_timeout(800)
    pg.evaluate("() => { const e = document.querySelector('[data-rm=\"tx\"]'); focusEl(e); activate(e); }")
    pg.wait_for_timeout(600)
    check('Remotes -> Transmit offers RDS', any('RDS' in t for t in menu_items(pg)), menu_items(pg))
    pick(pg, 'RDS: a made-up FM station')
    pg.wait_for_timeout(700)
    items = menu_items(pg)
    check('the RDS form offers the station fields, a check and a send',
          any('Frequency' in t for t in items) and any('Station name' in t for t in items)
          and any('RadioText' in t for t in items) and any('Programme type' in t for t in items)
          and any('PI code' in t for t in items) and any('Check it' in t for t in items)
          and any(t == 'Send it' for t in items), items)
    check('...and shows the 15.239 rule and the power caveat', '250 microvolts' in pg.inner_text('#md2')
          and 'not calibrated' in pg.inner_text('#md2'), pg.inner_text('#md2')[:80])
    box = pg.evaluate("() => { const r = document.querySelector('#menu .box').getBoundingClientRect(); return [r.top, r.bottom, r.left, r.right]; }")
    check('...and the box fits the kit\'s screen', box[0] >= 0 and box[1] <= 480 and box[2] >= 0 and box[3] <= 854, box)
    # change the station name, then check it decodes back
    pick(pg, 'Station name')
    pg.wait_for_timeout(400)
    pg.fill('#m-in', 'KZZZ FM')
    pg.click('#m-yes')
    pg.wait_for_timeout(700)
    check('editing a field returns to the form with the new value', any('KZZZ FM' in t for t in menu_items(pg)), menu_items(pg))
    pick(pg, 'Check it by decoding it')
    pg.wait_for_timeout(4000)
    txt = pg.inner_text('#mq2') + ' ' + pg.inner_text('#md2')
    check('Check decodes the station back and shows what rdslib read', 'reads back' in txt.lower()
          and 'KZZZ FM' in pg.inner_text('#md2') and 'quality' in pg.inner_text('#md2'),
          pg.inner_text('#md2')[:120])
    pick(pg, 'Back')
    pg.wait_for_timeout(500)
    # with no transmit radio, Send goes straight to the refusal (no confirm, like Replay) and says why
    pick(pg, 'Send it')
    pg.wait_for_timeout(1500)
    check('Send refuses, because there is no transmit radio on this kit',
          'no radio with a transmit channel' in pg.inner_text('#toast'), pg.inner_text('#toast')[:90])
    pg.keyboard.press('Escape')
    pg.wait_for_timeout(300)
    check('no page errors', errs == [], errs[:3])
    br.close()

print('\n%d checks, %s' % (n, 'ALL PASS' if ok else 'SOME FAILED'))
sys.exit(0 if ok else 1)
