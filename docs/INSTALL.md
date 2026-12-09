# Installing Spectral

There is no installer yet. This page says where each file goes and what each screen needs, as they are on the kit
Spectral was built on: a ClockworkPi uConsole (CM4) with a HackerGadgets AIO V2 board, running the community Kali
image, with the desktop user `kali`. Commands are run as root unless they say otherwise.

## Where the files go

| In this repository | On the kit |
|---|---|
| `share/*.py`, `share/index.html`, `share/*.json`, `share/*.gz`, `share/direwolf-rx.conf`, `share/digitalis-radio.svg` | `/usr/local/share/digi-radio/` |
| `share/phone/` | `/usr/local/share/digi-radio/phone/` |
| `share/dv/` | `/usr/local/share/digi-radio/dv/` |
| `share/apps/*.desktop` | `/usr/local/share/digitalis-wireless/applications/` (Listen → Apps) |
| `bin/digi-radio`, `bin/digi-acars`, `bin/digi-vdl2`, `bin/digi-sonde`, `bin/digi-netscan`, `bin/digi-tagbench`, `bin/digi-tagprobe`, `bin/digi-phone-charge` | `/usr/local/bin/` |
| `bin/digi-presence-listen`, `bin/digi-csi`, `bin/digi-flock`, `bin/digi-sniff`, `bin/digi-wifi-audit`, `bin/digi-phone-web`, `bin/digi-phone-link`, `share/kit/digi-mesh`, `tz/digi-tz-gps` | `/usr/local/sbin/` |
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
install -m 755 bin/digi-phone-web bin/digi-phone-link share/kit/digi-mesh /usr/local/sbin/
```

The names (`digi-*`, `DIGI_*` settings, `/etc/digitalis`, `/var/log/digitalis`, `/var/lib/digitalis-phone`) are
kept from the kit's first installation so that an installed kit keeps working.

## Root helpers

The app runs these with `sudo -n`, so the desktop user needs them without a password. In `/etc/sudoers.d/spectral`
(edit with `visudo -f`):

```
kali ALL=(root) NOPASSWD: /usr/local/sbin/digi-presence-listen, /usr/local/sbin/digi-csi, \
    /usr/local/sbin/digi-flock, /usr/local/sbin/digi-sniff, /usr/local/sbin/digi-wifi-audit, \
    /usr/local/sbin/digi-mesh
```

`SECURITY.md` explains what that gives the desktop user. Monitor mode is switched by a `digi-monitor` helper that is
not in this repository; without it the Wi-Fi screen's monitor-mode tools say so.

## Services

```
systemctl daemon-reload
systemctl enable --now digi-phone-web      # Web Access (closed until opened in Settings)
systemctl enable --now digi-phone-link     # optional: keep the kit on an iPhone's Bluetooth hotspot
systemctl enable --now digi-tz-gps         # optional: the time zone follows the GPS (needs tzfpy, below)
```

`digi-tz-gps.service` expects a Python with `tzfpy` at `/opt/digitalis/tz/venv` (`python3 -m venv` there, then
`pip install tzfpy`).

## Starting it

`digi-radio open` starts the page server if it is not running and shows the app in a Chromium window of its own;
run again, it hides it. On the kit it is bound to the Select key. `digi-radio --help` lists the rest.

## What each screen needs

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
