# SPDX-License-Identifier: GPL-3.0-or-later
"""Kismet's page action through the hub, and the stop that gives the Wi-Fi back."""
import os
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the checkout this test is in
import json, os, time
exec(open((REPO + '/test/sniff/hubtest_sniff.py')).read().split('for a in [')[0])
print('start:', do({'a': 'kismet', 'on': True}))
for _ in range(30):
    time.sleep(0.5)
    if sn()['kismet']:
        break
print('kismet', sn()['kismet'], '| wlan0mon', os.path.exists('/sys/class/net/wlan0mon'))
print('second start while it runs:', do({'a': 'sniff', 'mode': 'wifi'}))
print('page:', do({'a': 'kismet_page'})); time.sleep(0.5)
print('chromium stub saw:', open('/tmp/chromium-stub.log').read().strip().splitlines()[-1][:160] if os.path.exists('/tmp/chromium-stub.log') else None)
print('stop:', do({'a': 'sniff_stop', 'back': True}))
for _ in range(30):
    time.sleep(0.5)
    if not sn()['kismet'] and not os.path.exists('/sys/class/net/wlan0mon'):
        break
print('after: kismet', sn()['kismet'], '| wlan0mon', os.path.exists('/sys/class/net/wlan0mon'))
