# SPDX-License-Identifier: GPL-3.0-or-later
"""Time Sink and gfxEQ: the sound as a shape. The test plays the receiver's part, sending the same UDP sound."""
import os
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the checkout this test is in
import json, socket, sys, time, urllib.request
import numpy as np
from playwright.sync_api import sync_playwright
ok = True
def check(n, c, i=''):
    global ok; ok = ok and bool(c)
    print(('PASS ' if c else 'FAIL ') + n + (' | ' + str(i) if i != '' else ''))

H = {'Host': '127.0.0.1:8090'}
PORT, RATE = 38090, 48000

def tone_pcm(secs, hz, amp=0.4):
    t = np.arange(int(RATE * secs)) / float(RATE)
    return ((np.sin(2 * np.pi * hz * t) * amp) * 32000).astype('<i2').tobytes()

def play(pcm):
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    for i in range(0, len(pcm), 1472):
        s.sendto(pcm[i:i + 1472], ('127.0.0.1', PORT))
        time.sleep(0.002)
    s.close()

def get(path):
    return json.loads(urllib.request.urlopen(urllib.request.Request('http://127.0.0.1:8090' + path, headers=H),
                                             timeout=15).read(900000).decode('utf-8', 'replace'))

with sync_playwright() as pw:
    br = pw.chromium.launch()
    pg = br.new_page(viewport={'width': 854, 'height': 480})
    errs = []; pg.on('pageerror', lambda e: errs.append(str(e)))
    pg.goto('http://127.0.0.1:8090/'); pg.wait_for_timeout(1800)
    pg.evaluate("() => show('listen')"); pg.wait_for_timeout(400)
    pg.evaluate("async () => await act({a: 'scope_off'})"); pg.wait_for_timeout(1200)

    check('Listen has a Sound shape row', pg.query_selector('#rr-scope') is not None)
    check('...off to begin with', pg.inner_text('#rv-scope') == 'off', pg.inner_text('#rv-scope'))
    check('...and the pane is hidden', pg.evaluate("() => getComputedStyle($('#ld-scope')).display") == 'none')
    r = pg.evaluate("async () => await act({a: 'scope_on'})")
    check('with the receiver off it refuses', r.get('ok') is False and 'receiver' in (r.get('msg') or ''), r.get('msg'))

    pg.evaluate("() => { const e = $('#rx-start'); focusEl(e); activate(e); }")
    up = False
    for _ in range(50):
        pg.wait_for_timeout(500)
        if pg.evaluate("() => listenOn()"):
            up = True
            break
    check('the receiver starts', up)
    r = pg.evaluate("async () => await act({a: 'scope_on'})")
    check('it starts with the receiver running', r.get('ok') is True, r.get('msg'))
    pg.wait_for_timeout(1500)
    check('the state says it is on', (get('/api/state').get('scope') or {}).get('on') is True,
          get('/api/state').get('scope'))
    check('...and the heavy arrays are NOT in the state', 'env' not in (get('/api/state').get('scope') or {}))

    play(tone_pcm(1.2, 1000.0))
    time.sleep(0.6)
    d = get('/api/scope')
    check('the envelope fills up', len(d.get('env') or []) > 50, len(d.get('env') or []))
    check('...reading near the level that was played', max(d['env']) > -20, max(d['env']))
    bars = [b for b in (d.get('bars') or []) if b is not None]
    check('the bars are measured', len(bars) >= 20, len(bars))
    lo = d['lo']; hi = d['hi']; n = d['bands']
    import math
    edges = [math.exp(math.log(lo) + (math.log(hi) - math.log(lo)) * i / n) for i in range(n + 1)]
    want = max(i for i in range(n) if edges[i] <= 1000.0)
    top = max(range(n), key=lambda i: d['bars'][i] if d['bars'][i] is not None else -999)
    check('...and the loudest bar is the band the tone was in', abs(top - want) <= 1, (top, want))

    play(tone_pcm(0.8, 300.0))
    time.sleep(0.6)
    d2 = get('/api/scope')
    top2 = max(range(n), key=lambda i: d2['bars'][i] if d2['bars'][i] is not None else -999)
    check('a lower tone moves the loudest bar left', top2 < top, (top2, top))
    check('the peak is held', d2.get('peak') is not None and d2['peak'] >= max(d2['env']) - 0.1, (d2.get('peak'), max(d2['env'])))

    pg.wait_for_timeout(1200)
    check('the row says which view is showing', pg.inner_text('#rv-scope') in ('trace', 'bars', 'both'),
          pg.inner_text('#rv-scope'))
    check('the canvas has been drawn on', pg.evaluate("""() => { const c = $('#sc-cv'); if (!c || !c.width) return false;
      const g = c.getContext('2d'); const d = g.getImageData(0, 0, c.width, c.height).data;
      for (let i = 3; i < d.length; i += 4) if (d[i] > 0) return true; return false; }"""))
    lab = pg.inner_text('#sc-lab')
    check('...and labelled with how much sound and the level', 's of sound' in lab and 'dB' in lab, repr(lab))

    pg.evaluate("() => { scView = 'bars'; scRender(); }"); pg.wait_for_timeout(600)
    check('switching to bars relabels it', 'Hz to' in pg.inner_text('#sc-lab'), repr(pg.inner_text('#sc-lab')))
    pg.evaluate("() => { scView = 'both'; scRender(); }"); pg.wait_for_timeout(600)
    check('both at once draws too', pg.evaluate("""() => { const c = $('#sc-cv'); const g = c.getContext('2d');
      const d = g.getImageData(0, 0, c.width, c.height).data; let n = 0;
      for (let i = 3; i < d.length; i += 4) if (d[i] > 0) n++; return n > 100; }"""))

    pg.evaluate("() => { const e = $('#rr-scope'); focusEl(e); activate(e); }"); pg.wait_for_timeout(400)
    m = pg.inner_text('#md2') + ' | ' + pg.inner_text('#mch')
    check('the menu offers the three views and says nothing is recorded',
          'Level over time' in m and 'bars' in m and 'Both at once' in m and 'Nothing is recorded' in m,
          m.replace('\n', ' / ')[:150])
    pg.keyboard.press('Escape'); pg.wait_for_timeout(300)

    # Morse and the shape pane at the same time: one tap, two consumers
    pg.evaluate("async () => await act({a: 'cw_on', tone: 700})"); pg.wait_for_timeout(600)
    import importlib
    sys.path.insert(0, (REPO + '/share'))
    import txlib
    keying = txlib.morse_keying('OK', 20)
    n2 = int(RATE * (0.2 + sum(s for _, s in keying) + 0.3))
    out = np.zeros(n2); t = np.arange(n2) / float(RATE); i = int(RATE * 0.2)
    for on, secs in keying:
        k = int(round(secs * RATE))
        if on:
            out[i:i + k] = 1.0
        i += k
    play(((out * np.sin(2 * np.pi * 700 * t) * 0.5) * 32000).astype('<i2').tobytes())
    time.sleep(2.4)
    cw = get('/api/state').get('cw') or {}
    d3 = get('/api/scope')
    check('Morse and the shape pane run together', 'OK' in (cw.get('text') or '') and len(d3.get('env') or []) > 20,
          (repr(cw.get('text')), len(d3.get('env') or [])))
    pg.evaluate("async () => await act({a: 'cw_off'})"); pg.wait_for_timeout(600)

    r = pg.evaluate("async () => await act({a: 'scope_off'})"); pg.wait_for_timeout(1500)
    check('it turns off', r.get('ok') is True and (get('/api/state').get('scope') or {}).get('on') is False)
    check('...the pane is hidden again', pg.evaluate("() => getComputedStyle($('#ld-scope')).display") == 'none')
    check('...and the polling stopped', pg.evaluate("() => scTimer") is None, pg.evaluate("() => scTimer"))
    check('no page errors', not errs, errs[:2])
    pg.evaluate("() => act({a: 'quiet'})"); pg.wait_for_timeout(1500)
    br.close()
print('ALL PASS' if ok else 'SOME FAILED')
sys.exit(0 if ok else 1)
