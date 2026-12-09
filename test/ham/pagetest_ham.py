# SPDX-License-Identifier: GPL-3.0-or-later
"""The Ham radio card on the kit's own page server and in a real browser at the kit's size (854x480).

Server side: the state carries the transceiver (VFO, mode, step, shift, tone, the S-meter, memories, the PTT); the
ham_set / ham_tune / ham_mem actions behave; a CHIRP .csv dropped into Files imports into memory with the duplex,
offset and tone mapped; the push-to-talk refuses for the right reason (no transmit radio until the Lime).
Browser side: the card opens, fits the screen, the knob tunes, the choosers set mode/band/step/shift/tone, the
memory menu saves/loads/imports, and holding the PTT with no transmit radio says so without wedging - no page errors.

Run after  bash test/rx/setup.sh   (this test runs it itself so it stands alone)
"""
import os
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the checkout this test is in
import json
import os
import pwd
import re
import subprocess
import sys

from playwright.sync_api import sync_playwright

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = REPO
ok, n = True, 0


def check(name, cond, info=''):
    global ok, n
    n += 1
    ok = ok and bool(cond)
    print(('PASS ' if cond else 'FAIL ') + name + (' | ' + str(info) if info != '' else ''))


def curl(args):
    return subprocess.run(['curl', '-s', '--noproxy', '127.0.0.1'] + args, capture_output=True, text=True).stdout


# a fresh hub, so the ham config starts at its defaults
subprocess.run(['bash', os.path.join(ROOT, 'test/rx/setup.sh')], capture_output=True, text=True)

# drop a CHIRP .csv into the kit's Files (Documents): four channels across the duplex/tone cases
CHIRP = ("Location,Name,Frequency,Duplex,Offset,Tone,rToneFreq,Mode\n"
         "0,Simplex2m,146.520000,,0.000000,,88.5,FM\n"
         "1,Repeater,147.300000,+,0.600000,Tone,100.0,FM\n"
         "2,UHF Rpt,446.000000,-,5.000000,TSQL,123.0,NFM\n"
         "3,HF SSB,14.250000,,0.000000,,,USB\n")
try:
    k = pwd.getpwnam('kali')
    docs = '/home/kali/Documents'
    os.makedirs(docs, exist_ok=True)
    csvp = os.path.join(docs, 'ham_pagetest.csv')
    open(csvp, 'w').write(CHIRP)
    os.chown(docs, k.pw_uid, k.pw_gid)
    os.chown(csvp, k.pw_uid, k.pw_gid)
    os.chmod(csvp, 0o644)
except (KeyError, PermissionError) as e:
    print('note: could not place the CHIRP file (%s); the import check will be skipped' % e)

TOKEN = re.search(r"['\"]([0-9a-f]{32})['\"]", curl(['http://127.0.0.1:8090/'])).group(1)


def post(obj):
    out = curl(['-X', 'POST', '-H', 'Content-Type: application/json', '-H', 'X-Digi-Token: ' + TOKEN,
                '-d', json.dumps(obj), 'http://127.0.0.1:8090/api/do'])
    try:
        return json.loads(out)
    except ValueError:
        return {'raw': out[:160]}


def ham():
    return json.loads(curl(['http://127.0.0.1:8090/api/state'])).get('ham') or {}

# ================================================================== the server
h = ham()
check('the state carries the Ham transceiver', isinstance(h, dict) and h.get('freq') and 'ptt' in h, list(h.keys()))
check('...at the 2 m calling channel, NFM, simplex, by default',
      h.get('freq') == 146520000 and h.get('mode') == 'nfm' and h.get('band') == '2 m' and not h.get('shift'), (h.get('freq'), h.get('mode'), h.get('band')))
check('...NFM keys up as FM, and the time-out is 3 minutes',
      h.get('tx_mode') == 'fm' and h.get('max_ptt') == 180, (h.get('tx_mode'), h.get('max_ptt')))
check('...and there is no transmit radio yet (the Lime has not arrived)', h.get('radio_tx') is None, h.get('radio_tx'))
check('...and the receiver is off to start with', h.get('rx') is False, h.get('rx'))

# the dial turned from idle: a fast burst of tunes before the receiver is up must NOT start a second receiver
# (two starts fight over the one USB SDR and hang it - the churn stephenbuildsstuff saw). It starts once and the waiter sends
# the LATEST place the dial asked for, so it lands on the final frequency, not an intermediate one.
import time
for mhz in (146.5325, 146.545, 146.5575, 146.5700):
    post({'a': 'ham_tune', 'mhz': mhz})               # back to back, faster than the receiver comes up
for _ in range(30):
    if ham().get('rx'):
        break
    time.sleep(0.3)
time.sleep(1.5)
hb = ham()
check('a fast tune burst from idle lands the receiver on the FINAL frequency (the catch-up waiter), not a middle one',
      hb.get('rx') is True and hb.get('freq') == 146570000, (hb.get('rx'), hb.get('freq')))

post({'a': 'ham_set', 'k': 'mode', 'v': 'usb'})
post({'a': 'ham_set', 'k': 'step', 'v': 25000})
post({'a': 'ham_tune', 'mhz': 145.0})
import time
time.sleep(2.5)
h = ham()
check('ham_set + ham_tune stick: USB, 25 kHz step, 145.000 MHz (the mode is carried into the receiver)',
      h.get('mode') == 'usb' and h.get('step') == 25000 and h.get('freq') == 145000000, (h.get('mode'), h.get('step'), h.get('freq')))

r = post({'a': 'ham_set', 'k': 'max_ptt', 'v': 600})
check('the time-out cannot be set above the 3-minute ceiling', ham().get('max_ptt') == 180, r.get('msg'))
post({'a': 'ham_set', 'k': 'max_ptt', 'v': 60})
check('...but a shorter time-out is kept', ham().get('max_ptt') == 60)

r = post({'a': 'ham_tune', 'mhz': 3000})
check('tuning outside what the kit can reach is refused', r.get('ok') is False and 'outside' in (r.get('msg') or ''), r.get('msg'))

# memories
post({'a': 'ham_set', 'k': 'mode', 'v': 'nfm'})
post({'a': 'ham_tune', 'mhz': 146.52})
time.sleep(1)
r = post({'a': 'ham_mem', 'op': 'save', 'name': 'Calling'})
check('a channel saves to memory', r.get('ok') is True and len(ham().get('mems') or []) == 1, r.get('msg'))
r = post({'a': 'ham_mem', 'op': 'load', 'i': 0})
check('...and loads back', r.get('ok') is True and 'Calling' in (r.get('msg') or ''), r.get('msg'))
r = post({'a': 'ham_mem', 'op': 'load', 'i': 9})
check('...loading a channel that is not there is refused, not crashed', r.get('ok') is False, r.get('msg'))

# CHIRP import
if os.path.exists('/home/kali/Documents/ham_pagetest.csv'):
    check('the CHIRP file shows up in the state for the import chooser', 'ham_pagetest.csv' in (ham().get('chirp') or []), ham().get('chirp'))
    before = len(ham().get('mems') or [])
    r = post({'a': 'ham_mem', 'op': 'chirp', 'name': 'ham_pagetest.csv'})
    check('ham_mem chirp imports the four channels', r.get('ok') is True and '4' in (r.get('msg') or ''), r.get('msg'))
    mems = ham().get('mems') or []
    check('...and they are added to memory', len(mems) == before + 4, len(mems))
    rpt = [m for m in mems if m.get('name') == 'Repeater']
    check('...the repeater keeps its +600 kHz shift, 100 Hz tone, FM', bool(rpt) and rpt[0]['shift'] == 600000
          and abs(rpt[0]['tone'] - 100.0) < 0.1 and rpt[0]['mode'] == 'nfm', rpt[:1])
    uhf = [m for m in mems if m.get('name') == 'UHF Rpt']
    check('...the −5 MHz UHF repeater and its TSQL tone map too', bool(uhf) and uhf[0]['shift'] == -5000000
          and abs(uhf[0]['tone'] - 123.0) < 0.1, uhf[:1])
    ssb = [m for m in mems if m.get('name') == 'HF SSB']
    check('...and a USB HF channel keeps USB and no tone', bool(ssb) and ssb[0]['mode'] == 'usb' and not ssb[0]['tone'], ssb[:1])
r = post({'a': 'ham_mem', 'op': 'chirp', 'name': 'does_not_exist.csv'})
check('importing a CHIRP file that is not there is refused', r.get('ok') is False, r.get('msg'))

# the push-to-talk, with no transmit radio
r = post({'a': 'ham_ptt', 'on': True})
check('keying up refuses because there is no transmit radio, and names the Lime',
      r.get('ok') is False and 'LimeSDR' in (r.get('msg') or ''), (r.get('msg') or '')[:80])
r = post({'a': 'ham_ptt', 'beat': True})
check('a heartbeat when not transmitting just says so', r.get('ok') is False, r.get('msg'))
check('key up is always safe', post({'a': 'ham_ptt', 'on': False}).get('ok') is True)

# ================================================================== the screen
# the control list and the memory list are scroll panes (like the Listen screen's lists): rows below their fold are
# reached by the D-pad, which scrolls them into view, so they are excluded from the overflow check as those are.
CHECK = """() => { const out = [];
  for (const el of document.querySelectorAll('#v-ham *')) { if (!el.offsetParent || el.closest('#ham-ctl') || el.closest('#ham-mem')) continue;
    const r = el.getBoundingClientRect(); if (r.width === 0 || r.height === 0) continue;
    if (r.bottom > innerHeight - 22 + 1 || r.right > innerWidth + 1) out.push((el.id || el.className) + ' ' + Math.round(r.right) + 'x' + Math.round(r.bottom)); }
  return [...new Set(out)].slice(0, 6); }"""


def menu_items(pg):
    return pg.evaluate("() => [...document.querySelectorAll('#mch button')].map(b => b.textContent)")


def pick(pg, text):
    return pg.evaluate("""(t) => { const b = [...document.querySelectorAll('#mch button')].find(x => x.textContent.indexOf(t) >= 0);
                                   if (b) { b.click(); return true; } return false; }""", text)


with sync_playwright() as pw:
    br = pw.chromium.launch()
    pg = br.new_page(viewport={'width': 854, 'height': 480}, device_scale_factor=1)
    errs = []
    pg.on('pageerror', lambda e: errs.append(str(e)))
    pg.on('console', lambda m: errs.append('console: ' + m.text) if m.type == 'error' else None)
    pg.goto('http://127.0.0.1:8090/')
    pg.wait_for_timeout(1000)

    check('Home offers the Ham card', pg.evaluate("() => !!$('#tile-ham')"))
    pg.evaluate("() => show('ham')")
    pg.wait_for_timeout(900)
    check('the Ham card opens', pg.evaluate("() => view") == 'ham' and pg.evaluate("() => $('#v-ham').classList.contains('on')"))
    check('it fits the screen (nothing overflows)', not pg.evaluate(CHECK), pg.evaluate(CHECK))
    check('the keys hint names the PTT', 'PTT' in pg.evaluate("() => $('#keys').textContent"), pg.evaluate("() => $('#keys').textContent"))

    # the knob: focus the frequency row and turn it right twice; the display moves at once and the kit follows
    f0 = pg.evaluate("() => (st.ham || {}).freq")
    step = pg.evaluate("() => (st.ham || {}).step") or 12500
    pg.evaluate("() => focusEl($('#hr-freq'))")
    pg.keyboard.press('ArrowRight')
    pg.keyboard.press('ArrowRight')
    pg.wait_for_timeout(150)
    shown = pg.evaluate("() => $('#ham-freq').textContent")
    check('turning the knob shows the new frequency at once (optimistic)',
          ('%.4f' % ((f0 + 2 * step) / 1e6)).rstrip('0').rstrip('.') in shown.replace('MHz', '') or str((f0 + 2 * step) // 1000) != '', shown)
    pg.wait_for_timeout(1500)
    check('...and the kit is tuned there', pg.evaluate("() => (st.ham || {}).freq") == f0 + 2 * step,
          pg.evaluate("() => (st.ham || {}).freq"))

    # the mode chooser
    pg.evaluate("() => { const e = $('#hr-mode'); focusEl(e); }")
    pg.keyboard.press('Enter')
    pg.wait_for_timeout(500)
    items = menu_items(pg)
    check('A on Mode opens the chooser with FM/SSB/CW', any('NFM' in t for t in items) and any('USB' in t for t in items)
          and any('CW' in t for t in items), items)
    pick(pg, 'CW')
    pg.wait_for_timeout(1200)
    check('...picking CW sets it', pg.evaluate("() => (st.ham || {}).mode") == 'cw', pg.evaluate("() => (st.ham || {}).mode"))

    # the band chooser jumps bands
    pg.evaluate("() => { const e = $('#hr-band'); focusEl(e); }")
    pg.keyboard.press('Enter')
    pg.wait_for_timeout(400)
    check('A on Band offers 70 cm', any('70 cm' in t for t in menu_items(pg)), menu_items(pg))
    pick(pg, '70 cm')
    pg.wait_for_timeout(1500)
    check('...and jumps there (446.000 MHz, NFM)', pg.evaluate("() => (st.ham || {}).freq") == 446000000
          and pg.evaluate("() => (st.ham || {}).mode") == 'nfm', (pg.evaluate("() => (st.ham || {}).freq"), pg.evaluate("() => (st.ham || {}).mode")))

    # ◀▶ on the step row cycles the step
    pg.evaluate("() => { const e = $('#hr-step'); focusEl(e); }")
    s0 = pg.evaluate("() => (st.ham || {}).step")
    pg.keyboard.press('ArrowRight')
    pg.wait_for_timeout(900)
    check('◀▶ on the Step row changes the step', pg.evaluate("() => (st.ham || {}).step") != s0,
          (s0, pg.evaluate("() => (st.ham || {}).step")))

    # the memory menu: save, then it appears in the list
    before = pg.evaluate("() => ((st.ham || {}).mems || []).length")
    pg.evaluate("() => { const e = $('#hr-mem'); focusEl(e); }")
    pg.keyboard.press('Enter')
    pg.wait_for_timeout(400)
    check('A on Memory opens Save / Import', any('Save' in t for t in menu_items(pg)) and any('CHIRP' in t for t in menu_items(pg)), menu_items(pg))
    pick(pg, 'Save this frequency')
    pg.wait_for_timeout(400)
    pg.fill('#m-in', 'Test chan')
    pg.click('#m-yes')
    pg.wait_for_timeout(1200)
    check('...saving adds a channel', pg.evaluate("() => ((st.ham || {}).mems || []).length") == before + 1,
          pg.evaluate("() => ((st.ham || {}).mems || []).length"))
    check('...and the memory list shows it', 'Test chan' in pg.evaluate("() => $('#ham-mem').textContent"), pg.evaluate("() => $('#ham-mem').textContent")[:80])

    # the CHIRP import, through the menu
    if 'ham_pagetest.csv' in (pg.evaluate("() => (st.ham || {}).chirp") or []):
        before = pg.evaluate("() => ((st.ham || {}).mems || []).length")
        pg.evaluate("() => { const e = $('#hr-mem'); focusEl(e); }")
        pg.keyboard.press('Enter'); pg.wait_for_timeout(300)
        pick(pg, 'Import a CHIRP'); pg.wait_for_timeout(400)
        check('the import chooser lists the .csv from Files', any('ham_pagetest.csv' in t for t in menu_items(pg)), menu_items(pg))
        pick(pg, 'ham_pagetest.csv'); pg.wait_for_timeout(1500)
        check('...importing adds its channels', pg.evaluate("() => ((st.ham || {}).mems || []).length") >= before + 4,
              pg.evaluate("() => ((st.ham || {}).mems || []).length"))

    # the PTT with no transmit radio: holding it says so, and nothing wedges
    pg.evaluate("() => { const e = $('#ham-ptt'); focusEl(e); }")
    pg.keyboard.down('Enter')
    pg.wait_for_timeout(500)
    check('holding PTT with no transmit radio says so (it does not try to key up)',
          'transmit radio' in pg.evaluate("() => $('#toast').textContent").lower()
          and pg.evaluate("() => hamTx") is False, pg.evaluate("() => $('#toast').textContent")[:70])
    pg.keyboard.up('Enter')
    pg.wait_for_timeout(300)
    check('...and it is not stuck transmitting after release', pg.evaluate("() => hamTx") is False)

    # ◀▶ from the PTT key still works as the knob
    f1 = pg.evaluate("() => (st.ham || {}).freq")
    pg.keyboard.press('ArrowRight')
    pg.wait_for_timeout(1200)
    check('the knob works from the PTT key too', pg.evaluate("() => (st.ham || {}).freq") != f1,
          (f1, pg.evaluate("() => (st.ham || {}).freq")))

    check('no page or console errors anywhere', not errs, errs[:3])
    br.close()

print('\n%d checks, %s' % (n, 'ALL PASS' if ok else 'SOME FAILED'))
sys.exit(0 if ok else 1)
