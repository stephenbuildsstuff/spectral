# SPDX-License-Identifier: GPL-3.0-or-later
"""tagwatch: is this tracker following me - how long it has been away from its owner, where it has been
seen, and how sure we are.

WHAT THIS IS FOR. fmtag.py reads one advertisement and says whether a tag is with its owner or separated.
That is a snapshot. The question a person actually has is the one over time: *has this thing been with me?*
A separated tag you walk past once is litter. The same separated tag at your house, at the shop and in the
car park is the thing anti-stalking alerts exist for.

NOTHING HERE TRANSMITS OR EVEN LISTENS. It is fed the sightings the radar's own passive listener already
produces, and the fix the GPS already has. It adds no radio.

================================================================================ HOW LONG IT CAN KNOW

This is the limit that shapes everything else, so it is at the top. A tracker's address and key ROTATE, and
once they rotate it is a different device as far as anything outside the owner's account is concerned:

  * NEAR ITS OWNER: every 15 minutes (PETS 2021 s6.2 and s8.2; measured on this kit on 2 December 2026 -
    all six Find My addresses in range changed between two scans half an hour apart). So a tag with its
    owner cannot be followed over time at all, and this module does not try. It also does not matter: a tag
    standing next to its owner is somebody's keys.
  * SEPARATED: every 24 hours (draft-ledvina-apple-google-unwanted-trackers-03, s3.5.1). That is the whole
    reason unwanted-tracker detection is possible, and it is why this module keys its store on the address:
    for the state we care about, the address IS stable for a day.

So "FIRST SEEN" means first seen under this key. A tag met yesterday looks like a new one today, and the
screen says "since it last changed its address" rather than pretending otherwise.

================================================================================ WHAT MAKES IT SUSPICIOUS

Two kinds of evidence, because the kit is used both indoors and moving, and either alone is weak:

  * TIME: how long it has been separated AND in range. Works sitting still. On its own it cannot tell a tag
    in your bag from a tag screwed to the wall of the room you are in.
  * PLACES: how many different places you have heard it, from the GPS. Far stronger - a tag that turns up
    where you go is the definition of following - but it says nothing while you stay put.

So the score uses whichever it has, says WHICH, and never dresses one up as the other. Every level comes
with its reasons in words, the way flocksig.py does it, because a number nobody can argue with is a number
nobody should trust.

  NONE    it is with its owner, or we have not heard enough
  LOW     separated, and near you
  MEDIUM  separated and near you a good while, or heard at two places
  HIGH    heard at three places you have been, or at two far apart

YOUR OWN TAGS. Ignore is there for them, and it is remembered. In practice they rarely come up: a tag
travelling with its owner advertises the near-owner form, and nothing here flags that.
"""
import json
import os
import sys
import time
if os.path.dirname(os.path.realpath(__file__)) not in sys.path:     # loaded by its path (a test): its folder too
    sys.path.append(os.path.dirname(os.path.realpath(__file__)))
import digiconf  # noqa: E402  (where this install is, and whose desktop it serves)

try:                                     # for metres() and the GPS fix; both already tested there
    import wardrive as wdlib
except Exception:                        # noqa: BLE001 - without it this still works, on time alone
    wdlib = None

STATE = os.path.expanduser('~/.local/state/digi-radio/tagwatch.json')
LOGDIR = os.path.join(os.environ.get('DIGI_FILES_HOME') or digiconf.user_home(),
                      'Recordings', 'Trackers')
PLACE_M = 100.0                  # a sighting this far from every known one is a new PLACE
FAR_M = 500.0                    # two places this far apart is travelling, not drifting
NEAR_MINS = 20                   # separated and in range this long is worth a second look
PLACES_HIGH = 3                  # places you have been where it turned up: this many is following
GONE_SECS = 300                  # not heard for this long: it is not here now
KEEP_SECS = 36 * 3600            # a key lasts 24 h separated, so forget a day and a half after last seen
MAX_TAGS = 500
MAX_PLACES = 40
SNOOZE_SECS = 3600
NONE, LOW, MEDIUM, HIGH = 0, 1, 2, 3
LEVEL = {NONE: 'none', LOW: 'low', MEDIUM: 'medium', HIGH: 'high'}
WORD = {NONE: '', LOW: 'LOW', MEDIUM: 'MED CONF', HIGH: 'HIGH CONF'}


def metres(lat1, lon1, lat2, lon2):
    if wdlib is not None:
        return wdlib.metres(lat1, lon1, lat2, lon2)
    import math                                        # the same haversine, if wardrive is not installed
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * 6371008.8 * math.asin(min(1.0, math.sqrt(a)))


def fix_of(gps):
    if wdlib is not None:
        return wdlib.fix_of(gps)
    g = gps or {}
    if (g.get('mode') or 0) < 2 or g.get('lat') is None:
        return None
    return {'lat': float(g['lat']), 'lon': float(g['lon']), 'mode': int(g['mode'])}


def ago(secs):
    """'40 MIN' - the same shape the card shows, so the words and the number never disagree."""
    s = int(max(0, secs))
    if s < 60:
        return '%d SEC' % s
    if s < 5400:
        return '%d MIN' % round(s / 60.0)
    if s < 86400:
        return '%.1f HR' % (s / 3600.0)
    return '%.1f DAY' % (s / 86400.0)


class Watch:
    """Every tracker heard, what it has done, and what you told the kit to do about it."""

    def __init__(self, path=None, logdir=None):
        self.path = path or STATE
        self.logdir = logdir if logdir is not None else LOGDIR
        self.tags = {}
        self.logged = set()
        self.load()

    # ------------------------------------------------------------------------------- what it remembers
    def load(self):
        try:
            with open(self.path, encoding='utf-8') as fh:
                d = json.load(fh)
        except (OSError, ValueError):
            return
        if isinstance(d, dict) and isinstance(d.get('tags'), dict):
            self.tags = {k: v for k, v in d['tags'].items() if isinstance(v, dict)}
            self.logged = set(x for x in (d.get('logged') or []) if isinstance(x, str))
        self.forget()

    def save(self):
        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            tmp = self.path + '.new'
            with open(tmp, 'w', encoding='utf-8') as fh:
                json.dump({'tags': self.tags, 'logged': sorted(self.logged)}, fh)
            os.replace(tmp, self.path)
        except OSError:
            pass

    def forget(self, now=None):
        """Drop what the key rotation has already made meaningless, and anything beyond the cap."""
        now = now or time.time()
        for a in [a for a, t in self.tags.items()
                  if now - (t.get('last') or 0) > KEEP_SECS and not t.get('ignored')]:
            del self.tags[a]
        if len(self.tags) > MAX_TAGS:
            keep = sorted(self.tags.items(), key=lambda x: -(x[1].get('last') or 0))[:MAX_TAGS]
            self.tags = dict(keep)

    # ----------------------------------------------------------------------------------- the sightings
    def heard(self, addr, reading, rssi, fix=None, now=None):
        """One sighting: the address, what fmtag.read_advert said, the level, and where we were."""
        now = now or time.time()
        addr = str(addr or '').lower()
        if not addr or not reading:
            return None
        t = self.tags.get(addr)
        if t is None:
            if len(self.tags) >= MAX_TAGS:
                return None
            t = self.tags[addr] = {'first': now, 'places': [], 'count': 0}
        t['last'], t['count'] = now, t.get('count', 0) + 1
        t['proto'] = reading.get('proto')
        t['state'] = reading.get('state')
        if reading.get('battery_word'):
            t['batt'] = reading['battery_word']
        if rssi is not None:
            t['rssi'] = int(rssi)
            h = t.setdefault('hist', [])
            if not h or now - h[-1][0] >= 10:
                h.append([round(now), int(rssi)])
                del h[:-30]
        if reading.get('separated'):
            t.setdefault('sep_since', now)
            t['sep_last'] = now
            if fix:
                self._place(t, fix, now)
        else:
            # It is with its owner again, so the clock on "how long has it been away" starts over. The
            # places stay: where it was seen is still where it was seen.
            t.pop('sep_since', None)
        return t

    def _place(self, t, fix, now):
        """A sighting somewhere new. 'New' means PLACE_M from every place already known for this tag."""
        ps = t.setdefault('places', [])
        for p in ps:
            if metres(p[0], p[1], fix['lat'], fix['lon']) < PLACE_M:
                p[2] = round(now)                      # same place, seen again
                return False
        ps.append([round(fix['lat'], 5), round(fix['lon'], 5), round(now)])
        del ps[:-MAX_PLACES]
        return True

    # --------------------------------------------------------------------------------------- the score
    def spread(self, t):
        """The greatest distance between two places this tag was heard at, in metres."""
        ps = t.get('places') or []
        best = 0.0
        for i in range(len(ps)):
            for j in range(i + 1, len(ps)):
                best = max(best, metres(ps[i][0], ps[i][1], ps[j][0], ps[j][1]))
        return best

    def score(self, t, now=None):
        """(level, [why]) - and the reasons are the point: a number nobody can argue with is one nobody
        should trust."""
        now = now or time.time()
        if t.get('ignored'):
            return NONE, ['you told the kit to ignore this one']
        if not t.get('sep_since'):
            return NONE, ['it is with its owner']
        why, lvl = [], LOW
        mins = (now - t['sep_since']) / 60.0
        why.append('separated and in range for %s' % ago(now - t['sep_since']))
        places = len(t.get('places') or [])
        if places >= 2:
            far = self.spread(t)
            why.append('heard at %d different places, up to %s apart'
                       % (places, '%d m' % far if far < 1000 else '%.1f km' % (far / 1000.0)))
            if places >= PLACES_HIGH or far >= FAR_M:
                lvl = HIGH
                why.append('turning up where you go is what following looks like')
            else:
                lvl = MEDIUM
        elif mins >= NEAR_MINS:
            lvl = MEDIUM
            why.append('long enough to be travelling with you rather than passed once')
        if places < 2:
            why.append('only one place so far' if places else 'no GPS fix yet, so this is on time alone')
        return lvl, why

    # ---------------------------------------------------------------------------------- what you told it
    def set(self, addr, what, now=None):
        """watch, unwatch, snooze, ignore or unignore one tag. Returns (ok, words)."""
        now = now or time.time()
        addr = str(addr or '').lower()
        t = self.tags.get(addr)
        if t is None:
            return False, 'that one is not in the list any more'
        if what == 'watch':
            t['watched'], t['snooze'] = True, 0
            msg = 'watching it: you will be told when it turns up, on whichever screen you are on'
        elif what == 'unwatch':
            t['watched'] = False
            msg = 'not watching it any more'
        elif what == 'snooze':
            t['snooze'] = now + SNOOZE_SECS
            msg = 'quiet about it for %s' % ago(SNOOZE_SECS)
        elif what == 'ignore':
            t['ignored'], t['watched'] = True, False
            msg = 'ignoring it from now on - use this for your own tags'
        elif what == 'unignore':
            t['ignored'] = False
            msg = 'not ignoring it any more'
        else:
            return False, 'bad request'
        self.save()
        return True, msg

    def quiet(self, t, now=None):
        """Is this tag one we should stay quiet about right now?"""
        now = now or time.time()
        return bool(t.get('ignored')) or (t.get('snooze') or 0) > now

    # ----------------------------------------------------------------------------------------- the card
    def trend(self, t, now=None):
        """CLOSER, FURTHER or STEADY, from the signal over the last minute."""
        h = [x for x in (t.get('hist') or []) if (now or time.time()) - x[0] <= 90]
        if len(h) < 3:
            return ''
        half = len(h) // 2
        a = sum(x[1] for x in h[:half]) / float(half)
        b = sum(x[1] for x in h[half:]) / float(len(h) - half)
        return 'CLOSER' if b - a > 3 else 'FURTHER' if a - b > 3 else 'STEADY'

    def card(self, addr, now=None):
        """Everything the card shows for one tag."""
        now = now or time.time()
        addr = str(addr or '').lower()
        t = self.tags.get(addr)
        if t is None:
            return None
        lvl, why = self.score(t, now)
        ps = t.get('places') or []
        return {'addr': addr, 'id': addr[-5:].replace(':', ''), 'prefix': addr[:8],
                'who': 'Apple AirTag or Find My tag' if t.get('proto') == 'find-my'
                       else 'Tracker (Apple/Google open spec)' if t.get('proto') else 'unknown',
                'proto': t.get('proto'), 'state': t.get('state'), 'batt': t.get('batt') or '',
                'first': round(t.get('first') or now), 'last': round(t.get('last') or now),
                'count': t.get('count', 0), 'rssi': t.get('rssi'),
                'here': (now - (t.get('last') or 0)) < GONE_SECS,
                'away_secs': round(now - t['sep_since']) if t.get('sep_since') else None,
                'away': ago(now - t['sep_since']) if t.get('sep_since') else '',
                'seen_secs': round(now - (t.get('first') or now)),
                'seen_for': ago(now - (t.get('first') or now)),
                'places': len(ps), 'spread_m': round(self.spread(t)) if len(ps) > 1 else 0,
                'trend': self.trend(t, now), 'level': lvl, 'conf': LEVEL[lvl], 'conf_word': WORD[lvl],
                'why': why, 'watched': bool(t.get('watched')), 'ignored': bool(t.get('ignored')),
                'snoozed': max(0, round((t.get('snooze') or 0) - now)),
                'hist': [list(x) for x in (t.get('hist') or [])[-30:]]}

    def flagged(self, now=None, level=MEDIUM):
        """The tags worth saying something about: suspicious enough, here now, and not silenced."""
        now = now or time.time()
        out = []
        for a, t in self.tags.items():
            if self.quiet(t, now) or now - (t.get('last') or 0) > GONE_SECS:
                continue
            lvl, _ = self.score(t, now)
            if lvl >= level or (t.get('watched') and t.get('sep_since')):
                out.append((a, lvl, t))
        out.sort(key=lambda x: (-x[1], -(x[2].get('rssi') or -120)))
        return out

    def words(self, addr, now=None):
        """One line for an alert."""
        c = self.card(addr, now)
        if not c:
            return ''
        s = '%s %s' % (c['conf_word'] or 'A tracker', 'is following you' if c['level'] >= HIGH
                       else 'has been with you' if c['level'] >= MEDIUM else 'is near you')
        s += ': %s, away from its owner %s' % (c['who'], c['away'] or 'for a while')
        if c['places'] > 1:
            s += ', heard at %d places' % c['places']
        return s

    # -------------------------------------------------------------------------------------------- the log
    def log(self, addr, now=None, fix=None, reason=''):
        """Write a FLAGGED tag down once, so an engagement report can cite it. Returns the path, or ''.

        Nothing that scores none is written: see below.
        """
        now = now or time.time()
        c = self.card(addr, now)
        if not c or not self.logdir:
            return ''
        # This file is "trackers this kit FLAGGED". A tag with its owner, or one you told the kit to
        # ignore, scores none - and writing those down would turn the file into a log of every Apple
        # device that walked past, which is the opposite of something a report can cite.
        if c['level'] <= NONE:
            return ''
        key = '%s/%s' % (addr, c['conf'])
        if key in self.logged:
            return ''
        row = [time.strftime('%Y-%m-%d %H:%M:%S', time.gmtime(now)), addr.upper(), c['who'],
               c['state'] or '', c['away'], str(c['count']), str(c['places']), str(c['spread_m']),
               str(c['rssi'] if c['rssi'] is not None else ''), c['conf'],
               ('%.5f' % fix['lat']) if fix else '', ('%.5f' % fix['lon']) if fix else '',
               (reason or '; '.join(c['why']))[:300]]
        path = os.path.join(self.logdir, 'trackers-%s.csv' % time.strftime('%Y%m%d', time.localtime(now)))
        try:
            os.makedirs(self.logdir, exist_ok=True)
            new = not os.path.exists(path) or os.path.getsize(path) == 0
            with open(path, 'a', encoding='utf-8', newline='') as fh:
                if new:
                    fh.write('# Trackers this kit flagged: times are UTC, places are where THE KIT was.\n')
                    fh.write('When,MAC,What,State,AwayFor,Sightings,Places,SpreadMetres,RSSI,'
                             'Confidence,KitLatitude,KitLongitude,Why\n')
                fh.write(','.join('"%s"' % f.replace('"', '""') if (',' in f or '"' in f) else f
                                  for f in row) + '\n')
        except OSError:
            return ''
        self.logged.add(key)
        self.save()
        return path
