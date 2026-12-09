# SPDX-License-Identifier: GPL-3.0-or-later
"""The Index screen (job 397): where every tool lives now that the Mayhem card is gone.

The card's one real value was answering "where is X?". So this test asks the questions a person would actually
ask - by our name, by the PortaPack's name, by what the thing does - and requires the right answer; it requires
A to open the screen that owns it; it requires the ones that are deliberately absent to say WHY rather than
going quiet; and it requires the whole thing to fit the kit's 854x480 with nothing scrolling off.
"""
import sys
from playwright.sync_api import sync_playwright
ok = True


def check(n, c, i=''):
    global ok
    ok = ok and bool(c)
    print(('PASS ' if c else 'FAIL ') + n + (' | ' + str(i) if i != '' else ''))


with sync_playwright() as pw:
    br = pw.chromium.launch()
    pg = br.new_page(viewport={'width': 854, 'height': 480})
    errs = []
    pg.on('pageerror', lambda e: errs.append(str(e)))
    pg.goto('http://127.0.0.1:8090/')
    pg.wait_for_timeout(1800)

    # ---------------------------------------------------------------- the tile is where the card was
    tiles = pg.evaluate("() => TILES.map(t => t[0])")
    check('the Home screen has an Index tile', 'index' in tiles, tiles)
    check('...and the Mayhem card is still gone', 'mayhem' not in tiles and not pg.query_selector('#v-mayhem'))
    pg.evaluate("() => show('home')")
    pg.wait_for_timeout(400)
    # An icon table with no entry for a new tile renders "undefined" inside the svg: a tile with a blank box.
    # The count of svgs cannot see that, so this looks at what is actually drawn in each one.
    blank = pg.evaluate("() => TILES.map(t => t[0]).filter(k => !ICON[k] || !String(ICON[k]).trim())")
    check('every tile has an icon drawn in it, the new one included', blank == [], blank)
    tile = pg.query_selector("#v-home [data-key='index']")
    check('the tile is on the Home screen', tile is not None,
          pg.evaluate("() => [...document.querySelectorAll('#v-home .tile')].map(b => b.dataset.key)"))
    if tile:
        pg.evaluate("() => { const e = $('#tile-index'); focusEl(e); activate(e); }")
        pg.wait_for_timeout(500)
    check('...and that is the screen we are on', pg.evaluate("() => view") == 'index', pg.evaluate("() => view"))

    # ---------------------------------------------------------------- the groups, and every entry reachable
    n = pg.evaluate("() => IDX.length")
    groups = pg.evaluate("() => IDX_GROUPS.map(g => g[0])")
    check('it has the six groups', groups == ['screen', 'inside', 'tx', 'later', 'no', 'pack'], groups)
    rows = pg.evaluate("() => [...document.querySelectorAll('#ix-groups [data-ixg]')].map(e => e.dataset.ixg)")
    check('...each with a row of its own', rows == groups, rows)
    counts = pg.evaluate("() => [...document.querySelectorAll('#ix-groups [data-ixg]')]"
                         ".map(e => +e.querySelector('.v').textContent)")
    check('...and the counts add up to every entry', sum(counts) == n, '%s = %s, want %d' % (counts, sum(counts), n))
    seen = 0
    for g in groups:
        pg.evaluate("g => { const e = document.querySelector(`[data-ixg='${g}']`); focusEl(e); activate(e); }", g)
        pg.wait_for_timeout(250)
        items = pg.evaluate("() => [...document.querySelectorAll('#ix-items [data-idx]')].length")
        head = pg.inner_text('#ix-head')
        seen += items
        check('%-8s lists its entries (%s)' % (g, head), items == pg.evaluate("g => IDX.filter(e => e[3] === g).length", g),
              items)
    check('every one of the %d entries is reachable by browsing' % n, seen == n, seen)

    # ---------------------------------------------------------------- the detail pane answers the question
    pg.evaluate("() => { const e = document.querySelector(\"[data-ixg='screen']\"); focusEl(e); activate(e); }")
    pg.wait_for_timeout(250)
    pg.evaluate("() => { const e = document.querySelector('#ix-items [data-idx=\"0\"]'); focusEl(e); }")
    pg.wait_for_timeout(250)
    d = pg.inner_text('#ix-detail')
    check('the detail pane names the tool, the path and what it is',
          'Listen' in d and 'Home' in d and 'waterfall' in d, d.replace('\n', ' | ')[:120])
    check('...and says A opens it', 'A opens' in d, d[-60:])

    # ---------------------------------------------------------------- the searches a person would type
    def find(q):
        pg.evaluate("q => { ixQ = q; ixSel = 0; ixSig = ''; ixList(); }", q)
        pg.wait_for_timeout(200)
        return pg.evaluate("() => ixMatches().map(e => e[1])")

    WANT = [
        ('looking glass', 'Scan all'),          # a PortaPack name for something we already do
        ('subghzd', 'Remotes'),
        ('iq trim', 'Trim a recording'),
        ('gfxeq', 'Sound shape'),
        ('morse rx', 'Morse decode'),
        ('vor', 'VOR bearing'),
        ('touchtunes', 'A named remote'),
        ('jammer', 'Jammer, Hopper'),           # the ones that are not here must still answer
        # job 412 renamed this: receive is no longer barred, so what is left in "not here" is the
        # transmit side. Someone typing "pocsag" should land on the coaster page and the reader.
        ('pocsag', 'Page a coaster (POCSAG)'),
        ('pocsag', 'Read a recording for pagers and signalling'),
        ('flex', 'Read a recording for pagers and signalling'),
        ('two tone', 'Read a recording for pagers and signalling'),
        ('noaa', 'Read a recording for pagers and signalling'),
        ('2-tone', 'Pager transmit beyond coasters'),
        # job 413 moved KeeLoq into Transmit: reading a capture's fields is new, opening anything is
        # still impossible, and the entry has to keep saying the second part.
        ('keeloq', 'KeeLoq remote (HCS200/HCS300)'),
        ('hcs200', 'KeeLoq remote (HCS200/HCS300)'),
        ('hopping', 'KeeLoq remote (HCS200/HCS300)'),
        ('cart lock', 'Cart Lock'),
        ('security+', 'Security+ 1.0 garage door'),
        ('intercom', 'Wired intercom panels, and door systems on a secret rolling code'),
        ('garage', 'Security+ 1.0 garage door'),
        ('coaster', 'Page a coaster (POCSAG)'),
        ('mdc', 'Selective call and DTMF'),
        # job 411 split this in two: the health check is buildable, the audio decoder is not here.
        # Someone typing "drive thru" must land on BOTH halves, or the split hides one of them.
        ('drive thru', 'Drive-thru headsets: is the base station alive'),
        ('drive thru', 'Drive-thru headset audio'),
        ('headset', 'Drive-thru headset audio'),
        ('dect', 'Drive-thru headsets: is the base station alive'),
        ('kismet', 'Wi-Fi'),
        ('wireshark', 'Wi-Fi'),
        ('file manager', 'Files'),
        ('p25', 'Police'),
        ('tpms', 'Sensors'),
        ('doom', 'The games'),
        ('fox hunt', 'Fox hunt'),
        ('self-check', 'Self-check'),
        ('qsstv', 'Radio apps'),
        ('antenna length', 'Antenna guide'),
        ('spoof', 'GPS Sim, ADS-B TX, EPIRB TX, SAME TX, P25 TX, VOR TX'),
    ]
    for q, want in WANT:
        got = find(q)
        check('"%s" finds %s' % (q, want), want in got, got[:4])
    check('a word that is in nothing finds nothing', find('zzzqqq') == [], find('zzzqqq'))
    pg.evaluate("() => { ixQ = ''; ixSig = ''; ixList(); }")
    pg.wait_for_timeout(200)

    # ---------------------------------------------------------------- A opens the screen that owns it
    for q, want_view in (('morse rx', 'listen'), ('subghzd', 'remotes'), ('file manager', 'files'),
                         ('self-check', 'kit'), ('tpms', 'sensors')):
        find(q)
        pg.evaluate("() => ixOpen(0)")
        pg.wait_for_timeout(400)
        check('"%s" -> A opens %s' % (q, want_view), pg.evaluate("() => view") == want_view,
              pg.evaluate("() => view"))
        pg.evaluate("() => show('index')")
        pg.wait_for_timeout(300)

    # ---------------------------------------------------------------- an entry that is NOT here says why
    find('jammer')
    pg.evaluate("() => ixOpen(0)")
    pg.wait_for_timeout(350)
    check('an entry that is not here does not navigate anywhere', pg.evaluate("() => view") == 'index')
    box = pg.inner_text('#md')
    check('...it says why instead', 'against federal law' in box, box.replace('\n', ' ')[:110])
    check('...under the group it belongs to', pg.inner_text('#mq') == 'Jammer, Hopper', pg.inner_text('#mq'))
    pg.keyboard.press('Escape')
    pg.wait_for_timeout(250)
    pg.evaluate("() => { ixQ = ''; ixSig = ''; ixList(); }")

    # every not-here entry has a reason long enough to be one, and claims no path
    bad = pg.evaluate("() => IDX.filter(e => ['later','no','pack'].indexOf(e[3]) >= 0 && (e[4] || e[5] || e[6].length < 20)).map(e => e[0])")
    check('every absent entry gives a reason and claims no path', bad == [], bad)
    bad2 = pg.evaluate("() => IDX.filter(e => ['screen','inside','tx'].indexOf(e[3]) >= 0 && !(e[4] && e[5])).map(e => e[0])")
    check('every present entry names both a path and a screen', bad2 == [], bad2)
    bad3 = pg.evaluate("() => IDX.filter(e => e[5] && !document.getElementById('v-' + e[5])).map(e => e[0])")
    check('...and every screen it names actually exists in the page', bad3 == [], bad3)

    # ---------------------------------------------------------------- the search row, and clearing it
    pg.evaluate("() => { const e = $('#ix-find'); focusEl(e); activate(e); }")
    pg.wait_for_timeout(300)
    check('A on Find asks for a word', 'Find a tool' in pg.inner_text('#mq'), pg.inner_text('#mq'))
    pg.fill('#m-in', 'intercom')
    pg.evaluate("() => $('#m-yes').click()")
    pg.wait_for_timeout(400)
    check('...and searching for it lists the answer', 'Wired intercom panels' in pg.inner_text('#ix-items'),
          pg.inner_text('#ix-items').replace('\n', ' | ')[:90])
    check('...the row shows what is being searched for', '“intercom”' in pg.inner_text('#ixv-find'),
          pg.inner_text('#ixv-find'))
    pg.evaluate("() => { const e = $('#ix-find'); focusEl(e); activate(e); }")
    pg.wait_for_timeout(300)
    check('...and A again clears it', pg.evaluate("() => ixQ") == '' and
          pg.evaluate("() => ixMatches().length") == pg.evaluate("() => IDX.filter(e => e[3] === ixG).length"))

    # ---------------------------------------------------------------- it fits the kit's screen
    pg.evaluate("() => show('index')")
    pg.wait_for_timeout(400)
    page_scroll = pg.evaluate("() => [document.documentElement.scrollTop, document.body.scrollTop]")
    check('the page itself does not scroll', page_scroll == [0, 0], page_scroll)
    els = pg.evaluate("""() => {
      const out = [];
      for (const el of document.querySelectorAll('#v-index .f')) {
        const r = el.getBoundingClientRect();
        if (r.width && (r.bottom > 480 || r.right > 854 || r.top < 0)) out.push([el.id || el.dataset.ixg || el.dataset.idx, Math.round(r.top), Math.round(r.bottom)]);
      }
      return out;
    }""")
    check('every row is inside the 854x480 screen', els == [], els)
    # walking the whole screen with the D-pad, as the kit is used
    pg.evaluate("() => { focusEl(focusables()[0]); }")
    for _ in range(40):
        pg.keyboard.press('ArrowDown')
    pg.wait_for_timeout(200)
    out = pg.evaluate("""() => {
      const r = document.activeElement.getBoundingClientRect(), m = $('main').getBoundingClientRect();
      return [Math.round(r.top), Math.round(r.bottom), Math.round(m.bottom), document.documentElement.scrollTop];
    }""")
    check('after 40 presses of down the focus is still on screen and the page has not scrolled',
          out[1] <= out[2] + 1 and out[3] == 0, out)
    pg.keyboard.press('ArrowRight')
    pg.wait_for_timeout(200)
    check('right moves into the list', (pg.evaluate("() => document.activeElement.dataset.idx") is not None)
          or (pg.evaluate("() => document.activeElement.closest('#ix-items') !== null")),
          pg.evaluate("() => document.activeElement.className"))

    # ---------------------------------------------------------------- the rest of the app is untouched
    for v, probe in (('listen', '#rr-cw'), ('remotes', '#rm-rows'), ('files', '#fi-rows'), ('kit', '#kr-selfcheck'),
                     ('scan', '#sc-hunt')):
        pg.evaluate("v => show(v)", v)
        pg.wait_for_timeout(250)
        check('%s is still intact' % v, pg.query_selector(probe) is not None)
    check('no page errors anywhere in this test', errs == [], errs[:3])
    br.close()

print('ALL PASS' if ok else 'SOME FAILED')
sys.exit(0 if ok else 1)
