# SPDX-License-Identifier: GPL-3.0-or-later
"""Settings: remote control and the sound stream at the kit's page size (off the kit, the made-up receiver)."""
import os
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the checkout this test is in
import socket, time
from playwright.sync_api import sync_playwright
SHOT = (REPO + '/test/rx/shots/')
ok = True
def check(name, cond, info=''):
    global ok
    ok = ok and bool(cond)
    print('%s %s %s' % ('PASS' if cond else 'FAIL', name, info))
def R(pg):
    return pg.evaluate("() => st && st.data ? st.data.remote : null") or {}
def menu_pick(pg, text):
    i = pg.evaluate("t => [...document.querySelectorAll('#mch button')].findIndex(b => b.textContent.startsWith(t))", text)
    cur = pg.evaluate("() => [...document.querySelectorAll('#mch button')].indexOf(document.activeElement)")
    for _ in range(abs(i - cur)):
        pg.keyboard.press('ArrowDown' if i > cur else 'ArrowUp')
    pg.keyboard.press('Enter'); pg.wait_for_timeout(500)
with sync_playwright() as p:
    b = p.chromium.launch()
    errs = []
    pg = b.new_page(viewport={'width': 854, 'height': 480}, device_scale_factor=1.5)
    pg.on('pageerror', lambda e: errs.append(str(e)))
    pg.on('console', lambda m: errs.append('console: ' + m.text) if m.type == 'error' else None)
    pg.goto('http://127.0.0.1:8090/#listen'); pg.wait_for_timeout(1500); pg.evaluate("() => { if (!listenOn()) activate($('#rx-start')); }"); pg.wait_for_timeout(6000)   # Listen no longer starts by itself (job 353)
    pg.evaluate("() => rxTab('set')"); pg.wait_for_timeout(500)
    check('Settings starts with Remote control off, Sound stream off', pg.evaluate("() => $('#rv-remote').textContent") == 'off' and pg.evaluate("() => $('#rv-stream').textContent") == 'off')
    pg.evaluate("() => focusEl($('#rr-remote'))"); pg.keyboard.press('Enter'); pg.wait_for_timeout(300)
    menu_pick(pg, 'This kit only'); pg.wait_for_timeout(1500)
    check('remote control on this kit: REMOTE badge', R(pg).get('rig') == 'local' and 'REMOTE' in pg.evaluate("() => $('#ld-badges').textContent"), pg.evaluate("() => $('#rv-remote').textContent"))
    c = socket.create_connection(('127.0.0.1', 7356), timeout=5); c.sendall(b'f\n'); time.sleep(0.3); f = c.recv(100).decode().strip(); c.close()
    check('it answers f', f.isdigit(), f)
    pg.keyboard.press('ArrowRight'); pg.wait_for_timeout(300)
    check('▶ to the network asks first', pg.evaluate("() => $('#modal').classList.contains('on') && $('#mq').textContent").startswith('Let the network'))
    pg.keyboard.press('ArrowRight'); pg.keyboard.press('Enter'); pg.wait_for_timeout(1500)
    check('remote control on the network', R(pg).get('rig') == 'net', pg.evaluate("() => $('#rv-remote').textContent"))
    # Two presses in quick succession: the receiver's state arrives once a second, so this used to act twice on
    # the same stale value and leave it on "local". 300 ms apart is the race the kit's own D-pad makes.
    pg.keyboard.press('ArrowLeft'); pg.wait_for_timeout(300); pg.keyboard.press('ArrowLeft')
    off = False
    for _ in range(12):
        pg.wait_for_timeout(500)
        if R(pg).get('rig') == 'off':
            off = True
            break
    check('◀ ◀ quickly: off, not stuck on local', off, R(pg).get('rig'))
    pg.evaluate("() => focusEl($('#rr-stream'))"); pg.keyboard.press('Enter'); pg.wait_for_timeout(300)
    pg.keyboard.press('Control+a'); pg.keyboard.type('127.0.0.1:7399'); pg.keyboard.press('Enter'); pg.wait_for_timeout(1500)
    check('sound stream on: STREAM badge', R(pg).get('stream') == '127.0.0.1:7399' and 'STREAM' in pg.evaluate("() => $('#ld-badges').textContent"))
    pg.screenshot(path=SHOT + '12-remote.png')
    pg.keyboard.press('ArrowLeft'); pg.wait_for_timeout(1500)
    check('◀ stops the stream', R(pg).get('stream') is None)
    print('page errors:', errs)
    ok = ok and not errs
    b.close()
print('ALL PASS' if ok else 'SOME FAILED')
