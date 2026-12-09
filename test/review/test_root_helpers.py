# SPDX-License-Identifier: GPL-3.0-or-later
"""The two root helpers the review of 9 Dec 2026 found could be turned on the kit itself. Nothing is transmitted.

  * the Wi-Fi audit runner (run as root) appended to a log in the kit user's home: that user could point the log's
    name at any file, and root would write to it; a network name with a line break in it added lines of its own;
    --outdir took any folder at all;
  * the sniffer helper (run as root) had a test command that read any file named to it, and a private _run command
    that skipped the checks "wifi" and "net" make.
Run: python3 test/review/test_root_helpers.py     (as root, as the helpers are on the kit)
"""
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SHARE = os.path.join(ROOT, 'share')
d = tempfile.mkdtemp(prefix='spectral-root-helpers-')
os.environ.update(DIGI_WA_AUDIT=os.path.join(d, 'log', 'wifi-audit.log'), DIGI_WA_RUN=os.path.join(d, 'run'),
                  DIGI_WA_MON='wlan0mon')
sys.path.insert(0, SHARE)
import wifiaudit as W                                                                    # noqa: E402

ok = True


def check(name, cond, detail=''):
    global ok
    ok = ok and bool(cond)
    print('%s %s%s' % ('PASS' if cond else 'FAIL', name, '' if cond else '  <- %s' % (detail,)))


def denied(fn, *a, **k):
    try:
        fn(*a, **k)
        return None
    except W.Denied as exc:
        return str(exc) or 'denied'


# --- the audit log ---
W.log('deauth', 'aa:bb:cc:dd:ee:ff', None, 30, 'start')
lines = open(W.AUDIT).read().splitlines()
check('a log line is written where the runner is told', len(lines) == 1 and 'AA:BB:CC:DD:EE:FF' in lines[0], lines)

victim = os.path.join(d, 'not-the-log.txt')
with open(victim, 'w') as f:
    f.write('untouched\n')
link = os.path.join(d, 'log', 'linked.log')
os.symlink(victim, link)
W.log('deauth', 'aa:bb:cc:dd:ee:ff', None, 30, 'start', path=link)
check('a log name that is a symbolic link is not followed', open(victim).read() == 'untouched\n', open(victim).read())

W.log('mdk4_beacon\nFAKE\tline', None, 'net\nworked\r', 30, 'note\nwith\x1b[2Jescapes')
after = open(W.AUDIT).read().splitlines()
check('line breaks and control characters in the fields stay on one line', len(after) == 2, after)
check('...and are shown as ?', '\x1b' not in after[1] and 'net?worked?' in after[1], after[1])

for essid in ('a\nb', 'tab\there', 'x' * 33, 'é' * 17):
    check('the network name %r is refused before anything runs' % essid[:12],
          denied(W.build_cmd, 'mdk4_beacon', 'wlan0mon', essid=essid))
check('an ordinary network name is still accepted', W.build_cmd('mdk4_beacon', 'wlan0mon', essid='Lab AP')[-1] == 'Lab AP')
check('a 32-byte name is accepted', W.build_cmd('mdk4_beacon', 'wlan0mon', essid='y' * 32)[-1] == 'y' * 32)

# --- where captures go ---
B = 'AA:BB:CC:DD:EE:FF'
for bad in ('/etc', '/root/.ssh', '/home/kali/job/sniff/../../..', '/tmp'):
    check('--outdir %s is refused' % bad, denied(W.build_cmd, 'handshake', 'wlan0mon', bssid=B, outdir=bad))
for good in ('/home/kali/job/sniff', '/run/digi-wifi-audit', W.RUN, None):
    cmd = W.build_cmd('handshake', 'wlan0mon', bssid=B, outdir=good)
    check('--outdir %s is allowed' % good, cmd[cmd.index('-w') + 1] == os.path.join(good or '.', 'handshake'), cmd)
check('a channel that is not a number is refused', denied(W.build_cmd, 'deauth', 'wlan0mon', bssid=B, channel='6;id'))

r = subprocess.run([sys.executable, os.path.join(SHARE, 'wifiaudit.py'), 'run', '--action', 'handshake', '--bssid', B,
                    '--outdir', '/etc', '--secs', '5'], capture_output=True, text=True, env=os.environ)
check('the runner refuses --outdir /etc from the command line, and starts nothing',
      r.returncode == 3 and not os.path.exists(os.path.join(W.RUN, 'state.json')), (r.returncode, r.stdout))

wrapper = open(os.path.join(ROOT, 'bin', 'digi-wifi-audit')).read()
check('the installed runner keeps its log in a root-owned folder', 'DIGI_WA_AUDIT=/var/log/' in wrapper and '/home/kali' not in
      [ln for ln in wrapper.splitlines() if ln.startswith('export DIGI_WA_AUDIT')][0])

# --- the sniffer helper ---
env = {k: v for k, v in os.environ.items() if not k.startswith('DIGI_SNIFF')}
env['DIGI_SNIFF_RUN'] = os.path.join(d, 'sniff')
os.makedirs(env['DIGI_SNIFF_RUN'])
secret = os.path.join(d, 'root-only.csv')
with open(secret, 'w') as f:
    f.write('BSSID, First time seen\nroot-only-text\n')
os.chmod(secret, 0o600)


def sniff(*a, **extra):
    return subprocess.run([sys.executable, os.path.join(SHARE, 'wifisniff.py')] + list(a), capture_output=True,
                          text=True, env=dict(env, **extra), timeout=30)


if os.geteuid() == 0:
    r = sniff('parse-csv', secret)
    check('as root, parse-csv refuses (it read any file named to it)', r.returncode == 2 and 'root-only' not in r.stdout,
          r.stdout)
    r = sniff('parse-csv', secret, DIGI_SNIFF_FAKE='1')
    check('...the tests still have it in fake mode', r.returncode == 0 and '"aps"' in r.stdout, r.stdout[:200])
else:
    print('SKIP parse-csv as root (run this test as root to check it)')
for cfg in ('{"mode": "wifi", "channel": 999}', '{"mode": "wifi", "channel": "6"}', '{"mode": "wifi", "band": "xyz"}',
            '{"mode": "net", "iface": "../../etc"}', '{"mode": "net", "iface": "nosuch0"}', '{"mode": "other"}',
            '[1, 2]', 'not json'):
    r = sniff('_run', cfg)
    check('_run refuses %s' % cfg, r.returncode == 2 and not os.path.exists(os.path.join(env['DIGI_SNIFF_RUN'], 'pid')),
          (r.returncode, r.stdout, r.stderr[-200:]))

import shutil                                                                            # noqa: E402
shutil.rmtree(d, ignore_errors=True)
print('ALL PASS' if ok else 'SOME FAILED')
sys.exit(0 if ok else 1)
