/*
 * Copyright (c) 2016 Bert De Jonghe ON1BEJ <on1bej@gmail.com>
 *
 * This program is free software: you can redistribute it and/or modify
 * it under the terms of the GNU Affero General Public License as
 * published by the Free Software Foundation, either version 3 of the
 * License, or (at your option) any later version.
 *
 * This program is distributed in the hope that it will be useful,
 * but WITHOUT ANY WARRANTY; without even the implied warranty of
 * MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the
 * GNU Affero General Public License for more details.
 *
 * RRXP Communicator integration, release 1.2.3:
 * - RFC 6455 subprotocol rrxp-cat-v1 on /proxy
 * - reconnect with bounded exponential backoff
 * - queue preservation for independent workers in 25+ user deployments
 */

"use strict";

const CAT_DEFAULT_URL = "ws://127.0.0.1:4531/proxy";
const CAT_SUBPROTOCOL = "rrxp-cat-v1";
const CAT_POLL_MS = 1000;
const CAT_IDLE_POLL_DELAY_MS = 500;
const CAT_QUEUE_LIMIT = 128;
const CAT_RECONNECT_MAX_MS = 10000;

let catws;
let catwsUrl = CAT_DEFAULT_URL;
let catLabel = "sdr";
let catwsLast = { ts: Date.now() + 15000, msg: { msg: "", numcmd: 0, prio: 2 } };
let catBusy = false;
let configured = false;
let shuttingDown = false;
let openedOnce = false;
let reconnectAttempt = 0;
let reconnectTimer;
let pollTimer;

let mq0 = [];
let mq2 = [];
let trxMode;
let trxFreq;

onmessage = workerRx;

function postStatus(state, detail) {
  postMessage({ cmd: "cat_status", data: state, detail: detail || "", label: catLabel });
}

function commandCount(text) {
  return String(text || "").split(/\r?\n/).filter(Boolean).length;
}

function boundQueues() {
  while (mq2.length > CAT_QUEUE_LIMIT) mq2.shift();
  while (mq0.length > CAT_QUEUE_LIMIT) {
    const idx = mq0.findIndex(m => m.prio !== 0);
    if (idx >= 0) mq0.splice(idx, 1);
    else mq0.shift();
  }
}

function queueMsg(input, front) {
  if (!input || typeof input.msg !== "string" || !input.msg.length) {
    console.log("queueMsg -- empty CAT message");
    return;
  }

  const m = Object.assign({}, input);
  m.prio = Number.isInteger(m.prio) ? m.prio : 1;
  m.ts_inq = Date.now();
  m.numcmd = commandCount(m.msg);
  if (!m.numcmd) return;

  switch (m.prio) {
    case 0: // every entry must be processed
      if (front) mq0.unshift(m); else mq0.push(m);
      mq2 = [];
      break;
    case 1: // retain the newest non-mandatory write after the last prio-0 item
      for (let d = mq0.pop(); d; d = mq0.pop()) {
        if (d.prio === 0) {
          mq0.push(d);
          break;
        }
      }
      if (front) mq0.unshift(m); else mq0.push(m);
      mq2 = [];
      break;
    case 2: // background poll; only when the write queue is empty
      if (mq0.length) break;
      mq2 = mq2.filter(d => d.msg !== m.msg);
      if (front) mq2.unshift(m); else mq2.push(m);
      break;
    default:
      return;
  }

  boundQueues();
  if (!catBusy) catwsSendNext();
}

function validWsUrl(value) {
  return typeof value === "string" && /^wss?:\/\/[A-Za-z0-9_.:\[\]-]+(?:\/[^\s]*)?$/.test(value);
}

function configure(data) {
  const nextUrl = validWsUrl(data.url) ? data.url : CAT_DEFAULT_URL;
  const changed = nextUrl !== catwsUrl;
  catwsUrl = nextUrl;
  catLabel = String(data.label || catLabel).replace(/[^A-Za-z0-9_.-]/g, "").slice(0, 32) || "sdr";
  configured = true;
  if (changed && catws) {
    catws.onclose = null;
    catws.close(1000, "reconfigure");
    catws = undefined;
  }
  if (!catws || catws.readyState === WebSocket.CLOSED) openCatws();
}

function workerRx(ev) {
  const data = ev.data;
  if (data && data.type === "configure") {
    configure(data);
    return;
  }
  if (data && data.type === "shutdown") {
    shuttingDown = true;
    clearTimeout(reconnectTimer);
    clearInterval(pollTimer);
    if (catws) {
      catws.onclose = null;
      catws.close(1000, "shutdown");
    }
    close();
    return;
  }
  queueMsg(data, false);
}

function catwsSendNext() {
  if (!catws || catws.readyState !== WebSocket.OPEN) {
    catBusy = false;
    return;
  }

  catBusy = true;
  const now = Date.now();
  let msg = mq0.shift();
  if (!msg && now > catwsLast.ts + CAT_IDLE_POLL_DELAY_MS) {
    msg = mq2.shift();
  } else if (msg) {
    catwsLast.ts = now;
  }

  if (!msg) {
    catBusy = false;
    return;
  }

  catwsLast.msg = msg;
  try {
    catws.send(msg.msg);
  } catch (err) {
    queueMsg(msg, true);
    catBusy = false;
    console.log("CAT send failed", err);
  }
}

function catSyncWithTrx() {
  queueMsg({ msg: ";f\n;m\n", prio: 2 }, false);
}

function arrayBufferToString(buf) {
  return new TextDecoder().decode(new Uint8Array(buf));
}

function onCatwsOpened() {
  reconnectAttempt = 0;
  catBusy = false;
  if (!openedOnce) {
    openedOnce = true;
    postMessage("CAT-WebSocket opened");
  } else {
    postStatus("connected", "reconnected");
  }
  if (!pollTimer) pollTimer = setInterval(catSyncWithTrx, CAT_POLL_MS);
  catwsSendNext();
}

function parseExtendedReply(line) {
  const rprtidx = line.indexOf("RPRT ");
  if (rprtidx === -1 || !catwsLast.msg.numcmd) return;

  catwsLast.msg.numcmd--;
  if (line.substring(rprtidx, rprtidx + 6) !== "RPRT 0") return;

  const fields = line.split(";");
  const command = (fields[0] || "").split(":");
  const name = command[0];
  const value = (command.slice(1).join(":") || "").trim();

  switch (name) {
    case "set_freq":
      if (catwsLast.msg.msg.includes(";F")) trxFreq = value;
      break;
    case "set_mode":
      if (catwsLast.msg.msg.includes(";M")) trxMode = value.split(" ")[0].trim();
      break;
    case "get_freq": {
      if (!catwsLast.msg.msg.includes(";f") || fields.length < 2) break;
      const frequency = fields[1].split(":").slice(1).join(":").trim();
      if (trxFreq !== frequency) {
        trxFreq = frequency;
        postMessage({ cmd: name, data: Number(frequency) / 1000.0 });
      }
      break;
    }
    case "get_mode": {
      if (!catwsLast.msg.msg.includes(";m") || fields.length < 2) break;
      const mode = fields[1].split(":").slice(1).join(":").trim();
      if (trxMode !== mode) {
        trxMode = mode;
        postMessage({ cmd: name, data: mode });
      }
      break;
    }
    default:
      break;
  }
}

function onCatwsRecv(event) {
  let text = event.data;
  if (text instanceof ArrayBuffer) text = arrayBufferToString(text);
  String(text).split("\n").forEach(parseExtendedReply);
  if (!catwsLast.msg.numcmd) catwsSendNext();
}

function scheduleReconnect(reason) {
  if (shuttingDown || reconnectTimer) return;
  const wait = Math.min(CAT_RECONNECT_MAX_MS, 500 * Math.pow(2, reconnectAttempt++));
  postStatus("reconnecting", `${reason || "closed"}; retry in ${wait} ms`);
  reconnectTimer = setTimeout(() => {
    reconnectTimer = undefined;
    openCatws();
  }, wait);
}

function onCatClose(event) {
  const pending = catwsLast.msg;
  catws = undefined;
  catBusy = false;
  if (pending && pending.numcmd > 0 && pending.prio !== 2) queueMsg(pending, true);
  catwsLast.msg = { msg: "", numcmd: 0, prio: 2 };
  scheduleReconnect(event && event.code ? `closed (${event.code})` : "closed");
}

function openCatws() {
  if (shuttingDown || (catws && (catws.readyState === WebSocket.OPEN || catws.readyState === WebSocket.CONNECTING))) return;
  try {
    catws = new WebSocket(catwsUrl, CAT_SUBPROTOCOL);
    catws.onopen = onCatwsOpened;
    catws.onmessage = onCatwsRecv;
    catws.onclose = onCatClose;
    catws.onerror = function() { postStatus("error", "WebSocket transport error"); };
    catws.binaryType = "arraybuffer";
  } catch (err) {
    catws = undefined;
    scheduleReconnect(String(err));
  }
}

// rrx.js configures the URL and label immediately. The short fallback
// keeps this worker compatible with the earlier frontend that sent CAT commands
// without a configuration message.
setTimeout(function() {
  if (!configured) openCatws();
}, 100);
