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
 * MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
 * GNU Affero General Public License for more details.
 *
 * You should have received a copy of the GNU Affero General Public License
 * along with this program.  If not, see <http://www.gnu.org/licenses/>.
 *
 */

"use strict";
////////////////////////////////
// GLOBALS

// var client_id = "%[CLIENT_ID]";
var ctlws = void 0;
var dsp_config = void 0;
var catworker = undefined;

var sdsp = 0;
var dsp_max = 0;
var srtt = 0;

var vfos = {
  'vfo-a': void 0,
  'vfo-b': void 0
};
var active_vfos = [];
var enabled_vfos = ['vfo-a'];

// LSB >< USB -- CF & BW
// min =  300
// max = 3000
// CF = Pitch
// 2700 Hz 300..3000 -- 1650
// 2000 Hz 650..2650 -- 1650
//  500 Hz -- CF +/- 250 with CF = 450..650
//  250 Hz
// (150 Hz)
//  100 Hz
//   60 Hz

var chatbackground = void 0;

////////////////////////////////////////////////////////////////////////////////////////
// smeter
////////////////////////////////

// https://developer.mozilla.org/en-US/docs/Web/JavaScript/Reference/Statements/let

var Smeter;
{
  let privdat = {};

  Smeter = function Smeter(vfo)
  {
    privdat.vfo = vfo;
    privdat.canvas = document.getElementById('smeter-scale-' + vfo);
    privdat.ctx = privdat.canvas.getContext("2d");

    privdat.width = document.getElementById(vfo).getBoundingClientRect().width * 0.75;

    privdat.SMETER_SCALE_HEIGHT = 27;
    privdat.SMETER_ZERO = 127; // -127 dBm == S0
    privdat.SMETER_MAX = 3.4;

    privdat.dbm = 0; //-SMETER_ZERO;

    // 6 dB / S-unit
    privdat.bars = {
      dBm: [-121, -109, -97, -85, -73, -63, -53, -33, -13],
      text: ['S1', 'S3', 'S5', 'S7', 'S9', '+10', '+20', '+40', '+60']
    };

    privdat.dBm_to_x = function(dBm)
    {
      dBm += privdat.SMETER_ZERO;

      //if ( dBm < 0 )
      //  dBm = 0;

      return Math.round(dBm / (privdat.SMETER_MAX + privdat.SMETER_ZERO) * privdat.ctx.canvas.width);
    }

    privdat.line_stroke = function(ctx, vert, linew, color, x1, y1, x2, y2)
    {
      let w = vert ? linew : x2 - x1 + 1;
      let h = vert ? y2 - y1 + 1 : linew;
      let x = x1 - (vert ? linew / 2 : 0);
      let y = y1 - (vert ? 0 : linew / 2);
      ctx.fillStyle = color;
      ctx.fillRect(x, y, w, h);
    }

    privdat.display = function()
    {
      if (privdat.dbm == 0)
      {
        document.getElementById('smeter-dbm-' + privdat.vfo).innerHTML = '???';
        return;
      }

      let x = privdat.dBm_to_x(privdat.dbm);
      let y = privdat.SMETER_SCALE_HEIGHT - 8;

      privdat.ctx.globalAlpha = 1;
      privdat.line_stroke(privdat.ctx, 0, 5, "lime", 0, y, x, y);
      privdat.line_stroke(privdat.ctx, 0, 5, "black", x, y, privdat.width, y);

      let dbm = ('         ' + privdat.dbm.toFixed(2)).slice(-7);
      document.getElementById('smeter-dbm-' + privdat.vfo).innerHTML = dbm.replace(/ /g, '&nbsp;');
    }
  }

  Smeter.prototype.display = function()
  {
    privdat.display();
  }

  Smeter.prototype.init = function()
  {
    let w = document.getElementById(privdat.vfo).getBoundingClientRect().width * 0.75;
    let h = privdat.SMETER_SCALE_HEIGHT;
    let y = h - 8;

    privdat.ctx.canvas.width = w;
    privdat.ctx.canvas.height = h;
    privdat.ctx.fillStyle = "gray";
    privdat.ctx.globalAlpha = 1;
    privdat.ctx.fillRect(0, 0, w, h);

    privdat.ctx.font = "10px sans-serif";
    privdat.ctx.textBaseline = "middle";
    privdat.ctx.textAlign = "center";
    privdat.ctx.fillStyle = "white";

    for (let i = 0; i < privdat.bars.text.length; i++)
    {
      let x = privdat.dBm_to_x(privdat.bars.dBm[i]);
      privdat.line_stroke(privdat.ctx, 1, 3, "white", x, y - 8, x, y + 8);
      privdat.ctx.fillText(privdat.bars.text[i], x, y - 14);
    }

    privdat.line_stroke(privdat.ctx, 0, 5, "black", 0, y, w, y);
    setInterval(function()
    {
      privdat.display();
    }, 250);
  }

  Smeter.prototype.set = function(dbm)
  {
    privdat.dbm = dbm;
  }
}

////////////////////////////////////////////////////////////////////////////////////////

function line_stroke(ctx, vert, linew, color, x1, y1, x2, y2)
{
  let w = vert ? linew : x2 - x1 + 1;
  let h = vert ? y2 - y1 + 1 : linew;
  let x = x1 - (vert ? linew / 2 : 0);
  let y = y1 - (vert ? 0 : linew / 2);
  ctx.fillStyle = color;
  ctx.fillRect(x, y, w, h);
}

////////////////////////////////////////////////////////////////////////////////////////

var BPF;
{
  let privdat = {};

  BPF = function(vfo)
  {
    privdat.vfo = vfo;

    privdat.canvas = document.getElementById('bpf-scale-' + vfo);
    privdat.ctx = privdat.canvas.getContext("2d");

    privdat.ctx.fillStyle = "gray";
    privdat.ctx.globalAlpha = 1;
    privdat.ctx.fillRect(0, 0, privdat.canvas.width, privdat.canvas.height);

    line_stroke(privdat.ctx, 0, 2, "white", 0, privdat.canvas.height - 5, privdat.canvas.width, privdat.canvas.height - 5);
    line_stroke(privdat.ctx, 1, 2, "white", privdat.canvas.width / 2, 0, privdat.canvas.width / 2, privdat.canvas.height);
  }

  BPF.prototype.draw_envelope = function(low_cut, high_cut)
  {
    let att_w = 2;
    let h1 = 17;
    let h2 = 5;

    let w = 7000;

    let color = "#ffff00"; // 'yellow';

    // convert to x/y coordinates
    // -5000 = 0 .. +5000 = privdat.ctx.width

    let f2x = function(f)
    {
      return Math.round(privdat.canvas.width * (f + w / 2) / w);
    }

    if (low_cut < -w / 2)
      low_cut = -w / 2;
    if (low_cut > w / 2)
      low_cut = w / 2;

    if (high_cut < -w / 2)
      high_cut = -w / 2;
    if (high_cut > w / 2)
      high_cut = w / 2;

    //divlog("BPF " + low_cut + " " + high_cut);

    let x0 = f2x(low_cut);
    let x3 = f2x(high_cut);

    let x1 = x0 + att_w;
    let x2 = x3 - att_w;

    if (x1 > x2)
    {
      x1 = Math.round((x0 + x3) / 2);
      x2 = x1;
    }

    let y0 = privdat.canvas.height - 5;
    let y1 = 5;


    privdat.ctx.fillStyle = "gray";
    privdat.ctx.globalAlpha = 1;
    privdat.ctx.fillRect(0, 0, privdat.canvas.width, privdat.canvas.height);
    line_stroke(privdat.ctx, 0, 2, "white", 0, privdat.canvas.height - 5, privdat.canvas.width, privdat.canvas.height - 5);
    line_stroke(privdat.ctx, 1, 2, "white", privdat.canvas.width / 2, 0, privdat.canvas.width / 2, privdat.canvas.height);

    privdat.ctx.lineWidth = 3;
    privdat.ctx.strokeStyle = color;
    privdat.ctx.fillStyle = color;

    privdat.ctx.beginPath();
    //privdat.ctx.moveTo(0, y0);
    //privdat.ctx.lineTo(x0, y0);
    privdat.ctx.moveTo(x0, y0);
    privdat.ctx.lineTo(x1, y1);
    privdat.ctx.lineTo(x2, y1);
    privdat.ctx.lineTo(x3, y0);
    //privdat.ctx.lineTo(privdat.canvas.width, y0);

    privdat.ctx.globalAlpha = 0.3;
    privdat.ctx.fill();
    privdat.ctx.globalAlpha = 1;
    privdat.ctx.stroke();
  }
}

////////////////////////////////////////////////////////////////////////////////////////

function set_memory(key, val)
{
  localStorage.setItem(key, val);
  return val;
}

////////////////////////////////////////////////////////////////////////////////////////

function get_memory(key, defval)
{
   let val = localStorage.getItem(key);
   if (!val && defval)
     val = set_memory(key, defval);
   return val;
}

////////////////////////////////////////////////////////////////////////////////////////

function del_memory(key, val)
{
  localStorage.removeItem(key, val);
}

////////////////////////////////////////////////////////////////////////////////////////

var VFO;
{
  let privdat = {};
  var tmpfreq = 0;

  VFO = function(id)
  {
    privdat.id = id; // eg. 'vfo-a'
    privdat.active_dir = "n";
    privdat.freq = { // freq in kHz + 2 digits '----.---'
      '160': 0,
      '80': 0,
      '40': 0
    };

    privdat.active_band = get_memory('band', '160');

    privdat.mode = get_memory('mode_'+privdat.active_band);
    if (!privdat.mode)  // 'cw' 'ssb' 'rtty' 'dig' (but only 'cw' or 'ssb' allowed)
    {
      set_memory('mode_160', get_memory('mode_160') == 'cw' ? 'cw' : 'ssb');
      set_memory('mode_80', get_memory('mode_80') == 'cw' ? 'cw' : 'ssb');
      set_memory('mode_40', get_memory('mode_40') == 'cw' ? 'cw' : 'ssb');
      privdat.mode = get_memory('mode_'+privdat.active_band);
    }

    privdat.ssb_mode = get_memory('ssb_mode', 'ssb');  // 'ssb' 'rtty' 'dig'

    privdat.sb = {};
    privdat.sb['cw'] = get_memory('sb_cw');
    if (!privdat.sb['cw'])
    {
      privdat.sb['cw'] = set_memory('sb_cw', get_memory('mod_cw', 'usb'));
      del_memory('mod_cw');
    }

    privdat.sb['ssb'] = get_memory('sb_ssb');
    if (!privdat.sb['ssb'])
    {
      privdat.sb['ssb'] = set_memory('sb_ssb', get_memory('mod_ssb', 'lsb'));
      del_memory('mod_ssb');
    }

    privdat.sb['rtty'] = get_memory('sb_rtty', 'lsb');
    privdat.sb['dig'] = get_memory('sb_dig', 'lsb');

    privdat.cf = {};
    privdat.bw = {};

    privdat.cf['dig']  = get_memory('cf_dig', 1500);
    privdat.bw['dig']  = get_memory('bw_dig', 2400);
    privdat.cf['rtty'] = get_memory('cf_rtty', 2210);
    privdat.bw['rtty'] = get_memory('bw_rtty', 500);
    privdat.cf['ssb']  = get_memory('cf_ssb', 1500);
    privdat.bw['ssb']  = get_memory('bw_ssb', 2400);
    privdat.cf['cw']   = get_memory('cf_cw', 650);
    privdat.bw['cw']   = get_memory('bw_cw_'+privdat.active_band);

    if (!privdat.bw['cw'])
    {
      privdat.bw['cw'] = get_memory('bw_cw', 500);
      set_memory('bw_cw_160', privdat.bw['cw']);
      set_memory('bw_cw_80', privdat.bw['cw']);
      set_memory('bw_cw_40', privdat.bw['cw']);
      del_memory('bw_cw');
    }

    privdat.step = parseFloat(get_memory('step', 0.1));

    privdat.smeter = new Smeter(id);
    privdat.smeter.init();

    privdat.fdisp = new SegmentDisplay('fdisp-' + id); // eg. 'fdisp-vfo-a'

    switch (privdat.step)
    {
      case 0.001:
        privdat.fdisp.pattern = "####.##*";
        break;

      case 0.01:
        privdat.fdisp.pattern = "####.#*#";
        break;

      case 0.1:
      default:
        privdat.fdisp.pattern = "####.*##";
        break;

      case 1:
        privdat.fdisp.pattern = "###*.###";
        break;
    }

    privdat.fdisp.cornerType = 2;
    privdat.fdisp.displayType = 7;
    privdat.fdisp.displayAngle = 9;
    privdat.fdisp.digitHeight = 35;
    privdat.fdisp.digitWidth = 15;
    privdat.fdisp.digitDistance = 2;
    privdat.fdisp.segmentWidth = 4;
    privdat.fdisp.segmentDistance = 0.5;
    privdat.fdisp.colorOn = "rgba(0, 0, 0, 0.9)";
    privdat.fdisp.colorOn2 = "rgb(255, 0, 0)";
    privdat.fdisp.colorOff = "rgba(0, 0, 0, 0.09)";
    privdat.fdisp.setValue('----.---');

    privdat.bpf = new BPF(id);

    privdat.ctlws_send = function(msg)
    {
      //divlog('ctlws_send: ' + msg);

      if (!ctlws || (ctlws.readyState != WebSocket.OPEN))
        return;

      ctlws.send(msg);
    }

    privdat.get_freq = function()
    {
      if (privdat.active_band)
      {
        let f = parseFloat(privdat.freq[privdat.active_band]);

        let mode = (privdat.mode == 'cw' ? 'cw' : privdat.ssb_mode);

        switch(mode)
        {
          case 'cw':
            {
            let df = privdat.cf[mode] / 1000.0;
            if (privdat.sb[mode] == 'lsb')
              f += df;
            else
              f -= df;
            }
            break;

          case 'rtty':
            if (privdat.sb[mode] == 'lsb')
            {
              let mark = (parseFloat(privdat.cf[mode]) - (170.0/2)) / 1000.0;
              f += mark;
            }
            else
            {
              let mark = (parseFloat(privdat.cf[mode]) + (170.0/2)) / 1000.0;
              f -= mark;
            }
            break;
        }

      return f.toFixed(3);
      }

      return void 0;
    }

    privdat.get_sb = function()
    {
      let mode = (privdat.mode == 'cw' ? 'cw' : privdat.ssb_mode);
      return(privdat.sb[mode]);
    }

    privdat.set_sb = function(sb)
    {
      let mode = (privdat.mode == 'cw' ? 'cw' : privdat.ssb_mode);
      let old_sb = privdat.sb[mode];
      privdat.sb[mode] = set_memory('sb_'+mode, sb);

      switch(mode)
      {
        case 'cw':
          tx_catworker_msg(';M ' + ( sb == 'lsb' ? 'CW' : 'CWR') + " -1\n", 0);
          break;

        case 'ssb':
          tx_catworker_msg(';M ' + sb.toUpperCase() + " -1\n", 0);
          break;

        case 'dig':
          tx_catworker_msg(';M ' + ( sb == 'lsb' ? 'PKTLSB' : 'PKTUSB') + " -1\n", 0);
          break;

        case 'rtty':
          tx_catworker_msg(';M ' + ( sb == 'lsb' ? 'RTTY' : 'RTTYR') + " -1\n", 0);
          break;
      }

      privdat.ctlws_send("SET mod." + privdat.id + "=" + sb);
      privdat.update_bpf();
      let el = document.getElementById('mode-' + privdat.id);
      if (el) el.innerHTML = sb.toUpperCase();
      el = document.getElementById(mode+'_'+old_sb);
      if (el) el.style.backgroundColor = "transparent";
      el = document.getElementById(mode+'_'+sb);
      if (el) el.style.backgroundColor = "lightblue";
      return old_sb;
    }

    privdat.update_bpf = function()
    {
      let cuts = privdat.get_bpf();
      let low_cut = cuts[0];
      let high_cut = cuts[1];

      if (low_cut < -3000)
        low_cut = -3000;

      if (high_cut > 3000)
        high_cut = 3000;

      //divlog("update_bpf -- low_cut = " + low_cut + "  -- high_cut = " + high_cut);

      if (privdat.get_sb() == 'usb')
        privdat.bpf.draw_envelope(low_cut, high_cut);
      else
        privdat.bpf.draw_envelope(-high_cut, -low_cut);

      privdat.ctlws_send("SET bpf." + privdat.id + "=" + [low_cut, high_cut] + " freq." + privdat.id + "=" + privdat.get_freq());
      return [low_cut, high_cut];
    }

    privdat.get_bpf = function()
    {
      let mode = (privdat.mode == 'cw' ? 'cw' : privdat.ssb_mode);
      let df = Math.round(privdat.bw[mode] / 2);
      let low_cut = parseFloat(privdat.cf[mode]) - df;
      let high_cut = parseFloat(privdat.cf[mode]) + df;

      return [low_cut, high_cut];
    }

    privdat.set_mode = function(mode) // 'cw' 'ssb' 'rtty' 'dig'
    {
      let curmode = (privdat.mode == 'cw' ? 'cw' : privdat.ssb_mode);
      let el = document.getElementById(curmode+'_'+privdat.get_sb());
      if (el) el.style.backgroundColor = "transparent";

      if (mode == 'cw')
        privdat.mode = set_memory('mode_'+privdat.active_band, mode);
      else
      {
        privdat.mode = set_memory('mode_'+privdat.active_band, 'ssb');
        privdat.ssb_mode = set_memory('ssb_mode', mode);
        setPFGain(0);
      }

      privdat.set_sb(privdat.sb[mode]);
      privdat.update_bpf();

      let f = ('    ' + privdat.cf[mode]).slice(-4);
      document.getElementById('cf-disp-' + privdat.id).innerHTML = f.replace(/ /g, '&nbsp;');

      f = ('    ' + privdat.bw[mode]).slice(-4);
      document.getElementById('bw-disp-' + privdat.id).innerHTML = f.replace(/ /g, '&nbsp;');
    }

    privdat.update_bpf();
  }

  VFO.prototype.smeter_init = function()
  {
    privdat.smeter.init();
  }

  VFO.prototype.set_smeter = function(val)
  {
    privdat.smeter.set(val);
  }

  VFO.prototype.set_fdisp_value = function(f)
  {
    privdat.fdisp.setValue(f);
  }

  VFO.prototype.set_freq = function(f)
  {
    //divlog("set_freq " + f);
    privdat.freq[privdat.active_band] = f;
    privdat.fdisp.setValue(f);
  }

  VFO.prototype.get_freq = function()
  {
    return privdat.get_freq();
  }

  VFO.prototype.get_disp_freq = function()
  {
      let f = 0.0;

      if (privdat.active_band)
        f = parseFloat(privdat.freq[privdat.active_band]);

      return f.toFixed(3);
  }

  VFO.prototype.cfg_bandfreq = function(band, f)
  {
    while (f.length < 8)
      f += '0';
    //divlog("cfg_bandfreq " + band + "  " + f);
    //console.log("cfg_bandfreq " + band + "  " + f);
    privdat.freq[band] = set_memory('f'+band, f);
  }

  VFO.prototype.change_freq = function(deltaf)
  {
    if (privdat.active_band)
    {
      //console.log("changefreq " + deltaf + " " + privdat.freq[privdat.active_band]);
      let f = (parseFloat(privdat.freq[privdat.active_band]) + parseFloat(deltaf)).toFixed(3);
      let minf = (dsp_config['center_freq'][privdat.active_band] - dsp_config['sample_rate'] / 2);
      let maxf = minf + dsp_config['sample_rate'];
      if (((1000 * f) < minf) || ((1000 * f) > maxf))
        {
        //console.log("OUT OF RANGE -> f: " + f + " -- minf " + minf + " -- maxf: " + maxf);
        return;
        }
      privdat.freq[privdat.active_band] = set_memory('f'+privdat.active_band, f);
      privdat.fdisp.setValue(f);
      privdat.ctlws_send("SET freq." + privdat.id + "=" + privdat.get_freq());
      tx_catworker_msg(";F " + f * 1000.0 + "\n", 1);
    }
  }

  VFO.prototype.set_band = function(band, docat=true)
  {
    let old = privdat.active_band;
    privdat.active_band = set_memory('band', band);
    let f = privdat.freq[band];
    if (f)
    {
      privdat.fdisp.setValue(f);
      privdat.ctlws_send("SET band." + privdat.id + "=" + band + " freq." + privdat.id + "=" + privdat.get_freq());
      if (docat) tx_catworker_msg(";F " + f * 1000.0 + "\n", 0);
    }

    let mode = get_memory('mode_'+band) == 'cw' ? 'cw' : get_memory('ssb_mode');
    privdat.set_mode(mode);

    return old;
  }

  VFO.prototype.set_sb = function(sb)
  {
    return privdat.set_sb(sb);
  }

  VFO.prototype.get_sb = function()
  {
    return privdat.get_sb();
  }

  VFO.prototype.set_dir = function(dir)
  {
    let old = privdat.active_dir;
    privdat.active_dir = set_memory('dir', dir);
    privdat.ctlws_send("SET dir." + privdat.id + '=' + dir);
    return old;
  }

  VFO.prototype.get_dir = function()
  {
    return privdat.active_dir;
  }

  VFO.prototype.set_cf = function(cf)
  {
    let mode = (privdat.mode == 'cw' ? 'cw' : privdat.ssb_mode);
    let old = privdat.cf[mode];
    privdat.cf[mode] = set_memory('cf_'+mode, cf);
    privdat.update_bpf();
    return old;
  }

  VFO.prototype.get_cf = function()
  {
    let mode = (privdat.mode == 'cw' ? 'cw' : privdat.ssb_mode);
    return privdat.cf[mode];
  }

  VFO.prototype.set_bw = function(bw)
  {
    let mode = (privdat.mode == 'cw' ? 'cw' : privdat.ssb_mode);
    let old = privdat.bw[mode];
    if (mode == 'cw')
      privdat.bw[mode] = set_memory('bw_cw_'+privdat.active_band, bw);
    else
      privdat.bw[mode] = set_memory('bw_'+mode, bw);
    privdat.update_bpf();
    return old;
  }

  VFO.prototype.get_bw = function()
  {
    let mode = (privdat.mode == 'cw' ? 'cw' : privdat.ssb_mode);
    return privdat.bw[mode];
  }

  VFO.prototype.get_bpf = function()
  {
    return privdat.get_bpf();
  }

  VFO.prototype.set_mode_sb = function(mode_sb)
  {
    let a = mode_sb.split('_');
    privdat.set_mode(a[0]);
    privdat.set_sb(a[1]);
  }

  VFO.prototype.set_mode = function(mode)
  {
    privdat.set_mode(mode);
  }

  VFO.prototype.get_mode = function()
  {
    let mode = (privdat.mode == 'cw' ? 'cw' : privdat.ssb_mode);
    return mode;
  }

  VFO.prototype.get_step = function()
  {
    return privdat.step;
  }

  VFO.prototype.set_step = function(step)
  {
    switch(step)
    {
      case 0.001:
        privdat.fdisp.pattern = "####.##*";
        break;

      case 0.01:
        privdat.fdisp.pattern = "####.#*#";
        break;

      case 0.1:
      default:
        privdat.fdisp.pattern = "####.*##";
        step = 0.1; // force default step
        break;

      case 1:
        privdat.fdisp.pattern = "###*.###";
        break;
    }
    privdat.step = set_memory('step', step);
    privdat.fdisp.setValue(privdat.freq[privdat.active_band]);
  }
}

////////////////////////////////////////////////////////////////////////////////////////
////////////////////////////////////////////////////////////////////////////////////////

function toggle_logpanel()
{
  let style = document.getElementById("rrx-logpanel").style;

  if (style.visibility == "hidden")
    style.visibility = "visible";
  else
    style.visibility = "hidden";
}

function divlog(what, is_error = 0)
{
  is_error = !!is_error;

  if (is_error)
    what = '<span class="rrx-error">' + what + '</span>';

  document.getElementById("rrx-debugdiv").innerHTML += what + "<br/>";
  document.getElementById("rrx-logpanel").style.visibility = "visible";

  var wls = document.getElementById("rrx-log-scroll");
  wls.scrollTop = wls.scrollHeight; //scroll to bottom
}

function chatflash()
{
  if (chatbackground === undefined)
    return;

  document.getElementById("rrx-chatpanel").style.backgroundColor = 'red';

  setTimeout(function() { document.getElementById("rrx-chatpanel").style.backgroundColor = chatbackground; }, 1000);
}

function chatlog(what)
{
  //divlog("chatlog: " + what);
  var chattable = document.getElementById("rrx-chattable");
  var newcell = chattable.insertRow(chattable.rows.length).insertCell(0);
  var newText = document.createTextNode(what); // + "\n");
  newcell.appendChild(newText);
  chatflash();

  var wls = document.getElementById("rrx-chat-scroll");
  wls.scrollTop = wls.scrollHeight; //scroll to bottom
}

function arrayBufferToString(buf)
{
  //http://stackoverflow.com/questions/6965107/converting-between-strings-and-arraybuffers
  //return String.fromCharCode.apply(null, new Uint8Array(buf));
  //
  let enc = new TextDecoder();
  return enc.decode(new Uint8Array(buf));
}

function getFirstChars(buf, num)
{
  let u8buf = new Uint8Array(buf);
  let output = String();
  num = Math.min(num, u8buf.length);
  for (let i = 0; i < num; i++)
    output += String.fromCharCode(u8buf[i]);
  return output
}

function set_band(vfo_id, band, docat=true)
{
  //divlog("set_band: " + vfo_id + " " + band);
  let old = vfos[vfo_id].set_band(band,docat);

  document.getElementById(old).style.backgroundColor = "transparent";
  document.getElementById(band).style.backgroundColor = "lightblue";

  return old;
}

//function set_sb(vfo_id, mod)
//{
//  //divlog("activate mod: " + mod);
//  let old = vfos[vfo_id].set_sb(mod);
//  //document.getElementById( old ).style.backgroundColor = "transparent";
//  //document.getElementById( mod ).style.backgroundColor = "lightblue";
//  ctlws.send("SET mod." + vfo_id + "=" + mod);
//}

function dir_clicked(vfo_id, dir)
{
  //divlog("dir_clicked: " + vfo_id + " " + dir);
  let old_dir = vfos[vfo_id].set_dir(dir);
  document.getElementById(vfo_id + '-' + old_dir).style.backgroundColor = "transparent";
  document.getElementById(vfo_id + '-' + dir).style.backgroundColor = "red"; // "lightblue";
  //ctlws.send("SET dir." + vfo_id + '=' + dir);
  return false;
}

function vfo_clicked(id)
{
  //divlog("vfo_clicked");
  if (enabled_vfos.indexOf(id) != -1)
  {
    if (active_vfos.indexOf(id) != -1) // already active
    {
      // document.getElementById(id).style.backgroundColor = "transparent";
      // active_vfos.pop( id );
      return false;
    }

    active_vfos.push(id);
  }
  return false;
}

function vfo_mode_clicked(event, vfo_id)
{
  //divlog("vfo_mode_clicked " + vfo_id);
  let curmod = vfos[vfo_id].get_sb();
  if (curmod == 'usb')
    vfos[vfo_id].set_sb('lsb');
  else
    vfos[vfo_id].set_sb('usb');
  return false;
}

function cf_clicked(event, vfo_id)
{
  //divlog("cf-clicked " + vfo_id);
  vfos[vfo_id].tmpfreq = 0;
  document.body.onkeydown = input_cf;
  let el = document.getElementById('cf-disp-' + vfo_id);
  el.style.backgroundColor = "cyan";
  el.innerHTML = ("    ").replace(/ /g, '&nbsp;');
  return false;
}

function bw_clicked(event, vfo_id)
{
  //divlog("bw-clicked " + vfo_id);
  vfos[vfo_id].tmpfreq = 0;
  document.body.onkeydown = input_bw;
  let el = document.getElementById('bw-disp-' + vfo_id)
  el.style.backgroundColor = "cyan";
  el.innerHTML = ("    ").replace(/ /g, '&nbsp;');
  return false;
}

//////////////////////////////////////////////////////////////////////////
// WEBSOCKET

function on_ctlws_opened()
{
  ctlws.send("SERVER DE CLIENT rrxp-ctl");
  divlog("CTL-WebSocket opened");
}

function on_ctlws_closed(event)
{
  audio_disconnect();
  console.log("WebSocket has closed unexpectedly, code: " + event.code);
  divlog("WebSocket has closed unexpectedly, code: " + event.code + ". Please reload the page.", 1);
}

function on_ctlws_error(event)
{
  console.log("WebSocket error on ctlws: " + event.data + " " + event.code);
  divlog("WebSocket error: " + event.data, 1);
}

function on_ctlws_recv(event)
{
  if (!(event.data instanceof ArrayBuffer))
  {
    divlog("on_ctlws_recv(): Not ArrayBuffer received...", 1);
    return;
  }

  var firstChars = getFirstChars(event.data, 3);

  if (firstChars == "RTT")
  {
    let now = new Date().getTime(); // audio_context.currentTime;
    let stringData = arrayBufferToString(event.data).split(':');
    let rtt = now - parseInt(stringData[0].substring(4));
    let users = stringData[1];
    if (srtt)
      srtt = srtt - srtt / 8 + rtt / 8;
    else
      srtt = rtt;
    //divlog(stringData + ' ' + now);
    let bps = (stringData[3] > 0.0 ? stringData[3] : '...');
    let cpu = 100.0 - parseFloat(stringData[4])
    document.getElementById('rtt').innerHTML = rtt + 'ms [' + srtt.toFixed(2) + ']'
                                               + '<BR>users: ' + users
                                               + '<BR>' + bps + ' kbps'
                                               + '<BR>cpu: ' + cpu.toFixed(1) + '%';
    document.getElementById('users').innerHTML = stringData[2];
    return;
  }

  if (firstChars == "MSG")
  {
    var stringData = arrayBufferToString(event.data);
    //divlog("rx: " + stringData);
    if (stringData.substring(4).startsWith("chat="))
    {
      //divlog("got: " + stringData.substring(9));
      chatlog(stringData.substring(9));
      return;
    }
    var params = stringData.substring(4).split(" ");
    for (let i = 0; i < params.length; i++)
    {
      var param = params[i].split("=");
      switch (param[0])
      {
        case "smeter.vfo-a":
          vfos['vfo-a'].set_smeter(parseFloat(param[1]) + parseFloat(dsp_config['dbm_offset']));
          break;
        case "smeter.vfo-b":
          vfos['vfo-b'].set_smeter(parseFloat(param[1]) + parseFloat(dsp_config['dbm_offset']));
          break;
      }
    }
    return;
  }

  if (firstChars == "CLI")
  {
    var stringData = arrayBufferToString(event.data);
    if (stringData.substring(0, 16) == "CLIENT DE SERVER")
    {
      //divlog("Acknowledged WebSocket connection: " + stringData);
      divlog("Acknowledged WebSocket connection");
      dsp_config = JSON.parse(stringData.substring(16));

      if (dsp_config['audio_format'] == 'float32')
        audio_format = 2; 
      else if (dsp_config['audio_format'] == 'adpcm')
        audio_format = 1;
      else  // should be 'none' or 'int16'
        audio_format = 0;

      vfo_clicked('vfo-a');

      let vfo = vfos['vfo-a'];
      let f160 = get_memory('f160', (dsp_config.center_freq['160'] / 1000.0).toFixed(3));
      let f80 = get_memory('f80', (dsp_config.center_freq['80'] / 1000.0).toFixed(3));
      let f40 = get_memory('f40', (dsp_config.center_freq['40'] / 1000.0).toFixed(3));

      let dir = get_memory('dir');
      if (!dir || dsp_config['dirs'].indexOf(dir) == -1)
        dir = set_memory('dirs', dsp_config['dirs'][0]);

      vfo.cfg_bandfreq('160', f160);
      vfo.cfg_bandfreq('80', f80);
      vfo.cfg_bandfreq('40', f40);
      vfo.set_dir(dir);
      vfo.set_band(get_memory('band', '160'));
      //vfo.set_sb(get_memory('mod', 'lsb'));

      for (let i = 0; i < dsp_config['dirs'].length; i++)
      {
        document.getElementById('vfo-a-' + dsp_config['dirs'][i]).disabled = false;
        document.getElementById('vfo-a-' + dsp_config['dirs'][i]).style.visibility = "visible";
      }

      audio_preinit('vfo-a');
      ping_server();
      //audio_init();
      dir_clicked('vfo-a', dir);
      set_band('vfo-a', get_memory('band', '160'));

      dxc_init();

      setTimeout(function() { document.getElementById("rrx-logpanel").style.visibility = "hidden";
                              document.getElementById("rrx-chatpanel").style.visibility = "visible";
                              document.getElementById("rrx-chatdiv").style.visibility = "visible";
                              chatbackground = document.getElementById("rrx-chatpanel").style.backgroundColor; }, 5000);
    }
    return;
  }
}

function open_ctlws()
{
  if (!("WebSocket" in window))
    alert("Your browser does not support WebSocket, which is required for RRX to run. Please upgrade to a HTML5 compatible browser.");

  let ctlws_url = "ws://" + (window.location.origin.split("://")[1]) + "/ctlws/";
  console.log("Open websocket " + ctlws_url + client_id);
  if (ctlws)
  {
    console.log("closing ctlws before creating new");
    ctlws.close();
  }
  ctlws = new WebSocket(ctlws_url + client_id);
  ctlws.onopen = on_ctlws_opened;
  ctlws.onmessage = on_ctlws_recv;
  ctlws.onclose = on_ctlws_closed;
  ctlws.binaryType = "arraybuffer";

  window.addEventListener("beforeunload", function()
  { //http://stackoverflow.com/questions/4812686/closing-websocket-correctly-html5-javascript
    console.log("ctlws beforeunload");
    if (ctlws)
    {
      console.log("beforeunload closing ctlws -- state: " + ctlws.readyState);
      ctlws.onclose = function() { console.log("beforeunload ctlws is closed"); };
      ctlws.close();
      console.log("beforeunload closed ctlws -- state: " + ctlws.readyState);
      ctlws = void 0;
    }
    return null;
  });

  ctlws.onerror = on_ctlws_error;
}

//////////////////////////////////////////////////////////////////////////
// CATWORKER

function start_catworker()
  {
    catworker = new Worker('cat_worker.js');
    catworker.onmessage = rx_catworker_startmsg;
    catworker.onerror = rx_catworker_error;
    // RRXP Communicator 1.2.3 supports 25+ concurrent users. Each browser page
    // owns one worker/slot. The CAT URL can point at a central RRXP instance:
    //   window.RRXP_CAT_WS_URL, ?catws=..., or localStorage rrxp_cat_ws_url.
    // Localhost remains the compatibility default.
    let label = (typeof client_id !== 'undefined' && client_id) ? String(client_id) : 'sdr';
    label = label.replace(/[^A-Za-z0-9_.-]/g, '').slice(0, 32) || 'sdr';
    let catUrl = '';
    try
      {
      let queryUrl = new URLSearchParams(window.location.search).get('catws');
      catUrl = (typeof window.RRXP_CAT_WS_URL === 'string' && window.RRXP_CAT_WS_URL)
             || queryUrl || localStorage.getItem('rrxp_cat_ws_url') || '';
      }
    catch (e) { console.log('CAT URL configuration unavailable', e); }
    if (!/^wss?:\/\/[^\s]+$/i.test(catUrl))
      catUrl = 'ws://127.0.0.1:4531/proxy';
    if (!/\/proxy(?:[?#]|$)/.test(catUrl))
      catUrl = catUrl.replace(/\/$/, '') + '/proxy';
    catworker.postMessage({
      type: 'configure',
      url: catUrl + (catUrl.includes('?') ? '&' : '?') + 'client=' + encodeURIComponent(label),
      label: label
    });
  }

function rx_catworker_startmsg(ev)
  {
  console.log('Message "' + ev.data + '" received from catworker');
  if (ev.data != "CAT-WebSocket opened")
    return;

  divlog(ev.data);
  catworker.onmessage = rx_catworker_msg;
  }

function rx_catworker_msg(ev)
  {
  //console.log('Message received from catworker:', ev.data);

  switch (ev.data.cmd)
    {
    case 'get_freq':
      let tf = parseFloat(ev.data.data).toFixed(3);
      if (tf != vfos['vfo-a'].get_disp_freq())
        {
        let band = get_band_from_f(tf);
        if (band)
          {
          //console.log('catws_recv: ' + tf + ' -- ' + vfos['vfo-a'].get_disp_freq());
          vfos['vfo-a'].cfg_bandfreq(band, tf);
          set_band('vfo-a', band, false);
          }
        }
      break;

    case 'get_mode':
      switch (ev.data.data)
        {
        case "LSB":
          vfos['vfo-a'].set_mode('ssb');
          vfos['vfo-a'].set_sb('lsb');
          break;
        case "USB":
          vfos['vfo-a'].set_mode('ssb');
          vfos['vfo-a'].set_sb('usb');
          break;
        case "CW":
          vfos['vfo-a'].set_mode('cw');
          vfos['vfo-a'].set_sb('lsb');
          break;
        case "CWR":
          vfos['vfo-a'].set_mode('cw');
          vfos['vfo-a'].set_sb('usb');
          break;
        case 'RTTY':
          vfos['vfo-a'].set_mode('rtty');
          vfos['vfo-a'].set_sb('lsb');
          break;
        case 'RTTYR':
          vfos['vfo-a'].set_mode('rtty');
          vfos['vfo-a'].set_sb('usb');
          break;
        case 'PKTLSB':
          vfos['vfo-a'].set_mode('dig');
          vfos['vfo-a'].set_sb('lsb');
          break;
        case 'PKTUSB':
          vfos['vfo-a'].set_mode('dig');
          vfos['vfo-a'].set_sb('usb');
          break;
        }
      break;

    case 'cat_status':
      divlog('CAT ' + ev.data.data + (ev.data.detail ? ': ' + ev.data.detail : ''));
      break;

    default:
      console.log('Message received from catworker:', ev.data);
      break;
    }
  }

function tx_catworker_msg(msg, prio)
  {
  // prio: 0 "must" -- 1 "maybe" -- 2 "if idle"
  if (catworker)
    catworker.postMessage({ "msg": msg, "prio": prio });
  }

function rx_catworker_error(ev)
  {
  console.log('Error "' + ev.message + '" received from catworker');
  }

//////////////////////////////////////////////////////////////////////////
///////////////////////////////////
//   event.shiftKey
//   event.ctrlKey
//   event.altKey
//   event.metaKey
//
// These all have true or false values
// http://unixpapa.com/js/key.html

//function setfreq( vfo )
//{
//  divlog( "setfreq " + vfo );
//
//  freq = 'freq-a';
//
//  if ( vfo == 'vfo-b' )
//    fr = 'freq-b';
//
//  ctlws.send( "SET " + freq + "=" + vfo_freq[ vfo ][ active_band ].toString() );
//  divlog( "setfreq " + freq + "=" + vfo_freq[ vfo ][ active_band ].toString() );
//}

///////////////////////////////////

function scope_init()
{
  const brect = document.getElementById('scope').getBoundingClientRect();
  const canvas = document.getElementById('scope-canvas');
  const ctx = canvas.getContext("2d");

  canvas.width = brect.width;
  canvas.height = brect.height;

  //ctx.fillStyle = 'green';
  //ctx.fillRect(0, 0, canvas.width, canvas.height);
}

///////////////////////////////////

function rrx_resize()
{
  if (vfos['vfo-a'])
    vfos['vfo-a'].smeter_init();
  // vfos['vfo-b'].smeter_init();
  scope_init();
}

function rrx_init()
{
  vfos['vfo-a'] = new VFO('vfo-a');
  //vfos['vfo-a'].set_dir('n');
  //vfos['vfo-a'].set_band('40');

  //vfo_clicked('vfo-a');

  let f = ('    ' + vfos['vfo-a'].get_cf()).slice(-4);
  document.getElementById('cf-disp-vfo-a').innerHTML = f.replace(/ /g, '&nbsp;');
  f = ('    ' + vfos['vfo-a'].get_bw()).slice(-4);
  document.getElementById('bw-disp-vfo-a').innerHTML = f.replace(/ /g, '&nbsp;');

  scope_init();

  start_catworker();
  open_ctlws();

  //bdj setInterval(function() { vfos['vfo-a'].catsync_with_trx(); }, 2000);
}

function vfo_mouse(event, vfoid)
{
  event.preventDefault();
  //divlog( "vfo_mouse " + vfoid );
  if (event.target.className.includes('band-button'))
    return true;
  switch(event.button)
  {
    case 0:
      {
        let step = vfos[vfoid].get_step();

        if (step < 1)
          step *= 10.0;
          vfos[vfoid].set_step(step);

        break;
      }

    case 1:
      document.body.onkeydown = input_freq;
      document.getElementById('fdisp-' + vfoid).style.backgroundColor = "cyan";
      vfos[vfoid].tmpfreq = 0;
      vfos[vfoid].set_fdisp_value('----.---');
      break;

    case 2:
      {
        let step = vfos[vfoid].get_step();

        if (step > 0.001)
          step /= 10.0;
          vfos[vfoid].set_step(step);

        break;
      }
  }
}

function vfo_wheel(event, id, vfo)
{
  //divlog("vfo_wheel " + id + " " + vfo + " " + event.deltaX);
  var df = 0;
  event.preventDefault();
  if (event.deltaY < 0 || event.deltaX < 0)
    df = vfos[vfo].get_step();
  else if (event.deltaY > 0 || event.deltaX > 0)
    df = -(vfos[vfo].get_step());

  if (event.shiftKey && Math.abs(df) > 0.001)
    df /= 10;

  //if (event.ctrlKey() && (Math.abs(df) > 0.001))
  //  df /= 10;

  vfos[vfo].change_freq(df);
  //ctlws.send("SET freq." + vfo + "=" + vfos[vfo].get_freq());
  return false;
}

function get_band_from_f(f)
{
  let df = dsp_config['sample_rate'] / 2;
  for (let band = 160; band >= 40; band /= 2)
  {
    let minf = (dsp_config['center_freq'][band] - df) / 1000;
    let maxf = (dsp_config['center_freq'][band] + df) / 1000;
    if ((f <= maxf) && (f >= minf))
      return band;
  }
  return void 0; // undefined
}

function input_freq(event)
{
  let vfo = 'vfo-a';
  if (event.ctrlKey)
    event.preventDefault();  // prevent backspace from navigating back
  switch (event.key)
  {
    case 'Home':
      event.preventDefault();  // prevent opening internet explorer on windows
      // fall-through
    case 'Escape': // keycode 27
      {
        document.body.onkeydown = rx_canvas_keydown;
        document.getElementById('fdisp-' + vfo).style.backgroundColor = "lightblue";
        vfos[vfo].change_freq(0);
        break;
      }

    case 'Enter': // keyCode 13
      {
        let f = vfos[vfo].tmpfreq;
        if (f < 1.0)
          return;
        while (f < 1000000)
          f *= 10;
        f = (f / 1000.0).toFixed(3);
        if (f < 1000.00)
          return;
        let band = get_band_from_f(f);
        if (!band)
          return;
        vfos[vfo].cfg_bandfreq(band, f);
        let old_band = set_band(vfo, band);

        // set mode according to bandplan
        if (((f >= 1800.000) && (f < 1840.000)) || // 1800 .. 1839.999
            ((f >= 7000.000) && (f < 7050.000)) || // 7000 .. 7049.999
            ((f >= 3500.000) && (f < 3600.000)))   // 3500 .. 3599.999
          vfos[vfo].set_mode('cw');
        else
          vfos[vfo].set_mode(get_memory('ssb_mode'));

        document.body.onkeydown = rx_canvas_keydown;
        document.getElementById('fdisp-' + vfo).style.backgroundColor = "lightblue";
        break;
      }

    case '0':
    case '1':
    case '2':
    case '3':
    case '4':
    case '5':
    case '6':
    case '7':
    case '8':
    case '9':
      {
        vfos[vfo].tmpfreq *= 10;
        vfos[vfo].tmpfreq += parseInt(event.key);
        vfos[vfo].tmpfreq %= 10000000;
        let f = ('----.---' + (vfos[vfo].tmpfreq / 1000).toFixed(3)).slice(-8);
        vfos[vfo].set_fdisp_value(f);
        break;
      }

    case 'Backspace':
      {
        event.preventDefault();  // prevent backspace from navigating back
        vfos[vfo].tmpfreq = Math.floor(vfos[vfo].tmpfreq / 10);
        let f = ('----.---' + (vfos[vfo].tmpfreq / 1000).toFixed(3)).slice(-8);
        vfos[vfo].set_fdisp_value(f);
        break;
      }

    default:
      //divlog("input_freq " + event.keyCode + " key is " + event.key);
      break;
  }
}

function input_chat(event)
{
  if (event.ctrlKey)
    event.preventDefault();  // prevent backspace from navigating back
  switch (event.key)
  {
    case 'Home':
      event.preventDefault();  // prevent opening internet explorer on windows
      event.stopImmediatePropagation();
      event.stopPropagation();
      // fall-through
    case 'Enter':
    case 'Escape': // keycode 27
      {
        document.body.onkeydown = rx_canvas_keydown;
        let e = document.getElementById("chatin");
        if (event.key == 'Enter' && e.value.length != 0)
        {
          ctlws.send("MSG ["
                     + vfos['vfo-a'].get_disp_freq()
                     + " "
                     + vfos['vfo-a'].get_dir().toUpperCase().padEnd(2)
                     + "] "
                     + e.value);
        }
        e.value = '';
        e.readOnly = true;
        e.blur();
        break;
      }

    default:
      break;
  }
}

function on_chat_input_blur(event)
{
  //console.log("on_chat_input_blur");
  let e = document.getElementById("chatin");

  if (e.readOnly)
    e.value = '';
  else
    {
    e.focus(); // does not work in firefox?!
    setTimeout(function() { document.getElementById("chatin").focus() }, 50);
    }
}

function on_chat_input_clicked(event)
{
  //console.log("on_chat_input_clicked");
  event.preventDefault();  // we don't want an extra space at the start
  document.body.onkeydown = input_chat;
  document.getElementById("rrx-logpanel").style.visibility = "hidden";
  let e = document.getElementById("chatin");
  e.readOnly = false;
  e.focus();
}

function rx_canvas_keydown(event)
{
  let vfo = 'vfo-a';
  let df = 0;
  if (event.ctrlKey)
    event.preventDefault();
  switch (event.key)
  {
    case 'Home':
      event.preventDefault();  // prevent opening internet explorer on windows
      event.stopImmediatePropagation();
      event.stopPropagation();
      break;

    case '1':
      dir_clicked(vfo, 'sw');
      break;

    case '2':
      dir_clicked(vfo, 's');
      break;

    case '3':
      dir_clicked(vfo, 'se');
      break;

    case '4':
      dir_clicked(vfo, 'w');
      break;

    case '6':
      dir_clicked(vfo, 'e');
      break;

    case '7':
      dir_clicked(vfo, 'nw');
      break;

    case '8':
      dir_clicked(vfo, 'n');
      break;

    case '9':
      dir_clicked(vfo, 'ne');
      break;

    case '+':
      {
        let vol = getVolume();
        setVolume(vol + 0.1);
        break;
      }

    case '-':
      {
        let vol = getVolume();
        setVolume(vol - 0.1);
        break;
      }

    case 'Enter': // keyCode 13
      document.body.onkeydown = input_freq;
      document.getElementById('fdisp-' + vfo).style.backgroundColor = "cyan";
      vfos[vfo].tmpfreq = 0;
      vfos[vfo].set_fdisp_value('----.---');
      break;

    case 'ArrowRight': // keycode 39
      df = vfos[vfo].get_step();
      break;

    case 'ArrowLeft': // keyCode 37
      df = -vfos[vfo].get_step();
      break;

    case 'ArrowDown': // keyCode 40 -- clockwise
      {
        let curdir = vfos[vfo].get_dir();
        let i = (dsp_config['dirs'].indexOf(curdir) + 1) % dsp_config['dirs'].length;
        dir_clicked(vfo, dsp_config['dirs'][i])
        break;
      }

    case 'ArrowUp': // keyCode 38 -- counterclockwise
      {
        let curdir = vfos[vfo].get_dir();
        let i = (dsp_config['dirs'].indexOf(curdir) - 1);

        if (i < 0)
          i += dsp_config['dirs'].length;

        dir_clicked(vfo, dsp_config['dirs'][i])
        break;
      }

    case ' ': // spacebar
      {
        on_chat_input_clicked(event);
        break;
      }

    case 'd':
    case 'D':
      toggle_logpanel();
      break;

    case 'o':
    case 'O':
    case 't':
    case 'T':
      set_band(vfo, '160');
      break;

    case 'f':
    case 'F':
      set_band(vfo, '40');
      break;

    case 'e':
    case 'E':
      set_band(vfo, '80');
      break;

    case '/':
      event.preventDefault(); // don't open search
      // fall-through
    case 'b':
    case 'B':
      bw_clicked(null, vfo);
      break;

    case 'c':
    case 'C':
      cf_clicked(null, vfo);
      break;

    case 'l':
    case 'L':
      {
        vfos[vfo].set_sb('lsb');
        //document.getElementById('mode-' + vfo).innerHTML = 'LSB';
        //ctlws.send('SET mod.' + vfo + '=lsb freq.' + vfo + '=' + vfos[vfo].get_freq());
        break;
      }

    case 'u':
    case 'U':
      {
        vfos[vfo].set_sb('usb');
        //document.getElementById('mode-' + vfo).innerHTML = 'USB';
        //ctlws.send('SET mod.' + vfo + '=usb freq.' + vfo + '=' + vfos[vfo].get_freq());
        break;
      }

    case '0':
    case 's':
      {
        let step = vfos[vfo].get_step();

        if (step > 0.001)
          step /= 10.0;
        else
          step = 1;

        vfos[vfo].set_step(step);
        break;
      }

    case 'S':
      {
        let step = vfos[vfo].get_step();

        if (step < 1)
          step *= 10.0;
        else
          step = 0.001;

        vfos[vfo].set_step(step);
        break;
      }

    default:
      //divlog("rx_canvas_keydown " + event.keyCode + " key is " + event.key);
      break;
  }

  if (df)
  {
    if (event.shiftKey && Math.abs(df) > 0.001)
      df /= 10;
    vfos['vfo-a'].change_freq(df);
    //ctlws.send("SET freq." + vfo + "=" + vfos[vfo].get_freq());
  }
}

function input_cf(event)
{
  let vfo = 'vfo-a';
  event.preventDefault();
  //divlog("key: " + event.key);
  switch (event.key)
  {
    case 'Home':
    case 'Escape': // keyCode 27
      {
      document.body.onkeydown = rx_canvas_keydown;
      document.getElementById('cf-disp-' + vfo).style.backgroundColor = "transparent";
      let f = vfos[vfo].get_cf();
      f = ('    ' + f).slice(-4);
      document.getElementById('cf-disp-' + vfo).innerHTML = f.replace(/ /g, '&nbsp;');
      break;
      }

    case 'Enter': // keyCode 13
      document.body.onkeydown = rx_canvas_keydown;
      document.getElementById('cf-disp-' + vfo).style.backgroundColor = "transparent";
      // some validation...
      let f = vfos[vfo].tmpfreq;
      let df = Math.round(vfos[vfo].get_bw() / 2);
      if (f > 3000)
        {
        divlog("CF > 3000!", 1);
        f = vfos[vfo].get_cf();
        }
      else if (parseInt(f) + df > 3000)
        {
        divlog("CF + BW/2 > 3000! ["+cf+','+bw+']', 1);
        f = vfos[vfo].get_cf();
        }
      else if (f - df < -3000)
        {
        divlog("CF - BW/2 < -3000! ["+cf+','+bw+']', 1);
        f = vfos[vfo].get_cf();
        }

      //divlog("input_cf -> cf = " + f);
      vfos[vfo].set_cf(f);

      f = ('    ' + f).slice(-4);
      document.getElementById('cf-disp-' + vfo).innerHTML = f.replace(/ /g, '&nbsp;');
      //ctlws.send('SET bpf.' + vfo + '=' + vfos[vfo].get_bpf());
      break;

    case 'Backspace':
      {
        vfos[vfo].tmpfreq = parseInt(vfos[vfo].tmpfreq / 10);
        let f = ('    ' + vfos[vfo].tmpfreq).slice(-4);
        document.getElementById('cf-disp-' + vfo).innerHTML = f.replace(/ /g, '&nbsp;');
        break;
      }

    case '0':
    case '1':
    case '2':
    case '3':
    case '4':
    case '5':
    case '6':
    case '7':
    case '8':
    case '9':
      {
        vfos[vfo].tmpfreq *= 10;
        vfos[vfo].tmpfreq += parseInt(event.key);
        vfos[vfo].tmpfreq %= 10000;
        let f = ('    ' + vfos[vfo].tmpfreq).slice(-4);
        document.getElementById('cf-disp-' + vfo).innerHTML = f.replace(/ /g, '&nbsp;');
        break;
      }

    default:
      //divlog("input_cf " + event.keyCode + " key is " + event.key);
      break;
  }
}

function input_bw(event)
{
  let vfo = 'vfo-a';
  event.preventDefault();
  switch (event.key)
  {
    case 'Home':
    case 'Escape': // keyCode 27
      {
      document.body.onkeydown = rx_canvas_keydown;
      document.getElementById('bw-disp-' + vfo).style.backgroundColor = "transparent";
      let bw = vfos[vfo].get_bw();
      bw = ('    ' + bw).slice(-4);
      document.getElementById('bw-disp-' + vfo).innerHTML = bw.replace(/ /g, '&nbsp;');
      break;
      }

    case 'Enter': // keyCode 13
      document.body.onkeydown = rx_canvas_keydown;
      document.getElementById('bw-disp-' + vfo).style.backgroundColor = "transparent";
      // some validation...
      let cf = vfos[vfo].get_cf();
      let bw = vfos[vfo].tmpfreq;
      let df = Math.round(bw / 2);
      if (df > 1500)
        {
        divlog("BW > 3000?!", 1);
        bw = vfos[vfo].get_bw();
        }
      else if (parseInt(cf) + df > 3000)
        {
        divlog("CF + BW/2 > 3000! ["+cf+','+bw+']', 1);
        bw = vfos[vfo].get_bw();
        }
      else if (cf - df < -3000)
        {
        divlog("CF - BW/2 < -3000! ["+cf+','+bw+']', 1);
        bw = vfos[vfo].get_bw();
        }

      //divlog("input_bw -> bw = " + bw);
      vfos[vfo].set_bw(bw);

      bw = ('    ' + bw).slice(-4);
      document.getElementById('bw-disp-' + vfo).innerHTML = bw.replace(/ /g, '&nbsp;');
      //ctlws.send('SET bpf.' + vfo + '=' + vfos[vfo].get_bpf());
      break;

    case 'Backspace':
      {
        vfos[vfo].tmpfreq = parseInt(vfos[vfo].tmpfreq / 10);
        let f = ('    ' + vfos[vfo].tmpfreq).slice(-4);
        document.getElementById('bw-disp-' + vfo).innerHTML = f.replace(/ /g, '&nbsp;');
        break;
      }

    case '0':
    case '1':
    case '2':
    case '3':
    case '4':
    case '5':
    case '6':
    case '7':
    case '8':
    case '9':
      {
        vfos[vfo].tmpfreq *= 10;
        vfos[vfo].tmpfreq += parseInt(event.key);
        vfos[vfo].tmpfreq %= 10000;
        let f = ('    ' + vfos[vfo].tmpfreq).slice(-4);
        document.getElementById('bw-disp-' + vfo).innerHTML = f.replace(/ /g, '&nbsp;');
        break;
      }

    default:
      //divlog("input_bw " + event.keyCode + " key is " + event.key);
      break;
  }
}

///////////////////////

function ping_server()
{
  if ((audio_context == null) || (!ctlws) || (ctlws.readyState != WebSocket.OPEN))
    return;

  //let data = { "ping": audio_context.currentTime };
  let now = new Date().getTime();
  if (ctlws)
    ctlws.send('RTT ' + now);
  setTimeout(ping_server, 2000);
}

///////////////////////

function band_button_clicked(band)
{
  document.getElementById(band).blur();
  set_band('vfo-a', band);  // updates button background
}

///////////////////////

function mode_button_clicked(mode_sb)
{
  //divlog("mode_button_clicked: " + mode_sb);

  document.getElementById(mode_sb).blur();
  vfos['vfo-a'].set_mode_sb(mode_sb);
}

///////////////////////

function cfgbut_clicked()
{
  document.getElementById('config').style.visibility = "visible";
}

///////////////////////

function config_clicked()
{
  let st = document.getElementById("config").style;
  st.visibility = "hidden";
}
