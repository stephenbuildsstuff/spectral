# Spectral's tests

Nothing here transmits, and no test needs a radio. Signals are made up, decoders we did not write read our own
samples back where one exists, and a stand-in takes the place of the transmitter.

## Unit and mutation tests

```
python3 test/run_unit.py            # all of them, one at a time
python3 test/run_unit.py rds ham    # only paths containing "rds" or "ham"
python3 test/run_unit.py --list
```

Each `test/*/test_*.py` is a script that prints `PASS` or `FAIL` lines and exits 0 when all passed; it can also be
run on its own. The `mutate*.py` files break the code under test on purpose, one fault at a time, in a temporary
copy, and fail if the tests do not notice.

A test that needs something this computer lacks prints `SKIP` and the reason, and exits 77. What some of them want:

| Variable or program | Used by |
|---|---|
| numpy | almost everything |
| GNU Radio with gr-osmosdr (`SPECTRAL_GR_PYTHON`: a Python that imports it, if not this one) | `rx/*_sim.py`, `rds/test_rds_sim.py` |
| rtl_433, direwolf, minimodem, multimon-ng, ffmpeg, Hamlib's rigctl, openssl | the tests that read our frames back, the sound stream, the remote control, Web Access |
| `pyais` (or `PYAIS_PATH`: a folder holding it) | `ais/test_aislib.py` |
| `ephem` | `sat/test_satlib.py` |
| `pysstv` | part of `txmodes/test_sstv.py` |
| `SPECTRAL_MTD_DIR` (a meshtasticd built for simulation: `root/usr/bin/meshtasticd`, `libs/usr/lib/x86_64-linux-gnu/`, `sim/config.yaml`) and `SPECTRAL_MT_PYTHON` (a Python with `meshtastic`) | `mesh/test_mt_sim.py` |
| `SPECTRAL_MC_SRC` (meshcore-uconsole's `src` folder) and `SPECTRAL_MC_PYTHON` (a Python with its dependencies) | `mesh/test_mc_air.py` |
| `TETRA_KIT` (a tetra-kit source tree), osmo-tetra | the cross-checks in `tetra/test_tetra.py` |
| `RIG` (an OP25 build: `src/op25/gr-op25_repeater/apps`, `py`, `work`) | `dmr/run_op25.py`, `dmr/setup_dv.sh`, `dmr/all.sh` |
| `SPECTRAL_PSDB` (a site list built by `fcc/build_psdb.py`, covering Texas) | the licence-list part of `dmr/test_dv_kit.py` |
| root (it mounts a small memory filesystem and hands files to another user) | `wifiaudit/test_room.py` |

## Page tests and the made-up kit

With Playwright and Chromium installed, `python3 test/subghz/pagetest_remotes_idle.py` checks the real Remotes page
with browser-supplied state. It runs without the kit setup or any radio hardware.

Most page tests (`pagetest_*.py` and `hubtest_*.py`) drive the real page in Chromium (Playwright) against a page server
installed the way it is on a kit. They need a **disposable** Linux machine or VM, never a real kit or your own
desktop: the set-up scripts install into `/usr/local`, replace helpers with stand-ins, write a sudoers entry and
create interfaces. That machine needs a user `kali` with UID 30033 (the scripts use `/run/user/30033`), Python 3
with numpy, Playwright with Chromium, and the programs the screens under test use. Tools the made-up kit keeps under
`/opt/digi-test` are an `ephem` library (`ephem-lib`), the two mesh Pythons (`mcvenv`, `mtvenv`) and a simulated
meshtasticd (`mtd`).

```
bash test/rx/setup.sh                    # install the page server and start it, with a made-up receiver
python3 test/settings/pagetest_settings.py
```

Some screens have their own set-up first (`test/flock/setup_flock.sh`, `test/wardrive/setup_wd.sh`,
`test/mesh/setup-mesh.sh`, `test/fmtag/setup_tags.sh`, `test/wifiaudit/setup_page.sh`); each test's first lines say
which. Screenshots go to a `shots/` folder beside the test. "Off the kit" in a test's description means it is meant
for such a machine, not for the kit itself.

## The Debian package

The package is checked on a throwaway Debian 13 system (a `debootstrap --variant=minbase trixie` chroot is
enough): build it there with `dpkg-buildpackage -b -uc -us` (with `debhelper` and `dh-python`), run `lintian` on
it, create an ordinary user, then `sudo apt install ./spectral_<version>_all.deb`. Check that the install wrote
`/etc/digitalis/spectral.conf`, `/etc/sudoers.d/spectral` (`visudo -cf` passes) and the Web Access drop-in, that
`spectral-setup` runs, that `digi-radio _serve` as that user serves the page from `/usr/share/digi-radio`, and that
`apt remove` takes the sudo rules away and `apt purge` the rest. The window toggle on Wayland can be tried under a
headless labwc (`WLR_BACKENDS=headless labwc`) with `wlrctl`.
