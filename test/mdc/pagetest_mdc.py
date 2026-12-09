# SPDX-License-Identifier: GPL-3.0-or-later
"""MDC-1200 through the kit's own page server and screen: the transmit row, the check, and a recording read.

The recording is built here, in the test, from mdc.py's own encoder modulated into FM - never on the kit, and
never from anybody's real traffic.
"""
import os
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the checkout this test is in
import json
import os
import re
import subprocess
import sys
import time
import wave

import numpy as np
from playwright.sync_api import sync_playwright

sys.path.insert(0, (REPO + '/share'))
import mdc                                                               # noqa: E402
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


def get(path):
    return json.loads(subprocess.run(['curl', '-s', '--noproxy', '127.0.0.1',
                                      'http://127.0.0.1:8090' + path],
                                     capture_output=True, text=True).stdout)


# ------------------------------------------------------------- a recording with two radios keying up in it
RATE = 48000
DEV = 2500.0


def fm(audio, rate=RATE, dev=DEV):
    ph = np.cumsum(2.0 * np.pi * dev * np.asarray(audio) / float(rate))
    return (0.9 * np.exp(1j * ph)).astype(np.complex64)


recdir = os.path.expanduser('~kali/Recordings/Radio')
os.makedirs(recdir, exist_ok=True)
name = 'baseband_453125000Hz_20261201-150000.wav'
p = os.path.join(recdir, name)
quiet = (np.random.normal(0, 0.003, RATE) + 1j * np.random.normal(0, 0.003, RATE)).astype(np.complex64)
one = fm(mdc.audio(mdc.frame_bits(0x01, 0x80, 1234, preamble=4), rate=RATE))
two = fm(mdc.audio(mdc.frame_bits(0x01, 0x80, 4321, preamble=4), rate=RATE))
whole = np.concatenate([quiet, one, quiet, two, quiet])
with wave.open(p, 'wb') as w:
    w.setnchannels(2)
    w.setsampwidth(2)
    w.setframerate(RATE)
    i = np.empty(len(whole) * 2, dtype='<i2')
    i[0::2] = np.clip(whole.real, -1, 1) * 30000
    i[1::2] = np.clip(whole.imag, -1, 1) * 30000
    w.writeframes(i.tobytes())
subprocess.run(['chown', 'kali:kali', p], capture_output=True)

# -------------------------------------------------------------------------- what the kit says it can do
b = get('/api/brands')
m = b.get('mdc') or {}
check('the kit offers MDC and says how many bits it corrects', m.get('corrects') == mdc.CORRECTS, m)
check('...and says what checks it', 'bit for bit' in str(m.get('checked') or ''), m.get('checked'))
check('the rest of the transmit stack is untouched',
      len(b.get('signalling') or []) == 11 and bool(b.get('secplus')) and len(b.get('modes') or []) == 5,
      [len(b.get('signalling') or []), len(b.get('modes') or [])])
s0 = get('/api/state').get('signals') or {}
check('the recording reader is idle and has a place for MDC',
      s0.get('running') is False and s0.get('mdc') == [], s0.get('mdc'))

# ------------------------------------------------------------------------------- the check, on the kit
r = post({'a': 'tx_check', 'kind': 'mdc', 'unit': 1234, 'op': 0x01, 'arg': 0x80, 'mhz': 433.92})
check('the burst checks itself through the signal', r.get('ok') is True, (r.get('msg') or '')[:90])
check('...and the message says what it read back', 'unit 1234' in (r.get('msg') or ''), (r.get('msg') or ''))
rows = ((r.get('x') or {}).get('mdc')) or []
check('...with every self-check case passing', rows and all(x.get('ok') for x in rows),
      [x.get('case') for x in rows if not x.get('ok')])
check('...including bits broken on purpose', any('broken' in (x.get('case') or '') for x in rows))
r = post({'a': 'tx_check', 'kind': 'mdc', 'unit': 70000, 'mhz': 433.92})
check('a unit ID above 65535 is refused', r.get('ok') is False, (r.get('msg') or '')[:60])
r = post({'a': 'tx_check', 'kind': 'mdc', 'unit': 12, 'mhz': 1000.0})
check('a frequency outside the transmit guard is refused', r.get('ok') is False, (r.get('msg') or '')[:60])

# -------------------------------------------------------------------------- reading it out of a recording
r = post({'a': 'rec_signals', 'name': name})
check('the recording can be read', r.get('ok') is True, (r.get('msg') or '')[:70])
s = {}
for _ in range(120):
    s = get('/api/state').get('signals') or {}
    if s and not s.get('running') and (s.get('summary') or s.get('err')):
        break
    time.sleep(1)
check('...and it finishes', not s.get('running'), s.get('err') or 'still running')
found = s.get('mdc') or []
check('...finding both radios keying up', len(found) == 2, [f.get('words') for f in found])
check('...with the right unit numbers', sorted(f.get('unit') for f in found) == [1234, 4321],
      [f.get('unit') for f in found])
check('...each with a time in the recording', all(f.get('secs') is not None for f in found),
      [f.get('secs') for f in found])
check('...and nothing claimed about what the op byte means',
      all('emergency' not in (f.get('words') or '').lower() for f in found))
check('the MDC pass finished without an error of its own', not s.get('mdc_err'), s.get('mdc_err'))
check('the pager and tone halves still work on the same recording',
      isinstance(s.get('pagers'), list) and isinstance(s.get('tones'), list))

# ----------------------------------------------------------------------------------------- on the screen
with sync_playwright() as pw:
    br = pw.chromium.launch()
    pg = br.new_page(viewport={'width': 1280, 'height': 480})
    pg.goto('http://127.0.0.1:8090/', wait_until='networkidle')
    pg.wait_for_timeout(1200)
    box = pg.evaluate("""async () => { const o=[]; const mb=window.menuBox;
      window.menuBox=(t,d,opts)=>{o.push({t:t,d:d,opts:(opts||[]).map(x=>x.t)});};
      await sigMenu(); window.menuBox=mb; return o[o.length-1]; }""")
    check('the Transmit menu offers MDC alongside the published standards',
          any('MDC-1200' in (t or '') for t in (box.get('opts') or [])), box.get('opts'))
    check('...and says MDC checks itself instead of through multimon',
          'checks itself through the signal' in (box.get('d') or ''), (box.get('d') or '')[:140])
    rdy = pg.evaluate("""() => { const o=[]; const mb=window.menuBox;
      window.menuBox=(t,d,opts)=>{o.push({t:t,d:d,opts:(opts||[]).map(x=>x.t)});};
      mdcThen({kind:'mdc', unit:1234, op:1, arg:128, mhz:433.92}); window.menuBox=mb; return o[0]; }""")
    check('the ready box names the unit and the two bytes',
          'unit 1234' in (rdy.get('d') or '') and 'op 01 arg 80' in (rdy.get('d') or ''),
          (rdy.get('d') or '')[:120])
    check('...says how much correction it carries', ('for %d wrong bits' % mdc.CORRECTS) in (rdy.get('d') or ''))
    check('...and offers Check it before Send it', (rdy.get('opts') or [])[:2] == ['Check it', 'Send it'],
          rdy.get('opts'))
    body = pg.evaluate("() => { st = st || {}; return sigBody(); }")
    check('the recording screen lists what keyed up', 'MDC-1200' in body and 'unit 1234' in body,
          body[-160:])
    check('...and the unit numbers are on the screen only (no file written)',
          not os.path.exists(os.path.expanduser('~kali/.local/state/digi-radio/mdc.json')))
    idx = pg.evaluate("() => IDX.filter(e => ['tx-mdc','tx-selcall','readsig'].includes(e[0])).map(e => [e[0], e[3]])")
    check('the Index has MDC as a transmit tool',
          sorted(idx) == [['readsig', 'inside'], ['tx-mdc', 'tx'], ['tx-selcall', 'tx']], idx)
    hits = pg.evaluate("""() => ['mdc','mdc-1200','ptt id','unit id','who keyed up','motorola'].map(
        q => IDX.filter(e => (e[1]+' '+e[2]).toLowerCase().includes(q)).map(e => e[0]))""")
    check('...and the names someone would type find it', all('tx-mdc' in h for h in hits), hits)
    note = pg.evaluate("""() => IDX.filter(e => e[0] === 'tx-selcall').map(e => e[6])[0]""")
    check('the selcall note no longer says MDC cannot ship',
          'MDC-1200 has its own row now' in note and 'will not be until' not in note, note[-110:])
    stale = pg.evaluate("""() => { const s = document.documentElement.outerHTML;
        return ['deliberately absent', 'nothing published to check an encoder against'].filter(x => s.includes(x)); }""")
    check('...and no stale note is left in the page', stale == [], stale)
    br.close()

print('\n%s' % ('ALL PASS' if ok else 'SOMETHING FAILED'))
sys.exit(0 if ok else 1)
