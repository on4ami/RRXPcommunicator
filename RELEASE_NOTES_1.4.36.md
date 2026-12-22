# RRXP Communicator 1.4.36

Release date: 2026-12-22

## Fixed: the SDR still moved during FT8 transmissions

With "Hold the SDR frequency while the rig transmits" on, the SDR pages still followed the rig when OmniRig reported TX
late or not at all (seen on an FTDX-9000 with several programs on the CAT line).

- With a Yaesu rig, the TX state is now asked from the rig itself through OmniRig (`TX;`). No other rig file is needed.
- In the DATA modes a move of exactly 500, 1000 or 1500 Hz ("Fake It") is held for 15 s, also without a TX state.
  Turning the dial by exactly such a step reaches the SDR pages after 15 s, every other change after 1.5 s. Tuning on
  a page is not delayed.
- The log shows every change between TX and RX while the option is on.

## Windows 7

Same changes in 1.4.36-win7.1.

## Build

`rrxp_version.py`: `1.4.36`, 2026-12-22. Rebuild with `completeBuild.ps1` or `make_release.ps1`.
