// ==UserScript==
// @name         RRXP communicator - WebSDR / KiwiSDR / Web-888 / OpenWebRX / UberSDR sync
// @namespace    rrxp-communicator
// @version      6.7
// @description  Two-way frequency and mode sync between RRXP communicator and WebSDR, KiwiSDR, Web-888, OpenWebRX and UberSDR pages.
// @include      /^https?:\/\/[^\/]+:80[0-9][0-9]\//
// @include      /^https?:\/\/[^\/]+:8[0-9][0-9][0-9]\//
// @include      /^https?:\/\/[^\/]*ubersdr[^\/]*\//
// @include      /^https?:\/\/[^\/]*openwebrx[^\/]*\//
// @include      /^https?:\/\/[^\/]*websdr[^\/]*\//
// @match        https://web888.oo7p.be/*
// @grant        unsafeWindow
// @grant        GM_xmlhttpRequest
// @grant        GM_registerMenuCommand
// @grant        GM_getValue
// @grant        GM_setValue
// @connect      127.0.0.1
// @connect      localhost
// @run-at       document-idle
// ==/UserScript==
//
// Other WebSDR / OpenWebRX / UberSDR sites (https on port 443): add them as
// "User matches" in the Tampermonkey script settings. In the built-in
// browser of rrxp_gui.exe the script is injected automatically.
// If you also run a separate WebSDR sync script in Tampermonkey, disable it
// (two scripts on one page tune against each other).

(function () {
    'use strict';

    const BRIDGE_BASE = 'http://127.0.0.1:8765';
    // 2nd-VFO window: set by rrxp_gui.exe, or #rrxp_vfo=2 in the address (Tampermonkey)
    const SECOND = (function () { try { return unsafeWindow.__RRXP_VFO === '2' || /[#&?]rrxp_vfo=2\b/i.test(location.href); } catch (e) { return false; } })();
    const GET_URL = BRIDGE_BASE + (SECOND ? '/freq2' : '/freq');      // rig -> sdr
    const SET_URL = BRIDGE_BASE + (SECOND ? '/set2' : '/set');       // sdr -> rig
    const CONFIG_URL = BRIDGE_BASE + '/config'; // read/write VFO control

    const RIG_POLL_MS = 250;
    const SDR_WATCH_MS = 150;
    const SEND_THROTTLE_MS = 300;
    const MANUAL_HOLD_MS = 1500;
    const DETECT_INTERVAL_MS = 1000;
    const DETECT_TIMEOUT_MS = 60000;
    const FREQ_TOL_KHZ = 0.02;
    // Rig first (6.4, 6.5, 6.6): at page start the rig frequency and mode are applied to the SDR first.
    // A slow page (KiwiSDR still connecting, dial "NaN") loses an early tune, so the rig
    // frequency and mode are written again every RIG_FIRST_RETRY_MS once the SDR dial is
    // readable, until the SDR shows both for RIG_FIRST_SETTLE_MS. Then SDR -> rig starts with the dial
    // as baseline. Gives up after RIG_FIRST_TRIES writes without success (frequency or
    // mode the SDR cannot receive) or RIG_FIRST_MAX_MS. The page's own start frequency is never sent.
    const RIG_FIRST_SETTLE_MS = 1500;
    const RIG_FIRST_RETRY_MS = 1500;
    const RIG_FIRST_TRIES = 6;
    const RIG_FIRST_MAX_MS = 60000;
    const KEEP_ALIVE_MS = 30000;   // well below the shortest KiwiSDR inactivity limit (1 minute)

    const READ_VFO_CYCLE = ['current', 'A', 'B'];
    const WRITE_VFO_CYCLE = ['A', 'B'];

    const W = unsafeWindow;
    let A = null;                 // active SDR adapter
    let enabled = true;
    let menuIdToggle = null, menuIdReadVfo = null, menuIdWriteVfo = null, menuIdSwap = null;
    let readVfo = 'current';
    let writeVfo = 'A';
    let rigPollTimer = null;
    let sdrWatchTimer = null;
    let lastRigFreq = null, lastRigMode = null;
    let lastSetFreq = null, lastSetMode = null;
    let manualHoldUntil = 0;
    let pendingSend = null, sendTimer = null, lastSendTs = 0;
    let warnedNoConn = false;
    let keepAliveTs = 0;
    let sdrPrevFreq = null, sdrPrevMode = null;   // previous dial reading (6.5)
    let rigFirst = false, syncStartTs = 0, rigSeenTs = 0, rigOkTs = 0, rigPushTs = 0, rigPushes = 0;
    const warned = {};

    function log(...args) { console.log(SECOND ? '[RRXP-Sync 2nd VFO]' : '[RRXP-Sync]', ...args); }
    function warnOnce(key, ...args) { if (!warned[key]) { warned[key] = 1; log(...args); } }

    // -----------------------------------------------------------------
    // Persisted state + Tampermonkey menu
    // -----------------------------------------------------------------
    function loadPrefs() {
        try { enabled = GM_getValue('omnirig_sync_enabled', true); } catch (e) { enabled = true; }
        try { readVfo = GM_getValue('omnirig_read_vfo', 'current'); } catch (e) { readVfo = 'current'; }
        try { writeVfo = GM_getValue('omnirig_write_vfo', 'A'); } catch (e) { writeVfo = 'A'; }
    }
    function saveEnabled() { try { GM_setValue('omnirig_sync_enabled', enabled); } catch (e) { /* ignore */ } }
    function saveReadVfo() { try { GM_setValue('omnirig_read_vfo', readVfo); } catch (e) { /* ignore */ } }
    function saveWriteVfo() { try { GM_setValue('omnirig_write_vfo', writeVfo); } catch (e) { /* ignore */ } }

    function registerMenu() {
        try {
            if (typeof GM_registerMenuCommand !== 'function') return;
            const onoff = enabled ? '\u2705 Sync ON \u2013 click to disable' : '\u26D4 Sync OFF \u2013 click to enable';
            menuIdToggle = GM_registerMenuCommand(onoff, toggleEnabled, { id: menuIdToggle });
            menuIdReadVfo = GM_registerMenuCommand('\uD83D\uDCFB Read VFO (rig\u2192sdr): ' + readVfo.toUpperCase()
                + ' \u2013 click to change', cycleReadVfo, { id: menuIdReadVfo });
            menuIdWriteVfo = GM_registerMenuCommand('\u270F\uFE0F Write VFO (sdr\u2192rig): ' + writeVfo.toUpperCase()
                + ' \u2013 click to change', cycleWriteVfo, { id: menuIdWriteVfo });
            const swapTarget = (writeVfo.toUpperCase() === 'A') ? 'B' : 'A';
            menuIdSwap = GM_registerMenuCommand('\uD83D\uDD01 Swap A\u2194B (both) \u2013 go to VFO ' + swapTarget,
                swapBothVfo, { id: menuIdSwap });
            GM_registerMenuCommand('\uD83E\uDDEA Test: send current SDR freq to rig', () => {
                const s = getSdrState();
                if (s.freq == null) { log('TEST: could not read SDR freq'); return; }
                log('TEST: forcing send ->', s.freq, 'kHz', s.mode || '');
                sendToRig(s.freq, normMode(s.mode) || s.mode);
            });
        } catch (e) { /* ignore */ }
    }
    function toggleEnabled() {
        enabled = !enabled; saveEnabled();
        log('sync toggled', enabled ? 'ON' : 'OFF');
        if (enabled) startSync(); else stopSync();
        registerMenu();
    }
    function cycleReadVfo() {
        const i = READ_VFO_CYCLE.indexOf(readVfo);
        readVfo = READ_VFO_CYCLE[(i + 1) % READ_VFO_CYCLE.length]; saveReadVfo();
        sendConfigToBridge({ read_vfo: readVfo });
        lastSetFreq = lastSetMode = null; manualHoldUntil = 0;
        registerMenu();
    }
    function cycleWriteVfo() {
        const i = WRITE_VFO_CYCLE.indexOf(writeVfo);
        writeVfo = WRITE_VFO_CYCLE[(i + 1) % WRITE_VFO_CYCLE.length]; saveWriteVfo();
        sendConfigToBridge({ write_vfo: writeVfo });
        registerMenu();
    }
    function swapBothVfo() {
        const target = (writeVfo.toUpperCase() === 'A') ? 'B' : 'A';
        readVfo = target.toLowerCase(); writeVfo = target;
        saveReadVfo(); saveWriteVfo();
        sendConfigToBridge({ read_vfo: readVfo, write_vfo: writeVfo });
        lastSetFreq = lastSetMode = null; manualHoldUntil = 0;
        registerMenu();
    }
    function applyBridgeConfig(res) {
        let d = {};
        try { d = JSON.parse(res.responseText); } catch (e) { return; }
        let updated = false;
        if (d && d.read_vfo) { readVfo = String(d.read_vfo).toLowerCase(); saveReadVfo(); updated = true; }
        if (d && d.write_vfo) { writeVfo = String(d.write_vfo).toUpperCase(); saveWriteVfo(); updated = true; }
        if (updated) registerMenu();
    }
    function sendConfigToBridge(patch) {
        try {
            GM_xmlhttpRequest({
                method: 'POST', url: CONFIG_URL, headers: { 'Content-Type': 'application/json' },
                data: JSON.stringify(patch), timeout: 2000, onload: applyBridgeConfig,
                onerror: () => log('failed to set VFO config (bridge running?)'),
                ontimeout: () => log('set VFO config timed out'),
            });
        } catch (e) { log('config POST failed:', e); }
    }
    function fetchConfigFromBridge() {
        try {
            GM_xmlhttpRequest({ method: 'GET', url: CONFIG_URL, timeout: 2000, onload: applyBridgeConfig,
                onerror: () => {}, ontimeout: () => {} });
        } catch (e) { /* ignore */ }
    }

    // -----------------------------------------------------------------
    // Helpers
    // -----------------------------------------------------------------
    function normMode(m) {
        if (typeof m !== 'string') return null;
        m = m.toLowerCase();
        if (m.startsWith('cw')) return 'cw';
        if (m === 'amn' || m === 'sam' || m === 'sal' || m === 'sau' || m === 'sas') return 'am';
        if (m === 'fm' || m === 'nfm' || m === 'nbfm') return 'nbfm';
        return m;
    }
    // Rig mode -> SDR mode (6.6). SDR pages have no DIGI/RTTY modes and KiwiSDR falls back to
    // AM on a mode name it does not know. Rig "rtty" is RTTY-L, "rtty-r" is RTTY-U.
    const RIG_TO_SDR = {
        'data-u': 'usb', 'digi-u': 'usb', 'digu': 'usb', 'pkt-u': 'usb', 'pktusb': 'usb', 'rtty-u': 'usb', 'rtty-r': 'usb', 'rttyr': 'usb',
        'data-l': 'lsb', 'digi-l': 'lsb', 'digl': 'lsb', 'pkt-l': 'lsb', 'pktlsb': 'lsb', 'rtty-l': 'lsb', 'rtty': 'lsb',
        'cw-r': 'cw', 'cwr': 'cw', 'cwu': 'cw', 'fm': 'nbfm',
    };
    function rigToSdrMode(m) { m = String(m).toLowerCase(); return RIG_TO_SDR[m] || m; }
    function tol() { return (A && A.tol) || FREQ_TOL_KHZ; }
    function nearlyEqual(a, b) { return a != null && b != null && Math.abs(a - b) <= tol(); }
    function okNum(v) { return typeof v === 'number' && isFinite(v) && v > 0; }
    function tryCall(fn) {
        try { if (typeof fn === 'function') { const v = fn(); return okNum(v) ? v : null; } } catch (e) { /* ignore */ }
        return null;
    }
    // Page variable, also when declared with let/const at top level (not on window).
    function pageVar(name) {
        try { if (name in W) return W[name]; } catch (e) { /* ignore */ }
        try { return W.eval(name); } catch (e) { return undefined; }
    }

    // -----------------------------------------------------------------
    // SDR adapters: detect / read / write
    // -----------------------------------------------------------------
    const KIWI = {
        name: 'KiwiSDR / Web-888',
        detect() {
            try {
                if (typeof W.tune !== 'function') return false;
                return (typeof W.kiwi === 'object' && W.kiwi) || !!document.querySelector('#id-kiwi-container, #id-kiwi-body')
                    || okNum(W.freq_car_Hz) || typeof W.ext_get_freq === 'function';
            } catch (e) { return false; }
        },
        read() {
            let freqKhz = null, mode = null;
            try {
                if (okNum(W.freq_car_Hz)) freqKhz = W.freq_car_Hz / 1000;
                else if (okNum(W.freq_displayed_Hz)) freqKhz = W.freq_displayed_Hz / 1000;
                else if (okNum(W.freq_displayed_kHz)) freqKhz = W.freq_displayed_kHz;
                else {
                    let v = tryCall(W.ext_get_freq_kHz);
                    if (v == null) { v = tryCall(W.ext_get_freq); if (v != null) v = v / 1000; }
                    if (v == null) { v = tryCall(W.ext_get_carrier_freq); if (v != null) v = v / 1000; }
                    if (v != null) freqKhz = v;
                }
            } catch (e) { /* ignore */ }
            try {
                if (typeof W.cur_mode === 'string' && W.cur_mode) mode = W.cur_mode;
                else if (typeof W.ext_get_mode === 'function') { const m = W.ext_get_mode(); if (typeof m === 'string' && m) mode = m; }
            } catch (e) { /* ignore */ }
            return { freq: freqKhz, mode: mode };
        },
        write(freqKhz, mode) {
            const z = (typeof W.zoom === 'number') ? W.zoom : undefined;
            if (z === undefined) W.tune(freqKhz, mode); else W.tune(freqKhz, mode, z);
        },
        // What the page itself sends when the user closes its "Inactivity timeout in one
        // minute" panel. Does not touch the dial, nor the 24-hour limit per IP address.
        keepAlive() { if (typeof W.msg_send === 'function') W.msg_send('SET inactivity_ack'); },
    };

    // Classic PA3FWM WebSDR (Twente type, port 8901): frequency in kHz via
    // setfreqif()/setfreq(), mode via set_mode(). The frequency is read from
    // nominalfreq() or the frequency input field.
    const WEBSDR = {
        name: 'WebSDR',
        tol: 0.06,
        field() {
            try {
                return (document.freqform && document.freqform.frequency)
                    || document.querySelector('input[name="frequency"], input#frequency, input#freq');
            } catch (e) { return null; }
        },
        detect() {
            try {
                if (typeof W.tune === 'function' && (typeof W.kiwi === 'object' || okNum(W.freq_car_Hz))) return false;
                const setter = typeof W.setfreqif === 'function' || typeof W.setfreq === 'function';
                const moder = typeof W.set_mode === 'function' || typeof W.setmode === 'function';
                return setter && (moder || !!this.field());
            } catch (e) { return false; }
        },
        read() {
            let f = null, mode = null;
            try {
                f = tryCall(W.nominalfreq);
                if (f == null) {
                    const el = this.field();
                    const v = el ? parseFloat(String(el.value).replace(',', '.')) : NaN;
                    if (okNum(v)) f = v;
                }
                if (f == null) { const v = pageVar('freq'); if (okNum(v)) f = v > 1e5 ? v / 1000 : v; }
            } catch (e) { /* ignore */ }
            try {
                for (const n of ['mode', 'curmode', 'current_mode', 'modulation']) {
                    const v = pageVar(n);
                    if (typeof v === 'string' && /^(usb|lsb|cw|am|fm|sam|amsync)$/i.test(v)) { mode = v.toLowerCase(); break; }
                }
            } catch (e) { /* ignore */ }
            if (f != null && f > 1e5) f = f / 1000;          // Hz -> kHz on some installations
            return { freq: f, mode: mode };
        },
        write(freqKhz, mode) {
            const wm = { nbfm: 'fm', fm: 'fm', cw: 'cw', am: 'am', lsb: 'lsb', usb: 'usb' }[mode];
            if (wm) {
                const cur = this.read().mode;
                if (cur !== wm) {
                    try {
                        if (typeof W.set_mode === 'function') W.set_mode(wm);
                        else if (typeof W.setmode === 'function') W.setmode(wm);
                    } catch (e) { warnOnce('ws-mode', 'WebSDR: mode change failed:', e); }
                }
            }
            const s = (Math.round(freqKhz * 100) / 100).toString();
            if (typeof W.setfreqif === 'function') W.setfreqif(s);
            else W.setfreq(parseFloat(s));
        },
    };

    // OpenWebRX / OpenWebRX+: tuning only inside the band of the current profile.
    const OWRX = {
        name: 'OpenWebRX',
        panel() {
            try {
                const $ = W.jQuery || W.$;
                if (!$) return null;
                const p = $('#openwebrx-panel-receiver');
                if (!p.length || typeof p.demodulatorPanel !== 'function') return null;
                return p.demodulatorPanel();
            } catch (e) { return null; }
        },
        detect() { const dp = this.panel(); return !!(dp && dp.getDemodulator && dp.getDemodulator()); },
        read() {
            try {
                const d = this.panel().getDemodulator(), c = pageVar('center_freq');
                if (!d || !okNum(c)) return { freq: null, mode: null };
                return { freq: (c + d.get_offset_frequency()) / 1000, mode: d.get_modulation() };
            } catch (e) { return { freq: null, mode: null }; }
        },
        write(freqKhz, mode) {
            const dp = this.panel(), d = dp && dp.getDemodulator(), c = pageVar('center_freq');
            if (!d || !okNum(c)) return;
            const hz = Math.round(freqKhz * 1000);
            const bw = pageVar('bandwidth');
            if (okNum(bw) && Math.abs(hz - c) > bw / 2) {
                warnOnce('owrx-range-' + Math.round(freqKhz), 'OpenWebRX:', freqKhz, 'kHz is outside the current profile ('
                    + ((c - bw / 2) / 1e6).toFixed(3) + '-' + ((c + bw / 2) / 1e6).toFixed(3) + ' MHz) - choose the band profile on the page');
            } else {
                d.set_offset_frequency(hz - c);
            }
            if (mode) {
                const om = (mode === 'nbfm' || mode === 'fm') ? 'nfm' : mode;
                try { if (normMode(d.get_modulation()) !== normMode(om)) dp.setMode(om); } catch (e) { /* ignore */ }
            }
        },
    };

    // UberSDR. The page title shows the frequency in MHz with 3 decimals
    // ("UberSDR - 18.098 MHz USB" = 1 kHz resolution), so the tolerance is
    // 1 kHz: a finer tolerance made the script see its own tuning as a
    // manual change and loop rig <-> UberSDR. UberSDR limits tune requests
    // per listener, so writes are debounced (only after the dial has been
    // still for UBER_SETTLE_MS, at most one per UBER_MIN_GAP_MS) and paused
    // for UBER_BACKOFF_MS when the page reports "Rate limit exceeded".
    const UBER_SETTLE_MS = 400, UBER_MIN_GAP_MS = 1000, UBER_BACKOFF_MS = 15000;
    const UBER = {
        name: 'UberSDR',
        tol: 1.0,
        pending: null, timer: null, lastWrite: 0, backoffUntil: 0, fn: null, sentHz: null,
        detect() {
            try {
                return /ubersdr/i.test(document.title) || /ubersdr/i.test(location.hostname)
                    || !!document.querySelector('meta[content*="UberSDR" i], link[href*="ubersdr" i]');
            } catch (e) { return false; }
        },
        read() {
            const m = /([\d.]+)\s*MHz\s+([A-Za-z]+)/.exec(document.title || '');
            if (m) return { freq: parseFloat(m[1]) * 1000, mode: m[2].toLowerCase() };
            try {
                const q = new URLSearchParams(location.search), f = parseFloat(q.get('freq'));
                if (okNum(f)) return { freq: f / 1000, mode: (q.get('mode') || '').toLowerCase() || null };
            } catch (e) { /* ignore */ }
            return { freq: null, mode: null };
        },
        rateLimited() {
            try {
                const t = document.body ? document.body.innerText : '';
                return /rate limit exceeded/i.test(t);
            } catch (e) { return false; }
        },
        tuneFn() {
            if (this.fn && typeof W[this.fn] === 'function') return this.fn;
            // 'tune' is not used: on UberSDR it may (re)open the connection
            this.fn = ['setFrequency', 'tuneToFrequency', 'setFreq', 'tuneFrequency']
                .find(n => typeof W[n] === 'function') || null;
            if (this.fn) log('UberSDR: tuning with', this.fn + '()');
            return this.fn;
        },
        write(freqKhz, mode) {
            this.pending = { freqKhz, mode };
            clearTimeout(this.timer);
            this.timer = setTimeout(() => this.flush(), UBER_SETTLE_MS);
        },
        flush() {
            this.timer = null;
            const p = this.pending;
            if (!p) return;
            const now = Date.now();
            if (this.rateLimited() && now >= this.backoffUntil - UBER_BACKOFF_MS) {
                this.backoffUntil = now + UBER_BACKOFF_MS;
                log('UberSDR reports rate limit - rig -> UberSDR paused', UBER_BACKOFF_MS / 1000, 's');
            }
            const wait = Math.max(this.backoffUntil - now, this.lastWrite + UBER_MIN_GAP_MS - now);
            if (wait > 0) { this.timer = setTimeout(() => this.flush(), wait); return; }
            this.pending = null;
            const fn = this.tuneFn();
            if (!fn) {
                warnOnce('uber-nowrite', 'UberSDR: no tuning function found on this page - UberSDR\u2192rig works, '
                    + 'rig\u2192UberSDR not. Reopen the receiver to follow the rig frequency.');
                return;
            }
            // compare with what was sent last (exact Hz), not with the title (1 kHz steps)
            const hz = Math.round(p.freqKhz * 1000), cur = this.read();
            const um = { nbfm: 'nfm', fm: 'nfm', cw: 'cwu', am: 'am', lsb: 'lsb', usb: 'usb' }[p.mode] || p.mode;
            const titleOk = cur.freq != null && Math.abs(cur.freq - p.freqKhz) <= this.tol;
            if (hz === this.sentHz && titleOk && normMode(cur.mode) === normMode(um)) return;
            this.lastWrite = now;
            try { W[fn](hz); } catch (e) { log('UberSDR tune failed:', e); return; }
            this.sentHz = hz;
            if (um && normMode(cur.mode) !== normMode(um)) {
                for (const mf of ['setMode', 'changeMode', 'selectMode']) {
                    if (typeof W[mf] === 'function') { try { W[mf](um); } catch (e) { /* ignore */ } break; }
                }
            }
        },
    };

    const ADAPTERS = [UBER, OWRX, WEBSDR, KIWI];

    function getSdrState() {
        if (!A) return { freq: null, mode: null };
        const s = A.read();
        if (okNum(s.freq)) return { freq: Math.round(s.freq * 1000) / 1000, mode: s.mode };
        return { freq: null, mode: s.mode };
    }

    // -----------------------------------------------------------------
    // RIG -> SDR
    // -----------------------------------------------------------------
    function applyTune(freqKhz, mode) {
        if (!enabled || !A || !okNum(freqKhz)) return;
        if (Date.now() < manualHoldUntil) return;
        mode = rigToSdrMode(mode);
        lastRigFreq = freqKhz; lastRigMode = mode;
        if (rigFirst) {                                // watchSdr() tunes the SDR until it is there
            if (!rigSeenTs) {
                rigSeenTs = Date.now();
                log('rig first: tuning', A.name, 'to', freqKhz, 'kHz', mode, '(repeated until the SDR shows it)');
            }
            return;
        }
        if (lastSetFreq != null && Math.abs(freqKhz - lastSetFreq) < 0.0005
            && normMode(mode) === normMode(lastSetMode)) return;
        try {
            A.write(freqKhz, mode);
            lastSetFreq = freqKhz; lastSetMode = mode;
        } catch (e) { log('error tuning', A.name + ':', e); }
    }

    // -----------------------------------------------------------------
    // SDR -> RIG (throttled, trailing edge)
    // -----------------------------------------------------------------
    function sendToRig(freqKhz, mode) {
        if (!okNum(freqKhz)) { warnOnce('nan-send', 'not sent to rig: no valid SDR frequency (' + freqKhz + ')'); return; }
        pendingSend = SECOND ? { freq_khz: freqKhz } : { freq_khz: freqKhz, mode: mode };
        if (sendTimer !== null) return;
        const wait = Math.max(0, SEND_THROTTLE_MS - (Date.now() - lastSendTs));
        sendTimer = setTimeout(flushSend, wait);
    }
    function flushSend() {
        sendTimer = null;
        if (!pendingSend || !enabled) return;
        const payload = pendingSend; pendingSend = null; lastSendTs = Date.now();
        try {
            GM_xmlhttpRequest({
                method: 'POST', url: SET_URL, headers: { 'Content-Type': 'application/json' },
                data: JSON.stringify(payload), timeout: 2000,
                onload: () => log('-> rig', payload.freq_khz, 'kHz', payload.mode || '', '(VFO ' + writeVfo.toUpperCase() + ')'),
                onerror: () => log('failed to send to rig (bridge running?)'),
                ontimeout: () => log('send to rig timed out'),
            });
        } catch (e) { log('POST failed:', e); }
    }
    function watchSdr() {
        if (!enabled || !A) return;
        if (A.pending || A.timer) return;          // own write still on its way (UberSDR)
        const s = getSdrState();
        if (rigFirst) {
            const now = Date.now();
            let done = now - syncStartTs >= RIG_FIRST_MAX_MS, why = 'timeout';
            if (!done && lastRigFreq != null && s.freq != null) {     // dial readable = page ready
                // 6.6: the mode must match too; a page without a readable mode gets it written once
                const modeOk = s.mode != null ? normMode(s.mode) === normMode(lastRigMode) : rigPushes > 0;
                if (nearlyEqual(s.freq, lastRigFreq) && modeOk) {
                    if (!rigOkTs) rigOkTs = now;
                    if (now - rigOkTs >= RIG_FIRST_SETTLE_MS) { done = true; why = 'SDR on the rig frequency and mode'; }
                } else {
                    rigOkTs = 0;
                    if (rigPushes >= RIG_FIRST_TRIES) { done = true; why = 'SDR did not take ' + lastRigFreq + ' kHz ' + lastRigMode; }
                    else if (now - rigPushTs >= RIG_FIRST_RETRY_MS) {
                        rigPushTs = now; rigPushes++;
                        try {
                            A.write(lastRigFreq, lastRigMode);
                            lastSetFreq = lastRigFreq; lastSetMode = lastRigMode;
                        } catch (e) { log('error tuning', A.name + ':', e); }
                    }
                }
            }
            if (!done) return;
            rigFirst = false;
            lastSetFreq = s.freq; lastSetMode = s.mode;    // baseline: not a manual tune
            sdrPrevFreq = s.freq; sdrPrevMode = s.mode;
            log('SDR -> rig active (' + why + ') - dial', s.freq, 'kHz', s.mode || '');
            return;
        }
        if (s.freq == null) return;
        // only a dial that really moved is a manual tune: an SDR that cannot follow the rig
        // (frequency out of its range) keeps its dial and must not be sent back to the rig
        const moved = sdrPrevFreq != null && (!nearlyEqual(s.freq, sdrPrevFreq)
            || (s.mode != null && normMode(s.mode) !== normMode(sdrPrevMode)));
        sdrPrevFreq = s.freq; sdrPrevMode = s.mode;
        if (lastSetFreq == null) { lastSetFreq = s.freq; lastSetMode = s.mode; return; }   // first readable dial: baseline
        if (!moved) return;
        // mode unknown on this page: only the frequency counts
        const modeChanged = s.mode != null && normMode(s.mode) !== normMode(lastSetMode);
        if (nearlyEqual(s.freq, lastSetFreq) && !modeChanged) return;
        manualHoldUntil = Date.now() + MANUAL_HOLD_MS;
        lastSetFreq = s.freq;
        if (s.mode != null) lastSetMode = s.mode;
        log('manual SDR tune detected ->', s.freq, 'kHz', s.mode || '');
        sendToRig(s.freq, s.mode != null ? (normMode(s.mode) || s.mode) : undefined);
    }
    // KiwiSDR / Web-888 (6.7): only on request of the engine ([sdr] keep_alive = yes), which
    // repeats it in every rig poll: ends when the engine stops, the sync is off or the page closes
    function keepAlive() {
        if (!enabled || !A || !A.keepAlive || Date.now() - keepAliveTs < KEEP_ALIVE_MS) return;
        keepAliveTs = Date.now();
        try { A.keepAlive(); warnOnce('keep-alive', 'keep-alive on: no inactivity timeout on this', A.name); }
        catch (e) { warnOnce('keep-alive-err', 'keep-alive failed:', e); }
    }
    function pollRig() {
        if (!enabled) return;
        try {
            GM_xmlhttpRequest({
                method: 'GET', url: GET_URL, timeout: 2000,
                onload: (res) => {
                    warnedNoConn = false;
                    let data;
                    try { data = JSON.parse(res.responseText); } catch (e) { return; }
                    if (typeof data.freq_khz === 'number' && typeof data.mode === 'string') applyTune(data.freq_khz, data.mode);
                    if (data.sdr_keep_alive === true) keepAlive();
                },
                onerror: () => { if (!warnedNoConn) { log('bridge unreachable at', GET_URL, '- is RRXP communicator running?'); warnedNoConn = true; } },
                ontimeout: () => { if (!warnedNoConn) { log('bridge timed out'); warnedNoConn = true; } },
            });
        } catch (e) {
            if (!warnedNoConn) { log('GM_xmlhttpRequest failed (@grant/@connect set?):', e); warnedNoConn = true; }
        }
    }

    function startSync() {
        if (!enabled || !A) return;
        const s = getSdrState();
        log('SDR self-test (' + A.name + ') -> freq:', s.freq, 'kHz  mode:', s.mode, s.freq == null ? '(!! could not read dial)' : '(OK)');
        lastSetFreq = s.freq; lastSetMode = s.mode;   // page start state is not a manual tune
        rigFirst = true; syncStartTs = Date.now(); rigSeenTs = rigOkTs = rigPushTs = rigPushes = 0;
        fetchConfigFromBridge();
        if (rigPollTimer === null) { pollRig(); rigPollTimer = setInterval(pollRig, RIG_POLL_MS); }
        if (sdrWatchTimer === null) sdrWatchTimer = setInterval(watchSdr, SDR_WATCH_MS);
        log('bidirectional sync running (rig<->' + A.name + '), read VFO =', readVfo.toUpperCase(), 'write VFO =', writeVfo.toUpperCase());
    }
    function stopSync() {
        if (rigPollTimer !== null) { clearInterval(rigPollTimer); rigPollTimer = null; }
        if (sdrWatchTimer !== null) { clearInterval(sdrWatchTimer); sdrWatchTimer = null; }
        if (sendTimer !== null) { clearTimeout(sendTimer); sendTimer = null; }
        pendingSend = null;
        lastRigFreq = lastRigMode = lastSetFreq = lastSetMode = null;
        manualHoldUntil = 0;
    }
    function waitForSdrThenStart() {
        const start = Date.now();
        const timer = setInterval(() => {
            const found = ADAPTERS.find(a => { try { return a.detect(); } catch (e) { return false; } });
            if (found) {
                clearInterval(timer);
                A = found;
                log(A.name, 'UI detected on', location.host, '- sync is', enabled ? 'ON' : 'OFF');
                registerMenu();
                if (enabled) startSync();
            } else if (Date.now() - start > DETECT_TIMEOUT_MS) {
                clearInterval(timer);
                log('no supported SDR page detected on', location.host);
            }
        }, DETECT_INTERVAL_MS);
    }

    loadPrefs();
    waitForSdrThenStart();
})();
