# SPDX-License-Identifier: GPL-3.0-or-later
"""Trackers through the kit's own page server and screen: the owner state where you can see it, and every
refusal the beep has to make. Run test/fmtag/setup_tags.sh first.

The room is a stub: a tracker built to the Apple/Google open spec in each state, an AirTag in each state,
and a desk lamp. Nothing real is touched, and nothing is beeped - this box has no Bluetooth, which is
itself one of the cases worth proving, because the screen has to say so rather than fall over.
"""
import os
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the checkout this test is in
import json
import os
import re
import subprocess
import sys
import time

from playwright.sync_api import sync_playwright

sys.path.insert(0, (REPO + '/share'))
import fmtag as F                                                        # noqa: E402

ok = True


def check(n, c, i=''):
    global ok
    ok = ok and bool(c)
    print(('PASS ' if c else 'FAIL ') + n + (' | ' + str(i) if i != '' else ''))


page = subprocess.run(['curl', '-s', '--noproxy', '127.0.0.1', 'http://127.0.0.1:8090/'],
                      capture_output=True, text=True).stdout
TOKEN = re.search(r"['\"]([0-9a-f]{32})['\"]", page).group(1)


def post(obj):
    out = subprocess.run(['curl', '-s', '--noproxy', '127.0.0.1', '-X', 'POST',
                          '-H', 'Content-Type: application/json', '-H', 'X-Digi-Token: ' + TOKEN,
                          '-d', json.dumps(obj), 'http://127.0.0.1:8090/api/do'],
                         capture_output=True, text=True).stdout
    try:
        return json.loads(out)
    except ValueError:
        return {'raw': out[:200]}


def state(q=''):
    return json.loads(subprocess.run(['curl', '-s', '--noproxy', '127.0.0.1',
                                      'http://127.0.0.1:8090/api/state?' + q],
                                     capture_output=True, text=True).stdout)


# ------------------------------------------------------------------- the radar hears the room and reads it
devs = []
for _ in range(40):
    devs = (state('radar=1').get('radar') or {}).get('devs') or []
    if len([d for d in devs if d.get('tag')]) >= 4:
        break
    time.sleep(1)
tags = {d['id']: d for d in devs if d.get('tag')}
check('four of the five are read as trackers', len(tags) == 4, sorted(tags))
lamp = [d for d in devs if 'Desk lamp' in ((d.get('n') or '') + (d.get('h') or ''))]
check('...and the desk lamp is not one of them', lamp and not any(d['id'] in tags for d in lamp),
      [(d['id'], d.get('n'), d.get('h')) for d in devs])
by = {}
for d in tags.values():
    by[(d['tag']['proto'], d['tag']['st'])] = d
check('a tracker on the open spec, separated', ('unwanted-tracker', 'separated') in by, sorted(by))
check('...and one with its owner', ('unwanted-tracker', 'near-owner') in by, sorted(by))
check('an AirTag, separated', ('find-my', 'separated') in by, sorted(by))
check('...and one with its owner', ('find-my', 'near-owner') in by, sorted(by))

sep_ut = by[('unwanted-tracker', 'separated')]
sep_at = by[('find-my', 'separated')]
near_ut = by[('unwanted-tracker', 'near-owner')]
near_at = by[('find-my', 'near-owner')]
check('the separated AirTag reports its battery', sep_at['tag']['bw'] == 'low', sep_at['tag'])
check('...and the one with its owner reports NONE, which is the bug this corrects',
      near_at['tag']['bw'] == '' and near_at['tag']['batt'] is None, near_at['tag'])
check('the open-spec tracker reports no battery either, because its advert has no room for one',
      sep_ut['tag']['batt'] is None, sep_ut['tag'])
check('only the separated open-spec tracker has nothing stopping it', sep_ut['tag']['why'] == '',
      sep_ut['tag']['why'])
check('a tag with its owner has nothing stopping it either, now the gate is gone',
      near_ut['tag']['why'] == '', near_ut['tag']['why'])
check('...but the card WARNS what the tag will probably answer',
      'WITH ITS OWNER' in near_ut['tag']['maybe']
      and 'the tag enforces that, not us' in near_ut['tag']['maybe'], near_ut['tag']['maybe'])
check('...and a separated one carries no such warning', sep_ut['tag']['maybe'] == '',
      sep_ut['tag']['maybe'])
check('a separated AirTag says its write is not published yet',
      'not published' in sep_at['tag']['why'] and 'measured' in sep_at['tag']['why'], sep_at['tag']['why'])
check('no full address reaches the page', all(len(d['id']) == 4 for d in devs), [d['id'] for d in devs][:4])

T = state().get('tags') or {}
check('the kit offers the beep and is idle', T.get('ok') is True and T.get('state') == 'idle', T)
check('...and carries the published 5-30 second range, 12 recommended', T.get('secs') == [5, 30, 12],
      T.get('secs'))

# ---------------------------------------------------------------------------------- what it refuses, live
# What is left to refuse is about THIS KIT and not about the tag: something that is not a tracker, and an
# AirTag whose write nobody has published. Owner state is not on that list any more, on purpose - and a
# refusal that IS on the list has to come back at once, without the radio being touched for it.
r = post({'a': 'tag_sound', 'key': 'not-a-key'})
check('a key that is not a key is refused at the door', r.get('ok') is False, r.get('msg'))
r = post({'a': 'tag_sound', 'key': '0' * 10})
check('a key for nothing in the list is refused', r.get('ok') is False
      and 'not in the list' in (r.get('msg') or ''), r.get('msg'))
r = post({'a': 'tag_sound'})
check('no key at all is refused', r.get('ok') is False, r.get('msg'))
r = post({'a': 'tag_sound', 'key': lamp[0]['key']})
check('a device that is not a tracker at all is refused', r.get('ok') is False
      and 'not a tracker' in (r.get('msg') or ''), r.get('msg'))

# A separated AirTag: the write is not published, so it must refuse rather than guess one.
on_before = (state('radar=1').get('radar') or {}).get('on')
r = post({'a': 'tag_sound', 'key': sep_at['key']})
check('a separated AirTag is refused, and says why in full',
      r.get('ok') is False and 'not published' in (r.get('msg') or ''), r.get('msg'))
check('...straight away, with the radar never stopped to find that out',
      (state('radar=1').get('radar') or {}).get('on') == on_before)
T = state().get('tags') or {}
check('...and the state records that reason', T.get('state') == 'failed'
      and 'not published' in (T.get('msg') or ''), T)

# AND THE ONE THE GATE USED TO BLOCK: a tracker standing next to its owner is attempted now. This box has
# no Bluetooth at all, so what matters is that the kit took it to the radio instead of pre-judging it.
r = post({'a': 'tag_sound', 'key': near_ut['key']})
check('a tag with its owner is ATTEMPTED, not refused by the kit', r.get('ok') is True, r.get('msg'))
for _ in range(40):
    T = state().get('tags') or {}
    if T.get('state') in ('done', 'failed'):
        break
    time.sleep(1)
check('...and what comes back is from the attempt, not from a pre-judgement',
      T.get('state') in ('done', 'failed') and 'with its owner' not in (T.get('msg') or ''), T)
for _ in range(25):                                  # the radar has to come back before the next press
    if (state('radar=1').get('radar') or {}).get('on'):
        break
    time.sleep(1)

# The one that is allowed: this box has no Bluetooth at all, so what matters is that it says so.
before = (state('radar=1').get('radar') or {}).get('on')
post({'a': 'tag_sound', 'key': sep_ut['key']})
for _ in range(40):
    T = state().get('tags') or {}
    if T.get('state') in ('done', 'failed'):
        break
    time.sleep(1)
check('a separated tracker is attempted', T.get('state') in ('done', 'failed'), T)
check('...and with no Bluetooth here it says so plainly rather than falling over',
      bool(T.get('msg')) and 'Traceback' not in (T.get('msg') or ''), (T.get('state'), T.get('msg'))[:2])
for _ in range(20):                                  # and the radar has to come back afterwards
    on = (state('radar=1').get('radar') or {}).get('on')
    if on:
        break
    time.sleep(1)
check('the radar is running again after the attempt', on is True, on)
for _ in range(30):                                  # ...and hears the room again
    n = len(((state('radar=1').get('radar')) or {}).get('devs') or [])
    if n >= 4:
        break
    time.sleep(1)
check('...and hears the room again', n >= 4, n)

# ------------------------------------------------------------------------------------------ the screen
with sync_playwright() as pw:
    br = pw.chromium.launch()
    pg = br.new_page(viewport={'width': 1280, 'height': 480})
    pg.goto('http://127.0.0.1:8090/#radar', wait_until='networkidle')
    pg.wait_for_timeout(4000)
    rows = pg.evaluate("() => [...document.querySelectorAll('#r-list .item')].map(e => e.textContent)")
    check('the list says SEPARATED on the rows that are', len([t for t in rows if 'SEPARATED' in t]) == 2,
          [t[:46] for t in rows])
    check('...and "with owner" on the rows that are', len([t for t in rows if 'with owner' in t]) == 2,
          [t[:46] for t in rows])
    check('...with the battery only on the separated AirTag',
          len([t for t in rows if 'batt low' in t]) == 1, [t[:50] for t in rows if 'batt' in t])
    red = pg.evaluate("""() => [...document.querySelectorAll('#r-list .item')]
        .filter(e => e.textContent.includes('SEPARATED'))
        .map(e => getComputedStyle(e.querySelector('b')).color)""")
    check('...and SEPARATED is drawn in the alarm colour', len(set(red)) == 1 and 'rgb' in red[0], red)
    b = pg.evaluate("""() => { const e = document.getElementById('rb-beep');
        return {there: !!e, shown: e && e.offsetParent !== null, text: e && e.textContent,
                hot: e && e.classList.contains('hot')}; }""")
    check('the radar has a Beep button', b['there'] and b['shown'], b)
    # The label names the tag it is pointed at whenever there is one - that is what gets beeped, and having
    # it on the button is better than a count, because the count never tells you WHICH.
    check('...and names the tag it is pointed at', (b['text'] or '').startswith('Beep ')
          and 'Beep a tag' not in (b['text'] or ''), b['text'])
    # pressing it with the D-pad on a tag that is with its owner must ASK - and the question has to say
    # what the tag will probably answer, and whose rule that is, rather than refusing on the kit's behalf.
    box = pg.evaluate("""(key) => { const o = []; const cb = window.confirmBox; const t = window.toast;
        window.confirmBox = (q, d, yes) => o.push({q: q, d: d});
        window.toast = (m, bad) => o.push({toast: String(m)});
        const el = document.querySelector('#r-list .item[data-key="' + key + '"]');
        if (el) el.focus();
        document.getElementById('rb-beep').click();
        window.confirmBox = cb; window.toast = t; return o[0] || null; }""", near_ut['key'])
    check('pressing it on a tag with its owner ASKS rather than refusing',
          box and 'beep' in ((box.get('q') or '')).lower(), box)
    check('...and the question says it will probably refuse, and that the TAG is the one refusing',
          'WITH ITS OWNER' in (box.get('d') or '') and 'the tag enforces that, not the kit'
          in (box.get('d') or ''), (box.get('d') or '')[:150])
    check('...and says it is worth trying if somebody nearby planted it',
          'somebody nearby planted it' in (box.get('d') or ''), (box.get('d') or '')[:200])
    said = pg.evaluate("""(key) => { const o = []; const t = window.toast;
        window.toast = (m, bad) => o.push(String(m));
        const el = document.querySelector('#r-list .item[data-key="' + key + '"]');
        if (el) el.focus();
        document.getElementById('rb-beep').click();
        window.toast = t; return o; }""", sep_at['key'])
    check('...and on a separated AirTag that its write is not published',
          said and 'not published' in said[0], said)
    # on one it CAN do, it must ask first, and the question has to say what it does
    box = pg.evaluate("""(key) => { const o = []; const cb = window.confirmBox;
        window.confirmBox = (q, d, yes) => o.push({q: q, d: d});
        const el = document.querySelector('#r-list .item[data-key="' + key + '"]');
        if (el) el.focus();
        document.getElementById('rb-beep').click();
        window.confirmBox = cb; return o[0] || null; }""", sep_ut['key'])
    check('on a separated tracker it asks first', box and 'beep' in (box['q'] or '').lower(), box and box['q'])
    check('...and says the kit transmits', 'the kit transmits' in (box['d'] or ''), box and box['d'])
    check('...and that it goes in the transmit log', 'transmit log' in (box['d'] or ''))
    check('...and that the TAG decides how long', 'tag decides how long' in (box['d'] or ''))
    check('...and that the radar pauses', 'radar pauses' in (box['d'] or ''))
    check('...and one tag at a time', 'One tag at a time' in (box['d'] or ''))
    # ---- SELECTING ONE AND BEEPING IT, driven the way the kit is driven. This is the case the first
    # version got wrong: the D-pad has to leave the list to reach the button, and reading the live focus
    # alone meant the pick was forgotten and a DIFFERENT tag was targeted.
    def pick_then_button(key):
        return pg.evaluate("""(key) => {
            const row = document.querySelector('#r-list .item[data-key="' + key + '"]');
            if (!row) return {no: 'no such row'};
            row.focus();                                   // the D-pad lands on the tag
            const picked = radarPicked;
            document.getElementById('rb-beep').focus();    // ...and then moves to the button to press it
            renderRadar();
            const t = beepTarget();
            return {picked: picked, onButton: document.activeElement.id,
                    label: document.getElementById('rb-beep').textContent,
                    target: t.dev ? t.dev.key : null, wasPicked: t.picked};
        }""", key)

    r = pick_then_button(sep_ut['key'])
    check('picking a tag then moving to the button keeps the pick',
          r['picked'] == sep_ut['key'] and r['onButton'] == 'rb-beep', r)
    check('...and the button is still aimed at the tag that was picked, not another one',
          r['target'] == sep_ut['key'] and r['wasPicked'] is True, r)
    check('...and the label names it, so you can see which one before pressing',
          r['label'].startswith('Beep ') and 'not' not in r['label'], r['label'])

    # the dangerous case: pick a tag that CANNOT be beeped while a separated one is also in range. It must
    # not quietly retarget to the separated one.
    r = pick_then_button(near_ut['key'])
    check('picking a tag that is with its owner does NOT retarget to the separated one',
          r['target'] == near_ut['key'], r)
    check('...and the button names IT, because it is tried like any other now',
          r['label'] == 'Beep ' + (near_ut.get('n') or 'tag ' + near_ut['id']), r['label'])
    box = pg.evaluate("""(key) => { const o = []; const cb = window.confirmBox; const t = window.toast;
        window.confirmBox = (q, d, yes) => o.push({q: q, d: d});
        window.toast = (m) => o.push({toast: String(m)});
        document.querySelector('#r-list .item[data-key="' + key + '"]').focus();
        document.getElementById('rb-beep').focus();
        document.getElementById('rb-beep').click();
        window.confirmBox = cb; window.toast = t; return o[0] || null; }""", near_ut['key'])
    check('...and pressing it asks about THAT tag, not about something else',
          box and (near_ut.get('n') or near_ut['id']) in (box.get('q') or ''), box)

    # the one that genuinely cannot be done: a separated AirTag, whose write nobody has published. That is
    # OUR gap, so it is the kit that says no - and it must not quietly retarget to a tag it can do.
    r = pick_then_button(sep_at['key'])
    check('picking a separated AirTag does NOT retarget to the tag the kit can beep',
          r['target'] == sep_at['key'], r)
    check('...and the button says so rather than looking ready', r['label'].startswith('Beep: not'), r['label'])
    said = pg.evaluate("""(key) => { const o = []; const t = window.toast;
        window.toast = (m) => o.push(String(m));
        document.querySelector('#r-list .item[data-key="' + key + '"]').focus();
        document.getElementById('rb-beep').focus();
        document.getElementById('rb-beep').click();
        window.toast = t; return o; }""", sep_at['key'])
    check('...and pressing it explains, rather than beeping something else',
          said and 'not published' in said[0], said)

    # A row that is a row but NOT a radar device - the router row, or a Flock row - must not fall through to
    # a separated tag either. (A pick that is not a row at all is dropped by the draw; that is the next check.)
    r = pg.evaluate("""() => { document.getElementById('rb-beep').focus();
        radarPicked = 'router';
        const t = beepTarget();
        const was = {dev: t.dev ? t.dev.key : null, picked: t.picked};
        radarPicked = ''; return was; }""")
    check('a picked row that is not a device does not fall through to a separated tag',
          r['dev'] is None and r['picked'] is True, r)
    said = pg.evaluate("""() => { const o = []; const t = window.toast;
        window.toast = (m) => o.push(String(m));
        document.getElementById('rb-beep').focus();
        radarPicked = 'router';
        document.getElementById('rb-beep').click();
        window.toast = t; radarPicked = ''; return o; }""")
    check('...and pressing it refuses rather than beeping anything',
          said and 'not a device this can beep' in said[0], said)

    # with nothing picked it falls back to the nearest separated tag, and NAMES it, so the fallback is
    # visible on the button instead of being a surprise after the press
    r = pg.evaluate("""() => { radarPicked = ''; document.getElementById('rb-beep').focus(); renderRadar();
        const t = beepTarget();
        return {label: document.getElementById('rb-beep').textContent,
                dev: t.dev ? t.dev.key : null, picked: t.picked}; }""")
    check('with nothing picked it offers the nearest separated tag',
          r['picked'] is False and r['dev'] == sep_ut['key'], r)
    check('...and the label names it rather than leaving you guessing',
          r['label'].startswith('Beep ') and 'not' not in r['label'], r['label'])
    box = pg.evaluate("""() => { const o = []; const cb = window.confirmBox;
        window.confirmBox = (q, d) => o.push(q);
        radarPicked = '';
        document.getElementById('rb-beep').focus();
        document.getElementById('rb-beep').click();
        window.confirmBox = cb; return o[0] || ''; }""")
    check('...and the question names it too, so the fallback is never silent',
          box.startswith('Make ') and 'beep?' in box, box)

    # a pick that is no longer a row at all is dropped by the next draw
    gone = pg.evaluate("""() => { radarPicked = 'ffffffffff'; radarListDraw([['a', 'x']]); return radarPicked; }""")
    check('a pick that has left the list is dropped', gone == '', gone)

    # the Index entry
    e = pg.evaluate("() => IDX.filter(x => x[0] === 'tagown').map(x => [x[3], x[4], x[5], x[6]])")
    check('the Index has it under the Radar', e and e[0][:3] == ['inside', 'Home → Radar', 'radar'], e and e[0][:3])
    note = e[0][3] if e else ''
    check('...and the entry records the measurement, not just the papers',
          'MEASURED on this kit' in note and '100' in note, note[:60])
    check('...and what that measurement corrected', 'battery full' in note)
    check('...and that an AirTag is not covered yet', 'AN AIRTAG IS NOT COVERED YET' in note)
    check('...and the one-at-a-time rule', 'ONE tag at a time' in note and 'BLESpam line' in note)
    hits = pg.evaluate("""() => ['airtag', 'separated', 'stalking', 'beep', 'unwanted tracker'].map(
        q => IDX.filter(x => (x[1] + ' ' + x[2]).toLowerCase().includes(q)).map(x => x[0]))""")
    check('...and the words someone would type find it', all('tagown' in h for h in hits), hits)
    off = pg.evaluate("""() => [...document.querySelectorAll('#v-radar *')].filter(e => {
        if (e.closest('#r-list') || e.closest('#r-detail') || e.tagName === 'CANVAS') return false;
        const r = e.getBoundingClientRect();
        return r.width > 0 && (r.right > innerWidth + 1 || r.bottom > innerHeight + 1); })
        .map(e => e.tagName + '#' + (e.id || ''))""")
    check('the new button did not push anything off the kit-s screen', not off, off[:4])
    br.close()

print('\n%s' % ('ALL PASS' if ok else 'SOMETHING FAILED'))
sys.exit(0 if ok else 1)
