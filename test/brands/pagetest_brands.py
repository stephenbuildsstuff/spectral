# SPDX-License-Identifier: GPL-3.0-or-later
"""The named-remote path on the Remotes screen: the menu, the source shown with it, and what the kit refuses."""
import os
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the checkout this test is in
import json, sys, urllib.request
from playwright.sync_api import sync_playwright
ok = True
def check(n, c, i=''):
    global ok; ok = ok and bool(c)
    print(('PASS ' if c else 'FAIL ') + n + (' | ' + str(i) if i != '' else ''))

H = {'Host': '127.0.0.1:8090'}
def get(p):
    return json.loads(urllib.request.urlopen(urllib.request.Request('http://127.0.0.1:8090' + p, headers=H),
                                             timeout=15).read(400000).decode('utf-8', 'replace'))

with sync_playwright() as pw:
    br = pw.chromium.launch()
    pg = br.new_page(viewport={'width': 854, 'height': 480})
    errs = []; pg.on('pageerror', lambda e: errs.append(str(e)))
    pg.goto('http://127.0.0.1:8090/'); pg.wait_for_timeout(1800)

    r = get('/api/brands')
    check('the kit lists what it can build frames for', r.get('ok') is True and r['brands'], r.get('err'))
    b = r['brands'][0]
    check('...TouchTunes, on 433.92 MHz', b['key'] == 'touchtunes' and b['mhz'] == 433.92, (b['key'], b['mhz']))
    check('...with every button', len(b['options']) == 31, len(b['options']))
    check('...the source named', 'Paklock' in b['source'] and 'not a TouchTunes document' in b['source'])
    check('...and what the check was', 'ffff00' in b['verified'], b['verified'][:50])

    pg.evaluate("() => show('remotes')"); pg.wait_for_timeout(600)
    pg.evaluate('() => { const e = document.querySelector("[data-rm=\'tx\']"); focusEl(e); activate(e); }')
    pg.wait_for_timeout(500)
    m = pg.inner_text('#mch')
    check('the Transmit menu offers a named remote', 'A named remote' in m, m.replace('\n', ' | ')[:140])
    pg.evaluate("""() => { const b = [...document.querySelectorAll('#mch button')].find(x => x.textContent.indexOf('named remote') >= 0); b.click(); }""")
    pg.wait_for_timeout(900)
    m = pg.inner_text('#mch') + ' | ' + pg.inner_text('#md2')
    check('...and lists TouchTunes with its frequency', 'TouchTunes jukebox' in m and '433.92' in m,
          m.replace('\n', ' | ')[:120])
    pg.evaluate("""() => { const b = [...document.querySelectorAll('#mch button')].find(x => x.textContent.indexOf('TouchTunes') >= 0); b.click(); }""")
    pg.wait_for_timeout(600)
    d = pg.inner_text('#md2')
    check('the device box shows the source', 'Source:' in d and 'Paklock' in d, d.replace('\n', ' / ')[:120])
    check('...and says plainly it is community work, not a vendor document', 'not a TouchTunes document' in d)
    check('...and what the encoder was checked against', 'Checked:' in d and 'ffff00' in d, d[-80:])
    opts = pg.inner_text('#mch')
    check('the buttons are listed in words', 'On / off' in opts and 'Zone 1 volume up' in opts and 'Pause' in opts,
          opts.replace('\n', ' | ')[:160])
    check('...with the PIN first, at 000', opts.strip().startswith('PIN: 000'), opts.strip()[:30])

    # sending: it must refuse for want of a radio, and say so - not fail silently
    res = pg.evaluate("async () => await act({a: 'tx_send', kind: 'brand', brand: 'touchtunes', which: 'onoff', pin: 0})")
    check('sending refuses for want of a transmit radio',
          res.get('ok') is False and 'radio' in (res.get('msg') or ''), res.get('msg'))
    res = pg.evaluate("async () => await act({a: 'tx_send', kind: 'brand', brand: 'touchtunes', which: 'nope', pin: 0})")
    check('an unknown button is refused', res.get('ok') is False and 'button' in (res.get('msg') or ''), res.get('msg'))
    res = pg.evaluate("async () => await act({a: 'tx_send', kind: 'brand', brand: 'acme', which: 'onoff'})")
    check('an unknown device is refused', res.get('ok') is False, res.get('msg'))
    res = pg.evaluate("async () => await act({a: 'tx_send', kind: 'brand', brand: 'touchtunes', which: 'onoff', pin: 900})")
    check('a PIN out of range is refused', res.get('ok') is False and 'PIN' in (res.get('msg') or ''), res.get('msg'))

    # The audit log is a record of what went ON THE AIR, not of what was asked for: a send refused for want of a
    # radio adds nothing to it. Worth asserting, so the log cannot quietly start meaning something else.
    log = get('/api/state').get('tx', {}).get('log') or []
    check('a refused send leaves the transmit log alone', not any('TouchTunes' in str(e) for e in log), log[:2])
    # ...but a dry run - the path the tests and the preview use - does record the intent
    sys.path.insert(0, (REPO + '/share'))
    import brands as B, txlib as T
    fr = B.build('touchtunes', 'zone1_vol_up', pin=0)
    T.send(T.ook_iq(fr['pulses'], fr['flex'], repeats=2), fr['mhz'], kind='brand', detail=fr['detail'],
           repeats=2, dry_run=True)
    check('...and a dry run records the intent, with the device named',
          any('TouchTunes' in str(e) for e in (T.audit_tail(6) or [])), (T.audit_tail(2) or [])[-1:])
    check('no page errors', not errs, errs[:2])
    br.close()
print('ALL PASS' if ok else 'SOME FAILED')
sys.exit(0 if ok else 1)
