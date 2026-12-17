# SPDX-License-Identifier: GPL-3.0-or-later
"""radio_hub: Spectral's page server and helpers.   (v2 16 Nov 2026)

Imported by digi-radio for `digi-radio _serve`, which runs as the desktop user. The page and everything
it asks for stay on this kit: the server listens on 127.0.0.1 only, answers only to Host 127.0.0.1:8090,
and takes commands (POST /api/do) only with the token it put into its own page, so another web page
cannot drive it.

  GET  /                the page (index.html, with this run's token)
  GET  /api/state       what the radio is doing, the current view's data, the kit's status bar;
                        ?radar=1 also runs and returns the AirTag radar (presence listener)
  GET  /api/meta        listening bands, P25 sites and the launchers of the other tools
  GET  /api/spectrum    the Listen screen's waterfall: the receiver's newest spectrum row
                        (?since=N: 204 while it is still row N)
  GET  /api/net/case    the Network screen: the devices and other networks found on one link (?iface=, ?rev=)
  GET  /api/net/dev     one device's profile (?iface=, ?ip=)
  GET  /api/net/report  the draft report of that link's case, as a piece of a page
  GET  /api/sniff       the Wi-Fi screen's sniffer: networks and clients, or the packet capture's counts (?t=: 204
                        while unchanged). The sniffers are lab only; they run as root (digi-sniff) and only listen.
  POST /api/do          {"a": action, ...}: start or stop tools, tune, the P25 hold and skip,
                        the mesh switch, Wi-Fi monitor mode, the AIO power switches, other windows,
                        and the Network screen's scans (netscan.py does them, and keeps the rules)
Nothing heard is written to disk. The P25 view never shows radio unit IDs.
"""
import glob
import collections
import email.utils
import hashlib
import http.server
import ipaddress
import json
import math
import os
import queue
import re
import secrets
import shlex
import shutil
import socket
import statistics
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import deque

if os.path.dirname(os.path.realpath(__file__)) not in sys.path:     # loaded by its path (a test): its folder too
    sys.path.append(os.path.dirname(os.path.realpath(__file__)))
import digiconf  # noqa: E402  (where this install is, and whose desktop it serves)

try:                                     # the Network screen's scanner, its profiles and the draft report
    import netscan
    import netreport
except Exception:                        # the radio works without them
    netscan = netreport = None
try:                                     # the Remotes screen: which encoder a remote uses, and whether its code is fixed
    import subghz
except Exception:
    subghz = None
try:                                     # the Files screen: the operator's own recordings, captures and notes
    import digifiles
except Exception:
    digifiles = None
try:                                     # the transmit engine: inert until a transmit-capable radio is fitted
    import txlib
except Exception:
    txlib = None
try:                                     # the Rec tab: where the signal is in a recording, and a trimmed copy
    import iqtrim
except Exception:
    iqtrim = None
try:                                     # Morse read off the receiver's own sound
    import cwrx
except Exception:
    cwrx = None
try:                                     # weather and emergency alerts (SAME) read off the receiver's sound
    import samerx
except Exception:
    samerx = None
try:                                     # FT8, FT4 and WSPR off that same sound, decoded by jt9 and wsprd
    import hfdata
except Exception:
    hfdata = None
try:                                     # HD Radio (NRSC-5) off an FM station, decoded by nrsc5
    import hdradio
    import datvrx
except Exception:
    hdradio = None
    datvrx = None
try:                                     # maritime DSC on VHF channel 70, off the receiver's sound
    import dscrx
except Exception:
    dscrx = None
try:                                     # transmit frames for named devices, built from published protocols
    import brands as brandlib
except Exception:
    brandlib = None
try:                                     # fixed-code families: a frame by its named fields (job 398)
    import families as famlib
except Exception:
    famlib = None
try:                                     # OOK Brute: go through every value of one field (job 425)
    import ookbrute
except Exception:
    ookbrute = None
try:                                     # RDS transmit: a made-up FM station carrying RDS (job 426)
    import rdstx
    import rdslib                         # for the PTY list on the RDS screen (rdstx also uses it)
except Exception:
    rdstx = None
    rdslib = None
try:                                     # Ham radio: the streaming transmit key and the kit's microphone (job 427)
    import txstream
    import hammic
except Exception:
    txstream = None
    hammic = None
try:                                     # read a raw recording back as a remote (job 399)
    import iqread
except Exception:
    iqread = None
try:                                     # the transmit modes that are a frame on an engine (job 400)
    import txmodes
except Exception:
    txmodes = None
try:                                     # Security+ 1.0 garage-door openers (job 401)
    import secplus as secpluslib
except Exception:
    secpluslib = None
try:                                     # selective call, DTMF and coaster pagers (job 402)
    import signalling as siglib
except Exception:
    siglib = None
try:                                     # the kit as a KISS TNC for another program (job 403)
    import kisstnc
except Exception:
    kisstnc = None
try:                                     # 406 MHz distress beacons, read out of a recording (job 407)
    import epirb
except Exception:
    epirb = None
try:                                     # MDC-1200: call a two-way radio by number, and read its ID (job 408)
    import mdc as mdclib
except Exception:
    mdclib = None
try:                                     # TETRA downlink, read out of a recording (job 409)
    import tetra as tetralib
except Exception:
    tetralib = None
try:                                     # KeeLoq remotes: read a capture's fields, build a frame (job 413)
    import keeloq as keeloqlib
except Exception:
    keeloqlib = None
try:                                     # the wardrive survey: what was heard, and where (job 414)
    import wardrive as wdlib
except Exception:
    wdlib = None
try:                                     # trackers: with their owner or separated, and the beep (job 415)
    import fmtag as fmlib
except Exception:
    fmlib = None
try:                                     # is a tracker following you: how long, where, how sure (job 416)
    import tagwatch as twlib
except Exception:
    twlib = None
try:                                     # particular devices from a registered service UUID or address block
    import devsigs as dslib
except Exception:
    dslib = None
try:                                     # the bearing from a VOR beacon, off the receiver's AM sound
    import vorrx
except Exception:
    vorrx = None
try:                                     # decode a frame we would transmit, with rtl_433, before sending it
    import txcheck
except Exception:
    txcheck = None
try:                                     # the kit proving its own radio tools still work, on the kit
    import selfcheck as selfcheckmod
except Exception:
    selfcheckmod = None
try:                                     # the radar's movement layer (the kit's own Wi-Fi and Bluetooth, listen only)
    import motion as motionmod
except Exception:
    motionmod = None
try:                                     # the radar's device details (what each device sends, in words)
    import radardetail
except Exception:
    radardetail = None
try:                                     # the radar's Flock option: signs of Flock Safety cameras (listen only)
    import flocksig
except Exception:
    flocksig = None
try:                                     # the Police screen's lists: P25 sites and analog channels near the kit
    import psnear
except Exception:
    psnear = None
try:                                     # the receiver's favorites, groups and settings (Listen)
    import rxlib
except Exception:
    rxlib = None
try:                                     # weather satellites: orbit data and passes (the Satellites screen)
    import satlib
except Exception:
    satlib = None
try:                                     # the Wi-Fi audit (transmit) runner: ungated hand-use since job 334
    import wifiaudit
except Exception:
    wifiaudit = None

APPDIR = digiconf.PREFIX + '/share/digitalis-wireless/applications'   # launchers of the tools outside this app
PRESENCE = digiconf.sbin('digi-presence-listen')
PHONE_PAIR = os.path.join(os.environ.get('DIGI_PHONE_RUN', '/run/digitalis-phone'), 'pair.json')   # digi-phone-web's code
PHONE_REMOTE = os.path.join(os.environ.get('DIGI_PHONE_RUN', '/run/digitalis-phone'), 'remote.json')  # the Web Access window
PHONE_SERVING = os.path.join(os.environ.get('DIGI_PHONE_RUN', '/run/digitalis-phone'), 'serving.json')  # where it answers (job 367)
PHONE_ADAPTERS = os.path.join(os.environ.get('DIGI_PHONE_STATE', '/var/lib/digitalis-phone'), 'adapters.json')  # the two chosen adapters (digi-phone-web reads it)
PHONE_REMOTE_SECS = (0, 900, 3600, 14400, 28800)   # the durations the button offers: off, 15 min, 1 h, 4 h, 8 h
CSI_TOOL = digiconf.sbin('digi-csi')                # Wi-Fi sensing for the radar (csisense.py)
FLOCK_TOOL = digiconf.sbin('digi-flock')            # the radar's Flock probe watch (flockwatch.py), listen only
MESHCORE_APP = ['/opt/digitalis/meshcore/venv/bin/python', '-m', 'meshcore_console.main']
AIOV2_CTL = shutil.which('aiov2_ctl') or '/usr/local/bin/aiov2_ctl'   # HackerGadgets' board control (its own install)
# raspi-utils' pinctrl, which reads the board's power rails. Looked up the same way, and for the same reason: it
# installs into /usr/local/bin, so a server started without that on its PATH finds nothing - and the only sign is
# every rail reading "unknown", with no error anywhere. (Which is exactly what happened, 15 Dec 2026.)
PINCTRL = shutil.which('pinctrl') or '/usr/local/bin/pinctrl'


def on_wayland():
    """A Wayland desktop (labwc on Rex's Debian images): the radio window is moved with wlrctl and sent keys with
    wtype, since xdotool reaches only X11 windows."""
    way = os.environ.get('WAYLAND_DISPLAY') or ''
    return bool(way) and os.path.exists(os.path.join(os.environ.get('XDG_RUNTIME_DIR') or '', way)) and bool(shutil.which('wlrctl'))


def terminal(*cmd):
    """A terminal window running cmd: Kali's qterminal, else the desktop's own (x-terminal-emulator on Debian)."""
    term = next((t for t in ('qterminal', 'x-terminal-emulator', 'lxterminal', 'xfce4-terminal', 'xterm') if shutil.which(t)),
                'x-terminal-emulator')
    return [term, '-e'] + list(cmd)
# Map tiles (Aircraft/Ships/APRS): the kit fetches them with a proper User-Agent, caches them on disk and serves
# /tiles/{z}/{x}/{y}.png itself. A browser cannot set a User-Agent, so loading tiles straight from OpenStreetMap
# tripped its usage-policy block ("403 Access blocked"); going through the kit identifies the app and caches. The
# OpenStreetMap tile policy (operations.osmfoundation.org/policies/tiles) also asks that a tile be kept at least 7 days
# and then asked about again with a conditional request, and it does not allow bulk downloads or offline use: the kit
# fetches only tiles a map is showing. For more than light use, point DIGI_TILE_UPSTREAM at a tile server of your own
# or one that allows it. Upstream and cache are overridable (tests use both).
TILE_UPSTREAM = os.environ.get('DIGI_TILE_UPSTREAM', 'https://tile.openstreetmap.org/{z}/{x}/{y}.png')
TILE_CACHE = os.environ.get('DIGI_TILE_CACHE', os.path.expanduser('~/.cache/digi-radio/tiles'))
# A User-Agent that names the app (OpenStreetMap blocks the default ones of HTTP libraries). A contact address is
# optional under its policy: set DIGI_TILE_UA to add one, e.g. 'Spectral/1.0 (+mailto:you@example.org)'.
TILE_UA = os.environ.get('DIGI_TILE_UA', 'Spectral/1.0 (uConsole radio app)')
TILE_KEEP_SECS = 7 * 86400                             # a cached tile is used as is for a week, then asked about again
TILE_SEM = threading.Semaphore(2)                      # be polite to the upstream: at most two fetches at once
TILE_BLANK = bytes.fromhex('89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c489'
                           '0000000d4944415478da63606060600000000500017aa857500000000049454e44ae426082')
# Receiver audio to a browser (Web Access): the receiver already streams its sound as UDP (48 kHz, 16-bit mono) when asked.
# While a browser is listening, the kit points that UDP stream at localhost and ffmpeg turns it into a low-bitrate MP3 the
# browser plays with a plain <audio> element. One ffmpeg, fanned out to the listeners; it stops when the last one leaves.
AUDIO_PORT = int(os.environ.get('DIGI_AUDIO_PORT', '38090'))   # the receiver's UDP sound stream, localhost only
AUDIO_BITRATE = os.environ.get('DIGI_AUDIO_BITRATE', '64k')    # MP3: ~64 kbit/s, comfortable over the Bluetooth link
AUDIO_FFMPEG = os.environ.get('DIGI_AUDIO_FFMPEG', 'ffmpeg')
RAILS = {'GPS': 27, 'LORA': 16, 'SDR': 7, 'USB': 23}
LCMDS = {'band', 'step', 'index', 'scan', 'sql', 'vol', 'gain', 'lock', 'unlock_all', 'tune', 'nudge', 'snap',
         'next', 'go', 'set', 'adj', 'rec', 'remote', 'stream', 'devs'}
RX_KEYS = {'mode', 'bw', 'sql', 'vol', 'gain', 'agc', 'deemph', 'stereo', 'tone', 'pitch', 'step', 'zoom', 'rate', 'ppm',
           'bias', 'dcblock', 'fft', 'fps', 'avg', 'hang', 'wfmin', 'wfmax', 'recskip', 'dev', 'amp', 'rds', 'engine'}
RECDIR = os.path.join(os.path.expanduser('~'), 'Recordings', 'Radio')     # the receiver's recordings (this kit only)
REC_NAME = re.compile(r'[0-9A-Za-z_.-]{5,120}\.wav')
FAV_OPS = {'add', 'rename', 'delete', 'move', 'move_to', 'set', 'group_new', 'group_rename', 'group_delete', 'group_move',
           'range_new'}
MAX_CALLS = 40
MAX_GROUPS = 60                              # talkgroups kept in the clear-or-encrypted tally (P25 and DMR)
AMB_NOTE = {}                            # AM channel labels (none: nothing tied to one place; the scan finds stations)
RANGE_TOOL = digiconf.helper('digi-range')             # not part of Spectral
VAULT_TOOL = digiconf.helper('digi-jobvault')          # not part of Spectral
SNIFF_TOOL = digiconf.sbin('digi-sniff')
MONITOR_TOOL = digiconf.helper('digi-monitor')         # not part of Spectral
WA_TOOL = digiconf.sbin('digi-wifi-audit')     # the Wi-Fi audit (transmit) runner: a time cap and a log, no scope gate
TS_TOOL = digiconf.helper('digi-tailscale')            # Settings > Web Access: Tailscale on/off; not part of Spectral
AW_TOOL = digiconf.helper('digi-artex-window')         # Settings: ARTEX's window; not part of Spectral
DRIVE_TOOL = digiconf.helper('digi-spectral-drive', 'bin')   # the drive window; not part of Spectral
VAULT_DIR = os.path.join(digiconf.user_home(), 'job')  # the job vault, mounted by digi-jobvault while it is open
WA_MEMORY = '/run/digi-wifi-audit'     # the Wi-Fi audit runner's own folder, in memory: captures made with the vault shut


def job_vault_open():
    return os.path.ismount(VAULT_DIR) and os.access(VAULT_DIR, os.W_OK)    # as netscan.vault_state


def capture_dir(vault_open):
    """Where a Wi-Fi audit run writes its captures, and the words for it. While the job vault is open: its sniff
    folder, made here when the vault never held a capture (11 Dec 2026: a run on a freshly opened vault fell back to
    memory and filled /run). Otherwise memory, gone at power off unless Save capture puts one in the vault; the runner
    stops a run before memory runs short."""
    if vault_open:
        d = os.path.join(VAULT_DIR, 'sniff')
        try:
            os.makedirs(d, mode=0o700, exist_ok=True)
            if os.path.isdir(d) and not os.path.islink(d):
                return d, 'captures go to the job vault'
        except OSError:
            pass
        return WA_MEMORY, "captures stay in memory: the job vault's sniff folder could not be made"
    return WA_MEMORY, 'captures stay in memory until you Save capture'


AI_DRIVE = '/run/digitalis/ai-drive'       # digi-spectral-drive: Claude is operating Spectral while its owner watches
AI_BLOCK = frozenset((
    'tx_send', 'brute_go', 'ham_ptt', 'ham_cw', 'wa_run', 'kiss_push', 'tag_ring_all', 'tag_sound',   # transmit
    'files_shred', 'rec_del', 'sat_del', 'rm_forget',                                              # delete
    'vault_open', 'vault_close', 'net_scan',                                                       # vault, scans
    'tailscale', 'artex_window', 'phone_remote', 'phone_adapters'))                                # security settings


def ai_drive():
    """When Claude's drive window ends (epoch seconds), or 0 when none is on."""
    try:
        u = float(json.load(open(AI_DRIVE)).get('until', 0))
        return u if u > time.time() else 0
    except (OSError, ValueError, TypeError, AttributeError):
        return 0


class WifiAudit:
    """What the Wi-Fi Audit screen shows: the run under way, if any. These are stock Kali transmit tools, ungated for
    hand-use on the kit (the operator picks a target from the scan); transmitting goes through the root runner, which
    keeps the time cap and the on-kit log. Only the action and seconds-left go into the state (no BSSID/ESSID)."""

    def brief(self):
        if wifiaudit is None or not os.path.exists(WA_TOOL):
            return {'installed': False}
        try:
            d = wifiaudit.detail() if hasattr(wifiaudit, 'detail') else {'state': 'idle'}
        except Exception:
            d = {'state': 'idle'}
        out = {'installed': True, 'run': None, 'last': None}
        if d.get('state') == 'running':
            out['run'] = {'action': d.get('action'), 'left': d.get('left', 0),
                          'secs': d.get('secs'), 'note': d.get('note')}
        elif d.get('state') in ('done', 'stopped', 'ended') and d.get('ended'):
            out['last'] = {'action': d.get('action'), 'rc': d.get('rc'),
                           'result': d.get('result'), 'ended': d.get('ended')}
        return out
SNIFF_RUN = os.environ.get('DIGI_SNIFF_RUN') or '/run/digi-sniff'
KISMET_URL = 'http://127.0.0.1:2501/'


# ---------------------------------------------------------------- the listening bands

def make_bands(CB, CB_NOTE, FRS, NOAA, MURS):
    """Bands for the app's own receiver: key -> label, mode, squelch, gain, default channel, [[MHz, label]]."""
    marine = [(156.800, 'CH 16 distress and calling'), (156.450, 'CH 9 boater calling'),
              (156.650, 'CH 13 bridge to bridge'), (157.100, 'CH 22A Coast Guard'), (156.300, 'CH 6 safety'),
              (156.550, 'CH 11 port operations'), (156.600, 'CH 12 port operations'),
              (156.700, 'CH 14 port operations'), (156.425, 'CH 68'), (156.475, 'CH 69'), (156.575, 'CH 71'),
              (156.625, 'CH 72'), (156.925, 'CH 78A')]
    air = [(round(118.0 + 0.025 * k, 3), '') for k in range(761)]
    air[140] = (121.5, 'Guard (emergency)')
    gmrs = set(range(1, 8)) | set(range(15, 23))
    b = {
        # 0.05 MHz per step (stephenbuildsstuff, 16 Nov: 0.2 was too broad); US stations sit on the odd tenths, every fourth step
        'fm': ('FM broadcast', 'wfm', 0, 40, 0, [(round(87.9 + 0.05 * k, 2), '') for k in range(401)],
               {'scan_every': 4}),                  # the scan stops only on the stations' 200 kHz raster
        # AM broadcast through the SDR's own low-band input (direct sampling, Q); 530 to 1700 kHz in 10 kHz steps.
        # The short whip hears little here: a long wire on the SDR socket helps (job 266: a strong station ~6 dB up).
        'amb': ('AM broadcast', 'am', 0, 0, 0, [(round(0.53 + 0.01 * k, 2), AMB_NOTE.get(530 + 10 * k, ''))
                                                 for k in range(118)], {'direct': 2, 'scan_min': 10.0}),
        # NOAA weather opens on 162.550 MHz, the most common NOAA weather frequency in the US (not a local choice)
        'noaa': ('NOAA weather', 'nfm', 10, 40, 6, [(f, 'WX%d' % (k + 1)) for k, f in enumerate(NOAA)]),
        'air': ('Aviation', 'am', 10, 40, 140, air),
        'marine': ('Marine VHF', 'nfm', 10, 40, 0, marine),
        'cb': ('CB', 'am', 10, 40, 18, [(CB[c], 'CH %d%s' % (c, ' ' + CB_NOTE[c] if c in CB_NOTE else ''))
                                        for c in sorted(CB)]),
        'frs': ('FRS / GMRS', 'nfm', 12, 30, 0, [(FRS[c], 'CH %d %s' % (c, 'FRS/GMRS' if c in gmrs else 'FRS'))
                                                 for c in sorted(FRS)]),
        'murs': ('MURS', 'nfm', 10, 40, 0, [(MURS[c], 'MURS %d' % c) for c in sorted(MURS)]),
    }
    return {k: dict({'label': v[0], 'mode': v[1], 'sql': v[2], 'gain': v[3], 'def': v[4],
                     'ch': [[f, l] for f, l in v[5]]}, **(v[6] if len(v) > 6 else {})) for k, v in b.items()}


# ---------------------------------------------------------------- small helpers

def run(cmd, timeout=6):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError):
        return None


def out_of(cmd, timeout=6):
    r = run(cmd, timeout)
    return r.stdout if r is not None else ''


def spawn(cmd, env, log=None):
    f = open(log, 'w') if log else subprocess.DEVNULL
    try:
        return subprocess.Popen(cmd, env=env, stdout=f, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                start_new_session=True, cwd=env.get('HOME', '/'))
    finally:
        if log:
            f.close()


def read(path):
    try:
        with open(path) as f:
            return f.read().strip()
    except OSError:
        return None


def metres(kind, rssi):
    """A rough distance from signal strength (as the presence display does). Walls change it a lot."""
    ref, n = (-38.0, 2.7) if kind == 'wifi' else (-59.0, 2.2)
    return max(0.3, min(60.0, 10 ** ((ref - rssi) / (10 * n))))


def launchers():
    out = []
    for p in sorted(glob.glob(os.path.join(APPDIR, '*.desktop'))):
        e = {}
        try:
            for line in open(p, encoding='utf-8'):
                if '=' in line and not line.startswith('#'):
                    k, v = line.rstrip('\n').split('=', 1)
                    e.setdefault(k, v)
        except OSError:
            continue
        out.append({'id': os.path.basename(p)[:-8], 'name': e.get('Name', ''), 'comment': e.get('Comment', ''),
                    'exec': e.get('Exec', ''), 'terminal': e.get('Terminal', 'false') == 'true',
                    'cats': [c for c in e.get('Categories', '').split(';') if c]})
    return out


# ---------------------------------------------------------------- the mesh engines (the Mesh page)
MESHD_PY = {'mc': os.environ.get('DIGI_MESH_PY_MC') or '/opt/digitalis/meshcore/venv/bin/python',
            'mt': os.environ.get('DIGI_MESH_PY_MT') or next((p for p in ('/opt/digitalis/meshtastic-cli/bin/python3',)
                                                              if os.path.exists(p)), '/usr/bin/python3')}
# (Meshtastic: the kit's own venv, else the system Python with Debian's python3-meshtastic)
MESH_WHICH = {'mc': 'meshcore', 'mt': 'meshtastic'}
# what the page may ask an engine to do, and the fields it may pass (the engines check the values)
MESH_OPS = {
    'mc': {'send': ('thread', 'text'), 'read': ('thread',), 'dm': ('node',), 'connect': (), 'disconnect': (), 'advert': ('route',),
           'discover': (), 'chan_add': ('name', 'secret'), 'chan_remove': ('thread',), 'chan_scope': ('thread', 'scope'),
           'fav': ('node', 'on'), 'telem': ('node',), 'login': ('node', 'how', 'password', 'save'), 'logout': ('node',),
           'cmd': ('node', 'command'), 'forget_pw': ('node',), 'set': ('key', 'value')},
    'mt': {'send': ('thread', 'text', 'reply', 'emoji'), 'read': ('thread',), 'dm': ('node',), 'forget': ('thread',),
           'fav': ('node', 'on'), 'ignore': ('node', 'on'), 'remove': ('node',), 'trace': ('node',), 'telem': ('node',),
           'pos': ('node',), 'hello': ('node',), 'chan_add': ('name', 'psk'), 'chan_set': ('index', 'key', 'value'),
           'chan_del': ('index',), 'chan_import': ('url', 'add_only'), 'set': ('key', 'value'), 'reboot': (), 'reset_nodes': (),
           'connect': ()},
}


class MeshHub:
    """The two mesh engines: started with the radio app and kept running (they hold the history and, for the mesh
    on the air, the radio); asked for their state every 2 seconds for the status bar."""

    def __init__(self, rt, env, share):
        self.rt, self.share, self.env = rt, share, dict(env)
        self.procs, self.starts, self.briefs = {}, {'mc': deque(maxlen=5), 'mt': deque(maxlen=5)}, {'mc': None, 'mt': None}
        threading.Thread(target=self.loop, daemon=True).start()

    def sock(self, m):
        return os.path.join(self.rt, 'mesh-%s.sock' % m)

    def loop(self):
        while True:
            for m in ('mc', 'mt'):
                try:
                    self.keep(m)
                    self.briefs[m] = self.req(m, {'op': 'brief'}, 4)
                except Exception:
                    self.briefs[m] = None
            time.sleep(2)

    def keep(self, m):
        p = self.procs.get(m)
        if p is not None and p.poll() is None:
            if not os.path.exists(self.sock(m)) and time.time() - (self.starts[m][-1] if self.starts[m] else 0) > 20:
                p.terminate()                        # running without its socket: start it again
            return
        if not os.path.exists(MESHD_PY[m]) or not os.path.exists(os.path.join(self.share, 'meshd.py')):
            return
        if p is None and os.path.exists(self.sock(m)):
            try:
                if self.req(m, {'op': 'brief'}, 3).get('ok'):
                    return                           # one started by an earlier page server is still running
            except (OSError, ValueError):
                pass
        now = time.time()
        freed = p is not None and p.returncode == 3      # it ended on purpose, to give the radio back: start it again
        if not freed and len([t for t in self.starts[m] if now - t < 300]) >= 5:
            return                                   # it keeps stopping: wait (its error log is mesh-mc.err / mesh-mt.err)
        if not freed:
            self.starts[m].append(now)
        with open(os.path.join(self.rt, 'mesh-%s.err' % m), 'a') as log:
            self.procs[m] = subprocess.Popen([MESHD_PY[m], os.path.join(self.share, 'meshd.py'), MESH_WHICH[m]], env=self.env,
                                             stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True)

    def req(self, m, obj, timeout=10):
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        s.settimeout(timeout)
        try:
            s.connect(self.sock(m))
            s.sendall((json.dumps(obj) + '\n').encode('utf-8'))
            buf = b''
            while not buf.endswith(b'\n'):
                d = s.recv(262144)
                if not d:
                    break
                buf += d
                if len(buf) > 16 * 2 ** 20:
                    raise ValueError('answer too big')
            return json.loads(buf.decode('utf-8'))
        finally:
            s.close()

    def ask(self, m, obj, timeout=10):
        try:
            return self.req(m, obj, timeout)
        except (OSError, ValueError) as exc:
            return {'ok': False, 'err': 'the %s engine does not answer (%s)' % ({'mc': 'MeshCore', 'mt': 'Meshtastic'}[m], exc.__class__.__name__)}

    def which(self, kit_mesh):
        """Which mesh has the LoRa radio: MeshCore when its engine (or the old MeshCore window) holds it."""
        if os.path.exists(os.path.join(self.rt, 'mesh-mc.onair')) or kit_mesh == 'meshcore':
            return 'meshcore'
        b = self.briefs.get('mt')
        if kit_mesh == 'meshtastic' or (b and b.get('on')):
            return 'meshtastic'
        return 'off'

    def brief(self):
        return {m: self.briefs[m] for m in ('mc', 'mt')}


# ---------------------------------------------------------------- weather satellites (the Satellites screen)
SAT_DIR = os.path.expanduser('~/Pictures/Satellites')         # SatDump's recordings and pictures (this kit only)
SAT_CFG = os.path.expanduser('~/.config/digi-radio/satellites.json')
SAT_IMG = re.compile(r'[0-9A-Za-z_.+-]{1,80}(/[0-9A-Za-z_. ()+-]{1,120}){1,3}\.(png|jpg|jpeg)')


class SatHub:
    """The next passes (worked out again every few minutes and when the orbit data or the place changes), the
    recording of a pass (Auto, or one picked), and the folders of pictures."""

    def __init__(self, rt, radio_fn, idle_fn, pos_fn):
        self.rt, self.radio, self.idle, self.pos = rt, radio_fn, idle_fn, pos_fn
        self.lock = threading.Lock()
        self.cfg = {'auto': False, 'min_el': 25}
        self.can_record = os.path.exists(os.path.join(digiconf.SHARE, 'sat-record'))   # a working SatDump decoder is in place
        try:
            j = json.load(open(SAT_CFG))
            self.cfg['auto'] = bool(j.get('auto'))
            if int(j.get('min_el', 25)) in (10, 15, 20, 25, 30, 40, 50):
                self.cfg['min_el'] = int(j['min_el'])
        except (OSError, ValueError, TypeError):
            pass
        self.passes, self.tle, self.computed, self.where = [], {'state': 'not read yet'}, 0.0, None
        self.marks = {}                          # pass id: 'picked', 'recording', 'recorded', 'skipped: ...'
        self.cur = None                          # the pass being recorded
        self.fetch_at = 0.0
        if satlib is not None:
            threading.Thread(target=self.loop, daemon=True).start()

    def save(self):
        try:
            os.makedirs(os.path.dirname(SAT_CFG), exist_ok=True)
            with open(SAT_CFG + '.tmp', 'w') as f:
                json.dump(self.cfg, f)
            os.replace(SAT_CFG + '.tmp', SAT_CFG)
        except OSError:
            pass

    def refresh(self):
        now = time.time()
        test = os.environ.get('DIGI_SAT_TLE')            # tests: made-up orbits, nothing fetched
        if test:
            path, age, how = test, 0.0, 'test orbits'
        elif now - self.fetch_at > 1800 or self.tle.get('path') is None:
            self.fetch_at = now
            path, age, how = satlib.fetch_tle()
        else:
            path, age, how = self.tle.get('path'), self.tle.get('age'), self.tle.get('state')
        pos = self.pos()
        if path is None:
            with self.lock:
                self.tle = {'path': None, 'state': how}
            return
        if pos is None:                                   # no GPS fix yet, ever: no pass times (no fixed place)
            with self.lock:
                self.passes, self.where = [], None
                self.tle = {'path': path, 'age': age, 'state': how, 'sats': {}, 'src': 'none'}
            return
        lat, lon, src, _ = pos
        where = (round(lat, 1), round(lon, 1))
        tles = satlib.read_tle(path)
        ages = {n: round(satlib.tle_epoch_age(t[1]), 1) for n, t in tles.items()}
        if now - self.computed > 300 or where != self.where or how == 'fetched':
            ps = satlib.passes(tles, lat, lon, start=now - 1200, hours=36, min_el=10)
            fake = os.environ.get('DIGI_SAT_TEST_PASS')  # tests: a made-up pass "secs from now, length, elevation"
            if fake and satlib.SATS:
                a, ln, el = [float(x) for x in fake.split(',')]
                base = self.passes[0]['aos'] if self.passes and self.passes[0].get('test') else round(now + a)
                name, _, _, freq, pipe, note = satlib.SATS[0]
                ps.append({'sat': name, 'aos': base, 'tca': base + ln / 2, 'los': base + ln, 'max_el': el, 'az_aos': 0,
                           'az_los': 180, 'secs': ln, 'dir': 'north to south', 'day': True, 'freq': freq, 'pipeline': pipe,
                           'note': note, 'id': 'test-%d' % base, 'test': True})
                ps.sort(key=lambda p: (not p.get('test'), p['aos']))
            with self.lock:
                self.passes, self.computed, self.where = ps, now, where
        with self.lock:
            self.tle = {'path': path, 'age': age, 'state': how, 'sats': ages, 'src': src}

    def loop(self):
        while True:
            try:
                self.refresh()
                self.schedule()
            except Exception as exc:              # the page must keep working if the orbit maths does not
                with self.lock:
                    self.tle = dict(self.tle, err=str(exc)[:120])
            time.sleep(5)

    def finished(self):
        """Clear the recording when SatDump is done (or the pass is long over); True while one is under way."""
        now = time.time()
        with self.lock:
            cur = self.cur
        if cur and (now > cur['los'] + 120 or (now > cur['started'] + 8 and self.idle())):
            with self.lock:
                if self.cur is cur:
                    if self.marks.get(cur['id']) == 'recording':
                        self.marks[cur['id']] = 'recorded' if now > cur['los'] - 30 else 'ended early'
                    self.cur = cur = None
        return cur is not None

    def schedule(self):
        if not self.can_record or self.finished():
            return
        now = time.time()
        with self.lock:
            due = [p for p in self.passes if -25 <= now - p['aos'] <= 45 and (p['id'] not in self.marks or
                                                                              self.marks.get(p['id']) == 'picked')]
        for p in due:
            want = self.marks.get(p['id']) == 'picked' or (self.cfg['auto'] and p['max_el'] >= self.cfg['min_el'])
            if not want:
                continue
            if not self.idle():
                with self.lock:
                    self.marks[p['id']] = 'skipped: the radio was in use'
                continue
            secs = int(min(1500, max(60, p['los'] - now + 30)))
            self.radio('sat', '%s|%d|%d|%s|%s' % (p['sat'], p['freq'], secs, p['pipeline'], p['id']))
            with self.lock:
                self.marks[p['id']] = 'recording'
                self.cur = dict(p, started=now, secs=secs, dir=p['id'])
            break

    def pick(self, pid, on=True):
        if not self.can_record:
            return False, 'recording needs a working SatDump decoder (pass times only on this kit for now)'
        with self.lock:
            if not any(p['id'] == pid for p in self.passes):
                return False, 'that pass is not in the list'
            if on:
                self.marks[pid] = 'picked'
                return True, 'this pass will be recorded if the radio is free then'
            if self.marks.get(pid) == 'picked':
                del self.marks[pid]
            return True, 'not recording that pass'

    def gallery(self, n=12):
        out = []
        try:
            names = sorted((x for x in os.listdir(SAT_DIR) if os.path.isdir(os.path.join(SAT_DIR, x))),
                           key=lambda x: os.path.getmtime(os.path.join(SAT_DIR, x)), reverse=True)[:n]
        except OSError:
            names = []
        for name in names:
            d = os.path.join(SAT_DIR, name)
            try:
                info = json.load(open(os.path.join(d, 'capture.json')))
            except (OSError, ValueError):
                info = {}
            imgs = []
            for root, dirs, files in os.walk(d):
                dirs[:] = sorted(dirs)[:20]
                for f in sorted(files):
                    if f.lower().endswith(('.png', '.jpg', '.jpeg')):
                        rel = os.path.relpath(os.path.join(root, f), SAT_DIR)
                        try:
                            imgs.append({'f': rel, 'kb': os.path.getsize(os.path.join(root, f)) // 1024})
                        except OSError:
                            pass
                if len(imgs) > 60:
                    break
            out.append({'dir': name, 'sat': info.get('sat'), 'start': info.get('start'), 'max_el': info.get('max_el'),
                        'imgs': imgs[:60]})
        return out

    def delete(self, name):
        if not re.fullmatch(r'[0-9A-Za-z_.+-]{1,80}', name or '') or name in ('.', '..'):
            return False, 'bad folder name'
        d = os.path.join(SAT_DIR, name)
        if self.cur and name == self.cur.get('dir'):
            self.finished()                       # SatDump may be done already
        if not os.path.isdir(d) or (self.cur and name == self.cur.get('dir')):
            return False, 'not there (or still being recorded)'
        __import__('shutil').rmtree(d, ignore_errors=True)
        return True, 'deleted %s' % name

    def image(self, rel):
        if not SAT_IMG.fullmatch(rel or '') or '..' in rel:
            return None
        p = os.path.realpath(os.path.join(SAT_DIR, rel))
        if not p.startswith(os.path.realpath(SAT_DIR) + os.sep) or not os.path.isfile(p) or os.path.getsize(p) > 40 * 2 ** 20:
            return None
        return p

    def brief(self):
        now = time.time()
        with self.lock:
            nxt = next((p for p in self.passes if p['los'] > now and (p['max_el'] >= self.cfg['min_el'] or
                                                                      self.marks.get(p['id']) == 'picked')), None)
            return {'auto': self.cfg['auto'], 'min_el': self.cfg['min_el'], 'can_record': self.can_record, 'rec': dict(self.cur) if self.cur else None,
                    'next': dict(nxt, mark=self.marks.get(nxt['id'])) if nxt else None, 'installed': satlib is not None}

    def snapshot(self):
        now = time.time()
        with self.lock:
            ps = [dict(p, mark=self.marks.get(p['id'])) for p in self.passes if p['los'] > now - 600][:16]
            tle = {k: v for k, v in self.tle.items() if k != 'path'}
        return dict(self.brief(), passes=ps, tle=tle, gallery=self.gallery(), satdump=bool(__import__('shutil').which('satdump')))


# ---------------------------------------------------------------- the kit's status bar

class Kit:
    """Battery, the AIO power switches, GPS, mesh and Wi-Fi, read every few seconds in the background."""

    def __init__(self):
        self.data = {'t': 0}
        threading.Thread(target=self.loop, daemon=True).start()

    def loop(self):
        while True:
            try:
                self.data = self.read()
            except Exception as exc:               # the status bar must never stop the server
                self.data = {'t': time.time(), 'err': str(exc)[:120]}
            time.sleep(4)

    def read(self):
        d = {'t': time.time()}
        bat = [p for p in glob.glob('/sys/class/power_supply/*') if read(p + '/type') == 'Battery']
        acs = [p for p in glob.glob('/sys/class/power_supply/*') if read(p + '/type') == 'Mains']
        cap = read(bat[0] + '/capacity') if bat else None
        d['bat'] = {'pct': int(cap) if cap and cap.isdigit() else None,
                    'status': read(bat[0] + '/status') if bat else None,
                    'ac': (read(acs[0] + '/online') == '1') if acs else None}
        # The SoC temperature. The CM4 throttles when it gets hot and a field kit in the sun does get hot, so
        # this is worth seeing next to the battery rather than only in a terminal.
        t = read('/sys/class/thermal/thermal_zone0/temp')
        try:
            d['temp_c'] = round(int(t) / 1000.0, 1) if t and t.strip().lstrip('-').isdigit() else None
        except (TypeError, ValueError):
            d['temp_c'] = None
        rails = {}
        for name, pin in RAILS.items():
            o = out_of([PINCTRL, 'get', str(pin)], 3)
            rails[name] = None if not o else ('| hi' in o or ' hi ' in o or o.rstrip().endswith(' hi'))
        d['rails'] = rails
        gps = None
        if rails.get('GPS'):
            gps = {'mode': 0, 'sats': None}
            for line in out_of(['gpspipe', '-w', '-n', '10'], 4).splitlines():
                try:
                    j = json.loads(line)
                except ValueError:
                    continue
                if j.get('class') == 'TPV':
                    gps['mode'] = j.get('mode', 0)
                    if j.get('lat') is not None:
                        # eph is gpsd's own horizontal error estimate in metres. The survey log has a published
                        # column for it (AccuracyMeters), and a position with no error estimate is worth less.
                        acc = j.get('eph')
                        if acc is None and j.get('epx') is not None and j.get('epy') is not None:
                            acc = math.hypot(j['epx'], j['epy'])
                        gps.update(lat=round(j['lat'], 5), lon=round(j['lon'], 5), alt=j.get('altHAE', j.get('alt')),
                                   speed=j.get('speed'), time=j.get('time'),
                                   acc=round(acc, 1) if isinstance(acc, (int, float)) else None)
                elif j.get('class') == 'SKY' and j.get('satellites') is not None:
                    gps['sats'] = sum(1 for s in j['satellites'] if s.get('used'))
                    gps['seen'] = len(j['satellites'])
        d['gps'] = gps
        meshcore = bool(out_of(['pgrep', '-f', 'meshcore_console']).strip())
        meshtastic = out_of(['systemctl', 'is-active', 'meshtasticd']).strip() == 'active'
        d['mesh'] = 'meshcore' if meshcore else 'meshtastic' if meshtastic else 'off'
        mon = os.path.exists('/sys/class/net/wlan0mon')
        conn = None
        if not mon:
            for line in out_of(['nmcli', '-t', '-f', 'GENERAL.CONNECTION', 'dev', 'show', 'wlan0'], 4).splitlines():
                if line.startswith('GENERAL.CONNECTION:'):
                    conn = line.split(':', 1)[1].strip() or None
        d['wifi'] = {'monitor': mon, 'conn': conn}
        # Two kit-only switches: their rows are left out where their helper is not installed ('have': False).
        d['tailscale'] = {'have': False}
        if os.path.exists(TS_TOOL):
            try:
                d['tailscale'] = dict(json.loads(out_of(['sudo', '-n', TS_TOOL, 'status'], 8) or '{}'), have=True)
            except Exception:
                d['tailscale'] = {'running': False, 'state': 'off', 'up': False, 'ip': '', 'loginurl': '', 'have': True}
        d['artex_window'] = {'have': False}
        if os.path.exists(AW_TOOL):
            try:
                d['artex_window'] = dict(json.loads(out_of(['sudo', '-n', AW_TOOL, 'status'], 8) or '{}'), have=True)
            except Exception:
                d['artex_window'] = {'open': False, 'until': '', 'detail': 'closed', 'have': True}
        return d


# ---------------------------------------------------------------- the AirTag radar (presence listener)

class CsiSense:
    """Wi-Fi sensing for the radar's movement layer: runs digi-csi (as root, sudo -n), which loads the sensing
    firmware, takes the Wi-Fi off its network and reports how the router's frames arrive. It stops, and gives the
    Wi-Fi back, when asked, when the radar stops, or when this program ends (its input closes)."""

    def __init__(self, env, motion):
        self.env, self.motion, self.proc = env, motion, None
        self.state, self.msg, self.rate, self.ch, self.since = 'off', '', 0.0, '', 0.0
        self.other, self.other_t = '', 0.0
        self.note = None                          # the page's message line (set by serve)
        self.rssi = []                            # the router's signal in the last reports (its dot on the scope)

    def running(self):
        return self.proc is not None and self.proc.poll() is None

    def start(self):
        if self.running():
            return False, 'still giving the Wi-Fi back: a moment' if self.state == 'stopping' else 'Wi-Fi sensing is on'
        if not os.path.exists(CSI_TOOL):
            return False, 'Wi-Fi sensing is not installed'
        self.state, self.msg, self.rate, self.ch, self.since = 'starting', 'starting', 0.0, '', time.time()
        self.rssi = []
        try:
            self.proc = subprocess.Popen(['sudo', '-n', CSI_TOOL, 'run'], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                         stderr=subprocess.DEVNULL, text=True, bufsize=1, env=self.env)
        except OSError as exc:
            self.state, self.msg = 'off', 'did not start: %s' % exc
            return False, self.msg
        threading.Thread(target=self.reader, args=(self.proc,), daemon=True).start()
        return True, 'Wi-Fi sensing: loading its firmware; the Wi-Fi leaves the network (about 20 s)'

    def stop(self):
        if not self.running() or self.state == 'stopping':
            return False
        self.state, self.msg = 'stopping', 'giving the Wi-Fi back'
        try:
            self.proc.stdin.write('stop\n')
            self.proc.stdin.close()
        except (OSError, ValueError):
            pass
        return True

    def reader(self, proc):
        for line in proc.stdout:
            try:
                o = json.loads(line)
            except ValueError:
                continue
            k = o.get('k')
            if k == 'csi':
                if self.motion is not None:
                    self.motion.csi_report(o.get('g'), o.get('c'), o.get('s'), o.get('t'))
                r = o.get('r')
                if isinstance(r, (int, float)) and -100 < r < 0:
                    self.rssi.append(r)
                    del self.rssi[:-60]
            elif k == 'rate':
                self.rate = o.get('n') or 0.0
            elif k in ('state', 'info'):
                if k == 'state' and o.get('s') in ('starting', 'on', 'stopping', 'off'):
                    if not (self.state == 'stopping' and o['s'] in ('starting', 'on')):
                        self.state = o['s']
                self.msg = str(o.get('n', ''))[:160]
                if o.get('ch'):
                    self.ch = str(o['ch'])[:12]
                if self.note and (k == 'info' or o.get('s') in ('on', 'off')):
                    self.note('Wi-Fi sensing: ' + self.msg)
        proc.wait()
        if self.proc is proc:
            self.state, self.rate = 'off', 0.0
            if proc.returncode not in (0, None) and self.msg in ('', 'starting'):
                self.msg = 'digi-csi did not run (is sudo allowed for it?)'
        if self.motion is not None:
            self.motion.csi_off()

    def other_links(self):
        """Links other than wlan0 with a way out (eth1: the phone's USB tether): they keep the kit online."""
        if time.time() - self.other_t > 10:
            devs = []
            for line in out_of(['ip', '-4', 'route', 'show', 'default'], 4).splitlines():
                p = line.split()
                if 'dev' in p and p.index('dev') + 1 < len(p) and p[p.index('dev') + 1] != 'wlan0':
                    devs.append(p[p.index('dev') + 1])
            self.other, self.other_t = ','.join(dict.fromkeys(devs)), time.time()
        return self.other

    def snapshot(self):
        router = None
        rs = list(self.rssi)
        if self.state == 'on' and len(rs) >= 5:     # the router Sensing listens to: its signal and a rough distance
            r = sorted(rs)[len(rs) // 2]
            router = {'r': round(r), 'm': round(metres('wifi', r), 1)}
        return {'state': self.state, 'msg': self.msg, 'rate': self.rate, 'ch': self.ch,
                'secs': round(time.time() - self.since) if self.state != 'off' else 0,
                'other': self.other_links(), 'installed': os.path.exists(CSI_TOOL), 'router': router}


def short_maker(n):
    """A maker's name for a list row: 'Apple, Inc.' -> 'Apple', 'Liteon Technology Corporation' -> 'Liteon'."""
    words, suffix = (n or '').split(' (')[0].replace(',', ' ').split(), getattr(radardetail, 'SUFFIX', ())
    while len(words) > 1 and words[-1].lower() in suffix:
        words.pop()
    out = ' '.join(words)
    return out if len(out) <= 20 else out[:21].rsplit(' ', 1)[0][:20]


def ago(sec):
    sec = int(max(0, sec))
    return '%d s' % sec if sec < 90 else '%d min' % (sec // 60) if sec < 5400 else '%d h %d min' % (sec // 3600, sec % 3600 // 60)


def flock_rows(s, why):
    """A Flock match in a device's details: its level and score, and each sign that counted."""
    rows = [['Level', '%s (%d of 100)' % (flocksig.level(s).upper(), s)]]
    rows += [['Sign (+%d)' % p, w] for w, p in why]
    rows.append(['Note', 'a hint, not proof: Flock cameras use common radio parts, and some signs also fit other devices'])
    return rows


class FlockWatch:
    """The radar's Flock probe watch: runs digi-flock (as root, sudo -n), which puts the Wi-Fi into monitor mode (it
    leaves its network) and passes on only what matches a Flock signature; every other frame is dropped there, as it
    arrives. Matches are kept here, in memory, while they are heard (2 minutes after the last one) and never saved.
    It stops when asked, when the radar stops, after 60 minutes, or when this program ends (its input closes)."""

    KEEP = 120                                    # seconds a match stays on the radar after it was last heard
    KEEP_DEV = 60                                 # seconds a Monitor device stays after it was last heard
    KINDS = {'ap': 'an access point (it runs a network)', 'client': 'a device using or looking for networks',
             'device': 'a Wi-Fi device'}
    WPS_KEYS = ('maker', 'model', 'modelno', 'name', 'type', 'state', 'ver', 'locked', 'serial')   # WPS (jobs 356, 358)
    X_STR = {'ch': r'\d{1,3}', 'cc': r'[A-Z]{2}', 'sta': r'\d{1,5}', 'util': r'\d{1,3}', 'bi': r'\d{1,5}', 'cap': r'[A-Za-z0-9 ()-]{1,140}',
             'pmf': r'required|optional'}
    X_BOOL = ('inet', 'rm', 'ft', 'btm', 'mbssid', 'hs20', 'mbo', 'owet')
    STD = ('HT', 'VHT', 'HE', 'EHT')
    SEC_KEYS = ('Version', 'Group cipher', 'Pairwise ciphers', 'Authentication suites')
    WPS_TYPE = re.compile(r'\d{1,3}-[0-9a-f]{8}-\d{1,3}')
    OUI = re.compile(r'[0-9a-f]{6}')
    MAC = re.compile(r'([0-9a-f]{2}:){5}[0-9a-f]{2}')
    SRC = {'probe': 'its probes (it looks for networks to join)', 'beacon': 'its network name (it runs a network)',
           'hidden': 'its hidden network (beacons with no name)', 'answer': 'an access point answering it',
           'traffic': 'its Wi-Fi traffic (it is talking on a network)'}

    def __init__(self, env):
        self.env, self.proc, self.lock = env, None, threading.Lock()
        self.state, self.msg, self.rate, self.ch, self.since, self.hop = 'off', '', 0.0, 0, 0.0, []
        self.hits = {}                            # address -> what was heard from it (Flock matches only)
        self.all, self.devs = False, {}           # Monitor: every device heard (address, signal, channel), in memory only
        self.note = None                          # the page's message line (set by serve)

    @staticmethod
    def key(a):
        return hashlib.sha1(('fl:' + a).encode()).hexdigest()[:10]

    def running(self):
        return self.proc is not None and self.proc.poll() is None

    def start(self, all_=False):
        if self.running():
            return False, 'still giving the Wi-Fi back: a moment' if self.state == 'stopping' else 'monitor mode is on'
        if flocksig is None or not os.path.exists(FLOCK_TOOL):
            return False, 'monitor mode (digi-flock) is not installed'
        self.state, self.msg, self.rate, self.ch, self.since, self.hop = 'starting', 'starting', 0.0, 0, time.time(), []
        with self.lock:
            self.hits, self.devs, self.all = {}, {}, bool(all_)
        try:
            self.proc = subprocess.Popen(['sudo', '-n', FLOCK_TOOL, 'run'] + (['--all'] if all_ else []), stdin=subprocess.PIPE,
                                         stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, bufsize=1, env=self.env)
        except OSError as exc:
            self.state, self.msg = 'off', 'did not start: %s' % exc
            return False, self.msg
        threading.Thread(target=self.reader, args=(self.proc,), daemon=True).start()
        return True, 'monitor mode on: the Wi-Fi leaves its network (about 10 s)'

    def set_all(self, on):
        """Monitor's device list on or off while monitor mode runs (no restart: the Wi-Fi stays in monitor mode)."""
        on = bool(on)
        if on == self.all:
            return
        with self.lock:
            self.all = on
            if not on:
                self.devs = {}
        try:
            self.proc.stdin.write('all on\n' if on else 'all off\n')
            self.proc.stdin.flush()
        except (OSError, ValueError, AttributeError):
            pass

    def stop(self):
        if not self.running() or self.state == 'stopping':
            return False
        self.state, self.msg = 'stopping', 'giving the Wi-Fi back'
        try:
            self.proc.stdin.write('stop\n')
            self.proc.stdin.close()
        except (OSError, ValueError):
            pass
        return True

    def reader(self, proc):
        for line in proc.stdout:
            try:
                o = json.loads(line)
            except ValueError:
                continue
            if not isinstance(o, dict):
                continue
            k = o.get('k')
            if k == 'hit':
                self.add(o)
            elif k == 'dev':
                self.add_dev(o)
            elif k == 'rate':
                self.rate = o.get('n') or 0.0
                if isinstance(o.get('ch'), int):
                    self.ch = o['ch']
                if isinstance(o.get('hop'), list):        # the channels it was on in the last 2 s
                    self.hop = [c for c in o['hop'] if isinstance(c, int) and not isinstance(c, bool) and 0 < c < 200][:16]
            elif k in ('state', 'info'):
                if k == 'state' and o.get('s') in ('starting', 'on', 'stopping', 'off'):
                    if not (self.state == 'stopping' and o['s'] in ('starting', 'on')):
                        self.state = o['s']
                self.msg = str(o.get('n', ''))[:160]
                if self.note and (k == 'info' or o.get('s') in ('on', 'off')):
                    self.note(('Monitor: ' if self.all else 'Flock probe watch: ') + self.msg)
        proc.wait()
        if self.proc is proc:
            self.state, self.rate, self.hop = 'off', 0.0, []
            with self.lock:
                self.devs = {}                    # Monitor's list goes with monitor mode (Flock matches fade as before)
            if proc.returncode not in (0, None) and self.msg in ('', 'starting'):
                self.msg = 'digi-flock did not run (is sudo allowed for it?)'

    def add(self, o):
        """One match from digi-flock: kept per address (its strongest score and why, a smoothed signal level)."""
        a, s = str(o.get('a') or '').lower(), o.get('s')
        if not self.MAC.fullmatch(a) or not isinstance(s, int) or isinstance(s, bool) or not 0 < s <= 100:
            return
        why = [[str(w[0])[:120], w[1]] for w in (o.get('why') or [])[:8]
               if isinstance(w, list) and len(w) == 2 and isinstance(w[1], int)]
        r, ch, now = o.get('r'), o.get('ch'), time.time()
        with self.lock:
            h = self.hits.get(a)
            if h is None:
                if len(self.hits) >= 200:          # a busy street: the one heard longest ago makes room
                    del self.hits[min(self.hits, key=lambda x: self.hits[x]['last'])]
                h = self.hits[a] = {'first': now, 'cnt': 0, 's': 0, 'why': [], 'src': '', 'n': '', 'hist': []}
            h['cnt'] += 1
            h['last'] = now
            if s >= h['s']:                         # its strongest match so far, and why
                h['s'], h['why'], h['src'] = s, why, str(o.get('src') or '')[:8]
            if isinstance(r, (int, float)) and not isinstance(r, bool) and -100 < r < 0:
                h['r'] = 0.7 * h['r'] + 0.3 * r if 'r' in h else float(r)
                if not h['hist'] or now - h['hist'][-1][0] >= 0.5:
                    h['hist'].append((now, r))
                    while now - h['hist'][0][0] > 60:
                        h['hist'].pop(0)
            if o.get('n'):
                h['n'] = str(o['n'])[:32]
            if isinstance(ch, int) and not isinstance(ch, bool) and 0 < ch < 200:
                h['ch'] = ch

    def add_dev(self, o):
        """One device line from digi-flock (Monitor): kept per address while it is heard; never saved."""
        a, t, r, ch, now = str(o.get('a') or '').lower(), o.get('t'), o.get('r'), o.get('ch'), time.time()
        if not self.all or not self.MAC.fullmatch(a) or t not in self.KINDS:
            return
        with self.lock:
            d = self.devs.get(a)
            if d is None:
                if len(self.devs) >= 300:          # a crowded street: the one heard longest ago makes room
                    del self.devs[min(self.devs, key=lambda x: self.devs[x]['last'])]
                d = self.devs[a] = {'first': now, 'cnt': 0, 't': t, 'n': '', 'hist': []}
            d['cnt'] += 1
            d['last'] = now
            if t == 'ap' or d['t'] == 'device':     # an access point stays one; "device" learns what it is
                d['t'] = t
            if isinstance(o.get('n'), str) and t == 'ap':
                d['n'] = o['n'][:32]
            w = o.get('w')
            if isinstance(w, dict):                    # its own WPS description (a client's: also its Wi-Fi Direct name)
                for k, v in w.items():
                    if k in self.WPS_KEYS and isinstance(v, str) and v.strip() and (k != 'type' or self.WPS_TYPE.fullmatch(v)) \
                            and (k not in ('serial', 'locked') or d['t'] == 'ap'):
                        d.setdefault('w', {})[k] = v.strip()[:32]
            x = o.get('x')
            if isinstance(x, dict) and d['t'] == 'ap':  # what its beacons say about its network
                d['x'] = self.clean_x(x)
            p = o.get('p')
            if isinstance(p, list) and d['t'] != 'ap':  # the network names it asks for
                have = d.setdefault('p', [])
                for nm in p:
                    if isinstance(nm, str) and nm.strip() and nm.strip()[:32] not in have and len(have) < 32:
                        have.append(nm.strip()[:32])
            b = str(o.get('b') or '').lower()
            if b and self.MAC.fullmatch(b) and b != a and d['t'] != 'ap':
                d['b'], d['bt'] = b, now               # the access point it talks to
            cs = o.get('cs')
            if isinstance(cs, list) and all(c in self.STD for c in cs):
                d['cs'] = [c for c in self.STD if c in cs]
            fc = o.get('fc')
            if isinstance(fc, int) and not isinstance(fc, bool) and 0 < fc < 100000:
                d['frames'] = d.get('frames', 0) + fc
            v = o.get('v')
            if isinstance(v, list):                     # its vendor tags' OUIs (who defined them): the maker's own, often
                ok = {x for x in v if isinstance(x, str) and self.OUI.fullmatch(x)}
                if ok:
                    d['v'] = sorted(ok | set(d.get('v', [])))[:16]
            if isinstance(r, (int, float)) and not isinstance(r, bool) and -100 < r < 0:
                d['r'] = 0.7 * d['r'] + 0.3 * r if 'r' in d else float(r)
                if not d['hist'] or now - d['hist'][-1][0] >= 0.5:
                    d['hist'].append((now, r))
                    while now - d['hist'][0][0] > 60:
                        d['hist'].pop(0)
            if isinstance(ch, int) and not isinstance(ch, bool) and 0 < ch < 200:
                d['ch'] = ch

    def clean_x(self, x):
        """An access point's network description from digi-flock, only the expected keys and kinds of value."""
        out = {}
        for k, rx in self.X_STR.items():
            if isinstance(x.get(k), str) and re.fullmatch(rx, x[k]):
                out[k] = x[k]
        for k in self.X_BOOL:
            if x.get(k) is True:
                out[k] = True
        for k, top in (('w', 320), ('dtim', 255), ('iw', 15), ('up', 10 ** 9)):
            if isinstance(x.get(k), int) and not isinstance(x.get(k), bool) and 0 <= x[k] <= top:
                out[k] = x[k]
        if isinstance(x.get('std'), list) and all(c in self.STD for c in x['std']):
            out['std'] = [c for c in self.STD if c in x['std']]
        if isinstance(x.get('sec'), dict):
            sec = {}
            for kind in ('RSN', 'WPA'):
                v = x['sec'].get(kind)
                if isinstance(v, dict):
                    sec[kind] = {k: v[k][:60] for k in self.SEC_KEYS if isinstance(v.get(k), str)}
            if sec:
                out['sec'] = sec
        return out

    def devices(self):
        """Monitor's list for the radar, nearest first: the same keys as Flock matches, so one device is one row."""
        now = time.time()
        with self.lock:
            for a in [a for a, d in self.devs.items() if now - d['last'] > self.KEEP_DEV]:
                del self.devs[a]
            items = [(a, d['t'], d['n'], d['r'], now - d['last'], d.get('w'), d.get('v')) for a, d in self.devs.items() if 'r' in d]
            sibs = self.siblings()
        out = []
        for a, t, n, r, age, w, v in items:
            laa = bool(flocksig.laa(a)) if flocksig else False
            if t == 'ap' and radardetail is not None:       # an access point: its maker even on an address it set itself
                ss = sibs.get(a[3:14], [])
                mk, how, sure = radardetail.ap_maker(a, v, len(ss) - 1, n, fixed_sibling(a, ss))
                h = short_maker(mk) + ('' if sure else '?') if mk else ''
            else:
                maker = radardetail.oui(a) if radardetail is not None and not laa else None
                h = 'random address' if laa else short_maker(maker)
            e = {'id': a[-5:].replace(':', ''), 'key': self.key(a), 'k': 'wifi' if t == 'ap' else 'wifi-dev', 'n': n,
                 'h': h, 'r': round(r), 'm': round(metres('wifi', r), 1), 'age': round(age, 1), 'p': '' if laa else a[:8]}
            md = radardetail.wps_model(w) if w and t == 'ap' and radardetail is not None else ''   # a client's: details only
            if md:
                e['md'] = md                      # the model the access point names itself (WPS)
                if laa and not e['h'] and w.get('maker'):
                    e['h'] = short_maker(w['maker'])
            out.append(e)
        out.sort(key=lambda d: d['m'])
        return out[:150]

    def dev_addrs(self):
        with self.lock:
            return set(self.devs)

    def siblings(self):
        """The access points sharing each 'next four bytes' (an access point's networks differ in the first byte and
        sometimes the last): {'d7:9a:4b:1f': [addresses]}. Called with the lock held."""
        c = {}
        for a, d in self.devs.items():
            if d['t'] == 'ap':
                c.setdefault(a[3:14], []).append(a)
        return c

    def strong_recent(self, now):
        """A probable or high match heard in the last minute (Bluetooth matches near it count for more)."""
        with self.lock:
            return any(h['s'] >= flocksig.PROBABLE and now - h['last'] <= 60 for h in self.hits.values())

    def snapshot(self):
        now = time.time()
        with self.lock:
            for a in [a for a, h in self.hits.items() if now - h['last'] > self.KEEP]:
                del self.hits[a]
            hits = [{'id': a[-5:].replace(':', ''), 'key': self.key(a), 'p': a[:8], 's': h['s'], 'lv': flocksig.level(h['s']),
                     'why': h['why'], 'r': round(h['r']) if 'r' in h else None,
                     'm': round(metres('wifi', h['r']), 1) if 'r' in h else None, 'age': round(now - h['last'], 1),
                     'src': h['src'], 'n': h['n'], 'ch': h.get('ch', 0), 'cnt': h['cnt']} for a, h in self.hits.items()]
        hits.sort(key=lambda h: (-h['s'], h['age']))
        return {'state': self.state, 'msg': self.msg, 'rate': self.rate, 'ch': self.ch, 'hop': list(self.hop),
                'secs': round(now - self.since) if self.state != 'off' else 0, 'all': self.all,
                'installed': flocksig is not None and os.path.exists(FLOCK_TOOL), 'hits': hits[:40]}

    def detail(self, key):
        """A probe-watch match's details for the page (the kit's own screen only); else a Monitor device's."""
        now, d = time.time(), None
        with self.lock:
            a = next((a for a in self.hits if self.key(a) == key), None)
            if a is None:
                a = next((a for a in self.devs if self.key(a) == key), None)
                if a is None:
                    return None
                d = dict(self.devs[a], hist=list(self.devs[a]['hist']))
                sib = self.siblings().get(a[3:14], []) if d['t'] == 'ap' else []
                if d['t'] == 'ap':                       # the devices talking to it (in the last minute)
                    d['_talk'] = [c for c, e in self.devs.items() if e.get('b') == a and now - e.get('bt', 0) <= 60]
                elif d.get('b'):                         # the access point it talks to, as Monitor hears it
                    e = self.devs.get(d['b'])
                    d['_ap'] = {'n': e['n'], 'v': e.get('v'), 'sib': self.siblings().get(d['b'][3:14], [])} if e else None
            else:
                h = dict(self.hits[a], hist=list(self.hits[a]['hist']))
        if d is not None:
            return self.dev_detail(a, d, now, sib)        # the maker's name is looked up outside the lock
        heard = [['How', self.SRC.get(h['src'], h['src'] or '—')], ['Channel', str(h.get('ch') or '—')],
                 ['First heard', ago(now - h['first']) + ' ago'], ['Last heard', ago(now - h['last']) + ' ago'],
                 ['Times', str(h['cnt'])]]
        if h['n']:
            heard.insert(1, ['Network name', h['n']])
        sig = [['Level', '%d dBm' % round(h['r'])], ['Distance (rough)', '%.1f m (walls change it a lot)' % metres('wifi', h['r'])]] \
            if 'r' in h else [['Level', 'not reported']]
        addr = [['Address', a], ['Kind', 'private (it changes now and then)' if flocksig.laa(a) else "fixed (a maker's prefix)"]]
        maker = radardetail.oui(a) if radardetail is not None and not flocksig.laa(a) else None
        addr.append(['Prefix', a[:8] + (' (Flock Safety)' if a[:8] == flocksig.FLOCK_OWN else ' (%s)' % maker if maker else '')])
        return {'title': 'FLOCK?', 'name': h['n'] or 'heard by the probe watch', 'k': 'flock',
                'sections': [['Flock match', flock_rows(h['s'], h['why'])], ['Heard', heard], ['Signal', sig], ['Address', addr]],
                'hist': [[round(now - t, 1), v] for t, v in h['hist']]}

    def dev_detail(self, a, d, now, sib=()):
        """A Monitor device's details: everything it broadcasts about itself (stephenbuildsstuff: "all available information possible",
        job 358), on the kit's screen only, while it is heard."""
        laa = bool(flocksig.laa(a)) if flocksig else False
        ap, R = d['t'] == 'ap', radardetail
        x = d.get('x') or {}
        ch = x.get('ch') or (str(d['ch']) if d.get('ch') else '')
        heard = [['What', self.KINDS.get(d['t'], d['t'])], ['Channel', ch or '—'],
                 ['First heard', ago(now - d['first']) + ' ago'], ['Last heard', ago(now - d['last']) + ' ago'],
                 ['Seconds heard', str(d['cnt'])]]
        if d.get('frames'):
            span = max(1.0, now - d['first'])
            heard.append(['Frames heard', '%d (%.1f a second)' % (d['frames'], d['frames'] / span)])
        if ap:
            heard.insert(1, ['Network name', d['n'] or '(hidden)'])
        sig = [['Level', '%d dBm' % round(d['r'])], ['Distance (rough)', '%.1f m (walls change it a lot)' % metres('wifi', d['r'])]] \
            if 'r' in d else [['Level', 'not reported']]
        addr = [['Address', a], ['Kind', "fixed (a maker's prefix)" if not laa else 'set by the access point itself (one for each '
                                 'network it runs; phone hotspots use random ones)' if ap else 'private (random: phones change it often)']]
        if not laa:
            addr.append(['Prefix', a[:8]])
        if ap and R is not None:
            mk, how, sure = R.ap_maker(a, d.get('v'), len(sib) - 1 if sib else 0, d.get('n', ''), fixed_sibling(a, sib))
            addr.append(['Maker', mk + ('' if sure else '?') if mk else 'not known from its address'])
            if how and how != 'from its address':
                addr.append(['How it is known', how])
            others = [s for s in sib if s != a]
            if others:
                addr.append(['Its other networks heard', ', '.join(others[:6])])
        elif not laa:
            maker = R.oui(a) if R is not None else None
            addr.append(['Maker (from address)', maker or 'not in the maker list'])
        tl = R.tag_list(d.get('v')) if R is not None else []
        if tl:
            addr.append(['Vendor tags (in its %s)' % ('beacons' if ap else 'frames'),
                         '; '.join(n + (' (%s)' % k if k != 'brand' else '') for o, n, k in tl)])
        secs = [['Heard in monitor mode', heard]]
        if ap:
            if x and R is not None:                  # what its beacons say about its network: the scan list's rows, and more
                net = R.wifi_lines({'n': d['n'], 'f': R.chan_freq(ch), 'x': x})[1:] + R.ap_more(x)
                secs.append(['Network (its beacons say)', net])
            talk = d.get('_talk') or []
            if talk:
                mk = collections.Counter('random address' if flocksig and flocksig.laa(c) else short_maker(R.oui(c) if R else None) or 'unknown'
                                         for c in talk)
                secs.append(['Devices talking to it', [['In the last minute', '%d: %s' % (
                    len(talk), ', '.join('%s %d' % (k, v) for k, v in mk.most_common(6)))]]])
        else:
            conn = []
            if d.get('b'):
                e = d.get('_ap')
                apm = R.ap_maker(d['b'], e.get('v') if e else (), len(e['sib']) - 1 if e and e.get('sib') else 0,
                                 e['n'] if e else '', fixed_sibling(d['b'], e['sib'] if e else ()))[0] if R is not None else None
                conn = [['Access point', d['b'] + (' (%s)' % short_maker(apm) if apm else '')],
                        ['Network', (e['n'] or '(hidden)') if e else 'not heard yet (its beacons)'],
                        ['Last seen talking to it', ago(now - d.get('bt', now)) + ' ago']]
            secs.append(['Connected to', conn or [['Access point', 'not seen talking to one']]])
            p = d.get('p') or []
            secs.append(['Networks it asks for', [['By name', ', '.join(p)] if p else
                                                  ['By name', 'none heard (it asks for any network, or has not probed)']]])
            if d.get('cs') and R is not None:
                secs.append(['Wi-Fi it can do (its probes say)', [['Standards', R.std_words(d['cs'])]]])
        wr = R.wps_rows(d['w']) if d.get('w') and R is not None else []
        if wr:
            secs.append(['Device (it says, WPS%s)' % ('' if ap else ' / Wi-Fi Direct') if not ap else 'Model (the access point says, WPS)', wr])
        secs += [['Signal', sig], ['Address', addr],
                 ['Kept', [['Nothing saved', 'what it broadcasts, while it is heard (60 s after the last); on this screen only']]]]
        return {'title': 'WI-FI AP' if ap else 'WI-FI DEVICE', 'name': d['n'] if ap else ((d.get('w') or {}).get('name') or 'heard in monitor mode'),
                'k': 'wifi' if ap else 'wifi-dev', 'sections': secs,
                'hist': [[round(now - t, 1), v] for t, v in d['hist']]}


def tracker_of(d):
    """What a radar device's own advertisement says about being a tracker, or None.

    The listener already hands the whole advertisement over and radardetail already keeps the last few, so
    this is a read of something we have - no extra radio, nothing transmitted. The state is the point: a
    tag that is SEPARATED from its owner is what a planted tracker looks like.
    """
    if fmlib is None or radardetail is None or d.get('k') == 'wifi':
        return None
    for ad in d.get('ads') or ():
        try:
            r = fmlib.read_advert(radardetail.fields(bytes.fromhex(ad[0])))
        except (ValueError, TypeError, IndexError):
            continue
        if r:
            return r
    return None


def device_of(d, address=''):
    """What a radar device's advertisement says it IS, or None. Beside tracker_of, not inside it.

    Two reasons it is separate. tracker_of answers "is this following me", which is the question the screen
    leads with and the one with a measured answer behind it; this answers "what make of thing is it", which
    is a weaker claim - a registered UUID names a COMPANY, and the product is an inference from it. Keeping
    them apart stops the second being read with the confidence of the first.

    It also runs here rather than in the listener on purpose. digi-presence-listen runs as root, imports
    nothing but the standard library, and prints the whole advertisement as hex; adding a signature table to
    it would put more code in a privileged process for no gain, when the hex it already sends says the same
    thing. Nothing extra is received and nothing is transmitted - this reads what was kept.
    """
    if dslib is None or d.get('k') == 'wifi':
        return None
    name, addr = d.get('n') or '', address or d.get('a') or ''
    if radardetail is not None:
        for ad in d.get('ads') or ():
            try:
                r = dslib.read_advert(radardetail.fields(bytes.fromhex(ad[0])), name, addr)
            except (ValueError, TypeError, IndexError):
                continue
            if r:
                return r
    # An address block needs no advertisement at all, so a device heard before any was kept still resolves.
    try:
        return dslib.read_advert([], name, addr)
    except (ValueError, TypeError, IndexError):
        return None


def _ads_of(d):
    """The device's last advertisement as (ad type, bytes) pairs, for the fmtag readers."""
    if radardetail is None:
        return []
    for ad in d.get('ads') or ():
        try:
            fs = radardetail.fields(bytes.fromhex(ad[0]))
        except (ValueError, TypeError, IndexError):
            continue
        if fs:
            return fs
    return []


def tracker_why(d):
    """Why this tracker cannot be made to beep, in words for the screen, or '' if it can.

    Three different reasons and they are not interchangeable: the protocol's own rule (separated only),
    what this kit can speak (an AirTag's write is not published), or it is not a tracker at all.
    """
    if fmlib is None or radardetail is None:
        return 'the tracker tools are not installed on this kit'
    ads = []
    for ad in d.get('ads') or ():
        try:
            ads = radardetail.fields(bytes.fromhex(ad[0]))
        except (ValueError, TypeError, IndexError):
            continue
        if fmlib.read_advert(ads):
            break
    return fmlib.can_beep({'advert': ads, 'uuids': []}) or ''


def fixed_sibling(a, sibs):
    """Another network of the same access point on a maker's fixed address (not set locally), or None."""
    return next((s for s in sibs or () if s != a and not int(s[1], 16) & 2), None)


class Radar:
    """Runs the presence listener (as root, sudo -n) while the radar view asks for it; stops 15 s after."""

    def __init__(self, env):
        self.env, self.proc, self.devs, self.info, self.last_ask = env, None, {}, '', 0.0
        self.lock, self.wlock = threading.Lock(), threading.Lock()
        self.motion = motionmod.Motion(env) if motionmod else None       # movement near the kit, with the radar
        self.csi = CsiSense(env, self.motion)                             # Wi-Fi sensing, when asked for
        self.flock = FlockWatch(env)                                      # the Flock probe watch, when asked for
        self.flock_on, self.flock_scan = False, 0.0                       # the Flock option: signs in what the radar hears
        self.monitor, self.flock_probe = False, False                     # monitor mode wanted: Monitor, the probe watch
        self.flock_cache = {}                                             # address -> (what was checked, (score, why))
        self.wd, self.wd_scan = None, 0.0                                 # the wardrive survey, when it is on
        self.tw = twlib.Watch() if twlib is not None else None            # is a tracker following you
        self.tw_gps = lambda: None                                        # set by serve(): the kit's fix
        self.tw_note = None                                               # ...and how to say something
        self.tw_said = {}                                                 # address -> when we last spoke up
        threading.Thread(target=self.watch, daemon=True).start()

    def running(self):
        return self.proc is not None and self.proc.poll() is None

    def start(self):
        if self.running() or not os.path.exists(PRESENCE):
            if not os.path.exists(PRESENCE):
                self.info = 'the presence listener is not installed'
            return
        self.devs, self.info = {}, 'starting'
        self.proc = subprocess.Popen(['sudo', '-n', PRESENCE], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=subprocess.DEVNULL, text=True, bufsize=1, env=self.env)
        threading.Thread(target=self.reader, args=(self.proc,), daemon=True).start()

    def stop(self):
        self.csi.stop()                               # Wi-Fi sensing ends with the radar: the Wi-Fi goes back
        self.flock.stop()                             # so does monitor mode (Monitor, the Flock probe watch)
        self.monitor = self.flock_probe = False
        if self.motion is not None:
            self.motion.stop()
        if self.running():
            try:
                self.proc.stdin.close()               # the listener stops when its input closes
                self.proc.wait(3)
            except (OSError, subprocess.TimeoutExpired):
                self.proc.terminate()
        self.proc = None

    def reader(self, proc):
        for line in proc.stdout:
            try:
                o = json.loads(line)
            except ValueError:
                continue
            with self.lock:
                if o.get('k') == 'info':
                    self.info = o.get('n', '')
                    continue
                a = o.get('a')
                if not a or o.get('r') is None:
                    continue
                d = self.devs.setdefault(a, {'k': 'wifi' if o['k'] == 'wifi' else o.get('t', 'ble'), 'first': time.time()})
                d['r'] = 0.7 * d['r'] + 0.3 * o['r'] if 'r' in d else o['r']     # smooth the jumpy signal level
                d['last'] = time.time()
                if o.get('n'):
                    d['n'] = o['n'][:24]
                if radardetail is not None:
                    try:
                        radardetail.note(d, o, d['last'])     # counts, signal history, the beacon's own data (for its details)
                    except (TypeError, ValueError, KeyError):
                        pass
            if self.motion is not None and o.get('k') == 'ble':
                self.motion.ble_beacon(a, o['r'])     # every beacon's level, for the movement layer
            if self.wd is not None and self.wd.on:
                self.wd.heard(o)                      # the wardrive survey: this sighting, at the current fix
        if proc.poll() not in (None, 0):
            self.info = 'the presence listener stopped (is sudo allowed for it?)'

    def watch(self):
        while True:
            time.sleep(3)
            # The survey is the one thing here that is NOT a view: it keeps going while you walk the site, whichever
            # screen is open, so it holds the listener up itself rather than through the radar's last_ask.
            wd_on = self.wd is not None and self.wd.on
            if wd_on and not self.running():
                self.start()
            if self.tw is not None and self.running():
                self.tw_speak()                       # a tracker following you is said on any screen
            if (self.running() or (self.motion is not None and self.motion.on) or self.csi.running() or
                    self.flock.running()) and not wd_on and time.time() - self.last_ask > 15:
                self.stop()
            elif wd_on and self.running() and not self.csi.running() and not self.flock.running() and \
                    time.time() - self.wd_scan > WD_SCAN_SECS:
                self.wd_scan = time.time()            # the survey wants fresh access points: one PASSIVE scan every 12 s
                self.wifi_scan()
            elif self.flock_on and self.running() and not self.csi.running() and not self.flock.running() and \
                    time.time() - self.flock_scan > 30:
                self.flock_scan = time.time()         # the Flock option checks network names: one PASSIVE scan every 30 s
                self.wifi_scan()

    def wifimon_sync(self):
        """One monitor-mode helper for both: run it while Monitor or the probe watch wants it; Monitor's device list on
        only with Monitor. Returns (ok, message)."""
        if not (self.monitor or self.flock_probe):
            return (True, 'monitor mode stopping: the Wi-Fi goes back to its network (about 10 s)') if self.flock.stop() \
                else (True, 'monitor mode is off')
        if self.flock.running() and self.flock.state != 'stopping':
            self.flock.set_all(self.monitor)
            return True, ('Monitor: every Wi-Fi device is listed' if self.monitor else 'Monitor off: Flock matches only')
        ok, msg = self.flock.start(all_=self.monitor)
        if not ok:
            self.monitor = self.flock_probe = False
        return ok, msg

    def mon_who(self):
        """Who has monitor mode, for a refusal: the name the person turned on."""
        if self.monitor and self.flock_probe:
            return 'monitor mode (Monitor and the Flock probe watch)'
        return 'Monitor' if self.monitor else 'the Flock probe watch' if self.flock_probe else "the radar's monitor mode"

    def mon_free(self, sniff):
        """Why monitor mode can't start now (another tool has the Wi-Fi), else None. Not asked while it runs already."""
        if self.flock.running() and self.flock.state != 'stopping':
            return None
        if self.csi.running():
            return 'Wi-Fi sensing has the Wi-Fi: turn it off first (one at a time)'
        if sniff.running() or sniff.kismet() or time.time() - sniff.starting < 20:
            return 'a sniffer has the Wi-Fi: stop it first (Wi-Fi screen)'
        if wifiaudit is not None and wifiaudit.status() > 0:
            return 'a Wi-Fi audit action is running: wait for it to end'
        return None

    def wifi_scan(self):
        if self.running():
            try:
                with self.wlock:                  # the page's button and the Flock option's timer both ask
                    self.proc.stdin.write('wifi\n')
                    self.proc.stdin.flush()
                return True
            except (OSError, ValueError):         # the listener is stopping (its input already closed)
                pass
        return False

    def snapshot(self):
        self.last_ask = time.time()
        if radardetail is not None:
            radardetail.derived('02:00:00:00:00:00')  # the maker list and its index are read once, outside the lock
        self.start()
        if self.motion is not None:
            self.motion.start()
        now = time.time()
        fl_on = self.flock_on and flocksig is not None
        with self.lock:
            for a in [a for a, d in self.devs.items() if now - d.get('last', 0) > 40]:
                del self.devs[a]
                self.flock_cache.pop(a, None)
            near = fl_on and self.flock_near(now)
            mon = self.flock.dev_addrs() if self.monitor else ()
            wsib = self.wifi_siblings()
            devs = []
            for a, d in self.devs.items():
                if mon and d['k'] == 'wifi' and a.lower() in mon:
                    continue                      # Monitor lists it (fresher: monitor mode hears it now)
                e = {'id': a[-5:].replace(':', ''), 'key': hashlib.sha1(a.encode()).hexdigest()[:10], 'k': d['k'], 'n': d.get('n', ''),
                     'h': radardetail.hint(d) if radardetail is not None else '', 'r': round(d['r']),
                     'm': round(metres('wifi' if d['k'] == 'wifi' else 'ble', d['r']), 1),
                     'age': round(now - d['last'], 1)}
                if d['k'] == 'wifi' and radardetail is not None:
                    md = radardetail.wifi_model(d)
                    if md:
                        e['md'] = md              # the model it names itself (WPS), for its row
                    if not e['n'] and int(a[1], 16) & 2:          # a hidden network on an address it set itself
                        ss = wsib.get(a[3:14], [])
                        mk, how, sure = radardetail.ap_maker(a, (), len(ss) - 1, '', fixed_sibling(a, ss))
                        if mk:
                            e['h'] = short_maker(mk) + ('' if sure else '?')
                dv = device_of(d, a)
                if dv:
                    # 'cert' is carried through to the screen on purpose: a registered UUID names the company
                    # and a guess names nothing, and the row has to be able to say which it is holding.
                    e['dev'] = {'kind': dv['kind'], 'label': dv['label'], 'by': dv.get('member', ''),
                                'cert': dv['certainty'], 'why': dv['why']}
                tr = tracker_of(d)
                if tr:
                    e['tag'] = {'st': tr['state'], 'sep': tr.get('separated'), 'proto': tr['proto'],
                                'batt': tr.get('battery'), 'bw': tr.get('battery_word') or '',
                                'words': fmlib.words(tr), 'why': tracker_why(d)}
                    e['tag']['maybe'] = (fmlib.likely_refusal({'advert': _ads_of(d), 'uuids': []}) or '')
                    if self.tw is not None:
                        # The watch is fed the sighting the radar already has - no extra radio, and the
                        # fix only when the GPS has one. What comes back is the over-time half: how long
                        # it has been away, how many places, and how sure.
                        try:
                            self.tw.heard(a, tr, d.get('r'), fix=twlib.fix_of(self.tw_gps()), now=now)
                            card = self.tw.card(a, now)
                        except Exception:                 # the watch must never stop the radar
                            card = None
                        if card:
                            e['tag'].update(conf=card['conf'], conf_word=card['conf_word'],
                                            away=card['away'], places=card['places'],
                                            trend=card['trend'], watched=card['watched'],
                                            ignored=card['ignored'], snoozed=card['snoozed'],
                                            level=card['level'])
                if fl_on:
                    s, why = self.flock_score(a, d, near)
                    if s > 0:
                        e['fl'] = {'s': s, 'lv': flocksig.level(s), 'why': why}
                        if d['k'] == 'wifi' or d.get('at') == 0:             # a fixed address: its prefix names the maker
                            e['fl']['p'] = a[:8].lower()
                devs.append(e)
        devs.sort(key=lambda d: d['m'])
        devs = devs[:80] + [d for d in devs[80:] if 'fl' in d]           # a Flock match is never cut off the list
        probe = self.flock.snapshot()
        if (self.monitor or self.flock_probe) and not self.flock.running():
            self.monitor = self.flock_probe = False         # it ended by itself (time limit, refused, error)
        return {'on': self.running(), 'info': self.info, 'devs': devs,
                'motion': self.motion.snapshot() if self.motion is not None else None, 'csi': self.csi.snapshot(),
                'flock': {'on': fl_on, 'ok': flocksig is not None, 'probe': probe, 'probe_on': self.flock_probe},
                'mon': {'on': self.monitor, 'state': probe['state'], 'rate': probe['rate'], 'hop': probe['hop'],
                        'devs': self.flock.devices() if self.monitor else []}}

    def tw_speak(self, now=None):
        """Say something about a tracker that is following you, and write it down. Called from watch().

        Once per tag per confidence level, so a tag that stays HIGH says it once and then shuts up - an
        alarm that repeats is an alarm that gets turned off. It speaks again if the level goes UP.
        """
        if self.tw is None or self.tw_note is None:
            return
        now = now or time.time()
        try:
            flagged = self.tw.flagged(now)
        except Exception:
            return
        for addr, lvl, _t in flagged:
            if self.tw_said.get(addr, -1) >= lvl:
                continue
            self.tw_said[addr] = lvl
            try:
                self.tw_note(self.tw.words(addr, now))
                self.tw.log(addr, now, fix=twlib.fix_of(self.tw_gps()))
            except Exception:
                pass
        for addr in [a for a in self.tw_said if a not in {x[0] for x in flagged}]:
            del self.tw_said[addr]                       # it left: it may speak again if it comes back

    def wifi_siblings(self):
        """The scan's access points sharing each 'next four bytes' (see FlockWatch.siblings). Called with the lock held."""
        c = {}
        for a, d in self.devs.items():
            if d.get('k') == 'wifi':
                c.setdefault(a[3:14], []).append(a)
        return c

    def flock_tag(self, a, d):
        """Flock signs in what the radar already hears from a device: its name, and a Bluetooth device's adverts.
        Worked out again only when those change. Called with the lock held."""
        ads = [p[0] for p in d.get('ads') or []]
        seen = (d.get('n', ''), tuple(ads), d.get('at'))
        c = self.flock_cache.get(a)
        if c is None or c[0] != seen:
            r = flocksig.ssid_match(d.get('n', ''), a) if d['k'] == 'wifi' else \
                flocksig.ble_match(d.get('n', ''), ads, a, d.get('at') == 0)      # a public Bluetooth address's prefix counts
            c = self.flock_cache[a] = (seen, r)
        return c[1]

    def flock_near(self, now):
        """A Wi-Fi Flock sign (probable or high) heard in the last minute: the probe watch's, or a network name the
        radar hears. Called with the lock held."""
        return self.flock.strong_recent(now) or any(
            d['k'] == 'wifi' and self.flock_tag(a, d)[0] >= flocksig.PROBABLE for a, d in self.devs.items())

    def flock_score(self, a, d, near):
        s, why = self.flock_tag(a, d)
        if s > 0 and near and d['k'] != 'wifi':      # a Bluetooth sign with a Wi-Fi sign close by in time
            s, why = flocksig.with_cross(s, why)
        return s, why

    def detail(self, key):
        """One device's details for the page (only on the kit's screen): everything the radar knows about it."""
        p = self.flock.detail(key) if flocksig is not None else None
        if p is not None or radardetail is None:
            return p
        now = time.time()
        if key == 'router':
            return radardetail.router(self.csi.snapshot(), now)
        radardetail.oui('00:00:00')                   # the address-prefix list is read once, outside the lock
        radardetail.derived('02:00:00:00:00:00')      # ...and its index for addresses access points set themselves
        with self.lock:
            for a, d in self.devs.items():
                if hashlib.sha1(a.encode()).hexdigest()[:10] == key:
                    dist = metres('wifi' if d['k'] == 'wifi' else 'ble', d['r']) if 'r' in d else None
                    if d['k'] == 'wifi':                # its siblings in the scan (an access point's other networks)
                        ss = self.wifi_siblings().get(a[3:14], [])
                        d = dict(d, _sib=len(ss) - 1, _fixed=fixed_sibling(a, ss))
                    p = radardetail.describe(a, d, now, dist)
                    if self.flock_on and flocksig is not None:
                        s, why = self.flock_score(a, d, self.flock_near(now))
                        if s > 0:
                            p['sections'].insert(0, ['Flock match', flock_rows(s, why)])
                    return p
        return None


# ---------------------------------------------------------------- making a separated tracker beep

class Tags:
    """The beep: one separated tracker at a time, over BlueZ's own D-Bus interface.

    WHY IT HAS TO TAKE A TURN. The radar hears trackers with a raw HCI socket and its own LE scan; BlueZ
    needs its own discovery running before it will connect to anything. Those two fight, so this stops the
    radar's listener, does its business, and starts it again - a few seconds with the radar down, which the
    screen says before you press it rather than after.

    WHAT IT WILL NOT DO. One address per press, taken from the list. There is no form of this that takes
    several addresses in one call - a sweep is run_all, which goes one at a time with a stop.

    WHAT IT NO LONGER DOES. It used to refuse, itself, to try a tag whose advert said its owner was
    nearby. That gate is gone (stephenbuildsstuff, 2 December 2026): a stalker who stays near the tag they planted on
    you holds it in that state indefinitely, so the check sat exactly across the case this is for. The
    accessory still enforces the rule in its own firmware and answers Invalid_command - and that answer,
    in the tag-s words, is what the screen now shows.
    """

    def __init__(self, radar):
        self.radar = radar
        self.state, self.msg, self.at, self.key = 'idle', '', 0.0, ''
        self.stop_wanted = False                   # a sweep you can interrupt the moment you hear it
        self.sweep = None                          # how a ring-all is going, line by line

    def busy(self):
        return self.state == 'working'

    def block(self):
        return {'ok': fmlib is not None, 'state': self.state, 'msg': self.msg,
                'at': round(self.at, 1), 'key': self.key, 'sweep': self.sweep,
                'secs': (fmlib.SECS_MIN, fmlib.SECS_MAX, fmlib.SECS_TYPICAL) if fmlib else None}

    def ignored(self):
        """The addresses the operator has told the kit to leave alone, so a sweep skips their own tags."""
        tw = self.radar.tw
        if tw is None:
            return ()
        try:
            return tuple(a for a, t in tw.tags.items() if t.get('ignored'))
        except Exception:
            return ()

    def would_ring(self):
        """How many a sweep would ring, and what it would skip - so the question can say the number."""
        if fmlib is None:
            return 0, 0
        try:
            d = self.radar.snapshot()
        except Exception:
            return 0, 0
        ring = skip = 0
        for e in d.get('devs') or []:
            t = e.get('tag')
            if not t:
                continue
            if not t.get('why') and not t.get('ignored'):
                ring += 1                        # the owner-state gate is gone: we try, the tag decides
            else:
                skip += 1
        return ring, skip

    def stop(self):
        if self.state != 'working':
            return False, 'nothing is ringing'
        self.stop_wanted = True
        return True, 'stopping after this one'

    def run_all(self):
        """Ring every separated tracker in range, strongest first. See fmtag's note on why this exists."""
        if fmlib is None:
            return False, 'the tracker tools are not installed on this kit'
        if self.busy():
            return False, 'it is already ringing one: let it finish or stop it'
        n, _skip = self.would_ring()
        if not n:
            return False, ('nothing in range is a tracker this kit knows how to write to - an AirTag-s own '
                           'write is not published yet, and everything else here is not a tracker')
        self.state, self.msg, self.at, self.key = 'working', '', time.time(), ''
        self.stop_wanted = False
        self.sweep = {'done': 0, 'total': n, 'lines': [], 'rang': 0}
        threading.Thread(target=self._work_all, daemon=True).start()
        return True, ('ringing %d tag%s, loudest signal first - stop as soon as you hear it. Ones with '
                      'their owner nearby will probably refuse, and that is the tag-s answer, not ours'
                      % (n, '' if n == 1 else 's'))

    def _work_all(self):
        was = self.radar.running()
        gatt = None
        try:
            self.radar.stop()
            time.sleep(1.0)
            gatt = fmlib.DbusGatt()
            gatt.start()
            time.sleep(8)                          # let BlueZ see the room before deciding what to ring
            def said(line):
                self.sweep['lines'] = (self.sweep['lines'] + [line])[-12:]
                self.sweep['done'] += 1
            r = fmlib.ring_all(gatt, skip=self.ignored(), log=(txlib.log if txlib is not None else None),
                               stopping=lambda: self.stop_wanted, said=said)
            self.sweep['rang'] = len(r['rang'])
            self.sweep['total'] = r['total']
            self.state = 'done' if r['rang'] else 'failed'
            self.msg = ('stopped after %d of %d' % (len(r['rang']) + len(r['failed']), r['total'])
                        if r['stopped'] else
                        '%d of %d rang%s' % (len(r['rang']), r['total'],
                                             '; %d skipped' % len(r['skipped']) if r['skipped'] else ''))
        except Exception as exc:
            self.state, self.msg = 'failed', str(exc)[:200] or type(exc).__name__
        finally:
            self.at, self.stop_wanted = time.time(), False
            if gatt is not None:
                try:
                    gatt.stop()
                except Exception:
                    pass
            if was:
                time.sleep(0.5)
                self.radar.start()

    def find(self, key):
        """(address, what the radar knows about it) behind the list's key, which is all the page ever sends."""
        with self.radar.lock:
            for a, d in self.radar.devs.items():
                if hashlib.sha1(a.encode()).hexdigest()[:10] == key:
                    return a, dict(d)
        return None, None

    def run(self, key, stop=False):
        if fmlib is None:
            return False, 'the tracker tools are not installed on this kit'
        if self.busy():
            return False, 'it is already working on one: one tag at a time'
        addr, dev = self.find(str(key or ''))
        if not addr:
            return False, 'that one is not in the list any more'
        # Refuse BEFORE anything is touched. Whether a tag is separated, and whether we can speak its
        # protocol at all, is in the advertisement we already have - so stopping the radar and starting a
        # Bluetooth discovery only to refuse would interrupt the radar for nothing and bury the real reason
        # under whatever Bluetooth said on the way.
        why = tracker_why(dev)
        if why:
            self.state, self.msg, self.at, self.key = 'failed', why, time.time(), str(key)
            return False, why
        self.state, self.msg, self.at, self.key = 'working', '', time.time(), str(key)
        # Its own thread rather than the page's background helper: this lives at module level, and what it
        # has to report lands in the state block below rather than in a toast.
        threading.Thread(target=self._work, args=(addr, stop), daemon=True).start()
        return True, ('asking it to stop' if stop else
                      'connecting to it - the radar pauses for a few seconds while this happens')

    def _work(self, addr, stop):
        was = self.radar.running()
        gatt = None
        try:
            self.radar.stop()                      # BlueZ cannot connect while the raw scan is on
            time.sleep(1.0)
            gatt = fmlib.DbusGatt()
            gatt.start()
            end = time.time() + 12                 # wait for BlueZ to see the tag itself
            while time.time() < end and addr not in gatt.seen():
                time.sleep(0.5)
            r = fmlib.beep(gatt, addr, stop=stop, log=(txlib.log if txlib is not None else None))
            self.state, self.msg = ('done' if r.get('ok') else 'failed'), r.get('words') or ''
        except Exception as exc:                   # a refusal or a D-Bus fault: say it, never a traceback
            self.state = 'failed'
            self.msg = str(exc)[:200] or type(exc).__name__
        finally:
            self.at = time.time()
            if gatt is not None:
                try:
                    gatt.stop()
                except Exception:
                    pass
            if was:
                time.sleep(0.5)
                self.radar.start()
        return self.msg


# ---------------------------------------------------------------- the wardrive survey: what was heard, and where

WD_SCAN_SECS = 12                 # while surveying, ask the listener for a passive Wi-Fi scan this often
WD_FIX_SECS = 2                   # ...and take the GPS's fix this often


class Wardrive:
    """The survey: every network and Bluetooth device the radar's listener hears, written down with the position it
    was heard at. It adds no radio of its own - the hearing is the same PASSIVE listener - and it transmits nothing.

    It is not a view. Once it is on it keeps going while you walk the site, whichever screen is open, and it holds
    the listener up (Radar.watch) rather than stopping when the Wardrive screen is closed. The one thing it needs
    that no other screen does is a GPS fix: without one it counts what it hears and writes nothing, and says so.
    """

    def __init__(self, radar, gps_fn):
        self.radar, self.gps_fn = radar, gps_fn
        self.on, self.survey, self.last = False, None, None
        self.err, self.started = '', 0.0
        threading.Thread(target=self.loop, daemon=True).start()

    def kit_info(self):
        """The metadata line's values, read off this kit rather than invented."""
        try:
            rel = os.uname().release
        except OSError:
            rel = ''
        return {'app': 'Spectral', 'model': read('/proc/device-tree/model') or 'uConsole', 'release': rel,
                'device': 'uconsole', 'display': '1280x480', 'board': 'cm4', 'brand': 'ClockworkPi'}

    def start(self):
        if wdlib is None:
            return False, 'the survey is not installed on this kit'
        if self.on:
            return True, 'the survey is already running'
        if not os.path.exists(PRESENCE):
            return False, 'the presence listener is not installed, so there is nothing to hear with'
        try:
            self.survey = wdlib.Survey(kit=self.kit_info())
        except Exception as exc:                      # a bad path or a full card: say so rather than half-starting
            self.err = str(exc)[:140]
            return False, 'the survey could not start: %s' % self.err
        self.err, self.started, self.on = '', time.time(), True
        self.radar.wd, self.radar.wd_scan = self, 0.0
        self.radar.start()
        g = wdlib.fix_of(self.gps_fn())
        return True, ('survey on: listening, and writing down what it hears' if g else
                      'survey on: listening. Nothing is written down until the GPS has a fix')

    def stop(self):
        if not self.on:
            return True, 'the survey is not running'
        self.on = False
        s, self.survey = self.survey, None
        self.radar.wd = None
        if s is None:
            return True, 'survey off'
        snap = s.snapshot()
        words = s.words()
        s.close()
        self.last = {'at': round(time.time()), 'secs': snap['secs'], 'counts': snap['counts'],
                     'rows': snap['rows'], 'file': snap['file'] if snap['rows'] else '',
                     'bytes': snap['bytes'], 'words': words}
        return True, 'survey off: ' + words

    def heard(self, o):
        """One line from the presence listener, forwarded by Radar.reader.

        This is called from the radar's own reader thread, so it must NEVER raise: an exception here killed that
        thread the first time it was wired up, and the radar went blank with it. Everything is caught.
        """
        s = self.survey
        if not self.on or s is None:
            return False
        try:
            return s.heard(o)
        except Exception as exc:                      # one odd line must not take the radar's reader with it
            self.err = str(exc)[:140]
            return False

    def loop(self):
        while True:
            time.sleep(WD_FIX_SECS)
            s = self.survey
            if not self.on or s is None:
                continue
            try:
                s.gps(self.gps_fn())
            except Exception as exc:                  # the survey must never stop the page server
                self.err = str(exc)[:140]

    def brief(self):
        """The small block that is always in the state: enough for the Wi-Fi screen's row."""
        b = {'ok': wdlib is not None, 'on': self.on, 'err': self.err, 'last': self.last}
        s = self.survey
        if self.on and s is not None:
            c = s.counts()
            b.update(secs=round(time.time() - self.started), rows=s.log.rows,
                     wifi=c['wifi'], ble=c['ble'], placed=c['placed'], fix=s.have_fix())
        return b

    def snapshot(self):
        """The Wardrive screen's own block: the devices, the track and the file."""
        s = self.survey
        if not self.on or s is None:
            g = wdlib.fix_of(self.gps_fn()) if wdlib is not None else None
            return {'on': False, 'ok': wdlib is not None, 'err': self.err, 'last': self.last, 'fix': g,
                     'dir': wdlib.DIR if wdlib is not None else '', 'step_m': wdlib.STEP_M if wdlib else 0}
        d = s.snapshot()
        d.update(ok=True, err=self.err or d.get('err') or '', last=self.last, dir=wdlib.DIR,
                 step_m=wdlib.STEP_M, listening=self.radar.running(), info=self.radar.info)
        # The maker, from the address prefix, using the same list the radar uses. Two devices can share the last
        # two bytes, so without this the list shows the same four digits twice - and the maker is the more useful
        # half anyway: it says whose kit is in the car park.
        if radardetail is not None:
            try:
                radardetail.oui('00:00:00')                # the list is read once, outside the loop
                for e in d.get('devs') or []:
                    p = e.get('p') or ''
                    e['mk'] = ('private address' if len(p) > 1 and int(p[1], 16) & 2
                               else short_maker(radardetail.oui(p) or '') or '')
            except Exception:                              # no maker list on this kit: the rows just lose a word
                pass
        return d


# ---------------------------------------------------------------- police, fire and EMS near the kit (the Police screen)

LASTFIX = os.path.expanduser('~/.local/state/digi-radio/last-fix.json')   # the GPS's last fix (0.01 deg), kit only


def measure(freqs, rt, gain='49.6', timeout=45):
    """rtl_power over the spans the frequencies fall in: each one's level over its hop's noise floor, in dB."""
    fs = sorted(set(round(f, 5) for f in freqs))
    spans, cur = [], [fs[0]]
    for f in fs[1:]:
        if f - cur[0] > 10.0 or f - cur[-1] > 2.0:
            spans.append(cur)
            cur = [f]
        else:
            cur.append(f)
    spans.append(cur)
    levels, out = {}, os.path.join(rt, 'ps-check.csv')
    for sp in spans:
        lo, hi = sp[0] - 0.15, sp[-1] + 0.15
        if hi - lo < 1.2:
            c = (lo + hi) / 2
            lo, hi = c - 0.6, c + 0.6
        try:
            os.unlink(out)
        except OSError:
            pass
        r = run(['rtl_power', '-f', '%.4fM:%.4fM:6.25k' % (lo, hi), '-g', gain, '-i', '1', '-1', '-c', '0.25', out], timeout)
        if r is None or r.returncode != 0 or not os.path.exists(out):
            raise RuntimeError('the SDR did not answer (rtl_power): %s' % ((r.stderr if r else '') or 'timed out').strip()[-80:])
        rows = []
        for line in open(out, errors='replace'):
            p = [x.strip() for x in line.split(',')]
            try:
                rows.append((float(p[2]), float(p[3]), float(p[4]), [float(v) for v in p[6:] if v not in ('', 'nan')]))
            except (ValueError, IndexError):
                continue
        for f in sp:
            hz = f * 1e6
            for h_lo, h_hi, step, vals in rows:
                if h_lo <= hz < h_hi and vals:
                    i = int((hz - h_lo) / step)
                    lvl = max(vals[max(0, i - 1):i + 2] or [min(vals)])
                    levels[f] = round(lvl - statistics.median(vals), 1)
                    break
    return levels


class PsNear:
    """The Police screen's lists: P25 sites and analog channels near the kit, and the on-air check."""

    def __init__(self, rt):
        self.rt, self.lock = rt, threading.Lock()
        self.near = psnear.Near() if psnear is not None and psnear.Near().available() else None
        self.opts = {'analog_mi': 25.0, 'p25_mi': 50.0, 'scope': 'core'}
        self.cache, self.index, self.chans, self.digital = None, {}, [], []
        self.check = {'state': 'idle', 'msg': '', 't': 0.0}
        self.levels = {}
        self.last = None
        try:
            j = json.load(open(LASTFIX))
            self.last = (float(j['lat']), float(j['lon']), float(j['t']))
        except (OSError, ValueError, KeyError, TypeError):
            pass

    def save_fix(self, lat, lon):
        lat, lon = round(lat, 2), round(lon, 2)            # about 1 km: enough for the lists
        if self.last and (lat, lon) == self.last[:2] and time.time() - self.last[2] < 3600:
            return
        self.last = (lat, lon, time.time())
        try:
            os.makedirs(os.path.dirname(LASTFIX), exist_ok=True)
            with open(LASTFIX + '.tmp', 'w') as f:
                json.dump({'lat': lat, 'lon': lon, 't': round(self.last[2])}, f)
            os.replace(LASTFIX + '.tmp', LASTFIX)
        except OSError:
            pass

    def position(self, gps):
        if gps and (gps.get('mode') or 0) >= 2 and gps.get('lat') is not None:
            self.save_fix(gps['lat'], gps['lon'])
            return gps['lat'], gps['lon'], 'gps', 0
        if self.last:
            return self.last[0], self.last[1], 'last', time.time() - self.last[2]
        return None                          # no fixed place to fall back on: the screens wait for a GPS fix

    def snapshot(self, kit):
        if self.near is None:
            return {'installed': False}
        kit = kit or {}
        gps, rails = kit.get('gps'), kit.get('rails') or {}
        pos = self.position(gps)
        if pos is None:
            return {'installed': True, 'nopos': True, 'src': 'none', 'age': 0, 'place': '', 'gps_on': bool(rails.get('GPS')),
                    'fix': (gps or {}).get('mode') or 0, 'sats': (gps or {}).get('sats'), 'opts': dict(self.opts), 'p25': [],
                    'analog': [], 'digital': [], 'hidden': 0, 'hidden_digital': 0, 'source': '', 'check': dict(self.check)}
        lat, lon, src, age = pos
        key = (round(lat, 2), round(lon, 2), self.opts['analog_mi'], self.opts['p25_mi'], self.opts['scope'])
        with self.lock:
            if not self.cache or self.cache[0] != key:
                r = self.near.query(lat, lon, **self.opts)
                r['place'] = self.near.place(lat, lon)
                self.cache = (key, r)
                self.index = {c['key']: c for c in r['p25']}
                self.chans = r['analog']
                self.digital = r.get('digital') or []
            r, lv = self.cache[1], dict(self.levels)
        p25 = [{'key': c['key'], 'mi': c['mi'], 'name': c['name'], 'city': c['city'], 'towers': c['towers'], 'n': len(c['freqs']),
                'kind': c['kind'], 'heard': max(lv.get(f, -99.0) for f in c['freqs']) if any(f in lv for f in c['freqs']) else None}
               for c in r['p25']]
        analog = [{k: c[k] for k in ('mhz', 'mi', 'name', 'city', 'cat', 'nat', 'others')} for c in r['analog']]
        digital = [{k: c[k] for k in ('mhz', 'mi', 'name', 'city', 'cat', 'modes', 'analog', 'trunked', 'others')}
                   for c in r.get('digital') or []]
        return {'installed': True, 'src': src, 'age': round(age), 'place': r.get('place') or '', 'gps_on': bool(rails.get('GPS')),
                'fix': (gps or {}).get('mode') or 0, 'sats': (gps or {}).get('sats'), 'opts': dict(self.opts), 'p25': p25,
                'analog': analog, 'digital': digital, 'hidden': r.get('hidden', 0), 'hidden_digital': r.get('hidden_digital', 0),
                'source': r.get('source', ''), 'check': dict(self.check)}

    def dv_row(self, i):
        """Row i of the digital list, if it is one this kit can listen to: (MHz, name), or (None, why not)."""
        with self.lock:
            rows = list(self.digital)
        if not 0 <= i < len(rows):
            return None, 'that channel is no longer in the list'
        c = rows[i]
        if 'dmr' not in c['modes']:
            return None, 'that licence says NXDN, which this kit has no decoder for'
        return c['mhz'], c['name']

    def site(self, key):
        """A P25 row's frequencies (the strongest first when measured) and its name."""
        with self.lock:
            c = self.index.get(key)
            if not c:
                return None, None
            lv = self.levels
            fs = sorted(c['freqs'], key=lambda f: -lv.get(f, -99.0)) if any(f in lv for f in c['freqs']) else list(c['freqs'])
            return fs, c['name']

    def run_check(self, freqs, digi_radio, env):
        """Measure which of these frequencies are on the air (stops whatever uses the SDR first)."""
        self.check = {'state': 'running', 'msg': 'stopping the radio, then listening to %d frequencies' % len(freqs), 't': time.time()}
        try:
            run([digi_radio, 'quiet'], 40)
            levels = measure(freqs, self.rt)
            with self.lock:
                self.levels.update(levels)
            on = sum(1 for v in levels.values() if v >= 8)
            self.check = {'state': 'done', 'msg': '%d of %d frequencies on the air' % (on, len(levels)), 't': time.time()}
            return levels
        except Exception as exc:
            self.check = {'state': 'failed', 'msg': str(exc)[:120], 't': time.time()}
            raise

    def group(self):
        """The analog list as the receiver's 'ps' group."""
        b = self.band()
        return {'id': 'ps', 'name': b['label'][:40], 'kind': 'list',
                'items': [{'n': l, 'f': int(round(f * 1e6)), 'm': 'nfm'} for f, l in b['ch']]}

    def band(self):
        """The analog list as a Listen band ('ps')."""
        with self.lock:
            chans = list(self.chans)
            place = self.cache[1].get('place') if self.cache else ''
        ch = [[c['mhz'], ((c['nat'] + ' · ') if c['nat'] else '') + c['name'] + (' · %s' % c['city'] if c['city'] and c['city'] not in c['name'] else '')]
              for c in chans]
        return {'label': 'Police, fire, EMS near %s' % (place or 'here'), 'mode': 'nfm', 'sql': 10, 'gain': 40, 'def': 0,
                'ch': [[f, l[:48]] for f, l in ch]}


# ---------------------------------------------------------------- P25 calls (from OP25's own web interface)

class P25:
    """Reads OP25 once a second while it runs and keeps a list of calls. Never keeps radio unit IDs."""

    def __init__(self, port, tags_file):
        self.url, self.tags_file = 'http://127.0.0.1:%d/' % port, tags_file
        self.cur, self.calls, self.err, self.last, self.chan = None, [], None, 0.0, None
        self.groups = {}                         # talkgroup -> how many of its calls were clear, how many encrypted
        self.heard = 0.0                         # the last answer from OP25
        self.lock = threading.Lock()

    def ask(self, cmds):
        req = urllib.request.Request(self.url, data=json.dumps(cmds).encode(), method='POST',
                                     headers={'Content-Type': 'application/json'})
        with urllib.request.urlopen(req, timeout=2) as r:
            return json.loads(r.read().decode('utf-8', 'replace') or '[]')

    def poll(self):
        now = time.time()
        if now - self.last < 0.9:
            return
        self.last = now
        try:
            msgs = self.ask([{'command': 'update', 'arg1': 0, 'arg2': int(self.chan or 0)}])
            self.err, self.heard = None, now
        except Exception as exc:
            self.err = 'OP25 does not answer (%s)' % str(exc)[:80]
            return
        for m in msgs if isinstance(msgs, list) else []:
            if not isinstance(m, dict) or m.get('json_type') != 'channel_update':
                continue
            chans = m.get('channels') or []
            if not chans:
                continue
            c = m.get(str(chans[0])) or {}
            self.chan = c.get('msgqid', chans[0])         # OP25 wants the channel's message queue id back
            tgid = c.get('tgid')
            with self.lock:
                last = self.calls[-1] if self.calls else None
                if tgid:
                    cur = {'tgid': tgid, 'tag': c.get('tag') or '', 'enc': bool(c.get('encrypted')),
                           'emergency': bool(c.get('emergency')), 'hold': c.get('hold_tgid') or 0,
                           'freq': c.get('freq'), 'system': c.get('system') or ''}
                    if not last or last['tgid'] != tgid or last.get('end'):
                        if last and not last.get('end'):
                            last['end'] = now
                        self.calls.append({'t0': now, 'tgid': tgid, 'tag': cur['tag'], 'enc': cur['enc']})
                        del self.calls[:-MAX_CALLS]
                        g = self.groups.setdefault(tgid, {'tgid': tgid, 'tag': '', 'clear': 0, 'enc': 0, 'last': now})
                        g['enc' if cur['enc'] else 'clear'] += 1
                        g['tag'], g['last'] = cur['tag'] or g['tag'], now
                        if len(self.groups) > MAX_GROUPS:              # the ones not heard for longest go first
                            for k in sorted(self.groups, key=lambda k: self.groups[k]['last'])[:len(self.groups) - MAX_GROUPS]:
                                del self.groups[k]
                    elif cur['enc'] and not last.get('enc'):
                        # the same call, and OP25 has now learned it is encrypted (the flag comes a moment after
                        # the grant): it was never a clear call, so it is not counted as one
                        last['enc'] = True
                        g = self.groups.get(tgid)
                        if g and g['clear'] > 0:
                            g['clear'] -= 1
                            g['enc'] += 1
                    self.cur = cur
                else:
                    if last and not last.get('end'):
                        last['end'] = now
                    hold = c.get('hold_tgid') or 0
                    self.cur = {'tgid': None, 'hold': hold, 'system': c.get('system') or '', 'freq': c.get('freq')}

    def command(self, what):
        if self.chan is None:
            return 'OP25 is not following a system yet'
        cur = self.cur or {}
        if what == 'hold':
            arg = cur.get('tgid') or 0
            if not arg:
                return 'nothing to hold: no call right now'
        elif what == 'release':
            arg = 0
        elif what == 'skip':
            arg = 0
        else:
            return 'unknown'
        try:
            self.ask([{'command': 'hold' if what in ('hold', 'release') else 'skip', 'arg1': int(arg),
                       'arg2': int(self.chan)}])
        except Exception as exc:
            return 'OP25 did not take it (%s)' % str(exc)[:60]
        return {'hold': 'holding talkgroup %s' % arg, 'release': 'hold released', 'skip': 'call skipped'}[what]

    def snapshot(self):
        self.poll()
        now = time.time()
        with self.lock:
            calls = [dict(c, dur=max(0, round((c.get('end') or self.heard or now) - c['t0'])))
                     for c in self.calls[-MAX_CALLS:]][::-1]
            groups = sorted((dict(g, last=round(g['last'])) for g in self.groups.values()), key=lambda g: -g['last'])
            return {'err': self.err, 'cur': self.cur, 'calls': calls, 'groups': groups}

    def reset(self):
        with self.lock:
            self.cur, self.calls, self.err, self.chan, self.groups = None, [], None, None, {}


# ---------------------------------------------------------------- one DMR channel (OP25 with Spectral's own gate in it)

class Dv:
    """What the gate inside OP25 says about the one DMR channel being listened to. Never keeps radio unit IDs.

    The gate (share/dv/dmrgate.py, loaded into OP25 by tk_digidmr.py) decides which timeslot may be heard and writes
    what it knows to a small file. This only READS that file for the screen, and writes the one-character file that
    asks for "slot 1 only" or "slot 2 only" - a choice that can narrow what the gate allows and cannot widen it. The
    file is not trusted any further than that: it is checked field by field, and a stale one is said to be stale.
    """
    STATES = ('idle', 'clear', 'encrypted', 'not-standard', 'waiting')

    def __init__(self, rt):
        self.state, self.wantf = os.path.join(rt, 'dv.json'), os.path.join(rt, 'dv.want')

    def want(self, n):
        """Ask for timeslot 1 or 2 only, or either (0)."""
        if type(n) is not int or n not in (0, 1, 2):
            return False
        try:
            with open(self.wantf + '.tmp', 'w') as f:
                f.write(str(n))
            os.replace(self.wantf + '.tmp', self.wantf)
        except OSError:
            return False
        return True

    @staticmethod
    def _int(v, lo, hi):
        return v if isinstance(v, int) and not isinstance(v, bool) and lo <= v <= hi else None

    def snapshot(self):
        now = time.time()
        try:
            with open(self.state, encoding='utf-8') as f:
                j = json.load(f)
            rx = j['rx'][0]
            t = float(j['t'])
        except (OSError, ValueError, KeyError, IndexError, TypeError):
            return {'ok': False, 'err': 'the DMR gate has not said anything yet', 'slots': [], 'calls': [], 'groups': []}
        age = now - t
        out = {'ok': age < 4.0 and not j.get('dead'), 'age': round(age, 1), 'sync': rx.get('sync') is True,
               'cc': self._int(rx.get('cc'), 0, 15), 'may': self._int(rx.get('mask'), 0, 3) or 0,
               'voiced': self._int(rx.get('sent'), 0, 2) or 0, 'want': self._int(rx.get('want'), 0, 2) or 0,
               'errors': self._int(j.get('errors'), 0, 10 ** 9) or 0, 'err': str(j.get('error') or '')[:200],
               'p25': j.get('p25') is True, 'slots': [], 'calls': [], 'groups': []}
        if j.get('dead'):
            out['err'] = out['err'] or 'the gate could not set the slot mask, so OP25 was stopped'
        elif age >= 4.0:
            out['err'] = 'the DMR gate stopped answering %d s ago' % round(age)
        for sl in (rx.get('slots') or [])[:2]:
            if not isinstance(sl, dict) or sl.get('state') not in self.STATES or self._int(sl.get('slot'), 1, 2) is None:
                continue
            out['slots'].append({'slot': self._int(sl.get('slot'), 1, 2), 'state': sl['state'],
                                 'tg': None if sl.get('kind') == 'unit' else self._int(sl.get('tg'), 0, 0xFFFFFF),
                                 'kind': 'unit' if sl.get('kind') == 'unit' else 'group' if sl.get('kind') == 'group' else '',
                                 'emergency': sl.get('emergency') is True, 'why': str(sl.get('why') or '')[:200],
                                 'alg': self._int(sl.get('alg'), 0, 255), 'key': self._int(sl.get('key'), 0, 255),
                                 'secs': self._int(sl.get('secs'), 0, 10 ** 7) or 0})
        for c in (rx.get('calls') or [])[:MAX_CALLS]:
            if not isinstance(c, dict) or c.get('what') not in ('clear', 'enc', 'other'):
                continue
            unit = c.get('kind') == 'unit'           # a unit-to-unit call has no address: the gate reads none
            tg = None if unit else self._int(c.get('tg'), 0, 0xFFFFFF)
            if (tg is None and not unit) or not isinstance(c.get('t0'), (int, float)):
                continue
            out['calls'].append({'t0': float(c['t0']), 'slot': self._int(c.get('slot'), 1, 2), 'tg': tg,
                                 'kind': 'unit' if unit else 'group', 'what': c['what'],
                                 'emergency': c.get('emergency') is True, 'live': c.get('live') is True,
                                 'dur': self._int(c.get('dur'), 0, 10 ** 7) or 0})
        for g in (rx.get('groups') or [])[:MAX_GROUPS]:
            if not isinstance(g, dict):
                continue
            tg = self._int(g.get('tg'), 0, 0xFFFFFF)     # no number at all: every unit-to-unit call together
            if tg is None and g.get('tg') is not None:
                continue
            out['groups'].append({'tg': tg, 'clear': self._int(g.get('clear'), 0, 10 ** 6) or 0,
                                  'enc': self._int(g.get('enc'), 0, 10 ** 6) or 0,
                                  'other': self._int(g.get('other'), 0, 10 ** 6) or 0,
                                  'last': self._int(g.get('last'), 0, 10 ** 11) or 0})
        return out


# ---------------------------------------------------------------- the Network screen

class Net:
    """The links, the running scan and the newest case of a link. A scan runs in a program of its own
    (netscan.py), which keeps the rules, so it goes on when this server is replaced."""

    def __init__(self, env, share):
        self.env, self.share, self.memo, self.asked = env, share, {}, (0.0, '')

    def cached(self, key, ttl, fn):
        t, v = self.memo.get(key, (0.0, None))
        if time.time() - t >= ttl:
            v = fn()
            self.memo[key] = (time.time(), v)
        return v

    def forget(self):
        self.memo = {}

    def links(self):
        return self.cached('links', 3, netscan.links)

    def link(self, iface):
        ls = self.links()
        return next((l for l in ls if l['iface'] == iface), ls[0] if ls else None)

    def run(self):
        st = netscan.status()
        t, kind = self.asked
        if time.time() - t < 5 and (not st or st.get('started', 0) < t - 1):     # asked for, not started yet
            return {'state': 'running', 'kind': kind, 'label': 'starting', 'task': '', 'pct': 0, 'step': 0, 'steps': 0}
        return st

    def brief(self):
        st = self.run()
        if not st or st.get('state') != 'running':
            return None
        return {k: st.get(k) for k in ('kind', 'pct', 'step', 'steps')}

    def case_dir(self, link):
        return self.cached(('case', link['iface'], link['net']), 4, lambda: netscan.find_case(link)[:2])

    def summary(self, d):
        try:
            m = os.path.getmtime(os.path.join(d, 'summary.json'))
        except OSError:
            return None
        return self.cached(('sum', d, m), 3600, lambda: netscan.jload(os.path.join(d, 'summary.json')))

    def never(self):
        def read():
            try:
                return len(netscan.read_never()), None
            except netscan.Refused as exc:
                return 0, str(exc)
        return self.cached('never', 20, read)

    def state(self, iface):
        ls = self.links()
        link = self.link(iface)
        n, nerr = self.never()
        out = {'links': [{k: l[k] for k in ('iface', 'kind', 'label', 'name', 'net', 'scope', 'capped', 'size', 'addr', 'gw')} for l in ls],
               'sel': link['iface'] if link else None, 'run': self.run(), 'vault': netscan.vault_state(),
               'held': len(glob.glob(os.path.join(netscan.rtdir(), 'cases', '*'))), 'never': n, 'never_err': nerr,
               'lab': os.path.exists('/sys/class/net/' + netscan.LAB_IF) if os.path.exists(RANGE_TOOL) else None,
               'rate': [netscan.RATE, netscan.RATE_GENTLE], 'max_deep': netscan.MAX_DEEP, 'case': None}
        if link:
            d, where = self.case_dir(link)
            s = self.summary(d) if d else None
            if s:
                out['case'] = {'id': s.get('id'), 'where': where, 'rev': s.get('rev'), 'counts': s.get('counts'),
                               'updated': s.get('updated')}
        return out

    def case(self, iface):
        link = self.link(iface)
        d = self.case_dir(link)[0] if link and link['iface'] == iface else None
        s = self.summary(d) if d else None
        if not s:
            return None
        s = dict(s)
        if s.get('others'):
            s['others'] = dict(s['others'], answering=[dict(a, words=netreport.inside_words(a)) for a in s['others'].get('answering', [])])
        s['runs'] = [{k: r.get(k) for k in ('kind', 'started', 'ended', 'state', 'err', 'notes', 'targets')} for r in s.get('runs', [])]
        return s

    def dev(self, iface, ip):
        link = self.link(iface)
        d = self.case_dir(link)[0] if link and link['iface'] == iface else None
        if not d:
            return None
        try:
            m = os.path.getmtime(os.path.join(d, 'profiles.json'))
        except OSError:
            return None
        profs = self.cached(('prof', d, m), 3600, lambda: netscan.jload(os.path.join(d, 'profiles.json'), []))
        p = next((p for p in profs if p['ip'] == ip), None)
        if not p:
            return None
        p = dict(p, ports=[dict(q, scripts={k: v[:500] for k, v in q.get('scripts', {}).items()}) for q in p['ports']])
        return p

    def report(self, iface, write=False):
        link = self.link(iface)
        d = self.case_dir(link)[0] if link and link['iface'] == iface else None
        if not d:
            return None
        return netreport.write(d) if write else netreport.body(d)

    def start(self, a):
        """Check what the page asks for, then hand it to netscan.py, which checks again and keeps the rules."""
        kind, iface = a.get('kind'), a.get('iface')
        if kind not in netscan.KINDS or not isinstance(iface, str) or not re.fullmatch(r'[A-Za-z0-9_.:-]{1,15}', iface):
            return False, 'unknown scan'
        if netscan.scan_pid():
            return False, 'a scan is running: stop it first'
        cmd = [sys.executable, os.path.join(self.share, 'netscan.py'), kind, '--quiet', '--iface', iface]
        if a.get('gentle') is True:
            cmd.append('--gentle')
        try:
            link, never, own = netscan.pick_link(iface), netscan.read_never(), netscan.own_addresses()
            connected = [ipaddress.ip_network(l['net']) for l in self.links()]
            if kind in ('others', 'inside') and a.get('reach') not in (None, 0):
                if a['reach'] not in (1, 2, 3):
                    return False, 'reach is 1 to 3 routers'
                cmd += ['--reach', str(a['reach'])]
            if kind == 'deep':
                t = a.get('targets') or []
                if not isinstance(t, list) or len(t) > netscan.MAX_DEEP:
                    return False, 'at most %d devices in one deep run' % netscan.MAX_DEEP
                d = self.case_dir(link)[0]
                known = {x['ip'] for x in ((self.summary(d) if d else None) or {}).get('devices', []) if x.get('other')}
                cmd += [netscan.check_target(str(ipaddress.IPv4Address(x)), link, never, own, known) for x in t]
            if kind == 'others':
                also = a.get('also') or []
                if not isinstance(also, list) or len(also) > 8:
                    return False, 'at most 8 extra ranges'
                for x in also:
                    cmd += ['--also', str(netscan.check_subnet(str(ipaddress.IPv4Network(x, strict=False)), connected))]
            if kind == 'inside':
                cmd.append(str(netscan.check_subnet(str(ipaddress.IPv4Network(a.get('range'), strict=False)), connected)))
        except netscan.Refused as exc:
            return False, str(exc)
        except (ValueError, TypeError):
            return False, 'that is not an address or range'
        spawn(cmd, self.env, os.path.join(netscan.rtdir(), 'run.log'))
        self.asked = (time.time(), kind)
        self.forget()
        return True, 'starting the %s scan' % {'others': 'other-networks', 'inside': 'look-inside'}.get(kind, kind)


# ---------------------------------------------------------------- the sniffers (Wi-Fi screen; lab only)

class Sniff:
    """The state of digi-sniff (a root daemon that runs airodump-ng or tcpdump and only listens), Kismet's, and the
    newest saved capture. Starting and stopping go through sudo -n; settings go to the daemon's own socket."""

    def __init__(self):
        self.memo = {}
        self.starting = 0.0                              # a start was asked for and is under way (monitor mode first)

    def cached(self, key, ttl, fn):
        t, v = self.memo.get(key, (0.0, None))
        if time.time() - t >= ttl:
            v = fn()
            self.memo[key] = (time.time(), v)
        return v

    def raw(self):
        try:
            with open(os.path.join(SNIFF_RUN, 'state.json'), 'rb') as f:
                return f.read()
        except OSError:
            return None

    def running(self):
        try:
            pid = int(open(os.path.join(SNIFF_RUN, 'pid')).read().split()[0])
            with open('/proc/%d/cmdline' % pid, 'rb') as f:
                return b'wifisniff' in f.read()
        except (OSError, ValueError, IndexError):
            return False

    def brief(self):
        b = self.raw()
        try:
            s = json.loads(b) if b else None
        except ValueError:
            s = None
        f = self.saved()
        out = {'running': False, 'kismet': self.kismet(), 'starting': time.time() - self.starting < 20,
               'saved': os.path.basename(f) if f else None}
        if s:
            out.update({k: s.get(k) for k in ('mode', 'started', 't', 'saving', 'file', 'where', 'size', 'msg', 'err',
                                              'counts', 'packets', 'pps', 'iface', 'band', 'channel')})
            out['running'] = bool(s.get('running')) and self.running()
        return out

    def kismet(self, fresh=False):
        if fresh:
            self.memo.pop('kismet', None)
        return self.cached('kismet', 3, lambda: bool(out_of(['pgrep', '-x', 'kismet']).strip()))

    def saved(self, fresh=False):
        if fresh:
            self.memo.pop('saved', None)
        def newest():
            best = (0.0, None)
            for d in (os.path.join(digiconf.user_home(), 'job', 'sniff'), os.path.join(SNIFF_RUN, 'saved')):
                for f in glob.glob(os.path.join(d, '*.cap')) + glob.glob(os.path.join(d, '*.pcap')):
                    try:
                        st = os.stat(f)
                    except OSError:
                        continue
                    if st.st_size > 24 and st.st_mtime > best[0]:
                        best = (st.st_mtime, f)
            return best[1]
        return self.cached('saved', 5, newest)

    def send(self, obj):
        s = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
        try:
            s.sendto(json.dumps(obj).encode(), os.path.join(SNIFF_RUN, 'ctl.sock'))
            return True
        except OSError:
            return False
        finally:
            s.close()


# ---------------------------------------------------------------- the server

class SoundTap:
    """One reader of the receiver's UDP sound stream, fanned out to whatever wants it.

    The receiver sends its sound to exactly one destination, so this owns that destination and hands the samples
    on: the MP3 stream a browser listens to, the Morse decoder, and whatever comes next. It asks the receiver to
    start streaming when the first consumer appears and to stop when the last one goes, so nothing is sent over
    the loopback when nobody is listening.
    """

    def __init__(self, lsend, port=AUDIO_PORT):
        self.lsend = lsend
        self.port = int(port)
        self.lock = threading.Lock()
        self.consumers = {}                                # name -> fn(bytes)
        self.sock = None
        self.thread = None
        self.packets = 0
        self.last = 0.0

    def add(self, name, fn):
        """Register a consumer. Returns False if the socket could not be opened."""
        with self.lock:
            self.consumers[name] = fn
            if self.sock is None and not self._start():
                self.consumers.pop(name, None)
                return False
            return True

    def remove(self, name):
        with self.lock:
            self.consumers.pop(name, None)
            if not self.consumers:
                self._stop()

    def names(self):
        with self.lock:
            return sorted(self.consumers)

    def _start(self):
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 1 << 20)
            s.bind(('127.0.0.1', self.port))
            s.settimeout(0.5)
        except OSError:
            return False
        self.sock = s
        self.packets = 0
        self.thread = threading.Thread(target=self._read, args=(s,), daemon=True)
        self.thread.start()
        self.lsend({'cmd': 'stream', 'dest': '127.0.0.1:%d' % self.port})     # the receiver starts sending
        return True

    def _stop(self):
        self.lsend({'cmd': 'stream', 'dest': None})                           # ...and stops
        s, self.sock = self.sock, None
        if s:
            try:
                s.close()
            except OSError:
                pass

    def _read(self, s):
        while True:
            try:
                pkt = s.recv(65536)
            except socket.timeout:
                if self.sock is not s:
                    break
                continue
            except OSError:
                break
            if self.sock is not s:
                break
            self.packets += 1
            self.last = time.time()
            with self.lock:
                fns = list(self.consumers.items())
            for name, fn in fns:
                try:
                    fn(pkt)
                except Exception:                      # a bad consumer must not take the sound down
                    self.remove(name)

    def live(self):
        return self.sock is not None and time.time() - self.last < 3.0

    def nudge(self):
        """Ask the receiver for its sound again: one that was started after the first ask does not know."""
        if self.sock is not None:
            self.lsend({'cmd': 'stream', 'dest': '127.0.0.1:%d' % self.port})


class MorseRx:
    """The Morse decoder, reading the receiver's sound through the tap (Mayhem's Morse RX).

    It decodes whatever the receiver is tuned to, so it needs no radio of its own and takes nothing away from
    the operator listening. The text is held in memory for the screen and is not written anywhere.
    """

    def __init__(self, tap):
        self.tap = tap
        self.lock = threading.Lock()
        self.dec = None
        self.tone = None                               # None: find the note; a number: the operator's CW pitch
        self.started = 0.0
        self.last_pkt = 0.0

    def on(self, tone=None):
        if cwrx is None:
            return False, 'cwrx.py is not on this kit'
        with self.lock:
            self.tone = tone
            self.dec = cwrx.Decoder(tone=tone)
            self.started = time.time()
        if not self.tap.add('morse', self._feed):
            with self.lock:
                self.dec = None
            return False, 'the sound could not be read (port %d busy?)' % self.tap.port
        return True, "decoding Morse from the receiver's sound"

    def off(self):
        self.tap.remove('morse')
        with self.lock:
            self.dec = None
        return True, 'Morse decoding off'

    def clear(self):
        with self.lock:
            if self.dec is not None:
                self.dec.text = ''
                self.dec.chars = 0
        return True, ''

    def _feed(self, pkt):
        with self.lock:
            d = self.dec
            self.last_pkt = time.time()
        if d is not None:
            d.feed(pkt)

    def _idle_flush(self):
        """The sound has stopped (the receiver was stopped, or something else took its stream): finish the
        character in hand rather than leaving it half-read on the screen for ever."""
        with self.lock:
            d = self.dec
            quiet = bool(self.last_pkt) and time.time() - self.last_pkt > 1.5
        if d is not None and quiet and (d.sym or d.pending):
            d.flush()

    def state(self):
        self._idle_flush()
        with self.lock:
            d = self.dec
        if d is None:
            return {'on': False, 'tone': self.tone}
        st = dict(d.state(), on=True, fixed=self.tone is not None, stream=self.tap.live(),
                  since=round(time.time() - self.started, 1))
        return st


class HfData:
    """FT8, FT4 and WSPR off the receiver's sound, decoded by WSJT-X's own jt9 and wsprd (see share/hfdata.py).

    The same shape as MorseRx and WeatherWatch above, and for the same reason: it reads the ONE sound tap
    rather than opening a radio, so the operator can still listen to the band while it decodes. That is the
    whole point of it existing - `Listen -> Apps` already launches WSJT-X, which works and takes the radio.

    A mode change rebuilds the decoder, because the slot length is the mode. Receive only: hfdata has no
    transmit path and this adds none.
    """

    def __init__(self, tap, where=None):
        self.tap = tap
        self.where = where or (lambda: None)           # what the receiver is tuned to, MHz
        self.lock = threading.Lock()
        self.dec = None
        self.mode = hfdata.DEFAULT_MODE if hfdata else 'ft8'
        self.started = 0.0

    def on(self, mode=None):
        if hfdata is None:
            return False, 'hfdata.py is not on this kit (it needs numpy)'
        mode = str(mode or self.mode).lower()
        if mode not in hfdata.MODES:
            return False, 'no such mode: %s' % mode
        missing = hfdata.which(hfdata.MODES[mode]['argv'][0])
        if missing is None:
            return False, '%s is not installed - it comes with wsjt-x' % hfdata.MODES[mode]['argv'][0]
        with self.lock:
            self.mode = mode
            self.dec = hfdata.Decoder(mode, where=self.where)
            self.started = time.time()
        if not self.tap.add('hf', self._feed):
            with self.lock:
                self.dec = None
            return False, 'the sound could not be read (port %d busy?)' % self.tap.port
        return True, 'decoding %s from the receiver-s sound' % hfdata.MODES[mode]['name']

    def off(self):
        self.tap.remove('hf')
        with self.lock:
            self.dec = None
        return True, 'HF data decoding off'

    def _feed(self, pkt):
        with self.lock:
            d = self.dec
        if d is not None:
            d.feed(pkt)

    def state(self, mhz=None, rx_mode=None):
        with self.lock:
            d, mode, started = self.dec, self.mode, self.started
        have = hfdata is not None
        out = {'have': have, 'on': d is not None, 'mode': mode,
               'modes': hfdata.modes() if have else [],
               'hearing': d is not None and self.tap.live(),
               'since': round(time.time() - started, 1) if d is not None else None,
               'why_not': hfdata.why_not(mode, mhz, rx_mode) if have else 'hfdata.py is not on this kit'}
        if d is not None:
            out.update(d.state(mhz))
        return out


DSC_VHF = 156.525                        # ITU-R M.493 channel 70, the VHF DSC calling channel


class DscWatch:
    """Maritime DSC on channel 70, read off the receiver's sound (see share/dscrx.py).

    The same shape as MorseRx and WeatherWatch: it reads the ONE sound tap and takes nothing away, so the
    operator can listen to channel 70 while it decodes. Like the weather watch it is advisory about the
    frequency rather than gated on it - being tuned somewhere else is a thing to SAY, not a reason to refuse,
    which is the lesson the owner-nearby gate taught on the tracker beep.
    """

    def __init__(self, tap, where=None):
        self.tap = tap
        self.where = where or (lambda: None)
        self.lock = threading.Lock()
        self.dec = None
        self.started = 0.0
        self.calls = []                                # every call heard this run, newest last

    def on(self):
        if dscrx is None:
            return False, 'dscrx.py is not on this kit (it needs numpy)'
        with self.lock:
            try:
                self.dec = dscrx.Decoder(on_call=self._call)
            except RuntimeError as exc:
                return False, str(exc)
            self.started = time.time()
        if not self.tap.add('dsc', self._feed):
            with self.lock:
                self.dec = None
            return False, 'the sound could not be read (port %d busy?)' % self.tap.port
        return True, 'watching channel 70 for DSC calls'

    def off(self):
        self.tap.remove('dsc')
        with self.lock:
            self.dec = None
        return True, 'DSC watch off'

    def _feed(self, pkt):
        with self.lock:
            d = self.dec
        if d is not None:
            d.feed(pkt)

    def _call(self, call):
        with self.lock:
            self.calls.append(call)
            self.calls = self.calls[-40:]

    def state(self, mhz=None, rx_mode=None):
        with self.lock:
            d, calls, started = self.dec, list(self.calls), self.started
        tuned = mhz is not None and abs(float(mhz) - DSC_VHF) < 0.005
        why = None
        if dscrx is None:
            why = 'dscrx.py is not on this kit'
        elif mhz is None:
            why = 'the receiver is not running'
        elif not tuned:
            why = 'DSC calling is on channel 70, %.3f MHz: the receiver is on %.3f MHz' % (DSC_VHF, float(mhz))
        elif rx_mode and rx_mode.lower() != 'nfm':
            why = 'channel 70 is narrow FM: the receiver is in %s' % rx_mode.upper()
        out = {'have': dscrx is not None, 'on': d is not None, 'channel': DSC_VHF, 'tuned': tuned,
               'hearing': d is not None and self.tap.live(), 'why_not': why,
               'since': round(time.time() - started, 1) if d is not None else None,
               'distress': sum(1 for c in calls if c.get('distress')),
               'calls': calls[-10:][::-1]}
        if d is not None:
            st = d.state()
            out['level'] = st.get('level')
            out['phased'] = st.get('phased')
        return out


HD_IQ_RATE = 1488375          # nrsc5 assumes exactly this and cannot be told another


class HdRadio:
    """HD Radio (NRSC-5) off an FM station, decoded by nrsc5 (see share/hdradio.py).

    HD Radio lives in the RF either side of the analogue carrier, not in the sound, so unlike every other
    decoder on this page it cannot work off the sound tap. There are two ways to give it what it needs and
    this class prefers the first:

    THE TEE. digirx writes the raw IQ it is already receiving to a FIFO (`digirx -I`), nrsc5 reads that, and
    the receiver never lets go of the dongle. Analogue audio, RDS and the HD metadata all come off the same
    samples at once. It costs two things, both arranged by digi-listen's `iqtee` command: the dongle runs at
    1.488 MS/s because nrsc5 assumes that rate, and it sits dead on the station because nrsc5 wants the
    carrier at DC, which puts the RTL's DC spike on the carrier -- measured at about 2 dB of audio level on
    104.1, and nothing worse.

    BORROWING, when the tee cannot be had -- the flowgraph is up, or it is not wide FM, or there is no
    receiver running. nrsc5 opens the dongle itself and the radio goes quiet. Then this class remembers
    where the receiver was and hands it back to the caller as `restore_to`, because a borrowed radio that is
    not returned is job 266's lesson.
    """

    IQ_NAME = 'hd-iq.fifo'

    def __init__(self, where=None, tee=None, iq_path=None):
        self.where = where or (lambda: None)
        self.tee = tee                                 # tee(path, on) -> (ok, why): asks the receiver to tee
        self.iq_path = iq_path
        self.lock = threading.Lock()
        self.rdr = None
        self.restore_to = None                         # (MHz, mode) the receiver was on, for putting it back

    def on(self, mhz, mode='wfm', program=None, borrow=None):
        """Start, preferring the tee. `borrow` is called only if the tee cannot be had, and is what gives the
        dongle up; it returns True when the radio has been freed."""
        if hdradio is None:
            return False, 'hdradio.py is not on this kit'
        with self.lock:
            if self.rdr is not None:
                return False, 'HD Radio is already running'

            if self.tee is not None and self.iq_path:
                r = hdradio.Reader(mhz, program=int(program or 0), iq=self.iq_path)
                # ORDER, and it is not a detail. Three steps, and nrsc5 goes in the middle:
                #
                #   1. open the read end, because the receiver's write-open is non-blocking and fails
                #      outright if nobody is reading yet;
                #   2. START NRSC5, so something is draining the FIFO before anything fills it;
                #   3. only then tell the receiver to tee.
                #
                # Starting nrsc5 last looked harmless and was not: confirming the tee means polling the
                # receiver's state file for up to six seconds, and through all of it digirx was writing
                # 2.84 MB/s into a pipe with no reader. The tee drops rather than stalls, so that is
                # seconds of holes, and nrsc5 then never found sync -- measured as 30% of the samples gone
                # in steady state while nrsc5 sat idle enough to manage 3.2x real time on a file.
                # nrsc5 simply blocks on the empty FIFO until the receiver arrives, which is what wanted.
                ok, why = r.open_fifo()
                if ok:
                    ok, why = r.start()
                if ok:
                    ok, why = self.tee(self.iq_path, True, HD_IQ_RATE)
                    if ok:
                        self.rdr = r
                        self.restore_to = None         # nothing was taken, so there is nothing to give back
                        return True, 'reading HD Radio on %.1f MHz from the receiver\'s own IQ' % float(mhz)
                    r.stop()                           # the receiver would not feed it; do not leave it running
                r.close_fifo()
                self.tee(self.iq_path, False, None)
                tee_why = why or 'the receiver could not feed it'

            if borrow is not None and not borrow():
                return False, (tee_why if self.tee is not None and self.iq_path
                               else 'the radio could not be freed')
            r = hdradio.Reader(mhz, program=int(program or 0))
            ok, msg = r.start()
            if not ok:
                return False, msg
            self.rdr = r
            self.restore_to = (float(mhz), str(mode or 'wfm'))
            if self.tee is not None and self.iq_path:
                msg += ' (nrsc5 took the dongle: %s)' % tee_why
        return True, msg

    def off(self):
        with self.lock:
            r, self.rdr = self.rdr, None
        if r is None:
            return True, 'HD Radio was not running'
        ok, msg = r.stop()
        # Stop teeing after the reader is gone, so the receiver's rate and centre go back in that order and
        # never while something is still reading.
        if r.iq and self.tee is not None:
            self.tee(r.iq, False, None)
        return ok, msg

    def state(self, mhz=None):
        with self.lock:
            r = self.rdr
        have = hdradio is not None and hdradio.which() is not None
        out = {'have': have, 'on': r is not None,
               'why_not': hdradio.why_not(mhz) if hdradio is not None else 'hdradio.py is not on this kit',
               'back_to': list(self.restore_to) if self.restore_to else None}
        if r is not None:
            out.update(r.state())
            out['on'] = True                           # the reader's own 'on' is whether the process is alive
        return out


class Datv:
    """Digital amateur television, DVB-S and DVB-S2, off the receiver's own IQ (see share/datvrx.py).

    The same tee HD Radio uses, and never the borrow-and-return fallback: there is no point taking the
    dongle for DATV, because unlike nrsc5 datvrx cannot open one itself. It reads a pipe or nothing.

    Easier on the receiver than HD Radio is, in two ways. datvrx resamples, so the rate the user chose
    stays; and the tee is raw IQ taken before any demodulation, so the WATERFALL KEEPS WORKING while a
    signal is being decoded -- which is what a person actually wants while aiming an antenna at a repeater.

    Receive only. Nothing here keys a transmitter.
    """

    IQ_NAME = 'datv-iq.fifo'
    TS_NAME = 'datv.ts'
    STILLS_NAME = 'datv-stills'

    def __init__(self, where=None, tee=None, iq_path=None, ts_path=None,
                 stills_dir=None):
        self.where = where or (lambda: None)
        self.tee = tee
        self.iq_path = iq_path
        self.ts_path = ts_path
        self.stills_dir = stills_dir
        self.lock = threading.Lock()
        self.rdr = None
        self.last = {}                                 # what was asked for, for the screen

    def on(self, symrate, standard='dvb-s2', fec='3/4', rate=None, rolloff=0.35):
        if datvrx is None:
            return False, 'datvrx.py is not on this kit'
        if self.tee is None or not self.iq_path:
            return False, 'there is no IQ feed to read'
        with self.lock:
            if self.rdr is not None:
                return False, 'DATV is already running'
            r = datvrx.Reader(symrate, standard=standard, fec=fec, iq=self.iq_path,
                              ts_path=self.ts_path, input_rate=rate, rolloff=rolloff,
                              stills_dir=self.stills_dir)
            # Same order as HD Radio and for the same reason: open the read end,
            # start the decoder, and only then tell the receiver to feed it.
            ok, why = r.open_fifo()
            if ok:
                ok, why = r.start()
            if not ok:
                r.close_fifo()
                return False, why
            # No rate is passed: datvrx resamples, so the user keeps theirs.
            teed, tee_why = self.tee(self.iq_path, True, None)
            if not teed:
                r.stop()
                return False, tee_why
            self.rdr = r
            self.last = {'symrate': float(symrate), 'standard': standard, 'fec': fec}
        return True, why

    def off(self):
        with self.lock:
            r, self.rdr = self.rdr, None
        if r is None:
            return True, 'DATV was not running'
        ok, msg = r.stop()
        if self.tee is not None:
            self.tee(self.iq_path, False, None)
        return ok, msg

    def watch(self, on=True):
        """Put the picture on the screen in motion, or take it away again.

        Separate from on/off on purpose: the decode is the useful thing and runs
        without anyone watching, and the player takes the whole screen. Closing
        the player's own window does the same as asking here, so this can find
        it already gone, which is not a fault.
        """
        with self.lock:
            r = self.rdr
        if r is None:
            return False, 'start DATV first: there is nothing to play'
        return r.play() if on else r.unplay()

    def state(self, rate=None):
        with self.lock:
            r = self.rdr
        have = datvrx is not None and datvrx.which() is not None
        out = {'have': have, 'on': r is not None, 'asked': dict(self.last),
               'standards': list(datvrx.STANDARDS) if datvrx else [],
               'fecs': list(datvrx.FECS) if datvrx else [],
               'why_not': (datvrx.why_not(self.last.get('symrate'), rate)
                           if datvrx and self.last.get('symrate') else
                           (None if have else 'datvrx is not installed'))}
        if r is not None:
            out.update(r.state())
            out['on'] = True
        return out


WX_FILE = os.path.expanduser('~/.local/state/digi-radio/wx-alerts.json')   # the alerts heard, and whether to watch
WX_BAND = (162.39, 162.56)                # NOAA Weather Radio's seven channels, MHz


class WeatherWatch:
    """The weather watch: alerts (SAME) read off the receiver's sound while it sits on a weather channel.

    A consumer of the sound tap like the Morse decoder, so it takes no radio of its own: it hears what the
    receiver is tuned to, and says so when that is not a weather channel. The alerts it heard (the header's own
    words: what, which county codes, until when, which station) are kept in a small file so they survive a
    restart, as is whether the watch is on. Receive only.

    `where` says what the receiver is on now (MHz, or None when it is not running). With it the watch decodes the
    sound only while that is a weather channel: off the band no alert can be heard, and decoding the sound
    anyway cost an eighth of one of the kit's processors for as long as the receiver played anything at all
    (measured 13 Dec 2026). The tap itself is kept: taking and dropping it would rebuild the receiver's
    flowgraph, a gap in the sound, at every tune across the band's edge. Without `where` it always decodes.
    """

    BLOCK = 19200                                          # bytes handed to the decoder at once: 0.2 s of sound

    def __init__(self, tap, path=None, where=None):
        self.tap, self.path, self.where = tap, path or WX_FILE, where
        self.lock = threading.Lock()
        self.dec = None
        self.band = True                                   # the receiver is on a weather channel (as last looked)
        self.buf = bytearray()
        self.alerts, self.want = [], False
        self.since = 0.0
        self.opened = 0.0                                  # when the squelch was last open on a weather channel
        self.open_from = 0.0
        self.note = ''                                     # what the search for a station found
        try:
            d = json.load(open(self.path, encoding='utf-8'))
            self.alerts = [a for a in d.get('alerts', []) if isinstance(a, dict) and a.get('expires')][-20:]
            self.want = bool(d.get('watch'))
        except (OSError, ValueError, AttributeError):
            pass
        threading.Thread(target=self._keep, daemon=True).start()
        if self.want:
            self.on()

    def _save(self):
        try:
            os.makedirs(os.path.dirname(self.path), mode=0o700, exist_ok=True)
            fd = os.open(self.path + '.tmp', os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, 'w', encoding='utf-8') as f:
                json.dump({'watch': self.want, 'alerts': self.alerts[-20:]}, f)
            os.replace(self.path + '.tmp', self.path)
        except OSError:
            pass

    def on(self):
        if samerx is None:
            return False, 'samerx.py is not on this kit (it needs numpy)'
        with self.lock:
            self.dec = samerx.Decoder(on_alert=self._alert)
            self.since = time.time()
            self.buf = bytearray()
            self.band = self._on_band()
        if not self.tap.add('wx', self._feed):
            with self.lock:
                self.dec = None
            return False, 'the sound could not be read (port %d busy?)' % self.tap.port
        self.want = True
        self._save()
        return True, 'watching for weather and emergency alerts'

    def off(self):
        self.tap.remove('wx')
        with self.lock:
            self.dec = None
        self.want = False
        self._save()
        return True, 'weather watch off'

    def _on_band(self):
        """The receiver is on a weather channel (or nobody can say: then the sound is decoded regardless)."""
        if self.where is None:
            return True
        try:
            f = self.where()
        except Exception:
            return True
        return f is not None and WX_BAND[0] <= f <= WX_BAND[1]

    def _feed(self, pkt):
        """Off the weather band the sound is dropped unread. On it: the receiver sends 65 small packets a second
        and the decoder's cost is mostly per call, so they are gathered into fifths of a second first (an alert's
        header lasts seconds and is sent three times)."""
        if not self.band:
            return
        with self.lock:
            d = self.dec
            if d is None:
                return
            self.buf += pkt
            if len(self.buf) < self.BLOCK:
                return
            block, self.buf = bytes(self.buf), bytearray()
        d.feed(block)

    def _alert(self, a):
        with self.lock:
            if not any(o.get('raw') == a['raw'] for o in self.alerts):
                self.alerts.append(a)
                del self.alerts[:-20]
        self._save()

    def _keep(self):
        """Once a second: is the receiver on a weather channel? And while the watch is on and no sound comes, ask
        the receiver again every few seconds."""
        n = 0
        while True:
            time.sleep(1)
            n += 1
            self.tick(nudge=n % 5 == 0)

    def tick(self, nudge=False):
        if self.dec is None:
            return
        band = self._on_band()
        if band != self.band:
            with self.lock:                                # coming or going: half a burst from before means nothing
                self.buf = bytearray()
                if self.dec is not None:
                    self.dec = samerx.Decoder(on_alert=self._alert)
            self.band = band
        if nudge and not self.tap.live():
            self.tap.nudge()

    def state(self, freq=None, is_open=False):
        """For the page and for Deckhand. freq: what the receiver is on now (MHz), or None when it is not running;
        is_open: its squelch is open (a station is there). "station" stays true for a minute after the last time."""
        now = time.time()
        tuned = freq is not None and WX_BAND[0] <= freq <= WX_BAND[1]
        if tuned and is_open:                              # a retune opens the squelch for a moment: three seconds
            self.open_from = self.open_from or now          # of it is a station
            if now - self.open_from >= 3:
                self.opened = now
        else:
            self.open_from = 0.0
        with self.lock:
            d, alerts = self.dec, list(self.alerts)
        rank = {'warning': 0, 'watch': 1, 'statement': 2, 'other': 3, 'test': 4}
        active = sorted((a for a in alerts if a.get('expires', 0) > now),
                        key=lambda a: (rank.get(a.get('kind'), 3), -a.get('issued', 0)))
        return {'have': samerx is not None, 'on': d is not None, 'hearing': d is not None and self.tap.live(),
                'tuned': tuned, 'station': tuned and now - self.opened < 60, 'note': self.note,
                'since': round(self.since) if d is not None else None,
                'tone_at': d.tone_at if d is not None else None, 'active': active, 'recent': alerts[-10:][::-1]}


class VorRx:
    """The bearing from a VOR beacon, read off the receiver's AM sound (Mayhem's VOR RX).

    Two consumers of one block of sound: `vorrx` for the bearing, and a `cwrx` decoder with its note set to
    1020 Hz for the station's Morse callsign - which is how a bearing is confirmed to be from the station the
    operator thinks it is. Receive only; nothing here transmits.
    """

    BAND = (108.0, 117.95)                         # the VOR band, for the hint on screen

    def __init__(self, tap):
        self.tap = tap
        self.lock = threading.Lock()
        self.dec = None
        self.ident = None
        self.started = 0.0
        self.last_pkt = 0.0

    def on(self):
        if vorrx is None:
            return False, 'vorrx.py is not on this kit'
        with self.lock:
            self.dec = vorrx.Decoder()
            self.ident = cwrx.Decoder(tone=vorrx.IDENT_TONE) if cwrx is not None else None
            self.started = time.time()
        if not self.tap.add('vor', self._feed):
            with self.lock:
                self.dec = None
            return False, 'the sound could not be read (port %d busy?)' % self.tap.port
        return True, "reading the bearing from the receiver's sound"

    def off(self):
        self.tap.remove('vor')
        with self.lock:
            self.dec, self.ident = None, None
        return True, 'VOR off'

    def _feed(self, pkt):
        with self.lock:
            d, c = self.dec, self.ident
            self.last_pkt = time.time()
        if d is not None:
            d.feed(pkt)
        if c is not None:
            c.feed(pkt)

    def state(self):
        with self.lock:
            d, c = self.dec, self.ident
            quiet = bool(self.last_pkt) and time.time() - self.last_pkt > 1.5
        if c is not None and quiet and (c.sym or c.pending):
            c.flush()                                  # the ident's last letter, when the sound stops
        if d is None:
            return {'on': False, 'band': list(self.BAND)}
        st = dict(d.state(), on=True, band=list(self.BAND),
                  stream=bool(self.last_pkt) and time.time() - self.last_pkt < 3.0,
                  since=round(time.time() - self.started, 1))
        if c is not None:
            st['ident'] = (c.text or '').strip()[-24:]
            st['ident_tone'] = vorrx.IDENT_TONE
        return st


class AudioScope:
    """The receiver's sound as a shape: its level over time, and the audio spectrum.

    This is Mayhem's Time Sink (a trace of amplitude against time) and its gfxEQ (bars across the audio band),
    which are the same measurement looked at two ways - so they are one consumer of the sound tap rather than
    two. Nothing is recorded; the arrays live in memory for as long as the pane is open.
    """
    HIST = 400                                     # envelope points kept: 10 ms each, so four seconds
    STEP = 480                                     # samples an envelope point at 48 kHz (10 ms)
    FFT_N = 2048
    FFT_EVERY = 6000                               # samples between spectrum measurements: eight a second, not
                                                   # one per packet - a consumer that dawdles costs the tap
                                                   # packets, and a dropped packet is a wrong Morse letter
    BANDS = 24                                     # bars, log-spaced across the audio band
    LO, HI = 60.0, 12000.0

    def __init__(self, tap, rate=48000):
        self.tap = tap
        self.rate = rate
        self.lock = threading.Lock()
        self.on_ = False
        self.buf = bytearray()
        self.env = collections.deque(maxlen=self.HIST)
        self.bars = [None] * self.BANDS
        self.peak = None
        self.edges = None
        self.last_pkt = 0.0
        self.fftbuf = collections.deque(maxlen=self.FFT_N)
        self.since_fft = 0

    def on(self):
        with self.lock:
            self.on_ = True
            self.env.clear()
            self.bars = [None] * self.BANDS
            self.peak = None
        if not self.tap.add('scope', self._feed):
            with self.lock:
                self.on_ = False
            return False, 'the sound could not be read (port %d busy?)' % self.tap.port
        return True, "reading the receiver's sound"

    def off(self):
        self.tap.remove('scope')
        with self.lock:
            self.on_ = False
            self.buf = bytearray()
        return True, 'off'

    def _feed(self, pkt):
        try:
            import numpy as np
        except ImportError:
            return
        with self.lock:
            if not self.on_:
                return
            self.last_pkt = time.time()
            self.buf += pkt
            n = len(self.buf) // 2
            take = (n // self.STEP) * self.STEP
            if not take:
                return
            a = np.frombuffer(bytes(self.buf[:take * 2]), dtype='<i2').astype('f4') / 32768.0
            del self.buf[:take * 2]
            blocks = a.reshape(-1, self.STEP)
            rms = np.sqrt((blocks * blocks).mean(axis=1))
            db = 20 * np.log10(np.maximum(rms, 1e-6))
            self.env.extend(float(round(v, 1)) for v in db)
            self.peak = float(round(max(db.max(), self.peak if self.peak is not None else -120.0), 1))
            self.fftbuf.extend(float(v) for v in a[-self.FFT_N:])
            self.since_fft += take
            if len(self.fftbuf) >= self.FFT_N and self.since_fft >= self.FFT_EVERY:
                self.since_fft = 0
                w = np.asarray(self.fftbuf, dtype='f8')
                spec = np.abs(np.fft.rfft((w - w.mean()) * np.hanning(len(w)))) / (len(w) / 2)
                freqs = np.fft.rfftfreq(len(w), 1.0 / self.rate)
                if self.edges is None:
                    self.edges = np.exp(np.linspace(math.log(self.LO), math.log(self.HI), self.BANDS + 1))
                out = []
                for i in range(self.BANDS):
                    m = (freqs >= self.edges[i]) & (freqs < self.edges[i + 1])
                    out.append(round(float(20 * math.log10(max(float(spec[m].max()), 1e-6))), 1) if m.any() else None)
                self.bars = out

    def live(self):
        return bool(self.last_pkt) and time.time() - self.last_pkt < 3.0

    def brief(self):
        with self.lock:
            return {'on': self.on_, 'stream': self.live() if self.on_ else False}

    def data(self):
        with self.lock:
            return {'on': self.on_, 'stream': self.live() if self.on_ else False, 'step_ms': self.STEP * 1000 // self.rate,
                    'env': list(self.env), 'bars': list(self.bars), 'peak': self.peak,
                    'lo': self.LO, 'hi': self.HI, 'bands': self.BANDS}


class AudioHub:
    """Turns the receiver's sound into one MP3 stream (ffmpeg) and fans it out to the browsers listening. The sound
    comes from the tap, so a browser listening and the Morse decoder can run at the same time; ffmpeg runs only
    while at least one browser is connected."""
    def __init__(self, lsend, rt, tap):
        self.lsend = lsend
        self.rt = rt                                       # the runtime dir, to read the receiver's current volume
        self.tap = tap
        self.lock = threading.Lock()
        self.clients = set()                               # a Queue per listening browser
        self.proc = None
        self.saved_vol = None                              # the kit's volume before a browser started listening

    def _kit_quiet(self, on):
        """By default the kit is quiet while a browser is listening over Web Access. The kit's volume is its own
        (device-specific); the stream is tapped before the volume, so muting the kit does not change what the browser
        hears. The volume is saved and restored, so the kit's own setting is left as it was."""
        if on:
            try:
                self.saved_vol = json.load(open(os.path.join(self.rt, 'listen.json'))).get('vol')
            except (OSError, ValueError, AttributeError):
                self.saved_vol = None
            self.lsend({'cmd': 'set', 'k': 'vol', 'v': 0})
        else:
            if self.saved_vol is not None:
                self.lsend({'cmd': 'set', 'k': 'vol', 'v': self.saved_vol})
            self.saved_vol = None

    def add(self):
        with self.lock:
            if not self.clients and not self._start():
                return None
            q = queue.Queue(maxsize=96)                    # ~a few seconds of MP3; oldest dropped if a client stalls
            self.clients.add(q)
            return q

    def remove(self, q):
        with self.lock:
            self.clients.discard(q)
            if not self.clients:
                self._stop()

    def _start(self):
        cmd = [AUDIO_FFMPEG, '-hide_banner', '-loglevel', 'error', '-nostdin',
               '-f', 's16le', '-ar', '48000', '-ac', '1', '-i', 'pipe:0',
               '-c:a', 'libmp3lame', '-b:a', AUDIO_BITRATE, '-f', 'mp3', '-']
        try:
            self.proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        except OSError:
            self.proc = None
            return False
        if not self.tap.add('browser', self._write):          # the receiver starts sending its sound to the tap
            self._kill()
            return False
        self._kit_quiet(True)                                                 # the kit goes quiet while a browser listens
        threading.Thread(target=self._pump, args=(self.proc,), daemon=True).start()
        return True

    def _write(self, pkt):
        """The tap hands over a packet of sound: into ffmpeg's input it goes."""
        p = self.proc
        if p is None or p.stdin is None:
            return
        try:
            p.stdin.write(pkt)
            p.stdin.flush()
        except (BrokenPipeError, ValueError, OSError):
            raise                                   # the tap drops a consumer that raises, which is what we want

    def _kill(self):
        p, self.proc = self.proc, None
        if p:
            for f in (p.stdin, p.stdout):
                try:
                    if f:
                        f.close()
                except OSError:
                    pass
            try:
                p.terminate()
            except OSError:
                pass

    def _pump(self, proc):
        try:
            while True:
                chunk = proc.stdout.read(4096)
                if not chunk:
                    break
                with self.lock:
                    for q in list(self.clients):
                        if q.full():
                            try:
                                q.get_nowait()
                            except queue.Empty:
                                pass
                        try:
                            q.put_nowait(chunk)
                        except queue.Full:
                            pass
        except (OSError, ValueError):
            pass
        finally:
            with self.lock:
                for q in list(self.clients):
                    try:
                        q.put_nowait(None)                 # tell the clients the stream ended
                    except queue.Full:
                        pass

    def _stop(self):
        self._kit_quiet(False)                             # the kit's volume comes back as it was
        self.tap.remove('browser')                         # ...and the receiver stops sending if nothing else wants it
        self._kill()


def tile_fetch(z, x, y):
    """One map tile. A cached tile less than TILE_KEEP_SECS old comes from the disk. An older one is asked about
    again with If-Modified-Since: "not modified" keeps it another week, a new tile replaces it, and if the upstream
    cannot be reached the old one is served. A tile not cached is fetched with a proper User-Agent and cached.
    Returns the PNG bytes, or None if there is none (the kit then serves a blank tile, so the map shows markers on a
    dark background instead of OpenStreetMap's "Access blocked" tiles)."""
    rel = '%d/%d/%d.png' % (z, x, y)
    fp = os.path.join(TILE_CACHE, rel)
    cached, since = None, 0.0
    try:
        with open(fp, 'rb') as fh:
            cached = fh.read()
        since = os.stat(fp).st_mtime
    except OSError:
        pass
    if cached and time.time() - since < TILE_KEEP_SECS:
        return cached
    url = TILE_UPSTREAM.format(z=z, x=x, y=y)
    headers = {'User-Agent': TILE_UA, 'Accept': 'image/png,image/*;q=0.8'}
    if cached:
        headers['If-Modified-Since'] = email.utils.formatdate(since, usegmt=True)
    try:
        with TILE_SEM:
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=8) as r:
                if getattr(r, 'status', 200) != 200:
                    return cached
                if not (r.headers.get('Content-Type', '') or '').startswith('image/'):
                    return cached
                data = r.read(1 << 20)
    except urllib.error.HTTPError as exc:
        if exc.code == 304 and cached:                     # not modified: keep it another week
            try:
                os.utime(fp)
            except OSError:
                pass
        return cached
    except Exception:                                      # any other network error: the old tile if there is one
        return cached
    if not data:
        return cached
    try:
        os.makedirs(os.path.dirname(fp), exist_ok=True)
        tmp = '%s.%d.tmp' % (fp, os.getpid())
        with open(tmp, 'wb') as fh:
            fh.write(data)
        os.replace(tmp, fp)
    except OSError:
        pass
    return data


def serve(state_fn, port, share, leaflet, rt, digi_radio, bands, env, sites, op25_port, op25_tags, browser_dir):
    token = secrets.token_hex(16)
    boot = '%x' % int(time.time() * 1000)        # the page reloads when this changes (a new server, a new token)
    kit, radar, p25 = Kit(), Radar(env), P25(op25_port, op25_tags)
    dv = Dv(rt)                          # the one DMR channel: what the gate inside OP25 says
    mesh = MeshHub(rt, env, share)
    psn = PsNear(rt)                     # the Police screen's lists (GPS, the FCC licence list, the on-air check)

    def radio_idle():                    # nothing on the SDR (a tool's mode with its program gone counts as idle)
        try:
            st = state_fn()
        except Exception:
            return False
        return not st.get('running')

    sat = SatHub(rt, lambda *args: radio(*args), radio_idle, lambda: psn.position(kit.data.get('gps')))
    net = Net(env, share) if netscan else None
    sniff = Sniff()
    wa = WifiAudit()
    wd = Wardrive(radar, lambda: kit.data.get('gps'))      # the survey: the radar's own listener, plus the GPS
    tags = Tags(radar)                                     # making one separated tracker beep
    notes = []                                   # short messages for the page's toast line
    lock = threading.Lock()
    busy = {'p': None, 't': 0.0}                 # the digi-radio command the page started last
    types = {'.html': 'text/html; charset=utf-8', '.js': 'text/javascript', '.css': 'text/css',
             '.png': 'image/png', '.svg': 'image/svg+xml'}
    csp = ("default-src 'self'; img-src 'self' data: https://tile.openstreetmap.org; "
           "style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'; connect-src 'self'; "
           "frame-ancestors 'none'; form-action 'none'")
    allowed_hosts = ('127.0.0.1:%d' % port, 'localhost:%d' % port)
    allowed_origins = ('http://127.0.0.1:%d' % port, 'http://localhost:%d' % port)

    def note(msg):
        with lock:
            notes.append({'t': time.time(), 'm': msg})
            del notes[:-6]
    radar.csi.note = note
    radar.flock.note = note
    radar.tw_note = note                        # a tracker following you is said on whichever screen you are on
    radar.tw_gps = lambda: kit.data.get('gps')  # ...and the places come from the GPS, when it has a fix

    def listen_running():
        try:
            pid = int(open(os.path.join(rt, 'listen.pid')).read())
            return 'digi-listen' in open('/proc/%d/cmdline' % pid).read()
        except (OSError, ValueError):
            return False

    def listening():                    # the receiver runs and the radio is in Listen mode (not a stray one)
        try:
            m = json.load(open(os.path.join(rt, 'mode.json'))).get('mode')
        except (OSError, ValueError, AttributeError):
            m = None
        return m == 'listen' and listen_running()

    def wx_freq():                      # what the receiver is on now, MHz (None: not listening)
        if not listening():
            return None
        try:
            f = json.load(open(os.path.join(rt, 'listen.json'))).get('freq')
            return float(f) if f is not None else None
        except (OSError, ValueError, TypeError, AttributeError):
            return None

    def wx_tuned():
        f = wx_freq()
        return f is not None and WX_BAND[0] <= f <= WX_BAND[1]

    def wx_listen():                    # the receiver's own state file, or {}
        try:
            return json.load(open(os.path.join(rt, 'listen.json')))
        except (OSError, ValueError):
            return {}

    def wx_find(g):
        """The weather channel with a station: each of the list's channels for a few seconds, then the one whose
        squelch opened with the most signal. Where none opens the receiver stays on the strongest, and says so."""
        for _ in range(40):                              # the receiver may still be starting
            if listening():
                break
            time.sleep(0.5)
        else:
            wx.note = 'the receiver did not start'
            return wx.note
        if wx_tuned() and wx_listen().get('open'):
            wx.note = 'a station is on this channel'
            return wx.note
        n = len(g.get('items') or [])
        best = None
        for k in range(n):
            if not lsend({'cmd': 'group', 'g': g, 'i': k}):
                break
            time.sleep(2.0)
            got = []
            for _ in range(4):
                d = wx_listen()
                if isinstance(d.get('level'), (int, float)) and isinstance(d.get('floor'), (int, float)):
                    got.append((bool(d.get('open')), d['level'] - d['floor']))
                time.sleep(0.35)
            if got and (best is None or max(got) > best[0]):
                best = (max(got), k)
        if best is None:
            wx.note = 'the receiver gave no readings'
            return wx.note
        lsend({'cmd': 'group', 'g': g, 'i': best[1]})
        wx.note = ('the strongest station is on channel %d of %d' % (best[1] + 1, n)) if best[0][0] else \
            'no station heard on any of the %d channels (antenna? indoors?)' % n
        return wx.note

    fav = {'doc': None, 'mt': None}             # the favorites file, read again when it changes on disk

    def favs():
        p = rxlib.path()
        try:
            mt = os.path.getmtime(p)
        except OSError:
            mt = None
        if fav['doc'] is None or mt != fav['mt']:
            fav['doc'] = rxlib.load(bands)
            try:
                fav['mt'] = os.path.getmtime(p)
            except OSError:
                fav['mt'] = None
        return fav['doc']

    def rx_group(gid):
        """A group as the receiver takes it: from the favorites, or the nearby police list."""
        if gid == 'ps':
            if psn.near is None:
                return None
            try:
                psn.snapshot(kit.data)             # the list around where the kit is (cached per position)
            except Exception:
                return None
            g = psn.group()
            return g if g and g['items'] else None
        return rxlib.group(favs(), gid)

    def rx_now():
        try:
            return json.load(open(os.path.join(rt, 'listen.json')))
        except (OSError, ValueError):
            return {}

    def rx_resend(gid):
        """The receiver's list changed on disk: send it the group it is using again (it stays tuned where it is)."""
        cur = rx_now()
        if listening() and (cur.get('g') or {}).get('id') == gid:
            g = rx_group(gid)
            if g is not None:
                lsend({'cmd': 'group', 'g': g, 'keep': True})

    player = {'p': None, 'name': None}       # an audio recording playing (pw-cat)

    def recs():
        """The recordings, newest first: name, kind, size, length; and the free space."""
        import wave
        out = []
        try:
            names = [n for n in os.listdir(RECDIR) if REC_NAME.fullmatch(n)]
        except OSError:
            names = []
        names.sort(key=lambda n: -os.path.getmtime(os.path.join(RECDIR, n)))
        for n in names[:300]:
            path = os.path.join(RECDIR, n)
            item = {'name': n, 'kind': 'iq' if n.startswith('baseband_') else 'audio', 'bytes': os.path.getsize(path),
                    't': round(os.path.getmtime(path))}
            try:
                with wave.open(path, 'rb') as w:
                    item.update(rate=w.getframerate(), secs=round(w.getnframes() / float(w.getframerate()), 1))
            except Exception:
                item['secs'] = None
            m = re.search(r'_(\d{5,10})Hz[_.]', n)
            if m:
                item['centre'] = int(m.group(1))
            out.append(item)
        try:
            st = os.statvfs(RECDIR if os.path.isdir(RECDIR) else os.path.expanduser('~'))
            free = st.f_bavail * st.f_frsize
        except OSError:
            free = None
        if player['p'] is not None and player['p'].poll() is not None:
            player['p'], player['name'] = None, None
        return {'dir': RECDIR, 'items': out, 'free': free, 'playing': player['name']}

    def rec_path(name):
        if not isinstance(name, str) or not REC_NAME.fullmatch(name):
            return None
        path = os.path.join(RECDIR, name)
        return path if os.path.isfile(path) else None

    def lsend(obj):
        s = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
        try:
            s.sendto(json.dumps(obj).encode(), os.path.join(rt, 'listen.sock'))
            return True
        except OSError:
            return False
        finally:
            s.close()

    selfchk = {'running': False, 'items': [], 'at': 0, 'summary': ''}
    iqr = {'running': False, 'name': '', 'summary': '', 'records': [], 'named': [], 'file': None, 'at': 0,
           'err': ''}
    sigr = {'running': False, 'name': '', 'summary': '', 'pagers': [], 'tones': [], 'mdc': [], 'mdc_err': '',
            'flex': [], 'alerts': [], 'twotone': [], 'file': None, 'at': 0, 'err': ''}
    kiss = {'srv': None, 'check': None}
    beac = {'running': False, 'name': '', 'summary': '', 'beacons': [], 'skipped': [], 'file': None,
            'at': 0, 'err': ''}
    tetr = {'running': False, 'name': '', 'summary': '', 'rows': [], 'signal': {}, 'decoder': None,
            'file': None, 'at': 0, 'err': ''}
    sweep = ookbrute.Sweep() if ookbrute else None    # OOK Brute: the plan that was shown, and how far it has run

    # --- Ham radio (job 427): a transceiver face on the receiver for RX, the streaming key (txstream) for TX.
    # RX reuses the receiver exactly (the 'tune' and 'lcmd' actions); the ham config holds only what a transceiver
    # adds on top - VFO A/B, repeater shift, CTCSS tone, the memory channels, the PTT time-out.
    HAM_CFG = os.path.expanduser('~/.config/digi-radio/ham.json')
    HAM_DEFAULT = {'vfo': 'A', 'a': {'freq': 146520000, 'mode': 'nfm'}, 'b': {'freq': 446000000, 'mode': 'nfm'},
                   'shift': 0, 'tone': 0.0, 'step': 12500, 'max_ptt': 180, 'mems': []}
    HAM_SHIFTS = [0, 600000, -600000, 5000000, -5000000, 1600000, -1600000, 1000000, -1000000]
    HAM_TXMODE = {'nfm': 'fm', 'usb': 'usb', 'lsb': 'lsb', 'cw': 'cw'}       # which RX modes can key up, and as what
    ham = {'cfg': None, 'stream': None, 'reader': None}

    def ham_load():
        if ham['cfg'] is None:
            try:
                ham['cfg'] = dict(HAM_DEFAULT, **json.load(open(HAM_CFG)))
            except (OSError, ValueError):
                ham['cfg'] = dict(HAM_DEFAULT)
        return ham['cfg']

    def ham_save():
        try:
            os.makedirs(os.path.dirname(HAM_CFG), exist_ok=True)
            with open(HAM_CFG + '.tmp', 'w') as f:
                json.dump(ham['cfg'], f)
            os.replace(HAM_CFG + '.tmp', HAM_CFG)
        except OSError:
            pass

    def ham_vfo_now():
        c = ham_load()
        return c['a'] if c.get('vfo', 'A') == 'A' else c['b']

    def ham_tune_rx(freq, mode):
        """Point the receiver at a frequency and mode. When it is already listening, just retune it. When it is
        NOT - the dial is being turned from idle - start it ONCE: a second digi-radio start while the first is
        still coming up makes two processes open the one USB SDR at the same time, each reads no samples, and each
        power-cycles the dongle ('The SDR sent no samples...'), which is the churn stephenbuildsstuff saw. So remember the
        latest place the dial wants, start the receiver only when none is already starting, and let one waiter
        send that place the moment it is listening (the dial may have moved on while it started)."""
        mhz = freq / 1e6
        if listening():
            lsend(dict({'cmd': 'tune', 'mhz': mhz}, **({'m': mode} if mode else {})))
            return
        ham['pending'] = (freq, mode)
        if not starting():
            radio('listen', 'tune', '%.5f' % mhz, *([mode] if mode else []))
        ham_catchup()

    def ham_catchup():
        """One waiter at a time: once the receiver is listening, tune it to the latest place the dial asked for."""
        if ham.get('catchup'):
            return
        ham['catchup'] = True

        def wait():
            try:
                for _ in range(80):                    # up to ~40 s (the SDR may power-cycle once on the way up)
                    if listening():
                        pend = ham.get('pending')
                        if pend:
                            f, m = pend
                            lsend(dict({'cmd': 'tune', 'mhz': f / 1e6}, **({'m': m} if m else {})))
                        return
                    time.sleep(0.5)
            finally:
                ham['catchup'] = False
        threading.Thread(target=wait, daemon=True).start()

    def ham_smeter(level):
        """The receiver's level (dB over the noise floor) as S-units: about 6 dB an S-unit, S9 near the top."""
        if level is None:
            return 0, None
        s = max(0.0, min(12.0, float(level) / 6.0))
        return round(s, 1), round(float(level), 1)

    def ham_state():
        c = ham_load()
        cur = rx_now() if listening() else {}
        v = ham_vfo_now()
        freq = int(cur['f']) if cur.get('f') else v['freq']
        mode = cur.get('mode') or v['mode']
        s, lvl = ham_smeter(cur.get('level'))
        txdevs = txlib.tx_devices_cached() if txlib else []
        pst = ham['stream'].state() if ham['stream'] else {'on': False}
        band = (txlib.band_of(freq / 1e6) or '').replace('amateur ', '') if txlib else ''
        return {'vfo': c.get('vfo', 'A'), 'vfos': True, 'freq': freq, 'mode': mode, 'band': band,
                's': s, 'sdbm': None, 'level': lvl, 'shift': c.get('shift', 0), 'tone': c.get('tone', 0.0),
                'step': c.get('step') or cur.get('step') or 12500, 'sql': cur.get('sql'), 'vol': None if cur.get('vol') is None else int(cur.get('vol') * 100),
                'radio_rx': cur.get('dev') or None, 'radio_tx': (txdevs[0]['label'] if txdevs else None),
                'tx_mode': HAM_TXMODE.get(mode), 'max_ptt': c.get('max_ptt', 180),
                'mems': c.get('mems', []), 'ptt': pst, 'rx': listening(), 'chirp': ham_chirp_files()}

    def ham_ptt_stop():
        if ham['reader'] is not None:
            try:
                ham['reader'].stop()
            except Exception:
                pass
            ham['reader'] = None

    HAM_FILE_DIRS = ('Notes', 'Documents', 'Downloads', '')      # where a CHIRP .csv dropped into Files can live

    def ham_chirp_files():
        """The .csv files sitting in the Files areas, newest first - what the card's CHIRP import offers to load.
        Asked for with every state (once a second, on every screen), so the folders are listed at most every 5 s."""
        t, names = ham.get('chirp_seen', (0.0, []))
        if time.time() - t < 5.0:
            return names
        names = ham_chirp_scan()
        ham['chirp_seen'] = (time.time(), names)
        return names

    def ham_chirp_scan():
        home = getattr(digifiles, 'HOME', digiconf.user_home()) if digifiles else digiconf.user_home()
        seen, out = set(), []
        for d in HAM_FILE_DIRS:
            try:
                entries = os.scandir(os.path.join(home, d))
            except OSError:
                continue
            for e in entries:
                if e.name.lower().endswith('.csv') and e.name not in seen:
                    try:
                        out.append((e.stat().st_mtime, e.name))
                        seen.add(e.name)
                    except OSError:
                        pass
        out.sort(reverse=True)
        return [n for _, n in out[:40]]

    def ham_chirp_import(name):
        """Load a CHIRP .csv the operator put in Files. CHIRP's own column names; standard FM/SSB/CW modes, the
        duplex and offset become the repeater shift, the CTCSS tone its tone. Returns how many channels, or -1."""
        import csv as _csv
        nm = os.path.basename(str(name or ''))
        if not nm.lower().endswith('.csv'):
            return -1
        home = getattr(digifiles, 'HOME', digiconf.user_home()) if digifiles else digiconf.user_home()
        cand = [os.path.join(home, d, nm) for d in HAM_FILE_DIRS]
        path = next((p for p in cand if os.path.isfile(p)), None)
        if path is None:
            return -1
        MODE = {'FM': 'nfm', 'NFM': 'nfm', 'WFM': 'wfm', 'AM': 'am', 'USB': 'usb', 'LSB': 'lsb', 'CW': 'cw'}
        try:
            rows = list(_csv.DictReader(open(path, newline='', encoding='utf-8', errors='replace')))
        except (OSError, ValueError):
            return -1
        c = ham_load()
        mems, n = c.setdefault('mems', []), 0
        for r in rows:
            try:
                fr = float(r.get('Frequency') or 0)
                if not 0.5 <= fr <= 1766:
                    continue
                mode = MODE.get((r.get('Mode') or 'FM').upper().strip(), 'nfm')
                dup = (r.get('Duplex') or '').strip()
                off = float(r.get('Offset') or 0) * 1e6
                shift = int(off) if dup == '+' else -int(off) if dup == '-' else 0
                tonef = float(r.get('rToneFreq') or 0) if (r.get('Tone') or '').strip() in ('Tone', 'TSQL') else 0.0
                if not (math.isfinite(tonef) and tonef >= 0):
                    tonef = 0.0
                mems.append({'name': (r.get('Name') or '').strip()[:20] or ('%.4f' % fr), 'freq': int(round(fr * 1e6)),
                             'mode': mode, 'shift': shift, 'tone': tonef})
                n += 1
            except (ValueError, TypeError, OverflowError):   # OverflowError: an offset or frequency of "inf"
                continue
        c['mems'] = mems[:200]
        ham_save()
        return n

    def run_iqread(path, name):
        """Read a raw recording back as a remote, in the background: a long one takes a while, and the screen
        should stay alive while it does."""
        def go():
            try:
                r = iqread.read(path)
                with lock:
                    iqr.update(records=r['records'], named=r['named'], summary=r['summary'], file=r['file'],
                               err='')
            except Exception as exc:
                said = iqread.Refused if iqread else Exception
                with lock:
                    iqr.update(records=[], named=[], file=None,
                               err=str(exc)[:160] if isinstance(exc, said) else
                               'the read did not finish: %s' % str(exc)[:110],
                               summary='')
            finally:
                with lock:
                    iqr['running'] = False
                    iqr['at'] = time.time()
        with lock:
            if iqr['running']:
                return False, 'a recording is already being read'
            iqr.update(running=True, name=name, records=[], named=[], summary='', file=None, err='')
        threading.Thread(target=go, daemon=True).start()
        return True, 'reading %s' % name

    def run_signals(path, name):
        """Read a recording for pager traffic and tone signalling, in the background.

        Eleven decoders over a three-minute recording is a second or two, not instant, and the screen stays
        alive while it runs - the same shape as reading one back as a remote.
        """
        def go():
            try:
                # the same demodulated audio, read again for MDC-1200: the expensive half is turning a
                # megasample recording into audio, so signalling.py hands it over before throwing it away
                r = siglib.signals_in(path, also=((lambda info: read_mdc_audio(info['path']))
                                                 if mdclib is not None else None))
                with lock:
                    sigr.update(pagers=r['pagers'], tones=r['tones'], mdc=(r.get('also') or []),
                                mdc_err=(r.get('also_err') or ''), flex=(r.get('flex') or []),
                                alerts=(r.get('alerts') or []), twotone=(r.get('twotone') or []),
                                summary=r['summary'], file=r['file'], err='')
            except Exception as exc:
                said = siglib.Refused if siglib else Exception
                with lock:
                    sigr.update(pagers=[], tones=[], mdc=[], mdc_err='', flex=[], alerts=[], twotone=[],
                                file=None, summary='',
                                err=str(exc)[:160] if isinstance(exc, said) else
                                'the read did not finish: %s' % str(exc)[:110])
            finally:
                with lock:
                    sigr['running'] = False
                    sigr['at'] = time.time()
        with lock:
            if sigr['running']:
                return False, 'a recording is already being read'
            sigr.update(running=True, name=name, pagers=[], tones=[], mdc=[], mdc_err='', flex=[],
                        alerts=[], twotone=[], summary='', file=None, err='')
        threading.Thread(target=go, daemon=True).start()
        return True, 'reading %s for pagers and signalling' % name

    def read_mdc_audio(wav, limit=12):
        """MDC-1200 bursts in a demodulated recording: which unit keyed up, and what it said.

        A burst is a sixth of a second, so a long recording is walked a window at a time and the search
        starts again just past each one found. Receive only: the unit numbers go on the screen and nowhere
        else, the same rule as the beacon reader.
        """
        np = mdclib._np()
        # what demod_recording leaves behind is RAW signed 16-bit at signalling.AUDIO_RATE, because that is
        # what multimon-ng reads - not a wav. Opening it as one is how this came back empty the first time.
        a = np.fromfile(wav, dtype='<i2').astype(np.float64) / 32768.0
        rate = siglib.AUDIO_RATE
        step = int(rate * 2.0)
        over = int(rate * 0.5)                           # a burst straddling a boundary must still be seen
        out, at = [], 0
        while at < len(a) and len(out) < int(limit):
            window = a[at:at + step + over]
            if len(window) < rate // 8:
                break
            for f in mdclib.read_frames(window, rate, limit=int(limit) - len(out)):
                f = dict(f)
                where = at + int(f.get('at') or 0)
                # the overlap means one burst can be read twice: the same unit at the same moment is the
                # same burst, not a radio keying up twice
                if any(g['unit'] == f['unit'] and abs(g['_at'] - where) < rate * 0.3 for g in out):
                    continue
                f['_at'] = where
                f['secs'] = round(where / float(rate), 1)
                f['words'] = mdclib.describe(f)
                out.append(f)
            at += step
        for f in out:
            f.pop('_at', None)
        return out

    def run_beacons(path, name):
        """Read a recording for 406 MHz distress beacons, in the background. Receive only; nothing saved."""
        def go():
            try:
                r = epirb.beacons_in(path)
                with lock:
                    beac.update(beacons=r['beacons'], skipped=r['skipped'], summary=r['summary'],
                                file=r['file'], err='')
            except Exception as exc:
                said = epirb.Refused if epirb else Exception
                with lock:
                    beac.update(beacons=[], skipped=[], file=None, summary='',
                                err=str(exc)[:160] if isinstance(exc, said) else
                                'the read did not finish: %s' % str(exc)[:110])
            finally:
                with lock:
                    beac['running'] = False
                    beac['at'] = time.time()
        with lock:
            if beac['running']:
                return False, 'a recording is already being read'
            beac.update(running=True, name=name, beacons=[], skipped=[], summary='', file=None, err='')
        threading.Thread(target=go, daemon=True).start()
        return True, 'reading %s for distress beacons' % name

    def run_tetra(path, name):
        """Read a recording for a TETRA downlink, in the background. Receive only, and network metadata
        rather than voice - tetra-kit's recorder, the part that turns speech frames into audio, is not built.

        This is slower than the other readers because the demodulation is ours and it is in Python: the
        channel has to be found, resampled and match-filtered before a decoder sees a single bit. Thirty
        seconds of a megasample-a-second recording is tens of seconds of work, so the screen says so.
        """
        def go():
            try:
                r = tetralib.read_recording(path)
                with lock:
                    tetr.update(rows=r['rows'], signal=r['signal'], decoder=r['decoder'],
                                summary=r['summary'], file=r['file'], err='')
            except Exception as exc:
                said = tetralib.Refused if tetralib else Exception
                with lock:
                    tetr.update(rows=[], signal={}, decoder=None, file=None, summary='',
                                err=str(exc)[:160] if isinstance(exc, said) else
                                'the read did not finish: %s' % str(exc)[:110])
            finally:
                with lock:
                    tetr['running'] = False
                    tetr['at'] = time.time()
        with lock:
            if tetr['running']:
                return False, 'a recording is already being read for TETRA'
            tetr.update(running=True, name=name, rows=[], signal={}, decoder=None, summary='', file=None,
                        err='')
        threading.Thread(target=go, daemon=True).start()
        return True, 'reading %s for TETRA (this one takes a while)' % name

    def run_selfcheck():
        """Run the self-checks in the background, publishing each one as it finishes."""
        def go():
            def report(item):
                with lock:
                    selfchk['items'] = selfchk['items'] + [item]
            try:
                items = selfcheckmod.run_all(report=report)
                with lock:
                    selfchk['items'] = items
                    selfchk['summary'] = selfcheckmod.summary(items)
            except Exception as exc:
                with lock:
                    selfchk['summary'] = 'the self-check did not run: %s' % str(exc)[:90]
            finally:
                with lock:
                    selfchk['running'] = False
                    selfchk['at'] = time.time()
        with lock:
            if selfchk['running']:
                return False, 'it is already running'
            selfchk.update(running=True, items=[], summary='')
        threading.Thread(target=go, daemon=True).start()
        return True, 'checking the radio tools'

    tap = SoundTap(lsend)                                   # the receiver's sound, read once and handed on
    audio = AudioHub(lsend, rt, tap)                        # receiver sound to a browser, on demand (Web Access)
    morse = MorseRx(tap)                                    # Morse read off that same sound (Mayhem's Morse RX)
    wx = WeatherWatch(tap, where=wx_freq)                   # weather and emergency alerts off that same sound
    scope = AudioScope(tap)                                 # the sound as a shape (Time Sink and gfxEQ)
    vor = VorRx(tap)                                        # the bearing from a VOR beacon (Mayhem's VOR RX)
    hf = HfData(tap, where=wx_freq)                         # FT8, FT4 and WSPR off that same sound, via jt9
    def hd_tee(path, on, rate=None):
        """Ask the receiver to tee its raw IQ to `path` (or stop). Returns (ok, why).

        `rate` is for a reader that insists on one -- nrsc5 does, datvrx does not. Passing None leaves the
        receiver at whatever rate the user chose.

        digi-listen answers over a datagram socket with no reply, so this confirms by reading its state file
        rather than by being told: `iq` in listen.json is the path it is teeing to. Waiting is necessary --
        the SDR opens anew, which takes a moment, and digirx needs about that long to come up or not."""
        if not lsend({'cmd': 'iqtee', 'path': path, 'on': bool(on), 'rate': rate}):
            return False, 'the receiver is not listening'
        want = path if on else None
        for _ in range(30):                                  # up to 6 s: an SDR reopen plus digirx starting
            time.sleep(0.2)
            st = wx_listen()
            if (st.get('iq') or None) == want:
                return True, ('the receiver is feeding it' if on else 'the receiver has its band back')
        st = wx_listen()
        why = st.get('err') or st.get('msg') or 'the receiver did not take it up'
        return False, str(why)[:90]

    hd = HdRadio(where=wx_freq, tee=hd_tee,                  # HD Radio off an FM station, via nrsc5
                 iq_path=os.path.join(rt, HdRadio.IQ_NAME))
    datv = Datv(where=wx_freq, tee=hd_tee,                  # digital TV off the same IQ feed, via datvrx
                iq_path=os.path.join(rt, Datv.IQ_NAME),
                ts_path=os.path.join(rt, Datv.TS_NAME),
                stills_dir=os.path.join(rt, Datv.STILLS_NAME))
    dsc = DscWatch(tap, where=wx_freq)                      # maritime DSC on channel 70, off that same sound

    def radio(*args):
        busy['p'] = spawn([digi_radio] + [str(a) for a in args], env, os.path.join(rt, 'hub-%s.log' % args[0]))
        busy['t'] = time.time()

    def starting():
        """A tool the page started is still starting (stopping the others, loading GNU Radio): wait for it."""
        p = busy['p']
        return p is not None and p.poll() is None and time.time() - busy['t'] < 40

    def meshcore_open():
        if out_of(['pgrep', '-u', str(os.getuid()), '-f', 'meshcore_console.main']).strip():
            return 'MeshCore is already open'
        spawn(['setsid', '-f'] + MESHCORE_APP, env)
        return 'opening MeshCore; press Connect in it to use the radio'

    def background(fn, done):
        def job():
            try:
                msg = fn()
            except Exception as exc:
                msg = 'failed: %s' % str(exc)[:100]
            note(done + (': ' + msg if msg else ''))
        threading.Thread(target=job, daemon=True).start()

    def act(a):
        what = a.get('a')
        if not isinstance(what, str) or not what:
            return False, 'that is not an action'
        if what == 'ai_drive_off':                   # the banner's End: Spectral back in its owner's hands
            r = run(['sudo', '-n', DRIVE_TOOL, 'off'], 15)
            if r is not None and r.returncode == 0:
                return True, 'Spectral is back in your hands'
            return False, 'could not end the drive: ' + last_line(r, 'digi-spectral-drive did not run')
        if what in AI_BLOCK and ai_drive():
            return False, 'Claude is operating Spectral, so this stays in your hands: press End on the banner first'
        if what in ('tool', 'p25_start', 'ps_dv', 'listen', 'tune') and starting() and not (what in ('listen', 'tune')
                                                                                  and listen_running()):
            return False, 'still starting the last one: a moment'
        if what == 'tool' and a.get('tool') in ('adsb', 'sensors', 'aprs', 'survey', 'ais', 'remotes'):
            arg = a.get('arg')
            if a['tool'] in ('sensors', 'remotes') and arg is not None:
                if a['tool'] == 'remotes' and subghz is None:
                    return False, 'the Remotes screen needs subghz.py, which is not on this kit'
                # 868.95 (Mode C&T) and 868.3 (Mode S) are Wireless M-Bus, which rtl_433 already decodes
                # (its protocols 104-107) - the meters just need the band and the right sample rate.
                bands = ((433.92, 315.0, 915.0, 868.0, 868.95, 868.3) if a['tool'] == 'sensors'
                         else subghz.BANDS)
                if float(arg) not in bands:
                    return False, 'unknown band for %s' % a['tool']
                radio(a['tool'], arg)
            else:
                radio(a['tool'])
            return True, 'starting'
        if what == 'rec_remote':                         # read a raw recording back as a remote (job 399)
            if iqread is None:
                return False, 'iqread.py is not on this kit'
            name = a.get('name')
            path = rec_path(name)
            if path is None:
                return False, 'that recording is gone'
            cur = rx_now() if listening() else {}
            busy = {((cur.get('rec') or {}).get(k) or {}).get('name') for k in ('audio', 'iq')}
            if name in busy:
                return False, 'it is still being recorded: stop that first'
            try:
                iqread.look(path)                        # refuse now, with a reason, rather than in a thread
            except iqread.Refused as exc:
                return False, str(exc)
            return run_iqread(path, str(name))
        if what in ('kiss_on', 'kiss_off', 'kiss_check'):
            # The endpoint binds the loopback only and is off until it is turned on; a program elsewhere
            # reaches it over Web Access, the same way everything else on this kit is reached.
            if kisstnc is None:
                return False, 'kisstnc.py is not on this kit'
            if what == 'kiss_off':
                if kiss['srv'] is None:
                    return False, 'it is not open'
                return kiss['srv'].stop()
            if what == 'kiss_check':
                if not kisstnc.have_kissutil():
                    return False, 'kissutil is not on this kit, so the endpoint cannot be checked against it'
                try:
                    r = kisstnc.check_kiss(port=int(a.get('port') or 8099))
                except kisstnc.Refused as exc:
                    return False, str(exc)
                kiss['check'] = r
                good = r.get('in_match') and r.get('out_match')
                return True, 'checked the KISS endpoint: %s' % kisstnc.words(r)[:100], \
                       {'kiss': r, 'words': kisstnc.words(r), 'good': bool(good)}
            if kiss['srv'] is None:
                kiss['srv'] = kisstnc.Server(port=int(a.get('port') or kisstnc.PORT))
            return kiss['srv'].start()
        if what == 'kiss_push':
            if kisstnc is None or kiss['srv'] is None or not kiss['srv'].running:
                return False, 'the KISS endpoint is not open'
            try:
                frame = kisstnc.from_tnc2(str(a.get('line') or ''))
            except kisstnc.Refused as exc:
                return False, str(exc)
            n = kiss['srv'].push(frame)
            return True, ('handed it to %d program%s' % (n, '' if n == 1 else 's')) if n else \
                         'nothing is connected to the endpoint'
        if what == 'rec_beacon':                         # a recording read for 406 MHz beacons (job 407)
            if epirb is None:
                return False, 'epirb.py is not on this kit'
            name = a.get('name')
            path = rec_path(name)
            if path is None:
                return False, 'that recording is gone'
            cur = rx_now() if listening() else {}
            busy = {((cur.get('rec') or {}).get(k) or {}).get('name') for k in ('audio', 'iq')}
            if name in busy:
                return False, 'it is still being recorded: stop that first'
            return run_beacons(path, str(name))
        if what == 'rec_signals':                        # a recording read for pagers and signalling (job 402)
            if siglib is None:
                return False, 'signalling.py is not on this kit'
            if not siglib.have_multimon():
                return False, 'multimon-ng is not on this kit, so a recording cannot be read for pagers'
            name = a.get('name')
            path = rec_path(name)
            if path is None:
                return False, 'that recording is gone'
            cur = rx_now() if listening() else {}
            busy = {((cur.get('rec') or {}).get(k) or {}).get('name') for k in ('audio', 'iq')}
            if name in busy:
                return False, 'it is still being recorded: stop that first'
            return run_signals(path, str(name))
        if what == 'keeloq_read':                        # a captured frame's readable fields (job 413)
            if keeloqlib is None:
                return False, 'keeloq.py is not on this kit'
            try:
                r = keeloqlib.read(str(a.get('bits') or ''))
            except Exception as exc:
                said = keeloqlib.Refused if keeloqlib else Exception
                return False, (str(exc)[:140] if isinstance(exc, said)
                               else 'that frame could not be read: %s' % str(exc)[:100])
            return True, keeloqlib.words(r), {'keeloq': r, 'words': keeloqlib.words(r)}
        if what == 'rec_tetra':                          # a recording read for a TETRA downlink (job 409)
            if tetralib is None:
                return False, 'tetra.py is not on this kit'
            name = a.get('name')
            path = rec_path(name)
            if path is None:
                return False, 'that recording is gone'
            cur = rx_now() if listening() else {}
            busy = {((cur.get('rec') or {}).get(k) or {}).get('name') for k in ('audio', 'iq')}
            if name in busy:
                return False, 'it is still being recorded: stop that first'
            return run_tetra(path, str(name))
        if what == 'selfcheck':                          # the kit proving its own tools, on the kit
            if selfcheckmod is None:
                return False, 'selfcheck.py is not on this kit'
            return run_selfcheck()
        if what in ('vor_on', 'vor_off'):                # the bearing from a VOR beacon
            if what == 'vor_off':
                return vor.off()
            if not listening():
                return False, 'start the receiver first: this reads its sound'
            return vor.on()
        if what in ('scope_on', 'scope_off'):            # the sound as a shape (Time Sink, gfxEQ)
            if what == 'scope_off':
                return scope.off()
            if not listening():
                return False, 'start the receiver first: this reads its sound'
            return scope.on()
        if what in ('dsc_on', 'dsc_off'):                 # maritime DSC read off the receiver's sound
            if what == 'dsc_off':
                return dsc.off()
            if not listening():
                return False, 'start the receiver first: this reads its sound'
            ok, msg = dsc.on()
            if ok and a.get('tune', True) and not (wx_freq() and abs(wx_freq() - DSC_VHF) < 0.005):
                radio('listen', 'tune', '%.5f' % DSC_VHF, 'nfm')   # channel 70, where the calling happens
            return ok, msg
        if what in ('hd_on', 'hd_off'):                   # HD Radio: off the receiver's IQ, or by borrowing it
            if what == 'hd_off':
                ok, msg = hd.off()
                back = hd.restore_to                      # set only when the dongle was actually taken
                if back:                                  # put the receiver back where it was, as promised
                    radio('listen', 'tune', '%.5f' % back[0], back[1])
                return ok, msg + (' - receiver back on %.1f MHz' % back[0] if back else '')
            f = wx_freq()
            if f is None:
                return False, 'start the receiver on an FM station first'
            if not hdradio or not hdradio.in_band(f):
                return False, 'HD Radio is on the FM broadcast band: the receiver is on %.3f MHz' % f
            mode = (wx_listen().get('mode') or 'wfm')

            def borrow():
                # Only reached when the tee could not be had. Four seconds is what it took by hand on the
                # kit for the dongle to actually come free; less and nrsc5 finds it still held.
                radio('quiet')
                time.sleep(4)
                return True

            return hd.on(f, mode, a.get('program'), borrow=borrow)
        if what in ('datv_on', 'datv_off'):               # digital TV off the receiver's own IQ
            if what == 'datv_off':
                return datv.off()
            if not listening():
                return False, 'start the receiver on the signal first: this reads its IQ'
            st = wx_listen()
            rate = st.get('rate')
            try:
                sym = float(a.get('symrate') or datv.last.get('symrate') or 0)
            except (TypeError, ValueError):
                sym = 0.0
            if sym <= 0:
                return False, 'choose a symbol rate: DATV does not announce one'
            if rate and sym * 2 > float(rate):
                # Said with both numbers, because the fix is to raise the
                # receiver's rate and the person needs to know how far.
                return False, ('%s needs the receiver sampling at %s or more, and it is at %s'
                               % (datvrx.fmt_sym(sym), datvrx.fmt_sym(sym * 2),
                                  datvrx.fmt_sym(rate)) if datvrx else 'the receiver samples too slowly')
            return datv.on(sym, a.get('standard') or 'dvb-s2',
                           a.get('fec') or '3/4', rate, a.get('rolloff') or 0.35)
        if what in ('datv_watch_on', 'datv_watch_off'):    # the picture in motion, in mpv's own window
            return datv.watch(what == 'datv_watch_on')
        if what in ('hf_on', 'hf_off'):                   # FT8 / FT4 / WSPR read off the receiver's sound
            if what == 'hf_off':
                return hf.off()
            if not listening():
                return False, 'start the receiver first: this reads its sound'
            return hf.on(a.get('mode'))
        if what in ('wx_on', 'wx_off'):                   # the weather watch: alerts read off the receiver's sound
            if what == 'wx_off':
                return wx.off()
            ok, msg = wx.on()
            if ok and a.get('tune', True):
                g = rx_group('noaa')
                if g is not None:
                    if not wx_tuned() and not (listening() and lsend({'cmd': 'group', 'g': g, 'i': None})):
                        radio('listen', 'group', g['id'], 0)
                    background(lambda: wx_find(g), 'Weather watch')
                    msg += '; looking for the strongest NOAA weather channel'
            return ok, msg
        if what in ('cw_on', 'cw_off', 'cw_clear'):      # Morse read off the receiver's sound
            if cwrx is None:
                return False, 'cwrx.py is not on this kit'
            if what == 'cw_off':
                return morse.off()
            if what == 'cw_clear':
                return morse.clear()
            if not listening():
                return False, 'start the receiver first: this reads its sound'
            tone = a.get('tone')
            if tone is not None:
                try:
                    tone = float(tone)
                except (TypeError, ValueError):
                    return False, 'the note has to be a frequency in Hz'
                if not cwrx.TONE_LO <= tone <= cwrx.TONE_HI:
                    return False, 'the note must be between %d and %d Hz' % (cwrx.TONE_LO, cwrx.TONE_HI)
            return morse.on(tone)
        def mode_samples(a):
            """Samples for one of the framed transmit modes, and the frequency they belong on.

            APRS carries its own channel (144.39), because that is part of the mode; the others are told where
            to go and txlib's band guard has the last word either way.
            """
            if txmodes is None:
                raise RuntimeError('txmodes.py is not on this kit')
            kind = a.get('kind')
            # These are audio modes: the widest of them spans 20 kHz, so they are modulated at txmodes.FM_RATE
            # rather than txlib's megasample a second. See the note there - at the higher rate an SSTV picture
            # is 472 MB of samples and it took the page server down with it.
            rate = txmodes.FM_RATE
            if kind == 'aprs':
                info = a.get('info')
                if a.get('lat') is not None and a.get('lon') is not None:
                    info = txmodes.aprs_position(a.get('lat'), a.get('lon'), a.get('symbol') or '/>',
                                                 a.get('comment') or '')
                path = a.get('path') if isinstance(a.get('path'), list) else (
                    [p for p in str(a.get('path') or '').split(',') if p.strip()])
                mhz = txlib.check_band(a.get('mhz') or txmodes.APRS_MHZ)
                iq = txmodes.aprs_iq(a.get('dest') or 'APZDGI', a.get('source'), info, path=path,
                                     rate=rate, dev_hz=float(a.get('dev') or 3000.0))
                return iq, mhz, 'APRS %s>%s%s' % (a.get('source'), a.get('dest') or 'APZDGI',
                                                  (' via ' + ','.join(path)) if path else ''), rate
            if kind == 'rtty':
                mhz = txlib.check_band(a.get('mhz'))
                text = str(a.get('text') or '')[:200]
                iq = txmodes.rtty_iq(text, baud=float(a.get('baud') or txmodes.RTTY_BAUD),
                                     shift=float(a.get('shift') or txmodes.RTTY_SHIFT), rate=rate)
                return iq, mhz, 'RTTY %r at %g baud' % (text[:40], float(a.get('baud') or txmodes.RTTY_BAUD)), rate
            if kind == 'paint':
                half = float(a.get('span') or txmodes.PAINT_SPAN_HZ) / 2.0
                mhz = txlib.check_edges(a.get('mhz'), half, half)   # the picture's edges, not only its centre
                text = str(a.get('text') or '')[:40]
                iq = txmodes.paint_text_iq(text, span_hz=float(a.get('span') or txmodes.PAINT_SPAN_HZ),
                                           secs=float(a.get('secs') or txmodes.PAINT_SECS), rate=rate)
                return iq, mhz, 'painted %r across %g kHz' % (text, float(a.get('span') or
                                                                          txmodes.PAINT_SPAN_HZ) / 1000.0), rate
            if kind == 'sstv':
                mhz = txlib.check_band(a.get('mhz'))
                sub = str(a.get('sstv') or 'martin2')
                text = str(a.get('text') or '')[:16]
                iq = txmodes.sstv_iq(sub, text, rate=rate, dev_hz=float(a.get('dev') or 3000.0),
                                     bars=(a.get('bars') is not False))
                return (iq, mhz, 'SSTV %s, %r, %g s'
                        % (txmodes.SSTV_NAMES.get(sub, sub), text, txmodes.sstv_secs(sub)), rate)
            if kind == 'voice':
                mhz = txlib.check_band(a.get('mhz'))
                path = rec_path(a.get('name'))
                if path is None:
                    raise txmodes.Refused('that recording is gone')
                audio, arate = txmodes.wav_audio(path)
                tone = a.get('ctcss')
                iq = txmodes.voice_iq(audio, arate, ctcss_hz=(tone if tone else None),
                                      dev_hz=float(a.get('dev') or 2500.0), out_rate=rate)
                return iq, mhz, 'FM %s%s' % (a.get('name'),
                                             (' with %g Hz CTCSS' % txmodes.nearest_ctcss(tone)) if tone else
                                             ' (no CTCSS)'), rate
            raise txmodes.Refused('there is no mode called %r' % str(kind)[:20])

        def signal_samples(a):
            """Samples for a selective call, a DTMF sequence or a pager message, and where they belong.

            Every one of these is checked against multimon-ng rather than against our own reading of it - see
            signalling.py, where the tone tables were settled by asking that decoder tone by tone.
            """
            if siglib is None:
                raise RuntimeError('signalling.py is not on this kit')
            kind = a.get('kind')
            rate = txlib.DEFAULT_RATE
            mhz = txlib.check_band(a.get('mhz'))
            dev = float(a.get('dev') or 2500.0)
            if kind == 'selcall':
                std = str(a.get('standard') or '').upper()
                digits = str(a.get('digits') or '')
                air = siglib.selcall_symbols(std, digits)
                iq = siglib.tone_iq(std, digits, rate=rate, dev_hz=dev)
                return iq, mhz, '%s %s%s' % (std, digits, ('' if air == digits else ' (on air %s)' % air)), rate
            if kind == 'dtmf':
                keys = str(a.get('digits') or '')
                return (siglib.dtmf_iq(keys, rate=rate, dev_hz=dev), mhz, 'DTMF %s' % keys, rate)
            if kind == 'pocsag':
                baud = int(a.get('baud') or 1200)
                ric = int(a.get('address') or 0)
                func = int(a.get('function') or 0)
                text = a.get('text')
                digits = a.get('digits')
                bits = siglib.pocsag_bits(ric, func, text=(text if text not in (None, '') else None),
                                          digits=(digits if digits not in (None, '') else None))
                iq = siglib.pocsag_iq(bits, baud=baud, rate=rate)
                body = text if text not in (None, '') else (digits if digits not in (None, '') else '')
                return (iq, mhz, 'POCSAG %d to %d, function %s%s'
                        % (baud, ric, 'ABCD'[func], (', %r' % body) if body else ', no message'), rate)
            if kind == 'mdc':
                if mdclib is None:
                    raise RuntimeError('mdc.py is not on this kit')
                unit = int(a.get('unit') or 0)
                op = int(a.get('op') if a.get('op') not in (None, '') else 0x01)
                arg = int(a.get('arg') if a.get('arg') not in (None, '') else 0x80)
                ex = a.get('extra')
                if isinstance(ex, str):
                    ex = [int(x, 16) for x in ex.replace(',', ' ').split()] or None
                bits = mdclib.frame_bits(op, arg, unit, extra=(tuple(ex) if ex else None),
                                         preamble=int(a.get('preamble') or 2))
                iq = mdclib.iq(bits, rate=rate, dev_hz=dev)
                return (iq, mhz, 'MDC-1200 unit %d, op %02X arg %02X%s'
                        % (unit, op, arg, ' (double)' if ex else ''), rate)
            raise siglib.Refused('there is no signalling called %r' % str(kind)[:20])

        def keeloq_frame(a):
            """One KeeLoq press: whose remote, which button, and which hopping value.

            This does NOT open anything and the screen says so. A receiver checks the hopping half against
            its own counter with a 64-bit manufacturer key that is not in the frame and not derivable from
            captures, so a frame built here is for seeing how a receiver behaves, not for operating a gate.
            The half that IS useful off a capture is the reading: serial, button, battery and repeat.
            """
            if keeloqlib is None:
                raise RuntimeError('keeloq.py is not on this kit')
            te = int(a.get('te') or keeloqlib.TE_US[0])
            mhz = txlib.check_band(a.get('mhz'))
            serial = int(a.get('serial') or 0)
            button = int(a.get('button') or 0)
            hop = int(a.get('hop') or 0)
            got = keeloqlib.for_press(serial, button, hop, te=te,
                                      vlow=1 if a.get('vlow') else 0, rpt=1 if a.get('rpt') else 0)
            got['mhz'] = mhz
            return got

        def secplus_frame(a):
            """One press of a Security+ 1.0 opener: whose remote, which button, and which counter.

            The useful path is a capture: read a press of the client's own remote (Files > Read it as a
            remote), which gives the fixed code and the counter it was on, and send the NEXT press. A typed
            fixed code opens nothing, because the opener was programmed to one particular remote.
            """
            if secpluslib is None:
                raise RuntimeError('secplus.py is not on this kit')
            fixed = a.get('fixed')
            if fixed in (None, ''):
                blank = lambda v, d: d if v in (None, '') else v
                fixed = secpluslib.fixed_from(a.get('remote'), a.get('button') or 'middle',
                                              id0=blank(a.get('id0'), 0), id1=blank(a.get('id1'), 1))
            fixed = int(fixed)
            try:
                counter = int(a.get('counter') or 0)
            except (TypeError, ValueError):
                raise secpluslib.Refused('the counter is a number')
            if a.get('next'):
                counter = secpluslib.bump(counter)
            reps = int(a.get('repeats') or 3)
            mhz = float(a.get('mhz') or secpluslib.MHZ[0])
            if mhz not in secpluslib.MHZ:
                raise secpluslib.Refused('Security+ openers are on %s MHz'
                                         % ' or '.join('%g' % m for m in secpluslib.MHZ))
            lv = secpluslib.for_press(fixed, counter, repeats=reps)
            idn = secpluslib.identity(fixed)
            detail = ('Security+ 1.0 remote %d, %s button, counter %d (on air %d), %d presses'
                      % (idn['remote_id'], idn['button'], counter,
                         secpluslib.rolling_on_air(counter), reps))
            return {'keying': [(bool(on), us * 1e-6) for on, us in lv], 'mhz': txlib.check_band(mhz),
                    'detail': detail, 'identity': idn, 'counter': counter}

        def family_frame(a):
            """A fixed-code family frame: typed, or built from a capture with one named field changed.

            A capture carries its own measured timing, so editing one brings nothing invented with it; a typed
            frame needs a unit, and families.py refuses rather than guessing one it could not read.
            """
            if famlib is None:
                raise RuntimeError('families.py is not on this kit')
            i = a.get('i')
            if i is not None and str(i) != '':
                data = (state_fn() or {}).get('data') or {}
                found = data.get('found') or []
                k = int(i)
                if not 0 <= k < len(found):
                    raise famlib.Unknown('that capture is no longer in the list')
                return famlib.from_capture(found[k], field=(a.get('field') or None),
                                           value=a.get('value'), repeats=a.get('repeats'))
            fields = a.get('fields') if isinstance(a.get('fields'), dict) else None
            return famlib.build(a.get('family'), bits=a.get('bits'), code=a.get('code'), fields=fields,
                                unit_us=a.get('unit'), repeats=a.get('repeats'), mhz=a.get('mhz'))

        if what == 'tx_check':           # what a receiver makes of a frame, before there is a radio to send it
            if txlib is None or txcheck is None:
                return False, 'txcheck.py is not on this kit'
            if not txcheck.have_rtl433():
                return False, 'rtl_433 is not on this kit, so a frame cannot be checked'
            try:
                rate = txlib.DEFAULT_RATE
                kind = a.get('kind')
                if kind == 'brand':
                    if brandlib is None:
                        return False, 'brands.py is not on this kit'
                    fr = brandlib.build(a.get('brand'), a.get('which'),
                                        **({'pin': int(a.get('pin') or 0)} if a.get('pin') is not None else {}))
                    mhz, bits = fr['mhz'], fr['bits']
                    iq = txlib.ook_iq(fr['pulses'], fr['flex'], repeats=int(a.get('repeats') or fr['repeats']), rate=rate)
                    detail = fr['detail']
                elif kind == 'sstv':
                    # EIGHT LINES, not 256, and the audio only - no I/Q at all. Reading a whole picture back
                    # built the samples for a minute of transmission inside this process, and on 1 Dec 2026
                    # the kernel killed the page server for it. Eight lines prove the tones carry the picture
                    # just as well, in a fifth of a second and under two megabytes. The whole-picture read,
                    # and the segment-for-segment comparison against pysstv, are cloud-side tests - pysstv is
                    # not on the kit and the screen says which check is which.
                    sub = str(a.get('sstv') or 'martin2')
                    if sub not in txmodes.SSTV_MODES:
                        return False, 'the modes are %s' % ', '.join(sorted(txmodes.SSTV_MODES))
                    mhz = txlib.check_band(a.get('mhz'))
                    text = str(a.get('text') or '')[:16]
                    LINES = (0, 8)
                    want = txmodes.sstv_card(sub, text, bars=(a.get('bars') is not False))
                    au = txmodes.sstv_audio(sub, pixels=want, lines=LINES)
                    got = txmodes.sstv_read(au, sub, lines=LINES)
                    n = sum(1 for y in range(LINES[0], LINES[1]) for x in range(len(want[0]))
                            if max(abs(got[y][x][c] - want[y][x][c]) for c in range(3)) <= 32)
                    total = (LINES[1] - LINES[0]) * len(want[0])
                    detail = ('SSTV %s, %r, %g s' % (txmodes.SSTV_NAMES[sub], text, txmodes.sstv_secs(sub)))
                    said = ('our own measurement read %d of %d pixels back inside a thirty-second of full '
                            'scale, over the first %d lines' % (n, total, LINES[1] - LINES[0]))
                    return True, 'checked %s: %s' % (detail, said), \
                           {'sstv': {'pixels': total, 'right': n, 'mode': sub, 'lines': LINES[1] - LINES[0],
                                     'match': n >= total * 0.98},
                            'words': said, 'detail': detail}
                elif kind in ('aprs', 'rtty', 'paint', 'voice'):
                    iq, mhz, detail, rate = mode_samples(a)
                    bits = None
                    if kind == 'aprs' and txmodes.have_direwolf():
                        # the real check for this one: direwolf is on this kit, so ask IT what our frame says
                        path = a.get('path') if isinstance(a.get('path'), list) else (
                            [p for p in str(a.get('path') or '').split(',') if p.strip()])
                        info = a.get('info')
                        if a.get('lat') is not None and a.get('lon') is not None:
                            info = txmodes.aprs_position(a.get('lat'), a.get('lon'), a.get('symbol') or '/>',
                                                         a.get('comment') or '')
                        au = txmodes.aprs_audio(a.get('dest') or 'APZDGI', a.get('source'), info, path=path)
                        dw = txmodes.check_aprs(au)
                        return True, 'checked %s: %s' % (detail, txmodes.aprs_words(dw)[:80]), \
                               {'direwolf': dw, 'words': txmodes.aprs_words(dw), 'detail': detail}
                elif kind in ('selcall', 'dtmf', 'pocsag'):
                    # These are checked by multimon-ng, not by the analyser: the whole claim is that a decoder
                    # we did not write reads back the digits or the message we built. MDC-1200 is NOT in this
                    # tuple and must not be: nothing on the kit decodes it, so it has its own branch below.
                    iq, mhz, detail, rate = signal_samples(a)
                    if kind == 'pocsag':
                        r = siglib.check_pocsag(int(a.get('address') or 0), int(a.get('function') or 0),
                                                text=(a.get('text') or None), digits=(a.get('digits') or None),
                                                baud=int(a.get('baud') or 1200), from_iq=True)
                    elif kind == 'dtmf':
                        r = siglib.check_dtmf(str(a.get('digits') or ''))
                    else:
                        r = siglib.check_selcall(str(a.get('standard') or '').upper(),
                                                 str(a.get('digits') or ''))
                    return True, 'checked %s: %s' % (detail, siglib.words(r)[:90]), \
                           {'signal': r, 'words': siglib.words(r), 'detail': detail}
                elif kind == 'mdc':
                    # No multimon decoder for this one and no reference library on the kit, so the check is
                    # the closed loop through the actual signal: build it, modulate it, demodulate it, read
                    # it back, and break bits on purpose to show the correction is doing something. The
                    # comparison against an implementation we did not write was done on the build box, and
                    # mdc.py says exactly what it was.
                    if mdclib is None:
                        return False, 'mdc.py is not on this kit'
                    iq, mhz, detail, rate = signal_samples(a)
                    unit = int(a.get('unit') or 0)
                    op = int(a.get('op') if a.get('op') not in (None, '') else 0x01)
                    arg = int(a.get('arg') if a.get('arg') not in (None, '') else 0x80)
                    bits = mdclib.frame_bits(op, arg, unit, preamble=2)
                    au = mdclib.audio(bits)
                    back = mdclib.read_frames(au, mdclib.AUDIO_RATE)
                    rows = mdclib.self_check()
                    said = ('read back as %s' % mdclib.describe(back[0])) if back else 'read back NOTHING'
                    good = bool(back) and back[0]['unit'] == unit and all(ok for _, ok, _ in rows)
                    return good, 'checked %s: %s' % (detail, said), \
                           {'mdc': [{'case': n, 'ok': bool(k)} for n, k, _ in rows],
                            'read': (back[0] if back else None), 'words': said, 'detail': detail}
                elif kind == 'secplus':
                    # Nothing here can be checked by slicing bits: the identity is transformed on the way out
                    # and the analyser sees only pulses. So the check is rtl_433's own Security+ decoder, and
                    # what it has to report is the exact identity and the exact counter we built.
                    fr = secplus_frame(a)
                    mhz, bits = fr['mhz'], None
                    iq = txlib.keying_iq(fr['keying'], rate=rate)
                    detail = fr['detail']
                    r = txcheck.check(iq, mhz, rate=rate, expect={
                        'model': 'Secplus-v1', 'fixed': fr['identity']['fixed'],
                        'rolling': secpluslib.counter_from_air(
                            secpluslib.rolling_on_air(fr['counter']))})
                    short = 'checked %s: %s' % (detail, 'rtl_433 read it back exactly'
                                                if r.get('named_match') else 'NOT read back as built')
                    return True, short, {'check': r, 'words': txcheck.words(r), 'detail': detail}
                elif kind == 'family':
                    fr = family_frame(a)
                    mhz = txlib.check_band(a.get('mhz') or fr.get('mhz') or 433.92)
                    # what rtl_433's analyser will slice - which for an x1527 family is the INVERSE of the chip's
                    # bits with the closing sync pulse as a 25th bit, not the chip's bits themselves (families.py).
                    bits = fr.get('slices_as') or fr['bits']
                    iq = txlib.ook_iq(fr['pulses'], fr['flex'], repeats=int(a.get('repeats') or fr['repeats']),
                                      rate=rate)
                    detail = fr['detail']
                elif kind == 'frame':
                    mhz = txlib.check_band(a.get('mhz'))
                    flex = {'m': 'OOK_PWM', 's': int(a.get('short', 320)), 'l': int(a.get('long', 960)),
                            'r': int(a.get('short', 320)) * 3 + 4}
                    bits = str(a.get('bits') or '')
                    iq = txlib.ook_iq(txlib.bits_to_pulses(bits, flex), flex,
                                      repeats=int(a.get('repeats', 3)), rate=rate)
                    detail = '%d bits OOK' % len(bits)
                elif kind == 'keeloq':
                    # its own branch rather than the generic tail, because what proves a KeeLoq frame is a
                    # NAMED decoder reading its fields back, not a hex comparison
                    fr = keeloq_frame(a)
                    iq = keeloqlib.iq(fr['bits'], te=fr['te'], repeats=int(a.get('repeats') or 3), rate=rate)
                    r = txcheck.check(iq, fr['mhz'], rate=rate, bits=fr['bits'],
                                      expect={'model': keeloqlib.MODEL,
                                              'id': fr['read']['serial_hex'],
                                              'encrypted': fr['read']['hop_hex'],
                                              'button': fr['read']['button']})
                    return bool(r.get('named_match')), \
                        'checked %s: %s' % (fr['detail'], txcheck.words(r)), \
                        {'check': r, 'words': txcheck.words(r), 'detail': fr['detail'], 'read': fr['read']}
                elif kind == 'rds':
                    # RDS is proved by FM-demodulating our own signal and reading it with rdslib's receiver - the
                    # same program that reads real stations - not by rtl_433. Its own branch, like keeloq.
                    if rdstx is None:
                        return False, 'rdstx.py is not on this kit'
                    c = rdstx.check(a.get('pi'), a.get('ps'), a.get('rt'), pty=int(a.get('pty') or 0),
                                    tp=bool(a.get('tp')), mhz=a.get('mhz'), tone_hz=a.get('tone'))
                    rd = c['read']
                    words = ('rdslib read it back: %s, "%s"%s' % (rd.get('ps', '').strip(), (rd.get('rt') or '').strip(),
                             ' (PTY %s)' % rd.get('ptyn') if rd.get('ptyn') else '')) if c['match'] else \
                            'it did NOT read back as built (read %r)' % (rd.get('ps', '').strip())
                    return bool(c['match']), 'checked RDS on %.2f MHz: %s' % (c['mhz'], 'read back' if c['match'] else 'NOT read back'), \
                        {'rds': c, 'words': words, 'detail': 'RDS %04X %s' % (int(a.get('pi') or 0), str(a.get('ps') or '').strip())}
                else:
                    return False, 'there is nothing of that kind to check'
                r = txcheck.check(iq, mhz, rate=rate, bits=bits)
            except Exception as exc:
                # The three modules' own refusals say something useful; anything else is reported as itself
                # rather than taken for one of them.
                said = tuple(e for e in (getattr(brandlib, 'Unknown', None), getattr(famlib, 'Unknown', None),
                                         getattr(txmodes, 'Refused', None), getattr(txlib, 'Refused', None),
                                         getattr(secpluslib, 'Refused', None),
                                         getattr(siglib, 'Refused', None),
                                         getattr(txcheck, 'Refused', None)) if isinstance(e, type))
                if said and isinstance(exc, said):
                    return False, str(exc)
                if isinstance(exc, (TypeError, ValueError)):
                    return False, 'that request did not make sense: %s' % str(exc)[:70]
                return False, 'the check did not run: %s' % str(exc)[:70]
            # A short line for the toast and the note; the whole reading goes in `x` for the screen to show in a
            # box, because it is a paragraph and a toast is one line.
            short = 'checked %s: %s' % (detail, 'read back exactly' if r.get('match') else
                                        'NOT read back as built' if r.get('match') is False else 'see the result')
            return True, short, {'check': r, 'words': txcheck.words(r), 'detail': detail}
        if what == 'tx_send':
            # Ungated hand-use (stephenbuildsstuff's decision, matching job 334 for the Wi-Fi tools): no scope check here,
            # the operator picks what to send on the kit's own screen. txlib still applies every rail - the
            # band allow-list, the 30 s cap, the 20-frame burst, the gain ceiling - and logs every emission.
            if txlib is None:
                return False, 'txlib.py is not on this kit'
            kind = a.get('kind')
            try:
                # A named-remote frame carries its own frequency (it is part of the protocol), so there is
                # nothing to check here yet; everything else is told where to transmit.
                # A named remote's frame carries its own frequency (it is part of the protocol), and a family
                # frame takes the capture's or 433.92: both are checked inside their own branch instead.
                mhz = (None if kind in ('brand', 'family', 'secplus', 'aprs', 'rtty', 'paint', 'voice',
                                        'sstv', 'rds')          # rds does its own FM-band check in rdstx.send
                       else txlib.check_band(a.get('mhz')))
                rate = txlib.DEFAULT_RATE
                if kind == 'replay':
                    data = (state_fn() or {}).get('data') or {}
                    found = data.get('found') or []
                    i = int(a.get('i', -1))
                    if not 0 <= i < len(found):
                        return False, 'that capture is no longer in the list'
                    r = txlib.replay_capture(found[i], mhz=mhz, repeats=int(a.get('repeats', 3)))
                elif kind == 'tone':
                    off = float(a.get('offset', 0))
                    if not abs(off) <= rate / 2.0:          # also catches NaN; beyond half the rate it would alias
                        return False, 'the offset is at most half the sample rate (%g kHz)' % (rate / 2000.0)
                    txlib.check_band(mhz + off / 1e6)      # the tone itself, which is what goes on the air
                    iq = txlib.tone_iq(offset_hz=off, secs=float(a.get('secs', 1)), rate=rate)
                    r = txlib.send(iq, mhz, rate=rate, kind='tone',
                                   detail='%g s at %+g Hz' % (float(a.get('secs', 1)), float(a.get('offset', 0))))
                elif kind == 'morse':
                    txt = str(a.get('text') or '')[:120]
                    iq = txlib.cw_iq(txt, wpm=float(a.get('wpm', 15)), rate=rate)
                    r = txlib.send(iq, mhz, rate=rate, kind='morse', detail='%s at %g wpm' % (txt[:40], float(a.get('wpm', 15))))
                elif kind == 'brand':
                    if brandlib is None:
                        return False, 'brands.py is not on this kit'
                    try:
                        fr = brandlib.build(a.get('brand'), a.get('which'),
                                            **({'pin': int(a.get('pin') or 0)} if a.get('pin') is not None else {}))
                    except brandlib.Unknown as exc:
                        return False, str(exc)
                    mhz = txlib.check_band(fr['mhz'])         # the frame carries its own frequency
                    reps = int(a.get('repeats') or fr['repeats'])
                    iq = txlib.ook_iq(fr['pulses'], fr['flex'], repeats=reps, rate=rate)
                    r = txlib.send(iq, mhz, rate=rate, kind='brand', detail=fr['detail'], repeats=reps)
                elif kind in ('aprs', 'rtty', 'paint', 'voice', 'sstv'):
                    iq, mhz, detail, rate = mode_samples(a)
                    r = txlib.send(iq, mhz, rate=rate, kind=kind, detail=detail)
                elif kind in ('selcall', 'dtmf', 'pocsag', 'mdc'):
                    iq, mhz, detail, rate = signal_samples(a)
                    r = txlib.send(iq, mhz, rate=rate, kind=kind, detail=detail)
                elif kind == 'keeloq':
                    fr = keeloq_frame(a)
                    iq = keeloqlib.iq(fr['bits'], te=fr['te'], repeats=int(a.get('repeats') or 3), rate=rate)
                    r = txlib.send(iq, fr['mhz'], rate=rate, kind='keeloq', detail=fr['detail'],
                                   repeats=int(a.get('repeats') or 3))
                elif kind == 'secplus':
                    fr = secplus_frame(a)
                    iq = txlib.keying_iq(fr['keying'], rate=rate)
                    r = txlib.send(iq, fr['mhz'], rate=rate, kind='secplus', detail=fr['detail'],
                                   repeats=int(a.get('repeats') or 3))
                elif kind == 'rds':
                    # RDS runs in the FM broadcast band through its own band gate (stephenbuildsstuff, 3 Dec 2026: the FM band
                    # opens for RDS alone). rdstx.send applies that gate, the §15.239 gain ceiling, and the audit.
                    if rdstx is None:
                        return False, 'rdstx.py is not on this kit'
                    r = rdstx.send(a.get('pi'), a.get('ps'), a.get('rt'), pty=int(a.get('pty') or 0),
                                   tp=bool(a.get('tp')), mhz=a.get('mhz'), tone_hz=a.get('tone'),
                                   secs=a.get('secs') or rdstx.DEFAULT_SECS, gain=a.get('gain'))
                elif kind == 'family':
                    fr = family_frame(a)
                    mhz = txlib.check_band(a.get('mhz') or fr.get('mhz') or 433.92)
                    reps = int(a.get('repeats') or fr['repeats'])
                    iq = txlib.ook_iq(fr['pulses'], fr['flex'], repeats=reps, rate=rate)
                    r = txlib.send(iq, mhz, rate=rate, kind='family', detail=fr['detail'], repeats=reps)
                elif kind == 'frame':
                    flex = {'m': 'OOK_PWM', 's': int(a.get('short', 320)), 'l': int(a.get('long', 960)),
                            'r': int(a.get('short', 320)) * 3 + 4}
                    bits = str(a.get('bits') or '')
                    iq = txlib.ook_iq(txlib.bits_to_pulses(bits, flex), flex,
                                      repeats=int(a.get('repeats', 3)), rate=rate)
                    r = txlib.send(iq, mhz, rate=rate, kind='frame', detail='%d bits OOK' % len(bits),
                                   repeats=int(a.get('repeats', 3)))
                else:
                    return False, 'there is nothing of that kind to send'
            except txlib.Refused as exc:
                return False, str(exc)
            except Exception as exc:
                # A family's own refusal ("that is a rolling capture", "give it a unit") is an answer, not a
                # fault; anything else keeps falling through to the handler above.
                if famlib is not None and isinstance(exc, famlib.Unknown):
                    return False, str(exc)
                if txmodes is not None and isinstance(exc, txmodes.Refused):
                    return False, str(exc)
                if isinstance(exc, (TypeError, ValueError)):
                    return False, 'that request did not make sense: %s' % str(exc)[:70]
                raise
            return (True, 'sent on %.4f MHz' % r['mhz']) if r.get('sent') else (False, 'nothing was transmitted')
        if what in ('brute_plan', 'brute_go', 'brute_stop'):
            # OOK Brute: go through every value of one field of a fixed-code remote (job 425). Ungated hand-use,
            # the same footing as the rest of Transmit. The arithmetic is shown first (brute_plan), and nothing
            # is sent that has not been through it (sweep.go checks the plan id). Every rail is txlib's.
            if ookbrute is None or sweep is None:
                return False, 'ookbrute.py is not on this kit'
            try:
                if what == 'brute_stop':
                    return True, ('stopping' if sweep.stop() else 'nothing was sweeping')
                if what == 'brute_plan':
                    # from a capture already on the Remotes screen (i + optional family override), or typed
                    i = a.get('i')
                    if i is not None and str(i) != '':
                        data = (state_fn() or {}).get('data') or {}
                        found = data.get('found') or []
                        k = int(i)
                        if not 0 <= k < len(found):
                            return False, 'that capture is no longer in the list'
                        st = sweep.show(cap=found[k], field=(a.get('field') or None),
                                        family=(a.get('family') or None), per_code=a.get('per_code'))
                    else:
                        st = sweep.show(key=a.get('family'), base=a.get('base'), field=(a.get('field') or None),
                                        unit_us=a.get('unit'), per_code=a.get('per_code'), mhz=a.get('mhz'))
                    return True, st['plan']['words'], {'brute': st}
                # brute_go: one run of the plan that was shown
                r = sweep.go(a.get('id'), gain=a.get('gain'), dry_run=bool(a.get('dry')))
                msg = ('previewed' if r['dry_run'] else 'stopped' if r['stopped']
                       else 'sent values %d to %d' % (r['first'], r['last']))
                return True, msg, {'brute': r['state'], 'run': r}
            except (ookbrute.Refused, famlib.Unknown if famlib else ookbrute.Refused) as exc:
                return False, str(exc)
            except (TypeError, ValueError) as exc:
                return False, 'that request did not make sense: %s' % str(exc)[:70]
        if what == 'brute_check':
            # read the NEXT run back with rtl_433 before sending it: the first few values, decoded, so the
            # operator sees the sweep is building what the sums say. Builds samples, opens no radio, sends nothing.
            if ookbrute is None or sweep is None or txcheck is None:
                return False, 'ookbrute.py is not on this kit'
            if not txcheck.have_rtl433():
                return False, 'rtl_433 is not on this kit, so a run cannot be checked'
            try:
                st = sweep.state()
                if not st.get('id') or st.get('next') is None:
                    return False, 'show the sums first, then check the next run'
                p, nxt = sweep.p, st['next']
                first = nxt['first']
                last = min(nxt['last'], first + int(a.get('n') or 8) - 1)     # a handful, not the whole run
                import numpy as _np
                parts = [txlib.ook_iq(ookbrute._frame(p['family'], ookbrute.code_bits(p, v), p['flex']), p['flex'],
                                      repeats=p['per_code'], rate=p['rate']) for v in range(first, last + 1)]
                iq = _np.concatenate(parts) if parts else _np.zeros(0, dtype='complex64')
                r = txcheck.check(iq, p['mhz'], rate=p['rate'])
                read = [c['hex'] for c in (r.get('codes') or []) if c['bits'] >= 12]
                read = [h for i, h in enumerate(read) if i == 0 or read[i - 1] != h]
                want = [txcheck.bits_to_hex(famlib.slices_as(p['family'], ookbrute.code_bits(p, v), p['flex']))
                        for v in range(first, last + 1)] if famlib else []
                return True, 'rtl_433 read %d of %d back' % (len(set(read) & set(want)), last - first + 1), \
                    {'brute_check': {'first': first, 'last': last, 'read': read, 'want': want,
                                     'match': set(want) <= set(read) if want else None}}
            except (ookbrute.Refused, txcheck.Refused) as exc:
                return False, str(exc)
        if what and str(what).startswith('ham_'):
            # the Ham card. RX is the receiver (the 'tune'/'lcmd' actions); here is only what a transceiver adds.
            c = ham_load()
            if what == 'ham_set':                       # VFO / shift / tone / step / time-out / mode (ham extras)
                k, val = a.get('k'), a.get('v')
                if k == 'vfo':
                    c['vfo'] = 'B' if (val == 'swap' and c.get('vfo') == 'A') or val == 'B' else 'A'
                    ham_save()
                    v = ham_vfo_now()
                    ham_tune_rx(v['freq'], v['mode'])
                    return True, 'VFO ' + c['vfo']
                if k == 'shift':
                    c['shift'] = int(val) if val in HAM_SHIFTS or isinstance(val, int) else 0
                    ham_save()
                    return True, ''
                if k == 'tone':
                    try:
                        c['tone'] = (txstream.check_tone(val) if txstream else max(0.0, float(val or 0)))
                    except (ValueError, TypeError, getattr(txstream, 'Refused', ValueError)) as exc:
                        return False, str(exc) or 'that is not a tone'
                    ham_save()
                    return True, ''
                if k == 'step':
                    c['step'] = max(1, int(val))
                    ham_save()
                    return True, ''
                if k == 'max_ptt':
                    c['max_ptt'] = txstream.check_ptt_secs(val) if txstream else min(180, max(1, int(val)))
                    ham_save()
                    return True, 'time-out %g s' % c['max_ptt']
                if k == 'mode':
                    if rxlib and val not in rxlib.MODES:
                        return False, 'unknown mode'
                    ham_vfo_now()['mode'] = val
                    ham_save()
                    if listening():
                        lsend({'cmd': 'set', 'k': 'mode', 'v': val})
                    return True, val.upper()
                return False, 'unknown ham setting'
            if what == 'ham_tune':                      # set the current VFO and point the receiver at it
                mhz = float(a.get('mhz'))
                if not 0.5 <= mhz <= 1766:
                    return False, 'outside 0.5 to 1766 MHz'
                v = ham_vfo_now()
                v['freq'] = int(round(mhz * 1e6))
                ham_save()
                ham_tune_rx(v['freq'], v['mode'])            # start the receiver in the VFO's own mode, not the default
                return True, 'tuned'
            if what == 'ham_ptt':
                if txstream is None:
                    return False, 'txstream.py is not on this kit'
                if a.get('beat'):
                    return (True, '') if (ham['stream'] and ham['stream'].beat()) else (False, 'not transmitting')
                if not a.get('on'):                     # key up
                    if ham['stream']:
                        ham['stream'].stop('key up')
                    ham_ptt_stop()
                    return True, ''
                v = ham_vfo_now()
                mode = HAM_TXMODE.get(v['mode'])
                if mode is None:
                    return False, 'switch to FM (NFM), SSB (USB/LSB) or CW to transmit'
                # The microphone used to be started first and stored last, so when the key refused - no radio,
                # off the ham bands, a transmission already running - the clean-up stopped the PREVIOUS reader and
                # the new capture kept the microphone open until Spectral was restarted (review, 9 Dec 2026).
                # Now the reader is on file before the stream starts, so whatever ends the over stops this one;
                # and the capture itself opens only after the key is really down.
                if ham['stream'] and ham['stream'].state().get('on'):
                    return False, 'the key is already down'   # and its microphone is in use: leave both alone
                ham_ptt_stop()                              # a reader left over from an earlier over
                reader = hammic.MicReader() if (mode in ('fm', 'usb', 'lsb') and hammic is not None) else None
                ham['reader'] = reader
                try:
                    mic = reader.block_reader(txstream.BLOCK) if reader else None   # silence until it is started
                    tone = c.get('tone', 0.0) if mode == 'fm' else 0.0     # CTCSS only on FM
                    tx_hz = v['freq'] + (c.get('shift', 0) or 0)           # a repeater shift moves the TRANSMIT frequency
                    stream = txstream.Stream(mic=mic, on_end=ham_ptt_stop, unblock=ham_ptt_stop)
                    r = stream.start(tx_hz / 1e6, mode=mode, max_ptt=c.get('max_ptt', 180), usb=(mode == 'usb'), tone=tone)
                except (txstream.Refused, txlib.Refused) as exc:
                    ham_ptt_stop()
                    return False, str(exc)
                except BaseException:
                    ham_ptt_stop()
                    raise
                ham['stream'] = stream
                if reader is not None:
                    reader.start()
                    if not stream.state().get('on'):        # the over ended while the microphone was opening
                        reader.stop()
                return True, 'on air', {'ptt': r}
            if what == 'ham_cw':
                if ham['stream']:
                    ham['stream'].cw_key(bool(a.get('down')))
                return True, ''
            if what == 'ham_mem':
                op = a.get('op')
                if op == 'save':
                    v = ham_vfo_now()
                    name = str(a.get('name') or '')[:20] or ('%.4f' % (v['freq'] / 1e6))
                    c.setdefault('mems', []).append({'name': name, 'freq': v['freq'], 'mode': v['mode'],
                                                     'shift': c.get('shift', 0), 'tone': c.get('tone', 0.0)})
                    c['mems'] = c['mems'][:200]
                    ham_save()
                    return True, 'saved %s' % name
                if op == 'load':
                    i = int(a.get('i', -1))
                    if not 0 <= i < len(c.get('mems', [])):
                        return False, 'no such channel'
                    m = c['mems'][i]
                    ham_vfo_now().update(freq=int(m['freq']), mode=m.get('mode', 'nfm'))
                    c['shift'], c['tone'] = m.get('shift', 0), m.get('tone', 0.0)
                    ham_save()
                    ham_tune_rx(m['freq'], m.get('mode'))
                    return True, 'tuned ' + (m.get('name') or '')
                if op == 'delete':
                    i = int(a.get('i', -1))
                    if 0 <= i < len(c.get('mems', [])):
                        gone = c['mems'].pop(i)
                        ham_save()
                        return True, 'removed %s' % gone.get('name', '')
                    return False, 'no such channel'
                if op == 'chirp':                       # import a CHIRP .csv from Files
                    n = ham_chirp_import(a.get('name'))
                    return (True, 'loaded %d channels' % n) if n >= 0 else (False, 'could not read that CHIRP file')
                return False, 'unknown memory action'
            return False, 'unknown ham action'
        if what in ('files_note', 'files_shred'):       # the Files screen; listing is served in the state
            if digifiles is None:
                return False, 'digifiles.py is not on this kit'
            try:
                if what == 'files_note':
                    n = digifiles.write_note(a.get('name'), a.get('text'))
                    return True, 'saved as %s' % n
                r = digifiles.shred(a.get('folder'), a.get('name'))
                return True, '%s removed (%s)' % (r['name'], r['note'])
            except digifiles.Denied as exc:
                return False, str(exc)
            except OSError as exc:
                return False, str(exc)[:90]
        if what in ('rm_save', 'rm_forget'):     # the Remotes screen's own captures (this kit only; nothing is sent)
            if subghz is None:
                return False, 'subghz.py is not on this kit'
            if what == 'rm_forget':
                n = subghz.prune(keep=0)
                return True, '%d capture(s) removed' % n
            if a.get('src') == 'file':               # one of the records read out of a recording
                with lock:
                    found = list(iqr['records'])
            else:
                data = (state_fn() or {}).get('data') or {}
                found = data.get('found') or []
            try:
                i = int(a.get('i'))
            except (TypeError, ValueError):
                return False, 'which capture?'
            if not 0 <= i < len(found):
                return False, 'that capture is no longer in the list'
            label = a.get('label') if isinstance(a.get('label'), str) else ''
            try:
                p = subghz.save_capture(found[i], label=label[:48], mhz=found[i].get('mhz') or subghz.DEFAULT_MHZ)
            except OSError as exc:
                return False, 'could not save: %s' % str(exc)[:80]
            return True, 'saved as %s' % os.path.basename(p)
        if what == 'ps_opts':                    # the Police lists: how far, and which kinds
            o = psn.opts
            if a.get('analog_mi') in (10, 25, 50):
                o['analog_mi'] = float(a['analog_mi'])
            if a.get('p25_mi') in (25, 50, 100):
                o['p25_mi'] = float(a['p25_mi'])
            if a.get('scope') in ('core', 'all'):
                o['scope'] = a['scope']
            return True, ''
        if what == 'ps_check':                   # which P25 frequencies near here are on the air (rtl_power)
            snap = psn.snapshot(kit.data)
            if not snap.get('installed') or not snap['p25']:
                return False, 'no P25 sites in the list'
            if psn.check['state'] == 'running':
                return False, 'a check is already running'
            freqs = sorted({f for c in snap['p25'] for f in psn.index[c['key']]['freqs']})[:400]
            background(lambda: psn.run_check(freqs, digi_radio, env) and psn.check['msg'], 'on-air check')
            return True, 'checking %d frequencies (the radio stops for about 20 s)' % len(freqs)
        if what == 'ps_p25':                     # OP25 on a site near here: its frequencies, the strongest first
            fs, name = psn.site(str(a.get('key', '')))
            if not fs:
                return False, 'that site is no longer in the list'

            def go():
                if not any(f in psn.levels for f in fs):
                    try:
                        psn.run_check(fs, digi_radio, env)
                    except Exception:
                        pass
                ordered, _ = psn.site(str(a.get('key', '')))
                p25.reset()
                radio('p25', 'cc', ','.join('%.5f' % f for f in (ordered or fs)[:16]), 'cqpsk', name)
                return 'OP25 starting on %s' % name
            background(go, 'P25')
            return True, 'measuring the site, then starting OP25 (about 30 s)'
        if what == 'ps_dv':                      # OP25 parked on one DMR channel from the digital list
            try:
                mhz, name = psn.dv_row(int(a.get('i', -1)))
            except (TypeError, ValueError):
                return False, 'no such channel'
            if mhz is None:
                return False, name
            radio('dv', '%.5f' % mhz, name)
            return True, 'starting OP25 on %.5f MHz (about 20 s). Clear calls are played; encrypted ones are skipped' % mhz
        if what == 'dv_slot':                    # which timeslot to hear: 0 either, 1 or 2 that one only
            n = a.get('want')
            if isinstance(n, bool) or n not in (0, 1, 2):
                return False, 'want is 0 (either), 1 or 2'
            if not dv.want(n):
                return False, 'could not pass that on to the gate'
            return True, ('either timeslot: whichever clear call comes first' if n == 0
                          else 'timeslot %d only (when its call is clear)' % n)
        if what in ('ps_play', 'ps_scan'):       # the analog list in Listen: one channel, or scanning them all
            band = psn.band()
            if not band['ch']:
                return False, 'no analog channels in the list'
            i = int(a.get('i', 0)) if what == 'ps_play' else 0
            if not 0 <= i < len(band['ch']):
                return False, 'no such channel'
            path = os.path.join(rt, 'ps-band.json')
            try:
                same = json.load(open(path)) == json.loads(json.dumps(band))
            except (OSError, ValueError):
                same = False
            if not same:
                with open(path + '.tmp', 'w') as f:
                    json.dump(band, f)
                os.replace(path + '.tmp', path)
            if listening() and lsend({'cmd': 'group', 'g': psn.group(), 'i': i}):
                if what == 'ps_scan':
                    lsend({'cmd': 'scan', 'on': True})
                return True, 'scanning' if what == 'ps_scan' else 'tuned'
            radio('listen', 'group', 'ps', i)
            if what == 'ps_scan':
                def scan_on():
                    for _ in range(60):
                        time.sleep(0.5)
                        if listening():
                            time.sleep(1.0)
                            return 'scanning the nearby channels' if lsend({'cmd': 'scan', 'on': True}) else 'could not start the scan'
                    return 'the receiver did not start'
                background(scan_on, 'Listen')
            return True, 'starting the receiver on the nearby channels'
        if what == 'p25_start' and a.get('site') in sites:
            p25.reset()
            radio('p25', a['site'])
            return True, 'starting OP25 (about 20 s)'
        if what == 'listen':                     # open the receiver: where it stopped, or on a group's item
            gid = a.get('g', a.get('band'))
            if gid is None:
                if listening():
                    return True, ''
                radio('listen', 'resume')
                return True, 'starting the receiver'
            g = rx_group(str(gid))
            if g is None:
                return False, 'that list is empty or gone'
            idx = a.get('i', a.get('index'))
            idx = None if idx is None else max(0, int(idx))
            if listening() and lsend({'cmd': 'group', 'g': g, 'i': idx}):
                return True, ''
            if gid == 'ps':
                psn_band = psn.band()
                with open(os.path.join(rt, 'ps-band.json') + '.tmp', 'w') as f:
                    json.dump(psn_band, f)
                os.replace(os.path.join(rt, 'ps-band.json') + '.tmp', os.path.join(rt, 'ps-band.json'))
            radio('listen', 'group', g['id'], idx or 0)
            return True, 'starting the receiver'
        if what == 'tune':
            mhz = float(a.get('mhz'))
            if not 0.5 <= mhz <= 1766:
                return False, 'outside 0.5 to 1766 MHz'
            mode = (a.get('m') if a.get('m') in rxlib.MODES else rxlib.guess_mode(mhz)) if rxlib else None
            if listening() and lsend(dict({'cmd': 'tune', 'mhz': mhz}, **({'m': mode} if mode else {}))):
                return True, 'tuned'
            radio('listen', 'tune', '%.5f' % mhz, *([mode] if mode else []))
            return True, 'starting the receiver'
        if what == 'lcmd':
            c = a.get('c') or {}
            if c.get('cmd') not in LCMDS:
                return False, 'unknown receiver command'
            if c.get('cmd') in ('set', 'adj') and c.get('k') not in RX_KEYS:
                return False, 'unknown setting'
            if c.get('cmd') == 'remote' and c.get('how') not in ('off', 'local', 'net'):
                return False, 'remote control: off, local or net'
            if c.get('cmd') == 'stream' and c.get('dest') is not None and not re.fullmatch(r'[A-Za-z0-9.-]{1,64}:[0-9]{1,5}', str(c.get('dest'))):
                return False, 'the sound stream needs host:port'
            return (True, '') if lsend(c) else (False, 'the receiver is not running')
        if what in ('rec_play', 'rec_stop', 'rec_del'):   # the Rec tab's recordings
            if player['p'] is not None and player['p'].poll() is None and what in ('rec_play', 'rec_stop'):
                player['p'].terminate()
            playing = player['name']
            if what in ('rec_play', 'rec_stop'):
                player['p'], player['name'] = None, None
            if what == 'rec_stop':
                return True, 'stopped' if playing else ''
            path = rec_path(a.get('name'))
            if path is None:
                return False, 'that recording is gone'
            cur = rx_now() if listening() else {}
            busy_names = {((cur.get('rec') or {}).get(k) or {}).get('name') for k in ('audio', 'iq')} | {(cur.get('srcfile') or {}).get('name')}
            if what == 'rec_del':
                if a.get('name') in busy_names or a.get('name') == playing:
                    return False, 'it is being recorded or played: stop it first'
                os.unlink(path)
                return True, 'deleted %s' % a['name']
            if a['name'].startswith('baseband_'):           # IQ: the receiver plays it as its source
                if not listening():
                    return False, 'open Listen first'
                lsend({'cmd': 'source', 'kind': 'file', 'path': path})
                return True, 'opening the IQ recording in the receiver'
            try:
                player['p'] = subprocess.Popen(['pw-cat', '--playback', '--media-role', 'Music', path],
                                               stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                player['name'] = a['name']
            except OSError as exc:
                return False, 'could not play it: %s' % exc
            return True, 'playing %s' % a['name']
        if what == 'rec_trim':                   # the Rec tab: write a trimmed copy, leaving the original alone
            if iqtrim is None:
                return False, 'iqtrim.py is not on this kit'
            path = rec_path(a.get('name'))
            if path is None:
                return False, 'that recording is gone'
            cur = rx_now() if listening() else {}
            busy = {((cur.get('rec') or {}).get(k) or {}).get('name') for k in ('audio', 'iq')} | {(cur.get('srcfile') or {}).get('name')}
            if a.get('name') in busy:
                return False, 'it is being recorded or is open in the receiver: stop that first'
            try:
                t0, t1 = float(a.get('t0')), float(a.get('t1'))
            except (TypeError, ValueError):
                return False, 'the cut needs a start and an end'
            try:
                r = iqtrim.cut(path, t0, t1)
            except iqtrim.Refused as exc:
                return False, str(exc)
            except Exception as exc:
                return False, 'it could not be trimmed: %s' % str(exc)[:50]
            return True, 'wrote %s (%.1f s)' % (r['name'], r['secs'])
        if what == 'rx_source':                  # back to the SDR from an IQ recording
            return (True, '') if lsend({'cmd': 'source', 'kind': 'sdr'}) else (False, 'the receiver is not running')
        if what == 'rx_group':                   # the Lists panel: use another group (and maybe tune its item)
            g = rx_group(str(a.get('g')))
            if g is None:
                return False, 'that list is empty or gone'
            i = a.get('i')
            if listening() and lsend({'cmd': 'group', 'g': g, 'i': None if i is None else max(0, int(i)), 'keep': i is None}):
                return True, ''
            return False, 'the receiver is not running'
        if what == 'fav':                        # the Lists panel: add, rename, move, delete; groups and ranges
            if rxlib is None:
                return False, 'the favorites are not installed'
            op = a.get('op')
            if op not in FAV_OPS:
                return False, 'unknown change'
            doc = favs()
            ok, msg, extra = rxlib.change(doc, op, a)
            if ok:
                rxlib.save(doc)
                fav['mt'] = None
                lsend({'cmd': 'favs'})
                for gid in {str(a.get('g') or ''), str(a.get('to') or ''), (extra or {}).get('g') or ''}:
                    if gid:
                        rx_resend(gid)
            return ok, msg, extra
        if what == 'sat_auto':
            if not sat.can_record:
                return False, 'recording needs a working SatDump decoder (pass times only for now)'
            sat.cfg['auto'] = bool(a.get('on'))
            sat.save()
            return True, 'Auto record %s' % ('on: passes over %d degrees are recorded when the radio is free' % sat.cfg['min_el'] if sat.cfg['auto'] else 'off')
        if what == 'sat_min':
            if a.get('v') not in (10, 15, 20, 25, 30, 40, 50):
                return False, 'unknown elevation'
            sat.cfg['min_el'] = int(a['v'])
            sat.save()
            return True, 'passes over %d degrees' % sat.cfg['min_el']
        if what == 'sat_pick':
            return sat.pick(str(a.get('id', ''))[:60], bool(a.get('on', True)))
        if what == 'sat_del':
            return sat.delete(str(a.get('dir', '')))
        if what == 'quiet':
            radar_on = radar.running()
            radio('quiet')
            if txlib is not None:
                txlib.stop()                  # end any transmission in progress (a brute run runs on another thread)
            if sweep is not None:
                sweep.stop()
            return True, 'radio stopped' + (' (the radar keeps running)' if radar_on else '')
        if what == 'p25' and a.get('cmd') in ('hold', 'release', 'skip'):
            return True, p25.command(a['cmd'])
        if what == 'radar_motion':                # the movement layer's settings: sensitivity, boost, learn the room again
            if radar.motion is None:
                return False, 'the movement layer is not installed'
            if 'csi' in a:                        # Wi-Fi sensing on or off (the page asks first)
                if not isinstance(a['csi'], bool):
                    return False, 'bad request'
                if not a['csi']:
                    return (True, 'Wi-Fi sensing stopping: the Wi-Fi goes back to its network (about 20 s)') \
                        if radar.csi.stop() else (True, 'Wi-Fi sensing is off')
                if radar.flock.running():
                    return False, radar.mon_who() + ' has the Wi-Fi: stop it first (one at a time)'
                if sniff.running() or sniff.kismet() or os.path.exists('/sys/class/net/wlan0mon'):
                    return False, 'a sniffer or monitor mode has the Wi-Fi: give it back first (Wi-Fi screen)'
                return radar.csi.start()
            use = a.get('use')                    # the methods in play: Link (the Wi-Fi level) and Bluetooth on or off
            if use is not None:
                if not isinstance(use, dict) or not use or \
                        not all(k in ('wifi', 'ble') and isinstance(v, bool) for k, v in use.items()):
                    return False, 'bad request'
                return radar.motion.set(use=use)
            sens, boost = a.get('sens'), a.get('boost')
            if sens is not None and sens not in ('low', 'normal', 'high'):
                return False, 'bad request'
            if boost is not None and not isinstance(boost, bool):
                return False, 'bad request'
            ok, msg = radar.motion.set(sens=sens, boost=boost, relearn=a.get('relearn') is True)
            if a.get('relearn') is True and ok:
                msg = msg or 'learning the room again: keep still for 30 s'
            return ok, msg
        if what == 'radar_wifi':
            if radar.csi.running():
                return False, 'Wi-Fi sensing is on: no Wi-Fi scans meanwhile'
            if radar.flock.running():
                return False, radar.mon_who() + ' has the Wi-Fi: no Wi-Fi scans meanwhile'
            return (True, 'one passive Wi-Fi scan asked for') if radar.wifi_scan() else (False, 'the radar is not running')
        if what == 'tag_set':                     # watch, snooze or ignore ONE tracker (nothing transmits)
            if twlib is None or radar.tw is None:
                return False, 'the tracker watch is not installed on this kit'
            key, cmd = a.get('key'), a.get('cmd')
            if not isinstance(key, str) or not re.fullmatch(r'[0-9a-f]{10}', key):
                return False, 'bad request'
            if cmd not in ('watch', 'unwatch', 'snooze', 'ignore', 'unignore'):
                return False, 'bad request'
            addr, _dev = tags.find(key)
            if not addr:
                return False, 'that one is not in the list any more'
            ok_, msg = radar.tw.set(addr, cmd)
            if ok_:
                radar.tw_said.pop(addr, None)     # it may speak about it again, under the new rules
            return ok_, msg
        if what == 'tag_sound':                   # make ONE separated tracker beep (this one transmits)
            if fmlib is None:
                return False, 'the tracker tools are not installed on this kit'
            key, stop = a.get('key'), a.get('stop') is True
            if not isinstance(key, str) or not re.fullmatch(r'[0-9a-f]{10}', key):
                return False, 'bad request'
            return tags.run(key, stop)
        if what == 'tag_ring_all':                # ring EVERY separated tracker, to find the one on you
            if a.get('stop') is True:
                return tags.stop()
            return tags.run_all()
        if what == 'wardrive':                    # the survey: on, off (nothing transmits; the fix comes from the GPS)
            if wdlib is None:
                return False, 'the survey is not installed on this kit'
            cmd = a.get('cmd')
            if cmd not in ('on', 'off'):
                return False, 'bad request'
            if cmd == 'off':
                return wd.stop()
            if radar.csi.running():
                return False, 'Wi-Fi sensing has the Wi-Fi: turn it off first (the survey needs Wi-Fi scans)'
            return wd.start()
        if what == 'radar_flock':                 # the radar's Flock option (listen only); the page asks before the probe watch
            if flocksig is None:
                return False, 'the Flock option is not installed'
            given = [k for k in ('on', 'probe') if k in a]
            if len(given) != 1 or not isinstance(a[given[0]], bool):
                return False, 'bad request'
            if 'on' in a:
                if a['on']:
                    radar.flock_on, radar.flock_scan = True, 0.0
                    return True, 'Flock on: Bluetooth and Wi-Fi addresses are checked (nothing is saved)'
                radar.flock_on, was = False, radar.flock_probe
                radar.flock_probe = False
                if not was:
                    return True, 'Flock off'
                if radar.monitor:
                    return True, 'Flock off (Monitor keeps monitor mode on)'
                radar.wifimon_sync()
                return True, 'Flock off; the probe watch gives the Wi-Fi back (about 10 s)'
            if not a['probe']:
                was, radar.flock_probe = radar.flock_probe, False
                if radar.monitor:
                    return True, 'probe watch off (Monitor keeps monitor mode on)' if was else 'the probe watch is off'
                if not was and not radar.flock.running():
                    return True, 'the probe watch is off'
                ok, msg = radar.wifimon_sync()
                return ok, msg.replace('monitor mode stopping', 'probe watch stopping', 1)
            busy = radar.mon_free(sniff)
            if busy:
                return False, busy
            already = radar.flock.running() and radar.flock.state != 'stopping'
            radar.flock_probe = True
            ok, msg = radar.wifimon_sync()
            if ok:
                radar.flock_on = True
                msg = 'Flock probe watch on (monitor mode is already on: Monitor)' if already else \
                    'Flock probe watch: monitor mode on, the Wi-Fi leaves its network (about 10 s)'
            return ok, msg
        if what == 'radar_monitor':               # Monitor: monitor mode lists every Wi-Fi device (screen only, nothing saved)
            if not isinstance(a.get('on'), bool):
                return False, 'bad request'
            if not a['on']:
                was, radar.monitor = radar.monitor, False
                if radar.flock_probe:
                    radar.flock.set_all(False)
                    return True, 'Monitor off (the Flock probe watch keeps monitor mode on)' if was else 'Monitor is off'
                if not was and not radar.flock.running():
                    return True, 'Monitor is off'
                ok, msg = radar.wifimon_sync()
                return ok, msg.replace('monitor mode stopping', 'Monitor stopping', 1)
            busy = radar.mon_free(sniff)
            if busy:
                return False, busy
            already = radar.flock.running() and radar.flock.state != 'stopping'
            radar.monitor = True
            ok, msg = radar.wifimon_sync()
            if ok:
                msg = 'Monitor on: every Wi-Fi device it hears is listed (monitor mode was already on)' if already else \
                    'Monitor on: monitor mode lists every Wi-Fi device it hears; the Wi-Fi leaves its network (about 10 s)'
            return ok, msg
        if what == 'launch':
            item = next((l for l in launchers() if l['id'] == a.get('id')), None)
            if not item:
                return False, 'unknown tool'
            cmd = re.sub(r'%[fFuUdDnNickvm]', '', item['exec']).strip()
            spawn(terminal('sh', '-c', cmd) if item['terminal'] else shlex.split(cmd), env)
            return True, 'opening %s' % item['name']
        if what == 'mesh' and a.get('to') in ('meshcore', 'meshtastic', 'off'):
            to = a['to']

            def switch():
                r = run(['sudo', '-n', digiconf.sbin('digi-mesh'), to], 40)
                if r is None or r.returncode != 0:
                    return ((r.stderr or r.stdout).strip()[-160:] if r else 'digi-mesh did not run') or 'refused'
                if to == 'meshcore':
                    x = mesh.ask('mc', {'op': 'connect'}, 10)
                    return 'MeshCore is starting the radio' if x.get('ok') else 'MeshCore: %s' % x.get('err', '?')
                if to == 'meshtastic':
                    mesh.ask('mt', {'op': 'connect'}, 5)
                return (r.stdout.strip().splitlines() or [''])[-1]
            background(switch, 'mesh')
            return True, 'switching the mesh radio'
        if what == 'mesh_op':
            m, op = a.get('m'), a.get('op')
            if m not in MESH_OPS or op not in MESH_OPS[m]:
                return False, 'unknown mesh request'
            obj = {'op': op}
            for k in MESH_OPS[m][op]:
                if k in a:
                    obj[k] = a[k]
            r = mesh.ask(m, obj, 25)
            return bool(r.get('ok')), r.get('msg') or r.get('err') or '', {k: v for k, v in r.items() if k not in ('ok', 'msg', 'err')}
        if what == 'open_meshcore':
            return True, meshcore_open()
        if what == 'monitor' and isinstance(a.get('on'), bool):
            verb = 'start' if a['on'] else 'stop'

            def mon():
                r = run(['sudo', '-n', MONITOR_TOOL, verb], 60)
                return 'done' if r is not None and r.returncode == 0 else (r.stderr.strip()[-160:] if r else 'did not run')
            background(mon, 'monitor mode ' + ('on' if a['on'] else 'off'))
            return True, 'switching Wi-Fi monitor mode ' + ('on' if a['on'] else 'off')
        if what == 'tailscale' and isinstance(a.get('on'), bool):
            r = run(['sudo', '-n', TS_TOOL, 'on' if a['on'] else 'off'], 35)
            if r is not None and r.returncode == 0:
                try:
                    return True, (json.loads(r.stdout).get('msg') or ('Tailscale ' + ('on' if a['on'] else 'off')))
                except Exception:
                    return True, 'Tailscale ' + ('on' if a['on'] else 'off')
            return False, 'Tailscale %s failed: %s' % (('on' if a['on'] else 'off'), ((r.stderr or r.stdout).strip()[-140:] if r else 'did not run'))
        if what == 'artex_window' and isinstance(a.get('on'), bool):
            if a['on']:
                r = run(['sudo', '-n', AW_TOOL, 'open', str(a.get('hours', 8))], 120)
            else:
                r = run(['sudo', '-n', AW_TOOL, 'close'], 80)
            if r is not None and r.returncode == 0:
                try:
                    j = json.loads(r.stdout)
                    return bool(j.get('ok')), (j.get('msg') or ('ARTEX window ' + ('open' if a['on'] else 'closed')))
                except Exception:
                    return True, 'ARTEX window ' + ('open' if a['on'] else 'closed')
            return False, 'ARTEX window %s failed: %s' % (('open' if a['on'] else 'close'), ((r.stderr or r.stdout).strip()[-140:] if r else 'did not run'))
        if what == 'rail' and a.get('name') in RAILS and isinstance(a.get('on'), bool):
            r = run([AIOV2_CTL, a['name'], 'on' if a['on'] else 'off'], 15)
            if r is not None and r.returncode == 0:
                return True, '%s %s' % (a['name'], 'on' if a['on'] else 'off')
            return False, 'could not switch %s: %s' % (a['name'], (r.stderr or r.stdout).strip()[-100:] if r else 'no aiov2_ctl')
        if what == 'phone_remote':                # open the phone companion for a set time, then it closes by itself
            try:
                secs = int(a.get('secs'))
            except (TypeError, ValueError):
                secs = -1
            if secs not in PHONE_REMOTE_SECS:
                return False, 'Web Access: not one of the offered times'
            if not os.path.isdir(os.path.dirname(PHONE_REMOTE)):
                return False, 'the Web Access server (digi-phone-web) is not running'
            try:
                if secs <= 0:
                    try:
                        os.unlink(PHONE_REMOTE)
                    except FileNotFoundError:
                        pass
                    return True, 'Web Access off'
                tmp = PHONE_REMOTE + '.new'
                with open(tmp, 'w') as fh:
                    json.dump({'until': time.time() + secs}, fh)
                os.replace(tmp, PHONE_REMOTE)
                return True, 'Web Access on for %d min' % (secs // 60)
            except OSError as e:
                return False, 'could not set Web Access: %s' % str(e)[-80:]
        if what == 'phone_adapters':              # pick which two adapters Web Access serves (the Settings dropdowns); digi-phone-web reads it
            sl = a.get('slots')
            if not isinstance(sl, list):
                return False, 'Web Access adapters: no choice given'
            names = []
            for x in sl[:2]:
                x = str(x or '')
                if x and not re.fullmatch(r'[a-z0-9@._-]{1,16}', x):
                    return False, 'Web Access adapters: not an adapter name'
                names.append(x if x not in names else '')   # the two must differ; a repeat becomes off
            names = (names + ['', ''])[:2]
            if not os.path.isdir(os.path.dirname(PHONE_ADAPTERS)):
                return False, 'the Web Access server (digi-phone-web) is not running'
            try:
                tmp = PHONE_ADAPTERS + '.new'
                with open(tmp, 'w') as fh:
                    json.dump({'slots': names}, fh)
                os.chmod(tmp, 0o644)
                os.replace(tmp, PHONE_ADAPTERS)
                return True, 'Web Access adapters set'
            except OSError as e:
                return False, 'could not set Web Access adapters: %s' % str(e)[-80:]
        if what == 'screen' and on_wayland():     # the same on Wayland: raise the window, then F11 with wtype
            if not shutil.which('wtype'):
                return False, 'switching the screen mode needs wtype (sudo apt install wtype), or press F11'
            r = run(['wlrctl', 'toplevel', 'focus', 'title:Spectral'], 6)
            time.sleep(0.6)                       # the key is lost if it comes before the focus has settled
            r = run(['wtype', '-k', 'F11'], 6) if r is not None and r.returncode == 0 else r
            return (True, '') if r is not None and r.returncode == 0 else (False, 'could not switch the screen mode')
        if what == 'screen':                      # full screen <-> window: the browser's own F11, sent to the radio window
            wins = out_of(['xdotool', 'search', '--name', '^Spectral']).split()
            if not wins:
                return False, 'the radio window was not found'
            r = run(['xdotool', 'windowactivate', '--sync', wins[-1], 'key', '--clearmodifiers', 'F11'], 6)
            return (True, '') if r is not None and r.returncode == 0 else (False, 'could not switch the screen mode')
        if what == 'minimize' and on_wayland():
            run(['wlrctl', 'toplevel', 'minimize', 'title:Spectral'])
            return True, ''
        if what == 'minimize':
            for w in out_of(['xdotool', 'search', '--name', '^Spectral']).split():
                run(['xdotool', 'windowminimize', w])
            return True, ''
        if what.startswith('net_'):
            return net_act(what, a)
        if what.startswith('sniff') or what in ('kismet', 'kismet_page', 'wireshark'):
            return sniff_act(what, a)
        if what in ('vault_open', 'vault_close'):
            return vault_act(what, a)
        if what.startswith('wa_'):
            return wifi_audit_act(what, a)
        if what == 'op25_page':                  # in the radio window's own browser profile
            spawn(['chromium', '--app=http://127.0.0.1:%d/' % op25_port, '--user-data-dir=' + browser_dir,
                   '--class=DigiRadio', '--no-first-run', '--no-default-browser-check', '--password-store=basic',
                   '--disable-background-networking'], env)
            return True, "opening OP25's own page"
        return False, 'unknown action'

    def net_act(what, a):
        if net is None:
            return False, 'the Network tools are not installed'
        if what == 'net_scan':
            return net.start(a)
        if what == 'net_stop':
            return (True, 'stopping the scan: what was found so far is kept') if netscan.stop_scan() else (False, 'no scan is running')
        iface = a.get('iface') if isinstance(a.get('iface'), str) else ''
        if what == 'net_report':
            path = net.report(iface, write=True)
            return (True, 'draft written: %s' % os.path.basename(path)) if path else (False, 'nothing to report yet: run a scan first')
        if what == 'net_keep':
            try:
                n = netscan.keep_in_vault()
            except (netscan.Refused, OSError) as exc:
                return False, str(exc)
            net.forget()
            return True, '%d case(s) moved into the job vault' % n
        if what == 'net_vault':
            if netscan.vault_state() == 'open':
                return True, 'the job vault is open'
            if not os.path.exists(VAULT_TOOL):
                return False, 'the job vault tool is not installed'
            if netscan.vault_state() == 'none':
                return False, 'no job vault on this kit yet: make one in a terminal with: sudo digi-jobvault create'
            try:
                spawn(terminal('sh', '-c', 'echo "Job vault: type its passphrase."; sudo %s open; echo; '
                       'printf "Enter closes this window. "; read x' % VAULT_TOOL), env)
            except OSError:
                return False, 'could not open a terminal: in one, type: sudo digi-jobvault open'
            return True, 'a terminal asks for the vault passphrase'
        if what == 'net_lab' and isinstance(a.get('on'), bool):
            if not os.path.exists(RANGE_TOOL):
                return False, 'the practice-range link is not set up on this kit'
            verb = 'up' if a['on'] else 'down'

            def link():
                r = run(['sudo', '-n', RANGE_TOOL, verb], 30)
                net.forget()
                return ((r.stdout or r.stderr).strip().splitlines() or ['no answer'])[0][:160] if r else 'did not run'
            background(link, 'practice range')
            return True, 'switching the practice-range link ' + ('on' if a['on'] else 'off')
        return False, 'unknown action'

    def lab(text):
        run(['logger', '-t', 'digi-lab', text], 5)

    def last_line(r, fallback):                   # what a root tool said last: its answer, else its complaint
        for text in ((r.stdout, r.stderr) if r is not None else ()):
            said = (text or '').strip().splitlines()
            if said:
                return said[-1][:160]
        return fallback

    def monitor_on():
        if os.path.exists('/sys/class/net/wlan0mon'):
            return None
        r = run(['sudo', '-n', MONITOR_TOOL, 'start'], 60)
        if r is None or r.returncode != 0 or not os.path.exists('/sys/class/net/wlan0mon'):
            return 'monitor mode did not come on: ' + last_line(r, 'digi-monitor did not run')
        return None

    def vault_is_open():
        return job_vault_open()

    def vault_open(pw):
        """Open the job vault with the passphrase typed on the kit's own screen: to the vault tool on its stdin, one
        try. Never logged, stored or sent back."""
        if vault_is_open():
            return True, 'the job vault is open'
        if not isinstance(pw, str) or not pw or len(pw) > 512:
            return False, 'type the job vault passphrase'
        if not os.path.exists(VAULT_TOOL):
            return False, 'the job vault tool is not on this kit'
        try:
            r = subprocess.run(['sudo', '-n', VAULT_TOOL, 'open', '--stdin'], input=pw.encode('utf-8'),
                               stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=120)
        except (OSError, subprocess.SubprocessError):
            return False, 'the job vault did not open (its tool did not answer)'
        lines = r.stdout.decode('utf-8', 'replace').strip().splitlines()
        if r.returncode == 0 and vault_is_open():
            return True, 'job vault open'
        return False, (lines[-1] if lines else 'the job vault did not open')[:120]

    def vault_act(what, a):
        if what == 'vault_open':
            return vault_open(a.get('pass'))
        if not vault_is_open():
            return True, 'the job vault is closed'
        try:
            r = subprocess.run(['sudo', '-n', VAULT_TOOL, 'close'], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                               timeout=60)
        except (OSError, subprocess.SubprocessError):
            return False, 'the job vault did not close (its tool did not answer)'
        lines = r.stdout.decode('utf-8', 'replace').strip().splitlines()
        return (r.returncode == 0 and not vault_is_open()), (lines[-1] if lines else 'job vault closed')[:120]

    def wifi_audit_act(what, a):
        if wifiaudit is None or not os.path.exists(WA_TOOL):
            return False, 'the Wi-Fi audit tools are not installed'
        if what == 'wa_stop':
            def stop():
                msgs = [last_line(run(['sudo', '-n', WA_TOOL, 'stop'], 25), 'digi-wifi-audit did not run')]
                if a.get('back') and os.path.exists('/sys/class/net/wlan0mon') and radar.flock.running():
                    msgs.append('monitor mode stays on: %s uses it (the radar)' % radar.mon_who())
                elif a.get('back') and os.path.exists('/sys/class/net/wlan0mon'):
                    r = run(['sudo', '-n', MONITOR_TOOL, 'stop'], 60)
                    msgs.append('Wi-Fi given back' if r is not None and r.returncode == 0 else 'monitor mode is still on')
                return '; '.join(m for m in msgs if m) or 'stopped'
            background(stop, 'Wi-Fi audit')
            return True, 'stopping the audit action' + (' and giving the Wi-Fi back' if a.get('back') else '')
        if what == 'wa_save':
            # Save capture: the newest handshake capture kept in memory goes into the job vault (its sniff folder),
            # the only place one is ever saved, so it survives a restart (10 Dec 2026: a restart lost one). With the
            # vault closed the page asks for its passphrase and sends it along: the vault opens, then the save.
            vault = os.path.join(VAULT_DIR, 'sniff')       # wifiaudit.VAULT_SNIFF, the runner's only save place
            if wifiaudit.status() > 0:
                return False, 'stop the run first: its capture is still being written'
            if not vault_is_open():
                if not a.get('pass'):
                    return False, 'the job vault is closed: open it first (a capture is only ever saved there)'
                ok, msg = vault_open(a.get('pass'))
                if not ok:
                    return False, msg
            try:
                os.makedirs(vault, mode=0o700, exist_ok=True)     # a vault that never held a capture has no sniff folder
            except OSError as exc:
                return False, 'could not make the vault\'s sniff folder: %s' % (exc.strerror or exc)
            r = run(['sudo', '-n', WA_TOOL, 'save', '--to', vault], 25)
            return (r is not None and r.returncode == 0), last_line(r, 'digi-wifi-audit did not run')
        if what == 'wa_run':
            # Stock Kali transmit tools, ungated for hand-use: the operator picked the target off the Wi-Fi scan.
            # No signed scope on the kit; the root runner still keeps the time cap and the on-kit log.
            action, bssid, essid = a.get('action'), a.get('bssid'), a.get('essid')
            secs, channel, client = a.get('secs'), a.get('channel'), a.get('client')
            if action not in wifiaudit.ACTIONS:
                return False, 'unknown action'
            if bssid is not None and not wifiaudit.norm_bssid(bssid):
                return False, 'bad BSSID'
            target = essid if action == 'mdk4_beacon' else bssid
            if not target:
                return False, 'a target is required'
            if radar.csi.running():
                return False, 'Wi-Fi sensing is on (the radar): turn it off there first'
            if radar.flock.running():
                return False, radar.mon_who() + ' is on (the radar): turn it off there first'
            if wifiaudit.status() > 0:
                return False, 'an audit action is already running'
            try:
                secs = max(5, min(wifiaudit.HARD_MAX_SECS, int(secs or 120)))
            except (TypeError, ValueError):
                return False, 'bad duration'
            ch = None
            if channel not in (None, ''):
                if type(channel) is not int or not (1 <= channel <= 14 or 32 <= channel <= 177):
                    return False, 'bad channel'
                ch = channel
            outdir, where = capture_dir(vault_is_open())

            def go():
                if sniff.running():                      # one radio: take it from the sniffer, keep monitor mode on
                    run(['sudo', '-n', SNIFF_TOOL, 'stop'], 20)
                    sniff.memo.clear()
                if sniff.kismet(fresh=True):
                    run(['sudo', '-n', SNIFF_TOOL, 'kismet', 'off'], 30)
                    sniff.memo.clear()
                err = monitor_on()
                if err:
                    return err
                cmd = ['sudo', '-n', WA_TOOL, 'run', '--action', action, '--secs', str(secs), '--outdir', outdir]
                if bssid:
                    cmd += ['--bssid', bssid]
                if essid:
                    cmd += ['--essid', essid]
                if ch is not None:
                    cmd += ['--channel', str(ch)]
                if isinstance(client, str) and client[:40]:
                    cmd += ['--client', client[:40]]
                return last_line(run(cmd, 30), 'digi-wifi-audit did not run')
            background(go, 'Wi-Fi audit: %s' % action)
            return True, 'starting %s against %s (the sniffer stops, monitor mode on, the Wi-Fi leaves its network)%s' % (
                action, target, ('; ' + where) if action in wifiaudit.CAPTURES else '')
        return False, 'unknown audit request'

    def sniff_act(what, a):
        if not os.path.exists(SNIFF_TOOL):
            return False, 'the sniffers are not installed'
        busy = sniff.running() or sniff.kismet()
        if (radar.csi.running() or radar.flock.running()) and \
                ((what == 'sniff' and a.get('mode') == 'wifi') or (what == 'kismet' and a.get('on') is True)):
            return False, ('Wi-Fi sensing' if radar.csi.running() else radar.mon_who()) + \
                ' is on (the radar): turn it off there first'
        if what == 'sniff':
            mode = a.get('mode')
            if time.time() - sniff.starting < 20:
                return False, 'still starting: a moment'
            if busy:
                return False, 'a sniffer is running: stop it first (one at a time)'
            if mode == 'wifi':
                def go():
                    try:
                        err = monitor_on()
                        if err:
                            return err
                        r = run(['sudo', '-n', SNIFF_TOOL, 'wifi', '--band', 'abg'], 20)
                        return 'listening on wlan0mon' if r is not None and r.returncode == 0 else last_line(r, 'digi-sniff did not run')
                    finally:
                        sniff.starting = 0.0
                sniff.starting = time.time()
                background(go, 'Wi-Fi sniffer')
                return True, 'starting the Wi-Fi sniffer: monitor mode on, the Wi-Fi leaves its network'
            if mode == 'net':
                ls = net.links() if net is not None else []
                ok = [l['iface'] for l in ls]
                iface = a.get('iface') or (ok[0] if ok else None)
                if iface not in ok:
                    return False, 'not connected: the packet capture needs a connected Wi-Fi or Ethernet link'
                r = run(['sudo', '-n', SNIFF_TOOL, 'net', iface], 20)
                if r is not None and r.returncode == 0:
                    return True, 'packet capture listening on %s' % iface
                return False, last_line(r, 'digi-sniff did not run')
            return False, 'unknown sniffer'
        if what == 'sniff_cmd':
            c = a.get('c') or {}
            ch = c.get('ch')
            if c.get('cmd') == 'band' and c.get('band') in ('abg', 'bg', 'a'):
                pass
            elif c.get('cmd') == 'channel' and (ch is None or (type(ch) is int and (1 <= ch <= 14 or 32 <= ch <= 177))):
                pass
            elif c.get('cmd') == 'save' and isinstance(c.get('on'), bool):
                pass
            else:
                return False, 'unknown sniffer setting'
            if not sniff.running():
                return False, 'the sniffer is not running'
            return (True, '') if sniff.send({k: c[k] for k in ('cmd', 'band', 'ch', 'on') if k in c}) else (False, 'the sniffer does not answer')
        if what == 'sniff_stop':
            back = a.get('back') is True

            def stop():
                msgs = []
                if sniff.running():
                    msgs.append(last_line(run(['sudo', '-n', SNIFF_TOOL, 'stop'], 20), 'digi-sniff did not run'))
                if sniff.kismet(fresh=True):
                    msgs.append(last_line(run(['sudo', '-n', SNIFF_TOOL, 'kismet', 'off'], 30), 'Kismet did not answer'))
                if back and os.path.exists('/sys/class/net/wlan0mon') and radar.flock.running():
                    msgs.append('monitor mode stays on: %s uses it (the radar)' % radar.mon_who())
                elif back and os.path.exists('/sys/class/net/wlan0mon'):
                    r = run(['sudo', '-n', MONITOR_TOOL, 'stop'], 60)
                    msgs.append('Wi-Fi given back' if r is not None and r.returncode == 0 else 'monitor mode is still on')
                sniff.memo.clear()
                return '; '.join(m for m in msgs if m) or 'nothing was running'
            background(stop, 'Kismet' if sniff.kismet() and not sniff.running() else 'Sniffer')
            return True, 'stopping' + (' and giving the Wi-Fi back' if back else '')
        if what == 'kismet' and isinstance(a.get('on'), bool):
            if a['on']:
                if time.time() - sniff.starting < 20:
                    return False, 'still starting: a moment'
                if busy:
                    return False, 'a sniffer is running: stop it first (one at a time)'

                def start():
                    try:
                        err = monitor_on()
                        if err:
                            return err
                        r = run(['sudo', '-n', SNIFF_TOOL, 'kismet', 'on'], 45)
                        if r is not None and r.returncode == 0:
                            return 'listening; A on “Kismet page” opens its page'
                        return last_line(r, 'digi-sniff did not run')
                    finally:
                        sniff.starting = 0.0
                        sniff.memo.clear()
                sniff.starting = time.time()
                background(start, 'Kismet')
                return True, 'starting Kismet: monitor mode on, the Wi-Fi leaves its network'

            def off():
                r = run(['sudo', '-n', SNIFF_TOOL, 'kismet', 'off'], 30)
                sniff.memo.clear()
                return last_line(r, 'digi-sniff did not run') + '; monitor mode stays on until the Wi-Fi row gives it back'
            background(off, 'Kismet')
            return True, 'stopping Kismet'
        if what == 'kismet_page':
            if not sniff.kismet():
                return False, 'Kismet is not running'
            try:
                spawn(['chromium', '--app=' + KISMET_URL, '--user-data-dir=' + browser_dir, '--class=DigiRadio',
                       '--no-first-run', '--no-default-browser-check', '--password-store=basic',
                       '--disable-background-networking'], env)
            except OSError as exc:
                return False, 'could not open the page: %s' % exc
            return True, "opening Kismet's page (the trackball works there)"
        if what == 'wireshark':
            f = sniff.saved(fresh=True)
            helper = '/usr/share/kali-menu/helper-scripts/wireshark.sh'
            try:
                spawn(['wireshark', '-r', f] if f else [helper] if os.path.exists(helper) else ['wireshark'], env)
            except OSError:
                return False, 'Wireshark is not installed'
            lab('Wireshark opened from the radio app%s (lab only)' % (' on ' + f if f else ''))
            return True, 'opening %s in Wireshark' % os.path.basename(f) if f else 'opening Wireshark (nothing saved yet)'
        return False, 'unknown action'

    def full_state(radar_on, net_iface=None, ps_on=False, sat_on=False, files_key=None, wd_on=False):
        st = state_fn()
        m = (st.get('mode') or {}).get('mode')
        if m == 'listen':
            try:
                st['data'] = json.load(open(os.path.join(rt, 'listen.json')))
            except (OSError, ValueError):
                st['data'] = None
            st['data_alive'] = listen_running()
        elif m == 'p25':
            st['data'] = p25.snapshot()
        elif m == 'dv':
            st['data'] = dv.snapshot()
        st['kit'] = dict(kit.data, mesh=mesh.which(kit.data.get('mesh'))) if kit.data.get('t') else kit.data
        try:                                               # where the maps open: the GPS, else its last fix, else none
            _p = psn.position(kit.data.get('gps'))
            st['pos'] = {'lat': round(_p[0], 2), 'lon': round(_p[1], 2), 'src': _p[2]} if _p else None
        except Exception:
            st['pos'] = None
        st['meshb'] = mesh.brief()
        try:                                               # a phone asking to pair (digi-phone-web): its code, for this screen
            with open(PHONE_PAIR) as fh:
                pj = json.load(fh)
            if re.fullmatch(r'\d{6}', str(pj.get('code', ''))) and float(pj.get('until', 0)) > time.time():
                st['pair'] = {'code': str(pj['code']), 'secs': int(float(pj['until']) - time.time())}
        except (OSError, ValueError, TypeError, AttributeError):
            pass
        try:                                               # the phone-access window (digi-phone-web serves only while it is open)
            with open(PHONE_REMOTE) as fh:
                left = int(float(json.load(fh).get('until', 0)) - time.time())
        except (OSError, ValueError, TypeError, AttributeError):
            left = 0
        links, fp, fps, adapters, slots = [], '', '', [], ['', '']
        try:                                               # where Web Access answers + the adapters it can use and the two chosen (digi-phone-web)
            with open(PHONE_SERVING) as fh:
                sv = json.load(fh)
            for l in sv.get('links', [])[:6]:
                url, via = str(l.get('url', '')), str(l.get('via', ''))[:24]
                if re.fullmatch(r'https?://\d{1,3}(\.\d{1,3}){3}:\d{2,5}', url):
                    links.append({'url': url, 'via': via})
            f = str(sv.get('fingerprint') or '')            # the SHA-256 of the certificate a device installs
            if re.fullmatch(r'([0-9A-F]{2}:){31}[0-9A-F]{2}', f):
                fp = f
            f = str(sv.get('served') or '')                 # ...and of the one the page presents (the browser's warning shows it)
            if re.fullmatch(r'([0-9A-F]{2}:){31}[0-9A-F]{2}', f):
                fps = f
            for a in (sv.get('adapters') or [])[:8]:         # the adapters Settings can offer in the two dropdowns
                ifc, addr, lb = str(a.get('ifc', '')), str(a.get('addr', '')), str(a.get('label', ''))[:24]
                if re.fullmatch(r'[a-z0-9@._-]{1,16}', ifc) and re.fullmatch(r'\d{1,3}(\.\d{1,3}){3}', addr):
                    adapters.append({'ifc': ifc, 'addr': addr, 'label': lb})
            sl = sv.get('slots')
            if isinstance(sl, list):
                slots = ([(str(x) if re.fullmatch(r'[a-z0-9@._-]{1,16}', str(x)) else '') for x in sl[:2]] + ['', ''])[:2]
        except (OSError, ValueError, TypeError, AttributeError):
            pass
        st['phone_remote'] = {'on': left > 0, 'secs': max(0, left), 'links': links, 'fp': fp, 'fps': fps,
                              'adapters': adapters, 'slots': slots}
        try:
            st['satb'] = sat.brief()
            if sat_on:
                st['sat'] = sat.snapshot()
        except Exception as exc:                         # the Satellites screen must never stop the radio's page
            st['satb'] = {'err': str(exc)[:120]}
        goto = os.path.join(rt, 'page-goto')               # the desktop's Mesh icon: open on that screen
        try:
            if time.time() - os.path.getmtime(goto) < 15:
                g = open(goto).read().strip()
                if re.fullmatch(r'[a-z]{2,12}', g):
                    st['goto'] = g
            os.unlink(goto)
        except OSError:
            pass
        st['boot'] = boot
        if radar_on:
            st['radar'] = radar.snapshot()
        if ps_on:
            try:
                st['ps'] = psn.snapshot(kit.data)
            except Exception as exc:                     # the Police screen must never stop the radio's page
                st['ps'] = {'installed': True, 'err': str(exc)[:160]}
        if fmlib is not None:
            st['tags'] = tags.block()                    # the tracker beep: what it is doing, and what it said
        try:
            st['wd'] = wd.brief()                        # the survey's row on the Wi-Fi screen (small, always there)
            if wd_on:
                st['wardrive'] = wd.snapshot()           # ...and the whole thing while its own screen is open
        except Exception as exc:                         # the survey must never stop the radio's page
            st['wd'] = {'ok': False, 'on': False, 'err': str(exc)[:120]}
        try:
            st['sniff'] = sniff.brief()
            st['wa'] = wa.brief()
            st['ai_drive'] = ai_drive()
            if net is not None:                          # the links a packet capture can use, and where saving goes
                st['sniff']['links'] = [{k: l[k] for k in ('iface', 'kind', 'label', 'name', 'scope', 'addr')} for l in net.links()]
                st['sniff']['vault'] = netscan.vault_state()
        except Exception as exc:                         # the Wi-Fi screen must never stop the radio's page either
            st['sniff'] = {'running': False, 'err': str(exc)[:120]}
        if txlib is not None:
            try:                                         # what the transmit engine can do, and what it has done
                radios = txlib.tx_devices_cached()
                st['tx'] = {'radios': [d['label'] for d in radios],
                            'cap_secs': txlib.HARD_MAX_SECS, 'max_repeats': txlib.MAX_REPEATS,
                            'gain': txlib.DEFAULT_GAIN_DB, 'log': txlib.audit_tail(8)}
                if sweep is not None:
                    st['tx']['brute'] = sweep.state()    # OOK Brute: the plan shown and how far it has run
            except Exception as exc:                     # the transmit block must never stop the radio's page
                st['tx'] = {'radios': [], 'err': str(exc)[:120]}
        if txstream is not None:
            try:                                         # the Ham radio: VFO, S-meter, mode, memories, the PTT
                st['ham'] = ham_state()
            except Exception as exc:                     # the Ham screen must never stop the radio's page
                st['ham'] = {'err': str(exc)[:120]}
        if vorrx is not None:
            try:                                         # the bearing from a VOR beacon (off until asked)
                st['vor'] = vor.state()
            except Exception as exc:
                st['vor'] = {'on': False, 'err': str(exc)[:120]}
        if selfcheckmod is not None:
            with lock:                                   # the self-check: on/off, and what it found
                st['selfcheck'] = {'running': selfchk['running'], 'items': list(selfchk['items']),
                                   'at': round(selfchk['at'], 1), 'summary': selfchk['summary'],
                                   'total': len(selfcheckmod.CHECKS)}
        if epirb is not None:
            with lock:                                   # a recording read for 406 MHz distress beacons
                st['epirb'] = {'running': beac['running'], 'name': beac['name'], 'summary': beac['summary'],
                               'err': beac['err'], 'at': round(beac['at'], 1), 'file': beac['file'],
                               'beacons': list(beac['beacons']), 'skipped': list(beac['skipped']),
                               'band': list(epirb.BAND_MHZ)}
        if tetralib is not None:
            with lock:                                   # a recording read for a TETRA downlink
                st['tetra'] = {'running': tetr['running'], 'name': tetr['name'], 'summary': tetr['summary'],
                               'err': tetr['err'], 'at': round(tetr['at'], 1), 'file': tetr['file'],
                               'signal': dict(tetr['signal']), 'decoder': tetr['decoder'],
                               'rows': list(tetr['rows'])[:60],
                               'have_decoder': tetralib.have_decoder(),
                               'checked': ('every bit of 400 bursts built by osmo-tetra comes back, and '
                                           'tetra-kit\'s decoder reads the same timeslots out of ours - '
                                           'but this has never seen a real TETRA signal')}
        if kisstnc is not None:                          # the KISS endpoint, if it has been opened
            srv = kiss['srv']
            st['kiss'] = (srv.state() if srv is not None else
                          {'running': False, 'host': kisstnc.HOST, 'port': kisstnc.PORT, 'clients': 0,
                           'counts': {'in': 0, 'out': 0, 'bad': 0, 'params': 0, 'connected': 0},
                           'heard': [], 'sent': [], 'params': {}, 'err': ''})
            st['kiss']['kissutil'] = kisstnc.have_kissutil()
        if siglib is not None:
            with lock:                                   # a recording read for pagers and tone signalling
                st['signals'] = {'running': sigr['running'], 'name': sigr['name'], 'summary': sigr['summary'],
                                 'err': sigr['err'], 'at': round(sigr['at'], 1), 'file': sigr['file'],
                                 'pagers': list(sigr['pagers']), 'tones': list(sigr['tones']),
                                 'mdc': list(sigr['mdc']), 'mdc_err': sigr['mdc_err'],
                                 'flex': list(sigr['flex']), 'alerts': list(sigr['alerts']),
                                 'twotone': [dict(t, words=siglib.two_tone_words(t))
                                             for t in sigr['twotone']]}
        if iqread is not None:
            with lock:                                   # a recording read back as a remote
                st['iqread'] = {'running': iqr['running'], 'name': iqr['name'], 'summary': iqr['summary'],
                                'err': iqr['err'], 'at': round(iqr['at'], 1), 'file': iqr['file'],
                                'named': list(iqr['named']),
                                # only what the screen shows: the pulse histograms and the raw rows stay in
                                # the hub, so a long recording does not bloat every /api/state
                                'records': [{'bits': r.get('bits'), 'code': r.get('code_hex'),
                                             'family': r.get('family'), 'family_key': r.get('family_key'),
                                             'fields': r.get('fields') or {},   # the chip's ID and button
                                             'words': (subghz.summary(r) if subghz else ''),
                                             'mhz': r.get('mhz'), 'flex': r.get('flex')}
                                            for r in iqr['records']]}
        try:                                             # the sound as a shape: just on/off here, arrays on /api/scope
            st['scope'] = scope.brief()
        except Exception as exc:
            st['scope'] = {'on': False, 'err': str(exc)[:120]}
        try:                                             # the weather watch (off until asked)
            st['wx'] = wx.state(wx_freq(), bool(wx_listen().get('open')))
        except Exception as exc:
            st['wx'] = {'on': False, 'err': str(exc)[:120]}
        try:                                             # maritime DSC on channel 70 (off until asked)
            st['dsc'] = dsc.state(wx_freq(), (wx_listen().get('mode') or None))
        except Exception as exc:                         # a decoder must never stop the radio's page
            st['dsc'] = {'on': False, 'have': False, 'err': str(exc)[:120]}
        try:                                             # HD Radio through nrsc5 (off until asked)
            st['hd'] = hd.state(wx_freq())
        except Exception as exc:                         # a decoder bridge must never stop the radio's page
            st['hd'] = {'on': False, 'have': False, 'err': str(exc)[:120]}
        try:                                             # digital TV through datvrx (off until asked)
            st['datv'] = datv.state(wx_listen().get('rate'))
        except Exception as exc:                         # a decoder bridge must never stop the radio's page
            st['datv'] = {'on': False, 'have': False, 'err': str(exc)[:120]}
        try:                                             # FT8 / FT4 / WSPR through jt9 (off until asked)
            st['hf'] = hf.state(wx_freq(), (wx_listen().get('mode') or None))
        except Exception as exc:                         # a decoder bridge must never stop the radio's page
            st['hf'] = {'on': False, 'have': False, 'err': str(exc)[:120]}
        if cwrx is not None:
            try:                                         # Morse read off the receiver's sound (off until asked)
                st['cw'] = morse.state()
            except Exception as exc:                     # the Morse block must never stop the radio's page
                st['cw'] = {'on': False, 'err': str(exc)[:120]}
        if digifiles is not None:
            try:                                         # the Files screen: folder counts always, one listing on ask
                st['files'] = {'folders': digifiles.summary()}
                if files_key:
                    st['files']['key'] = files_key
                    st['files']['items'] = digifiles.listing(files_key)
            except Exception as exc:                     # the Files screen must never stop the radio's page
                st['files'] = {'err': str(exc)[:120]}
        if net is not None:
            try:
                st['netrun'] = net.brief()               # a running scan, for the home tile and the header
                if net_iface is not None:
                    st['net'] = net.state(net_iface)
            except Exception as exc:                     # the Network screen must never stop the radio's page
                st['net_err'] = str(exc)[:160]
        with lock:
            st['notes'] = list(notes)
        return st

    def meta():
        return {'bands': [[k, b['label'], b['mode'], len(b['ch']), b['def']] for k, b in bands.items()],
                'sites': [[k, v[0]] for k, v in sites.items()],
                'tools': [{k: l[k] for k in ('id', 'name', 'comment', 'cats')} for l in launchers()],
                'net': net is not None, 'sniff': os.path.exists(SNIFF_TOOL), 'wifiaudit': os.path.exists(WA_TOOL), 'version': 5,
                'rx': {'opts': rxlib.OPTS, 'modes': rxlib.MODES, 'gains': rxlib.RTL_GAINS, 'defbw': rxlib.DEF_BW,
                       'limits': rxlib.BW_LIMITS} if rxlib else None}

    class Handler(http.server.BaseHTTPRequestHandler):
        def send(self, code, body, ctype, cache=None):
            self.send_response(code)
            self.send_header('Content-Type', ctype)
            self.send_header('Content-Length', str(len(body)))
            self.send_header('Cache-Control', cache or 'no-store')
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.send_header('Content-Security-Policy', csp)
            self.end_headers()
            self.wfile.write(body)

        def json(self, obj, code=200):
            self.send(code, json.dumps(obj, separators=(',', ':')).encode(), 'application/json')

        def do_GET(self):
            if self.headers.get('Host') not in allowed_hosts:
                return self.send(403, b'forbidden', 'text/plain')
            path, _, query = self.path.partition('?')
            if path == '/api/state':
                args = query.split('&')
                vp = next((x[3:] for x in args if re.fullmatch(r'vp=\d{2,5}x\d{2,5}x[\d.]{1,6}', x)), None)
                if vp:                          # the page's size, for checking the layout on the kit itself
                    with open(os.path.join(rt, 'page-viewport'), 'w') as fh:
                        fh.write(vp + '\n')
                ni = next((x[4:] for x in args if re.fullmatch(r'net=[A-Za-z0-9_.:-]{0,15}', x)), None)
                fk = next((x[6:] for x in args if re.fullmatch(r'files=[a-z]{1,12}', x)), None)
                if fk and (digifiles is None or fk not in digifiles.ROOTS):
                    fk = None                   # only the folders digifiles knows; anything else is ignored
                return self.json(full_state('radar=1' in args, ni, 'ps=1' in args, 'sat=1' in args, fk,
                                            'wd=1' in args))
            if path == '/api/file':          # one text file's contents, for the Files screen's detail pane
                if digifiles is None:
                    return self.json({'ok': False, 'err': 'digifiles.py is not on this kit'})
                q = urllib.parse.parse_qs(query)
                try:
                    txt = digifiles.read_text((q.get('folder') or [''])[0], (q.get('name') or [''])[0])
                except digifiles.Denied as exc:
                    return self.json({'ok': False, 'err': str(exc)})
                except Exception:
                    return self.json({'ok': False, 'err': 'it could not be read'})
                return self.json({'ok': True, 'text': txt})
            if path == '/api/inspect':       # report on a .fap or .sub - read and judged, never run
                if digifiles is None:
                    return self.json({'ok': False, 'err': 'digifiles.py is not on this kit'})
                q = urllib.parse.parse_qs(query)
                try:
                    rep = digifiles.inspect((q.get('folder') or [''])[0], (q.get('name') or [''])[0])
                except digifiles.Denied as exc:
                    return self.json({'ok': False, 'err': str(exc)})
                except Exception:
                    return self.json({'ok': False, 'err': 'it could not be read'})
                rep.pop('imports', None)      # the screen shows requirements, not five hundred symbol names
                return self.json({'ok': True, 'look': rep})
            if path == '/api/brands':        # what frames this kit can build for named devices, and their sources
                if brandlib is None:
                    return self.json({'ok': False, 'err': 'brands.py is not on this kit'})
                try:
                    fams = famlib.families() if famlib else []
                    if ookbrute is not None:                 # which parts of each family OOK Brute can sweep
                        for f in fams:
                            f['sweep'] = ookbrute.sweepable(f['key'])
                    return self.json({'ok': True, 'brands': brandlib.brands(),
                                      'families': fams,
                                      'family_note': (famlib.UNIT_SOURCE if famlib else ''),
                                      'modes': (txmodes.modes() if txmodes else []),
                                      'ctcss': list(txmodes.CTCSS) if txmodes else [],
                                      'secplus': ({'buttons': [secpluslib.BUTTONS[k] for k in (1, 0, 2)],
                                                   'bands': list(secpluslib.MHZ),
                                                   'increment': secpluslib.INCREMENT,
                                                   'checked': 'rtl_433 reads back the fixed code and the '
                                                              'counter exactly - and the button names here '
                                                              'are its own'}
                                                  if secpluslib else None),
                                      'signalling': (siglib.families() if siglib else []),
                                      'multimon': bool(siglib and siglib.have_multimon()),
                                      'sig_note': (siglib.NOT_SHIPPED if siglib else {}),
                                      'keeloq': ({'model': keeloqlib.MODEL, 'bits': keeloqlib.BITS,
                                                  'te': list(keeloqlib.TE_US), 'mhz': list(keeloqlib.MHZ),
                                                  'checked': 'rtl_433 reads the serial, the button, the '
                                                             'hopping value and both flags back exactly',
                                                  'cannot': 'it cannot open anything: the hopping half '
                                                            'needs a 64-bit manufacturer key that is not '
                                                            'in the frame and not derivable from captures'}
                                                 if keeloqlib else None),
                                      'mdc': ({'corrects': mdclib.CORRECTS, 'dmin': mdclib.DMIN,
                                               'checked': 'our frames are bit for bit the same as '
                                                          'the reference encoder we did not write, '
                                                          'and its decoder reads ours back'}
                                              if mdclib else None),
                                      'rds': ({'band': [rdstx.FM_LO, rdstx.FM_HI], 'ptys': list(rdslib.PTY),
                                               'default_mhz': 98.1, 'max_gain_db': rdstx.MAX_GAIN_DB,
                                               'rule': rdstx.RULE,
                                               'checked': 'rdslib’s own receiver reads the station back '
                                                          'after the signal is FM-demodulated - the same '
                                                          'decoder that reads real stations'}
                                              if (rdstx and rdslib) else None)})
                except Exception as exc:
                    return self.json({'ok': False, 'err': str(exc)[:90]})
            if path == '/api/scope':         # the sound's shape, while that pane is open (no state, no history kept)
                return self.json(scope.data())
            if path == '/api/iqlook':        # the Rec tab: the envelope of one recording and the cut it suggests
                if iqtrim is None:
                    return self.json({'ok': False, 'err': 'iqtrim.py is not on this kit'})
                q = urllib.parse.parse_qs(query)
                rp = rec_path((q.get('name') or [''])[0])
                if rp is None:
                    return self.json({'ok': False, 'err': 'that recording is gone'})
                try:
                    over = float((q.get('over') or [iqtrim.OVER_DB])[0])
                    pad = int(float((q.get('pad') or [iqtrim.PAD_MS])[0]))
                except (TypeError, ValueError):
                    return self.json({'ok': False, 'err': 'bad request'})
                try:
                    r = iqtrim.look(rp, over=over, pad_ms=pad)
                except iqtrim.Refused as exc:
                    return self.json({'ok': False, 'err': str(exc)})
                except Exception:
                    return self.json({'ok': False, 'err': 'it could not be measured'})
                return self.json(dict(r, ok=True))
            if path == '/api/sniff':
                body = sniff.raw()
                if not body:
                    return self.send(204, b'', 'application/json')
                t = re.fullmatch(r't=([\d.]{1,20})', query)
                try:
                    if t and json.loads(body).get('t') == float(t.group(1)):
                        return self.send(204, b'', 'application/json')
                except ValueError:
                    pass
                return self.send(200, body, 'application/json')
            if path.startswith('/api/net/'):
                q = dict(x.split('=', 1) for x in query.split('&') if '=' in x)
                iface = q.get('iface', '')
                if net is None or not re.fullmatch(r'[A-Za-z0-9_.:-]{1,15}', iface):
                    return self.send(404, b'not found', 'text/plain')
                try:
                    if path == '/api/net/case':
                        c = net.case(iface)
                        if c is None or (re.fullmatch(r'\d{1,9}', q.get('rev', '')) and int(q['rev']) == c.get('rev')):
                            return self.send(204, b'', 'application/json')
                        return self.json(c)
                    if path == '/api/net/dev':
                        p = net.dev(iface, str(ipaddress.IPv4Address(q.get('ip', ''))))
                        return self.json(p) if p else self.send(404, b'not found', 'text/plain')
                    if path == '/api/net/report':
                        body = net.report(iface)
                        return self.send(200, body.encode(), 'text/html; charset=utf-8') if body else self.send(404, b'not found', 'text/plain')
                except (ValueError, OSError, KeyError, TypeError):
                    pass
                return self.send(404, b'not found', 'text/plain')
            if path == '/api/audio':                       # the receiver's sound as an MP3 stream, for a browser (Web Access)
                if not listen_running():
                    return self.send(503, b'the receiver is not running', 'text/plain')
                q = audio.add()
                if q is None:
                    return self.send(503, b'audio could not start', 'text/plain')
                try:
                    self.send_response(200)
                    self.send_header('Content-Type', 'audio/mpeg')
                    self.send_header('Cache-Control', 'no-store')
                    self.send_header('X-Content-Type-Options', 'nosniff')
                    self.end_headers()
                    while True:
                        try:
                            chunk = q.get(timeout=20)
                        except queue.Empty:
                            break                          # no sound for 20 s: end the stream
                        if chunk is None:
                            break
                        self.wfile.write(chunk)
                except (BrokenPipeError, ConnectionError, OSError):
                    pass
                finally:
                    audio.remove(q)
                return
            if path == '/api/meta':
                return self.json(meta())
            if path == '/api/sat/img':                    # a satellite picture (the Satellites folder only)
                q = {k: v[0] for k, v in urllib.parse.parse_qs(query).items()}
                p = sat.image(q.get('f', ''))
                if p is None:
                    return self.send(404, b'not found', 'text/plain')
                with open(p, 'rb') as fh:
                    body = fh.read()
                return self.send(200, body, 'image/jpeg' if p.lower().endswith(('.jpg', '.jpeg')) else 'image/png')
            if path == '/api/mesh':                       # the Mesh page: both engines' state
                return self.json({'mc': mesh.ask('mc', {'op': 'state'}, 6), 'mt': mesh.ask('mt', {'op': 'state'}, 6),
                                  'on': mesh.which(kit.data.get('mesh'))})
            if path.startswith('/api/mesh/'):
                what = path[10:]
                q = {k: v[0] for k, v in urllib.parse.parse_qs(query).items()}
                m = q.get('m') or (q.get('thread') or q.get('node') or '')[:2]
                if m not in ('mc', 'mt') or what not in ('nodes', 'msgs', 'packets', 'settings', 'admin', 'channels', 'qr'):
                    return self.send(404, b'not found', 'text/plain')
                obj = {'op': what}
                for k, rx in (('thread', r'(mc|mt):[A-Za-z0-9_.:!#-]{1,140}'), ('node', r'(mc|mt):[A-Za-z0-9!]{1,64}'),
                              ('limit', r'\d{1,3}'), ('section', r'[a-z_]{1,24}'), ('url', r'1')):
                    v = q.get(k)
                    if v is not None:
                        if not re.fullmatch(rx, v):
                            return self.send(400, b'bad request', 'text/plain')
                        obj[k] = int(v) if k == 'limit' else (v == '1') if k == 'url' else v
                r = mesh.ask(m, obj, 15)
                if what == 'qr' and r.get('ok') and not r.get('svg') and r.get('text'):
                    q2 = mesh.ask('mc', {'op': 'qrtext', 'text': r['text']}, 10)    # the MeshCore engine draws QR codes
                    r['svg'] = q2.get('svg')
                return self.json(r)
            if path == '/api/recs':                       # the Rec tab: the recordings on this kit
                return self.json(recs())
            if path == '/api/favs':                       # the Lists panel: every group (bands as their range)
                if rxlib is None:
                    return self.json({'seq': 0, 'groups': []})
                out = rxlib.brief(favs())
                g = rx_group('ps')
                if g is not None:
                    out = dict(out, groups=out['groups'] + [g])
                return self.json(out)
            if path == '/api/radar/dev':                  # one radar device's details (the kit's own screen only)
                m = re.fullmatch(r'key=([0-9a-f]{10}|router)', query)
                p = radar.detail(m.group(1)) if m else None
                if p and radar.tw is not None and m.group(1) != 'router':
                    # The tracker card rides along with the details the pane is already fetching: one
                    # request, and the over-time half sits next to what the advertisement said.
                    try:
                        addr, _dev = tags.find(m.group(1))
                        c = radar.tw.card(addr) if addr else None
                        if c:
                            c.pop('addr', None)           # the page never gets a full address
                            with radar.lock:
                                d = radar.devs.get(addr)
                                ads = _ads_of(d) if d else []
                            # What the TAG will probably answer, said on the card without stopping you:
                            # the owner-state gate belongs to its firmware, not to us.
                            c['maybe'] = fmlib.likely_refusal({'advert': ads, 'uuids': []}) or ''
                            p['tagcard'] = c
                    except Exception:                     # the details must still open without it
                        pass
                return self.json(p) if p else self.send(404, b'not found', 'text/plain')
            if path == '/api/spectrum':
                try:
                    with open(os.path.join(rt, 'spectrum.json'), 'rb') as fh:
                        body = fh.read()
                    seq = json.loads(body)['seq']
                except (OSError, ValueError, KeyError, TypeError):
                    return self.send(204, b'', 'application/json')
                since = re.fullmatch(r'since=(\d{1,12})', query)
                if since and int(since.group(1)) == seq:
                    return self.send(204, b'', 'application/json')
                return self.send(200, body, 'application/json')
            if path == '/icon.svg':
                try:
                    with open(os.path.join(share, 'digitalis-radio.svg'), 'rb') as fh:
                        return self.send(200, fh.read(), types['.svg'])
                except OSError:
                    return self.send(404, b'not found', 'text/plain')
            if path in ('/', '/index.html'):
                try:
                    page = open(os.path.join(share, 'index.html'), encoding='utf-8').read()
                except OSError:
                    return self.send(404, b'not found', 'text/plain')
                return self.send(200, page.replace('__DIGI_TOKEN__', token).encode(), types['.html'])
            m = re.fullmatch(r'/tiles/(\d{1,2})/(\d{1,7})/(\d{1,7})\.png', path)
            if m:
                z, x, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
                if not (0 <= z <= 19 and 0 <= x < (1 << z) and 0 <= y < (1 << z)):
                    return self.send(404, b'not found', 'text/plain')
                data = tile_fetch(z, x, y)
                if data:
                    return self.send(200, data, 'image/png', 'max-age=604800')
                return self.send(200, TILE_BLANK, 'image/png', 'max-age=60')
            m = re.fullmatch(r'/leaflet/((?:images/)?[A-Za-z0-9._-]+)', path)
            f = os.path.join(leaflet, m.group(1)) if m and '..' not in path else None
            if not f or not os.path.isfile(f):
                return self.send(404, b'not found', 'text/plain')
            with open(f, 'rb') as fh:
                self.send(200, fh.read(), types.get(os.path.splitext(f)[1], 'application/octet-stream'))

        def do_POST(self):
            if self.headers.get('Host') not in allowed_hosts or \
                    self.headers.get('Origin', allowed_origins[0]) not in allowed_origins or \
                    not secrets.compare_digest(self.headers.get('X-Digi-Token', ''), token):
                return self.send(403, b'forbidden', 'text/plain')
            if self.path != '/api/do':
                return self.send(404, b'not found', 'text/plain')
            try:
                n = int(self.headers.get('Content-Length', '0'))
                if not 0 < n <= 4096:
                    raise ValueError('size')
                a = json.loads(self.rfile.read(n).decode('utf-8'))
                if not isinstance(a, dict):
                    raise ValueError('not an object')
                r = act(a)
                ok, msg, extra = r[0], r[1], (r[2] if len(r) > 2 else None)
            except (ValueError, TypeError, KeyError) as exc:
                ok, msg, extra = False, 'bad request: %s' % exc, None
            except Exception as exc:
                # an action should return (False, msg) for anything it expects; a surprise still answers the
                # browser rather than dropping the connection (which leaves the screen hung on a spinner)
                ok, msg, extra = False, 'that did not work: %s' % str(exc)[:90], None
            if msg:
                note(msg)
            return self.json({'ok': bool(ok), 'msg': msg, 'x': extra})

        def log_message(self, *a):
            pass

    http.server.ThreadingHTTPServer.daemon_threads = True
    http.server.ThreadingHTTPServer(('127.0.0.1', port), Handler).serve_forever()
