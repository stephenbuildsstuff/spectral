# SPDX-License-Identifier: GPL-3.0-or-later
"""The presence listener v2's parsing, on made-up input (off the kit): HCI LE advertising reports with two
beacons, and an iw scan dump with three access points (WPA2 + WPS, WPA2/WPA3 80 MHz with BSS load, open)."""
import os
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the checkout this test is in
import importlib.machinery, importlib.util, struct, sys
spec = importlib.util.spec_from_loader('lst', importlib.machinery.SourceFileLoader('lst', (REPO + '/bin/digi-presence-listen')))
L = importlib.util.module_from_spec(spec); spec.loader.exec_module(L)

def rep(et, at, addr, data, rssi):
    a = bytes.fromhex(addr.replace(':', ''))[::-1]
    return bytes([et, at]) + a + bytes([len(data)]) + data + struct.pack('b', rssi)
r1 = rep(3, 1, 'd3:41:7a:00:00:01', bytes.fromhex('1eff4c00121910' + '11' * 22 + '0277'), -64)
r2 = rep(0, 0, 'b8:27:eb:00:00:04', bytes.fromhex('020106' + '0709') + b'Band 7', -70)
body = bytes([0x02, 2]) + r1 + r2
pkt = bytes([0x04, 0x3E, len(body)]) + body
got = L.reports(pkt)
assert [(g[0], g[1], g[2], g[4]) for g in got] == [(3, 1, 'd3:41:7a:00:00:01', -64), (0, 0, 'b8:27:eb:00:00:04', -70)], got
assert L.kind(got[0][3]) == ('', 'find-my') and L.kind(got[1][3]) == ('Band 7', 'ble')
assert L.reports(pkt[:20]) == [] or len(L.reports(pkt[:20])) <= 1
print('HCI reports: 2 beacons, types, addresses, signal, names: ok')

DUMP = """BSS a0:04:60:00:00:01(on wlan0)
\tlast seen: 1234.567s [boottime]
\tTSF: 123 usec (0d, 00:00:00)
\tfreq: 2437.0
\tbeacon interval: 100 TUs
\tcapability: ESS Privacy ShortSlotTime (0x0411)
\tsignal: -50.00 dBm
\tlast seen: 80 ms ago
\tSSID: TestNet
\tSupported rates: 1.0* 2.0* 5.5* 11.0* 18.0 24.0 36.0 54.0
\tDS Parameter set: channel 6
\tCountry: US\tEnvironment: Indoor/Outdoor
\t\tChannels [1 - 11] @ 30 dBm
\tRSN:\t * Version: 1
\t\t * Group cipher: CCMP
\t\t * Pairwise ciphers: CCMP
\t\t * Authentication suites: PSK
\t\t * Capabilities: 16-PTKSA-RC 1-GTKSA-RC (0x000c)
\tHT capabilities:
\t\tCapabilities: 0x1ad
\t\t\tRX LDPC
\tHT operation:
\t\t * primary channel: 6
\t\t * secondary channel offset: no secondary
\tWPS:\t * Version: 1.0
\t\t * Wi-Fi Protected Setup State: 2 (Configured)
\t\t * Manufacturer: NETGEAR, Inc.
\t\t * Model: R7000
\t\t * Model Number: R7000
\t\t * Serial Number: 12345678
\t\t * Primary Device Type: 6-0050f204-1
\t\t * Device name: R7000
BSS a2:04:60:00:00:02(on wlan0) -- associated
\tfreq: 5805
\tbeacon interval: 100 TUs
\tcapability: ESS Privacy SpectrumMgmt (0x1111)
\tsignal: -58.00 dBm
\tlast seen: 120 ms ago
\tSSID: TestNet-5G
\tBSS Load:
\t\t * station count: 3
\t\t * channel utilisation: 40/255
\t\t * available admission capacity: 0 [*32us]
\tHT operation:
\t\t * primary channel: 161
\t\t * secondary channel offset: below
\tVHT operation:
\t\t * channel width: 1 (80 MHz)
\tHE capabilities:
\t\tHE MAC Capabilities (0x000801185018):
\tRSN:\t * Version: 1
\t\t * Group cipher: CCMP
\t\t * Pairwise ciphers: CCMP
\t\t * Authentication suites: PSK SAE
BSS a4:04:60:00:00:03(on wlan0)
\tfreq: 5180.0
\tcapability: ESS ShortSlotTime (0x0401)
\tsignal: -66.00 dBm
\tSSID: Cafe Guest
\tDS Parameter set: channel 36
"""
aps = L.parse_scan(DUMP)
assert [a['a'] for a in aps] == ['a0:04:60:00:00:01', 'a2:04:60:00:00:02', 'a4:04:60:00:00:03'], aps
a, b, c = aps
assert (a['r'], a['f'], a['n']) == (-50, 2437, 'TestNet') and a['x']['ch'] == '6' and a['x']['cc'] == 'US' and a['x']['ls'] == 80
assert a['x']['sec']['RSN']['Authentication suites'] == 'PSK' and a['x']['wps']['maker'] == 'NETGEAR, Inc.' and a['x']['wps']['serial'] == '12345678'
assert a['x'].get('w', 20) == 20 and a['x']['std'] == ['HT'], a['x']
assert b['x']['w'] == 80 and b['x']['sta'] == '3' and b['x']['util'] == '40' and b['x']['ch'] == '161' and b['x']['std'] == ['HT', 'VHT', 'HE'], b['x']
assert b['x']['sec']['RSN']['Authentication suites'] == 'PSK SAE'
assert c['x'].get('sec') is None and c['x']['ch'] == '36' and c['n'] == 'Cafe Guest'
print('iw scan dump: 3 access points, channel, width, standard, security, WPS, BSS load: ok')

sys.path.insert(0, (REPO + '/share'))
import radardetail as R
for ap in aps:
    d = {'k': 'wifi', 'n': ap['n'], 'r': ap['r'], 'first': 0, 'last': 10}
    R.note(d, ap, 10)
    p = R.describe(ap['a'], d, 12, 3.2)
    sec = dict((n, dict(rows)) for n, rows in p['sections'])
    print('  %-11s %-26s %-9s %-34s %s' % (ap['n'], sec['Network']['Channel'], sec['Network']['Standard'], sec['Network']['Security'],
                                         '| WPS ' + sec['WPS (the access point says)']['Model'] if 'WPS (the access point says)' in sec else ''))
