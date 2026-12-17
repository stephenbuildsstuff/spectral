# Security

## Reporting a problem

Please report security problems privately, through this repository's private vulnerability reporting on GitHub
(the Security tab, "Report a vulnerability"), rather than in a public issue.

## The trust model

Spectral is built for one operator on one handheld kit. Some things that would be faults in a shared or server
program are deliberate here, and they are listed so nobody has to discover them.

**The kit's own screen.** Spectral runs as the desktop user (`kali` on the first kit; with the package, the user who installed it, or the one `spectral-setup --user` names). Its page server listens on `127.0.0.1:8090`.
An action (`POST /api/do`) must carry the right `Host` and `Origin` headers and a token that changes at every start
and is written into the page. Reading state (`GET`) needs only the `Host` header. Any program running on the kit
can fetch the page and so read the token: **anything running on the kit can read Spectral's state and drive it**,
including the Web Access pairing code while one is shown. On a single-user kit that is the same person; on a kit
shared with untrusted local accounts it is not.

**Root helpers.** The parts that need root (`digi-presence-listen`, `digi-csi`, `digi-flock`, `digi-sniff`,
`digi-wifi-audit`, `digi-mesh`) are run with `sudo -n` and need a sudoers entry for the desktop user (see
`docs/INSTALL.md`). Each checks its own arguments: the Wi-Fi audit runner, for example, writes its log in a
root-owned folder without following links, accepts only plain network names, and writes captures only to the job
folder or its own run folder. Its `save` copies the newest handshake capture from its run folder into the job
vault's `sniff` folder and nowhere else: the folder must be reached with no link on the way and belong to a user
other than root, the copy is created new (never through a link) and handed to that user through the open file.
It keeps each run's tool output root-only in `/var/log/digitalis/wifi-audit-runs` (the newest 30). It runs the tools
in the capture folder, so Wifite's own handshakes stay there too; it does not start a capture, and stops one early,
when the capture folder, its run folder, `/tmp` or the computer's free memory falls under a floor; and it hands the
captures a run made in the job vault to the vault's user afterwards: only root's files from that run with a single
name, opened without following links, through the folder it already holds open. The helpers still give the
desktop user the radio and capture powers they exist for.

**The job vault.** Spectral can open and close the job vault (`digi-jobvault`, not part of this repository). The
passphrase is typed on the kit's own screen in a box that hides it, sent to `sudo -n digi-jobvault open --stdin`
on its standard input, and kept nowhere and never logged. Web Access refuses to open or close the vault, or to
send a passphrase with Save capture: the passphrase is typed only on the kit.

**Web Access.** `digi-phone-web` serves Spectral on the adapters chosen in Settings, over HTTPS, and only while Web
Access is open; it closes by itself when its time is up. A new device pairs with a code shown on the kit's own
screen, then signs in with the kit password (kept as a PBKDF2 hash). The certificate a device installs is a signing
certificate limited by name constraints to the kit's own addresses and an `.invalid` name, and its key is destroyed
as soon as it has signed the web server's certificate, so it cannot be used to vouch for any other site. **A signed-in
device can do everything the kit's own screen can**, including extending the Web Access window, choosing the
adapters, and turning on the receiver's remote control and sound stream. That is the design choice: remote access is
for the operator.

**Transmitting.** There is no scope or authorisation gate on the transmit tools. What holds is a band table (ISM
centres, the FM broadcast band for RDS only, and the amateur bands), checks on durations, sizes and numbers, one
transmission at a time, a dead-man and a time-out on push-to-talk, and an audit log. 219-220 MHz is allowed and
labelled "digital message forwarding only" (47 CFR 97.303(l)); Spectral does not refuse voice there.

## Known open items

These were found in the code review of 9 December 2026 and left as they are, by decision or for later:

- Reads of the page server's state need no token (above).
- A Web Access session can extend its own window and change the adapters (above). There is no per-device expiry or
  revoke: `digi-phone-web --forget` signs every device out. There is no cap on connections.
- If no kit password has been set, the first device to pair sets it. Set one on the kit first:
  `sudo digi-phone-web --set-pass`.
- The transmit audit line is written when a transmission ends, so a crash part-way through leaves no line. A
  failure to write the log is reported (`logged: false`) but does not stop the transmission.
- The sniffer helper runs as root and writes captures into the desktop user's job folder, which that user controls.
- Kismet's web interface listens on every interface unless `httpd_bind_address=127.0.0.1` is set in
  `kismet_site.conf`, and its first visitor sets the password. Set the bind address before starting Kismet on a
  network you do not trust.
- The survey log is WiGLE's CSV with network names written as heard; a spreadsheet that runs formulas from CSV
  cells could run one a nearby network put in its name.
- A Meshtastic frequency override set from the Mesh screen's settings is not checked against the band table.
- The CTCSS tone is checked to be a finite, non-negative number, not one of the standard tones.
- The helper programs this repository does not include (`digi-monitor`, `digi-range`, `digi-jobvault`, `aiov2_ctl`)
  were not reviewed. Nor were the first kit's own switches added in December 2026 (`digi-tailscale`,
  `digi-artex-window`, `digi-spectral-drive`): Spectral shows their rows and banner only where they are installed.
