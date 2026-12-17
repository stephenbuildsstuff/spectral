# SPDX-License-Identifier: GPL-3.0-or-later
import os
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the checkout this test is in
import time
from playwright.sync_api import sync_playwright
def mo(pg): return pg.evaluate("() => radarMotion")
with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page(viewport={'width': 847, 'height': 424}, device_scale_factor=1.5)
    errs = []; pg.on('pageerror', lambda e: errs.append(str(e)))
    pg.goto('http://127.0.0.1:8090/#radar'); pg.wait_for_timeout(33000)
    print('after 33 s:', mo(pg)['state'])
    open('/tmp/spectral-test/scene', 'w').write('walk\n'); pg.wait_for_timeout(5000); print('walk:', mo(pg)['state'], mo(pg)['score'])
    open('/tmp/spectral-test/scene', 'w').write('still\n'); pg.wait_for_timeout(10000); print('still again:', mo(pg)['state'], '| events', len(mo(pg)['events']))
    pg.evaluate("() => focusEl(document.querySelector('#rb-mlearn'))"); pg.keyboard.press('Enter'); pg.wait_for_timeout(2000)
    m = mo(pg); print('relearn:', m['state'], '| spark points kept', len([x for x in m['spark'] if x is not None]), '| events kept', len(m['events']))
    pg.screenshot(path=(REPO + '/test/motion/shots/09-relearn.png')); print('errors', errs); b.close()
