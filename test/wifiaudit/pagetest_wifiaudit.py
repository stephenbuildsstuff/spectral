# SPDX-License-Identifier: GPL-3.0-or-later
"""The Wi-Fi Audit (transmit) rows at the kit's page size (off the kit; stub tools, monitor-stub veth). Ungated for
hand-use: rows always active, pick a target off the Wi-Fi scan -> pick a duration -> it runs; Stop ends it; beacon
flood prompts for an ESSID; no scan -> a clear toast and nothing runs. Also checks the rows scroll (no clipping).
Run after test/wifiaudit/setup_page.sh."""
import os
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the checkout this test is in
import time
from playwright.sync_api import sync_playwright
SHOT = (REPO + '/test/rx/shots/')
ok = True
def check(n, c, i=''):
    global ok; ok = ok and bool(c); print(('PASS ' if c else 'FAIL ') + n + (' ' + i if i else ''))
def wait(pg, js, s=10):
    t = time.time()
    while time.time() - t < s:
        if pg.evaluate(js): return True
        pg.wait_for_timeout(250)
    return False
def modal(pg): return pg.evaluate("()=>$('#modal').classList.contains('on')")
def menu(pg): return pg.evaluate("()=>$('#menu').classList.contains('on')")
APS = [{'bssid': 'AA:BB:CC:DD:EE:FF', 'essid': 'TESTNET', 'ch': 6, 'pwr': -42, 'enc': 'WPA2', 'auth': 'PSK', 'clients': 2},
       {'bssid': '11:22:33:44:55:66', 'essid': '', 'ch': 11, 'pwr': -71, 'hidden': True, 'enc': 'WPA2', 'auth': 'PSK'}]
def setAPs(pg, aps): pg.evaluate("a=>{SN.data={mode:'wifi',t:Date.now()/1000,aps:a,clients:[],counts:{aps:a.length,clients:0}};}", aps)
def clickMenu(pg, needle):
    pg.evaluate("n=>{const b=[...document.querySelectorAll('#mch button')].find(x=>x.textContent.includes(n)); if(b)b.click();}", needle)
with sync_playwright() as p:
    b = p.chromium.launch(); errs = []
    pg = b.new_page(viewport={'width': 854, 'height': 480}, device_scale_factor=1.5)
    pg.on('pageerror', lambda e: errs.append(str(e)))
    pg.on('console', lambda m: errs.append('console: ' + m.text) if m.type == 'error' and 'tile.openstreetmap' not in m.text and 'Failed to load resource' not in m.text else None)
    pg.goto('http://127.0.0.1:8090/#wifi'); pg.wait_for_timeout(3000)
    check('on the Wi-Fi screen', pg.evaluate("()=>view") == 'wifi')
    check('the audit rows are present', wait(pg, "()=>st.wa && st.wa.installed && getComputedStyle($('#wr-wa-deauth')).display!=='none'"), str(pg.evaluate("()=>st.wa&&st.wa.installed")))
    # ungated: no AUTHORIZATION row, no signed-scope label, rows active and not dim
    check('no authorization row', pg.evaluate("()=>!$('#wr-wa')"))
    check('separator says lab / permission only', 'permission' in pg.evaluate("()=>$('#wr-wa-sep').textContent").lower(), pg.evaluate("()=>$('#wr-wa-sep').textContent"))
    check('deauth row active (A ▶), not dim', pg.evaluate("()=>$('#wv-wa-deauth').textContent")=='A ▶' and not pg.evaluate("()=>$('#wr-wa-deauth').classList.contains('dim')"))
    # scroll: the list overflows and the last row scrolls fully into view (above the footer) -- no clipping
    check('rows list scrolls (content taller than box)', pg.evaluate("()=>$('#wf-rows').scrollHeight > $('#wf-rows').clientHeight+4"))
    reach = pg.evaluate("""()=>{const r=$('#wf-rows'),e=$('#wr-wa-mdk4b'); e.scrollIntoView({block:'nearest'});
        const rb=r.getBoundingClientRect(), eb=e.getBoundingClientRect();
        return eb.bottom<=rb.bottom+1 && eb.top>=rb.top-1;}""")
    check('last audit row scrolls fully into view (not clipped)', reach)
    pg.screenshot(path=SHOT + 'wa-rows.png')
    # no scan yet -> pressing Deauth gives a toast and opens no menu
    setAPs(pg, [])
    pg.evaluate("()=>{focusEl($('#wr-wa-deauth')); $('#wr-wa-deauth').click();}"); pg.wait_for_timeout(500)
    check('no scan -> no target menu', not menu(pg))
    check('no scan -> nothing runs', not pg.evaluate("()=>st.wa&&st.wa.run"))
    # with a scan -> pick a target, then a duration -> it runs
    setAPs(pg, APS)
    pg.evaluate("()=>{focusEl($('#wr-wa-deauth')); $('#wr-wa-deauth').click();}"); pg.wait_for_timeout(500)
    check('target menu opens from the scan', menu(pg) and pg.evaluate("()=>$('#mq2').textContent").startswith('Target'), pg.evaluate("()=>$('#mq2').textContent"))
    check('menu lists the scanned AP', pg.evaluate("()=>[...document.querySelectorAll('#mch button')].some(b=>b.textContent.includes('AA:BB:CC:DD:EE:FF'))"))
    clickMenu(pg, 'AA:BB:CC:DD:EE:FF'); pg.wait_for_timeout(400)
    check('duration menu opens (the confirm to transmit)', menu(pg) and 'for' in pg.evaluate("()=>$('#mq2').textContent"), pg.evaluate("()=>$('#mq2').textContent"))
    clickMenu(pg, '2 min')
    check('deauth runs after pick + duration', wait(pg, "()=>st.wa && st.wa.run && st.wa.run.action==='deauth'", 20), str(pg.evaluate("()=>st.wa&&st.wa.run")))
    check('the run shows a countdown', wait(pg, "()=>st.wa.run && $('#wv-wa-deauth').textContent.indexOf('●')>=0", 6), pg.evaluate("()=>$('#wv-wa-deauth').textContent"))
    check('the status panel shows the running audit live', wait(pg, "()=>$('#wt-1').textContent.indexOf('Deauth')>=0 && $('#wt-1').textContent.indexOf('left')>=0", 6), pg.evaluate("()=>$('#wt-1').textContent"))
    pg.screenshot(path=SHOT + 'wa-run.png')
    # stop
    pg.evaluate("()=>{focusEl($('#wr-wa-stop')); $('#wr-wa-stop').click();}"); pg.wait_for_timeout(400)
    if modal(pg): pg.evaluate("()=>$('#m-yes').click()")
    check('Stop ends the run', wait(pg, "()=>!(st.wa && st.wa.run)", 15), str(pg.evaluate("()=>st.wa&&st.wa.run")))
    # beacon flood: prompt for an ESSID, then a duration -> runs
    pg.evaluate("()=>{focusEl($('#wr-wa-mdk4b')); $('#wr-wa-mdk4b').click();}"); pg.wait_for_timeout(500)
    check('beacon flood prompts for an ESSID', modal(pg) and 'ESSID' in pg.evaluate("()=>$('#mq').textContent"), pg.evaluate("()=>$('#mq').textContent"))
    pg.evaluate("()=>{$('#m-in').value='MY-TEST-AP'; $('#m-yes').click();}"); pg.wait_for_timeout(400)
    check('beacon flood duration menu opens', menu(pg) and 'MY-TEST-AP' in pg.evaluate("()=>$('#mq2').textContent"), pg.evaluate("()=>$('#mq2').textContent"))
    clickMenu(pg, '1 min')
    check('beacon flood runs', wait(pg, "()=>st.wa&&st.wa.run&&st.wa.run.action==='mdk4_beacon'", 20), str(pg.evaluate("()=>st.wa&&st.wa.run")))
    pg.evaluate("()=>act({a:'wa_stop',back:true})"); pg.wait_for_timeout(600)
    check('no page errors', not errs, str(errs[:3]))
    b.close()
print('ALL PASS' if ok else 'SOME FAILED')
