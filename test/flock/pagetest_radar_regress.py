# SPDX-License-Identifier: GPL-3.0-or-later
"""(The buttons are pressed as the D-pad's A key does: activate(). A mouse click on a toggle runs it twice, as before.)
The radar screen without Flock (the usual v2 stub room; off the kit): nothing of Flock shows while it is off, the
Tags only and Wi-Fi filters, a device's details, the Sensing question; no page errors. Run after test/rx/setup.sh
with the v2 presence-listener stub (test/flock/teardown_flock.sh puts it back)."""
import sys, time
from playwright.sync_api import sync_playwright
ok = True
def check(n, c, i=''):
    global ok; ok = ok and bool(c); print(('PASS ' if c else 'FAIL ') + n + (' ' + str(i) if i != '' else ''))
def wait(pg, js, s=12):
    t = time.time()
    while time.time() - t < s:
        if pg.evaluate(js): return True
        pg.wait_for_timeout(250)
    return False
with sync_playwright() as p:
    b = p.chromium.launch(); errs = []
    pg = b.new_page(viewport={'width': 847, 'height': 424}, device_scale_factor=1.5)
    pg.on('pageerror', lambda e: errs.append(str(e)))
    pg.goto('http://127.0.0.1:8090/#radar')
    check('the room is heard', wait(pg, "()=>radarDevs.length>=10"), pg.evaluate("()=>radarDevs.length"))
    check('Flock off: button, no line, no tags, no marks, the usual note', pg.evaluate("()=>$('#rb-flock').textContent==='Flock: off' && !$('#r-flock').classList.contains('on') && radarDevs.every(d=>!d.fl) && flockDrawn===0")
          and pg.evaluate("()=>$('#r-note').textContent").startswith('Distances are rough'))
    pg.evaluate("()=>focusEl($('#rb-wifi'))")            # out of the list: the list redraws in full (in it, rows keep their places)
    pg.wait_for_timeout(1200)
    n0 = len(pg.evaluate("()=>[...document.querySelectorAll('#r-list .item')]"))
    pg.evaluate("()=>activate($('#rb-wifi'))"); pg.wait_for_timeout(1500)
    n1 = len(pg.evaluate("()=>[...document.querySelectorAll('#r-list .item')]"))
    check('Wi-Fi: on adds the access points to the list', n1 > n0, (n0, n1))
    pg.evaluate("()=>activate($('#rb-tags'))"); pg.wait_for_timeout(1500)
    t = pg.evaluate("()=>[...document.querySelectorAll('#r-list .item')].map(e=>e.textContent)")
    check('Tags only: just the Find My tag', len(t) == 1 and 'FIND MY TAG' in t[0], t)
    pg.evaluate("()=>{activate($('#rb-tags')); activate($('#rb-wifi'));}")
    pg.evaluate("()=>radarDetailOpen(radarDevs.find(d=>d.k==='find-my').key)")
    check('a device\'s details as before (no Flock section)', wait(pg, "()=>$('#r-detail h4') && $('#r-detail h4').textContent!=='Flock match' && /FIND MY/.test($('#r-detail .dt').textContent)"),
          pg.evaluate("()=>$('#r-detail').textContent.slice(0,120)"))
    pg.evaluate("()=>radarDetailClose(false)")
    pg.evaluate("()=>activate($('#mc-csi'))")
    check('the Sensing question as before', wait(pg, "()=>$('#modal').classList.contains('on') && /sensing firmware/.test($('#md').textContent)", 4))
    pg.evaluate("()=>$('#m-no').click()")
    check('no page errors', not errs, errs[:3])
    b.close()
print('ALL PASS' if ok else 'SOME FAILED'); sys.exit(0 if ok else 1)
