# Data, methods and programs from other projects

Spectral's own code is MIT (`LICENSE`), apart from `share/dv/`, which lives inside OP25's process and carries OP25's licence. This file lists what came from elsewhere.

## Data included in this repository

**`share/radar-names.json`**: Bluetooth company and service names, taken from the Python package
[bluetooth-numbers](https://pypi.org/project/bluetooth-numbers/) 1.1.2, under the MIT licence:

```
The MIT License (MIT)

Copyright (c) 2022 Koen Vervloesem

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

That package draws on Nordic Semiconductor's
[Bluetooth Numbers Database](https://github.com/NordicSemiconductor/bluetooth-numbers-database)
(Copyright (c) 2019 - 2020, Nordic Semiconductor ASA, under the BSD 3-clause licence in that repository) and on the
Bluetooth SIG's [assigned numbers](https://www.bluetooth.com/specifications/assigned-numbers/).

**`share/macmakers.tsv.gz`**: organisation names for MAC address blocks (MA-L, MA-M, MA-S and IAB), from the IEEE
Registration Authority's public registers at https://standards-oui.ieee.org/. Only the prefix and the organisation
name are kept. `tools/build-macmakers.py` rebuilds it from fresh downloads.

## Methods followed (no code copied)

**`share/flocksig.py`** follows the detection method and signature lists published by
[flock-you](https://github.com/colonelpanichacks/flock-you) and its field-tested fork
[flock-you-esp32](https://github.com/simeononsecurity/flock-you-esp32) (Copyright 2024 SimeonOnSecurity, Apache
License 2.0). Those projects are firmware for ESP32 boards; this module is a separate implementation in Python, with
the differences explained in its header.

Several decoders and encoders were built from published documents, and say so in their headers:

- DMR: ETSI TS 102 361-2 (`share/dv/dmrgate.py`).
- KeeLoq frame layout: Microchip's HCS200 data sheet DS21137G (`share/keeloq.py`).
- Security+ 1.0: the expired patents US 6,980,655 and US 8,233,625, with the step that hides the fixed code
  measured against rtl_433's decoder (`share/secplus.py`).
- 406 MHz distress beacons: Cospas-Sarsat C/S T.001 (`share/epirb.py`).
- Tracker formats and the tracker beep: the Apple and Google draft draft-ledvina-apple-google-unwanted-trackers-03,
  and Heinrich and others, PETS 2021 (popets-2021-0045) (`share/fmtag.py`).
- MDC-1200: worked out against a reference implementation used only as a black box, its encoder as a signal source
  and its decoder as an oracle; its source was not read (`share/mdc.py`).
- The survey log is WiGLE's published WigleWifi-1.6 CSV format (`share/wardrive.py`).

## Programs Spectral runs but does not include

Spectral starts other programs and reads what they print: among them rtl_433, rtl-sdr, GNU Radio, OP25, readsb,
AIS-catcher, SatDump, direwolf, multimon-ng, acarsdec, dumpvdl2, the rs1729 radiosonde decoders, meshtasticd,
Kismet, aircrack-ng, mdk4, wifite, tcpdump, Wireshark, nmap, SDR++ and Hamlib. Each has its own licence and is
installed separately (`docs/INSTALL.md`). The two modules in `share/dv/` are loaded into OP25, which is GPL-3.0.

Leaflet draws the maps; it is used from the Debian package `libjs-leaflet` and is not included.

Map tiles come from OpenStreetMap's tile servers by default (map data © OpenStreetMap contributors, under the Open
Database Licence), under the [OpenStreetMap Foundation's tile usage policy](https://operations.osmfoundation.org/policies/tiles/).
The police and fire sites come from the FCC's public licence database (ULS), built into a local file by
`fcc/build_psdb.py`; that file is not included.
