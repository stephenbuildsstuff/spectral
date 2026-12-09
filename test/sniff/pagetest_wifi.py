# SPDX-License-Identifier: GPL-3.0-or-later
"""The Wi-Fi screen's sniffers at the kit's size (847x424 at 1.5, then 853x480), driven with the keys only.
Made-up Wi-Fi (DIGI_SNIFF_FAKE in the test digi-sniff), real tcpdump on the test network, stub Kismet and Wireshark.
Run inside the test kit's network namespace: ip netns exec nkit python3 pagetest_wifi.py"""
import os
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the checkout this test is in
import json, os, subprocess, sys, time
from playwright.sync_api import sync_playwright
SHOT = (REPO + '/test/sniff/shots/')
CHECK = """() => {
  const out = [];
  for (const el of document.querySelectorAll('.view.on *')) {
    if (!el.offsetParent) continue;
    if (el.closest('#wf-items') || el.closest('#wf-detail') || el.closest('#wc-recent')) continue;   // these scroll or clip
    const r = el.getBoundingClientRect();
    if (r.width === 0 || r.height === 0) continue;
    if (r.bottom > innerHeight - 22 + 1 || r.right > innerWidth + 1) out.push((el.id || el.className || el.tagName) + ' ' + Math.round(r.right) + 'x' + Math.round(r.bottom));
  }
  return [...new Set(out)].slice(0, 8);
}"""
def txt(pg, sel): return pg.evaluate("s => { const e = document.querySelector(s); return e ? e.textContent : null; }", sel)
def focus(pg): return pg.evaluate("() => { const e = document.activeElement; return e.id || e.dataset.key || e.tagName; }")
def keys(pg): return txt(pg, '#keys')
def sn(pg): return pg.evaluate("() => st && st.sniff")
def press(pg, *ks):
    for k in ks:
        pg.keyboard.press(k); pg.wait_for_timeout(150)
def rows(pg): return pg.evaluate("() => [...document.querySelectorAll('#v-wifi .row')].filter(r => r.offsetParent).map(r => r.querySelector('.k').textContent + ' = ' + r.querySelector('.v').textContent + (r.classList.contains('run') ? ' [RED]' : ''))")
def items(pg): return pg.evaluate("() => [...document.querySelectorAll('#wf-items .item')].map(r => r.textContent.replace(/\\s+/g, ' ').trim())")
def top(pg): return txt(pg, '#wt-1') + ' | ' + txt(pg, '#wt-2')
def to(pg, sel): pg.evaluate("s => focusEl(document.querySelector(s))", sel); pg.wait_for_timeout(250)
def wait(pg, cond, limit, what):
    t0 = time.time()
    while time.time() - t0 < limit:
        pg.wait_for_timeout(500)
        s = sn(pg) or {}
        if cond(s):
            print('   %s after %.1f s' % (what, time.time() - t0)); return True
    print('   %s: NOT within %d s: %s' % (what, limit, json.dumps(sn(pg))[:300])); return False
def mon(): return os.path.exists('/sys/class/net/wlan0mon')

with sync_playwright() as p:
    b = p.chromium.launch()
    pg = b.new_page(viewport={'width': 847, 'height': 424}, device_scale_factor=1.5)
    errs = []
    pg.on('pageerror', lambda e: errs.append(str(e)))
    pg.on('console', lambda m: errs.append('console: ' + m.text) if m.type == 'error' else None)
    pg.goto('http://127.0.0.1:8090/'); pg.wait_for_timeout(1800)
    print('home wifi tile:', txt(pg, '#tl-wifi'))
    to(pg, '#tile-wifi'); press(pg, 'Enter'); pg.wait_for_timeout(1500)
    print('1. idle: view', pg.evaluate("() => view"), '| focus', focus(pg), '| keys:', keys(pg))
    print('   rows:', rows(pg)); print('   top:', top(pg)); print('   list:', items(pg) or txt(pg, '#wf-items')[:90]); print('   overflow', pg.evaluate(CHECK))
    pg.screenshot(path=SHOT + '01-idle.png')
    # the Wi-Fi sniffer: A asks first; A on Cancel starts nothing
    to(pg, '#wr-sniff'); press(pg, 'Enter'); pg.wait_for_timeout(300)
    print('2. box:', txt(pg, '#mq'), '|', txt(pg, '#md')[:200], '| focus', focus(pg))
    pg.screenshot(path=SHOT + '02-confirm.png')
    press(pg, 'Enter'); pg.wait_for_timeout(1500); print('   after A on Cancel: running', (sn(pg) or {}).get('running'), '| monitor', mon(), '| focus', focus(pg))
    press(pg, 'Enter', 'ArrowRight', 'Enter'); pg.wait_for_timeout(700)
    print('   right after Yes: rows', rows(pg)[:4], '| top:', top(pg))
    wait(pg, lambda s: s.get('running') and s.get('mode') == 'wifi', 20, 'Wi-Fi sniffer running')
    pg.wait_for_timeout(2500)
    print('3. running: monitor', mon(), '| focus', focus(pg), '| keys:', keys(pg))
    print('   rows:', rows(pg)); print('   top:', top(pg)); print('   head:', txt(pg, '#wl-head')); print('   items:', items(pg)); print('   overflow', pg.evaluate(CHECK))
    pg.screenshot(path=SHOT + '03-running.png')
    # into the list: the details; A locks on the channel, A again sweeps
    to(pg, '#wr-sniff'); press(pg, 'ArrowRight'); pg.wait_for_timeout(500)
    print('4. list focus', focus(pg), '| keys:', keys(pg)); print('   detail:', txt(pg, '#wf-detail')[:300])
    press(pg, 'ArrowDown', 'ArrowDown'); pg.wait_for_timeout(400); f = focus(pg); print('   down x2 ->', f, '| keys:', keys(pg))
    press(pg, 'Enter'); pg.wait_for_timeout(3000)
    s = sn(pg); print('   A -> channel', s.get('channel'), '| band row', [r for r in rows(pg) if r.startswith('Channels')], '| top:', top(pg)[:90])
    print('   still on', focus(pg), '| locked items:', pg.evaluate("() => [...document.querySelectorAll('#wf-items .item.lock')].length"), '| keys:', keys(pg))
    pg.screenshot(path=SHOT + '04-locked.png')
    press(pg, 'Enter'); pg.wait_for_timeout(2500); print('   A again -> channel', sn(pg).get('channel'), '| focus', focus(pg))
    press(pg, 'ArrowRight'); print('   right ->', focus(pg), '| keys:', keys(pg)); press(pg, 'ArrowDown', 'ArrowLeft'); print('   left ->', focus(pg)); press(pg, 'ArrowLeft'); print('   left ->', focus(pg))
    # the View row: clients
    to(pg, '#wr-view')
    for i in range(4): press(pg, 'Enter'); pg.wait_for_timeout(200)
    print('5. view:', [r for r in rows(pg) if r.startswith('View')], '| head:', txt(pg, '#wl-head')); print('   items:', items(pg))
    press(pg, 'ArrowRight'); pg.wait_for_timeout(500); print('   client detail:', txt(pg, '#wf-detail')[:260])
    pg.screenshot(path=SHOT + '05-clients.png')
    press(pg, 'ArrowDown', 'ArrowDown'); pg.wait_for_timeout(400); print('   on', focus(pg), '| keys:', keys(pg))
    press(pg, 'Enter'); pg.wait_for_timeout(2500); print('   A on a client -> channel', sn(pg).get('channel'))
    press(pg, 'Enter'); pg.wait_for_timeout(2500); print('   A again -> channel', sn(pg).get('channel'))
    to(pg, '#wr-view'); press(pg, 'Enter', 'Enter'); pg.wait_for_timeout(300); print('   view back:', [r for r in rows(pg) if r.startswith('View')])
    # the Channels row: next band
    to(pg, '#wr-band'); press(pg, 'Enter'); pg.wait_for_timeout(2500); print('6. band ->', sn(pg).get('band'), [r for r in rows(pg) if r.startswith('Channels')], '| top:', txt(pg, '#wt-1'))
    press(pg, 'Enter', 'Enter'); pg.wait_for_timeout(2500); print('   band x2 more ->', sn(pg).get('band'))
    # Save packets: asks first; then saving to memory (no job vault here)
    to(pg, '#wr-save'); press(pg, 'Enter'); pg.wait_for_timeout(300); print('7. save box:', txt(pg, '#mq'), '|', txt(pg, '#md'))
    press(pg, 'ArrowRight', 'Enter'); pg.wait_for_timeout(3500); s = sn(pg)
    print('   saving', s.get('saving'), s.get('where'), s.get('size'), '| row', [r for r in rows(pg) if r.startswith('Save')], '| wireshark row', [r for r in rows(pg) if r.startswith('Wireshark')])
    to(pg, '#wr-shark'); press(pg, 'Enter'); pg.wait_for_timeout(300); print('   wireshark box:', txt(pg, '#mq'))
    press(pg, 'ArrowRight', 'Enter'); pg.wait_for_timeout(1500); print('   stub saw:', open('/tmp/wireshark-stub.log').read().strip().splitlines()[-1:] if os.path.exists('/tmp/wireshark-stub.log') else None)
    pg.screenshot(path=SHOT + '06-saving.png')
    # home tile and header while it runs
    pg.evaluate("() => show('home')"); pg.wait_for_timeout(1500)
    print('8. home tile:', txt(pg, '#tl-wifi'), '| running class', pg.evaluate("() => document.querySelector('#tile-wifi').classList.contains('running')"), '| header:', txt(pg, '#now'))
    pg.screenshot(path=SHOT + '07-home-running.png')
    to(pg, '#tile-wifi'); press(pg, 'Enter'); pg.wait_for_timeout(1200); print('   back in: focus', focus(pg))
    # stop: the red row; the Wi-Fi is given back; the last list stays
    to(pg, '#wr-sniff'); print('   keys on red row:', keys(pg)); press(pg, 'Enter')
    wait(pg, lambda s: not s.get('running'), 20, 'stopped'); pg.wait_for_timeout(2500)
    print('9. stopped: monitor', mon(), '| focus', focus(pg)); print('   rows:', rows(pg)); print('   top:', top(pg)); print('   items:', len(items(pg)))
    pg.screenshot(path=SHOT + '08-stopped.png')
    # packet capture on the first link, with traffic
    gen = subprocess.Popen(['bash', '-c', 'while :; do curl -s -m 2 http://10.50.1.10/ >/dev/null; curl -s -m 2 http://10.50.1.1/ >/dev/null; ping -c1 -W1 10.50.1.20 >/dev/null; sleep 0.3; done'])
    to(pg, '#wr-cap'); press(pg, 'Enter'); pg.wait_for_timeout(300); print('10. capture box:', txt(pg, '#mq'), '|', txt(pg, '#md')[:160])
    press(pg, 'ArrowRight', 'Enter')
    wait(pg, lambda s: s.get('running') and s.get('mode') == 'net', 15, 'capture running'); pg.wait_for_timeout(5000)
    print('   rows:', rows(pg)); print('   top:', top(pg)); print('   protocols:', txt(pg, '#wc-proto')); print('   services:', txt(pg, '#wc-apps')); print('   talkers:', txt(pg, '#wc-talk'))
    print('   recent:', pg.evaluate("() => [...document.querySelectorAll('#wc-recent div')].slice(0, 3).map(d => d.textContent)")); print('   overflow', pg.evaluate(CHECK), '| focus', focus(pg))
    pg.screenshot(path=SHOT + '09-capture.png')
    to(pg, '#wr-save'); press(pg, 'Enter', 'ArrowRight', 'Enter'); pg.wait_for_timeout(4000); s = sn(pg)
    print('   saving', s.get('saving'), s.get('file'), s.get('size'))
    to(pg, '#wr-cap'); press(pg, 'Enter'); wait(pg, lambda s: not s.get('running'), 15, 'capture stopped'); pg.wait_for_timeout(2000)
    gen.terminate()
    print('11. after: rows', rows(pg)); print('   top:', top(pg)); print('   capture panel shown:', pg.evaluate("() => $('#wf-cap').style.display !== 'none'"))
    pg.screenshot(path=SHOT + '10-capture-stopped.png')
    # Kismet: asks first, monitor mode comes on, its page row appears; A on its red row stops it and gives the Wi-Fi back
    to(pg, '#wr-kis'); press(pg, 'Enter'); pg.wait_for_timeout(300); print('12. kismet box:', txt(pg, '#mq'), '|', txt(pg, '#md')[:150])
    press(pg, 'ArrowRight', 'Enter')
    wait(pg, lambda s: s.get('kismet'), 25, 'Kismet running'); pg.wait_for_timeout(1500)
    print('   monitor', mon(), '| stub args:', open('/tmp/kismet-stub.args').read().strip() if os.path.exists('/tmp/kismet-stub.args') else None)
    print('   rows:', rows(pg)); print('   top:', top(pg)); print('   list:', txt(pg, '#wf-items')[:100]); print('   focus', focus(pg), '| keys:', keys(pg))
    pg.screenshot(path=SHOT + '11-kismet.png')
    to(pg, '#wr-sniff'); print('   sniffer row hidden while Kismet runs:', pg.evaluate("() => $('#wr-sniff').offsetParent === null"))
    to(pg, '#wr-kis'); press(pg, 'Enter'); wait(pg, lambda s: not s.get('kismet'), 25, 'Kismet stopped'); pg.wait_for_timeout(2500)
    print('   monitor', mon(), '| rows:', rows(pg), '| focus', focus(pg))
    # the full screen size
    pg.set_viewport_size({'width': 853, 'height': 480}); pg.wait_for_timeout(800)
    print('13. 853x480 overflow', pg.evaluate(CHECK)); pg.screenshot(path=SHOT + '12-full.png')
    print('page errors:', errs)
    b.close()
