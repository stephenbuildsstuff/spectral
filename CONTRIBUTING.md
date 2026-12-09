# Contributing to Spectral

Thank you for wanting to help. Spectral is made by one person so far, and every bug report, test on real hardware
and pull request makes it better for the next person with a uConsole.

## Ways to help

- **Try it and report back.** Install the package on a uConsole (`docs/INSTALL.md`), run `spectral-setup`, and open
  an issue with what worked and what did not. Reports from a CM5, and from images other than Rex's Debian 13, are
  especially welcome: neither has been tried yet.
- **Pick up an issue.** Ones labelled `good first issue` are small and say where to look; `help wanted` ones need
  someone with the hardware or the time.
- **Ask questions and talk ideas through in Discussions.** Issues are for bugs and agreed work.
- **Fix the docs.** If the README or the install guide was wrong or unclear for you, a pull request that fixes it is
  as welcome as code.

## Before you write code

- For anything bigger than a small fix, open an issue or a discussion first, so we agree on the approach before you
  spend the time.
- Spectral runs full screen on the uConsole's own 1280x720 screen and is driven by the D-pad: every screen has to work
  with the D-pad and the uConsole's buttons alone, no mouse or touch needed.
- Prefer the Python standard library and programs Debian packages. A new dependency needs a reason, and a line in
  `debian/control` and `docs/INSTALL.md`.

## What will not be merged

Some things Spectral will not do, whoever asks. The README's "Using it lawfully" and the Index's "Not here" group give
the reasons:

- jammers, or anything that transmits to deny someone the use of a radio or network;
- imitations of public-safety or navigation signals: GPS, ADS-B, distress beacons, SAME, P25, VOR;
- decoding encrypted traffic, or a place to configure keys for it;
- tools that send pairing pop-ups or spam to strangers' devices;
- transmitting outside the band table in `share/txlib.py`, or loosening its checks.

## Tests

`python3 test/run_unit.py` runs the unit and mutation tests. Nothing in them transmits or needs a radio, and a test
that needs a program you do not have says SKIP and why. `test/README.md` explains the optional ones and the page
tests, which drive the real page against a made-up kit on a throwaway machine (never on a real kit). A change that
adds behaviour adds a test for it, and a change to an encoder or decoder keeps its read-back test passing.

## Pull requests

- One change per pull request, saying what it does and how you checked it: on a real kit, in the made-up kit, or
  with the tests.
- Every source file starts with the line `SPDX-License-Identifier: GPL-3.0-or-later`, in its language's comment form.
- Comments and messages in plain words: what the code does and why.
- If an AI assistant wrote part of a change, say so in the commit message, as Spectral's own commits do.
- By contributing, you agree that your contribution is licensed under the GNU GPL version 3 or later, like the rest
  of Spectral.

## Security problems

Please report them privately through the repository's Security tab ("Report a vulnerability"), not in an issue.
`SECURITY.md` has the details.

## Conduct

Be kind; `CODE_OF_CONDUCT.md` says the rest.
