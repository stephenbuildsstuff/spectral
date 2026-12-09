# SPDX-License-Identifier: GPL-3.0-or-later
"""Made-up radio frames for the Flock tests: radiotap + 802.11 probe requests, beacons and probe responses."""

def m(s): return bytes.fromhex(s.replace(':', ''))
def ie(t, v): return bytes([t, len(v)]) + v
def rt(dbm=-60, fcs=False, tsft=False, bad=False):
    """A radiotap header: flags + antenna signal (and a TSFT field first, to test 8-byte alignment). bad: the
    radio's "bad FCS" flag (a damaged frame)."""
    fl = (0x10 if fcs else 0) | (0x40 if bad else 0)
    if tsft:
        return bytes([0, 0, 18, 0, 0x23, 0, 0, 0]) + bytes(8) + bytes([fl, dbm & 0xff])
    return bytes([0, 0, 10, 0, 0x22, 0, 0, 0, fl, dbm & 0xff])
BC = m('ff:ff:ff:ff:ff:ff')
def probe(src, elements): return bytes([0x40, 0]) + bytes(2) + BC + m(src) + BC + bytes(2) + elements
def beacon(bssid, ssid, sub=0x80, dst=None):
    return bytes([sub, 0]) + bytes(2) + (m(dst) if dst else BC) + m(bssid) + m(bssid) + bytes(2) + bytes(12) + ie(0, ssid.encode())
RATES = ie(1, bytes([0x02, 0x04, 0x0b, 0x16]))
WILD = ie(0, b'') + RATES
PATTERN = ie(0, b'') + RATES + ie(50, b'\x0c\x12') + ie(127, bytes(8)) + ie(221, m('506f9a16030103') + b'\x00') \
    + ie(45, bytes(26)) + ie(191, bytes(12)) + ie(221, m('0050f208000000') + b'\x01')
def data(ta, ra, payload=bytes(8)):
    """A data frame to an access point (ToDS): addr1 = the receiver, addr2 = the sender."""
    return bytes([0x08, 0x01]) + bytes(2) + m(ra) + m(ta) + m(ra) + bytes(2) + payload
def assoc(ta, ap): return bytes([0x00, 0]) + bytes(2) + m(ap) + m(ta) + m(ap) + bytes(2) + bytes(4) + ie(0, b'Net')
def rts(ta, ra): return bytes([0xb4, 0]) + bytes(2) + m(ra) + m(ta)          # a control frame (ignored)
def data_from_ap(bssid, da, payload=bytes(8)):
    """A data frame from an access point (FromDS): addr1 = the receiver, addr2 = the access point (the sender)."""
    return bytes([0x08, 0x02]) + bytes(2) + m(da) + m(bssid) + m(bssid) + bytes(2) + payload
def data_adhoc(ta, ra, payload=bytes(8)):
    """A data frame with neither ToDS nor FromDS (ad hoc): who sent it, not what it is."""
    return bytes([0x08, 0x00]) + bytes(2) + m(ra) + m(ta) + m('02:00:00:00:00:00') + bytes(2) + payload
def beacon_full(bssid, ssid, tsf=0, bi=100, cap=0x0411, ies=b'', sub=0x80, dst=None):
    """A beacon (or probe answer) with its fixed fields set: timestamp (its clock, microseconds), interval, capability."""
    return bytes([sub, 0]) + bytes(2) + (m(dst) if dst else BC) + m(bssid) + m(bssid) + bytes(2) + tsf.to_bytes(8, 'little') \
        + bi.to_bytes(2, 'little') + cap.to_bytes(2, 'little') + ie(0, ssid.encode()) + ies
RICH = (ie(3, bytes([36])) + ie(5, bytes([0, 3, 0, 0])) + ie(7, b'US ' + bytes([36, 8, 23])) + ie(11, bytes([5, 0, 30, 0, 0]))
        + ie(45, bytes(26)) + ie(61, bytes([36, 0x05]) + bytes(20)) + ie(191, bytes(12)) + ie(192, bytes([1, 42, 0, 0, 0]))
        + ie(255, bytes([35]) + bytes(20)) + ie(48, bytes.fromhex('0100000fac040100000fac040200000fac02000fac088000'))
        + ie(70, bytes(5)) + ie(54, bytes(3)) + ie(127, bytes([0, 0, 0x08, 0, 0, 0, 0, 0x40])))
