# SPDX-License-Identifier: GPL-3.0-or-later
"""fmtag: trackers - whether a tag is with its owner, and making a separated one beep.

TWO DIFFERENT THINGS, and it matters which is which.

ONE: IS IT WITH ITS OWNER? That is free, passive, and the radar is already hearing it. A tracker says so in
its own advertisement, and the state is the whole point - a tag sitting in somebody's bag with its owner
half a mile away is what a planted tracker looks like, and a tag whose owner is standing next to it is
somebody's keys. Reading it needs no new radio and transmits nothing.

TWO: MAKING ONE BEEP, OR RINGING THEM ALL. That is a Bluetooth LE connection and a write, so it TRANSMITS.
It generally only works on a tag that is already separated - but that is NOT OUR RULE AND NOT OUR GATE: the
accessory enforces it in its own firmware (draft s3.13.4), answering Invalid_command otherwise. This exists
because Apple and Google built it for exactly this: a stranger who finds a tracker that is not theirs is
meant to be able to make it audible.

WE USED TO REFUSE BEFORE ASKING, AND THAT WAS THE WRONG CALL. stephenbuildsstuff, 2 December 2026: "Remove the owner
nearby gate from ring all tags. If a stalker is nearby and you're trying to detect their planted tag it
becomes useless." He is right about the threat model, which is the thing that matters: a tag planted on you
by somebody who then STAYS NEAR YOU - following you, sitting in the next room, parked outside - hears its
owner continuously and so never leaves near-owner state. Refusing to even try on that basis put our own
gate precisely across the case the feature is for. So the owner-state check is gone from can_beep: we try,
the TAG answers, and its answer is reported in its own words. likely_refusal() warns you what it will
probably say, and warns you only - nothing in this module consults it to decide anything.

What that does NOT do is make such a tag beep. The firmware rule is still there. So this changes WHO SAYS
NO - the tag rather than our guess about the tag - and not whether it sounds. Worth doing anyway: it is an
answer off the device instead of an assumption, it costs one connection, and whether every tracker in the
wild really enforces the rule is a question for measurement rather than for assumption.

RINGING THEM ALL WAS REFUSED HERE AT FIRST, AND THAT WAS WRONG. The argument was that a sweep is the
BLESpam line. It is not, on three counts. BLESpam fires pairing popups at BYSTANDERS' OWN PHONES, with no
sanctioned mechanism and no purpose; this uses the mechanism built for precisely this job, against tags
whose owner is by definition absent - that is what separated MEANS - for the purpose it was built for. And
the workflow argument settles it: if something has been planted on you, YOU DO NOT KNOW WHICH ONE IT IS.
One at a time is fine when there are two. In a car park with six, sweeping is how you find the thing, and
that is how Apple's own "Items Detected Near You" works. stephenbuildsstuff, 2 December 2026: "The point of being able
to beep tags that aren't yours is to locate potential AirTags that have been planted on you. That is
necessary."

So ring_all exists, and the rails on it are the ones that are real rather than squeamish: trackers only
(something that does not advertise as one is not touched), STRONGEST FIRST because the one on you is
probably the closest, ONE AT A TIME so you can tell which you are hearing, a cap, a stop you can hit the
moment you hear it, ignored tags skipped - that is how you keep your OWN tags out of a sweep - and every
ring in the transmit log. Owner state is not one of the rails any more; see above.

================================================================================ THE ADVERTISEMENTS

APPLE FIND MY (AirTags, and every Apple device). Manufacturer-specific data, company 0x004C, then Apple's
own type-length-value list; type 0x12 is Find My. Heinrich, Bialas, Hollick and Classen, "Who Can Find My
Devices?", PETS 2021 (popets-2021-0045), Table 2, gives the SEPARATED advertisement byte for byte: the type
byte 0x12, a length byte of 25, then a status byte, 22 bytes of public key, a byte carrying the remaining
key bits, and a hint byte. The key rotates every 15 minutes, with the address.

That paper does NOT describe what a tag sends while its owner is nearby, and it does not give the status
byte's bits. So those were MEASURED on this kit, 2 December 2026, against the devices around it - which is
stephenbuildsstuff's rule of 1 Dec: work it out rather than quote something unverifiable.

  * 100 Find My advertisements in 75 seconds, from 7 different random addresses, and EVERY ONE declared a
    length of 2 - the near-owner form. Nothing within range was separated, which is the ordinary state of
    the world and is why the separated form is still read from the paper rather than from the air.
  * In that 2-byte form the first byte was 0x00 every single time, and the second was 0x03 or 0x00.
  * WHICH CORRECTS SOMETHING THIS KIT WAS SAYING. The details pane read the top two bits of the first byte
    as the battery level for both forms, so every Apple device near its owner was reported as "battery
    full" - a number read off a byte that does not carry it. The short form has no battery field, and this
    module returns None for it rather than inventing one. The battery is only in the separated form.

THE APPLE/GOOGLE SPEC (newer third-party trackers, and Google's own). draft-ledvina-apple-google-unwanted-
trackers-03, "Detecting Unwanted Location Trackers", Ledvina and Detwiler of Apple with Eddinger and
Polatkan of Google, 25 June 2026 - an Internet-Draft, informational, not standards track, and the current
version of the four. Section 3.4.2, Table 1: service data for 16-bit UUID 0xFCB2, whose value is a network
ID byte, then a byte whose LEAST SIGNIFICANT BIT is the near-owner bit (Section 3.9, Table 3: 1 near its
owner, 0 separated) with seven reserved bits, then up to 22 bytes the maker may use. The address and that
payload rotate together: every 15 minutes near the owner, every 24 hours separated (3.5.1). Separated means
more than 30 minutes apart (3.4.4). Nothing like it was in range here, so the parsing below is from the
draft and the tests are built from the draft's own layout.

================================================================================ THE BEEP

All of this is from the same draft, Sections 3.11 to 3.13.4, and none of it is guessed:

  * the accessory must accept at least one UNENCRYPTED non-owner connection as a peripheral (3.2.2), so
    there is no pairing and no bond;
  * primary service 15190001-12F4-C226-88ED-2AC5579F2A85, characteristic 8E0C0001-1D68-FB92-BF61-
    48377421680E (3.11), least significant octet first (3.11.1);
  * write Sound_Start 0x0300 or Sound_Stop 0x0301, no operands; the accessory answers with an indication,
    Command_Response 0x0302 carrying the opcode it is answering and a status, and Sound_Completed 0x0303
    when the noise stops (Table 18);
  * Sound_Start and Sound_Stop "SHALL only be available to the platform when the accessory is in the
    separated state" (3.13.4) - anything else is Invalid_command;
  * the sound lasts at least 5 and at most 30 seconds, 12 recommended (3.13.4.1), and the accessory itself
    decides, so there is nothing to set;
  * and while it is at it, the same characteristic answers Get_Battery_Level 0x000C and the rest of the
    accessory information set, also separated-state only (3.12.1).

AIRTAGS ARE NOT THIS. An AirTag speaks Apple's own MFi Find My Network Accessory Protocol, whose non-owner
service UUID, characteristic and opcode are in a document we cannot cite. AIRTAG_* below is left empty on
purpose: it gets filled in from a measurement against a tag in stephenbuildsstuff's hand, and until then this module
says it cannot beep an AirTag rather than firing a guessed write at somebody's property.

A CANDIDATE IS NOT A MEASUREMENT, and that distinction is the whole reason AIRTAG_* is still empty while
CANDIDATES has grown. We now have a strong hypothesis for the AirTag sound - one byte, 0xAF, to the
write-only 7dfc9001 - and it is strong for two reasons that arrived independently: this kit's own read of a
separated tag found that characteristic sitting beside the control point, and a GPL-3.0 project that
demonstrably rings AirTags writes precisely that byte to precisely it. Both are reasons to SPEND A WRITE on
it. Neither is a reason to ship it as a constant, because nobody here has yet watched a tag make a noise.
Reading somebody else's working implementation tells you what they send, not what the tag does with it.

================================================================================ HOW IT TALKS

Through BlueZ's own D-Bus interface, which needs no new package on this kit (dbus-python is already there)
and no root: the policy in /usr/share/dbus-1/system.d/bluetooth.conf lets any user send to org.bluez, and
the kit's own user is in the bluetooth group. Indications are read back off the characteristic's `Value`
property after StartNotify, so this needs no GLib main loop inside the page server.

Everything BlueZ does sits behind the Gatt class below, so the tests drive the whole sequence - including
every refusal - against a stand-in rather than against somebody's tracker.
"""
import time

# ------------------------------------------------------------------------------------ the advertisements
APPLE_CID = 0x004C
OF_TYPE = 0x12                       # Apple's Find My message
OF_SEPARATED_LEN = 25                # PETS 2021 Table 2: the separated form's own length byte
OF_NEAR_LEN = 2                      # measured on this kit, 2 Dec 2026: the near-owner form
UT_UUID = 0xFCB2                     # the Apple/Google draft's service data UUID
BATTERY = ('full', 'medium', 'low', 'critically low')
KEY_ROTATES_MIN = 15                 # PETS 2021 s6.2 / the draft s3.5.1, near its owner
SEPARATED_AFTER_MIN = 30             # the draft s3.4.4


class Refused(Exception):
    """Something this module will not do, with the reason in the message."""


def find_my(av):
    """Apple's type-0x12 payload (the bytes after its type and length) to what it actually says.

    `state` is 'separated', 'near-owner' or 'unknown'. `battery` is None unless the advertisement is the
    separated form, which is the only one carrying it - see the note at the top about what this corrects.
    """
    av = bytes(av or b'')
    n = len(av)
    out = {'proto': 'find-my', 'bytes': n, 'state': 'unknown', 'battery': None, 'battery_word': '',
           'status': av[0] if n else None, 'separated': None}
    if n >= 20:                       # the separated form: 25 bytes, and a longer one is still that form
        out.update(state='separated', separated=True, battery=av[0] >> 6 & 3,
                   battery_word=BATTERY[av[0] >> 6 & 3], keybits=av[22] if n > 22 else None,
                   hint=av[23] if n > 23 else None)
    elif n:                           # the near-owner form: measured at 2 bytes, no battery field in it
        out.update(state='near-owner', separated=False)
    return out


def ut_advert(sd):
    """The Apple/Google draft's 0xFCB2 service data (the bytes after the UUID) to what it says.

    Table 1: byte 0 is the network ID, byte 1's least significant bit is the near-owner bit, and anything
    after that is the maker's own. Section 3.9: that bit is 1 near its owner and 0 separated.
    """
    sd = bytes(sd or b'')
    if len(sd) < 2:
        return None
    near = bool(sd[1] & 1)
    return {'proto': 'unwanted-tracker', 'bytes': len(sd), 'network_id': sd[0],
            'state': 'near-owner' if near else 'separated', 'separated': not near,
            'battery': None, 'battery_word': '',          # the draft keeps the battery in GATT, not the advert
            'reserved': sd[1] >> 1, 'payload': sd[2:].hex()}


def read_advert(fields):
    """[(ad type, value), ...] from one advertisement to the tracker it is, or None.

    Both protocols in one place, because the screen wants one answer: is this a tracker, and is it with its
    owner. The Apple one wins if a device somehow sends both, because that is the one we have measured.
    """
    out = None
    for t, v in fields or ():
        v = bytes(v or b'')
        if t == 0xFF and len(v) >= 3 and int.from_bytes(v[:2], 'little') == APPLE_CID:
            a, j = v[2:], 0
            while j + 1 < len(a):
                at, al = a[j], a[j + 1]
                if at == OF_TYPE:
                    return find_my(a[j + 2:j + 2 + al])
                j += 2 + al
        elif t == 0x16 and len(v) >= 2 and int.from_bytes(v[:2], 'little') == UT_UUID:
            out = out or ut_advert(v[2:])
    return out


def words(r):
    """One line for the screen from a reading."""
    if not r:
        return ''
    if r['state'] == 'separated':
        s = 'SEPARATED from its owner'
        if r.get('battery_word'):
            s += ', battery %s (as the tag says)' % r['battery_word']
        return s
    if r['state'] == 'near-owner':
        return 'with its owner'
    return 'a tracker, but it did not say which state'


# -------------------------------------------------------------------------------------------- the beep
# Every value here is from draft-ledvina-apple-google-unwanted-trackers-03. Nothing is guessed.
UT_SERVICE = '15190001-12f4-c226-88ed-2ac5579f2a85'
UT_CHAR = '8e0c0001-1d68-fb92-bf61-48377421680e'
OP_SOUND_START = 0x0300
OP_SOUND_STOP = 0x0301
OP_COMMAND_RESPONSE = 0x0302
OP_SOUND_COMPLETED = 0x0303
OP_GET_IDENTIFIER = 0x0404
OP_GET_BATTERY_LEVEL = 0x000C
OP_GET_MODEL_NAME = 0x0005
OP_GET_MANUFACTURER = 0x0004
OP_GET_CAPABILITIES = 0x0008
RESPONSE_OFFSET = 0x0800             # s3.12.1: an information response is its request plus 0x0800
STATUS = {0x0000: 'it did it', 0x0001: 'it is in the wrong state for that',
          0x0002: 'its configuration does not allow that', 0x0003: 'the command was the wrong length',
          0x0004: 'a value in the command was wrong', 0xFFFF: 'it does not support that command'}
SECS_MIN, SECS_MAX, SECS_TYPICAL = 5, 30, 12       # s3.13.4.1: the accessory decides, within these
# s3.12.1 Table 4: the information requests are 0x0003 to 0x000D and each answer is its request plus
# 0x0800. Spelled out rather than treated as "anything above 0x0800", so a stray opcode is reported as one
# we do not read instead of being accepted as an answer to a question nobody asked.
INFO_REQUESTS = tuple(range(0x0003, 0x000E))
INFO_RESPONSES = tuple(r + RESPONSE_OFFSET for r in INFO_REQUESTS) + (OP_GET_IDENTIFIER + 1,)
CONNECT_SECS = 20
# Apple's own protocol for AirTags. Deliberately empty: see the note at the top. Nothing below fills these
# in; only a measurement against a tag the operator owns does.
AIRTAG_SERVICE = ''
AIRTAG_CHAR = ''
AIRTAG_SOUND_START = None
# CANDIDATE characteristics, in the order worth trying, for `digi-tagprobe shot --chars`. Both are on the
# vendor service 7dfc9000-7d1c-4951-86aa-8d9728f8d66c, and both are OURS, from `look` on a separated tag:
# 7dfc9001 is write-only, 7dfc9003 is read/write/indicate. 9001 comes first now because the one third-party
# implementation we can read writes to it; 9003 is the one whose reachability we measured. Naming them here
# so the operator passes a documented pair rather than a UUID typed from memory - it is NOT a default, and
# nothing writes to either without --chars and --yes.
AIRTAG_CHAR_CANDIDATES = ('7dfc9001-7d1c-4951-86aa-8d9728f8d66c',
                          '7dfc9003-7d1c-4951-86aa-8d9728f8d66c')


def op_bytes(op, operand=b''):
    """An opcode on the wire: two bytes, least significant first (s3.11.1), then any operand."""
    return bytes((op & 0xFF, (op >> 8) & 0xFF)) + bytes(operand)


def read_op(data):
    """The opcode at the front of something the accessory sent, or None."""
    data = bytes(data or b'')
    return int.from_bytes(data[:2], 'little') if len(data) >= 2 else None


def read_response(data):
    """One indication to what it means."""
    data = bytes(data or b'')
    op = read_op(data)
    if op is None:
        return None
    if op == OP_COMMAND_RESPONSE and len(data) >= 4:
        answering = int.from_bytes(data[2:4], 'little')
        status = int.from_bytes(data[4:6], 'little') if len(data) >= 6 else None
        return {'op': op, 'kind': 'response', 'answering': answering, 'status': status,
                'ok': status == 0x0000,
                'words': STATUS.get(status, 'it answered with status 0x%04X' % (status or 0))}
    if op == OP_SOUND_COMPLETED:
        return {'op': op, 'kind': 'completed', 'ok': True, 'words': 'the sound finished'}
    if op in INFO_RESPONSES:
        return {'op': op, 'kind': 'info', 'asked': op - RESPONSE_OFFSET, 'value': data[2:],
                'ok': True, 'words': 'it answered with %d byte%s'
                % (len(data) - 2, '' if len(data) == 3 else 's')}
    return {'op': op, 'kind': 'other', 'ok': False, 'words': 'an opcode we do not read: 0x%04X' % op}


class Gatt:
    """What this module needs from BlueZ. The real one is DbusGatt; the tests pass their own."""

    def seen(self):
        """{address: {'name', 'rssi', 'uuids', 'connected', 'advert': [(ad type, bytes)]}} - what BlueZ holds."""
        raise NotImplementedError

    def connect(self, addr, secs=CONNECT_SECS):
        raise NotImplementedError

    def disconnect(self, addr):
        raise NotImplementedError

    def chars(self, addr):
        """{characteristic uuid: an opaque handle} once connected and services are resolved."""
        raise NotImplementedError

    def tree(self, addr):
        """Everything the device exposes, for looking at a tag whose protocol is not published:
        {service uuid: {'primary': bool, 'chars': {char uuid: {'flags': [...], 'handle': ...}}}}."""
        raise NotImplementedError

    def write(self, addr, char, data):
        raise NotImplementedError

    def notify(self, addr, char, on=True):
        raise NotImplementedError

    def value(self, addr, char):
        """The characteristic's last notified value, which is where an indication lands."""
        raise NotImplementedError


class DbusGatt(Gatt):
    """The real one: BlueZ over D-Bus. dbus-python is already on the kit and no root is needed.

    BlueZ only knows about a device it has seen, so a discovery has to be running for `seen` to have
    anything in it - which is why start() sets a LE-only discovery filter and begins one. That fights the
    radar's own raw-HCI scan, so whoever calls this stops the radar first.
    """

    def __init__(self, adapter='hci0'):
        import dbus                                     # imported here so this module loads anywhere
        self.dbus = dbus
        self.bus = dbus.SystemBus()
        self.path = '/org/bluez/' + adapter
        self.om = dbus.Interface(self.bus.get_object('org.bluez', '/'),
                                 'org.freedesktop.DBus.ObjectManager')
        self.discovering = False

    def _iface(self, path, name):
        return self.dbus.Interface(self.bus.get_object('org.bluez', path), name)

    def _props(self, path):
        return self._iface(path, 'org.freedesktop.DBus.Properties')

    def start(self, le_only=True):
        a = self._iface(self.path, 'org.bluez.Adapter1')
        if le_only:
            a.SetDiscoveryFilter({'Transport': 'le', 'DuplicateData': True})
        try:
            a.StartDiscovery()
            self.discovering = True
        except self.dbus.DBusException as exc:
            if 'InProgress' not in str(exc):
                raise Refused('the Bluetooth discovery would not start: %s' % str(exc)[:90])
            self.discovering = True

    def stop(self):
        if not self.discovering:
            return
        try:
            self._iface(self.path, 'org.bluez.Adapter1').StopDiscovery()
        except self.dbus.DBusException:
            pass
        self.discovering = False

    def _objects(self):
        return self.om.GetManagedObjects()

    @staticmethod
    def _advert(d):
        """BlueZ hands the advertisement back already split up, so put it back into (ad type, bytes) pairs:
        manufacturer data as 0xFF with the company id in front, service data as 0x16 with the UUID."""
        out = []
        for cid, val in (d.get('ManufacturerData') or {}).items():
            out.append((0xFF, bytes((int(cid) & 0xFF, (int(cid) >> 8) & 0xFF)) + bytes(bytearray(val))))
        for uuid, val in (d.get('ServiceData') or {}).items():
            u = str(uuid)
            try:                                        # BlueZ gives the full 128-bit form of a 16-bit UUID
                short = int(u.split('-')[0][-4:], 16)
            except ValueError:
                continue
            out.append((0x16, bytes((short & 0xFF, (short >> 8) & 0xFF)) + bytes(bytearray(val))))
        return out

    def seen(self):
        out = {}
        for path, ifs in self._objects().items():
            d = ifs.get('org.bluez.Device1')
            if not d or not str(path).startswith(self.path + '/'):
                continue
            addr = str(d.get('Address', '')).lower()
            if not addr:
                continue
            out[addr] = {'path': str(path), 'name': str(d.get('Name', '') or d.get('Alias', '') or ''),
                         'rssi': int(d['RSSI']) if d.get('RSSI') is not None else None,
                         'uuids': [str(u).lower() for u in (d.get('UUIDs') or ())],
                         'connected': bool(d.get('Connected')),
                         'resolved': bool(d.get('ServicesResolved')),
                         'advert': self._advert(d)}
        return out

    def _path(self, addr):
        d = self.seen().get(str(addr).lower())
        if d is None:
            raise Refused('that tag is not in range any more')
        return d['path']

    def connect(self, addr, secs=CONNECT_SECS):
        p = self._path(addr)
        try:
            self._iface(p, 'org.bluez.Device1').Connect(timeout=secs + 5)
        except self.dbus.DBusException as exc:
            raise Refused('it would not accept a connection: %s' % str(exc).split(':')[-1].strip()[:80])
        end = time.time() + secs                        # services have to resolve before there is anything to write
        while time.time() < end:
            if bool(self._props(p).Get('org.bluez.Device1', 'ServicesResolved')):
                return
            time.sleep(0.3)
        raise Refused('it connected but never told us what services it has')

    def disconnect(self, addr):
        try:
            self._iface(self._path(addr), 'org.bluez.Device1').Disconnect()
        except (self.dbus.DBusException, Refused):
            pass

    def chars(self, addr):
        base = self._path(addr) + '/'
        out = {}
        for path, ifs in self._objects().items():
            c = ifs.get('org.bluez.GattCharacteristic1')
            if c and str(path).startswith(base):
                out[str(c.get('UUID', '')).lower()] = str(path)
        return out

    def tree(self, addr):
        base = self._path(addr) + '/'
        objs = self._objects()
        svcs = {}
        for path, ifs in objs.items():
            sv = ifs.get('org.bluez.GattService1')
            if sv and str(path).startswith(base):
                svcs[str(path)] = {'uuid': str(sv.get('UUID', '')).lower(),
                                   'primary': bool(sv.get('Primary')), 'chars': {}}
        for path, ifs in objs.items():
            c = ifs.get('org.bluez.GattCharacteristic1')
            if not c:
                continue
            owner = str(c.get('Service', ''))
            if owner in svcs:
                svcs[owner]['chars'][str(c.get('UUID', '')).lower()] = {
                    'flags': [str(f) for f in (c.get('Flags') or ())], 'handle': str(path)}
        return {v['uuid']: {'primary': v['primary'], 'chars': v['chars']} for v in svcs.values()}

    def write(self, addr, char, data):
        p = self.chars(addr).get(str(char).lower())
        if not p:
            raise Refused('it has no such characteristic')
        try:
            self._iface(p, 'org.bluez.GattCharacteristic1').WriteValue(
                [self.dbus.Byte(b) for b in bytes(data)], {'type': 'request'})
        except self.dbus.DBusException as exc:
            raise Refused('the write was refused: %s' % str(exc).split(':')[-1].strip()[:80])

    def notify(self, addr, char, on=True):
        p = self.chars(addr).get(str(char).lower())
        if not p:
            return
        i = self._iface(p, 'org.bluez.GattCharacteristic1')
        try:
            i.StartNotify() if on else i.StopNotify()
        except self.dbus.DBusException:
            pass                                        # already on, or already off: neither is a problem

    def value(self, addr, char):
        p = self.chars(addr).get(str(char).lower())
        if not p:
            return b''
        try:
            return bytes(bytearray(self._props(p).Get('org.bluez.GattCharacteristic1', 'Value')))
        except self.dbus.DBusException:
            return b''


def _wait_for(gatt, addr, char, want, secs, step=0.25, now=time.time):
    """Poll the characteristic's Value for one of `want` opcodes. BlueZ keeps the last indication there, so
    this needs no main loop - which matters, because this runs inside the page server."""
    end, last = now() + secs, None
    while now() < end:
        v = gatt.value(addr, char)
        r = read_response(v)
        if r and r['op'] in want and v != last:
            return r
        last = v
        time.sleep(step)
    return None


def kind_of(advert):
    """'ut' for a tracker built to the Apple/Google draft, 'find-my' for Apple's own, else ''."""
    r = read_advert(advert)
    return '' if not r else ('ut' if r['proto'] == 'unwanted-tracker' else 'find-my')


def _reading(dev):
    r = read_advert((dev or {}).get('advert') or ())
    if r:
        return r
    uuids = [str(u).lower() for u in (dev or {}).get('uuids') or ()]
    return {'proto': 'unwanted-tracker', 'state': 'unknown', 'separated': None} if UT_SERVICE in uuids else None


def can_beep(dev):
    """Why this kit CANNOT EVEN TRY to ring this device, or None.

    Two reasons left, and both are about us rather than about the tag: it is not a tracker, so there is
    nothing to write to; or it is an AirTag, whose write is not published and has not been measured, so we
    do not know what to send.

    THE OWNER-STATE GATE USED TO BE HERE AND IT IS GONE. stephenbuildsstuff, 2 December 2026: "Remove the owner nearby
    gate from ring all tags. If a stalker is nearby and you're trying to detect their planted tag it
    becomes useless." He is right about the threat model - a tag planted by someone who then stays near
    you never enters the separated state at all, which is precisely the blind spot in every
    unwanted-tracker scheme including Apple's own.

    What removing it does NOT do is make such a tag beep. The separated-state rule is enforced by the
    ACCESSORY, in its firmware: draft s3.13.4, "Sound_Start and Sound_Stop SHALL only be available to the
    platform when the accessory is in the separated state", and anything else answers Invalid_command. So
    this changes who says no, not whether it sounds. That is still worth doing: it is the tag's answer
    rather than our guess, it costs one connection and a two-byte write, and whether every tracker in the
    wild really enforces it is a question for measurement and not for assumption. See likely_refusal().
    """
    r = _reading(dev)
    if not r:
        return 'that is not a tracker, as far as its advertisement says'
    if r['proto'] == 'find-my':
        return ('an AirTag speaks Apple’s own protocol, and the write that beeps it is not published - '
                'it has to be measured against a tag in your hand first, and it has not been yet')
    return None


def likely_refusal(dev):
    """What the TAG will probably say, or None. Advisory: it never stops an attempt.

    A tag with its owner nearby answers Invalid_command (s3.13.4). Saying so before the attempt is honest;
    refusing to make the attempt would be us deciding for the tag, and in the one case that matters most -
    somebody standing next to the tag they planted on you - that decision is exactly wrong.
    """
    r = _reading(dev)
    if not r:
        return None
    if r.get('separated') is False:
        return ('it says it is WITH ITS OWNER, so it will probably refuse - the tag enforces that, not us. '
                'Worth trying anyway if you think someone nearby planted it')
    if r.get('separated') is None:
        return 'it has not said which state it is in, so it may refuse'
    return None


def beep(gatt, addr, stop=False, secs=None, log=None):
    """Make ONE tracker play its sound, or stop it. Returns what happened, in words.

    One address, every time. There is no list form of this function on purpose.

    The tag may well say no - it is meant to, unless it is separated - and that answer is returned rather
    than guessed at beforehand. See can_beep for why that is the right way round.
    """
    addr = str(addr or '').lower()
    if not addr:
        raise Refused('no tag was chosen')
    seen = gatt.seen()
    dev = seen.get(addr)
    if dev is None:
        raise Refused('that tag is not in range any more')
    why = can_beep(dev)
    if why:
        raise Refused(why)
    opened = not dev.get('connected')
    if opened:
        gatt.connect(addr, CONNECT_SECS)
    try:
        chars = {str(k).lower(): v for k, v in (gatt.chars(addr) or {}).items()}
        if UT_CHAR not in chars:
            raise Refused('it has no non-owner control point, so there is nothing to write to '
                          '(the service the spec asks for is not there)')
        gatt.notify(addr, UT_CHAR, True)
        op = OP_SOUND_STOP if stop else OP_SOUND_START
        gatt.write(addr, UT_CHAR, op_bytes(op))
        r = _wait_for(gatt, addr, UT_CHAR, (OP_COMMAND_RESPONSE, OP_SOUND_COMPLETED), 4.0)
        if log:
            log('tag-sound', 2440.0, 'Bluetooth LE: %s to %s (the connection hops across 2402-2480 MHz)'
                % ('Sound_Stop' if stop else 'Sound_Start', addr[-5:]), None, None)
        if r is None:
            return {'ok': False, 'words': 'it took the command but said nothing back', 'sent': op}
        if r['kind'] == 'response' and not r['ok']:
            return {'ok': False, 'words': 'it refused: %s' % r['words'], 'sent': op, 'status': r.get('status')}
        return {'ok': True, 'sent': op, 'status': r.get('status'),
                'words': ('it stopped' if stop else
                          'it is beeping - the tag decides how long, between %d and %d seconds (%d is the '
                          'recommended one)' % (SECS_MIN, SECS_MAX, SECS_TYPICAL))}
    finally:
        try:
            gatt.notify(addr, UT_CHAR, False)
        except Exception:
            pass
        if opened:
            try:
                gatt.disconnect(addr)
            except Exception:
                pass


# ------------------------------------------------- looking at a tag whose protocol is not published
# This is the half that CANNOT come out of a document, so it comes off a tag in the operator's own hand.
# Two tools, and they are deliberately separate: one only looks, and one writes a short, named list.
#
# A standard service or characteristic is not what we are after - the control point will be on a vendor
# service, writable, and able to answer. GENERIC is what to ignore.
GENERIC = ('1800', '1801', '180a', '180f', '1805', '1812', '1813', 'fe59')   # GAP, GATT, info, battery, time, HID, DFU
WRITABLE = ('write', 'write-without-response', 'authenticated-signed-writes', 'reliable-write')
ANSWERS = ('notify', 'indicate')
MAX_PROBE = 16                       # a named list, never a sweep: 65536 opcodes is not a measurement
PROBE_GAP = 1.5                      # seconds between writes, so an answer is attributable to one of them


def short_uuid(u):
    """A 16-bit UUID's four hex digits if that is what it is, else ''. BlueZ gives everything in 128-bit."""
    u = str(u or '').lower()
    return u[4:8] if u.endswith('-0000-1000-8000-00805f9b34fb') and len(u) == 36 else ''


def describe(gatt, addr):
    """Everything a tag exposes, and which characteristic looks like a control point. READS ONLY.

    Nothing is written. This is the step that has to come first on a protocol nobody published: look at
    what is actually there before putting a single byte into it.
    """
    addr = str(addr or '').lower()
    dev = (gatt.seen() or {}).get(addr)
    if dev is None:
        raise Refused('that tag is not in range any more')
    opened = not dev.get('connected')
    if opened:
        gatt.connect(addr, CONNECT_SECS)
    try:
        tree = gatt.tree(addr) or {}
        out = {'addr': addr, 'rssi': dev.get('rssi'), 'name': dev.get('name') or '',
               'advert': read_advert(dev.get('advert') or ()), 'services': [], 'candidates': []}
        for su, sv in sorted(tree.items()):
            s16 = short_uuid(su)
            svc = {'uuid': su, 'short': s16, 'primary': sv.get('primary'), 'generic': s16 in GENERIC,
                   'chars': []}
            for cu, c in sorted((sv.get('chars') or {}).items()):
                flags = [f.lower() for f in c.get('flags') or ()]
                ch = {'uuid': cu, 'short': short_uuid(cu), 'flags': flags,
                      'writable': any(f in WRITABLE for f in flags),
                      'answers': any(f in ANSWERS for f in flags)}
                svc['chars'].append(ch)
                # The control point we are looking for: on a vendor service, writable, and able to answer.
                if not svc['generic'] and ch['writable'] and ch['answers']:
                    out['candidates'].append({'service': su, 'char': cu, 'flags': flags,
                                              'known': cu == UT_CHAR})
            out['services'].append(svc)
        return out
    finally:
        if opened:
            try:
                gatt.disconnect(addr)
            except Exception:
                pass


# The opcodes worth trying first, and WHY - this is a hypothesis, not a guess out of the air. The
# Apple/Google draft grew out of Apple's own accessory protocol, so the draft's own non-owner opcodes are
# the best-founded thing to try on an Apple tag. Each entry says what it is and what a success looks like.
# MEASURED on stephenbuildsstuff's own AirTag, 2 December 2026, and it is what the second half of this list is for:
# Sound_Start as the draft writes it - 0x0300, which goes on the wire LSB-first as 00 03 - reached
# 7dfc9003 on a separated AirTag over an unpaired, unencrypted connection and came back ATT 0x0E,
# "Unlikely Error". NOT 0x05 (Insufficient Authentication) and NOT 0x0F (Insufficient Encryption): the tag
# let a non-owner all the way in, read the payload and declined it. So the characteristic is reachable and
# the OPCODE is wrong - which is the expected answer for Apple's own protocol, and the first hard fact we
# have about it.
#
# ALSO READ, 16 December 2026, and it is why 0xAF is now first: ckcr4lyf/airhorn-riscv (GPL-3.0,
# main/main.c) rings a real AirTag from an ESP32-C3 by writing a single byte 0xAF to
# 7dfc9001-7d1c-4951-86aa-8d9728f8d66c on service 7dfc9000-…, write-with-response and
# ESP_GATT_AUTH_REQ_NONE. Two things make that worth a slot rather than worth ignoring: the characteristic
# is the write-only one OUR OWN `look` found beside 7dfc9003, which we had already reasoned was half of a
# split command/response pair; and its unpaired, unauthenticated path is the same one our ATT 0x0E proved
# an AirTag leaves open to a stranger. It is still only a candidate - see the note at the top of the file.
#
# Every entry below carries the reason it is worth a write. That is the whole discipline: a candidate with
# no reason is a fishing trip, and this writes at somebody's property. A raw bytes payload may stand in
# place of an opcode where the HYPOTHESIS IS ABOUT THE ENCODING rather than about the number.
CANDIDATES = (
    (b'\xaf', 'one byte, 0xAF, and the best-founded payload in this list - but still A CANDIDATE AND NOT A '
              'MEASUREMENT. Two independent things point at it. Ours: `look` found a WRITE-ONLY 7dfc9001 '
              'beside the read/write/indicate 7dfc9003 on the same vendor service, and a command channel '
              'split from its response channel is a common control-point shape. Theirs: the GPL-3.0 project '
              'ckcr4lyf/airhorn-riscv (main/main.c, read 16 December 2026) makes a real AirTag sound by '
              'writing exactly this one byte to exactly that characteristic - write-with-response, '
              'ESP_GATT_AUTH_REQ_NONE, no pairing - which is the same unpaired non-owner path our own ATT '
              '0x0E already proved is open. WE HAVE NOT VERIFIED THE NUMBER, hence a candidate: it stays '
              'out of AIRTAG_SOUND_START until a tag of the operator’s own answers it'),
    (b'\x03\x00', 'the same opcode the other way round on the wire. The draft MANDATES least-significant '
                   'octet first (s3.11.1) for the open spec; Apple’s own protocol is under no obligation '
                   'to agree, and byte order is the cheapest thing in the world to be wrong about'),
    (b'\x03', 'one byte, 0x03. An MFi control point commonly takes a single command id, and 0x03 is the '
              'draft’s sound command with the high byte that may not exist dropped. The 0xAF candidate '
              'above is a one-byte write too, which makes the SHAPE more likely than it looked'),
    (b'\x03\x00\x00\x00', 'the draft’s LSB-first form with a two-byte length of zero after it, which is '
                            'the other common control-point shape: command, then how much follows'),
    (OP_SOUND_START, 'Sound_Start, as the Apple/Google draft defines it - the draft came out of Apple’s '
                     'own accessory protocol, so it was the first thing to try, and not a guess. MEASURED: '
                     'this one answers ATT 0x0E on an AirTag. Kept for the record but moved DOWN the list '
                     'behind the untested hypotheses, because re-measuring a known negative spends one of '
                     'the three slots the ten-second window actually gives us'),
    (OP_SOUND_STOP, 'Sound_Stop, the same source. Worth a write of its own: a tag that is not sounding may '
                    'answer a stop differently from a start, and either answer identifies the protocol'),
    (OP_GET_MODEL_NAME, 'Get_Model_Name - harmless, and an answer proves the control point is right even '
                        'if the sound opcode is not'),
    (OP_GET_MANUFACTURER, 'Get_Manufacturer_Name, the same idea'),
    (OP_GET_BATTERY_LEVEL, 'Get_Battery_Level, the same idea'),
    (OP_GET_CAPABILITIES, 'Get_Accessory_Capabilities - its bit 0 is "supports play sound", so an answer '
                          'here says whether the sound is there to be found at all'),
    (OP_GET_IDENTIFIER, 'Get_Identifier - the draft’s own identify command, and the one most likely to be '
                        'answered by an accessory that will not make a noise for a stranger'),
)


def try_opcodes(gatt, addr, char, ops=None, gap=PROBE_GAP, log=None):
    """Write a SHORT, NAMED list of opcodes to one characteristic and report what each one answered.

    THIS WRITES, so it is for a tag the operator owns and is holding. The rails are the point:

      * the list is passed in or is CANDIDATES - at most MAX_PROBE of them. There is no form of this that
        walks a range, because trying 65536 opcodes at a device is not a measurement, it is a flood;
      * one write at a time, with a gap, so an answer belongs to a known write;
      * it stops at the first opcode the tag accepts, because that is the answer;
      * every write goes in the transmit log, the same as any other emission.

    A WRITE THE TAG REFUSES IS A RESULT, NOT AN ABORT. The first version let a refusal unwind the whole
    run, so one connection to an AirTag reported on one candidate out of six and threw the rest of the
    shot away - which matters here more than usual, because the tag gives us about ten seconds. A refusal
    is now recorded against the opcode that caused it, with its ATT code, and the list carries on.

    An entry may be (opcode, why) or (raw bytes, why). The raw form is for a hypothesis about the ENCODING
    rather than the number - byte order, operand length, a one-byte command id - which cannot be expressed
    as an opcode at all.
    """
    addr = str(addr or '').lower()
    ops = list(ops if ops is not None else CANDIDATES)
    if not ops:
        raise Refused('no opcodes were given to try')
    if len(ops) > MAX_PROBE:
        raise Refused('that is %d payloads; this writes at most %d, and never a range' % (len(ops), MAX_PROBE))
    dev = (gatt.seen() or {}).get(addr)
    if dev is None:
        raise Refused('that tag is not in range any more')
    char = str(char or '').lower()
    opened = not dev.get('connected')
    if opened:
        gatt.connect(addr, CONNECT_SECS)
    try:
        if char not in {str(k).lower() for k in (gatt.chars(addr) or {})}:
            raise Refused('it has no characteristic %s to write to' % char)
        gatt.notify(addr, char, True)
        out = []
        for item in ops:
            op, why = item if isinstance(item, (tuple, list)) else (item, '')
            raw = bytes(op) if isinstance(op, (bytes, bytearray)) else op_bytes(op)
            name = 'bytes %s' % raw.hex(' ') if isinstance(op, (bytes, bytearray)) else '0x%04X' % op
            row = {'op': op, 'name': name, 'wire': raw.hex(' '), 'why': why, 'answered': False,
                   'reply': '', 'kind': '', 'ok': False, 'refused': ''}
            out.append(row)
            try:
                gatt.write(addr, char, raw)
            except Refused as exc:
                # The TAG's answer, at the ATT layer rather than in its own protocol. It is a result about
                # this payload, so it is recorded and the next one is tried.
                row['refused'] = str(exc)[:90]
                row['reply'] = 'the write itself was refused: %s' % str(exc).split(':')[-1].strip()[:40]
                time.sleep(gap)
                continue
            if log:
                log('tag-probe', 2440.0, 'Bluetooth LE: wrote %s to %s on %s'
                    % (name, char[:8], addr[-5:]), None, None)
            r = _wait_for(gatt, addr, char, tuple(range(0x0000, 0x10000)), gap + 2.0)
            row['answered'] = bool(r)
            row['reply'] = (r or {}).get('words') or 'nothing came back'
            row['kind'] = (r or {}).get('kind') or ''
            row['ok'] = bool(r and r.get('ok'))
            if row['ok'] and row['kind'] in ('response', 'completed'):
                row['stop'] = 'it accepted this one, so there is nothing further to try'
                break
            time.sleep(gap)
        return out
    finally:
        try:
            gatt.notify(addr, char, False)
        except Exception:
            pass
        if opened:
            try:
                gatt.disconnect(addr)
            except Exception:
                pass


RING_ALL_MAX = 12                # a sweep rings at most this many, strongest first
RING_ALL_GAP = 2.0               # seconds between one tag and the next, so you can tell them apart


def ringable(gatt, skip=()):
    """The tags a sweep would ring, strongest first, and what it would skip and WHY.

    Strongest first because the one planted on you is probably the closest, and finding it fast is the
    whole point. What is skipped is returned too, rather than quietly dropped - and the only things skipped
    now are the ones this kit genuinely cannot try: a device that is not a tracker at all, an AirTag whose
    write is unpublished, and the tags you told it to ignore. OWNER STATE IS NOT A REASON TO SKIP: see the
    note at the top of the module.
    """
    skip = {str(x).lower() for x in (skip or ())}
    ring, skipped = [], []
    for addr, dev in (gatt.seen() or {}).items():
        r = read_advert(dev.get('advert') or ())
        if not r:
            continue
        if addr in skip:
            skipped.append((addr, r, 'you told the kit to ignore this one'))
            continue
        why = can_beep(dev)
        if why:
            skipped.append((addr, r, why))
            continue
        # A tag with its owner is NOT skipped any more - it is tried, and its own refusal is reported.
        # See can_beep: that gate was the blind spot a stalker standing next to you walks through.
        ring.append((addr, dev, r))
    ring.sort(key=lambda x: -(x[1].get('rssi') if x[1].get('rssi') is not None else -120))
    return ring[:RING_ALL_MAX], skipped


def ring_all(gatt, skip=(), gap=RING_ALL_GAP, log=None, stopping=None, said=None):
    """Ring every tracker in range that this kit can try, one at a time, strongest first.

    This is the one you use when something has been planted on you and you do not know which of the tags
    around you it is. See the note at the top for why it exists after being refused once, and why it no
    longer skips the ones standing next to their owner - a stalker who stays near you keeps their tag in
    that state, which made the owner check a hole exactly where the feature was needed.

    `stopping` is checked between tags AND inside the gap, because the moment you hear the right one you
    want the rest to stop. `said` is called with a line per tag as it goes, so the screen keeps up instead
    of reporting at the end.
    """
    ring, skipped = ringable(gatt, skip)
    out = {'rang': [], 'failed': [], 'skipped': [(a, w) for a, _r, w in skipped], 'stopped': False,
           'total': len(ring)}
    for i, (addr, _dev, _r) in enumerate(ring):
        if stopping is not None and stopping():
            out['stopped'] = True
            break
        try:
            res = beep(gatt, addr, log=log)
            ok_ = bool(res.get('ok'))
            (out['rang'] if ok_ else out['failed']).append((addr, res.get('words') or ''))
            if said:
                said('%d of %d: %s %s' % (i + 1, len(ring), addr[-5:],
                                          'is beeping' if ok_ else '- ' + (res.get('words') or 'no answer')))
        except Refused as exc:
            out['failed'].append((addr, str(exc)))
            if said:
                said('%d of %d: %s - %s' % (i + 1, len(ring), addr[-5:], str(exc)[:70]))
        if i + 1 < len(ring):
            end = time.time() + gap
            while time.time() < end:                 # a wait you can interrupt, not one you sit out
                if stopping is not None and stopping():
                    out['stopped'] = True
                    return out
                time.sleep(0.2)
    return out


def ask(gatt, addr, op):
    """One accessory-information question (battery, model, maker).

    s3.12.1 reserves these for the separated state, but that is the ACCESSORY's rule to apply - the same
    reasoning as the beep. We ask; if the tag will not answer a near-owner request it says so itself.
    """
    addr = str(addr or '').lower()
    dev = (gatt.seen() or {}).get(addr)
    if dev is None:
        raise Refused('that tag is not in range any more')
    why = can_beep(dev)
    if why:
        raise Refused(why)
    opened = not dev.get('connected')
    if opened:
        gatt.connect(addr, CONNECT_SECS)
    try:
        chars = {str(k).lower(): v for k, v in (gatt.chars(addr) or {}).items()}
        if UT_CHAR not in chars:
            raise Refused('it has no non-owner control point to ask')
        gatt.notify(addr, UT_CHAR, True)
        gatt.write(addr, UT_CHAR, op_bytes(op))
        r = _wait_for(gatt, addr, UT_CHAR, (op + RESPONSE_OFFSET, OP_COMMAND_RESPONSE), 4.0)
        if r is None:
            return {'ok': False, 'words': 'it did not answer'}
        if r['kind'] == 'response':
            return {'ok': False, 'words': 'it refused: %s' % r['words'], 'status': r.get('status')}
        v = r['value']
        if op == OP_GET_BATTERY_LEVEL and v:
            return {'ok': True, 'battery': v[0], 'words': 'battery %s'
                    % (BATTERY[v[0]] if v[0] < len(BATTERY) else 'reported as 0x%02X' % v[0])}
        if op in (OP_GET_MODEL_NAME, OP_GET_MANUFACTURER):
            return {'ok': True, 'text': v.decode('utf-8', 'replace').strip('\x00'),
                    'words': v.decode('utf-8', 'replace').strip('\x00')}
        return {'ok': True, 'value': v.hex(), 'words': r['words']}
    finally:
        try:
            gatt.notify(addr, UT_CHAR, False)
        except Exception:
            pass
        if opened:
            try:
                gatt.disconnect(addr)
            except Exception:
                pass
