# SPDX-License-Identifier: GPL-3.0-or-later
"""The Wi-Fi audit runner's Save capture and failure reasons (made on the kit, 11 Dec 2026): a failed run says why,
with MAC addresses masked and quoted names dropped; each run's tool output is kept, root only, the newest 30; the
newest handshake capture in memory is copied into the job vault and nowhere else. Made-up names and addresses."""
import importlib.util, io, os, sys, tempfile, time, contextlib
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the checkout this test is in
T = os.path.realpath(tempfile.mkdtemp())
os.environ.update(DIGI_WA_RUN=T + '/run', DIGI_WA_RUNLOGS=T + '/runs', DIGI_WA_VAULT=T + '/vault/sniff', DIGI_WA_AUDIT=T + '/audit.log')
os.makedirs(T + '/run')
spec = importlib.util.spec_from_file_location('wa', sys.argv[1] if len(sys.argv) > 1 else os.path.join(REPO, 'share', 'wifiaudit.py')); wa = importlib.util.module_from_spec(spec); spec.loader.exec_module(wa)
ok = True
def check(name, cond, info=''):
    global ok
    ok = ok and bool(cond); print('PASS' if cond else 'FAIL', name, info)
blob = ('03:12:01  Waiting for beacon frame (BSSID: 02:1A:2B:3C:4D:5E) on channel 161\n'
        'No such BSSID available.\n')
s = wa.summarize('deauth', 1, 60, blob)
check('a failed deauth says why', s == 'error - could not transmit (rc 1): No such BSSID available.', s)
s = wa.summarize('deauth', 1, 60, 'Sending DeAuth to broadcast -- BSSID: [02:1A:2B:3C:4D:5E]\nwrite failed: Network is down\nwi_write(): Network is down\n')
check('the reason masks MAC addresses', '02:1A' not in s and 'Network is down' in s, s)
s = wa.summarize('deauth', 1, 60, 'Error: interface "Harbour Lights" not found\n')
check('a quoted name is dropped from the reason', 'Harbour' not in s and '"..."' in s, s)
check('a run that ran is unchanged', wa.summarize('deauth', 124, 60, blob) == 'deauth transmitted for 60s')
check('a missing tool is unchanged', wa.summarize('mdk4_deauth', 127, 60, 'x') == 'the tool is not installed on this kit')
check('a handshake result is unchanged', wa.summarize('handshake', 124, 60, 'WPA handshake: x') == 'WPA handshake captured')
open(T + '/run/last.log', 'w').write(blob)
for i in range(33):
    n = wa.keep_run_log('deauth', 'rc1')
    time.sleep(0.003)
logs = os.listdir(T + '/runs')
check('run logs are kept, root only, the newest 30', len(logs) == 30 and all(oct(os.stat(T + '/runs/' + x).st_mode & 0o777) == '0o600' for x in logs), (len(logs),))
ok1, msg = wa.save_capture(T + '/vault/sniff')
check('vault closed: nothing saved', not ok1 and 'closed' in msg, msg)
os.makedirs(T + '/vault/sniff')
OWNER = 1000 if os.geteuid() == 0 else os.getuid()       # the vault's user is never root
if os.geteuid() == 0:
    os.chown(T + '/vault/sniff', OWNER, OWNER)
ok1, msg = wa.save_capture(T + '/vault/sniff')
check('no capture in memory: says so', not ok1 and 'no handshake capture' in msg, msg)
open(T + '/run/handshake-01.cap', 'wb').write(b'\xd4\xc3\xb2\xa1' + b'x' * 100)
ok1, msg = wa.save_capture('/etc')
check('any other folder is refused', not ok1 and 'only saved to the job vault' in msg, msg)
ok1, msg = wa.save_capture(T + '/vault/sniff')
saved = [x for x in os.listdir(T + '/vault/sniff')]
st = os.stat(T + '/vault/sniff/' + saved[0]) if saved else None
check('the capture is copied into the vault, owned by its user, 0600', ok1 and len(saved) == 1 and st.st_uid == OWNER and oct(st.st_mode & 0o777) == '0o600', (msg, saved))
ok2, msg2 = wa.save_capture(T + '/vault/sniff')
check('saving twice keeps one copy', ok2 and 'already saved' in msg2 and len(os.listdir(T + '/vault/sniff')) == 1, msg2)
os.rename(T + '/vault', T + '/vault-real'); os.symlink(T + '/vault-real', T + '/vault')
ok3, msg3 = wa.save_capture(T + '/vault/sniff')
check('a link on the way is refused', not ok3 and 'not as expected' in msg3, msg3)
check('the save is in the audit log', 'saved to the job vault' in open(T + '/audit.log').read())
out = io.StringIO()
with contextlib.redirect_stdout(out):
    rc = wa.main(['save', '--to', '/root'])
check('the command line: save refuses elsewhere with rc 3', rc == 3 and 'only saved' in out.getvalue(), out.getvalue().strip())
print('ALL PASS' if ok else 'SOME FAILED'); sys.exit(0 if ok else 1)
