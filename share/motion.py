# SPDX-License-Identifier: GPL-3.0-or-later
"""motion.py: movement near the kit, from the wobble of its own Wi-Fi and Bluetooth signals.   (Spectral, 16 Nov 2026)

Listen only. It reads the signal level of the Wi-Fi link that the kernel already keeps (/proc/net/wireless, no root) and
the Bluetooth beacons the AirTag radar's presence listener hears (passive). A person or a pet moving near the kit, or
between it and the router or a Bluetooth device, makes those levels wobble more than they do in a still room, or shifts
them. That is all it can say: something is moving near the kit. No direction, no distance, no count, no name.

Each source learns its own still-room wobble over the first half minute and keeps learning (the quieter third of the
last five minutes), so the score is "how many times busier than this room when still". Optional boost: pings the
router five times a second for steadier Wi-Fi readings (normal traffic on the kit's own network; never on a job-...
customer network). Nothing is written to disk.

Wi-Fi sensing (17 Nov 2026, optional, the radar's Wi-Fi sensing button): with the nexmon_csi firmware the built-in
Wi-Fi leaves its network and measures every frame of the router, 64 to 128 sub-carriers each (digi-csi, csisense.py).
For each report it hands over how much the pattern changed since the last one of its kind and how far the last
second is from the last ten. Each kind is set against its own still-time values, then the whole against the room's.

The kit's own motion (19 Nov 2026, stephenbuildsstuff: "Does the radar differentiate movement in environment and it moving (gps)?"):
carried, every signal changes because every distance does. With a GPS fix (gpsd, read here), a steady speed above a
walking pace means the kit is moving: the verdict pauses ("kit moving", nothing counted as movement around it, and a
movement that began in the seconds before is taken back), and when the GPS shows it still again the room is learnt
afresh (a new place). Without a fix it can only tell afterwards: when, after a movement, nearly every steady signal
settles at a clearly different level than before, the kit itself probably moved; that movement is marked so and the
room is learnt again.

Used by radio_hub.py (the radar screen). For tests: DIGI_MOTION_WIFI points at a stand-in for /proc/net/wireless,
DIGI_GPSD_PORT at a stand-in gpsd.
"""
import collections
import json
import os
import socket
import statistics
import subprocess
import threading
import time

WIFI_FILE = os.environ.get('DIGI_MOTION_WIFI') or '/proc/net/wireless'
IFACE = os.environ.get('DIGI_MOTION_IFACE') or 'wlan0'
SENS = {'high': 0.8, 'normal': 1.2, 'low': 1.8}      # a source's score must pass this (in its own still-time wobble)
LEARN = 30.0                                          # seconds before the first verdict
HOLD = 4.0                                            # seconds "moving" stays on after the last sign of it
SHORT, REF = 3.0, 10.0                                # the window judged, and the level it is compared with
BLE_WIN, BLE_KEEP = 5.0, 180.0
CSI_WIN, CSI_KEEP = 2.0, 300.0                        # Wi-Fi sensing: the window judged, and the still time learnt
GPSD = (os.environ.get('DIGI_GPSD_HOST') or '127.0.0.1', int(os.environ.get('DIGI_GPSD_PORT') or 2947))
KIT_WALK, KIT_WALK_MIN, KIT_FAST = 0.9, 0.6, 2.0     # m/s: moving = 5 fixes averaging a walk, none of the last 3 slow;
KIT_STOP, KIT_STOP_MAX, KIT_LOST = 0.45, 1.0, 20.0     # or 2 fixes, the last clearly fast. Still = 8 averaging a shuffle,
                                                      # none fast. A move is over after this many seconds without a fix
SHIFT_DB, SHIFT_PART, SHIFT_MIN = 4.0, 0.75, 4        # no fix: after a movement, this share of at least this many signals
                                                      # settled this many dB away from before -> the kit itself moved


def read_level(path=WIFI_FILE, iface=IFACE):
    """The Wi-Fi link's signal level in dBm, or None when not connected (monitor mode, no network)."""
    try:
        with open(path) as f:
            for line in f:
                s = line.strip()
                if s.startswith(iface + ':'):
                    v = float(s.split()[3].rstrip('.'))
                    return v if -110 < v < 0 else None
    except (OSError, ValueError, IndexError):
        pass
    return None


def pct(xs, p):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, max(0, int(round(p / 100.0 * (len(xs) - 1)))))]


def gateway(iface=IFACE):
    try:
        out = subprocess.run(['ip', '-4', 'route', 'show', 'default', 'dev', iface], capture_output=True, text=True,
                             timeout=4).stdout.split()
        return out[out.index('via') + 1] if 'via' in out else None
    except (OSError, subprocess.SubprocessError, ValueError, IndexError):
        return None


def job_network():
    """A job-... customer connection is up (the kit's guard, as digi-ssh and digi-mesh use)."""
    try:
        out = subprocess.run(['nmcli', '-t', '-f', 'NAME', 'connection', 'show', '--active'], capture_output=True,
                             text=True, timeout=4).stdout
    except (OSError, subprocess.SubprocessError):
        return False
    return any(l.startswith('job-') for l in out.splitlines())


class Motion:
    def __init__(self, env=None):
        self.env = env
        self.lock = threading.Lock()
        self.on, self.sens, self.boost, self.ping = False, 'normal', False, None
        self.use = {'wifi': True, 'ble': True, 'csi': True}   # the methods in play (Sensing runs only when asked for)
        self.clear()

    def clear(self):
        with self.lock:
            self.wifi = collections.deque(maxlen=3600)        # (t, dBm), 10 a second, 6 minutes
            self.spreads = collections.deque(maxlen=600)      # (t, spread of the last 3 s), 2 a second, 5 minutes
            self.ble = {}                                     # address -> deque of (t, dBm)
            self.ble_sp = {}                                  # address -> deque of (t, its 5-s spread), every 5 s
            self.started = time.time()
            self.state, self.score, self.hold = 'learning', 0.0, 0.0
            self.parts = {'wifi': None, 'ble': None, 'csi': None}
            self.events = collections.deque(maxlen=20)        # [start, end or None, peak, methods: w b c]
            self.trail = collections.deque(maxlen=240)        # (t, score, moving, methods) 2 a second, 2 minutes
            self.hold_m = {'wifi': 0.0, 'ble': 0.0, 'csi': 0.0}   # each method's own "moving" until
            self.by, self.ble_hits = {'wifi': False, 'ble': False, 'csi': False}, []
            self.next_ble = 0.0
            self.csi = collections.deque(maxlen=15000)        # (t, kind, change, shift) from Wi-Fi sensing, 5 minutes
            self.csi_hist = collections.deque(maxlen=600)     # (t, change, shift) of the window, 2 a second, 5 minutes
            self.csi_base, self.next_csi_base = {}, 0.0
            self.gpsq = collections.deque(maxlen=600)         # (t, mode, speed, speed error) from gpsd, 1 to 10+ a second
            self.kit = {'state': 'unknown', 'since': time.time(), 'speed': None, 'gps': False, 'stops': 0, 'stopped': 0.0}
            self.before, self.check_at = None, 0.0            # the signals' levels before the open movement; when to compare

    # -- running
    def start(self):
        if self.on:
            return
        self.clear()
        self.on = True
        threading.Thread(target=self.loop, daemon=True).start()
        threading.Thread(target=self.gps_loop, daemon=True).start()
        if self.boost:
            self.ping_on()

    def gps_loop(self):
        """The kit's GPS from gpsd (its JSON watch: a report a second or more often) while the radar runs; no fix, no gpsd:
        nothing."""
        while self.on:
            try:
                with socket.create_connection(GPSD, timeout=3) as s:
                    s.sendall(b'?WATCH={"enable":true,"json":true};\n')
                    s.settimeout(2)
                    buf = b''
                    while self.on:
                        try:
                            chunk = s.recv(4096)
                        except socket.timeout:
                            continue
                        if not chunk:
                            break
                        buf += chunk
                        while b'\n' in buf:
                            line, buf = buf.split(b'\n', 1)
                            try:
                                j = json.loads(line)
                            except ValueError:
                                continue
                            if isinstance(j, dict) and j.get('class') == 'TPV':
                                self.gps_fix(j.get('mode'), j.get('speed'), j.get('eps'))
                        if len(buf) > 65536:
                            buf = b''
            except OSError:
                pass
            for _ in range(50):                            # try again in 5 s (gpsd started later, the GPS switched on)
                if not self.on:
                    return
                time.sleep(0.1)

    def gps_fix(self, mode, speed, eps=None, t=None):
        """One GPS report: its fix (2 = 2D, 3 = 3D), its speed over ground in m/s and that speed's error, if given."""
        num = lambda v: isinstance(v, (int, float)) and not isinstance(v, bool) and 0 <= v < 500
        if not isinstance(mode, int) or isinstance(mode, bool):
            return
        with self.lock:
            self.gpsq.append((t if isinstance(t, (int, float)) and not isinstance(t, bool) else time.time(), mode,
                              speed if num(speed) else None, eps if num(eps) else None))

    def stop(self):
        self.on = False
        self.ping_off()

    def loop(self):
        nxt = 0.0
        while self.on:
            now = time.time()
            v = read_level()
            if v is not None:
                with self.lock:
                    self.wifi.append((now, v))
            if now >= nxt:
                nxt = now + 0.5
                try:
                    self.judge(now)
                except Exception:                              # a bad sample never stops the radar
                    pass
            time.sleep(0.1)

    def ble_beacon(self, addr, rssi, t=None):
        if not self.on:
            return
        with self.lock:
            dq = self.ble.get(addr)
            if dq is None:
                if len(self.ble) > 400:
                    return
                dq = self.ble[addr] = collections.deque(maxlen=600)
            dq.append((t or time.time(), rssi))

    def csi_report(self, kind, change, shift, t=None):
        """One report of Wi-Fi sensing (digi-csi): its kind, its change from the last of that kind, its shift."""
        if not self.on or not isinstance(kind, str):
            return
        ok = lambda v: v is None or (isinstance(v, (int, float)) and 0 <= v < 100)
        if not ok(change) or not ok(shift):
            return
        with self.lock:
            self.csi.append((t if isinstance(t, (int, float)) else time.time(), kind[:24], change, shift))

    def csi_off(self):
        """Wi-Fi sensing stopped: what it taught about the room goes (the next session learns again)."""
        with self.lock:
            self.csi.clear()
            self.csi_hist.clear()
            self.csi_base, self.next_csi_base = {}, 0.0

    # -- settings
    def relearn(self, now=None):
        """Learn the room's still-time wobble again; the readings and the past movements stay."""
        now = now or time.time()
        with self.lock:
            self.spreads.clear()
            self.ble_sp = {}
            self.csi.clear()
            self.csi_hist.clear()
            self.csi_base, self.next_csi_base = {}, 0.0
            self.started = now
            if self.state == 'moving' and self.events and self.events[-1][1] is None:
                self.events[-1][1] = now
            self.state, self.score, self.hold = 'learning', 0.0, 0.0
            self.before, self.check_at = None, 0.0
            self.hold_m = {'wifi': 0.0, 'ble': 0.0, 'csi': 0.0}

    def set(self, sens=None, boost=None, relearn=False, use=None):
        """Change a setting; returns (done, words for the screen)."""
        if sens in SENS:
            self.sens = sens
        if isinstance(use, dict):                      # Link (the Wi-Fi level) and Bluetooth on or off
            said = []
            for k, name in (('wifi', 'Link'), ('ble', 'Bluetooth')):
                if isinstance(use.get(k), bool):
                    self.use[k] = use[k]
                    if not use[k]:
                        with self.lock:
                            self.hold_m[k] = 0.0
                    said.append('%s %s' % (name, 'on' if use[k] else 'off'))
            return True, '; '.join(said)
        if relearn:
            self.relearn()
        if boost is True:
            if job_network():
                return False, 'no boost on a customer job network'
            self.boost = True
            if self.on:
                return self.ping_on()
            return True, 'boost on'
        if boost is False:
            self.boost = False
            self.ping_off()
            return True, 'boost off'
        return True, ''

    def ping_on(self):
        self.ping_off()
        gw = gateway()
        if not gw:
            self.boost = False
            return False, 'no router on the Wi-Fi link to ping'
        try:
            self.ping = subprocess.Popen(['ping', '-n', '-q', '-i', '0.2', gw], stdin=subprocess.DEVNULL,
                                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=self.env,
                                         start_new_session=True)
        except OSError:
            self.boost = False
            return False, 'ping did not start'
        return True, 'boost on: pinging the router 5 times a second'

    def ping_off(self):
        if self.ping is not None and self.ping.poll() is None:
            self.ping.terminate()
            try:
                self.ping.wait(2)
            except subprocess.TimeoutExpired:
                self.ping.kill()
        self.ping = None

    # -- the kit's own motion
    def kit_judge(self, now):
        """From the GPS: ('moving' | 'still', speed) with a fix in the last 10 s, else (None, None). gpsd may report
        several times a second (a 5 or 10 Hz GPS, or a report for each NMEA sentence of one fix), so the reports are
        taken a second at a time first: the median of each second's. Moving takes 5 such seconds averaging a walking
        pace with none of the last 3 slow (or 2, the last clearly faster); still again takes 8 averaging a shuffle with
        none fast. A fix's stated speed error counts against it (half of it), so a poor fix does not start a move; a
        still GPS's usual jitter (a few tenths, now and then more for a moment) never does."""
        with self.lock:
            g = [x for x in self.gpsq if now - x[0] <= 15 and x[1] >= 2 and x[2] is not None]
            moving = self.kit['state'] == 'moving'
        if not g or now - g[-1][0] > 10:
            return None, None
        secs = []                                          # [first report's time, its second's speeds, their errors]
        for t, _mode, v, e in g:
            if not secs or t - secs[-1][0] >= 0.9:
                secs.append([t, [], []])
            secs[-1][1].append(v)
            if e is not None:
                secs[-1][2].append(e)
        sp = [max(0.0, statistics.median(v) - statistics.median(e) / 2) if e else statistics.median(v) for _t, v, e in secs]
        speed = statistics.median([x[2] for x in g if g[-1][0] - x[0] < 1.0])     # the last second's, to show
        if not moving:
            go = (len(sp) >= 2 and sp[-1] >= KIT_FAST and sp[-2] >= KIT_WALK_MIN) or \
                (len(sp) >= 5 and statistics.mean(sp[-5:]) >= KIT_WALK and min(sp[-3:]) >= KIT_WALK_MIN)
            return ('moving' if go else 'still'), speed
        stop = len(sp) >= 8 and statistics.mean(sp[-8:]) < KIT_STOP and max(sp[-8:]) < KIT_STOP_MAX
        return ('still' if stop else 'moving'), speed

    def levels(self, now, a, b):
        """The median level of each steady signal between a and b seconds ago: {'wifi' or address: dBm}."""
        with self.lock:
            out = {}
            w = [v for t, v in self.wifi if a <= now - t <= b]
            if len(w) >= 20:
                out['wifi'] = statistics.median(w)
            for addr, dq in self.ble.items():
                r = [v for t, v in dq if a <= now - t <= b]
                if len(r) >= 8:
                    out[addr] = statistics.median(r)
        return out

    # -- the verdict
    def judge(self, now):
        with self.lock:
            w = [x for x in self.wifi if now - x[0] <= SHORT + REF]
            for a in [a for a, dq in self.ble.items() if not dq or now - dq[-1][0] > 60]:
                del self.ble[a]                                # gone quiet: no longer a steady device
            ble = {a: [x for x in dq if now - x[0] <= BLE_KEEP] for a, dq in self.ble.items() if len(dq) >= 40}
        thr = SENS[self.sens]
        # Wi-Fi: more wobble than the room's own still-time wobble, or a shift of the level (someone stopped in the way)
        short = [v for t, v in w if now - t <= SHORT]
        ref = [v for t, v in w if SHORT < now - t <= SHORT + REF]
        wifi = None
        if len(short) >= 10:
            sp = statistics.pstdev(short)
            with self.lock:
                self.spreads.append((now, sp))
                spreads = [s for t, s in self.spreads if now - t <= 300]
            if len(spreads) >= 20:
                base = max(0.35, pct(spreads, 33))
                z_wob = sp / base - 1
                shift = abs(statistics.median(short) - statistics.median(ref)) if len(ref) >= 60 else 0.0
                z_shift = shift / (2 * base) - 1 if shift >= 2 else 0.0
                wifi = {'level': short[-1], 'spread': round(sp, 2), 'base': round(base, 2), 'shift': round(shift, 1),
                        'score': round(max(z_wob, z_shift, 0.0) / thr, 2)}
            else:
                wifi = {'level': short[-1], 'spread': round(sp, 2), 'base': None, 'shift': 0.0, 'score': 0.0}
        # Bluetooth: devices heard steadily for 90 s+ that wobble well beyond their own still-time wobble, together
        n_steady = hits = 0
        hit_ids = []
        if now >= self.next_ble:
            self.next_ble = now + BLE_WIN
            for a, pts in ble.items():
                rec = [r for t, r in pts if now - t <= BLE_WIN]
                if len(rec) >= 5:
                    with self.lock:
                        self.ble_sp.setdefault(a, collections.deque(maxlen=36)).append((now, statistics.pstdev(rec)))
            with self.lock:
                for a in [a for a in self.ble_sp if a not in self.ble]:
                    del self.ble_sp[a]
        for a, pts in ble.items():
            if len(pts) < 40 or now - pts[0][0] < 90:
                continue
            rec = [r for t, r in pts if now - t <= BLE_WIN]
            sps = [s for t, s in self.ble_sp.get(a, ()) if now - t <= BLE_KEEP]
            if len(rec) < 5 or len(sps) < 6:
                continue
            n_steady += 1
            base = max(1.0, statistics.median(sps))
            if statistics.pstdev(rec) > base * 1.6 + 1.0:
                hits += 1
                hit_ids.append(a[-5:].replace(':', ''))    # as the radar names its dots
        ble_score = None
        if n_steady >= 2:
            need = max(2.0, 0.25 * n_steady) * thr / SENS['normal']
            ble_score = round(hits / need, 2)
        csi_part = self.judge_csi(now, thr)
        ks, kspeed = self.kit_judge(now)
        relearn = False
        with self.lock:
            k = self.kit
            k['gps'], k['speed'] = ks is not None, kspeed
            if ks == 'moving' and k['state'] != 'moving':
                k['state'], k['since'] = 'moving', now
                if self.events and self.events[-1][0] >= now - 8:
                    self.events.pop()                          # that "movement" was the kit setting off
                elif self.events and self.events[-1][1] is None:
                    self.events[-1][1] = now
                self.before, self.check_at = None, 0.0
            elif k['state'] == 'moving' and (ks == 'still' or (ks is None and now - max(
                    [x[0] for x in self.gpsq if x[1] >= 2] or [k['since']]) > KIT_LOST)):
                k['state'], k['since'], k['stopped'] = 'still' if ks == 'still' else 'unknown', now, now
                k['stops'] += 1
                relearn = True                                 # a new place: learn its stillness
            elif k['state'] != 'moving':
                k['state'] = 'still' if ks is not None else 'unknown'      # no fix now: the GPS cannot say
            kit_moving = k['state'] == 'moving'
            gps_still = ks == 'still'
        if relearn:
            self.relearn(now)
        use = dict(self.use)
        en = {'wifi': use['wifi'] and wifi is not None, 'ble': use['ble'] and ble_score is not None,
              'csi': use['csi'] and csi_part is not None}              # the methods in play that have readings
        ms = {'wifi': wifi['score'] if en['wifi'] else 0.0, 'ble': ble_score if en['ble'] else 0.0,
              'csi': csi_part['score'] if en['csi'] else 0.0}
        score = max(ms.values())
        with self.lock:
            self.parts = {'wifi': wifi, 'ble': {'steady': n_steady, 'hits': hits, 'score': ble_score} if n_steady else None,
                          'csi': csi_part}
            have = any(en.values())
            ready = (en['wifi'] and wifi['base'] is not None) or en['ble'] or (en['csi'] and csi_part['base'] is not None)
            learning = now - self.started < LEARN or (have and not ready) or \
                (en['csi'] and csi_part['base'] is None)                  # Wi-Fi sensing just began: it learns too
            if kit_moving:                                     # carried: every signal changes, so nothing is judged
                self.state, self.score = 'kit moving', score
                self.by, self.ble_hits = {k: False for k in ms}, []
                self.hold_m = {'wifi': 0.0, 'ble': 0.0, 'csi': 0.0}
            elif learning:
                self.state, self.score = 'learning', score
                self.by, self.ble_hits = {k: False for k in ms}, []
            else:
                self.score = score
                for k, v in ms.items():
                    if v >= 1.0:
                        self.hold_m[k] = now + HOLD
                self.by = {k: now < self.hold_m[k] and en[k] for k in ms}
                self.ble_hits = hit_ids if self.by['ble'] else []
                moving = any(self.by.values())
                tags = ''.join(k[0] for k in ('wifi', 'ble', 'csi') if self.by[k])
                if moving and self.state != 'moving':
                    self.events.append([now, None, score, tags, False])
                    self.check_at, self.before = 0.0, ('pending', now)  # the levels before it are read just below
                elif not moving and self.state == 'moving' and self.events and self.events[-1][1] is None:
                    self.events[-1][1] = now
                    if not gps_still and isinstance(self.before, dict):
                        self.check_at = now + 10               # no fix said "still": compare when the levels settle
                if moving and self.events:
                    e = self.events[-1]
                    e[2] = max(e[2], score)
                    e[3] = ''.join(c for c in 'wbc' if c in e[3] or c in tags)
                self.state = 'moving' if moving else 'still' if have else \
                    'no signal' if (use['wifi'] or use['ble'] or csi_part is not None) else 'off'
            self.trail.append((now, round(score, 2), self.state == 'moving',
                               ''.join(k[0] for k in ('wifi', 'ble', 'csi') if self.by[k])))
            pend, check = self.before, self.check_at
        if isinstance(pend, tuple):                            # a movement just began: the levels in the 30 s before it
            got = self.levels(now, 3, 33)
            with self.lock:
                self.before = got
        elif check and now >= check and isinstance(pend, dict):
            self.after_check(now, pend)

    def after_check(self, now, before):
        """No GPS fix: did nearly every steady signal settle at a clearly different level after that movement? Then the
        kit itself probably moved: the movement is marked so and the room is learnt again (a new place)."""
        after = self.levels(now, 0, 8)
        both = [a for a in before if a in after]
        shifted = [a for a in both if abs(after[a] - before[a]) >= SHIFT_DB]
        kit = len(both) >= SHIFT_MIN and len(shifted) >= SHIFT_PART * len(both)
        with self.lock:
            self.check_at, self.before = 0.0, None
            if kit and self.events:
                self.events[-1][4] = True
                self.kit['stopped'] = now
        if kit:
            self.relearn(now)

    def judge_csi(self, now, thr):
        """Wi-Fi sensing: each kind of report against its own still-time change (the quieter third of 5 minutes),
        the median of the last 2 s, then that against the room's still-time median. A shift (someone who stopped in
        a new place) counts at twice its still-time value, as the Wi-Fi level's shift does."""
        with self.lock:
            rec = [x for x in self.csi if now - x[0] <= CSI_WIN]
            if not rec:
                return None
            if now >= self.next_csi_base:
                self.next_csi_base = now + 5
                by = collections.defaultdict(lambda: ([], []))
                for t, k, c, s in self.csi:
                    if now - t <= CSI_KEEP:
                        if c is not None:
                            by[k][0].append(c)
                        if s is not None:
                            by[k][1].append(s)
                self.csi_base = {k: (max(0.002, pct(cs, 33)) if len(cs) >= 30 else None,
                                     max(0.001, pct(ss, 33)) if len(ss) >= 30 else None) for k, (cs, ss) in by.items()}
            base = dict(self.csi_base)
        zc = [c / base[k][0] for t, k, c, s in rec if c is not None and k in base and base[k][0]]
        zs = [s / base[k][1] for t, k, c, s in rec if s is not None and k in base and base[k][1]]
        part = {'rate': round(len(rec) / CSI_WIN, 1), 'change': None, 'shift': None, 'base': None, 'score': 0.0}
        if len(zc) < 4:
            return part
        mc = statistics.median(zc)
        ms = statistics.median(zs) if len(zs) >= 4 else None
        with self.lock:
            self.csi_hist.append((now, mc, ms))
            hist = [h for h in self.csi_hist if now - h[0] <= CSI_KEEP]
        part['change'], part['shift'] = round(mc, 2), None if ms is None else round(ms, 2)
        if len(hist) >= 20:
            bc = max(0.5, pct([h[1] for h in hist], 33))
            hs = [h[2] for h in hist if h[2] is not None]
            bs = max(0.5, pct(hs, 33)) if len(hs) >= 20 else None
            z_change = mc / bc - 1
            z_shift = ms / (2 * bs) - 1 if (ms is not None and bs) else 0.0
            part['base'], part['score'] = round(bc, 2), round(max(z_change, z_shift, 0.0) / thr, 2)
        return part

    def snapshot(self):
        now = time.time()
        with self.lock:
            w = [x for x in self.wifi if now - x[0] <= 60]
            ch = [x for x in self.csi_hist if now - x[0] <= 60]
            trail = [x for x in self.trail if now - x[0] <= 60]
            ev = [list(e) for e in self.events]
            parts = dict(self.parts)
            state, score = self.state, self.score
            use, by, hits = dict(self.use), dict(self.by), list(self.ble_hits)
            kit = {'state': self.kit['state'], 'speed': None if self.kit['speed'] is None else round(self.kit['speed'], 1),
                   'gps': self.kit['gps'], 'secs': round(now - self.kit['since']), 'stops': self.kit['stops'],
                   'stopped': round(now - self.kit['stopped']) if self.kit['stopped'] else None}
        sums, cnt = [0.0] * 120, [0] * 120                     # the Wi-Fi level, 2 points a second, oldest first
        for t, v in w:
            i = int((t - (now - 60)) / 0.5)
            if 0 <= i < 120:
                sums[i] += v
                cnt[i] += 1
        spark = [round(sums[i] / cnt[i], 1) if cnt[i] else None for i in range(120)]
        csums, ccnt = [0.0] * 120, [0] * 120                    # Wi-Fi sensing's change, the same way
        for t, mc, ms in ch:
            i = int((t - (now - 60)) / 0.5)
            if 0 <= i < 120:
                csums[i] += mc
                ccnt[i] += 1
        cspark = [round(csums[i] / ccnt[i], 2) if ccnt[i] else None for i in range(120)]
        return {'on': self.on, 'state': state, 'score': round(score, 2), 'sens': self.sens, 'boost': self.boost,
                'learn': max(0, round(LEARN - (now - self.started))), 'wifi': parts.get('wifi'), 'ble': parts.get('ble'),
                'csi': parts.get('csi'), 'spark': spark, 'cspark': cspark if ch else None,
                'use': use, 'by': by, 'ble_hits': hits, 'kit': kit,
                'moving': [[round(now - t, 1), k] for t, s, m, k in trail if m],
                'events': [[round(a, 1), round(b, 1) if b else None, round(p, 2), k, bool(kk)] for a, b, p, k, kk in ev[-8:]]}
