# SPDX-License-Identifier: GPL-3.0-or-later
"""OOK Brute on the kit's own page server and in a real browser at the kit's size (854x480).

Server side: /api/brands says which parts of which families can be swept (only the shapes an independent decoder
has read back); brute_plan shows the sums; brute_check decodes the next run from a file; brute_go previews, and
refuses for real because there is no transmit-capable radio; brute_stop; an unverified family is refused.
Browser side: Remotes -> Transmit offers it; the menu offers a selected capture and the typed families, never an
unverified one; the typed path walks to the sums box; the check box shows rtl_433's reading; Send asks first and
then refuses for the right reason; Stop; no page errors; the box fits the screen.

Run after  bash test/rx/setup.sh
"""
import json
import re
import subprocess
import sys

from playwright.sync_api import sync_playwright

ok, n = True, 0


def check(name, cond, info=''):
    global ok, n
    n += 1
    ok = ok and bool(cond)
    print(('PASS ' if cond else 'FAIL ') + name + (' | ' + str(info) if info != '' else ''))


def curl(args):
    return subprocess.run(['curl', '-s', '--noproxy', '127.0.0.1'] + args, capture_output=True, text=True).stdout


TOKEN = re.search(r"['\"]([0-9a-f]{32})['\"]", curl(['http://127.0.0.1:8090/'])).group(1)


def post(obj):
    out = curl(['-X', 'POST', '-H', 'Content-Type: application/json', '-H', 'X-Digi-Token: ' + TOKEN,
                '-d', json.dumps(obj), 'http://127.0.0.1:8090/api/do'])
    try:
        return json.loads(out)
    except ValueError:
        return {'raw': out[:160]}


# ================================================================== the server
b = json.loads(curl(['http://127.0.0.1:8090/api/brands']))
sw = {f['key']: [(s['field'], s['codes']) for s in f.get('sweep') or []] for f in b.get('families') or []}
check('/api/brands says what each family can sweep: EV1527 its button, PT2262 its address and data pins',
      sw.get('ev1527') == [('button', 16)] and sw.get('pt2262') == [('address', 256), ('data', 16)], sw)
check('...and the families nobody has verified offer nothing to sweep',
      sw.get('ht12e') == [] and sw.get('came12') == [] and sw.get('wide24') == [], sw)

r = post({'a': 'brute_plan', 'family': 'ev1527', 'base': '1' * 20 + '0000', 'field': 'button', 'unit': 350,
          'mhz': 433.92})
bo = (r.get('x') or {}).get('brute') or {}
check('brute_plan shows the sums and sends nothing', r.get('ok') is True and '16 values' in (r.get('msg') or '')
      and len(bo.get('id') or '') == 16 and bo.get('next', {}).get('first') == 0, str(r)[:140])
r = post({'a': 'brute_check', 'n': 4})
x = (r.get('x') or {}).get('brute_check') or {}
check('brute_check decodes the next values from a file, and they are the ones the plan said',
      r.get('ok') is True and x.get('match') is True and len(x.get('want') or []) == 4, str(r)[:140])
r = post({'a': 'brute_go', 'id': bo.get('id'), 'dry': True})
check('a preview transmits nothing', r.get('ok') is True and r.get('msg') == 'previewed', str(r)[:100])
r = post({'a': 'brute_go', 'id': bo.get('id')})
check('a real run refuses: there is no transmit-capable radio on this kit',
      r.get('ok') is False and 'no radio with a transmit channel' in (r.get('msg') or ''), str(r)[:120])
r = post({'a': 'brute_go', 'id': 'f' * 16})
check('a run quoting a plan id that was never shown is refused', r.get('ok') is False
      and 'sums have been shown' in (r.get('msg') or ''), str(r)[:120])
r = post({'a': 'brute_plan', 'family': 'ht12e', 'base': '0' * 12, 'field': 'address', 'unit': 400, 'mhz': 433.92})
check('an unverified family is refused, and says why', r.get('ok') is False and 'not vulnerable' in (r.get('msg') or ''),
      str(r)[:120])
r = post({'a': 'brute_plan', 'family': 'ev1527', 'base': '1' * 24, 'field': 'id', 'unit': 350, 'mhz': 433.92})
check('a 20-bit ID is refused with its sum', r.get('ok') is False and '1,048,576' in (r.get('msg') or ''), str(r)[:120])
r = post({'a': 'brute_plan', 'family': 'pt2262', 'base': '0' * 16 + '11001100', 'field': 'address', 'unit': 350,
          'mhz': 121.5})
check('the band guard refuses at the sums (121.5 MHz)', r.get('ok') is False and 'not a band' in (r.get('msg') or ''),
      str(r)[:120])
r = post({'a': 'brute_plan', 'i': 0, 'field': 'button'})
check('a plan from a capture that is not there is refused, not crashed', r.get('ok') is False
      and 'no longer in the list' in (r.get('msg') or ''), str(r)[:120])
check('Stop answers', post({'a': 'brute_stop'}).get('ok') is True)
state = json.loads(curl(['http://127.0.0.1:8090/api/state']))
check('the state carries the sweep for the screen', 'brute' in (state.get('tx') or {}), list((state.get('tx') or {}).keys()))

# ================================================================== the screen
# one fixed EV1527 capture on the Remotes screen, faked in the page the way test/subghz/pagetest_remotes.py does
FOUND = json.dumps([{
    'bits': 25, 'code_hex': '5a 5a 5e 8', 'family': 'EV1527 / RT1527 / HS1527 (24-bit)', 'family_key': 'ev1527',
    'repeats': 'fixed', 'proved': 'fixed', 'confidence': 'likely', 'summary': '25 bits, EV1527',
    'fields': {'id': '10100101101001011010', 'button': '0001'}, 'alternatives': [],
    'modulation': 'Pulse Width Modulation with multiple packets',
    'flex_spec': 'n=name,m=OOK_PWM,s=320,l=960,r=9921,g=961', 'flex': {'m': 'OOK_PWM', 's': 320, 'l': 960},
    'rows': [{'bits': 25, 'hex': '5a 5a 5e 8', 'binary': '0101101001011010010111101'}],
    'first': 1, 'last': 2, 'count': 3, 'mhz': 433.92}])
FAKE = """() => {
  const found = %s;
  const real = window.fetch;
  window.fetch = async (u, o) => {
    const r = await real(u, o);
    if (String(u).indexOf('/api/state') < 0) return r;
    const j = await r.json();
    j.mode = {mode: 'remotes', detail: '433.92 MHz', since: 1};
    j.data = {packets: 3, found: found};
    return {ok: true, json: async () => j};
  };
}""" % FOUND


def menu_items(pg):
    return pg.evaluate("() => [...document.querySelectorAll('#mch button')].map(b => b.textContent)")


def pick(pg, text):
    return pg.evaluate("""(t) => { const b = [...document.querySelectorAll('#mch button')].find(x => x.textContent.indexOf(t) >= 0);
                                   if (b) { b.click(); return true; } return false; }""", text)


def answer(pg, value):
    pg.fill('#m-in', value)
    pg.click('#m-yes')


with sync_playwright() as pw:
    br = pw.chromium.launch()
    pg = br.new_page(viewport={'width': 854, 'height': 480}, device_scale_factor=1)
    errs = []
    pg.on('pageerror', lambda e: errs.append(str(e)))
    pg.goto('http://127.0.0.1:8090/')
    pg.wait_for_timeout(1200)
    pg.evaluate(FAKE)
    pg.evaluate("() => show('remotes')")
    pg.wait_for_timeout(1500)
    pg.evaluate("() => { rmSel = 0; }")
    pg.evaluate("() => { const e = document.querySelector('[data-rm=\"tx\"]'); focusEl(e); activate(e); }")
    pg.wait_for_timeout(600)
    items = menu_items(pg)
    check('Remotes -> Transmit offers OOK Brute', any('OOK Brute' in t for t in items), items)
    pick(pg, 'OOK Brute')
    pg.wait_for_timeout(900)
    items = menu_items(pg)
    check('its menu offers the selected capture\'s button (16 values)',
          any('This capture' in t and 'button' in t and '16 values' in t for t in items), items)
    check('...and the two verified families to type', any('Type EV1527' in t for t in items)
          and any('Type PT2262' in t for t in items), items)
    check('...and never an unverified one (HT12E, CAME, the 24-bit catch-all)',
          not any(w in t for t in items for w in ('HT12E', 'CAME', '24-bit fixed')), items)
    check('...and says it is for a client\'s own equipment and shows the sums first',
          'own equipment' in pg.inner_text('#md2') and 'sums first' in pg.inner_text('#md2'), pg.inner_text('#md2')[:100])

    # the typed path, through the real hub: EV1527, unit 350, the frame held at ID 0xA5A5A
    pick(pg, 'Type EV1527')
    pg.wait_for_timeout(500)
    check('typing a family asks for the short pulse first', 'short pulse' in pg.inner_text('#mq').lower(),
          pg.inner_text('#mq'))
    answer(pg, '350')
    pg.wait_for_timeout(400)
    check('...then for the rest of the frame, as hex', 'rest of the frame' in pg.inner_text('#mq').lower(),
          pg.inner_text('#mq'))
    # a MOUSE click on Yes used to run closeModal twice, answering this second question with its default before
    # it was seen (the page's document click listener did not skip the modal; fixed 3 Dec 2026)
    check('...and that second question is still OPEN after one mouse click on the first (not answered for you)',
          pg.evaluate("() => document.querySelector('#modal').classList.contains('on')")
          and pg.is_visible('#m-in'), pg.evaluate("() => document.querySelector('#modal').className"))
    answer(pg, 'a5a5a0')
    pg.wait_for_timeout(1600)
    title, desc = pg.inner_text('#mq2'), pg.inner_text('#md2')
    check('the sums box opens with the sums in words', 'button' in title and '16 values' in desc
          and 'sent 3 times' in desc and 'one press each' in desc, (title, desc[:120]))
    check('...says where the timing came from and that a decoder has verified the shape',
          'unit you gave' in desc and '✓' in desc and 'Akhan' in desc, desc[-160:])
    items = menu_items(pg)
    check('...and offers run 1, a check, Stop, and a different sweep',
          any('Send run 1' in t and '0–15' in t for t in items) and any('Check the next run' in t for t in items)
          and any(t == 'Stop' for t in items) and any('different sweep' in t for t in items), items)
    box = pg.evaluate("() => { const r = document.querySelector('#menu .box').getBoundingClientRect(); "
                      "return [r.top, r.bottom, r.left, r.right]; }")
    check('...and the box fits the kit\'s screen', box[0] >= 0 and box[1] <= 480 and box[2] >= 0 and box[3] <= 854, box)

    pick(pg, 'Check the next run')
    pg.wait_for_timeout(2500)
    check('checking decodes the next values from a file and says so', 'read the next values back' in pg.inner_text('#mq2')
          and 'nothing transmitted' in pg.inner_text('#md2'), (pg.inner_text('#mq2'), pg.inner_text('#md2')[:120]))
    check('...listing what it wanted and what it got for each value', pg.inner_text('#md2').count('want') >= 4,
          pg.inner_text('#md2')[:200])
    pick(pg, 'Back to the sums')
    pg.wait_for_timeout(600)
    pick(pg, 'Send run 1')
    pg.wait_for_timeout(500)
    check('sending asks first, naming the values and the frequency',
          'Send values 0–15' in pg.inner_text('#mq') and '433.920' in pg.inner_text('#mq'), pg.inner_text('#mq'))
    pg.click('#m-yes')
    pg.wait_for_timeout(1200)
    check('...and then refuses, because there is no transmit-capable radio',
          'no radio with a transmit channel' in pg.inner_text('#toast'), pg.inner_text('#toast')[:100])
    st = pg.evaluate("() => (st && st.tx && st.tx.brute) || null")
    check('...and the place has not moved on', st is not None and st.get('at') == 0 and st.get('runs_done') == 0,
          st and {k: st.get(k) for k in ('at', 'runs_done')})
    pg.keyboard.press('Escape')
    pg.wait_for_timeout(300)
    check('no page errors', errs == [], errs[:3])
    br.close()

print('\n%d checks, %s' % (n, 'ALL PASS' if ok else 'SOME FAILED'))
sys.exit(0 if ok else 1)
