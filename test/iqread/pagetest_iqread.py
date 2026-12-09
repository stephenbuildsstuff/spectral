# SPDX-License-Identifier: GPL-3.0-or-later
"""Reading a recording back as a remote, through the kit's own page server and screen.

The real test is the Security+ one: a recording of presses goes in, and what comes back out names the remote
and its counter - the identification a live Remotes run does not do, because on the air it runs the analyser
only. Everything here is receive-side; nothing transmits.
"""
import os
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the checkout this test is in
import json, os, re, subprocess, sys, time, wave
import numpy as np
from playwright.sync_api import sync_playwright
sys.path.insert(0, (REPO + '/share'))
import families, secplus, txlib
ok = True


def check(n, c, i=''):
    global ok
    ok = ok and bool(c)
    print(('PASS ' if c else 'FAIL ') + n + (' | ' + str(i) if i != '' else ''))


RECDIR = '/home/kali/Recordings/Radio'
RATE = 1024000
page = subprocess.run(['curl', '-s', '--noproxy', '127.0.0.1', 'http://127.0.0.1:8090/'],
                      capture_output=True, text=True).stdout
m = re.search(r"['\"]([0-9a-f]{32})['\"]", page)
TOKEN = m.group(1) if m else ''
assert TOKEN, 'no page token'


def post(obj):
    out = subprocess.run(['curl', '-s', '--noproxy', '127.0.0.1', '-X', 'POST',
                          '-H', 'Content-Type: application/json', '-H', 'X-Digi-Token: ' + TOKEN,
                          '-d', json.dumps(obj), 'http://127.0.0.1:8090/api/do'],
                         capture_output=True, text=True).stdout
    try:
        return json.loads(out)
    except ValueError:
        return {'raw': out[:160]}


def state():
    out = subprocess.run(['curl', '-s', '--noproxy', '127.0.0.1', 'http://127.0.0.1:8090/api/state'],
                         capture_output=True, text=True).stdout
    try:
        return json.loads(out)
    except ValueError:
        return {}


def put_recording(iq, centre_hz, name):
    """Write one into the kit's own recordings folder, in the form the receiver writes."""
    subprocess.run(['install', '-d', '-o', 'kali', '-g', 'kali', RECDIR], check=False)
    p = os.path.join(RECDIR, name)
    a = np.empty(iq.size * 2, dtype='<i2')
    a[0::2] = np.clip(np.real(iq) * 32000, -32768, 32767).astype('<i2')
    a[1::2] = np.clip(np.imag(iq) * 32000, -32768, 32767).astype('<i2')
    with wave.open(p, 'wb') as w:
        w.setnchannels(2); w.setsampwidth(2); w.setframerate(RATE)
        w.writeframes(a.tobytes())
    subprocess.run(['chown', 'kali:kali', p], check=False)
    return os.path.basename(p)


def wait_read(secs=120):
    for _ in range(int(secs * 2)):
        time.sleep(0.5)
        s = (state().get('iqread') or {})
        if not s.get('running') and (s.get('at') or 0):
            return s
    return (state().get('iqread') or {})


quiet = lambda secs: np.zeros(int(RATE * secs), dtype=np.complex64)

# ---------------------------------------------------------------- a fixed-code remote
fr = families.build('ev1527', fields={'id': 0xA5A5A, 'button': 1}, unit_us=320)
iq = np.concatenate([quiet(0.2), txlib.ook_iq(fr['pulses'], fr['flex'], repeats=5, rate=RATE), quiet(0.2)])
n1 = put_recording(iq, 433920000, 'baseband_433920000Hz_20261201_090000.wav')
r = post({'a': 'rec_remote', 'name': n1})
check('the kit takes a recording to read', r.get('ok') is True, str(r)[:110])
s = wait_read()
check('...and finishes', not s.get('running') and not s.get('err'), (s.get('err'), s.get('summary')))
# EV1527 is pulse-width keyed, so rtl_433 slices the inverse of the chip's bits with the closing sync pulse as a
# 25th bit; the honest check is that it comes back NAMED EV1527 with the chip's own ID and button (3 Dec 2026).
ev = [x for x in (s.get('records') or []) if x.get('family_key') == 'ev1527']
check('...finding the frame we recorded, read back as EV1527 with the chip\'s ID and button',
      any(x.get('fields', {}).get('id') == format(0xA5A5A, '020b') and x.get('fields', {}).get('button') == '0001'
          for x in ev), [(x.get('bits'), x.get('fields')) for x in ev][:3])
check('...and a line for the screen', '433.92 MHz' in (s.get('summary') or ''), s.get('summary'))

# ---------------------------------------------------------------- the Security+ case, which is the point
lv = []
for c in (1000, secplus.bump(1000), secplus.bump(secplus.bump(1000))):
    lv += secplus.levels(secplus.trinary(123456789), c, repeats=3)
sp = np.concatenate([quiet(0.2), txlib.keying_iq([(bool(o), us * 1e-6) for o, us in lv], rate=RATE, amp=0.6),
                     quiet(0.2)])
n2 = put_recording(sp, 315000000, 'baseband_315000000Hz_20261201_090500.wav')
check('a second recording can be read after the first', post({'a': 'rec_remote', 'name': n2}).get('ok') is True)
s2 = wait_read()
models = sorted({str(n.get('model')) for n in (s2.get('named') or [])})
check('a Security+ recording comes back NAMED', 'Secplus-v1' in models, models)
rolls = sorted({int(n['rolling']) for n in (s2.get('named') or []) if n.get('rolling') is not None})
check('...with the counter of each press', rolls == [1000, 1002, 1006], rolls)
check('...and the repeats counted, not listed one by one', len(s2.get('named') or []) <= 4,
      [(n.get('model'), n.get('rolling'), n.get('count')) for n in (s2.get('named') or [])])

# ---------------------------------------------------------------- the refusals
sound = os.path.join(RECDIR, '20261201_091000_433.92MHz_AM.wav')
with wave.open(sound, 'wb') as w:
    w.setnchannels(1); w.setsampwidth(2); w.setframerate(48000)
    w.writeframes(np.zeros(48000, dtype='<i2').tobytes())
subprocess.run(['chown', 'kali:kali', sound], check=False)
rr = post({'a': 'rec_remote', 'name': os.path.basename(sound)})
check('a sound recording is refused, with a reason', rr.get('ok') is False and 'I/Q' in (rr.get('msg') or ''),
      str(rr)[:120])
rr = post({'a': 'rec_remote', 'name': 'nothing_here.wav'})
check('a recording that is gone is refused', rr.get('ok') is False, str(rr)[:90])

# ---------------------------------------------------------------- saving a find as a capture
post({'a': 'rec_remote', 'name': n1})
s3 = wait_read()
idx = next((i for i, x in enumerate(s3.get('records') or []) if x.get('bits')), None)
check('a find can be saved as a capture', idx is not None
      and post({'a': 'rm_save', 'src': 'file', 'i': idx, 'label': 'from a recording'}).get('ok') is True, idx)

# ---------------------------------------------------------------- the screen
with sync_playwright() as pw:
    br = pw.chromium.launch()
    pg = br.new_page(viewport={'width': 854, 'height': 480})
    errs = []
    pg.on('pageerror', lambda e: errs.append(str(e)))
    pg.goto('http://127.0.0.1:8090/')
    pg.wait_for_timeout(1800)
    rec = pg.evaluate("async () => { const r = await rxRecs(true); return ((r && r.items) || [])"
                      ".map(x => [x.name, x.kind]); }")
    check('the Rec tab lists the recordings we put there', any(n1 == x[0] for x in rec), rec[:3])
    pg.evaluate("n => rxRecMenu(n)", n1)
    pg.wait_for_timeout(400)
    menu = pg.inner_text('#mch')
    check('an I/Q recording offers to be read as a remote', 'Read it as a remote' in menu,
          menu.replace('\n', ' | ')[:120])
    sound_name = os.path.basename(sound)
    pg.keyboard.press('Escape')
    pg.wait_for_timeout(200)
    pg.evaluate("n => rxRecMenu(n)", sound_name)
    pg.wait_for_timeout(400)
    m2 = pg.inner_text('#mch')
    check('...and a sound recording does not', 'Read it as a remote' not in m2, m2.replace('\n', ' | ')[:120])
    pg.keyboard.press('Escape')
    pg.wait_for_timeout(200)
    pg.evaluate("() => { iqrWatch = 'x'; iqrBox(); }")
    pg.wait_for_timeout(400)
    body = pg.inner_text('#md2')
    check('the box shows what the last read found', 'package' in body or 'NAMED' in body,
          body.replace('\n', ' | ')[:120])
    check('...and offers to save one', 'Save one as a capture' in pg.inner_text('#mch'),
          pg.inner_text('#mch').replace('\n', ' | ')[:90])
    pg.keyboard.press('Escape')
    pg.wait_for_timeout(200)
    check('no page errors', errs == [], errs[:3])
    br.close()

for f in (n1, n2, os.path.basename(sound)):
    try:
        os.remove(os.path.join(RECDIR, f))
    except OSError:
        pass
print('ALL PASS' if ok else 'SOME FAILED')
sys.exit(0 if ok else 1)
