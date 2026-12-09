# SPDX-License-Identifier: GPL-3.0-or-later
"""Job 367 (off the kit): Web Access over Ethernet, in a real browser, through the companion's real follow-the-links mode
(digi-phone-web with no --bind, as kali) on the container's own wired interface. It finds where it serves from
serving.json, then: only the Ethernet and phone-link addresses (never Wi-Fi) are listed; the Ethernet one is HTTPS with
the kit's own certificate (verified against that certificate); closed -> the off page; open -> a laptop browser (desktop
Chromium, accepting the kit's certificate once) pairs with the code from the kit's screen, logs in with the password and
gets full Spectral; the pass cookie is Secure; the kit's own token never reaches it; a command works; the kit's Settings
shows "Web Access" with the HTTPS address. Run after test/flock/setup_flock.sh and with the companion running."""
import os
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the checkout this test is in
import hashlib, http.client, json, os, re, ssl, subprocess, sys, time, urllib.request
from playwright.sync_api import sync_playwright
RUN, STATE = '/run/digitalis-phone', '/var/lib/digitalis-phone'
PWD = 'ethernet-pass-1'
ok = True
def check(n, c, i=''):
    global ok; ok = ok and bool(c); print(('PASS ' if c else 'FAIL ') + n + (' ' + str(i) if i != '' else ''))
def window(secs):
    if secs > 0:
        os.system("sudo -u kali sh -c 'echo {\\\"until\\\": %d} > %s/remote.json'" % (int(time.time()) + secs, RUN))
    else:
        os.system("sudo -u kali rm -f %s/remote.json" % RUN)

for _ in range(20):                                     # the companion writes where it serves
    try:
        links = json.load(open(RUN + '/serving.json'))['links']
        if any(l['url'].startswith('https://') for l in links):
            break
    except (OSError, ValueError, KeyError):
        pass
    time.sleep(0.5)
print('serving:', links)
eth = [l for l in links if l['url'].startswith('https://')]
check('the companion found the wired interface and serves it over HTTPS', eth and eth[0]['via'].startswith('Ethernet'))
url = eth[0]['url']; host = url.split('://', 1)[1]; ip = host.split(':')[0]
wifi = [l for l in links if 'wl' in l['via']]
check('nothing on Wi-Fi in what it serves', not wifi)
cert = STATE + '/tls-cert.pem'                          # what the kit's web server presents
ca = STATE + '/tls-ca.pem'                              # what a device installs to trust it (review, 9 Dec 2026: two certificates)
check('the kit\'s certificate exists; its key is 0600', os.path.exists(cert) and oct(os.stat(STATE + '/tls-key.pem').st_mode)[-3:] == '600')
check('the certificate to install exists, and the key that made it does not',
      os.path.exists(ca) and sorted(f for f in os.listdir(STATE) if f.endswith('key.pem')) == ['tls-key.pem'], sorted(os.listdir(STATE)))
san = re.findall(r'IP Address:([0-9.]+)', subprocess.run(['openssl', 'x509', '-in', cert, '-noout', '-ext', 'subjectAltName'], capture_output=True, text=True).stdout)
check('the certificate carries the Ethernet IP in its SAN (a trusted install needs it)', ip in san, (ip, san))
ctx = ssl.create_default_context(cafile=ca); ctx.check_hostname = False
# the real feature: a device that trusts the certificate verifies the kit's HTTPS by its IP, with hostname checking ON (no warning)
vctx = ssl.create_default_context(cafile=ca)
try:
    vc = http.client.HTTPSConnection(ip, 8090, context=vctx, timeout=10); vc.request('GET', '/', headers={'Host': host}); vr = vc.getresponse(); vr.read(); vc.close()
    trusted_ok = vr.status in (200, 503)
except Exception as e:
    trusted_ok = False; print('trusted-connect error:', e)
check('trusting the installed certificate, the IP verifies with no browser warning', trusted_ok)
def get(path, headers=None):
    c = http.client.HTTPSConnection(ip, 8090, context=ctx, timeout=10)
    c.request('GET', path, headers=dict({'Host': host}, **(headers or {}))); r = c.getresponse(); b = r.read(); c.close()
    return r.status, dict(r.getheaders()), b

os.system('sudo -u kali /usr/bin/python3 /usr/local/sbin/digi-phone-web --forget >/dev/null')
os.system('sudo rm -f %s/adminpass.json' % STATE)
window(0)
st, h, b = get('/')
check('Web Access closed: the off page over HTTPS (verified against the kit\'s own certificate)', st == 200 and b'Web Access is' in b and h.get('X-Phone-Access') == 'off')
# the certificate endpoints answer even while Web Access is closed, so a device can install before pairing
cst, ch, cb = get('/cert.pem')
check('/cert.pem downloads the certificate to install with access off', cst == 200 and cb == open(ca, 'rb').read() and b'PRIVATE KEY' not in cb and 'attachment' in (ch.get('Content-Disposition') or ''), (cst, ch.get('Content-Disposition')))
hst, _hh, hb = get('/cert')
check('/cert is the install help page (per-platform steps) with access off', hst == 200 and b'Trust this kit' in hb and b'Certificate Trust Settings' in hb and b'CA certificate' in hb, hst)
window(3600)
st, h, b = get('/')
check('Web Access open: the pairing page', st == 200 and b'Show a code on the kit' in b)

for k in ('NO_PROXY', 'no_proxy'):   # the headless browser sends https:// through the container's agent proxy (from the env); the kit's own address is local
    os.environ[k] = ','.join(filter(None, [os.environ.get(k, ''), ip]))
with sync_playwright() as pw:
    br = pw.chromium.launch(); errs = []
    kitpg = br.new_page(viewport={'width': 854, 'height': 480})
    kitpg.goto('http://127.0.0.1:8090/#kit'); kitpg.wait_for_timeout(1500)
    ctxb = br.new_context(viewport={'width': 1280, 'height': 800}, ignore_https_errors=True)   # a laptop: accept the kit's certificate once
    pg = ctxb.new_page(); pg.on('pageerror', lambda e: errs.append(str(e)))
    pg.goto(url + '/'); pg.wait_for_timeout(600)
    pg.click('#show'); pg.wait_for_timeout(900)
    code = json.load(open(RUN + '/pair.json'))['code']
    kitpg.wait_for_timeout(1500)
    ban = kitpg.evaluate("() => [getComputedStyle($('#pairban')).display, $('#pairban').textContent]")
    check('the kit\'s own screen shows the code (now "PAIRING ... phone or computer")', ban[0] == 'block' and code[:3] + ' ' + code[3:] in ban[1]
          and 'PAIRING' in ban[1] and 'computer' in ban[1], ban)
    pg.fill('#code', code); pg.wait_for_timeout(2500)
    check('paired over Ethernet -> the login page', pg.evaluate("() => !!document.getElementById('go') && !document.querySelector('#v-home')"))
    pg.fill('#pw', PWD); pg.fill('#pw2', PWD); pg.click('#go'); pg.wait_for_timeout(3000)
    check('created the password -> full Spectral in the laptop browser', pg.evaluate("() => !!document.querySelector('#v-home') && document.documentElement.classList.contains('phone')"))
    ck = [c for c in ctxb.cookies() if c['name'] == 'spt']
    check('the pass cookie: Secure, HttpOnly, SameSite=Strict', ck and ck[0]['secure'] and ck[0]['httpOnly'] and ck[0]['sameSite'] == 'Strict', [{k: v for k, v in c.items() if k != 'value'} for c in ck])
    kit_tok = re.search(r'name="digi-token" content="([0-9a-f]+)"', urllib.request.urlopen(urllib.request.Request('http://127.0.0.1:8090/', headers={'Host': '127.0.0.1:8090'})).read().decode()).group(1)
    check('the kit\'s own token never reaches the Ethernet browser', kit_tok not in pg.content())
    r = pg.evaluate("async () => { const r = await fetch('/api/do', {method: 'POST', headers: {'Content-Type': 'application/json', 'X-Digi-Token': 'phone'}, body: JSON.stringify({a: 'radar_wifi', on: false})}); return [r.status, await r.json()]; }")
    check('a command from the Ethernet browser reaches the kit', r[0] == 200 and 'not from' not in (r[1].get('msg') or ''), r)
    audio = pg.evaluate("async () => { const r = await fetch('/api/audio', {cache:'no-store'}); try{await r.body?.cancel();}catch(e){} return [r.status, r.headers.get('content-type')]; }")
    check('audio endpoint reachable over Web Access (503 receiver off, or 200 audio)', audio[0] in (200, 503), audio)
    tile = pg.evaluate("async () => { const r = await fetch('/tiles/8/53/97.png', {cache:'no-store'}); const b = await r.blob(); return [r.status, r.headers.get('content-type'), b.size]; }")
    check('map tiles proxy over Web Access (/tiles -> the kit, PNG)', tile[0] == 200 and (tile[1] or '').startswith('image/') and tile[2] > 0, tile)
    pg.screenshot(path=(REPO + '/test/phone/shots/367-ethernet-laptop.png'))
    # the kit's Settings: Web Access, with the HTTPS address
    kitpg.evaluate("() => show('kit')"); kitpg.wait_for_timeout(2500)
    kitpg.evaluate("() => focusEl(document.getElementById('kr-phone'))"); kitpg.wait_for_timeout(500)
    head = kitpg.evaluate("() => [...document.querySelectorAll('#v-kit h2')].map(e => e.textContent)")
    hint = kitpg.inner_text('#kv-phone-urls'); val = kitpg.inner_text('#kv-phone')
    check('kit Settings: a "Web Access" section, the row says on with the time left', 'Web Access' in head and val.startswith('on'), (head, val))
    check('kit Settings: shows the HTTPS address to type', url in hint and 'Ethernet' in hint, hint)
    def fp(path):
        return ':'.join('%02X' % b for b in hashlib.sha256(ssl.PEM_cert_to_DER_cert(open(path).read())).digest())
    fpr, fpi = fp(cert), fp(ca)
    seen = pg.evaluate("() => location.protocol")   # the laptop page itself is on https
    check('kit Settings: the page certificate\'s SHA-256 (first 8 bytes) to check the browser\'s one-time accept',
          fpr[:23] in hint and fpr[:26] not in hint and seen == 'https:', (fpr[:23], hint[-160:]))
    check('kit Settings: and the SHA-256 of the certificate to install', fpi[:23] in hint and fpi[:26] not in hint, (fpi[:23], hint[-160:]))
    check('kit Settings: points to the install page to stop the warning (the HTTPS address + /cert)',
          'install the kit certificate' in hint and (url + '/cert') in hint, hint[-160:])
    kitpg.screenshot(path=(REPO + '/test/phone/shots/367-kit-settings.png'))
    kitpg.evaluate("() => { const e = $('#kr-phone'); focusEl(e); activate(e); }"); kitpg.wait_for_timeout(700)
    q = kitpg.inner_text('#mq2'); d = kitpg.inner_text('#md2')
    check('the menu (on) is titled Web Access: time left, on the chosen adapters', q == 'Web Access' and d.startswith('On, ') and 'chosen adapters' in d, (q, d[:90]))
    kitpg.screenshot(path=(REPO + '/test/phone/shots/367-kit-menu-on.png'))
    kitpg.keyboard.press('Escape'); kitpg.wait_for_timeout(300)
    # adapter selection (job 372): the two dropdowns under Settings, each an adapter + its address; the choice round-trips to the companion
    a1 = kitpg.inner_text('#kv-adapter1'); a2 = kitpg.inner_text('#kv-adapter2')
    check('kit Settings: Adapter 1 shows the Ethernet adapter and its address', 'eth0' in a1 and ip in a1, (a1, a2))
    check('kit Settings: Adapter 2 is Off by default (only one adapter here)', a2 == 'Off', a2)
    pr = kitpg.evaluate("() => (typeof st !== 'undefined' && st.phone_remote) || {}")
    check('state: the candidate adapters and the two chosen slots are exposed',
          any(x['ifc'] == 'eth0' for x in (pr.get('adapters') or [])) and (pr.get('slots') or [''])[0] == 'eth0', (pr.get('slots'), [x.get('ifc') for x in (pr.get('adapters') or [])]))
    kitpg.evaluate("() => { const e = $('#kr-adapter1'); focusEl(e); activate(e); }"); kitpg.wait_for_timeout(600)
    choices = kitpg.evaluate("() => [...document.querySelectorAll('#mch button')].map(b => b.textContent)")
    check('Adapter 1 menu: lists Off and the Ethernet adapter with its address', any(c == 'Off' for c in choices) and any('eth0' in c and ip in c for c in choices), choices)
    kitpg.keyboard.press('Escape'); kitpg.wait_for_timeout(300)
    kitpg.evaluate("() => act({a: 'phone_adapters', slots: ['', 'eth0']})"); kitpg.wait_for_timeout(4500)   # move eth0 to slot 2 (keeps it served); proves the round-trip
    sel = json.load(open('/var/lib/digitalis-phone/adapters.json'))
    check('phone_adapters: the command wrote the companion\'s selection file', sel.get('slots') == ['', 'eth0'], sel)
    pr2 = kitpg.evaluate("() => (typeof st !== 'undefined' && st.phone_remote) || {}")
    check('phone_adapters: the new selection came back through the companion into the kit state', (pr2.get('slots') or []) == ['', 'eth0'], pr2.get('slots'))
    kitpg.evaluate("() => act({a: 'phone_adapters', slots: ['eth0', '']})"); kitpg.wait_for_timeout(2000)   # restore the default order
    # closing Web Access sends the open laptop page to the off page by itself
    window(0); pg.wait_for_timeout(5000)
    check('Web Access closed while in use: the laptop page goes to the off page by itself', b'Web Access is' in pg.content().encode())
    kitpg.wait_for_timeout(2500); kitpg.evaluate("() => { const e = $('#kr-phone'); focusEl(e); activate(e); }"); kitpg.wait_for_timeout(700)
    q = kitpg.inner_text('#mq2'); d = kitpg.inner_text('#md2')
    check('the menu (off) says what opening does, and that Ethernet asks once for the kit\'s certificate', q == 'Web Access' and d.startswith('Off.') and 'certificate' in d, (q, d[:90]))
    kitpg.screenshot(path=(REPO + '/test/phone/shots/367-kit-menu.png'))
    kitpg.keyboard.press('Escape'); kitpg.wait_for_timeout(2500)   # let a state poll + render land so the row text catches up to the off state
    check('kit Settings (off): the row says off and the hint lists the addresses', kitpg.inner_text('#kv-phone').startswith('off')
          and url in kitpg.inner_text('#kv-phone-urls'), (kitpg.inner_text('#kv-phone'), kitpg.inner_text('#kv-phone-urls')))
    check('no page errors', not errs, errs[:3])
    br.close()
window(0)
print('ALL PASS' if ok else 'SOME FAILED'); sys.exit(0 if ok else 1)
