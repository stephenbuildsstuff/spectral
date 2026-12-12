# SPDX-License-Identifier: GPL-3.0-or-later
"""What the first kit's December 2026 changes put on the page, off the kit at the kit's page size: the Tailscale
and ARTEX window rows in Settings are left out where their helpers are not installed and shown where they are; the
Wi-Fi screen has Save capture and Job vault rows; a drive window shows its banner and the server refuses a scan
while it is open, then the banner goes. Run after test/rx/setup.sh, as root: it puts stand-in helpers in
/usr/local/sbin and a drive flag in /run/digitalis for a moment, and takes them away again."""
import json, os, time
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the checkout this test is in
from playwright.sync_api import sync_playwright

ok = True
HELPERS = ('/usr/local/sbin/digi-tailscale', '/usr/local/sbin/digi-artex-window')
FLAG = '/run/digitalis/ai-drive'


def check(n, c, i=''):
    global ok
    ok = ok and bool(c)
    print(('PASS ' if c else 'FAIL ') + n + (' ' + str(i) if i != '' else ''))


def wait(pg, js, s=12):
    t = time.time()
    while time.time() - t < s:
        if pg.evaluate(js):
            return True
        pg.wait_for_timeout(250)
    return False


def shown(pg, sel):
    return pg.evaluate("s=>{const e=$(s); return !!e && getComputedStyle(e).display!=='none';}", sel)


for h in HELPERS:
    if os.path.exists(h):
        raise SystemExit('%s exists on this computer: this test only runs where they do not' % h)
try:
    os.remove(FLAG)
except OSError:
    pass
try:
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(viewport={'width': 854, 'height': 480}, device_scale_factor=1.5)
        errs = []
        pg.on('pageerror', lambda e: errs.append(str(e)))
        pg.goto('http://127.0.0.1:8090/#kit')
        check('the kit state carries the two switches', wait(pg, "()=>!!(st&&st.kit&&st.kit.tailscale&&st.kit.artex_window)"))
        pg.evaluate("()=>show('kit')")
        pg.wait_for_timeout(600)
        check('no helper: the Tailscale row is left out', not shown(pg, '#kr-tailscale') and not shown(pg, '#kv-tailscale-note'))
        check('no helper: the ARTEX window row is left out', not shown(pg, '#kr-artexwin') and not shown(pg, '#kv-artexwin-note'))
        for h in HELPERS:                                   # stand-ins: the made-up kit's user cannot sudo them anyway
            with open(h, 'w') as f:
                f.write('#!/bin/sh\necho \'{"running": false, "state": "off", "up": false, "open": false}\'\n')
            os.chmod(h, 0o755)
        check('helpers installed: the state says so within a read or two',
              wait(pg, "()=>st.kit.tailscale.have===true && st.kit.artex_window.have===true", 14),
              pg.evaluate("()=>JSON.stringify([st.kit.tailscale, st.kit.artex_window])"))
        pg.evaluate("()=>renderKit()")
        check('...and both rows are shown', shown(pg, '#kr-tailscale') and shown(pg, '#kr-artexwin'))
        check('...reading off and closed', pg.evaluate("()=>[$('#kv-tailscale').textContent, $('#kv-artexwin').textContent]") == ['off', 'closed'],
              pg.evaluate("()=>[$('#kv-tailscale').textContent, $('#kv-artexwin').textContent]"))
        # the Wi-Fi screen's two new rows
        check('the Wi-Fi screen has Save capture and Job vault rows', pg.evaluate("()=>!!($('#wr-wa-save')&&$('#wr-wa-vault'))"))
        pg.evaluate("()=>renderWifiAudit()")
        vault = pg.evaluate("()=>((st&&st.sniff)||{}).vault")
        check('the vault row says what the vault is', pg.evaluate("()=>$('#wv-wa-vault').textContent") ==
              {'none': 'none on this kit', 'closed': 'closed · A opens', 'open': 'open · A closes'}.get(vault, ''), vault)
        # the drive window: a banner, and a scan refused while it is open
        os.makedirs(os.path.dirname(FLAG), exist_ok=True)
        with open(FLAG, 'w') as f:
            json.dump({'until': time.time() + 600}, f)
        os.chmod(FLAG, 0o644)
        check('a drive window shows its banner', wait(pg, "()=>getComputedStyle($('#aidrive')).display!=='none'", 6))
        txt = pg.evaluate("()=>$('#aidrive-t').textContent")
        check('...saying who operates and until when', 'Claude is operating Spectral' in txt and 'until' in txt, txt)
        pg.evaluate("()=>act({a:'net_scan', tier:'quick'})")
        check('a scan is refused while it is open', wait(pg, "()=>/press End on the banner first/.test($('#toast').textContent)", 5),
              pg.evaluate("()=>$('#toast').textContent"))
        os.remove(FLAG)
        check('the window over: the banner goes', wait(pg, "()=>getComputedStyle($('#aidrive')).display==='none'", 6))
        check('no page errors', not errs, errs[:3])
        b.close()
finally:
    for h in HELPERS:
        try:
            os.remove(h)
        except OSError:
            pass
    try:
        os.remove(FLAG)
    except OSError:
        pass
print('ALL PASS' if ok else 'SOME FAILED')
raise SystemExit(0 if ok else 1)
