# RRXP Communicator 1.4.12

Release date: 2026-12-03

## Rig frequency repeated until the SDR shows it

On a slow SDR page (a KiwiSDR that is still connecting, with "NaN" in the frequency field) the first rig
frequency was lost: the page was not ready yet when it was sent.

The browser sync script (`rrxp_sdr_sync.user.js`, now version 6.5):

1. waits until the SDR dial is readable (no "NaN" any more);
2. writes the rig frequency and mode to the SDR, and again every 1.5 s, until the SDR shows that frequency for
   1.5 s;
3. only then starts SDR -> rig, with the dial at that moment as the starting point.

If the SDR does not take the frequency after 6 tries (for example a frequency outside its range), or after 60 s,
SDR -> rig starts anyway, without sending the page's own frequency to the rig.

## Other fixes

- A frequency that is not a number is never sent to the rig.
- An SDR that cannot follow the rig keeps its own dial; that dial is no longer sent back to the rig. Only a dial
  that really moved counts as a manual tune.

In the built-in browser the new script is used automatically; in Tampermonkey, reinstall it from Tools & help >
Browser-script install page.

## Build

`rrxp_version.py`: `1.4.12`, 2026-12-03. Rebuild with `completeBuild.ps1` or `make_release.ps1`.
