# SPDX-License-Identifier: GPL-3.0-or-later
"""The Self-check row in Settings: it runs, it fills in, and it says what it found."""
import sys
from playwright.sync_api import sync_playwright
ok = True
def check(n, c, i=''):
    global ok; ok = ok and bool(c)
    print(('PASS ' if c else 'FAIL ') + n + (' | ' + str(i) if i != '' else ''))

with sync_playwright() as pw:
    br = pw.chromium.launch()
    pg = br.new_page(viewport={'width': 854, 'height': 480})
    errs = []; pg.on('pageerror', lambda e: errs.append(str(e)))
    pg.goto('http://127.0.0.1:8090/'); pg.wait_for_timeout(1800)
    pg.evaluate("() => show('kit')"); pg.wait_for_timeout(600)

    check('Settings has a Self-check row', pg.query_selector('#kr-selfcheck') is not None)
    # The hub keeps the last run's results, so a kit that has already been checked goes straight to them. Both
    # paths are correct; which one this test sees depends on whether the harness is fresh.
    fresh = not (pg.evaluate("() => (sckState().items || []).length"))
    print('  (the hub is %s)' % ('fresh' if fresh else 'carrying a previous run'))
    if fresh:
        check('...and it says it has not run yet', pg.inner_text('#kv-selfcheck') == 'run it',
              pg.inner_text('#kv-selfcheck'))
    pg.evaluate("() => { const e = $('#kr-selfcheck'); focusEl(e); activate(e); }"); pg.wait_for_timeout(400)
    d = pg.inner_text('#md2')
    if fresh:
        check('A explains what it does', 'Morse' in d and 'band guard' in d and 'VOR' in d, d.replace('\n', ' ')[:120])
        check('...and says no radio is opened and nothing is transmitted',
              'No radio is opened and nothing is transmitted' in d, d[-90:])
    m = pg.inner_text('#mch')
    check('...and offers to run it', 'Run it' in m, m.replace('\n', ' | ')[:60])

    pg.evaluate("""() => { const b = [...document.querySelectorAll('#mch button')].find(x => x.textContent.indexOf('Run it') >= 0); b.click(); }""")
    done = False
    for _ in range(25):
        pg.wait_for_timeout(700)
        if not pg.evaluate("() => sckState().running") and pg.evaluate("() => (sckState().items || []).length"):
            done = True
            break
    check('it runs and finishes', done, pg.evaluate("() => sckState()"))
    items = pg.evaluate("() => sckState().items || []")
    check('...every check reported', len(items) == pg.evaluate("() => sckState().total"), len(items))
    bad = [i for i in items if i['ok'] is False]
    check('...and nothing failed on this kit', not bad, [(i['key'], i['detail']) for i in bad])
    keys = [i['key'] for i in items]
    for k in ('morse', 'noise', 'vor', 'subghz', 'bands', 'files'):
        check('%s was checked' % k, k in keys, keys)

    pg.wait_for_timeout(1500)
    check('the row says what it found', 'passed' in pg.inner_text('#kv-selfcheck'), pg.inner_text('#kv-selfcheck'))
    check('the box opened by itself when it finished', 'passed' in pg.inner_text('#mq2'), pg.inner_text('#mq2'))
    body = pg.inner_text('#md2')
    check('...listing each check with a tick', body.count('✓') >= 6, body.count('✓'))
    check('...with the detail under it', 'CQ DE SPECTRAL K' in body, body.replace('\n', ' | ')[:110])
    check('...including the band guard', 'refused' in body)
    check('...and it is on its own lines', pg.evaluate("() => $('#md2').className").endswith('wave'),
          pg.evaluate("() => $('#md2').className"))
    m2 = pg.inner_text('#mch')
    check('it can be run again', 'Run it again' in m2, m2.replace('\n', ' | ')[:60])
    pg.keyboard.press('Escape'); pg.wait_for_timeout(300)

    # asking twice at once must not start two runs
    pg.evaluate("async () => { await act({a: 'selfcheck'}); }")
    r = pg.evaluate("async () => await act({a: 'selfcheck'})")
    check('asking twice while it runs is refused, not doubled',
          r.get('ok') is False and 'already' in (r.get('msg') or ''), r.get('msg'))
    for _ in range(25):
        pg.wait_for_timeout(700)
        if not pg.evaluate("() => sckState().running"):
            break
    check('no page errors', not errs, errs[:2])
    br.close()
print('ALL PASS' if ok else 'SOME FAILED')
sys.exit(0 if ok else 1)
