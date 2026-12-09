# SPDX-License-Identifier: GPL-3.0-or-later
"""The radar's Monitor button (job 355) on the kit's page sizes (off the kit): the real page server, the real digi-flock
on the stub monitor interface (a veth) with injected frames, and the presence-listener stub.
Monitor asks first; monitor mode lists every Wi-Fi device it hears (access points with their names, the others as
WI-FI DEVICE, random addresses marked), never the network a phone asks for; its details; with the Flock option on a
camera's row becomes its Flock match (one row); the probe watch shares monitor mode (no second question, no restart);
one at a time; Monitor off gives the Wi-Fi back (or leaves it to the probe watch); leaving the radar stops it.
Run after test/flock/setup_flock.sh (teardown_flock.sh afterwards)."""
import os
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the checkout this test is in
import hashlib, json, os, subprocess, sys, time, urllib.request
from playwright.sync_api import sync_playwright
SHOT = (REPO + '/test/flock/shots/')
os.makedirs(SHOT, exist_ok=True)
ok = True
def check(n, c, i=''):
    global ok; ok = ok and bool(c); print(('PASS ' if c else 'FAIL ') + n + (' ' + str(i) if i != '' else ''))
def wait(pg, js, s=12):
    t = time.time()
    while time.time() - t < s:
        if pg.evaluate(js): return True
        pg.wait_for_timeout(250)
    return False
def menu_pick(pg, needle):
    return pg.evaluate("n=>{const b=[...document.querySelectorAll('#mch button')].find(x=>x.textContent.includes(n)); if(b){b.click(); return true;} return false;}", needle)
def menu_opts(pg): return pg.evaluate("()=>[...document.querySelectorAll('#mch button')].map(b=>b.textContent)")
def rows(pg): return pg.evaluate("()=>[...document.querySelectorAll('#r-list .item')].map(e=>e.textContent)")
def act(pg, o): return pg.evaluate("o=>act(o)", o)
def helpers(): return len(subprocess.run(['pgrep', '-f', 'flockwatch.py run'], capture_output=True, text=True).stdout.split())
def state(): return json.loads(urllib.request.urlopen('http://127.0.0.1:8090/api/state?radar=1', timeout=5).read())
K = lambda a: hashlib.sha1(('fl:' + a).encode()).hexdigest()[:10]
CAM, LAPTOP, HOME = K('70:c9:4e:11:22:33'), K('3c:22:fb:00:00:02'), K('10:20:30:40:50:60')
inj = None
with sync_playwright() as p:
    b = p.chromium.launch(); errs = []
    pg = b.new_page(viewport={'width': 854, 'height': 480}, device_scale_factor=1.5)
    pg.on('pageerror', lambda e: errs.append(str(e)))
    pg.on('console', lambda m: errs.append('console: ' + m.text) if m.type == 'error' and 'tile.openstreetmap' not in m.text and 'Failed to load resource' not in m.text else None)
    pg.goto('http://127.0.0.1:8090/#radar'); pg.wait_for_timeout(1500)
    check('on the radar, the stub corner heard', wait(pg, "()=>view==='radar' && radarDevs.length>=9"), pg.evaluate("()=>radarDevs.length"))
    check('the Monitor button: "Monitor: off", right after Wi-Fi scan', pg.evaluate("()=>$('#rb-mon').textContent==='Monitor: off' && $('#rb-scan').nextElementSibling===$('#rb-mon') && !$('#rb-mon').classList.contains('monon')"))
    check('Wi-Fi: off to start with (the access points are filtered)', pg.evaluate("()=>!radarOpts.wifi"))
    pg.evaluate("()=>activate($('#rb-mon'))")
    check('it asks first', wait(pg, "()=>$('#modal').classList.contains('on')", 3))
    d = pg.evaluate("()=>$('#md').textContent")
    check('...monitor mode, every Wi-Fi device, address/signal/channel only, nothing saved, the channels, 60 minutes, what keeps the kit online',
          'monitor mode' in d and 'every Wi-Fi device' in d and 'what it broadcasts about itself' in d and 'networks it asks for by name' in d and 'nothing is saved' in d
          and '36/44/149/157' in d and '60 minutes' in d and ('stays online through' in d or 'offline meanwhile' in d), d)
    pg.screenshot(path=SHOT + '10-monitor-ask-854.png')
    pg.evaluate("()=>$('#m-no').click()"); pg.wait_for_timeout(1500)
    check('Cancel: nothing changes', not pg.evaluate("()=>radarMon && radarMon.on") and not os.path.exists('/sys/class/net/wlan0mon') and helpers() == 0)
    pg.evaluate("()=>activate($('#rb-mon'))"); wait(pg, "()=>$('#modal').classList.contains('on')", 3)
    pg.evaluate("()=>$('#m-yes').click()")
    check('Yes: Monitor comes on', wait(pg, "()=>radarMon && radarMon.on && radarMon.state==='on'", 15), pg.evaluate("()=>radarMon && [radarMon.on, radarMon.state]"))
    check('...monitor mode on (the stub veth), one helper', os.path.exists('/sys/class/net/wlan0mon') and helpers() == 1, helpers())
    check('...the button: "Monitor: on", in cyan; Wi-Fi switched on for the list', pg.evaluate("()=>$('#rb-mon').textContent==='Monitor: on' && $('#rb-mon').classList.contains('monon') && radarOpts.wifi"))
    check('...the note says what Monitor shows', pg.evaluate("()=>$('#r-note').textContent").startswith('Monitor: every Wi-Fi device'), pg.evaluate("()=>$('#r-note').textContent"))
    inj = subprocess.Popen([sys.executable, (REPO + '/test/flock/inject.py'), '150', 'monitor'], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    check('devices come in: access points with their names', wait(pg, "()=>[...document.querySelectorAll('#r-list .item')].some(e=>/WI-FI AP · MyHomeWiFi/.test(e.textContent))", 15), rows(pg)[:10])
    check('...and the others as WI-FI DEVICE (the laptop with its maker)', wait(pg, "()=>[...document.querySelectorAll('#r-list .item')].some(e=>/WI-FI DEVICE · Apple\\b/.test(e.textContent))", 8), [x for x in rows(pg) if 'DEVICE' in x])
    check("...a phone's random address is marked", wait(pg, "()=>[...document.querySelectorAll('#r-list .item')].some(e=>/WI-FI DEVICE · random address/.test(e.textContent))", 8))
    M = pg.evaluate("()=>radarMon.devs")
    ks = {x['key']: x for x in M}
    check('every sender listed: 6 access points (4 named, 1 hidden, 1 heard by its traffic; 2 added in job 357) and 7 other devices', wait(pg, "()=>radarMon.devs.length>=13", 8)
          and sum(1 for x in pg.evaluate("()=>radarMon.devs") if x['k'] == 'wifi') == 6, [(x['k'], x['n'], x['h']) for x in pg.evaluate("()=>radarMon.devs")])
    check('makers in short ("Apple", "Liteon", "Espressif")', {'Apple', 'Liteon', 'Espressif'} <= {x['h'] for x in pg.evaluate("()=>radarMon.devs")}, sorted({x['h'] for x in pg.evaluate("()=>radarMon.devs")}))
    check('the camera is a plain device while the Flock option is off (no FLOCK rows)', CAM in ks and ks[CAM]['k'] == 'wifi-dev' and not any('FLOCK?' in x for x in rows(pg)))
    body = pg.evaluate("()=>document.body.innerText") + json.dumps(state())
    check('the network a phone asks for stays out of the list and the state (its details only: job 358)', 'SecretHomeNet' not in body)
    check('no full addresses in the state (Monitor rows: the last 4 hex digits and the maker prefix)', not any(':' in str(v) for x in state()['radar']['mon']['devs'] for k, v in x.items() if k != 'p'))
    s = pg.evaluate("()=>$('#r-sum').textContent")
    check('the summary counts Monitor\'s devices as Wi-Fi and shows its frame rate', wait(pg, "()=>/monitor \\d+\\/s/.test($('#r-sum').textContent)", 6)
          and int(s.split(' Wi-Fi')[0].split('· ')[-1]) >= 11, s)
    pg.wait_for_timeout(1500)
    pg.screenshot(path=SHOT + '11-monitor-on-854.png')
    pg.evaluate("k=>radarDetailOpen(k)", LAPTOP)
    check("a device's details: WI-FI DEVICE; heard, connected to, networks it asks for, signal, address, kept (job 358)", wait(pg, "()=>!!$('#r-detail .dt') && /^WI-FI DEVICE/.test($('#r-detail .dt').textContent) && [...document.querySelectorAll('#r-detail h4')].map(h=>h.textContent).join()==='Heard in monitor mode,Connected to,Networks it asks for,Signal,Address,Kept'"),
          pg.evaluate("()=>[...document.querySelectorAll('#r-detail h4')].map(h=>h.textContent)"))
    t = pg.evaluate("()=>$('#r-detail').textContent")
    check('...joining a network, its address and maker, nothing saved', 'a device using or looking for networks' in t and '3c:22:fb:00:00:02' in t and 'Apple' in t and 'Nothing saved' in t, t[:300])
    pg.screenshot(path=SHOT + '12-monitor-detail-854.png')
    pg.evaluate("()=>radarDetailClose(false)")
    pg.evaluate("k=>radarDetailOpen(k)", HOME)
    check("an access point's details: WI-FI AP · MyHomeWiFi", wait(pg, "()=>!!$('#r-detail .dt') && /^WI-FI AP · MyHomeWiFi/.test($('#r-detail .dt').textContent)"), pg.evaluate("()=>$('#r-detail').textContent.slice(0,80)"))
    pg.evaluate("()=>radarDetailClose(false)")
    # the Flock option with Monitor on: the camera's row becomes its Flock match
    pg.evaluate("()=>activate($('#rb-flock'))")
    o = menu_opts(pg)
    check("the Flock menu: the probe watch shares Monitor's monitor mode (no question), or addresses", o == ["On: probe watch (shares Monitor's monitor mode)", 'On: Bluetooth + Wi-Fi addresses (stays online)'], o)
    menu_pick(pg, 'On: Bluetooth')
    check('Flock on: the camera is one row, FLOCK? HIGH', wait(pg, "()=>{const r=[...document.querySelectorAll('#r-list .item')].filter(e=>e.dataset.key==='%s'); return r.length===1 && /FLOCK\\? HIGH · Wi-Fi probe/.test(r[0].textContent);}" % CAM, 15),
          [x for x in rows(pg) if 'FLOCK' in x][:4])
    check('...the button says "Flock: on" (the probe watch was not asked for); the FLOCK line: monitor mode N/s', pg.evaluate("()=>$('#rb-flock').textContent") == 'Flock: on'
          and wait(pg, "()=>/monitor mode \\d+\\/s/.test($('#fl-sum').textContent)", 6), pg.evaluate("()=>[$('#rb-flock').textContent, $('#fl-sum').textContent]"))
    pg.screenshot(path=SHOT + '13-monitor-flock-854.png')
    pg.evaluate("()=>activate($('#rb-flock'))")
    o = menu_opts(pg)
    check("the menu: start the probe watch (shares monitor mode), weak signs, Flock off", o == ["Start the probe watch (shares Monitor's monitor mode)", 'Weak signs: shown, grey (hide them)', 'Flock off'], o)
    menu_pick(pg, 'Start the probe watch')
    pg.wait_for_timeout(800)
    check('...no question (monitor mode is on already)', not pg.evaluate("()=>$('#modal').classList.contains('on')"))
    check('...the probe watch on: "Flock: on + probe", the same helper (no restart)', wait(pg, "()=>radarFlock.probe_on && $('#rb-flock').textContent==='Flock: on + probe'", 6) and helpers() == 1
          and wait(pg, "()=>/probe watch \\d+\\/s/.test($('#fl-sum').textContent)", 6), (pg.evaluate("()=>$('#fl-sum').textContent"), helpers()))
    # one at a time
    j = act(pg, {'a': 'radar_wifi'})
    check('a Wi-Fi scan is refused: monitor mode (Monitor and the Flock probe watch) has the Wi-Fi', j and not j['ok'] and 'Monitor and the Flock probe watch' in j['msg'], j)
    j = act(pg, {'a': 'radar_motion', 'csi': True})
    check('Sensing is refused', j and not j['ok'] and 'Monitor' in j['msg'], j)
    j = act(pg, {'a': 'sniff', 'mode': 'wifi'})
    check('the Wi-Fi sniffer is refused', j and not j['ok'] and 'is on (the radar)' in j['msg'], j)
    j = act(pg, {'a': 'wa_run', 'action': 'deauth', 'bssid': 'AA:BB:CC:DD:EE:FF', 'secs': 10, 'channel': 6})
    check('the Wi-Fi audit is refused', j and not j['ok'] and 'is on (the radar)' in j['msg'], j)
    j = act(pg, {'a': 'radar_monitor', 'on': 'yes'})
    check('a bad Monitor request is refused', j and not j['ok'] and j['msg'] == 'bad request', j)
    # Monitor off while the probe watch runs: monitor mode stays, the device rows go, the Flock rows stay
    pg.evaluate("()=>activate($('#rb-mon'))")
    check('Monitor off (no question): the WI-FI DEVICE rows go', wait(pg, "()=>!radarMon.on && ![...document.querySelectorAll('#r-list .item')].some(e=>/WI-FI DEVICE/.test(e.textContent))", 8), rows(pg)[:6])
    check('...monitor mode stays for the probe watch; the Flock rows stay; "Monitor: off"', os.path.exists('/sys/class/net/wlan0mon') and helpers() == 1
          and any('FLOCK? HIGH' in x for x in rows(pg)) and pg.evaluate("()=>$('#rb-mon').textContent==='Monitor: off' && !$('#rb-mon').classList.contains('monon')"))
    t = pg.evaluate("()=>$('#toast').textContent")
    check('...the message says so', 'probe watch keeps monitor mode on' in t, t)
    pg.evaluate("()=>activate($('#rb-mon'))")
    pg.wait_for_timeout(800)
    check('Monitor on again: no question (monitor mode is on already), the devices come back', not pg.evaluate("()=>$('#modal').classList.contains('on')")
          and wait(pg, "()=>radarMon.on && [...document.querySelectorAll('#r-list .item')].some(e=>/WI-FI DEVICE/.test(e.textContent))", 8) and helpers() == 1)
    pg.evaluate("()=>activate($('#rb-flock'))")
    o = menu_opts(pg)
    check('the Flock menu: stop the probe watch (Monitor keeps monitor mode)', o[0] == 'Stop the probe watch (Monitor keeps monitor mode)', o)
    menu_pick(pg, 'Stop the probe watch')
    check('...the probe watch off, Monitor on, monitor mode stays', wait(pg, "()=>!radarFlock.probe_on && radarMon.on && $('#rb-flock').textContent==='Flock: on'", 6)
          and os.path.exists('/sys/class/net/wlan0mon') and helpers() == 1)
    pg.evaluate("()=>activate($('#rb-flock'))"); menu_pick(pg, 'Flock off')
    check('Flock off: Monitor stays on, the camera is a WI-FI DEVICE row again', wait(pg, "()=>!radarFlock.on && radarMon.on && [...document.querySelectorAll('#r-list .item')].some(e=>e.dataset.key==='%s' && /WI-FI DEVICE/.test(e.textContent))" % CAM, 8))
    # Monitor off: the Wi-Fi goes back
    pg.evaluate("()=>activate($('#rb-mon'))")
    check('Monitor off: monitor mode off again (it had switched it on), no helper', wait(pg, "()=>!radarMon.on && radarMon.state==='off'", 15) and not os.path.exists('/sys/class/net/wlan0mon') and helpers() == 0,
          (pg.evaluate("()=>radarMon"), helpers()))
    check('...no WI-FI DEVICE rows, "Monitor: off"', not any('WI-FI DEVICE' in x for x in rows(pg)) and pg.evaluate("()=>$('#rb-mon').textContent") == 'Monitor: off')
    # the small screen with Monitor on
    pg.set_viewport_size({'width': 847, 'height': 424}); pg.wait_for_timeout(800)
    pg.evaluate("()=>activate($('#rb-mon'))"); wait(pg, "()=>$('#modal').classList.contains('on')", 3)
    pg.evaluate("()=>$('#m-yes').click()")
    wait(pg, "()=>radarMon.on && radarMon.state==='on'", 15)
    if inj.poll() is not None:
        inj = subprocess.Popen([sys.executable, (REPO + '/test/flock/inject.py'), '60', 'monitor'], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    check('847x424: devices again', wait(pg, "()=>[...document.querySelectorAll('#r-list .item')].some(e=>/WI-FI DEVICE/.test(e.textContent))", 15))
    lay = pg.evaluate("""()=>{const l=$('#r-list').getBoundingClientRect(), pn=$('.rpanel').getBoundingClientRect(), n=$('#r-note').getBoundingClientRect();
        const items=[...document.querySelectorAll('#r-list .item')].filter(e=>{const r=e.getBoundingClientRect(); return r.top>=l.top-1 && r.bottom<=l.bottom+1;}).length;
        const bs=[...document.querySelectorAll('#v-radar .btns:not(.mchips) button')], inside=bs.every(b=>{const r=b.getBoundingClientRect(); return r.right<=pn.right+1 && r.bottom<=pn.bottom+1;});
        return {list:Math.round(l.height), shown:items, noteIn:n.bottom<=pn.bottom+1, inside:inside, btnRows:new Set(bs.map(b=>Math.round(b.getBoundingClientRect().top))).size};}""")
    check('847x424: the list still shows 3+ rows, the buttons and the note inside the panel', lay['shown'] >= 3 and lay['noteIn'] and lay['inside'], lay)
    pg.screenshot(path=SHOT + '14-monitor-on-847.png')
    # the D-pad reaches Monitor
    pg.evaluate("()=>focusEl($('#rb-msens'))"); pg.keyboard.press('ArrowLeft')
    check('the D-pad reaches Monitor (left of Sensitivity on the second row)', pg.evaluate("()=>document.activeElement && document.activeElement.id") == 'rb-mon', pg.evaluate("()=>document.activeElement && document.activeElement.id"))
    pg.keyboard.press('ArrowUp')
    check('...and up from it to the first row', (pg.evaluate("()=>document.activeElement && document.activeElement.id") or '').startswith('rb-'), pg.evaluate("()=>document.activeElement && document.activeElement.id"))
    # leaving the radar stops it (15 s after the page stops asking)
    pg.evaluate("()=>show('home')")
    t0 = time.time()
    while time.time() - t0 < 40 and (helpers() or os.path.exists('/sys/class/net/wlan0mon')):
        time.sleep(1)
    check('leaving the radar: monitor mode stops by itself (about 15-25 s)', not helpers() and not os.path.exists('/sys/class/net/wlan0mon'), round(time.time() - t0))
    check('...and Monitor is off when the radar comes back', not state()['radar']['mon']['on'])
    if inj:
        inj.kill(); inj.wait()
    check('no page errors', not errs, errs[:3])
    b.close()
print('ALL PASS' if ok else 'SOME FAILED'); sys.exit(0 if ok else 1)
