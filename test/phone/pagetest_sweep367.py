# SPDX-License-Identifier: GPL-3.0-or-later
"""Job 367 (off the kit): after the Web Access edits, every kit view at the kit's page size (854x480) still has no page
scroll, Settings still scrolls inside its panel (job 366) and keeps the focused Web Access row and its hint in view, and
there are no page errors. Run after test/flock/setup_flock.sh."""
import sys
from playwright.sync_api import sync_playwright
VIEWS = ['home', 'radar', 'wifi', 'scan', 'net', 'listen', 'adsb', 'ais', 'aprs', 'mesh', 'sat', 'sensors', 'police', 'kit']
ok = True
def check(n, c, i=''):
    global ok; ok = ok and bool(c); print(('PASS ' if c else 'FAIL ') + n + (' ' + str(i) if i != '' else ''))
with sync_playwright() as pw:
    br = pw.chromium.launch(); pg = br.new_page(viewport={'width': 854, 'height': 480}); errs = []
    pg.on('pageerror', lambda e: errs.append(str(e)))
    pg.goto('http://127.0.0.1:8090/'); pg.wait_for_timeout(2000)
    bad = []
    for v in VIEWS:
        pg.evaluate("v => show(v)", v); pg.wait_for_timeout(500)
        d = pg.evaluate("() => [document.scrollingElement.scrollHeight, innerHeight, document.scrollingElement.scrollWidth, innerWidth]")
        if d[0] > d[1] or d[2] > d[3]: bad.append((v, d))
    check('no page scroll in any view (%d views)' % len(VIEWS), not bad, bad)
    pg.evaluate("() => show('kit')"); pg.wait_for_timeout(1500)
    p = pg.evaluate("() => { const p = document.querySelector('#v-kit .panel'); return [p.scrollHeight, p.clientHeight, getComputedStyle(p).overflowY]; }")
    check('Settings scrolls inside its panel (job 366)', p[0] > p[1] and p[2] == 'auto', p)
    pg.evaluate("() => focusEl(document.getElementById('kr-phone'))"); pg.wait_for_timeout(600)
    r = pg.evaluate("""() => { const p = document.querySelector('#v-kit .panel').getBoundingClientRect();
        return ['kr-phone', 'kv-phone-urls'].map(id => { const b = document.getElementById(id).getBoundingClientRect(); return b.top >= p.top - 1 && b.bottom <= p.bottom + 1; }); }""")
    check('the focused Web Access row and the addresses under it are fully in view', r[0] and r[1], r)
    last = pg.evaluate("() => { const rows = [...document.querySelectorAll('#v-kit .panel [tabindex]')]; const l = rows[rows.length - 1]; focusEl(l); return l.id || l.textContent.slice(0, 30); }")
    pg.wait_for_timeout(600)
    lv = pg.evaluate("""() => { const rows = [...document.querySelectorAll('#v-kit .panel [tabindex]')]; const b = rows[rows.length - 1].getBoundingClientRect();
        const p = document.querySelector('#v-kit .panel').getBoundingClientRect(); return b.top >= p.top - 1 && b.bottom <= p.bottom + 1; }""")
    check('the last Settings row scrolls fully into view when focused', lv, last)
    # Job 367's contract is: a focused Settings row brings ITS OWN hint into view with it. Not every row has one -
    # Theme and Waterfall colours share a single hint, which sits under the Waterfall row (job 382 added that row).
    # So this walks every row, and requires the hint to come with it only where there is a hint to bring.
    th = pg.evaluate("""() => {
        const panel = document.querySelector('#v-kit .panel'), out = [];
        for (const el of panel.querySelectorAll('[tabindex]')) {
          panel.scrollTop = 0;
          focusEl(el);
          const p = panel.getBoundingClientRect(), b = el.getBoundingClientRect();
          const inside = r => r.top >= p.top - 1 && r.bottom <= p.bottom + 1;
          const sib = el.nextElementSibling;
          const hint = sib && sib.classList.contains('small') ? sib : null;
          if (!inside(b)) out.push([el.id || 'row', 'the row itself is not in view']);
          else if (hint && !inside(hint.getBoundingClientRect())) out.push([el.id || 'row', 'its hint is not in view']);
        }
        return out;
      }""")
    check('every Settings row - and its hint where it has one - comes fully into view when focused', th == [], th)
    pg.evaluate("() => focusEl(document.getElementById('kr-GPS').closest('.row'))"); pg.wait_for_timeout(400)
    top = pg.evaluate("() => { const r = document.querySelector('#v-kit .panel [data-rail=GPS]').getBoundingClientRect(), p = document.querySelector('#v-kit .panel').getBoundingClientRect(); return r.top >= p.top - 1; }")
    check('back up at the first row: it is in view', top)
    check('no page errors', not errs, errs[:3])
    br.close()
print('ALL PASS' if ok else 'SOME FAILED'); sys.exit(0 if ok else 1)
