#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Spectral: the mesh engines behind the radio app's Mesh page, one per mesh, each in its own Python:

  /opt/digitalis/meshcore/venv/bin/python meshd.py meshcore       MeshCore: the uConsole MeshCore client's engine
                                                                  (meshcore_console + openhop-core: the same identity,
                                                                  contacts, channels and history as its window had)
  /opt/digitalis/meshtastic-cli/bin/python3 meshd.py meshtastic   Meshtastic: the one client of meshtasticd's API on
                                                                  127.0.0.1:4403, with a history of its own

The radio app's hub talks to them over a UNIX socket in $XDG_RUNTIME_DIR/digi-radio (mesh-mc.sock, mesh-mt.sock):
one JSON request per connection, one JSON answer. Both run while the radio app runs; only one mesh has the LoRa radio
at a time (sudo digi-mesh meshcore | meshtastic | off decides; the other engine shows its history).

Kit rules (stephenbuildsstuff's), kept here and not only on the page: LoRa transmits only as a MeshCore companion with no location
(it never repeats, sends no position, answers no telemetry) or as Meshtastic with position off; MeshCore stays off
while a customer job network (job-...) is up; what is heard is not passed on (no MQTT uplink, no UDP broadcast).
Nothing here logs message text, keys or passwords.
"""
import base64
import json
import os
import re
import signal
import socket
import socketserver
import sqlite3
import subprocess
import sys
import threading
import time
import uuid
from collections import deque

NAMES = {'mc': 'MeshCore', 'mt': 'Meshtastic'}
MAX_TEXT = {'mc': 133, 'mt': 200}                 # bytes of UTF-8 in one message
HIST = 1000                                       # Meshtastic: messages kept per conversation


def rtdir():
    d = os.path.join(os.environ.get('XDG_RUNTIME_DIR') or '/run/user/%d' % os.getuid(), 'digi-radio')
    os.makedirs(d, mode=0o700, exist_ok=True)
    return d


def statedir():
    d = os.path.join(os.path.expanduser('~'), '.local', 'state', 'digi-mesh')
    os.makedirs(d, mode=0o700, exist_ok=True)
    return d


def ep(dt):
    """A datetime as seconds since 1970 (None stays None)."""
    try:
        return None if dt is None else round(dt.timestamp(), 1)
    except (AttributeError, ValueError, OverflowError, OSError):
        return None


def clip(s, n):
    s = str('' if s is None else s)
    return s if len(s) <= n else s[:n - 1] + '…'


def text_ok(text, mesh):
    t = str(text or '').strip()
    if not t:
        raise ValueError('nothing to send')
    n = len(t.encode('utf-8'))
    if n > MAX_TEXT[mesh]:
        raise ValueError('too long for %s: %d bytes, at most %d' % (NAMES[mesh], n, MAX_TEXT[mesh]))
    return t


def job_network():
    """The name of an active customer job network (job-...), if any."""
    if os.environ.get('DIGI_MESH_JOBNET'):           # tests
        return os.environ['DIGI_MESH_JOBNET']
    try:
        out = subprocess.run(['nmcli', '-t', '-f', 'NAME', 'connection', 'show', '--active'], capture_output=True,
                             text=True, timeout=6).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    return next((l for l in out.splitlines() if l.startswith('job-')), None)


def pidfile_pid(name):
    """Tests: 'pidfile:/path' stands in for a systemd service (its process is alive or not)."""
    try:
        pid = int(open(name[8:]).read().split()[0])
        os.kill(pid, 0)
        return str(pid)
    except PermissionError:                      # alive, but another user's
        return str(pid)
    except (OSError, ValueError, IndexError):
        return None


def service_active(name):
    if not name:
        return True
    if name.startswith('pidfile:'):
        return pidfile_pid(name) is not None
    try:
        return subprocess.run(['systemctl', 'is-active', '--quiet', name], timeout=6).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


class Log:
    """A small log in the runtime folder (gone at power off): what the engine did, never message text or keys."""

    def __init__(self, name):
        self.path = os.path.join(rtdir(), name)
        self.lock = threading.Lock()

    def __call__(self, msg):
        line = '%s %s\n' % (time.strftime('%H:%M:%S'), msg)
        with self.lock:
            try:
                if os.path.exists(self.path) and os.path.getsize(self.path) > 256 * 1024:
                    os.replace(self.path, self.path + '.1')
                with open(self.path, 'a') as fh:
                    fh.write(line)
            except OSError:
                pass


class Server(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    daemon_threads = True


def serve(engine, path):
    try:
        os.unlink(path)
    except OSError:
        pass

    class Handler(socketserver.StreamRequestHandler):
        def handle(self):
            try:
                req = json.loads(self.rfile.readline(65536).decode('utf-8'))
                if not isinstance(req, dict):
                    raise ValueError('not an object')
                out = engine.handle(req)
            except Exception as exc:                     # one bad request must not stop the engine
                out = {'ok': False, 'err': '%s: %s' % (exc.__class__.__name__, str(exc)[:240])}
            try:
                self.wfile.write((json.dumps(out, separators=(',', ':'), default=str) + '\n').encode('utf-8'))
            except OSError:
                pass

    old = os.umask(0o077)
    try:
        srv = Server(path, Handler)
    finally:
        os.umask(old)
    return srv


class Engine:
    """What both meshes share: versions the page watches, new-message notes, background jobs and their results."""
    mesh = None

    def __init__(self):
        self.rt = rtdir()
        self.log = Log('mesh-%s.log' % self.mesh)
        self.ver = {'nodes': 1, 'msgs': 1, 'pk': 1, 'cfg': 1}
        self.notes = deque(maxlen=30)              # new messages heard: the page shows them as toasts on this kit
        self.note_n = 0
        self.results = deque(maxlen=30)            # finished background jobs (connect, telemetry, a login...)
        self.res_n = 0
        self.busy = {}
        self.err = None
        self.quitting = False
        self.glock = threading.Lock()

    def bump(self, *keys):
        for k in keys:
            self.ver[k] += 1

    def note(self, thread, name, text):
        with self.glock:
            self.note_n += 1
            self.notes.append({'n': self.note_n, 't': round(time.time(), 1), 'thread': thread, 'name': clip(name, 40),
                               'text': clip(text, 120)})

    def result(self, what, ok, msg, data=None):
        with self.glock:
            self.res_n += 1
            self.results.append({'n': self.res_n, 't': round(time.time(), 1), 'what': what, 'ok': bool(ok),
                                 'msg': clip(msg, 300), 'data': data})

    def bg(self, what, fn, *args):
        """Run fn in the background (one per 'what'); its outcome lands in results."""
        with self.glock:
            if what in self.busy:
                raise ValueError('already busy with that')
            self.busy[what] = time.time()

        def run():
            try:
                r = fn(*args)
                if isinstance(r, tuple):
                    self.result(what, r[0], r[1], r[2] if len(r) > 2 else None)
                else:
                    self.result(what, True, r if isinstance(r, str) else 'done', r if isinstance(r, (dict, list)) else None)
            except Exception as exc:
                self.result(what, False, '%s' % (str(exc)[:200] or exc.__class__.__name__))
                self.log('%s failed: %s' % (what.split(':')[0], exc.__class__.__name__))
            finally:
                with self.glock:
                    self.busy.pop(what, None)
        threading.Thread(target=run, daemon=True).start()
        return {'ok': True, 'busy': what}

    def handle(self, req):
        op = req.get('op')
        fn = getattr(self, 'op_' + op, None) if isinstance(op, str) and re.fullmatch(r'[a-z_]{1,24}', op) else None
        if fn is None:
            return {'ok': False, 'err': 'unknown op'}
        r = fn(req)
        return r if isinstance(r, dict) and 'ok' in r else {'ok': True, 'x': r}

    def op_brief(self, req):
        """What the status bar needs every few seconds: on the air, unread, the newest note."""
        with self.glock:
            last = self.notes[-1] if self.notes else None
        return {'ok': True, 'mesh': self.mesh, 'on': self.on(), 'connecting': bool(getattr(self, 'connecting', False)),
                'unread': self.unread(), 'note_n': self.note_n, 'note': last, 'err': self.err}

    def common(self):
        with self.glock:
            return {'ver': dict(self.ver), 'notes': list(self.notes), 'note_n': self.note_n, 'results': list(self.results),
                    'res_n': self.res_n, 'busy': sorted(self.busy), 'max': MAX_TEXT[self.mesh], 'err': self.err}


def arg(req, k, kind=str, n=200):
    v = req.get(k)
    if kind is str:
        if not isinstance(v, str) or not v or len(v) > n:
            raise ValueError('%s missing' % k)
        return v
    if kind is bool:
        if not isinstance(v, bool):
            raise ValueError('%s: true or false' % k)
        return v
    if kind is int:
        if isinstance(v, bool) or not isinstance(v, int):
            raise ValueError('%s: a whole number' % k)
        return v
    raise ValueError(k)


# ====================================================================================================== MeshCore
def install_fake_air(spec):
    """Tests only (DIGI_MESH_MC_FAKEAIR=MYPORT:PEER[,PEER]): the radio is a UDP socket on this computer, so two
    engines can talk MeshCore to each other through the real protocol code without a LoRa chip."""
    import asyncio
    import meshcore_console.meshcore.session as sess
    import meshcore_console.platform.conflicts as conflicts
    mine, _, peers = spec.partition(':')
    peers = [int(p) for p in peers.split(',') if p]

    class FakeAirRadio:
        def __init__(self, *a, **k):
            self.sock, self.cb, self.loop = None, None, None

        def begin(self):
            self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            self.sock.bind(('127.0.0.1', int(mine)))
            threading.Thread(target=self.rx, daemon=True).start()
            return True

        def rx(self):
            while self.sock is not None:
                try:
                    data, _ = self.sock.recvfrom(4096)
                except OSError:
                    return
                if self.cb is not None and self.loop is not None:
                    self.loop.call_soon_threadsafe(self.cb, data, -61, 9.5)

        def set_rx_callback(self, cb):
            self.cb = cb
            try:
                self.loop = asyncio.get_running_loop()
            except RuntimeError:
                pass

        async def send(self, data):
            for p in peers:
                self.sock.sendto(bytes(data), ('127.0.0.1', p))
            return {'airtime_ms': 40.0}

        async def wait_for_rx(self):
            await asyncio.sleep(3600)

        def sleep(self):
            pass

        def get_last_rssi(self):
            return -61

        def get_last_snr(self):
            return 9.5

        def check_radio_health(self):
            return True

        def cleanup(self):
            s, self.sock = self.sock, None
            if s is not None:
                s.close()

    orig = sess.import_openhop_core

    def imp():
        parts = orig()
        return (FakeAirRadio,) + tuple(parts[1:])
    sess.import_openhop_core = imp
    sess.create_radio = lambda *a, **k: FakeAirRadio()

    class NoConflicts:
        has_conflicts = False
    conflicts.run_preflight_checks = lambda *a, **k: NoConflicts()


class MeshCore(Engine):
    mesh = 'mc'
    LOCKED = {'share_position': False, 'allow_telemetry': False, 'autoconnect': False}

    def __init__(self):
        super().__init__()
        if os.environ.get('DIGI_MESH_MC_FAKEAIR'):
            install_fake_air(os.environ['DIGI_MESH_MC_FAKEAIR'])
        if os.environ.get('DIGI_MESH_MC_MOCK'):
            from meshcore_console.mock.client import MockMeshcoreClient
            self.c = MockMeshcoreClient()
        else:
            from meshcore_console.meshcore.client import MeshcoreClient
            self.c = MeshcoreClient()
        from meshcore_console.meshcore import settings as mcs
        from meshcore_console.meshcore import channel_db
        self.mcs, self.chdb = mcs, channel_db
        self.onair = os.path.join(self.rt, 'mesh-mc.onair')
        self.clear_onair()
        self.seen = set(m.message_id for m in self.c.list_messages(100000))
        self.sendq = deque()
        self.sendev = threading.Event()
        self.pending = []
        self.admin = {}                            # repeater name -> its console lines (this run only)
        self.telem = {}                            # node name -> {t, data}
        self.peersig = None
        self.connecting = False
        self.keyfile = os.path.join(statedir(), 'meshcore-public-key')
        self.touched = False                       # the radio's GPIO lines and SPI were opened by this process
        self.enforce()
        threading.Thread(target=self.loop, daemon=True).start()
        threading.Thread(target=self.sender, daemon=True).start()
        self.log('engine up: %d messages, %d contacts, %d channels' % (len(self.seen), len(self.c.list_peers()), len(self.c.list_channels())))
        again = os.path.join(self.rt, 'mesh-mc.again')     # it ended for new radio settings: back on the air
        try:
            fresh = time.time() - os.path.getmtime(again) < 90
            os.unlink(again)
        except OSError:
            fresh = False
        if fresh:
            self.bg('connect', self.connect)

    # --- rules and radio ----------------------------------------------------------------------------------------
    def enforce(self):
        s = self.c.get_settings()
        bad = [k for k, v in self.LOCKED.items() if getattr(s, k, v) != v]
        if bad:
            s2 = s.clone()
            for k in bad:
                setattr(s2, k, self.LOCKED[k])
            self.c.update_settings(s2)
            self.log('kit rules: %s set off' % ', '.join(bad))

    def on(self):
        try:
            return bool(self.c.get_status().connected)
        except Exception:
            return False

    def pubkey(self):
        """The kit's MeshCore public key: from the session when it runs, else as remembered (it is public)."""
        k = None
        try:
            k = self.c.get_self_public_key()
        except Exception:
            pass
        if k:
            try:
                if not os.path.exists(self.keyfile) or open(self.keyfile).read().strip() != k:
                    with open(self.keyfile, 'w') as fh:
                        fh.write(k + '\n')
            except OSError:
                pass
            return k
        try:
            return open(self.keyfile).read().strip() or None
        except OSError:
            return None

    def unread(self):
        return sum(int(c.unread_count or 0) for c in self.c.list_channels())

    def clear_onair(self):
        try:
            os.unlink(self.onair)
        except OSError:
            pass

    def sync_onair(self):
        if self.on():
            if not os.path.exists(self.onair):
                with open(self.onair, 'w') as fh:
                    fh.write('%d\n' % os.getpid())
        else:
            self.clear_onair()

    def need_on(self):
        if not self.on():
            raise ValueError('MeshCore is not on the air: switch the mesh radio to MeshCore first')

    def connect(self):
        j = job_network()
        if j:
            raise ValueError('a customer job network is up (%s): MeshCore stays off during jobs' % j)
        if service_active(os.environ.get('DIGI_MESH_MT_SERVICE', 'meshtasticd')) and not os.environ.get('DIGI_MESH_MC_FAKEAIR') \
                and not os.environ.get('DIGI_MESH_MC_MOCK'):
            raise ValueError('Meshtastic has the radio: switch with the mesh switch')
        self.connecting = True
        self.touched = True
        try:
            self.c.connect()
        except Exception as exc:
            rep = getattr(exc, 'report', None)
            msg = str(exc) or exc.__class__.__name__
            if rep is not None:
                msg = 'the radio is busy: ' + '; '.join(str(getattr(x, 'description', x)) for x in getattr(rep, 'conflicts', []))[:200]
            self.err = msg[:200]
            raise ValueError(msg[:200])
        finally:
            self.connecting = False
        self.err = None
        self.sync_onair()
        self.bump('nodes', 'msgs')
        self.log('on the air')
        return 'MeshCore is on the air as a companion'

    def disconnect(self):
        try:
            if self.on():
                self.c.disconnect()
        finally:
            self.clear_onair()
        self.log('off the air')
        return 'MeshCore is off the air'

    def relaunch(self, connect_again):
        """Let go of the radio, and end if this process ever opened it (exit 3: the page server starts it again at once,
        with the history). Only an ended process is sure to have given the LoRa chip's GPIO lines and SPI back:
        meshtasticd aborts without them, and the MeshCore client itself wants a restart for new radio settings."""
        again = os.path.join(self.rt, 'mesh-mc.again')
        try:
            if connect_again:
                with open(again, 'w') as fh:
                    fh.write('%d\n' % time.time())
            self.disconnect()
        finally:
            if self.touched:
                self.log('ending to free the radio%s; started again by the page server' % (' (it comes back on the air)' if connect_again else ''))
                self.clear_onair()
                os._exit(3)
        return 'MeshCore is off the air'

    def drop(self):
        """SIGUSR1 (digi-mesh, the job-network guard): let go of the radio now."""
        threading.Thread(target=self.relaunch, args=(False,), daemon=True).start()

    def close(self):
        self.quitting = True
        try:
            self.disconnect()
        except Exception:
            pass

    # --- the loop: events, new messages, contacts ---------------------------------------------------------------
    def loop(self):
        while not self.quitting:
            try:
                for e in self.c.poll_events(200) or []:
                    self.on_event(e)
                self.scan()
                self.sync_onair()
            except Exception as exc:
                self.log('loop: %s' % exc.__class__.__name__)
            time.sleep(0.3)

    def on_event(self, e):
        t, d = str(e.get('type')), e.get('data') or {}
        if t in ('packet', 'raw_packet'):
            self.bump('pk')
        elif t == 'radio_error':
            self.err = clip(d.get('message'), 200)
        elif t in ('session_disconnected', 'session_connected'):
            self.bump('nodes')
        elif t == 'repeater_command_response':
            self.admin.setdefault(d.get('peer_name') or '?', deque(maxlen=80)).append(
                {'t': round(time.time(), 1), 'cmd': clip(d.get('command'), 120), 'ok': bool(d.get('success')),
                 'reply': clip(d.get('response_text'), 1200)})
        elif t in ('mesh.network.node_discovered', 'mesh.contact.new', 'advert_received', 'contact_received', 'peer_seen'):
            self.bump('nodes')

    def scan(self):
        for m in self.c.list_messages(300):
            if m.message_id in self.seen:
                continue
            self.seen.add(m.message_id)
            self.bump('msgs')
            if not m.is_outgoing:
                self.note('mc:' + m.channel_id, m.sender_id, m.body)
        sig = tuple((p.peer_id, ep(p.last_advert_time), p.is_favorite, p.snr, tuple(p.last_path or ()), p.latitude)
                    for p in self.c.list_peers())
        if sig != self.peersig:
            self.peersig = sig
            self.bump('nodes')

    # --- what the page reads ------------------------------------------------------------------------------------
    def thread_of(self, req):
        th = arg(req, 'thread')
        if not th.startswith('mc:'):
            raise ValueError('not a MeshCore conversation')
        return th[3:]

    def peer(self, req):
        nid = arg(req, 'node')
        name = nid[3:] if nid.startswith('mc:') else nid
        p = next((x for x in self.c.list_peers() if x.peer_id == name), None)
        if p is None:
            raise ValueError('no such contact')
        return p

    def op_state(self, req):
        s = self.c.get_settings()
        msgs = self.c.list_messages(5000)
        last = {}
        for m in msgs:
            last[m.channel_id] = m
        threads = []
        for ch in self.c.list_channels():
            lm, dm = last.get(ch.channel_id), ch.kind == 'dm'
            threads.append({'id': 'mc:' + ch.channel_id, 'mesh': 'mc', 'kind': 'dm' if dm else 'channel',
                            'name': ch.display_name, 'unread': int(ch.unread_count or 0), 'last': ep(lm.created_at) if lm else None,
                            'prev': clip((lm.sender_id + ': ' if lm and not lm.is_outgoing and not dm else '') + (lm.body if lm else ''), 70),
                            'private': (not dm) and self.c.is_private_channel(ch.channel_id),
                            'scope': None if dm else self.c.get_channel_region_scope(ch.channel_id),
                            'peer': ch.peer_name if dm else None, 'fixed': ch.channel_id == 'public'})
        out = {'ok': True, 'mesh': 'mc', 'on': self.on(), 'connecting': self.connecting, 'name': s.node_name,
               'key': self.pubkey(), 'threads': threads, 'unread': sum(t['unread'] for t in threads),
               'nodes': len(self.c.list_peers()), 'logged_in': self.c.list_logged_in_repeaters(),
               'radio': {'preset': s.radio_preset, 'freq': s.frequency, 'bw': s.bandwidth, 'sf': s.spreading_factor,
                         'cr': s.coding_rate, 'tx': s.tx_power}, 'packets': self.c.get_stored_packet_count()}
        out.update(self.common())
        return out

    def node_dict(self, p):
        lat, lon = p.latitude, p.longitude
        if lat is None or lon is None or (abs(lat) < 1e-6 and abs(lon) < 1e-6):
            lat = lon = None
        tl = self.telem.get(p.peer_id)
        return {'id': 'mc:' + p.peer_id, 'mesh': 'mc', 'name': p.display_name, 'kind': 'repeater' if p.is_repeater else 'companion',
                'key': p.public_key, 'last': ep(p.last_advert_time), 'path': list(p.last_path or []),
                'hops': len(p.last_path) if p.last_path is not None else None, 'snr': p.snr, 'rssi': p.rssi,
                'sq': p.signal_quality, 'lat': lat, 'lon': lon, 'pos_t': ep(p.location_updated), 'fav': bool(p.is_favorite),
                'telem': tl, 'admin': (p.is_repeater and self.c.get_repeater_login_state(p.display_name) is not None) or None}

    def op_nodes(self, req):
        return {'ok': True, 'nodes': [self.node_dict(p) for p in self.c.list_peers()], 'ver': self.ver['nodes']}

    def op_msgs(self, req):
        ch = self.thread_of(req)
        limit = max(1, min(500, int(req.get('limit') or 150)))
        out = []
        for m in self.c.list_messages_for_channel(ch, limit):
            out.append({'id': m.message_id, 'thread': 'mc:' + ch, 'from': m.sender_id, 'name': m.sender_id, 'text': m.body,
                        't': ep(m.created_at), 'out': bool(m.is_outgoing),
                        'status': ('delivered' if m.delivered else 'failed' if m.delivered is False else 'sent') if m.is_outgoing else None,
                        'hops': m.path_len, 'path': list(m.path_hops or []), 'snr': m.snr, 'rssi': m.rssi})
        for p in list(self.pending):
            if p['thread'] == 'mc:' + ch:
                out.append(dict(p))
        return {'ok': True, 'msgs': out, 'ver': self.ver['msgs']}

    def op_read(self, req):
        self.c.mark_channel_read(self.thread_of(req))
        self.bump('msgs')
        return {'ok': True}

    def op_packets(self, req):
        from datetime import datetime
        limit = max(1, min(400, int(req.get('limit') or 150)))
        out = []
        for e in self.c.list_stored_packets(limit) or []:
            d = e.get('data') if isinstance(e.get('data'), dict) else e
            try:
                t = round(datetime.fromisoformat(str(e.get('received_at'))).timestamp(), 1)
            except ValueError:
                t = None
            hops = d.get('path_hops')
            pl = d.get('path_len')
            out.append({'t': t, 'type': d.get('payload_type_name') or d.get('payload_type'), 'route': d.get('route_type_name') or d.get('route_type'),
                        'hops': len(hops) if isinstance(hops, list) else (int(pl) & 0x3F if isinstance(pl, int) and pl != 0xFF else None),
                        'path': hops if isinstance(hops, list) else None, 'snr': d.get('snr'), 'rssi': d.get('rssi'),
                        'from': d.get('sender_name') or d.get('src_hash'), 'to': d.get('dest_hash'), 'hash': str(d.get('packet_hash') or '')[:16],
                        'info': {k: v for k, v in list(d.items())[:30] if k not in ('raw', 'raw_hex', 'payload', 'payload_hex', 'body', 'text', 'message',
                                                                                     'decrypted', 'plaintext') and not isinstance(v, (dict, list))}})
        return {'ok': True, 'packets': out, 'ver': self.ver['pk']}

    def op_admin(self, req):
        p = self.peer(req)
        st = self.c.get_repeater_login_state(p.display_name)
        return {'ok': True, 'node': 'mc:' + p.peer_id, 'saved': bool(self.c.get_saved_repeater_password(p.display_name)),
                'login': None if st is None else {'admin': st.is_admin, 'guest': st.is_guest, 'acl': st.acl_permissions,
                                                   'fw': st.firmware_ver_level, 'since': ep(st.logged_in_at)},
                'log': list(self.admin.get(p.display_name, []))}

    # --- sending ------------------------------------------------------------------------------------------------
    def op_send(self, req):
        ch = self.thread_of(req)
        text = text_ok(req.get('text'), 'mc')
        self.need_on()
        p = {'id': 'p' + uuid.uuid4().hex[:10], 'thread': 'mc:' + ch, 'from': 'me', 'name': 'me', 'text': text,
             't': round(time.time(), 1), 'out': True, 'status': 'sending', 'hops': None, 'path': [], 'snr': None, 'rssi': None}
        self.pending.append(p)
        self.sendq.append((ch, text, p))
        self.sendev.set()
        self.bump('msgs')
        return {'ok': True, 'id': p['id']}

    def sender(self):
        """Messages go one at a time (a direct message waits for its ACK, retrying like the MeshCore apps)."""
        while not self.quitting:
            self.sendev.wait(1.0)
            self.sendev.clear()
            while self.sendq:
                ch, text, p = self.sendq.popleft()
                try:
                    if not self.on():
                        raise ValueError('MeshCore went off the air')
                    m = self.c.send_message(ch, text)
                    self.seen.add(m.message_id)
                    if m.delivered is False:
                        self.result('send', False, 'no acknowledgement from %s' % (ch[3:] if ch.startswith('dm:') else ch))
                except Exception as exc:
                    self.result('send', False, 'not sent: %s' % (str(exc)[:160] or exc.__class__.__name__))
                    self.log('send failed: %s' % exc.__class__.__name__)
                finally:
                    try:
                        self.pending.remove(p)
                    except ValueError:
                        pass
                    self.bump('msgs')

    def op_dm(self, req):
        p = self.peer(req)
        ch = self.c.ensure_dm_channel(p.display_name)
        self.bump('msgs')
        return {'ok': True, 'thread': 'mc:' + ch.channel_id}

    # --- radio --------------------------------------------------------------------------------------------------
    def op_connect(self, req):
        if self.on():
            return {'ok': True, 'msg': 'already on the air'}
        return self.bg('connect', self.connect)

    def op_disconnect(self, req):
        return self.bg('disconnect', self.relaunch, False)

    def op_advert(self, req):
        route = 'direct' if req.get('route') == 'direct' else 'flood'
        self.need_on()

        def go():
            r = self.c.send_advert(route_type=route)
            return (bool(r.get('success')), ('advert sent (%s)' % ('this area only' if route == 'direct' else 'through repeaters'))
                    if r.get('success') else 'the advert did not go out')
        return self.bg('advert', go)

    def op_discover(self, req):
        self.need_on()

        def go():
            found = self.c.discover_nodes() or []
            self.bump('nodes')
            return '%d repeater%s answered' % (len(found), '' if len(found) == 1 else 's')
        return self.bg('discover', go)

    # --- channels -----------------------------------------------------------------------------------------------
    def op_chan_add(self, req):
        raw = arg(req, 'name', n=40).strip().lstrip('#').strip()
        if not raw or not re.fullmatch(r'[\w.-]{1,31}', raw):
            raise ValueError('a channel name: letters, digits, - . _ (up to 31)')
        self.chdb.check_channel_name(raw)
        cid = raw.lower()
        secret = req.get('secret')
        if secret:
            self.c.import_channel(cid, '#' + cid, str(secret))
        else:
            self.c.ensure_channel(cid, '#' + cid)
        self.bump('msgs')
        return {'ok': True, 'thread': 'mc:' + cid, 'msg': ('private channel #%s added' if secret else 'channel #%s added') % cid}

    def op_chan_remove(self, req):
        ch = self.thread_of(req)
        if not self.c.remove_channel(ch):
            raise ValueError('the Public channel stays')
        self.bump('msgs')
        return {'ok': True, 'msg': 'removed'}

    def op_chan_scope(self, req):
        ch = self.thread_of(req)
        scope = req.get('scope')
        if scope is not None and (not isinstance(scope, str) or len(scope) > 64):
            raise ValueError('a region name')
        self.c.set_channel_region_scope(ch, scope or None)
        self.bump('msgs')
        return {'ok': True}

    # --- contacts -----------------------------------------------------------------------------------------------
    def op_fav(self, req):
        p = self.peer(req)
        self.c.set_favorite(p.peer_id, arg(req, 'on', bool))
        self.bump('nodes')
        return {'ok': True}

    def op_telem(self, req):
        p = self.peer(req)
        self.need_on()

        def go():
            r = self.c.request_telemetry(p.display_name)
            data = r if isinstance(r, dict) else {'value': r}
            self.telem[p.peer_id] = {'t': round(time.time(), 1), 'data': {k: v for k, v in data.items() if k != 'raw'}}
            self.bump('nodes')
            ok = bool(data) and data.get('success', True) is not False
            return ok, ('telemetry from %s' % p.display_name) if ok else 'no telemetry from %s' % p.display_name, self.telem[p.peer_id]
        return self.bg('telem:' + p.peer_id, go)

    # --- repeaters and room servers: log in, commands, log out ----------------------------------------------------
    def op_login(self, req):
        p = self.peer(req)
        self.need_on()
        how = req.get('how')
        if how not in ('password', 'saved', 'guest'):
            raise ValueError('how: password, saved or guest')
        pw = ''
        if how == 'password':
            pw = req.get('password')
            if not isinstance(pw, str) or not pw or len(pw) > 64:
                raise ValueError('a password')
        elif how == 'saved':
            pw = self.c.get_saved_repeater_password(p.display_name)
            if not pw:
                raise ValueError('no saved password for %s' % p.display_name)
        save = how == 'password' and bool(req.get('save'))

        def go():
            r = self.c.login_to_repeater(p.display_name, pw, save_password=save)
            ok = bool(r.get('success'))
            self.bump('nodes')
            return ok, ('logged in to %s%s' % (p.display_name, ' as admin' if r.get('is_admin') else ' as a guest' if not pw else '')) if ok \
                else 'login to %s refused or not answered' % p.display_name
        return self.bg('login:' + p.peer_id, go)

    def op_logout(self, req):
        p = self.peer(req)
        self.c.logout_from_repeater(p.display_name)
        self.bump('nodes')
        return {'ok': True, 'msg': 'logged out of %s' % p.display_name}

    def op_cmd(self, req):
        p = self.peer(req)
        cmd = arg(req, 'command', n=160).strip()
        self.need_on()
        if self.c.get_repeater_login_state(p.display_name) is None:
            raise ValueError('log in to %s first' % p.display_name)

        def go():
            r = self.c.send_repeater_command(p.display_name, cmd)
            return bool(r.get('success')), clip(r.get('response_text') or ('no answer' if not r.get('success') else 'ok'), 300)
        return self.bg('cmd:' + p.peer_id, go)

    def op_forget_pw(self, req):
        p = self.peer(req)
        self.c.delete_saved_repeater_password(p.display_name)
        return {'ok': True, 'msg': 'saved password forgotten'}

    # --- settings -----------------------------------------------------------------------------------------------
    BW = [7800, 10400, 15600, 20800, 31250, 41700, 62500, 125000, 250000, 500000]

    def op_settings(self, req):
        s = self.c.get_settings()
        rows = [
            {'key': 'node_name', 'label': 'Name on the mesh', 'type': 'text', 'value': s.node_name, 'max': 31},
            {'key': 'radio_preset', 'label': 'Radio preset', 'type': 'enum', 'value': s.radio_preset,
             'choices': list(self.mcs.RADIO_PRESETS) + ['custom']},
            {'key': 'frequency', 'label': 'Frequency', 'type': 'mhz', 'value': s.frequency},
            {'key': 'bandwidth', 'label': 'Bandwidth', 'type': 'enum', 'value': s.bandwidth, 'choices': self.BW, 'unit': 'Hz'},
            {'key': 'spreading_factor', 'label': 'Spreading factor', 'type': 'enum', 'value': s.spreading_factor, 'choices': list(range(5, 13))},
            {'key': 'coding_rate', 'label': 'Coding rate (4/x)', 'type': 'enum', 'value': s.coding_rate, 'choices': [5, 6, 7, 8]},
            {'key': 'tx_power', 'label': 'Transmit power (dBm)', 'type': 'enum', 'value': s.tx_power, 'choices': list(range(2, 23))},
            {'key': 'preamble_length', 'label': 'Preamble (symbols)', 'type': 'enum', 'value': s.preamble_length, 'choices': [8, 12, 16, 20, 24, 32]},
            {'key': 'path_hash_mode', 'label': 'Path hash size', 'type': 'enum', 'value': s.path_hash_mode, 'choices': [0, 1, 2],
             'names': ['1 byte (standard)', '2 bytes', '3 bytes']},
            {'key': 'flood_region', 'label': 'Flood region scope', 'type': 'text', 'value': s.flood_region, 'max': 64, 'empty': 'none'},
            {'key': 'telemetry_favorites_only', 'label': 'Telemetry for favourites only', 'type': 'bool', 'value': s.telemetry_favorites_only,
             'locked': True, 'note': 'telemetry answers are off (kit rule)'},
            {'key': 'share_position', 'label': 'Share position in adverts', 'type': 'bool', 'value': False, 'locked': True,
             'note': 'off: kit rule (adverts carry no location)'},
            {'key': 'allow_telemetry', 'label': 'Answer telemetry requests', 'type': 'bool', 'value': False, 'locked': True,
             'note': 'off: kit rule'},
            {'key': 'log_level', 'label': 'Engine log detail', 'type': 'enum', 'value': s.log_level, 'choices': ['DEBUG', 'INFO', 'WARNING', 'ERROR']},
            {'key': 'hardware', 'label': 'LoRa board', 'type': 'info', 'value': '%s · SPI%d CS%d · power GPIO %s' % (s.hardware_preset, s.bus_id, s.cs_id, s.en_pins or '-')},
        ]
        return {'ok': True, 'mesh': 'mc', 'rows': rows, 'on': self.on(), 'key': self.pubkey()}

    RADIO_KEYS = ('frequency', 'bandwidth', 'spreading_factor', 'coding_rate', 'tx_power', 'preamble_length', 'radio_preset', 'path_hash_mode')

    def op_set(self, req):
        k = arg(req, 'key', n=40)
        v = req.get('value')
        s = self.c.get_settings().clone()
        if k in self.LOCKED or k == 'telemetry_favorites_only':
            raise ValueError('kept off by the kit rules')
        if k == 'node_name':
            v = str(v or '').strip()
            if not 1 <= len(v.encode('utf-8')) <= 31 or any(c in v for c in '\n\r\t'):
                raise ValueError('a name of 1 to 31 bytes')
            s.node_name = v
        elif k == 'radio_preset':
            if v == 'custom':
                s.radio_preset = 'custom'
            elif v in self.mcs.RADIO_PRESETS:
                s = self.mcs.apply_preset(s, v)
            else:
                raise ValueError('unknown preset')
        elif k == 'frequency':
            hz = int(round(float(v)))
            if not 902_000_000 <= hz <= 928_000_000 and not 863_000_000 <= hz <= 870_000_000 and not 433_050_000 <= hz <= 434_790_000:
                raise ValueError('outside the LoRa bands (US 902-928, EU 863-870, 433 MHz)')
            s.frequency, s.radio_preset = hz, 'custom'
        elif k in ('bandwidth', 'spreading_factor', 'coding_rate', 'tx_power', 'preamble_length', 'path_hash_mode'):
            row = next(r for r in self.op_settings({})['rows'] if r['key'] == k)
            if isinstance(v, bool) or v not in row['choices']:
                raise ValueError('not one of the choices')
            setattr(s, k, v)
            if k != 'path_hash_mode':
                s.radio_preset = 'custom'
        elif k == 'flood_region':
            v = str(v or '').strip()
            if len(v) > 64:
                raise ValueError('at most 64 characters')
            s.flood_region = v
        elif k == 'log_level':
            if v not in ('DEBUG', 'INFO', 'WARNING', 'ERROR'):
                raise ValueError('not a log level')
            s.log_level = v
        else:
            raise ValueError('not a setting here')
        was_on = self.on()
        self.c.update_settings(s)
        self.enforce()
        self.bump('cfg')
        self.log('setting changed: %s' % k)
        if was_on and k in self.RADIO_KEYS + ('node_name',):
            self.bg('connect', self.relaunch, True)    # the radio takes new settings at its next start
            return {'ok': True, 'msg': 'saved; the radio restarts with it'}
        return {'ok': True, 'msg': 'saved'}

    def op_qrtext(self, req):
        """Any short text as a QR code (SVG): the Meshtastic engine's Python has no QR library, this one has."""
        import io
        import segno
        text = arg(req, 'text', n=800)
        buf = io.BytesIO()
        segno.make(text, error='L').save(buf, kind='svg', scale=3, border=2, dark='#e8fff4', light='#0d1914')
        return {'ok': True, 'svg': buf.getvalue().decode('utf-8'), 'text': text}

    def op_qr(self, req):
        """The kit's contact card as a QR code (SVG): meshcore://contact?name=...&key=... (shown on this kit only)."""
        from urllib.parse import quote, urlencode
        import segno
        import io
        key = self.pubkey()
        if not key:
            raise ValueError('the kit\'s MeshCore key is known after its first time on the air')
        data = 'meshcore://contact?' + urlencode({'name': self.c.get_settings().node_name, 'key': key}, quote_via=quote)
        buf = io.BytesIO()
        segno.make(data, error='L').save(buf, kind='svg', scale=4, border=2, dark='#e8fff4', light='#0d1914')
        return {'ok': True, 'svg': buf.getvalue().decode('utf-8'), 'text': data}


# ==================================================================================================== Meshtastic
CFG_LABELS = {
    'device.role': 'Role', 'device.rebroadcast_mode': 'Rebroadcast', 'device.node_info_broadcast_secs': 'Node info every (s)',
    'device.tzdef': 'Time zone (POSIX)', 'device.led_heartbeat_disabled': 'LED heartbeat off',
    'lora.region': 'Region', 'lora.modem_preset': 'Modem preset', 'lora.use_preset': 'Use the preset', 'lora.hop_limit': 'Hop limit',
    'lora.tx_enabled': 'Transmit', 'lora.tx_power': 'Transmit power (dBm, 0 = region max)', 'lora.channel_num': 'Frequency slot (0 = by name)',
    'lora.override_frequency': 'Override frequency (MHz)', 'lora.bandwidth': 'Bandwidth (kHz, custom)', 'lora.spread_factor': 'Spreading factor (custom)',
    'lora.coding_rate': 'Coding rate (custom)', 'lora.sx126x_rx_boosted_gain': 'Boosted receive gain', 'lora.override_duty_cycle': 'Ignore the duty cycle',
    'lora.ignore_mqtt': 'Ignore packets that came via MQTT', 'lora.config_ok_to_mqtt': 'OK for others to send my messages to MQTT',
    'position.gps_mode': 'GPS', 'position.fixed_position': 'Fixed position', 'position.position_broadcast_secs': 'Position every (s)',
    'position.position_broadcast_smart_enabled': 'Smart position', 'mqtt.enabled': 'MQTT', 'mqtt.proxy_to_client_enabled': 'MQTT through this client',
    'mqtt.map_reporting_enabled': 'Report to the map', 'network.enabled_protocols': 'Mesh over UDP (LAN)',
    'security.serial_enabled': 'Serial console', 'security.debug_log_api_enabled': 'Debug log over the API', 'security.is_managed': 'Managed (admin only)',
    'security.admin_channel_enabled': 'Legacy admin channel', 'telemetry.device_update_interval': 'Device metrics every (s)',
    'neighbor_info.enabled': 'Neighbour info', 'store_forward.enabled': 'Store and forward', 'range_test.enabled': 'Range test',
}
CFG_SECTIONS = ('device', 'lora', 'position', 'power', 'network', 'display', 'bluetooth', 'security')
MOD_SECTIONS = ('mqtt', 'serial', 'external_notification', 'store_forward', 'range_test', 'telemetry', 'canned_message', 'audio',
                'remote_hardware', 'neighbor_info', 'ambient_lighting', 'detection_sensor', 'paxcounter')
MT_LOCKED = {'position.gps_mode': ('DISABLED', 'NOT_PRESENT'), 'position.fixed_position': (False,), 'position.gps_enabled': (False,),
             'mqtt.enabled': (False,), 'mqtt.proxy_to_client_enabled': (False,), 'mqtt.map_reporting_enabled': (False,),
             'network.enabled_protocols': (0,)}
MT_LOCK_NOTE = {'position': 'off: kit rule (no position)', 'mqtt': 'off: kit rule (what is heard is not passed on)',
                'network': 'off: kit rule (what is heard is not passed on)'}
BAD_ROLES = ('TRACKER', 'TAK_TRACKER', 'LOST_AND_FOUND')        # they exist to send a position


def repeated(f):
    """A repeated protobuf field (protobuf 7 has is_repeated; older ones only label)."""
    r = getattr(f, 'is_repeated', None)
    return bool(r) if r is not None else f.label == f.LABEL_REPEATED


def human(name):
    return name.replace('_', ' ').capitalize()


class Meshtastic(Engine):
    mesh = 'mt'

    def __init__(self):
        super().__init__()
        from pubsub import pub
        from meshtastic.protobuf import (admin_pb2, channel_pb2, config_pb2, mesh_pb2, module_config_pb2, portnums_pb2,
                                         telemetry_pb2)
        self.pub = pub
        self.pb = {'admin': admin_pb2, 'channel': channel_pb2, 'config': config_pb2, 'mesh': mesh_pb2,
                   'module': module_config_pb2, 'port': portnums_pb2, 'telemetry': telemetry_pb2}
        self.port = int(os.environ.get('DIGI_MESH_MT_PORT') or 4403)
        self.service = os.environ.get('DIGI_MESH_MT_SERVICE', 'meshtasticd')
        self.iface = None
        self.pid_at = None
        self.expect_restart = 0.0                  # a setting we wrote restarts meshtasticd: reconnect at once
        self.connecting = False
        self.lost = deque(maxlen=6)                # when the API connection was lost (another client takes it over)
        self.next_try = 0.0
        self.packets = deque(maxlen=400)
        self.sendq = deque()
        self.sendev = threading.Event()
        self.last_text = 0.0                       # meshtasticd takes one text from its client every 2 seconds
        self.last_trace = 0.0                      # and one traceroute every 30
        self.extra = {}                            # node id -> {trace, telem, pos} answers to our requests
        self.dblock = threading.RLock()
        self.db = sqlite3.connect(os.path.join(statedir(), 'meshtastic.db'), check_same_thread=False)
        with self.dblock:
            self.db.executescript('''
                CREATE TABLE IF NOT EXISTS msgs (id INTEGER PRIMARY KEY AUTOINCREMENT, pkt INTEGER, thread TEXT, frm TEXT,
                    name TEXT, text TEXT, t REAL, out INTEGER, status TEXT, hops INTEGER, snr REAL, rssi INTEGER, reply INTEGER,
                    emoji INTEGER);
                CREATE INDEX IF NOT EXISTS msgs_thread ON msgs(thread, id);
                CREATE INDEX IF NOT EXISTS msgs_pkt ON msgs(pkt);
                CREATE TABLE IF NOT EXISTS threads (id TEXT PRIMARY KEY, name TEXT, unread INTEGER DEFAULT 0, last REAL);
                CREATE TABLE IF NOT EXISTS kv (k TEXT PRIMARY KEY, v TEXT);''')
            self.db.commit()
        self.cache = json.loads(self.kv('cache') or '{}')    # nodes, channels and our own node as last seen (for when off)
        self.simbridge = None
        if os.environ.get('DIGI_MESH_MT_SIMBRIDGE'):
            self.sim_setup(os.environ['DIGI_MESH_MT_SIMBRIDGE'])
        pub.subscribe(self.on_receive, 'meshtastic.receive')
        pub.subscribe(self.on_lost, 'meshtastic.connection.lost')
        pub.subscribe(self.on_node, 'meshtastic.node.updated')
        threading.Thread(target=self.loop, daemon=True).start()
        threading.Thread(target=self.sender, daemon=True).start()
        self.log('engine up: %d messages kept' % self.q1('SELECT COUNT(*) FROM msgs'))

    # --- the history --------------------------------------------------------------------------------------------
    def kv(self, k, v=None):
        with self.dblock:
            if v is None:
                r = self.db.execute('SELECT v FROM kv WHERE k=?', (k,)).fetchone()
                return r[0] if r else None
            self.db.execute('INSERT OR REPLACE INTO kv (k, v) VALUES (?, ?)', (k, v))
            self.db.commit()

    def q1(self, sql, args=()):
        with self.dblock:
            r = self.db.execute(sql, args).fetchone()
            return r[0] if r else None

    def store(self, m, unread):
        with self.dblock:
            cur = self.db.execute('INSERT INTO msgs (pkt, thread, frm, name, text, t, out, status, hops, snr, rssi, reply, emoji) '
                                  'VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)',
                                  (m.get('pkt'), m['thread'], m.get('frm'), m.get('name'), m['text'], m['t'], int(bool(m.get('out'))),
                                   m.get('status'), m.get('hops'), m.get('snr'), m.get('rssi'), m.get('reply'), m.get('emoji')))
            self.db.execute('INSERT INTO threads (id, name, unread, last) VALUES (?, ?, ?, ?) ON CONFLICT(id) DO UPDATE SET '
                            'unread = unread + excluded.unread, last = excluded.last, name = COALESCE(excluded.name, name)',
                            (m['thread'], m.get('tname'), 1 if unread else 0, m['t']))
            n = self.db.execute('SELECT COUNT(*) FROM msgs WHERE thread=?', (m['thread'],)).fetchone()[0]
            if n > HIST:
                self.db.execute('DELETE FROM msgs WHERE id IN (SELECT id FROM msgs WHERE thread=? ORDER BY id LIMIT ?)', (m['thread'], n - HIST))
            self.db.commit()
            return cur.lastrowid

    # --- the API connection -------------------------------------------------------------------------------------
    def on(self):
        return self.iface is not None and not self.connecting

    def loop(self):
        n = 0
        while not self.quitting:
            try:
                if self.iface is None and not self.connecting and time.time() >= self.next_try and service_active(self.service):
                    self.connect()
                i = self.iface
                if i is not None and not self.alive(i):           # the reader stopped
                    self.on_lost(interface=i)
                n += 1
                if self.iface is not None and n % 10 == 0:
                    self.save_cache()
            except Exception as exc:
                self.err = clip('%s: %s' % (exc.__class__.__name__, exc), 200)
                self.log('loop: %s' % exc.__class__.__name__)
            time.sleep(1.0)

    def connect(self):
        from meshtastic.tcp_interface import TCPInterface
        self.connecting = True
        try:
            iface = TCPInterface(hostname='127.0.0.1', portNumber=self.port, connectNow=True)
        except Exception as exc:
            self.connecting = False
            self.next_try = time.time() + 5
            self.err = 'meshtasticd did not answer on its API (%s)' % exc.__class__.__name__
            return
        iface._reconnect = lambda: self.lib_reconnect(iface)   # we decide when to reconnect (not the library)
        self.iface = iface
        self.pid_at = self.svc_pid()
        self.expect_restart = 0.0                  # the restart we waited for (if any) is over
        self.connecting = False
        self.err = None
        self.enforce()
        self.save_cache()
        self.bump('nodes', 'msgs', 'cfg')
        self.log('connected to meshtasticd')

    @staticmethod
    def alive(i):
        ev = getattr(i, 'isConnected', None)
        if ev is not None and hasattr(ev, 'is_set') and not ev.is_set():
            return False
        th = getattr(i, '_rxThread', None)
        return th is None or th.is_alive()

    def svc_pid(self):
        if not self.service:
            return None
        if self.service.startswith('pidfile:'):
            return pidfile_pid(self.service)
        try:
            return subprocess.run(['systemctl', 'show', '-p', 'MainPID', '--value', self.service], capture_output=True, text=True,
                                  timeout=5).stdout.strip()
        except (OSError, subprocess.SubprocessError):
            return None

    def lib_reconnect(self, iface):
        """The library would reconnect at once and take the API back from whoever has it now: end this connection
        instead; on_lost decides when to come back."""
        iface._wantExit = True
        sk = getattr(iface, 'socket', None)
        if sk is not None:
            try:
                sk.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass

    def on_lost(self, interface=None, **kw):
        if interface is None or interface is not self.iface:
            return
        self.iface = None
        now = time.time()
        self.lost.append(now)
        pid = self.svc_pid()
        restarted = now < self.expect_restart or not service_active(self.service) or (self.service and pid != self.pid_at)
        if restarted:
            self.next_try = now + 3
        else:                                      # still the same meshtasticd: another program took its one API connection
            self.next_try = now + 120
            self.err = "another program took Meshtastic's API (it allows one client): back in 2 minutes, or press Connect"
        threading.Thread(target=self.close_iface, args=(interface,), daemon=True).start()
        self.bump('nodes')
        self.log('API connection lost (%s)' % ('meshtasticd restarted or stopped' if restarted else 'another client'))

    def close_iface(self, i):
        try:
            i.close()
        except Exception:
            pass

    def close(self):
        self.quitting = True
        i, self.iface = self.iface, None
        if i is not None:
            try:
                i.close()
            except Exception:
                pass

    def drop(self):
        pass

    def need_on(self):
        if not self.on():
            raise ValueError('Meshtastic is not on the air: switch the mesh radio to Meshtastic first')
        return self.iface

    def unread(self):
        return int(self.q1('SELECT COALESCE(SUM(unread), 0) FROM threads') or 0)

    def my_id(self):
        i = self.iface
        if i is not None and i.myInfo:
            return '!%08x' % i.myInfo.my_node_num
        return (self.cache.get('me') or {}).get('id')

    # --- the kit's rules on the node's own settings ----------------------------------------------------------------
    def enforce(self):
        ln = self.iface.localNode
        cfg = self.pb['config']
        fixed = []
        try:
            pos = ln.localConfig.position
            if pos.gps_mode == cfg.Config.PositionConfig.GpsMode.ENABLED or pos.fixed_position:
                if pos.fixed_position:
                    ln.removeFixedPosition()
                pos.gps_mode = cfg.Config.PositionConfig.GpsMode.DISABLED
                pos.fixed_position = False
                ln.writeConfig('position')
                fixed.append('position')
            mq = ln.moduleConfig.mqtt
            if mq.enabled or mq.proxy_to_client_enabled or mq.map_reporting_enabled:
                mq.enabled = mq.proxy_to_client_enabled = mq.map_reporting_enabled = False
                ln.writeConfig('mqtt')
                fixed.append('mqtt')
            role = cfg.Config.DeviceConfig.Role.Name(ln.localConfig.device.role)
            if role in BAD_ROLES:
                ln.localConfig.device.role = cfg.Config.DeviceConfig.Role.CLIENT
                ln.writeConfig('device')
                fixed.append('role')
            for ch in ln.channels or []:
                if ch.role and ch.settings.module_settings.position_precision:
                    ch.settings.module_settings.position_precision = 0
                    ln.writeChannel(ch.index)
                    fixed.append('channel %d precision' % ch.index)
        except Exception as exc:
            self.log('rules check: %s' % exc.__class__.__name__)
        if fixed:
            self.log('kit rules applied: %s' % ', '.join(fixed))
            self.result('rules', True, 'kit rules put back: %s' % ', '.join(fixed))

    # --- what comes in --------------------------------------------------------------------------------------------
    def node_name(self, nid):
        i = self.iface
        n = (i.nodes or {}).get(nid) if i is not None else (self.cache.get('nodes') or {}).get(nid)
        u = (n or {}).get('user') or {}
        return u.get('longName') or u.get('shortName') or nid

    def chan_name(self, idx):
        for c in self.channels_brief():
            if c['index'] == idx:
                return c['name']
        return 'Channel %d' % idx

    def on_receive(self, packet=None, interface=None, **kw):
        if packet is None or (interface is not None and interface is not self.iface):
            return
        try:
            self.on_packet(packet)
        except Exception as exc:
            self.log('packet: %s' % exc.__class__.__name__)

    def on_packet(self, p):
        d = p.get('decoded') or {}
        port = d.get('portnum')
        hops = (p.get('hopStart') - p.get('hopLimit')) if isinstance(p.get('hopStart'), int) and isinstance(p.get('hopLimit'), int) and p.get('hopStart') else None
        frm, to = p.get('fromId') or ('!%08x' % p['from'] if isinstance(p.get('from'), int) else None), p.get('toId')
        self.packets.append({'t': round(time.time(), 1), 'port': port or ('encrypted' if p.get('encrypted') else '?'), 'from': frm,
                             'to': to, 'ch': p.get('channel', 0), 'hops': hops, 'snr': p.get('rxSnr'), 'rssi': p.get('rxRssi'),
                             'id': p.get('id'), 'req': d.get('requestId'), 'mqtt': bool(p.get('viaMqtt')), 'size': len(d.get('payload') or b'') if isinstance(d.get('payload'), (bytes, bytearray)) else None})
        self.bump('pk')
        if port == 'SIMULATOR_APP':
            return self.sim_out(p)
        if port == 'TEXT_MESSAGE_APP':
            text = d.get('text')
            if text is None:
                return
            me = self.my_id()
            if frm == me:
                return
            dm = to not in (None, '^all') and to == me
            ch = int(p.get('channel') or 0)
            thread = 'mt:dm:' + frm if dm else 'mt:ch:%d' % ch
            name = self.node_name(frm)
            self.store({'pkt': p.get('id'), 'thread': thread, 'frm': frm, 'name': name, 'text': text, 't': round(time.time(), 1),
                        'out': False, 'hops': hops, 'snr': p.get('rxSnr'), 'rssi': p.get('rxRssi'), 'reply': d.get('replyId'),
                        'emoji': d.get('emoji'), 'tname': name if dm else self.chan_name(ch)}, unread=True)
            self.bump('msgs')
            self.note(thread, name, text)
        elif port == 'ROUTING_APP':
            rid = d.get('requestId')
            if not rid:
                return
            err = ((d.get('routing') or {}).get('errorReason')) or 'NONE'
            with self.dblock:
                row = self.db.execute('SELECT id, thread FROM msgs WHERE pkt=? AND out=1', (rid,)).fetchone()
                if row:
                    if err == 'NONE':
                        st = 'delivered' if row[1].startswith('mt:dm:') and frm == row[1][6:] else 'heard'
                    else:
                        st = 'failed: ' + err.lower().replace('_', ' ')
                    old = self.db.execute('SELECT status FROM msgs WHERE id=?', (row[0],)).fetchone()[0]
                    if old != 'delivered':
                        self.db.execute('UPDATE msgs SET status=? WHERE id=?', (st, row[0]))
                        self.db.commit()
            if row:
                self.bump('msgs')
        elif port in ('NODEINFO_APP', 'POSITION_APP', 'TELEMETRY_APP', 'NEIGHBORINFO_APP'):
            self.bump('nodes')

    def on_node(self, node=None, interface=None, **kw):
        if interface is None or interface is self.iface:
            self.bump('nodes')

    # --- tests only: the simulated radio's packets to and from another engine (DIGI_MESH_MT_SIMBRIDGE=MYPORT:PEER) ----
    def sim_setup(self, spec):
        mine, _, peer = spec.partition(':')
        self.simbridge = (socket.socket(socket.AF_INET, socket.SOCK_DGRAM), int(peer))
        self.simbridge[0].bind(('127.0.0.1', int(mine)))
        threading.Thread(target=self.sim_in, daemon=True).start()

    def sim_out(self, p):
        if self.simbridge is None:
            return
        d = p.get('decoded') or {}
        data = d.get('payload')
        if hasattr(data, 'SerializeToString'):
            data = data.SerializeToString()
        msg = {k: p.get(k) for k in ('to', 'from', 'id', 'wantAck', 'hopLimit', 'hopStart', 'viaMQTT', 'relayNode', 'nextHop', 'channel')}
        msg.update(requestId=d.get('requestId'), wantResponse=d.get('wantResponse'), replyId=d.get('replyId'), emoji=d.get('emoji'),
                   payload=base64.b64encode(bytes(data or b'')).decode())
        self.simbridge[0].sendto(json.dumps(msg).encode(), ('127.0.0.1', self.simbridge[1]))

    def sim_in(self):
        mesh_pb2, portnums = self.pb['mesh'], self.pb['port']
        while not self.quitting:
            try:
                raw, _ = self.simbridge[0].recvfrom(65536)
                m = json.loads(raw)
            except (OSError, ValueError):
                continue
            i = self.iface
            if i is None:
                continue
            mp = mesh_pb2.MeshPacket()
            mp.decoded.payload = base64.b64decode(m['payload'])
            mp.decoded.portnum = portnums.PortNum.SIMULATOR_APP
            mp.to = m.get('to') if m.get('to') is not None else 0xFFFFFFFF
            setattr(mp, 'from', m.get('from') or 0)
            mp.id = m.get('id') or 0
            mp.want_ack = bool(m.get('wantAck'))
            mp.hop_limit = m.get('hopLimit') or 0
            mp.hop_start = m.get('hopStart') or 0
            mp.via_mqtt = bool(m.get('viaMQTT'))
            mp.relay_node = m.get('relayNode') or 0
            mp.next_hop = m.get('nextHop') or 0
            mp.channel = int(m.get('channel') or 0)
            if m.get('requestId'):
                mp.decoded.request_id = m['requestId']
            if m.get('wantResponse'):
                mp.decoded.want_response = True
            if m.get('replyId'):
                mp.decoded.reply_id = m['replyId']
            if m.get('emoji'):
                mp.decoded.emoji = m['emoji']
            mp.rx_rssi, mp.rx_snr = -70, 8.0
            tr = mesh_pb2.ToRadio()
            tr.packet.CopyFrom(mp)
            try:
                i._sendToRadio(tr)
            except Exception:
                pass

    # --- what the page reads ------------------------------------------------------------------------------------
    def channels_brief(self):
        i = self.iface
        if i is None:
            return self.cache.get('channels') or []
        ch_pb, cfg = self.pb['channel'], self.pb['config']
        out = []
        preset = None
        try:
            lora = i.localNode.localConfig.lora
            preset = cfg.Config.LoRaConfig.ModemPreset.Name(lora.modem_preset) if lora.use_preset else 'Custom'
        except Exception:
            pass
        for c in i.localNode.channels or []:
            if c.role == ch_pb.Channel.Role.DISABLED:
                continue
            psk = bytes(c.settings.psk)
            out.append({'index': c.index, 'role': ch_pb.Channel.Role.Name(c.role), 'name': c.settings.name or
                        (''.join(w.capitalize() for w in (preset or 'LongFast').split('_')) if c.index == 0 else 'Channel %d' % c.index),
                        'psk': 'none' if not psk else 'default' if len(psk) == 1 else 'custom (%d-bit)' % (8 * len(psk)),
                        'uplink': c.settings.uplink_enabled, 'downlink': c.settings.downlink_enabled,
                        'precision': c.settings.module_settings.position_precision, 'muted': c.settings.module_settings.is_muted})
        return out

    def nodes_raw(self):
        i = self.iface
        if i is not None:
            return dict(i.nodes or {})
        return self.cache.get('nodes') or {}

    def save_cache(self):
        i = self.iface
        if i is None:
            return
        me = i.getMyNodeInfo() or {}
        nodes = {}
        for k, n in list((i.nodes or {}).items())[:400]:
            nodes[k] = {kk: n.get(kk) for kk in ('num', 'user', 'position', 'snr', 'lastHeard', 'deviceMetrics', 'hopsAway', 'viaMqtt',
                                                 'isFavorite', 'isIgnored')}
            if isinstance(nodes[k].get('user'), dict):
                nodes[k]['user'] = {kk: vv for kk, vv in nodes[k]['user'].items() if kk != 'macaddr'}
        u = me.get('user') or {}
        self.cache = {'nodes': nodes, 'channels': self.channels_brief(), 'me': {'id': u.get('id'), 'long': u.get('longName'), 'short': u.get('shortName')},
                      'radio': self.radio_brief()}
        self.kv('cache', json.dumps(self.cache, default=str))

    def radio_brief(self):
        i = self.iface
        if i is None:
            return self.cache.get('radio') or {}
        cfg = self.pb['config']
        lora = i.localNode.localConfig.lora
        return {'region': cfg.Config.LoRaConfig.RegionCode.Name(lora.region),
                'preset': cfg.Config.LoRaConfig.ModemPreset.Name(lora.modem_preset) if lora.use_preset else 'custom',
                'hops': lora.hop_limit, 'tx': lora.tx_enabled, 'power': lora.tx_power,
                'role': cfg.Config.DeviceConfig.Role.Name(i.localNode.localConfig.device.role)}

    def op_state(self, req):
        with self.dblock:
            trows = self.db.execute('SELECT id, name, unread, last FROM threads').fetchall()
            prev = {r[0]: r for r in self.db.execute(
                'SELECT thread, name, text, out FROM msgs WHERE id IN (SELECT MAX(id) FROM msgs GROUP BY thread)').fetchall()}
        threads, have = [], set()
        for c in self.channels_brief():
            have.add('mt:ch:%d' % c['index'])
        known = {r[0]: r for r in trows}
        for c in self.channels_brief():
            tid = 'mt:ch:%d' % c['index']
            r = known.get(tid)
            pv = prev.get(tid)
            threads.append({'id': tid, 'mesh': 'mt', 'kind': 'channel', 'name': c['name'], 'unread': r[2] if r else 0,
                            'last': r[3] if r else None, 'prev': clip(((pv[1] + ': ') if pv and not pv[3] else '') + (pv[2] if pv else ''), 70),
                            'private': c['psk'].startswith('custom'), 'index': c['index'], 'fixed': c['index'] == 0})
        for tid, r in known.items():
            if tid.startswith('mt:dm:'):
                pv = prev.get(tid)
                threads.append({'id': tid, 'mesh': 'mt', 'kind': 'dm', 'name': self.node_name(tid[6:]) if self.node_name(tid[6:]) != tid[6:] else (r[1] or tid[6:]),
                                'unread': r[2], 'last': r[3], 'prev': clip(pv[2] if pv else '', 70), 'peer': tid[6:]})
            elif tid not in have and r[2]:
                threads.append({'id': tid, 'mesh': 'mt', 'kind': 'channel', 'name': r[1] or tid, 'unread': r[2], 'last': r[3], 'prev': '', 'gone': True})
        me = (self.cache.get('me') or {}) if self.iface is None else None
        if self.iface is not None:
            u = (self.iface.getMyNodeInfo() or {}).get('user') or {}
            me = {'id': u.get('id'), 'long': u.get('longName'), 'short': u.get('shortName')}
        out = {'ok': True, 'mesh': 'mt', 'on': self.on(), 'connecting': self.connecting, 'name': me.get('long'), 'short': me.get('short'),
               'id': me.get('id'), 'threads': threads, 'unread': sum(t['unread'] or 0 for t in threads),
               'nodes': max(0, len(self.nodes_raw()) - 1), 'radio': self.radio_brief(), 'service': service_active(self.service)}
        out.update(self.common())
        return out

    def node_dict(self, nid, n, me):
        u, pos, dm = n.get('user') or {}, n.get('position') or {}, n.get('deviceMetrics') or {}
        lat, lon = pos.get('latitude'), pos.get('longitude')
        if lat is None or lon is None or (abs(lat) < 1e-6 and abs(lon) < 1e-6):
            lat = lon = None
        return {'id': 'mt:' + nid, 'mesh': 'mt', 'name': u.get('longName') or nid, 'short': u.get('shortName'), 'num': n.get('num'),
                'kind': (u.get('role') or 'CLIENT').lower(), 'hw': u.get('hwModel'), 'key': u.get('publicKey'),
                'last': n.get('lastHeard'), 'hops': n.get('hopsAway'), 'snr': n.get('snr'), 'rssi': None, 'lat': lat, 'lon': lon,
                'pos_t': pos.get('time'), 'fav': bool(n.get('isFavorite')), 'ignored': bool(n.get('isIgnored')), 'mqtt': bool(n.get('viaMqtt')),
                'battery': dm.get('batteryLevel'), 'voltage': dm.get('voltage'), 'chutil': dm.get('channelUtilization'),
                'airtx': dm.get('airUtilTx'), 'uptime': dm.get('uptimeSeconds'), 'licensed': bool(u.get('isLicensed')),
                'me': nid == me, 'extra': self.extra.get(nid)}

    def op_nodes(self, req):
        me = self.my_id()
        return {'ok': True, 'nodes': [self.node_dict(k, n, me) for k, n in self.nodes_raw().items() if k != me], 'ver': self.ver['nodes']}

    def op_msgs(self, req):
        th = arg(req, 'thread', n=40)
        if not re.fullmatch(r'mt:(ch:[0-7]|dm:![0-9a-f]{8})', th):
            raise ValueError('not a Meshtastic conversation')
        limit = max(1, min(500, int(req.get('limit') or 150)))
        with self.dblock:
            rows = self.db.execute('SELECT id, pkt, frm, name, text, t, out, status, hops, snr, rssi, reply, emoji FROM msgs '
                                   'WHERE thread=? ORDER BY id DESC LIMIT ?', (th, limit)).fetchall()
        out = [{'id': 'm%d' % r[0], 'pkt': r[1], 'thread': th, 'from': r[2], 'name': r[3] or r[2], 'text': r[4], 't': r[5],
                'out': bool(r[6]), 'status': r[7], 'hops': r[8], 'snr': r[9], 'rssi': r[10], 'reply': r[11], 'emoji': r[12]}
               for r in reversed(rows)]
        return {'ok': True, 'msgs': out, 'ver': self.ver['msgs']}

    def op_read(self, req):
        th = arg(req, 'thread', n=40)
        with self.dblock:
            self.db.execute('UPDATE threads SET unread=0 WHERE id=?', (th,))
            self.db.commit()
        self.bump('msgs')
        return {'ok': True}

    def op_packets(self, req):
        return {'ok': True, 'packets': list(self.packets)[-max(1, min(400, int(req.get('limit') or 150))):], 'ver': self.ver['pk']}

    def node_arg(self, req):
        nid = arg(req, 'node', n=20)
        nid = nid[3:] if nid.startswith('mt:') else nid
        if not re.fullmatch(r'![0-9a-f]{8}', nid):
            raise ValueError('not a Meshtastic node')
        return nid

    # --- sending ------------------------------------------------------------------------------------------------
    def op_send(self, req):
        th = arg(req, 'thread', n=40)
        m = re.fullmatch(r'mt:(?:ch:([0-7])|dm:(![0-9a-f]{8}))', th)
        if not m:
            raise ValueError('not a Meshtastic conversation')
        text = text_ok(req.get('text'), 'mt')
        i = self.need_on()
        reply = req.get('reply') if isinstance(req.get('reply'), int) and not isinstance(req.get('reply'), bool) else None
        emoji = bool(req.get('emoji'))
        if m.group(1) is not None:
            dest, ch = '^all', int(m.group(1))
        else:
            dest, ch = m.group(2), 0
            node = (i.nodes or {}).get(dest) or {}
            ch = int(node.get('channel') or 0)
        rid = self.store({'pkt': None, 'thread': th, 'frm': self.my_id(), 'name': 'me', 'text': text, 't': round(time.time(), 1),
                          'out': True, 'status': 'sending', 'reply': reply, 'emoji': 1 if emoji and reply else None, 'tname': None}, unread=False)
        self.sendq.append((rid, dest, ch, text, reply, emoji and reply is not None))
        self.sendev.set()
        self.bump('msgs')
        return {'ok': True}

    def sender(self):
        """Texts go to meshtasticd one at a time, at least 2 seconds apart (it refuses faster ones)."""
        mesh_pb2, port = self.pb['mesh'], self.pb['port'].PortNum.TEXT_MESSAGE_APP
        while not self.quitting:
            self.sendev.wait(1.0)
            self.sendev.clear()
            while self.sendq:
                rid, dest, ch, text, reply, emoji = self.sendq.popleft()
                wait = self.last_text + 2.3 - time.time()
                if wait > 0:
                    time.sleep(wait)
                i, st, pkt = self.iface, 'sent', None
                try:
                    if i is None:
                        raise ValueError('Meshtastic went off the air')
                    if emoji:                        # a reaction: emoji set on a reply (as the Meshtastic apps send it)
                        mp = mesh_pb2.MeshPacket()
                        mp.channel = ch
                        mp.decoded.payload = text.encode('utf-8')
                        mp.decoded.portnum = port
                        mp.decoded.reply_id = reply
                        mp.decoded.emoji = 1
                        mp.want_ack = True
                        p = i._sendPacket(mp, destinationId=dest, wantAck=True)
                    else:
                        p = i.sendData(text.encode('utf-8'), destinationId=dest, portNum=port, wantAck=True, channelIndex=ch, replyId=reply)
                    pkt = getattr(p, 'id', None)
                    self.last_text = time.time()
                except Exception as exc:
                    st = 'failed: ' + (str(exc)[:80] or exc.__class__.__name__)
                    self.log('send failed: %s' % exc.__class__.__name__)
                with self.dblock:
                    self.db.execute('UPDATE msgs SET pkt=?, status=? WHERE id=?', (pkt, st, rid))
                    self.db.commit()
                self.bump('msgs')

    def op_dm(self, req):
        nid = self.node_arg(req)
        th = 'mt:dm:' + nid
        with self.dblock:
            self.db.execute('INSERT OR IGNORE INTO threads (id, name, unread, last) VALUES (?, ?, 0, ?)', (th, self.node_name(nid), time.time()))
            self.db.commit()
        self.bump('msgs')
        return {'ok': True, 'thread': th}

    def op_forget(self, req):
        """Delete a conversation's history on this kit (direct messages; channels keep their place)."""
        th = arg(req, 'thread', n=40)
        with self.dblock:
            self.db.execute('DELETE FROM msgs WHERE thread=?', (th,))
            self.db.execute('DELETE FROM threads WHERE id=?', (th,))
            self.db.commit()
        self.bump('msgs')
        return {'ok': True, 'msg': 'history deleted on this kit'}

    # --- nodes --------------------------------------------------------------------------------------------------
    def op_fav(self, req):
        nid, on = self.node_arg(req), arg(req, 'on', bool)
        i = self.need_on()
        (i.localNode.setFavorite if on else i.localNode.removeFavorite)(nid)
        if (i.nodes or {}).get(nid) is not None:            # the library's copy changes only at the next node info
            i.nodes[nid]['isFavorite'] = on
        self.bump('nodes')
        return {'ok': True}

    def op_ignore(self, req):
        nid, on = self.node_arg(req), arg(req, 'on', bool)
        i = self.need_on()
        (i.localNode.setIgnored if on else i.localNode.removeIgnored)(nid)
        if (i.nodes or {}).get(nid) is not None:
            i.nodes[nid]['isIgnored'] = on
        self.bump('nodes')
        return {'ok': True}

    def op_remove(self, req):
        nid = self.node_arg(req)
        self.need_on().localNode.removeNode(nid)
        self.bump('nodes')
        return {'ok': True, 'msg': 'removed from the node list'}

    def ask(self, what, nid, port, payload, parse):
        """A request with want_response; parse(decoded packet) -> (ok, msg, data). Answers are kept per node."""
        i = self.need_on()
        done = threading.Event()
        box = {}

        def got(p):
            box['p'] = p
            done.set()

        def go():
            i.sendData(payload, destinationId=nid, portNum=port, wantResponse=True, onResponse=got, channelIndex=0)
            if not done.wait(45):
                return False, 'no answer from %s' % self.node_name(nid)
            ok, msg, data = parse(box['p'])
            self.extra.setdefault(nid, {})[what] = {'t': round(time.time(), 1), 'data': data}
            self.bump('nodes')
            return ok, msg, data
        return self.bg('%s:%s' % (what, nid), go)

    def op_trace(self, req):
        nid = self.node_arg(req)
        if time.time() - self.last_trace < 30:
            raise ValueError('a traceroute can go once every 30 seconds (Meshtastic\'s limit): %d s to wait' % (31 - (time.time() - self.last_trace)))
        self.last_trace = time.time()
        mesh_pb2, port = self.pb['mesh'], self.pb['port'].PortNum.TRACEROUTE_APP

        def parse(p):
            d = p.get('decoded') or {}
            rd = mesh_pb2.RouteDiscovery()
            raw = d.get('payload')
            if isinstance(raw, (bytes, bytearray)):
                rd.ParseFromString(raw)
            name = lambda n: self.node_name('!%08x' % n)
            towards = [name(n) for n in rd.route]
            back = [name(n) for n in rd.route_back]
            data = {'towards': towards, 'back': back, 'snr_towards': [x / 4 for x in rd.snr_towards], 'snr_back': [x / 4 for x in rd.snr_back]}
            path = ' → '.join(['me'] + towards + [self.node_name(nid)])
            return True, 'route: %s' % path, data
        return self.ask('trace', nid, port, mesh_pb2.RouteDiscovery().SerializeToString(), parse)

    def op_telem(self, req):
        nid = self.node_arg(req)
        tel = self.pb['telemetry']
        t = tel.Telemetry()
        t.device_metrics.CopyFrom(tel.DeviceMetrics())

        def parse(p):
            d = (p.get('decoded') or {}).get('telemetry') or {}
            dm = d.get('deviceMetrics') or d.get('environmentMetrics') or d.get('powerMetrics') or {}
            return bool(dm), ('telemetry from %s' % self.node_name(nid)) if dm else 'an empty answer', dm
        return self.ask('telem', nid, self.pb['port'].PortNum.TELEMETRY_APP, t.SerializeToString(), parse)

    def op_pos(self, req):
        """Ask a node for its position. What goes out is an empty position: the kit has none to give (kit rule)."""
        nid = self.node_arg(req)
        mesh_pb2 = self.pb['mesh']

        def parse(p):
            pos = (p.get('decoded') or {}).get('position') or {}
            ok = pos.get('latitude') is not None and pos.get('longitude') is not None
            return ok, ('position from %s' % self.node_name(nid)) if ok else '%s shares no position' % self.node_name(nid), \
                {k: pos.get(k) for k in ('latitude', 'longitude', 'altitude', 'time', 'precisionBits')} if ok else None
        return self.ask('pos', nid, self.pb['port'].PortNum.POSITION_APP, mesh_pb2.Position().SerializeToString(), parse)

    # --- channels -----------------------------------------------------------------------------------------------
    def op_channels(self, req):
        out = {'ok': True, 'channels': self.channels_brief()}
        if self.on() and req.get('url'):
            out['url'] = self.iface.localNode.getURL(includeAll=True)     # holds the keys: shown on this kit only
        return out

    def op_chan_add(self, req):
        ln = self.need_on().localNode
        name = arg(req, 'name', n=11).strip()
        if not re.fullmatch(r'[A-Za-z0-9_-]{1,11}', name):
            raise ValueError('a channel name: 1-11 letters, digits, - or _')
        ch_pb = self.pb['channel']
        c = ln.getDisabledChannel()
        if c is None:
            raise ValueError('all 8 channels are in use')
        psk = req.get('psk', 'random')
        c.settings.CopyFrom(ch_pb.ChannelSettings())
        c.settings.name = name
        c.settings.psk = self.psk_bytes(psk)
        c.settings.module_settings.position_precision = 0
        c.role = ch_pb.Channel.Role.SECONDARY
        ln.writeChannel(c.index)
        self.bump('msgs', 'cfg')
        self.save_cache()
        return {'ok': True, 'thread': 'mt:ch:%d' % c.index, 'msg': 'channel %s added' % name}

    def psk_bytes(self, psk):
        if psk == 'random':
            return os.urandom(32)
        if psk == 'default':
            return bytes([1])
        if psk == 'none':
            return b''
        try:
            raw = base64.b64decode(str(psk), validate=True)
        except ValueError:
            raw = b''
        if len(raw) not in (16, 32):
            raise ValueError('a key: random, default, none, or 16/32 bytes in base64')
        return raw

    def op_chan_set(self, req):
        ln = self.need_on().localNode
        idx = arg(req, 'index', int)
        c = ln.getChannelByChannelIndex(idx) if 0 <= idx <= 7 else None
        if c is None or not c.role:
            raise ValueError('no such channel')
        k, v = arg(req, 'key', n=20), req.get('value')
        if k == 'name':
            v = str(v or '').strip()
            if not re.fullmatch(r'[A-Za-z0-9_-]{0,11}', v):
                raise ValueError('1-11 letters, digits, - or _ (empty: the preset name, primary only)')
            c.settings.name = v
        elif k == 'psk':
            c.settings.psk = self.psk_bytes(v)
        elif k in ('uplink', 'downlink'):
            if v is True:
                raise ValueError('MQTT stays off: kit rule (what is heard is not passed on)')
            setattr(c.settings, k + '_enabled', False)
        elif k == 'muted':
            c.settings.module_settings.is_muted = bool(v)
        elif k == 'precision':
            raise ValueError('position stays off: kit rule')
        else:
            raise ValueError('not a channel setting')
        ln.writeChannel(idx)
        self.bump('msgs', 'cfg')
        self.save_cache()
        return {'ok': True, 'msg': 'channel saved'}

    def op_chan_del(self, req):
        ln = self.need_on().localNode
        idx = arg(req, 'index', int)
        if idx == 0:
            raise ValueError('the primary channel stays (rename it or change its key instead)')
        ln.deleteChannel(idx)
        self.bump('msgs', 'cfg')
        self.save_cache()
        return {'ok': True, 'msg': 'channel removed'}

    def op_chan_import(self, req):
        ln = self.need_on().localNode
        url = arg(req, 'url', n=600).strip()
        if not re.fullmatch(r'https://meshtastic\.org/e/[#?]?[A-Za-z0-9_\-+=/#?]+', url):
            raise ValueError('a Meshtastic channel link (https://meshtastic.org/e/#...)')
        ln.setURL(url, addOnly=bool(req.get('add_only', True)))
        self.enforce()
        self.bump('msgs', 'cfg')
        self.save_cache()
        return {'ok': True, 'msg': 'channels imported'}

    # --- the node's own settings ----------------------------------------------------------------------------------
    def section(self, ln, sec):
        return getattr(ln.localConfig, sec) if sec in CFG_SECTIONS else getattr(ln.moduleConfig, sec)

    def op_settings(self, req):
        i = self.iface
        if i is None:
            return {'ok': True, 'mesh': 'mt', 'on': False, 'rows': [], 'sections': []}
        ln = i.localNode
        from google.protobuf.descriptor import FieldDescriptor as FD
        u = (i.getMyNodeInfo() or {}).get('user') or {}
        rows = [{'key': 'owner.long', 'label': 'Name (long)', 'type': 'text', 'value': u.get('longName'), 'max': 39, 'sec': 'user'},
                {'key': 'owner.short', 'label': 'Name (short, 4)', 'type': 'text', 'value': u.get('shortName'), 'max': 4, 'sec': 'user'},
                {'key': 'owner.licensed', 'label': 'Licensed ham (no encryption)', 'type': 'bool', 'value': bool(u.get('isLicensed')), 'sec': 'user'}]
        want = req.get('section')
        for sec in CFG_SECTIONS + MOD_SECTIONS:
            if want and sec != want:
                continue
            try:
                msg = self.section(ln, sec)
            except AttributeError:
                continue
            for f in msg.DESCRIPTOR.fields:
                if repeated(f):
                    continue
                if f.type == FD.TYPE_MESSAGE:
                    sub = getattr(msg, f.name)
                    for g in sub.DESCRIPTOR.fields:
                        if not repeated(g) and g.type != FD.TYPE_MESSAGE and g.type != FD.TYPE_BYTES:
                            rows.append(self.row(sec, f.name + '.' + g.name, g, getattr(sub, g.name)))
                    continue
                if f.type == FD.TYPE_BYTES:
                    if sec == 'security' and f.name == 'public_key':
                        rows.append({'key': 'security.public_key', 'label': 'Public key', 'type': 'info', 'sec': sec,
                                     'value': base64.b64encode(bytes(getattr(msg, f.name))).decode()})
                    continue
                rows.append(self.row(sec, f.name, f, getattr(msg, f.name)))
        return {'ok': True, 'mesh': 'mt', 'on': True, 'rows': rows, 'sections': ['user'] + list(CFG_SECTIONS + MOD_SECTIONS)}

    def row(self, sec, name, f, value):
        from google.protobuf.descriptor import FieldDescriptor as FD
        key = sec + '.' + name
        r = {'key': key, 'label': CFG_LABELS.get(key) or human(name.split('.')[-1]), 'sec': sec}
        if f.type == FD.TYPE_ENUM:
            r.update(type='enum', value=f.enum_type.values_by_number[value].name if value in f.enum_type.values_by_number else value,
                     choices=[v.name for v in f.enum_type.values])
            if key == 'device.role':
                r['bad'] = list(BAD_ROLES)
        elif f.type == FD.TYPE_BOOL:
            r.update(type='bool', value=bool(value))
        elif f.type in (FD.TYPE_FLOAT, FD.TYPE_DOUBLE):
            r.update(type='float', value=value)
        elif f.type == FD.TYPE_STRING:
            r.update(type='text', value=value, max=60)
        else:
            r.update(type='int', value=int(value) if not isinstance(value, (list, tuple)) else int(sum(value)))
        if key in MT_LOCKED:
            r.update(locked=True, note=MT_LOCK_NOTE.get(sec, 'kit rule'))
        return r

    def op_set(self, req):
        ln = self.need_on().localNode
        key, v = arg(req, 'key', n=60), req.get('value')
        if key in MT_LOCKED:
            raise ValueError(MT_LOCK_NOTE.get(key.split('.')[0], 'kept off by a kit rule'))
        if key.startswith('owner.'):
            u = (self.iface.getMyNodeInfo() or {}).get('user') or {}
            long_, short, lic = u.get('longName'), u.get('shortName'), bool(u.get('isLicensed'))
            if key == 'owner.long':
                long_ = str(v or '').strip()
                if not 1 <= len(long_.encode('utf-8')) <= 39:
                    raise ValueError('1 to 39 bytes')
            elif key == 'owner.short':
                short = str(v or '').strip()
                if not 1 <= len(short.encode('utf-8')) <= 4:
                    raise ValueError('1 to 4 characters')
            elif key == 'owner.licensed':
                lic = arg(req, 'value', bool)
            else:
                raise ValueError('not a setting')
            self.expect_restart = time.time() + 15
            ln.setOwner(long_name=long_, short_name=short, is_licensed=lic)
            self.bump('cfg', 'nodes')
            return {'ok': True, 'msg': 'saved'}
        sec, _, name = key.partition('.')
        if sec not in CFG_SECTIONS + MOD_SECTIONS or not name:
            raise ValueError('not a setting')
        msg = self.section(ln, sec)
        parts = name.split('.')
        holder = msg
        for p in parts[:-1]:
            holder = getattr(holder, p)
        f = holder.DESCRIPTOR.fields_by_name.get(parts[-1])
        if f is None:
            raise ValueError('not a setting')
        from google.protobuf.descriptor import FieldDescriptor as FD
        if f.type == FD.TYPE_ENUM:
            ev = f.enum_type.values_by_name.get(str(v))
            if ev is None:
                raise ValueError('not one of the choices')
            if key == 'device.role' and ev.name in BAD_ROLES:
                raise ValueError('%s sends a position: not with the kit rules' % ev.name)
            if key == 'position.gps_mode' and ev.name == 'ENABLED':
                raise ValueError('position stays off: kit rule')
            setattr(holder, parts[-1], ev.number)
        elif f.type == FD.TYPE_BOOL:
            setattr(holder, parts[-1], arg(req, 'value', bool))
        elif f.type in (FD.TYPE_FLOAT, FD.TYPE_DOUBLE):
            setattr(holder, parts[-1], float(v))
        elif f.type == FD.TYPE_STRING:
            s = str(v or '')
            if len(s) > 60:
                raise ValueError('at most 60 characters')
            setattr(holder, parts[-1], s)
        elif not repeated(f):
            n = int(v)
            if f.type in (FD.TYPE_UINT32, FD.TYPE_UINT64, FD.TYPE_FIXED32) and n < 0:
                raise ValueError('not below 0')
            setattr(holder, parts[-1], n)
        else:
            raise ValueError('not settable here')
        self.expect_restart = time.time() + 15
        ln.writeConfig(sec)
        self.bump('cfg')
        self.log('setting changed: %s' % key)
        restart = sec in ('lora', 'device', 'network', 'security', 'bluetooth', 'position', 'power', 'display')
        return {'ok': True, 'msg': 'saved' + ('; Meshtastic restarts to use it' if restart else '')}

    def op_hello(self, req):
        """Send our node info (names, key; never a position) and ask for theirs: to everyone, or to one node."""
        i = self.need_on()
        mesh_pb2 = self.pb['mesh']
        dest = self.node_arg(req) if req.get('node') else '^all'
        info = (i.getMyNodeInfo() or {}).get('user') or {}
        u = mesh_pb2.User()
        u.id = info.get('id') or self.my_id() or ''
        u.long_name = info.get('longName') or ''
        u.short_name = info.get('shortName') or ''
        try:
            u.hw_model = mesh_pb2.HardwareModel.Value(info.get('hwModel') or 'PORTDUINO')
        except ValueError:
            pass
        if info.get('publicKey'):
            try:
                u.public_key = base64.b64decode(info['publicKey'])
            except ValueError:
                pass
        i.sendData(u, destinationId=dest, portNum=self.pb['port'].PortNum.NODEINFO_APP, wantAck=False, wantResponse=True)
        return {'ok': True, 'msg': 'node info sent' + (' to everyone' if dest == '^all' else '')}

    def op_reboot(self, req):
        self.expect_restart = time.time() + 60
        self.need_on().localNode.reboot(3)
        return {'ok': True, 'msg': 'Meshtastic restarts'}

    def op_reset_nodes(self, req):
        self.expect_restart = time.time() + 60
        self.need_on().localNode.resetNodeDb()
        self.bump('nodes')
        return {'ok': True, 'msg': 'the node list is emptied; Meshtastic restarts'}

    def op_connect(self, req):
        self.next_try = 0
        self.err = None
        return {'ok': True}

    def op_disconnect(self, req):
        return {'ok': True}

    def op_qr(self, req):
        """The kit's channels as a QR code (SVG, with their keys): shown on this kit only."""
        url = self.need_on().localNode.getURL(includeAll=bool(req.get('all', True)))
        try:
            import segno
            import io
            buf = io.BytesIO()
            segno.make(url, error='L').save(buf, kind='svg', scale=3, border=2, dark='#e8fff4', light='#0d1914')
            return {'ok': True, 'svg': buf.getvalue().decode('utf-8'), 'text': url}
        except ImportError:
            return {'ok': True, 'svg': None, 'text': url}


def main():
    which = sys.argv[1] if len(sys.argv) > 1 else ''
    if which not in ('meshcore', 'meshtastic'):
        sys.exit('usage: meshd.py meshcore | meshtastic')
    eng = MeshCore() if which == 'meshcore' else Meshtastic()
    rt = rtdir()
    sock = os.path.join(rt, 'mesh-%s.sock' % eng.mesh)
    srv = serve(eng, sock)
    ino = os.stat(sock).st_ino
    with open(os.path.join(rt, 'mesh-%s.pid' % eng.mesh), 'w') as fh:
        fh.write('%d\n' % os.getpid())

    def stop(*a):
        def go():
            eng.close()
            srv.shutdown()
        threading.Thread(target=go, daemon=True).start()
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    signal.signal(signal.SIGUSR1, lambda *a: eng.drop())
    try:
        srv.serve_forever(poll_interval=0.5)
    finally:
        try:                                     # only our own files: a new engine may have taken the names already
            if os.stat(sock).st_ino == ino:
                os.unlink(sock)
        except OSError:
            pass
        pidf = os.path.join(rt, 'mesh-%s.pid' % eng.mesh)
        try:
            if open(pidf).read().strip() == str(os.getpid()):
                os.unlink(pidf)
        except OSError:
            pass
        eng.log('engine stopped')
        os._exit(0)


if __name__ == '__main__':
    main()
