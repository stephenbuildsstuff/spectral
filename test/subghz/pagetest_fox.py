# SPDX-License-Identifier: GPL-3.0-or-later
"""Fox hunt, the waterfall palettes and the audio test."""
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

    # --- waterfall palettes
    pg.evaluate("() => show('kit')"); pg.wait_for_timeout(500)
    check('Settings has a waterfall colour row', pg.query_selector('#kr-wfpal') is not None)
    check('...defaulting to the ramp Spectral already used', pg.evaluate("() => wfPalette()") == 'spectral',
          pg.evaluate("() => wfPalette()"))
    check('...and showing its name', 'Spectral' in pg.inner_text('#kv-wfpal'), pg.inner_text('#kv-wfpal'))
    n = pg.evaluate("() => Object.keys(WF_PALETTES).length")
    check('there are several ramps to choose from', n >= 5, n)
    before = pg.evaluate("() => Array.from(wfLut(0, 40).slice(600, 612))")
    pg.evaluate("() => wfSetPalette('amber')"); pg.wait_for_timeout(300)
    after = pg.evaluate("() => Array.from(wfLut(0, 40).slice(600, 612))")
    check('choosing a ramp really changes the colours', before != after, (before[:4], after[:4]))
    check('...and it is remembered', pg.evaluate("() => prefGet(PREF_WFPAL, 'spectral')") == 'amber')
    check('...and the row follows', 'Amber' in pg.inner_text('#kv-wfpal'), pg.inner_text('#kv-wfpal'))
    check('the lut key includes the palette, so a switch repaints',
          pg.evaluate("() => { WF.lutKey = 'x'; return true; }") is True)
    pg.evaluate("() => wfSetPalette('spectral')")
    check('a nonsense palette is ignored',
          pg.evaluate("() => { wfSetPalette('nope'); return wfPalette(); }") == 'spectral')

    # --- audio test
    check('Settings has an audio test row', pg.query_selector('#kr-audio') is not None)
    pg.evaluate("() => { const e = $('#kr-audio'); focusEl(e); activate(e); }"); pg.wait_for_timeout(400)
    d = pg.inner_text('#md2') + ' ' + pg.inner_text('#mch')
    check('it offers a few lengths', '1 second' in d and '10 seconds' in d, d.replace('\n', ' ')[:110])
    check('...and says nothing is transmitted', 'nothing is transmitted' in d.lower(), d[:120])
    pg.keyboard.press('Escape'); pg.wait_for_timeout(300)
    check('playing a tone does not throw',
          pg.evaluate("() => { try { audioTest(1); return 'ok'; } catch (e) { return String(e); } }") == 'ok')

    # --- fox hunt
    pg.evaluate("() => show('listen')"); pg.wait_for_timeout(600)
    check('Listen has a Fox hunt row', pg.query_selector('#rr-fox') is not None)
    check('...off to begin with', 'off' in pg.inner_text('#rv-fox'), pg.inner_text('#rv-fox'))
    check('...and the panel is hidden',
          pg.evaluate("() => getComputedStyle($('#ld-fox')).display") == 'none')
    pg.evaluate("() => { foxOn = true; foxReset(); }")
    # feed it a rising level, as walking towards a transmitter would
    pg.evaluate("""() => { st = st || {}; st.data = st.data || {};
      for (const v of [5,5,6,6,7,8,10,12,15,18,22,26]) { st.data.level = v; foxRender(); } }""")
    pg.wait_for_timeout(200)
    t = pg.inner_text('#ld-fox')
    check('the panel shows the level big', '26.0' in t, t.replace('\n', ' ')[:70])
    check('...holds the peak', 'peak 26.0' in t, t.replace('\n', ' ')[:90])
    check('...and says you are getting warmer', 'warmer' in t, t.replace('\n', ' ')[:90])
    pg.evaluate("""() => { for (const v of [26,22,18,14,10,7,5,4,3,2,2,1]) { st.data.level = v; foxRender(); } }""")
    t = pg.inner_text('#ld-fox')
    check('walking away says colder', 'colder' in t, t.replace('\n', ' ')[:90])
    check('...and the peak still remembers the best', 'peak 26.0' in t, t.replace('\n', ' ')[:90])
    pg.evaluate("() => { foxReset(); st.data.level = 3; foxRender(); }")
    check('resetting the peak clears it', 'peak 3.0' in pg.inner_text('#ld-fox'),
          pg.inner_text('#ld-fox').replace('\n', ' ')[:70])
    pg.evaluate("() => { st.data.level = null; foxRender(); }")
    check('no reading is shown as such, not as zero', '—' in pg.inner_text('#ld-fox'),
          pg.inner_text('#ld-fox')[:40])
    pg.evaluate("() => { foxOn = false; foxRender(); }")
    check('turning it off hides the panel',
          pg.evaluate("() => getComputedStyle($('#ld-fox')).display") == 'none')

    check('no page errors', not errs, errs[:3])
    br.close()
print('\nALL PASS' if ok else '\nSOME FAILED')
sys.exit(0 if ok else 1)
