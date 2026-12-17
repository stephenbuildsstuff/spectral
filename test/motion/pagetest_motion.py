# SPDX-License-Identifier: GPL-3.0-or-later
"""The radar screen's movement layer at the kit's size (847x424 at 1.5, then 853x480), with a made-up room.
Run inside the test kit's network namespace: ip netns exec nkit python3 pagetest_motion.py"""
import os
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the checkout this test is in
import json, subprocess, time
from playwright.sync_api import sync_playwright
SHOT = (REPO + '/test/motion/shots/')
SCENE = '/tmp/spectral-test/scene'
CHECK = """() => {
  const out = [];
  for (const el of document.querySelectorAll('.view.on *')) {
    if (!el.offsetParent || el.closest('#r-list')) continue;
    const r = el.getBoundingClientRect();
    if (r.width === 0 || r.height === 0) continue;
    if (r.bottom > innerHeight - 22 + 1 || r.right > innerWidth + 1) out.push((el.id || el.className || el.tagName) + ' ' + Math.round(r.right) + 'x' + Math.round(r.bottom));
  }
  return [...new Set(out)].slice(0, 8);
}"""
T0 = time.time()
def el(pg, s): return pg.evaluate("s => { const e = document.querySelector(s); return e ? e.textContent : null; }", s)
def mo(pg): return pg.evaluate("() => radarMotion")
def focus(pg): return pg.evaluate("() => { const e = document.activeElement; return e.id || e.dataset.key || e.tagName; }")
def scene(n):
    open(SCENE, 'w').write(n + '\n'); print('   [%5.1f s] scene: %s' % (time.time() - T0, n))
def wait_state(pg, want, limit):
    t = time.time()
    while time.time() - t < limit:
        pg.wait_for_timeout(500)
        m = mo(pg) or {}
        if m.get('state') == want:
            print('   %s after %.1f s (score %s, wifi %s, ble %s)' % (want, time.time() - t, m.get('score'),
                  {k: (m.get('wifi') or {}).get(k) for k in ('spread', 'base', 'shift', 'score')}, m.get('ble')))
            return True
    m = mo(pg) or {}
    print('   %s NOT within %d s: state %s score %s' % (want, limit, m.get('state'), m.get('score')))
    return False

scene('still')
with sync_playwright() as p:
    b = p.chromium.launch()
    pg = b.new_page(viewport={'width': 847, 'height': 424}, device_scale_factor=1.5)
    errs = []
    pg.on('pageerror', lambda e: errs.append(str(e)))
    pg.on('console', lambda m: errs.append('console: ' + m.text) if m.type == 'error' else None)
    pg.goto('http://127.0.0.1:8090/#radar'); pg.wait_for_timeout(3000)
    print('1. state:', el(pg, '#m-state'), '| sum:', el(pg, '#m-sum'), '| keys:', el(pg, '#keys'), '| focus', focus(pg))
    print('   overflow', pg.evaluate(CHECK)); pg.screenshot(path=SHOT + '01-learning.png')
    wait_state(pg, 'still', 40)
    pg.wait_for_timeout(1500); print('2. state:', el(pg, '#m-state'), '| sum:', el(pg, '#m-sum')); pg.screenshot(path=SHOT + '02-still.png')
    scene('walk'); wait_state(pg, 'moving', 6)
    pg.wait_for_timeout(2500); print('3. state:', el(pg, '#m-state'), '| home tile data:', pg.evaluate("() => radarCache")); pg.screenshot(path=SHOT + '03-moving.png')
    pg.evaluate("() => show('home')"); pg.wait_for_timeout(700); print('   home tile:', el(pg, '#tl-radar')); pg.screenshot(path=SHOT + '04-home.png')
    pg.evaluate("() => show('radar')"); pg.wait_for_timeout(5000)
    scene('still'); wait_state(pg, 'still', 12)
    pg.wait_for_timeout(1000); print('4. events:', (mo(pg) or {}).get('events')); pg.screenshot(path=SHOT + '05-after-walk.png')
    # the buttons with the keys: Sensitivity cycles, Relearn starts over
    pg.evaluate("() => focusEl(document.querySelector('#rb-msens'))"); pg.keyboard.press('Enter'); pg.wait_for_timeout(1500)
    print('5. sensitivity ->', (mo(pg) or {}).get('sens'), '| button:', el(pg, '#rb-msens'))
    pg.keyboard.press('Enter'); pg.wait_for_timeout(1500); print('   ->', (mo(pg) or {}).get('sens'))
    pg.keyboard.press('Enter'); pg.wait_for_timeout(1500); print('   ->', (mo(pg) or {}).get('sens'))
    for k in ('ArrowUp', 'ArrowRight', 'ArrowLeft', 'ArrowDown'):
        pg.keyboard.press(k); pg.wait_for_timeout(150); print('   %s -> %s' % (k, focus(pg)))
    # the boost asks first, then pings the router; off stops it
    pg.evaluate("() => focusEl(document.querySelector('#rb-mboost'))"); pg.keyboard.press('Enter'); pg.wait_for_timeout(300)
    print('6. boost box:', el(pg, '#mq'), '| focus', focus(pg))
    pg.keyboard.press('ArrowRight'); pg.keyboard.press('Enter'); pg.wait_for_timeout(2000)
    pings = subprocess.run(['pgrep', '-af', 'ping -n -q -i 0.2'], capture_output=True, text=True).stdout.strip()
    print('   boost:', (mo(pg) or {}).get('boost'), '| button:', el(pg, '#rb-mboost'), '| ping:', pings[-40:] or 'none')
    pg.evaluate("() => focusEl(document.querySelector('#rb-mboost'))"); pg.keyboard.press('Enter'); pg.wait_for_timeout(2000)
    print('   boost off:', (mo(pg) or {}).get('boost'), '| ping:', subprocess.run(['pgrep', '-af', 'ping -n -q -i 0.2'], capture_output=True, text=True).stdout.strip() or 'none')
    # Bluetooth alone: devices steady for 90 s+ that shake together (movement away from the Wi-Fi path)
    left = 100 - (time.time() - T0)
    if left > 0:
        print('   waiting %.0f s for the Bluetooth devices to count as steady' % left); pg.wait_for_timeout(int(left * 1000))
    print('7. ble:', (mo(pg) or {}).get('ble'), '| state', (mo(pg) or {}).get('state'))
    scene('far'); wait_state(pg, 'moving', 15)
    pg.wait_for_timeout(1000); print('   wifi score while far:', ((mo(pg) or {}).get('wifi') or {}).get('score'), '| ble:', (mo(pg) or {}).get('ble'))
    pg.screenshot(path=SHOT + '06-far.png')
    scene('still'); wait_state(pg, 'still', 20)
    scene('stand'); wait_state(pg, 'moving', 6); wait_state(pg, 'still', 40)
    scene('still'); wait_state(pg, 'moving', 6); wait_state(pg, 'still', 20)
    print('8. events:', (mo(pg) or {}).get('events'))
    pg.screenshot(path=SHOT + '07-events.png')
    pg.evaluate("() => focusEl(document.querySelector('#rb-mlearn'))"); pg.keyboard.press('Enter'); pg.wait_for_timeout(1500)
    print('9. relearn ->', el(pg, '#m-state'))
    pg.set_viewport_size({'width': 853, 'height': 480}); pg.wait_for_timeout(1000)
    print('10. 853x480 overflow', pg.evaluate(CHECK)); pg.screenshot(path=SHOT + '08-full.png')
    print('page errors:', errs)
    b.close()
