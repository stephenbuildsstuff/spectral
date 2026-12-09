# SPDX-License-Identifier: GPL-3.0-or-later
"""Job 364 (off the kit): the phone's two gates and full access in a real browser, through digi-phone-web (bound to
127.0.0.2 here) with the cloud test kit's page server behind it. As an iPhone 13: no pass -> the pairing page and no
data; pair -> the LOGIN page (not Spectral); no password set -> create one from the phone -> Spectral; a second phone,
password now set -> wrong password refused, right one -> Spectral; the phone layer, the kit's token never on the phone,
the page compressed, the pairing code stripped from state; full parity (a previously-blocked command is forwarded, no
'not from the phone'); the refusals that remain (host/origin/token, a not-logged-in phone); every screen fits portrait
and landscape; the touch bar. Screenshots in shots/. Run after test/flock/setup_flock.sh and the phone server."""
import os
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the checkout this test is in
import gzip, json, os, re, sys, time, urllib.error, urllib.request
from playwright.sync_api import sync_playwright
P = 'http://127.0.0.2:8090'
SHOT = (REPO + '/test/phone/shots/')
PAIR = '/run/digitalis-phone/pair.json'
PWD = 'test-phone-pass-1'
ok = True
def check(n, c, i=''):
    global ok; ok = ok and bool(c); print(('PASS ' if c else 'FAIL ') + n + (' ' + str(i) if i != '' else ''))
def raw(path, data=None, headers=None, method=None):
    r = urllib.request.Request(P + path, data=data, headers=dict({'Host': '127.0.0.2:8090'}, **(headers or {})), method=method)
    try:
        with urllib.request.urlopen(r, timeout=10) as f:
            return f.status, dict(f.headers), f.read()
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), e.read()
os.system('sudo -u kali /usr/bin/python3 /usr/local/sbin/digi-phone-web --forget >/dev/null')
os.system('sudo rm -f /var/lib/digitalis-phone/adminpass.json')   # fresh: test the create-a-password path

# the access window (job 366): closed by default -> only the off page; then open it for the rest of the test
os.system("sudo -u kali sh -c 'rm -f /run/digitalis-phone/remote.json'")
st, h, body = raw('/')
check('access off: the off page, no Spectral, no pairing', st == 200 and b'Web Access is' in body and b'Show a code' not in body and h.get('X-Phone-Access') == 'off')
check('access off: API and pairing refused (503)', raw('/api/state')[0] == 503 and raw('/pair/start', b'{}', {'Content-Type': 'application/json'})[0] == 503)
os.system("sudo -u kali sh -c 'echo {\\\"until\\\": %d} > /run/digitalis-phone/remote.json'" % (int(time.time()) + 7200))

# without a pass
st, h, body = raw('/')
st, h, body = raw('/')
check('no pass: the pairing page, nothing of Spectral', st == 200 and b'Show a code on the kit' in body and b'digi-token' not in body)
check('...and no data either (401)', raw('/api/state')[0] == 401 and raw('/api/meta')[0] == 401 and
      raw('/api/do', b'{"a":"quiet"}', {'Content-Type': 'application/json', 'X-Digi-Token': 'phone'})[0] == 401)
check('a wrong Host is refused (DNS rebinding)', raw('/', headers={'Host': 'evil.example:8090'})[0] == 403)

def pair_phone(ctx, pg):
    """Pair a fresh browser phone: returns once it is on the login page."""
    pg.goto(P + '/'); pg.wait_for_timeout(400)
    pg.click('#show'); pg.wait_for_timeout(700)
    code = json.load(open(PAIR))['code']
    pg.fill('#code', code); pg.wait_for_timeout(2200)
    return code

with sync_playwright() as pw:
    b = pw.chromium.launch(); errs = []
    kitpg = b.new_page(viewport={'width': 854, 'height': 480}, device_scale_factor=1.5)
    kitpg.goto('http://127.0.0.1:8090/#home'); kitpg.wait_for_timeout(1500)

    # ---- phone 1: pair, see the code on the kit, then CREATE the password ----
    ctx = b.new_context(**pw.devices['iPhone 13'])
    pg = ctx.new_page(); pg.on('pageerror', lambda e: errs.append(str(e)))
    pg.goto(P + '/'); pg.wait_for_timeout(500)
    pg.screenshot(path=SHOT + '364-pair-1.png')
    pg.click('#show'); pg.wait_for_timeout(800)
    code = json.load(open(PAIR))['code']
    check('"Show a code": a 6-digit code for 2 minutes, in the kit\'s run folder', re.fullmatch(r'\d{6}', code) and json.load(open(PAIR))['until'] - time.time() > 100)
    kitpg.wait_for_timeout(1500)
    ban = kitpg.evaluate("() => [getComputedStyle($('#pairban')).display, $('#pairban').textContent]")
    check('the kit\'s own screen shows the code, big', ban[0] == 'block' and code[:3] + ' ' + code[3:] in ban[1] and 'PAIRING' in ban[1], ban)
    pg.fill('#code', '000000' if code != '000000' else '111111'); pg.click('#pair'); pg.wait_for_timeout(700)
    check('a wrong code: refused, tries left said', 'tries left' in pg.inner_text('#msg'), pg.inner_text('#msg'))
    pg.fill('#code', code); pg.wait_for_timeout(2500)
    # paired -> should now be on the LOGIN page, not Spectral
    check('paired: the login page appears, not Spectral yet', pg.evaluate("() => !document.querySelector('#v-home') && !!document.getElementById('go')"))
    pg.screenshot(path=SHOT + '364-login-create.png')
    lead = pg.inner_text('#lead')
    check('no password set: the page offers to create one', 'create one' in lead.lower() or 'no password' in lead.lower(), lead)
    pg.fill('#pw', 'short'); pg.fill('#pw2', 'short'); pg.click('#go'); pg.wait_for_timeout(500)
    check('a too-short password: refused', 'least 8' in pg.inner_text('#msg'), pg.inner_text('#msg'))
    pg.fill('#pw', PWD); pg.fill('#pw2', PWD); pg.click('#go'); pg.wait_for_timeout(2500)
    check('create the password: Spectral opens, full access', pg.evaluate("() => !!document.querySelector('#v-home') && document.documentElement.classList.contains('phone')"))
    cookies = ctx.cookies()
    check('the pass: an HttpOnly, SameSite=Strict cookie for a year', any(c['name'] == 'spt' and c['httpOnly'] and c['sameSite'] == 'Strict'
          and c['expires'] - time.time() > 360 * 86400 for c in cookies), cookies)
    tok = next(c['value'] for c in cookies if c['name'] == 'spt')
    stored = json.load(open('/var/lib/digitalis-phone/tokens.json'))
    check('the kit keeps only the pass\'s SHA-256, marked full', tok not in json.dumps(stored) and any(isinstance(v, dict) and v.get('full') for v in stored.values()), list(stored.values()))
    check('a kit password hash is stored (0600), never the password', os.path.exists('/var/lib/digitalis-phone/adminpass.json')
          and oct(os.stat('/var/lib/digitalis-phone/adminpass.json').st_mode)[-3:] == '600' and PWD not in open('/var/lib/digitalis-phone/adminpass.json').read())

    # ---- the dressed page: kit token out, phone layer in, compressed ----
    kit_tok = re.search(r'name="digi-token" content="([0-9a-f]+)"', urllib.request.urlopen(urllib.request.Request('http://127.0.0.1:8090/', headers={'Host': '127.0.0.1:8090'})).read().decode()).group(1)
    page = pg.content()
    check('the kit\'s own token never reaches the phone', kit_tok not in page and 'content="phone"' in page)
    C = {'Cookie': 'spt=' + tok}
    st, h, body = raw('/', headers=dict(C, **{'Accept-Encoding': 'gzip'}))
    full = gzip.decompress(body)
    check('the page goes compressed (Bluetooth): %d KB for %d KB' % (len(body) // 1024, len(full) // 1024), h.get('Content-Encoding') == 'gzip' and len(body) < len(full) / 2.5)
    s_ph = json.loads(raw('/api/state', headers=C)[2])
    check('no pairing code in the phone\'s state', 'pair' not in s_ph)

    # ---- full parity (no transmit): a previously-blocked command is forwarded, not refused by the phone server ----
    def do(o, token='phone', cookie=C):
        hh = dict({'Content-Type': 'application/json', 'X-Digi-Token': token}, **(cookie or {}))
        st, h, body = raw('/api/do', json.dumps(o).encode(), hh)
        try:
            return st, json.loads(body)
        except ValueError:
            return st, body
    st1, j1 = do({'a': 'radar_wifi', 'on': True}); do({'a': 'radar_wifi', 'on': False})
    check('an allowed command reaches the kit', st1 == 200 and 'not from the phone' not in (j1.get('msg') or ''), j1)
    st2, j2 = do({'a': 'wireshark'})      # was refused by the phone layer before; full parity forwards it (the kit decides)
    check('full parity: a once-blocked command is forwarded, not refused by the phone', st2 == 200 and 'not from the phone' not in (j2.get('msg') or ''), j2)
    check('a command with the kit\'s real token but no "phone" header: refused', do({'a': 'quiet'}, token=kit_tok)[0] == 403)
    check('a command from another origin: refused', raw('/api/do', b'{"a":"quiet"}', dict(C, **{'Content-Type': 'application/json', 'X-Digi-Token': 'phone', 'Origin': 'http://evil.example'}))[0] == 403)
    check('a path the phone has no use for: 404', raw('/etc/passwd', headers=C)[0] == 404)

    # ---- phone 2: password now set -> the login (enter) path, wrong then right ----
    ctx2 = b.new_context(**pw.devices['iPhone 13'])
    pg2 = ctx2.new_page(); pg2.on('pageerror', lambda e: errs.append(str(e)))
    pair_phone(ctx2, pg2)
    check('phone 2 paired: the login page asks for the password (no create)', pg2.evaluate("() => !!document.getElementById('go') && getComputedStyle(document.getElementById('confirmwrap')).display === 'none'"))
    # a not-logged-in phone's command is refused with login:true
    tok2 = next(c['value'] for c in ctx2.cookies() if c['name'] == 'spt')
    st3, j3 = do({'a': 'quiet'}, cookie={'Cookie': 'spt=' + tok2})
    check('a paired-but-not-logged-in phone: command refused, sent to log in', st3 == 200 and j3.get('login') is True, j3)
    pg2.fill('#pw', 'the-wrong-password'); pg2.click('#go'); pg2.wait_for_timeout(700)
    check('phone 2 wrong password: refused', 'wrong password' in pg2.inner_text('#msg').lower(), pg2.inner_text('#msg'))
    pg2.fill('#pw', PWD); pg2.click('#go'); pg2.wait_for_timeout(2500)
    check('phone 2 right password: Spectral opens', pg2.evaluate("() => !!document.querySelector('#v-home') && document.documentElement.classList.contains('phone')"))
    ctx2.close()

    # ---- every screen fits, portrait then landscape; the touch bar ----
    views = ['home', 'listen', 'scan', 'radar', 'police', 'adsb', 'ais', 'sat', 'sensors', 'aprs', 'mesh', 'wifi', 'net', 'kit']
    for orient, dev in (('portrait', 'iPhone 13'), ('landscape', 'iPhone 13 landscape')):
        c2 = b.new_context(**pw.devices[dev]); c2.add_cookies([{'name': 'spt', 'value': tok, 'url': P}])
        p2 = c2.new_page(); p2.on('pageerror', lambda e: errs.append(str(e)))
        p2.goto(P + '/'); p2.wait_for_timeout(1500)
        bad = []
        for v in views:
            p2.evaluate("v => show(v)", v); p2.wait_for_timeout(1200 if v != 'radar' else 2500)
            p2.screenshot(path=SHOT + '364-%s-%s.png' % (orient, v))
            m = p2.evaluate("""() => { const W = innerWidth, bar = document.getElementById('pbar').getBoundingClientRect(),
                main = document.querySelector('main').getBoundingClientRect(), hdr = document.querySelector('header').getBoundingClientRect();
                return {W, H: innerHeight, sw: document.documentElement.scrollWidth, barTop: bar.top, barBottom: bar.bottom, mainTop: main.top, mainBottom: main.bottom, hdr: hdr.bottom}; }""")
            if m['sw'] > m['W'] + 1 or m['mainTop'] < m['hdr'] - 1 or m['mainBottom'] > m['barTop'] + 1 or m['barBottom'] > m['H'] + 1:
                bad.append((v, m))
        check('%s: every screen fits the phone\'s width, below the header, above the touch bar' % orient, not bad, bad[:3])
        if orient == 'portrait':
            p2.evaluate("() => show('wifi')"); p2.wait_for_timeout(1000)
            p2.screenshot(path=SHOT + '364-portrait-wifi.png')
            p2.click('#pbar [data-k=home]'); p2.wait_for_timeout(600)
            check('the touch bar\'s Home', p2.evaluate("() => view") == 'home')
            p2.click('#tile-radar'); p2.wait_for_timeout(800)
            check('a tap on a tile opens it', p2.evaluate("() => view") == 'radar')
            p2.click('#pbar [data-k=back]'); p2.wait_for_timeout(600)
            check('Back from a screen: home', p2.evaluate("() => view") == 'home')
        c2.close()
    check('no page errors', not errs, errs[:3])
    b.close()
print('ALL PASS' if ok else 'SOME FAILED'); sys.exit(0 if ok else 1)
