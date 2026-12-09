# SPDX-License-Identifier: GPL-3.0-or-later
"""KeeLoq through the kit's own page server and screen (job 413)."""
import os
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the checkout this test is in
import json
import re
import subprocess
import sys

from playwright.sync_api import sync_playwright

sys.path.insert(0, (REPO + '/share'))
import keeloq as K                                                       # noqa: E402
ok = True


def check(n, c, i=''):
    global ok
    ok = ok and bool(c)
    print(('PASS ' if c else 'FAIL ') + n + (' | ' + str(i) if i != '' else ''))


page = subprocess.run(['curl', '-s', '--noproxy', '127.0.0.1', 'http://127.0.0.1:8090/'],
                      capture_output=True, text=True).stdout
TOKEN = re.search(r"['\"]([0-9a-f]{32})['\"]", page).group(1)


def post(obj):
    out = subprocess.run(['curl', '-s', '--noproxy', '127.0.0.1', '-X', 'POST',
                          '-H', 'Content-Type: application/json', '-H', 'X-Digi-Token: ' + TOKEN,
                          '-d', json.dumps(obj), 'http://127.0.0.1:8090/api/do'],
                         capture_output=True, text=True).stdout
    try:
        return json.loads(out)
    except ValueError:
        return {'raw': out[:200]}


caps = json.loads(subprocess.run(['curl', '-s', '--noproxy', '127.0.0.1',
                                  'http://127.0.0.1:8090/api/brands'], capture_output=True,
                                 text=True).stdout)
kl = caps.get('keeloq') or {}
check('the kit offers KeeLoq and names the model', kl.get('model') == K.MODEL, kl.get('model'))
check('...and says what it cannot do, unprompted', 'cannot open anything' in str(kl.get('cannot')),
      str(kl.get('cannot'))[:70])
check('...and what checks it', 'reads the serial' in str(kl.get('checked')), str(kl.get('checked'))[:60])

bits = K.frame(0x1234567, 0x2, 0x89ABCDEF, vlow=1)
r = post({'a': 'keeloq_read', 'bits': bits})
check('a captured frame is read into its fields', r.get('ok') is True, (r.get('msg') or '')[:80])
got = (r.get('x') or {}).get('keeloq') or {}
check('...the serial', got.get('serial_hex') == '1234567', got.get('serial_hex'))
check('...the button', got.get('button') == 2, got.get('button'))
check('...the hopping value, handed back as it came', got.get('hop_hex') == '89ABCDEF', got.get('hop_hex'))
check('...and the low battery', got.get('battery_ok') == 0, got.get('battery_ok'))
check('the line names no manufacturer and claims no key',
      'key' not in (r.get('msg') or '').lower(), r.get('msg'))
r = post({'a': 'keeloq_read', 'bits': '1010'})
check('a frame of the wrong length is refused', r.get('ok') is False, (r.get('msg') or '')[:60])

r = post({'a': 'tx_check', 'kind': 'keeloq', 'serial': 0x1234567, 'button': 1, 'hop': 0x89ABCDEF,
          'mhz': 433.92, 'te': 400})
check('a built frame is checked against rtl_433', r.get('ok') is True, (r.get('msg') or '')[:90])
chk = (r.get('x') or {}).get('check') or {}
check('...and rtl_433 matched every field we asked for', chk.get('named_match') is True,
      chk.get('named_hits'))
r = post({'a': 'tx_check', 'kind': 'keeloq', 'serial': 1 << 28, 'button': 1, 'hop': 1, 'mhz': 433.92})
check('a serial above 28 bits is refused', r.get('ok') is False, (r.get('msg') or '')[:60])
r = post({'a': 'tx_check', 'kind': 'keeloq', 'serial': 1, 'button': 1, 'hop': 1, 'mhz': 1000.0})
check('a frequency outside the transmit guard is refused', r.get('ok') is False, (r.get('msg') or '')[:60])

with sync_playwright() as pw:
    br = pw.chromium.launch()
    pg = br.new_page(viewport={'width': 1280, 'height': 480})
    pg.goto('http://127.0.0.1:8090/', wait_until='networkidle')
    pg.wait_for_timeout(1200)
    box = pg.evaluate("""async () => { const o=[]; const mb=window.menuBox;
      window.menuBox=(t,d,opts)=>{o.push({t:t,d:d,opts:(opts||[]).map(x=>x.t)});};
      await klMenu(); window.menuBox=mb; return o[o.length-1] || {}; }""")
    check('the KeeLoq screen opens', 'KeeLoq' in (box.get('t') or ''), box.get('t'))
    check('...and leads with what it cannot do',
          'CANNOT DO' in (box.get('d') or '') and 'open anything' in (box.get('d') or ''),
          (box.get('d') or '')[:110])
    check('...offering both halves: read a capture, and build one',
          len(box.get('opts') or []) == 2 and any('Read a captured' in t for t in box['opts'])
          and any('Build a frame' in t for t in box['opts']), box.get('opts'))
    rdy = pg.evaluate("""() => { const o=[]; const mb=window.menuBox;
      window.menuBox=(t,d,opts)=>{o.push({t:t,d:d,opts:(opts||[]).map(x=>x.t)});};
      klInfo = klInfo || {cannot: 'x'};
      klThen({kind:'keeloq', serial:1, button:1, hop:1, mhz:433.92, te:400});
      window.menuBox=mb; return o[0] || {}; }""")
    check('the ready box repeats the warning', 'REMEMBER' in (rdy.get('d') or ''), (rdy.get('d') or '')[:60])
    check('...and offers Check before Send', (rdy.get('opts') or [])[:2] == ['Check it', 'Send it'],
          rdy.get('opts'))
    e = pg.evaluate("() => IDX.filter(x => x[0].includes('keeloq')).map(x => [x[0], x[3], x[6]])")
    check('the Index has KeeLoq in Transmit, not in "not here"',
          len(e) == 1 and e[0][0] == 'tx-keeloq' and e[0][1] == 'tx', [x[:2] for x in e])
    check('...and the entry still says it cannot open anything',
          'open anything' in e[0][2] and 'not derivable' in e[0][2], e[0][2][-80:])
    check('...and credits the data sheet while naming what was measured',
          'DS21137G' in e[0][2] and 'MEASURED' in e[0][2])
    left = pg.evaluate("() => IDX.filter(x => x[3] === 'no').length")
    # Job 413 took it from twelve to eleven; job 414 took WardriveMap out and made it ten. This asserts the
    # count AND that KeeLoq is not among them, which is the part this test actually cares about.
    check('"not here" is down to ten, and KeeLoq is not one of them',
          left == 10 and not any('keeloq' in k for k in
                                 pg.evaluate("() => IDX.filter(e => e[3] === 'no').map(e => e[0])")), left)
    br.close()

print('\n%s' % ('ALL PASS' if ok else 'SOMETHING FAILED'))
sys.exit(0 if ok else 1)
