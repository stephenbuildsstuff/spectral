# SPDX-License-Identifier: GPL-3.0-or-later
"""TEST ONLY (cloud workspace, as root): made-up radio frames into the stub monitor interface. The stub digi-monitor
makes wlan0mon as one end of a veth pair; frames sent on the other end (wlmon-peer) arrive on wlan0mon, where
digi-flock listens. Sends, every 0.5 s: a Flock-like camera's wildcard probe (with the camera's IE pattern), a
phone's probe, the "Flock Camera net." hotspot's beacon, a home network's beacon, a hidden network on a Flock
prefix, traffic from a Flock-prefix module and traffic between ordinary devices. All invented.
With "monitor" (the radar's Monitor, job 355) also: a laptop's traffic, a phone asking for its home network by name,
an access point heard only by its traffic, a laptop joining a network.
  python3 inject.py SECONDS [monitor]"""
import os, socket, subprocess, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from framekit import rt, probe, beacon, beacon_full, data, data_from_ap, assoc, ie, RATES, RICH, WILD, PATTERN  # noqa: E402
secs = float(sys.argv[1]) if len(sys.argv) > 1 else 20
t0 = time.time()
while not os.path.exists('/sys/class/net/wlmon-peer'):
    if time.time() - t0 > 30:
        sys.exit('no wlmon-peer: is the probe watch on?')
    time.sleep(0.2)
subprocess.run(['ip', 'link', 'set', 'wlmon-peer', 'up'], check=True)
s = socket.socket(socket.AF_PACKET, socket.SOCK_RAW)
s.bind(('wlmon-peer', 0))
FRAMES = [rt(-61) + probe('70:c9:4e:11:22:33', PATTERN), rt(-40) + probe('7a:12:34:56:78:9a', WILD),
          rt(-70) + beacon('02:11:22:33:44:55', 'Flock Camera net.'), rt(-50) + beacon('10:20:30:40:50:60', 'MyHomeWiFi'),
          rt(-72) + beacon('70:c9:4e:aa:bb:01', ''), rt(-80) + data('a4:cf:12:01:02:03', '10:20:30:40:50:60'),
          rt(-55) + data('10:20:30:40:50:61', '10:20:30:40:50:60')]
if 'monitor' in sys.argv[2:]:
    FRAMES += [rt(-48) + data('3c:22:fb:00:00:01', '10:20:30:40:50:60'), rt(-52) + probe('7a:aa:bb:cc:dd:ee', ie(0, b'SecretHomeNet') + RATES),
               rt(-58) + data_from_ap('10:20:30:40:50:70', '3c:22:fb:00:00:01'), rt(-66) + assoc('3c:22:fb:00:00:02', '10:20:30:40:50:60')]
    # job 356: the home network answers a probe with its own WPS description (made up: a TP-Link Archer C7 router;
    # its serial number is in the frame and must never show)
    A = lambda t, v: t.to_bytes(2, 'big') + len(v).to_bytes(2, 'big') + v
    W = b'\x00\x50\xf2\x04' + A(0x104A, b'\x10') + A(0x1021, b'TP-Link') + A(0x1023, b'Archer C7') + A(0x1024, b'5.0') \
        + A(0x1042, b'SERIAL-SECRET-123') + A(0x1054, bytes([0, 6, 0x00, 0x50, 0xf2, 0x04, 0, 2]))
    FRAMES += [rt(-50) + beacon('10:20:30:40:50:60', 'MyHomeWiFi', sub=0x50, dst='7a:aa:bb:cc:dd:ee') + bytes([221, len(W)]) + W]
    # job 357: an access point on an address it set itself, UniFi-style (Ubiquiti's 68:d7:9a with the first byte changed;
    # made up, not stephenbuildsstuff's), with the standard WMM and a chip maker's tag; and an iPhone-style hotspot with Apple's tag
    T = lambda *tags: b''.join(bytes([221, len(t)]) + t for t in tags)
    WMM, QCA, APPL = bytes.fromhex('0050f2020101000003a4000027a4000042435e0062322f00'), bytes.fromhex('8cfdf00101020100'), bytes.fromhex('0017f20a000103')
    FRAMES += [rt(-48) + beacon('72:d7:9a:00:00:e7', 'AP1') + T(WMM, QCA), rt(-62) + beacon('9a:12:34:56:78:9b', 'Kit test iPhone') + T(WMM, APPL)]
    # job 358: a full beacon (security, standards, width, country, load, roaming; up 2 days 3 h) from the access point
    # that was heard only by its traffic, and a laptop that names itself in its probes (WPS)
    FRAMES += [rt(-57) + beacon_full('10:20:30:40:50:70', 'Office5G', (2 * 86400 + 3 * 3600) * 1000000, 100, 0x0411, RICH),
               rt(-49) + probe('3c:22:fb:00:00:01', ie(0, b'') + RATES + ie(45, bytes(26)) + ie(191, bytes(12))
                               + bytes([221, 4 + 16 + 13]) + b'\x00\x50\xf2\x04' + A(0x1011, b'DESKTOP-4F2A') + A(0x1021, b'Dell Inc.'))]
n = 0
while time.time() - t0 < secs:
    for f in FRAMES:
        try:
            s.send(f); n += 1
        except OSError as exc:            # the probe watch stopped (the veth went away)
            print('stopped sending:', exc); sys.exit(0)
    time.sleep(0.5)
print('sent', n, 'frames')
