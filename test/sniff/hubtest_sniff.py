# SPDX-License-Identifier: GPL-3.0-or-later
"""The hub's sniffer actions with the page's own token: what is refused, and that nothing runs after a refusal."""
import json, re, sys, time, urllib.request, urllib.error
B = 'http://127.0.0.1:8090'
def get(p):
    return urllib.request.urlopen(urllib.request.Request(B + p, headers={'Host': '127.0.0.1:8090'}), timeout=8)
tok = re.search(r'name="digi-token" content="([0-9a-f]+)"', get('/').read().decode()).group(1)
def do(obj, token=tok):
    req = urllib.request.Request(B + '/api/do', data=json.dumps(obj).encode(), method='POST',
                                 headers={'Host': '127.0.0.1:8090', 'Content-Type': 'application/json', 'X-Digi-Token': token})
    try:
        return json.load(urllib.request.urlopen(req, timeout=8))
    except urllib.error.HTTPError as e:
        return {'http': e.code}
def sn():
    return json.load(get('/api/state'))['sniff']
for a in [{'a': 'sniff_cmd', 'c': {'cmd': 'channel', 'ch': 6}},               # nothing runs yet
          {'a': 'sniff', 'mode': 'bogus'}, {'a': 'sniff', 'mode': 'net', 'iface': 'eth9'}, {'a': 'sniff', 'mode': 'net', 'iface': 'kit0; reboot'},
          {'a': 'sniff_cmd', 'c': {'cmd': 'channel', 'ch': 15}}, {'a': 'sniff_cmd', 'c': {'cmd': 'channel', 'ch': 6.5}},
          {'a': 'sniff_cmd', 'c': {'cmd': 'channel', 'ch': '6'}}, {'a': 'sniff_cmd', 'c': {'cmd': 'band', 'band': 'x'}},
          {'a': 'sniff_cmd', 'c': {'cmd': 'save', 'on': 'yes'}}, {'a': 'sniff_cmd', 'c': {'cmd': 'shell', 'x': 1}},
          {'a': 'kismet', 'on': 'yes'}, {'a': 'kismet_page'}]:
    print(json.dumps(a), '->', do(a))
print('with a wrong token:', do({'a': 'sniff', 'mode': 'wifi'}, token='0' * 32))
time.sleep(1.5)
s = sn(); print('after the refusals: running', s['running'], 'kismet', s['kismet'], 'starting', s['starting'])
