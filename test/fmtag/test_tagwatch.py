# SPDX-License-Identifier: GPL-3.0-or-later
"""tagwatch off the kit: how long a tag has been away, where it has been heard, how sure we are, and the
three ways you can silence one.

Every sighting here is made up, and the clock is a fixed instant so none of this drifts. The cases that
matter are the ones that must NOT fire: a tag with its owner, a tag you ignored, a tag you snoozed, and a
tag that has gone. A tracker alarm that cries wolf is one that gets turned off.
"""
import os
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the checkout this test is in
import os
import sys
import tempfile
import time

sys.path.insert(0, (REPO + '/share'))
import fmtag as F                                                        # noqa: E402
import tagwatch as W                                                     # noqa: E402

ok, n = True, 0
T0 = 1796000000.0                       # a fixed instant, so nothing here moves with the clock
SEP = F.find_my(bytes([2 << 6]) + bytes(range(22)) + bytes([3, 0]))      # separated, battery low
NEAR = F.find_my(b'\x00\x03')                                            # with its owner
UT_SEP = F.ut_advert(bytes([0x11, 0x00]))                                # the open spec, separated
A, B = 'c0:ff:ee:00:00:01', 'd1:d2:d3:00:00:02'
HERE = {'lat': 39.74000, 'lon': -104.99000, 'mode': 3}
SHOP = {'lat': 39.75800, 'lon': -104.99000, 'mode': 3}                    # about 2 km north
CARPARK = {'lat': 39.77000, 'lon': -105.00000, 'mode': 3}
NEXTDOOR = {'lat': 39.74020, 'lon': -104.99000, 'mode': 3}                # about 22 m: the SAME place


def check(name, cond, info=''):
    global ok, n
    n += 1
    ok = ok and bool(cond)
    print(('ok   ' if cond else 'FAIL ') + name + (' | ' + str(info) if info != '' else ''))


def fresh():
    d = tempfile.mkdtemp(prefix='tw-')
    return W.Watch(os.path.join(d, 'state.json'), os.path.join(d, 'log')), d


# ------------------------------------------------------------------------------------- the time words
for secs, want in ((5, '5 SEC'), (90, '2 MIN'), (2400, '40 MIN'), (7200, '2.0 HR'), (172800, '2.0 DAY')):
    check('%-7s reads as %s' % (secs, want), W.ago(secs) == want, W.ago(secs))

# ---------------------------------------------------------------------------- a tag with its owner: never
w, _ = fresh()
w.heard(B, NEAR, -50, fix=HERE, now=T0)
w.heard(B, NEAR, -51, fix=HERE, now=T0 + 3600)
c = w.card(B, now=T0 + 3600)
check('a tag with its owner has no away clock', c['away'] == '' and c['away_secs'] is None, c['away'])
check('...and scores none, however long it is there', c['conf'] == 'none', (c['conf'], c['why']))
check('...with the reason said plainly', c['why'] == ['it is with its owner'], c['why'])
check('...and is never flagged', not w.flagged(now=T0 + 3600))
check('...and writing it to the log does nothing, because the log is of tags that WERE flagged',
      w.log(B, now=T0 + 3600) == '')

# --------------------------------------------------------------- separated, sitting still: time alone
w, _ = fresh()
w.heard(A, SEP, -60, fix=HERE, now=T0)
c = w.card(A, now=T0 + 300)
check('five minutes separated is LOW', c['conf'] == 'low' and c['level'] == W.LOW, c['conf'])
check('...and says how long', '5 MIN' in c['away'], c['away'])
check('...and admits it is on one place only', 'only one place so far' in c['why'], c['why'])
check('...and is not flagged at medium', not w.flagged(now=T0 + 300), w.flagged(now=T0 + 300))
w.heard(A, SEP, -58, fix=HERE, now=T0 + W.NEAR_MINS * 60)
c = w.card(A, now=T0 + W.NEAR_MINS * 60)
check('%d minutes separated and still here is MEDIUM' % W.NEAR_MINS, c['conf'] == 'medium', c['conf'])
check('...for a stated reason, not a number', any('travelling with you' in x for x in c['why']), c['why'])
check('...and now it IS flagged', [a for a, _, _ in w.flagged(now=T0 + W.NEAR_MINS * 60)] == [A])

# ----------------------------------------------------------------------- the same place is not two places
w, _ = fresh()
w.heard(A, SEP, -60, fix=HERE, now=T0)
w.heard(A, SEP, -61, fix=NEXTDOOR, now=T0 + 120)
c = w.card(A, now=T0 + 120)
check('a sighting %d m away is the SAME place' % round(W.metres(HERE['lat'], HERE['lon'],
                                                                NEXTDOOR['lat'], NEXTDOOR['lon'])),
      c['places'] == 1, c['places'])
check('...so it is still LOW, not promoted by standing about', c['conf'] == 'low', c['conf'])

# ------------------------------------------------------------------------ places: the strong evidence
w, _ = fresh()
w.heard(A, SEP, -60, fix=HERE, now=T0)
w.heard(A, SEP, -62, fix=SHOP, now=T0 + 400)
c = w.card(A, now=T0 + 400)
check('two places two km apart is HIGH', c['conf'] == 'high' and c['level'] == W.HIGH, c['conf'])
check('...and it says how far apart', c['spread_m'] > 1500, c['spread_m'])
check('...in words, with the km', any('km apart' in x for x in c['why']), c['why'])
check('...and names what that means', any('what following looks like' in x for x in c['why']), c['why'])
check('...in under seven minutes, because the evidence is the places and not the clock',
      '7 MIN' in c['away'] or '6 MIN' in c['away'], c['away'])
w.heard(A, SEP, -55, fix=CARPARK, now=T0 + 900)
c = w.card(A, now=T0 + 900)
check('a third place is counted', c['places'] == 3, c['places'])

# two CLOSE places is only medium: drifting round a building is not following
w, _ = fresh()
near2 = {'lat': HERE['lat'] + 0.0015, 'lon': HERE['lon'], 'mode': 3}     # about 165 m: a new place, not far
w.heard(A, SEP, -60, fix=HERE, now=T0)
w.heard(A, SEP, -60, fix=near2, now=T0 + 120)
c = w.card(A, now=T0 + 120)
check('two places close together is MEDIUM, not HIGH', c['conf'] == 'medium', (c['conf'], c['spread_m']))

# ------------------------------------------------------------------------------- with no GPS at all
w, _ = fresh()
for i in range(40):
    w.heard(A, SEP, -60, fix=None, now=T0 + i * 60)
c = w.card(A, now=T0 + 2400)
check('with no fix it still judges on time', c['conf'] == 'medium' and c['places'] == 0, (c['conf'], c['places']))
check('...and SAYS it is on time alone rather than implying places',
      any('no GPS fix yet' in x for x in c['why']), c['why'])

# ------------------------------------------------------------------- the open-spec tracker works too
w, _ = fresh()
w.heard(A, UT_SEP, -60, fix=HERE, now=T0)
w.heard(A, UT_SEP, -60, fix=SHOP, now=T0 + 300)
c = w.card(A, now=T0 + 300)
check('a tracker on the open spec is scored the same way', c['conf'] == 'high', c['conf'])
check('...and named as what it is', 'open spec' in c['who'], c['who'])

# ------------------------------------------------------------------ going back to its owner resets it
w, _ = fresh()
w.heard(A, SEP, -60, fix=HERE, now=T0)
w.heard(A, SEP, -60, fix=SHOP, now=T0 + 600)
w.heard(A, NEAR, -60, fix=SHOP, now=T0 + 900)
c = w.card(A, now=T0 + 900)
check('its owner catching up with it stops the away clock', c['away_secs'] is None, c['away'])
check('...and the score drops to none', c['conf'] == 'none', c['conf'])
check('...but where it was seen is still where it was seen', c['places'] == 2, c['places'])

# ------------------------------------------------------------------------------- closer and further
w, _ = fresh()
for i in range(9):
    w.heard(A, SEP, -90 + i * 4, fix=HERE, now=T0 + i * 10)
check('a signal getting stronger reads as CLOSER', w.card(A, now=T0 + 80)['trend'] == 'CLOSER',
      w.card(A, now=T0 + 80)['trend'])
w, _ = fresh()
for i in range(9):
    w.heard(A, SEP, -50 - i * 4, fix=HERE, now=T0 + i * 10)
check('...and getting weaker reads as FURTHER', w.card(A, now=T0 + 80)['trend'] == 'FURTHER',
      w.card(A, now=T0 + 80)['trend'])
w, _ = fresh()
for i in range(9):
    w.heard(A, SEP, -60, fix=HERE, now=T0 + i * 10)
check('...and a steady one says STEADY rather than inventing movement',
      w.card(A, now=T0 + 80)['trend'] == 'STEADY', w.card(A, now=T0 + 80)['trend'])
w, _ = fresh()
w.heard(A, SEP, -60, fix=HERE, now=T0)
check('...and too little to tell says nothing at all', w.card(A, now=T0)['trend'] == '')

# ------------------------------------------------------------------------- the three ways to silence it
w, d = fresh()
w.heard(A, SEP, -60, fix=HERE, now=T0)
w.heard(A, SEP, -60, fix=SHOP, now=T0 + 300)
check('it is flagged to start with', [a for a, _, _ in w.flagged(now=T0 + 300)] == [A])
okk, msg = w.set(A, 'snooze', now=T0 + 300)
check('snooze says how long', okk and '60 MIN' in msg, msg)
check('...and it goes quiet', not w.flagged(now=T0 + 300))
w.heard(A, SEP, -60, fix=SHOP, now=T0 + 300 + W.SNOOZE_SECS + 10)
check('...and comes back when it wears off, if it is still here',
      [a for a, _, _ in w.flagged(now=T0 + 300 + W.SNOOZE_SECS + 11)] == [A])
okk, msg = w.set(A, 'ignore')
check('ignore says what it is for', okk and 'your own tags' in msg, msg)
check('...and it stays quiet however suspicious it gets', not w.flagged(now=T0 + 99999))
c = w.card(A, now=T0 + 99999)
check('...and the card says that is why, not that it is innocent',
      c['conf'] == 'none' and 'told the kit to ignore' in c['why'][0], c['why'])
w.set(A, 'unignore')
w.heard(A, SEP, -60, fix=SHOP, now=T0 + 99999)
check('...and unignoring brings it back', [a for a, _, _ in w.flagged(now=T0 + 99999)] == [A])
w.set(A, 'watch')
check('a watched tag says it will tell you', w.tags[A]['watched'] is True)
check('...and watching clears a snooze rather than fighting it', w.tags[A]['snooze'] == 0)
check('setting something on a tag that is gone is refused', w.set('aa:bb:cc:dd:ee:ff', 'watch')[0] is False)
check('a command it does not know is refused', w.set(A, 'sideways')[0] is False)

# ------------------------------------------------------------------------------------- gone is gone
w, _ = fresh()
w.heard(A, SEP, -60, fix=HERE, now=T0)
w.heard(A, SEP, -60, fix=SHOP, now=T0 + 300)
check('a tag not heard for %d s is not flagged, however bad it looked' % W.GONE_SECS,
      not w.flagged(now=T0 + 300 + W.GONE_SECS + 1))
check('...but the card still remembers it', w.card(A, now=T0 + 9999) is not None)
check('...and says it is not here now', w.card(A, now=T0 + 9999)['here'] is False)

# ------------------------------------------------------------------------------------------- the log
w, d = fresh()
w.heard(A, SEP, -60, fix=HERE, now=T0)
w.heard(A, SEP, -55, fix=SHOP, now=T0 + 300)
p = w.log(A, now=T0 + 300, fix=SHOP)
check('a flagged tag is written down', p and os.path.exists(p), p)
txt = open(p, encoding='utf-8').read()
lines = txt.strip().splitlines()
check('...under a header saying whose position it is', 'places are where THE KIT was' in lines[0], lines[0])
check('...with named columns', lines[1].startswith('When,MAC,What,State,AwayFor,'), lines[1][:40])
cols = lines[2].split(',')
check('...the time in UTC', cols[0] == time.strftime('%Y-%m-%d %H:%M:%S', time.gmtime(T0 + 300)), cols[0])
check('...the whole address, upper case', cols[1] == A.upper(), cols[1])
check('...the confidence', 'high' in lines[2], lines[2][:90])
check('...and the kit-s own position', '39.75800' in lines[2], lines[2][-60:])
check('the same tag at the same confidence is not written twice', w.log(A, now=T0 + 400) == '')
check('...and the file still has one row', len(open(p, encoding='utf-8').read().strip().splitlines()) == 3)

# ------------------------------------------------------------------------------- it remembers across a restart
w, d = fresh()
w.heard(A, SEP, -60, fix=HERE, now=T0)
w.set(A, 'ignore')
w2 = W.Watch(w.path, w.logdir)
check('what you told it survives a restart', w2.tags.get(A, {}).get('ignored') is True, sorted(w2.tags))
check('...and so does the away clock', abs((w2.tags[A].get('sep_since') or 0) - T0) < 1)
w3 = W.Watch(os.path.join(d, 'missing.json'), None)
check('no state file is not an error', w3.tags == {})

# ------------------------------------------------------------------------------------- the rails
w, _ = fresh()
keep, W.MAX_TAGS = W.MAX_TAGS, 3
for i in range(6):
    w.heard('02:00:00:00:00:%02d' % i, SEP, -70, fix=HERE, now=T0)
check('the tag table has a hard stop', len(w.tags) == 3, len(w.tags))
W.MAX_TAGS = keep
check('a sighting with no address is ignored', w.heard('', SEP, -60) is None)
check('a sighting with nothing read is ignored', w.heard(A, None, -60) is None)

# ------------------------------------------------------------------------- the module says what it is
src = open((REPO + '/share/tagwatch.py'), encoding='utf-8').read()
check('it leads with how long it can know anything', 'HOW LONG IT CAN KNOW' in src)
check('...giving both rotation rates and where each came from',
      'every 15 minutes' in src and 'every 24 hours' in src and 's3.5.1' in src and 'PETS 2021' in src)
check('...and that the 15-minute one was measured here', 'measured on this kit' in src)
check('it says it adds no radio', 'NOTHING HERE TRANSMITS OR EVEN LISTENS' in src)
check('it says why the score is in words', 'a number nobody can argue with is a number\nnobody should trust'
      in src or 'nobody should trust' in src)
check('nothing in it reaches the network',
      not any(x in src for x in ('urllib', 'requests', 'socket', 'http')))

print('\n%d checks, %s' % (n, 'ALL PASS' if ok else 'SOMETHING FAILED'))
sys.exit(0 if ok else 1)
