# Spectral

Spectral is a radio and wireless toolkit for the ClockworkPi uConsole. It runs on the uConsole's own screen as one
full-screen app driven by the D-pad, and brings together receiving, decoding, transmitting, Bluetooth and Wi-Fi tools
that otherwise live in a PortaPack, a Flipper Zero and a dozen desktop programs.

![Spectral's home screen: sixteen tiles, from Listen, Ham radio, Scan all and Radar to Mesh, Wi-Fi, Network and Index, with the SDR, mesh, GPS and Wi-Fi status along the top](docs/images/home.png)

It is a Python page server (`share/radio_hub.py`) on `127.0.0.1:8090` and a single page (`share/index.html`),
with small helpers for the parts that need root. The page server listens on the kit only. Web Access
(`bin/digi-phone-web`) serves the same app over HTTPS to a phone or laptop on the adapters you choose, and only while
it is open in Settings; the rest of the time that port answers with an "off" page. The receiver's remote control and
sound stream are off until you turn them on.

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

These come from the made-up kit the page tests run against (`test/README.md`): the ships, tags and receiver are
simulated, and the police systems are public FCC licence records near Denver.

<table>
<tr>
<td width="50%" valign="top"><img src="docs/images/listen.png" alt="The Listen screen tuned to 162.550 MHz NFM, NOAA weather channel WX7, with the tuning controls on the left and a spectrum and waterfall of the weather channels"><br>Listen on the NOAA weather channels, with the spectrum and waterfall.</td>
<td width="50%" valign="top"><img src="docs/images/radar.png" alt="The Radar screen: a sweep with nearby tags on the left, and a Bluetooth tracker's card on the right, marked high confidence: away from its owner for three minutes and heard at three places, with Ring, Watch, Snooze and Ignore buttons"><br>Radar with a tracker's card open: away from its owner and heard at three places.</td>
</tr>
<tr>
<td width="50%" valign="top"><img src="docs/images/police.png" alt="The Police screen listing P25 trunked sites near Denver by distance, with their tower and channel counts"><br>Police: P25 sites near the GPS fix, from the FCC licence list.</td>
<td width="50%" valign="top"><img src="docs/images/ships.png" alt="The Ships screen: made-up AIS vessels on an OpenStreetMap map of Monterey Bay, with a list of the ships, their speeds and the age of each report"><br>Ships: AIS on an OpenStreetMap map.</td>
</tr>
<tr>
<td width="50%" valign="top"><img src="docs/images/index.png" alt="The Index open on the Transmit group, with Check a frame selected: it builds the samples and has rtl_433 decode them, and nothing is transmitted"><br>The Index, open on the transmit tools.</td>
<td width="50%" valign="top"><img src="docs/images/phone.png" alt="Two phone screens over Web Access: the home screen's tiles in two columns, and Radar with the nearest tag 1.5 m away, each with Back, Home and Stop radio buttons along the bottom"><br>Web Access on a phone: the home screen and Radar.</td>
</tr>
</table>

## Install

On a uConsole with the AIO V2 board, running Rex's Debian 13 (Trixie) image:

1. Download the package and install it with its dependencies:

   ```
   curl -LO https://github.com/stephenbuildsstuff/spectral/releases/download/v0.1.0/spectral_0.1.0_all.deb
   sudo apt install ./spectral_0.1.0_all.deb
   ```

   It also adds Spectral's apt repository, so later versions come with `sudo apt update && sudo apt upgrade`.
2. Run `spectral-setup`. It checks the board and lists what each screen still needs, with the line that adds it.
3. Open Spectral from the applications menu (it is under Internet or Network), or run `digi-radio open`.

0.1.0 is a pre-release: it has been tested on Debian 13, but not yet on a uConsole.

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

Spectral has been developed on one kit and is in daily use there. The Debian package (0.1.0) is new: it has been
built, installed, upgraded and removed on a clean Debian 13 system, and the app served from it, but it has not yet
been installed on a uConsole running Rex's image. Reports are welcome.

A few features call helper programs that are not in this repository (`digi-monitor` for monitor mode, `digi-range`,
`digi-jobvault`); those features report the missing program instead of working.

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
the Sponsor button at the top of this page. Sponsorships pay for the tools Spectral is built with, starting with the
Claude subscription that writes much of the code alongside me, and buy the evenings that turn "what if" into the next
release.

## Security

`SECURITY.md` describes the trust model (who can do what on the kit and over Web Access), the known open items, and
how to report a problem.

## Licence

Spectral is free software: you can redistribute it and/or modify it under the terms of the GNU General Public
License as published by the Free Software Foundation, either version 3 of the License, or (at your option) any later
version. See `LICENSE`. Data and methods that come from other projects are listed, with their licences, in
`THIRD_PARTY.md`.

Copyright (C) 2026 Stephen Paul.

Much of the code was written with Claude, Anthropic's AI model, working with the author; the commits say so.
