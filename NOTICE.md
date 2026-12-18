# Licence notes

Spectral is MIT licensed. `LICENSE` holds that licence and nothing else, so that automated tools read it
correctly. The two qualifications below live here rather than in it.

## share/dv/ is GPL-3.0-or-later, not MIT

`share/dv/dmrgate.py` and `share/dv/tk_digidmr.py` are ours, but OP25 loads them into its own process as
trunking modules, which makes them derivatives of a GPL-3.0 program. They are offered under OP25's licence and
each says so in its own header, which is the authoritative statement for any file in this repository.

The rest of Spectral only reads the JSON those two write. Nothing else here links or loads GPL code.

## Versions before the relicence are GPL-3.0-or-later

Spectral was GPL-3.0-or-later up to and including the commit tagged **`last-gpl-3.0`**, which is the same
commit as the release **v0.3.0-alpha**, and so covers **v0.1.0**, **v0.2.0** and **v0.3.0-alpha**.

Those terms are irrevocable. Anyone who already has one of those versions, or a fork taken from them, keeps it
under the GPL, and this change does not and cannot withdraw that. MIT applies from the commit after that tag.

## Everything else from other projects

Data, methods and programs that came from elsewhere, with their licences, are listed in `THIRD_PARTY.md`.
