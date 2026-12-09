# SPDX-License-Identifier: GPL-3.0-or-later
"""Job 356 on the kit's page size (off the kit): the radar names makers and models better. The real page server with the
Flock-corner stub listener (AirPods Pro 2 opening their case, a Windows laptop's beacon, a scanned NETGEAR access point
that names itself in WPS) and the real digi-flock in Monitor with injected frames (a TP-Link router answering a probe
with its WPS description, its serial number in the frame). Run after test/flock/setup_flock.sh."""
import os
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the checkout this test is in
import hashlib, json, os, subprocess, sys, time, urllib.request
from playwright.sync_api import sync_playwright
SHOT = (REPO + '/test/flock/shots/')
ok = True
def check(n, c, i=''):
    global ok; ok = ok and bool(c); print(('PASS ' if c else 'FAIL ') + n + (' ' + str(i) if i != '' else ''))
def wait(pg, js, s=12):
    t = time.time()
    while time.time() - t < s:
        if pg.evaluate(js): return True
        pg.wait_for_timeout(250)
    return False
def rows(pg): return pg.evaluate("()=>[...document.querySelectorAll('#r-list .item')].map(e=>e.textContent)")
def state(): return json.loads(urllib.request.urlopen('http://127.0.0.1:8090/api/state?radar=1', timeout=5).read())
inj = None
with sync_playwright() as p:
    b = p.chromium.launch(); errs = []
    pg = b.new_page(viewport={'width': 854, 'height': 480}, device_scale_factor=1.5)
    pg.on('pageerror', lambda e: errs.append(str(e)))
    pg.goto('http://127.0.0.1:8090/#radar'); pg.wait_for_timeout(1500)
    check('on the radar, the stub corner heard', wait(pg, "()=>view==='radar' && radarDevs.length>=11"), pg.evaluate("()=>radarDevs.length"))
    check('AirPods Pro 2 named by their pairing message (not just "AirPods/Beats")', wait(pg, "()=>[...document.querySelectorAll('#r-list .item')].some(e=>/APPLE DEVICE · AirPods Pro 2/.test(e.textContent))", 10), [x for x in rows(pg) if 'APPLE' in x])
    check("a Windows laptop's Connected Devices beacon named (not just \"Microsoft\")", wait(pg, "()=>[...document.querySelectorAll('#r-list .item')].some(e=>/BLUETOOTH · Windows laptop/.test(e.textContent))", 10), [x for x in rows(pg) if 'BLUETOOTH' in x])
    pg.evaluate("()=>activate($('#rb-wifi'))")
    check('Wi-Fi on: the scanned access point shows the model it names itself (WPS)', wait(pg, "()=>[...document.querySelectorAll('#r-list .item')].some(e=>/WI-FI AP · TestNet · R7000/.test(e.textContent))", 12), [x for x in rows(pg) if 'WI-FI' in x])
    key = hashlib.sha1(b'a0:04:60:00:00:01').hexdigest()[:10]
    pg.evaluate("k=>radarDetailOpen(k)", key)
    check('its details: the WPS section with the device type in words, the maker from the new list', wait(pg, "()=>/WPS \\(the access point says\\)/.test($('#r-detail').textContent) && /network equipment: access point/.test($('#r-detail').textContent)"),
          pg.evaluate("()=>$('#r-detail').textContent.slice(0,400)"))
    t = pg.evaluate("()=>$('#r-detail').textContent")
    check('...maker NETGEAR from the address', 'NETGEAR' in t, t[:300])
    pg.screenshot(path=SHOT + '20-scan-wps-detail-854.png')
    pg.evaluate("()=>radarDetailClose(false)")
    # Monitor: the TP-Link router's WPS description from its probe answer
    pg.evaluate("()=>activate($('#rb-mon'))"); wait(pg, "()=>$('#modal').classList.contains('on')", 3)
    pg.evaluate("()=>$('#m-yes').click()")
    check('Monitor on', wait(pg, "()=>radarMon && radarMon.on && radarMon.state==='on'", 15))
    inj = subprocess.Popen([sys.executable, (REPO + '/test/flock/inject.py'), '60', 'monitor'], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    check('Monitor row: WI-FI AP · MyHomeWiFi · Archer C7', wait(pg, "()=>[...document.querySelectorAll('#r-list .item')].some(e=>/WI-FI AP · MyHomeWiFi · Archer C7/.test(e.textContent))", 15), [x for x in rows(pg) if 'WI-FI' in x][:8])
    mkey = hashlib.sha1(b'fl:10:20:30:40:50:60').hexdigest()[:10]
    pg.evaluate("k=>radarDetailOpen(k)", mkey)
    check('its details: the WPS model section (maker, model, number, router)', wait(pg, "()=>/Model \\(the access point says, WPS\\)/.test($('#r-detail').textContent)"), pg.evaluate("()=>$('#r-detail').textContent.slice(0,300)"))
    t = pg.evaluate("()=>$('#r-detail').textContent")
    check('...TP-Link, Archer C7, 5.0, network equipment: router', all(x in t for x in ('TP-Link', 'Archer C7', '5.0', 'network equipment: router')), t[:400])
    body = t + pg.evaluate("()=>document.body.innerText") + json.dumps(state())
    check("the access point's serial number shows in its details now (stephenbuildsstuff approved, job 358), never in the list or state", 'SERIAL-SECRET-123' in t
          and 'SERIAL-SECRET' not in pg.evaluate("()=>$('#r-list').textContent") + json.dumps(state()))
    pg.screenshot(path=SHOT + '21-monitor-wps-detail-854.png')
    pg.evaluate("()=>radarDetailClose(false)")
    # job 357: an access point on an address it set itself (UniFi-style), and an iPhone-style hotspot
    check('a UniFi-style access point: its row names the maker as a guess (WI-FI AP · AP1 · Ubiquiti?)', wait(pg, "()=>[...document.querySelectorAll('#r-list .item')].some(e=>/WI-FI AP · AP1 · Ubiquiti\\?/.test(e.textContent))", 15),
          [x for x in rows(pg) if 'WI-FI AP' in x][:8])
    pg.evaluate("k=>radarDetailOpen(k)", hashlib.sha1(b'fl:72:d7:9a:00:00:e7').hexdigest()[:10])
    check('...its details: set by the access point itself (not "random: phones"), Ubiquiti with the reason, its vendor tags',
          wait(pg, "()=>/set by the access point itself/.test($('#r-detail').textContent) && /Ubiquiti Inc\\?/.test($('#r-detail').textContent) && /a guess: its address looks made from Ubiquiti's 68:d7:9a block/.test($('#r-detail').textContent) && /Qualcomm Inc\\. \\(chip\\)/.test($('#r-detail').textContent)"),
          pg.evaluate("()=>$('#r-detail').textContent.slice(0,500)"))
    check('...and never "phones change it"', 'phones change it' not in pg.evaluate("()=>$('#r-detail').textContent"))
    pg.screenshot(path=SHOT + '23-ap-own-address-854.png')
    pg.evaluate("()=>radarDetailClose(false)")
    check("an iPhone-style hotspot: Apple, by Apple's tag in its beacons", wait(pg, "()=>[...document.querySelectorAll('#r-list .item')].some(e=>/WI-FI AP · Kit test iPhone · Apple$/.test(e.textContent.replace(/-?\\d+ dBm$/, '').replace(/[\\d.]+ m/, '').trim()))", 10),
          [x for x in rows(pg) if 'iPhone' in x])
    pg.wait_for_timeout(1200)
    pg.screenshot(path=SHOT + '22-models-list-854.png')
    # job 358: everything a device broadcasts about itself, in its details
    pg.evaluate("k=>radarDetailOpen(k)", hashlib.sha1(b'fl:10:20:30:40:50:70').hexdigest()[:10])
    check("an access point's details: its network from its beacons (security, Wi-Fi 6, 80 MHz, US, roaming, up 2 days)",
          wait(pg, "()=>{const t=$('#r-detail').textContent; return /Network \\(its beacons say\\)/i.test(t) && /WPA2\\/WPA3-Personal, CCMP/.test(t) && /Wi-Fi 6/.test(t) && /80 MHz/.test(t) && /802\\.11r/.test(t) && /2 days 3 h/.test(t);}", 12),
          pg.evaluate("()=>$('#r-detail').textContent.slice(0,600)"))
    pg.screenshot(path=SHOT + '24-ap-network-854.png')
    pg.evaluate("()=>radarDetailClose(false)")
    pg.evaluate("k=>radarDetailOpen(k)", hashlib.sha1(b'fl:3c:22:fb:00:00:01').hexdigest()[:10])
    check("a laptop's details: titled by its own name, connected to MyHomeWiFi, its WPS name and maker, Wi-Fi 5",
          wait(pg, "()=>{const t=$('#r-detail').textContent; return /DESKTOP-4F2A/.test((($('#r-detail .dt'))||{}).textContent||'') && /Connected to/i.test(t) && /MyHomeWiFi/.test(t) && /Dell Inc\\./.test(t) && /Wi-Fi 5/.test(t);}", 12),
          pg.evaluate("()=>$('#r-detail').textContent.slice(0,600)"))
    pg.screenshot(path=SHOT + '25-client-detail-854.png')
    pg.evaluate("()=>radarDetailClose(false)")
    pg.evaluate("k=>radarDetailOpen(k)", hashlib.sha1(b'fl:7a:aa:bb:cc:dd:ee').hexdigest()[:10])
    check('a phone\'s details: the networks it asks for (stephenbuildsstuff approved, job 358)', wait(pg, "()=>/SecretHomeNet/.test($('#r-detail').textContent)", 10),
          pg.evaluate("()=>$('#r-detail').textContent.slice(0,400)"))
    pg.evaluate("()=>radarDetailClose(false)")
    check('...but never in the list or the state', 'SecretHomeNet' not in pg.evaluate("()=>$('#r-list').textContent") + json.dumps(state()))
    pg.evaluate("()=>activate($('#rb-mon'))")
    check('Monitor off: monitor mode off again', wait(pg, "()=>!radarMon.on && radarMon.state==='off'", 15) and not os.path.exists('/sys/class/net/wlan0mon'))
    if inj:
        inj.kill(); inj.wait()
    check('no page errors', not errs, errs[:3])
    b.close()
print('ALL PASS' if ok else 'SOME FAILED'); sys.exit(0 if ok else 1)
