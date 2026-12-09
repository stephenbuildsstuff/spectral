#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# run a command as the test user kali inside the made-up kit's network namespace (off the kit)
exec ip netns exec nkit sudo -u kali env -i HOME=/home/kali USER=kali LOGNAME=kali DISPLAY=:0 XDG_RUNTIME_DIR=/run/user/30033 PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin DIGI_LISTEN_FAKE=1 DIGI_NETSCAN_TEST_VETH=1 "$@"
