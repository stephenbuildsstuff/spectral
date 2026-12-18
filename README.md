# Spectral

Spectral is a radio and wireless toolkit for the ClockworkPi uConsole. It runs on the uConsole's own screen as one
full-screen app driven by the D-pad, and brings together receiving, decoding, transmitting, Bluetooth and Wi-Fi tools
that otherwise live in a PortaPack, a Flipper Zero and a dozen desktop programs.

![Spectral's home screen: sixteen tiles, from Listen, Ham radio, Scan all and Radar to Mesh, Wi-Fi, Network and Index, with the SDR, mesh, GPS and Wi-Fi status along the top](docs/images/home.png)

> **Alpha.** This release is the first with Spectral's own window, and it is an alpha: it runs all day on the
> kit it was built on, it has not run anywhere else, and things will move. Take it as something to try and
> report on, not something to depend on.

Spectral is two parts. **The window** (`native/`) is a Qt Quick program drawn for the uConsole's panel and
driven by the D-pad; it is what you look at. **The page server** (`share/radio_hub.py`) on `127.0.0.1:8090` is
the radio: it owns the SDR and every decoder, and the window asks it for everything. Small helpers cover the
parts that need root. The page server listens on the kit only. Web Access (`bin/digi-phone-web`) serves the
same radio to a phone or laptop over HTTPS, on the adapters you choose and only while it is open in Settings;
the rest of the time that port answers with an "off" page. The receiver's remote control and sound stream are
off until you turn them on.

> **The browser face on the kit is deprecated.** Spectral began as a single page (`share/index.html`) shown in
> a browser on the kit's own screen; that is what 0.1.0 and 0.2.0 were, and it is how the screenshots below
> used to be taken. The window replaces it. The page itself is **not** going away - it is what Web Access
> serves to your phone or laptop, and it is still maintained for that - but on the kit's own screen the window
> is what Spectral is now, and the browser face will stop being updated.

## What is in it

| Screen | What it does |
|---|---|
| Listen | A receiver for any frequency and mode (WFM, NFM, AM, USB, LSB, CW), with spectrum, waterfall, favourites, scanning, recording (audio or raw I/Q), RDS, Morse decode, VOR bearing, a fox hunt, and remote control over the Gqrx rigctl subset. |
| Ham radio | A transceiver face: the receiver for RX and a streaming push-to-talk key for TX on the amateur bands (needs a transmit-capable SoapySDR radio). |
| Scan all | Sweeps the bands and lists what is active, with Wi-Fi, Bluetooth and Meshtastic counts. |
| Radar | Bluetooth LE and Wi-Fi devices nearby, passively: trackers (Find My and the Apple/Google unwanted-tracker spec), whether a tracker is separated from its owner, a "following you" estimate, ringing a tracker, maker beacons, the Flock camera watch, and movement sensing. |
| Police | P25 and DMR voice near the kit, from the GPS and the FCC licence database. Encrypted calls are skipped and labelled, never decoded. |
| Aircraft, Ships, APRS | ADS-B, AIS and APRS on maps, with the map tiles cached on the kit. |
| Satellites | Meteor-M weather pictures through SatDump, with pass times. |
| Sensors, Remotes | rtl_433's decoders, the pulse analyser, encoder families, rolling or fixed codes, captures, and reading a recording back as a remote. |
| Files | Recordings, captures, pictures and notes: play, trim, read, shred. |
| Mesh | MeshCore and Meshtastic on the board's LoRa radio, one at a time. |
| Wi-Fi | Monitor mode, a listen-only survey, a survey log in WiGLE's CSV format, sniffers, Kismet and Wireshark, and the standard Kali audit tools by hand. |
| Network | Scans of the network the kit is on (nmap in tiers), speed, reachability and a draft report. |
| Index | Every tool by name, including PortaPack and Flipper names, and the ones left out on purpose with the reason. |
| Settings | Screen, theme, Web Access, adapters, tiles, a self-check and an antenna guide. |

The transmit tools (Remotes → Transmit and Ham radio) build frames for fixed-code remotes, Security+ 1.0, KeeLoq
fields, TouchTunes, APRS, RTTY, SSTV, POCSAG coaster pagers, selective call, DTMF, MDC-1200, Morse, push-to-talk
voice, a tone and "paint the waterfall". Where a decoder we did not write exists, the tests read our own samples
back with it (rtl_433, direwolf, multimon-ng, minimodem, pysstv), and on the kit "Check a frame" runs rtl_433 on a
frame before you send it. The Index says how each one was checked.

## Screenshots

Taken on the kit, from the window, with the radios on: the FM receiver, the transceiver face, the radar's
Bluetooth listen, the AIS catch and the mesh. **The names in them have been replaced** - the kit's own network
and the station the receiver identified - because a screenshot of a working radio otherwise says where its
owner lives. Nothing else is touched: the signals, counts, waterfall and levels are what the kit heard. The
Ships picture is the exception and is drawn against the stand-in server (`native/tests/fakehub.py`) with
invented vessels, because a live AIS map is a map of the kit's own doorstep; its map tiles are blank for the
same reason.

<table>
<tr>
<td width="50%" valign="top"><img src="docs/images/listen.png" alt="The Listen screen tuned to 104.100 MHz WFM: the tuning rows on the left, and on the right the station name and RDS text, a spectrum trace and a dense green waterfall of a broadcast FM signal"><br>Listen on an FM broadcast station, with RDS, the spectrum and the waterfall.</td>
<td width="50%" valign="top"><img src="docs/images/radar.png" alt="The Radar screen: the dial on the left with Bluetooth and tracker marks at their estimated distances, and on the right the nearest tag at 11.7 m, four tags, twenty-five Bluetooth devices and the list of what is nearby"><br>Radar: four trackers and twenty-five Bluetooth devices around the kit, passively.</td>
</tr>
<tr>
<td width="50%" valign="top"><img src="docs/images/ham.png" alt="The Ham radio screen as a transceiver face: a large frequency readout, an S-meter, and a row of soft keys for VFO, mode, band, step, shift, tone, squelch, volume and memory, with the transmit key showing that no transmit radio is fitted"><br>Ham radio: the transceiver face. Receive works on the RTL-SDR; the key waits for a transmit radio.</td>
<td width="50%" valign="top"><img src="docs/images/mesh.png" alt="The Mesh screen with Meshtastic on the air: the chats list on the left with the public channel, and the conversation on the right"><br>Mesh: MeshCore and Meshtastic in one screen, on one LoRa radio.</td>
</tr>
<tr>
<td width="50%" valign="top"><img src="docs/images/wifi.png" alt="The Wi-Fi screen: the sniffers and audit tools listed on the left, each marked as asking first, with an explanation of each one on the right and the note that the audit tools are lab and permission only"><br>Wi-Fi: the sniffers and the audit tools, each of which asks before it runs.</td>
<td width="50%" valign="top"><img src="docs/images/ships.png" alt="The Ships screen: invented AIS vessels on a map, with a list of the ships, their speeds and the age of each report"><br>Ships: AIS on a map. Invented vessels, for the reason above.</td>
</tr>
</table>

## Install

On a uConsole with the AIO V2 board, running Rex's Debian 13 (Trixie) image:

1. Download the package and install it with its dependencies:

   ```
   curl -LO https://github.com/stephenbuildsstuff/spectral/releases/download/v0.2.0/spectral_0.2.0_all.deb
   sudo apt install ./spectral_0.2.0_all.deb
   ```

   It also adds Spectral's apt repository, so later versions come with `sudo apt update && sudo apt upgrade`.
2. Run `spectral-setup`. It checks the board and lists what each screen still needs, with the line that adds it.
3. Open Spectral from the applications menu (it is under Internet or Network), or run `digi-radio open`.

**0.3.0 is a source release**: the newest built package is 0.2.0, above, and a 0.3.0 package will follow once
the window has been built somewhere other than the kit it was written on. Until then, install 0.2.0 for the
page server and its helpers, then take the 0.3.0 source for the window:

```
sudo apt install cmake g++ qt6-base-dev qt6-declarative-dev qt6-svg-dev
cmake -S native -B native/build -DCMAKE_BUILD_TYPE=Release
cmake --build native/build -j2
native/build/spectral-native            # the page server must already be running
```

It wants Qt 6.6 or newer and is built and run daily on Qt 6.11. On the kit that build takes about four minutes.
`native/README.md` has the rest, including cross-building.

The package sets itself up for the user who installs it (`sudo spectral-setup --user NAME` changes that). The
board itself is set up by its own package, `hackergadgets-uconsole-aio-board`, which is in Rex's repository and
which Spectral's package asks for. A few programs are not in Debian and are added by hand: OP25 for the Police
screen, AIS-catcher, Kismet. `docs/INSTALL.md` has the details, the hand install the first kit used, and how to
build the package. The repository is `https://stephenbuildsstuff.github.io/spectral`, signed with the key
`2101 F628 D811 622F 28F2  DCD2 FF36 3A2A A70C 8968`.

## Hardware

- ClockworkPi uConsole with a Raspberry Pi Compute Module 4. The package is made for Rex's Debian 13 image; the
  first kit runs the community Kali image, with a hand install. The CM5 has not been tried.
- HackerGadgets AIO V2 board: RTL-SDR (RTL2832U and R860, about 24 to 1766 MHz), SX1262 LoRa radio, GPS, real-time
  clock. Its power rails are switched by HackerGadgets' `aiov2_ctl`.
- For transmitting and wider receive: a SoapySDR radio with a transmit channel, such as a HackRF or a LimeSDR. These
  transmit paths have been tested against a stand-in radio and independent decoders; none has been used on the air
  yet. (The LoRa radio transmits through Meshtastic or MeshCore, and the CM4's Bluetooth rings trackers.)
- For Wi-Fi monitor mode on the CM4's own chip: a nexmon driver, or a USB adapter that supports monitor mode.

## Status

**0.3.0 is an alpha**, and the first release with Spectral's own window. The window has been built and run only
on the kit it was written on - a ClockworkPi uConsole with the CM4, on Kali, with Qt 6.11 - where it runs all
day. It has not been built anywhere else. The page server underneath it has been in daily use far longer, and
the Debian package has been built, installed, upgraded and removed on a clean Debian 13 system.

The browser face (`share/index.html`) is deprecated on the kit's own screen, as said at the top, and kept for
Web Access.

A few features call helper programs that are not in this repository (`digi-monitor` for monitor mode,
`digi-range`, `digi-jobvault`); those features report the missing program instead of working.

Reports are welcome, and most useful if they say which kit, which image and which Qt.

## Using it lawfully

Spectral receives and transmits radio, and some of what it can do is regulated. Some facts worth knowing before
using it:

- Transmitting needs the right to transmit on that frequency. The transmit paths accept only the ISM band centres,
  the FM broadcast band for low-power RDS, and the amateur bands, which need an amateur licence (Spectral does not
  check that you hold one). The band table is in `share/txlib.py`.
- The Wi-Fi audit tools send deauthentication and other frames. Use them only on networks you own or have written
  permission to test.
- Spectral does not include jammers, imitations of public-safety or navigation signals (GPS, ADS-B, distress
  beacons, SAME, P25, VOR), or tools that send pairing pop-ups to strangers' phones. The Index lists them with the
  reasons.
- Encrypted P25 and DMR calls are skipped and labelled, and no key can be configured.
- Laws on receiving and recording communications differ between countries. This is not legal advice.

Every transmission and refusal is written to an audit log on the kit (`Remotes → Transmit → What has been sent`).

## Tests

```
python3 test/run_unit.py
```

runs the unit and mutation tests one at a time. They need Python 3 (tested with 3.12 and 3.13) and numpy; tests that need something
else (GNU Radio, rtl_433, direwolf, ffmpeg, a meshtasticd built for simulation...) say SKIP and why when it is
missing. Nothing in them transmits or needs a radio. The page tests drive the real page in a browser against a
made-up kit; `test/README.md` explains both.

## Contributing

Bug reports, tests on real hardware, fixes to the docs and code are all welcome. `CONTRIBUTING.md` says how, and what
Spectral will not do; questions and ideas go to [Discussions](https://github.com/stephenbuildsstuff/spectral/discussions).
Issues labelled [good first issue](https://github.com/stephenbuildsstuff/spectral/labels/good%20first%20issue) are a
good place to start.

## Support

Spectral is free, and it is made by one person with more ideas than money. If it has earned a place on your
uConsole, please subsidize my dreams: [sponsor me on GitHub](https://github.com/sponsors/stephenbuildsstuff), or use
the Sponsor button at the top of this page. Sponsorships pay for the tools Spectral is built with, and buy the
evenings that turn "what if" into the next release.

## Security

`SECURITY.md` describes the trust model (who can do what on the kit and over Web Access), the known open items, and
how to report a problem.

## Licence

Spectral is MIT licensed - see `LICENSE`, and `NOTICE.md` for two qualifications.

One part is not: `share/dv/` is loaded into OP25's own process as a trunking module, so it carries OP25's
licence (GPL-3.0-or-later) and says so in its own headers. The rest of Spectral only reads the JSON it writes.

Versions up to and including the commit tagged `last-gpl-3.0` - which covers the releases v0.1.0, v0.2.0 and
v0.3.0-alpha - are GPL-3.0-or-later, and stay that way for anyone who already has them.

Data and methods that come from other projects are listed, with their licences, in `THIRD_PARTY.md`.

Copyright (C) 2026 Stephen Paul.
