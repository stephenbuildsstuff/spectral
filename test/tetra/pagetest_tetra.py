# SPDX-License-Identifier: GPL-3.0-or-later
"""TETRA through the kit's own page server and screen. Receive only; the recording is built here, in the
test, from bursts osmo-tetra's own builder made - never from anybody's real traffic."""
import os
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the checkout this test is in
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import wave

import numpy as np
from playwright.sync_api import sync_playwright

sys.path.insert(0, (REPO + '/share'))
import tetra                                                             # noqa: E402
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
WORK = os.environ.get('TETRA_WORK', '/tmp/tetra-work')
BURSTGEN = os.path.join(WORK, 'burstgen')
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


def state():
    return json.loads(subprocess.run(['curl', '-s', '--noproxy', '127.0.0.1',
                                      'http://127.0.0.1:8090/api/state'],
                                     capture_output=True, text=True).stdout)


def modulate(bits, rate):
    sps = rate / tetra.SYM_RATE
    ph = 0.0
    sym = np.empty(len(bits) // 2, dtype=complex)
    for k in range(len(sym)):
        ph += tetra.STEPS[(int(bits[2 * k]), int(bits[2 * k + 1]))] * np.pi / 4.0
        sym[k] = np.exp(1j * ph)
    up = np.zeros(int(round(len(sym) * sps)) + 1, dtype=complex)
    up[np.round(np.arange(len(sym)) * sps).astype(int)] = sym
    return np.convolve(up, tetra._rrc(tetra.ROLLOFF, 8, sps), mode='same')


# -------------------------------------------------------- a recording with a TETRA downlink in it
RATE = 250000
recdir = os.path.expanduser('~kali/Recordings/Radio')
os.makedirs(recdir, exist_ok=True)
name = 'baseband_391000000Hz_20261201-160000.wav'
p = os.path.join(recdir, name)
if os.path.exists(BURSTGEN):
    out = os.path.join(tempfile.gettempdir(), 'pt-tetra.bits')
    subprocess.run([BURSTGEN, 'norm', '150', out, '3'], capture_output=True, check=True, cwd=WORK)
    bits = np.frombuffer(open(out, 'rb').read(), dtype=np.uint8)
else:
    print('NOTE: the burst builder is not here, so the recording carries noise instead of TETRA')
    bits = (np.random.RandomState(1).randint(0, 2, 150 * 510)).astype(np.uint8)
x = modulate(bits, float(RATE))
t = np.arange(len(x)) / float(RATE)
x = x * np.exp(2j * np.pi * 30000.0 * t)        # put the channel off centre, like a real recording
with wave.open(p, 'wb') as w:
    w.setnchannels(2)
    w.setsampwidth(2)
    w.setframerate(RATE)
    peak = max(1e-9, float(np.max(np.abs(x))))
    i16 = np.empty(len(x) * 2, dtype='<i2')
    i16[0::2] = np.clip(x.real / peak, -1, 1) * 28000
    i16[1::2] = np.clip(x.imag / peak, -1, 1) * 28000
    w.writeframes(i16.tobytes())
subprocess.run(['chown', 'kali:kali', p], capture_output=True)

s0 = state().get('tetra') or {}
check('the kit reports the TETRA reader, idle', s0.get('running') is False, s0)
check('...and says whether the decoder is installed', 'have_decoder' in s0, sorted(s0))
check('...and carries the caveat that it has never seen real traffic',
      'never seen a real TETRA signal' in (s0.get('checked') or ''), (s0.get('checked') or '')[-60:])

r = post({'a': 'rec_tetra', 'name': name})
check('a recording can be read for TETRA', r.get('ok') is True, (r.get('msg') or '')[:80])
check('...and the message warns it takes a while', 'a while' in (r.get('msg') or ''), r.get('msg'))
s = {}
for _ in range(240):
    s = state().get('tetra') or {}
    if s and not s.get('running') and (s.get('summary') or s.get('err')):
        break
    time.sleep(1)
check('...and it finishes', not s.get('running'), s.get('err') or 'still running')
check('...with no error', not s.get('err'), s.get('err'))
g = s.get('signal') or {}
check('...having found the channel 30 kHz off centre',
      abs((g.get('offset_hz') or 0) - 30000) < 600, g.get('offset_hz'))
check('...with clean symbols', (g.get('quality') if g.get('quality') is not None else 1) < 0.1,
      g.get('quality'))
check('...and bits recovered', (g.get('bits') or 0) > 50000, g.get('bits'))
check('...roughly the right number of timeslots', 100 < (g.get('bursts') or 0) < 200, g.get('bursts'))
if s.get('have_decoder') and os.path.exists(BURSTGEN):
    d = s.get('decoder') or {}
    check('the decoder synchronised on it', d.get('synced') is True, d)
    # 150 bursts in, 99 timeslots read: the rest carry random payload, so their MAC headers do not parse -
    # which is right, and the same thing happens when the ORIGINAL bursts go straight into the decoder
    check('...and read most of the bursts as timeslots',
          (d.get('slots') or 0) >= 0.6 * (g.get('bursts') or 1), '%s of %s' % (d.get('slots'), g.get('bursts')))
    check('...and every row names a timeslot, frame and multiframe',
          (s.get('rows') or []) and all(set(('channel', 'tn', 'fn', 'mn')) <= set(x)
                                        for x in s['rows']), len(s.get('rows') or []))
    check('the summary says it synchronised', 'synchronised' in (s.get('summary') or ''),
          (s.get('summary') or '')[-80:])
else:
    check('the summary says the decoder is absent rather than pretending',
          'not on this kit' in (s.get('summary') or ''), s.get('summary'))

r = post({'a': 'rec_tetra', 'name': 'nope.wav'})
check('a recording that is gone is refused', r.get('ok') is False, (r.get('msg') or '')[:50])
check('nothing was saved anywhere',
      not os.path.exists(os.path.expanduser('~kali/.local/state/digi-radio/tetra.json')))

with sync_playwright() as pw:
    br = pw.chromium.launch()
    pg = br.new_page(viewport={'width': 1280, 'height': 480})
    pg.goto('http://127.0.0.1:8090/', wait_until='networkidle')
    pg.wait_for_timeout(1200)
    box = pg.evaluate("""() => { const o=[]; const mb=window.menuBox;
      window.menuBox=(t,d,opts)=>{o.push({t:t,d:d,opts:(opts||[]).map(x=>x.t)});};
      tetBox(); window.menuBox=mb; return o[o.length-1]; }""")
    check('the screen shows what was read', 'TETRA in' in (box.get('t') or ''), box.get('t'))
    check('...the signal line, with where the channel was', 'THE SIGNAL' in (box.get('d') or ''),
          (box.get('d') or '')[:100])
    check('...and says voice is deliberately out of scope',
          'out of scope' in (box.get('d') or '') and 'not built' in (box.get('d') or ''))
    check('...and repeats the caveat about real traffic',
          'never seen a real TETRA signal' in (box.get('d') or ''))
    idx = pg.evaluate("() => IDX.filter(e => ['readtetra','later-tetra'].includes(e[0])).map(e => [e[0], e[3]])")
    check('the Index has it as a tool, not as something unbuilt', idx == [['readtetra', 'inside']], idx)
    hits = pg.evaluate("""() => ['tetra','dqpsk','trunked','tetra-kit','osmo-tetra'].map(
        q => IDX.filter(e => (e[1]+' '+e[2]).toLowerCase().includes(q)).map(e => e[0]))""")
    check('...and the names someone would type find it', all('readtetra' in h for h in hits), hits)
    note = pg.evaluate("() => IDX.filter(e => e[0] === 'readtetra').map(e => e[6])[0]")
    # job 410: the entry must carry what was MEASURED after the deploy - that the bindings import now, that
    # gnuradio-dev would still cost SDR++, and that none of it matters because the decoder has none in it -
    # rather than reciting the blocker it was written around
    check('the entry records what GNU Radio actually does on this kit now',
          'osmosdr all import fine now' in note and 'would still remove sdrpp' in note
          and 'no GNU Radio in it at all' in note and 'never seen a real TETRA signal' in note, note[-90:])
    left = pg.evaluate("""() => IDX.filter(e => e[3] === 'later').map(e => e[0])""")
    check('"not built yet" is down to the two that need the LimeSDR',
          sorted(left) == ['later-ble', 'later-drive'], left)
    # job 411: the drive-thru entry was scoped and split - the health check stays buildable, the audio
    # decoder is deliberately not here, and the wrong claim about the Lime's range is gone
    dr = pg.evaluate("() => Object.fromEntries(IDX.filter(e => e[0].includes('drive'))"
                     ".map(e => [e[0], [e[3], e[6]]]))")
    drive = (dr.get('later-drive') or ['', ''])[1]
    audio = dr.get('no-drive-audio') or ['', '']
    # the entry quotes the old wrong phrase on purpose, to say it WAS wrong - so what is asserted is that
    # it corrects it, not that the words are absent
    check('the drive-thru entry was scoped, not left asking',
          'SCOPED' in drive and 'which was wrong' in drive, drive[:70])
    check('...the band is the measured one', '1921.536 to 1928.448 MHz' in drive)
    check("...and this kit's own limit was measured, not assumed",
          'reaches 1766 MHz and refuses 1800' in drive)
    check('decoding what is said is in "not here" with its reasons',
          audio[0] == 'no' and 'cordless' in audio[1] and 'live human speech' in audio[1], sorted(dr))
    offered = pg.evaluate("""() => { const s = document.documentElement.outerHTML;
        return ['Read it as a remote', 'Read it for pagers and signalling',
                'Read it for a distress beacon', 'Read it for a TETRA downlink'].filter(x => s.includes(x)); }""")
    check('the recording menu offers all four readers', len(offered) == 4, offered)
    br.close()

print('\n%s' % ('ALL PASS' if ok else 'SOMETHING FAILED'))
sys.exit(0 if ok else 1)
