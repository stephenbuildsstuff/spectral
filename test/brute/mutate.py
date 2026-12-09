# SPDX-License-Identifier: GPL-3.0-or-later
"""Break ookbrute.py (and the stop in txlib.py) on purpose, one way at a time; the tests must notice each.

For this tool the refusals ARE the design, so a test that lets a missing refusal through is the fault that
matters. Same shape as test/dmr/mutate.py, and with the same rule learned there: the tests have to pass with
NO fault applied first, or "caught" means nothing.
"""
import os
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the checkout this test is in
import sys
sys.path.insert(0, os.path.join(REPO, 'test'))
import needs  # noqa: E402
needs.tool('rtl_433', 'the tests it breaks read frames back with rtl_433')
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SHARE = (REPO + '/share')
TEST = os.path.join(HERE, 'test_ookbrute.py')
FAULTS = [
    ('ookbrute.py', 'the cap is lifted: a 24-bit field may be swept', "MAX_BITS = 12 ", "MAX_BITS = 24 "),
    ('ookbrute.py', 'a run does not have to quote the plan that was shown',
     "        if p is None or not plan_id or plan_id != self.id:\n", "        if p is None:\n"),
    ('ookbrute.py', 'a plan never goes stale',
     "        if self.clock() - self.shown > PLAN_LIFE:\n            self.id = ''\n", "        if False:\n            self.id = ''\n"),
    ('ookbrute.py', 'a stale plan is refused once and then accepted',
     "        if self.clock() - self.shown > PLAN_LIFE:\n            self.id = ''\n            raise", "        if self.clock() - self.shown > PLAN_LIFE:\n            self.shown = self.clock()\n            raise"),
    ('ookbrute.py', 'the whole sweep is one run',
     "        if acc + us[at] > RUN_SECS * 1e6:\n", "        if False:\n"),
    ('ookbrute.py', 'a run may be any length',
     [("        if acc + us[at] > RUN_SECS * 1e6:\n", "        if False:\n"), ("    if secs > RUN_SECS + 0.5:\n", "    if False:\n"),
      ("    if max(us) > RUN_SECS * 1e6:\n", "    if False:\n")]),
    ('ookbrute.py', 'a rolling capture is swept like any other',
     "    if (cap.get('proved') or cap.get('repeats')) == 'rolling':\n", "    if False:\n"),
    ('ookbrute.py', 'stop leaves the plan good',
     "        was = self._stop()\n        self.id = ''\n", "        was = self._stop()\n"),
    ('ookbrute.py', 'stop does not reach the radio',
     "        was = self._stop()\n", "        was = False\n"),
    ('ookbrute.py', 'a run cut short counts as done',
     "        if r.get('sent') and not r.get('stopped'):\n", "        if r.get('sent'):\n"),
    ('ookbrute.py', 'a run cut short leaves the plan good',
     "        if r.get('stopped'):\n            self.id = ''", "        if False:\n            self.id = ''"),
    ('ookbrute.py', 'a preview moves the place on',
     "        if r.get('sent') and not r.get('stopped'):\n", "        if not r.get('stopped'):\n"),
    ('ookbrute.py', 'the frequency is not checked at the sums',
     "    mhz = txlib.check_band(mhz)\n", "    mhz = float(mhz)\n"),
    ('ookbrute.py', 'each value is sent once whatever the plan says',
     "repeats=p['per_code'], rate=p['rate']) for v in range(run[0], run[1])]", "repeats=1, rate=p['rate']) for v in range(run[0], run[1])]"),
    ('ookbrute.py', 'a run starts one value late',
     "repeats=p['per_code'], rate=p['rate']) for v in range(run[0], run[1])]", "repeats=p['per_code'], rate=p['rate']) for v in range(run[0] + 1, run[1] + 1)]"),
    ('ookbrute.py', 'the rest of the frame is not held still',
     "    return base[:lo] + format(v, '0%db' % w) + base[hi:]\n",
     "    return '0' * lo + format(v, '0%db' % w) + base[hi:]\n"),
    ('ookbrute.py', 'a PT2262 pin goes out as one raw bit, not its two-bit tri-state pair',
     "        return base[:2 * lo] + families.pin_bits(format(v, '0%db' % w)) + base[2 * hi:]\n",
     "        return base[:2 * lo] + format(v, '0%db' % w) + base[2 * hi:]\n"),
    ('ookbrute.py', 'an unverified-shape family (HT12E, CAME) is swept anyway',     # the check in span(), which refuses
     "    if not s.get('verified'):\n        raise Refused(", "    if False:\n        raise Refused("),
    ('families.py', 'an x1527 frame goes out WITHOUT the inversion (so a decoder reads the wrong ID)',
     "                'invert': True}, where\n", "                'invert': False}, where\n"),
    ('ookbrute.py', 'a refused plan leaves the one before it runnable',
     "        self.id = ''                                # whatever was shown before is no longer what is on the screen\n", ""),
    ('ookbrute.py', 'showing a plan sends its first run',
     "        self.id, self.shown, self.at, self.done = secrets.token_hex(8), self.clock(), self.p['start'], []\n        return self.state()",
     "        self.id, self.shown, self.at, self.done = secrets.token_hex(8), self.clock(), self.p['start'], []\n        self.go(self.id)\n        return self.state()"),
    ('ookbrute.py', 'the log does not say which values went out',
     "        detail = ('sweep %s %s%s values %d to %d of %d, %d frames each'\n                  % (p['name'], 'code' if p['field'] == 'code' else p['field'], ' pins' if p['kind'] == 'pins' else '',\n                     self.at, nxt - 1, p['codes'], p['per_code']))",
     "        detail = 'sweep %s' % p['name']"),
    ('ookbrute.py', 'frames per code has no upper limit',
     "    if not 1 <= per_code <= PER_CODE_MAX:\n", "    if not 1 <= per_code:\n"),
    ('ookbrute.py', 'a family with named parts can be swept whole',
     "        if s['fields'] or pins:\n            raise Refused('say which part", "        if False:\n            raise Refused('say which part"),
    ('ookbrute.py', 'the gain asked for is not passed on',
     "        r = self._send(samples, p['mhz'], rate=p['rate'], gain=gain, kind='brute',", "        r = self._send(samples, p['mhz'], rate=p['rate'], gain=None, kind='brute',"),
    ('ookbrute.py', 'the plan-s place does not move on after a run',
     "            self.at = nxt                           # a preview", "            pass                                    # a preview"),
    ('txlib.py', 'the engine ignores stop',
     "                if _stop[0]:                 # stop(): end here, with the stream closed properly below\n                    stopped = True\n                    break\n", ""),
    ('txlib.py', 'a stopped run is not written down',
     "        if i:                                # whatever did go out is written down, however the run ended\n", "        if i and not stopped:\n"),
    ('txlib.py', 'a stopped run is written down as if it had finished',
     "log(kind + (':stopped' if stopped else '' if i >= len(samples) else ':cut-short'), mhz, detail,", "log(kind, mhz, detail,"),
    ('txlib.py', 'a stopped run is logged at its planned length, not what went out',
     "                i / float(rate), repeats)\n    return {'sent': True, 'dry_run': False, 'stopped': stopped,", "                secs, repeats)\n    return {'sent': True, 'dry_run': False, 'stopped': stopped,"),
    ('txlib.py', 'a stop asked for earlier ends the NEXT transmission',
     "    _stop[0], stopped, i = False, False, 0\n", "    stopped, i = False, 0\n"),
]

r = subprocess.run([sys.executable, TEST], capture_output=True, text=True, timeout=600)
if r.returncode != 0:
    print('the tests do not pass BEFORE any fault is applied, so nothing below would mean anything:')
    print('\n'.join((r.stdout + r.stderr).strip().splitlines()[-6:]))
    sys.exit(2)
print('with no fault applied, the tests pass')
survived, broken = [], []
for target, name, old, *rest in FAULTS:
    src = open(os.path.join(SHARE, target), encoding='utf-8').read()
    edits = old if isinstance(old, list) else [(old, rest[0])]
    bad = None
    for o, nw in edits:
        if src.count(o) != 1:
            bad = src.count(o)
            break
        src = src.replace(o, nw)
    if bad is not None:
        broken.append((name, bad))
        continue
    d = tempfile.mkdtemp(prefix='mut-')
    try:
        for f in os.listdir(SHARE):
            if f.endswith('.py') and f != target:
                os.symlink(os.path.join(SHARE, f), os.path.join(d, f))
        open(os.path.join(d, target), 'w', encoding='utf-8').write(src)
        try:
            r = subprocess.run([sys.executable, TEST], capture_output=True, text=True, env=dict(os.environ, DIGI_SHARE=d), timeout=600)
            code, fails = r.returncode, [ln for ln in r.stdout.splitlines() if ln.startswith('FAIL')]
            why = '' if fails else '  (it crashed: ' + (r.stderr.strip().splitlines() or ['?'])[-1][:60] + ')'
        except subprocess.TimeoutExpired:
            code, fails, why = 1, [], '  (it never finished)'
        if code == 0:
            survived.append(name)
            print('SURVIVED  ' + name)
        else:
            print('caught    %-72s %2d check%s%s' % (name, len(fails), '' if len(fails) == 1 else 's', why))
    finally:
        shutil.rmtree(d, ignore_errors=True)
for name, cnt in broken:
    print('NOT APPLIED  %s (its text is in the file %d times, not once)' % (name, cnt))
print('\n%d faults, %d caught, %d survived, %d not applied' % (len(FAULTS), len(FAULTS) - len(survived) - len(broken), len(survived), len(broken)))
sys.exit(1 if survived or broken else 0)
