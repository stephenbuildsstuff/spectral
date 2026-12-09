# SPDX-License-Identifier: GPL-3.0-or-later
"""Break the gate on purpose, one way at a time, and check the tests notice every time.

A test that has only ever been seen to pass has told nobody whether it CAN fail. Each line below is one
deliberate fault in dmrgate.py - the kind of slip that would let encrypted speech through, or shut clear
speech out - applied to a copy; the whole test file is then run against that copy and has to fail. A fault
the tests let through is printed as SURVIVED and makes this exit 1.
"""
import os
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the checkout this test is in
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
DV = os.environ.get('DIGI_DV', (REPO + '/share/dv'))
FILES = ('dmrgate.py', 'tk_digidmr.py')
SRC = {f: open(os.path.join(DV, f), encoding='utf-8').read() for f in FILES}

GATE = [
    ('the privacy bit is never looked at',
     "        elif f['so'] & SO_PRIVACY:\n", "        elif False:\n"),
    ('the wrong bit is taken for privacy (0x20, the reserved one Motorola sets on clear calls)',
     "SO_PRIVACY = 0x40 ", "SO_PRIVACY = 0x20 "),
    ('the privacy bit and the emergency bit are swapped',
     "SO_PRIVACY = 0x40 ", "SO_PRIVACY = 0x80 "),
    ('a privacy header is ignored when the LC is weighed',
     "        if s.pi:\n            self._set(s, ENC, now, 'the call says it is encrypted (privacy header%s)' % self._ids(s))\n        elif f['fid'] != FID_STANDARD:",
     "        if f['fid'] != FID_STANDARD:"),
    ('a privacy header does not close the slot itself',
     "        if not s.t0:\n            s.t0 = now\n        self._set(s, ENC, now, 'the call says it is encrypted (privacy header%s)' % self._ids(s))\n",
     "        if not s.t0:\n            s.t0 = now\n"),
    ('a privacy header just before the voice header is forgotten',
     "            if carry:\n                s.pi, (s.alg, s.key, s.pi_at) = True, carry\n", ""),
    ('a privacy header is carried into the next call however old it is',
     "if s.pi and now - s.pi_at <= PI_NEAR else None", "if s.pi else None"),
    ('a manufacturer-s call is treated like a standard one',
     "        elif f['fid'] != FID_STANDARD:\n            self._set(s, FOREIGN, now, 'a manufacturer-specific call",
     "        elif False:\n            self._set(s, FOREIGN, now, 'a manufacturer-specific call"),
    ('the protect flag is ignored',
     "        elif f['pf']:\n", "        elif False:\n"),
    ('an open slot never times out',
     "            if s.state == CLEAR and now - s.ok > self.hold:\n", "            if False:\n"),
    ('a slot that is waiting counts as open',
     "if s.state == CLEAR)\n", "if s.state in (CLEAR, WAIT))\n"),
    ('an encrypted slot counts as open',
     "if s.state == CLEAR)\n", "if s.state in (CLEAR, ENC))\n"),
    ('the mask is not aged before it is read',
     "        self.tick(now)\n        return sum(1 << s.n", "        return sum(1 << s.n"),
    ('the terminator leaves the slot open',
     "        self.sync, self.heard = True, now\n        self._end(s, now)\n        s.reset()\n",
     "        self.sync, self.heard = True, now\n        self._end(s, now)\n"),
    ('lost sync leaves the slots open',
     "        for s in self.slots:\n            self._end(s, now)\n            s.reset()\n\n    def tick",
     "        for s in self.slots:\n            self._end(s, now)\n\n    def tick"),
    ('the two slots are swapped in the mask',
     "return sum(1 << s.n for s", "return sum(2 >> s.n for s"),
    ('any LC, of any kind, confirms an open slot',
     "        s.seen = now                             # any LC at all", "        s.seen = now; s.ok = now if s.state == CLEAR else s.ok  # any LC at all"),
    ('a talker-alias LC opens a slot',
     "        if f['flco'] not in (FLCO_GROUP, FLCO_UNIT):\n", "        if f['flco'] not in (FLCO_GROUP, FLCO_UNIT, 0x04):\n"),
    ('the privacy header is forgotten while the call is still being heard',
     "        s.seen = now                             # any LC at all", "        pass                                     # any LC at all"),
    ('a different call on the same slot inherits the privacy header of the one before',
     "               (s.kind != '' and (s.tg, s.kind) != (f['dst'], kind)) or\n", ""),
    ('the radio CALLED in a unit-to-unit call is kept',
     "            'dst': int.from_bytes(b[3:6], 'big') if flco == FLCO_GROUP else None}", "            'dst': int.from_bytes(b[3:6], 'big')}"),
    ('a group call straight after a unit call is taken for the same call',
     "               (s.kind != '' and (s.tg, s.kind) != (f['dst'], kind)) or\n", "               (s.tg is not None and (s.tg, s.kind) != (f['dst'], kind)) or\n"),
    ('a unit call is not filed at all',
     "        if not s.kind:\n            return                               # a privacy header before any LC: nothing to file it under yet\n",
     "        if s.tg is None:\n            return\n"),
    ('an LC that changes its mind is filed as the same call',
     " or\n               (not s.pi and s.own is not None and s.own != own))", ")"),
    ('an LC that changes its mind drops a privacy header that stands',
     "               (not s.pi and s.own is not None and s.own != own))", "               (s.own is not None and s.own != own))"),
    ('a privacy header late in a clear call relabels the clear call',
     "        if s.t0 and not s.pi and now - s.t0 > PI_NEAR:\n", "        if False:\n"),
    ('a privacy header always starts a new call, even a moment after the voice header',
     "        if s.t0 and not s.pi and now - s.t0 > PI_NEAR:\n", "        if s.t0 and not s.pi:\n"),
    ('a call that goes quiet and comes back is filed twice',
     "        if state == WAIT:\n            return                               # the same call gone quiet: nothing new to file\n", ""),
    ('the calling radio-s address is kept',
     "        s.emergency = bool(f['so'] & SO_EMERGENCY)\n",
     "        s.emergency = bool(f['so'] & SO_EMERGENCY)\n        s.src = int.from_bytes(bytes(buf)[6:9], 'big')\n"),
    ('a privacy header after a clear-looking LC is counted as two calls',
     "            if label == 'enc' and s.pi:\n", "            if False:\n"),
    ('a relabelled call is counted under both labels',
     "                self._count(c['tg'], c['what'], -1, now)\n", ""),
    ('the list of calls grows without limit',
     "        del self.calls[:-MAX_CALLS]\n", ""),
]

TK = [
    ('a receiver is not closed as it is added',
     "            self.sent[msgq_id] = None\n            self._send(msgq_id, 0)", "            self.sent[msgq_id] = None"),
    ('nothing is closed once OP25 is built',
     "            for n in self.gates:\n                self._send(n, 0)\n            self._write(self.clock(), force=True)\n        if self.use_timer",
     "            self._write(self.clock(), force=True)\n        if self.use_timer"),
    ('the timer is never started',
     "        if self.use_timer and self.thread is None:", "        if False:"),
    ('an exception is let through into OP25-s thread',
     "        try:\n            with self.lock:\n                self._handle(msg)\n        except Exception as e:                   # noqa: BLE001 - every one of them, on purpose\n            self._trip(e)\n",
     "        with self.lock:\n            self._handle(msg)\n"),
    ('after an error the slots are left as they were',
     "                    self.sent[n] = None\n                    self._send(n, 0)\n", "                    self.sent[n] = None\n"),
    ('after an error the old gate is kept',
     "                    self.gates[n] = dmrgate.Gate(clock=self.clock)\n                    self.sent[n] = None\n", "                    self.sent[n] = None\n"),
    ('OP25 is left running when the mask cannot be set',
     "            self.abort(EXIT_NO_MASK)\n", "            pass\n"),
    ('the type is read unsigned, so lost sync is never recognised',
     "low - 0x10000 if low & 0x8000 else low", "low"),
    ('lost sync counts only when DMR-s own timer says it',
     "        if mtype == M_TIMEOUT:\n", "        if mtype == M_TIMEOUT and proto == PROTOCOL_DMR:\n"),
    ('lost sync is ignored',
     "        if mtype == M_TIMEOUT:\n            gate.timeout(now)\n        elif proto == PROTOCOL_DMR:", "        if proto == PROTOCOL_DMR:"),
    ('the receiver and the timeslot are read the wrong way round',
     "        n, slot = int(msg.arg1()) >> 1, int(msg.arg1()) & 1\n", "        n, slot = int(msg.arg1()) & 1, int(msg.arg1()) >> 1\n"),
    ('an embedded LC is passed on as a voice header',
     "gate.lc(slot, buf[:9], now, 'embedded', cc=", "gate.lc(slot, buf[:9], now, 'header', cc="),
    ('a voice header is passed on as an embedded LC',
     "gate.lc(slot, buf[:9], now, 'header', cc=", "gate.lc(slot, buf[:9], now, 'embedded', cc="),
    ('the colour code of a voice header is read from the embedded LC-s place',
     "cc=buf[12] if len(buf) > 12 else None)", "cc=buf[9] if len(buf) > 9 else None)"),
    ('the colour code of an embedded LC is read from the voice header-s place',
     "'embedded', cc=buf[9] if len(buf) > 9 else None)", "'embedded', cc=buf[12] if len(buf) > 12 else None)"),
    ('lost sync is reported as P25 being heard',
     "        elif proto == PROTOCOL_P25 and mtype >= 0:\n", "        elif proto == PROTOCOL_P25:\n"),
    ('P25 on the channel is never mentioned',
     "            self.p25_at = now                    # a P25 frame", "            pass                                 # a P25 frame"),
    ('P25 heard once is reported for ever',
     "'p25': bool(self.p25_at) and now - self.p25_at < 5.0}", "'p25': bool(self.p25_at)}"),
    ('a privacy header is treated as just another block',
     "            elif mtype == M_SLOT_PI:\n                gate.pi(slot, buf, now)\n", ""),
    ('a terminator is treated as just another block',
     "            elif mtype == M_SLOT_TLC:\n                gate.term(slot, buf[:9], now)\n", ""),
    ('the mask is sent only once a second, not when it changes',
     "            if again or mask != self.sent.get(n):", "            if again:"),
    ('the mask is never said again',
     "        again = now - self.asserted >= BEAT ", "        again = False                        #"),
    ('the mask is said again on every message',
     "        again = now - self.asserted >= BEAT ", "        again = True                         #"),
    ('a slot is opened whatever the gate says',
     "            mask = pick(gate.mask(now), self.sent.get(n), want)\n", "            mask = pick(gate.mask(now) | 3, self.sent.get(n), want)\n"),
    ('both clear slots are voiced at once',
     "            mask = pick(gate.mask(now), self.sent.get(n), want)\n", "            mask = gate.mask(now)\n"),
    ('the screen-s choice opens a slot the gate has closed',
     "    if want in (1, 2):\n        return may & want\n", "    if want in (1, 2):\n        return want\n"),
    ('"slot N only" falls back to the other slot',
     "    if want in (1, 2):\n        return may & want\n", "    if want in (1, 2) and may & want:\n        return want\n"),
    ('the screen-s choice is ignored',
     "        want = self._wanted()  ", "        want = 0               "),
    ('the conversation being heard is dropped for slot 1',
     "    if voiced in (1, 2) and may & voiced:\n        return voiced\n", ""),
    ('a slot that has closed is kept because it was being heard',
     "    if voiced in (1, 2) and may & voiced:\n", "    if voiced in (1, 2):\n"),
    ('a choice file that is not 1 or 2 is taken as a number anyway',
     "                self.want = int(c) if c in ('1', '2') else 0\n", "                self.want = int(c or 0)\n"),
    ('a missing choice file keeps the last choice',
     "            self.want, self.want_seen = 0, None  # no file", "            pass                                 # no file"),
    ('a file that cannot be written is allowed to raise',
     "            if not self.unwritable:\n                sys.stderr.write('digidmr: cannot write %s: %s\\n' % (self.state_path, e))\n            self.unwritable = True\n",
     "            raise\n"),
    ('the file is written in place rather than whole',
     "            tmp = '%s.%d.tmp' % (self.state_path, os.getpid())\n            with open(tmp, 'w', encoding='utf-8') as f:\n                json.dump(doc, f, separators=(',', ':'))\n            os.replace(tmp, self.state_path)\n",
     "            tmp = '%s.%d.tmp' % (self.state_path, os.getpid())\n            with open(tmp, 'w', encoding='utf-8') as f:\n                json.dump(doc, f, separators=(',', ':'))\n            with open(self.state_path, 'w', encoding='utf-8') as f:\n                json.dump(doc, f, separators=(',', ':'))\n"),
    ('the whole message body is written to the file',
     [("            buf = as_bytes(msg.to_string())\n", "            buf = as_bytes(msg.to_string())\n            self.raw = buf.hex()\n"),
      ("'dead': dead, 'rx': rx,\n", "'dead': dead, 'rx': rx, 'raw': getattr(self, 'raw', ''),\n")]),
    ('a key command is sent along with the mask',
     "        self.sent[n] = int(mask) & 3\n", "        self.sent[n] = int(mask) & 3\n        self.fa_ctrl({'tuner': n, 'cmd': 'set_slotkey', 'slotkey': 1})\n"),
    ('the mask is sent unmasked, so 4 (stop framing) could go out',
     [("        self.fa_ctrl({'tuner': n, 'cmd': 'set_slotid', 'slotid': int(mask) & 3})", "        self.fa_ctrl({'tuner': n, 'cmd': 'set_slotid', 'slotid': int(mask) | 4})")]),
]

# First, with NO fault applied: both test files have to pass. If they do not, every fault below would look
# "caught" for a reason that has nothing to do with it - which is exactly how this list once reported 69 out
# of 69 while one of the test files was crashing on its own.
for test in ('test_dmrgate.py', 'test_tk_digidmr.py'):
    r = subprocess.run([sys.executable, os.path.join(HERE, test)], capture_output=True, text=True,
                       env=dict(os.environ, DIGI_DV=DV), timeout=180)
    if r.returncode != 0:
        print('%s does not pass BEFORE any fault is applied, so nothing below would mean anything:' % test)
        print('\n'.join((r.stdout + r.stderr).strip().splitlines()[-6:]))
        sys.exit(2)
print('with no fault applied, both test files pass')

survived, broken, total = [], [], 0
for target, test, faults in (('dmrgate.py', 'test_dmrgate.py', GATE), ('tk_digidmr.py', 'test_tk_digidmr.py', TK)):
    print('--- %s, against %s' % (target, test))
    for name, old, *rest in faults:
        total += 1
        edits = old if isinstance(old, list) else [(old, rest[0])]
        text, bad = SRC[target], None
        for o, nw in edits:
            if text.count(o) != 1:
                bad = text.count(o)
                break
            text = text.replace(o, nw)
        if bad is not None:
            broken.append((name, bad))
            continue
        d = tempfile.mkdtemp(prefix='mut-')
        try:
            for f in FILES:
                open(os.path.join(d, f), 'w', encoding='utf-8').write(text if f == target else SRC[f])
            r = subprocess.run([sys.executable, os.path.join(HERE, test)], capture_output=True, text=True,
                               env=dict(os.environ, DIGI_DV=d, DIGI_SHARE=d), timeout=180)
            fails = [ln for ln in r.stdout.splitlines() if ln.startswith('FAIL')]
            if r.returncode == 0:
                survived.append(name)
                print('SURVIVED  ' + name)
            else:
                why = '' if fails else '  (it crashed: ' + (r.stderr.strip().splitlines() or ['?'])[-1][:60] + ')'
                print('caught    %-78s %2d check%s%s' % (name, len(fails), '' if len(fails) == 1 else 's', why))
        finally:
            shutil.rmtree(d, ignore_errors=True)
for name, cnt in broken:
    print('NOT APPLIED  %s (its text is in the file %d times, not once: fix the fault list)' % (name, cnt))
print('\n%d faults, %d caught, %d survived, %d not applied' % (total, total - len(survived) - len(broken),
                                                               len(survived), len(broken)))
sys.exit(1 if survived or broken else 0)
