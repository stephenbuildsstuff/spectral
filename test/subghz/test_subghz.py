# SPDX-License-Identifier: GPL-3.0-or-later
"""subghz: parsing rtl_433's pulse analyzer, naming the encoder family, and the one finding that matters -
does the code repeat. Synthetic analyzer output only; no radio and no client data.

Run:  python3 test/subghz/test_subghz.py
"""
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'share'))
import subghz as S                                                            # noqa: E402

ok = True


def check(name, cond, info=''):
    global ok
    ok = ok and bool(cond)
    print(('PASS ' if cond else 'FAIL ') + name + (' | ' + str(info) if info != '' else ''))


# --- REAL rtl_433 25.12 analyzer output, captured on the kit (job: loopback, 25 Nov). The earlier fixtures in
# --- this file were written from memory and had the wrong shape: rtl_433 reports the sliced frame as a
# --- "codes : {24}8e1cb4" line, not a bitbuffer row, and the distribution sections are named differently.
EV1527 = """Detected OOK package\t@0.040643s
Analyzing pulses...
Total count:   24,  width: 30.40 ms\t\t(30402 S)
Pulse width distribution:
 [ 0] count:   11,  width:  319 us [319;322]\t( 319 S)
 [ 1] count:   13,  width:  959 us [959;960]\t( 959 S)
Gap width distribution:
 [ 0] count:   11,  width:  961 us [961;961]\t( 961 S)
 [ 1] count:   12,  width:  320 us [320;321]\t( 320 S)
Pulse+gap period distribution:
 [ 0] count:   23,  width: 1280 us [1279;1283]\t(1280 S)
Gap+pulse period distribution:
 [ 0] count:    6,  width: 1920 us [1920;1920]\t(1920 S)
 [ 1] count:   12,  width: 1280 us [1280;1280]\t(1280 S)
Timing distribution:
 [ 0] count:   23,  width:  320 us [319;322]\t( 320 S)
 [ 1] count:   24,  width:  960 us [959;961]\t( 960 S)
Level estimates [high, low]:  12959,    857
RSSI: -1.0 dB SNR: 11.8 dB Noise: -12.8 dB
Frequency offsets [F1, F2]:   12255,      0\t(+187.0 kHz, +0.0 kHz)
Guessing modulation: Pulse Width Modulation with fixed period
view at https://triq.org/pdv/#AAB10303BF01402711818181909090818181819090908181908190908190818255
Attempting demodulation... short_width: 319, long_width: 959, reset_limit: 962, sync_width: 0
Use a flex decoder with -X 'n=name,m=OOK_PWM,s=319,l=959,r=962,g=0,t=256,y=0'
[pulse_slicer_pwm] Analyzer Device
codes     : {24}8e1cb4
"""

# --- a 66-bit frame at KeeLoq-like timing, same real format
KEELOQ = """Detected OOK package\t@0.112004s
Analyzing pulses...
Total count:  134,  width: 92.00 ms\t\t(92000 S)
Pulse width distribution:
 [ 0] count:   70,  width:  380 us [372;388]\t( 380 S)
 [ 1] count:   64,  width:  760 us [752;768]\t( 760 S)
Gap width distribution:
 [ 0] count:   64,  width:  380 us [372;388]\t( 380 S)
 [ 1] count:   69,  width:  760 us [752;768]\t( 760 S)
Level estimates [high, low]:  14200,     60
RSSI: -1.2 dB SNR: 21.0 dB Noise: -22.2 dB
Guessing modulation: Pulse Width Modulation with fixed period
Attempting demodulation... short_width: 380, long_width: 760, reset_limit: 900, sync_width: 0
Use a flex decoder with -X 'n=name,m=OOK_PWM,s=380,l=760,r=900,g=0,t=0,y=0'
codes     : {66}3b7c11029f448a0140
"""

# --- a 12-bit frame
HT12E = """Detected OOK package\t@0.004000s
Analyzing pulses...
Total count:   26,  width: 13.00 ms\t\t(13000 S)
Pulse width distribution:
 [ 0] count:   18,  width:  400 us [392;408]\t( 400 S)
 [ 1] count:    8,  width:  800 us [792;808]\t( 800 S)
Level estimates [high, low]:  13000,     70
RSSI: -2.0 dB SNR: 19.4 dB Noise: -21.4 dB
Guessing modulation: Pulse Width Modulation with fixed period
Use a flex decoder with -X 'n=name,m=OOK_PWM,s=400,l=800,r=820,g=0,t=0,y=0'
codes     : {12}a5c0
"""

# --- the older bitbuffer form, which some builds print; both must parse
LEGACY = """Detected OOK package\t2026-11-25 06:45:01
Analyzing pulses...
Pulse width distribution:
 [ 0] count:   19,  width:  320 us [316;324]\t(80 S)
 [ 1] count:    6,  width:  960 us [952;968]\t(240 S)
RSSI: -0.1 dB SNR: 24.8 dB Noise: -24.9 dB
Guessing modulation: Pulse Width Modulation with sync/delimiter
Use a flex decoder with -X 'n=name,m=OOK_PWM,s=320,l=960,r=964,g=0,t=0,y=0'
bitbuffer:: Number of rows: 1
[00] {24} 8e 1c b4 : 100011100001110010110100
"""

NOISE = """Analyzing pulses...
Total count:    3,  width:  0.40 ms		(100 S)
Level estimates [high, low]:   1200,    900
"""

# ===========================================================================
# the flex spec: the reproducible description of the waveform
# ===========================================================================
f = S.parse_flex("n=name,m=OOK_PWM,s=320,l=960,r=964,g=0,t=0,y=0")
check('the flex spec parses, numbers as ints', f['m'] == 'OOK_PWM' and f['s'] == 320 and f['l'] == 960, f)
check('a malformed pair is skipped, not raised', S.parse_flex('m=OOK_PWM,,junk,s=320') == {'m': 'OOK_PWM', 's': 320})
check('the flex spec round-trips in rtl_433 order',
      S.flex_str(S.parse_flex('s=320,m=OOK_PWM,l=960,n=x')) == 'n=x,m=OOK_PWM,s=320,l=960',
      S.flex_str(S.parse_flex('s=320,m=OOK_PWM,l=960,n=x')))

# ===========================================================================
# parsing an analyzer block
# ===========================================================================
r = S.parse_analyzer(EV1527)
check('the analyzer block parses', r is not None)
check('the bit count comes off the sliced row', r['bits'] == 24, r['bits'])
check('the code is kept as hex and binary', r['rows'][0]['hex'] == '8e 1c b4'
      and r['rows'][0]['binary'] == '100011100001110010110100', r['rows'][0])
check('the flex spec is carried through', r['flex']['s'] == 319 and r['flex']['l'] == 959
      and r['flex']['t'] == 256, r['flex_spec'])
check('the modulation guess is kept in words', 'Pulse Width Modulation' in r['modulation'], r['modulation'])
check('signal level is kept', r['rssi'] == -1.0 and r['snr'] == 11.8, (r['rssi'], r['snr']))
check('the pulse count and span are kept', r['pulses'] == 24 and r['width_us'] == 30400,
      (r['pulses'], r['width_us']))
check('the width distributions are kept per section, under rtl_433 25.12\'s own names',
      len(r['dists']['pulse']) == 2 and r['dists']['pulse'][1]['width_us'] == 959
      and len(r['dists']['gap']) == 2 and r['dists']['period'][0]['width_us'] == 1280
      and r['dists']['gapperiod'][0]['width_us'] == 1920
      and r['dists']['timing'][1]['width_us'] == 960, r['dists'])
check('the modulation guess "with fixed period" still reads as PWM',
      S._mod_key(r) == 'OOK_PWM', S._mod_key(r))
check('hex and the bit count become the binary frame (padded on the right)',
      S.hex_to_bits('8e1cb4', 24) == '100011100001110010110100', S.hex_to_bits('8e1cb4', 24))
check('a frame shorter than its hex bytes is truncated, not padded',
      S.hex_to_bits('1c3968', 23) == '00011100001110010110100', S.hex_to_bits('1c3968', 23))
check('junk hex is empty rather than an error', S.hex_to_bits('zz', 8) == '' and S.hex_to_bits('', 8) == '')
leg = S.parse_analyzer(LEGACY)
check('the older bitbuffer form still parses', leg is not None and leg['bits'] == 24, leg and leg['bits'])
check('...with the same code', leg['rows'][0]['binary'] == '100011100001110010110100', leg['rows'][0])
check('...and classifies the same way', S.assess(leg)['family_key'] == 'ev1527', S.assess(leg)['family'])
check('a repeated frame is listed once, not once per repeat',
      len(S.parse_analyzer(EV1527 + 'codes     : {24}8e1cb4\n')['rows']) == 1)
check('noise with nothing sliced is not a package', S.parse_analyzer(NOISE) is None)
check('empty input is not a package', S.parse_analyzer('') is None and S.parse_analyzer(None) is None)

# ===========================================================================
# classification, and the finding
# ===========================================================================
a = S.assess(S.parse_analyzer(EV1527))
check('24 bits at ratio 3.0 reads as EV1527', a['family_key'] == 'ev1527', a['family'])
check('...and is called fixed', a['repeats'] == 'fixed', a['repeats'])
# The fields are the CHIP's bits: rtl_433 slices a short pulse as 1, an EV1527's 1 is a long pulse, so the chip's
# ID is the inverse of the sliced row (rtl_433's own x1527 decoders invert it the same way). Until 3 Dec 2026 this
# expected the row itself, which was this module's assumption and not the chip's.
check('...with its ID and button split out, as the chip\'s own bits (the inverse of the sliced row)',
      a['fields']['id'] == '01110001111000110100' and a['fields']['button'] == '1011', a['fields'])
real = S.assess(dict(S.parse_analyzer(EV1527), rows=[{'bits': 25, 'hex': '8e1cb4 8', 'binary': '100011100001110010110100' + '1'}],
                     bits=25))
check('a real remote\'s 25-bit row (the closing sync pulse sliced as a 25th bit) is named EV1527 too',
      real['family_key'] == 'ev1527' and real['fields'].get('button') == '1011', (real['family'], real['fields']))
check('...and the summary says a capture replays it',
      'replays it' in a['summary'] and '24 bits' in a['summary'], a['summary'])
check('...and names alternatives rather than pretending to be sure', len(a['alternatives']) >= 1, a['alternatives'])

k = S.assess(S.parse_analyzer(KEELOQ))
check('66 bits reads as KeeLoq', k['family_key'] == 'keeloq', k['family'])
check('...and is called rolling', k['repeats'] == 'rolling', k['repeats'])
check('...with the frame split per the HCS201 datasheet: 32 hopping, 28 serial, 4 button, 2 status',
      len(k['fields'].get('hopping', '')) == 32 and len(k['fields'].get('serial', '')) == 28
      and len(k['fields'].get('button', '')) == 4 and len(k['fields'].get('status', '')) == 2
      and sum(len(v) for v in k['fields'].values()) == 66, {n: len(v) for n, v in k['fields'].items()})
check('...and the note records that the serial is sent in the clear, so remotes are still countable',
      'in the clear' in k['note'].lower(), k['note'][:70])
check('...and the summary says a capture does NOT replay it',
      'does not replay' in k['summary'], k['summary'])

h = S.assess(S.parse_analyzer(HT12E))
check('12 bits at ratio 2.0 reads as a 12-bit fixed encoder', h['repeats'] == 'fixed'
      and h['family_key'] in ('ht12e', 'came12'), h['family'])
check('...and the small code space is in the note', 'address' in h['note'].lower() or 'small' in h['note'].lower(),
      h['note'][:60])

# a shape nothing matches must come back honest, not guessed
odd = S.assess({'bits': 37, 'flex': {'m': 'OOK_PWM', 's': 500, 'l': 1500}, 'rows':
                [{'bits': 37, 'hex': 'de ad be ef 00', 'binary': '0' * 37}], 'modulation': ''})
check('an unmatched shape says unknown rather than guessing',
      odd['family'] is None and odd['repeats'] == 'unknown' and odd['confidence'] == 'none',
      (odd['family'], odd['repeats']))
check('...and the summary tells the operator how to settle it',
      'press twice' in odd['summary'].lower(), odd['summary'])

# a long frame falls to the generic rolling entry rather than being called a chip
lng = S.assess({'bits': 128, 'flex': {'m': 'OOK_PWM', 's': 200, 'l': 600}, 'rows':
                [{'bits': 128, 'hex': 'aa', 'binary': '1' * 128}], 'modulation': ''})
check('a long frame is treated as a rolling-code remote', lng['repeats'] == 'rolling'
      and lng['family_key'] == 'rolling_long', lng['family'])

# the empirical test beats the guess
# noise: the analyzer slices a few bits out of nothing, as a live run on the kit showed
noise = S.assess({'bits': 3, 'rows': [{'bits': 3, 'hex': 'a', 'binary': '101'}], 'flex': {}, 'modulation': ''})
check('a 3-bit frame is marked as noise', noise['noise'] is True and noise['bits'] == 3, noise['bits'])
check('...and is not given a family', noise['family'] is None)
check('a real 12-bit remote is NOT noise', S.assess(S.parse_analyzer(HT12E))['noise'] is False)
check('a 24-bit remote is NOT noise', S.assess(S.parse_analyzer(EV1527))['noise'] is False)
check('the floor sits below every real protocol and above noise', 3 < S.MIN_BITS <= 10, S.MIN_BITS)
check('an empty record is not called noise', S.assess({})['noise'] is False)

check('two identical captures prove fixed', S.compare({'code_hex': '8e 1c b4'}, {'code_hex': '8e 1c b4'}) == 'fixed')
check('two different captures prove rolling', S.compare({'code_hex': '8e 1c b4'}, {'code_hex': '8e 1c b5'}) == 'rolling')
check('nothing sliced means no verdict', S.compare({'code_hex': ''}, {'code_hex': '8e'}) is None)

# ===========================================================================
# several packages in one run
# ===========================================================================
many = S.analyse_text(EV1527 + '\n' + KEELOQ + '\n' + HT12E, mhz=433.92)
# the real stream layout: rtl_433 puts the analyzer blocks on stderr and the codes lines on stdout, so a
# subprocess capture concatenates them with every codes line BEFORE the first "Detected" block
import re as _re                                                              # noqa: E402
_strip = _re.compile(r'^\s*codes\s*:.*$\n?', _re.M)
split_layout = ('codes     : {24}8e1cb4\ncodes     : {66}3b7c11029f448a0140\n'
                + _strip.sub('', EV1527) + '\n' + _strip.sub('', KEELOQ))
sl = S.analyse_text(split_layout, mhz=433.92)
check('a stdout/stderr concatenation still finds both frames', len(sl) == 2, len(sl))
check('...and matches each codes line to its package in order',
      [x['bits'] for x in sl] == [24, 66], [x['bits'] for x in sl])
check('...so the EV1527 is still named and called fixed',
      sl[0]['family_key'] == 'ev1527' and sl[0]['repeats'] == 'fixed', sl[0]['family'])
check('...and the 66-bit one still reads as KeeLoq and rolling',
      sl[1]['family_key'] == 'keeloq' and sl[1]['repeats'] == 'rolling', sl[1]['family'])
check('an interleaved layout (the kit\'s shared log) is unchanged',
      [x['bits'] for x in S.analyse_text(EV1527 + KEELOQ, mhz=433.92)] == [24, 66])
check('a run with three packages yields three findings', len(many) == 3, len(many))
check('...each tagged with the band it was heard on', all(m['mhz'] == 433.92 for m in many))
check('...in the order they were heard', [m['bits'] for m in many] == [24, 66, 12], [m['bits'] for m in many])

# ===========================================================================
# the rtl_433 command
# ===========================================================================
c = S.analyzer_cmd(433.92, secs=20)
check('the analyzer is asked for, with a time limit', '-A' in c and '-T' in c and c[c.index('-T') + 1] == '20', c)
check('all decoders are off, so every frame is analysed rather than claimed by one of the 354',
      '-R' in c and c[c.index('-R') + 1] == '0', c)
check('the noise floor is set from the estimated noise, and quiet frames are skipped',
      c.count('-Y') == 2 and 'autolevel' in c and 'squelch' in c, [x for x in c if x.startswith('-Y') or x in ('autolevel', 'squelch')])
check('the frequency is in Hz', '433920000' in c, c)
# measured on the kit: the 250 kHz default caught 0 packages at 315 MHz, 1024k caught 12
check('every band gets the wider window, not just above 800 MHz',
      all('-s' in S.analyzer_cmd(b) and S.analyzer_cmd(b)[S.analyzer_cmd(b).index('-s') + 1] == '1024k'
          for b in S.BANDS), [S.analyzer_cmd(b) for b in (315.0, 433.92)])
check('315 MHz in particular is widened (it caught nothing at the default)',
      '-s' in S.analyzer_cmd(315.0), S.analyzer_cmd(315.0))
check('raw keeping is only asked for when wanted',
      '-S' in S.analyzer_cmd(433.92, raw_dir='/tmp/x') and '-S' not in S.analyzer_cmd(433.92))
check('an absurd run length is clamped', S.analyzer_cmd(433.92, secs=99999)[-1] == '300',
      S.analyzer_cmd(433.92, secs=99999))
check('gain passes through only when set', '-g' in S.analyzer_cmd(433.92, gain=30)
      and '-g' not in S.analyzer_cmd(433.92, gain='auto'))

# ===========================================================================
# the capture store
# ===========================================================================
d = tempfile.mkdtemp(prefix='subghz-test-')
try:
    p1 = S.save_capture(a, label='back gate remote', mhz=433.92, d=d, when=1764050000)
    p2 = S.save_capture(k, label='front door fob', mhz=433.92, d=d, when=1764050060)
    check('a capture is written', os.path.exists(p1) and os.path.exists(p2))
    check('the name carries the time, band and label',
          '433p92' in os.path.basename(p1) and 'back-gate-remote' in os.path.basename(p1), os.path.basename(p1))
    lst = S.list_captures(d)
    check('captures list newest first', len(lst) == 2 and lst[0]['label'] == 'front door fob', [x['label'] for x in lst])
    check('the list carries the finding, not just the file',
          lst[0]['repeats'] == 'rolling' and lst[1]['repeats'] == 'fixed'
          and lst[1]['code_hex'] == '8e 1c b4', lst[1])
    check('the list carries the flex spec, so a capture can be re-decoded later',
          'OOK_PWM' in lst[1]['flex_spec'], lst[1]['flex_spec'])
    back = S.read_capture(os.path.basename(p1), d)
    check('a capture reads back whole', back['code_hex'] == '8e 1c b4' and back['label'] == 'back gate remote')
    check('a label cannot escape the folder', S.read_capture('../../../etc/passwd', d) is None)
    check('a missing capture is None, not an error', S.read_capture('nope.json', d) is None)
    # pruning keeps the newest
    for i in range(12):
        S.save_capture(a, label='n%d' % i, mhz=433.92, d=d, when=1764051000 + i)
    S.prune(d, keep=5)
    check('pruning keeps the newest and no more', len(S.list_captures(d)) == 5, len(S.list_captures(d)))
finally:
    shutil.rmtree(d, ignore_errors=True)

# ===========================================================================
# nothing here transmits
# ===========================================================================
src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'share', 'subghz.py')).read()
for bad in ('hackrf_transfer', 'tx_', 'transmit(', 'writeStream', 'rpitx', 'sendStream'):
    check('the receive module holds no transmit path: %s' % bad, bad not in src)

print('\nALL PASS' if ok else '\nSOME FAILED')
sys.exit(0 if ok else 1)
