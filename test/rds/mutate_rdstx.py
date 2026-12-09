# SPDX-License-Identifier: GPL-3.0-or-later
"""Break rdstx.py (and the band_ok hook in txlib.py) on purpose, one way at a time; test_rdstx.py must notice each.

Same rule as the other mutation lists: the tests must pass with NO fault applied first, or "caught" means nothing.
"""
import os
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the checkout this test is in
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SHARE = (REPO + '/share')
TEST = os.path.join(HERE, 'test_rdstx.py')
FAULTS = [
    ('rdstx.py', 'the FM band guard lets any frequency through',
     "    if not CARRIER_LO - 1e-9 <= mhz <= CARRIER_HI + 1e-9:\n", "    if False:\n"),
    ('rdstx.py', 'the band opens wider than 88-108 (toward aviation)',
     "CARRIER_LO, CARRIER_HI = 88.1, 107.9", "CARRIER_LO, CARRIER_HI = 88.1, 130.0"),
    ('rdstx.py', 'a carrier on the band edge itself (half the signal outside it)',
     "CARRIER_LO, CARRIER_HI = 88.1, 107.9", "CARRIER_LO, CARRIER_HI = 88.0, 108.0"),
    ('rdstx.py', 'no RDS is injected (a silent pilot only)',
     "RDS_DEV = 2000.0", "RDS_DEV = 0.0"),
    ('rdstx.py', 'the deviation limit is not enforced',
     "    if peak > MAX_DEV:\n", "    if False:\n"),
    ('rdstx.py', 'the gain ceiling is lifted to txlib-s',
     "MAX_GAIN_DB = 10 ", "MAX_GAIN_DB = 40 "),
    ('rdstx.py', 'the PI code is not range-checked',
     "    if not 0 <= pi <= 0xFFFF:\n", "    if False:\n"),
    ('rdstx.py', 'the programme type is not range-checked',
     "    if pty is None or not 0 <= int(pty) <= 31:\n", "    if pty is None or not 0 <= int(pty) <= 9999:\n"),
    ('rdstx.py', 'a station with no name is allowed',
     "    if not ps.strip():\n", "    if False:\n"),
    ('rdstx.py', 'send does not pass its own band gate (so the FM band would need the shared guard)',
     "                      band_ok=check_fm_band)", "                      band_ok=None)"),
    ('rdstx.py', 'the 15.239 power note loses its honest caveat',
     'so this cannot be ', 'so this can be '),
    ('txlib.py', 'send ignores the caller-s band gate and always uses check_band',
     "    mhz = (band_ok or check_band)(mhz)", "    mhz = check_band(mhz)"),
]

r = subprocess.run([sys.executable, TEST], capture_output=True, text=True, timeout=600)
if r.returncode != 0:
    print('the tests do not pass BEFORE any fault is applied, so nothing below would mean anything:')
    print('\n'.join((r.stdout + r.stderr).strip().splitlines()[-8:]))
    sys.exit(2)
print('with no fault applied, the tests pass')
survived, broken = [], []
for target, name, old, new in FAULTS:
    src = open(os.path.join(SHARE, target), encoding='utf-8').read()
    if src.count(old) != 1:
        broken.append((name, src.count(old)))
        continue
    d = tempfile.mkdtemp(prefix='mut-rds-')
    try:
        for f in os.listdir(SHARE):
            if f.endswith('.py') and f != target:
                os.symlink(os.path.join(SHARE, f), os.path.join(d, f))
        open(os.path.join(d, target), 'w', encoding='utf-8').write(src.replace(old, new))
        try:
            rr = subprocess.run([sys.executable, TEST], capture_output=True, text=True,
                                env=dict(os.environ, DIGI_SHARE=d), timeout=600)
            code = rr.returncode
            fails = [ln for ln in rr.stdout.splitlines() if ln.startswith('FAIL')]
            why = '' if fails else '  (it crashed: ' + (rr.stderr.strip().splitlines() or ['?'])[-1][:60] + ')'
        except subprocess.TimeoutExpired:
            code, fails, why = 1, [], '  (it never finished)'
        if code == 0:
            survived.append(name)
            print('SURVIVED  ' + name)
        else:
            print('caught    %-68s %2d check%s%s' % (name, len(fails), '' if len(fails) == 1 else 's', why))
    finally:
        shutil.rmtree(d, ignore_errors=True)
for name, cnt in broken:
    print('NOT APPLIED  %s (its text is in the file %d times, not once)' % (name, cnt))
print('\n%d faults, %d caught, %d survived, %d not applied' % (len(FAULTS), len(FAULTS) - len(survived) - len(broken), len(survived), len(broken)))
sys.exit(1 if survived or broken else 0)
