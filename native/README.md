# Spectral's window

Spectral's own window for the ClockworkPi uConsole: C++ and Qt 6 Quick, drawn for the panel and driven by the
D-pad. It replaces the page shown in a browser on the kit's own screen, which is now deprecated.

It is a face, not a radio. The page server (`share/radio_hub.py`) owns the SDR and every decoder; this asks it
for state once a second, sends it actions, and draws. Nothing here opens a radio, and nothing here transmits.
The page keeps working and stays the face for a phone over Web Access, so both can be open at once.

**Alpha**: built and run daily on the kit it was written on, and nowhere else yet.

## What is in it

| | |
|---|---|
| `src/hub.*` | the server's client: state once a second (every 5 s with another window in front), the token for `POST /api/do` read from the server's page as the page itself does, commands of one kind sent in order, spectrum rows only while Listen is on screen |
| `src/waterfall.*` | the spectrum and waterfall: one line of pixels per new row, kept in the screen's own format; the trace is written straight into pixels |
| `src/scope.*` | the radar's dial and its sweep, painted rather than drawn in QML: the glass, the bezel, the bearing ticks, the marks and the movement rings |
| `src/mapview.*` | the maps for Aircraft, Ships, APRS and the mesh: OpenStreetMap tiles cached on the kit, with the marks over them |
| `src/beeper.*` | the radar's Sound option: three short sounds written straight to ALSA from a thread of its own, so a beep never stalls the window |
| `src/pad.*` | the keypad: A is XF86Open, B is Cancel, Y is SunProps; Enter, Escape and F10 on a keyboard |
| `src/icons.*` | the tiles' line icons |
| `src/dump.*` | what the window holds, as JSON, for `tools/audit.py` |
| `src/prefs.h` | the window's own settings (QSettings): the hidden Home tiles, the screen it opens on, the theme, the waterfall's colours. Nothing of the radio's, and never a secret |
| `qml/` | the screens. Sizes are 854x480 multiplied by the desktop's scale (`Xft.dpi / 96`, 1.5 on the kit) to whole screen pixels |

`qml/Theme.qml` holds the three looks - Orbiter, Cyber and Terminal - with the same names and values the page
has. Every colour in the window comes from there; no screen writes a hex value of its own.

## Building

```
sudo apt install cmake g++ qt6-base-dev qt6-declarative-dev qt6-svg-dev
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release
cmake --build build -j2
```

Qt 6.6 or newer; 6.11 is what it runs on. ALSA is optional - without it the radar's Sound option is silent and
nothing else changes. About four minutes on the kit.

Cross-building for the kit from an x86 Debian machine needs a Qt of the **same version** for both host and
target; `arm64.cmake` has the packages and the command.

## Running it

```
./build/spectral-native                 # the page server must already be running
./build/spectral-native --screen radar --windowed --scale 1.5
./build/spectral-native --help
```

`--run` drives it for tests and pictures: `wait MS`, `key NAME [TEXT]`, `keyrep`, `keyup`, `waitfor`,
`do JSON`, `shot FILE`, `dump FILE`, `quit`.

## Checking it

| | |
|---|---|
| `tests/check_*.py` | one suite per screen, against `tests/fakehub.py`, a stand-in server with invented devices, calls, ships and signals. No radio is opened and nothing is transmitted. `python3 tests/check_radar.py build/spectral-native` |
| `tools/audit.py` | every card opened on a virtual screen and told to describe itself, then the rules applied: type off the scale, text that fails WCAG against the panel behind it, anything clipped, outside the window or sitting on something else |
| `tools/readme_shots.py` | the README's pictures, from the stand-in |
| `tools/mask_shots.py` | replaces identifying text in a picture taken off a real kit, before it is published |
