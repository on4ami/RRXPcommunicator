# RRXP Communicator 1.4.15

Release date: 2026-12-05

## RTTY-USB / RTTY-LSB with OmniRig

OmniRig only knows the mode groups SSB, CW, DIG, AM and FM. On a Yaesu FTDX-9000 both RTTY (RTTY-USB, RTTY-LSB)
and PKT (PKT-USB, PKT-LSB) arrive as DIG, so RTTY on the rig showed up as DATA-U/DATA-L in RRXPV2, and RTTY could
not be set on the rig at all (OmniRig only writes DIG = PKT).

Now, with a Yaesu rig (FTDX-9000/10/101/3000/5000, FT-2000, FT-950, FT-991, FT-891, FT-710):

- when OmniRig reports DIG, the communicator asks the rig with `MD0;` and reports what the rig really is in:
  RTTY-LSB = **RTTY**, RTTY-USB = **RTTY-R**, PKT-LSB = DATA-L, PKT-USB = DATA-U;
- setting RTTY / RTTY-R (from RRXPV2, N1MM+, rigctl …) sends `MD06;` / `MD09;` straight to the rig;
- new option **omnirig_mode_query** (`[rig]`, also in the GUI): `auto` (default: on for the Yaesu rigs above),
  `md` (always), `off` (OmniRig Mode only, as before).

In Hamlib / RRXPV2 terms: RTTY-LSB = `RTTY` (RRXPV2 **RTTY-L**), RTTY-USB = `RTTYR` (RRXPV2 **RTTY-U**),
PKT-LSB = `PKTLSB` (**DIGI-L**), PKT-USB = `PKTUSB` (**DIGI-U**).

## Also fixed

- A mode request for RTTY-R while the rig was in DATA-U (or RTTY from DATA-L, USB or LSB) was thrown away as an
  "SDR echo", because both are heard in the same sideband. RTTY requests now always reach the rig.
- The SDR sideband for RTTY was swapped: RTTY (RTTY-LSB) is now heard in LSB, RTTY-R (RTTY-USB) in USB.

## Mode mapping

The **Mode mapping** table (RTTY, RTTY-R, DATA-U, DATA-L) keeps working on top of this, for rig definitions that
swap modes.

## Windows 7

Same change in 1.4.15-win7.1.

## Build

`rrxp_version.py`: `1.4.15`, 2026-12-05. Rebuild with `completeBuild.ps1` or `make_release.ps1`.
