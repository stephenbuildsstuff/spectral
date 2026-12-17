#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# the page server as the test user kali in the test network, reading the made-up room's Wi-Fi level (off the kit)
exec ip netns exec nkit sudo -u kali env -i HOME=/home/kali USER=kali LOGNAME=kali DISPLAY=:0 XDG_RUNTIME_DIR=/run/user/30033 PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin DIGI_LISTEN_FAKE=1 DIGI_NETSCAN_TEST_VETH=1 DIGI_MOTION_WIFI=/tmp/spectral-test/wireless DIGI_MOTION_IFACE=kit0 "$@"
