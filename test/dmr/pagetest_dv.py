# SPDX-License-Identifier: GPL-3.0-or-later
"""One DMR channel, through the kit's own page and its page server, with the REAL OP25 behind it.

Run test/dmr/setup_dv.sh first. It starts the made-up kit with OP25 (the rig's build, at the kit's commit) and
a file of DMR symbols where the SDR would be: two timeslots, two different voices - a low one on slot 1, a
high one on slot 2 - so the PITCH of what OP25 sends to the sound port says whose speech is being played.
Nothing is received and nothing is transmitted.

What this is for: the gate and the adapter have their own tests, and run_op25.py shows OP25 obeys them. This
shows the same thing from where the operator sits - that the screen says what is actually happening, that
"Slot 2 only" changes what is HEARD and not just a button, and that no button on the screen can make an
encrypted call come out of the speaker.
"""
import json
import os
import re
import socket
import subprocess
import sys
import threading
import time

import numpy as np
from playwright.sync_api import sync_playwright

ok, n = True, 0
SHOTS = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'shots')
os.makedirs(SHOTS, exist_ok=True)


def check(name, cond, info=''):
    global ok, n
    n += 1
    ok = ok and bool(cond)
    print(('PASS ' if cond else 'FAIL ') + name + (' | ' + str(info) if info != '' else ''))


C = ['curl', '-s', '--noproxy', '127.0.0.1']
TOKEN = re.search(r"['\"]([0-9a-f]{32})['\"]",
                  subprocess.run(C + ['http://127.0.0.1:8090/'], capture_output=True, text=True).stdout).group(1)


def state(q=''):
    return json.loads(subprocess.run(C + ['http://127.0.0.1:8090/api/state?' + q], capture_output=True, text=True).stdout)


def post(o):
    return json.loads(subprocess.run(C + ['-X', 'POST', '-H', 'Content-Type: application/json', '-H', 'X-Digi-Token: ' + TOKEN,
                                          '-d', json.dumps(o), 'http://127.0.0.1:8090/api/do'],
                                     capture_output=True, text=True).stdout)


# ------------------------------------------------------------------ the sound port: what OP25 actually sends out
class Ear(threading.Thread):
    """Listens where the kit's player would (UDP 23456) and keeps every audio packet with the time it came."""

    def __init__(self):
        super().__init__(daemon=True)
        self.s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.s.bind(('127.0.0.1', 23456))
        self.s.settimeout(0.2)
        self.got, self.lock = [], threading.Lock()
        self.start()

    def run(self):
        while True:
            try:
                d = self.s.recv(4096)
            except socket.timeout:
                continue
            except OSError:
                return
            if len(d) > 2:
                with self.lock:
                    self.got.append((time.time(), d))

    def since(self, t0, t1=None):
        with self.lock:
            return [d for t, d in self.got if t >= t0 and (t1 is None or t <= t1)]

    def who(self, t0, t1=None):
        """Whose voice was heard in that stretch: 'slot 1' (low), 'slot 2' (high), 'nobody', or '?'."""
        raw = b''.join(self.since(t0, t1))
        x = np.frombuffer(raw[:len(raw) // 2 * 2], dtype='<i2').astype(float)
        got = []
        for i in range(0, len(x) - 2000, 2000):
            w = x[i:i + 2000] - x[i:i + 2000].mean()
            if np.abs(w).max() < 200:
                continue
            ac = np.correlate(w, w, 'full')[len(w) - 1:]
            k = 20 + int(np.argmax(ac[20:133]))
            if ac[k] > 0.3 * ac[0]:
                got.append(8000.0 / k)
        if not got:
            return 'nobody'
        hz = float(np.median(got))
        return 'slot 1' if 100 <= hz <= 135 else 'slot 2' if 180 <= hz <= 230 else '? (%d Hz)' % hz


ear = Ear()


def replay(name):
    os.symlink('/tmp/dv-test/%s.long.sym' % name, '/tmp/dv-test/replay.tmp')
    os.replace('/tmp/dv-test/replay.tmp', '/tmp/dv-test/replay.sym')


def wait(fn, secs=40, every=0.25):
    t0 = time.time()
    while time.time() - t0 < secs:
        v = fn()
        if v:
            return v
        time.sleep(every)
    return None


def running():
    st = state()
    d = st.get('data') or {}
    return st['mode'].get('mode') == 'dv' and 'op25' in (st.get('running') or []) and d.get('ok') and d.get('slots') and st


def stop():
    post({'a': 'quiet'})
    wait(lambda: 'op25' not in (state().get('running') or []), 20)
    time.sleep(0.5)


stop()
with sync_playwright() as pw:
    br = pw.chromium.launch()
    pg = br.new_page(viewport={'width': 854, 'height': 480}, device_scale_factor=1.5)
    errs = []
    pg.on('pageerror', lambda e: errs.append(str(e)))
    pg.goto('http://127.0.0.1:8090/#police', wait_until='networkidle')

    def js(code, *a):
        return pg.evaluate(code, *a)

    def text(sel):
        return js('(s) => { const e = document.querySelector(s); return e ? e.textContent : null; }', sel)

    def cls(sel):
        return js('(s) => { const e = document.querySelector(s); return e ? e.className : null; }', sel)

    def shown(sel):
        return js('(s) => { const e = document.querySelector(s); return !!e && getComputedStyle(e).display !== "none"; }', sel)

    # ================================================================== the list
    wait(lambda: js('() => document.querySelectorAll(\'#ps-list .item[data-key^="d:"]\').length'), 20)
    heads = js('() => [...document.querySelectorAll("#ps-list .hd")].map(e => e.textContent)')
    check('the Police list has a third section: DIGITAL VOICE (DMR)', any(h.startswith('DIGITAL VOICE (DMR)') for h in heads), heads)
    check('...which says what A does and what is played', any('A listens with OP25: clear calls only' in h for h in heads), heads)
    rows = js('() => [...document.querySelectorAll(\'#ps-list .item[data-key^="d:"]\')].map(e => ({k: e.dataset.key, i: +e.dataset.i, t: e.textContent}))')
    ps = state('ps=1')['ps']
    check('...with a row for every digital licence the server lists', len(rows) == len(ps['digital']) > 0, (len(rows), len(ps['digital'])))
    i_dmr = next(r['i'] for r in rows if ' DMR' in r['t'] and 'no decoder' not in r['t'])
    nx = next((r for r in rows if 'NXDN: no decoder on this kit' in r['t']), None)
    check('an NXDN-only licence is listed, and marked: no decoder on this kit', nx is not None,
          [r['t'][:60] for r in rows if 'NXDN' in r['t']][:3])
    check('a frequency also licensed for analog says so', any('· or analog' in r['t'] for r in rows), rows[0]['t'])
    check('the note under the list says encrypted calls are skipped and labelled, never decoded',
          'skipped and labelled, never decoded' in text('#ps-note'), text('#ps-note'))
    if nx:
        js('(k) => document.querySelector(\'#ps-list .item[data-key="\' + k + \'"]\').focus()', nx['k'])
        pg.keyboard.press('Enter')
        t = wait(lambda: 'NXDN' in (text('#toast') or '') and text('#toast'), 5)
        check('A on an NXDN row starts nothing and says why', bool(t) and 'no decoder' in t and state()['mode'].get('mode') != 'dv', t)
    # the D-pad reaches the new rows: Down from the last analog row lands on the first digital one
    last_a = js('() => { const a = [...document.querySelectorAll(\'#ps-list .item[data-key^="a:"]\')]; const e = a[a.length - 1]; e.focus(); return e.dataset.key; }')
    pg.keyboard.press('ArrowDown')
    check('Down from the last analog row lands on the first digital row',
          js('() => document.activeElement.dataset.key') == rows[0]['k'], (last_a, js('() => document.activeElement.dataset.key')))

    # ================================================================== both slots clear
    replay('both_clear')
    js('(k) => document.querySelector(\'#ps-list .item[data-key="\' + k + \'"]\').focus()', next(r['k'] for r in rows if r['i'] == i_dmr))
    t_start = time.time()
    pg.keyboard.press('Enter')
    st = wait(running, 45)
    check('A on a DMR row starts OP25 on that channel', bool(st), state()['mode'])
    check('...and the Police screen changes to the two timeslot cards', wait(lambda: shown('#police-dv'), 10)
          and not shown('#police-start') and not shown('#police-run'))
    wait(lambda: 'PLAYING' in (text('#dv-s1-st') or ''), 15)
    time.sleep(2.5)
    check('slot 1: PLAYING, with its group', 'SLOT 1 · ▶ PLAYING' == text('#dv-s1-st') and text('#dv-s1-tg') == 'Group 9001'
          and 'play' in cls('#dv-s1'), (text('#dv-s1-st'), text('#dv-s1-tg'), cls('#dv-s1')))
    check('slot 2: clear, NOT played, and why: one at a time', text('#dv-s2-st') == 'SLOT 2 · CLEAR, NOT PLAYED'
          and 'the other slot is being heard: one at a time' in text('#dv-s2-id') and 'play' not in cls('#dv-s2'),
          (text('#dv-s2-st'), text('#dv-s2-id')))
    check('...and what comes out of the sound port IS slot 1-s voice', ear.who(time.time() - 2.0) == 'slot 1', ear.who(time.time() - 2.0))
    check('"Either slot" is the one marked', js('() => [0,1,2].map(i => document.getElementById("dvb-" + i).classList.contains("on"))')
          == [True, False, False])
    check('the line under the buttons names the channel and says there is a signal',
          'MHz' in text('#dv-sys') and 'signal' in text('#dv-sys') and 'no signal' not in text('#dv-sys'), text('#dv-sys'))
    check('the header says what is being heard', '▶ DMR TG 9001 · slot 1' in js('() => document.body.innerText'),
          js('() => (document.querySelector("#now") || document.querySelector("header") || document.body).innerText.slice(0, 120)'))
    check('the keys bar is the running one', 'stop radio' in js('() => document.body.innerText'))
    pg.screenshot(path=os.path.join(SHOTS, 'dv-both-clear.png'))
    fits = js('''() => { const v = document.querySelector('#police-dv'), r = v.getBoundingClientRect();
        const kids = [...v.querySelectorAll('.call, .btns, .small, .side')].map(e => e.getBoundingClientRect());
        return {bottom: Math.max(...kids.map(k => k.bottom)), view: innerHeight, right: Math.max(...kids.map(k => k.right)), w: innerWidth,
                scrollY: document.documentElement.scrollHeight > innerHeight + 1}; }''')
    check('the two cards, the buttons and both lists fit the kit-s screen with no scrolling',
          fits['bottom'] <= fits['view'] and fits['right'] <= fits['w'] and not fits['scrollY'], fits)

    # ---- Slot 2 only: by the D-pad, and what is heard changes
    foc = js('() => document.activeElement && document.activeElement.id')
    check('after the screen changed, the D-pad is on one of its buttons', (foc or '').startswith('dvb-') or js(
        '() => !!document.activeElement.closest("#dv-btns")'), foc)
    js('() => document.getElementById("dvb-0").focus()')
    pg.keyboard.press('ArrowRight')
    pg.keyboard.press('ArrowRight')
    check('Right, Right from "Either slot" is "Slot 2 only"', js('() => document.activeElement.id') == 'dvb-2',
          js('() => document.activeElement.id'))
    t_sw = time.time()
    pg.keyboard.press('Enter')
    wait(lambda: 'PLAYING' in (text('#dv-s2-st') or ''), 6)
    t_done = time.time()
    time.sleep(2.5)
    check('"Slot 2 only": slot 2 is PLAYING', text('#dv-s2-st') == 'SLOT 2 · ▶ PLAYING' and 'play' in cls('#dv-s2'), text('#dv-s2-st'))
    check('...slot 1 is clear, not played, and says it is your choice', text('#dv-s1-st') == 'SLOT 1 · CLEAR, NOT PLAYED'
          and 'you chose slot 2 only' in text('#dv-s1-id'), (text('#dv-s1-st'), text('#dv-s1-id')))
    check('...and what comes out of the sound port is now slot 2-s voice', ear.who(time.time() - 2.0) == 'slot 2', ear.who(time.time() - 2.0))
    check('...the button is the one marked', js('() => [0,1,2].map(i => document.getElementById("dvb-" + i).classList.contains("on"))')
          == [False, False, True])
    check('...and it took effect within 2 s of the press', t_done - t_sw < 2.0, round(t_done - t_sw, 2))
    js('() => document.getElementById("dvb-0").click()')
    time.sleep(2.5)
    check('"Either slot" again: the conversation being heard (slot 2) is kept, not dropped for slot 1',
          text('#dv-s2-st') == 'SLOT 2 · ▶ PLAYING' and ear.who(time.time() - 1.5) == 'slot 2', (text('#dv-s2-st'), ear.who(time.time() - 1.5)))
    js('() => document.getElementById("dvb-1").click()')
    time.sleep(2.5)
    check('"Slot 1 only": back to slot 1-s voice', text('#dv-s1-st') == 'SLOT 1 · ▶ PLAYING' and ear.who(time.time() - 1.5) == 'slot 1',
          (text('#dv-s1-st'), ear.who(time.time() - 1.5)))
    calls = js('() => [...document.querySelectorAll("#dv-calls .item")].map(e => e.textContent)')
    check('Recent calls lists both, by group and slot', len(calls) == 2 and any('TG 9001' in c and 'slot 1' in c for c in calls)
          and any('TG 9002' in c and 'slot 2' in c for c in calls), calls)
    tally = js('() => [...document.querySelectorAll("#dv-groups .item")].map(e => e.textContent)')
    check('the groups are tallied: both clear', len(tally) == 2 and all(t.startswith('clear') and t.endswith('1×') for t in tally), tally)
    body = js('() => document.querySelector("#police-dv").innerText') + json.dumps(state().get('data'))
    check('neither calling radio-s address (7654321, 7654322) is on the screen or in what the server sends',
          '7654321' not in body and '7654322' not in body)
    # Stop
    js('() => [...document.querySelectorAll("#dv-btns button")].find(b => b.textContent === "Stop DMR").click()')
    check('"Stop DMR" stops OP25', wait(lambda: 'op25' not in (state().get('running') or []), 20) is not None)
    check('...and the list is back', wait(lambda: shown('#police-start') and not shown('#police-dv'), 10))
    t_q = time.time()
    time.sleep(1.5)
    check('...and the sound stops with it', len(ear.since(t_q + 0.5)) == 0, len(ear.since(t_q + 0.5)))

    # ================================================================== slot 1 clear, slot 2 encrypted
    replay('clear_enc')
    t0 = time.time()
    check('(a second channel starts)', post({'a': 'ps_dv', 'i': i_dmr})['ok'] and bool(wait(running, 45)))
    wait(lambda: 'ENCRYPTED' in (text('#dv-s2-st') or ''), 15)
    time.sleep(2.0)
    check('a new channel starts on "Either slot", whatever the last one was left on',
          js('() => [0,1,2].map(i => document.getElementById("dvb-" + i).classList.contains("on"))') == [True, False, False]
          and state()['data']['want'] == 0, state()['data']['want'])
    check('slot 2 says it is encrypted: ENCRYPTED: SKIPPED, with its group', text('#dv-s2-st') == 'SLOT 2 · ENCRYPTED: SKIPPED'
          and text('#dv-s2-tg') == 'Group 9002' and 'shut' in cls('#dv-s2'), (text('#dv-s2-st'), text('#dv-s2-tg'), cls('#dv-s2')))
    check('...and why, in words: the privacy bit in its link control', 'privacy bit is set in its link control' in text('#dv-s2-id'),
          text('#dv-s2-id'))
    check('slot 1 is clear and playing; the sound is slot 1-s voice', text('#dv-s1-st') == 'SLOT 1 · ▶ PLAYING'
          and ear.who(time.time() - 1.5) == 'slot 1', (text('#dv-s1-st'), ear.who(time.time() - 1.5)))
    pg.screenshot(path=os.path.join(SHOTS, 'dv-clear-enc.png'))
    cut = js('() => [...document.querySelectorAll("#police-dv .side .item span, #police-dv .side h2")].filter(e => e.scrollWidth > e.clientWidth + 1 || e.getClientRects().length > 1).map(e => e.textContent)')
    check('nothing in the two side lists is cut short or wrapped on the kit-s screen', cut == [], cut)
    tally = js('() => [...document.querySelectorAll("#dv-groups .item")].map(e => e.textContent)')
    check('the tally marks group 9002 encrypted and group 9001 clear',
          any(t.startswith('enc') and 'TG 9002' in t for t in tally)
          and any(t.startswith('clear') and 'TG 9001' in t for t in tally), tally)
    calls = js('() => [...document.querySelectorAll("#dv-calls .item")].map(e => e.textContent)')
    check('Recent calls marks the encrypted one "enc"', any('TG 9002' in c and c.endswith('slot 2 · enc') for c in calls), calls)
    # the button that asks for the encrypted slot
    t_sw = time.time()
    js('() => document.getElementById("dvb-2").click()')
    wait(lambda: state()['data'].get('want') == 2, 5)
    time.sleep(3.0)
    d = state()['data']
    check('"Slot 2 only" on an ENCRYPTED slot: the choice is taken...', d['want'] == 2, d['want'])
    check('...and NOTHING is played: OP25 is told to voice no slot', d['voiced'] == 0 and d['may'] == 1, (d['voiced'], d['may']))
    check('...not one audio packet comes out of the sound port', len(ear.since(t_sw + 1.0)) == 0, len(ear.since(t_sw + 1.0)))
    check('...slot 2 still says ENCRYPTED: SKIPPED, and slot 1 says it is clear but not your choice',
          text('#dv-s2-st') == 'SLOT 2 · ENCRYPTED: SKIPPED' and text('#dv-s1-st') == 'SLOT 1 · CLEAR, NOT PLAYED'
          and 'you chose slot 2 only' in text('#dv-s1-id'), (text('#dv-s2-st'), text('#dv-s1-st'), text('#dv-s1-id')))
    check('...and the header says so rather than naming a call', 'encrypted: skipped' in js('() => document.body.innerText'))
    pg.screenshot(path=os.path.join(SHOTS, 'dv-enc-chosen.png'))
    # no action the page can send opens it
    for o in ({'a': 'dv_slot', 'want': 3}, {'a': 'dv_slot', 'want': '2'}, {'a': 'dv_slot', 'want': -1}, {'a': 'dv_slot'},
              {'a': 'dv_slot', 'want': 2.5}, {'a': 'dv_slot', 'want': [2]}):
        r = post(o)
        check('the server refuses %s' % json.dumps(o), r.get('ok') is False, r)
    time.sleep(1.0)
    check('...and after all of them still nothing is played', state()['data']['voiced'] == 0 and len(ear.since(time.time() - 0.8)) == 0)

    # ================================================================== the gate stops answering
    pid = subprocess.run(['pgrep', '-u', 'kali', '-f', 'multi_rx.py'], capture_output=True, text=True).stdout.split()
    subprocess.run(['kill', '-STOP'] + pid)
    msg = wait(lambda: 'stopped answering' in (text('#dv-sys') or '') and text('#dv-sys'), 12)
    check('if the gate stops answering, the screen says so within seconds', bool(msg), text('#dv-sys'))
    check('...and stops showing any slot as PLAYING', 'PLAYING' not in (text('#dv-s1-st') or '') + (text('#dv-s2-st') or ''),
          (text('#dv-s1-st'), text('#dv-s2-st')))
    subprocess.run(['kill', '-CONT'] + pid)
    check('...and recovers when it answers again', wait(lambda: 'stopped answering' not in (text('#dv-sys') or ''), 10) is not None)
    stop()

    # ================================================================== both slots encrypted
    replay('both_enc')
    t0 = time.time()
    check('(a third channel starts)', post({'a': 'ps_dv', 'i': i_dmr})['ok'] and bool(wait(running, 45)))
    wait(lambda: 'ENCRYPTED' in (text('#dv-s1-st') or '') and 'ENCRYPTED' in (text('#dv-s2-st') or ''), 15)
    time.sleep(3.0)
    check('both slots encrypted: both cards say SKIPPED', text('#dv-s1-st') == 'SLOT 1 · ENCRYPTED: SKIPPED'
          and text('#dv-s2-st') == 'SLOT 2 · ENCRYPTED: SKIPPED', (text('#dv-s1-st'), text('#dv-s2-st')))
    check('...slot 2-s card shows the EMERGENCY flag it also carries', 'EMERGENCY' in text('#dv-s2-id'), text('#dv-s2-id'))
    check('...and from start to now not one audio packet has come out', len(ear.since(t0)) == 0, len(ear.since(t0)))
    js('() => show("home")')
    time.sleep(1.2)
    check('the Home tile for Police says what is going on', 'encrypted: skipped' in (text('#tl-police') or ''), text('#tl-police'))
    check('...and is marked as running', 'running' in js('() => document.querySelector(\'#v-home .tile[data-key="police"]\').className'))
    js('() => show("police")')
    stop()

    # ================================================================== OP25 dies
    replay('both_clear')
    check('(a fourth channel starts)', post({'a': 'ps_dv', 'i': i_dmr})['ok'] and bool(wait(running, 45)))
    subprocess.run(['pkill', '-KILL', '-u', 'kali', '-f', 'multi_rx.py'])
    check('if OP25 dies, the screen goes back to the list rather than showing a stale call',
          wait(lambda: shown('#police-start') and not shown('#police-dv'), 12))
    stop()

    # ================================================================== the P25 screen's tally
    # (OP25 following a P25 system is not something the bench can run; the hub's side of the tally is tested
    # against a stand-in in test/police/test_p25_tally.py. Here the page is handed that same shape and drawn.)
    js('() => show("police")')
    r = js("""() => {
        const keep = st;
        st = Object.assign({}, st, {mode: {mode: 'p25', detail: 'Test site, cqpsk'}, running: ['op25'], now: 1000,
            data: {err: null, cur: {tgid: 101, tag: 'Fire Dispatch', enc: false, hold: 0, system: 'TEST', freq: 851012500},
                   calls: [{t0: 990, tgid: 101, tag: 'Fire Dispatch', enc: false, dur: 10}, {t0: 950, tgid: 202, tag: 'Narcotics', enc: true, dur: 0}],
                   groups: [{tgid: 101, tag: 'Fire Dispatch', clear: 3, enc: 0, last: 990}, {tgid: 202, tag: 'Narcotics', clear: 0, enc: 2, last: 950},
                            {tgid: 303, tag: '', clear: 4, enc: 1, last: 900}, {tgid: 404, tag: '<img src=x onerror=alert(1)>', clear: 1, enc: 0, last: 800}]}});
        renderPolice();
        const vis = s => getComputedStyle(document.querySelector(s)).display !== 'none';
        const out = {run: vis('#police-run'), dv: vis('#police-dv'), start: vis('#police-start'),
                     rows: [...document.querySelectorAll('#p-groups .item')].map(e => [...e.children].map(c => c.textContent)),
                     kinds: [...document.querySelectorAll('#p-groups .item .a')].map(e => e.className),
                     imgs: document.querySelectorAll('#p-groups img').length, h: document.querySelector('#p-groups-h').textContent,
                     calls: document.querySelectorAll('#p-calls .item').length,
                     bottom: Math.max(...[...document.querySelectorAll('#police-run .call, #police-run .btns, #police-run .small, #police-run .side')].map(e => e.getBoundingClientRect().bottom)),
                     view: innerHeight};
        st = keep; renderPolice(); return out; }""")
    check('with OP25 following a P25 system, the P25 screen shows (not the DMR cards)', r['run'] and not r['dv'] and not r['start'], r)
    check('...and has a "Talkgroups heard" list under the recent calls', r['h'] == 'Talkgroups heard' and r['calls'] == 2, (r['h'], r['calls']))
    check('...a talkgroup whose calls were all clear is marked clear, with how many', r['rows'][0] == ['clear', 'Fire Dispatch', '3×'], r['rows'][0])
    check('...one whose calls were all encrypted is marked enc', r['rows'][1] == ['enc', 'Narcotics', '2×'], r['rows'][1])
    check('...one with both is marked mixed, with both counts, and a group with no name shows its number',
          r['rows'][2] == ['mixed', 'TG 303', '4 clear, 1 enc'], r['rows'][2])
    check('...clear is the calm colour, enc and mixed the warning one', r['kinds'] == ['a ok', 'a no', 'a no', 'a ok'], r['kinds'])
    check('...and a talkgroup name is text, never markup', r['imgs'] == 0 and r['rows'][3][1] == '<img src=x onerror=alert(1)>', r['rows'][3])
    check('...and the P25 screen still fits the kit-s screen with the list added', r['bottom'] <= r['view'], (r['bottom'], r['view']))

    # ================================================================== the Index
    js('() => show("index")')
    time.sleep(0.5)
    idx = js('() => (typeof IDX !== "undefined") ? IDX.filter(r => r[0] === "dmr").map(r => [r[3], r[4], r[5]]) : null')
    check('the Index knows where DMR lives: inside the Police screen', idx == [['inside', 'Home → Police', 'police']], idx)
    check('no script error on the page through all of that', errs == [], errs[:3])
    br.close()

print('\n%d checks, %s' % (n, 'ALL PASS' if ok else 'SOMETHING FAILED'))
sys.exit(0 if ok else 1)
