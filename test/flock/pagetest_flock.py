# SPDX-License-Identifier: GPL-3.0-or-later
"""The radar's Flock option on the kit's page sizes (off the kit): the real page server with a presence-listener stub
holding Flock-like devices, and the real digi-flock on the stub monitor interface (a veth) with injected frames.
Flock off: no tags. On (Bluetooth + Wi-Fi addresses): Flock rows first, weak signs grey after them (a switch hides
them), a hidden network on a Flock prefix, address prefixes in the rows, a toast and a tone for a HIGH match, red marks
on the scope, a Flock section on top of the details, the Flock network shown although Wi-Fi is off. The probe watch
is the menu's first choice (job 350).
The probe watch: asks first, monitor mode on, matches only (the phone and the home network never show), its own
details; one at a time (Wi-Fi scan, Sensing, the audit, the sniffer refused); stopping gives the Wi-Fi back.
Run after test/flock/setup_flock.sh (teardown_flock.sh afterwards)."""
import os
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the checkout this test is in
import os, subprocess, sys, time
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
inj = None
with sync_playwright() as p:
    b = p.chromium.launch(); errs = []
    pg = b.new_page(viewport={'width': 854, 'height': 480}, device_scale_factor=1.5)
    pg.on('pageerror', lambda e: errs.append(str(e)))
    pg.on('console', lambda m: errs.append('console: ' + m.text) if m.type == 'error' and 'tile.openstreetmap' not in m.text and 'Failed to load resource' not in m.text else None)
    pg.goto('http://127.0.0.1:8090/#radar'); pg.wait_for_timeout(1500)
    pg.evaluate("()=>{window._tones=0; const f=flockTone; flockTone=()=>{window._tones++; f();};}")
    check('on the radar, the stub corner heard', wait(pg, "()=>view==='radar' && radarDevs.length>=9"), pg.evaluate("()=>radarDevs.length"))
    check('the Flock button: off', pg.evaluate("()=>$('#rb-flock').textContent") == 'Flock: off')
    check('Sound starts off on the radar (job 353)', pg.evaluate("()=>!radarOpts.sound && $('#rb-sound').textContent==='Sound: off'"), pg.evaluate("()=>$('#rb-sound').textContent"))
    pg.evaluate("()=>activate($('#rb-sound'))")
    check('...A turns it on', pg.evaluate("()=>radarOpts.sound && $('#rb-sound').textContent==='Sound: on'"))
    check('the FLOCK line hidden while off', not pg.evaluate("()=>$('#r-flock').classList.contains('on')"))
    check('no Flock tags while off', pg.evaluate("()=>radarDevs.every(d=>!d.fl) && flockItems().length===0"))
    # ---- on: Bluetooth + network names
    pg.evaluate("()=>activate($('#rb-flock'))")
    o = menu_opts(pg)
    check('the menu offers the probe watch first, then Bluetooth + Wi-Fi addresses', o == ['On: probe watch (monitor mode)…', 'On: Bluetooth + Wi-Fi addresses (stays online)'], o)
    menu_pick(pg, 'On: Bluetooth')
    check('Flock on', wait(pg, "()=>radarFlock && radarFlock.on"))
    check('the button: "Flock: on", in red', pg.evaluate("()=>$('#rb-flock').textContent==='Flock: on' && $('#rb-flock').classList.contains('flon')"))
    check('the FLOCK line shows', pg.evaluate("()=>$('#r-flock').classList.contains('on') && $('#r-flock').offsetHeight>10"))
    check('matches come in (the Flock network needs a scan: one within seconds)', wait(pg, "()=>flockItems().length>=4", 20), pg.evaluate("()=>flockItems().map(f=>[f.what,f.s])"))
    fl = pg.evaluate("()=>flockItems().map(f=>[f.what,f.s,f.lv])")
    check('strongest first: the "Penguin" advert with the maker ID, near the Flock network (35+45+20 = 100), HIGH', fl and fl[0][1] == 100 and fl[0][2] == 'high' and 'Penguin' in fl[0][0], fl)
    check('then the Flock-AB12CD network 72 HIGH (Flock- + 6 hex), the Raven services 65 HIGH, the battery name 55 PROBABLE',
          [(x[1], x[2]) for x in fl[1:4]] == [(72, 'high'), (65, 'high'), (55, 'probable')] and 'Flock-AB12CD' in fl[1][0], fl)
    check('the weak Raven-range service gets the Wi-Fi bonus too (40, probable)', any(x[1] == 40 for x in fl), fl)
    check('the hidden network on a Flock prefix: 40, probable', any(x[1] == 40 and x[0] == 'hidden Wi-Fi network' for x in fl), fl)
    r = rows(pg)
    nw = len(pg.evaluate("()=>flockItems(true)"))
    check('Flock rows first: the strong ones, then the weak ones (grey)', all('FLOCK?' in x and 'LOW' not in x for x in r[:len(fl)])
          and all('FLOCK? LOW' in x for x in r[len(fl):len(fl) + nw]) and not any('FLOCK?' in x for x in r[len(fl) + nw:]) and nw >= 1, r[:9])
    check('HomeNet (a Flock prefix only: 20) is a weak row, not a strong one', not any('HomeNet' in x for x in r[:len(fl)]) and any('FLOCK? LOW' in x and 'HomeNet' in x for x in r))
    check('rows carry the address prefix (the hidden network: 70:C9:4E)', any('hidden Wi-Fi network · 70:C9:4E' in x for x in r), [x for x in r if 'hidden' in x])
    check('...and the FLOCK line counts the weak ones', 'weak (grey)' in pg.evaluate("()=>$('#fl-sum').textContent"), pg.evaluate("()=>$('#fl-sum').textContent"))
    check('the FLOCK state: HIGH, red', pg.evaluate("()=>$('#fl-state').textContent==='HIGH' && $('#fl-state').classList.contains('flk')"))
    check('the note under the list: a hint, not proof', pg.evaluate("()=>$('#r-note').textContent").startswith('Flock: a match is a hint'), pg.evaluate("()=>$('#r-note').textContent"))
    check('the Flock network shows although Wi-Fi: off', pg.evaluate("()=>!radarOpts.wifi") and any('Flock-AB12CD' in x for x in r))
    check('a toast announced the strongest match', pg.evaluate("()=>$('#toast').textContent").startswith('Flock? HIGH'), pg.evaluate("()=>$('#toast').textContent"))
    check('a tone for HIGH (Sound on)', pg.evaluate("()=>window._tones") >= 1)
    check('red marks on the scope', wait(pg, "()=>flockDrawn>=4"), pg.evaluate("()=>flockDrawn"))
    n = pg.evaluate("()=>window._tones")
    pg.wait_for_timeout(2500)
    check('no repeat tone for the same matches', pg.evaluate("()=>window._tones") == n)
    pg.screenshot(path=SHOT + '01-flock-on-854.png')
    # the details of the HIGH Bluetooth match
    pg.evaluate("()=>radarDetailOpen(flockItems()[0].key)")
    check('details: the Flock match on top', wait(pg, "()=>$('#r-detail').classList.contains('on') && $('#r-detail h4') && $('#r-detail h4').textContent==='Flock match'"), pg.evaluate("()=>$('#r-detail').textContent.slice(0,160)"))
    t = pg.evaluate("()=>$('#r-detail').textContent")
    check('...level, the signs and the note', 'HIGH (100 of 100)' in t and 'maker ID 0x09C8' in t and 'a hint, not proof' in t, t[:300])
    pg.screenshot(path=SHOT + '02-flock-detail-854.png')
    pg.evaluate("()=>radarDetailClose(false)")
    # ---- the probe watch
    pg.evaluate("()=>activate($('#rb-flock'))")
    o = menu_opts(pg)
    check('the menu: start the probe watch, the weak-signs switch, or Flock off', o == ['Start the probe watch (monitor mode)…', 'Weak signs: shown, grey (hide them)', 'Flock off'], o)
    menu_pick(pg, 'Weak signs')
    check('weak signs hidden: no LOW rows, the FLOCK line says so', wait(pg, "()=>![...document.querySelectorAll('#r-list .item')].some(e=>/FLOCK\\? LOW/.test(e.textContent)) && /weak hidden/.test($('#fl-sum').textContent)", 4),
          pg.evaluate("()=>$('#fl-sum').textContent"))
    pg.evaluate("()=>activate($('#rb-flock'))"); menu_pick(pg, 'Weak signs')
    check('...and shown again', wait(pg, "()=>[...document.querySelectorAll('#r-list .item')].some(e=>/FLOCK\\? LOW/.test(e.textContent))", 4))
    pg.evaluate("()=>activate($('#rb-flock'))")
    menu_pick(pg, 'Start the probe watch')
    check('it asks first', wait(pg, "()=>$('#modal').classList.contains('on')", 3))
    d = pg.evaluate("()=>$('#md').textContent")
    check('...monitor mode, matches only, nothing saved, 60 minutes at most, what keeps the kit online', 'monitor mode' in d and 'keeps only Flock matches' in d
          and 'nothing is saved' in d and '60 minutes' in d and ('stays online through' in d or 'offline meanwhile' in d), d)
    pg.screenshot(path=SHOT + '03-probe-ask-854.png')
    pg.evaluate("()=>$('#m-yes').click()")
    check('the probe watch comes on', wait(pg, "()=>radarFlock.probe.state==='on'", 15), pg.evaluate("()=>radarFlock.probe"))
    check('monitor mode on (the stub veth)', os.path.exists('/sys/class/net/wlan0mon'))
    check('the button: "Flock: on + probe"', pg.evaluate("()=>$('#rb-flock').textContent") == 'Flock: on + probe')
    inj = subprocess.Popen([sys.executable, (REPO + '/test/flock/inject.py'), '40'], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    check('the camera heard by the probe watch: FLOCK? HIGH · Wi-Fi probe, -61 dBm', wait(pg, "()=>[...document.querySelectorAll('#r-list .item')].some(e=>/FLOCK\\? HIGH · Wi-Fi probe/.test(e.textContent) && /-61 dBm/.test(e.textContent))", 15), rows(pg)[:8])
    check('the "Flock Camera net." hotspot: PROBABLE', wait(pg, "()=>[...document.querySelectorAll('#r-list .item')].some(e=>/FLOCK\\? PROBABLE · Wi-Fi network · Flock Camera net\\./.test(e.textContent))", 6), rows(pg)[:8])
    P = pg.evaluate("()=>radarFlock.probe")
    check('the probe watch keeps four matches: camera, hotspot, hidden network, a weak Flock-prefix module', wait(pg, "()=>radarFlock.probe.hits.length===4", 6)
          and sorted(h['s'] for h in pg.evaluate("()=>radarFlock.probe.hits")) == [20, 40, 57, 80], [(h['s'], h['src'], h['p']) for h in pg.evaluate("()=>radarFlock.probe.hits")])
    check('the phone, the home network and ordinary traffic never come in', not any('MyHomeWiFi' in x for x in rows(pg)) and not any(h['p'] in ('7a:12:34', '10:20:30') for h in pg.evaluate("()=>radarFlock.probe.hits")))
    check('the weak Flock-prefix module shows as a grey row: FLOCK? LOW · Wi-Fi traffic · A4:CF:12', any('FLOCK? LOW · Wi-Fi traffic · A4:CF:12' in x for x in rows(pg)), [x for x in rows(pg) if 'LOW' in x])
    check('no toast for weak signs', 'LOW' not in pg.evaluate("()=>$('#toast').textContent"))
    check('the FLOCK line: the probe watch and its frame rate', wait(pg, "()=>/probe watch [1-9][0-9]*\\/s/.test($('#fl-sum').textContent)", 6), pg.evaluate("()=>$('#fl-sum').textContent"))
    t = pg.evaluate("()=>{const P=radarFlock.probe, h=P.hop; P.hop=[1,6,11,149,157]; renderFlock(flockItems()); const t=$('#fl-sum').textContent; P.hop=h; return t;}")
    check('...and, when it hops, every channel it was on (not one sampled channel)', 'hopping 1/6/11/149/157' in t, t)
    check('a toast for the new HIGH match', wait(pg, "()=>$('#toast').textContent.startsWith('Flock? HIGH: Wi-Fi probe')", 6) or pg.evaluate("()=>flockSeen[radarFlock.probe.hits[0].key]===2"), pg.evaluate("()=>$('#toast').textContent"))
    pg.screenshot(path=SHOT + '04-probe-on-854.png')
    pg.evaluate("()=>radarDetailOpen(radarFlock.probe.hits[0].key)")
    check('the probe match\'s details: FLOCK?, the match, how it was heard, signal, address', wait(pg, "()=>!!$('#r-detail .dt') && /^FLOCK\\?/.test($('#r-detail .dt').textContent) && [...document.querySelectorAll('#r-detail h4')].map(h=>h.textContent).join()==='Flock match,Heard,Signal,Address'"),
          pg.evaluate("()=>[...document.querySelectorAll('#r-detail h4')].map(h=>h.textContent)"))
    t = pg.evaluate("()=>$('#r-detail').textContent")
    check('...80 of 100, the wildcard probe and the camera\'s pattern', 'HIGH (80 of 100)' in t and 'wildcard probe' in t and 'pattern' in t, t[:300])
    pg.screenshot(path=SHOT + '05-probe-detail-854.png')
    pg.evaluate("()=>radarDetailClose(false)")
    # one at a time
    j = act(pg, {'a': 'radar_wifi'})
    check('a Wi-Fi scan is refused meanwhile', j and not j['ok'] and 'probe watch' in j['msg'], j)
    j = act(pg, {'a': 'radar_motion', 'csi': True})
    check('Sensing is refused meanwhile', j and not j['ok'] and 'probe watch' in j['msg'], j)
    j = act(pg, {'a': 'wa_run', 'action': 'deauth', 'bssid': 'AA:BB:CC:DD:EE:FF', 'secs': 10, 'channel': 6})
    check('the Wi-Fi audit is refused meanwhile', j and not j['ok'] and 'probe watch' in j['msg'], j)
    j = act(pg, {'a': 'sniff', 'mode': 'wifi'})
    check('the Wi-Fi sniffer is refused meanwhile', j and not j['ok'] and 'probe watch' in j['msg'], j)
    j = act(pg, {'a': 'radar_flock', 'probe': 'yes'})
    check('a bad request is refused', j and not j['ok'] and j['msg'] == 'bad request', j)
    j = act(pg, {'a': 'radar_flock', 'on': True, 'probe': True})
    check('...and one with both settings', j and not j['ok'], j)
    # stop the probe watch: the Wi-Fi goes back (it switched monitor mode on, so it switches it off)
    pg.evaluate("()=>activate($('#rb-flock'))")
    o = menu_opts(pg)
    check('the menu: stop the probe watch, the weak-signs switch, or Flock off', o == ['Stop the probe watch (the Wi-Fi goes back)', 'Weak signs: shown, grey (hide them)', 'Flock off'], o)
    menu_pick(pg, 'Stop the probe watch')
    check('the probe watch stops', wait(pg, "()=>radarFlock.probe.state==='off'", 15), pg.evaluate("()=>radarFlock.probe.state"))
    check('monitor mode off again (it had switched it on)', wait(pg, "()=>true", 1) and not os.path.exists('/sys/class/net/wlan0mon'))
    check('Flock stays on (names + Bluetooth)', pg.evaluate("()=>radarFlock.on && $('#rb-flock').textContent==='Flock: on'"))
    if inj:
        try:
            out = inj.communicate(timeout=10)[0].strip()
        except subprocess.TimeoutExpired:
            inj.kill(); out = 'killed'
        print('injector:', out)
    # the small screen, Flock on
    pg.set_viewport_size({'width': 847, 'height': 424}); pg.wait_for_timeout(1200)
    lay = pg.evaluate("""()=>{const l=$('#r-list').getBoundingClientRect(), pn=$('.rpanel').getBoundingClientRect(), n=$('#r-note').getBoundingClientRect();
        const items=[...document.querySelectorAll('#r-list .item')].filter(e=>{const r=e.getBoundingClientRect(); return r.top>=l.top-1 && r.bottom<=l.bottom+1;}).length;
        return {list:Math.round(l.height), shown:items, noteIn:n.bottom<=pn.bottom+1, btnRows:new Set([...document.querySelectorAll('#v-radar .btns:not(.mchips) button')].map(b=>Math.round(b.getBoundingClientRect().top))).size};}""")
    check('847x424: the list still shows 3+ rows, the note inside the panel', lay['shown'] >= 3 and lay['noteIn'], lay)
    pg.screenshot(path=SHOT + '06-flock-on-847.png')
    # off
    pg.evaluate("()=>activate($('#rb-flock'))")
    menu_pick(pg, 'Flock off')
    check('Flock off: the line hidden, no tags, no marks', wait(pg, "()=>radarFlock && !radarFlock.on && !$('#r-flock').classList.contains('on') && radarDevs.every(d=>!d.fl) && flockDrawn===0"))
    check('...and the Flock network hidden again (Wi-Fi: off)', not any('Flock-AB12CD' in x for x in rows(pg)))
    check('...and the usual note again', pg.evaluate("()=>$('#r-note').textContent").startswith('Distances are rough'), pg.evaluate("()=>$('#r-note').textContent"))
    check('the button: off', pg.evaluate("()=>$('#rb-flock').textContent==='Flock: off' && !$('#rb-flock').classList.contains('flon')"))
    # the D-pad reaches the Flock button
    pg.evaluate("()=>focusEl($('#rb-wifi'))"); pg.keyboard.press('ArrowRight')
    check('the D-pad moves from Wi-Fi to Flock', pg.evaluate("()=>document.activeElement && document.activeElement.id") == 'rb-flock', pg.evaluate("()=>document.activeElement && document.activeElement.id"))
    pg.keyboard.press('Enter')
    check('...and Enter opens its menu', wait(pg, "()=>$('#menu').classList.contains('on')", 3))
    pg.keyboard.press('Escape')
    # the three themes (Orbiter, the default since 12 Dec 2026, Cyber and Terminal): the Flock colours exist in each
    for th in ('orbiter', 'cyber', 'terminal'):
        pg.evaluate("t=>setTheme(t)", th) if pg.evaluate("()=>typeof setTheme==='function'") else None
        col = pg.evaluate("()=>getComputedStyle(document.documentElement).getPropertyValue('--red').trim()")
        check('theme %s: --red set' % th, bool(col), col)
    check('no page errors', not errs, errs[:3])
    b.close()
print('ALL PASS' if ok else 'SOME FAILED'); sys.exit(0 if ok else 1)
