# SPDX-License-Identifier: GPL-3.0-or-later
"""Signal Hunter on the Scan all screen: a threshold, what is new since you started, and the log."""
import sys
from playwright.sync_api import sync_playwright
ok = True
def check(n, c, i=''):
    global ok; ok = ok and bool(c)
    print(('PASS ' if c else 'FAIL ') + n + (' | ' + str(i) if i != '' else ''))

# The poller rewrites `st` every second from the real kit, which has no sweep, so the fake state is served to
# the page's own fetch instead: the poller then keeps writing the same thing rather than clobbering it.
SIGS = """(now) => { window.FAKE = {now: now, data: {pass: 3, current: '70 cm', sdr: true, signals: [
  {f: 162550000, band: 'VHF', label: 'NOAA weather radio', db: 14, max: 14, first: now - 600, last: now, seen: 9},
  {f: 433920000, band: '433', label: '433 MHz device', db: 31, max: 31, first: now - 600, last: now, seen: 9}],
  wifi: null, bt: null, lora: null, fm: 0, tv: 0, cell: 0}};
  const real = window.REALFETCH || window.fetch; window.REALFETCH = real;
  window.fetch = (u, o) => (String(u).indexOf('/api/state') === 0
    ? Promise.resolve({json: () => Promise.resolve(JSON.parse(JSON.stringify(window.FAKE)))}) : real(u, o));
  st = window.FAKE; renderScan(); }"""
ADD = """([now, f, db, label]) => { window.FAKE.now = now;
  window.FAKE.data.signals = window.FAKE.data.signals.concat([{f: f, band: 'x', label: label, db: db, max: db,
    first: now - 1, last: now, seen: 1}]); st = window.FAKE; renderScan(); }"""

with sync_playwright() as pw:
    br = pw.chromium.launch()
    pg = br.new_page(viewport={'width': 854, 'height': 480})
    errs = []; pg.on('pageerror', lambda e: errs.append(str(e)))
    pg.goto('http://127.0.0.1:8090/'); pg.wait_for_timeout(1800)
    # the made-up kit has no sweep, so the screen is driven directly: pretend the scan is the running tool
    pg.evaluate("() => { window.effective = () => 'survey'; window.act = o => { window.acted = o; return Promise.resolve({}); }; show('scan'); }")
    T = 100000
    pg.evaluate(SIGS, T); pg.wait_for_timeout(300)

    check('Scan all has a Hunt row', pg.query_selector('#sc-hunt') is not None)
    check('...off to begin with', pg.inner_text('#scv-hunt') == 'off', pg.inner_text('#scv-hunt'))
    check('...and the list shows everything the scan found',
          pg.evaluate("() => document.querySelectorAll('#scan-list .item').length") == 2)
    check('the side panel has no Hunt block while it is off', 'Hunt' not in pg.inner_text('#scan-side'))

    pg.evaluate("() => { const e = $('#sc-hunt'); focusEl(e); activate(e); }"); pg.wait_for_timeout(300)
    d = pg.inner_text('#md2') + ' | ' + pg.inner_text('#mch')
    check('A on it offers a threshold and says what the dB mean', '+20 dB' in d and 'noise floor' in d, d.replace('\n', ' ')[:130])
    check('...and says plainly that nothing is recorded', 'Nothing is recorded' in d, d.replace('\n', ' ')[-80:])
    pg.keyboard.press('Escape'); pg.wait_for_timeout(200)

    pg.evaluate("(now) => huntStart(now)", T); pg.evaluate(SIGS, T); pg.wait_for_timeout(200)
    check('hunting at +20 dB by default', pg.evaluate("() => HUNT.over") == 20)
    check('...the row says so', '+20 dB' in pg.inner_text('#scv-hunt'), pg.inner_text('#scv-hunt'))
    check('what was already up is NOT reported as new', pg.evaluate("() => HUNT.log.length") == 0,
          pg.evaluate("() => HUNT.log"))
    check('...and new-only starts empty rather than listing the old strong one',
          pg.evaluate("() => document.querySelectorAll('#scan-list .item').length") == 0)
    check('...with a line saying why', 'new' in pg.inner_text('#scan-list').lower(), pg.inner_text('#scan-list')[:90])

    pg.evaluate(ADD, [T + 30, 315000000, 24, 'a 315 MHz remote']); pg.wait_for_timeout(300)
    check('a new signal above the threshold is reported', pg.evaluate("() => HUNT.log.length") == 1,
          pg.evaluate("() => HUNT.log"))
    check('...and listed', '315.0000' in pg.inner_text('#scan-list'), pg.inner_text('#scan-list')[:90])
    check('...and named in the Hunt block', '315.0000' in pg.inner_text('#scan-side'))
    check('...and the row counts it', '1 new' in pg.inner_text('#scv-hunt'), pg.inner_text('#scv-hunt'))

    pg.evaluate(ADD, [T + 60, 390000000, 12, 'a weak one']); pg.wait_for_timeout(300)
    check('a new signal BELOW the threshold is not reported', pg.evaluate("() => HUNT.log.length") == 1,
          pg.evaluate("() => HUNT.log.map(h => h.f)"))
    check('...nor listed', '390.0000' not in pg.inner_text('#scan-list'))

    pg.evaluate(ADD, [T + 90, 915000000, 35, 'a 915 MHz meter']); pg.wait_for_timeout(300)
    items = pg.evaluate("() => [...document.querySelectorAll('#scan-list .item .a')].map(e => e.textContent)")
    check('the strongest new one is at the top', items[0].startswith('915'), items)
    check('newest first in the log', pg.evaluate("() => HUNT.log[0].f") == 915000000)

    pg.evaluate("() => { HUNT.newOnly = false; renderScan(); }"); pg.wait_for_timeout(200)
    items = pg.evaluate("() => [...document.querySelectorAll('#scan-list .item .a')].map(e => e.textContent)")
    check('showing everything above the threshold brings back the old strong one',
          any(x.startswith('433.92') for x in items) and len(items) == 3, items)
    check('...and the weak one still never shows', not any(x.startswith('390') for x in items), items)
    check('...the row says which it is showing', 'all above it' in pg.inner_text('#scv-hunt'), pg.inner_text('#scv-hunt'))

    pg.evaluate("() => { HUNT.newOnly = true; HUNT.over = 30; huntStart(st.now); renderScan(); }"); pg.wait_for_timeout(200)
    check('changing the threshold starts the watch again (the log clears)',
          pg.evaluate("() => HUNT.log.length") == 0 and pg.evaluate("() => HUNT.over") == 30)
    pg.evaluate(ADD, [T + 200, 868300000, 28, 'just under']); pg.wait_for_timeout(250)
    check('...and +30 really means +30', pg.evaluate("() => HUNT.log.length") == 0)
    pg.evaluate(ADD, [T + 230, 868950000, 33, 'over it']); pg.wait_for_timeout(250)
    check('...while 33 dB is reported', pg.evaluate("() => HUNT.log.length") == 1)

    pg.evaluate("() => huntLogBox(st.now)"); pg.wait_for_timeout(300)
    check('the log can be opened and lists the hit', '868.9500' in pg.inner_text('#mch'), pg.inner_text('#mch')[:80])
    pg.evaluate("() => { const b = document.querySelectorAll('#mch button'); b[0].click(); }"); pg.wait_for_timeout(400)
    check('...and A on one tunes the receiver to it',
          pg.evaluate("() => window.acted && window.acted.a") == 'tune'
          and abs(pg.evaluate("() => window.acted.mhz") - 868.95) < 0.001, pg.evaluate("() => window.acted"))
    check('...which leaves you on Listen', pg.evaluate("() => view") == 'listen', pg.evaluate("() => view"))

    pg.evaluate("() => { show('scan'); huntStop(); renderScan(); }"); pg.wait_for_timeout(250)
    check('stopping puts the whole list back', pg.evaluate("() => document.querySelectorAll('#scan-list .item').length") >= 4,
          pg.evaluate("() => document.querySelectorAll('#scan-list .item').length"))
    check('...and the row reads off again', pg.inner_text('#scv-hunt') == 'off')
    check('no page errors', not errs, errs[:2])
    br.close()
print('ALL PASS' if ok else 'SOME FAILED')
sys.exit(0 if ok else 1)
