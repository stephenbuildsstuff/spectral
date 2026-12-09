# SPDX-License-Identifier: GPL-3.0-or-later
"""A stand-in for BlueZ: one tracker built to the Apple/Google draft, one AirTag near its owner, and a
lamp that is not a tracker at all. Every address, key and payload here is invented.

The point of this is that the whole beep sequence - including every refusal - is driven in a test rather
than against somebody's tracker, and that the test can put the tag in states the air will not hand us on
demand (separated, already beeping, no control point, saying nothing back).
"""
import os
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the checkout this test is in
import sys

sys.path.insert(0, (REPO + '/share'))
import fmtag as F                                                       # noqa: E402

UT_TAG = 'c0:ff:ee:00:00:01'            # a tracker built to the draft
AIRTAG = 'd1:d2:d3:00:00:02'            # an AirTag, near its owner
AIRTAG_SEP = 'd1:d2:d3:00:00:04'        # an AirTag, separated: the one the beep cannot reach yet
LAMP = 'a4:c1:38:00:00:03'              # not a tracker


def ut_advert(separated=True, network=0x11, payload=b'\xaa\xbb'):
    """Service data for 0xFCB2, as the draft lays it out: network id, the near-owner byte, the maker's own."""
    near = 0 if separated else 1
    return (0x16, bytes((F.UT_UUID & 0xFF, F.UT_UUID >> 8, network, near)) + payload)


def find_my_advert(separated=False, battery=0):
    """Apple's type-0x12 message: the 25-byte separated form from PETS 2021 Table 2, or the 2-byte
    near-owner form measured on the kit."""
    if separated:
        av = bytes([battery << 6]) + bytes(range(22)) + bytes([0x03, 0x00])
    else:
        av = bytes([0x00, 0x03])
    return (0xFF, bytes((0x4C, 0x00, F.OF_TYPE, len(av))) + av)


class FakeGatt(F.Gatt):
    def __init__(self, separated=True, control=True, answer='ok', chatty=True):
        self.devs = {
            UT_TAG: {'name': 'Tracker', 'rssi': -58, 'uuids': [F.UT_SERVICE], 'connected': False,
                     'advert': [ut_advert(separated)]},
            AIRTAG: {'name': '', 'rssi': -62, 'uuids': [], 'connected': False,
                     'advert': [find_my_advert(separated=False)]},
            AIRTAG_SEP: {'name': '', 'rssi': -74, 'uuids': [], 'connected': False,
                         'advert': [find_my_advert(separated=True, battery=2)]},
            LAMP: {'name': 'Desk lamp', 'rssi': -70, 'uuids': ['0000180f-0000-1000-8000-00805f9b34fb'],
                   'connected': False, 'advert': [(0x09, b'Desk lamp')]},
        }
        self.control, self.answer, self.chatty = control, answer, chatty
        self.log, self.vals, self.notifying = [], {}, set()

    # ---- what the module is allowed to ask for
    def seen(self):
        return {a: dict(d) for a, d in self.devs.items()}

    def connect(self, addr, secs=F.CONNECT_SECS):
        self.log.append(('connect', addr))
        if addr not in self.devs:
            raise F.Refused('gone')
        self.devs[addr]['connected'] = True

    def disconnect(self, addr):
        self.log.append(('disconnect', addr))
        if addr in self.devs:
            self.devs[addr]['connected'] = False

    def chars(self, addr):
        if addr == UT_TAG and self.control:
            return {F.UT_CHAR: 'char1'}
        return {'00002a19-0000-1000-8000-00805f9b34fb': 'battery'}

    def notify(self, addr, char, on=True):
        self.log.append(('notify', addr, bool(on)))
        self.notifying.add(addr) if on else self.notifying.discard(addr)

    def write(self, addr, char, data):
        self.log.append(('write', addr, bytes(data).hex()))
        op = F.read_op(data)
        if op is None:
            # Too short to be an opcode at all. A real tag declines at the ATT layer rather than in its own
            # protocol, which is what an AirTag did to the draft's Sound_Start: ATT 0x0E, Unlikely Error.
            raise F.Refused('the write was refused: 0x0e')
        if not self.chatty:
            return
        # The firmware's own rule, modelled here so a test can see the whole honest chain: we attempt, the
        # TAG refuses, and its words are what gets reported. Draft s3.13.4 - Sound_Start and Sound_Stop
        # "SHALL only be available to the platform when the accessory is in the separated state", and
        # anything else is Invalid_command. This is the gate that is NOT ours to remove.
        r = F.read_advert(self.devs.get(addr, {}).get('advert') or ())
        if (r and r.get('separated') is False
                and op in (F.OP_SOUND_START, F.OP_SOUND_STOP) + tuple(F.INFO_REQUESTS)):
            self.vals[addr] = F.op_bytes(F.OP_COMMAND_RESPONSE,
                                         op.to_bytes(2, 'little') + (0xFFFF).to_bytes(2, 'little'))
            return
        if self.answer == 'ok':
            if op == F.OP_GET_BATTERY_LEVEL:
                self.vals[addr] = F.op_bytes(op + F.RESPONSE_OFFSET, b'\x02')
            elif op == F.OP_GET_MODEL_NAME:
                self.vals[addr] = F.op_bytes(op + F.RESPONSE_OFFSET, b'Tracker One\x00')
            else:
                self.vals[addr] = F.op_bytes(F.OP_COMMAND_RESPONSE,
                                             op.to_bytes(2, 'little') + (0).to_bytes(2, 'little'))
        elif self.answer == 'busy':         # Invalid_state: it is already making a noise
            self.vals[addr] = F.op_bytes(F.OP_COMMAND_RESPONSE,
                                         op.to_bytes(2, 'little') + (1).to_bytes(2, 'little'))
        elif self.answer == 'unsupported':
            self.vals[addr] = F.op_bytes(F.OP_COMMAND_RESPONSE,
                                         op.to_bytes(2, 'little') + (0xFFFF).to_bytes(2, 'little'))

    def value(self, addr, char):
        return self.vals.get(addr, b'')
