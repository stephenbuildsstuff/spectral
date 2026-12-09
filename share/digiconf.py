# SPDX-License-Identifier: GPL-3.0-or-later
"""Where Spectral is installed, and whose desktop it serves.

Two layouts. The Debian package puts the app in /usr/share/digi-radio and its commands in /usr/bin and /usr/sbin; the
hand install the first kit used puts them under /usr/local. The layout is read from where this file is, so nothing
else names either one.

The desktop user is the one in /etc/digitalis/spectral.conf (a line DIGI_USER=name, written by the package or by
spectral-setup); without that file, a user called kali (the first kit's), else the first ordinary user (uid 1000).
DIGI_USER in the environment comes first for tests, except for root: the root helpers read only the file.
"""
import os
import pwd

HERE = os.path.dirname(os.path.realpath(__file__))
PACKAGED = HERE.startswith('/usr/share/')
PREFIX = '/usr' if PACKAGED else '/usr/local'
SHARE = PREFIX + '/share/digi-radio'
BIN = PREFIX + '/bin'
SBIN = PREFIX + '/sbin'
CONF = '/etc/digitalis/spectral.conf'


def sbin(name):
    """One of Spectral's root helpers (digi-sniff, digi-mesh...), where this install keeps them."""
    return os.path.join(SBIN, name)


def helper(name, where='sbin'):
    """A helper that may come from elsewhere (digi-monitor, digi-range, tetra-decoder): this install's copy if it
    has one, else the hand-installed one under /usr/local."""
    mine = os.path.join(SBIN if where == 'sbin' else BIN, name)
    other = os.path.join('/usr/local', where, name)
    return mine if os.path.exists(mine) or not os.path.exists(other) else other


def setting(key, default=None):
    """A KEY=value line from spectral.conf. The environment wins, except for root."""
    if os.geteuid() != 0 and os.environ.get(key):
        return os.environ[key]
    try:
        with open(CONF) as f:
            for line in f:
                k, eq, v = line.strip().partition('=')
                if eq and k.strip() == key and not k.startswith('#'):
                    return v.strip().strip('"\'') or default
    except OSError:
        pass
    return default


def desktop_user():
    name = setting('DIGI_USER')
    if name:
        return name
    try:
        return pwd.getpwnam('kali').pw_name
    except KeyError:
        pass
    try:
        return pwd.getpwuid(1000).pw_name
    except KeyError:
        return 'kali'


def user_home():
    try:
        return pwd.getpwnam(desktop_user()).pw_dir
    except KeyError:
        return '/home/' + desktop_user()


def user_gid():
    """The desktop user's own group, for files the root helpers leave for the app."""
    try:
        return pwd.getpwnam(desktop_user()).pw_gid
    except KeyError:
        return 0
