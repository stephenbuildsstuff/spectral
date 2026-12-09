# SPDX-License-Identifier: GPL-3.0-or-later
"""The Mesh page at the kit's screen size (off the kit): the made-up kit's two engines and "bob" on the
other side (MeshCore over a made-up air, Meshtastic on a second simulated node). Switching the radio, chats both ways
on both meshes, unread and toasts, nodes, settings with the kit rules, packets, QR codes, the desktop's Mesh icon.
Run setup-mesh.sh, then ../rx/setup.sh, then this."""
import os
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the checkout this test is in
import json, os, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from req import req
from playwright.sync_api import sync_playwright
SHOT = (REPO + '/test/mesh/shots/')
BOB = '/tmp/digi-test/bob/run'
os.makedirs(SHOT, exist_ok=True)
ok = True


def check(name, cond, info=''):
    global ok
    ok = ok and bool(cond)
    print('%s %s %s' % ('PASS' if cond else 'FAIL', name, str(info)[:220]))


def wait(fn, secs=20, step=0.4):
    t = time.time()
    while time.time() - t < secs:
        try:
            r = fn()
        except Exception:
            r = None
        if r:
            return r
        time.sleep(step)
    try:
        return fn()
    except Exception:
        return None


def ev(pg, js, *a):
    return pg.evaluate(js, *a)


def menu_pick(pg, text):
    i = ev(pg, "t => [...document.querySelectorAll('#mch button')].findIndex(b => b.textContent.startsWith(t))", text)
    assert i >= 0, (text, ev(pg, "() => [...document.querySelectorAll('#mch button')].map(b => b.textContent)"))
    cur = ev(pg, "() => [...document.querySelectorAll('#mch button')].indexOf(document.activeElement)")
    for _ in range(abs(i - cur)):
        pg.keyboard.press('ArrowDown' if i > cur else 'ArrowUp')
    pg.keyboard.press('Enter')
    pg.wait_for_timeout(400)


def focus(pg, sel):
    ev(pg, "s => focusEl(document.querySelector(s))", sel)
    pg.wait_for_timeout(150)


def mesh_state(pg):
    return ev(pg, "() => MS.d")


with sync_playwright() as p:
    b = p.chromium.launch()
    errs = []
    pg = b.new_page(viewport={'width': 854, 'height': 480}, device_scale_factor=1.5)
    pg.on('pageerror', lambda e: errs.append(str(e)))
    pg.on('console', lambda m: errs.append('console: ' + m.text) if m.type == 'error' else None)
    pg.goto('http://127.0.0.1:8090/#mesh')
    pg.wait_for_timeout(3000)
    d = wait(lambda: mesh_state(pg) and mesh_state(pg)['mc'].get('ok') and mesh_state(pg)['mt'].get('ok') and mesh_state(pg), 20)
    check('the Mesh page opens straight on the chats (no chooser)', d and ev(pg, "() => $('#mxp-chats').classList.contains('on')"), ev(pg, "() => $('#mx-air').textContent"))
    check('both engines answer; the radio is off', d and d['on'] == 'off' and 'off' in ev(pg, "() => $('#mx-air').textContent"), d and d['on'])
    pg.screenshot(path=SHOT + '1-off.png')
    # MeshCore on the air
    focus(pg, '#mx-air'); pg.keyboard.press('Enter'); pg.wait_for_timeout(300)
    menu_pick(pg, 'MeshCore')
    check('MeshCore on the air', wait(lambda: 'MeshCore ●' in ev(pg, "() => $('#mx-air').textContent"), 30), ev(pg, "() => $('#mx-air').textContent"))
    req(BOB, 'mc', {'op': 'set', 'key': 'node_name', 'value': 'bob'})
    req(BOB, 'mc', {'op': 'connect'})
    wait(lambda: req(BOB, 'mc', {'op': 'state'})['on'], 30)
    req(BOB, 'mc', {'op': 'advert', 'route': 'flood'})
    ev(pg, "() => meshOp('mc', 'set', {key: 'node_name', value: 'Spectral kit'})")
    time.sleep(6)
    ev(pg, "() => meshOp('mc', 'advert', {route: 'flood'})")
    bob = wait(lambda: [n for n in req(BOB, 'mc', {'op': 'nodes'})['nodes'] if n['name'] == 'Spectral kit'], 25)
    check('bob hears the kit\'s advert', bob, bob)
    th = req(BOB, 'mc', {'op': 'dm', 'node': bob[0]['id']})['thread'] if bob else None
    if th:
        req(BOB, 'mc', {'op': 'send', 'thread': th, 'text': 'hi from bob on MeshCore'})
    pg.wait_for_timeout(200)
    got = wait(lambda: ev(pg, "() => st.meshb && st.meshb.mc && st.meshb.mc.unread"), 25)
    check('the status bar counts the unread message', got and 'MC ✉' in ev(pg, "() => $('#c-mesh').textContent"), ev(pg, "() => $('#c-mesh').textContent"))
    toast = ev(pg, "() => $('#toast').textContent")
    check('a toast with the message', 'hi from bob' in toast, toast)
    row = wait(lambda: ev(pg, "() => [...document.querySelectorAll('#mx-threads .mrow')].map(r => r.textContent).find(t => t.includes('bob'))"), 10)
    check('bob\'s conversation in Chats, unread', row and ev(pg, "() => !!document.querySelector('#mx-threads .mrow.unread')"), row)
    key = ev(pg, "() => [...document.querySelectorAll('#mx-threads .mrow')].find(r => r.textContent.includes('bob')).dataset.key")
    focus(pg, '[data-key="%s"]' % key)
    pg.keyboard.type('h')                                  # typing on a conversation opens it and writes there
    pg.wait_for_timeout(500)
    check('typing on a conversation writes in its message line', ev(pg, "() => document.activeElement.id === 'mx-in' && $('#mx-in').value === 'h'"))
    pg.keyboard.type('ello bob, kit here')
    pg.keyboard.press('Enter')
    reply = wait(lambda: [m for m in req(BOB, 'mc', {'op': 'msgs', 'thread': th})['msgs'] if m['text'] == 'hello bob, kit here'], 30)
    check('bob gets the reply', reply, reply)
    dl = wait(lambda: ev(pg, "() => [...document.querySelectorAll('#mx-msgs .bub.out')].map(b => b.textContent).find(t => t.includes('kit here') && t.includes('✓✓'))"), 30)
    check('delivered ✓✓ on the page', dl, ev(pg, "() => $('#mx-msgs').textContent"))
    check('read: unread back to 0', wait(lambda: ev(pg, "() => (st.meshb.mc || {}).unread") == 0, 10))
    pg.screenshot(path=SHOT + '2-mc-chat.png')
    # the Public channel from bob
    req(BOB, 'mc', {'op': 'send', 'thread': 'mc:public', 'text': 'public hello from bob'})
    check('a Public message shows in the list', wait(lambda: 'public hello from bob' in ev(pg, "() => $('#mx-threads').textContent"), 20))
    # a new hashtag channel through the page
    focus(pg, '[data-key="t:+"]'); pg.keyboard.press('Enter'); pg.wait_for_timeout(300)
    menu_pick(pg, 'MeshCore: hashtag')
    pg.keyboard.press('Control+a'); pg.keyboard.type('fieldtest'); pg.keyboard.press('Enter'); pg.wait_for_timeout(1200)
    check('a hashtag channel added and opened', 'fieldtest' in (ev(pg, "() => MS.thread") or ''), ev(pg, "() => MS.thread"))
    # Meshtastic on the air
    focus(pg, '#mx-air'); pg.keyboard.press('Enter'); pg.wait_for_timeout(300)
    menu_pick(pg, 'Meshtastic')
    check('Meshtastic on the air (MeshCore let go)', wait(lambda: 'Meshtastic ●' in ev(pg, "() => $('#mx-air').textContent") and not mesh_state(pg)['mc']['on'], 40),
          ev(pg, "() => $('#mx-air').textContent"))
    check('MeshCore history still listed', 'bob' in ev(pg, "() => $('#mx-threads').textContent"))
    wait(lambda: req(BOB, 'mt', {'op': 'state'})['on'], 30)
    ev(pg, "() => meshOp('mt', 'set', {key: 'owner.long', value: 'Spectral kit'})")
    req(BOB, 'mt', {'op': 'set', 'key': 'owner.long', 'value': 'Bob MT'})
    time.sleep(12)
    wait(lambda: mesh_state(pg)['mt']['on'] and req(BOB, 'mt', {'op': 'state'})['on'], 40)
    ev(pg, "() => meshOp('mt', 'hello')")
    req(BOB, 'mt', {'op': 'hello'})
    seen = wait(lambda: [n for n in req(BOB, 'mt', {'op': 'nodes'})['nodes'] if n['name'] == 'Spectral kit'], 30)
    check('bob\'s Meshtastic node knows the kit', seen, seen)
    req(BOB, 'mt', {'op': 'send', 'thread': 'mt:ch:0', 'text': 'longfast hello from bob'})
    check('a Meshtastic channel message arrives', wait(lambda: 'longfast hello from bob' in ev(pg, "() => $('#mx-threads').textContent"), 30))
    key = ev(pg, "() => [...document.querySelectorAll('#mx-threads .mrow')].find(r => r.textContent.includes('longfast hello')).dataset.key")
    focus(pg, '[data-key="%s"]' % key); pg.keyboard.press('Enter'); pg.wait_for_timeout(800)
    check('A opens it with the cursor in the message line', ev(pg, "() => document.activeElement.id === 'mx-in' && MS.thread === 'mt:ch:0'"))
    pg.keyboard.type('hello LongFast from the kit'); pg.keyboard.press('Enter')
    check('bob hears the kit on the channel', wait(lambda: [m for m in req(BOB, 'mt', {'op': 'msgs', 'thread': 'mt:ch:0'})['msgs'] if 'from the kit' in m['text']], 30))
    pg.keyboard.press('ArrowUp'); pg.wait_for_timeout(300)
    check('▲ from the line picks the newest message', ev(pg, "() => document.activeElement.id === 'mx-msgs' && MS.msgSel === MS.msgs.length - 1"))
    pg.keyboard.press('ArrowUp'); pg.wait_for_timeout(200)
    pg.keyboard.press('Enter'); pg.wait_for_timeout(300)
    menu_pick(pg, 'React')
    menu_pick(pg, '👍')
    check('a reaction reaches bob', wait(lambda: [m for m in req(BOB, 'mt', {'op': 'msgs', 'thread': 'mt:ch:0'})['msgs'] if m['text'] == '👍' and m.get('emoji')], 30),
          req(BOB, 'mt', {'op': 'msgs', 'thread': 'mt:ch:0'})['msgs'][-1:])
    pg.screenshot(path=SHOT + '3-mt-chat.png')
    # nodes from both meshes
    ev(pg, "() => meshTab('nodes')"); pg.wait_for_timeout(1500)
    names = wait(lambda: ev(pg, "() => [...document.querySelectorAll('#mx-nodes .mrow')].map(r => r.textContent)") if len(ev(pg, "() => document.querySelectorAll('#mx-nodes .mrow.f')")) >= 2 else None, 15)
    check('Nodes lists both meshes', names and any('bob' in x for x in names) and any('Bob MT' in x for x in names), names)
    key = ev(pg, "() => [...document.querySelectorAll('#mx-nodes .mrow')].find(r => r.textContent.includes('Bob MT')).dataset.key")
    focus(pg, '[data-key="%s"]' % key)
    check('details beside the list', 'Meshtastic' in ev(pg, "() => $('#mx-ndet').textContent"), ev(pg, "() => $('#mx-ndet').textContent")[:120])
    pg.keyboard.press('Enter'); pg.wait_for_timeout(300)
    opts = ev(pg, "() => [...document.querySelectorAll('#mch button')].map(b => b.textContent)")
    check('node actions (Meshtastic)', any(o.startswith('Traceroute') for o in opts) and any(o.startswith('Message') for o in opts), opts)
    menu_pick(pg, 'Traceroute')
    tr = wait(lambda: 'Traceroute' in ev(pg, "() => $('#mx-ndet').textContent"), 50)
    check('traceroute answer in the details', tr, ev(pg, "() => $('#toast').textContent"))
    pg.screenshot(path=SHOT + '4-nodes.png')
    focus(pg, '#mx-filter'); pg.keyboard.press('Enter'); pg.wait_for_timeout(300)
    check('the filter: MeshCore only', ev(pg, "() => $('#mx-filter').textContent").startswith('Show: MeshCore'), ev(pg, "() => $('#mx-filter').textContent"))
    # settings and the kit rules
    ev(pg, "() => meshTab('set')"); pg.wait_for_timeout(1500)
    focus(pg, '[data-key="s:mt:lora"]'); pg.keyboard.press('Enter'); pg.wait_for_timeout(2500)
    hl = wait(lambda: ev(pg, "() => (MS.rows && MS.rows.rows || []).find(r => r.key === 'lora.hop_limit')"), 15)
    check('Meshtastic LoRa settings listed', hl, hl)
    if hl:
        focus(pg, '[data-key="r:lora.hop_limit"]'); pg.keyboard.press('ArrowRight'); pg.wait_for_timeout(2500)
        check('◀▶ changes the hop limit', wait(lambda: req('/run/user/30033', 'mt', {'op': 'settings', 'section': 'lora'}).get('rows') and
                                               next(r['value'] for r in req('/run/user/30033', 'mt', {'op': 'settings', 'section': 'lora'})['rows'] if r['key'] == 'lora.hop_limit') == hl['value'] + 1, 30))
    focus(pg, '[data-key="s:mt:mqtt"]'); pg.keyboard.press('Enter'); pg.wait_for_timeout(2500)
    wait(lambda: ev(pg, "() => !!document.querySelector('[data-key=\"r:mqtt.enabled\"]')"), 15)
    check('MQTT row locked', ev(pg, "() => { const r = document.querySelector('[data-key=\"r:mqtt.enabled\"]'); return !!r && r.classList.contains('lock'); }"))
    focus(pg, '[data-key="r:mqtt.enabled"]'); pg.keyboard.press('Enter'); pg.wait_for_timeout(400)
    check('pressing it says why', 'kit rule' in ev(pg, "() => $('#toast').textContent"), ev(pg, "() => $('#toast').textContent"))
    focus(pg, '[data-key="s:mc"]'); pg.keyboard.press('Enter'); pg.wait_for_timeout(2000)
    wait(lambda: ev(pg, "() => !!document.querySelector('[data-key=\"r:share_position\"]')"), 15)
    check('MeshCore: position and telemetry locked', ev(pg, "() => ['share_position', 'allow_telemetry'].every(k => document.querySelector('[data-key=\"r:' + k + '\"]').classList.contains('lock'))"))
    pg.screenshot(path=SHOT + '5-settings.png')
    focus(pg, '[data-key="r:qr"]'); pg.keyboard.press('Enter'); pg.wait_for_timeout(1500)
    check('MeshCore contact card as a QR code', ev(pg, "() => $('#mqr').classList.contains('on') && !!$('#mqr-svg svg') && $('#mqr-d').textContent.startsWith('meshcore://contact?name=Spectral')"),
          ev(pg, "() => $('#mqr-d').textContent"))
    pg.screenshot(path=SHOT + '6-qr.png')
    pg.keyboard.press('Escape'); pg.wait_for_timeout(300)
    focus(pg, '[data-key="s:mt:channels"]'); pg.keyboard.press('Enter'); pg.wait_for_timeout(2000)
    focus(pg, '[data-key="r:mtqr"]'); pg.keyboard.press('Enter'); pg.wait_for_timeout(1500)
    check('Meshtastic channels as a QR code (drawn by the MeshCore engine)', ev(pg, "() => $('#mqr').classList.contains('on') && !!$('#mqr-svg svg') && $('#mqr-d').textContent.startsWith('https://meshtastic.org/e/')"))
    pg.keyboard.press('Escape'); pg.wait_for_timeout(300)
    # packets
    ev(pg, "() => meshTab('packets')"); pg.wait_for_timeout(2500)
    check('Packets lists what the radios decoded', wait(lambda: ev(pg, "() => document.querySelectorAll('#mx-pk .mrow.f').length") > 3, 10), ev(pg, "() => document.querySelectorAll('#mx-pk .mrow.f').length"))
    pg.screenshot(path=SHOT + '7-packets.png')
    # Tab cycles, B goes home, the desktop's Mesh icon comes back here
    ev(pg, "() => meshTab('chats')"); pg.wait_for_timeout(500)
    focus(pg, '#mx-threads .mrow'); pg.keyboard.press('Tab'); pg.wait_for_timeout(500)
    check('Tab: the next tab', ev(pg, "() => MS.tab") == 'nodes')
    pg.keyboard.press('Escape'); pg.wait_for_timeout(500)
    check('B: home', ev(pg, "() => view") == 'home')
    with open('/run/user/30033/digi-radio/page-goto', 'w') as fh:
        fh.write('mesh\n')
    check('the desktop\'s Mesh icon opens this page', wait(lambda: ev(pg, "() => view") == 'mesh', 8))
    # off: both engines keep their history
    focus(pg, '#mx-air'); pg.keyboard.press('Enter'); pg.wait_for_timeout(300)
    menu_pick(pg, 'Off')
    check('radio off; both histories stay', wait(lambda: 'off' in ev(pg, "() => $('#mx-air').textContent"), 30) and 'longfast' in ev(pg, "() => $('#mx-threads').textContent").lower()
          and 'bob' in ev(pg, "() => $('#mx-threads').textContent"))
    pg.screenshot(path=SHOT + '8-off-history.png')
    print('page errors:', errs)
    ok = ok and not errs
    b.close()
print('ALL PASS' if ok else 'SOME FAILED')
