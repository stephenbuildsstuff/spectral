# SPDX-License-Identifier: GPL-3.0-or-later
"""txcheck: a frame we would transmit, decoded back by rtl_433 - a receiver that knows nothing about us."""
import os
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the checkout this test is in
import glob, os, sys, tempfile
sys.path.insert(0, (REPO + '/share'))
import brands, txcheck, txlib

ok = True
def check(n, c, i=''):
    global ok; ok = ok and bool(c)
    print(('PASS ' if c else 'FAIL ') + n + (' | ' + str(i) if i != '' else ''))

if not txcheck.have_rtl433():
    sys.path.insert(0, os.path.join(REPO, 'test'))
    import needs
    needs.skip('needs rtl_433 on the PATH: this test is rtl_433 reading our frames back')

# --- the brand frames read back exactly
for which, pin in (('onoff', 0), ('pause', 0), ('p1', 42), ('zone1_vol_up', 255), ('7', 7)):
    fr = brands.build('touchtunes', which, pin=pin)
    iq = txlib.ook_iq(fr['pulses'], fr['flex'], repeats=3)
    r = txcheck.check(iq, fr['mhz'], bits=fr['bits'])
    check('rtl_433 reads %s (PIN %d) back exactly' % (which, pin), r['match'] is True,
          '%s vs %s' % (r.get('want'), (r.get('codes') or [{}])[0]))

fr = brands.build('touchtunes', 'onoff', pin=0)
iq = txlib.ook_iq(fr['pulses'], fr['flex'], repeats=3)
r = txcheck.check(iq, fr['mhz'], bits=fr['bits'])
check('...and gets the timings right', 's=566' in (r.get('flex') or '') and 'l=1698' in (r.get('flex') or ''),
      r.get('flex'))
check('...and calls it pulse position modulation', 'Pulse Position' in (r.get('modulation') or ''), r.get('modulation'))
check('...the words for the screen say it read back exactly', 'read it back exactly' in txcheck.words(r),
      txcheck.words(r)[:80])
check('...and how long the frame is', 0.05 < r['secs'] < 1.0, r['secs'])
check('...and the Remotes screen\'s own reading of it', '32 bits' in (r.get('read') or ''), r.get('read'))

# --- a plain OOK_PWM frame, the kind the Compose option makes
flex = {'m': 'OOK_PWM', 's': 320, 'l': 960, 'r': 964}
bits = '101100110100011110001010'
iq = txlib.ook_iq(txlib.bits_to_pulses(bits, flex), flex, repeats=4)
r = txcheck.check(iq, 433.92, bits=bits)
check('a composed 24-bit OOK frame reads back exactly', r['match'] is True,
      '%s vs %s' % (r.get('want'), r.get('codes')))
# rtl_433 measures the widths in whole samples, so at 1 Msps they land within a microsecond or two of what we
# asked for - 319 and 959 rather than 320 and 960. Check the measurement, not the arithmetic.
import re as _re
mt = dict((k, int(v)) for k, v in _re.findall(r'([sl])=(\d+)', r.get('flex') or ''))
check('...with its own timings, to within the sample rate\'s resolution',
      abs(mt.get('s', 0) - 320) <= 3 and abs(mt.get('l', 0) - 960) <= 3, r.get('flex'))

# --- a frame that cannot be read back says so, rather than passing quietly
dead = [(566, 566)] * 20
r = txcheck.check(txlib.ook_iq(dead, {'m': 'OOK_PPM', 's': 566, 'l': 1698, 'g': 11320}, repeats=2), 433.92,
                  bits='1' * 20)
check('a frame nothing can slice is reported as not read back', r['match'] is False, r.get('codes'))
check('...and the words say so plainly', 'did NOT read back' in txcheck.words(r), txcheck.words(r)[:90])

# --- the bits/hex helper, which is how the comparison is made
check('bits to hex pads the last nibble, as rtl_433 prints it', txcheck.bits_to_hex('01011101') == '5d')
check('...and a length that is not a multiple of four', txcheck.bits_to_hex('100011100001110010110100') == '8e1cb4')
check('...an odd length pads with zeros', txcheck.bits_to_hex('1') == '8', txcheck.bits_to_hex('1'))
check('...nothing in, nothing out', txcheck.bits_to_hex('') == '' and txcheck.bits_to_hex(None) == '')

# --- what it refuses
for name, fn in (('no samples', lambda: txcheck.check([], 433.92)),
                 ('too many samples', lambda: txcheck.iq_to_cu8(__import__('numpy').zeros(txcheck.MAX_SAMPLES + 1, 'c8')))):
    try:
        fn(); check('refuses %s' % name, False, 'it did not refuse')
    except txcheck.Refused as exc:
        check('refuses %s' % name, True, str(exc)[:46])

# --- it reads a FILE: the radio is never opened, so this works while the receiver is listening
cmd = ' '.join(txcheck.analyser_cmd('/tmp/x_433.92M_1000k.cu8'))
check('the analyzer run reads a file', ' -r ' in cmd and '-R 0' in cmd and '-A' in cmd, cmd)
check('...and names no device', '-d' not in cmd.split(), cmd)
check('the decoder run reads the same file', ' -r ' in ' '.join(txcheck.decoder_cmd('/tmp/x.cu8')))

# --- a temporary folder whose random name happens to look like one of rtl_433's format tags (3 Dec 2026)
# rtl_433 reads tags out of the whole path. `digi-txcheck-6lkqgl_i` was a real one: the lone "i" made it take
# the file for something else and read nothing, about one check in three hundred. The check now runs it from
# inside the folder. These are the names that used to fail, made on purpose.
import shutil, subprocess
HOSTILE = ('6lkqgl_i', 'abcdef_q', 'i_abcdef', 'ab_i_cde', 'abc_am_d', 'abcde_fm', 'ab_ook_c')
real_mkdtemp = tempfile.mkdtemp
base = real_mkdtemp(prefix='txcheck-hostile-')
made = []
try:
    for tail in HOSTILE:
        def fake(prefix='', suffix='', dir=None, tail=tail):
            made.append(os.path.join(base, prefix + tail + suffix))
            os.mkdir(made[-1])
            return made[-1]
        tempfile.mkdtemp = fake
        r = txcheck.check(iq, 433.92, bits=bits)
        check('a temporary folder named ...%s does not stop the frame being read' % tail,
              r['match'] is True and r.get('packages', 0) >= 1, (made[-1], r.get('codes')))
finally:
    tempfile.mkdtemp = real_mkdtemp
check('...and the check really did use those folders', [os.path.basename(m)[len('digi-txcheck-'):] for m in made] == list(HOSTILE),
      made)
check('...and removed every one of them', not any(os.path.exists(m) for m in made))
# the proof that those names ARE hostile, so the checks above cannot pass for nothing: by its whole path,
# this rtl_433 reads nothing out of the same good file
h = os.path.join(base, 'digi-txcheck-6lkqgl_i')
os.mkdir(h)
f = os.path.join(h, 'frame_433.92M_1000k.cu8')
txcheck.iq_to_cu8(iq).tofile(f)
by_path = subprocess.run(txcheck.analyser_cmd(f), capture_output=True, text=True, timeout=60)
inside = txcheck.run_inside(h, txcheck.analyser_cmd, os.path.basename(f), 60)
check('by its whole path rtl_433 reads NOTHING from a folder named that way (why this matters)',
      txcheck.RE_HEX.findall(by_path.stdout or '') == [], txcheck.RE_HEX.findall(by_path.stdout or '')[:2])
check('...and from inside the folder it reads the frame', len(txcheck.RE_HEX.findall(inside.stdout or '')) >= 1)
shutil.rmtree(base, ignore_errors=True)

# --- nothing is left behind
before = set(glob.glob(os.path.join(tempfile.gettempdir(), 'digi-txcheck-*')))
txcheck.check(iq, 433.92, bits=bits)
after = set(glob.glob(os.path.join(tempfile.gettempdir(), 'digi-txcheck-*')))
check('no temporary files are left behind', after == before, sorted(after - before))
try:
    txcheck.check([], 433.92)
except txcheck.Refused:
    pass
check('...not even when it refuses', set(glob.glob(os.path.join(tempfile.gettempdir(), 'digi-txcheck-*'))) == before)

# --- the samples really are what an RTL-SDR would produce
import numpy as np
u = txcheck.iq_to_cu8(np.array([0j, 1 + 0j, -1 + 0j, 0 + 1j], dtype='c8'))
check('zero becomes mid-scale', list(u[:2]) == [128, 128], list(u[:2]))
check('full scale fits inside a byte', max(u) <= 255 and min(u) >= 0, (int(min(u)), int(max(u))))
check('...and +1 and -1 land either side of the middle', u[2] > 128 and u[4] < 128, (int(u[2]), int(u[4])))

print('ALL PASS' if ok else 'SOME FAILED')
sys.exit(0 if ok else 1)
