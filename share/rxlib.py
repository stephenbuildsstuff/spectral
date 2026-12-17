# SPDX-License-Identifier: GPL-3.0-or-later
"""rxlib.py: the receiver's favorites, groups and band presets (the radio app's Lists panel), and the receiver's
settings with their choices.   (Spectral, 17 Nov 2026)

Kept in the desktop user's own file, ~/.config/digi-radio/favorites.json:
  {"v": 1, "seq": 7, "groups": [
     {"id": "fav", "name": "Favorites", "kind": "list", "items": [{"n": "Weather", "f": 162550000, "m": "nfm"}]},
     {"id": "air", "name": "Aviation", "kind": "range", "start": 118000000, "stop": 136975000, "step": 25000,
      "m": "am", "names": {"121500000": "Guard (emergency)"}},
     ...]}
"list" groups hold items (a name, the frequency in Hz, a mode and, if set, a bandwidth); "range" groups are bands:
every step from start to stop. The first time, the file is made from the app's bands (FM broadcast, AM broadcast,
NOAA, aviation, marine, CB, FRS/GMRS, MURS, fire and EMS) plus any SDR++ or Gqrx bookmark lists not already in them.
The "ps" group (police, fire and EMS near the kit) is never stored: the page server makes it from the FCC list.
Used by the page server (radio_hub.py) and the receiver (digi-listen.py); both run as the desktop user.
"""
import json
import os
import re
import time

MODES = ('wfm', 'nfm', 'am', 'usb', 'lsb', 'cw', 'dsb', 'raw')
DEF_BW = {'wfm': 200000, 'nfm': 12500, 'am': 8000, 'usb': 2800, 'lsb': 2800, 'cw': 500, 'dsb': 6000, 'raw': 48000}
BW_LIMITS = {'wfm': (50000, 250000), 'nfm': (3000, 40000), 'am': (1000, 20000), 'usb': (500, 4000), 'lsb': (500, 4000),
             'cw': (50, 2000), 'dsb': (1000, 20000), 'raw': (48000, 48000)}
# the receiver's settings: the choices the D-pad steps through (the page shows them, the receiver checks them)
OPTS = {
    'bw': {'wfm': [50000, 100000, 150000, 180000, 200000, 220000, 250000],
           'nfm': [4000, 6250, 8330, 10000, 12500, 16000, 20000, 25000, 30000],
           'am': [3000, 4000, 5000, 6000, 8000, 10000, 12000, 15000, 20000],
           'usb': [1800, 2100, 2400, 2700, 2800, 3000, 3600], 'lsb': [1800, 2100, 2400, 2700, 2800, 3000, 3600],
           'cw': [100, 200, 300, 500, 800, 1000, 1500], 'dsb': [3000, 5000, 6000, 8000, 10000, 12000], 'raw': [48000]},
    'step': [1, 10, 50, 100, 500, 1000, 2500, 5000, 6250, 8330, 10000, 12500, 25000, 50000, 100000, 200000, 500000, 1000000],
    'zoom': [0, 400000, 200000, 100000, 50000, 25000, 10000, 5000],          # span on screen; 0 = all the SDR hears
    'agc': ['fast', 'med', 'slow'],
    'deemph': [75, 50, 530, 750, 0],                                          # microseconds; 0 = off
    'stereo': [False, True], 'rds': [True, False], 'tone': [True, False], 'bias': [False, True], 'dcblock': [False, True],
    'pitch': [400, 500, 600, 700, 800, 900, 1000],
    'rate': [960000, 1024000, 1400000, 1800000, 2048000, 2400000],
    'fft': [1024, 2048, 4096, 8192],
    'fps': [5, 10, 15, 20, 25],
    'engine': ['flowgraph', 'digirx'],        # which receiver does the work (digirx is the lean one)
    'avg': [1.0, 0.7, 0.5, 0.35, 0.2, 0.1],                                   # spectrum smoothing (1 = none)
    'hang': [0.5, 1.0, 2.0, 2.5, 3.0, 5.0, 8.0],                              # seconds a scan waits after a signal ends
    'wfmin': [-10, -6, -4, -2, 0, 2, 4, 6, 10],                               # waterfall colours: dB over the noise
    'wfmax': [20, 25, 30, 35, 40, 45, 50, 55],
}
# R820T / R860 tuner gains (dB), as librtlsdr lists them
RTL_GAINS = [0.0, 0.9, 1.4, 2.7, 3.7, 7.7, 8.7, 12.5, 14.4, 15.7, 16.6, 19.7, 20.7, 22.9, 25.4, 28.0, 29.7, 32.8, 33.8,
             36.4, 37.2, 38.6, 40.2, 42.1, 43.4, 43.9, 44.5, 48.0, 49.6]
FMIN, FMAX = 100000, 6000000000            # what any source could tune; each source checks its own range
MAX_GROUPS, MAX_ITEMS, MAX_RANGE = 60, 600, 4000
NAME_LEN = 40
SDRPP_MODES = {0: 'nfm', 1: 'wfm', 2: 'am', 3: 'dsb', 4: 'usb', 5: 'cw', 6: 'lsb', 7: 'raw'}
GQRX_MODES = {'narrow fm': 'nfm', 'wfm (mono)': 'wfm', 'wfm (stereo)': 'wfm', 'wfm (oirt)': 'wfm', 'am': 'am',
              'am-sync': 'am', 'lsb': 'lsb', 'usb': 'usb', 'cw-l': 'cw', 'cw-u': 'cw', 'raw i/q': 'raw'}


def home():
    return os.path.expanduser('~')


def guess_mode(mhz):
    """The usual mode on a frequency (when none was given): broadcast AM and FM, airband and CB in AM, else NFM."""
    mhz = float(mhz)
    if 0.52 <= mhz <= 1.71 or 118.0 <= mhz < 137.0 or 26.96 <= mhz <= 27.41:
        return 'am'
    if 87.5 <= mhz <= 108.0:
        return 'wfm'
    if mhz < 30.0:
        return 'usb' if mhz >= 10.0 else 'lsb' if 1.8 <= mhz < 10.0 else 'am'
    return 'nfm'


def path():
    return os.path.join(home(), '.config', 'digi-radio', 'favorites.json')


def clean_name(s):
    s = re.sub(r'[\x00-\x1f\x7f]', '', str(s or '')).strip()
    return s[:NAME_LEN]


def clean_mode(m, default='nfm'):
    m = str(m or '').lower()
    return m if m in MODES else default


def clean_bw(m, bw):
    try:
        bw = int(round(float(bw)))
    except (TypeError, ValueError):
        return None
    lo, hi = BW_LIMITS[m]
    return max(lo, min(hi, bw))


def clean_f(f):
    try:
        f = int(round(float(f)))
    except (TypeError, ValueError, OverflowError):      # OverflowError: an infinity (JSON's 1e999)
        return None
    return f if FMIN <= f <= FMAX else None


def item(n, f, m, bw=None):
    """A clean item, or None."""
    f = clean_f(f)
    if f is None:
        return None
    m = clean_mode(m)
    it = {'n': clean_name(n), 'f': f, 'm': m}
    b = clean_bw(m, bw) if bw is not None else None
    if b is not None and b != DEF_BW[m]:
        it['bw'] = b
    return it


# ------------------------------------------------------------------------------------------- the first file
def from_bands(bands):
    """The app's bands as groups: evenly spaced long bands become ranges, the rest lists."""
    out = []
    for key, b in (bands or {}).items():
        if key == 'ps':
            continue
        chs = [(int(round(float(f) * 1e6)), l) for f, l in b.get('ch') or []]
        if not chs:
            continue
        m = clean_mode(b.get('mode'))
        fs = [f for f, _ in chs]
        steps = {fs[i + 1] - fs[i] for i in range(len(fs) - 1)}
        if len(chs) > 60 and len(steps) == 1:
            step = steps.pop() * max(1, int(b.get('scan_every', 1)))   # FM: the stations' 200 kHz raster
            names = {str(f): clean_name(l) for f, l in chs if l and (f - fs[0]) % step == 0}
            g = {'id': key, 'name': clean_name(b.get('label') or key), 'kind': 'range', 'start': fs[0],
                 'stop': fs[-1] - (fs[-1] - fs[0]) % step, 'step': step, 'm': m, 'names': names, 'preset': True}
        else:
            g = {'id': key, 'name': clean_name(b.get('label') or key), 'kind': 'list', 'm': m, 'preset': True,
                 'items': [x for x in (item(l, f, m) for f, l in chs) if x]}
        if b.get('sql') is not None:
            g['sql'] = float(b['sql'])
        out.append(g)
    return out


def import_sdrpp(groups):
    """SDR++'s frequency manager lists, as groups, unless every bookmark is already in a group."""
    p = os.path.join(home(), '.config', 'sdrpp', 'frequency_manager_config.json')
    try:
        j = json.load(open(p))
    except (OSError, ValueError):
        return []
    have = set()
    for g in groups:
        have.update(x['f'] for x in expand(g))
    out = []
    for name, lst in sorted((j.get('lists') or {}).items()):
        its = []
        for bn, bm in sorted(((lst or {}).get('bookmarks') or {}).items(), key=lambda kv: (kv[1] or {}).get('frequency', 0)):
            bm = bm or {}
            it = item(bn, bm.get('frequency'), SDRPP_MODES.get(bm.get('mode'), 'nfm'), bm.get('bandwidth'))
            if it:
                its.append(it)
        if its and not all(x['f'] in have for x in its):
            out.append({'id': 'sdrpp-%d' % len(out), 'name': clean_name('SDR++: ' + name), 'kind': 'list', 'preset': True,
                        'items': its[:MAX_ITEMS]})
    return out


def import_gqrx(groups):
    """Gqrx's bookmarks.csv, one group per tag, unless every bookmark is already in a group."""
    p = os.path.join(home(), '.config', 'gqrx', 'bookmarks.csv')
    try:
        lines = open(p, errors='replace').read().splitlines()
    except OSError:
        return []
    have = set()
    for g in groups:
        have.update(x['f'] for x in expand(g))
    tags = {}
    for line in lines:
        if not line.strip() or line.startswith('#'):
            continue
        parts = [x.strip() for x in line.split(';')]
        if len(parts) < 4:
            continue
        it = item(parts[1], parts[0], GQRX_MODES.get(parts[2].lower(), 'nfm'), parts[3])
        if it:
            tag = (parts[4].split(',')[0].strip() if len(parts) > 4 and parts[4] else '') or 'Untagged'
            tags.setdefault(tag, []).append(it)
    out = []
    for tag, its in sorted(tags.items()):
        if not all(x['f'] in have for x in its):
            out.append({'id': 'gqrx-%d' % len(out), 'name': clean_name('Gqrx: ' + tag), 'kind': 'list', 'preset': True,
                        'items': its[:MAX_ITEMS]})
    return out


def defaults(bands):
    groups = [{'id': 'fav', 'name': 'Favorites', 'kind': 'list', 'items': []}] + from_bands(bands)
    groups += import_sdrpp(groups)
    groups += import_gqrx(groups)
    return {'v': 1, 'seq': 1, 'made': time.strftime('%Y-%m-%d %H:%M:%S'), 'groups': groups[:MAX_GROUPS]}


# ------------------------------------------------------------------------------------------- reading and writing
def clean_group(g, ids=None):
    """One group cleaned up, or None. ids: the ids already used (a clash gets a suffix)."""
    if not isinstance(g, dict):
        return None
    ids = ids if ids is not None else set()
    gid = re.sub(r'[^a-z0-9_-]', '', str(g.get('id') or '').lower())[:24] or 'g'
    while gid in ids or gid == 'ps':
        gid += 'x'
    out = {'id': gid, 'name': clean_name(g.get('name')) or 'Group', 'kind': 'range' if g.get('kind') == 'range' else 'list'}
    if g.get('m'):
        out['m'] = clean_mode(g['m'])
    if g.get('preset'):
        out['preset'] = True                   # made from the app's bands or another program's bookmarks
    if g.get('sql') is not None:
        try:
            out['sql'] = max(0.0, min(40.0, float(g['sql'])))
        except (TypeError, ValueError):
            pass
    if out['kind'] == 'range':
        a, b, st = clean_f(g.get('start')), clean_f(g.get('stop')), g.get('step')
        try:
            st = int(st)
        except (TypeError, ValueError):
            st = 0
        if a is None or b is None or st < 1 or b < a or (b - a) // st + 1 > MAX_RANGE:
            return None
        out.update(start=a, stop=b, step=st, m=clean_mode(g.get('m')))
        out['names'] = {str(k): clean_name(v) for k, v in (g.get('names') or {}).items() if clean_f(k) and clean_name(v)}
    else:
        out['items'] = [x for x in (item(i.get('n'), i.get('f'), i.get('m') or g.get('m'), i.get('bw'))
                                    for i in (g.get('items') or []) if isinstance(i, dict)) if x][:MAX_ITEMS]
    ids.add(gid)
    return out


def valid(doc):
    """The document cleaned up: bad groups and items dropped, ids unique, Favorites first."""
    groups, ids = [], set()
    for g in (doc or {}).get('groups') or []:
        out = clean_group(g, ids)
        if out is not None:
            groups.append(out)
    if not any(g['id'] == 'fav' for g in groups):
        groups.insert(0, {'id': 'fav', 'name': 'Favorites', 'kind': 'list', 'items': []})
    return {'v': 1, 'seq': int((doc or {}).get('seq') or 1), 'groups': groups[:MAX_GROUPS]}


def load(bands=None):
    """The favorites; made from the bands (and SDR++/Gqrx bookmarks) the first time."""
    p = path()
    try:
        with open(p) as f:
            return valid(json.load(f))
    except (OSError, ValueError):
        pass
    doc = valid(defaults(bands))
    save(doc, bump=False)
    return doc


def save(doc, bump=True):
    if bump:
        doc['seq'] = int(doc.get('seq') or 0) + 1
    p = path()
    os.makedirs(os.path.dirname(p), mode=0o700, exist_ok=True)
    tmp = '%s.%d.tmp' % (p, os.getpid())
    with open(tmp, 'w') as f:
        json.dump(doc, f, indent=1)
    os.replace(tmp, p)
    return doc


def group(doc, gid):
    return next((g for g in doc['groups'] if g['id'] == gid), None)


def expand(g):
    """A group's items in order: [{'n', 'f', 'm', 'bw'?}]."""
    if g is None:
        return []
    if g.get('kind') == 'range':
        names, m = g.get('names') or {}, g.get('m') or 'nfm'
        return [{'n': names.get(str(f), ''), 'f': f, 'm': m}
                for f in range(g['start'], g['stop'] + 1, g['step'])][:MAX_RANGE]
    return list(g.get('items') or [])


def brief(doc):
    """What the page needs to draw the Lists panel: every group, ranges as their definition."""
    return {'seq': doc['seq'], 'groups': doc['groups']}


# ------------------------------------------------------------------------------------------- changes (from the page)
def new_id(doc, name):
    base = re.sub(r'[^a-z0-9]+', '-', clean_name(name).lower()).strip('-')[:16] or 'group'
    ids = {g['id'] for g in doc['groups']}
    gid, k = base, 2
    while gid in ids or gid == 'ps':
        gid, k = '%s-%d' % (base, k), k + 1
    return gid


def change(doc, op, a):
    """Apply one change from the page; returns (ok, message, extra). The caller saves when ok."""
    gid = str(a.get('g') or '')
    g = group(doc, gid)
    if op == 'add':                            # the tuned frequency into a list the user made, else Favorites
        if g is None or g['kind'] != 'list' or g.get('preset'):
            g = group(doc, 'fav')
        it = item(a.get('n'), a.get('f'), a.get('m'), a.get('bw'))
        if it is None:
            return False, 'not a frequency the receiver can tune', None
        if len(g['items']) >= MAX_ITEMS:
            return False, 'that group is full (%d)' % MAX_ITEMS, None
        same = next((i for i, x in enumerate(g['items']) if x['f'] == it['f'] and x['m'] == it['m']), None)
        if same is not None:
            return False, 'already in %s' % g['name'], {'g': g['id'], 'i': same}
        if not it['n']:
            it['n'] = ''
        g['items'].append(it)
        return True, 'added to %s' % g['name'], {'g': g['id'], 'i': len(g['items']) - 1}
    if op == 'group_new':
        if len(doc['groups']) >= MAX_GROUPS:
            return False, 'too many groups', None
        name = clean_name(a.get('n')) or 'New group'
        ng = {'id': new_id(doc, name), 'name': name, 'kind': 'list', 'items': []}
        doc['groups'].append(ng)
        return True, 'group made: %s' % name, {'g': ng['id']}
    if op == 'range_new':
        name = clean_name(a.get('n')) or 'Range'
        a2, b2 = clean_f(a.get('start')), clean_f(a.get('stop'))
        try:
            s = int(a.get('step'))
        except (TypeError, ValueError):
            s = 0
        if a2 is None or b2 is None or s < 1 or b2 <= a2:
            return False, 'the range needs a start, a higher stop and a step', None
        if (b2 - a2) // s + 1 > MAX_RANGE:
            return False, 'too many steps (at most %d): use a bigger step' % MAX_RANGE, None
        if len(doc['groups']) >= MAX_GROUPS:
            return False, 'too many groups', None
        ng = {'id': new_id(doc, name), 'name': name, 'kind': 'range', 'start': a2, 'stop': b2 - (b2 - a2) % s, 'step': s,
              'm': clean_mode(a.get('m')), 'names': {}}
        doc['groups'].append(ng)
        return True, 'range made: %s' % name, {'g': ng['id']}
    if g is None:
        return False, 'that group is gone', None
    if op == 'group_rename':
        name = clean_name(a.get('n'))
        if not name:
            return False, 'a name is needed', None
        g['name'] = name
        return True, 'renamed', None
    if op == 'group_delete':
        if g['id'] == 'fav':
            return False, 'Favorites stays (it can be emptied)', None
        doc['groups'].remove(g)
        return True, 'deleted the group %s' % g['name'], None
    if op == 'group_move':
        i = doc['groups'].index(g)
        j = i + (1 if int(a.get('d', 1)) > 0 else -1)
        if not 0 <= j < len(doc['groups']):
            return False, '', None
        doc['groups'][i], doc['groups'][j] = doc['groups'][j], doc['groups'][i]
        return True, '', None
    # changes to one item: list groups by index; in a range, only the name
    try:
        i = int(a.get('i'))
    except (TypeError, ValueError):
        return False, 'which one?', None
    if g['kind'] == 'range':
        its = expand(g)
        if not 0 <= i < len(its):
            return False, 'that channel is gone', None
        if op == 'rename':
            n = clean_name(a.get('n'))
            if n:
                g.setdefault('names', {})[str(its[i]['f'])] = n
            else:
                g.get('names', {}).pop(str(its[i]['f']), None)
            return True, 'renamed', None
        return False, 'a band\'s channels can be renamed; to keep one, add it to a list', None
    if not 0 <= i < len(g['items']):
        return False, 'that item is gone', None
    it = g['items'][i]
    if op == 'rename':
        it['n'] = clean_name(a.get('n'))
        return True, 'renamed', None
    if op == 'delete':
        g['items'].pop(i)
        return True, 'removed %s' % (it['n'] or fmt_mhz(it['f'])), None
    if op == 'move':
        j = i + (1 if int(a.get('d', 1)) > 0 else -1)
        if not 0 <= j < len(g['items']):
            return False, '', None
        g['items'][i], g['items'][j] = g['items'][j], g['items'][i]
        return True, '', {'g': g['id'], 'i': j}
    if op == 'move_to':
        g2 = group(doc, str(a.get('to') or ''))
        if g2 is None or g2['kind'] != 'list' or g2 is g:
            return False, 'pick a list group', None
        if len(g2['items']) >= MAX_ITEMS:
            return False, 'that group is full', None
        g['items'].pop(i)
        g2['items'].append(it)
        return True, 'moved to %s' % g2['name'], {'g': g2['id'], 'i': len(g2['items']) - 1}
    if op == 'set':                            # the item's mode and bandwidth from what is tuned now
        it2 = item(it['n'], it['f'], a.get('m') or it['m'], a.get('bw'))
        if it2 is None:
            return False, 'bad values', None
        g['items'][i] = it2
        return True, 'saved', None
    return False, 'unknown change', None


def fmt_mhz(f):
    s = '%.5f' % (f / 1e6)
    while s.endswith('0') and len(s) - s.index('.') > 4:
        s = s[:-1]
    return s + ' MHz'
