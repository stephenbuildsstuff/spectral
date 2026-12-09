# SPDX-License-Identifier: GPL-3.0-or-later
"""selfcheck: it must pass when the kit is right, and FAIL when it is not."""
import os
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the checkout this test is in
import sys
sys.path.insert(0, (REPO + '/share'))
import selfcheck

ok = True
def check(n, c, i=''):
    global ok; ok = ok and bool(c)
    print(('PASS ' if c else 'FAIL ') + n + (' | ' + str(i) if i != '' else ''))

items = selfcheck.run_all()
by = {i['key']: i for i in items}
check('every check ran', len(items) == len(selfcheck.CHECKS), [i['key'] for i in items])
for k in ('morse', 'noise', 'vor', 'subghz', 'bands', 'files', 'radios'):
    check('%s passes on a kit that is right' % k, by[k]['ok'] is True, by[k]['detail'])
check('the transmit frame check passes, or says why it was skipped',
      by['txframe']['ok'] is True or (by['txframe']['ok'] is None and 'rtl_433' in by['txframe']['detail']),
      by['txframe']['detail'])
check('each one is timed', all(isinstance(i.get('secs'), float) for i in items))
check('the whole set is quick enough to run in the field', sum(i['secs'] for i in items) < 25,
      round(sum(i['secs'] for i in items), 1))
check('the summary says all passed', 'passed' in selfcheck.summary(items), selfcheck.summary(items))

# --- and now the part that matters: it must FAIL when something is actually wrong
import txlib, cwrx, digifiles, subghz

real = txlib.check_band
txlib.check_band = lambda mhz: float(mhz)                     # a guard that has stopped guarding
try:
    r = selfcheck.check_band_guard()
    check('a band guard that passes everything FAILS the check', r[0] is False, r)
finally:
    txlib.check_band = real

real_safe = digifiles.safe_path
digifiles.safe_path = lambda key, name: '/etc/passwd'          # a rail that has stopped railing
try:
    r = selfcheck.check_files()
    check('a Files rail that lets a path out FAILS the check', r[0] is False, r)
finally:
    digifiles.safe_path = real_safe

real_an = subghz.analyse_text
subghz.analyse_text = lambda text, mhz=None: []                # a classifier that reads nothing
try:
    r = selfcheck.check_subghz()
    check('a sub-GHz classifier that reads nothing FAILS the check', r[0] is False, r)
finally:
    subghz.analyse_text = real_an

real_dec = cwrx.Decoder
class Deaf(real_dec):
    def feed(self, pcm):
        return self.text                                      # a decoder that hears nothing
cwrx.Decoder = Deaf
try:
    r = selfcheck.check_morse()
    check('a Morse decoder that hears nothing FAILS the check', r[0] is False, r)
finally:
    cwrx.Decoder = real_dec

class Chatty(real_dec):
    def feed(self, pcm):
        self.text = 'SOS SOS'                                 # a decoder that invents letters
        return self.text
    def flush(self):
        return self.text
cwrx.Decoder = Chatty
try:
    r = selfcheck.check_morse_noise()
    check('a decoder that invents letters out of noise FAILS the check', r[0] is False, r)
finally:
    cwrx.Decoder = real_dec

# --- a module that has gone missing is skipped, not passed
import builtins
real_import = builtins.__import__
def no_vorrx(name, *a, **k):
    if name == 'vorrx':
        raise ImportError("No module named 'vorrx'")
    return real_import(name, *a, **k)
builtins.__import__ = no_vorrx
try:
    items2 = selfcheck.run_all(only={'vor'})
    check('a module that has gone missing is SKIPPED, not passed', items2[0]['ok'] is None, items2[0])
    check('...and the summary says so', 'skipped' in selfcheck.summary(items2), selfcheck.summary(items2))
finally:
    builtins.__import__ = real_import

# --- a check that raises is reported, not swallowed
def boom():
    raise ValueError('something broke')
selfcheck.CHECKS.append(('boom', 'A check that throws', boom))
try:
    it = [i for i in selfcheck.run_all(only={'boom'})][0]
    check('a check that throws is a failure with the reason', it['ok'] is False and 'something broke' in it['detail'],
          it['detail'])
finally:
    selfcheck.CHECKS.pop()

check('the summary names what failed',
      'FAILED' in selfcheck.summary([{'label': 'X', 'ok': False}, {'label': 'Y', 'ok': True}]),
      selfcheck.summary([{'label': 'X', 'ok': False}, {'label': 'Y', 'ok': True}]))

print('ALL PASS' if ok else 'SOME FAILED')
sys.exit(0 if ok else 1)
