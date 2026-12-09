#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""wifisniff: the radio app's sniffers, run as root through digi-sniff.   (Spectral, 16 Nov 2026)

LAB ONLY (run-book 4): the practice range and our own networks, until stephenbuildsstuff changes the rule. Each start and stop is
noted in the system journal (tag digi-lab). Both modes only listen: airodump-ng and tcpdump send nothing.

  digi-sniff wifi [--band abg|bg|a] [--channel N] [--save]   Wi-Fi networks and clients (airodump-ng on wlan0mon;
                                                              monitor mode must be on: digi-monitor start)
  digi-sniff net IFACE [--save]                               packet capture on a connected link (tcpdump): counts,
                                                              protocols, the busiest addresses
  digi-sniff cmd JSON      a running sniffer: {"cmd":"band","band":"bg"} {"cmd":"channel","ch":6} (null: sweep again)
                           {"cmd":"save","on":true} {"cmd":"stop"}
  digi-sniff stop | status
  digi-sniff kismet on|off|status                             Kismet on wlan0mon, logging nothing to disk; its page
                                                              answers on this kit only (127.0.0.1:2501)

For the app: /run/digi-sniff/state.json (the desktop user's group), refreshed every second; commands on /run/digi-sniff/ctl.sock.
Nothing is written to disk unless "save" is on: then the packets go to the job vault (~/job/sniff) while it
is open, otherwise to memory (/run/digi-sniff/saved, gone at power off), at most 500 MB a file.
"""
import argparse
import collections
import glob
import json
import os
import re
import signal
import socket
import subprocess
import sys
import threading
import time
if os.path.dirname(os.path.realpath(__file__)) not in sys.path:     # loaded by its path (a test): its folder too
    sys.path.append(os.path.dirname(os.path.realpath(__file__)))
import digiconf  # noqa: E402  (where this install is, and whose desktop it serves)

RUN = os.environ.get('DIGI_SNIFF_RUN') or '/run/digi-sniff'      # tests use another folder
STATE, CTL, PIDF, LOG = RUN + '/state.json', RUN + '/ctl.sock', RUN + '/pid', RUN + '/daemon.log'
MON = os.environ.get('DIGI_SNIFF_MON') or 'wlan0mon'
VAULT = os.path.join(digiconf.user_home(), 'job')
SAVE_MAX = 500 * 1024 * 1024
OUI_FILES = ('/usr/share/ieee-data/oui.txt', '/usr/share/aircrack-ng/airodump-ng-oui.txt')
FAKE = os.environ.get('DIGI_SNIFF_FAKE') == '1'
KISMET_PORT = 2501
MACRE = re.compile(r'[0-9A-Fa-f]{2}(:[0-9A-Fa-f]{2}){5}')
BANDS = {'abg': '2.4 and 5 GHz', 'bg': '2.4 GHz', 'a': '5 GHz'}
MAX_APS, MAX_CLIENTS = 300, 400
APP_PORTS = {53: 'DNS', 5353: 'mDNS', 5355: 'LLMNR', 67: 'DHCP', 68: 'DHCP', 1900: 'SSDP', 123: 'NTP', 443: 'HTTPS',
             80: 'HTTP', 22: 'SSH', 445: 'SMB', 137: 'NetBIOS', 138: 'NetBIOS', 139: 'NetBIOS', 3389: 'RDP',
             8443: 'HTTPS', 8080: 'HTTP', 1883: 'MQTT', 8883: 'MQTT', 5060: 'SIP', 161: 'SNMP', 3478: 'STUN',
             853: 'DNS over TLS', 25: 'SMTP', 587: 'SMTP', 993: 'IMAP', 7000: 'AirPlay', 8009: 'Cast', 554: 'RTSP',
             51820: 'WireGuard', 500: 'IPsec', 4500: 'IPsec'}


def user_gid():
    return digiconf.user_gid()


def jsave(path, obj, mode=0o640):
    tmp = '%s.tmp' % path
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(obj, f, separators=(',', ':'))
    os.chmod(tmp, mode)
    try:
        os.chown(tmp, 0, user_gid())
    except OSError:
        pass
    os.replace(tmp, path)


def jload(path, default=None):
    try:
        with open(path, encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def unique(base, tail):
    """A saved file's name (without its ending) that no file there has yet: base, base-2, base-3 ..."""
    name, n = base, 1
    while glob.glob(name + tail):
        n += 1
        name = '%s-%d' % (base, n)
    return name


def journal(text):
    if FAKE:
        text = '[self-test, made-up Wi-Fi] ' + text
    try:
        subprocess.run(['logger', '-t', 'digi-lab', text], timeout=5)
    except (OSError, subprocess.SubprocessError):
        pass


def running_pid():
    try:
        pid = int(open(PIDF).read().split()[0])
        with open('/proc/%d/cmdline' % pid, 'rb') as f:
            if b'wifisniff' in f.read():
                return pid
    except (OSError, ValueError, IndexError):
        pass
    return None


# ---------------------------------------------------------------------------------------------- makers of devices

_oui = None


def oui():
    global _oui
    if _oui is None:
        _oui = {}
        for p in OUI_FILES:
            try:
                with open(p, encoding='utf-8', errors='replace') as f:
                    for line in f:
                        m = re.match(r'\s*([0-9A-Fa-f]{2})-([0-9A-Fa-f]{2})-([0-9A-Fa-f]{2})\s+\(hex\)\s+(.+?)\s*$', line)
                        if m:
                            _oui[(m.group(1) + m.group(2) + m.group(3)).upper()] = m.group(4)
            except OSError:
                continue
            if _oui:
                break
    return _oui


def maker(mac):
    p = mac.replace(':', '').upper()
    if len(p) < 6:
        return None
    if int(p[1], 16) & 2:
        return 'private address (changes)'          # locally administered: phones and laptops hide their own
    try:                                            # Spectral's maker list (every IEEE block size, job 356), when there
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import radardetail
        if radardetail.makers()[6]:
            return radardetail.oui(p)
    except (ImportError, OSError, ValueError, AttributeError):
        pass
    finally:
        if sys.path and sys.path[0] == os.path.dirname(os.path.abspath(__file__)):
            sys.path.pop(0)
    return oui().get(p[:6])


# ---------------------------------------------------------------------------------------------- airodump-ng's CSV

def stamp(s):
    try:
        return time.mktime(time.strptime(s.strip(), '%Y-%m-%d %H:%M:%S'))
    except ValueError:
        return None


def num(s, default=None):
    try:
        return int(s.strip())
    except ValueError:
        return default


def parse_csv(text):
    """airodump-ng's CSV: the networks, then the stations. A network's name may hold commas; nothing is quoted."""
    aps, sts, sect = {}, {}, None
    for line in text.splitlines():
        if not line.strip():
            continue
        if line.startswith('BSSID,'):
            sect = 'ap'
            continue
        if line.startswith('Station MAC,'):
            sect = 'st'
            continue
        parts = line.split(',')
        mac = parts[0].strip()
        if not MACRE.fullmatch(mac):
            continue
        if sect == 'ap' and len(parts) >= 15:
            essid = ','.join(parts[13:-1]).strip().replace('\x00', '')
            idlen = num(parts[12], 0)
            aps[mac.upper()] = {
                'bssid': mac.upper(), 'first': stamp(parts[1]), 'last': stamp(parts[2]), 'ch': num(parts[3], -1),
                'speed': num(parts[4], -1), 'enc': parts[5].strip(), 'cipher': parts[6].strip(), 'auth': parts[7].strip(),
                'pwr': num(parts[8], -1), 'beacons': num(parts[9], 0), 'data': num(parts[10], 0),
                'essid': essid, 'hidden': not essid and idlen >= 0}
        elif sect == 'st' and len(parts) >= 6:
            bss = parts[5].strip()
            sts[mac.upper()] = {
                'mac': mac.upper(), 'first': stamp(parts[1]), 'last': stamp(parts[2]), 'pwr': num(parts[3], -1),
                'packets': num(parts[4], 0), 'bssid': bss.upper() if MACRE.fullmatch(bss) else None,
                'probes': [p.strip().replace('\x00', '') for p in parts[6:] if p.strip()]}
    return aps, sts


def band_of(ch):
    return '2.4 GHz' if 1 <= ch <= 14 else '5 GHz' if 32 <= ch <= 177 else '6 GHz' if ch > 177 else '?'


# ---------------------------------------------------------------------------------------------- the daemon

class Sniffer:
    def __init__(self, cfg):
        self.cfg = cfg
        self.mode = cfg['mode']
        self.started = time.time()
        self.proc = None
        self.stop = False
        self.lock = threading.Lock()
        self.msg, self.err = None, None
        self.saving, self.file, self.where = False, None, None
        self.run_no = 0
        # Wi-Fi
        self.band, self.channel = cfg.get('band') or 'abg', cfg.get('channel')
        self.aps, self.sts = {}, {}                     # everything heard, merged over the runs of airodump-ng
        self.base_ap, self.base_st = {}, {}             # counts of the runs before this one
        self.csv = None
        # packet capture
        self.iface = cfg.get('iface')
        self.packets = self.bytes = 0
        self.proto = collections.Counter()
        self.apps = collections.Counter()
        self.talk = collections.Counter()
        self.talk_bytes = collections.Counter()
        self.convs = collections.Counter()
        self.recent = collections.deque(maxlen=24)
        self.rate = collections.deque(maxlen=6)

    # -- saving to a file
    def save_dir(self):
        if os.path.ismount(VAULT):
            d, self.where = os.path.join(VAULT, 'sniff'), 'vault'
            if not os.path.isdir(d):
                os.makedirs(d, mode=0o755)
                try:
                    st = os.stat(VAULT)
                    os.chown(d, st.st_uid, st.st_gid)
                except OSError:
                    pass
        else:
            d, self.where = os.path.join(RUN, 'saved'), 'memory'
            os.makedirs(d, mode=0o755, exist_ok=True)
        return d

    def note(self, text):
        self.msg = [round(time.time(), 2), text]

    # -- Wi-Fi: airodump-ng
    def fold(self):
        """A run of airodump-ng ends: its counts become the base of the next run's."""
        for b, a in self.aps.items():
            if a.get('_run') == self.run_no:
                self.base_ap[b] = (a['beacons'], a['data'])
        for m, s in self.sts.items():
            if s.get('_run') == self.run_no:
                self.base_st[m] = s['packets']

    def start_airodump(self):
        self.kill_child()
        if self.csv:
            self.read_wifi()                            # the last second of the run that ends
        self.fold()
        if self.csv and os.path.dirname(self.csv) == RUN:
            try:
                os.remove(self.csv)                     # a run's own list (not a saved one) is done with
            except OSError:
                pass
        self.run_no += 1
        if self.saving:
            prefix = unique(os.path.join(self.save_dir(), time.strftime('wifi-%Y%m%d-%H%M%S')), '-*')
            fmt = 'pcap,csv'
        else:
            prefix, fmt = os.path.join(RUN, 'run%d' % self.run_no), 'csv'
            for old in glob.glob(prefix + '-*'):
                os.remove(old)
        self.csv = prefix + '-01.csv'
        self.file = prefix + '-01.cap' if self.saving else None
        if FAKE:
            self.fake_t0 = time.time()
            return
        cmd = ['airodump-ng', '--background', '1', '--write-interval', '1', '--output-format', fmt, '-w', prefix]
        cmd += ['-c', str(self.channel)] if self.channel else ['--band', self.band]
        self.proc = subprocess.Popen(cmd + [MON], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                     stderr=subprocess.DEVNULL, start_new_session=True)

    def fake_csv(self):
        """Made-up networks and clients for tests (DIGI_SNIFF_FAKE=1), written as airodump-ng would."""
        now, k = time.time(), int(time.time() - self.fake_t0)
        ts = time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(now))
        t0 = time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(self.fake_t0))
        nets = [('74:AC:B9:11:22:01', 6, 'WPA2', 'CCMP', 'PSK', -41, 'ShopNet'),
                ('74:AC:B9:11:22:02', 36, 'WPA2 WPA3', 'CCMP', 'SAE PSK', -48, 'ShopNet'),
                ('74:AC:B9:11:22:03', 6, 'WPA2', 'CCMP', 'PSK', -42, 'Shop Guest'),
                ('B0:BE:76:33:44:55', 1, 'WPA2', 'CCMP', 'PSK', -71, 'NETGEAR42'),
                ('C8:3A:35:66:77:88', 11, 'OPN', '', '', -80, 'Free WiFi, open'),
                ('DA:11:22:33:44:55', 149, 'WPA2', 'CCMP', 'PSK', -77, ''),
                ('3C:37:86:12:34:56', 44, 'WPA3', 'CCMP', 'SAE', -63, 'Range-Lab')]
        if self.channel:
            nets = [n for n in nets if n[1] == self.channel]
        elif self.band == 'bg':
            nets = [n for n in nets if n[1] <= 14]
        elif self.band == 'a':
            nets = [n for n in nets if n[1] > 14]
        lines = ['', 'BSSID, First time seen, Last time seen, channel, Speed, Privacy, Cipher, Authentication, Power, '
                 '# beacons, # IV, LAN IP, ID-length, ESSID, Key']
        for i, (b, ch, enc, ciph, auth, pw, name) in enumerate(nets):
            lines.append('%s, %s, %s, %2d, 270, %s, %s, %s, %d, %8d, %8d,   0.  0.  0.  0, %2d, %s, ' % (
                b, t0, ts, ch, enc, ciph, auth, pw + (k % 3) - 1, 10 * (k + 1) * (i + 1), (k + 1) * (7 - i) * 3,
                len(name) if name else 8, name))
        lines += ['', 'Station MAC, First time seen, Last time seen, Power, # packets, BSSID, Probed ESSIDs']
        sts = [('F2:11:22:33:44:01', -50, '74:AC:B9:11:22:01', ''), ('00:17:88:AA:BB:CC', -58, '74:AC:B9:11:22:01', ''),
               ('A4:83:E7:12:34:56', -62, '74:AC:B9:11:22:02', 'ShopNet'),
               ('6E:55:44:33:22:11', -70, '(not associated)', 'HomeNet,Starbucks WiFi'),
               ('5C:CF:7F:01:02:03', -66, '74:AC:B9:11:22:03', '')]
        for m, pw, b, pr in sts:
            if self.channel and b == '(not associated)':
                continue
            lines.append('%s, %s, %s, %d, %8d, %s, %s' % (m, t0, ts, pw, 20 * (k + 1), b, pr))
        with open(self.csv, 'w') as f:
            f.write('\r\n'.join(lines) + '\r\n')
        if self.saving and self.file:
            with open(self.file, 'ab') as f:
                f.write(os.urandom(2048))

    def read_wifi(self):
        if FAKE:
            self.fake_csv()
        try:
            with open(self.csv, 'rb') as f:
                text = f.read().decode('utf-8', 'replace')
        except (OSError, TypeError):
            return
        aps, sts = parse_csv(text)
        with self.lock:
            for b, a in aps.items():
                prev = self.aps.get(b, {})
                bb, bd = self.base_ap.get(b, (0, 0))
                a['beacons'] += bb
                a['data'] += bd
                a['first'] = min(x for x in (prev.get('first'), a['first']) if x) if (prev.get('first') or a['first']) else None
                if not a['essid'] and prev.get('essid'):          # a hidden network that once said its name
                    a['essid'], a['hidden'] = prev['essid'], True
                a['_run'] = self.run_no
                self.aps[b] = a
            for m, s in sts.items():
                prev = self.sts.get(m, {})
                s['packets'] += self.base_st.get(m, 0)
                s['probes'] = sorted(set(prev.get('probes', [])) | set(s['probes']))
                s['first'] = prev.get('first') or s['first']
                if not s['bssid'] and prev.get('bssid') and self.channel:
                    s['bssid'] = prev['bssid']                     # out of sight on a locked channel: keep the last
                s['_run'] = self.run_no
                self.sts[m] = s

    def wifi_state(self):
        now = time.time()
        with self.lock:
            aps = [dict(a) for a in self.aps.values()]
            sts = [dict(s) for s in self.sts.values()]
        names = {a['bssid']: a['essid'] for a in aps}
        per = collections.Counter(s['bssid'] for s in sts if s['bssid'])
        for a in aps:
            a.pop('_run', None)
            a['band'] = band_of(a['ch'])
            a['maker'] = maker(a['bssid'])
            a['clients'] = per.get(a['bssid'], 0)
            a['age'] = round(now - a['last'], 1) if a['last'] else None
        for s in sts:
            s.pop('_run', None)
            s['maker'] = maker(s['mac'])
            s['net'] = names.get(s['bssid']) if s['bssid'] else None
            s['age'] = round(now - s['last'], 1) if s['last'] else None
        aps.sort(key=lambda a: (a['pwr'] if a['pwr'] not in (-1, None) else -999), reverse=True)
        sts.sort(key=lambda s: (s['pwr'] if s['pwr'] not in (-1, None) else -999), reverse=True)
        return {'band': self.band, 'band_label': BANDS.get(self.band), 'channel': self.channel, 'iface': MON,
                'aps': aps[:MAX_APS], 'clients': sts[:MAX_CLIENTS],
                'counts': {'aps': len(aps), 'clients': len(sts), 'assoc': sum(1 for s in sts if s['bssid']),
                           'probing': sum(1 for s in sts if s['probes']),
                           'open': sum(1 for a in aps if a['enc'].strip() == 'OPN'), 'hidden': sum(1 for a in aps if a['hidden'])}}

    # -- packet capture: tcpdump
    def start_tcpdump(self):
        self.kill_child()
        self.run_no += 1
        cmd = ['tcpdump', '-i', self.iface, '-n', '-l', '-q']
        if self.saving:
            self.file = unique(os.path.join(self.save_dir(), time.strftime('net-%Y%m%d-%H%M%S')), '.pcap') + '.pcap'
            cmd += ['-U', '-w', self.file, '--print']
        else:
            self.file = None
        self.proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                     start_new_session=True, text=True, bufsize=1)
        threading.Thread(target=self.read_tcpdump, args=(self.proc,), daemon=True).start()

    RE4 = re.compile(r'^\S+ IP (\d+\.\d+\.\d+\.\d+)(?:\.(\d+))? > (\d+\.\d+\.\d+\.\d+)(?:\.(\d+))?: (.*)$')
    RE6 = re.compile(r'^\S+ IP6 ([0-9a-fA-F:]+)(?:\.(\d+))? > ([0-9a-fA-F:]+)(?:\.(\d+))?: (.*)$')

    def read_tcpdump(self, proc):
        for line in proc.stdout:
            line = line.rstrip()
            m = self.RE4.match(line) or self.RE6.match(line)
            size = 0
            if m:
                src, sp, dst, dp, rest = m.groups()
                fam = 'IP6' if ' IP6 ' in line[:24] else 'IP'
                ln = re.search(r'(?:length |tcp )(\d+)', rest)
                size = int(ln.group(1)) if ln else 0
                if rest.startswith('tcp'):
                    p = 'TCP'
                elif rest.startswith('UDP'):
                    p = 'UDP'
                elif rest.startswith('ICMP'):
                    p = 'ICMP'
                else:
                    p = rest.split(',')[0].split()[0].upper()[:10] if rest else 'IP'
                app = None
                for port in (dp, sp):
                    if port and int(port) in APP_PORTS:
                        app = APP_PORTS[int(port)]
                        break
                with self.lock:
                    self.proto['IPv6 ' + p if fam == 'IP6' else p] += 1
                    if app:
                        self.apps[app] += 1
                    for a in (src, dst):
                        self.talk[a] += 1
                        self.talk_bytes[a] += size
                    self.convs[tuple(sorted((src, dst)))] += 1
            elif ' ARP' in line[:30]:
                with self.lock:
                    self.proto['ARP'] += 1
            else:
                with self.lock:
                    self.proto['other'] += 1
            with self.lock:
                self.packets += 1
                self.bytes += size
                self.recent.append(line[16:120] if re.match(r'^\d\d:\d\d:\d\d\.\d+ ', line) else line[:104])

    def net_state(self):
        with self.lock:
            return {'iface': self.iface, 'packets': self.packets, 'bytes': self.bytes,
                    'pps': round((self.rate[-1][1] - self.rate[0][1]) / max(0.5, self.rate[-1][0] - self.rate[0][0]), 1)
                    if len(self.rate) > 1 else 0.0,
                    'proto': self.proto.most_common(8), 'apps': self.apps.most_common(8),
                    'talkers': [[a, n, self.talk_bytes[a]] for a, n in self.talk.most_common(10)],
                    'convs': [[a, b, n] for (a, b), n in self.convs.most_common(8)], 'recent': list(self.recent)[::-1]}

    # -- both
    def kill_child(self):
        if self.proc is not None and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(4)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        self.proc = None

    def write_state(self, final=False):
        st = {'mode': self.mode, 'running': not final, 'pid': os.getpid(), 'started': self.started, 't': time.time(),
              'saving': self.saving, 'file': self.file, 'where': self.where,
              'size': os.path.getsize(self.file) if self.file and os.path.exists(self.file) else 0,
              'msg': self.msg, 'err': self.err}
        st.update(self.wifi_state() if self.mode == 'wifi' else self.net_state())
        jsave(STATE, st)
        return st

    def command(self, c):
        what = c.get('cmd')
        if what == 'stop':
            self.stop = True
        elif what == 'save' and isinstance(c.get('on'), bool) and c['on'] != self.saving:
            if c['on']:
                try:
                    self.save_dir()
                except OSError as exc:
                    self.note('cannot save: %s' % exc)
                    return
            self.saving = c['on']
            journal('%s: saving packets %s' % ('Wi-Fi sniffer' if self.mode == 'wifi' else 'packet capture',
                                               'on' if self.saving else 'off'))
            (self.start_airodump if self.mode == 'wifi' else self.start_tcpdump)()
            self.note('saving packets to %s' % ('the job vault' if self.where == 'vault' else 'memory (gone at power off)')
                      if self.saving else 'saving stopped; the file is kept')
        elif self.mode == 'wifi' and what == 'band' and c.get('band') in BANDS:
            self.band, self.channel = c['band'], None
            self.start_airodump()
            self.note('sweeping %s' % BANDS[self.band])
        elif self.mode == 'wifi' and what == 'channel':
            ch = c.get('ch')
            if ch is None or (isinstance(ch, int) and (1 <= ch <= 14 or 32 <= ch <= 177)):
                self.channel = ch
                self.start_airodump()
                self.note('locked on channel %d' % ch if ch else 'sweeping %s again' % BANDS[self.band])

    def run(self):
        os.umask(0o022)
        for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
            signal.signal(sig, lambda *_a: setattr(self, 'stop', True))
        try:
            os.remove(CTL)
        except OSError:
            pass
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
        sock.bind(CTL)
        os.chmod(CTL, 0o660)
        try:
            os.chown(CTL, 0, user_gid())
        except OSError:
            pass
        sock.settimeout(0.25)
        self.saving = bool(self.cfg.get('save'))
        what = 'Wi-Fi sniffer (%s)' % ('channel %s' % self.channel if self.channel else BANDS.get(self.band)) \
            if self.mode == 'wifi' else 'packet capture on %s' % self.iface
        journal('%s started from the radio app (lab only)' % what)
        restarts, last = 0, 0.0
        try:
            (self.start_airodump if self.mode == 'wifi' else self.start_tcpdump)()
            while not self.stop:
                try:
                    data = sock.recv(2048)
                    self.command(json.loads(data.decode('utf-8')))
                except socket.timeout:
                    pass
                except (ValueError, UnicodeDecodeError, TypeError):
                    pass
                if self.stop or time.time() - last < 1.0:
                    continue
                last = time.time()
                if self.mode == 'wifi':
                    if not FAKE and not os.path.exists('/sys/class/net/' + MON):
                        self.err = 'monitor mode was switched off'
                        break
                    self.read_wifi()
                else:
                    with self.lock:
                        self.rate.append((time.time(), self.packets))
                if not FAKE and self.proc is not None and self.proc.poll() is not None:
                    restarts += 1
                    if restarts > 3:
                        self.err = '%s stopped by itself' % ('airodump-ng' if self.mode == 'wifi' else 'tcpdump')
                        break
                    (self.start_airodump if self.mode == 'wifi' else self.start_tcpdump)()
                st = self.write_state()
                if self.saving and st['size'] > SAVE_MAX:
                    self.command({'cmd': 'save', 'on': False})
                    self.note('the file reached 500 MB: saving stopped, the file is kept')
        except Exception as exc:                    # a fault stops the sniffer cleanly and says so on the screen
            self.err = 'stopped by a fault: %s' % str(exc)[:140]
        finally:
            self.kill_child()
            try:
                if self.mode == 'wifi':
                    self.read_wifi()
                st = self.write_state(final=True)
            except Exception as exc:
                self.err = self.err or 'stopped by a fault: %s' % str(exc)[:140]
                st = {'counts': {'aps': len(self.aps), 'clients': len(self.sts)}, 'packets': self.packets}
            sock.close()
            for p in (CTL, PIDF):
                try:
                    os.remove(p)
                except OSError:
                    pass
            for f in glob.glob(os.path.join(RUN, 'run*-01.csv')):
                os.remove(f)
            mins = (time.time() - self.started) / 60
            if self.mode == 'wifi':
                summary = '%d networks, %d clients' % (st['counts']['aps'], st['counts']['clients'])
            else:
                summary = '%d packets' % st['packets']
            journal('%s stopped after %.0f min: %s%s%s' % (what, mins, summary, ('; saved ' + self.file) if self.file else '',
                                                          ('; ' + self.err) if self.err else ''))


# ---------------------------------------------------------------------------------------------- Kismet

def kismet_pids():
    try:
        out = subprocess.run(['pgrep', '-x', 'kismet'], capture_output=True, text=True, timeout=5).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    return [int(p) for p in out.split() if p.isdigit()]


def port_open(port):
    s = socket.socket()
    s.settimeout(0.5)
    try:
        return s.connect_ex(('127.0.0.1', port)) == 0
    finally:
        s.close()


def kismet(verb):
    if verb == 'status':
        print('Kismet %s' % ('running' if kismet_pids() else 'off'))
        return 0
    if verb == 'on':
        if kismet_pids():
            print('Kismet is already running')
            return 0
        if running_pid():
            print('the Wi-Fi sniffer is running: stop it first (one sniffer at a time)')
            return 1
        if not os.path.exists('/sys/class/net/' + MON):
            print('monitor mode is off: switch it on first (digi-monitor start)')
            return 1
        work = os.path.join(RUN, 'kismet')
        os.makedirs(work, mode=0o700, exist_ok=True)
        with open(os.path.join(RUN, 'kismet.log'), 'w') as log:
            proc = subprocess.Popen(['kismet', '--no-logging', '--silent', '-c', MON], cwd=work, stdin=subprocess.DEVNULL,
                                    stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
        for _ in range(60):
            if port_open(KISMET_PORT):
                journal('Kismet started from the radio app on %s, logging nothing to disk (lab only)' % MON)
                print('running: its page is http://127.0.0.1:%d/ (this kit only)' % KISMET_PORT)
                return 0
            if proc.poll() is not None:
                break
            time.sleep(0.5)
        if proc.poll() is None:
            proc.terminate()
        try:
            tail = open(os.path.join(RUN, 'kismet.log'), errors='replace').read().strip().splitlines()[-1:]
        except OSError:
            tail = []
        print('Kismet did not start%s' % (': ' + tail[0][-140:] if tail else ''))
        return 1
    if verb == 'off':
        pids = kismet_pids()
        if not pids:
            print('Kismet is not running')
            return 0
        for pid in pids:
            try:
                os.kill(pid, signal.SIGTERM)
            except OSError:
                pass
        for _ in range(40):
            if not kismet_pids():
                break
            time.sleep(0.25)
        for pid in kismet_pids():
            try:
                os.kill(pid, signal.SIGKILL)
            except OSError:
                pass
        subprocess.run(['pkill', '-f', 'kismet_cap_linux_wifi'], timeout=5)
        journal('Kismet stopped from the radio app')
        print('stopped')
        return 0
    print('usage: digi-sniff kismet on|off|status')
    return 2


# ---------------------------------------------------------------------------------------------- the command line

def send(obj):
    s = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
    try:
        s.sendto(json.dumps(obj).encode(), CTL)
        return True
    except OSError:
        return False
    finally:
        s.close()


def iface_ok(name):
    if not re.fullmatch(r'[A-Za-z0-9_.-]{1,15}', name or '') or not os.path.isdir('/sys/class/net/' + name):
        return False
    try:
        out = subprocess.run(['ip', '-4', '-o', 'addr', 'show', 'dev', name], capture_output=True, text=True, timeout=5).stdout
    except (OSError, subprocess.SubprocessError):
        return False
    return ' inet ' in out


def main(argv=None):
    ap = argparse.ArgumentParser(prog='digi-sniff', description='The radio app\'s sniffers (lab only). They only listen.')
    sub = ap.add_subparsers(dest='cmd')
    p = sub.add_parser('wifi')
    p.add_argument('--band', choices=sorted(BANDS), default='abg')
    p.add_argument('--channel', type=int)
    p.add_argument('--save', action='store_true')
    p = sub.add_parser('net')
    p.add_argument('iface')
    p.add_argument('--save', action='store_true')
    p = sub.add_parser('cmd')
    p.add_argument('json')
    sub.add_parser('stop')
    sub.add_parser('status')
    p = sub.add_parser('kismet')
    p.add_argument('verb', choices=['on', 'off', 'status'])
    p = sub.add_parser('_run')
    p.add_argument('cfg')
    p = sub.add_parser('parse-csv', help='read an airodump-ng CSV file (for tests)')
    p.add_argument('file')
    a = ap.parse_args(argv)
    if a.cmd == 'parse-csv':
        if os.geteuid() == 0 and not FAKE:               # a test command: through sudo it read any file as root
            print('parse-csv is for tests: run it without sudo')
            return 2
        aps, sts = parse_csv(open(a.file, encoding='utf-8', errors='replace').read())
        print(json.dumps({'aps': aps, 'clients': sts}, indent=1))
        return 0
    if os.geteuid() != 0 and not FAKE:
        print('run it as root: sudo digi-sniff %s' % (a.cmd or ''))
        return 2
    os.makedirs(RUN, mode=0o750, exist_ok=True)
    try:
        os.chown(RUN, 0, user_gid())
        os.chmod(RUN, 0o750)
    except OSError:
        pass
    if a.cmd == 'kismet':
        return kismet(a.verb)
    if a.cmd == '_run':
        # _run is what "wifi" and "net" start, but it can also be called directly: so it checks what they check.
        try:
            cfg = json.loads(a.cfg)
            mode, ch = cfg.get('mode'), cfg.get('channel')
            ok = (mode == 'wifi' and cfg.get('band', 'abg') in BANDS and
                  (ch is None or (type(ch) is int and (1 <= ch <= 14 or 32 <= ch <= 177)))) or \
                 (mode == 'net' and (FAKE or iface_ok(cfg.get('iface'))))
        except (ValueError, AttributeError, TypeError):
            ok = False
        if not ok or (not FAKE and running_pid()):
            print('not a sniffer this can run (or one is already running)')
            return 2
        with open(PIDF, 'w') as f:
            f.write('%d\n' % os.getpid())
        Sniffer(cfg).run()
        return 0
    if a.cmd in ('wifi', 'net'):
        if running_pid():
            print('a sniffer is already running: digi-sniff stop first')
            return 1
        if a.cmd == 'wifi':
            if kismet_pids():
                print('Kismet is running: stop it first (one sniffer at a time)')
                return 1
            if not FAKE and not os.path.exists('/sys/class/net/' + MON):
                print('monitor mode is off: switch it on first (digi-monitor start)')
                return 1
            if a.channel is not None and not (1 <= a.channel <= 14 or 32 <= a.channel <= 177):
                print('not a Wi-Fi channel: %s' % a.channel)
                return 2
            cfg = {'mode': 'wifi', 'band': a.band, 'channel': a.channel, 'save': a.save}
        else:
            if not iface_ok(a.iface):
                print('%s is not a connected link of this kit' % a.iface)
                return 1
            cfg = {'mode': 'net', 'iface': a.iface, 'save': a.save}
        try:
            os.remove(STATE)
        except OSError:
            pass
        with open(LOG, 'w') as log:
            subprocess.Popen([sys.executable, os.path.abspath(__file__), '_run', json.dumps(cfg)], stdin=subprocess.DEVNULL,
                             stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
        for _ in range(40):
            st = jload(STATE)
            if st and st.get('running'):
                print('started: %s' % ('Wi-Fi sniffer on %s' % MON if a.cmd == 'wifi' else 'packet capture on %s' % a.iface))
                return 0
            time.sleep(0.1)
        print('did not start: %s' % open(LOG).read()[-300:].strip())
        return 1
    if a.cmd == 'cmd':
        return 0 if send(json.loads(a.json)) else 1
    if a.cmd == 'stop':
        pid = running_pid()
        if not pid:
            print('no sniffer is running')
            return 0
        send({'cmd': 'stop'})
        for _ in range(60):
            if not running_pid():
                print('stopped')
                return 0
            time.sleep(0.1)
        os.kill(pid, signal.SIGTERM)
        print('stopped (TERM)')
        return 0
    if a.cmd == 'status':
        st = jload(STATE)
        if not st:
            print('no sniffer yet')
        elif st['mode'] == 'wifi':
            print('Wi-Fi sniffer %s: %d networks, %d clients%s' % ('running' if running_pid() else 'stopped', st['counts']['aps'],
                  st['counts']['clients'], ('; saving to ' + st['file']) if st.get('saving') else ''))
        else:
            print('packet capture on %s %s: %d packets%s' % (st['iface'], 'running' if running_pid() else 'stopped', st['packets'],
                  ('; saving to ' + st['file']) if st.get('saving') else ''))
        return 0
    ap.print_help()
    return 2


if __name__ == '__main__':
    sys.exit(main())
