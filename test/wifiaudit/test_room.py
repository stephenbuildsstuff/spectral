# SPDX-License-Identifier: GPL-3.0-or-later
"""Spectral 0.2.1 (off the kit, no radio): a Wi-Fi audit run cannot fill what it writes to (11 Dec 2026: a capture
filled /run and the kit's Remote Help could not start). The runner does not start a run, and stops one early, when
its capture folder, its run folder, /tmp or the kit's free memory is under its floor; the tools work in the capture
folder, so Wifite's own handshakes land there; captures made in the job vault go to the vault's user, without
following a link the user may plant; Save capture finds Wifite's too. And the page server's choice: the vault's
sniff folder whenever the vault is open (made if missing), else memory. Stand-in tools only; needs root (a small
memory filesystem stands in for /run). Run: python3 test/wifiaudit/test_room.py"""
import os
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the checkout this test is in
import json, pwd, subprocess, sys, tempfile, time
HERE = os.path.dirname(os.path.abspath(__file__))

ok = True
def check(name, cond, info=''):
    global ok; ok = ok and bool(cond); print(('PASS ' if cond else 'FAIL ') + name + (' ' + str(info) if info != '' else ''))

sys.path.insert(0, os.path.join(REPO, 'test'))
import needs  # noqa: E402
if os.geteuid() != 0:
    needs.skip('needs root: it mounts a small memory filesystem and hands files to another user')
T = tempfile.mkdtemp()
SMALL = T + '/small'                                   # a 48 MB memory filesystem in place of /run
os.makedirs(SMALL)
if subprocess.run(['mount', '-t', 'tmpfs', '-o', 'size=48m', 'tmpfs', SMALL], capture_output=True).returncode != 0:
    needs.skip('could not mount a small memory filesystem here')
RUN, VAULT, TMPD = SMALL + '/run', T + '/vault/sniff', T + '/tmp'
OWNER = pwd.getpwnam('nobody')                       # the vault's user: anyone but root
for d in (RUN, VAULT, TMPD, T + '/runs'):
    os.makedirs(d, exist_ok=True)
os.chown(VAULT, OWNER.pw_uid, OWNER.pw_gid)
os.chmod(VAULT, 0o700)
BASE = dict(os.environ, DIGI_WA_AUDIT=T + '/audit.log', DIGI_WA_RUN=RUN, DIGI_WA_RUNLOGS=T + '/runs',
            DIGI_WA_VAULT=VAULT, DIGI_WA_TMP=TMPD, DIGI_WA_MON='wlan0mon', DIGI_WA_NOIFCHECK='1',
            PATH=HERE + '/stubs:' + os.environ['PATH'], PYTHONPATH=REPO + '/share')
for k in ('DIGI_WA_FLOOR_MB', 'DIGI_WA_MEMFLOOR_MB', 'DIGI_WA_STUB_GROW_MB', 'DIGI_WA_STUB_SAY', 'DIGI_WA_STUB_HS'):
    BASE.pop(k, None)
os.environ.update({k: v for k, v in BASE.items() if k.startswith('DIGI_WA')})
sys.path.insert(0, REPO + '/share')
import wifiaudit as W  # noqa: E402  (after the environment, so its paths are the test's)

ENG = ['python3', REPO + '/share/wifiaudit.py']
def helper(*a, **env):
    return subprocess.run(ENG + list(a), env=dict(BASE, **env), capture_output=True, text=True, cwd=T)
def state():
    return json.loads(helper('state').stdout)
def wait_end(secs):
    for _ in range(int(secs * 4)):
        s = state()
        if s.get('state') != 'running':
            return s
        time.sleep(0.25)
    return state()
def alive(word):
    return subprocess.run(['pgrep', '-f', word], capture_output=True).returncode == 0
MB = 1 << 20
BSSID = '02:1A:2B:3C:4D:5E'                            # made up

# --- the floors ---
check('a 759 MB /run keeps 10% free (76 MB)', W._floor(759 * MB) == int(759 * MB * 0.10), W._floor(759 * MB) // MB)
check('a 2 GB vault keeps 205 MB free', W._floor(2048 * MB) // MB == 204)
check('a big card keeps at most 1 GB free', W._floor(938 << 30) == 1 << 30)
check('a small filesystem keeps at least 64 MB free', W._floor(100 * MB) == 64 * MB)
check('memory: at least 256 MB, else 10%', W._mem_floor(1024 * MB) == 256 * MB and W._mem_floor(3794 * MB) == int(3794 * MB * 0.10))
check('the words for the places', (W.where_word(RUN), W.where_word(VAULT), W.where_word('/tmp'), W.where_word('memory')) ==
      ('memory (/run)', 'the job vault', '/tmp', "the kit's memory"))
check('a run writes to its captures, its run folder and /tmp', W.room_paths(VAULT) == [VAULT, RUN, TMPD] and W.room_paths(None) == [RUN, TMPD])

# --- not started when short ---
r = helper('run', '--action', 'handshake', '--bssid', BSSID, '--secs', '20', '--outdir', RUN, DIGI_WA_FLOOR_MB='1000')
check('no room in memory: the capture does not start', r.returncode == 3 and 'not enough room to start: memory (/run) has' in r.stdout, r.stdout.strip())
check('...and nothing ran', not alive('airodump-ng --bssid') and state().get('state') in ('idle', None))
r = helper('run', '--action', 'handshake', '--bssid', BSSID, '--secs', '20', '--outdir', RUN, DIGI_WA_FLOOR_MB='1', DIGI_WA_MEMFLOOR_MB='99999999')
check("the kit's memory short: the capture does not start", r.returncode == 3 and "the kit's memory has" in r.stdout, r.stdout.strip())
r = helper('run', '--action', 'deauth', '--bssid', BSSID, '--secs', '6', DIGI_WA_FLOOR_MB='1', DIGI_WA_MEMFLOOR_MB='99999999')
check('a deauth writes no capture: memory is not its business', r.returncode == 0 and 'running deauth' in r.stdout, r.stdout.strip())
helper('stop')

# --- stopped early when a capture fills its folder ---
r = helper('run', '--action', 'handshake', '--bssid', BSSID, '--channel', '6', '--secs', '60', '--outdir', RUN,
           DIGI_WA_FLOOR_MB='12', DIGI_WA_STUB_GROW_MB='60', DIGI_WA_STUB_SAY='WPA handshake: ' + BSSID)
check('a capture into memory starts', r.returncode == 0, r.stdout.strip())
t0 = time.time()
s = wait_end(30)
took = time.time() - t0
st = os.statvfs(SMALL)
free = st.f_bavail * st.f_frsize // MB
check('it was stopped early, long before its 60 s', s.get('state') == 'done' and took < 20, '%.1f s' % took)
check('the result says so, and that the handshake was caught', 'WPA handshake captured - stopped early: memory (/run) had' in (s.get('result') or ''), s.get('result'))
check('memory was not filled: room is left', 4 <= free < 12, '%d MB free of 48' % free)
check('no stand-in airodump is left running', not alive('airodump-ng --bssid'))
check('the run log is kept, marked "room"', any(n.endswith('-room.log') for n in os.listdir(T + '/runs')), os.listdir(T + '/runs'))
check('the audit log says why it stopped', 'stopped early: memory (/run) short' in open(T + '/audit.log').read())
check('the state names the place, not the network', s.get('room') == 'memory (/run)' and BSSID not in (s.get('result') or ''))
os.remove(RUN + '/handshake-01.cap')

# --- the tools work in the capture folder ---
SMALLOK = dict(DIGI_WA_FLOOR_MB='4')                  # the 48 MB stand-in is under the real 64 MB floor
r = helper('run', '--action', 'wifite', '--bssid', BSSID, '--secs', '5', '--outdir', RUN, DIGI_WA_STUB_HS='1', **SMALLOK)
check('Wifite into memory starts', r.returncode == 0, r.stdout.strip())
s = wait_end(15)
hs = os.listdir(RUN + '/hs') if os.path.isdir(RUN + '/hs') else []
check("Wifite's handshake lands in the capture folder (memory)", len(hs) == 1, hs)
check('...not in the folder the runner was started from', not os.path.exists(T + '/hs'))
check("Wifite's own words count: handshake captured", 'captured' in (s.get('result') or ''), s.get('result'))
ok1, msg = W.save_capture(VAULT)
saved = [n for n in os.listdir(VAULT) if n.startswith('handshake-')]
check("Save capture finds Wifite's handshake too", ok1 and len(saved) == 1 and os.stat(VAULT + '/' + saved[0]).st_uid == OWNER.pw_uid, (msg, saved))
for n in saved:
    os.remove(VAULT + '/' + n)

# --- captures made in the vault go to its user ---
victim = T + '/root-file.txt'                          # root's file, changed during the run: must stay root's
r = helper('run', '--action', 'handshake', '--bssid', BSSID, '--secs', '5', '--outdir', VAULT, DIGI_WA_STUB_GROW_MB='2', **SMALLOK)
check('a capture into the vault starts', r.returncode == 0, r.stdout.strip())
time.sleep(1)
open(victim, 'w').write('root only\n'); os.chmod(victim, 0o600)
os.symlink(victim, VAULT + '/planted-link.cap')        # what the vault's user could plant
os.link(victim, VAULT + '/planted-hardlink.cap')        # (a hard link: the vault is a filesystem of its own on a kit)
s = wait_end(15)
cap = os.stat(VAULT + '/handshake-01.cap')
check('the capture is in the vault', cap.st_size >= 2 * MB, cap.st_size)
check("...handed to the vault's user, readable by them alone", cap.st_uid == OWNER.pw_uid and oct(cap.st_mode & 0o777) == '0o600', (cap.st_uid, oct(cap.st_mode)))
v = os.stat(victim)
check('a planted link is not followed; a second name is left alone', v.st_uid == 0 and oct(v.st_mode & 0o777) == '0o600', (v.st_uid, oct(v.st_mode)))
for n in ('planted-link.cap', 'planted-hardlink.cap', 'handshake-01.cap'):
    os.remove(VAULT + '/' + n)

r = helper('run', '--action', 'wifite', '--bssid', BSSID, '--secs', '60', '--outdir', VAULT, DIGI_WA_STUB_HS='1', **SMALLOK)
time.sleep(1.5)
m = helper('stop')
hsd = VAULT + '/hs'
inner = os.listdir(hsd) if os.path.isdir(hsd) else []
check("Wifite in the vault, stopped early: its folder and handshake still go to the vault's user",
      'stopped wifite' in m.stdout and os.stat(hsd).st_uid == OWNER.pw_uid and oct(os.stat(hsd).st_mode & 0o777) == '0o700'
      and len(inner) == 1 and os.stat(hsd + '/' + inner[0]).st_uid == OWNER.pw_uid, (m.stdout.strip(), inner))
check('an older run never pulls in root files of its own folder', W.hand_over(VAULT, time.time() + 3600) == 0)

# --- the page server's choice of folder ---
import radio_hub as R  # noqa: E402
R.VAULT_DIR = T + '/jobvault'
os.makedirs(R.VAULT_DIR)
d, words = R.capture_dir(True)
check('vault open, no sniff folder yet: it is made, and captures go there', d == R.VAULT_DIR + '/sniff' and os.path.isdir(d)
      and oct(os.stat(d).st_mode & 0o777) == '0o700' and words == 'captures go to the job vault', (d, words))
d2, words2 = R.capture_dir(False)
check('vault shut: memory, and the screen says so', d2 == '/run/digi-wifi-audit' and 'Save capture' in words2, (d2, words2))
R.VAULT_DIR = T + '/not-a-folder'
open(R.VAULT_DIR, 'w').write('x')
d3, words3 = R.capture_dir(True)
check("the sniff folder cannot be made: memory, and it says why", d3 == '/run/digi-wifi-audit' and 'could not be made' in words3, words3)
check('the runner accepts both places', W.outdir_ok(VAULT) and W.outdir_ok(RUN) and not W.outdir_ok(T))

helper('stop')
subprocess.run(['umount', SMALL])
print('ALL PASS' if ok else 'SOME FAILED'); sys.exit(0 if ok else 1)
