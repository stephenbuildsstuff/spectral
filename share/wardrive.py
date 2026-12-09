# SPDX-License-Identifier: GPL-3.0-or-later
"""wardrive: what was heard and where - the survey log, in the format the wardriving tools already read.

WHAT THIS IS FOR. Walk or drive a site and write down every Wi-Fi network and Bluetooth device you pass,
with the position it was heard at. That is the one thing a site survey needs that the Wi-Fi screen's
listen-only survey cannot give: the survey says WHAT is there, this says WHERE. On an engagement that is
the difference between "there are nine access points" and "six of them are the client's, two belong to
the unit next door, and this one is in the car park".

Spectral's Index said this was not here, for a reason that was half true and is now measurably wrong:
"Wants a GPS fix to be useful, and the venues this kit works in are indoors." The kit HAS a GPS, on its
own power rail, and on 1 December 2026 it held a 3D fix with ten satellites at the bench, indoors. The
rest of that reason - that the Wi-Fi survey does the useful part - is still half right, which is why this
is a LOG and a MAP rather than a second scanner: the hearing is done by the same passive listener the
radar already uses.

NOTHING HERE TRANSMITS. The devices come from digi-presence-listen, which reads the list the kernel
already holds and asks for a PASSIVE Wi-Fi scan - the radio listens on each channel and sends no probe
request - and listens passively for Bluetooth advertisements. A wardrive on a phone usually probes
actively; this one does not, so it finds fewer hidden networks and announces nothing.

WHAT IS WRITTEN DOWN, and where. One CSV in ~/Recordings/Wardrive, which the Files screen lists, reads
and shreds - because this is the one file on the kit that holds network names and coordinates together,
and the operator has to be able to see it and clear it down without leaving Spectral. stephenbuildsstuff lifted the
rule against that on 1 December 2026 ("Save, and loosen the rule generally"). Nothing is uploaded: there
is no code here that talks to wigle.net or anywhere else. The format is theirs so that the tools that
read wardrives can read this one.

THE FORMAT, and what is ours rather than theirs. WiGLE publish the current format at
api.wigle.net/csvFormat.html: a metadata line, then fourteen fixed columns -
MAC, SSID, AuthMode, FirstSeen, Channel, Frequency, RSSI, CurrentLatitude, CurrentLongitude,
AltitudeMeters, AccuracyMeters, RCOIs, MfgrId, Type - with FirstSeen as "YYYY-MM-DD hh:mm:ss" and UTC
assumed, Type as WIFI, BT or BLE, and Channel 0 for Bluetooth. All of that is quoted from that page.

What that page does NOT settle, and this module decides: it describes AuthMode as an array based on
Android's capability sets and gives exactly one example, [WPA2-EAP-CCMP][ESS]. So the spelling here
follows Android's own ScanResult.capabilities, which is what that column has always carried - one
bracketed token per security protocol, then [WPS] and [ESS] - and for the cases the page is silent on
(an open network, WEP) it follows Android too: [ESS] alone, and [WEP][ESS]. The page's own Bluetooth
example puts "Misc [LE]" in that column and leaves Frequency empty, so that is what is done here.

AND THEN IT IS CHECKED AGAINST SOMETHING WE DID NOT WRITE, which is what brands.py asks for. Kismet is
already on this kit, and kismetdb_to_wiglecsv is an independent implementation of this same format. What
it writes, read off the binary it ships as:

    WigleWifi-1.4,appRelease=Kismet{0}{1}{2},model=Kismet,release=...,device=kismet,display=kismet,
        board=kismet,brand=kismet
    MAC,SSID,AuthMode,FirstSeen,Channel,RSSI,CurrentLatitude,CurrentLongitude,AltitudeMeters,
        AccuracyMeters,Type
    %Y-%m-%d %H:%M:%S          and the tokens [WPA3-  [WPA2-  [WPA-  [WEP]  [WPS]  [ESS]  and WIFI

Every decision above holds against it: its eleven columns are our fourteen in the same order with
Frequency, RCOIs and MfgrId left out (those three are what 1.6 added to 1.4); its metadata keys are in the
same order; its timestamp pattern is ours exactly; and its AuthMode vocabulary is the one derived here
from Android, token for token, including [WPA3- as its own prefix and [WPS] as its own token. The one
difference is deliberate: Kismet writes 1.4 and this writes 1.6, the version WiGLE's own page calls the
current format, and the Frequency column that 1.6 added is worth having because 6 GHz channel numbers
collide with 5 GHz ones.

A ROW IS NOT EVERY SIGHTING. A device heard for ten minutes from one spot would otherwise fill the file
with identical rows. One row is written when a device is first heard with a fix, and again only when the
kit has moved STEP_M from where that device was last written down, or when it is heard at least BETTER_DB
more strongly than the best row so far - so the file keeps the track AND the closest approach, which is
the position worth having. Without a fix nothing is written at all: a row with no coordinates is the one
thing this file is for.
"""
import csv
import io
import math
import os
import sys
import time
if os.path.dirname(os.path.realpath(__file__)) not in sys.path:     # loaded by its path (a test): its folder too
    sys.path.append(os.path.dirname(os.path.realpath(__file__)))
import digiconf  # noqa: E402  (where this install is, and whose desktop it serves)

FORMAT = 'WigleWifi-1.6'
COLUMNS = ('MAC', 'SSID', 'AuthMode', 'FirstSeen', 'Channel', 'Frequency', 'RSSI',
           'CurrentLatitude', 'CurrentLongitude', 'AltitudeMeters', 'AccuracyMeters',
           'RCOIs', 'MfgrId', 'Type')
HOME = os.environ.get('DIGI_FILES_HOME') or digiconf.user_home()
DIR = os.path.join(HOME, 'Recordings', 'Wardrive')
STEP_M = 25.0                    # a device gets another row once the kit has moved this far from its last one
BETTER_DB = 6                    # ...or once it is heard this much more strongly than its best row
MIN_MODE = 2                     # a 2D fix is enough to place a device; mode 1 is "no fix"
MAX_DEVS = 20000                 # a hard stop, so a long drive cannot fill the SD card through this
TRACK_M = 10.0                   # the track keeps a point once the kit has moved this far
MAX_TRACK = 3000


class Refused(Exception):
    """Something this module will not do, with the reason in the message."""


# ------------------------------------------------------------------------------- the radio side of a row
def channel_of(mhz):
    """A centre frequency in MHz to its channel number, or None if it is not a channel we know."""
    try:
        f = int(round(float(mhz)))
    except (TypeError, ValueError):
        return None
    if f == 2484:
        return 14                                  # channel 14 is the odd one out: 12 MHz above 13, not 5
    if 2412 <= f <= 2472 and (f - 2412) % 5 == 0:
        return (f - 2407) // 5
    if 5160 <= f <= 5885 and (f - 5000) % 5 == 0:
        return (f - 5000) // 5
    if 5955 <= f <= 7115 and (f - 5955) % 5 == 0:
        return (f - 5950) // 5                     # 6 GHz: channel 1 is 5955 MHz
    return None


def band_of(mhz):
    try:
        f = float(mhz)
    except (TypeError, ValueError):
        return ''
    return '2.4' if f < 3000 else '5' if f < 5925 else '6' if f < 7200 else ''


def _cipher(val):
    """iw's cipher list to Android's spelling: 'CCMP TKIP' -> 'CCMP+TKIP'."""
    out = []
    for w in str(val or '').replace('-128', '').replace('-256', '').split():
        w = w.strip('()').upper()
        if w in ('CCMP', 'TKIP', 'GCMP', 'WEP40', 'WEP104') and w not in out:
            out.append(w)
    return '+'.join(out)


def _suites(val):
    """iw's authentication suites to Android's key-management names, in the order it prints them."""
    s = str(val or '').upper()
    out = []
    for name, keys in (('EAP', ('IEEE 802.1X', '802.1X', 'EAP')), ('PSK', ('PSK',)), ('SAE', ('SAE',)),
                       ('OWE', ('OWE',)), ('FT/PSK', ('FT/PSK',)), ('EAP_SUITE_B_192', ('EAP SUITE-B-192',))):
        if any(k in s for k in keys) and name not in out:
            out.append(name)
    return out or ['PSK']


def auth_mode(x):
    """The AuthMode column for a Wi-Fi row, from what the listener parsed out of the beacon.

    `x` is digi-presence-listen's own 'x' object: sec {RSN,WPA}, cap (the capability line), wps.
    """
    x = x or {}
    sec = x.get('sec') or {}
    cap = str(x.get('cap') or '')
    out = []
    if 'WPA' in sec:
        c = _cipher(sec['WPA'].get('Pairwise ciphers')) or 'TKIP'
        out += ['[WPA-%s-%s]' % (k, c) for k in _suites(sec['WPA'].get('Authentication suites'))]
    if 'RSN' in sec:
        c = _cipher(sec['RSN'].get('Pairwise ciphers')) or 'CCMP'
        for k in _suites(sec['RSN'].get('Authentication suites')):
            # SAE and OWE are WPA3's own key managements; everything else on an RSN beacon is WPA2.
            out.append('[WPA3-%s-%s]' % (k, c) if k in ('SAE', 'OWE') else '[WPA2-%s-%s]' % (k, c))
    if not out and 'Privacy' in cap:
        out.append('[WEP]')                        # privacy on with no RSN and no WPA: WEP, or a pre-shared oddity
    if x.get('wps'):
        out.append('[WPS]')
    out.append('[IBSS]' if 'IBSS' in cap else '[ESS]')
    return ''.join(out)


BLE_WORD = {'find-my': 'Find My', 'apple': 'Apple', 'beacon': 'Beacon', 'ble': 'Misc'}


def ble_auth(kind, public=False):
    """The same column for a Bluetooth row. The published example is 'Misc [LE]', so this keeps that shape."""
    return '%s [%s]' % (BLE_WORD.get(kind, 'Misc'), 'BT' if public and kind == 'bt' else 'LE')


def metres(lat1, lon1, lat2, lon2):
    """Great-circle distance in metres (the haversine formula, mean Earth radius)."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * 6371008.8 * math.asin(min(1.0, math.sqrt(a)))


def stamp(t):
    """FirstSeen: the published format is 'YYYY-MM-DD hh:mm:ss' and UTC is assumed, so this is UTC."""
    return time.strftime('%Y-%m-%d %H:%M:%S', time.gmtime(t))


def fix_of(gps):
    """gpsd's TPV, as the kit's status bar already reads it, to a fix this module can use - or None."""
    g = gps or {}
    try:
        mode = int(g.get('mode') or 0)
    except (TypeError, ValueError):
        return None
    if mode < MIN_MODE or g.get('lat') is None or g.get('lon') is None:
        return None
    acc = g.get('acc')
    if acc is None:
        acc = g.get('eph')
    return {'lat': float(g['lat']), 'lon': float(g['lon']), 'mode': mode,
            'alt': g.get('alt') if mode >= 3 else None,
            'acc': round(float(acc), 1) if isinstance(acc, (int, float)) else None,
            'sats': g.get('sats'), 'speed': g.get('speed')}


# ------------------------------------------------------------------------------------------- the file
def preheader(kit=None):
    """The metadata line. The keys and their order are WiGLE's; the values are this kit's, honestly."""
    k = dict(kit or {})
    v = lambda key, default: str(k.get(key) or default).replace(',', ' ').replace('\n', ' ')[:48]
    return '%s,appRelease=%s,model=%s,release=%s,device=%s,display=%s,board=%s,brand=%s,star=Sol,body=3,subBody=0' % (
        FORMAT, v('app', 'Spectral'), v('model', 'uConsole'), v('release', 'Kali'), v('device', 'uconsole'),
        v('display', '1280x480'), v('board', 'cm4'), v('brand', 'ClockworkPi'))


def csv_line(fields):
    """One CSV line, quoted the way the csv module does it - a network name may hold a comma or a quote."""
    buf = io.StringIO()
    csv.writer(buf, lineterminator='').writerow(['' if f is None else f for f in fields])
    return buf.getvalue()


def row(dev, fix, seen=None):
    """One row for a device as heard at `fix`, in the fourteen published columns."""
    wifi = dev.get('k') == 'wifi'
    return [dev['a'].upper() if wifi else dev['a'].upper(),
            dev.get('n') or '',
            dev.get('auth') or '',
            stamp(seen if seen is not None else dev.get('last') or time.time()),
            (channel_of(dev.get('f')) or 0) if wifi else 0,
            (int(dev['f']) if wifi and dev.get('f') else ''),
            int(round(dev['r'])),
            '%.6f' % fix['lat'], '%.6f' % fix['lon'],
            ('%.1f' % fix['alt']) if isinstance(fix.get('alt'), (int, float)) else '',
            ('%.1f' % fix['acc']) if isinstance(fix.get('acc'), (int, float)) else '',
            '', '',                                 # RCOIs and MfgrId: not in what the listener gives us
            'WIFI' if wifi else 'BLE']


class Log:
    """The CSV. Opened on the first row, so turning the survey on and hearing nothing leaves no file."""

    def __init__(self, path=None, kit=None, now=None):
        self.path = path or os.path.join(DIR, 'wardrive-%s.csv'
                                         % time.strftime('%Y%m%d-%H%M%S', time.localtime(now or time.time())))
        self.kit, self.fh, self.rows = kit, None, 0
        self.err = ''

    def open(self):
        if self.fh is not None:
            return self.fh
        d = os.path.dirname(self.path)
        if d:
            os.makedirs(d, exist_ok=True)
        new = not os.path.exists(self.path) or os.path.getsize(self.path) == 0
        self.fh = open(self.path, 'a', encoding='utf-8', newline='')
        if new:
            self.fh.write(preheader(self.kit) + '\n')
            self.fh.write(','.join(COLUMNS) + '\n')
            self.fh.flush()
        return self.fh

    def write(self, fields):
        try:
            fh = self.open()
            fh.write(csv_line(fields) + '\n')
            fh.flush()
        except OSError as exc:
            self.err = str(exc)[:120]
            return False
        self.rows += 1
        return True

    def close(self):
        if self.fh is not None:
            try:
                self.fh.close()
            except OSError:
                pass
            self.fh = None

    def size(self):
        try:
            return os.path.getsize(self.path)
        except OSError:
            return 0


# ------------------------------------------------------------------------------------------ the survey
class Survey:
    """Everything heard since the survey was turned on, where it was heard, and what has been written down."""

    def __init__(self, path=None, kit=None, now=None):
        now = now or time.time()
        self.log = Log(path, kit, now)
        self.devs = {}
        self.track = []
        self.since, self.fix, self.fix_t = now, None, 0.0
        self.heard_n, self.nofix_n, self.full = 0, 0, False

    # ---- the fix
    def gps(self, gps, now=None):
        """The current fix, from the status bar's GPS. Returns True if there is one."""
        now = now or time.time()
        f = fix_of(gps)
        if f is None:
            return False
        self.fix, self.fix_t = f, now
        p = self.track[-1] if self.track else None
        if p is None or metres(p[0], p[1], f['lat'], f['lon']) >= TRACK_M:
            self.track.append((round(f['lat'], 6), round(f['lon'], 6), round(now)))
            if len(self.track) > MAX_TRACK:
                del self.track[0:len(self.track) - MAX_TRACK]
        return True

    def have_fix(self, now=None):
        return self.fix is not None and (now or time.time()) - self.fix_t < 20

    # ---- what was heard
    def heard(self, o, now=None):
        """One line from the presence listener. Returns True if that wrote a row."""
        now = now or time.time()
        a = str(o.get('a') or '').lower()
        if not a or o.get('r') is None:
            return False
        kind = 'wifi' if o.get('k') == 'wifi' else 'ble'
        self.heard_n += 1
        d = self.devs.get(a)
        if d is None:
            if len(self.devs) >= MAX_DEVS:
                self.full = True
                return False
            d = self.devs[a] = {'a': a, 'k': kind, 'n': '', 'f': None, 'r': float(o['r']),
                                'first': now, 'last': now, 'n_seen': 0, 'rows': 0,
                                'best': None, 'best_r': None, 'at': None, 'auth': ''}
        d['last'], d['n_seen'] = now, d['n_seen'] + 1
        d['r'] = float(o['r'])
        if o.get('n'):
            d['n'] = str(o['n'])[:32]
        if kind == 'wifi':
            if o.get('f'):
                d['f'] = int(o['f'])
            d['auth'] = auth_mode(o.get('x'))
        elif not d['auth']:
            d['auth'] = ble_auth(o.get('t'), (o.get('at') == 0))
        if not self.have_fix(now):
            self.nofix_n += 1
            return False
        return self._maybe_row(d, now)

    def _maybe_row(self, d, now):
        f, r = self.fix, float(d['r'])
        moved = d['at'] is None or metres(d['at'][0], d['at'][1], f['lat'], f['lon']) >= STEP_M
        better = d['best_r'] is None or r >= d['best_r'] + BETTER_DB
        if not (moved or better):
            return False
        if not self.log.write(row(d, f, seen=now)):
            return False
        d['rows'] += 1
        d['at'] = (f['lat'], f['lon'])
        if d['best_r'] is None or r > d['best_r']:
            d['best_r'], d['best'] = r, (round(f['lat'], 6), round(f['lon'], 6))
        return True

    # ---- the screen
    def counts(self):
        """How many of each kind, and how the Wi-Fi networks are secured."""
        c = {'wifi': 0, 'ble': 0, 'open': 0, 'wep': 0, 'wpa': 0, 'wpa3': 0, 'placed': 0, 'named': 0}
        for d in self.devs.values():
            c[d['k']] += 1
            if d['best'] is not None:
                c['placed'] += 1
            if d['k'] != 'wifi':
                continue
            if d['n']:
                c['named'] += 1
            s = d['auth'] or ''
            if 'WPA3' in s:
                c['wpa3'] += 1
            elif 'WPA' in s:
                c['wpa'] += 1
            elif 'WEP' in s:
                c['wep'] += 1
            else:
                c['open'] += 1
        return c

    def security(self, d):
        """One word for a row and a map colour: open, wep, wpa, wpa3, or ble."""
        if d['k'] != 'wifi':
            return 'ble'
        s = d['auth'] or ''
        return 'wpa3' if 'WPA3' in s else 'wpa' if 'WPA' in s else 'wep' if 'WEP' in s else 'open'

    def devices(self, limit=200, now=None):
        """The list for the screen: placed devices first, strongest first, with no full address."""
        now = now or time.time()
        out = []
        for d in self.devs.values():
            out.append({'id': d['a'][-5:].replace(':', ''), 'p': d['a'][:8],
                        'k': d['k'], 'n': d['n'], 'sec': self.security(d),
                        'ch': channel_of(d['f']) if d['k'] == 'wifi' else None,
                        'band': band_of(d['f']) if d['k'] == 'wifi' else '',
                        'r': round(d['r']), 'best_r': d['best_r'] and round(d['best_r']),
                        'lat': d['best'] and d['best'][0], 'lon': d['best'] and d['best'][1],
                        'rows': d['rows'], 'age': round(now - d['last'], 1)})
        out.sort(key=lambda e: (e['lat'] is None, -(e['best_r'] if e['best_r'] is not None else e['r'])))
        return out[:limit]

    def snapshot(self, now=None, limit=200):
        now = now or time.time()
        c = self.counts()
        return {'on': True, 'since': round(self.since), 'secs': round(now - self.since),
                'heard': self.heard_n, 'nofix': self.nofix_n, 'full': self.full,
                'counts': c, 'devs': self.devices(limit, now),
                'track': [list(p) for p in self.track], 'fix': self.fix if self.have_fix(now) else None,
                'rows': self.log.rows, 'file': os.path.basename(self.log.path),
                'bytes': self.log.size() if self.log.rows else 0, 'err': self.log.err}

    def words(self):
        """One line for the screen or a report."""
        c = self.counts()
        s = '%d networks and %d Bluetooth devices' % (c['wifi'], c['ble'])
        if c['wifi']:
            s += ' (%d open, %d WEP, %d WPA/WPA2, %d WPA3)' % (c['open'], c['wep'], c['wpa'], c['wpa3'])
        s += ', %d placed' % c['placed']
        if self.log.rows:
            s += ', %d rows in %s' % (self.log.rows, os.path.basename(self.log.path))
        elif self.nofix_n:
            s += ', nothing written down yet: no GPS fix'
        return s

    def close(self):
        self.log.close()
