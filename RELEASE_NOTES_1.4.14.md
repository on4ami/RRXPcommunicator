# RRXP Communicator 1.4.14

Release date: 2026-12-03

## Update check retried after a failure

The GUI checks GitHub for a newer version once at start. When that check failed (PC just started and no internet
yet, GitHub busy, or the GitHub limit of 60 checks per hour per internet address), no update was offered until the
GUI was restarted, and nothing said why.

Now:

- a failed check is retried every 2 minutes (hourly after the first hour) until it succeeds;
- **Tools & help** has a **Check for updates** button and shows the result of the last check (up to date, a new
  version, or why the check failed).

A fresh 1.4.8 install was tested against the 1.4.13 release: it offers the update. The version comparison is
numeric (1.4.13 is newer than 1.4.8).

## Windows 7

No change for the Windows 7 edition: it has no in-app update.

## Build

`rrxp_version.py`: `1.4.14`, 2026-12-03. Rebuild with `completeBuild.ps1` or `make_release.ps1`.
