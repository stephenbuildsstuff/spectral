# SPDX-License-Identifier: GPL-3.0-or-later
"""The decoder-apps row: what is installed, how it says to feed them, and that it starts them."""
import glob, os, sys
from playwright.sync_api import sync_playwright
ok = True
def check(n, c, i=''):
    global ok; ok = ok and bool(c)
    print(('PASS ' if c else 'FAIL ') + n + (' | ' + str(i) if i != '' else ''))

APPDIR = '/usr/local/share/digitalis-wireless/applications'
have = {os.path.basename(p)[:-8] for p in glob.glob(os.path.join(APPDIR, '*.desktop'))}
print('launchers in the made-up kit: %s' % sorted(have))

with sync_playwright() as pw:
    br = pw.chromium.launch()
    pg = br.new_page(viewport={'width': 854, 'height': 480})
    errs = []; pg.on('pageerror', lambda e: errs.append(str(e)))
    pg.goto('http://127.0.0.1:8090/'); pg.wait_for_timeout(1800)
    pg.evaluate("() => show('listen')"); pg.wait_for_timeout(600)

    check('Listen has a Decoder apps row', pg.query_selector('#rr-apps') is not None)
    ids = pg.evaluate("() => rxApps().map(a => a.id)")
    check('...listing the ones that are actually installed', set(ids) <= have, (ids, sorted(have)))
    check('...and only those', set(ids) == {i for i in ('dw-qsstv', 'dw-fldigi', 'dw-wsjtx', 'dw-gqrx', 'dw-sdrpp')
                                            if i in have}, ids)
    check('...with the count on the row', pg.inner_text('#rv-apps') == '%d installed' % len(ids),
          pg.inner_text('#rv-apps'))

    pg.evaluate("() => { const e = $('#rr-apps'); focusEl(e); activate(e); }"); pg.wait_for_timeout(400)
    d = pg.inner_text('#md2')
    check('the box says they run on the kit\'s own screen, not in Spectral', 'not in Spectral' in d, d[:80])
    check('...and how to feed them: the monitor, because there is no microphone',
          'MONITOR' in d and 'no microphone' in d, d.replace('\n', ' ')[:150])
    check('...naming the device to pick', 'Built-in Audio Stereo' in d, d[-80:])
    m = pg.inner_text('#mch')
    check('each app says what it decodes', 'SSTV' in m and 'RTTY' in m and 'FT8' in m, m.replace('\n', ' | ')[:150])

    # starting one goes through the kit's own launcher action, by id
    pg.evaluate("() => { window.acted = null; window.act = o => { window.acted = o; return Promise.resolve({ok: true}); }; }")
    pg.evaluate("() => { const b = [...document.querySelectorAll('#mch button')].find(x => x.textContent.indexOf('SSTV') >= 0); b.click(); }")
    pg.wait_for_timeout(400)
    a = pg.evaluate("() => window.acted")
    check('A on one asks the kit to launch it, by its launcher id', a and a.get('a') == 'launch' and a.get('id') == 'dw-qsstv', a)
    check('no page errors', not errs, errs[:2])
    br.close()
print('ALL PASS' if ok else 'SOME FAILED')
sys.exit(0 if ok else 1)
