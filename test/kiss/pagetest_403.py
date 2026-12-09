# SPDX-License-Identifier: GPL-3.0-or-later
"""SSTV and the KISS endpoint through the kit's own page server and screen."""
import json, re, subprocess, sys, time
from playwright.sync_api import sync_playwright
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


# ---------------------------------------------------------------- SSTV
b = json.loads(subprocess.run(['curl', '-s', '--noproxy', '127.0.0.1', 'http://127.0.0.1:8090/api/brands'],
                              capture_output=True, text=True).stdout)
modes = b.get('modes') or []
check('SSTV is offered with the other framed modes',
      [m['key'] for m in modes] == ['aprs', 'rtty', 'paint', 'voice', 'sstv'], [m['key'] for m in modes])
sstv = next((m for m in modes if m['key'] == 'sstv'), {})
check('...with its five sub-modes, their sizes and how long each takes',
      [s['key'] for s in sstv.get('submodes') or []] == ['martin1', 'martin2', 'scottie1', 'scottie2',
                                                         'scottiedx'],
      [(s['key'], s['size'], s['secs']) for s in sstv.get('submodes') or []])
check('...and it says it was checked twice', 'pysstv' in (sstv.get('checked') or '')
      and 'our own measurement' in (sstv.get('checked') or ''), (sstv.get('checked') or '')[:70])
r = post({'a': 'tx_check', 'kind': 'sstv', 'sstv': 'martin2', 'text': 'DIGI', 'mhz': 14.230})
x = (r.get('x') or {}).get('sstv') or {}
check('an SSTV frame is built and the picture read back on the kit',
      r.get('ok') is True and x.get('match') is True, (r.get('msg') or '')[:90])
check('...every pixel of the eight lines it reads here', x.get('right') == x.get('pixels')
      and x.get('lines') == 8, (x.get('right'), x.get('pixels'), x.get('lines')))
r = post({'a': 'tx_check', 'kind': 'sstv', 'sstv': 'nope', 'mhz': 14.230})
check('a mode that does not exist is refused', r.get('ok') is False and 'modes are' in (r.get('msg') or ''),
      (r.get('msg') or '')[:60])
r = post({'a': 'tx_check', 'kind': 'sstv', 'sstv': 'martin2', 'mhz': 156.8})
check('...and the band guard still has the last word', r.get('ok') is False
      and 'not a band' in (r.get('msg') or ''), (r.get('msg') or '')[:60])

# ---------------------------------------------------------------- the KISS endpoint
k = state().get('kiss') or {}
check('the kit reports the KISS endpoint, closed, on the loopback',
      k.get('running') is False and k.get('host') == '127.0.0.1' and k.get('port') == 8001, k)
check('...and whether kissutil is here to check it with', k.get('kissutil') is True, k.get('kissutil'))
r = post({'a': 'kiss_off'})
check('closing one that is not open says so', r.get('ok') is False, (r.get('msg') or '')[:50])
r = post({'a': 'kiss_on', 'port': 8096})
check('it opens', r.get('ok') is True, (r.get('msg') or '')[:60])
time.sleep(0.5)
k = state().get('kiss') or {}
check('...and says so', k.get('running') is True and k.get('port') == 8096, k.get('port'))
r = post({'a': 'kiss_on', 'port': 8096})
check('...and will not open twice', r.get('ok') is False and 'already open' in (r.get('msg') or ''),
      (r.get('msg') or '')[:50])
r = post({'a': 'kiss_push', 'line': 'W5XYZ-1>APZDGI,WIDE2-1:nobody there'})
check('pushing with nothing connected says nothing is connected',
      r.get('ok') is True and 'nothing is connected' in (r.get('msg') or ''), (r.get('msg') or '')[:60])
r = post({'a': 'kiss_push', 'line': 'not a monitor line'})
check('a line that is not a monitor line is refused', r.get('ok') is False
      and 'monitor line' in (r.get('msg') or ''), (r.get('msg') or '')[:60])
# a client of our own, through the endpoint the hub opened
import socket
sys.path.insert(0, '/usr/local/share/digi-radio')
import kisstnc as kt
c = socket.create_connection(('127.0.0.1', 8096), timeout=5)
c.sendall(kt.wrap(kt.from_tnc2('N0CALL-7>APZDGI,WIDE1-1:through the hub')))
for _ in range(50):
    k = state().get('kiss') or {}
    if k.get('heard'):
        break
    time.sleep(0.1)
check('a frame sent to it is read as AX.25 and shown',
      (k.get('heard') or [{}])[0].get('read') == 'N0CALL-7>APZDGI,WIDE1-1:through the hub',
      (k.get('heard') or [{}])[0])
check('...and counted', (k.get('counts') or {}).get('in') == 1, k.get('counts'))
r = post({'a': 'kiss_push', 'line': 'W5XYZ-1>APZDGI:from the hub'})
check('a frame can be pushed to it', r.get('ok') is True and 'handed it to 1' in (r.get('msg') or ''),
      (r.get('msg') or '')[:50])
got = b''
c.settimeout(3)
try:
    got = c.recv(4096)
except socket.timeout:
    pass
frames, _ = kt.unwrap(got)
check('...and the program gets it', frames and kt.tnc2(frames[0][2]) == 'W5XYZ-1>APZDGI:from the hub',
      [kt.tnc2(f[2]) for f in frames] if frames else got[:40])
c.close()
r = post({'a': 'kiss_check', 'port': 8095})
x = (r.get('x') or {}).get('kiss') or {}
check('the hub can check the endpoint against kissutil, both directions',
      r.get('ok') is True and x.get('in_match') is True and x.get('out_match') is True,
      (r.get('x') or {}).get('words'))
r = post({'a': 'kiss_off'})
check('it closes', r.get('ok') is True, (r.get('msg') or '')[:40])

# ---------------------------------------------------------------- the screen
with sync_playwright() as pw:
    br = pw.chromium.launch()
    pg = br.new_page(viewport={'width': 1280, 'height': 480})
    pg.goto('http://127.0.0.1:8090/', wait_until='networkidle')
    pg.wait_for_timeout(1200)
    seen = pg.evaluate("""() => { const o=[]; const mb=window.menuBox;
      window.menuBox=(t,d,opts)=>{o.push({t:t,d:d,opts:(opts||[]).map(x=>x.t)});};
      txMenu(); window.menuBox=mb; return o[o.length-1]; }""")
    check('the Transmit menu offers the KISS endpoint',
          any('KISS TNC' in t for t in seen.get('opts') or []), seen.get('opts'))
    kb = pg.evaluate("""() => { const o=[]; const mb=window.menuBox;
      window.menuBox=(t,d,opts)=>{o.push({t:t,d:d,opts:(opts||[]).map(x=>x.t)});};
      kissMenu(); window.menuBox=mb; return o[o.length-1]; }""")
    # the port shown is the one it was last opened on (8096 above), which is the honest thing to show
    check('its screen opens, closed, saying where it listens',
          '127.0.0.1:' in (kb.get('d') or '') and 'Closed' in (kb.get('d') or ''),
          (kb.get('d') or '')[:120])
    check('...and that nothing is transmitted', 'Nothing is transmitted' in (kb.get('d') or ''))
    check('...and how it was checked', 'kissutil' in (kb.get('d') or ''))
    sm = pg.evaluate("""async () => { const o=[]; const mb=window.menuBox;
      window.menuBox=(t,d,opts)=>{o.push({t:t,d:d,opts:(opts||[]).map(x=>x.t)});};
      await modeMenu(); const first=o[o.length-1]; modeOpen('sstv');
      window.menuBox=mb; return {menu:first, sstv:o[o.length-1]}; }""")
    check('the framed-mode menu lists SSTV',
          any('Slow-scan' in t for t in sm['menu']['opts'] or []), sm['menu']['opts'])
    check('...and its own screen offers the five modes with their times',
          len(sm['sstv']['opts']) == 5 and any('Martin M1' in t and '115 s' in t
                                               for t in sm['sstv']['opts']), sm['sstv']['opts'])
    idx = pg.evaluate("() => IDX.filter(e => ['tx-sstv','tx-kiss','no-entry','later-sstv','later-kiss',"
                      "'later-entry'].includes(e[0])).map(e => [e[0], e[3]])")
    check('the Index has SSTV and KISS under Transmit, the door residue under not-here, and none of the '
          'old entries', sorted(idx) == [['no-entry', 'no'], ['tx-kiss', 'tx'], ['tx-sstv', 'tx']], idx)
    hits = pg.evaluate("""() => ['sstv','martin','scottie','kiss','tnc','xastir'].map(
        q => IDX.filter(e => (e[1]+' '+e[2]).toLowerCase().includes(q)).map(e => e[0]))""")
    check('...and the names someone would type find them', all(h for h in hits), hits)
    br.close()

print('ALL PASS' if ok else 'SOME FAILED')
sys.exit(0 if ok else 1)
