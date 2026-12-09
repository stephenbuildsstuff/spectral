# SPDX-License-Identifier: GPL-3.0-or-later
"""The PortaPack utilities folded into Settings: App Manager, Stopwatch, Rand Pwd, Hard Reset, and the SoC
temperature. These are in Spectral rather than left to the desktop because Spectral runs full screen on a D-pad -
if it is the field interface, dropping to a terminal is not an answer."""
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
    pg.evaluate("() => { try { localStorage.clear(); } catch (e) {} }")
    pg.reload(); pg.wait_for_timeout(1800)
    pg.evaluate("() => show('kit')"); pg.wait_for_timeout(500)

    for r in ('kr-tiles', 'kr-start', 'kr-watch', 'kr-pwd', 'kr-reset'):
        check('Settings has the %s row' % r, pg.query_selector('#' + r) is not None)

    # --- App Manager
    total = pg.evaluate("() => TILES.length")
    check('all tiles show to begin with',
          pg.evaluate("() => document.querySelectorAll('#v-home .tile').length") == total, total)
    check('...and the row says so', 'all' in pg.inner_text('#kv-tiles'), pg.inner_text('#kv-tiles'))
    pg.evaluate("() => tileToggle('sensors')"); pg.wait_for_timeout(300)
    check('hiding a tile removes it from Home',
          pg.evaluate("() => document.querySelectorAll('#v-home .tile').length") == total - 1,
          pg.evaluate("() => document.querySelectorAll('#v-home .tile').length"))
    check('...and the row counts it', ('%d of %d' % (total - 1, total)) in pg.inner_text('#kv-tiles'),
          pg.inner_text('#kv-tiles'))
    check('...and it survives a reload', pg.evaluate("() => { location.reload(); return 1; }") is not None)
    pg.wait_for_timeout(1800)
    check('...really survives', pg.evaluate("() => tileHidden('sensors')") is True)
    pg.evaluate("() => tileToggle('sensors')"); pg.wait_for_timeout(300)
    check('showing it again brings it back',
          pg.evaluate("() => document.querySelectorAll('#v-home .tile').length") == total)
    n = pg.evaluate("() => { TILES.forEach(([k]) => { if (!tileHidden(k)) tileToggle(k); }); return hiddenTiles().length; }")
    check('it refuses to hide every tile', n < total, n)
    pg.evaluate("() => { localStorage.removeItem(PREF_HIDDEN); buildHome(); }"); pg.wait_for_timeout(300)

    # --- opens on
    pg.evaluate("() => show('kit')"); pg.wait_for_timeout(300)
    check('it opens on Home by default', 'Home' in pg.inner_text('#kv-start'), pg.inner_text('#kv-start'))
    pg.evaluate("() => { prefSet(PREF_START, 'remotes'); renderKit(); }"); pg.wait_for_timeout(300)
    check('a chosen start screen is named', 'Remotes' in pg.inner_text('#kv-start'), pg.inner_text('#kv-start'))
    pg.reload(); pg.wait_for_timeout(2000)
    check('...and Spectral really opens on it', pg.evaluate("() => view") == 'remotes',
          pg.evaluate("() => view"))
    pg.evaluate("() => { localStorage.removeItem(PREF_START); }")

    # --- stopwatch
    pg.evaluate("() => show('kit')"); pg.wait_for_timeout(300)
    pg.evaluate("() => { watchFrom = 0; watchAcc = 0; watchLap = ''; watchTick(); }")
    check('the stopwatch starts at zero', '0.0' in pg.inner_text('#kv-watch'), pg.inner_text('#kv-watch'))
    pg.evaluate("() => { watchFrom = Date.now() - 2500; watchTick(); }"); pg.wait_for_timeout(400)
    check('it counts up', '2.' in pg.inner_text('#kv-watch') or '3.' in pg.inner_text('#kv-watch'),
          pg.inner_text('#kv-watch'))
    pg.evaluate("() => { watchFrom = Date.now() - 65000; watchAcc = 0; watchShow(); }")
    check('past a minute it reads in minutes', 'm ' in pg.inner_text('#kv-watch'), pg.inner_text('#kv-watch'))
    pg.evaluate("() => { watchFrom = 0; watchAcc = 0; watchLap = ''; watchTick(); }")

    # --- password
    p1 = pg.evaluate("() => makePwd(16)")
    p2 = pg.evaluate("() => makePwd(16)")
    check('a password is the length asked for', len(p1) == 16, len(p1))
    check('...and two are not the same', p1 != p2, (p1[:6], p2[:6]))
    check('...drawn only from the intended set', all(c in pg.evaluate("() => PWD_SET") for c in p1), p1)
    check('...with no lookalike characters (0/O/1/l/I)', not any(c in p1 for c in '0O1lI'), p1)
    check('32 characters works too', len(pg.evaluate("() => makePwd(32)")) == 32)
    # the distribution should be flat - rejection sampling, not a modulo skew
    counts = pg.evaluate("""() => { const c = {}; for (let i = 0; i < 400; i++) { for (const ch of makePwd(10))
        c[ch] = (c[ch] || 0) + 1; } return Object.values(c); }""")
    check('the characters come out evenly (rejection sampling, not a modulo skew)',
          max(counts) < 3 * (sum(counts) / len(counts)), (min(counts), max(counts), round(sum(counts)/len(counts))))

    # --- reset asks first
    pg.evaluate("() => { const e = $('#kr-reset'); focusEl(e); activate(e); }"); pg.wait_for_timeout(400)
    d = pg.inner_text('#md')
    check('Reset asks before doing anything', pg.evaluate("() => $('#modal').classList.contains('on')"))
    check('...and says what it will NOT touch', 'recording' in d.lower() and 'kit' in d.lower(), d[:150])
    pg.keyboard.press('Escape'); pg.wait_for_timeout(300)

    # --- temperature
    check('Settings shows a temperature readout', pg.query_selector('#k-temp') is not None)
    pg.evaluate("""() => { const real = window.fetch; window.fetch = async (u, o) => { const r = await real(u, o);
      if (String(u).indexOf('/api/state') < 0) return r; const j = await r.json();
      j.kit = Object.assign({}, j.kit || {}, {t: Date.now() / 1000, temp_c: 84.3}); 
      return {ok: true, json: async () => j}; }; }""")
    pg.wait_for_timeout(2300)
    check('a reported temperature is shown', '84.3' in pg.inner_text('#k-temp'), pg.inner_text('#k-temp'))
    check('...and a hot kit says so', 'throttle' in pg.inner_text('#k-temp2').lower(), pg.inner_text('#k-temp2'))

    sc = pg.evaluate("() => [document.documentElement.scrollTop, document.body.scrollTop]")
    check('Settings still does not scroll the page', sc == [0, 0], sc)
    check('no page errors', not errs, errs[:3])
    br.close()
print('\nALL PASS' if ok else '\nSOME FAILED')
sys.exit(0 if ok else 1)
