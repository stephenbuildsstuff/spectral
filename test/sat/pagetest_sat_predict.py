# SPDX-License-Identifier: GPL-3.0-or-later
"""The Satellites screen in pass-prediction mode (no decoder marker -> recording disabled). Off the kit, made-up orbits.
Run after: DIGI_SAT_TEST_PASS=600,600,30 bash test/rx/setup.sh"""
import os
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the checkout this test is in
import time
from playwright.sync_api import sync_playwright
SHOT=(REPO + '/test/rx/shots/')
ok=True
def check(n,c,i=''):
    global ok; ok=ok and bool(c); print(('PASS ' if c else 'FAIL ')+n+(' '+i if i else ''))
def wait(pg,js,s=10):
    t=time.time()
    while time.time()-t<s:
        if pg.evaluate(js): return True
        pg.wait_for_timeout(250)
    return False
with sync_playwright() as p:
    b=p.chromium.launch(); errs=[]
    pg=b.new_page(viewport={'width':854,'height':480}, device_scale_factor=1.5)
    pg.on('pageerror', lambda e: errs.append(str(e)))
    pg.on('console', lambda m: errs.append('console: '+m.text) if m.type=='error' and 'tile.openstreetmap' not in m.text and 'Failed to load resource' not in m.text else None)
    pg.goto('http://127.0.0.1:8090/#sat'); pg.wait_for_timeout(3000)
    check('on the Satellites screen', pg.evaluate("()=>view")=='sat')
    check('passes are listed', wait(pg,"()=>document.querySelectorAll('#sat-list .item').length>=4",15), str(pg.evaluate("()=>document.querySelectorAll('#sat-list .item').length")))
    check('can_record is off', pg.evaluate("()=>!(st.sat&&st.sat.can_record)"))
    vis=pg.evaluate("()=>['sat-auto','sat-min','sat-next'].map(i=>getComputedStyle($('#'+i)).display)")
    check('record controls hidden', all(v=='none' for v in vis), str(vis))
    note=pg.evaluate("()=>$('#sat-note').textContent")
    check('note says pass times only', 'pass times only' in note, note)
    check('the next-pass line has no "will record"', 'will record' not in pg.evaluate("()=>$('#sat-now').textContent"), pg.evaluate("()=>$('#sat-now').textContent"))
    # picking a pass does nothing (no record)
    before=pg.evaluate("()=>JSON.stringify((st.sat.passes||[]).map(p=>p.mark))")
    pg.evaluate("()=>{const e=document.querySelector('#sat-list .item'); if(e){focusEl(e); e.click();}}"); pg.wait_for_timeout(600)
    check('picking a pass is a no-op without a decoder', pg.evaluate("()=>JSON.stringify((st.sat.passes||[]).map(p=>p.mark))")==before)
    pg.screenshot(path=SHOT+'sat-predict.png')
    # home tile still shows the next pass
    pg.evaluate("()=>show('home')"); pg.wait_for_timeout(500)
    check('home tile shows next pass', wait(pg,"()=>($('#tl-sat')||{}).textContent.startsWith('next ')",6), pg.evaluate("()=>($('#tl-sat')||{}).textContent"))
    check('no page errors', not errs, str(errs[:3]))
    b.close()
print('ALL PASS' if ok else 'SOME FAILED')
