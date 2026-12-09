# SPDX-License-Identifier: GPL-3.0-or-later
"""The Files screen in a real browser at the kit's size: folders with counts, the listing, the detail pane
reading a text file over /api/file, the delete confirmation being honest about what it does, and the D-pad."""
import os
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the checkout this test is in
import os
import sys

from playwright.sync_api import sync_playwright

# Build the fixture this test needs, rather than relying on whatever happens to be on disk.
KH = '/home/kali'
for d in ('Recordings/Radio', 'Recordings/SubGHz', 'Notes'):
    os.makedirs(os.path.join(KH, d), exist_ok=True)
with open(os.path.join(KH, 'Recordings/SubGHz/back-gate.json'), 'w') as fh:
    fh.write('{"code_hex":"8e 1c b4","family":"EV1527 / RT1527 / HS1527 (24-bit)","repeats":"fixed","bits":24}')
with open(os.path.join(KH, 'Recordings/Radio/20261201_010101_433.92MHz_NFM.wav'), 'wb') as fh:
    fh.write(b'\0' * 3000)
with open(os.path.join(KH, 'Notes/engagement.txt'), 'w') as fh:
    fh.write('Back gate: EV1527, fixed, replayable.\n')
for root, dirs, files in os.walk(KH):
    os.chmod(root, 0o755)
    for f in files:
        try:
            os.chmod(os.path.join(root, f), 0o644)
        except OSError:
            pass
ok = True
def check(n, c, i=''):
    global ok; ok = ok and bool(c)
    print(('PASS ' if c else 'FAIL ') + n + (' | ' + str(i) if i != '' else ''))

with sync_playwright() as pw:
    br = pw.chromium.launch()
    pg = br.new_page(viewport={'width': 854, 'height': 480})
    errs = []; pg.on('pageerror', lambda e: errs.append(str(e)))
    pg.goto('http://127.0.0.1:8090/'); pg.wait_for_timeout(1800)

    tile = pg.query_selector('#v-home [data-key="files"]')
    check('Home has a Files tile', tile is not None)
    check('...with a subtitle saying what it holds',
          'recordings' in (tile.inner_text() if tile else '').lower(), tile.inner_text() if tile else '')
    pg.evaluate("() => { const t = document.querySelector('#v-home [data-key=\"files\"]'); focusEl(t); activate(t); }")
    pg.wait_for_timeout(2400)
    check('the tile opens the Files screen', pg.evaluate("() => view") == 'files')

    check('the six folders are listed',
          pg.evaluate("() => document.querySelectorAll('#fi-rows [data-fifolder]').length") == 6)
    check('...one of them the survey logs, which are the only file here holding names and places',
          pg.evaluate("() => [...document.querySelectorAll('#fi-rows [data-fifolder]')]"
                      ".map(e => e.dataset.fifolder)").count('wardrive') == 1)
    check('...and another the tracker flags, for the same reason',
          pg.evaluate("() => [...document.querySelectorAll('#fi-rows [data-fifolder]')]"
                      ".map(e => e.dataset.fifolder)").count('trackers') == 1)
    check('...with counts from the kit', pg.inner_text('#fiv-captures').strip() != '', pg.inner_text('#fiv-captures'))
    check('...and an empty folder says so', 'none yet' in pg.inner_text('#fiv-satellites'),
          pg.inner_text('#fiv-satellites'))

    check('the capture is listed', 'back-gate.json' in pg.inner_text('#fi-items'), pg.inner_text('#fi-items'))
    check('...with its size', 'B' in pg.inner_text('#fi-items'), pg.inner_text('#fi-items'))
    d = pg.inner_text('#fi-detail')
    check('the detail pane names the file', 'back-gate.json' in d, d[:60])
    pg.wait_for_timeout(900)
    check('...and reads a text file through /api/file', 'EV1527' in pg.inner_text('#fi-detail'),
          pg.inner_text('#fi-detail')[:160])

    # switching folders
    pg.evaluate("() => { const r = document.querySelector('[data-fifolder=\"recordings\"]'); focusEl(r); activate(r); }")
    pg.wait_for_timeout(2400)
    check('switching to Recordings lists the WAV', '.wav' in pg.inner_text('#fi-items'), pg.inner_text('#fi-items'))
    check('...and a WAV is not treated as text', 'loading' not in pg.inner_text('#fi-detail').lower(),
          pg.inner_text('#fi-detail')[:80])

    # the delete confirmation must be honest
    pg.evaluate("() => { const it = document.querySelector('#fi-items .it'); focusEl(it); activate(it); }")
    pg.wait_for_timeout(500)
    menu = pg.inner_text('#menu')
    check('A on a file offers what can be done', 'Delete' in menu, menu.replace('\n', ' ')[:90])
    pg.evaluate("""() => { const b = [...document.querySelectorAll('#mch .f')].find(x => /Delete/.test(x.textContent));
                           if (b) { focusEl(b); activate(b); } }""")
    pg.wait_for_timeout(500)
    cd = pg.inner_text('#md')
    check('deleting asks first', pg.evaluate("() => $('#modal').classList.contains('on')"))
    check('...and does NOT claim a secure wipe',
          'not a forensic wipe' in cd.lower() and 'hygiene' in cd.lower(), cd[:170])
    pg.keyboard.press('Escape'); pg.wait_for_timeout(400)
    pg.keyboard.press('Escape'); pg.wait_for_timeout(400)

    # the D-pad. Escape leaves a sub-view, which is correct behaviour, so come back to Files first.
    pg.evaluate("() => show('files')"); pg.wait_for_timeout(2400)
    check('Escape left the screen, as it should, and we are back', pg.evaluate("() => view") == 'files')
    pg.evaluate("() => { const r = document.querySelector('[data-fifolder=\"captures\"]'); focusEl(r); }")
    pg.wait_for_timeout(300)
    pg.keyboard.press('ArrowRight'); pg.wait_for_timeout(400)
    check('the D-pad moves right into the file list',
          pg.evaluate("() => !!(document.activeElement && document.activeElement.closest('#fi-items'))"),
          pg.evaluate("() => document.activeElement && document.activeElement.className"))

    sc = pg.evaluate("() => [document.documentElement.scrollTop, document.body.scrollTop]")
    check('no page scroll at 854x480', sc == [0, 0], sc)
    out = pg.evaluate("""() => { const m = document.querySelector('main').getBoundingClientRect();
      return [...document.querySelectorAll('#v-files .f')].filter(e => { const r = e.getBoundingClientRect();
        return r.height && (r.top < m.top - 1 || r.bottom > m.bottom + 1); }).length; }""")
    check('every focusable sits inside the main area', out == 0, out)
    check('no page errors', not errs, errs[:3])
    pg.screenshot(path=(REPO + '/test/subghz/shots/files-kit.png'))
    br.close()
print('\nALL PASS' if ok else '\nSOME FAILED')
sys.exit(0 if ok else 1)
