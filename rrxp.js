import React, { useMemo, useState } from "react";
import { motion } from "framer-motion";
import { Radio, Wifi, WifiOff, Volume2, VolumeX, Play, Square, Antenna, Activity } from "lucide-react";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";

const bands = [
  { name: "160 m", min: 1.81, max: 2.0, initial: 1.9 },
  { name: "80 m", min: 3.5, max: 3.8, initial: 3.65 },
  { name: "60 m", min: 5.3515, max: 5.3665, initial: 5.357 },
  { name: "40 m", min: 7.0, max: 7.2, initial: 7.1 },
  { name: "30 m", min: 10.1, max: 10.15, initial: 10.12 },
];

const initialSdrs = Array.from({ length: 4 }, (_, i) => ({
  id: `rp-${i + 1}`,
  name: `Red Pitaya ${i + 1}`,
  antenna: `Beverage ${i + 1}`,
  online: true,
  latency: 18 + i * 4,
  load: 31 + i * 8,
}));

export default function RedPitayaDashboard() {
  const [sdrs, setSdrs] = useState(initialSdrs);
  const [selected, setSelected] = useState("rp-1");
  const [activeBand, setActiveBand] = useState("80 m");
  const [frequency, setFrequency] = useState(3.65);
  const [mode, setMode] = useState("LSB");
  const [playing, setPlaying] = useState(false);
  const [muted, setMuted] = useState(false);
  const [volume, setVolume] = useState(72);

  const selectedSdr = useMemo(() => sdrs.find((s) => s.id === selected), [sdrs, selected]);
  const selectedBand = bands.find((b) => b.name === activeBand) || bands[1];

  const selectBand = (band) => {
    setActiveBand(band.name);
    setFrequency(band.initial);
    setMode(band.name === "30 m" ? "CW" : band.name === "60 m" ? "USB" : "LSB");
  };

  const toggleNode = (id) => {
    setSdrs((items) => items.map((item) => item.id === id ? { ...item, online: !item.online } : item));
    if (id === selected) setPlaying(false);
  };

  return (
    <main className="min-h-screen bg-slate-950 text-slate-100 p-4 md:p-7">
      <div className="mx-auto max-w-7xl space-y-5">
        <header className="flex flex-col gap-3 md:flex-row md:items-end md:justify-between">
          <div>
            <div className="flex items-center gap-2 text-cyan-400 text-sm font-medium"><Antenna size={17}/> Beverage diversity receiver</div>
            <h1 className="text-2xl md:text-4xl font-semibold tracking-tight">Red Pitaya HF Control</h1>
            <p className="text-slate-400 mt-1">4 ontvangers · 5 gelijktijdige amateurbanden · WebRTC-audio</p>
          </div>
          <div className="flex gap-2 text-xs">
            <span className="rounded-full bg-emerald-500/15 text-emerald-300 px-3 py-1.5">Signaling verbonden</span>
            <span className="rounded-full bg-cyan-500/15 text-cyan-300 px-3 py-1.5">ICE: host</span>
          </div>
        </header>

        <section className="grid gap-3 md:grid-cols-4">
          {sdrs.map((sdr) => (
            <motion.button key={sdr.id} whileTap={{ scale: 0.98 }} onClick={() => setSelected(sdr.id)} className={`text-left rounded-2xl border p-4 transition ${selected === sdr.id ? "border-cyan-400 bg-cyan-400/10" : "border-slate-800 bg-slate-900 hover:border-slate-600"}`}>
              <div className="flex items-center justify-between">
                <Radio className={sdr.online ? "text-cyan-400" : "text-slate-600"} size={20}/>
                {sdr.online ? <Wifi className="text-emerald-400" size={17}/> : <WifiOff className="text-rose-400" size={17}/>} 
              </div>
              <div className="mt-3 font-semibold">{sdr.name}</div>
              <div className="text-sm text-slate-400">{sdr.antenna}</div>
              <div className="mt-3 flex justify-between text-xs text-slate-500"><span>{sdr.online ? `${sdr.latency} ms` : "offline"}</span><span>FPGA {sdr.load}%</span></div>
            </motion.button>
          ))}
        </section>

        <section className="grid gap-5 lg:grid-cols-[1fr_330px]">
          <Card className="rounded-2xl border-slate-800 bg-slate-900 text-slate-100 shadow-2xl">
            <CardContent className="p-5">
              <div className="flex items-center justify-between gap-3">
                <div><div className="text-sm text-slate-400">Actieve ontvanger</div><div className="text-xl font-semibold">{selectedSdr?.name} · {selectedSdr?.antenna}</div></div>
                <Button variant="outline" className="border-slate-700 bg-transparent" onClick={() => toggleNode(selected)}>{selectedSdr?.online ? "Simuleer offline" : "Herstel verbinding"}</Button>
              </div>

              <div className="mt-5 grid grid-cols-5 gap-2">
                {bands.map((band) => <button key={band.name} onClick={() => selectBand(band)} className={`rounded-xl px-2 py-3 font-medium ${activeBand === band.name ? "bg-cyan-400 text-slate-950" : "bg-slate-800 text-slate-300 hover:bg-slate-700"}`}>{band.name}</button>)}
              </div>

              <div className="mt-5 rounded-2xl overflow-hidden border border-slate-800 bg-slate-950">
                <div className="h-56 relative bg-[linear-gradient(to_bottom,rgba(34,211,238,.08),transparent),repeating-linear-gradient(to_right,transparent_0,transparent_79px,rgba(148,163,184,.12)_80px),repeating-linear-gradient(to_bottom,transparent_0,transparent_43px,rgba(148,163,184,.1)_44px)]">
                  <div className="absolute inset-x-0 bottom-0 h-28 opacity-80" style={{clipPath:"polygon(0 86%,4% 72%,8% 91%,13% 40%,16% 85%,22% 62%,26% 94%,32% 52%,36% 78%,42% 22%,45% 75%,50% 93%,56% 63%,61% 80%,67% 34%,70% 88%,77% 55%,82% 92%,88% 68%,93% 83%,100% 48%,100% 100%,0 100%)", background:"linear-gradient(180deg,#22d3ee,#0e7490)"}} />
                  <div className="absolute top-3 left-4 text-xs text-slate-500">Wideband spectrum · {selectedBand.min.toFixed(4)}–{selectedBand.max.toFixed(4)} MHz</div>
                  <div className="absolute top-0 bottom-0 left-1/2 w-px bg-amber-300 shadow-[0_0_12px_#fcd34d]" />
                </div>
                <div className="p-4 flex flex-col md:flex-row gap-4 md:items-center md:justify-between">
                  <div><div className="text-xs text-slate-500">Afstemfrequentie</div><div className="font-mono text-3xl text-cyan-300">{frequency.toFixed(5)} MHz</div></div>
                  <div className="flex items-center gap-2">
                    {["LSB","USB","CW","AM"].map((m) => <button key={m} onClick={() => setMode(m)} className={`rounded-lg px-3 py-2 text-sm ${mode === m ? "bg-amber-300 text-slate-950" : "bg-slate-800 text-slate-300"}`}>{m}</button>)}
                  </div>
                </div>
              </div>

              <input aria-label="Frequentie" className="mt-5 w-full accent-cyan-400" type="range" min={selectedBand.min} max={selectedBand.max} step="0.00001" value={frequency} onChange={(e) => setFrequency(Number(e.target.value))}/>
            </CardContent>
          </Card>

          <div className="space-y-5">
            <Card className="rounded-2xl border-slate-800 bg-slate-900 text-slate-100">
              <CardContent className="p-5">
                <div className="flex items-center gap-2 font-semibold"><Volume2 className="text-cyan-400" size={19}/> WebRTC Audio</div>
                <div className="mt-4 rounded-xl bg-slate-950 p-4">
                  <div className="flex justify-between text-sm"><span>Status</span><span className={playing ? "text-emerald-400" : "text-slate-500"}>{playing ? "streaming" : "gestopt"}</span></div>
                  <div className="mt-2 flex justify-between text-sm"><span>Codec</span><span className="text-slate-300">Opus · 48 kHz</span></div>
                  <div className="mt-2 flex justify-between text-sm"><span>Latency</span><span className="text-slate-300">{playing ? `${selectedSdr?.latency} ms` : "—"}</span></div>
                </div>
                <div className="mt-4 flex gap-2">
                  <Button disabled={!selectedSdr?.online} className="flex-1 bg-cyan-400 text-slate-950 hover:bg-cyan-300" onClick={() => setPlaying(!playing)}>{playing ? <Square size={17}/> : <Play size={17}/>} {playing ? "Stop" : "Luister"}</Button>
                  <Button variant="outline" className="border-slate-700 bg-transparent" onClick={() => setMuted(!muted)}>{muted ? <VolumeX size={18}/> : <Volume2 size={18}/>}</Button>
                </div>
                <input aria-label="Volume" className="mt-4 w-full accent-cyan-400" type="range" min="0" max="100" value={volume} onChange={(e) => setVolume(Number(e.target.value))}/>
                <div className="text-right text-xs text-slate-500">Volume {muted ? 0 : volume}%</div>
              </CardContent>
            </Card>

            <Card className="rounded-2xl border-slate-800 bg-slate-900 text-slate-100">
              <CardContent className="p-5">
                <div className="flex items-center gap-2 font-semibold"><Activity className="text-amber-300" size={19}/> Bandprocessen</div>
                <div className="mt-4 space-y-3">
                  {bands.map((b, i) => <div key={b.name} className="flex items-center justify-between text-sm"><span>{b.name}</span><span className="flex items-center gap-2 text-emerald-400"><span className="h-2 w-2 rounded-full bg-emerald-400 animate-pulse"/> DDC {i + 1}</span></div>)}
                </div>
              </CardContent>
            </Card>
          </div>
        </section>
      </div>
    </main>
  );
}