# SPDX-License-Identifier: GPL-3.0-or-later
"""Job 364 (off the kit): digi-phone-web's two gates and full access, without a network. Pairing (as in 363); the kit
password for phone login (create, check, PBKDF2 not plaintext, 0600, lockout); a paired phone is NOT full until it logs
in; a full phone's commands are forwarded with the sensitive ones noted (names only); do_GET/do_POST gating with a fake
request (pair page / login page / full parity reads / refusals); --forget; the page dressed for the phone."""
import os
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the checkout this test is in
import importlib.machinery, importlib.util, json, os, sys, tempfile, time, types
ok = True
def check(n, c, i=''):
    global ok; ok = ok and bool(c); print(('PASS ' if c else 'FAIL ') + n + (' ' + str(i) if i != '' else ''))
d = tempfile.mkdtemp()
os.environ.update(DIGI_PHONE_STATE=d + '/state', DIGI_PHONE_RUN=d + '/run', DIGI_PHONE_SHARE=(REPO + '/share/phone'))
loader = importlib.machinery.SourceFileLoader('pw', (REPO + '/bin/digi-phone-web'))
spec = importlib.util.spec_from_loader('pw', loader); W = importlib.util.module_from_spec(spec); loader.exec_module(W)
logs = []
W.log = lambda m: logs.append(m)
LAYER = W.phone_layer()

# ---------------------------------------------------------------- pairing (the first gate, as in job 363)
P = W.Pairing()
okk, secs = P.start()
code = json.load(open(W.PAIR))['code']
check('a code: 6 digits, 2 minutes, written for the kit\'s screen and readable by the kit\'s user only (0600)',
      okk and secs == 120 and len(code) == 6 and code.isdigit() and oct(os.stat(W.PAIR).st_mode)[-3:] == '600')
check('asked again while it shows: the same code', P.start()[0] and json.load(open(W.PAIR))['code'] == code)
wrong = '%06d' % ((int(code) + 1) % 10 ** 6)
r = [P.finish(wrong) for _ in range(4)]
check('4 wrong tries: refused, tries left said', all(not x[0] for x in r) and 'tries left' in r[-1][1], r[-1])
check('the right one on the 5th: paired, the code gone', P.finish(code)[0] and not os.path.exists(W.PAIR))
check('used once only', not P.finish(code)[0])
for i in range(3):
    P.last = 0
    P.start(); c3 = json.load(open(W.PAIR))['code']; w3 = '%06d' % ((int(c3) + 1) % 10 ** 6)
    res = [P.finish(w3) for _ in range(5)]
check('3 codes used up by wrong tries: pairing closed for 15 minutes', 'closed for 15 minutes' in res[-1][1] and P.start()[0] is False, res[-1])
P.locked_until = time.time() - 1; P.last = 0
check('...and open again after', P.start()[0])

# ---------------------------------------------------------------- a pass: paired, but NOT full until it logs in
tok = W.pass_new('iPhone'); C = 'spt=' + tok
check('a fresh pass is paired but not full', W.pass_ok(C) and not W.pass_full(C) and oct(os.stat(W.TOKENS).st_mode)[-3:] == '600')
check('a bad / missing pass: neither paired nor full', not W.pass_ok('spt=short') and not W.pass_ok(None) and not W.pass_full('spt=' + tok[:-2] + 'xx'))

# ---------------------------------------------------------------- the kit password (the second gate)
check('no password set at first', not W.admin_isset())
W.admin_set('field-kit-secret-1')
dd = json.load(open(W.ADMINPASS))
check('set: a PBKDF2 hash, 0600, never plaintext; salt+hash+iters only', W.admin_isset() and W.admin_check('field-kit-secret-1')
      and not W.admin_check('nope') and not W.admin_check('') and 'field-kit-secret-1' not in open(W.ADMINPASS).read()
      and oct(os.stat(W.ADMINPASS).st_mode)[-3:] == '600' and set(dd) == {'salt', 'hash', 'iters'} and dd['iters'] >= 100000)
check('logging in marks the phone full; it persists on the pass', W.mark_full(C) and W.pass_full(C))
# a pass from an older build stored just the kind string as the value; it must still be paired and upgrade cleanly
import hashlib as _hl
legtok = W.secrets.token_urlsafe(32)
with W.lock:
    _leg = W._load(); _leg[_hl.sha256(legtok.encode()).hexdigest()] = 'iPhone'; W._save(_leg)
CLG = 'spt=' + legtok
check('a legacy pass (value was just the kind) is paired, not full, and upgrades to full cleanly',
      W.pass_ok(CLG) and not W.pass_full(CLG) and W.mark_full(CLG) and W.pass_full(CLG))

# ---------------------------------------------------------------- login lockout
L = W.Login()
for _ in range(W.LOGIN_TRIES):
    L.wrong()
check('%d wrong logins in a row: login locked' % W.LOGIN_TRIES, L.locked() > 0)
L.locked_until = time.time() - 1; L.ok()
check('...open again after the wait; a right login clears the count', L.locked() == 0 and L.fails == 0)

# ---------------------------------------------------------------- note_line: sensitive actions logged by name only
check('an audit (transmit) run is noted by its tool name', W.note_line({'a': 'wa_run', 'action': 'deauth'}) == 'audit (transmit) run: deauth')
check('the receiver\'s network audio / remote are noted', W.note_line({'a': 'lcmd', 'c': {'cmd': 'stream'}}) == 'receiver stream control'
      and W.note_line({'a': 'lcmd', 'c': {'cmd': 'remote'}}) == 'receiver remote control')
check('a routine receiver command is not noted', W.note_line({'a': 'lcmd', 'c': {'cmd': 'set'}}) is None)
check('transmit / destructive / vault / lab actions are noted', all(W.note_line({'a': x}) for x in
      ('wa_stop', 'sniff', 'sniff_stop', 'monitor', 'net_scan', 'net_vault', 'net_lab', 'rec_del', 'sat_del', 'wireshark', 'kismet_page')))
check('a routine control is not noted (full parity: nothing to flag)', W.note_line({'a': 'tune'}) is None
      and W.note_line({'a': 'fav'}) is None and W.note_line({'a': 'listen'}) is None and W.note_line('x') is None)

# ---------------------------------------------------------------- end to end: do_GET / do_POST with a fake request
calls = []
class FakeKit:
    token = 'kittok'
    def page(self):
        return 200, (b'<html><head><meta name="viewport" content="width=device-width, initial-scale=1">\n'
                     b'<meta name="digi-token" content="0123456789abcdef0123456789abcdef"></head><body>x</body></html>')
    def request(self, method, path, *a, **k):
        if path.startswith('/api/state'):
            return 200, 'application/json', json.dumps({'pair': {'code': '111111'}, 'x': 1}).encode()
        return 200, 'application/json', b'{"y":2}'
    def act(self, raw):
        calls.append(raw); return 200, 'application/json', b'{"ok":true}'
W.kit = FakeKit()

class Req:
    def __init__(self, path, cookie=None, body=b'', xtoken=None, origin=None, scheme='http'):
        self.path = path
        self.command = 'POST' if (body or path in ('/login',) or path.startswith('/pair')) else 'GET'
        h = {'Host': 'kit:8090', 'User-Agent': 'iPhone'}
        if cookie: h['Cookie'] = cookie
        if xtoken: h['X-Digi-Token'] = xtoken
        if origin: h['Origin'] = origin
        if body: h['Content-Length'] = str(len(body))
        self.headers = h; self._body = body; self.resp = None
        self.server = types.SimpleNamespace(addr='kit', server_address=('kit', 8090), layer=LAYER, scheme=scheme, ifc='test')
    def host_ok(self): return True
    def do_login(self): return W.Handler.do_login(self)     # do_POST dispatches to this on self
    def body(self, limit):
        n = len(self._body); return self._body if 0 <= n <= limit else None
    def send(self, code, body, ctype, extra=None, compress=False):
        self.resp = (code, body, ctype, extra or {}); return None
def GET(path, cookie=None, scheme='http'):
    q = Req(path, cookie, scheme=scheme); W.Handler.do_GET(q); return q.resp
def POST(path, cookie=None, obj=None, xtoken=None, origin=None, scheme='http'):
    q = Req(path, cookie, json.dumps(obj).encode() if obj is not None else b'', xtoken, origin, scheme); W.Handler.do_POST(q); return q.resp

# the access window (job 366): nothing is served while it is closed
def remote_set(secs):
    os.makedirs(os.path.dirname(W.REMOTE), exist_ok=True)
    if secs <= 0:
        try:
            os.unlink(W.REMOTE)
        except FileNotFoundError:
            pass
    else:
        open(W.REMOTE, 'w').write(json.dumps({'until': time.time() + secs}))
remote_set(0)
check('remote_on: closed when there is no window', not W.remote_on())
check('access off: GET / -> the off page, with the off header', GET('/')[0] == 200 and b'Web Access is' in GET('/')[1])
check('access off: GET /api/state -> 503', GET('/api/state')[0] == 503)
check('access off: POST /api/do -> 503 (before any pairing/login)', POST('/api/do', 'spt=x', {'a': 'quiet'}, xtoken='phone')[0] == 503)
remote_set(3600)
check('remote_on: open with a future window', W.remote_on())
open(W.REMOTE, 'w').write(json.dumps({'until': time.time() - 1}))
check('remote_on: a past window is closed', not W.remote_on())
remote_set(3600)                                       # reopen for the rest of the end-to-end checks

# a brand-new paired phone, no password yet: set it up from the phone
W.main(['--forget'])                                   # start clean
os.path.exists(W.ADMINPASS) and os.unlink(W.ADMINPASS)
W.login = W.Login()
tokA = W.pass_new('iPhone'); CA = 'spt=' + tokA
check('GET / unpaired: the pairing page', GET('/')[0] == 200 and b'Show a code on the kit' in GET('/')[1])
check('GET / paired but not full: the login page (not Spectral)', GET('/', CA)[1].find(b'/login/state') >= 0 and b'digi-token' not in GET('/', CA)[1])
sstate = GET('/login/state', CA)
check('GET /login/state: setup needed, not full', json.loads(sstate[1]) == {'setup': True, 'full': False, 'locked': 0}, sstate)
check('login with no password set and create off: told to set one', json.loads(POST('/login', CA, {})[1]).get('setup') is True)
check('create too short: refused', json.loads(POST('/login', CA, {'pw': 'short', 'create': True})[1]).get('ok') is False)
check('create a password from the phone: ok, this phone now full, a password is now set', json.loads(POST('/login', CA, {'pw': 'bootstrap-pw-123', 'create': True})[1]).get('ok') is True
      and W.pass_full(CA) and W.admin_isset())

# a second paired phone must log in with that password
tokB = W.pass_new('iPhone'); CB = 'spt=' + tokB
check('second phone not full yet', W.pass_ok(CB) and not W.pass_full(CB))
check('wrong password: refused, still not full', json.loads(POST('/login', CB, {'pw': 'WRONG'})[1]).get('ok') is False and not W.pass_full(CB))
check('right password: full', json.loads(POST('/login', CB, {'pw': 'bootstrap-pw-123'})[1]).get('ok') is True and W.pass_full(CB))

# login lockout through the handler
tokC = W.pass_new('iPhone'); CC = 'spt=' + tokC
W.login = W.Login()
for _ in range(W.LOGIN_TRIES):
    POST('/login', CC, {'pw': 'still-wrong'})
check('too many wrong passwords: login locked (and says to wait)', 'wait' in json.loads(POST('/login', CC, {'pw': 'bootstrap-pw-123'})[1]).get('msg', '')
      and not W.pass_full(CC))
W.login = W.Login()

# a full phone gets full parity; a not-full phone is sent to log in; sensitive actions are logged
logs.clear(); calls.clear()
check('full phone, GET /: dressed Spectral (kit token out, phone token in)', GET('/', CB)[0] == 200 and b'0123456789abcdef' not in GET('/', CB)[1] and b'content="phone"' in GET('/', CB)[1])
check('full phone, GET /api/sat/img forwarded (was blocked before full parity)', GET('/api/sat/img', CB)[0] == 200)
s = GET('/api/state', CB)
check('full phone, GET /api/state: the pairing code is stripped', s[0] == 200 and 'pair' not in json.loads(s[1]))
r1 = POST('/api/do', CB, {'a': 'wa_run', 'action': 'deauth'}, xtoken='phone')
check('full phone, an audit run is forwarded and logged by tool name', r1[0] == 200 and len(calls) == 1 and any('deauth' in m for m in logs), (r1, logs))
calls.clear()
r2 = POST('/api/do', CB, {'a': 'tune', 'f': 1e6}, xtoken='phone')
check('full phone, a routine command is forwarded and NOT logged', r2[0] == 200 and len(calls) == 1 and not any('tune' in m for m in logs))
r3 = POST('/api/do', CA, {'a': 'quiet'}, xtoken='phone')      # CA is full too (bootstrapped), sanity
check('another full phone can also act', r3[0] == 200)
tokD = W.pass_new('iPhone'); CD = 'spt=' + tokD                # paired, not full
calls.clear()
r4 = POST('/api/do', CD, {'a': 'quiet'}, xtoken='phone')
check('not-full phone: command refused with login:true, nothing forwarded', r4[0] == 200 and json.loads(r4[1]).get('login') is True and not calls)
check('not-full phone: GET /api/state is 401', GET('/api/state', CD)[0] == 401)
check('full phone, /api/do without the phone header: 403', POST('/api/do', CB, {'a': 'quiet'})[0] == 403)
check('full phone, /api/do from another origin: 403', POST('/api/do', CB, {'a': 'quiet'}, xtoken='phone', origin='http://evil.example')[0] == 403)
check('no path traversal even when full', GET('/api/../etc/passwd', CB)[0] == 404 or GET('/etc/passwd', CB)[0] == 404)

# ---------------------------------------------------------------- --forget
W.main(['--forget'])
check('--forget: nothing paired, no phone full', not W.pass_ok(CB) and not W.pass_full(CB) and json.load(open(W.TOKENS)) == {})

# ---------------------------------------------------------------- the page dressed for the phone
page = b'<html><head><meta name="viewport" content="width=device-width, initial-scale=1">\n<meta name="digi-token" content="0123456789abcdef0123456789abcdef"></head><body>x</body></html>'
out = W.dress(page, W.phone_layer())
check('dress: the kit\'s token out, the phone layer in, Home Screen ready', b'0123456789abcdef' not in out and b'content="phone"' in out
      and b'id="phone-css"' in out and b'id="phone-js"' in out and b'apple-touch-icon' in out and b'viewport-fit=cover' in out)

# ---------------------------------------------------------------- adapters (job 372): any adapter with an address is selectable; two chosen; all HTTPS
import re, ssl as _ssl, socket as _so, http.client as _hc
IPS = """1: lo    inet 127.0.0.1/8 scope host lo
2: eth0    inet 192.168.1.50/24 brd 192.168.1.255 scope global dynamic eth0
3: wlan0    inet 192.168.1.178/24 scope global dynamic wlan0
4: bnep0    inet 172.20.10.14/28 scope global dynamic bnep0
5: enx00e04c680001    inet 10.9.8.7/24 scope global enx00e04c680001
6: end0    inet 169.254.10.20/16 scope link end0
7: veth1@if6    inet 10.200.0.1/24 scope global veth1
8: docker0    inet 172.17.0.1/16 scope global docker0
9: wlp2s0    inet 192.168.50.2/24 scope global wlp2s0
10: eth0.10@eth0    inet 10.10.10.5/24 scope global eth0.10
11: usb0    inet 192.168.7.2/24 scope global usb0
12: wlan0mon    inet 10.1.1.1/24 scope global wlan0mon"""
try: os.unlink(W.ADAPTERS)
except OSError: pass
IPS_KIT = """1: lo    inet 127.0.0.1/8 scope host lo
2: wlan0    inet 192.168.1.178/24 scope global dynamic wlan0
3: eth1    inet 192.168.1.218/24 scope global dynamic eth1
4: bnep0    inet 172.20.10.14/28 scope global dynamic bnep0"""   # the real kit: Wi-Fi, Ethernet, phone link
cands = W.all_ifaces(IPS)
cset = {c['ifc'] for c in cands}
check('adapters: Ethernet, Wi-Fi, phone link and USB are all candidates (Wi-Fi now included)',
      {'eth0', 'enx00e04c680001', 'wlan0', 'wlp2s0', 'bnep0', 'usb0'} <= cset, sorted(cset))
check('adapters: never loopback, Wi-Fi monitor, docker, veth or a VLAN sub-interface',
      not ({'lo', 'wlan0mon', 'docker0', 'veth1', 'eth0.10'} & cset), sorted(cset))
check('adapters: a link-local (169.254) / unconfigured address is not offered', 'end0' not in cset, sorted(cset))
labels = {c['ifc']: c['label'] for c in cands}
check('adapters: friendly labels, ordered Ethernet then phone link then Wi-Fi',
      cands[0]['ifc'].startswith('e') and labels['wlan0'] == 'Wi-Fi (wlan0)' and labels['bnep0'] == 'Phone link (bnep0)'
      and [c['ifc'] for c in cands].index('bnep0') < [c['ifc'] for c in cands].index('wlan0'), [c['ifc'] for c in cands])
la = W.link_addrs(IPS_KIT)
check('default (no choice saved): the wired Ethernet + the phone link, both HTTPS, nothing else', la == {
    '192.168.1.218': ('eth1', 'https'), '172.20.10.14': ('bnep0', 'https')}, la)
check('default: Wi-Fi is NOT served unless chosen', '192.168.1.178' not in la)
json.dump({'slots': ['wlan0', 'enx00e04c680001']}, open(W.ADAPTERS, 'w'))   # Wi-Fi is now a valid choice
check('chosen Wi-Fi + Ethernet: both served, both HTTPS', W.link_addrs(IPS) == {
    '192.168.1.178': ('wlan0', 'https'), '10.9.8.7': ('enx00e04c680001', 'https')}, W.link_addrs(IPS))
json.dump({'slots': ['bnep0', '']}, open(W.ADAPTERS, 'w'))
check('one slot off: only the other adapter is served', W.link_addrs(IPS) == {'172.20.10.14': ('bnep0', 'https')})
json.dump({'slots': ['eth0', 'tun9']}, open(W.ADAPTERS, 'w'))   # a chosen adapter with no address now
check('a chosen adapter that is down (no address): simply not served', W.link_addrs(IPS) == {'192.168.1.50': ('eth0', 'https')})
json.dump({'slots': ['wlan0', 'wlan0']}, open(W.ADAPTERS, 'w'))
check('the same adapter twice collapses to one server', W.link_addrs(IPS) == {'192.168.1.178': ('wlan0', 'https')})

class FakeSrv:
    def __init__(self, addr, ifc, scheme): self.addr, self.ifc, self.scheme, self.closed = addr, ifc, scheme, False
    def shutdown(self): pass
    def server_close(self): self.closed = True
def fake_make(a, i, sch): return FakeSrv(a, i, sch)
servers = {}
ch = W.reconcile(servers, {'192.168.1.50': ('eth0', 'https'), '172.20.10.14': ('bnep0', 'https')}, fake_make)
check('reconcile: both chosen adapters served', ch and set(servers) == {'192.168.1.50', '172.20.10.14'})
eth = servers['192.168.1.50']
ch = W.reconcile(servers, {'172.20.10.14': ('bnep0', 'https')}, fake_make)
check('reconcile: one adapter gone -> its server closed, the other kept', ch and eth.closed and set(servers) == {'172.20.10.14'})
check('reconcile: nothing changed -> nothing redone', not W.reconcile(servers, {'172.20.10.14': ('bnep0', 'https')}, fake_make))
def bad_make(a, i, sch): raise OSError('Address already in use')
W.reconcile(servers, {'172.20.10.14': ('bnep0', 'https'), '10.9.8.7': ('enx1', 'https')}, bad_make)
check('reconcile: an adapter that cannot bind is retried later, the others keep serving', set(servers) == {'172.20.10.14'})

json.dump({'slots': ['eth0', 'bnep0']}, open(W.ADAPTERS, 'w'))
_real_all = W.all_ifaces
W.all_ifaces = lambda out=None: _real_all(IPS)                 # make write_serving see the sample listing
W._last_serving[0] = None
W.write_serving({'172.20.10.14': FakeSrv('172.20.10.14', 'bnep0', 'https'), '192.168.1.50': FakeSrv('192.168.1.50', 'eth0', 'https')})
sj = json.load(open(W.SERVING))
W.all_ifaces = _real_all
check('serving.json: both served URLs over https (kit addresses only)',
      sorted(l['url'] for l in sj['links']) == ['https://172.20.10.14:8090', 'https://192.168.1.50:8090']
      and {l['via'] for l in sj['links']} == {'Ethernet eth0', 'the phone link'}, sj)
check('serving.json: lists the candidate adapters and the two chosen slots (for the Settings dropdowns)',
      any(a['ifc'] == 'wlan0' and a['label'] == 'Wi-Fi (wlan0)' for a in sj.get('adapters', []))
      and sj.get('slots') == ['eth0', 'bnep0'], (sj.get('slots'), [a['ifc'] for a in sj.get('adapters', [])]))
try: os.unlink(W.ADAPTERS)
except OSError: pass

remote_set(3600)
W.main(['--forget'])
os.path.exists(W.ADMINPASS) and os.unlink(W.ADMINPASS)
W.login = W.Login()
tokE = W.pass_new('computer'); CE = 'spt=' + tokE
POST('/login', CE, {'pw': 'ethernet-pass-1', 'create': True}, scheme='https')
check('HTTPS: a POST from its own https:// origin is accepted', POST('/api/do', CE, {'a': 'quiet'}, xtoken='phone', origin='https://kit:8090', scheme='https')[0] == 200)
check('HTTPS: a POST claiming the http:// origin is refused', POST('/api/do', CE, {'a': 'quiet'}, xtoken='phone', origin='http://kit:8090', scheme='https')[0] == 403)
check('HTTP path: an http:// origin is still accepted (the --bind / local path)', POST('/api/do', CE, {'a': 'quiet'}, xtoken='phone', origin='http://kit:8090')[0] == 200)
def pair_cookie(scheme):
    P = W.pairing; P.code, P.until, P.tries, P.last, P.locked_until = None, 0, 0, 0, 0
    POST('/pair/start', scheme=scheme); code = json.load(open(W.PAIR))['code']
    return POST('/pair/finish', None, {'code': code}, scheme=scheme)[3].get('Set-Cookie', '')
ck_s, ck_h = pair_cookie('https'), pair_cookie('http')
check('the pass cookie is Secure over HTTPS, not over plain HTTP',
      '; Secure' in ck_s and 'HttpOnly' in ck_s and '; Secure' not in ck_h and 'HttpOnly' in ck_h, (ck_s[-45:], ck_h[-45:]))

W.make_cert(['127.0.0.5', '192.168.9.9'])
def _text(path):
    return W.subprocess.run(['openssl', 'x509', '-in', path, '-noout', '-text'], capture_output=True, text=True).stdout
ext, ext_ca = _text(W.CERT), _text(W.CA_CERT)
check('certificates: made, key 0600, a SHA-256 fingerprint for the one to install and for the one served',
      os.path.exists(W.CERT) and os.path.exists(W.CA_CERT) and oct(os.stat(W.KEY).st_mode)[-3:] == '600'
      and re.fullmatch(r'([0-9A-F]{2}:){31}[0-9A-F]{2}', W.cert_fingerprint() or '')
      and re.fullmatch(r'([0-9A-F]{2}:){31}[0-9A-F]{2}', W.served_fingerprint() or '')
      and W.cert_fingerprint() != W.served_fingerprint(), (W.cert_fingerprint(), W.served_fingerprint()))
check('served certificate: SAN carries the kit\'s IPs (browsers match on SAN, not the name)', set(W.cert_san_ips()) == {'127.0.0.5', '192.168.9.9'}, W.cert_san_ips())
check('served certificate: NOT an authority (CA:FALSE), for a web server, at most 825 days',
      'CA:FALSE' in ext and 'Certificate Sign' not in ext and 'TLS Web Server Authentication' in ext
      and 0 < W.cert_days_left() <= 825, W.cert_days_left())
check('certificate to install: a trust anchor a device accepts (CA:TRUE, keyCertSign, serverAuth), no sub-authorities',
      'CA:TRUE' in ext_ca and 'pathlen:0' in ext_ca and 'Certificate Sign' in ext_ca and 'TLS Web Server Authentication' in ext_ca)
check('certificate to install: a CRITICAL name constraint - those IPs, and no website name that exists',
      'X509v3 Name Constraints: critical' in ext_ca and 'IP:127.0.0.5/255.255.255.255' in ext_ca
      and 'IP:192.168.9.9/255.255.255.255' in ext_ca and 'DNS:' + W.NO_NAME in ext_ca)
# the finding this design answers (review, 9 Dec 2026): the key on the kit could sign a certificate for any website
keys = [f for f in os.listdir(W.STATE_DIR) if b'PRIVATE KEY' in open(os.path.join(W.STATE_DIR, f), 'rb').read()]
check('the signing key is gone: the only private key left is the web server\'s', keys == [os.path.basename(W.KEY)], keys)
_fd = W.STATE_DIR + '/forge'; os.makedirs(_fd, exist_ok=True)
def _o(*a):
    return W.subprocess.run(['openssl'] + list(a), capture_output=True, text=True)
_o('req', '-newkey', 'ec', '-pkeyopt', 'ec_paramgen_curve:prime256v1', '-nodes', '-keyout', _fd + '/k', '-out', _fd + '/csr', '-subj', '/CN=example.com')
open(_fd + '/ext', 'w').write('subjectAltName=DNS:example.com\nextendedKeyUsage=serverAuth\n')
_o('x509', '-req', '-in', _fd + '/csr', '-CA', W.CERT, '-CAkey', W.KEY, '-CAcreateserial', '-days', '30', '-extfile', _fd + '/ext', '-out', _fd + '/forged.pem')
_v = _o('verify', '-CAfile', W.CA_CERT, '-untrusted', W.CERT, '-purpose', 'sslserver', '-verify_hostname', 'example.com', _fd + '/forged.pem')
check('a certificate for example.com signed with the key that IS on the kit is rejected by a device that trusts the kit',
      os.path.exists(_fd + '/forged.pem') and _v.returncode != 0 and 'OK' not in _v.stdout, (_v.stdout + _v.stderr).strip()[-90:])
_v = _o('verify', '-CAfile', W.CA_CERT, '-purpose', 'sslserver', '-verify_ip', '127.0.0.5', W.CERT)
check('...while the kit\'s own certificate verifies for the kit\'s address', _v.returncode == 0, (_v.stdout + _v.stderr).strip()[-90:])
import shutil as _sh; _sh.rmtree(_fd, ignore_errors=True)
srv = W.serve('127.0.0.5', 'test', 'https')
check('serve kept the certificate (127.0.0.5 already covered: not remade)', set(W.cert_san_ips()) == {'127.0.0.5', '192.168.9.9'}, W.cert_san_ips())
remote_set(0)
# the real feature: a device that has installed the certificate verifies the kit's HTTPS with the IP checked (no warning)
vctx = _ssl.create_default_context(cafile=W.CA_CERT)
vc = _hc.HTTPSConnection('127.0.0.5', 8090, context=vctx, timeout=10); vc.request('GET', '/', headers={'Host': '127.0.0.5:8090'})
vr = vc.getresponse(); vb = vr.read(); vc.close()
check('HTTPS trusted via the installed certificate AND the IP checked (no browser warning): the off page', vr.status == 200 and b'Web Access is' in vb, vr.status)
cctx = _ssl.create_default_context(cafile=W.CA_CERT); cctx.check_hostname = False
def https_get(path, host='127.0.0.5:8090'):
    c = _hc.HTTPSConnection('127.0.0.5', 8090, context=cctx, timeout=10)
    c.request('GET', path, headers={'Host': host}); r = c.getresponse(); b = r.read(); c.close()
    return r.status, dict(r.getheaders()), b
st_, h_, b_ = https_get('/')
check('HTTPS server: verified against the kit\'s own certificate; the off page while closed', st_ == 200 and b'Web Access is' in b_ and h_.get('X-Phone-Access') == 'off', st_)
# the certificate endpoints work even while Web Access is closed, so a device can install before pairing
cst, ch, cb = https_get('/cert.pem')
check('/cert.pem: the certificate as a download, with access off', cst == 200 and b'BEGIN CERTIFICATE' in cb
      and 'attachment' in (ch.get('Content-Disposition') or ''), (cst, ch.get('Content-Disposition')))
check('/cert.pem never serves the private key', b'PRIVATE KEY' not in cb)
check('/cert.pem is the certificate to install, not the one the page presents', cb == open(W.CA_CERT, 'rb').read())
hst, _hh, hb = https_get('/cert')
check('/cert: the install help page, the fingerprint, and per-platform steps',
      hst == 200 and b'Trust this kit' in hb and W.cert_fingerprint().encode() in hb
      and b'Certificate Trust Settings' in hb and b'Keychain Access' in hb and b'CA certificate' in hb, hst)
check('HTTPS server: a wrong Host is refused', https_get('/', 'evil.example:8090')[0] == 403)
try:
    s_ = _so.create_connection(('127.0.0.5', 8090), timeout=5); s_.sendall(b'GET / HTTP/1.1\r\nHost: 127.0.0.5:8090\r\n\r\n')
    junk = s_.recv(400); s_.close()
except OSError:
    junk = b''
check('plain HTTP to the HTTPS port gets no page (no silent downgrade)', b'Web Access' not in junk and b'Spectral' not in junk, junk[:40])
check('...and the HTTPS server keeps serving after it', https_get('/')[0] == 200)
# coverage/upgrade: a new serving IP is added to the certificate (old IPs kept, so an installed cert stays trusted);
# an already-covered IP reuses it (fingerprint unchanged), so devices are not forced to re-install.
before, fp0 = set(W.cert_san_ips()), W.cert_fingerprint()
W.tls_context('10.11.12.13')
after = set(W.cert_san_ips())
check('tls_context adds a new serving IP and keeps the old ones', '10.11.12.13' in after and {'127.0.0.5', '192.168.9.9'} <= after, sorted(after))
fp1 = W.cert_fingerprint(); W.tls_context('10.11.12.13')
check('tls_context reuses the certificate when the IP is already covered (fingerprint unchanged)', fp1 == W.cert_fingerprint() and fp1 != fp0)
srv.shutdown(); srv.server_close()
print('ALL PASS' if ok else 'SOME FAILED'); sys.exit(0 if ok else 1)
