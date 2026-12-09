# SPDX-License-Identifier: GPL-3.0-or-later
"""Selective call, DTMF and coaster pagers through the kit's own page server and screen.

The claim: multimon-ng, which we did not write, reads back the digits or the pager message we built - and it
runs ON THE KIT, so the check happens where the thing will be used.
"""
import os
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the checkout this test is in
import json, os, re, subprocess, sys, tempfile, wave
import numpy as np
from playwright.sync_api import sync_playwright
sys.path.insert(0, (REPO + '/share'))
import signalling as sg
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


b = json.loads(subprocess.run(['curl', '-s', '--noproxy', '127.0.0.1', 'http://127.0.0.1:8090/api/brands'],
                              capture_output=True, text=True).stdout)
fams = b.get('signalling') or []
check('the page server offers them', len(fams) == 11, len(fams))
check('...seven selcall families', len([f for f in fams if f['kind'] == 'selcall']) == 7,
      [f['key'] for f in fams if f['kind'] == 'selcall'])
check('...DTMF', any(f['key'] == 'DTMF' for f in fams))
check('...three POCSAG rates', [f['baud'] for f in fams if f['kind'] == 'pocsag'] == [512, 1200, 2400],
      [f.get('baud') for f in fams if f['kind'] == 'pocsag'])
check('...each saying how it was checked', all(len(f.get('checked') or '') > 25 for f in fams))
check('...and PZVEI is listed as not shipped, with the reason',
      'PZVEI' in (b.get('sig_note') or {}) and 'read back' in (b.get('sig_note') or {})['PZVEI'],
      (b.get('sig_note') or {}).get('PZVEI', '')[:60])
check('the kit says whether multimon-ng is here', b.get('multimon') is True, b.get('multimon'))

# ---------------------------------------------------------------- transmit, checked on the kit
r = post({'a': 'tx_check', 'kind': 'selcall', 'standard': 'ZVEI1', 'digits': '12345', 'mhz': 433.92})
x = (r.get('x') or {}).get('signal') or {}
check('a ZVEI1 call is built and read back on the kit', r.get('ok') is True and x.get('match') is True,
      (r.get('msg') or '')[:80])
r = post({'a': 'tx_check', 'kind': 'selcall', 'standard': 'CCIR', 'digits': '11223', 'mhz': 433.92})
x = (r.get('x') or {}).get('signal') or {}
check('a repeated digit goes out as the repeat tone and reads back that way',
      x.get('on_air') == '1E2E3' and x.get('read') == '1E2E3', (x.get('on_air'), x.get('read')))
check('...and the screen is told why', 'repeat tone' in ((r.get('x') or {}).get('words') or ''),
      (r.get('x') or {}).get('words'))
r = post({'a': 'tx_check', 'kind': 'dtmf', 'digits': '123A', 'mhz': 433.92})
check('DTMF reads back', ((r.get('x') or {}).get('signal') or {}).get('match') is True, (r.get('msg') or '')[:70])
r = post({'a': 'tx_check', 'kind': 'pocsag', 'address': 123456, 'baud': 1200, 'function': 3,
          'text': 'TABLE 12 READY', 'mhz': 433.92})
x = (r.get('x') or {}).get('signal') or {}
check('a coaster page is built as FSK, demodulated and read back whole',
      r.get('ok') is True and x.get('match') is True and x.get('from_iq') is True,
      (x.get('read'), (r.get('msg') or '')[:60]))
check('...with the address we asked for', x.get('address') == 123456, x.get('address'))
r = post({'a': 'tx_check', 'kind': 'pocsag', 'address': 4321, 'baud': 512, 'function': 0,
          'digits': '9115', 'mhz': 433.92})
check('a numeric page reads back too', ((r.get('x') or {}).get('signal') or {}).get('match') is True,
      ((r.get('x') or {}).get('signal') or {}).get('read'))

# ---------------------------------------------------------------- the refusals
for obj, want in (({'kind': 'selcall', 'standard': 'PZVEI', 'digits': '123', 'mhz': 433.92}, 'not built'),
                  ({'kind': 'selcall', 'standard': 'ZVEI1', 'digits': '12G', 'mhz': 433.92}, 'no tone for'),
                  ({'kind': 'pocsag', 'address': 9999999, 'mhz': 433.92}, '0 to 2097151'),
                  ({'kind': 'pocsag', 'address': 1, 'baud': 999, 'mhz': 433.92}, '512'),
                  ({'kind': 'selcall', 'standard': 'ZVEI1', 'digits': '1', 'mhz': 467.75}, 'not a band')):
    o = dict(obj); o['a'] = 'tx_check'
    r = post(o)
    check('refused: %-16s' % want, r.get('ok') is False and want in (r.get('msg') or ''), (r.get('msg') or '')[:70])

# ---------------------------------------------------------------- receive: a recording with a page in it
RATE = 250000
recdir = os.path.expanduser('~kali/Recordings/Radio')
os.makedirs(recdir, exist_ok=True)
name = 'baseband_467750000Hz_20261201-120000.wav'
p = os.path.join(recdir, name)
z = np.zeros(RATE // 10, dtype=np.complex64)
pg = sg.pocsag_iq(sg.pocsag_bits(777, 3, text='COASTER 7'), baud=1200, rate=RATE).astype(np.complex64)
tn = sg.tone_iq('ZVEI1', '54321', rate=RATE).astype(np.complex64)
whole = np.concatenate([z, pg, z, tn, z])
with wave.open(p, 'wb') as w:
    w.setnchannels(2); w.setsampwidth(2); w.setframerate(RATE)
    i = np.empty(len(whole) * 2, dtype='<i2')
    i[0::2] = np.clip(whole.real, -1, 1) * 32000
    i[1::2] = np.clip(whole.imag, -1, 1) * 32000
    w.writeframes(i.tobytes())
subprocess.run(['chown', 'kali:kali', p], capture_output=True)
r = post({'a': 'rec_signals', 'name': name})
check('a recording can be read for pagers', r.get('ok') is True, (r.get('msg') or '')[:70])
state = {}
for _ in range(60):
    state = json.loads(subprocess.run(['curl', '-s', '--noproxy', '127.0.0.1',
                                       'http://127.0.0.1:8090/api/state'],
                                      capture_output=True, text=True).stdout).get('signals') or {}
    if state and not state.get('running') and (state.get('summary') or state.get('err')):
        break
    subprocess.run(['sleep', '1'])
check('...and it finishes', not state.get('running'), state.get('err') or 'still running')
check('...with the pager message in it', any(pp['address'] == 777 and 'COASTER 7' in pp['message']
                                             for pp in (state.get('pagers') or [])), state.get('pagers'))
check('...and the tone sequence, naming every family that fits',
      any(t['digits'] == '54321' and len(t['standards']) > 1 for t in (state.get('tones') or [])),
      [(t['digits'], t['standards']) for t in (state.get('tones') or [])][:3])
check('...and says so in a line', '467' not in (state.get('summary') or '')
      and 'pager message' in (state.get('summary') or ''), state.get('summary'))

# ---------------------------------------------------------------- the screen
with sync_playwright() as pw:
    br = pw.chromium.launch()
    pg2 = br.new_page(viewport={'width': 1280, 'height': 480})
    pg2.goto('http://127.0.0.1:8090/', wait_until='networkidle')
    pg2.wait_for_timeout(900)
    seen = pg2.evaluate("""() => { const o=[]; const mb=window.menuBox;
      window.menuBox=(t,d,opts)=>{o.push({t:t,d:d,opts:(opts||[]).map(x=>x.t)});};
      txMenu(); window.menuBox=mb; return o[o.length-1]; }""")
    check('the Transmit menu offers it', any('one pager' in t for t in seen.get('opts') or []), seen.get('opts'))
    got = pg2.evaluate("""async () => { const o=[]; const mb=window.menuBox;
      window.menuBox=(t,d,opts)=>{o.push({t:t,d:d,opts:(opts||[]).map(x=>x.t)});};
      await sigMenu(); window.menuBox=mb; return o[o.length-1]; }""")
    check('its own screen opens', 'one pager' in (got.get('t') or ''), got.get('t'))
    # job 408: MDC-1200 used to be named here as deliberately absent. It ships now, reverse engineered, so
    # what this asserts is that the screen says how it is checked DIFFERENTLY from the published standards.
    check('...saying how MDC-1200 is checked, which is not through multimon',
          'MDC-1200' in (got.get('d') or '') and 'checks itself through the signal' in (got.get('d') or ''),
          (got.get('d') or '')[-90:])
    check('...and that multimon-ng is here', 'multimon-ng is on this kit' in (got.get('d') or ''),
          (got.get('d') or '')[:90])
    check('...offering selcall, DTMF, a coaster page, MDC-1200 and the recording reader',
          len(got.get('opts') or []) == 5 and any('Selective call (7' in t for t in got['opts'])
          and any('coaster' in t for t in got['opts']) and any('MDC-1200' in t for t in got['opts'])
          and any('recording' in t for t in got['opts']),
          got.get('opts'))
    idx = pg2.evaluate("() => IDX.filter(e => ['tx-selcall','tx-pocsag','readsig','later-mdc','later-call']"
                       ".includes(e[0])).map(e => [e[0], e[3]])")
    check('the Index has all three under their own groups, and neither old entry',
          sorted(idx) == [['readsig', 'inside'], ['tx-pocsag', 'tx'], ['tx-selcall', 'tx']], idx)
    hits = pg2.evaluate("""() => ['mdc-1200','zvei','pocsag','coaster','dtmf','selcall'].map(
        q => IDX.filter(e => (e[1]+' '+e[2]).toLowerCase().includes(q)).map(e => e[0]))""")
    check('...and the names someone would type find them', all(h for h in hits), hits)
    br.close()

print('ALL PASS' if ok else 'SOME FAILED')
sys.exit(0 if ok else 1)
