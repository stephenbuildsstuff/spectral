# SPDX-License-Identifier: GPL-3.0-or-later
"""digi-csi: Wi-Fi sensing for the radar. The built-in Wi-Fi listens to the router with the nexmon_csi firmware.
(Spectral, 17 Nov 2026)

  sudo digi-csi run [--minutes N]  used by the radio app (as root, through sudo): loads the sensing firmware, takes the
                                   Wi-Fi off its network, and writes one JSON line per report from the router to its
                                   output. Stops when its input closes or says "stop", after N minutes (default 60),
                                   or on a signal, and then always loads the normal firmware again and reconnects.
  sudo digi-csi restore            puts the normal firmware back and reconnects (if a session left it otherwise)
  digi-csi status                  is sensing on; which firmware runs
  (digi-csi watch PID              the safety watcher each session starts with systemd-run: if the session ends
                                   without giving the Wi-Fi back, the watcher does it)

Listen only: the firmware measures the frames of the router the kit was connected to (its address is the filter) and
hands each report to the kit; nothing is sent on the air. Never on a job- customer network. The reports stay in the
radio app's memory: nothing is saved, and the log has no addresses or names. Uses /opt/digitalis/csi (the firmware
and csi.py, from the CSI tests of 17 Nov 2026).

What the radar gets for each report: its group (frame kind / values / which half of the channel it fills), how much
its amplitude pattern changed since the group's last report (c), and how far the last second's pattern is from the
last ten seconds' (s). The movement layer (motion.py) learns what is still for the room.
"""
import collections
import fcntl
import json
import os
import select
import signal
import socket
import statistics
import subprocess
import sys
import time
if os.path.dirname(os.path.realpath(__file__)) not in sys.path:     # loaded by its path (a test): its folder too
    sys.path.append(os.path.dirname(os.path.realpath(__file__)))
import digiconf  # noqa: E402  (where this install is, and whose desktop it serves)

CSI_DIR = os.environ.get('DIGI_CSI_DIR') or '/opt/digitalis/csi'
RUN = os.environ.get('DIGI_CSI_RUN') or '/run/digi-csi'
FWP = os.environ.get('DIGI_CSI_FWP') or '/sys/module/firmware_class/parameters/path'
SYSNET = os.environ.get('DIGI_CSI_SYSNET') or '/sys/class/net'
DT = os.environ.get('DIGI_CSI_DT') or '/proc/device-tree'
LOG = os.environ.get('DIGI_CSI_LOG') or '/var/log/digitalis/csi-sense.log'
REPORTS = os.environ.get('DIGI_CSI_REPORT_IFACE') or 'wlan0'      # tests: a veth with made-up reports
TEST = os.environ.get('DIGI_CSI_TEST') == '1'                       # tests: no netlink, no driver check
TOOL = os.environ.get('DIGI_CSI_TOOL') or digiconf.sbin('digi-csi')
NEXMON_KO = '/lib/modules/%s/updates/digitalis-nexmon/brcmfmac.ko' % os.uname().release
sys.path.insert(0, CSI_DIR)
import csi  # noqa: E402

ACTIVE = os.path.join(RUN, 'active')
SESSION = os.path.join(RUN, 'session.json')


class Stop(Exception):
    pass


def log(msg):
    try:
        os.makedirs(os.path.dirname(LOG), exist_ok=True)
        with open(LOG, 'a') as f:
            f.write('%s %s\n' % (time.strftime('%Y-%m-%d %H:%M:%S'), msg))
    except OSError:
        pass


def sh(cmd, timeout=30):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return r.returncode, r.stdout
    except (OSError, subprocess.SubprocessError):
        return 1, ''


def fwid():
    rc, out = sh(['ethtool', '-i', 'wlan0'], 10)
    for line in out.splitlines():
        if line.startswith('firmware-version:'):
            return line.split(':', 1)[1].strip()
    return ''


def nmstate():
    rc, out = sh(['nmcli', '-t', '-f', 'DEVICE,STATE', 'dev'], 10)
    for line in out.splitlines():
        if line.startswith('wlan0:'):
            return line.split(':', 1)[1]
    return 'absent'


def connected():
    return nmstate() == 'connected'


def wait(cond, secs, step=0.5):
    end = time.time() + secs
    while time.time() < end:
        if cond():
            return True
        time.sleep(step)
    return cond()


def iface(name):
    return os.path.exists(os.path.join(SYSNET, name))


def nexmon_driver():
    if TEST:
        return True
    try:
        with open('/sys/module/brcmfmac/srcversion') as f:
            loaded = f.read().strip()
    except OSError:
        return False
    rc, out = sh(['modinfo', '-F', 'srcversion', NEXMON_KO], 10)
    return rc == 0 and out.strip() == loaded


def board():
    try:
        with open(os.path.join(DT, 'compatible'), 'rb') as f:
            return f.read().split(b'\0')[0].decode().replace('/', '-')
    except (OSError, UnicodeDecodeError):
        return ''


def fw_folder():
    return os.path.join(CSI_DIR, 'fw')


def set_fw_path(folder):
    with open(FWP, 'wb') as f:
        f.write(folder.encode() if folder else b'\0')


def load_fw(folder):
    """Reload the Wi-Fi driver; with a folder, the kernel looks there first for the firmware while it loads."""
    if iface('mon0'):
        sh(['ip', 'link', 'set', 'mon0', 'down'])
        sh(['iw', 'dev', 'mon0', 'del'])
    sh(['ip', 'link', 'set', 'wlan0', 'down'])
    set_fw_path(folder)
    sh(['rmmod', 'brcmfmac_cyw'])
    sh(['rmmod', 'brcmfmac'])
    rc, out = sh(['lsmod'])
    if any(line.split()[:1] == ['brcmfmac'] for line in out.splitlines()):
        set_fw_path(None)
        return False
    sh(['modprobe', 'brcmfmac'], 60)
    ok = wait(lambda: iface('wlan0') and fwid() != '', 30)
    time.sleep(3)                          # the driver also asks for its clm_blob and nvram; the path stays until then
    set_fw_path(None)
    return ok


def restore(normal, uuid, say=log):
    """The normal firmware, wlan0 back with NetworkManager, connected. Safe to run more than once."""
    try:
        if not TEST and csi.is_csi_firmware():
            csi.csi_set(csi.fw_chanspec(), on=False)
    except (OSError, ValueError):
        pass
    if iface('mon0'):
        sh(['ip', 'link', 'set', 'mon0', 'down'])
        sh(['iw', 'dev', 'mon0', 'del'])
    try:
        set_fw_path(None)
    except OSError:
        pass
    if not iface('wlan0'):
        need = True
    elif normal:
        need = fwid() != normal
    else:                                      # no session to compare with: reload only if the sensing firmware runs
        need = not TEST and csi.is_csi_firmware()
    if need:
        say('loading the normal firmware')
        if not load_fw(None):
            say('the normal firmware did not come up by itself')
    sh(['nmcli', 'dev', 'set', 'wlan0', 'managed', 'yes'])
    if not wait(connected, 25, 1):
        if uuid and sh(['nmcli', 'con', 'up', 'uuid', uuid], 60)[0] != 0:
            sh(['nmcli', 'dev', 'connect', 'wlan0'], 60)
        elif not uuid:
            sh(['nmcli', 'dev', 'connect', 'wlan0'], 60)
        wait(connected, 30, 1)
    return connected(), (fwid() == normal) if normal else None


def other_links():
    rc, out = sh(['ip', '-4', 'route', 'show', 'default'], 10)
    devs = []
    for line in out.splitlines():
        p = line.split()
        if 'dev' in p:
            d = p[p.index('dev') + 1]
            if d != 'wlan0' and d not in devs:
                devs.append(d)
    return devs


def job_network():
    rc, out = sh(['nmcli', '-t', '-f', 'NAME', 'con', 'show', '--active'], 10)
    return any(line.startswith('job-') for line in out.splitlines())


def router():
    rc, out = sh(['iw', 'dev', 'wlan0', 'link'], 10)
    for line in out.splitlines():
        if line.startswith('Connected to '):
            return csi.mac_bytes(line.split()[2])
    return None


def conn_uuid():
    rc, out = sh(['nmcli', '-t', '-f', 'UUID,DEVICE', 'con', 'show', '--active'], 10)
    for line in out.splitlines():
        u, _, d = line.partition(':')
        if d == 'wlan0':
            return u
    return ''


def pid_alive(pid):
    try:
        with open('/proc/%d/cmdline' % pid, 'rb') as f:
            return b'csisense' in f.read()
    except OSError:
        return False


# -- the features the radar gets ------------------------------------------------------------------------------
class Group:
    def __init__(self):
        self.recent = collections.deque(maxlen=30)
        self.idx, self.t_mask, self.prev = None, 0.0, None
        self.reset()

    def reset(self):
        self.win = collections.deque()            # (t, normalised pattern, in the last second?) for the last 11 s
        self.fast = self.ref = None                # sums of the patterns of the last second / of the 10 s before it
        self.n_fast = self.n_ref = 0
        self.cs = collections.deque(maxlen=900)   # the group's recent changes, for what counts as calm
        self.calm, self.t_calm = None, 0.0


def pct(xs, p):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, max(0, int(round(p / 100.0 * (len(xs) - 1)))))]


class Features:
    """Per frame group: the change from its last report (c) and the distance of the last second's mean pattern from
    the mean of the 10 s before it (s), both on the sub-carriers that carry signal, each report divided by its median.
    Only calm reports (a change under 4 times the group's quieter quarter) go into those means, so a walk leaves no
    tail; someone who stopped in a new place shows until the 10 s before hold only the new place (as the Wi-Fi
    level's shift, at most 11 s)."""
    MASK_EVERY = 300.0
    FAST, REF = 1.0, 10.0

    def __init__(self):
        self.groups = {}

    def add(self, rep, t):
        amp = csi.amplitude(rep['iq'])
        n = rep['n']
        cand = csi.candidates(n)
        up = sum(amp[i] for i in cand if i < n // 2)
        lo = sum(amp[i] for i in cand if i > n // 2)
        occ = 'F' if n == 64 else 'U' if up > 4 * lo else 'L' if lo > 4 * up else 'F'
        key = '%s/%d/%s' % (csi.fc_name(rep['fc']), n, occ)
        g = self.groups.get(key)
        if g is None:
            if len(self.groups) >= 16:
                return None
            g = self.groups[key] = Group()
        g.recent.append(amp)
        if (g.idx is None and len(g.recent) >= 20) or (g.idx is not None and t - g.t_mask > self.MASK_EVERY):
            mask = csi.active_mask(list(g.recent))
            idx = [i for i, k in enumerate(mask) if k]
            if idx != g.idx:
                g.prev = None
                g.reset()
            g.idx, g.t_mask = idx, t
        if not g.idx:
            return None
        vals = [amp[i] for i in g.idx]
        m = statistics.median(vals)
        if m <= 0:
            return None
        norm = [v / m for v in vals]
        c = None
        if g.prev is not None and t - g.prev[0] <= 1.0:
            c = sum(abs(a - b) for a, b in zip(norm, g.prev[1])) / len(norm)
        g.prev = (t, norm)
        if g.fast is None:
            g.fast, g.ref = [0.0] * len(norm), [0.0] * len(norm)
        if c is not None:
            g.cs.append(c)
            if t - g.t_calm >= 2 and len(g.cs) >= 30:
                g.calm, g.t_calm = 4 * pct(g.cs, 25), t
        if c is not None and (g.calm is None or c <= g.calm):
            g.win.append([t, norm, True])             # running sums: each pattern enters, moves over, leaves once
            g.fast = [a + b for a, b in zip(g.fast, norm)]
            g.n_fast += 1
        for e in g.win:
            if not e[2] or t - e[0] <= self.FAST:
                if e[2]:
                    break
                continue
            e[2] = False
            g.fast = [a - b for a, b in zip(g.fast, e[1])]
            g.ref = [a + b for a, b in zip(g.ref, e[1])]
            g.n_fast, g.n_ref = g.n_fast - 1, g.n_ref + 1
        while g.win and t - g.win[0][0] > self.FAST + self.REF:
            e = g.win.popleft()
            if not e[2]:
                g.ref = [a - b for a, b in zip(g.ref, e[1])]
                g.n_ref -= 1
        s = None
        if g.n_fast >= 3 and g.n_ref >= 10 and g.win and t - g.win[0][0] >= 0.5 * (self.FAST + self.REF):
            s = sum(abs(a / g.n_fast - b / g.n_ref) for a, b in zip(g.fast, g.ref)) / len(norm)
        return {'k': 'csi', 't': round(t, 3), 'g': key, 'c': None if c is None else round(c, 4),
                's': None if s is None else round(s, 4), 'r': rep['rssi']}


# -- a session ------------------------------------------------------------------------------------------------
class Session:
    def __init__(self):
        self.gone = False

    def emit(self, o):
        if self.gone:
            return
        try:
            sys.stdout.write(json.dumps(o, separators=(',', ':')) + '\n')
            sys.stdout.flush()
        except (BrokenPipeError, OSError, ValueError):
            self.gone = True                  # the radio app went away: stop and give the Wi-Fi back

    def say(self, text, state=None, **kw):
        o = {'k': 'state', 's': state, 'n': text} if state else {'k': 'info', 'n': text}
        o.update(kw)
        self.emit(o)
        log(text)

    def precheck(self):
        if not nexmon_driver():
            return 'the Wi-Fi driver is not the nexmon port; sensing needs it'
        if not os.path.exists(os.path.join(fw_folder(), 'brcm', 'brcmfmac43455-sdio.%s.bin' % board())):
            return 'the sensing firmware is not installed (/opt/digitalis/csi)'
        if iface('wlan0mon') or iface('mon0'):
            return 'monitor mode is on (a sniffer?): give the Wi-Fi back first'
        if job_network():
            return 'not on a job- customer network'
        if not connected():
            return "connect the kit's Wi-Fi to your own network first: sensing listens to that router"
        if not TEST and csi.is_csi_firmware():
            return 'the sensing firmware is already loaded: run sudo digi-csi restore'
        return None

    def run(self, minutes):
        os.makedirs(RUN, mode=0o755, exist_ok=True)
        lockf = open(os.path.join(RUN, 'lock'), 'w')
        try:
            fcntl.flock(lockf, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            self.say('Wi-Fi sensing is already on, or still giving the Wi-Fi back', 'off')
            return 1
        problem = self.precheck()
        mac = cs = None
        if not problem:
            mac, cs = router(), csi.link_chanspec('wlan0')
            if mac is None or cs is None:
                problem = 'could not read the router the Wi-Fi is connected to'
        if problem:
            self.say(problem, 'off')
            return 1
        normal, uuid, other = fwid(), conn_uuid(), other_links()
        chtext = csi.chanspec_text(cs)
        self.say('loading the sensing firmware; the Wi-Fi leaves its network', 'starting', ch=chtext,
                 other=','.join(other))
        t0 = time.time()
        with open(SESSION, 'w') as f:
            os.chmod(SESSION, 0o600)
            json.dump({'normal': normal, 'uuid': uuid, 'started': t0, 'limit': minutes * 60, 'pid': os.getpid()}, f)
        with open(ACTIVE, 'w') as f:
            f.write(str(os.getpid()))
        rc, _ = sh(['systemd-run', '--unit=digi-csi-watch-%d' % os.getpid(), '--collect', '--quiet',
                    TOOL, 'watch', str(os.getpid())], 30)
        if rc != 0:
            os.unlink(ACTIVE)
            self.say('the safety watcher did not start; nothing was changed', 'off')
            return 1
        log('session: channel %s, other links %s, limit %d min' % (chtext, ','.join(other) or 'none', minutes))

        def stop(signum, frame):
            raise Stop('stopped by a signal')
        for s in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT):
            signal.signal(s, stop)
        why = 'stopped'
        try:
            sh(['nmcli', 'dev', 'set', 'wlan0', 'managed', 'no'])
            time.sleep(1)
            if not load_fw(fw_folder()):
                raise Stop('the sensing firmware did not come up')
            if not TEST and not csi.is_csi_firmware():
                raise Stop('the sensing firmware is not running after the reload')
            sh(['nmcli', 'dev', 'set', 'wlan0', 'managed', 'no'])       # the reloaded wlan0 is a new device
            time.sleep(1)
            sh(['ip', 'link', 'set', 'wlan0', 'up'])
            sh(['iw', 'dev', 'wlan0', 'set', 'power_save', 'off'])
            phy = os.path.basename(os.path.realpath(os.path.join(SYSNET, 'wlan0', 'phy80211')))
            if sh(['iw', 'phy', phy, 'interface', 'add', 'mon0', 'type', 'monitor'])[0] != 0 or \
                    sh(['ip', 'link', 'set', 'mon0', 'up'])[0] != 0:
                raise Stop('the monitor interface did not come up')
            if not TEST:
                csi.csi_set(cs, [mac])
                time.sleep(0.3)
                if csi.fw_chanspec() != cs:
                    raise Stop('the firmware did not take the router channel')
            self.say('listening to the router on %s' % chtext, 'on', ch=chtext, other=','.join(other))
            why = self.listen(mac, cs, t0 + minutes * 60, minutes)
        except Stop as e:
            why = str(e)
        except Exception as e:                   # whatever happens, the Wi-Fi goes back
            why = 'error: %s' % e
        finally:
            for s in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT):
                signal.signal(s, signal.SIG_IGN)
            self.say('%s; giving the Wi-Fi back' % why, 'stopping')
            ok, fw_ok = restore(normal, uuid)
            try:
                os.unlink(ACTIVE)
            except OSError:
                pass
            back = 'the Wi-Fi is back on its network' if ok else 'the Wi-Fi is NOT back on its network yet (%s)' % nmstate()
            if fw_ok is False:
                back += '; the normal firmware did not come back (restart the kit if the Wi-Fi stays off)'
            self.say(back, 'off')
        return 0

    def listen(self, mac, cs, deadline, minutes):
        sock = csi.open_reports(REPORTS)
        feats = Features()
        last, count, t_rate, resent = time.time(), 0, time.time(), False
        try:
            while True:
                now = time.time()
                if now >= deadline:
                    return 'sensing stopped after %d minutes' % minutes
                if self.gone:
                    return 'the radio app went away'
                r, _, _ = select.select([sock, sys.stdin], [], [], 0.5)
                if sys.stdin in r:
                    line = sys.stdin.readline()
                    if not line or line.strip() == 'stop':
                        return 'stopped'
                if sock in r:
                    for _ in range(64):
                        try:
                            fr = sock.recv(4096, socket.MSG_DONTWAIT)
                        except (BlockingIOError, InterruptedError):
                            break
                        rep = csi.parse(fr)
                        if rep is None or rep['src'] != mac:
                            continue
                        t = time.time()
                        out = feats.add(rep, t)
                        last, count = t, count + 1
                        if out:
                            self.emit(out)
                now = time.time()
                if now - t_rate >= 2:
                    self.emit({'k': 'rate', 'n': round(count / (now - t_rate), 1)})
                    count, t_rate = 0, now
                if now - last > 15 and not resent and not TEST:
                    resent = True
                    self.say('no reports for 15 s: asking the firmware again')
                    csi.csi_set(cs, [mac])
                if now - last > 40:
                    return 'no reports from the router for 40 s'
                if not iface('wlan0') or not iface('mon0'):
                    return 'the Wi-Fi interface went away'
        finally:
            sock.close()


def watch(pid):
    """Started by a session through systemd-run (outside the radio app): gives the Wi-Fi back if the session ends
    without doing it, or runs far past its limit."""
    log('watcher: on for session %d' % pid)
    try:
        with open(SESSION) as f:
            sess = json.load(f)
    except (OSError, ValueError):
        sess = {}
    late = sess.get('started', time.time()) + sess.get('limit', 3600) + 300
    while True:
        time.sleep(3)
        if not os.path.exists(ACTIVE):
            log('watcher: the session gave the Wi-Fi back; done')
            return 0
        if pid_alive(pid) and time.time() < late:
            continue
        if pid_alive(pid):
            log('watcher: the session is past its limit; stopping it')
            os.kill(pid, signal.SIGTERM)
            if wait(lambda: not pid_alive(pid), 90, 1) and not os.path.exists(ACTIVE):
                log('watcher: the session gave the Wi-Fi back; done')
                return 0
            if pid_alive(pid):
                os.kill(pid, signal.SIGKILL)
        log('watcher: the session ended without giving the Wi-Fi back; doing it now')
        ok, fw_ok = restore(sess.get('normal', ''), sess.get('uuid', ''), lambda m: log('watcher: ' + m))
        try:
            os.unlink(ACTIVE)
        except OSError:
            pass
        log('watcher: Wi-Fi %s; normal firmware %s' % ('back' if ok else 'NOT back', fw_ok))
        return 0


def main():
    a = sys.argv[1:]
    if not a or a[0] in ('-h', '--help'):
        print(__doc__)
        return 0
    if a[0] == 'status':
        try:
            pid = int(open(ACTIVE).read().strip())
        except (OSError, ValueError):
            pid = None
        print(json.dumps({'sensing': bool(pid and pid_alive(pid)), 'firmware': fwid(), 'wlan0': nmstate()}))
        return 0
    if os.geteuid() != 0:
        print('run it with sudo')
        return 1
    if a[0] == 'run':
        minutes = 60
        if len(a) >= 3 and a[1] == '--minutes':
            minutes = max(1, min(240, int(a[2])))
        return Session().run(minutes)
    if a[0] == 'watch' and len(a) == 2:
        return watch(int(a[1]))
    if a[0] == 'restore':
        try:
            with open(SESSION) as f:
                sess = json.load(f)
        except (OSError, ValueError):
            sess = {}
        ok, fw_ok = restore(sess.get('normal', ''), sess.get('uuid', ''), print)
        try:
            os.unlink(ACTIVE)
        except OSError:
            pass
        print('Wi-Fi %s; firmware %s' % ('connected' if ok else 'NOT connected', fwid()))
        return 0 if ok else 1
    print(__doc__)
    return 2


if __name__ == '__main__':
    sys.exit(main())
