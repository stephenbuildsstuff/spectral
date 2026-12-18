# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Stephen Paul
#
# NOT MIT, unlike the rest of Spectral, and deliberately so: OP25 loads this file into its own
# process as a trunking module, which makes it a derivative of a GPL-3.0 program. It is offered
# under OP25's own licence. The rest of Spectral only reads the JSON this writes, and is MIT.
"""tk_digidmr: the piece of Spectral that sits inside OP25 and decides which DMR timeslot OP25 may voice.

OP25 loads one "trunking module" by name and hands it every message its framers produce. This is ours, for a
plain DMR channel. It does three things and nothing else:

  1. Feeds each timeslot's link control to dmrgate (which holds the rule) and passes the answer back to OP25
     as its slot mask, so that a slot is voiced only while its call has said it is clear.
  2. Closes BOTH slots before OP25 has framed a single sample. OP25's own default is both open.
  3. Writes what it knows to a small JSON file for the Spectral screen: group, slot, clear or encrypted, and
     why. Never a radio unit ID - dmrgate does not read them out of the link control, and neither does this.

WHAT IT DOES NOT DO. It sets no key, of any kind, ever. OP25 has a setting for a DMR "basic privacy" key and
one for a key file; nothing here, and nothing in the configuration Spectral writes for it, sets either. It
follows no trunked system and retunes nothing: it listens to the one frequency it was started on.

HOW IT FAILS, which is the part that matters. OP25 calls process_qmsg() from a thread that DIES on any
exception it lets through (multi_rx.py's du_queue_watcher catches KeyboardInterrupt only) - after which no
message would ever be handled again and the mask would stay wherever it happened to be. So nothing is let
through: any exception in here closes both slots, throws the gate away for a fresh (closed) one, and is
written to the state file for the screen. A slot must also close when its call simply stops being heard,
with no message to say so - so a small timer of our own re-reads the mask five times a second rather than
waiting for OP25 to say something. And if the mask cannot be SET at all - OP25 refuses the command - there
is nothing left that can be promised, so the whole process is stopped: no mask, no sound.

HOW FAST A CLOSE BITES, read out of OP25's source (rx_sync.cc in this kit's build, 3 December 2026). The
mask is a plain call into the framer, so it lands at once. But OP25 keeps a slot it has been voicing open
for 1728 symbols after the last frame it voiced there - 0.36 s, one superframe - unless a burst that is not
speech arrives first (a terminator, a header: those shut it immediately, mask or no mask). So the most a
late close can let through is about a third of a second.

WHAT OP25 HANDS OVER, read from its framer (dmr_slot.cc), because it is written down nowhere else:
    voice LC header, terminator   13 bytes: the LC's 9, 3 left over from its parity, then the colour code
    embedded LC                   10 bytes: the LC's 9, then the colour code
    privacy (PI) header           10 bytes: algorithm, a byte, key number, ...
    msg.arg1()                    (receiver number << 1) + timeslot (0 or 1)
    msg.type()                    the protocol in the top 16 bits (DMR is 1), a SIGNED type in the bottom 16
    type -1                       "lost sync", from whichever protocol's timer noticed
OP25 checks neither the CRC of a PI header nor the 5-bit checksum of an embedded LC (its _CRC_CHECK_ is 0);
both have been through their error correction by the time they get here (BPTC for the one, Hamming rows and
column parity for the other), which is why a single LC is taken at its word.

ONE SLOT AT A TIME, and why. With a module like this one loaded, OP25 sends BOTH timeslots' sound down a
single port (rx_sync.cc: "single channel audio for trunking"). Two slots voiced together would be two
conversations cut into each other twenty milliseconds at a time. So of the slots the gate allows, exactly
one is voiced: the one being heard is kept until its call is over, then the other gets its turn. The screen
can ask for "slot 1 only" or "slot 2 only" through a one-character file; that choice can only NARROW what
the gate allows - there is no value of it that opens a slot the gate has closed.

WHAT OP25 WILL NOT HEAR, also measured (dmr_slot.cc, and by playing it its own generator's signal). OP25
takes a timeslot's colour code from the first DATA burst it sees there - a header, a terminator, an idle
burst - and throws away the link control embedded in speech until it has one. So tuning in halfway through
somebody's over gets nothing from that over: no link control reaches the gate, and the slot stays closed
until the next one starts. That is OP25's doing and errs the safe way; the screen says "waiting".

OTHER THINGS OP25 MAY HEAR ON THE SAME FREQUENCY. Its framer also knows P25 and Yaesu Fusion. The mask does
nothing for those: P25 obeys crypt_behavior 2 ("skip encrypted"), which the configuration Spectral writes
sets on the channel, and Fusion has no encryption to skip.

LICENCE. This file and dmrgate.py are loaded into OP25's process, so they are offered under OP25's own
licence, the GNU General Public License version 3 or later. They were written to OP25's module interface -
the method names multi_rx.py calls - and not from any of OP25's own trunking modules.
"""
import json
import os
import sys
import threading
import time

import dmrgate

PROTOCOL_P25, PROTOCOL_DMR = 0, 1
M_TIMEOUT, M_SLOT_PI, M_SLOT_VLC, M_SLOT_TLC, M_SLOT_ELC = -1, 2, 3, 4, 7
PERIOD = 0.2                 # seconds between the timer's looks at the mask
BEAT = 1.0                   # seconds between state files (and re-sent masks) when nothing has changed
EXIT_NO_MASK = 70            # the exit code when the mask cannot be set: nothing can be promised, so stop


def unpack(mtype):
    """(protocol, type) out of OP25's one number: the protocol on top, a SIGNED 16-bit type below it."""
    low = int(mtype) & 0xFFFF
    return (int(mtype) >> 16) & 0xFFFF, low - 0x10000 if low & 0x8000 else low


def pick(may, voiced, want):
    """The ONE slot to voice, as a mask (0, 1 or 2), out of the slots the gate allows.

    may     the gate's mask: bit 0 timeslot 1, bit 1 timeslot 2
    voiced  the mask OP25 was last told, so the conversation being heard is not dropped for the other one
    want    0 for either; 1 or 2 for that timeslot ONLY (the screen's choice). It narrows; it never opens.
    """
    may = int(may) & 3
    if want in (1, 2):
        return may & want
    if voiced in (1, 2) and may & voiced:
        return voiced
    return 1 if may & 1 else may & 2


def as_bytes(s):
    """OP25's message body as bytes, whichever way its Python binding hands it over."""
    return s.encode('latin-1', 'replace') if isinstance(s, str) else bytes(s or b'')


class Receiver(object):
    """What multi_rx.py expects to find in receivers[n]: it sets these when it retunes, which is never asked."""

    def __init__(self, msgq_id, name, freq):
        self.msgq_id, self.name, self.frequency = msgq_id, name, freq
        self.current_chan = self.current_state = self.current_type = self.tune_time = 0


class rx_ctl(object):
    """OP25's name for a trunking module's one object. multi_rx.py makes it, then calls the methods below."""

    def __init__(self, debug=0, frequency_set=None, nbfm_ctrl=None, fa_ctrl=None, chans=None,
                 clock=time.time, state_path=None, want_path=None, timer=True, abort=None):
        self.debug, self.fa_ctrl, self.clock = debug, fa_ctrl, clock
        self.lock = threading.RLock()            # OP25's message thread and our timer both come through here
        self.receivers, self.gates, self.sent = {}, {}, {}
        self.errors, self.error, self.msgs, self.unwritable = 0, '', 0, False
        self.state_path = os.environ.get('DIGI_DV_STATE', '') if state_path is None else state_path
        self.want_path = os.environ.get('DIGI_DV_WANT', '') if want_path is None else want_path
        self.want, self.want_seen = 0, None
        self.p25_at = 0.0                        # when OP25 last framed P25 here (it knows that protocol too)
        self.started, self.wrote, self.asserted = clock(), 0.0, 0.0
        self.use_timer, self.thread, self.stop = timer, None, threading.Event()
        self.abort = abort or (lambda code: os._exit(code))

    # ------------------------------------------------------------------ what multi_rx.py calls
    def add_receiver(self, msgq_id, config=None, meta_q=None, freq=0):
        """One per channel, as OP25 builds it - and before it has framed anything, so: closed, now."""
        name = ''
        if isinstance(config, dict):
            name = config.get('name', '')
            name = name.decode('utf-8', 'replace') if isinstance(name, bytes) else str(name)
        with self.lock:
            self.receivers[msgq_id] = Receiver(msgq_id, name, int(freq or 0))
            self.gates[msgq_id] = dmrgate.Gate(clock=self.clock)
            self.sent[msgq_id] = None
            self._send(msgq_id, 0)               # if THIS fails OP25 does not start, which is the right outcome

    def post_init(self):
        """Channels and devices exist; the flowgraph has not started. Close everything once more, and watch."""
        with self.lock:
            for n in self.gates:
                self._send(n, 0)
            self._write(self.clock(), force=True)
        if self.use_timer and self.thread is None:
            self.thread = threading.Thread(target=self._run, name='digidmr-timer', daemon=True)
            self.thread.start()

    def process_qmsg(self, msg):
        """Every message OP25's framers produce. NOTHING may be raised out of here: see HOW IT FAILS."""
        try:
            with self.lock:
                self._handle(msg)
        except Exception as e:                   # noqa: BLE001 - every one of them, on purpose
            self._trip(e)

    def to_json(self):
        return json.dumps({'json_type': 'trunk_update'})

    def get_call_log(self):
        return json.dumps({'json_type': 'call_log', 'log': []})

    def get_chan_status(self):
        return json.dumps({'json_type': 'channel_update', 'channels': []})

    def ui_command(self, cmd, data, msgq_id):
        pass                                     # OP25's own page is not started for this; nothing to command

    def dump_tgids(self):
        pass

    def set_debug(self, dbglvl):
        self.debug = dbglvl

    # ------------------------------------------------------------------ inside
    def _handle(self, msg):
        proto, mtype = unpack(msg.type())
        n, slot = int(msg.arg1()) >> 1, int(msg.arg1()) & 1
        gate = self.gates.get(n)
        self.msgs += 1
        if gate is None:
            return
        now = self.clock()
        if mtype == M_TIMEOUT:
            gate.timeout(now)
        elif proto == PROTOCOL_DMR:
            buf = as_bytes(msg.to_string())
            if mtype == M_SLOT_VLC:
                gate.lc(slot, buf[:9], now, 'header', cc=buf[12] if len(buf) > 12 else None)
            elif mtype == M_SLOT_ELC:
                gate.lc(slot, buf[:9], now, 'embedded', cc=buf[9] if len(buf) > 9 else None)
            elif mtype == M_SLOT_PI:
                gate.pi(slot, buf, now)
            elif mtype == M_SLOT_TLC:
                gate.term(slot, buf[:9], now)
            else:
                gate.other(now)
        elif proto == PROTOCOL_P25 and mtype >= 0:
            self.p25_at = now                    # a P25 frame: not ours to gate (see OTHER THINGS), only to mention
        self._apply(now)

    def _apply(self, now):
        """Make OP25's mask what the gates say it may be, one slot at a time, and keep the screen's file current."""
        again = now - self.asserted >= BEAT      # said again once a second whether or not it changed: it costs
        want = self._wanted()                    # nothing, and nobody else should be moving it
        for n, gate in self.gates.items():
            mask = pick(gate.mask(now), self.sent.get(n), want)
            if again or mask != self.sent.get(n):
                self._send(n, mask)
        if again:
            self.asserted = now
        self._write(now)

    def _wanted(self):
        """The screen's choice of timeslot: one character in a file, '1' or '2'; anything else is "either"."""
        if not self.want_path:
            return 0
        try:
            seen = os.stat(self.want_path).st_mtime_ns
            if seen != self.want_seen:
                self.want_seen = seen
                with open(self.want_path, encoding='ascii', errors='replace') as f:
                    c = f.read(8).strip()
                self.want = int(c) if c in ('1', '2') else 0
        except OSError:
            self.want, self.want_seen = 0, None  # no file, or one that cannot be read: either
        return self.want

    def _send(self, n, mask):
        self.fa_ctrl({'tuner': n, 'cmd': 'set_slotid', 'slotid': int(mask) & 3})
        self.sent[n] = int(mask) & 3

    def _trip(self, e):
        """Something in here raised. Close everything, start the gates again from nothing, and say so."""
        try:
            with self.lock:
                self.errors += 1
                self.error = ('%s: %s' % (type(e).__name__, e))[:200]
                sys.stderr.write('digidmr: closed both slots after an error: %s\n' % self.error)
                for n in list(self.gates):
                    self.gates[n] = dmrgate.Gate(clock=self.clock)
                    self.sent[n] = None
                    self._send(n, 0)
                self._write(self.clock(), force=True)
        except Exception as e2:                  # noqa: BLE001 - the mask could not be set
            self.error = ('the mask cannot be set (%s: %s), so OP25 is being stopped' % (type(e2).__name__, e2))[:200]
            sys.stderr.write('digidmr: %s\n' % self.error)
            self._write(self.clock(), force=True, dead=True)
            self.abort(EXIT_NO_MASK)

    def _run(self):
        while not self.stop.wait(PERIOD):
            self._run_once()

    def _run_once(self):
        """One look by the timer: what a slot may remember depends on the time, so time has to be asked."""
        try:
            with self.lock:
                self._apply(self.clock())
        except Exception as e:                   # noqa: BLE001
            self._trip(e)

    def _write(self, now, force=False, dead=False):
        """The screen's file. A file that cannot be written is the screen's loss, never the gate's: it is
        noted and nothing is raised, because the mask does not depend on anybody being able to read about it."""
        if not self.state_path or (not force and now - self.wrote < PERIOD):
            return
        self.wrote = now
        try:
            rx = []
            for n in sorted(self.gates):
                p = self.gates[n].picture(now)
                p.update(n=n, name=self.receivers[n].name, freq=self.receivers[n].frequency, sent=self.sent.get(n),
                         want=self.want)
                rx.append(p)
            doc = {'t': round(now, 2), 'pid': os.getpid(), 'up': round(now - self.started, 1), 'msgs': self.msgs,
                   'errors': self.errors, 'error': self.error, 'dead': dead, 'rx': rx,
                   'p25': bool(self.p25_at) and now - self.p25_at < 5.0}
            tmp = '%s.%d.tmp' % (self.state_path, os.getpid())
            with open(tmp, 'w', encoding='utf-8') as f:
                json.dump(doc, f, separators=(',', ':'))
            os.replace(tmp, self.state_path)
        except Exception as e:                   # noqa: BLE001
            if not self.unwritable:
                sys.stderr.write('digidmr: cannot write %s: %s\n' % (self.state_path, e))
            self.unwritable = True
