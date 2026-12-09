# SPDX-License-Identifier: GPL-3.0-or-later
"""fmtag off the kit: what the advertisements say, and the whole beep sequence against a stand-in BlueZ.

Every value asserted here traces to one of two published documents or to a measurement on the kit:
  * draft-ledvina-apple-google-unwanted-trackers-03 (Apple and Google, 25 June 2026) for the 0xFCB2
    advertisement and for every UUID, opcode and status code of the beep;
  * Heinrich et al., PETS 2021 (popets-2021-0045) Table 2, for Apple's separated Find My advertisement;
  * and the kit itself, 2 December 2026, for the near-owner form - 100 advertisements from 7 devices, all
    of declared length 2, first byte 0x00 - which is the thing neither document gives.

No real tracker is touched. The addresses, keys and payloads are invented and the BlueZ underneath is a
stand-in, which is the only way to put a tag in the states the air will not hand over on demand.
"""
import os
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the checkout this test is in
import sys

sys.path.insert(0, (REPO + '/share'))
sys.path.insert(0, (REPO + '/test/fmtag'))
import fmtag as F                                                        # noqa: E402
import fake                                                              # noqa: E402

ok, n = True, 0


def check(name, cond, info=''):
    global ok, n
    n += 1
    ok = ok and bool(cond)
    print(('ok   ' if cond else 'FAIL ') + name + (' | ' + str(info) if info != '' else ''))


def refuses(name, fn, want=''):
    try:
        fn()
    except F.Refused as exc:
        hit = want.lower() in str(exc).lower()
        check(name, hit, '' if hit else 'said: ' + str(exc)[:110])
        return
    except Exception as exc:
        check(name, False, 'raised %s instead of Refused: %s' % (type(exc).__name__, str(exc)[:70]))
        return
    check(name, False, 'it did it anyway')


# ============================================================== Apple Find My: what the two forms say
# PETS 2021 Table 2: type 0x12, a length of 25, a status byte, 22 key bytes, a key-bits byte, a hint byte.
sep = bytes([0b01000000]) + bytes(range(22)) + bytes([0x03, 0x00])
check('the separated form is the published length', len(sep) == F.OF_SEPARATED_LEN, len(sep))
r = F.find_my(sep)
check('it reads as separated', r['state'] == 'separated' and r['separated'] is True, r['state'])
check('...with the battery out of the top two bits of the status byte', r['battery'] == 1
      and r['battery_word'] == 'medium', (r['battery'], r['battery_word']))
for bits, word in enumerate(F.BATTERY):
    g = F.find_my(bytes([bits << 6]) + bytes(24))
    check('status 0b%02dxxxxxx is battery "%s"' % (bits, word), g['battery_word'] == word, g['battery_word'])
# ...and the near-owner form, which is the measured one
near = bytes([0x00, 0x03])
check('the near-owner form is the measured length', len(near) == F.OF_NEAR_LEN, len(near))
r = F.find_my(near)
check('it reads as with its owner', r['state'] == 'near-owner' and r['separated'] is False, r['state'])
check('AND IT CLAIMS NO BATTERY, which is the bug this corrects',
      r['battery'] is None and r['battery_word'] == '', (r['battery'], r['battery_word']))
check('...both of the second-byte values actually seen read the same way',
      F.find_my(b'\x00\x00')['state'] == F.find_my(b'\x00\x03')['state'] == 'near-owner')
check('an empty payload says it does not know rather than guessing',
      F.find_my(b'')['state'] == 'unknown' and F.find_my(b'')['separated'] is None, F.find_my(b''))
check('the words for a separated tag lead with that',
      F.words(F.find_my(sep)).startswith('SEPARATED from its owner'), F.words(F.find_my(sep)))
check('...and mark the battery as the tag-s own claim', 'as the tag says' in F.words(F.find_my(sep)))
check('the words for a tag with its owner say so plainly',
      F.words(F.find_my(near)) == 'with its owner', F.words(F.find_my(near)))

# ============================================== the Apple/Google draft's own advertisement (s3.4.2, s3.9)
check('the draft-s service data UUID', F.UT_UUID == 0xFCB2, hex(F.UT_UUID))
u = F.ut_advert(bytes([0x11, 0x00, 0xAA, 0xBB]))
check('the near-owner bit clear means separated', u['separated'] is True and u['state'] == 'separated', u)
check('...the first byte is the network id', u['network_id'] == 0x11, u['network_id'])
check('...and the maker-s own payload is kept, not thrown away', u['payload'] == 'aabb', u['payload'])
u = F.ut_advert(bytes([0x11, 0x01]))
check('the near-owner bit set means it is with its owner', u['separated'] is False, u)
check('...and only the LEAST SIGNIFICANT bit is read, the other seven being reserved',
      F.ut_advert(bytes([0x11, 0xFE]))['separated'] is True
      and F.ut_advert(bytes([0x11, 0xFF]))['separated'] is False
      and F.ut_advert(bytes([0x11, 0xFE]))['reserved'] == 0x7F,
      (F.ut_advert(bytes([0x11, 0xFE])), F.ut_advert(bytes([0x11, 0xFF]))['separated']))
check('too short to carry the bit is not read at all', F.ut_advert(b'\x11') is None)
check('the draft-s own separation time is recorded', F.SEPARATED_AFTER_MIN == 30, F.SEPARATED_AFTER_MIN)

# ---- a whole advertisement, either protocol, one answer
check('an Apple separated advertisement is found in a full advert',
      F.read_advert([(0x01, b'\x06'), fake.find_my_advert(separated=True, battery=3)])['state'] == 'separated')
check('...and its battery comes through', F.read_advert([fake.find_my_advert(True, 3)])['battery_word']
      == 'critically low')
check('a draft tracker is found too',
      F.read_advert([(0x01, b'\x06'), fake.ut_advert(separated=True)])['proto'] == 'unwanted-tracker')
check('...and is named as separated', F.read_advert([fake.ut_advert(True)])['state'] == 'separated')
check('something that is neither is nothing', F.read_advert([(0x09, b'Desk lamp')]) is None)
check('a device sending both: the measured protocol wins',
      F.read_advert([fake.ut_advert(True), fake.find_my_advert(False)])['proto'] == 'find-my')
check('kind_of names them', (F.kind_of([fake.ut_advert(True)]), F.kind_of([fake.find_my_advert(False)]),
                             F.kind_of([(0x09, b'x')])) == ('ut', 'find-my', ''))

# ========================================================== the beep: the draft's own numbers (s3.11-3.13.4)
check('the primary service UUID', F.UT_SERVICE == '15190001-12f4-c226-88ed-2ac5579f2a85', F.UT_SERVICE)
check('the characteristic UUID', F.UT_CHAR == '8e0c0001-1d68-fb92-bf61-48377421680e', F.UT_CHAR)
check('Sound_Start is 0x0300 and Sound_Stop 0x0301',
      (F.OP_SOUND_START, F.OP_SOUND_STOP) == (0x0300, 0x0301))
check('Command_Response is 0x0302 and Sound_Completed 0x0303',
      (F.OP_COMMAND_RESPONSE, F.OP_SOUND_COMPLETED) == (0x0302, 0x0303))
check('an information response is its request plus 0x0800', F.RESPONSE_OFFSET == 0x0800
      and F.OP_GET_BATTERY_LEVEL + F.RESPONSE_OFFSET == 0x080C)
check('the sound lasts 5 to 30 seconds, 12 recommended',
      (F.SECS_MIN, F.SECS_MAX, F.SECS_TYPICAL) == (5, 30, 12))
# s3.11.1: least significant octet first. 0x0300 goes out as 00 03, which is the easiest thing in the
# whole protocol to get backwards.
check('an opcode goes out least significant byte first', F.op_bytes(0x0300) == b'\x00\x03',
      F.op_bytes(0x0300).hex())
check('...and 0x0301 as 01 03', F.op_bytes(0x0301) == b'\x01\x03', F.op_bytes(0x0301).hex())
check('...with an operand after it', F.op_bytes(0x000C, b'\x02') == b'\x0c\x00\x02')
check('reading one back agrees', F.read_op(b'\x00\x03') == 0x0300)
r = F.read_response(F.op_bytes(F.OP_COMMAND_RESPONSE, (0x0300).to_bytes(2, 'little') + b'\x00\x00'))
check('a success response is read as one', r['ok'] and r['answering'] == 0x0300, r)
r = F.read_response(F.op_bytes(F.OP_COMMAND_RESPONSE, (0x0300).to_bytes(2, 'little') + b'\x01\x00'))
check('Invalid_state is read and put in words', not r['ok'] and 'wrong state' in r['words'], r['words'])
r = F.read_response(F.op_bytes(F.OP_COMMAND_RESPONSE, (0x0300).to_bytes(2, 'little') + b'\xff\xff'))
check('Invalid_command too', not r['ok'] and 'does not support' in r['words'], r['words'])
check('Sound_Completed is read', F.read_response(F.op_bytes(F.OP_SOUND_COMPLETED))['kind'] == 'completed')
check('an information answer is read as one',
      F.read_response(F.op_bytes(0x080C, b'\x02'))['asked'] == 0x000C)
check('something we do not read says so rather than claiming success',
      F.read_response(b'\x99\x99')['ok'] is False)
check('AirTag-s own opcode is deliberately not filled in',
      (F.AIRTAG_SERVICE, F.AIRTAG_CHAR, F.AIRTAG_SOUND_START) == ('', '', None))

# ======================================================================== the sequence, against a stand-in
g = fake.FakeGatt(separated=True)
r = F.beep(g, fake.UT_TAG)
check('a separated tracker beeps', r['ok'] is True, r['words'])
check('...and it says the TAG decides how long', 'the tag decides how long' in r['words'], r['words'])
writes = [x for x in g.log if x[0] == 'write']
check('...exactly one write went out', len(writes) == 1, g.log)
check('...and it was Sound_Start, least significant byte first', writes[0][2] == '0003', writes[0])
check('...it connected, turned notifications on, then off, then disconnected',
      [x[0] for x in g.log] == ['connect', 'notify', 'write', 'notify', 'disconnect'], [x[0] for x in g.log])
check('...and left nothing connected', g.seen()[fake.UT_TAG]['connected'] is False)

g = fake.FakeGatt(separated=True)
r = F.beep(g, fake.UT_TAG, stop=True)
check('stopping it writes Sound_Stop', [x[2] for x in g.log if x[0] == 'write'] == ['0103'], g.log)
check('...and says it stopped', r['ok'] and 'stopped' in r['words'], r['words'])

g = fake.FakeGatt(separated=True, answer='busy')
r = F.beep(g, fake.UT_TAG)
check('a tag already making a noise is reported, not retried',
      r['ok'] is False and 'wrong state' in r['words'], r['words'])
g = fake.FakeGatt(separated=True, answer='unsupported')
check('a tag that does not support it is reported',
      F.beep(g, fake.UT_TAG)['ok'] is False)
g = fake.FakeGatt(separated=True, chatty=False)
r = F.beep(g, fake.UT_TAG)
check('a tag that says nothing back is not claimed as a success',
      r['ok'] is False and 'said nothing back' in r['words'], r['words'])
check('...and it still tidied up after itself',
      [x[0] for x in g.log][-2:] == ['notify', 'disconnect'], [x[0] for x in g.log])

# ---- the refusals, which are the half that matters
# THE OWNER-STATE GATE IS GONE, and these cases are what replaced it. stephenbuildsstuff, 2 December 2026: a stalker who
# stays near the tag they planted keeps it in near-owner state for as long as they stay, so refusing on that
# basis put our gate across the one case the feature is for. The tag still refuses - that rule is in ITS
# firmware (s3.13.4) - and the whole point of these checks is that the refusal now comes from the tag.
g = fake.FakeGatt(separated=False)
check('a tag WITH its owner is not refused by US any more',
      F.can_beep(g.seen()[fake.UT_TAG]) is None, F.can_beep(g.seen()[fake.UT_TAG]))
r = F.beep(g, fake.UT_TAG)
check('...it is connected to and written to, like any other',
      [x[0] for x in g.log].count('write') == 1 and ('connect', fake.UT_TAG) in g.log, g.log)
check('...and what comes back is the TAG-s refusal, in its words',
      r['ok'] is False and 'it refused' in r['words'], r['words'])
check('...which is Invalid_command, the firmware-s own answer', r.get('status') == 0xFFFF, r.get('status'))
check('...with a warning BEFOREHAND that it probably will refuse',
      'WITH ITS OWNER' in (F.likely_refusal(g.seen()[fake.UT_TAG]) or ''),
      F.likely_refusal(g.seen()[fake.UT_TAG]))
check('...saying whose rule it is', 'the tag enforces that, not us'
      in (F.likely_refusal(g.seen()[fake.UT_TAG]) or ''), F.likely_refusal(g.seen()[fake.UT_TAG]))
# and that warning has to be ADVISORY: if anything consulted it to decide, the gate would be back under
# another name. This is the check that keeps it honest.
fm_src = open((REPO + '/share/fmtag.py'), encoding='utf-8').read()


def _body_of(name):
    """One function-s CODE, with its docstring taken out: a mention in prose is not a call."""
    import re
    m = re.search(r'\ndef %s\(.*?(?=\ndef |\nclass |\Z)' % name, fm_src, re.S)
    body = m.group(0) if m else '!! %s not found !!' % name
    return re.sub(r'""".*?"""', '', body, flags=re.S)


check('...and nothing in the module consults that warning to decide anything',
      not any('likely_refusal' in _body_of(nm)
              for nm in ('can_beep', 'beep', 'ask', 'ringable', 'ring_all')),
      [nm for nm in ('can_beep', 'beep', 'ask', 'ringable', 'ring_all') if 'likely_refusal' in _body_of(nm)])
check('...and a tag with no owner state declared is warned about, not blocked',
      F.can_beep({'uuids': [F.UT_SERVICE], 'advert': []}) is None
      and 'may refuse' in (F.likely_refusal({'uuids': [F.UT_SERVICE], 'advert': []}) or ''),
      F.likely_refusal({'uuids': [F.UT_SERVICE], 'advert': []}))
g = fake.FakeGatt(separated=True)
check('a separated tag is not warned about at all', F.likely_refusal(g.seen()[fake.UT_TAG]) is None,
      F.likely_refusal(g.seen()[fake.UT_TAG]))
refuses('a SEPARATED AirTag is refused because its write is not published',
        lambda: F.beep(g, fake.AIRTAG_SEP), 'not published')
check('...and says it has to be measured first', 'measured against a tag in your hand' in
      (F.can_beep(g.seen()[fake.AIRTAG_SEP]) or ''), F.can_beep(g.seen()[fake.AIRTAG_SEP]))
# An AirTag near its owner now gets the SAME reason as a separated one. That is the correct reason: what
# stops us is the unpublished write, and that does not change with the tag's state.
check('an AirTag with its owner is given the protocol reason, not an owner-state one',
      'not published' in (F.can_beep(g.seen()[fake.AIRTAG]) or ''), F.can_beep(g.seen()[fake.AIRTAG]))
refuses('something that is not a tracker is refused', lambda: F.beep(g, fake.LAMP), 'not a tracker')
refuses('a tag out of range is refused', lambda: F.beep(g, 'aa:bb:cc:dd:ee:ff'), 'not in range')
refuses('no tag at all is refused', lambda: F.beep(g, ''), 'no tag was chosen')
g2 = fake.FakeGatt(separated=True, control=False)
refuses('a tracker with no control point is refused rather than written to blindly',
        lambda: F.beep(g2, fake.UT_TAG), 'no non-owner control point')
check('...and nothing was written to it', not [x for x in g2.log if x[0] == 'write'], g2.log)

# ---- one at a time, by construction
check('beep takes ONE address and there is no list form of it',
      not any(k for k in dir(F) if 'beep_all' in k or 'sweep' in k.lower()),
      [k for k in dir(F) if 'all' in k or 'sweep' in k])

# ---- the information questions, separated-state only (s3.12.1)
g = fake.FakeGatt(separated=True)
r = F.ask(g, fake.UT_TAG, F.OP_GET_BATTERY_LEVEL)
check('a separated tracker-s battery can be asked for', r['ok'] and r['battery'] == 2, r)
check('...and put in the draft-s own words', r['words'] == 'battery low', r['words'])
r = F.ask(g, fake.UT_TAG, F.OP_GET_MODEL_NAME)
check('...and its model name', r['ok'] and r['text'] == 'Tracker One', r)
g = fake.FakeGatt(separated=False)
r = F.ask(g, fake.UT_TAG, F.OP_GET_BATTERY_LEVEL)
check('asking a tag that is with its owner is asked, and the TAG declines',
      r['ok'] is False and 'it refused' in r['words'] and r.get('status') == 0xFFFF, r)

# ======================================================= ringing them all, to find the one planted on you
# This was refused here at first on a BLESpam analogy that does not hold. The cases below are the rails
# that DO survive: trackers only, strongest first, ignored tags skipped, and a stop that actually stops.
# Owner state is NOT one of them any more - see the block above.
g = fake.FakeGatt(separated=True)
ring, skipped = F.ringable(g)
check('a sweep rings what this kit can actually try', [a for a, _d, _r in ring] == [fake.UT_TAG],
      [a[-5:] for a, _d, _r in ring])
check('...and SAYS what it skipped and why, rather than dropping it quietly',
      len(skipped) == 2 and all(w for _a, _r, w in skipped), [(a[-5:], w[:30]) for a, _r, w in skipped])
check('...both of them AirTags, named as OUR missing write and not as the tag-s refusal',
      sorted(a for a, _r, _w in skipped) == sorted([fake.AIRTAG, fake.AIRTAG_SEP])
      and all('not published' in w for _a, _r, w in skipped), [(a[-5:], w[:28]) for a, _r, w in skipped])
check('...and NOTHING is skipped for standing next to its owner',
      not any('with its owner' in w for _a, _r, w in skipped), [w[:40] for _a, _r, w in skipped])
check('a sweep has a cap, so it is a sweep of the room and not of the world', F.RING_ALL_MAX == 12)

# the case the gate used to hide: the tracker standing next to its owner is IN the sweep now, and the
# "no" that comes back is the tag's own. This is the whole of what stephenbuildsstuff asked for, in two checks.
g = fake.FakeGatt(separated=False)
ring, skipped = F.ringable(g)
check('a tracker next to its owner is in the sweep, where it used to be skipped',
      [a for a, _d, _r in ring] == [fake.UT_TAG], [a[-5:] for a, _d, _r in ring])
r = F.ring_all(g, gap=0.01)
check('...it is rung, and the refusal comes back as the TAG-s answer, not as our skip',
      not r['rang'] and [a for a, _w in r['failed']] == [fake.UT_TAG]
      and 'it refused' in r['failed'][0][1], (r['rang'], r['failed'], r['skipped']))
check('...and it really was written to', len([x for x in g.log if x[0] == 'write']) == 1, g.log)

# strongest first: the one planted on you is probably the closest, and finding it fast is the point
g = fake.FakeGatt(separated=True)
g.devs[fake.AIRTAG]['advert'] = [fake.ut_advert(separated=True)]      # a second ringable tag, louder
g.devs[fake.AIRTAG]['rssi'] = -40
g.devs[fake.UT_TAG]['rssi'] = -75
ring, _ = F.ringable(g)
check('the loudest is rung first', [a for a, _d, _r in ring] == [fake.AIRTAG, fake.UT_TAG],
      [(a[-5:], d['rssi']) for a, d, _r in ring])

g = fake.FakeGatt(separated=True)
r = F.ring_all(g, gap=0.01)
check('ringing them all rings the separated one', [a for a, _w in r['rang']] == [fake.UT_TAG], r['rang'])
check('...one write per tag, not a burst', len([x for x in g.log if x[0] == 'write']) == 1, g.log)
check('...and the ones it could not ring come back with their reasons',
      len(r['skipped']) == 2 and not r['failed'], (r['skipped'], r['failed']))
check('...with the total it meant to ring', r['total'] == 1, r['total'])

# IGNORE means something: your own tags are skipped by the sweep
g = fake.FakeGatt(separated=True)
r = F.ring_all(g, skip=[fake.UT_TAG], gap=0.01)
check('a tag you told the kit to ignore is not rung by a sweep', not r['rang'], r['rang'])
check('...and it says that is why', any('ignore' in w for _a, w in r['skipped']),
      [w[:34] for _a, w in r['skipped']])
check('...and nothing was written to it', not [x for x in g.log if x[0] == 'write'], g.log)

# the stop has to actually stop, including DURING the gap between tags
g = fake.FakeGatt(separated=True)
g.devs[fake.AIRTAG]['advert'] = [fake.ut_advert(separated=True)]
g.devs[fake.LAMP]['advert'] = [fake.ut_advert(separated=True)]
r = F.ring_all(g, gap=0.01, stopping=lambda: True)
check('a stop before the first tag rings nothing at all', not r['rang'] and r['stopped'] is True, r)
check('...and writes nothing', not [x for x in g.log if x[0] == 'write'], g.log)
calls = {'n': 0}
def stop_after_one():
    calls['n'] += 1
    return calls['n'] > 2
g = fake.FakeGatt(separated=True)
g.devs[fake.AIRTAG]['advert'] = [fake.ut_advert(separated=True)]
g.devs[fake.LAMP]['advert'] = [fake.ut_advert(separated=True)]
r = F.ring_all(g, gap=0.5, stopping=stop_after_one)
check('a stop partway through stops partway through',
      r['stopped'] is True and 0 < len(r['rang']) < 3, (len(r['rang']), r['stopped']))
check('...checked inside the WAIT as well, so it does not sit out the gap',
      len([x for x in g.log if x[0] == 'write']) < 3, [x[2] for x in g.log if x[0] == 'write'])

# it tells you as it goes, rather than reporting at the end
lines = []
g = fake.FakeGatt(separated=True)
F.ring_all(g, gap=0.01, said=lines.append)
check('it says something per tag as it goes', len(lines) == 1 and 'of 1' in lines[0], lines)

# and every ring is logged, the same as a single one
logged = []
g = fake.FakeGatt(separated=True)
F.ring_all(g, gap=0.01, log=lambda *a: logged.append(a[0]))
check('every ring in a sweep is logged as an emission', logged == ['tag-sound'], logged)

# nothing it can even try: it says so rather than doing nothing silently
g = fake.FakeGatt(separated=False)
del g.devs[fake.UT_TAG]                      # leaving two AirTags and a lamp: nothing we have a write for
r = F.ring_all(g, gap=0.01)
check('with nothing it can try, a sweep rings nothing and says what it saw',
      not r['rang'] and r['total'] == 0 and len(r['skipped']) == 2, (r['total'], r['skipped']))
check('...and writes nothing at all', not [x for x in g.log if x[0] == 'write'], g.log)

# ================================================ looking at a tag whose protocol is NOT published
# This is the half that cannot come out of a document, so it comes off a tag in hand. Two tools, kept
# separate on purpose: one only looks, and one writes a short, named list.


class Tree(fake.FakeGatt):
    """The fake, plus a service tree shaped like a tracker: two standard services and one vendor one."""

    def tree(self, addr):
        if addr == fake.UT_TAG:
            return {'00001800-0000-1000-8000-00805f9b34fb': {'primary': True, 'chars': {
                        '00002a00-0000-1000-8000-00805f9b34fb': {'flags': ['read'], 'handle': 'h1'}}},
                    '0000180f-0000-1000-8000-00805f9b34fb': {'primary': True, 'chars': {
                        '00002a19-0000-1000-8000-00805f9b34fb': {'flags': ['read', 'notify'], 'handle': 'h2'}}},
                    F.UT_SERVICE: {'primary': True, 'chars': {
                        F.UT_CHAR: {'flags': ['write', 'indicate'], 'handle': 'char1'}}}}
        return {'00001800-0000-1000-8000-00805f9b34fb': {'primary': True, 'chars': {}}}


check('a 16-bit UUID is recognised as one', F.short_uuid('00002a19-0000-1000-8000-00805f9b34fb') == '2a19')
check('...and a vendor one is not', F.short_uuid(F.UT_CHAR) == '', F.short_uuid(F.UT_CHAR))
g = Tree()
d = F.describe(g, fake.UT_TAG)
check('describe lists every service', len(d['services']) == 3, [x['uuid'][:8] for x in d['services']])
check('...marks the standard ones as generic',
      [x['generic'] for x in d['services']] == [True, True, False],
      [(x['short'], x['generic']) for x in d['services']])
check('...and names exactly one candidate control point: vendor, writable, able to answer',
      len(d['candidates']) == 1 and d['candidates'][0]['char'] == F.UT_CHAR, d['candidates'])
check('...recognising the one the draft already names', d['candidates'][0]['known'] is True)
check('...and it carries what the advertisement said, so the state is in the same report',
      d['advert'] and d['advert']['state'] == 'separated', d['advert'])
check('DESCRIBE WRITES NOTHING - that is the whole point of having it separate',
      not [x for x in g.log if x[0] == 'write'], g.log)
check('...and leaves nothing connected', g.seen()[fake.UT_TAG]['connected'] is False)

g = Tree()
rows = F.try_opcodes(g, fake.UT_TAG, F.UT_CHAR, gap=0.02)
check('the prober tries the draft-s own opcode first, because that is the founded hypothesis',
      rows[0]['op'] == F.OP_SOUND_START, rows[0]['op'])
check('...and says WHY each one is being tried rather than just firing it',
      all(r['why'] for r in rows), [r['why'][:20] for r in rows])
check('...and stops at the first one the tag accepts', len(rows) == 1 and 'stop' in rows[0], rows)
check('...having written exactly once', len([x for x in g.log if x[0] == 'write']) == 1, g.log)
g = Tree(answer='unsupported')
rows = F.try_opcodes(g, fake.UT_TAG, F.UT_CHAR, gap=0.02)
check('a tag that refuses every one is reported, all of them',
      len(rows) == len(F.CANDIDATES) and not any(r['ok'] for r in rows), len(rows))
check('...and that is still a bounded list, not a range', len(F.CANDIDATES) <= F.MAX_PROBE,
      (len(F.CANDIDATES), F.MAX_PROBE))
refuses('a long list is refused rather than flooding the tag',
        lambda: F.try_opcodes(Tree(), fake.UT_TAG, F.UT_CHAR, ops=list(range(40))), 'never a range')
refuses('an empty list is refused', lambda: F.try_opcodes(Tree(), fake.UT_TAG, F.UT_CHAR, ops=[]),
        'no opcodes')
refuses('a characteristic it does not have is refused',
        lambda: F.try_opcodes(Tree(), fake.UT_TAG, 'deadbeef-0000-0000-0000-000000000000'),
        'no characteristic')
refuses('describing a tag out of range is refused', lambda: F.describe(Tree(), 'aa:bb:cc:dd:ee:ff'),
        'not in range')
g = Tree()
F.try_opcodes(g, fake.UT_TAG, F.UT_CHAR, gap=0.02, log=lambda *a: g.log.append(('log',) + a))
check('every probe write is logged as an emission, because it is one',
      any(x[0] == 'log' and x[1] == 'tag-probe' for x in g.log), [x for x in g.log if x[0] == 'log'])
# the prober writes, so it must never be reachable from the beep's own path by accident
check('the prober is NOT what the screen-s Beep button calls',
      "try_opcodes" not in open((REPO + '/share/radio_hub.py'), encoding='utf-8').read())

# ---- the module says what it is and what it is not
src = open((REPO + '/share/fmtag.py'), encoding='utf-8').read()
check('it credits both published documents',
      'popets-2021-0045' in src and 'draft-ledvina-apple-google-unwanted-trackers-03' in src)
check('...and marks what was measured on the kit rather than quoted',
      'MEASURED on this kit' in src and '100 Find My advertisements in 75 seconds' in src)
check('...and records the claim it corrects', 'WHICH CORRECTS SOMETHING THIS KIT WAS SAYING' in src)
check('...and records that refusing the sweep was WRONG, and why',
      'REFUSED HERE AT FIRST, AND THAT WAS WRONG' in src and 'BYSTANDERS' in src)
check('...quoting the reason it was asked for', 'planted on you' in src)
check('...and keeps the rails that are real', 'STRONGEST FIRST' in src and 'ignored tags skipped' in src)
check('...and that an AirTag-s write is not published', 'AIRTAG_* below is left empty on' in src)
check('...and the information answers are a named set, not "anything above 0x0800"',
      F.INFO_RESPONSES[0] == 0x0803 and 0x9999 not in F.INFO_RESPONSES, F.INFO_RESPONSES[:3])
check('the beep is logged as an emission, because it is one', "log('tag-sound'" in src)
check('...and the prober says it writes and is for a tag you own',
      'THIS WRITES, so it is for a tag the operator owns' in src)
check('...and that there is no range-walking form of it',
      'trying 65536 opcodes at a device is not a measurement' in src)
check('...and the candidate opcodes carry their reasoning',
      'the draft came out of Apple' in src)
check('...every one of them, because a candidate with no reason is a fishing trip',
      all(len(why) > 20 for _op, why in F.CANDIDATES),
      [str(op) for op, why in F.CANDIDATES if len(why) <= 20])
check('...and the encoding hypotheses say what they are hypotheses ABOUT',
      all(any(w in why for w in ('other way round', 'one byte', 'length of zero'))
          for op, why in F.CANDIDATES if isinstance(op, (bytes, bytearray))),
      [why[:30] for op, why in F.CANDIDATES if isinstance(op, (bytes, bytearray))])
check('...and the measured ATT 0x0E answer is recorded against the one that got it',
      'came back ATT 0x0E' in src and 'NOT 0x05 (Insufficient Authentication)' in src)
check('...with what that rules out: it is the opcode, not the permission',
      'the OPCODE is wrong' in src)

# A raw-bytes candidate is for a hypothesis about the ENCODING. The tag refusing it must be a row, not a
# thrown exception, or one connection to an AirTag reports on one payload and throws the shot away.
g = fake.FakeGatt(separated=True)
rows = F.try_opcodes(g, fake.UT_TAG, F.UT_CHAR, ops=[(b'\x03', 'one byte'),
                                                    (F.OP_GET_MODEL_NAME, 'and then a real one')],
                     gap=0.01)
check('a write the tag refuses is a ROW, and the list carries on', len(rows) == 2, len(rows))
check('...marked as refused, with the ATT code the tag gave',
      rows[0]['refused'] and '0x0e' in rows[0]['reply'], rows[0])
check('...and the next payload was still written', rows[1]['answered'] is True, rows[1])
check('a raw payload is reported by its bytes, not as a fictional opcode',
      rows[0]['name'] == 'bytes 03' and rows[0]['wire'] == '03', (rows[0]['name'], rows[0]['wire']))
check('...and an opcode is reported as one, with the wire order it really went out in',
      rows[1]['name'] == '0x0005' and rows[1]['wire'] == '05 00', (rows[1]['name'], rows[1]['wire']))
check('the cap counts payloads, raw ones included',
      F.MAX_PROBE == 16 and len(F.CANDIDATES) <= F.MAX_PROBE, len(F.CANDIDATES))

print('\n%d checks, %s' % (n, 'ALL PASS' if ok else 'SOMETHING FAILED'))
sys.exit(0 if ok else 1)
