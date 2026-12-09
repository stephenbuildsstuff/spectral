# SPDX-License-Identifier: GPL-3.0-or-later
"""The Police screen's talkgroup tally: clear, encrypted or mixed, from the calls OP25 reports.

OP25 is stood in for by a few lines of HTTP server that answer its "update" command the way OP25's own web
interface does. What is tested is the hub's P25 class: that each call is counted once under its talkgroup,
that a call OP25 marks encrypted a moment after granting it is not also counted as a clear one, that a
talkgroup with both kinds comes out with both counts, and that no radio unit ID is kept - OP25 sends one
(srcaddr) with every update, and none of it may come out the other side.
"""
import os
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the checkout this test is in
import http.server
import json
import os
import sys
import threading

sys.path.insert(0, os.environ.get('DIGI_SHARE', (REPO + '/share')))
import radio_hub as H                                                     # noqa: E402

ok, n = True, 0
SRC = 7654321


def check(name, cond, info=''):
    global ok, n
    n += 1
    ok = ok and bool(cond)
    print(('ok   ' if cond else 'FAIL ') + name + (' | ' + str(info) if info != '' else ''))


NOW = {'chan': {}}


class Fake(http.server.BaseHTTPRequestHandler):
    def do_POST(self):
        self.rfile.read(int(self.headers.get('Content-Length') or 0))
        body = json.dumps([{'json_type': 'channel_update', 'channels': ['0'], '0': NOW['chan']}]).encode()
        self.send_response(200)
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


srv = http.server.HTTPServer(('127.0.0.1', 0), Fake)
threading.Thread(target=srv.serve_forever, daemon=True).start()
p25 = H.P25(srv.server_address[1], '')
T = [1000.0]
H.time.time = lambda: T[0]                         # the class's own clock, so a second can pass in no time


def step(tgid=None, enc=False, tag='', secs=1.0, **more):
    T[0] += secs
    NOW['chan'] = dict({'msgqid': 0, 'tgid': tgid, 'tag': tag, 'encrypted': 1 if enc else 0, 'srcaddr': SRC, 'srctag': 'unit %d' % SRC,
                        'freq': 851012500, 'system': 'TEST'}, **more)
    p25.last = 0.0
    p25.poll()
    return p25.snapshot()


def groups(s):
    return {g['tgid']: (g['clear'], g['enc']) for g in s['groups']}


s = step()
check('with no call there is no tally', s['groups'] == [] and s['calls'] == [], s)
s = step(101, tag='Fire Dispatch')
s = step(101, tag='Fire Dispatch')
s = step(101, tag='Fire Dispatch')
check('a clear call is counted once however long it lasts', groups(s) == {101: (1, 0)} and len(s['calls']) == 1, s['groups'])
check('...under its name', s['groups'][0]['tag'] == 'Fire Dispatch', s['groups'][0])
s = step()
s = step(202, enc=True, tag='Narcotics')
check('an encrypted call is counted as encrypted', groups(s) == {101: (1, 0), 202: (0, 1)}, s['groups'])
check('the newest talkgroup is listed first', [g['tgid'] for g in s['groups']] == [202, 101], [g['tgid'] for g in s['groups']])
s = step()
s = step(101, tag='Fire Dispatch')
s = step()
s = step(101, enc=True, tag='Fire Dispatch')
check('a talkgroup with both kinds has both counts: mixed', groups(s)[101] == (2, 1), s['groups'])
s = step()
# OP25 learns a call is encrypted a moment AFTER it reports the talkgroup: first clear, then encrypted, same call
s = step(303, enc=False, tag='Tac 3')
check('(a call first reported without the encrypted flag...)', groups(s)[303] == (1, 0), s['groups'])
s = step(303, enc=True, tag='Tac 3')
check('...and then with it is ONE encrypted call, not a clear one and an encrypted one', groups(s)[303] == (0, 1)
      and sum(1 for c in s['calls'] if c['tgid'] == 303) == 1 and s['calls'][0]['enc'] is True, (s['groups'], s['calls'][0]))
s = step(303, enc=True, tag='Tac 3')
check('...and stays one', groups(s)[303] == (0, 1), s['groups'])
s = step()
text = json.dumps(s) + repr(p25.calls) + repr(p25.groups) + repr(p25.cur)
check('the radio unit ID OP25 sends with every update is nowhere in what is kept or sent on',
      str(SRC) not in text and 'srcaddr' not in text and 'srctag' not in text, text[:120])
for i in range(H.MAX_GROUPS + 30):
    step(5000 + i, secs=0.5)
    step(secs=0.5)
s = p25.snapshot()
check('the tally is bounded, and it is the oldest talkgroups that go', len(s['groups']) == H.MAX_GROUPS
      and 101 not in groups(s) and 5000 + H.MAX_GROUPS + 29 in groups(s), len(s['groups']))
check('the calls list is bounded too', len(s['calls']) == H.MAX_CALLS, len(s['calls']))
p25.reset()
s = p25.snapshot()
check('a new site starts with an empty tally', s['groups'] == [] and s['calls'] == [], s)
srv.shutdown()

print('\n%d checks, %s' % (n, 'ALL PASS' if ok else 'SOMETHING FAILED'))
sys.exit(0 if ok else 1)
