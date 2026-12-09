# SPDX-License-Identifier: GPL-3.0-or-later
"""The kit-side pieces around the DMR gate: the hub's reader, the licence list, and the configuration OP25 is given.

The hub does not trust the gate's state file any further than it has to: it is somebody else's process
writing into a folder the page server reads, so every field is checked before it goes to the page. The
configuration test is the one that says, in a form that fails loudly if it stops being true, that OP25 is
never handed a key and is never started for DMR without the gate.
"""
import os
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the checkout this test is in
import importlib.machinery
import importlib.util
import json
import os
import sys
import tempfile
import time

R = REPO
sys.path.insert(0, os.environ.get('DIGI_SHARE', R + '/share'))
import psnear                                                             # noqa: E402
import radio_hub as H                                                     # noqa: E402

loader = importlib.machinery.SourceFileLoader('digi_radio', os.environ.get('DIGI_RADIO', R + '/bin/digi-radio'))
spec = importlib.util.spec_from_loader('digi_radio', loader)
DR = importlib.util.module_from_spec(spec)
loader.exec_module(DR)

ok, n = True, 0


def check(name, cond, info=''):
    global ok, n
    n += 1
    ok = ok and bool(cond)
    print(('ok   ' if cond else 'FAIL ') + name + (' | ' + str(info) if info != '' else ''))


# ================================================================== the hub's reader
rt = tempfile.mkdtemp(prefix='dvrt-')
dv = H.Dv(rt)
s = dv.snapshot()
check('with no file yet it says so, and shows nothing', s['ok'] is False and s['slots'] == [] and 'not said anything' in s['err'], s)
GOOD = {'t': time.time(), 'pid': 1, 'up': 3.0, 'msgs': 9, 'errors': 0, 'error': '', 'dead': False, 'p25': False,
        'rx': [{'n': 0, 'name': 'x', 'freq': 453212500, 'mask': 3, 'sent': 1, 'want': 0, 'sync': True, 'cc': 5,
                'slots': [{'slot': 1, 'state': 'clear', 'tg': 9001, 'kind': 'group', 'emergency': False, 'why': '', 'alg': None, 'key': None, 'fid': 0, 'secs': 4},
                          {'slot': 2, 'state': 'encrypted', 'tg': 9002, 'kind': 'group', 'emergency': True, 'why': 'the privacy bit', 'alg': 33, 'key': 5, 'fid': 0, 'secs': 2}],
                'calls': [{'t0': 1.0, 'slot': 1, 'tg': 9001, 'kind': 'group', 'what': 'clear', 'emergency': False, 'live': True, 'dur': 4},
                          {'t0': 2.0, 'slot': 2, 'tg': None, 'kind': 'unit', 'what': 'enc', 'emergency': False, 'live': False, 'dur': 1}],
                'groups': [{'tg': 9001, 'clear': 2, 'enc': 0, 'other': 0, 'last': 5}, {'tg': None, 'clear': 0, 'enc': 1, 'other': 0, 'last': 4}]}]}


def put(doc):
    with open(os.path.join(rt, 'dv.json'), 'w') as f:
        f.write(doc if isinstance(doc, str) else json.dumps(doc))
    return dv.snapshot()


s = put(GOOD)
check('a fresh, well-formed file comes through', s['ok'] is True and s['sync'] is True and s['cc'] == 5 and s['may'] == 3
      and s['voiced'] == 1 and s['want'] == 0, {k: s[k] for k in ('ok', 'sync', 'cc', 'may', 'voiced', 'want')})
check('...both slots, with why and the numbers of a privacy header', [x['state'] for x in s['slots']] == ['clear', 'encrypted']
      and s['slots'][1]['alg'] == 33 and s['slots'][1]['key'] == 5 and s['slots'][1]['emergency'] is True, s['slots'])
check('...a unit call comes through with NO address', s['calls'][1]['kind'] == 'unit' and s['calls'][1]['tg'] is None, s['calls'])
check('...and so does the line that counts unit calls together', s['groups'][1] == {'tg': None, 'clear': 0, 'enc': 1, 'other': 0, 'last': 4},
      s['groups'])
for bad, why in (('', 'empty'), ('{', 'half a file'), ('[]', 'a list'), ('{"t": 1}', 'no receivers'), ('{"t": "x", "rx": [{}]}', 'a time that is not a number'),
                 ('null', 'null'), ('{"rx": []}', 'an empty receiver list')):
    s = put(bad)
    check('a file that is %s shows nothing and raises nothing' % why, s['ok'] is False and s['slots'] == [], s.get('err'))
old = dict(GOOD, t=time.time() - 30)
s = put(old)
check('a file 30 s old is said to be stale, not shown as live', s['ok'] is False and 'stopped answering' in s['err'], s['err'])
s = put(dict(GOOD, dead=True, error=''))
check('a file marked dead says the gate could not set the mask', s['ok'] is False and 'could not set the slot mask' in s['err'], s['err'])
evil = json.loads(json.dumps(GOOD))
evil['rx'][0].update(mask=7, sent=3, want=9, cc=99, sync='yes')
evil['rx'][0]['slots'] = [{'slot': 1, 'state': 'clear', 'tg': -1, 'kind': '<b>', 'why': 'x' * 900, 'alg': 'A', 'key': 256, 'secs': 'long'},
                          {'slot': 2, 'state': 'open-sesame', 'tg': 1}, 'not a dict', {'slot': 1, 'state': 'encrypted', 'tg': 2 ** 30}]
evil['rx'][0]['calls'] = [{'t0': 'x', 'tg': 1, 'what': 'clear'}, {'t0': 1, 'tg': '<img src=x>', 'what': 'clear', 'kind': 'group'},
                          {'t0': 1, 'tg': 5, 'what': 'decrypted', 'kind': 'group'}, {'t0': 2, 'tg': 6, 'what': 'enc', 'kind': 'group', 'slot': 'two'}]
evil['rx'][0]['groups'] = [{'tg': '9', 'clear': 1}, {'tg': 7, 'clear': '3', 'enc': -2}, 'x']
s = put(evil)
check('a mask, a choice or a colour code out of range is not passed on', (s['may'], s['voiced'], s['want'], s['cc'], s['sync']) == (0, 0, 0, None, False),
      (s['may'], s['voiced'], s['want'], s['cc'], s['sync']))
check('a slot in a state the gate does not have is dropped; one with wild fields is tamed; only two are ever looked at',
      len(s['slots']) == 1 and s['slots'][0]['slot'] == 1 and s['slots'][0]['tg'] is None and s['slots'][0]['kind'] == ''
      and len(s['slots'][0]['why']) == 200 and s['slots'][0]['alg'] is None and s['slots'][0]['key'] is None and s['slots'][0]['secs'] == 0,
      s['slots'])
evil['rx'][0]['slots'] = [{'slot': 5, 'state': 'clear', 'tg': 1, 'kind': 'group'}, {'slot': 'one', 'state': 'clear', 'tg': 1}]
s = put(evil)
check('a slot whose number is not 1 or 2 is dropped', s['slots'] == [], s['slots'])
check('a call with a group that is not a number, or a label the gate does not use, is dropped',
      [(c['tg'], c['what'], c['slot']) for c in s['calls']] == [(6, 'enc', None)], s['calls'])
check('a tally line with a group that is not a number is dropped; counts that are not are zeroed',
      s['groups'] == [{'tg': 7, 'clear': 0, 'enc': 0, 'other': 0, 'last': 0}], s['groups'])
check('nothing that came through is anything but a number, a flag or plain text',
      all(isinstance(v, (int, float, str, bool, type(None))) for x in s['slots'] + s['calls'] + s['groups'] for v in x.values()))
many = json.loads(json.dumps(GOOD))
many['rx'][0]['calls'] = [{'t0': float(i), 'slot': 1, 'tg': i, 'kind': 'group', 'what': 'clear', 'live': False, 'dur': 1} for i in range(500)]
many['rx'][0]['groups'] = [{'tg': i, 'clear': 1, 'enc': 0, 'other': 0, 'last': i} for i in range(500)]
s = put(many)
check('however long the file-s lists are, the page gets a bounded number', len(s['calls']) == H.MAX_CALLS and len(s['groups']) == H.MAX_GROUPS,
      (len(s['calls']), len(s['groups'])))
# the choice file
check('the choice of slot is written as one character', dv.want(2) and open(os.path.join(rt, 'dv.want')).read() == '2')
check('...either is 0', dv.want(0) and open(os.path.join(rt, 'dv.want')).read() == '0')
check('...and anything else is refused and leaves the file alone', not any(dv.want(x) for x in (3, -1, '2', None, 2.5, True))
      and open(os.path.join(rt, 'dv.want')).read() == '0')
check('...with nothing half-written left beside it', sorted(os.listdir(rt)) == ['dv.json', 'dv.want'], os.listdir(rt))

# ================================================================== the licence list
PSDB = os.environ.get('SPECTRAL_PSDB', R + '/share/ps-tx.sqlite')   # a site list built by fcc/build_psdb.py
if not os.path.exists(PSDB):
    print('SKIP the licence list: no site list here (set SPECTRAL_PSDB to one built by fcc/build_psdb.py)')
else:
    near = psnear.Near(PSDB)
    r = near.query(32.78, -96.80, scope='all')                # a made-up look from a city centre in the list
    d = r['digital']
    check('the list near a city has digital voice rows', len(d) > 5, len(d))
    check('...every one says DMR or NXDN, and which', all(set(c['modes']) <= {'dmr', 'nxdn'} and c['modes'] for c in d), [c['modes'] for c in d][:5])
    check('...DMR rows come before NXDN-only rows', [('dmr' in c['modes']) for c in d] == sorted([('dmr' in c['modes']) for c in d], reverse=True))
    check('...one row per frequency', len({c['mhz'] for c in d}) == len(d))
    check('...each with a distance, a name and a category', all(c['mi'] >= 0 and c['name'] and c['cat'] for c in d))
    check('...and flags that are plain yes or no', all(isinstance(c['analog'], bool) and isinstance(c['trunked'], bool) for c in d))
    allr, core = near.query(30.27, -97.74, scope='all'), near.query(30.27, -97.74, scope='core')     # another city, under the row limit
    check('"All public safety" hides nothing', allr['hidden_digital'] == 0 and len(allr['digital']) < 40, (allr['hidden_digital'], len(allr['digital'])))
    check('"Police, fire, EMS" hides the rest and says exactly how many',
          core['hidden_digital'] > 0 and len(core['digital']) + core['hidden_digital'] == len(allr['digital'])
          and all(c['cat'] in psnear.CORE for c in core['digital']), (len(core['digital']), core['hidden_digital'], len(allr['digital'])))
    check('the list is capped, however many licences a city has', len(near.query(32.78, -96.80, scope='all', n_digital=7)['digital']) == 7)
    far = near.query(0.0, 0.0)
    check('nowhere near anything: an empty list, not an error', far['digital'] == [] and far['hidden_digital'] == 0, far['digital'])
psn = H.PsNear(rt)
psn.digital = [{'mhz': 453.7, 'name': 'A', 'modes': ['dmr']}, {'mhz': 453.1625, 'name': 'B', 'modes': ['nxdn']},
               {'mhz': 460.275, 'name': 'C', 'modes': ['dmr', 'nxdn']}]
check('a DMR row can be started', psn.dv_row(0) == (453.7, 'A') and psn.dv_row(2) == (460.275, 'C'))
check('an NXDN-only row cannot, and says why', psn.dv_row(1)[0] is None and 'NXDN' in psn.dv_row(1)[1], psn.dv_row(1))
check('a row that is not there cannot', psn.dv_row(9)[0] is None and psn.dv_row(-1)[0] is None)

# ================================================================== what OP25 is given
cfg = DR.dv_config(453.2125, 'Test channel')
flat = json.dumps(cfg)
ch, dev = cfg['channels'][0], cfg['devices'][0]
check('OP25 is given Spectral-s module where a trunking one would go', cfg['trunking'] == {'module': 'tk_digidmr.py', 'chans': []}, cfg['trunking'])
check('NO KEY: neither the basic-privacy key nor a key file is in the configuration, anywhere',
      'bp_key' not in flat and 'crypt_keys' not in flat and 'key' not in flat.lower().replace('tk_digidmr', ''), flat)
check('a P25 signal on the same frequency has its encrypted calls skipped by OP25', ch['crypt_behavior'] == 2, ch.get('crypt_behavior'))
check('analogue is off: this is not a second way to hear the channel', ch['enable_analog'] == 'off')
check('it is DMR-s modulation: four-level FSK at 4800 symbols a second', (ch['demod_type'], ch['symbol_rate'], ch['filter_type']) == ('fsk4', 4800, 'rrc'))
check('the one frequency, and a device that is never retuned', ch['frequency'] == 453212500 == dev['frequency'] and dev['tunable'] is False, dev)
check('OP25-s own web page is not started', 'terminal' not in cfg, sorted(cfg))
check('the sound goes where the kit-s player listens', ch['destination'] == 'udp://127.0.0.1:%d' % DR.DV_AUDIO
      and cfg['audio']['instances'][0]['udp_port'] == DR.DV_AUDIO)
check('the bench-s replay swaps only the radio and the sound card', DR.dv_config(453.2125, 'x', '/tmp/f.sym')['trunking'] == cfg['trunking']
      and DR.dv_config(453.2125, 'x', '/tmp/f.sym')['channels'][0]['crypt_behavior'] == 2
      and 'bp_key' not in json.dumps(DR.dv_config(453.2125, 'x', '/tmp/f.sym')))
src = open(os.environ.get('DIGI_RADIO', R + '/bin/digi-radio'), encoding='utf-8').read()
dvfn = src[src.index('def dv(env, mhz, name):'):src.index("# ---------------------------------------------------------------- the app's own receiver")]
check('DMR is refused outright if the gate-s two files are not installed', "os.path.exists(os.path.join(DV_DIR, 'tk_digidmr.py'))" in dvfn
      and "os.path.exists(os.path.join(DV_DIR, 'dmrgate.py'))" in dvfn and dvfn.index('tk_digidmr.py') < dvfn.index('subprocess.Popen'), '')
check('...and says why: without it OP25 would play every call', 'without it OP25 would play every call' in dvfn)
check('only the gate-s own folder is put on OP25-s path, not the rest of Spectral', 'PYTHONPATH=DV_DIR' in dvfn and DR.DV_DIR.endswith('/dv'))
st = os.path.join(rt, 'alive.json')
json.dump({'t': time.time()}, open(st, 'w'))
check('"is it up" means a fresh state file', DR.dv_alive(st) is True)
json.dump({'t': time.time() - 10}, open(st, 'w'))
check('...not a stale one', DR.dv_alive(st) is False)
json.dump({'t': time.time(), 'dead': True}, open(st, 'w'))
check('...and not one that says the gate has given up', DR.dv_alive(st) is False)
check('...and not a missing or broken one', DR.dv_alive(st + '.none') is False and (open(st, 'w').write('{') or True) and DR.dv_alive(st) is False)

print('\n%d checks, %s' % (n, 'ALL PASS' if ok else 'SOMETHING FAILED'))
sys.exit(0 if ok else 1)
