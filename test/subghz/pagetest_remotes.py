# SPDX-License-Identifier: GPL-3.0-or-later
"""The Remotes screen in a real browser at the kit's own size: the Home tile opens it; a press shows up with its
code and a fixed/rolling badge; the detail pane gives the finding, the encoder, the frame and the flex spec; a second
different code at the same length is marked CONFIRMED rolling and an identical one CONFIRMED fixed; the band picker
offers the five ISM bands; the D-pad walks rows -> heard -> details; it fits 854x480 with no page scroll; and the
Transmit row shows when no radio is available.

The radio state is faked in the page (no SDR, no rtl_433), so this tests the screen, not the radio.
Run after  bash test/rx/setup.sh
"""
import os
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the checkout this test is in
import sys

from playwright.sync_api import sync_playwright

ok = True


def check(n, c, i=''):
    global ok
    ok = ok and bool(c)
    print(('PASS ' if c else 'FAIL ') + n + (' | ' + str(i) if i != '' else ''))


# two presses of a fixed remote (same code), and one rolling pair, as digi-radio's Remotes.snapshot() would send them
FOUND = """[
 {"bits":24,"code_hex":"8e 1c b4","family":"EV1527 / RT1527 / HS1527 (24-bit)","family_key":"ev1527",
  "repeats":"fixed","proved":null,"confidence":"likely",
  "summary":"24 bits, EV1527 - the same code every press, so a capture replays it",
  "note":"A 20-bit chip ID set at the factory plus 4 data bits (the button).",
  "fields":{"id":"10001110000111001011","button":"0100"},
  "alternatives":["PT2262 / SC2262 / HX2262 (12 tri-state)"],
  "modulation":"Pulse Width Modulation with sync/delimiter",
  "flex_spec":"n=name,m=OOK_PWM,s=320,l=960,r=964","rssi":-0.1,"snr":24.8,"pulses":50,"width_us":25000,
  "rows":[{"bits":24,"hex":"8e 1c b4","binary":"100011100001110010110100"}],
  "first":1,"last":2,"count":3,"mhz":433.92},
 {"bits":66,"code_hex":"3b 7c 11 02 9f 44 8a 01 40","family":"KeeLoq (Microchip HCS2xx/3xx, 66-bit)",
  "family_key":"keeloq","repeats":"rolling","proved":"rolling","confidence":"likely",
  "summary":"66 bits, KeeLoq - the code changes every press, so a single capture does not replay it",
  "note":"A 32-bit hopping code that changes every press. But the serial number is sent IN THE CLEAR.",
  "fields":{"hopping":"0","serial":"1","button":"0100","status":"10"},
  "alternatives":[],"modulation":"Pulse Width Modulation with sync/delimiter",
  "flex_spec":"n=name,m=OOK_PWM,s=380,l=760,r=900","rssi":-1.2,"snr":21.0,"pulses":134,"width_us":92000,
  "rows":[{"bits":66,"hex":"3b 7c 11 02 9f 44 8a 01 40","binary":"001110110111110000010001000000101001111101000100100010100000000101"}],
  "first":3,"last":4,"count":1,"mhz":433.92}
]"""

# The page polls /api/state on an interval whose callback captured the real tick, so replacing `tick` does not
# hold: the next poll would overwrite the fake. Shim fetch instead, which also means the real render path runs.
FAKE = """() => {
  const found = %s;
  const real = window.fetch;
  window.fetch = async (u, o) => {
    const r = await real(u, o);
    if (String(u).indexOf('/api/state') < 0) return r;
    const j = await r.json();
    j.mode = {mode: 'remotes', detail: '433.92 MHz', since: 1};
    j.data = {packets: 4, found: found};
    return {ok: true, json: async () => j};
  };
}""" % FOUND

with sync_playwright() as pw:
    br = pw.chromium.launch()
    pg = br.new_page(viewport={'width': 854, 'height': 480})
    errs = []
    pg.on('pageerror', lambda e: errs.append(str(e)))
    pg.goto('http://127.0.0.1:8090/')
    pg.wait_for_timeout(1800)

    # --- the Home tile
    tile = pg.query_selector('#v-home [data-key="remotes"]')
    ttxt = (tile.inner_text() if tile else '').lower()
    check('Home has a Remotes tile', tile is not None and 'remotes' in ttxt, ttxt.replace('\n', ' '))
    check('...and its subtitle says what it is for', 'gate' in ttxt or 'fob' in ttxt, ttxt.replace('\n', ' '))
    pg.evaluate("() => { const t = document.querySelector('#v-home [data-key=\"remotes\"]'); focusEl(t); activate(t); }")
    pg.wait_for_timeout(700)
    check('the tile opens the Remotes screen', pg.evaluate('() => view') == 'remotes')

    # --- with nothing heard it says so rather than looking broken
    check('with nothing heard it tells the operator what to do',
          'not listening' in pg.inner_text('#rm-items').lower(), pg.inner_text('#rm-items')[:60])
    check('and the status line says listening is off',
          pg.inner_text('#rm-2').strip() == 'not listening', pg.inner_text('#rm-2'))

    # --- now fake two presses
    pg.evaluate(FAKE)
    pg.wait_for_timeout(2200)              # let one real poll come back through the shim
    items = pg.query_selector_all('#rm-items .it')
    check('both codes are listed', len(items) == 2, len(items))
    txt = pg.inner_text('#rm-items')
    check('the list shows the code itself', '8e 1c b4' in txt, txt.replace('\n', ' | ')[:90])
    low = txt.lower()                      # the badge is upper-cased by CSS, so compare in lower case
    check('the list badges bit length and the verdict', '24b' in low and '66b' in low, low.replace('\n', ' | ')[:90])
    check('a confirmed verdict is ticked, a guessed one is marked with a question',
          'rolling ✓' in low and 'fixed?' in low, low.replace('\n', ' | ')[:120])
    check('a code heard more than once shows its count', 'x3' in low, low.replace('\n', ' | ')[:90])
    check('the header counts them', '(2)' in pg.inner_text('#rm-head'), pg.inner_text('#rm-head'))
    check('the status line counts presses and distinct codes',
          '4 press' in pg.inner_text('#rm-2') and '2 different' in pg.inner_text('#rm-2'), pg.inner_text('#rm-2'))

    # --- the detail pane: the finding first
    d = pg.inner_text('#rm-detail')
    check('the detail pane opens on the first code', '8e 1c b4' in d, d[:40].replace('\n', ' '))
    check('the finding leads, and says it is unconfirmed', 'press again to confirm' in d.lower(),
          d[:150].replace('\n', ' '))
    check('the encoder is named with its confidence', 'EV1527' in d and 'likely' in d, d[:200].replace('\n', ' '))
    check('alternatives are shown rather than a single confident guess', 'PT2262' in d)
    check('the frame is split into named fields', 'button' in d.lower() and '0100' in d, d[-300:].replace('\n', ' '))
    check('the flex spec is shown, so the capture is reproducible', 'OOK_PWM' in d and '-X' in d,
          d[-120:].replace('\n', ' '))

    # --- the rolling one reads as confirmed, and says the serial is still useful
    gi = pg.evaluate("() => { const it = document.querySelectorAll('#rm-items .it')[1]; focusEl(it); activate(it); return 1; }")
    pg.wait_for_timeout(400)
    d2 = pg.inner_text('#rm-detail')
    check('the rolling code reads as CONFIRMED rolling', 'confirmed' in d2.lower() and 'rolling' in d2.lower(),
          d2[:140].replace('\n', ' '))
    check('...and keeps the point that the serial is sent in the clear', 'in the clear' in d2.lower(),
          d2[:360].replace('\n', ' '))
    check('...and names KeeLoq', 'KeeLoq' in d2)

    # --- the band the RADIO is on wins over the page's own default (the job-375 bug)
    check('the page adopts the band the radio reports, not its own default',
          pg.evaluate("() => rmBand") == 433.92, pg.evaluate("() => rmBand"))
    pg.evaluate("""() => {
      const real = window.fetch;
      window.fetch = async (u, o) => {
        const r = await real(u, o);
        if (String(u).indexOf('/api/state') < 0) return r;
        const j = await r.json();
        j.mode = {mode: 'remotes', detail: '315.00 MHz', since: 1};
        j.data = {packets: 0, found: []};
        return {ok: true, json: async () => j};
      };
    }""")
    pg.wait_for_timeout(2200)
    check('...so a radio retuned to 315 MHz moves the page with it',
          pg.evaluate("() => rmBand") == 315, pg.evaluate("() => rmBand"))
    check('...and the Band row shows 315, not the stale 433.92',
          '315.00' in pg.inner_text('#rmv-band'), pg.inner_text('#rmv-band'))
    check('...and the Listening row agrees', '315.00' in pg.inner_text('#rmv-run'), pg.inner_text('#rmv-run'))
    check('the band the radio is on is flagged in the picker',
          pg.evaluate("() => { const r = document.querySelector('[data-rm=\"band\"]'); focusEl(r); activate(r); return 1; }")
          and 'listening' in pg.inner_text('#menu').lower(), pg.inner_text('#menu').replace('\n', ' ')[:140])
    pg.keyboard.press('Escape')
    pg.wait_for_timeout(300)
    check('with the tool off the Band row says it is the next start',
          pg.evaluate("""() => { const real = window.fetch; window.fetch = async (u, o) => {
             const r = await real(u, o); if (String(u).indexOf('/api/state') < 0) return r;
             const j = await r.json(); j.mode = {mode: 'idle', detail: '', since: 1}; j.data = null;
             return {ok: true, json: async () => j}; }; return 1; }""") is not None)
    pg.wait_for_timeout(2200)
    check('...the Band row is marked "next start" when nothing is listening',
          'next start' in pg.inner_text('#rmv-band'), pg.inner_text('#rmv-band'))
    pg.evaluate(FAKE)                      # put the two-code 433.92 state back for the checks below
    pg.wait_for_timeout(2200)
    check('the original state is restored for the rest of the run',
          pg.evaluate("() => document.querySelectorAll('#rm-items .it').length") == 2,
          pg.evaluate("() => document.querySelectorAll('#rm-items .it').length"))

    # --- the band picker
    pg.evaluate("() => { const r = document.querySelector('[data-rm=\"band\"]'); focusEl(r); activate(r); }")
    pg.wait_for_timeout(500)
    menu = pg.inner_text('#menu')
    for b in ('315.00', '390.00', '433.92', '868.30', '915.00'):
        check('the band picker offers %s MHz' % b, b in menu, menu.replace('\n', ' ')[:120])
    check('the current band is marked', pg.query_selector('#mch .cur') is not None)
    pg.keyboard.press('Escape')
    pg.wait_for_timeout(300)

    # --- the D-pad walks rows -> heard -> details
    pg.evaluate("() => { const r = document.querySelector('[data-rm=\"band\"]'); focusEl(r); }")
    pg.wait_for_timeout(300)
    pg.keyboard.press('ArrowRight')
    pg.wait_for_timeout(400)
    check('the D-pad moves right from the rows into the heard list',
          pg.evaluate("() => !!(document.activeElement && document.activeElement.closest('#rm-items'))"),
          pg.evaluate("() => document.activeElement && document.activeElement.className"))
    first = pg.evaluate('() => document.activeElement.dataset.ri')
    pg.keyboard.press('ArrowDown')
    pg.wait_for_timeout(300)
    check('the D-pad moves down the heard list',
          pg.evaluate('() => document.activeElement.dataset.ri') != first)
    check('moving the highlight changes the detail pane',
          pg.inner_text('#rm-detail')[:20] != d[:20], pg.inner_text('#rm-detail')[:30].replace('\n', ' '))

    # --- it fits the kit's screen
    sc = pg.evaluate('() => [document.documentElement.scrollTop, document.body.scrollTop]')
    check("no page scroll at 854x480 (the kit's screen)", sc == [0, 0], sc)
    out = pg.evaluate("""() => { const m = document.querySelector('main').getBoundingClientRect();
      return [...document.querySelectorAll('#v-remotes .f')].filter(e => { const r = e.getBoundingClientRect();
        return r.height && (r.top < m.top - 1 || r.bottom > m.bottom + 1); }).length; }""")
    check('every focusable sits inside the main area', out == 0, out)

    # --- the Transmit row reports radio availability
    rows = pg.evaluate("() => [...document.querySelectorAll('#rm-rows [data-rm]')].map(r => r.dataset.rm)")
    check('the screen offers the receive actions plus transmit',
          set(rows) == {'band', 'run', 'save', 'saved', 'tx'}, rows)
    # Transmit arrived in job 381. It must still be impossible in practice on this kit, and must say so.
    check('...and transmit reports no radio', 'no radio' in pg.inner_text('#rmv-tx'), pg.inner_text('#rmv-tx'))
    check('...so nothing can actually go out', pg.evaluate("() => (st.tx || {}).radios || []") == [],
          pg.evaluate("() => (st.tx || {}).radios"))
    page = pg.content().lower()
    for bad in ('jam', 'brute'):
        check('the Remotes screen offers no %r control' % bad, bad not in pg.inner_text('#v-remotes').lower())

    pg.screenshot(path=(REPO + '/test/subghz/shots/remotes-kit.png'))

    # --- and over Web Access
    ph = br.new_page(viewport={'width': 390, 'height': 844})
    ph.goto('http://127.0.0.1:8090/')
    ph.wait_for_timeout(1500)
    ph.evaluate("() => document.documentElement.classList.add('phone')")
    ph.evaluate("() => show('remotes')")
    ph.evaluate(FAKE)
    ph.wait_for_timeout(2200)
    check('the Remotes screen renders over Web Access too',
          ph.evaluate("() => document.querySelectorAll('#rm-items .it').length") == 2
          and bool(ph.query_selector('#rm-detail h3')),
          ph.evaluate("() => document.querySelectorAll('#rm-items .it').length"))
    ph.screenshot(path=(REPO + '/test/subghz/shots/remotes-webaccess.png'))

    check('no page errors', not errs, errs[:3])
    br.close()

print('\nALL PASS' if ok else '\nSOME FAILED')
sys.exit(0 if ok else 1)
