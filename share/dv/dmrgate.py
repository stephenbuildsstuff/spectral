# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Stephen Paul
#
# NOT MIT, unlike the rest of Spectral, and deliberately so: OP25 loads this file into its own
# process as a trunking module, which makes it a derivative of a GPL-3.0 program. It is offered
# under OP25's own licence. The rest of Spectral only reads the JSON this writes, and is MIT.
"""dmrgate: which DMR timeslot may be heard - decided from the call's own link control, and from nothing else.

WHY THIS EXISTS. The kit already follows P25 with OP25, and the same OP25 frames DMR: two timeslots on one
frequency, each its own conversation. For P25, OP25 can be told to skip an encrypted call. FOR DMR IT CANNOT:
its DMR path opens the sound on ANY voice frame, and never looks at whether the call says it is encrypted -
measured in its source on this kit, 3 December 2026 (rx_sync.cc unmutes on dmr.load_frame()'s "is this a
voice frame", and crypt_behavior reaches only the two P25 framers). Left alone, an encrypted DMR call would
come out of the speaker as scrambled noise. Nothing would be decoded - there is no key here and nothing in
this file wants one - but "plays whatever arrives" is not the rule on this kit. The rule is that encrypted
traffic is SKIPPED AND LABELLED. This is the piece that makes DMR obey it.

HOW IT DECIDES, and every field below is from the published standard, ETSI TS 102 361-2 (DMR voice and
generic services), not from anybody's source:

  * A voice call carries a Full Link Control PDU - in the voice header before the speech, and again embedded
    in the speech itself, reassembled once a superframe (360 ms), so a receiver that tunes in late still
    learns what it is hearing. Its nine information bytes: a protect flag and the opcode FLCO, the feature
    set ID, the SERVICE OPTIONS byte, then the address called and the address calling (clause 7.1.1.1,
    Table 7.1, and 7.1.1.2, Table 7.2).
  * FLCO 000000 is a group call (Grp_V_Ch_Usr) and 000011 a unit-to-unit call (UU_V_Ch_Usr).
  * In the service options (clause 7.2.1), most significant bit first: Emergency, PRIVACY, two reserved
    bits, Broadcast, open voice call mode, and a two-bit priority. So Emergency is 0x80 and PRIVACY IS 0x40.
    The standard names the privacy bit and does not define the mechanism behind it - which suits this file,
    because the bit is all it needs.
  * The standard's own PDUs carry a feature set ID of all zeroes. Features that are not standardised travel
    under a manufacturer's ID instead, and what such a PDU means is the manufacturer's to define - so for
    those the standard does NOT tell us where a privacy flag sits.

HOW THOSE FACTS WERE CHECKED, 3 December 2026, because a mute that tests the wrong bit is worse than none.
The two PDU tables were read out of ETSI's own PDF (TS 102 361-2 V1.2.1). The service options table is on a
later page than the fetch tool would return, so its bit order is taken from an independent published
description that cites the same clause - the documentation of the MIT-licensed dmrgo layer3 package: bit 0
(the most significant) IsEmergency, bit 1 IsPrivacy "which ETSI TS 102 361-2 does not define", bits 2-3
reserved, bit 4 broadcast, bit 5 OVCM, bits 6-7 priority; its own worked example reads 0x83 as emergency
with priority 3, which fixes the bit numbering. The same page records that Motorola radios send 0x20 on an
ordinary clear call - a RESERVED bit set - which is why this tests the privacy bit alone and never "is the
whole byte zero". Still worth doing by hand once: open the PDF at clause 7.2.1 and look at the table.

So a slot is OPEN only while the newest voice LC on it is a standard one (feature set 0x00) with the privacy
bit clear, and no privacy header has been seen for that call. A privacy header is remembered until the call
it came with is over, and "over" is one of exactly five things: its terminator, lost sync, a new voice header
more than a second later, an LC that names a different call, or six seconds with not one word of any kind
from that slot. Everything else is closed, with the reason:

    encrypted      the call's own LC has the privacy bit set, or a privacy (PI) header came with it. The
                   header's algorithm and key NUMBERS are shown as the radio sent them - shown, never used.
    not standard   a manufacturer-specific call, or a protect flag the standard reserves: its privacy flag
                   is not in the published standard, so this cannot tell that it is clear, and "cannot
                   tell" is closed.
    waiting        speech may be there but no LC has said what it is yet.

FAIL-CLOSED, AND WHY IT HAS TO BE. The gate works by telling OP25 which slots to voice, and that message
takes a moment to land - OP25 frames its input in chunks, so a burst or two can go by first. If slots sat
open by default and were closed on bad news, the start of every encrypted call would leak out as noise. So
it is the other way round: a slot is closed until a call proves itself clear, closes again the moment the
call ends (terminator, lost sync) and closes by itself if nothing has re-confirmed it for HOLD seconds. The
cost is the first few hundredths of a second of a clear call, once, which nobody will miss.

WHAT IT CANNOT KNOW, said plainly. A radio that scrambles its speech WITHOUT setting the privacy bit looks
clear to this, and would be voiced - as noise, because nothing here can unscramble anything. The flag is
the radio's own statement and this takes it at its word; there is no way to do better from the air
interface, and no key, table or guess in this file tries to.

NO RADIO UNIT IDS. The LC names the calling radio as well as the group called. That number is never read
out of the buffer here - not stored, not shown, not written to the state file - which is the same rule the
P25 screen keeps ("Never keeps radio unit IDs"). In a unit-to-unit call the address CALLED is a radio too,
so there neither address is read: such a call is "a unit call", counted with the others of its kind and
never told apart by who it was for. What is kept is the GROUP, the slot, the time, and whether the call
was clear.

This module knows nothing about OP25, GNU Radio or files: bytes and a clock go in, a two-bit mask and a
picture for the screen come out. tk_digidmr.py, beside it, is the thin piece that sits inside OP25 and feeds
it. The two live in their own folder because they are the only two files of Spectral that run INSIDE OP25's
process: whatever OP25's licence (GPL v3) asks of code loaded into it, it asks of this folder and of nothing
outside it. The rest of Spectral only reads the JSON file the adapter writes.
"""
import time

FLCO_GROUP = 0x00            # Grp_V_Ch_Usr   (ETSI TS 102 361-2, the Full LC PDUs)
FLCO_UNIT = 0x03             # UU_V_Ch_Usr
FID_STANDARD = 0x00          # the Standardized Feature set ID; anything else is a manufacturer's
SO_EMERGENCY = 0x80          # service options bit 7
SO_PRIVACY = 0x40            # service options bit 6: the call says it is encrypted
HOLD = 4.0                   # seconds an open slot stays open with no fresh LC saying it is still clear.
#                              The LC comes round once a superframe (0.36 s), but a radio that also sends
#                              its talker alias or position takes turns with those, so the VOICE LC can be
#                              as rare as one in five: 1.8 s. Four seconds rides over one missed turn.
FADE = 6.0                   # seconds a closed slot keeps its label on the screen after the last word on it
MAX_CALLS = 40

IDLE, CLEAR, ENC, FOREIGN, WAIT = 'idle', 'clear', 'encrypted', 'not-standard', 'waiting'
PI_NEAR = 1.0                # a privacy header this close before a voice header belongs to the same call


def read_lc(buf):
    """The fields of a Full Link Control PDU that this is allowed to look at, or None if it is too short.

    Bytes 6 to 8 are the calling radio's address. THEY ARE NOT READ: see the note at the top. Bytes 3 to 5
    are the address called, which is a group in a group call and is read only then.
    """
    b = bytes(buf or b'')
    if len(b) < 6:
        return None
    flco = b[0] & 0x3F
    return {'pf': b[0] >> 7, 'flco': flco, 'fid': b[1], 'so': b[2],
            'dst': int.from_bytes(b[3:6], 'big') if flco == FLCO_GROUP else None}


def read_pi(buf):
    """A privacy header's algorithm and key numbers, as sent, or None. Shown on the screen; never used."""
    b = bytes(buf or b'')
    if len(b) < 3:
        return None
    return {'alg': b[0], 'key': b[2]}


class Slot:
    def __init__(self, n):
        self.n = n
        self.reset()

    def reset(self):
        self.state, self.why = IDLE, ''
        self.tg, self.kind, self.emergency = None, '', False
        self.fid, self.alg, self.key = None, None, None
        self.pi, self.pi_at = False, 0.0     # a privacy header has been seen for the call in progress
        self.own = None                      # what the last voice LC said for itself: clear, enc or foreign
        self.t0 = self.ok = self.seen = 0.0
        self.call = None                     # this slot's line in the list of calls, while it is going on

    def picture(self, now):
        return {'slot': self.n + 1, 'state': self.state, 'tg': self.tg, 'kind': self.kind,
                'emergency': self.emergency, 'why': self.why, 'alg': self.alg, 'key': self.key,
                'fid': self.fid, 'secs': round(max(0.0, now - self.t0)) if self.t0 else 0}


class Gate:
    """Two timeslots, the calls heard on them, and the mask that says which may be voiced."""

    def __init__(self, hold=HOLD, clock=time.time):
        self.hold, self.clock = float(hold), clock
        self.slots = [Slot(0), Slot(1)]
        self.calls, self.tally = [], {}
        self.cc, self.sync, self.heard = None, False, 0.0

    # ------------------------------------------------------------------ what arrives
    def lc(self, n, buf, now=None, where='header', cc=None):
        """A voice LC for slot n: from the voice header, or reassembled out of the speech (embedded).

        buf is the LC's nine information bytes (more may follow; they are not looked at). cc is the colour
        code of the burst it came in, if whoever framed it knows - it is not part of the LC.
        """
        now = self.clock() if now is None else now
        self.tick(now)                           # what is stale is forgotten BEFORE this is weighed against it
        s, f = self.slots[n & 1], read_lc(buf)
        self.sync, self.heard = True, now
        if cc is not None:
            self.cc = int(cc) & 0x0F
        if f is None:
            return
        s.seen = now                             # any LC at all means this slot's transmission is still going
        if f['flco'] not in (FLCO_GROUP, FLCO_UNIT):
            # Talker alias, position and the rest say nothing about whether the speech is clear, so they
            # neither open a slot nor close one. A MANUFACTURER'S one on a slot that is not open is worth a
            # label, though: it is usually the reason a busy channel stays silent here.
            if f['fid'] != FID_STANDARD and s.state in (IDLE, WAIT):
                self._set(s, FOREIGN, now, 'manufacturer-specific signalling (feature set 0x%02X) and no '
                                           'standard voice link control, so it stays closed' % f['fid'])
            return
        kind = 'group' if f['flco'] == FLCO_GROUP else 'unit'
        own = ('foreign' if f['fid'] != FID_STANDARD or f['pf'] else
               'enc' if f['so'] & SO_PRIVACY else 'clear')
        # A new call: a voice header says so; so does an LC on a slot that had nothing, an LC that names
        # somebody else, and an LC that has changed its mind about being clear with no header or terminator
        # heard in between - one radio answering another on the same group, differently. Both happened, so
        # they are two calls. (While a privacy header stands the LC's own view is not what decides, so a
        # change in it starts nothing.)
        new = (where == 'header' or s.state == IDLE or
               (s.kind != '' and (s.tg, s.kind) != (f['dst'], kind)) or
               (not s.pi and s.own is not None and s.own != own))
        if new:
            # A privacy header heard a moment ago belongs to the call that is starting, whichever of the two
            # arrived first; one from longer ago belonged to a call that is over.
            carry = (s.alg, s.key, s.pi_at) if s.pi and now - s.pi_at <= PI_NEAR else None
            self._end(s, now)
            s.reset()
            s.t0 = s.seen = now
            if carry:
                s.pi, (s.alg, s.key, s.pi_at) = True, carry
        elif not s.t0:
            s.t0 = now
        s.tg, s.kind, s.fid, s.own = f['dst'], kind, f['fid'], own
        s.emergency = bool(f['so'] & SO_EMERGENCY)
        if s.pi:
            self._set(s, ENC, now, 'the call says it is encrypted (privacy header%s)' % self._ids(s))
        elif f['fid'] != FID_STANDARD:
            self._set(s, FOREIGN, now, 'a manufacturer-specific call (feature set 0x%02X): where its privacy '
                                       'flag sits is not in the published standard, so it stays closed' % f['fid'])
        elif f['pf']:
            self._set(s, FOREIGN, now, 'its link control has the protect flag set, which the standard keeps '
                                       'in reserve and does not explain, so it stays closed')
        elif f['so'] & SO_PRIVACY:
            self._set(s, ENC, now, 'the call says it is encrypted (the privacy bit is set in its link control)')
        else:
            s.ok = now
            self._set(s, CLEAR, now, '')

    def pi(self, n, buf, now=None):
        """A privacy (PI) header for slot n. The call is encrypted, whatever else has been said."""
        now = self.clock() if now is None else now
        self.tick(now)
        s, f = self.slots[n & 1], read_pi(buf)
        self.sync, self.heard = True, now
        if s.t0 and not s.pi and now - s.t0 > PI_NEAR:
            # A privacy header comes at the START of a call. One that turns up well into a call that had not
            # sent one is the start of ANOTHER call, whose voice header was missed: the call before it ends
            # as what it was, and which group this new one is for is not known until an LC says.
            self._end(s, now)
            s.reset()
        s.pi, s.pi_at, s.seen = True, now, now
        if f:
            s.alg, s.key = f['alg'], f['key']
        if not s.t0:
            s.t0 = now
        self._set(s, ENC, now, 'the call says it is encrypted (privacy header%s)' % self._ids(s))

    def term(self, n, buf=None, now=None):
        """The terminator: the call on slot n is over, and the slot closes with it."""
        now = self.clock() if now is None else now
        s = self.slots[n & 1]
        self.sync, self.heard = True, now
        self._end(s, now)
        s.reset()

    def other(self, now=None):
        """Anything else OP25 framed (short LC, control blocks): proof of a signal, and nothing more."""
        self.sync, self.heard = True, (self.clock() if now is None else now)

    def timeout(self, now=None):
        """OP25 lost the signal. Whatever was open is closed."""
        now = self.clock() if now is None else now
        self.sync = False
        for s in self.slots:
            self._end(s, now)
            s.reset()

    def tick(self, now=None):
        """Time passing: an open slot nobody has re-confirmed closes by itself; a stale label fades.

        Every way in calls this first, and so does mask(), so nothing here depends on how often it is called:
        what a slot is allowed to remember is a matter of how long ago it was said, never of who asked when.
        """
        now = self.clock() if now is None else now
        for s in self.slots:
            if s.state == CLEAR and now - s.ok > self.hold:
                self._set(s, WAIT, now, 'no link control for %g s, so it closed until the call says what it is '
                                        'again' % self.hold)
            if s.state in (ENC, FOREIGN, WAIT) and now - s.seen > FADE:
                self._end(s, now)                # six seconds with not one word from this slot: that call
                s.reset()                        # is over, and what was known about it goes with it

    # ------------------------------------------------------------------ what comes out
    def mask(self, now=None):
        """OP25's slot mask: bit 0 voices timeslot 1, bit 1 voices timeslot 2. Only CLEAR slots are set.

        It ages the slots itself first, so a mask read late is still a mask that is true NOW.
        """
        self.tick(now)
        return sum(1 << s.n for s in self.slots if s.state == CLEAR)

    def picture(self, now=None):
        now = self.clock() if now is None else now
        calls = [{'t0': c['t0'], 'slot': c['slot'], 'tg': c['tg'], 'kind': c['kind'], 'what': c['what'],
                  'emergency': c['emergency'], 'live': 'end' not in c,
                  'dur': round(max(0.0, c.get('end', now) - c['t0']))} for c in self.calls[::-1]]
        # (the line with no group number is every unit-to-unit call together: see NO RADIO UNIT IDS)
        groups = sorted(({'tg': tg, 'clear': v['clear'], 'enc': v['enc'], 'other': v['other'],
                          'last': round(v['last'])} for tg, v in self.tally.items()),
                        key=lambda g: -g['last'])
        return {'slots': [s.picture(now) for s in self.slots], 'mask': self.mask(now), 'sync': self.sync,
                'cc': self.cc, 'calls': calls, 'groups': groups[:MAX_CALLS]}

    # ------------------------------------------------------------------ inside
    @staticmethod
    def _ids(s):
        return '' if s.alg is None else ': algorithm 0x%02X, key 0x%02X' % (s.alg, s.key)

    def _set(self, s, state, now, why):
        """Put a slot in a state, and keep the list of calls and the per-group tally in step with it."""
        s.state, s.why = state, why
        if state == WAIT:
            return                               # the same call gone quiet: nothing new to file
        label = {CLEAR: 'clear', ENC: 'enc'}.get(state, 'other')
        c = s.call
        if c is not None and (c['tg'], c['kind']) == (s.tg, s.kind):
            if c['what'] == label:
                return                           # the same call, saying the same thing again
            if label == 'enc' and s.pi:
                # The same call turned out not to be what its first LC looked like: its privacy header came
                # a moment after. That is ONE encrypted call - not a clear one followed by an encrypted one.
                self._count(c['tg'], c['what'], -1, now)
                c['what'] = label
                self._count(c['tg'], label, 1, now)
                return
        self._end(s, now)
        if not s.kind:
            return                               # a privacy header before any LC: nothing to file it under yet
        s.call = {'t0': round(s.t0 or now, 1), 'slot': s.n + 1, 'tg': s.tg, 'kind': s.kind, 'what': label,
                  'emergency': s.emergency}
        self.calls.append(s.call)
        self._count(s.tg, label, 1, now)
        del self.calls[:-MAX_CALLS]

    def _count(self, tg, label, by, now):
        v = self.tally.setdefault(tg, {'clear': 0, 'enc': 0, 'other': 0, 'last': now})
        v[label] = max(0, v[label] + by)
        v['last'] = now

    def _end(self, s, now):
        if s.call is not None:
            s.call['end'] = round(now, 1)
            s.call = None
