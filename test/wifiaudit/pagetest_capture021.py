# SPDX-License-Identifier: GPL-3.0-or-later
"""Spectral 0.2.1 through the page (off the kit; stand-in tools, the monitor stand-in): where a handshake capture
goes. Vault shut: memory, and the page says Save capture keeps one. Vault open on a vault that never held a capture
(11 Dec 2026, the case that filled /run): the sniff folder is made, the capture goes there and ends up the desktop
user's, 0600. A memory filesystem mounted on ~/job stands in for the job vault. Run after
test/wifiaudit/setup_page.sh, as root."""
import os
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the checkout this test is in
import pwd, subprocess, time
from playwright.sync_api import sync_playwright
ok = True
def check(n, c, i=''):
    global ok; ok = ok and bool(c); print(('PASS ' if c else 'FAIL ') + n + (' ' + str(i) if i != '' else ''))
def wait(pg, js, s=10):
    t = time.time()
    while time.time() - t < s:
        if pg.evaluate(js): return True
        pg.wait_for_timeout(250)
    return False
KALI = pwd.getpwnam('kali')
JOB, MEM = KALI.pw_dir + '/job', '/run/digi-wifi-audit'
BSSID = '02:1A:2B:3C:4D:5E'                            # made up
RUN = {'a': 'wa_run', 'action': 'handshake', 'bssid': BSSID, 'channel': 6, 'secs': 6}
for f in ('handshake-01.cap',):
    if os.path.exists(os.path.join(MEM, f)):
        os.remove(os.path.join(MEM, f))
os.makedirs(JOB, exist_ok=True); os.chown(JOB, KALI.pw_uid, KALI.pw_gid); os.chmod(JOB, 0o700)
subprocess.run(['umount', JOB], capture_output=True)    # shut, whatever an earlier run left

with sync_playwright() as p:
    b = p.chromium.launch(); errs = []
    pg = b.new_page(viewport={'width': 854, 'height': 480}, device_scale_factor=1.5)
    pg.on('pageerror', lambda e: errs.append(str(e)))
    pg.goto('http://127.0.0.1:8090/#wifi'); pg.wait_for_timeout(3500)

    # the vault shut: memory
    j = pg.evaluate('o => act(o)', RUN)
    check('vault shut: the capture starts and the page says it stays in memory',
          j.get('ok') and 'captures stay in memory until you Save capture' in j.get('msg', ''), j.get('msg'))
    check('...the run is on', wait(pg, "()=>st.wa && st.wa.run && st.wa.run.action==='handshake'", 20))
    check('...and its capture is in memory', wait(pg, "()=>true", 1) and os.path.exists(os.path.join(MEM, 'handshake-01.cap')))
    check('...it ends by itself', wait(pg, "()=>!(st.wa && st.wa.run)", 20))
    os.remove(os.path.join(MEM, 'handshake-01.cap'))
    time.sleep(1)

    # the vault open, never used: the sniff folder is made and the capture goes there
    subprocess.run(['mount', '-t', 'tmpfs', '-o', 'size=64m,mode=0700,uid=%d,gid=%d' % (KALI.pw_uid, KALI.pw_gid), 'tmpfs', JOB], check=True)
    check('the stand-in vault is open and has no sniff folder', os.path.ismount(JOB) and not os.path.exists(JOB + '/sniff'))
    t0 = time.time()
    j = pg.evaluate('o => act(o)', RUN)
    check('vault open: the capture starts and the page says it goes to the job vault',
          j.get('ok') and 'captures go to the job vault' in j.get('msg', ''), j.get('msg'))
    check('...the sniff folder was made, the desktop user\'s, 0700',
          os.path.isdir(JOB + '/sniff') and os.stat(JOB + '/sniff').st_uid == KALI.pw_uid and oct(os.stat(JOB + '/sniff').st_mode & 0o777) == '0o700')
    check('...the run is on', wait(pg, "()=>st.wa && st.wa.run && st.wa.run.action==='handshake'", 20))
    check('...it ends by itself', wait(pg, "()=>st.wa && !st.wa.run && st.wa.last && st.wa.last.ended > %f" % t0, 25),
          str(pg.evaluate("()=>st.wa && [st.wa.run, st.wa.last]")))
    cap = JOB + '/sniff/handshake-01.cap'
    st = os.stat(cap) if os.path.exists(cap) else None
    check('the capture is in the vault, the desktop user\'s, 0600',
          st is not None and st.st_uid == KALI.pw_uid and oct(st.st_mode & 0o777) == '0o600', st and (st.st_uid, oct(st.st_mode)))
    check('nothing went to memory', not os.path.exists(os.path.join(MEM, 'handshake-01.cap')))
    check('no page errors', not errs, str(errs[:3]))
    b.close()

for _ in range(20):                                    # the stand-in's last sleep may still sit in the folder
    if subprocess.run(['umount', JOB], capture_output=True).returncode == 0:
        break
    time.sleep(1)
check('the stand-in vault is shut again', not os.path.ismount(JOB))
print('ALL PASS' if ok else 'SOME FAILED')
