# SPDX-License-Identifier: GPL-3.0-or-later
"""Job 369 (off the kit): the "Listen here" control on the Listen screen (Web Access only). It shows only under the Web Access
layer, plays /api/audio on THIS device with a device-local volume, and stops when the receiver stops or you leave Listen.
Audio is stubbed (headless can't play); the MP3 chain itself is covered by test_audio369.py. Run after setup_flock.sh."""
import sys
from playwright.sync_api import sync_playwright
ok = True
def check(n, c, i=''):
    global ok; ok = ok and bool(c); print(('PASS ' if c else 'FAIL ') + n + (' ' + str(i) if i != '' else ''))
with sync_playwright() as pw:
    br = pw.chromium.launch(); pg = br.new_page(viewport={'width': 1280, 'height': 800}); errs = []
    pg.on('pageerror', lambda e: errs.append(str(e)))
    pg.goto('http://127.0.0.1:8090/#listen'); pg.wait_for_timeout(1200)
    # stub Audio to record what the UI does; force the running view + the Web Access layer
    pg.evaluate("""() => {
      window.__a = [];
      window.Audio = class { constructor(src){ this.src=src; this.volume=1; this.paused=true; this._ev={}; window.__a.push(this);
        Object.defineProperty(this,'onplaying',{set:f=>this._ev.playing=f,get:()=>this._ev.playing}); }
        play(){ this.paused=false; this.played=true; return Promise.resolve(); }
        pause(){ this.paused=true; } removeAttribute(){ this.src=''; } load(){} };
      document.documentElement.classList.add('phone');
      for (let i = 1; i < 99999; i++) clearInterval(i);   // freeze the poll/render loop so it doesn't reset our stub
      document.getElementById('rx-run').style.display='flex';
    }""")
    pg.wait_for_timeout(100)
    vis = pg.evaluate("() => getComputedStyle(document.getElementById('rx-audio')).display")
    check('Listen here is shown under the Web Access layer', vis == 'flex', vis)
    noPhone = pg.evaluate("() => { document.documentElement.classList.remove('phone'); const d=getComputedStyle(document.getElementById('rx-audio')).display; document.documentElement.classList.add('phone'); return d; }")
    check('Listen here is hidden on the kit\'s own screen (no Web Access layer)', noPhone == 'none', noPhone)
    # click Listen here -> an <audio> for /api/audio is created and played
    pg.eval_on_selector('#rx-hear', 'e => e.click()'); pg.wait_for_timeout(100)
    r = pg.evaluate("() => { const a = window.__a[0]; return a ? [a.src, a.played===true] : null; }")
    check('tapping Listen here plays /api/audio on this device', r and r[0].endswith('/api/audio') and r[1], r)
    # simulate playback starting -> button shows Stop
    pg.evaluate("() => window.__a[0]._ev.playing && window.__a[0]._ev.playing()"); pg.wait_for_timeout(50)
    btn = pg.eval_on_selector('#rx-hear', 'e => e.textContent')
    check('while playing, the button offers Stop', 'Stop' in btn, btn)
    # the volume slider sets THIS device's volume (local), not the kit's
    pg.eval_on_selector('#rx-hvol', "e => { e.value = 40; e.dispatchEvent(new Event('input')); }"); pg.wait_for_timeout(50)
    vol = pg.evaluate("() => window.__a[0].volume")
    check('the volume slider sets this device\'s own volume', abs(vol - 0.40) < 0.01, vol)
    # leaving Listen stops playback on this device
    pg.evaluate("() => show('home')"); pg.wait_for_timeout(100)
    stopped = pg.evaluate("() => window.__a[0].paused === true")
    check('leaving Listen stops the sound on this device', stopped)
    check('no page errors', not errs, errs[:2])
    br.close()
print('ALL PASS' if ok else 'SOME FAILED'); sys.exit(0 if ok else 1)
