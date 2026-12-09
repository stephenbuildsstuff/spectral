# SPDX-License-Identifier: GPL-3.0-or-later
"""The second pager lift through the kit's own page server and screen (job 412).

A two-tone page can be synthesised, so it is: a real I/Q recording with one pair and one long tone in it,
read by the kit, shown on the screen. FLEX cannot be synthesised here without writing a FLEX transmitter, so
what is checked for FLEX is the plumbing - that the pass runs, the state carries it, and the screen says
plainly that it decodes message text.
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
import signalling as S                                                   # noqa: E402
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


def state():
    return json.loads(subprocess.run(['curl', '-s', '--noproxy', '127.0.0.1',
                                      'http://127.0.0.1:8090/api/state'],
                                     capture_output=True, text=True).stdout)


# ------------------------------------------------- a recording with a two-tone page and an all-call in it
RATE = 48000
A_HZ, B_HZ, LONG_HZ = 1067.1, 1757.6, 892.5


def tone(hz, secs, amp=0.6):
    t = np.arange(int(secs * RATE)) / float(RATE)
    return amp * np.sin(2 * np.pi * hz * t)


audio = np.concatenate([np.zeros(int(0.4 * RATE)), tone(A_HZ, 1.0), tone(B_HZ, 3.0),
                        np.zeros(int(0.6 * RATE)), tone(LONG_HZ, 4.0), np.zeros(int(0.4 * RATE))])
ph = np.cumsum(2.0 * np.pi * 2500.0 * audio / float(RATE))
iq = (0.9 * np.exp(1j * ph)).astype(np.complex64)
recdir = os.path.expanduser('~kali/Recordings/Radio')
os.makedirs(recdir, exist_ok=True)
name = 'baseband_152007500Hz_20261201-230000.wav'
p = os.path.join(recdir, name)
with wave.open(p, 'wb') as w:
    w.setnchannels(2)
    w.setsampwidth(2)
    w.setframerate(RATE)
    i16 = np.empty(len(iq) * 2, dtype='<i2')
    i16[0::2] = np.clip(iq.real, -1, 1) * 30000
    i16[1::2] = np.clip(iq.imag, -1, 1) * 30000
    w.writeframes(i16.tobytes())
subprocess.run(['chown', 'kali:kali', p], capture_output=True)

s0 = state().get('signals') or {}
check('the reader is idle and has a place for FLEX, two-tone and the alerts',
      s0.get('running') is False and all(k in s0 for k in ('flex', 'twotone', 'alerts')), sorted(s0))

r = post({'a': 'rec_signals', 'name': name})
check('the recording can be read', r.get('ok') is True, (r.get('msg') or '')[:70])
s = {}
for _ in range(180):
    s = state().get('signals') or {}
    if s and not s.get('running') and (s.get('summary') or s.get('err')):
        break
    time.sleep(1)
check('...and it finishes', not s.get('running'), s.get('err') or 'still running')
check('...with no error', not s.get('err'), s.get('err'))
tt = s.get('twotone') or []
check('...finding the two-tone page', any(t['kind'] == 'pair' for t in tt),
      [t.get('words') for t in tt])
pair = next((t for t in tt if t['kind'] == 'pair'), None)
if pair:
    check('...with both tones measured to better than 1%%',
          abs(pair['a_hz'] - A_HZ) / A_HZ < 0.01 and abs(pair['b_hz'] - B_HZ) / B_HZ < 0.01,
          (pair['a_hz'], pair['b_hz']))
    check('...and the right durations',
          abs(pair['a_secs'] - 1.0) < 0.2 and abs(pair['b_secs'] - 3.0) < 0.2,
          (pair['a_secs'], pair['b_secs']))
    check('...and a line that names no pager', 'pager' not in (pair.get('words') or '').lower(),
          pair.get('words'))
check('...and the all-call long tone', any(t['kind'] == 'long' for t in tt),
      [t.get('kind') for t in tt])
check('the summary counts the pages', 'two-tone page' in (s.get('summary') or ''), s.get('summary'))
check('the FLEX pass ran without upsetting anything', isinstance(s.get('flex'), list))
check('the MDC pass still ran', isinstance(s.get('mdc'), list) and not s.get('mdc_err'),
      s.get('mdc_err'))
check('the POCSAG and tone halves still ran',
      isinstance(s.get('pagers'), list) and isinstance(s.get('tones'), list))

with sync_playwright() as pw:
    br = pw.chromium.launch()
    pg = br.new_page(viewport={'width': 1280, 'height': 480})
    pg.goto('http://127.0.0.1:8090/', wait_until='networkidle')
    pg.wait_for_timeout(1200)
    body = pg.evaluate("() => { st = st || {}; return sigBody(); }")
    check('the screen lists the two-tone pages', 'TWO-TONE PAGES' in body, body[-200:])
    check('...with the measured frequencies on it', ('%.1f' % A_HZ) in body or '1067' in body)
    check('...and says the mapping is the system\'s own programming',
          'own programming' in body and 'nothing here guesses it' in body)
    menu = pg.evaluate("""() => { const o=[]; const mb=window.menuBox;
      window.menuBox=(t,d,opts)=>{o.push({t:t,d:d,opts:(opts||[]).map(x=>x.t)});};
      sigPick(); window.menuBox=mb; return o[o.length-1] || {}; }""")
    note = pg.evaluate("() => IDX.filter(e => e[0] === 'readsig').map(e => e[6])[0]")
    check('the Index entry says FLEX decodes message text and stephenbuildsstuff chose it knowing that',
          'FLEX decodes message TEXT' in note and 'knowing that' in note, note[-90:])
    check('...and that two-tone is ours with no chart',
          'Two-tone is OURS' in note and 'no chart' in note)
    bar = pg.evaluate("() => IDX.filter(e => e[0] === 'no-pager').map(e => [e[1], e[3], e[6]])[0]")
    check('what is left in "not here" is the transmit side',
          bar[1] == 'no' and 'transmit' in bar[0].lower(), bar[:2])
    check('...and 2-Tone transmit is refused in as many words',
          'dispatch a fire department' in bar[2], bar[2][:80])
    br.close()

print('\n%s' % ('ALL PASS' if ok else 'SOMETHING FAILED'))
sys.exit(0 if ok else 1)
