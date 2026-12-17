# SPDX-License-Identifier: GPL-3.0-or-later
"""wifiaudit: the root runner for the radio app's Wi-Fi audit (transmit) actions - targeted deauthentication, WPA
handshake capture, Wifite, and mdk4 deauth/beacon floods. These are stock Kali tools; on this kit they are UNGATED for
hand-use (the operator picks a target off the Wi-Fi scan on the kit screen). There is no signed-scope check here.

What this module still does, because transmitting is destructive:
  - one action at a time, time-capped (HARD_MAX_SECS, less if the caller asks), as a detached process group;
  - every run written to the on-kit audit log (counts/lines stay on the kit; job output never prints BSSIDs/ESSIDs);
  - Stop kills the whole descendant tree at once.

Note on authorization: the kit does not gate these for the operator. The *assistant* does not operate these against
real targets without the shop's signed go-ahead - that is a rule on the AI (process/paperwork), not kit software.
"""
import json
import os
import sys
import re
import time
if os.path.dirname(os.path.realpath(__file__)) not in sys.path:     # loaded by its path (a test): its folder too
    sys.path.append(os.path.dirname(os.path.realpath(__file__)))
import digiconf  # noqa: E402  (where this install is, and whose desktop it serves)

# the paths the kit uses; tests override them with env so nothing has to be written under /etc or /run
# The log lives in a ROOT-OWNED folder. It used to be under the kit user's home, and this runs as root: the user
# could point the log's name at any file and root would append to it (review, 9 Dec 2026). See log().
AUDIT = os.environ.get('DIGI_WA_AUDIT') or '/var/log/digitalis/wifi-audit.log'
OUTDIRS = (os.path.join(digiconf.user_home(), 'job', 'sniff'), '/run/digi-wifi-audit')       # the two places the page server ever asks for


def outdir_ok(d):
    """Captures go to the job vault or to memory. The runner took any folder; as root, that is any folder at all.
    (RUN and VAULT_SNIFF are the two unless a test has moved them; sudo does not pass a caller's environment on.)"""
    return d in (None, '') or d in OUTDIRS or os.path.abspath(d) in (os.path.abspath(RUN), os.path.abspath(VAULT_SNIFF))
RUN = os.environ.get('DIGI_WA_RUN') or '/run/digi-wifi-audit'          # state.json and pid while a run is on
MON = os.environ.get('DIGI_WA_MON') or 'wlan0mon'                      # the monitor-mode interface
ACTIONS = ('deauth', 'handshake', 'wifite', 'mdk4_deauth', 'mdk4_beacon')
CAPTURES = ('handshake', 'wifite')                   # the actions that write captures
HARD_MAX_SECS = 900                                   # a run never lasts longer than this (an auto-stop; Stop ends it early)
BSSID_RE = re.compile(r'^([0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}$')
MAC_RE = re.compile(r'([0-9A-Fa-f]{2}[:-]){5}[0-9A-Fa-f]{2}')
RUNLOGS = os.environ.get('DIGI_WA_RUNLOGS') or '/var/log/digitalis/wifi-audit-runs'   # each run's tool output, root only
RUNLOGS_KEEP = 30
VAULT_SNIFF = os.environ.get('DIGI_WA_VAULT') or OUTDIRS[0]   # the job vault's sniff folder: the only place a capture is saved
TMP = os.environ.get('DIGI_WA_TMP') or '/tmp'          # where Wifite keeps its own capture while it works
# Room. A capture writes every frame of its network: a busy one fills hundreds of MB in minutes (11 Dec 2026: a
# five-minute capture filled /run, a memory filesystem the kit's Remote Help shares, and Remote Help could not start).
# So a run does not start, and stops early, when a filesystem it writes to (its capture folder, its run folder, /tmp)
# falls under its floor, or the kit's free memory does (/run and often /tmp live in memory).
FLOOR_MIN, FLOOR_PART, FLOOR_MAX = 64 << 20, 0.10, 1 << 30   # 10% of the filesystem, at least 64 MB, at most 1 GB
MEM_FLOOR_MIN, MEM_FLOOR_PART = 256 << 20, 0.10                # the same for memory: 10% of it, at least 256 MB
GUARD_EVERY = 2.0                                               # seconds between looks while a run is on


def norm_bssid(b):
    return b.upper() if b and BSSID_RE.match(b.strip()) else None


def plain(s, n=64):
    """Text that is safe on one line of a log: no control characters, so nothing in it can start a new line."""
    return re.sub(r'[\x00-\x1f\x7f]', '?', str(s if s is not None else ''))[:n]


def check_essid(essid):
    """A network name as the tools take it: 1 to 32 bytes with no control characters, else Denied."""
    if essid in (None, ''):
        return None
    e = str(essid)
    if not 1 <= len(e.encode('utf-8', 'replace')) <= 32 or re.search(r'[\x00-\x1f\x7f]', e):
        raise Denied('a network name is 1 to 32 bytes with no control characters')
    return e


class Denied(Exception):
    """A malformed request (e.g. a transmit action with no target); nothing runs."""


def build_cmd(action, mon, bssid=None, essid=None, channel=None, client=None, secs=60, outdir=None):
    """The argv for an action. Raises Denied on a bad shape so nothing malformed ever runs."""
    b = norm_bssid(bssid or '')
    secs = max(5, min(HARD_MAX_SECS, int(secs)))
    try:
        ch = int(channel) if channel not in (None, '') else None
    except (TypeError, ValueError):
        raise Denied('the channel is a number')
    essid = check_essid(essid)
    if not outdir_ok(outdir):
        raise Denied('captures go to the job vault or to memory, nowhere else')
    if action in ('deauth', 'handshake', 'wifite', 'mdk4_deauth') and not b:
        raise Denied('a BSSID is required for %s' % action)
    if action == 'deauth':
        # a burst of deauth to one AP (optionally one client); `timeout` ends it.
        # aireplay-ng has no channel option and refuses ("fixed channel: -1") on drivers that report -1
        # (this kit's nexmon driver does when the monitor isn't pinned), so set the AP's channel first and
        # pass --ignore-negative-one. `exec` so `timeout`'s signal reaches aireplay-ng, not the wrapper shell.
        c = norm_bssid(client or '')
        inner = ('iw dev %s set channel %d 2>/dev/null; ' % (mon, ch)) if ch else ''
        inner += 'exec aireplay-ng --deauth 0 --ignore-negative-one -a %s%s %s' % (b, (' -c %s' % c) if c else '', mon)
        return ['timeout', str(secs), 'sh', '-c', inner]
    if action == 'handshake':
        base = os.path.join(outdir or '.', 'handshake')
        cmd = ['timeout', str(secs), 'airodump-ng', '--bssid', b, '-w', base, '--output-format', 'pcap']
        if ch:
            cmd += ['-c', str(ch)]
        return cmd + [mon]
    if action == 'wifite':
        cmd = ['timeout', str(secs), 'wifite', '-i', mon, '--bssid', b, '--no-wps', '--kill']
        if ch:
            cmd += ['-c', str(ch)]
        return cmd
    if action == 'mdk4_deauth':
        cmd = ['timeout', str(secs), 'mdk4', mon, 'd', '-B', b]
        if ch:
            cmd += ['-c', str(ch)]
        return cmd
    if action == 'mdk4_beacon':
        # beacon flood fabricates APs; it has no target BSSID, just a name
        cmd = ['timeout', str(secs), 'mdk4', mon, 'b', '-n', (essid or 'SPECTRAL-TEST')[:32]]
        if ch:
            cmd += ['-c', str(ch)]
        return cmd
    raise Denied('unknown action')


def log(action, bssid=None, essid=None, secs=None, note='', path=AUDIT):
    """Append one line to the audit log (kept on the kit; job output gives counts only, never this)."""
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        # O_NOFOLLOW: if the name is a symbolic link, fail rather than write wherever it points. plain(): the
        # network name is the caller's text, and with a line break in it a caller could add a line of its own.
        fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT | os.O_NOFOLLOW, 0o644)
        with os.fdopen(fd, 'a', encoding='utf-8') as f:
            f.write('%s\t%s\t%s\t%ss\t%s\n' % (time.strftime('%Y-%m-%dT%H:%M:%S'), plain(action, 24),
                    norm_bssid(bssid or '') or plain(essid) or '-', secs if secs is not None else '-',
                    plain(note)))
    except OSError:
        pass


def audit_tail(n=12, path=AUDIT):
    try:
        return [l.rstrip('\n') for l in open(path, encoding='utf-8', errors='replace')][-n:]
    except OSError:
        return []


# ---------------------------------------------------------------- the root helper (sudo -n digi-wifi-audit ...)
# run as root by the page server after monitor mode is on. One time-capped action at a time; state in RUN.
def _state_path():
    return os.path.join(RUN, 'state.json')


def read_state():
    try:
        s = json.load(open(_state_path(), encoding='utf-8'))
    except (OSError, ValueError):
        return {'state': 'idle'}
    if s.get('state') == 'running':                       # the daemon may be gone without having written 'done'
        pid = s.get('pid')
        alive = False
        try:
            alive = pid and 'wifiaudit' in open('/proc/%d/cmdline' % pid, 'rb').read().decode('ascii', 'replace')
        except (OSError, ValueError):
            alive = False
        if not alive:
            s = dict(s, state='ended', ended=True)
        elif s.get('secs') and time.time() > s.get('started', 0) + s['secs'] + 5:
            s = dict(s, state='running', overrun=True)
    return s


def _write_state(s):
    try:
        os.makedirs(RUN, exist_ok=True)
        with open(_state_path() + '.tmp', 'w', encoding='utf-8') as f:
            json.dump(s, f)
        os.replace(_state_path() + '.tmp', _state_path())
    except OSError:
        pass


def status():
    """How many seconds are left on the current run (0 when nothing is on)."""
    s = read_state()
    if s.get('state') != 'running':
        return 0
    return max(0, int(s.get('started', 0) + s.get('secs', 0) - time.time()))


def _log_blob():
    try:
        return open(os.path.join(RUN, 'last.log'), encoding='utf-8', errors='replace').read()
    except OSError:
        return ''


def _progress(action, blob):
    """One safe line on what a running action is doing - fixed phrases and counts only, never a BSSID or ESSID."""
    low = blob.lower()
    if action == 'deauth':
        n = low.count('acks')
        return ('sending deauth - %d bursts' % n) if n else 'sending deauth frames...'
    if action == 'handshake':
        return 'WPA handshake captured!' if 'wpa handshake' in low else 'listening for a handshake...'
    if action == 'wifite':
        if 'captured' in low or 'wpa handshake' in low:
            return 'handshake captured'
        return 'attacking...' if ('attacking' in low or 'deauth' in low) else 'scanning for the target...'
    if action == 'mdk4_deauth':
        return 'flooding deauth frames...'
    if action == 'mdk4_beacon':
        return 'broadcasting fake APs...'
    return 'running...'


def _why(blob):
    """The tool's own last error line, for a failed run: MAC addresses masked, anything quoted dropped (a network
    name may be quoted), short. Empty if the output has no such line."""
    words = ('error', 'fail', 'no such', 'unable', 'invalid', 'denied', 'is down', 'not found', 'cannot', "couldn't",
             'could not', 'fixed channel', 'no beacon', 'not supported')
    for ln in reversed([x.strip() for x in blob.replace('\r', '\n').splitlines() if x.strip()]):
        if any(w in ln.lower() for w in words):
            ln = re.sub(r'"[^"]*"|\'[^\']*\'', '"..."', MAC_RE.sub('<mac>', ln))
            return ln[:90]
    return ''


def summarize(action, rc, secs, blob):
    """A short, safe result for a finished run (no BSSID/ESSID). A failure ends with the tool's own reason."""
    out = _summarize(action, rc, secs, blob)
    if rc not in (0, 124, 127) and 'error' in out:
        why = _why(blob)
        if why:
            out += ': ' + why
    return out


def _summarize(action, rc, secs, blob):
    low = blob.lower()
    if rc == 127:
        return 'the tool is not installed on this kit'
    ran = rc in (0, 124)
    if action == 'deauth':
        return ('deauth transmitted for %ds' % secs) if ran else ('error - could not transmit (rc %s)' % rc)
    if action == 'handshake':
        if 'wpa handshake' in low:
            return 'WPA handshake captured'
        return ('listened %ds - no handshake (needs a client on the network)' % secs) if ran else ('error (rc %s)' % rc)
    if action == 'wifite':
        if 'captured' in low or 'wpa handshake' in low:
            return 'handshake captured'
        return 'ran - no handshake found (needs a client on the network)' if rc == 0 else ('error (rc %s)' % rc)
    if action == 'mdk4_deauth':
        return ('deauth flood ran for %ds' % secs) if ran else ('error (rc %s)' % rc)
    if action == 'mdk4_beacon':
        return ('beacon flood ran for %ds (fake APs broadcast)' % secs) if ran else ('error (rc %s)' % rc)
    return 'done (rc %s)' % rc


def detail():
    """Status for the kit's audit screen: phase, seconds left and a safe progress note while running; the result
    once a run finishes. No BSSID/ESSID (never put in the served state or job output)."""
    s = read_state()
    stt = s.get('state', 'idle')
    out = {'state': stt, 'action': s.get('action')}
    if stt == 'running':
        out['left'] = max(0, int(s.get('started', 0) + s.get('secs', 0) - time.time()))
        out['secs'] = s.get('secs')
        out['note'] = _progress(s.get('action'), _log_blob())
    elif stt in ('done', 'stopped', 'ended'):
        out['rc'] = s.get('rc')
        out['result'] = s.get('result') or ('stopped' if stt == 'stopped' else None)
        out['ended'] = s.get('ended')
    return out


def _floor(total):
    """The room a filesystem keeps free while a run writes to it. DIGI_WA_FLOOR_MB is for tests (sudo does not pass
    a caller's environment on)."""
    test = os.environ.get('DIGI_WA_FLOOR_MB')
    if test:
        return int(float(test) * (1 << 20))
    return min(FLOOR_MAX, max(FLOOR_MIN, int(total * FLOOR_PART)))


def _mem_floor(total):
    test = os.environ.get('DIGI_WA_MEMFLOOR_MB')                  # tests only, as above
    if test:
        return int(float(test) * (1 << 20))
    return max(MEM_FLOOR_MIN, int(total * MEM_FLOOR_PART))


def _meminfo():
    """(MemTotal, MemAvailable) in bytes, or None."""
    try:
        m = {}
        for ln in open('/proc/meminfo'):
            k, _, v = ln.partition(':')
            if k in ('MemTotal', 'MemAvailable'):
                m[k] = int(v.split()[0]) * 1024
        return m['MemTotal'], m['MemAvailable']
    except (OSError, KeyError, ValueError, IndexError):
        return None


def room_paths(outdir):
    """The folders a run writes to: its captures, its run folder (the tool's output) and /tmp (Wifite's work)."""
    out = []
    for p in (outdir or RUN, RUN, TMP):
        if p and p not in out:
            out.append(p)
    return out


def _existing(p):
    """p, or the nearest folder above it that exists (the run folder is made when the run starts)."""
    p = os.path.abspath(p)
    while not os.path.exists(p) and os.path.dirname(p) != p:
        p = os.path.dirname(p)
    return p


def where_word(p):
    """A folder in the words the kit's screen uses."""
    if p == 'memory':
        return "the kit's memory"
    if os.path.abspath(p) == os.path.abspath(VAULT_SNIFF):
        return 'the job vault'
    if os.path.abspath(p) == os.path.abspath(RUN) or p.startswith('/run/'):
        return 'memory (/run)'
    return p


def short_of_room(paths, mem=True):
    """The first place a run must not fill any further, as (folder or 'memory', MB left), else None. mem: also the
    kit's free memory (a capture in /run or a /tmp in memory takes it)."""
    seen = set()
    for p in paths:
        q = _existing(p)
        try:
            dev = os.stat(q).st_dev
            st = os.statvfs(q)
        except OSError:
            continue
        if dev in seen:
            continue
        seen.add(dev)
        free, total = st.f_bavail * st.f_frsize, st.f_blocks * st.f_frsize
        if total and free < _floor(total):
            return p, free >> 20
    m = _meminfo() if mem else None
    if m and m[1] < _mem_floor(m[0]):
        return 'memory', m[1] >> 20
    return None


def hand_over(folder, since):
    """Captures a run made in the job vault go to the vault's user, readable by them alone: the tools run as root, and
    Wifite also makes a folder of its own (hs). Only what this run made: root's files changed since it started, with
    one name each, opened without following a link and found through the folder already opened, so a name the
    vault's user swaps for a link meanwhile is not followed. Returns how many it handed over."""
    import stat
    n = 0
    try:
        top = os.open(folder, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    except OSError:
        return 0
    try:
        own = os.fstat(top)
        if own.st_uid == 0:                                    # not a vault folder: nothing to hand over
            return 0

        def fix(dfd, name, want_dir):
            nonlocal n
            flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | (os.O_DIRECTORY if want_dir else 0)
            try:
                fd = os.open(name, flags, dir_fd=dfd)
            except OSError:
                return None
            keep = False
            try:
                s = os.fstat(fd)
                ok = (s.st_uid == 0 and s.st_mtime >= since - 2 and
                      (stat.S_ISDIR(s.st_mode) if want_dir else (stat.S_ISREG(s.st_mode) and s.st_nlink == 1)))
                if ok:
                    os.fchown(fd, own.st_uid, own.st_gid)
                    os.fchmod(fd, 0o700 if want_dir else 0o600)
                    n += 1
                keep = want_dir and stat.S_ISDIR(s.st_mode)        # the caller lists it, then closes it
            except OSError:
                pass
            finally:
                if not keep:
                    os.close(fd)
            return fd if keep else None

        for name in os.listdir(top):
            try:
                s = os.stat(name, dir_fd=top, follow_symlinks=False)
            except OSError:
                continue
            if stat.S_ISREG(s.st_mode):
                fix(top, name, False)
            elif stat.S_ISDIR(s.st_mode) and name == 'hs':     # Wifite's own folder of handshakes
                sub = fix(top, name, True)
                if sub is None:
                    continue
                try:
                    for inner in os.listdir(sub):
                        try:
                            if stat.S_ISREG(os.stat(inner, dir_fd=sub, follow_symlinks=False).st_mode):
                                fix(sub, inner, False)
                        except OSError:
                            continue
                finally:
                    os.close(sub)
    except OSError:
        pass
    finally:
        os.close(top)
    return n


def _descendants(pid):
    """pid and every process under it (timeout puts the tool in its own group, so a group kill isn't enough)."""
    kids = {}
    for e in os.listdir('/proc'):
        if not e.isdigit():
            continue
        try:
            fields = open('/proc/%s/stat' % e, 'rb').read().decode('ascii', 'replace').rsplit(')', 1)[1].split()
            kids.setdefault(int(fields[1]), []).append(int(e))   # ppid -> [child pids]
        except (OSError, ValueError, IndexError):
            continue
    out, stack = [], [pid]
    while stack:
        p = stack.pop()
        out.append(p)
        stack.extend(kids.get(p, []))
    return out


def keep_run_log(action, how):
    """Keep this run's tool output past a restart (the run folder is in memory): root only, the newest few."""
    try:
        os.makedirs(RUNLOGS, mode=0o700, exist_ok=True)
        now = time.time()
        name = '%s.%03d-%s-%s.log' % (time.strftime('%Y%m%d-%H%M%S', time.localtime(now)), int(now * 1000) % 1000,
                                      re.sub(r'[^a-z0-9_]', '', str(action))[:16] or 'run',
                                      re.sub(r'[^a-z0-9=-]', '', str(how))[:16])
        fd = os.open(os.path.join(RUNLOGS, name), os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, 'w', encoding='utf-8') as fh:
            fh.write(_log_blob()[-200000:])
        logs = sorted(n for n in os.listdir(RUNLOGS) if n.endswith('.log'))
        for n in logs[:-RUNLOGS_KEEP]:
            os.unlink(os.path.join(RUNLOGS, n))
        return name
    except OSError:
        return None


def save_capture(dest):
    """Copy the newest handshake capture kept in memory into the job vault, so it survives a restart. The destination
    must be the vault's sniff folder, reached with no link on the way, and only while the vault is open."""
    import stat
    if dest != VAULT_SNIFF:
        return False, 'captures are only saved to the job vault'
    try:
        d = os.lstat(dest)
    except OSError:
        return False, 'the job vault is closed: open it first'
    if not stat.S_ISDIR(d.st_mode) or os.path.realpath(dest) != dest or d.st_uid == 0:
        return False, 'the job vault folder is not as expected; nothing saved'
    caps = []
    for folder in (RUN, os.path.join(RUN, 'hs')):          # airodump's captures, and Wifite's own folder of them
        try:
            if folder != RUN and not stat.S_ISDIR(os.lstat(folder).st_mode):
                continue
            names = os.listdir(folder)
        except OSError:
            continue
        for n in names:
            if n.startswith('handshake') and n.endswith('.cap'):
                try:
                    s = os.lstat(os.path.join(folder, n))
                except OSError:
                    continue
                if stat.S_ISREG(s.st_mode) and s.st_size > 24:
                    caps.append((s.st_mtime, os.path.join(folder, n)))
    if not caps:
        return False, 'no handshake capture in memory (one made while the vault was open is already in it)'
    when, src = max(caps)
    name = 'handshake-%s.cap' % time.strftime('%Y%m%d-%H%M%S', time.localtime(when))
    dst = os.path.join(dest, name)
    try:
        fd = os.open(dst, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    except FileExistsError:
        return True, 'already saved as %s' % name
    except OSError as exc:
        return False, 'could not save: %s' % (exc.strerror or exc)
    with os.fdopen(fd, 'wb') as out, open(src, 'rb') as inp:
        out.write(inp.read())
        os.fchown(out.fileno(), d.st_uid, d.st_gid)   # the file just made, not a name the vault's user could swap for a link
    log('handshake', None, None, None, 'saved to the job vault as %s' % name)
    return True, 'saved %s to the job vault' % name


def _kill_tree(pid):
    """SIGTERM, then SIGKILL, to pid and every process under it. True if a signal reached one."""
    import signal
    hit = False
    for sig in (signal.SIGTERM, signal.SIGKILL):
        for p in _descendants(pid):
            try:
                os.kill(p, sig)
                hit = True
            except OSError:
                pass
        time.sleep(0.4)
        try:
            os.kill(pid, 0)                           # still there? escalate to SIGKILL
        except OSError:
            break
    return hit


def stop():
    """Stop any run at once: kill the daemon and every process under it. Returns what it stopped."""
    s = read_state()
    pid = s.get('pid')
    killed = False
    if s.get('state') == 'running' and pid:
        killed = _kill_tree(pid)
    if s.get('state') == 'running':
        log(s.get('action'), s.get('bssid'), s.get('essid'), note='stopped')
        keep_run_log(s.get('action'), 'stopped')
        if s.get('dir') and os.path.abspath(s['dir']) != os.path.abspath(RUN):
            hand_over(s['dir'], s.get('started') or 0)   # the daemon that would have done it is gone
        blob = _log_blob().lower()
        got = s.get('action') in ('handshake', 'wifite') and ('wpa handshake' in blob or 'captured' in blob)
        _write_state(dict(s, state='stopped', ended=time.time(),
                          result='stopped - WPA handshake captured' if got else 'stopped'))
    return 'stopped %s' % s.get('action') if killed else 'nothing was running'


def run_action(action, bssid=None, essid=None, client=None, channel=None, secs=60, outdir=None):
    """Run one time-capped action as a detached process group. Returns (ok, message). Ungated: the caller (the kit
    operator, through the page server) has already chosen the target; this shapes, caps, runs and logs it."""
    if action not in ACTIONS:
        return False, 'unknown action'
    if status() > 0:
        return False, 'an audit action is already running (stop it first)'
    try:
        secs = max(5, min(HARD_MAX_SECS, int(secs)))
        argv = build_cmd(action, MON, bssid=bssid, essid=essid, channel=channel, client=client, secs=secs, outdir=outdir)
    except Denied as exc:
        return False, 'bad request: %s' % exc
    if not os.path.exists('/sys/class/net/%s' % MON) and not os.environ.get('DIGI_WA_NOIFCHECK'):
        return False, 'monitor mode (%s) is not up' % MON
    work = outdir or RUN                                  # the tools run in the capture folder: Wifite keeps its own there
    capture = action in CAPTURES
    paths = room_paths(outdir) if capture else [RUN]      # the others only write their output to the run folder
    short = short_of_room(paths, mem=capture)
    if short:
        return False, 'not enough room to start: %s has %d MB left (a capture could fill it)' % (
            where_word(short[0]), short[1])
    msg = 'running %s against %s for %ds' % (action, norm_bssid(bssid or '') or essid, secs)
    pid = os.fork()                                       # double-fork: the parent returns at once, the daemon runs on
    if pid > 0:
        os.waitpid(pid, 0)                                # reap the intermediate
        time.sleep(0.5)                                   # let the daemon write 'running' before we answer
        return True, msg
    try:
        if os.fork() > 0:
            os._exit(0)                                   # the intermediate exits; the daemon re-parents to init
        os.setsid()                                       # the daemon becomes its own session/group leader (pgid == pid),
        import signal                                     # so 'stop' can killpg the whole tree (timeout, the tool, its children)
        signal.signal(signal.SIGHUP, signal.SIG_IGN)
        dn = os.open(os.devnull, os.O_RDWR)               # detach stdio: survive the launcher's pipes closing
        for fd in (0, 1, 2):
            os.dup2(dn, fd)
        os.makedirs(RUN, exist_ok=True)
        started = time.time()
        _write_state({'state': 'running', 'action': action, 'bssid': norm_bssid(bssid or '') or None, 'essid': essid,
                      'started': started, 'secs': secs, 'pid': os.getpid(), 'dir': work})
        log(action, bssid, essid, secs, 'start')
        import subprocess
        short = None
        with open(os.path.join(RUN, 'last.log'), 'w') as out:
            proc = subprocess.Popen(argv, stdout=out, stderr=subprocess.STDOUT, cwd=work)
            while True:                                   # the room guard: a look every GUARD_EVERY seconds
                try:
                    rc = proc.wait(timeout=GUARD_EVERY)
                    break
                except subprocess.TimeoutExpired:
                    short = short_of_room(paths, mem=capture)
                    if short:
                        _kill_tree(proc.pid)
                        rc = proc.wait()
                        break
        keep_run_log(action, 'room' if short else 'rc%s' % rc)
        if os.path.abspath(work) != os.path.abspath(RUN):
            hand_over(work, started)
        s = read_state()
        if s.get('state') == 'running':                   # only our own run writes the ending (stop may have won)
            if short:
                low = _log_blob().lower()
                got = capture and ('wpa handshake' in low or 'captured' in low)
                result = '%s - stopped early: %s had %d MB left' % (
                    'WPA handshake captured' if got else ('no handshake yet' if capture else 'ran'),
                    where_word(short[0]), short[1])
                _write_state(dict(s, state='done', rc=rc, result=result, ended=time.time(), room=where_word(short[0])))
                log(action, bssid, essid, secs, 'stopped early: %s short' % where_word(short[0]))
            else:
                result = summarize(action, rc, secs, _log_blob())
                _write_state(dict(s, state='done', rc=rc, result=result, ended=time.time()))
                log(action, bssid, essid, secs, 'done rc=%s' % rc)
    except Exception:
        pass
    finally:
        os._exit(0)


def main(argv):
    import argparse
    p = argparse.ArgumentParser(prog='digi-wifi-audit', description='Wi-Fi audit (transmit) runner - lab / permission only')
    sub = p.add_subparsers(dest='cmd')
    r = sub.add_parser('run')
    r.add_argument('--action', required=True)
    r.add_argument('--bssid')
    r.add_argument('--essid')
    r.add_argument('--client')
    r.add_argument('--channel')
    r.add_argument('--secs', type=int, default=60)
    r.add_argument('--outdir')
    sub.add_parser('status')
    sub.add_parser('stop')
    sub.add_parser('state')
    sv = sub.add_parser('save')
    sv.add_argument('--to', required=True)
    a = p.parse_args(argv)
    if a.cmd == 'save':
        ok, msg = save_capture(a.to)
        print(msg)
        return 0 if ok else 3
    if a.cmd == 'run':
        ok, msg = run_action(a.action, bssid=a.bssid, essid=a.essid, client=a.client, channel=a.channel,
                             secs=a.secs, outdir=a.outdir)
        print(msg)
        return 0 if ok else 3
    if a.cmd == 'stop':
        print(stop())
        return 0
    if a.cmd == 'state':
        print(json.dumps(read_state()))
        return 0
    print('left %ds' % status())
    return 0


if __name__ == '__main__':
    import sys
    sys.exit(main(sys.argv[1:]))
