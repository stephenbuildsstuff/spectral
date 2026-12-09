#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""netscan: the scans behind the radio app's Network screen.   (Spectral, 16 Nov 2026)

Scans the IP network this kit is connected to by Wi-Fi or Ethernet (or the practice range, when its link is
up), in tiers. It runs as the desktop user; Kali's nmap has the network privileges by itself.

  quick     find the devices on the connected range and check their 100 most common ports
  profile   the same range, then each device: 1,000 ports, what software answers, a system guess, a few
            read-only scripts and a few UDP ports. Devices that deserve a deeper look get flags.
  deep      chosen devices (by default the flagged ones): all 65,535 ports, full version check, nmap's safe
            scripts, more UDP ports
  others    do other private networks answer from here? The usual router addresses of about 1,800 ranges.
            The probes pass only this network's own router (more only when asked: --reach 2 or 3), so they die
            on site; the networks next to the routers further out are left out, since those may be the provider's
  inside    look inside one network that answered: its devices and a few telling ports

Rules it keeps, whatever it is asked:
  * at most 500 probe packets a second (100 with --gentle) and one nmap at a time. nmap's own limit is an
    average that lets bursts through, so the tool also paces the work itself: the search for devices goes out
    in parts that each fit in one second's allowance, a second apart, and a port scan takes at most eight
    devices at a time, each probed no faster than its share. The version questions, scripts and system guess
    that follow are a few packets per open port, paced by nmap.
  * the addresses in /etc/digitalis/never-touch and this kit's own addresses are always left out;
    without that list there is no scan
  * quick, profile and deep take targets only on the connected network (deep also takes devices that
    "inside" found within reach)
  * others and inside probe private ranges only, with a hop limit: by default the probes pass this network's own
    router and no other
  * no sign-in tries and no weakness tests: discovery, port and version checks and nmap's safe scripts only
Results: one case folder per network, in the job vault when it is open (~/job/netscan), otherwise in
memory only (lost at power off). Progress: $XDG_RUNTIME_DIR/digi-net/state.json.
"""
import argparse
import fcntl
import glob
import ipaddress
import json
import os
import pty
import re
import select
import shutil
import signal
import socket
import struct
import subprocess
import sys
import termios
import time
if os.path.dirname(os.path.realpath(__file__)) not in sys.path:     # loaded by its path (a test): its folder too
    sys.path.append(os.path.dirname(os.path.realpath(__file__)))
import digiconf  # noqa: E402  (where this install is, and whose desktop it serves)

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import netprofile                                                                       # noqa: E402

NEVER = '/etc/digitalis/never-touch'
VAULT = os.path.join(digiconf.user_home(), 'job')               # the job vault's folder (digi-jobvault); results go there while it is open
LAB_IF = 'range'                         # the practice-range tunnel (digi-range): lab only
RATE, RATE_GENTLE = 500, 100             # probe packets a second: the cap
NMAP_SHARE = 0.9                         # nmap's own --max-rate is set a little under the cap
PART_SHARE = 0.8                         # one part of a search for devices may hold this share of a second's packets
GROUP = 8                                # devices port-scanned side by side
MAX_SCOPE = 1024                         # quick and profile cover at most this many addresses around the kit
MAX_DEEP = 16                            # devices in one deep run
MAX_INSIDE_HOSTS = 64                    # devices of another network that get the port check
REACH_DEFAULT, REACH_MAX = 1, 3         # routers a probe of the other-subnets tiers may pass (1: this network's own)
CASE_FRESH = 12 * 3600                   # a case is carried on if it was used in the last 12 hours
KINDS = ('quick', 'profile', 'deep', 'others', 'inside')
RFC1918 = [ipaddress.ip_network(n) for n in ('10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16')]

# What the tiers ask for (from the shop's digi-nmap-plan 0.2; stephenbuildsstuff's choice of 12 November: as far as all ports,
# full version detection and nmap's safe scripts; no logins, no vulnerability scripts).
PING = ['-PE', '-PS22,80,443,445,3389', '-PA80']           # used where ARP cannot be (routed targets, the tunnel)
PING_COST = 7 * 2 + 5                    # packets one silent address can cost: 7 probes, tried twice, and 5 resets
ARP_COST = 3                             # on the connected range nmap asks by ARP: at most 3 per address
SWEEP_PROBES = ['-PE', '-PS443']         # the wide sweep of other ranges: a ping and one TCP port
SWEEP_COST = 2 * 2 + 1
QUICK_TCP_SCRIPTS = 'http-title,http-server-header,ssl-cert,ssh-hostkey'
QUICK_UDP_PORTS = '53,67,123,137,161,500,1900,5353,10001'
QUICK_UDP_SCRIPTS = 'nbstat,snmp-info,snmp-sysdescr,upnp-info,dns-service-discovery,ubiquiti-discovery'
DEEP_UDP_PORTS = '53,67,69,111,123,137,161,500,514,520,623,1194,1900,2049,3702,4500,5060,5351,5353,5355,10001'
NOT_THESE = ('smb-os-discovery or smb-security-mode or ftp-* or snmp-interfaces or snmp-netstat or '
             'snmp-processes or snmp-win32-* or snmp-hh3c-logins')
DEEP_SCRIPTS = ('((default and safe) or ssh2-enum-algos or http-security-headers or smb-protocols or '
                'rdp-enum-encryption) and not (auth or broadcast or external or brute or dos or exploit or '
                'fuzzer or intrusive or malware or vuln) and not (%s)' % NOT_THESE)
ACROSS_PORTS = ('21,22,23,25,53,80,110,135,139,143,443,445,515,548,554,631,993,995,1433,1883,2049,3306,3389,'
                '5000,5432,5900,5985,8000,8008,8080,8443,9100')
SWEEP_HOSTS = (1, 254)                   # the addresses tried in each guessed /24: where routers usually sit


class Refused(Exception):
    """The request breaks a rule, or nothing can be scanned: say why and send nothing."""


class Busy(Refused):
    """Another scan is running."""


class Stopped(Exception):
    pass


# ---------------------------------------------------------------------------------------------- small helpers

def sh(cmd, timeout=8):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout).stdout
    except (OSError, subprocess.SubprocessError):
        return ''


def tool(name):
    """A system tool by its full path: the app's server may run with a short PATH."""
    return shutil.which(name, path=os.environ.get('PATH', '') + ':/usr/local/sbin:/usr/sbin:/sbin:/usr/bin:/bin') or name


def jload(path, default=None):
    try:
        with open(path, encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def jsave(path, obj):
    tmp = '%s.tmp%d' % (path, os.getpid())
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(obj, f, separators=(',', ':'))
    os.replace(tmp, path)


def rtdir():
    d = os.path.join(os.environ.get('XDG_RUNTIME_DIR') or '/run/user/%d' % os.getuid(), 'digi-net')
    os.makedirs(d, mode=0o700, exist_ok=True)
    return d


def ipkey(a):
    return tuple(int(x) for x in str(a).split('/')[0].split('.'))


def private(net):
    return any(net.subnet_of(r) for r in RFC1918)


def nmap_path():
    return shutil.which('nmap', path=os.environ.get('PATH', '') + ':/usr/bin:/usr/local/bin')


# ---------------------------------------------------------------------------------------------- the links

def link_kind(name, veth):
    if name == 'lo':
        return None
    if name == LAB_IF:
        return 'lab'
    sysd = '/sys/class/net/%s' % name
    if os.path.isdir(sysd + '/wireless') or os.path.exists(sysd + '/phy80211'):
        return 'wifi'
    try:
        with open(sysd + '/type') as f:
            ether = f.read().strip() == '1'
    except OSError:
        return None
    if ether and os.path.exists(sysd + '/device'):
        return 'eth'                                   # a real adapter (built in or USB), not a virtual one
    if ether and name in veth:
        return 'eth'                                   # the test network only (DIGI_NETSCAN_TEST_VETH=1)
    return None


_names = {}


def link_name(iface):
    """The saved connection's name (the Wi-Fi network's name), for the screen and the report."""
    t, v = _names.get(iface, (0, None))
    if time.time() - t < 15:
        return v
    v = None
    for line in sh([tool('nmcli'), '-t', '-f', 'GENERAL.CONNECTION', 'dev', 'show', iface], 4).splitlines():
        if line.startswith('GENERAL.CONNECTION:'):
            v = line.split(':', 1)[1].strip() or None
    _names[iface] = (time.time(), v)
    return v


def own_addresses():
    try:
        addrs = json.loads(sh([tool('ip'), '-j', '-4', 'addr', 'show']) or '[]')
    except ValueError:
        addrs = []
    return sorted({a['local'] for l in addrs for a in l.get('addr_info', []) if a.get('family') == 'inet'
                   and not a['local'].startswith('127.')}, key=ipkey)


def links(names=True):
    """The IP networks this kit is connected to by Wi-Fi or Ethernet, and the practice range when its link is up."""
    try:
        addrs = json.loads(sh([tool('ip'), '-j', '-4', 'addr', 'show']) or '[]')
        routes = json.loads(sh([tool('ip'), '-j', '-4', 'route', 'show']) or '[]')
    except ValueError:
        return []
    veth = set()
    if os.environ.get('DIGI_NETSCAN_TEST_VETH') == '1':
        try:
            veth = {l['ifname'] for l in json.loads(sh([tool('ip'), '-j', '-d', 'link', 'show']) or '[]')
                    if (l.get('linkinfo') or {}).get('info_kind') == 'veth'}
        except ValueError:
            pass
    out = []
    for l in addrs:
        name, flags = l.get('ifname', ''), l.get('flags', [])
        kind = link_kind(name, veth)
        if not kind or 'UP' not in flags or 'LOWER_UP' not in flags:
            continue
        mine = [a for a in l.get('addr_info', []) if a.get('family') == 'inet' and a.get('scope') == 'global']
        if not mine:
            continue
        addr = mine[0]['local']
        if kind == 'lab':                                  # the tunnel's own address is a /32: its routes say what it reaches
            nets = [r['dst'] for r in routes if r.get('dev') == name and '/' in r.get('dst', '')]
            if not nets:
                continue
            net = ipaddress.ip_network(nets[0], strict=False)
        else:
            net = ipaddress.ip_interface('%s/%s' % (addr, mine[0]['prefixlen'])).network
        gws = sorted((r.get('metric', 0), r.get('gateway')) for r in routes
                     if r.get('dst') == 'default' and r.get('dev') == name and r.get('gateway'))
        scope, capped = net, False
        if net.num_addresses > MAX_SCOPE:
            scope, capped = ipaddress.ip_network('%s/22' % addr, strict=False), True
        out.append({'iface': name, 'kind': kind, 'addr': addr, 'net': str(net), 'scope': str(scope), 'capped': capped,
                    'size': max(1, scope.num_addresses - 2), 'gw': gws[0][1] if gws else None,
                    'metric': gws[0][0] if gws else 99999,
                    'label': {'wifi': 'Wi-Fi', 'eth': 'Ethernet', 'lab': 'Practice range (lab)'}[kind],
                    'name': link_name(name) if names and kind != 'lab' else None})
    out.sort(key=lambda x: (x['kind'] == 'lab', x['metric'], x['iface']))
    return out


def pick_link(iface=None):
    ls = links()
    if not ls:
        raise Refused('this kit is not connected to a network by Wi-Fi or Ethernet')
    if iface is None:
        return ls[0]
    for l in ls:
        if l['iface'] == iface:
            return l
    raise Refused('%s is not a connected Wi-Fi or Ethernet link of this kit' % iface)


def gateway_mac(link):
    """The router's hardware address, to tell one 192.168.1.0/24 from another. Read from the kit's own table."""
    if not link.get('gw'):
        return None

    def look():
        try:
            for n in json.loads(sh([tool('ip'), '-j', 'neigh', 'show', 'dev', link['iface']]) or '[]'):
                if n.get('dst') == link['gw'] and n.get('lladdr'):
                    return n['lladdr'].lower()
        except ValueError:
            pass
        return None
    mac = look()
    if mac is None:                                        # not asked yet: one datagram to the router fills the table
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.sendto(b'', (link['gw'], 9))
            s.close()
            time.sleep(0.4)
        except OSError:
            pass
        mac = look()
    return mac


# ---------------------------------------------------------------------------------------------- the rules

def read_never(path=None):
    """The addresses and ranges that are always left out. A missing or unreadable list means: no scan."""
    path = path or NEVER
    try:
        with open(path, encoding='utf-8') as f:
            lines = f.read().splitlines()
    except OSError:
        raise Refused('the never-touch list is missing (%s): no scan without it' % path)
    nets = []
    for n, line in enumerate(lines, 1):
        t = line.split('#', 1)[0].split()
        if not t:
            continue
        try:
            if len(t) != 1:
                raise ValueError(line)
            net = ipaddress.ip_network(t[0], strict=False)
        except ValueError:
            raise Refused('the never-touch list has a line that cannot be read (line %d): no scan until it is fixed' % n)
        if net.version == 4:
            nets.append(net)
    return nets


def check_target(text, link, never, own, known):
    """One address for a deep scan: on the connected network (or found within reach), not ours, not never-touch."""
    try:
        a = ipaddress.ip_address(text)
    except ValueError:
        raise Refused('%r is not an address' % text)
    if a.version != 4:
        raise Refused('%s: IPv4 addresses only' % a)
    if any(a in n for n in never):
        raise Refused('%s is on the never-touch list' % a)
    if str(a) in own:
        raise Refused('%s is this kit itself' % a)
    net = ipaddress.ip_network(link['net'])
    if a in net:
        if net.prefixlen < 31 and a in (net.network_address, net.broadcast_address):
            raise Refused('%s is not a device address' % a)
        return str(a)
    if str(a) in known:
        return str(a)
    raise Refused('%s is not on the connected network (%s) and was not found by "inside"' % (a, link['net']))


def check_subnet(text, connected):
    """One private range for the other-subnets tiers."""
    try:
        n = ipaddress.ip_network(text, strict=False)
    except ValueError:
        raise Refused('%r is not a range such as 10.20.30.0/24' % text)
    if n.version != 4 or not private(n):
        raise Refused('%s is not a private range (10.x, 172.16 to 172.31, 192.168.x)' % n)
    if n.prefixlen < 16:
        raise Refused('%s is too large: a /16 at most' % n)
    for c in connected:
        if n.overlaps(c):
            raise Refused('%s: this kit is connected to that network itself' % n)
    return n


# ---------------------------------------------------------------------------------------------- the case store

def vault_state():
    if os.path.ismount(VAULT) and os.access(VAULT, os.W_OK):
        return 'open'
    return 'closed' if os.path.exists(os.path.join(os.path.dirname(VAULT), '.digitalis-job.luks')) else 'none'


def roots():
    r = [(os.path.join(rtdir(), 'cases'), 'memory')]
    if vault_state() == 'open':
        r.insert(0, (os.path.join(VAULT, 'netscan'), 'vault'))
    return r


def case_tag(link):
    if link['kind'] == 'lab':
        return 'lab'
    mac = gateway_mac(link)
    return mac.replace(':', '')[-6:] if mac else 'x'


def all_cases():
    out = []
    for root, where in roots():
        for d in glob.glob(os.path.join(root, '*')):
            meta = jload(os.path.join(d, 'case.json'))
            if meta:
                out.append((meta.get('updated', 0), d, where, meta))
    return sorted(out, reverse=True)


def find_case(link, tag=None, fresh=True):
    """The newest case of this network (same range and router), if it was used in the last 12 hours."""
    tag = tag or case_tag(link)
    for updated, d, where, meta in all_cases():
        if meta.get('net') == link['net'] and meta.get('tag') == tag and (not fresh or time.time() - updated < CASE_FRESH):
            return d, where, meta
    return None, None, None


def keep_in_vault():
    """Move the cases held in memory into the job vault. Returns how many moved."""
    if vault_state() != 'open':
        raise Refused('the job vault is not open')
    dst = os.path.join(VAULT, 'netscan')
    os.makedirs(dst, mode=0o700, exist_ok=True)
    n = 0
    for d in glob.glob(os.path.join(rtdir(), 'cases', '*')):
        to = os.path.join(dst, os.path.basename(d))
        k = 2
        while os.path.exists(to):
            to = os.path.join(dst, '%s-%d' % (os.path.basename(d), k))
            k += 1
        shutil.move(d, to)
        n += 1
    return n


def open_case(link, create=True):
    tag = case_tag(link)
    d, where, meta = find_case(link, tag)
    if d and where == 'memory' and vault_state() == 'open':        # the vault was opened since: keep the case there
        keep_in_vault()
        d, where, meta = find_case(link, tag)
    if not d and not create:
        return None, None, None
    if not d:
        root, where = roots()[0]
        os.makedirs(root, mode=0o700, exist_ok=True)
        cid = '%s-%s-%s' % (time.strftime('%Y%m%d-%H%M'), link['net'].replace('/', '_'), tag)
        d = os.path.join(root, cid)
        os.makedirs(d, mode=0o700)
        meta = {'id': cid, 'created': time.time(), 'updated': time.time(), 'net': link['net'], 'tag': tag,
                'link': {k: link[k] for k in ('iface', 'kind', 'label', 'name', 'net', 'scope', 'capped', 'gw')},
                'runs': [], 'rev': 0}
        jsave(os.path.join(d, 'case.json'), meta)
    return d, where, meta


def case_files(d):
    """The nmap results that describe devices (the wide sweep of other networks is kept, but lists no devices)."""
    return sorted(f for f in glob.glob(os.path.join(d, '*.xml'))
                  if not os.path.basename(f).startswith(('others-sweep', 'after-')))


def port_checked(sources):
    """Did a port scan look at this device (not only the search for devices)?"""
    return any(s.startswith(('quick', 'profile-', 'deep-')) or (s.startswith('in-') and s.endswith('-ports.xml')) for s in sources)


def rebuild(d, never=(), own=()):
    """profiles.json (everything) and summary.json (the list the screen shows) from the case's nmap results."""
    meta = jload(os.path.join(d, 'case.json'), {})
    net = ipaddress.ip_network(meta.get('net', '0.0.0.0/32'))
    nv = [n for n in never]
    profs = netprofile.build(case_files(d), never=(), own=own)
    profs = [p for p in profs if not any(ipaddress.ip_address(p['ip']) in n for n in nv)]
    devices = []
    for p in profs:
        a = ipaddress.ip_address(p['ip'])
        p['net'] = str(net) if a in net else str(ipaddress.ip_network('%s/24' % a, strict=False))
        p['other'] = a not in net
        p['deep'] = any(s.startswith('deep-tcp-') for s in p['sources'])
        label = p['guess'] or (p['names'][0] if p['names'] else None) or (p['maker'] and 'device by ' + p['maker']) \
            or ('no open ports seen' if not p['ports'] else 'open: ' + ', '.join(str(q['port']) for q in p['ports'][:6]))
        p['router'] = p['ip'] == (meta.get('link') or {}).get('gw')
        if p['router']:
            label = 'Router · ' + label
        devices.append({'ip': p['ip'], 'label': 'this kit' if p['is_kit'] else label, 'maker': p['maker'],
                        'flags': len(p['flags']), 'ports': len(p['ports']), 'deep': p['deep'], 'kit': p['is_kit'],
                        'other': p['other'], 'net': p['net'], 'looked': port_checked(p['sources'])})
    meta['rev'] = meta.get('rev', 0) + 1
    meta['updated'] = time.time()
    jsave(os.path.join(d, 'profiles.json'), profs)
    here = [x for x in devices if not x['other']]
    summary = {'id': meta.get('id'), 'rev': meta['rev'], 'updated': meta['updated'], 'net': meta.get('net'),
               'link': meta.get('link'), 'runs': meta.get('runs', [])[-12:], 'devices': devices,
               'counts': {'devices': len([x for x in here if not x['kit']]), 'flagged': len([x for x in devices if x['flags']]),
                          'deep': len([x for x in devices if x['deep']]), 'other': len([x for x in devices if x['other']])},
               'others': jload(os.path.join(d, 'others.json')), 'left_out': meta.get('left_out', [])}
    jsave(os.path.join(d, 'summary.json'), summary)
    jsave(os.path.join(d, 'case.json'), meta)
    return summary


# ---------------------------------------------------------------------------------------------- the way out

def path_out(iface, hops=5, dest='192.0.2.1'):
    """The first routers on the way out, as traceroute finds them: a few small datagrams towards an address
    kept for documentation (192.0.2.1), each allowed one router more. Needs no privileges."""
    IP_RECVERR, out = 11, []
    for ttl in range(1, hops + 1):
        who = None
        for _try in (1, 2):
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            try:
                s.setsockopt(socket.SOL_SOCKET, socket.SO_BINDTODEVICE, iface.encode() + b'\0')
                s.setsockopt(socket.IPPROTO_IP, IP_RECVERR, 1)
                s.setsockopt(socket.IPPROTO_IP, socket.IP_TTL, ttl)
                s.sendto(b'spectral', (dest, 33434 + ttl))
                p = select.poll()
                p.register(s, select.POLLERR)
                if p.poll(900):
                    _data, anc, _flags, _addr = s.recvmsg(256, 512, socket.MSG_ERRQUEUE)
                    for level, kind, cdata in anc:
                        if level == socket.IPPROTO_IP and kind == IP_RECVERR and len(cdata) >= 24:
                            _errno, origin, etype, _code, _pad, _info, _data2 = struct.unpack('IBBBBII', cdata[:16])
                            if origin == 2:                              # an ICMP message from a router
                                who = (socket.inet_ntoa(cdata[20:24]), etype)
            except OSError:
                s.close()
                return out                                   # no way out on this link (no router, or the tunnel)
            s.close()
            if who:
                break
        if not who:
            out.append({'hop': ttl, 'kind': 'silent'})
            if ttl >= 2 and out[-2]['kind'] == 'silent':
                break
            continue
        try:
            is_priv = private(ipaddress.ip_network(who[0] + '/32'))
        except ValueError:
            is_priv = False
        if not is_priv:
            out.append({'hop': ttl, 'kind': 'outside'})      # the provider's side: its address is not kept
            break
        out.append({'hop': ttl, 'kind': 'private', 'addr': who[0]})
        if who[1] != 11:                                     # not "time exceeded": the path ends at this router
            break
    while out and out[-1]['kind'] == 'silent':
        out.pop()
    return out


def far_routers(path, reach):
    """The ranges next to the private routers on the way out that the probes may not pass: they may be the internet
    provider's, and a router answers for its own addresses even when a probe dies there."""
    return [ipaddress.ip_network(h['addr'] + '/22', strict=False) for h in path if h['kind'] == 'private' and h['hop'] > reach]


def sweep_candidates(link, connected, also, path, reach):
    """The /24 ranges whose usual router addresses are tried, with the reason for each."""
    out, seen, avoid = [], set(), far_routers(path, reach)

    def add(net24, why):
        if net24 in seen or not private(net24) or any(net24.overlaps(c) for c in connected) or any(net24.overlaps(a) for a in avoid):
            return
        seen.add(net24)
        out.append((net24, why))

    def split(net, why):
        for sub in (net.subnets(new_prefix=24) if net.prefixlen < 24 else [ipaddress.ip_network('%s/24' % net.network_address, strict=False)]):
            add(sub, why)
    for n in also:
        split(n, 'typed in')
    for h in path:
        if h['kind'] == 'private' and 2 <= h['hop'] <= reach:
            add(ipaddress.ip_network(h['addr'] + '/24', strict=False), 'router %d on the way out' % h['hop'])
    for line in sh([tool('nmcli'), '-t', '-f', 'IP4.DNS,IP4.ROUTE', 'dev', 'show', link['iface']], 4).splitlines():
        k, _, v = line.partition(':')
        if k.startswith('IP4.DNS'):
            try:
                add(ipaddress.ip_network(v.strip() + '/24', strict=False), 'the name server given to this kit')
            except ValueError:
                pass
        elif k.startswith('IP4.ROUTE'):
            m = re.search(r'dst = (\d+\.\d+\.\d+\.\d+/\d+)', v)
            if m:
                try:
                    r = ipaddress.ip_network(m.group(1), strict=False)
                    if 16 <= r.prefixlen <= 30:
                        split(r, 'a route given to this kit')
                except ValueError:
                    pass
    me = ipaddress.ip_address(link['addr'])
    if any(me in r for r in RFC1918):
        for sub in ipaddress.ip_network('%s/16' % me, strict=False).subnets(new_prefix=24):
            add(sub, 'next to this network')
    for a in range(256):
        add(ipaddress.ip_network('192.168.%d.0/24' % a), 'a common range')
    for a in range(256):
        add(ipaddress.ip_network('10.0.%d.0/24' % a), 'a common range')
    for a in range(1, 256):
        for b in (0, 1, a):
            add(ipaddress.ip_network('10.%d.%d.0/24' % (a, b)), 'a common range')
    for a in range(256):
        add(ipaddress.ip_network('172.16.%d.0/24' % a), 'a common range')
    for a in range(17, 32):
        for b in (0, 1):
            add(ipaddress.ip_network('172.%d.%d.0/24' % (a, b)), 'a common range')
    return out


# ---------------------------------------------------------------------------------------------- one run

RE_STATS = re.compile(r'(\d+) hosts? completed \((\d+) up\), (\d+) undergoing (.+)')
RE_TIMING = re.compile(r'Timing: About ([\d.]+)% done')


class Run:
    def __init__(self, kind, link, gentle=False, dry=False, echo=False):
        self.kind, self.link, self.gentle, self.dry, self.echo = kind, link, gentle, dry, echo
        self.rate = RATE_GENTLE if gentle else RATE
        self.never = read_never()
        self.own = own_addresses()
        self.connected = [ipaddress.ip_network(l['net']) for l in links(names=False)]
        self.nmap = nmap_path()
        if not self.nmap:
            raise Refused('nmap is not installed')
        self.stop = False
        self.proc = None
        self.steps, self.step, self.notes, self.cmds = 1, 0, [], []
        self.state = {'pid': os.getpid(), 'kind': kind, 'iface': link['iface'], 'net': link['net'], 'gentle': gentle,
                      'rate': self.rate, 'started': time.time(), 'state': 'running', 'step': 0, 'steps': 1,
                      'label': 'starting', 'task': '', 'pct': 0.0, 'found': None, 'msg': '', 'err': None}

    # -- progress
    def tell(self, **kw):
        self.state.update(kw)
        self.state['t'] = time.time()
        if not self.dry:
            jsave(os.path.join(rtdir(), 'state.json'), self.state)

    def say(self, text):
        if self.echo:
            print(text, flush=True)

    def begin(self, label):
        self.step += 1
        self.tell(step=self.step, steps=max(self.steps, self.step), label=label, task='', pct=0.0)
        self.say('[%d/%d] %s' % (self.step, max(self.steps, self.step), label))

    # -- the pacing
    def base(self, out):
        return [self.nmap, '-n', '--max-rate', str(int(self.rate * NMAP_SHARE)), '-e', self.link['iface'],
                '--excludefile', self.xfile, '-oX', out]

    def pace(self, n, udp=False):
        """A port scan's hard limit: at most GROUP devices at a time, each probed no faster than its share."""
        g = max(1, min(GROUP, n))
        delay = -(-g * 1000 // self.rate)                      # milliseconds, rounded up
        return ['--max-hostgroup', str(g), '--scan-delay', '%dms' % delay] + ([] if udp else ['--max-scan-delay', '%dms' % max(delay, 20)])

    def record(self, cmd, note=''):
        self.cmds.append(' '.join(c if re.fullmatch(r'[\w@%+=:,./-]+', c) else "'%s'" % c for c in cmd) + note)
        if self.dry:
            print(self.cmds[-1])

    # -- one nmap port scan, with its progress read from a terminal of its own
    def run_nmap(self, args, out, limit=3600, total=1, deep=False, span=(0.0, 100.0)):
        cmd = self.base(out) + ['--stats-every', '2s'] + args
        self.record(cmd)
        if self.dry:
            return 0
        master, slave = pty.openpty()
        env = dict(os.environ, NMAP_PRIVILEGED='1', LC_ALL='C')
        self.proc = subprocess.Popen(cmd, stdin=slave, stdout=slave, stderr=slave, env=env, start_new_session=True,
                                     close_fds=True, preexec_fn=lambda: fcntl.ioctl(0, termios.TIOCSCTTY, 0))
        os.close(slave)
        buf, tail, t0, last = b'', [], time.time(), 0.0
        done = now = 0
        task, tpct = '', 0.0
        try:
            while True:
                r, _, _ = select.select([master], [], [], 0.5)
                data = b''
                if r:
                    try:
                        data = os.read(master, 8192)
                    except OSError:
                        data = b''
                    if not data and self.proc.poll() is not None:
                        break
                elif self.proc.poll() is not None:
                    break
                buf += data
                while b'\n' in buf:
                    raw, buf = buf.split(b'\n', 1)
                    line = raw.decode('utf-8', 'replace').strip()
                    if not line:
                        continue
                    m = RE_STATS.search(line)
                    if m:
                        done, now, task, tpct = int(m.group(1)), int(m.group(3)), m.group(4).strip(), 0.0
                        continue
                    m = RE_TIMING.search(line)
                    if m:
                        tpct = float(m.group(1))
                        continue
                    tail.append(line)
                    del tail[:-12]
                if time.time() - last > 1.0:
                    last = time.time()
                    # how far the devices in hand are: the port probes first, then (when asked) versions and scripts
                    lo, hi = (0.0, 1.0) if not deep else (0.0, 0.75) if re.search(r'Scan$', task) and 'Service' not in task \
                        and 'Script' not in task else (0.75, 0.9) if 'Service' in task else (0.9, 1.0)
                    part = lo + (hi - lo) * tpct / 100.0
                    pct = span[0] + (span[1] - span[0]) * min(1.0, (done + now * part) / max(1, total)) if task else span[0]
                    self.tell(task=task, pct=round(pct, 1))
                    if self.echo and task:
                        print('      %s: %d of %d device(s) done, overall %.0f%%' % (task, done, total, pct), flush=True)
                if self.stop or time.time() - t0 > limit:
                    self.proc.terminate()
                    try:
                        self.proc.wait(5)
                    except subprocess.TimeoutExpired:
                        self.proc.kill()
                    if self.stop:
                        raise Stopped()
                    raise Refused('nmap ran longer than %d minutes and was stopped' % (limit // 60))
            rc = self.proc.wait()
        finally:
            os.close(master)
            self.proc = None
        if rc != 0:
            raise Refused('nmap stopped with an error: %s' % ' / '.join(tail[-3:])[:300])
        return rc

    # -- a search for devices, in parts that cannot break the cap
    def sweep(self, addrs, out, probes, cost, ttl=None, slow=False, span=(0.0, 100.0)):
        """Which of these addresses answer. They go out in parts small enough that a whole part fits within one
        second's allowance, with a second of quiet after each part: whatever nmap's own pacing does, no second can
        hold more than the cap. Writes the answering devices to out (nmap's XML) and returns their addresses."""
        size = max(1, int(self.rate * PART_SHARE) // cost)
        parts = [addrs[k:k + size] for k in range(0, len(addrs), size)]
        # nmap is told to keep sending at its (capped) rate instead of waiting on silent addresses, which would take
        # many times longer; the part's size is what guarantees the cap. Each probe still gets time to be answered.
        args = ['-sn'] + probes + ['--max-retries', '2' if cost == ARP_COST else '1', '--min-rate', str(int(self.rate * NMAP_SHARE))]
        args += ['--min-rtt-timeout', '500ms'] if slow else ['-T4', '--min-rtt-timeout', '300ms']
        if ttl:
            args += ['--ttl', str(ttl)]
        self.record(self.base(out) + args + ['-iL', '(addresses)'],
                    '    # %d address(es), %d at a time, a second apart' % (len(addrs), size))
        if self.dry:
            return []
        tf, px = os.path.join(self.dir, 'part.txt'), os.path.join(self.dir, 'part.xml')
        found, live = [], []
        env = dict(os.environ, NMAP_PRIVILEGED='1', LC_ALL='C')
        try:
            for k, part in enumerate(parts):
                with open(tf, 'w') as f:
                    f.write('\n'.join(part) + '\n')
                self.proc = subprocess.Popen(self.base(px) + args + ['-iL', tf], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                             stderr=subprocess.STDOUT, env=env, start_new_session=True)
                t0 = time.time()
                while self.proc.poll() is None:
                    time.sleep(0.05)
                    if self.stop or time.time() - t0 > 300:
                        self.proc.terminate()
                        try:
                            self.proc.wait(5)
                        except subprocess.TimeoutExpired:
                            self.proc.kill()
                        if self.stop:
                            raise Stopped()
                        raise Refused('one part of the search for devices did not finish')
                text = self.proc.stdout.read().decode('utf-8', 'replace')
                if self.proc.returncode != 0:
                    raise Refused('nmap stopped with an error: %s' % ' / '.join(text.strip().splitlines()[-3:])[:300])
                self.proc = None
                try:
                    for h in netprofile.ET.parse(px).getroot().findall('host'):
                        st = h.find('status')
                        if st is not None and st.get('state') == 'up':
                            found.append(netprofile.ET.tostring(h, encoding='unicode'))
                            live += [a.get('addr') for a in h.findall('address') if a.get('addrtype') == 'ipv4']
                except netprofile.ET.ParseError:
                    pass
                self.tell(task='part %d of %d' % (k + 1, len(parts)), found=len(live),
                          pct=round(span[0] + (span[1] - span[0]) * (k + 1) / len(parts), 1))
                if self.echo and (k + 1) % 5 == 0:
                    print('      part %d of %d, %d answered so far' % (k + 1, len(parts), len(live)), flush=True)
                if k + 1 < len(parts):
                    for _ in range(10):                          # the second of quiet
                        time.sleep(0.1)
                        if self.stop:
                            raise Stopped()
        finally:
            self.proc = None
            with open(out, 'w', encoding='utf-8') as f:          # also when stopped: what answered so far is kept
                f.write('<?xml version="1.0" encoding="UTF-8"?>\n<nmaprun scanner="nmap" args="%s">\n%s\n</nmaprun>\n'
                        % (netprofile.escape(self.cmds[-1]), '\n'.join(found)))
            for x in (tf, px):
                if os.path.exists(x):
                    os.remove(x)
        return sorted((ip for ip in set(live) if ip not in self.own and not self.is_never(ip)), key=ipkey)

    def is_never(self, ip):
        a = ipaddress.ip_address(ip)
        return any(a in n for n in self.never)

    def addresses(self, net):
        """The device addresses of a range, without ours and the never-touch ones."""
        return [str(a) for a in net.hosts() if str(a) not in self.own and not self.is_never(str(a))]

    def find(self, net, out, ttl=None, span=(0.0, 100.0)):
        """Search one range for devices: by ARP on the connected range, by pings and a few TCP ports elsewhere."""
        local = ttl is None and self.link['kind'] != 'lab'
        return self.sweep(self.addresses(net), out, PING, ARP_COST if local else PING_COST, ttl=ttl, slow=local, span=span)

    def up_hosts(self, xml):
        hosts = {}
        netprofile.read_xml(xml, hosts)
        return sorted((ip for ip in hosts if ip not in self.own and not any(ipaddress.ip_address(ip) in n for n in self.never)),
                      key=ipkey)

    def targets_file(self, name, addrs):
        path = os.path.join(self.dir, name)
        if not self.dry:
            with open(path, 'w') as f:
                f.write('\n'.join(addrs) + '\n')
        return path

    def count(self, live):
        return 'the devices found' if self.dry else '%d device(s)' % len(live)

    def many(self, live):
        return GROUP if self.dry else len(live)              # a dry run shows the pacing for a full group

    def timing(self):
        return ['-T3', '--max-retries', '2'] if self.gentle else ['-T4', '--max-retries', '2']

    def osguess(self):
        return [] if self.gentle else ['-O', '--osscan-limit', '--max-os-tries', '1']

    def rebuild(self):
        if not self.dry:
            return rebuild(self.dir, self.never, self.own)

    # -- the tiers
    def discover(self):
        scope = ipaddress.ip_network(self.link['scope'])
        self.meta['left_out'] = [str(n.network_address) if n.num_addresses == 1 else str(n)
                                 for n in self.never if n.overlaps(scope)]
        self.begin('Finding the devices on %s' % self.link['scope'])
        live = self.find(scope, os.path.join(self.dir, 'discover.xml'))
        if self.dry:
            return ['(the devices found)']
        self.tell(found=len(live))
        self.say('      %d device(s) answered' % len(live))
        self.rebuild()
        return live

    def quick(self):
        self.steps = 2
        live = self.discover()
        if not live:
            self.notes.append('no device answered')
            return
        self.begin('Checking the 100 most common ports on %s' % self.count(live))
        self.run_nmap(['-sS', '-Pn', '-iL', self.targets_file('live.txt', live)] + self.timing() + self.pace(self.many(live))
                      + ['--top-ports', '100', '--host-timeout', '5m'], os.path.join(self.dir, 'quick.xml'), 3600, len(live))

    def profile(self):
        self.steps = 3
        live = self.discover()
        if not live:
            self.notes.append('no device answered')
            return
        lf = self.targets_file('live.txt', live)
        self.begin('Looking at each of %s: 1,000 ports, software, system' % self.count(live))
        self.run_nmap(['-sS', '-Pn', '-iL', lf] + self.timing() + self.pace(self.many(live)) + ['--top-ports', '1000', '--host-timeout', '10m',
                      '-sV', '--version-light'] + self.osguess() + ['--script', QUICK_TCP_SCRIPTS],
                      os.path.join(self.dir, 'profile-tcp.xml'), 4 * 3600, len(live), deep=True)
        self.rebuild()
        self.begin('A few UDP ports on each device')
        self.run_nmap(['-sU', '-Pn', '-iL', lf] + self.timing() + self.pace(self.many(live), udp=True) + ['-p', QUICK_UDP_PORTS,
                      '--host-timeout', '5m', '-sV', '--version-light', '--script', QUICK_UDP_SCRIPTS],
                      os.path.join(self.dir, 'profile-udp.xml'), 2 * 3600, len(live), deep=True)

    def deep(self, targets):
        summary = jload(os.path.join(self.dir, 'summary.json'), {}) or {}
        devs = summary.get('devices', [])
        known = {d['ip'] for d in devs if d['other']}
        if not targets:                                       # the flagged devices that have had no deep scan yet
            targets = [d['ip'] for d in sorted(devs, key=lambda d: -d['flags']) if d['flags'] and not d['deep'] and not d['kit']]
            targets = targets[:max(1, min(MAX_DEEP, self.limit or MAX_DEEP))]
            if not targets:
                raise Refused('no flagged device is waiting for a deep scan: run Profile first, or name the devices')
        targets = sorted({check_target(t, self.link, self.never, self.own, known) for t in targets}, key=ipkey)
        if len(targets) > MAX_DEEP:
            raise Refused('%d devices: a deep run takes %d at most' % (len(targets), MAX_DEEP))
        self.steps = len(targets)
        self.run_rec['targets'] = targets
        t4 = '-T3' if self.gentle else '-T4'
        for n, ip in enumerate(targets, 1):
            self.begin('%s: all ports, versions, safe scripts' % ip)
            self.run_nmap(['-sS', '-Pn', '-p-', t4, '--max-retries', '1'] + self.pace(1) + ['--host-timeout', '40m', '-sV']
                          + self.osguess() + ['--script', DEEP_SCRIPTS, ip], os.path.join(self.dir, 'deep-tcp-%s.xml' % ip), 3000, 1, deep=True,
                          span=(0.0, 90.0))
            self.tell(task='UDP ports', pct=90.0)
            self.run_nmap(['-sU', '-Pn', '-p', DEEP_UDP_PORTS, t4, '--max-retries', '1'] + self.pace(1, udp=True) + ['--host-timeout', '8m',
                           '-sV', '--version-light', '--script', DEEP_SCRIPTS, ip], os.path.join(self.dir, 'deep-udp-%s.xml' % ip), 900,
                          span=(90.0, 98.0))
            self.tell(task='still answering?', pct=99.0)
            chk = os.path.join(self.dir, 'after-%s.xml' % ip)
            local = ipaddress.ip_address(ip) in ipaddress.ip_network(self.link['net']) and self.link['kind'] != 'lab'
            still = self.sweep([ip], chk, PING, ARP_COST if local else PING_COST, slow=local, span=(98.0, 100.0))
            if not self.dry:
                if ip not in still:
                    self.notes.append('%s did not answer right after its deep scan: check that it still works' % ip)
                os.remove(chk)
            self.rebuild()

    def hop_limit(self, reach):
        if reach in (None, 0):
            reach, how = REACH_DEFAULT, 'default'
        elif 1 <= reach <= REACH_MAX:
            how = 'set'
        else:
            raise Refused('reach must be 1 to %d routers' % REACH_MAX)
        return ([] if self.dry else path_out(self.link['iface'])), reach, how

    def others(self, reach, also):
        also = [check_subnet(a, self.connected) for a in also]
        look = [n for n in also if n.num_addresses <= MAX_SCOPE]
        self.steps = 2 + len(look)
        self.begin('The way out of this network')
        path, reach, how = self.hop_limit(reach)
        for n in also:
            far = [a for a in far_routers(path, reach) if n.overlaps(a)]
            if far:
                raise Refused('%s is next to a router on the way out that the probes may not pass (it may be the '
                              'provider\'s): raise the reach only if that router belongs to the site' % n)
        cands = sweep_candidates(self.link, self.connected, also, path, reach)
        why = {str(n): w for n, w in cands}
        lead = 0
        for h in path:
            if h['kind'] != 'private':
                break
            lead += 1
        res = {'when': time.time(), 'reach': reach, 'reach_how': how, 'ttl': reach + 1, 'private_routers': lead,
               'path': path, 'tried': len(cands),
               'skipped': [str(c) for c in self.connected if str(c) != self.link['net'] and private(c)],
               'answering': (jload(os.path.join(self.dir, 'others.json'), {}) or {}).get('answering', [])}
        self.run_rec.update(reach=reach, tried=len(cands))
        self.begin('Trying %d private ranges, past at most %d router(s)' % (len(cands), reach))
        addrs = [a for a in (str(n.network_address + h) for n, _ in cands for h in SWEEP_HOSTS) if a not in self.own and not self.is_never(a)]
        out, cut = os.path.join(self.dir, 'others-sweep.xml'), False
        try:
            live = self.sweep(addrs, out, SWEEP_PROBES, SWEEP_COST, ttl=reach + 1)
        except Stopped:                                          # stopped early: keep the ranges that answered so far
            cut, live = True, self.up_hosts(out) if os.path.exists(out) else []
        if self.dry:
            for n in look:
                self.look_inside(n, reach, res)
            return
        res['partial'] = cut
        found = {}
        for ip in live:
            found.setdefault(str(ipaddress.ip_network(ip + '/24', strict=False)), []).append(ip)
        old = {a['net']: a for a in res['answering']}
        new = [{'net': n, 'why': why.get(n, ''), 'answered': ips, 'inside': (old.get(n) or {}).get('inside')}
               for n, ips in found.items()]
        new += [dict(a, answered=[]) for n, a in old.items() if n not in found and a.get('inside')]   # looked into before
        res['answering'] = sorted(new, key=lambda a: ipkey(a['net']))
        self.tell(found=len(found))
        self.say('      %d range(s) answered' % len(found))
        jsave(os.path.join(self.dir, 'others.json'), res)
        self.rebuild()
        if cut:
            raise Stopped()
        for n in look:                                           # ranges the operator named are looked into at once
            self.look_inside(n, reach, res)

    def inside(self, text, reach):
        net = check_subnet(text, self.connected)
        if net.num_addresses > MAX_SCOPE:
            raise Refused('%s is too large to look inside: a /22 at most' % net)
        res = jload(os.path.join(self.dir, 'others.json'), None)
        if not res:
            raise Refused('run "others" first: it finds the networks that answer and the hop limit')
        if reach in (None, 0):
            reach = res.get('reach', REACH_DEFAULT)
        if not 1 <= reach <= REACH_MAX:
            raise Refused('reach must be 1 to %d routers' % REACH_MAX)
        far = [a for a in far_routers(res.get('path') or [], reach) if net.overlaps(a)]
        if far:
            raise Refused('%s is next to a router on the way out that the probes may not pass (it may be the '
                          'provider\'s): raise the reach only if that router belongs to the site' % net)
        self.steps = 1
        self.run_rec.update(reach=reach, targets=[str(net)])
        self.look_inside(net, reach, res)

    def look_inside(self, net, reach, res):
        tag = str(net).replace('/', '_')
        self.begin('Looking inside %s (past at most %d router(s))' % (net, reach))
        live = self.find(net, os.path.join(self.dir, 'in-%s-hosts.xml' % tag), ttl=reach + 1, span=(0.0, 60.0))
        ports_xml = os.path.join(self.dir, 'in-%s-ports.xml' % tag)
        port_args = ['-sS', '-Pn', '--ttl', str(reach + 1), '-T3' if self.gentle else '-T4', '--max-retries', '1', '-p', ACROSS_PORTS, '--host-timeout', '5m']
        if self.dry:
            self.run_nmap(port_args + self.pace(GROUP) + ['-iL', '(the devices found)'], ports_xml)
            return
        note = None
        if len(live) > MAX_INSIDE_HOSTS:
            note = 'the port check covered the first %d of %d devices' % (MAX_INSIDE_HOSTS, len(live))
        some = live[:MAX_INSIDE_HOSTS]
        if some:
            self.tell(task='a few telling ports on %d device(s)' % len(some), pct=60.0, found=len(live))
            self.run_nmap(port_args + self.pace(len(some)) + ['-iL', self.targets_file('in-%s.txt' % tag, some)], ports_xml, 3600, len(some),
                          span=(60.0, 100.0))
        elif os.path.exists(ports_xml):
            os.remove(ports_xml)
        hosts = {}
        if some:
            netprofile.read_xml(ports_xml, hosts)
        ports = {}
        for h in hosts.values():
            for q in h['ports'].values():
                if q['state'] == 'open':
                    ports[str(q['port'])] = ports.get(str(q['port']), 0) + 1
        entry = next((a for a in res['answering'] if a['net'] == str(net)), None)
        if entry is None:
            entry = {'net': str(net), 'why': 'typed in', 'answered': []}
            res['answering'].append(entry)
            res['answering'].sort(key=lambda a: ipkey(a['net']))
        entry['inside'] = {'when': time.time(), 'reach': reach, 'hosts': live, 'ports': ports, 'note': note}
        jsave(os.path.join(self.dir, 'others.json'), res)
        self.say('      %d device(s) answered in %s' % (len(live), net))

    # -- the whole run
    def tier(self, targets, reach, also, inside):
        if self.kind == 'quick':
            self.quick()
        elif self.kind == 'profile':
            self.profile()
        elif self.kind == 'deep':
            self.deep(list(targets))
        elif self.kind == 'others':
            self.others(reach, list(also))
        elif self.kind == 'inside':
            self.inside(inside, reach)

    def go(self, targets=(), reach=None, also=(), inside=None, limit=None):
        self.limit = limit
        if self.kind in ('others', 'inside') and (self.link['kind'] == 'lab' or not self.link.get('gw')):
            raise Refused('this link has no router: there are no other networks to try from here')
        self.run_rec = {'kind': self.kind, 'started': time.time(), 'iface': self.link['iface'], 'scope': self.link['scope'],
                        'rate': self.rate, 'gentle': self.gentle}
        if self.dry:                                             # print the commands; read an existing case, write nothing
            d, where, meta = find_case(self.link)
            self.dir, self.where, self.meta = d or '(case folder)', 'dry run', meta or {'runs': []}
            self.xfile = os.path.join(self.dir, 'exclude.txt')
            print('# left out always: this kit (%s) and the never-touch list (%s)'
                  % (', '.join(self.own), ', '.join(str(n) for n in self.never) or 'empty'))
            self.tier(targets, reach, also, inside)
            return 'done'
        lock = open(os.path.join(rtdir(), 'lock'), 'w')
        try:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                raise Busy('a scan is already running: stop it first')
            self.dir, self.where, self.meta = open_case(self.link, create=self.kind in ('quick', 'profile', 'others'))
            if not self.dir:
                raise Refused('nothing has been found on this network yet: run Quick or Profile first')
            self.xfile = os.path.join(self.dir, 'exclude.txt')
            with open(self.xfile, 'w') as f:
                f.write('\n'.join(self.own + [str(n) for n in self.never]) + '\n')
            self.tell(case=self.meta.get('id'), where=self.where)
            for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
                signal.signal(sig, self.on_signal)
            end, err = 'done', None
            try:
                self.tier(targets, reach, also, inside)
            except Stopped:
                end = 'stopped'
            except Refused as exc:
                end, err = 'failed', str(exc)
            except Exception as exc:                             # a fault of this program: say so, keep what was found
                end, err = 'failed', 'a fault in the scan program (%s: %s)' % (type(exc).__name__, str(exc)[:120])
            self.run_rec.update(ended=time.time(), state=end, err=err, notes=self.notes, cmds=self.cmds)
            meta = jload(os.path.join(self.dir, 'case.json'), self.meta)
            if self.cmds:                                        # a request refused before anything was sent is not a run
                meta['runs'] = meta.get('runs', []) + [self.run_rec]
            meta['left_out'] = self.meta.get('left_out', meta.get('left_out', []))
            jsave(os.path.join(self.dir, 'case.json'), meta)
            summary = rebuild(self.dir, self.never, self.own)
            msg = {'done': 'finished', 'stopped': 'stopped: what was found so far is kept', 'failed': err}[end]
            self.tell(state=end, err=err, ended=time.time(), msg=msg, notes=self.notes, task='',
                      found=summary['counts']['devices'] if self.kind in ('quick', 'profile') else self.state.get('found'))
        finally:
            lock.close()
        self.say({'done': 'Finished.', 'stopped': 'Stopped: what was found so far is kept.', 'failed': 'Not done: %s' % err}[end])
        for n in self.notes:
            self.say('Note: ' + n)
        return end

    def on_signal(self, *_a):
        self.stop = True


# ---------------------------------------------------------------------------------------------- status, stop

def scan_pid():
    st = jload(os.path.join(rtdir(), 'state.json'))
    if not st or st.get('state') != 'running':
        return None
    try:
        with open('/proc/%d/cmdline' % st['pid'], 'rb') as f:
            if b'netscan' in f.read():
                return st['pid']
    except (OSError, KeyError, TypeError):
        pass
    return None


def status():
    """The last run's progress. A run whose program is gone is reported as stopped."""
    st = jload(os.path.join(rtdir(), 'state.json'))
    if st and st.get('state') == 'running' and scan_pid() is None:
        st.update(state='failed', err='the scan program stopped unexpectedly', msg='the scan program stopped unexpectedly')
    return st


def stop_scan():
    pid = scan_pid()
    if not pid:
        return False
    os.kill(pid, signal.SIGTERM)
    return True


def selftest():
    """A SYN probe of this kit's own loopback address: is nmap there, may this user send raw packets, can the
    progress and the results be read? Nothing leaves the kit."""
    nm = nmap_path()
    if not nm:
        return False, 'nmap is not installed'
    ver = (sh([nm, '--version']).splitlines() or ['?'])[0].strip()
    d = os.path.join(rtdir(), 'selftest')
    os.makedirs(d, exist_ok=True)
    out = os.path.join(d, 'self.xml')
    try:
        r = subprocess.run([nm, '-n', '-sS', '-Pn', '--max-rate', str(RATE), '-p', '9,8090', '-oX', out, '127.0.0.1'],
                           capture_output=True, text=True, timeout=60, env=dict(os.environ, NMAP_PRIVILEGED='1', LC_ALL='C'))
    except (OSError, subprocess.SubprocessError) as exc:
        return False, 'nmap did not run: %s' % exc
    if r.returncode != 0:
        return False, 'nmap refused (may this user send raw packets?): %s' % (r.stdout + r.stderr).strip()[-200:]
    text = open(out, encoding='utf-8', errors='replace').read()
    shutil.rmtree(d, ignore_errors=True)
    if 'type="syn"' not in text or 'portid="9"' not in text:
        return False, 'nmap ran, but not as a SYN scan'
    return True, '%s; SYN scan allowed for %s; results readable' % (ver, os.environ.get('USER') or os.getuid())


# ---------------------------------------------------------------------------------------------- the command line

def main(argv=None):
    ap = argparse.ArgumentParser(prog='digi-netscan', description='Scan the network this kit is connected to, in tiers.')
    sub = ap.add_subparsers(dest='cmd')
    sub.add_parser('links', help='the networks this kit is connected to')
    for k, h in (('quick', 'find the devices and check their 100 most common ports'),
                 ('profile', 'find the devices and look at each one'),
                 ('deep', 'all ports, versions and safe scripts on chosen devices (default: the flagged ones)'),
                 ('others', 'which other private networks answer from here'),
                 ('inside', 'look inside one network that answered')):
        p = sub.add_parser(k, help=h)
        p.add_argument('--iface', help='the link to use (default: the main one)')
        p.add_argument('--gentle', action='store_true', help='100 packets a second and no system guess')
        p.add_argument('--dry-run', action='store_true', help='print the nmap commands, send nothing')
        p.add_argument('--quiet', action='store_true', help=argparse.SUPPRESS)
        if k == 'deep':
            p.add_argument('targets', nargs='*', metavar='ADDRESS')
            p.add_argument('--limit', type=int, metavar='N', help='when no device is named: only the N most flagged ones')
        if k in ('others', 'inside'):
            p.add_argument('--reach', type=int, default=0,
                           help="routers a probe may pass (1 to 3; default 1: this network's own router only)")
        if k == 'others':
            p.add_argument('--also', action='append', default=[], metavar='RANGE', help='a private range to try as well')
        if k == 'inside':
            p.add_argument('range', metavar='RANGE')
    sub.add_parser('status', help='the running or last scan')
    sub.add_parser('stop', help='stop the running scan')
    sub.add_parser('list', help='the cases held (job vault and memory)')
    p = sub.add_parser('show', help="the newest case of this network, or one device's profile")
    p.add_argument('address', nargs='?')
    p.add_argument('--iface')
    p = sub.add_parser('report', help='write the draft report of the newest case')
    p.add_argument('--iface')
    sub.add_parser('keep', help='move the cases held in memory into the open job vault')
    sub.add_parser('selftest', help="a probe of this kit's own loopback address")
    a = ap.parse_args(argv)
    if os.getuid() == 0:
        print('Run it as the desktop user, without sudo: nmap has the network privileges by itself.')
        return 2
    try:
        if a.cmd in KINDS:
            try:
                link = pick_link(a.iface)
                run = Run(a.cmd, link, gentle=a.gentle, dry=a.dry_run, echo=not a.quiet)
                if not a.quiet:
                    print('%s on %s %s%s, at most %d packets a second' % (a.cmd, link['label'], link['scope'],
                          ' (the part of %s around this kit)' % link['net'] if link['capped'] else '', run.rate))
                end = run.go(targets=getattr(a, 'targets', ()), reach=getattr(a, 'reach', None), also=getattr(a, 'also', ()),
                             inside=getattr(a, 'range', None), limit=getattr(a, 'limit', None))
            except Busy:
                raise
            except Refused as exc:                       # refused before anything was sent: the screen shows why
                if not a.dry_run:
                    jsave(os.path.join(rtdir(), 'state.json'), {
                        'pid': os.getpid(), 'kind': a.cmd, 'iface': a.iface, 'net': None, 'started': time.time(), 't': time.time(),
                        'state': 'failed', 'step': 0, 'steps': 0, 'label': '', 'task': '', 'pct': 0.0, 'err': str(exc), 'msg': str(exc)})
                raise
            return 0 if end == 'done' else 1
        if a.cmd == 'links':
            ls = links()
            for l in ls:
                print('%-6s %-22s %-18s %s%s' % (l['iface'], l['label'], l['scope'], l['name'] or '',
                                                 '  (part of %s)' % l['net'] if l['capped'] else ''))
            if not ls:
                print('not connected to a network by Wi-Fi or Ethernet')
            return 0
        if a.cmd == 'status':
            st = status()
            if not st:
                print('no scan yet')
            else:
                print('%s on %s: %s (step %s of %s: %s%s)' % (st['kind'], st['net'], st['state'], st['step'], st['steps'], st['label'],
                      ', %s %.0f%%' % (st['task'], st.get('pct') or 0) if st['state'] == 'running' and st.get('task') else ''))
                if st.get('err'):
                    print('  ' + st['err'])
            return 0
        if a.cmd == 'stop':
            print('stopping' if stop_scan() else 'no scan is running')
            return 0
        if a.cmd == 'list':
            for _u, d, where, meta in all_cases():
                print('%-44s %-7s %d run(s)' % (meta['id'], where, len(meta.get('runs', []))))
            return 0
        if a.cmd == 'keep':
            print('%d case(s) moved into the job vault' % keep_in_vault())
            return 0
        if a.cmd == 'selftest':
            ok, msg = selftest()
            print('self-test: %s (%s)' % ('PASS' if ok else 'FAIL', msg))
            return 0 if ok else 1
        if a.cmd in ('show', 'report'):
            d, where, _meta = find_case(pick_link(a.iface), fresh=False)
            if not d:
                print('no case for this network yet')
                return 1
            if a.cmd == 'report':
                import netreport
                print(netreport.write(d))
                return 0
            profs = jload(os.path.join(d, 'profiles.json'), [])
            if a.address:
                for p in profs:
                    if p['ip'] == a.address:
                        print(json.dumps(p, indent=1))
                return 0
            print('%s (%s)' % (os.path.basename(d), where))
            for p in profs:
                print('%-16s %-40s %2d port(s) %s' % (p['ip'], ('this kit' if p['is_kit'] else p['guess'] or p['maker'] or '')[:40],
                                                      len(p['ports']), ('%d flag(s)' % len(p['flags'])) if p['flags'] else ''))
            return 0
        ap.print_help()
        return 2
    except Refused as exc:
        print('Not done: %s' % exc)
        return 1


if __name__ == '__main__':
    sys.exit(main())
