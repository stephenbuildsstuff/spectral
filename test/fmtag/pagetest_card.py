# SPDX-License-Identifier: GPL-3.0-or-later
"""The tracker card on the radar, through the kit's own page server and screen.

Run test/fmtag/setup_tags.sh first: a stub room with trackers in every state, and the walking GPS stub, so
the watch can count PLACES - the strong half of "is it following me", and the half that cannot be tested
sitting still. Nothing real is touched and nothing is transmitted.

The cases that matter most are the ones that must NOT fire: the lamp gets no card, a tag with its owner
scores none however long it sits there, and an ignored tag goes quiet and stays quiet.
"""
import glob
import json
import os
import re
import subprocess
import sys
import time

from playwright.sync_api import sync_playwright

ok = True
TRACKDIR = '/home/kali/Recordings/Trackers'


def check(n, c, i=''):
    global ok
    ok = ok and bool(c)
    print(('PASS ' if c else 'FAIL ') + n + (' | ' + str(i) if i != '' else ''))


C = ['curl', '-s', '--noproxy', '127.0.0.1']
TOKEN = re.search(r"['\"]([0-9a-f]{32})['\"]",
                  subprocess.run(C + ['http://127.0.0.1:8090/'], capture_output=True, text=True).stdout).group(1)


def state(q=''):
    return json.loads(subprocess.run(C + ['http://127.0.0.1:8090/api/state?' + q],
                                     capture_output=True, text=True).stdout)


def post(o):
    return json.loads(subprocess.run(C + ['-X', 'POST', '-H', 'Content-Type: application/json',
                                          '-H', 'X-Digi-Token: ' + TOKEN, '-d', json.dumps(o),
                                          'http://127.0.0.1:8090/api/do'],
                                     capture_output=True, text=True).stdout)


def dev(k):
    return json.loads(subprocess.run(C + ['http://127.0.0.1:8090/api/radar/dev?key=' + k],
                                     capture_output=True, text=True).stdout)


# ------------------------------------------------- walk until the watch has places and has spoken up
rows, hi = [], None
for _ in range(150):
    d = state('radar=1')
    rows = [x for x in (d.get('radar') or {}).get('devs') or [] if x.get('tag')]
    hi = next((x for x in rows if (x['tag'].get('conf') or '') == 'high'), None)
    if hi and any('HIGH' in n['m'] for n in (d.get('notes') or [])):
        break
    time.sleep(2)
check('the watch gets to HIGH on a tag that keeps turning up where the kit goes', hi is not None,
      [(x['id'], x['tag'].get('conf'), x['tag'].get('places')) for x in rows])
sep_ut = next(x for x in rows if x['tag']['proto'] == 'unwanted-tracker' and x['tag']['sep'])
near_ut = next(x for x in rows if x['tag']['proto'] == 'unwanted-tracker' and not x['tag']['sep'])
sep_at = next(x for x in rows if x['tag']['proto'] == 'find-my' and x['tag']['sep'])
near_at = next(x for x in rows if x['tag']['proto'] == 'find-my' and not x['tag']['sep'])
check('...and a tag WITH its owner never climbs, however long it sits there',
      near_ut['tag'].get('conf') == 'none' and near_at['tag'].get('conf') == 'none',
      (near_ut['tag'].get('conf'), near_at['tag'].get('conf')))
check('...and has no away clock at all', not near_at['tag'].get('away'), near_at['tag'].get('away'))

# ---------------------------------------------------------- the alert reached a screen that is not the radar
notes = [n['m'] for n in (state().get('notes') or [])]
check('it spoke up about a tracker following you', any('is following you' in m for m in notes), notes[-2:])
check('...naming what it is and how long it has been away',
      any('away from its owner' in m for m in notes), notes[-1:] if notes else [])
check('...and said it at MEDIUM first, then again when it got worse',
      any('MED CONF' in m for m in notes) and any('HIGH CONF' in m for m in notes),
      [m[:14] for m in notes])
check('...and it is in the state the page polls from every screen, not only the radar-s own block',
      'notes' in state(), sorted(state())[:6])

# --------------------------------------------------------------------------------- it was written down
logs = sorted(glob.glob(os.path.join(TRACKDIR, '*.csv')))
check('a flagged tracker is written down', len(logs) == 1, logs)
lines = open(logs[0], encoding='utf-8').read().strip().splitlines()
check('...under a header saying whose position the coordinates are',
      'places are where THE KIT was' in lines[0], lines[0])
check('...with named columns an engagement report can quote',
      lines[1] == 'When,MAC,What,State,AwayFor,Sightings,Places,SpreadMetres,RSSI,Confidence,'
                  'KitLatitude,KitLongitude,Why', lines[1])
check('...a row at medium and another at high for the same tag',
      len([l for l in lines[2:] if ',medium,' in l]) >= 1 and
      len([l for l in lines[2:] if ',high,' in l]) >= 1, [l.split(',')[9] for l in lines[2:]])
check('...carrying the reason in words, not a bare number',
      any('what following looks like' in l or 'different places' in l for l in lines[2:]), lines[-1][-70:])
check('...and no tag that is with its owner is in it',
      not any(',none,' in l for l in lines[2:]), [l.split(',')[9] for l in lines[2:]])

# -------------------------------------------------------------------------------------- the card itself
p = dev(sep_ut['key'])
c = p.get('tagcard')
check('the details of a tracker carry the card', bool(c), sorted(p))
check('...with the over-time half the advertisement cannot give',
      c and c['away'] and c['places'] >= 2 and c['count'] > 1, c and (c['away'], c['places'], c['count']))
check('...and never the full address', c and len(c['id']) == 4 and 'addr' not in c, c and sorted(c)[:4])
check('the lamp gets no card', (dev(next(x['key'] for x in (state('radar=1').get('radar') or {})['devs']
                                         if (x.get('n') or '') == 'Desk lamp')) or {}).get('tagcard') is None)

with sync_playwright() as pw:
    br = pw.chromium.launch()
    pg = br.new_page(viewport={'width': 1280, 'height': 480})
    pg.goto('http://127.0.0.1:8090/#radar', wait_until='networkidle')
    pg.wait_for_timeout(3500)
    pg.evaluate("(k) => radarDetailOpen(k)", sep_ut['key'])
    pg.wait_for_timeout(2500)
    v = pg.evaluate("""() => ({
        card: !!document.querySelector('#r-detail .tcard'),
        conf: (document.querySelector('#r-detail .tconf') || {}).textContent,
        confcls: (document.querySelector('#r-detail .tconf') || {}).className,
        labels: [...document.querySelectorAll('#r-detail .tcard .rr .l')].map(e => e.textContent),
        meter: (document.querySelector('#r-detail .tmeter b') || {}).textContent,
        trend: [...document.querySelectorAll('#r-detail .tmeter i')].map(e => e.textContent),
        bars: document.querySelectorAll('#r-detail .tbars span.on').length,
        why: (document.querySelector('#r-detail .twhy') || {}).textContent,
        acts: [...document.querySelectorAll('#r-detail [data-tact]')].map(e => e.textContent),
        keys: (document.querySelector('#r-detail .rk') || {}).textContent})""")
    check('the card is drawn', v['card'])
    check('...with the confidence as a chip, coloured by how bad it is',
          v['conf'] == 'HIGH CONF' and 'high' in (v['confcls'] or ''), (v['conf'], v['confcls']))
    check('...the rows from the picture', v['labels'] == ['WHO', 'TAG', 'SEEN', 'OWNER', 'PLACES', 'BATTERY'],
          v['labels'])
    check('...the signal meter in dBm', v['meter'] and int(v['meter']) < 0, v['meter'])
    check('...with bars and a closer-or-further word', v['bars'] > 0 and v['trend'][-1] in
          ('CLOSER', 'FURTHER', 'STEADY', ''), (v['bars'], v['trend']))
    check('...and WHY it thinks so, in words', 'places' in (v['why'] or ''), v['why'])
    check('...and the five things you can do, as in the picture',
          v['acts'] == ['RING', 'WATCH', 'SNOOZE', 'IGNORE'], v['acts'])
    check('...with the keys line saying A opens them', 'A for what to do with it' in (v['keys'] or ''),
          v['keys'])

    # A inside the card opens the actions, rather than closing as it does on anything else
    m = pg.evaluate("""() => { const o = []; const mb = window.menuBox;
        window.menuBox = (t, d, opts) => o.push({t: t, d: d, opts: (opts || []).map(x => x.t)});
        radarKey({preventDefault: () => {}}, 'Enter', document.getElementById('r-detail'));
        window.menuBox = mb; return o[0] || null; }""")
    check('A on a tracker-s card opens what you can do with it', m is not None, m)
    check('...the five of them', m and len(m['opts']) == 5, m and m['opts'])
    check('...named so you can tell them apart',
          m and all(any(w in ' '.join(m['opts']) for w in (x,)) for x in ('RING', 'WATCH', 'SNOOZE', 'IGNORE')),
          m and m['opts'])
    check('...and the question carries the confidence and how long it has been away',
          m and 'CONF' in m['t'] and 'Away from its owner' in m['d'], m and (m['t'], m['d'][:50]))

    # WATCH and SNOOZE act at once; IGNORE asks first, because it is the one you cannot un-notice
    pg.evaluate("() => { const o=[]; window.__acts=o; const a=window.act; window.act=(x)=>{o.push(x); return a(x);}; }")
    pg.evaluate('() => document.querySelector(\'#r-detail [data-tact="watch"]\').click()')
    pg.wait_for_timeout(1200)
    sent = pg.evaluate("() => window.__acts")
    check('WATCH asks the kit to watch it, with no question first',
          sent and sent[-1]['a'] == 'tag_set' and sent[-1]['cmd'] == 'watch', sent)
    pg.evaluate('() => document.querySelector(\'#r-detail [data-tact="snooze"]\').click()')
    pg.wait_for_timeout(1200)
    sent = pg.evaluate("() => window.__acts")
    check('SNOOZE too', sent and sent[-1]['cmd'] == 'snooze', sent[-1] if sent else None)
    box = pg.evaluate("""() => { const o = []; const cb = window.confirmBox;
        window.confirmBox = (q, d, yes) => o.push({q: q, d: d});
        document.querySelector('#r-detail [data-tact="ignore"]').click();
        window.confirmBox = cb; return o[0] || null; }""")
    check('IGNORE asks first, because it silences a tag for good', box is not None, box)
    check('...and says it is for your OWN tags', box and 'your OWN tags' in box['d'], box and box['d'])
    check('...and points at Snooze when you are not sure', box and 'use Snooze' in box['d'])

    # RING goes down the same path the Beep button does: a separated tag only, and it asks
    ring = pg.evaluate("""() => { const o = []; const cb = window.confirmBox;
        window.confirmBox = (q, d, yes) => o.push(q);
        document.querySelector('#r-detail [data-tact="ring"]').click();
        window.confirmBox = cb; return o[0] || ''; }""")
    check('RING asks before it transmits, naming the tag', ring.startswith('Make ') and 'beep?' in ring, ring)
    # ---- RING ALL: the one you use when something has been planted on you and you do not know which
    pg.evaluate("() => radarDetailClose()")
    pg.wait_for_timeout(800)
    b = pg.evaluate("""() => { const e = document.getElementById('rb-ringall');
        return {there: !!e, shown: e && e.offsetParent !== null, text: e && e.textContent}; }""")
    check('the radar has a Ring all button', b['there'] and b['shown'], b)
    check('...counting everything it would TRY, which is no longer only the separated ones',
          b['text'] == 'Ring all 2', b['text'])
    box = pg.evaluate("""() => { const o = []; const cb = window.confirmBox;
        window.confirmBox = (q, d) => o.push({q: q, d: d});
        document.getElementById('rb-ringall').click();
        window.confirmBox = cb; return o[0] || null; }""")
    check('it asks first, with the number', box and box['q'] == 'Ring all 2 tags?', box and box['q'])
    check('...saying what it is FOR', box and 'planted on you' in box['d'], box and box['d'][:70])
    check('...that it rings them one at a time, loudest first',
          box and 'ONE AT A TIME' in box['d'] and 'loudest signal first' in box['d'])
    check('...so you can stop when you hear it', box and 'stop as soon' in box['d'])
    check('...how many of them will probably refuse, and that it is the TAG refusing',
          box and '1 of them say they are WITH THEIR OWNER' in box['d']
          and 'that is the tag enforcing it, not the kit' in box['d'], box and box['d'])
    check('...and WHY they are tried anyway, which is the whole reason the gate came out',
          box and 'never leaves that state' in box['d'], box and box['d'])
    check('...and that it transmits and is logged',
          box and 'kit transmits' in box['d'] and 'transmit log' in box['d'])
    br.close()

# ---- the sweep itself, through the api
n_before = len(state().get('notes') or [])
r = post({'a': 'tag_ring_all'})
check('a sweep starts', r.get('ok') is True, r.get('msg'))
check('...saying how many and in what order',
      'ringing 2 tags' in (r.get('msg') or '') and 'loudest' in (r.get('msg') or ''), r.get('msg'))
check('...and that a with-owner refusal will be the tag-s answer, not the kit-s',
      'the tag-s answer, not ours' in (r.get('msg') or ''), r.get('msg'))
sw = None
for _ in range(20):
    T = state().get('tags') or {}
    sw = T.get('sweep')
    if T.get('state') == 'working' and sw:
        break
    time.sleep(1)
check('...and reports as it goes rather than at the end', sw is not None and 'total' in sw, sw)
r = post({'a': 'tag_ring_all', 'stop': True})
check('the stop is accepted while it runs', r.get('ok') is True, r.get('msg'))
for _ in range(40):
    T = state().get('tags') or {}
    if T.get('state') in ('done', 'failed'):
        break
    time.sleep(1)
check('...and it stops', T.get('state') in ('done', 'failed'), T.get('state'))
check('...with no traceback, whatever Bluetooth said on this box',
      'Traceback' not in (T.get('msg') or ''), (T.get('msg') or '')[:70])
for _ in range(25):
    if ((state('radar=1').get('radar') or {}).get('on')):
        break
    time.sleep(1)
check('the radar comes back after a sweep', (state('radar=1').get('radar') or {}).get('on') is True)

# ---- what the kit was told is remembered, and the card says so.
# The sweep stopped the radar and cleared its list, so the keys have to be found again: a key is only
# good while the device is in the list, which is itself worth knowing.
for _ in range(40):
    again = [x for x in (state('radar=1').get('radar') or {}).get('devs') or []
             if (x.get('tag') or {}).get('proto') == 'find-my' and (x.get('tag') or {}).get('sep')]
    if again:
        sep_at = again[0]
        break
    time.sleep(1)
r = post({'a': 'tag_set', 'key': sep_at['key'], 'cmd': 'ignore'})
check('a tag can be ignored', r.get('ok') is True and 'your own tags' in (r.get('msg') or ''), r.get('msg'))
c = (dev(sep_at['key']) or {}).get('tagcard') or {}
check('...the card shows it is ignored', c.get('ignored') is True, c.get('ignored'))
check('...and scores none, saying that is WHY rather than that it is innocent',
      c.get('conf') == 'none' and 'told the kit to ignore' in ' '.join(c.get('why') or []), c.get('why'))
before = len(open(sorted(glob.glob(os.path.join(TRACKDIR, '*.csv')))[0], encoding='utf-8').read().splitlines())
time.sleep(8)
after = len(open(sorted(glob.glob(os.path.join(TRACKDIR, '*.csv')))[0], encoding='utf-8').read().splitlines())
check('...and nothing more is written about it', after == before, (before, after))
post({'a': 'tag_set', 'key': sep_at['key'], 'cmd': 'unignore'})
check('un-ignoring is offered too', ((dev(sep_at['key']) or {}).get('tagcard') or {}).get('ignored') is False)

print('\n%s' % ('ALL PASS' if ok else 'SOMETHING FAILED'))
sys.exit(0 if ok else 1)
