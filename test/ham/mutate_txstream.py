# SPDX-License-Identifier: GPL-3.0-or-later
"""Break txstream.py on purpose, one way at a time; test_txstream.py must notice each. The safety of a live,
open-ended transmission is the dead-man, the time-out and the key, so those are the faults that matter most.

Same rule as the other lists: the tests must pass with NO fault applied first."""
import os
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the checkout this test is in
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SHARE = (REPO + '/share')
TEST = os.path.join(HERE, 'test_txstream.py')
# The dead-man and the time-out are each checked in TWO places since 9 Dec 2026: by the worker between blocks, and by
# a watchdog on its own clock (the worker waits on the microphone, and a stalled capture never returns). One place
# failing is covered by the other, on purpose, so the fault that matters is both failing: those two entries replace
# two texts each. The watchdog alone is tested with a stalled microphone in test/review/test_hamkey.py.
FAULTS = [
    ('txstream.py', 'the dead-man never trips (a closed page keeps transmitting)',
     [("                if now - last > DEADMAN:\n", "                if False:\n"),
      ("'lost the page' if now - self.last_beat > DEADMAN else", "'lost the page' if False else")], None),
    ('txstream.py', 'the time-out never trips (the carrier can be held forever)',
     [("                if now - t0 > cap:\n", "                if False:\n"),
      ("'time-out' if now - self.t0 > self.max_ptt else ''", "'time-out' if False else ''")], None),
    ('txstream.py', 'the time-out ceiling is lifted',
     "    return min(MAX_PTT_CEIL, secs)", "    return secs"),
    ('txstream.py', 'key-up does not actually stop the stream',
     "            self.why = why\n            self.on = False\n", "            self.why = why\n"),
    ('txstream.py', 'the one-transmission-at-a-time flag is never taken',
     "            if not txlib.claim():", "            if False:"),
    ('txstream.py', 'the flag is never given back',
     "            finally:\n                txlib.release()\n", "            finally:\n                pass\n"),
    ('txstream.py', 'the over is not written to the audit log',
     "                txlib.log('ham:' + (self.mode or '?'), self.mhz, 'PTT (%s)' % (self.why or 'key up'), secs)\n", "                pass\n"),
    ('txstream.py', 'the TX band floor is removed (HF would be allowed)',
     "    if mhz < LIME_TX_FLOOR:\n", "    if False:\n"),
    ('txstream.py', 'any band is allowed, not just ham',
     "    if not (name or '').startswith('amateur'):\n", "    if False:\n"),
    ('txstream.py', 'FM has no deviation limit (the audio is not normalised)',
     "        if peak > 1:\n            a = a / peak\n        up = _resample", "        if False:\n            a = a / peak\n        up = _resample"),
    ('txstream.py', 'CW does not ramp its edges (key clicks)',
     "        self.step = 1.0 / max(1, int(ramp * rate))", "        self.step = 1.0"),
    ('txstream.py', 'SSB sends both sidebands (the quadrature is dropped)',
     "        analytic = i[:m] + (1j if self.usb else -1j) * q[:m]", "        analytic = i[:m] + 0j * q[:m]"),
    ('txstream.py', 'the CTCSS tone is never added (no repeater access tone)',
     "            up = up + CTCSS_FRAC * np.sin(2 * np.pi * self.tone * tt)",
     "            up = up + 0.0 * np.sin(2 * np.pi * self.tone * tt)"),
]

r = subprocess.run([sys.executable, TEST], capture_output=True, text=True, timeout=400)
if r.returncode != 0:
    print('the tests do not pass BEFORE any fault is applied, so nothing below would mean anything:')
    print('\n'.join((r.stdout + r.stderr).strip().splitlines()[-8:]))
    sys.exit(2)
print('with no fault applied, the tests pass')
survived, broken = [], []
for target, name, old, new in FAULTS:
    src = open(os.path.join(SHARE, target), encoding='utf-8').read()
    pairs = old if isinstance(old, list) else [(old, new)]          # a fault may need more than one text replaced
    bad = [src.count(o) for o, _ in pairs if src.count(o) != 1]
    if bad:
        broken.append((name, bad[0]))
        continue
    mutated = src
    for o, n_ in pairs:
        mutated = mutated.replace(o, n_)
    d = tempfile.mkdtemp(prefix='mut-ham-')
    try:
        for f in os.listdir(SHARE):
            if f.endswith('.py') and f != target:
                os.symlink(os.path.join(SHARE, f), os.path.join(d, f))
        open(os.path.join(d, target), 'w', encoding='utf-8').write(mutated)
        try:
            rr = subprocess.run([sys.executable, TEST], capture_output=True, text=True,
                                env=dict(os.environ, DIGI_SHARE=d), timeout=400)
            code = rr.returncode
            fails = [ln for ln in rr.stdout.splitlines() if ln.startswith('FAIL')]
            why = '' if fails else '  (it crashed: ' + (rr.stderr.strip().splitlines() or ['?'])[-1][:60] + ')'
        except subprocess.TimeoutExpired:
            code, fails, why = 1, [], '  (it never finished)'
        if code == 0:
            survived.append(name)
            print('SURVIVED  ' + name)
        else:
            print('caught    %-64s %2d check%s%s' % (name, len(fails), '' if len(fails) == 1 else 's', why))
    finally:
        shutil.rmtree(d, ignore_errors=True)
for name, cnt in broken:
    print('NOT APPLIED  %s (its text is in the file %d times, not once)' % (name, cnt))
print('\n%d faults, %d caught, %d survived, %d not applied' % (len(FAULTS), len(FAULTS) - len(survived) - len(broken), len(survived), len(broken)))
sys.exit(1 if survived or broken else 0)
