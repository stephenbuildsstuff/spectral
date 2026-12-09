# Installing Spectral

## With the package

The package is made for a ClockworkPi uConsole (CM4) with the HackerGadgets AIO V2 board, running Rex's Debian 13
(Trixie) image. The CM5 settings are written but untested.

1. Make sure the board is set up. On Rex's images that is his package for it, which Spectral's package also asks
   for: `sudo apt install --install-recommends hackergadgets-uconsole-aio-board`. It sets up the LoRa radio, the GPS,
   the clock, `aiov2_ctl` (the switches for each part), SDR++, readsb and meshtasticd. Elsewhere, follow
   [HackerGadgets' setup guide](https://hackergadgets.com/pages/hackergadgets-uconsole-rtl-sdr-lora-gps-rtc-usb-hub-all-in-one-extension-board-setup-guide).
   Spectral never edits `config.txt`.
2. `sudo apt install ./spectral_0.1.0_all.deb` (from the releases page, or built as below). The package adds
   Spectral's apt repository (`/etc/apt/sources.list.d/spectral.sources`, with its key in
   `/etc/apt/keyrings/spectral-archive-keyring.gpg`, fingerprint `2101 F628 D811 622F 28F2  DCD2 FF36 3A2A A70C 8968`),
   so later versions come with `apt upgrade`. Removing the package keeps those two files; purging removes them.
3. `spectral-setup` (no sudo) checks the module, the board, the desktop and each screen, and gives the line that
   adds whatever is missing.

What the package does:

- Files go under `/usr`: the app in `/usr/share/digi-radio`, its commands in `/usr/bin`, the root helpers in
  `/usr/sbin`, a menu entry, and the Web Access service (enabled; closed until it is opened in Settings). The phone
  link and time zone services are installed but off.
- It is set up for one desktop user: the one already set, else whoever ran `sudo apt`, else the first ordinary user.
  That writes `/etc/digitalis/spectral.conf` (`DIGI_USER=name`), the sudo rules for the root helpers
  (`/etc/sudoers.d/spectral`, checked with `visudo` first) and the user Web Access runs as. `sudo spectral-setup
  --user NAME` changes it. Removing the package takes the sudo rules away; purging also removes the settings file
  and the Police list.
- It installs the Debian packages the screens use (`Recommends`), except the Wi-Fi audit tools and Wireshark,
  which are listed as suggestions: install them yourself if you want them (`spectral-setup` gives the line).
- On a Wayland desktop (labwc, the default on Rex's images) the window is raised and hidden with `wlrctl`, and
  Kit → Screen uses `wtype`; on X11 (Xfce on Kali) with `xdotool`.

Things to add by hand:

| For | What | How |
|---|---|---|
| Police | the site list | `sudo spectral-setup --police-list`: downloads the FCC's licence file (about 430 MB) and builds the list for every state, or `--police-list CO,NM` for some. It needs about 2.2 GB free in `/var/tmp` while it builds. |
| Police | OP25 | built from source into `/opt/digitalis/op25` (boatbod/op25) |
| Ships | AIS-catcher | its own `.deb` files: github.com/jvde-github/AIS-catcher/releases |
| Wi-Fi | Kismet | not in Debian 13: kismetwireless.net/packages |
| Wi-Fi | monitor mode | a `digi-monitor` helper, not included; without it the monitor-mode tools say so |
| Mesh | meshtasticd | the board package, or Meshtastic's repository (meshtastic.org/docs/meshtasticd/installation/debian) |
| Mesh | MeshCore | the meshcore-uconsole client in a venv at `/opt/digitalis/meshcore/venv` |
| Network | full scans | nmap needs raw-socket rights, as Kali gives it: `sudo spectral-setup --nmap` (an nmap upgrade removes them) |
| Satellites | recording | SatDump is installed, but recording stays off until it has been checked on the kit (a file `sat-record` in `/usr/share/digi-radio`) |

**Building the package.** On Debian 13 with `debhelper` and `dh-python`, in a checkout: `dpkg-buildpackage -b
-uc -us`. The package is `../spectral_<version>_all.deb`. The repository is the `gh-pages` branch of this
repository (suite `trixie`, component `main`), with its Release file signed by the key above.

## By hand (the first kit's layout)

This is how the kit Spectral was built on is installed: a ClockworkPi uConsole (CM4) with a HackerGadgets AIO V2
board, running the community Kali image, with the desktop user `kali`. Everything goes under `/usr/local`; the app
tells the two layouts apart by where its files are. Commands are run as root unless they say otherwise. With a
desktop user other than `kali`, put `DIGI_USER=name` in `/etc/digitalis/spectral.conf` and use that name in the
sudo rules and the Web Access service below.

### Where the files go

| In this repository | On the kit |
|---|---|
| `share/*.py`, `share/index.html`, `share/*.json`, `share/*.gz`, `share/direwolf-rx.conf`, `share/digitalis-radio.svg` | `/usr/local/share/digi-radio/` |
| `share/phone/` | `/usr/local/share/digi-radio/phone/` |
| `share/dv/` | `/usr/local/share/digi-radio/dv/` |
| `share/apps/*.desktop` | `/usr/local/share/digitalis-wireless/applications/` (Listen → Apps) |
| `bin/digi-radio`, `bin/digi-acars`, `bin/digi-vdl2`, `bin/digi-sonde`, `bin/digi-netscan`, `bin/digi-tagbench`, `bin/digi-tagprobe`, `bin/digi-phone-charge` | `/usr/local/bin/` |
| `bin/digi-presence-listen`, `bin/digi-csi`, `bin/digi-flock`, `bin/digi-sniff`, `bin/digi-wifi-audit`, `bin/digi-phone-web`, `bin/digi-phone-link`, `share/kit/digi-mesh`, `tz/digi-tz-gps`, `bin/spectral-setup` | `/usr/local/sbin/` |
| `share/kit/digi-mesh-window` | `/usr/local/bin/` (the desktop's Mesh icon) |
| `share/kit/90-digitalis-mesh-job` | `/etc/NetworkManager/dispatcher.d/` |
| `etc/digi-phone-web.service`, `etc/digi-phone-link.service`, `tz/digi-tz-gps.service` | `/etc/systemd/system/` |
| `etc/90-digitalis-bt-send-only.conf` | `/etc/wireplumber/wireplumber.conf.d/` |

For example:

```
install -d /usr/local/share/digi-radio/phone /usr/local/share/digi-radio/dv
install -m 644 share/*.py share/index.html share/*.json share/*.gz share/*.svg share/direwolf-rx.conf /usr/local/share/digi-radio/
install -m 644 share/phone/* /usr/local/share/digi-radio/phone/
install -m 644 share/dv/*.py /usr/local/share/digi-radio/dv/
install -m 755 bin/digi-radio bin/digi-acars bin/digi-vdl2 bin/digi-sonde bin/digi-netscan /usr/local/bin/
install -m 755 bin/digi-presence-listen bin/digi-csi bin/digi-flock bin/digi-sniff bin/digi-wifi-audit /usr/local/sbin/
install -m 755 bin/digi-phone-web bin/digi-phone-link share/kit/digi-mesh bin/spectral-setup /usr/local/sbin/
```

The names (`digi-*`, `DIGI_*` settings, `/etc/digitalis`, `/var/log/digitalis`, `/var/lib/digitalis-phone`) are
kept from the kit's first installation so that an installed kit keeps working.

### Root helpers

The app runs these with `sudo -n`, so the desktop user needs them without a password. In `/etc/sudoers.d/spectral`
(edit with `visudo -f`):

```
kali ALL=(root) NOPASSWD: /usr/local/sbin/digi-presence-listen, /usr/local/sbin/digi-csi, \
    /usr/local/sbin/digi-flock, /usr/local/sbin/digi-sniff, /usr/local/sbin/digi-wifi-audit, \
    /usr/local/sbin/digi-mesh
```

`SECURITY.md` explains what that gives the desktop user. Monitor mode is switched by a `digi-monitor` helper that is
not in this repository; without it the Wi-Fi screen's monitor-mode tools say so.

### Services

```
systemctl daemon-reload
systemctl enable --now digi-phone-web      # Web Access (closed until opened in Settings)
systemctl enable --now digi-phone-link     # optional: keep the kit on an iPhone's Bluetooth hotspot
systemctl enable --now digi-tz-gps         # optional: the time zone follows the GPS (needs tzfpy, below)
```

`digi-tz-gps.service` expects a Python with `tzfpy` at `/opt/digitalis/tz/venv` (`python3 -m venv` there, then
`pip install tzfpy`).

### Starting it

`digi-radio open` starts the page server if it is not running and shows the app in a Chromium window of its own;
run again, it hides it. On the kit it is bound to the Select key. `digi-radio --help` lists the rest.

### What each screen needs

The app checks for what it uses and says when something is missing. The common base is Python 3 with numpy,
Chromium, xdotool, NetworkManager, BlueZ, PipeWire and `libjs-leaflet` (the maps).

| Screen | Programs |
|---|---|
| Listen, Scan all, Ham radio | rtl-sdr, GNU Radio with gr-osmosdr (the receiver), SoapySDR and its Python module for other radios and for transmit, Hamlib for the remote control, ffmpeg for sound in a browser |
| Radar | BlueZ; `iw`; for Wi-Fi sensing a nexmon CSI firmware (optional) |
| Police | OP25, built from source, and the site list (below) |
| Aircraft, Ships, APRS, Satellites | readsb; AIS-catcher; direwolf with rtl_fm; SatDump and the `ephem` Python module |
| Sensors, Remotes | rtl_433 |
| Remotes → Transmit | a SoapySDR radio with a transmit channel; direwolf, multimon-ng and rtl_433 for "Check a frame" |
| Mesh | meshtasticd and/or meshcore-uconsole, on the AIO V2's LoRa radio |
| Wi-Fi | aircrack-ng, mdk4, wifite, tcpdump, Kismet, Wireshark, and a monitor-mode capable Wi-Fi chip or adapter |
| Network | nmap |
| Listen → Apps | SDR++, QSSTV, fldigi, WSJT-X; acarsdec, dumpvdl2 and the rs1729 radiosonde decoders, built from source |

On Debian and Kali most of these are packages of the same name (`rtl-433`, `direwolf`, `multimon-ng`,
`libhamlib-utils` for Hamlib, `gnuradio`, `gr-osmosdr`, `python3-numpy`, `libjs-leaflet`).

**The LimeSDR Micro.** It needs Lime Suite NG with LimeSDR Micro support, which so far is only in Lime's `develop`
branch (merged on 7 December 2026, not yet in a release). Build it from https://github.com/myriadrf/LimeSuiteNG with
its SoapySDR plug-in and its `limepcie` kernel module (installed through DKMS). Spectral asks SoapySDR for
`driver=limesuiteng`. Debian's `limesuite` and `soapysdr-module-lms7` packages are the older Lime Suite: they do not
know the Micro, though they still drive older LimeSDRs, and Spectral tries their `driver=lime` when no Lime Suite NG
radio answers.

**The Police site list.** Download the FCC's weekly private land mobile licence file (`l_LMpriv.zip` from
`data.fcc.gov/download/pub/uls/complete/`), unpack it, and build the list:

```
python3 fcc/build_psdb.py ULS_DIR /usr/local/share/digi-radio/ps-us.sqlite          # every state
python3 fcc/build_psdb.py ULS_DIR /usr/local/share/digi-radio/ps-us.sqlite CO,NM    # or only some
```

## Settings worth knowing

- `DIGI_TILE_UA`: the User-Agent for map tiles. OpenStreetMap's tile policy asks that it names the application; you
  can add a contact, e.g. `Spectral/1.0 (+mailto:you@example.org)`.
- `DIGI_TILE_UPSTREAM`: where map tiles come from (default OpenStreetMap's servers, which allow light use only and no
  offline or bulk downloading). For more than light use, point it at a tile server of your own.
- Kismet: set `httpd_bind_address=127.0.0.1` in `/etc/kismet/kismet_site.conf` (see `SECURITY.md`).
