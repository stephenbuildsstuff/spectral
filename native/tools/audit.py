#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Stephen Paul
"""A quality pass over every card of Spectral's window, run by the machine rather than by eye.

Each card is opened on a virtual screen, told to describe itself (`--run "dump FILE"`, which walks the live
item tree), and photographed. Then the rules below are applied to what it said. Nothing here looks at the kit's
screen and nothing touches the radio: the window only reads the server's state.

    python3 tools/audit.py /usr/libexec/spectral-native/spectral-native [--display :88] [--out DIR]
    python3 tools/audit.py BINARY --cards listen,ham        only those
    python3 tools/audit.py BINARY --json                    the findings as JSON, for a machine

The rules, and why each one is here:

  TYPE      every piece of text must be one of Theme's seven roles, and none under the floor. Before the
            standard there were fourteen sizes between 9.5 and 26, invented where they were used, and the
            smallest landed near four points on this panel - fine in a screenshot, poor on the kit.
  CONTRAST  text against the panel behind it, by WCAG: 4.5:1 for ordinary text, 3:1 for large. Settings read
            badly because its row names were a prose grey at the smallest size.
  CLIPPED   text cut off with no ellipsis to say so. A name that silently loses its end is a lie.
  OUTSIDE   anything drawn beyond the window and NOT inside something that scrolls, which on a fixed
            854x480 panel means it cannot be reached at all.
  COLLIDE   two pieces of text on top of each other.
  WARNINGS  anything QML said while the card was open.

Exit code 0 when nothing is found, 1 when something is.
"""
import argparse
import json
import os
import re
import subprocess
import sys
import time

CARDS = ['home', 'kit', 'listen', 'ham', 'scan', 'radar', 'police', 'adsb', 'ais', 'sat',
         'sensors', 'remotes', 'files', 'aprs', 'mesh', 'wifi', 'net', 'index']
# The roles are read from Theme.qml when it is beside us, so the audit cannot drift from the standard it is
# checking - it did, within the hour, and reported every `lead` in the window as off the scale. This table is
# only the fallback for running on the kit, where the source is not installed.
FALLBACK = {12: 'tiny', 13: 'small', 14: 'body', 15: 'lead', 17: 'title', 20: 'big', 26: 'display', 42: 'giant'}
FLOOR = 12                                  # tiny; nothing may be smaller


def theme_roles():
    here = os.path.dirname(os.path.abspath(__file__))
    path = os.path.join(here, '..', 'qml', 'Theme.qml')
    if not os.path.exists(path):
        return dict(FALLBACK), False
    out = {}
    for m in re.finditer(r'readonly property int (\w+): px\(([0-9.]+)\)', open(path).read()):
        out[float(m.group(2))] = m.group(1)
    return (out, True) if out else (dict(FALLBACK), False)


def scaled(n, scale):
    """Qt and QML round a half up; Python's round() rounds a half to even, which turned 15 x 1.5 into 22
    where the window draws 23, and called every `lead` in the app a mistake."""
    import math
    return int(math.floor(n * scale + 0.5))
BIG_TEXT = 28                               # device px at which WCAG's 3:1 applies instead of 4:1
# Qt says a Text is cut with Text.ElideNone == 0; anything else puts an ellipsis in.
ELIDE_NONE = 0


def lum(c):
    """WCAG relative luminance of #rrggbb."""
    out = []
    for i in (1, 3, 5):
        v = int(c[i:i + 2], 16) / 255.0
        out.append(v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4)
    return 0.2126 * out[0] + 0.7152 * out[1] + 0.0722 * out[2]


def contrast(a, b):
    la, lb = lum(a), lum(b)
    return (max(la, lb) + 0.05) / (min(la, lb) + 0.05)


def rect(i):
    return (i['x'], i['y'], i['x'] + i['w'], i['y'] + i['h'])


def inside(a, b):                            # is a wholly within b
    return a[0] >= b[0] - 1 and a[1] >= b[1] - 1 and a[2] <= b[2] + 1 and a[3] <= b[3] + 1


def overlap(a, b):
    w = min(a[2], b[2]) - max(a[0], b[0])
    h = min(a[3], b[3]) - max(a[1], b[1])
    return w * h if w > 0 and h > 0 else 0


def behind(items, k):
    """The colour of the last filled thing painted under this text and big enough to hold it. The dump is in
    paint order, so everything earlier is underneath."""
    r = rect(items[k])
    for j in range(k - 1, -1, -1):
        p = items[j]
        if 'fill' not in p or p['fill'] in ('#000000', 'transparent'):
            continue
        if p['fill'].startswith('#') and len(p['fill']) == 7 and inside(r, rect(p)):
            return p['fill']
    return None


def run_card(binary, card, display, out, scale, settle):
    dump = os.path.join(out, 'dump-%s.json' % card)
    shot = os.path.join(out, 'card-%s.png' % card)
    for f in (dump, shot):
        if os.path.exists(f):
            os.unlink(f)
    cmd = [binary, '--screen', card, '--software', '--scale', str(scale),
           '--run', 'wait %d;dump %s;shot %s;quit' % (settle, dump, shot)]
    env = dict(os.environ, DISPLAY=display)
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=90, env=env)
        err = p.stderr
    except subprocess.TimeoutExpired:
        return None, 'the window did not come back in 90 s'
    if not os.path.exists(dump):
        return None, 'no dump: ' + (err.strip().splitlines() or ['(nothing on stderr)'])[-1][:120]
    with open(dump) as f:
        return json.load(f), err


def audit(card, doc, err, scale, ROLES):
    found = []
    def say(kind, what, where=''):
        found.append({'card': card, 'rule': kind, 'what': what, 'where': where})

    roles = {scaled(n, scale): name for n, name in ROLES.items()}
    floor = scaled(FLOOR, scale)
    items = doc['items']
    win = (0, 0, doc['w'], doc['h'])
    texts = [i for i in items if 'text' in i and i['text'].strip()]

    for k, i in enumerate(items):
        if 'text' not in i or not i['text'].strip():
            continue
        label = '%r' % i['text'][:28]
        px = i.get('px', 0)
        if px and px not in roles:
            near = min(roles, key=lambda r: abs(r - px))
            say('TYPE', '%d px is not a role (nearest %s, %d px)' % (px, roles[near], near), label)
        if px and px < floor:
            say('TYPE', '%d px is under the floor of %d' % (px, floor), label)
        ink = i.get('ink')
        if ink and ink.startswith('#') and len(ink) == 7:
            bg = behind(items, k)
            if bg:
                c = contrast(ink, bg)
                want = 3.0 if px >= scaled(BIG_TEXT, scale) else 4.5
                if c < want:
                    say('CONTRAST', '%.1f:1 on %s, wants %.1f:1' % (c, bg, want), label)
        if i.get('truncated') and i.get('elide', ELIDE_NONE) == ELIDE_NONE:
            say('CLIPPED', 'cut off with no ellipsis (wants %d px, has %d)' % (i.get('iw', 0), i['w']), label)
        if not inside(rect(i), win) and not i.get('scrolls'):
            say('OUTSIDE', 'at %d,%d %dx%d, outside the %dx%d window' % (i['x'], i['y'], i['w'], i['h'], win[2], win[3]), label)

    for a in range(len(texts)):
        for b in range(a + 1, len(texts)):
            ra, rb = rect(texts[a]), rect(texts[b])
            ov = overlap(ra, rb)
            small = min((ra[2] - ra[0]) * (ra[3] - ra[1]), (rb[2] - rb[0]) * (rb[3] - rb[1]))
            if texts[a].get('scrolls') != texts[b].get('scrolls'):
                continue                         # one of them is scrolled away behind the other
            if small > 0 and ov > small * 0.55:
                say('COLLIDE', 'sits on %r' % texts[b]['text'][:20], '%r' % texts[a]['text'][:20])

    for line in (err or '').splitlines():
        if re.search(r'\b(QML|TypeError|ReferenceError|Unable|Cannot|is not a|binding loop)\b', line) \
           and 'dump ' not in line and 'shot ' not in line:
            say('WARNING', line.strip()[:140])
    return found


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('binary')
    ap.add_argument('--display', default=':88')
    ap.add_argument('--out', default='/tmp/spectral-audit')
    ap.add_argument('--cards', default='')
    ap.add_argument('--scale', type=float, default=1.5)
    ap.add_argument('--settle', type=int, default=2200, help='ms to let a card fill before it is read')
    ap.add_argument('--json', action='store_true')
    a = ap.parse_args()

    roles, from_source = theme_roles()
    if not a.json:
        print('type roles %s: %s\n' % ('from Theme.qml' if from_source else 'FALLBACK (source not here)',
                                       ', '.join('%s %g' % (v, k) for k, v in sorted(roles.items()))))
    os.makedirs(a.out, exist_ok=True)
    cards = [c.strip() for c in a.cards.split(',') if c.strip()] or CARDS
    all_found, seen = [], 0
    t0 = time.time()
    for card in cards:
        doc, err = run_card(a.binary, card, a.display, a.out, a.scale, a.settle)
        if doc is None:
            all_found.append({'card': card, 'rule': 'OPEN', 'what': err, 'where': ''})
            if not a.json:
                print('%-9s COULD NOT OPEN: %s' % (card, err))
            continue
        found = audit(card, doc, err, a.scale, roles)
        seen += len([i for i in doc['items'] if 'text' in i])
        all_found += found
        if not a.json:
            n = len(doc['items'])
            print('%-9s %3d items, %3d texts%s' % (card, n, len([i for i in doc['items'] if 'text' in i]),
                                                   '' if not found else '   %d to answer for' % len(found)))
    if a.json:
        print(json.dumps(all_found, indent=1))
    else:
        print('\n%d cards, %d pieces of text, %.0f s' % (len(cards), seen, time.time() - t0))
        if not all_found:
            print('NOTHING FOUND')
        else:
            by = {}
            for f in all_found:
                by.setdefault(f['rule'], []).append(f)
            print('%d findings: %s' % (len(all_found), ', '.join('%s %d' % (k, len(v)) for k, v in sorted(by.items()))))
            for rule in sorted(by):
                print('\n--- %s' % rule)
                for f in by[rule][:40]:
                    print('  %-9s %-34s %s' % (f['card'], f['where'], f['what']))
                if len(by[rule]) > 40:
                    print('  ... and %d more' % (len(by[rule]) - 40))
        print('\nshots and dumps in %s' % a.out)
    return 1 if all_found else 0


if __name__ == '__main__':
    sys.exit(main())
