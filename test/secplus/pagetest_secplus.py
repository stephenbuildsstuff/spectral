# SPDX-License-Identifier: GPL-3.0-or-later
"""Security+ 1.0 through the kit's own page server and screen.

The claim being tested is the one that was false yesterday: a frame built on the kit for a chosen remote and
counter, handed to rtl_433 as a file, comes back with THAT remote and THAT counter. Nothing transmits.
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
sp = b.get('secplus') or {}
check('the page server offers Security+', bool(sp), sp)
check('...with the decoder\'s own three button names', sorted(sp.get('buttons') or []) == ['left', 'middle', 'right'],
      sp.get('buttons'))
check('...both bands these openers use', sorted(sp.get('bands') or []) == [315.0, 390.0], sp.get('bands'))
check('...the counter step of three', sp.get('increment') == 3, sp.get('increment'))
check('...and how it was checked', 'rtl_433' in (sp.get('checked') or ''), (sp.get('checked') or '')[:50])

FIXED = 457247 * 27 + 1 * 9 + 1 * 3 + 0        # remote 457247, id1 1, id0 1, middle button
r = post({'a': 'tx_check', 'kind': 'secplus', 'fixed': FIXED, 'counter': 1000, 'mhz': 315.0})
x = (r.get('x') or {}).get('check') or {}
named = x.get('named') or []
check('a Security+ frame is built and checked on the kit', r.get('ok') is True, (r.get('msg') or '')[:90])
check('...rtl_433 names it Security+ 1.0', any(n.get('model') == 'Secplus-v1' for n in named), named[:2])
check('...and it read back the exact identity AND the exact counter',
      x.get('named_match') is True, (x.get('expect'), x.get('named_hits')))
check('...which is what the expectation was', (x.get('expect') or {}).get('fixed') == str(FIXED),
      x.get('expect'))
check('...and a row carries the remote and the button, not just a model name',
      any(str(n.get('remote_id')) == '457247' and n.get('button_id') == 'middle' for n in named), named[:3])
check('...the line for the screen says so',
      "Secplus-v1's own decoder read it back exactly" in ((r.get('x') or {}).get('words') or ''),
      (r.get('x') or {}).get('words'))
check('...with the detail line naming the remote and the button',
      'remote 457247' in ((r.get('x') or {}).get('detail') or '')
      and 'middle' in ((r.get('x') or {}).get('detail') or ''), (r.get('x') or {}).get('detail'))

r = post({'a': 'tx_check', 'kind': 'secplus', 'fixed': FIXED, 'counter': 1000, 'next': True, 'mhz': 315.0})
check('the next press goes out three higher', 'counter 1003' in ((r.get('x') or {}).get('detail') or ''),
      (r.get('x') or {}).get('detail'))

r = post({'a': 'tx_check', 'kind': 'secplus', 'remote': 457247, 'button': 'right', 'id1': 2, 'id0': 1,
          'counter': 50, 'mhz': 390.0})
check('an identity can be given by its parts, on the other band', r.get('ok') is True, (r.get('msg') or '')[:80])
check('...and the button is carried', 'right' in ((r.get('x') or {}).get('detail') or ''),
      (r.get('x') or {}).get('detail'))

# ---------------------------------------------------------------- the refusals, each with its reason
for obj, want in (({'kind': 'secplus', 'remote': 457247, 'id1': 0}, 'not a remote'),
                  ({'kind': 'secplus', 'fixed': FIXED, 'counter': 1000, 'mhz': 433.92}, '315'),
                  ({'kind': 'secplus', 'remote': 457247, 'button': 'up'}, 'button'),
                  ({'kind': 'secplus', 'remote': 10 ** 9}, 'remote id')):
    o = dict(obj); o['a'] = 'tx_check'
    r = post(o)
    check('refused: %-26s' % want, r.get('ok') is False and want in (r.get('msg') or ''), (r.get('msg') or '')[:70])

# ---------------------------------------------------------------- the screen
with sync_playwright() as pw:
    br = pw.chromium.launch()
    pg = br.new_page(viewport={'width': 1280, 'height': 480})
    pg.goto('http://127.0.0.1:8090/', wait_until='networkidle')
    pg.wait_for_timeout(900)
    api = pg.evaluate("""async () => {
      const r = await (await fetch('/api/brands', {cache: 'no-store'})).json();
      return r.secplus;
    }""")
    check('the screen can read the Security+ facts', bool(api and api.buttons if hasattr(api, 'buttons')
                                                          else bool(api)), bool(api))
    seen = pg.evaluate("""() => {
      const o = [];
      const mb = window.menuBox;
      window.menuBox = (t, d, opts) => { o.push({t: t, d: d, opts: (opts || []).map(x => x.t)}); };
      txMenu();
      const tx = o[o.length - 1];
      window.menuBox = mb;
      return tx;
    }""")
    check('the Transmit menu offers it',
          any('Security+' in t for t in (seen.get('opts') or [])), seen.get('opts'))
    got = pg.evaluate("""async () => {
      const o = [];
      const mb = window.menuBox;
      window.menuBox = (t, d, opts) => { o.push({t: t, d: d, opts: (opts || []).map(x => x.t)}); };
      await secMenu();
      window.menuBox = mb;
      return o[o.length - 1];
    }""")
    check('its own screen opens', 'Security+' in (got.get('t') or ''), got.get('t'))
    check('...and says how it was checked', 'CHECKED' in (got.get('d') or ''), (got.get('d') or '')[:60])
    check('...and says a typed identity opens nothing',
          'opens nothing' in (got.get('d') or '') or 'read a press' in (got.get('d') or '').lower(),
          (got.get('d') or '')[-120:])
    check('...offering the band, a typed identity, and no press until there is one',
          any('Band' in t for t in got.get('opts') or [])
          and any('Type an identity' in t for t in got.get('opts') or [])
          and not any('next press' in t for t in got.get('opts') or []), got.get('opts'))
    after = pg.evaluate("""async () => {
      const o = [];
      const mb = window.menuBox;
      window.menuBox = (t, d, opts) => { o.push({t: t, d: d, opts: (opts || []).map(x => x.t)}); };
      await secMenu({fixed: 12345678, rolling: 1000});
      window.menuBox = mb;
      return o[o.length - 1];
    }""")
    check('with a press in hand it offers the next one and this one again',
          any('next press (counter 1003)' in t for t in after.get('opts') or [])
          and any('again (counter 1000)' in t for t in after.get('opts') or []), after.get('opts'))
    idx = pg.evaluate("() => IDX.filter(e => e[0] === 'tx-secplus' || e[0] === 'later-secplus').map(e => [e[0], e[3]])")
    check('the Index has it under Transmit, not under not-built', idx == [['tx-secplus', 'tx']], idx)
    hits = pg.evaluate("""() => ['security+', 'liftmaster', 'chamberlain', 'garage', 'craftsman'].map(
        q => (IDX.filter(e => (e[1] + ' ' + e[2]).toLowerCase().includes(q)).map(e => e[0])))""")
    check('...and every name someone would type finds it', all('tx-secplus' in h for h in hits), hits)
    br.close()

print('ALL PASS' if ok else 'SOME FAILED')
sys.exit(0 if ok else 1)
