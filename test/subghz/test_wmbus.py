# SPDX-License-Identifier: GPL-3.0-or-later
"""Wireless M-Bus on the Sensors screen: the band, the sample rate rtl_433 asks for, and the page's buttons.

rtl_433 already carries the decoders (its protocols 104-107), so this is a band and a rate, not a new tool. Its
own help gives the rates: Mode C&T "-f 868.95M -s 1200k", Mode S "-f 868.3M -s 1000k".

Run:  python3 test/subghz/test_wmbus.py
"""
import os
import re
import sys

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..')
ok = True


def check(n, c, i=''):
    global ok
    ok = ok and bool(c)
    print(('PASS ' if c else 'FAIL ') + n + (' | ' + str(i) if i != '' else ''))


dr = open(os.path.join(ROOT, 'bin', 'digi-radio')).read()
rh = open(os.path.join(ROOT, 'share', 'radio_hub.py')).read()
idx = open(os.path.join(ROOT, 'share', 'index.html')).read()

# the rates rtl_433's own help asks for
check('Mode C&T (868.95) gets 1200k', "abs(mhz - 868.95) < 0.02:\n            cmd[3:3] = ['-s', '1200k']" in dr)
check('Mode S (868.3) gets 1000k', "abs(mhz - 868.3) < 0.02:\n            cmd[3:3] = ['-s', '1000k']" in dr)
check('everything else above 800 MHz keeps the 1024k window', "elif mhz > 800:" in dr and "'1024k'" in dr)
check('the two meter bands are labelled as Wireless M-Bus on screen', "(Wireless M-Bus)" in dr)

# the page server accepts them
m = re.search(r"bands = \(\((.*?)\) if a\['tool'\] == 'sensors'", rh, re.S)
nums = [float(x) for x in re.findall(r'[\d.]+', m.group(1))] if m else []
check('radio_hub accepts 868.95 and 868.3 for Sensors', 868.95 in nums and 868.3 in nums, nums)
check('...and still accepts the three it had', all(b in nums for b in (433.92, 315.0, 915.0)), nums)
check('...and the Remotes bands are untouched', "else subghz.BANDS" in rh)

# the buttons
for b in ('868.95', '868.3'):
    check('the Sensors screen offers a %s MHz button' % b,
          ('"tool":"sensors","arg":%s}' % b) in idx, None)
check('the buttons say what the band is for', 'meters' in idx and 'Wireless M-Bus' in idx)
check('Mode C&T and Mode S are both named, so the right one can be picked',
      'Mode C&amp;T' in idx and 'Mode S' in idx)

# nothing else moved
check('the three original Sensors bands still have buttons',
      all(('"tool":"sensors","arg":%s}' % b) in idx for b in ('433.92', '315.0', '915.0')))

print('\nALL PASS' if ok else '\nSOME FAILED')
sys.exit(0 if ok else 1)
