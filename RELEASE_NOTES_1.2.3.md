# RRXP Communicator 1.2.3

Release date: 2026-10-16

Corrected package: 2026-10-17

## Tracked-VFO correction

- Browser userscript updated to 6.3.
- A second-VFO browser window now selects `/freq2` and `/set2` when marked by
  the GUI (`unsafeWindow.__RRXP_VFO = '2'`) or by `rrxp_vfo=2` in the URL.
- Second-VFO writes are frequency-only, so tracking that VFO cannot overwrite
  the active radio mode.
- The normal active-VFO path remains bidirectional for frequency and mode.

## Multi-user capacity

- Guaranteed minimum: 25 simultaneous CAT WebSocket users.
- Default: 32 users; supported configuration range: 25-256.
- TCP listen backlog: 128 for simultaneous connection/reconnection bursts.
- `/cat/status` reports the 25-user floor, configured capacity, backlog and occupied slots.
- At capacity, the next client receives HTTP 503 with `Retry-After: 2` and the supplied worker retries.

## Central frontend deployment

- GUI exposes the `[wsrigctl] host` bind address and Maximum CAT users.
- `rrx.js` accepts the central CAT URL from `window.RRXP_CAT_WS_URL`, query parameter `catws`, or local storage key `rrxp_cat_ws_url`.
- Local fallback remains `ws://127.0.0.1:4531/proxy`.
- HTTPS pages require WSS through an authenticated TLS reverse proxy. Do not expose raw TCP 4531 directly to the internet.

## Verification

- 32 simultaneous clients connected in one burst.
- 25 concurrent users completed 20 batched frequency/mode polls each (500 cycles).
- Cross-client frequency and mode writes were visible.
- The 33rd client received HTTP 503.
- Path, Origin, masking and protocol regressions remain covered.
- Five tracked-VFO routing regression checks pass.

## Compatibility

The `/proxy` protocol and radio interfaces remain compatible with 1.2.2. Existing `max_clients` values below 25 are raised to 25. All users share one rig; concurrent writes use last accepted command wins.
