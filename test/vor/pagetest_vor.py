# SPDX-License-Identifier: GPL-3.0-or-later
"""VOR on Listen, end to end: the kit works out a bearing from sound played to it as the receiver would."""
import os
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the checkout this test is in
import json, socket, sys, time, urllib.request
import numpy as np
from playwright.sync_api import sync_playwright
sys.path.insert(0, (REPO + '/share'))
import vorrx

ok = True
def check(n, c, i=''):
    global ok; ok = ok and bool(c)
    print(('PASS ' if c else 'FAIL ') + n + (' | ' + str(i) if i != '' else ''))

H = {'Host': '127.0.0.1:8090'}
PORT, RATE = 38090, 48000

def play(pcm, pace=0.002):
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    for i in range(0, len(pcm), 1472):
        s.sendto(pcm[i:i + 1472], ('127.0.0.1', PORT))
        time.sleep(pace)
    s.close()

def pcm(radial, secs=3.0, **kw):
    return (vorrx.synth(radial, secs=secs, **kw) * 32000).astype('<i2').tobytes()

def state():
    return json.loads(urllib.request.urlopen(urllib.request.Request('http://127.0.0.1:8090/api/state', headers=H),
                                             timeout=15).read(900000).decode('utf-8', 'replace'))

def err(got, want):
    return abs((got - want + 180) % 360 - 180)

with sync_playwright() as pw:
    br = pw.chromium.launch()
    pg = br.new_page(viewport={'width': 854, 'height': 480})
    errs = []; pg.on('pageerror', lambda e: errs.append(str(e)))
    pg.goto('http://127.0.0.1:8090/'); pg.wait_for_timeout(1800)
    pg.evaluate("() => show('listen')"); pg.wait_for_timeout(400)
    pg.evaluate("async () => await act({a: 'vor_off'})"); pg.wait_for_timeout(1200)

    check('Listen has a VOR row', pg.query_selector('#rr-vor') is not None)
    check('...off to begin with', pg.inner_text('#rv-vor') == 'off', pg.inner_text('#rv-vor'))
    check('...and the pane is hidden', pg.evaluate("() => getComputedStyle($('#ld-vor')).display") == 'none')
    pg.evaluate("() => { const e = $('#rr-vor'); focusEl(e); activate(e); }"); pg.wait_for_timeout(400)
    d = pg.inner_text('#md2')
    check('A on it explains what it needs', '108' in d and 'AM' in d and '9960' in d, d.replace('\n', ' ')[:140])
    check('...and says it is receive only', 'Receive only' in d, d[-40:])
    pg.keyboard.press('Escape'); pg.wait_for_timeout(300)

    r = pg.evaluate("async () => await act({a: 'vor_on'})")
    check('with the receiver off it refuses', r.get('ok') is False and 'receiver' in (r.get('msg') or ''), r.get('msg'))
    pg.evaluate("() => { const e = $('#rx-start'); focusEl(e); activate(e); }")
    up = False
    for _ in range(50):
        pg.wait_for_timeout(500)
        if pg.evaluate("() => listenOn()"):
            up = True
            break
    check('the receiver starts', up)
    r = pg.evaluate("async () => await act({a: 'vor_on'})")
    check('VOR starts with the receiver running', r.get('ok') is True, r.get('msg'))

    play(pcm(137.0, secs=3.0, ident='DAL', wpm=14))
    time.sleep(1.0)
    v = state().get('vor') or {}
    check('the kit worked out the radial', v.get('radial') is not None and err(v['radial'], 137.0) < 1.5,
          v.get('radial'))
    check('...and the reciprocal', v.get('to') is not None and err(v['to'], 317.0) < 1.5, v.get('to'))
    check('...over several readings, with a spread', v.get('readings', 0) >= 2 and v.get('spread') is not None,
          (v.get('readings'), v.get('spread')))

    pg.wait_for_timeout(1800)                   # the ident's last letter lands when the sound stops (1.5 s)
    check('...and it read the station callsign off the same sound',
          'DAL' in ((state().get('vor') or {}).get('ident') or ''), repr((state().get('vor') or {}).get('ident')))
    check('the row shows the radial', '°' in pg.inner_text('#rv-vor'), pg.inner_text('#rv-vor'))
    pane = pg.inner_text('#ld-vor')
    import re as _re
    nums = [float(x) for x in _re.findall(r'(\d+\.\d)\u00b0', pane)]
    check('the pane shows the radial and the reciprocal',
          'radial' in pane and len(nums) >= 2 and err(nums[0], 137.0) < 1.5 and err(nums[1], 317.0) < 1.5, nums[:3])
    check('...the ident', 'DAL' in pane, pane.replace('\n', ' | ')[:120])
    check('...and warns that the receiver is not in AM', 'not in AM' in pane or 'widen' in pane,
          pane.replace('\n', ' | ')[-90:])

    # a narrow filter: the subcarrier is gone, so it must say so rather than show a bearing
    play(pcm(137.0, secs=2.0, sub_depth=0.0))
    time.sleep(1.2)
    v2 = state().get('vor') or {}
    check('with the subcarrier cut it says to widen the filter', 'widen' in (v2.get('err') or ''), v2.get('err'))
    check('...and keeps the last bearing rather than blanking it', v2.get('radial') is not None, v2.get('radial'))

    # a different radial is followed
    play(pcm(42.0, secs=3.0))
    time.sleep(1.0)
    v3 = state().get('vor') or {}
    check('a new radial is followed', err(v3['radial'], 42.0) < 1.5, v3.get('radial'))

    r = pg.evaluate("async () => await act({a: 'vor_off'})"); pg.wait_for_timeout(1500)
    check('it turns off', r.get('ok') is True and (state().get('vor') or {}).get('on') is False)
    check('...and the pane is hidden again', pg.evaluate("() => getComputedStyle($('#ld-vor')).display") == 'none')
    check('no page errors', not errs, errs[:2])
    pg.evaluate("() => act({a: 'quiet'})"); pg.wait_for_timeout(1500)
    br.close()
print('ALL PASS' if ok else 'SOME FAILED')
sys.exit(0 if ok else 1)
