# SPDX-License-Identifier: GPL-3.0-or-later
"""IQ Trim on the Rec tab: the envelope, the suggested cut, and the copy it writes. Synthetic recordings only."""
import math, os, struct, subprocess, sys, wave
from playwright.sync_api import sync_playwright
ok = True
def check(n, c, i=''):
    global ok; ok = ok and bool(c)
    print(('PASS ' if c else 'FAIL ') + n + (' | ' + str(i) if i != '' else ''))

REC = '/home/kali/Recordings/Radio'
NAME = 'baseband_433920000Hz_20261201_041500.wav'
os.makedirs(REC, exist_ok=True)
rate, secs, out = 24000, 6.0, bytearray()
import random
random.seed(3)
for i in range(int(rate * secs)):                       # quiet, with one burst from 2.0 to 2.6 s
    t = i / float(rate)
    v = int(11000 * math.sin(2 * math.pi * 1000 * t)) if 2.0 <= t < 2.6 else 0
    for _ in range(2):
        out += struct.pack('<h', max(-32768, min(32767, v + random.randint(-50, 50))))
with wave.open(os.path.join(REC, NAME), 'wb') as w:
    w.setnchannels(2); w.setsampwidth(2); w.setframerate(rate); w.writeframes(bytes(out))
subprocess.run(['chown', '-R', 'kali:kali', '/home/kali/Recordings'], check=False)
print('fixture: %s (%.1f MB)' % (NAME, os.path.getsize(os.path.join(REC, NAME)) / 1e6))

with sync_playwright() as pw:
    br = pw.chromium.launch()
    pg = br.new_page(viewport={'width': 854, 'height': 480})
    errs = []; pg.on('pageerror', lambda e: errs.append(str(e)))
    pg.goto('http://127.0.0.1:8090/'); pg.wait_for_timeout(1800)

    recs = pg.evaluate("async () => (await (await fetch('/api/recs')).json())")
    check('the kit lists the recording', any(i['name'] == NAME for i in recs['items']), [i['name'] for i in recs['items']])

    r = pg.evaluate("async (n) => (await (await fetch('/api/iqlook?name=' + encodeURIComponent(n))).json())", NAME)
    check('the kit measures it', r.get('ok') is True, r.get('err'))
    check('...reporting the rate and length', r['rate'] == 24000 and abs(r['secs'] - 6) < 0.05, (r['rate'], r['secs']))
    check('...a floor well below the peak', r['peak'] - r['floor'] > 20, (r['floor'], r['peak']))
    check('...and the burst found where it is', 1.6 <= r['t0'] <= 2.05 and 2.55 <= r['t1'] <= 3.0, (r['t0'], r['t1']))

    pg.evaluate("(n) => recTrimLook(n)", NAME); pg.wait_for_timeout(900)
    d = pg.inner_text('#md2')
    check('the box shows an envelope', any(ch in d for ch in '▁▂▃▄▅▆▇█'), repr(d[:70]))
    cols = pg.evaluate("(n) => trimSpark(window.LAST || {db: [], peak: 0, floor: 0})", NAME) if False else None
    check('...on its own line, in a fixed-width font',
          '\n' in d and 'wave' in pg.evaluate("() => $('#md2').className"), pg.evaluate("() => $('#md2').className"))
    check('...says where the signal runs', ' s to ' in d and 'saving' in d, d.replace('\n', ' | ')[:150])
    check('...and says the original is kept', 'kept as it is' in d, d[-60:])
    opts = pg.inner_text('#mch')
    check('the first choice writes the copy', opts.strip().startswith('Write the trimmed copy'), opts.replace('\n', ' | ')[:80])
    check('...and thresholds and padding can be changed', '+16 dB' in opts and '500 ms' in opts, opts.replace('\n', ' | ')[:160])

    pg.evaluate("() => document.querySelectorAll('#mch button')[0].click()"); pg.wait_for_timeout(2500)
    trimmed = [i for i in pg.evaluate("async () => (await (await fetch('/api/recs')).json())")['items']
               if '_trim' in i['name']]
    check('the trimmed copy is written', len(trimmed) == 1, [i['name'] for i in trimmed])
    if trimmed:
        t = trimmed[0]
        check('...about a second long, not six', t['secs'] is not None and 0.6 <= t['secs'] <= 1.4, t['secs'])
        check('...and much smaller', t['bytes'] < os.path.getsize(os.path.join(REC, NAME)) / 3,
              (t['bytes'], os.path.getsize(os.path.join(REC, NAME))))
    check('the original is still there, same size',
          os.path.isfile(os.path.join(REC, NAME)) and os.path.getsize(os.path.join(REC, NAME)) > 500000)

    # what the kit refuses over the wire
    bad = pg.evaluate("async () => (await (await fetch('/api/iqlook?name=' + encodeURIComponent('../../etc/passwd'))).json())")
    check('a path outside the recordings folder is refused', bad.get('ok') is False, bad)
    gone = pg.evaluate("async () => (await (await fetch('/api/iqlook?name=nosuch.wav')).json())")
    check('a recording that is not there is refused', gone.get('ok') is False, gone.get('err'))
    r2 = pg.evaluate("async () => (await act({a: 'rec_trim', name: '../../etc/passwd', t0: 0, t1: 1}))")
    check('...and so is a trim of it', r2 is None or r2.get('ok') is False, r2)
    r3 = pg.evaluate("async (n) => (await act({a: 'rec_trim', name: n, t0: 2, t1: 2}))", NAME)
    check('a zero-length trim is refused', r3 is None or r3.get('ok') is False, r3)

    check('no page errors', not errs, errs[:2])
    br.close()
print('ALL PASS' if ok else 'SOME FAILED')
sys.exit(0 if ok else 1)
