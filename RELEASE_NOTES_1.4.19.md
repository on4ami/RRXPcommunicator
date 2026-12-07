# RRXP Communicator 1.4.19

Release date: 2026-12-06

## Icom RC-28 remote encoder

The Icom RC-28 (USB tuning knob with TRANSMIT, F-1 and F-2 buttons and four LEDs) now works with RRXP communicator.
No driver and no RS-BA1 are needed: plug it in, also while the engine runs, and the LINK LED lights.

- **Dial**: tunes the active VFO with the same step as the TMate2 main dial; the SDR windows and RRXP pages follow.
  Fast spins take bigger jumps (`[rc28] acceleration`, 0 = off).
- **Buttons**: choose an action per button in *Settings > Icom RC-28* (INI `[rc28] tx / f1 / f2`):
  `lock` (dial lock), `vfo_b` (dial tunes the 2nd VFO), `fine` (step / `fine_divisor`), `step_up`, `step_down`,
  `step_cycle`, `mode_cycle` (LSB, USB, CW, CW-R, DATA-U; with OmniRig CW = CW_U and CW-R = CW_L), a mode (`lsb usb cw cw-r am fm rtty rtty-r data-u data-l`) or `none`.
  Defaults: TRANSMIT = dial lock, F-1 = next step size, F-2 = 2nd VFO.
- **LEDs**: LINK = connected; TX/F-1/F-2 show their toggle (lock, 2nd VFO, fine) or flash briefly on a press;
  the TX LED also lights while the rig reports transmit.
- The RC-28 never keys the rig (the TRANSMIT button does not send PTT).
- Close RS-BA1 Remote Utility or wfview if they use the RC-28 at the same time.

New file `rc28_controller.py`; new command-line options `--rc28` / `--no-rc28` and `--rc28-reverse`.

## Windows 7

Same change in 1.4.19-win7.1.

## Build

`rrxp_version.py`: `1.4.19`, 2026-12-06. Rebuild with `completeBuild.ps1` or `make_release.ps1`.
