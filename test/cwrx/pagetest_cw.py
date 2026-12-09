# SPDX-License-Identifier: GPL-3.0-or-later
"""Morse RX end to end: the kit's sound tap, the decoder, the state, and the Listen row and pane.

The made-up kit's receiver does not really stream sound, so this test plays the part of the receiver: it sends
the same UDP packets (48 kHz, 16-bit mono) the real one sends, and checks what comes back out of the kit.
"""
import os
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the checkout this test is in
import json, socket, subprocess, sys, time, urllib.request
import numpy as np
from playwright.sync_api import sync_playwright
sys.path.insert(0, (REPO + '/share'))
import txlib

ok = True
def check(n, c, i=''):
    global ok; ok = ok and bool(c)
    print(('PASS ' if c else 'FAIL ') + n + (' | ' + str(i) if i != '' else ''))

H = {'Host': '127.0.0.1:8090'}
PORT = 38090
RATE = 48000

def morse_pcm(text, wpm=20, tone=700.0):
    keying = txlib.morse_keying(text, wpm)
    n = int(RATE * (0.2 + sum(s for _, s in keying) + 0.3))
    out = np.zeros(n); t = np.arange(n) / float(RATE); i = int(RATE * 0.2)
    for on, secs in keying:
        k = int(round(secs * RATE))
        if on:
            out[i:i + k] = 1.0
        i += k
    return ((out * np.sin(2 * np.pi * tone * t) * 0.5) * 32000).astype('<i2').tobytes()

def play(pcm, pace=True):
    """Send it as the receiver would: 1472-byte packets, at about real speed."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    per = 1472 / 4.0 / RATE                     # 736 samples a packet
    for i in range(0, len(pcm), 1472):
        s.sendto(pcm[i:i + 1472], ('127.0.0.1', PORT))
        if pace:
            time.sleep(per * 0.25)              # faster than real time, but still paced
    s.close()

def state():
    return json.loads(urllib.request.urlopen(urllib.request.Request('http://127.0.0.1:8090/api/state', headers=H),
                                             timeout=15).read(900000).decode('utf-8', 'replace'))

with sync_playwright() as pw:
    br = pw.chromium.launch()
    pg = br.new_page(viewport={'width': 854, 'height': 480})
    errs = []; pg.on('pageerror', lambda e: errs.append(str(e)))
    pg.goto('http://127.0.0.1:8090/'); pg.wait_for_timeout(1800)
    pg.evaluate("() => show('listen')"); pg.wait_for_timeout(500)

    # an earlier run may have left the hub decoding (it is one long-lived process): start from off
    pg.evaluate("async () => await act({a: 'cw_off'})"); pg.wait_for_timeout(1500)

    check('Listen has a Morse row', pg.query_selector('#rr-cw') is not None)
    check('...off to begin with', pg.inner_text('#rv-cw') == 'off', pg.inner_text('#rv-cw'))
    check('...and the pane is hidden', pg.evaluate("() => getComputedStyle($('#ld-cw')).display") == 'none')

    r = pg.evaluate("async () => await act({a: 'cw_on'})")
    check('with the receiver off it refuses, and says why', r.get('ok') is False and 'receiver' in (r.get('msg') or ''),
          r.get('msg'))

    pg.evaluate("() => { const e = $('#rx-start'); focusEl(e); activate(e); }")
    up = False
    for _ in range(50):
        pg.wait_for_timeout(500)
        if pg.evaluate("() => listenOn()"):
            up = True
            break
    check('the receiver starts', up)

    r = pg.evaluate("async () => await act({a: 'cw_on'})")
    check('Morse starts with the receiver running', r.get('ok') is True, r.get('msg'))
    time.sleep(1.0)
    c = state().get('cw') or {}
    check('...the state says it is on', c.get('on') is True, c)
    check('...finding the note itself', c.get('fixed') is False, c.get('fixed'))
    check('...and reports no sound yet', c.get('stream') is False, c.get('stream'))

    play(morse_pcm('CQ DE W5TEST K', 20))
    time.sleep(2.4)                             # the last character is held until the sound stops (1.5 s)
    c = state().get('cw') or {}
    check('the kit decoded what was played to it', 'CQ DE W5TEST K' in (c.get('text') or ''), repr(c.get('text')))
    check('...and read the speed', c.get('wpm') and 17 <= c['wpm'] <= 23, c.get('wpm'))
    check('...and the note', c.get('tone') and 680 <= c['tone'] <= 720, c.get('tone'))

    pg.wait_for_timeout(1500)
    check('the row on Listen shows the speed', 'wpm' in pg.inner_text('#rv-cw'), pg.inner_text('#rv-cw'))
    pane = pg.inner_text('#ld-cw')
    check('the pane shows the text', 'CQ DE W5TEST K' in pane, repr(pane[:80]))
    check('...with the note and the speed', 'Hz' in pane and 'wpm' in pane, repr(pane[:60]))

    r = pg.evaluate("async () => await act({a: 'cw_clear'})")
    time.sleep(0.8)
    check('clearing empties the text', (state().get('cw') or {}).get('text') == '', (state().get('cw') or {}).get('text'))

    # the operator fixes the note: nothing is lost at the start of a transmission
    r = pg.evaluate("async () => await act({a: 'cw_on', tone: 600})")
    check('the note can be fixed', r.get('ok') is True and (state().get('cw') or {}).get('fixed') is True, r.get('msg'))
    play(morse_pcm('SOS', 18, tone=600.0))
    time.sleep(2.4)
    check('...and it decodes from the first letter', 'SOS' in ((state().get('cw') or {}).get('text') or ''),
          repr((state().get('cw') or {}).get('text')))

    r = pg.evaluate("async () => await act({a: 'cw_on', tone: 50})")
    check('a note outside the CW range is refused', r.get('ok') is False, r.get('msg'))
    r = pg.evaluate("async () => await act({a: 'cw_on', tone: 'bananas'})")
    check('...and so is a note that is not a number', r.get('ok') is False, r.get('msg'))

    # a browser listening and Morse decoding at the same time: one tap, two consumers
    pg.evaluate("""() => { window.__a = new Audio('/api/audio'); window.__a.play().catch(() => {}); }""")
    time.sleep(2.0)
    play(morse_pcm('TEST', 20, tone=600.0))
    time.sleep(2.4)
    c = state().get('cw') or {}
    check('with a browser listening too, Morse still decodes', 'TEST' in (c.get('text') or ''), repr(c.get('text')))
    pg.evaluate("() => { try { window.__a.pause(); window.__a.src = ''; } catch (e) {} }")
    time.sleep(1.5)

    r = pg.evaluate("async () => await act({a: 'cw_off'})")
    time.sleep(0.8)
    c = state().get('cw') or {}
    check('it turns off', r.get('ok') is True and c.get('on') is False, c)
    pg.wait_for_timeout(1500)
    check('...the row reads off', pg.inner_text('#rv-cw') == 'off', pg.inner_text('#rv-cw'))
    check('...and the pane is hidden again',
          pg.evaluate("() => getComputedStyle($('#ld-cw')).display") == 'none')
    check('no page errors', not errs, errs[:2])

    pg.evaluate("() => act({a: 'quiet'})"); pg.wait_for_timeout(1500)
    br.close()
print('ALL PASS' if ok else 'SOME FAILED')
sys.exit(0 if ok else 1)
