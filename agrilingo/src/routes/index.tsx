import { createFileRoute } from "@tanstack/react-router";
import { useEffect, useRef, useState } from "react";
import {
  Bell, Search, Home, Sprout, TrendingUp, SlidersHorizontal, LogOut, ArrowUpRight,
  Sun, Waves, Thermometer, Wind, Mic, Square, Play, Send, Loader2,
} from "lucide-react";
import plant from "@/assets/plant.png";
import {
  API_URL, fmt, getEnvironment, sendChat, sendLocation, sendSpeech,
  type Environment, type SpeechResult, type LogLine, onLog,
} from "@/lib/agrilingo";

export const Route = createFileRoute("/")({
  head: () => ({
    meta: [
      { title: "AgriLingo — Live Plant & Farm Assistant" },
      { name: "description", content: "Live soil, air and weather readings with a Tamil voice farming assistant." },
      { property: "og:title", content: "AgriLingo — Live Plant & Farm Assistant" },
      { property: "og:description", content: "Live soil, air and weather readings with a Tamil voice farming assistant." },
    ],
  }),
  component: Index,
});

function Index() {
  const [env, setEnv] = useState<Environment | null>(null);
  const [offline, setOffline] = useState(false);
  const [view, setView] = useState<"plant" | "analytics">("plant");

  useEffect(() => {
    let alive = true;
    const load = () =>
      getEnvironment()
        .then((d) => { if (alive) { setEnv(d); setOffline(false); } })
        .catch(() => alive && setOffline(true));
    load();
    const t = setInterval(load, 5000);
    navigator.geolocation?.getCurrentPosition(
      (p) => sendLocation(p.coords.latitude, p.coords.longitude).then(load).catch(() => {}),
      () => {},
    );
    return () => { alive = false; clearInterval(t); };
  }, []);

  const s = env?.sensors;
  const w = env?.weather;

  return (
    <div className="min-h-screen bg-background p-4 md:p-8">
      <div className="mx-auto max-w-[1600px] rounded-[2rem] bg-stage p-5 shadow-soft md:p-8">
        {/* Header */}
        <header className="flex items-center gap-3">
          <div className="glass grid size-14 place-items-center rounded-full text-2xl font-semibold text-ink">
            <Sprout className="size-6 text-accent" />
          </div>
          <nav className="ml-4 hidden gap-2 md:flex">
            <Pill active={view === "analytics"} onClick={() => setView("analytics")}>Analytics</Pill>
            <Pill active={view === "plant"} onClick={() => setView("plant")}>My Plant</Pill>
          </nav>
          <div className="glass ml-auto hidden h-14 w-full max-w-md items-center rounded-full pl-6 pr-1.5 lg:flex">
            <input placeholder="Search..." className="flex-1 bg-transparent outline-none placeholder:text-muted-foreground" />
            <span className="grid size-11 place-items-center rounded-full bg-card"><Search className="size-5" /></span>
          </div>
          <div className="ml-auto flex gap-2 lg:ml-6">
            <button className="glass relative grid size-14 place-items-center rounded-full">
              <Bell className="size-5" />
              <span className={`absolute right-4 top-4 size-2 rounded-full ${s?.connected ? "bg-primary" : "bg-destructive"}`} />
            </button>
            <div className="glass grid size-14 place-items-center rounded-full font-semibold">FA</div>
          </div>
        </header>

        {offline && (
          <p className="mt-4 rounded-full bg-destructive/10 px-5 py-2 text-sm text-destructive">
            Can't reach the AgriLingo server at {API_URL}. Start app.py to see live readings.
          </p>
        )}

        <div className="mt-8 grid gap-6 lg:grid-cols-[64px_1fr_420px]">
          {/* Side rail */}
          <aside className="hidden flex-col justify-between lg:flex">
            <div className="flex flex-col gap-3">
              {[Home, Sprout, TrendingUp, SlidersHorizontal].map((I, i) => (
                <button key={i} className={`grid size-14 place-items-center rounded-full ${i === 1 ? "bg-card shadow-soft text-accent" : "glass"}`}>
                  <I className="size-5" />
                </button>
              ))}
            </div>
            <button className="glass grid size-14 place-items-center rounded-full"><LogOut className="size-5" /></button>
          </aside>

          {/* Stage */}
          <section className="relative min-h-[620px]">
            <h1 className="text-4xl font-normal tracking-tight text-ink md:text-5xl">
              My Field <span className="text-muted-foreground">Plant</span>
            </h1>
            <p className="mt-3 text-muted-foreground">
              {s?.last_update ? `Sensors updated ${new Date(s.last_update).toLocaleTimeString()}` : "Waiting for sensor data…"}
            </p>

            <div className="pointer-events-none absolute left-[8%] top-[30%] hidden size-[380px] rounded-full border border-card/80 bg-card/30 backdrop-blur-sm md:block" />
            <img src={plant} alt="Monitored plant" width={1024} height={1280}
              className="animate-floaty relative mx-auto mt-6 w-[340px] drop-shadow-2xl md:w-[440px]" />

            <Callout className="right-[4%] top-[22%]" label="Air quality (MQ135)" value={fmt(s?.mq135)} />
            <Callout className="left-[6%] bottom-[14%]" label="Leaf-zone temperature" value={fmt(s?.temperature, " °C")} />
            <Callout className="right-[2%] bottom-[30%]" label="Soil moisture (raw)" value={fmt(s?.soil_moisture)} />
            <Callout className="left-[4%] top-[26%]" label="Humidity" value={fmt(s?.humidity, "%")} />
          </section>

          {/* Right column */}
          <div className="flex flex-col gap-4">
            <WeatherCard env={env} />
            <div className="rounded-[1.75rem] bg-card p-6 shadow-soft">
              <div className="flex items-start justify-between border-b pb-5">
                <div>
                  <h2 className="text-2xl text-ink">Plant Details</h2>
                  <p className="text-sm text-muted-foreground">Real-time conditions.</p>
                </div>
                <span className="grid size-12 place-items-center rounded-full bg-muted"><ArrowUpRight className="size-5" /></span>
              </div>
              <div className="mt-5 grid grid-cols-2 gap-3">
                <Detail icon={Sun} title="Outdoor Temp" value={fmt(w?.temperature, " °C")} />
                <Detail icon={Waves} title="Soil Moisture" value={fmt(s?.soil_moisture)} />
                <Detail icon={Thermometer} title="Humidity Level" value={fmt(s?.humidity, "%")} />
                <Detail icon={Wind} title="Air Quality" value={fmt(s?.mq135)} />
              </div>
            </div>
            <VoiceCard />
          </div>
        </div>
        <ChatBar />
        <Terminal />
      </div>
    </div>
  );
}

function Terminal() {
  const [lines, setLines] = useState<LogLine[]>([]);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => onLog((l) => setLines((p) => [...p.slice(-199), l])), []);
  useEffect(() => { ref.current?.scrollTo({ top: ref.current.scrollHeight }); }, [lines]);
  return (
    <div className="mt-5 rounded-2xl border border-border bg-card/80 p-3 font-mono text-xs">
      <div className="mb-2 flex items-center justify-between text-muted-foreground">
        <span>Terminal</span>
        <button onClick={() => setLines([])} className="hover:text-foreground">Clear</button>
      </div>
      <div ref={ref} className="h-36 overflow-y-auto space-y-0.5">
        {lines.length === 0 && <div className="text-muted-foreground">Waiting for messages…</div>}
        {lines.map((l, i) => (
          <div key={i} className={l.level === "error" ? "text-destructive" : l.level === "ok" ? "text-accent" : "text-foreground"}>
            <span className="text-muted-foreground">[{l.time}]</span> {l.text}
          </div>
        ))}
      </div>
    </div>
  );
}

function Pill({ active, children, onClick }: { active?: boolean; children: React.ReactNode; onClick: () => void }) {
  return (
    <button onClick={onClick} className={`glass flex h-14 items-center gap-2 rounded-full px-8 ${active ? "text-ink" : "text-muted-foreground"}`}>
      {active && <span className="size-2.5 rounded-full bg-accent" />}
      {children}
    </button>
  );
}

function Callout({ className, label, value }: { className: string; label: string; value: string }) {
  return (
    <div className={`absolute hidden border-t border-card pt-3 md:block ${className}`}>
      <p className="text-sm text-muted-foreground">{label}</p>
      <p className="text-2xl text-ink">{value}</p>
    </div>
  );
}

function Detail({ icon: I, title, value }: { icon: typeof Sun; title: string; value: string }) {
  return (
    <div className="rounded-2xl bg-muted p-4">
      <div className="flex items-center gap-2 text-ink"><I className="size-4 text-accent" /><span className="font-medium">{title}</span></div>
      <p className="mt-2 pl-6 text-sm text-muted-foreground">{value}</p>
    </div>
  );
}

function WeatherCard({ env }: { env: Environment | null }) {
  const w = env?.weather;
  const pts = [w?.precipitation, w?.wind_speed, w?.humidity, w?.apparent_temperature, w?.temperature].map((v) => Number(v ?? 0));
  const max = Math.max(...pts, 1);
  const ys = pts.map((v) => 90 - (v / max) * 60);
  const d = `M0 ${ys[0]} ` + ys.map((y, i) => `S${i * 100 - 50} ${y} ${i * 100} ${y}`).join(" ") + " L400 120 L0 120 Z";
  const labels = ["rain", "wind", "humid", "feels", "temp"];
  return (
    <div className="overflow-hidden rounded-[1.75rem] bg-growth text-primary-foreground shadow-soft">
      <div className="px-6 pt-6">
        <div className="flex justify-between"><h2 className="text-2xl">Weather Analysis</h2><span className="text-sm">Live</span></div>
        <p className="border-b border-primary-foreground/15 pb-3 text-sm opacity-80">
          {w?.error ? w.error : w?.location_received ? `Updated ${w.updated_at ? new Date(w.updated_at).toLocaleTimeString() : ""}` : "Allow location for weather"}
        </p>
      </div>
      <div className="relative">
        <span className="absolute left-[72%] top-2 rounded-full bg-ink px-3 py-1 text-xs text-card">● {fmt(w?.temperature, "°C")}</span>
        <svg viewBox="0 0 400 120" className="h-28 w-full" preserveAspectRatio="none">
          <path d={d} className="fill-card/30 stroke-card/70" strokeWidth="2" />
        </svg>
        <div className="flex justify-between px-6 pb-4 text-sm">
          {labels.map((l, i) => <span key={l} title={String(pts[i])} className={i === 4 ? "font-semibold" : "opacity-70"}>{l}</span>)}
        </div>
      </div>
    </div>
  );
}

function VoiceCard() {
  const [rec, setRec] = useState<MediaRecorder | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [res, setRes] = useState<SpeechResult | null>(null);
  const [secs, setSecs] = useState(0);
  const audioRef = useRef<HTMLAudioElement | null>(null);

  useEffect(() => {
    if (!rec) return;
    setSecs(0);
    const t = setInterval(() => setSecs((x) => x + 1), 1000);
    return () => clearInterval(t);
  }, [rec]);

  const start = async () => {
    setErr("");
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const mr = new MediaRecorder(stream);
      const chunks: Blob[] = [];
      mr.ondataavailable = (e) => chunks.push(e.data);
      mr.onstop = async () => {
        stream.getTracks().forEach((t) => t.stop());
        setBusy(true);
        try {
          const r = await sendSpeech(new Blob(chunks, { type: mr.mimeType }));
          setRes(r);
          const a = new Audio(`data:${r.audio_mime_type};base64,${r.audio}`);
          audioRef.current = a;
          a.play().catch(() => {});
        } catch (e) { setErr((e as Error).message); }
        setBusy(false);
      };
      mr.start();
      setRec(mr);
    } catch { setErr("Microphone access was denied."); }
  };
  const stop = () => { rec?.stop(); setRec(null); };

  return (
    <div className="rounded-[1.75rem] bg-sage p-6 text-sage-foreground shadow-soft">
      <div className="flex items-start justify-between border-b border-sage-foreground/20 pb-4">
        <div><h2 className="text-2xl">Ask in Tamil</h2><p className="text-sm opacity-80">Speak your farming question.</p></div>
        <button onClick={rec ? stop : start} disabled={busy}
          className="grid size-12 place-items-center rounded-full bg-sage-foreground text-sage disabled:opacity-50">
          {busy ? <Loader2 className="size-5 animate-spin" /> : rec ? <Square className="size-4" /> : <Mic className="size-5" />}
        </button>
      </div>
      <div className="flex h-16 items-center gap-[3px] py-3">
        {Array.from({ length: 48 }).map((_, i) => (
          <span key={i} className={`w-[2px] flex-1 origin-center rounded-full ${i < 12 ? "bg-primary" : "bg-sage-foreground"} ${rec ? "animate-bar" : ""}`}
            style={{ height: `${20 + ((i * 37) % 80)}%`, animationDelay: `${(i % 8) * 0.1}s` }} />
        ))}
      </div>
      {res && (
        <div className="space-y-1 text-sm">
          <p className="opacity-70">You: {res.transcript}</p>
          <p>{res.tamil_response}</p>
        </div>
      )}
      {err && <p className="text-sm text-destructive-foreground">{err}</p>}
      <div className="mt-3 flex justify-between text-sm opacity-90">
        <button disabled={!res} onClick={() => audioRef.current?.play()} className="flex items-center gap-1 disabled:opacity-40">
          <Play className="size-4" /> Replay
        </button>
        <span>{rec ? `00:${String(secs).padStart(2, "0")}` : busy ? "Thinking…" : "Ready"}</span>
      </div>
    </div>
  );
}

function ChatBar() {
  const [msg, setMsg] = useState("");
  const [log, setLog] = useState<{ q: string; a: string }[]>([]);
  const [busy, setBusy] = useState(false);
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    const q = msg.trim();
    if (!q || busy) return;
    setMsg(""); setBusy(true);
    try { const r = await sendChat(q); setLog((l) => [...l, { q, a: r.response }]); }
    catch (err) { setLog((l) => [...l, { q, a: (err as Error).message }]); }
    setBusy(false);
  };
  return (
    <div className="mt-6">
      {log.length > 0 && (
        <div className="mb-3 max-h-64 space-y-3 overflow-y-auto">
          {log.map((m, i) => (
            <div key={i} className="glass rounded-2xl p-4 text-sm">
              <p className="font-medium text-ink">{m.q}</p>
              <p className="mt-1 whitespace-pre-wrap text-muted-foreground">{m.a}</p>
            </div>
          ))}
        </div>
      )}
      <form onSubmit={submit} className="glass flex h-14 items-center rounded-full pl-6 pr-1.5">
        <input value={msg} onChange={(e) => setMsg(e.target.value)} placeholder="Ask about your crop, soil or weather…"
          className="flex-1 bg-transparent outline-none placeholder:text-muted-foreground" />
        <button className="grid size-11 place-items-center rounded-full bg-primary text-primary-foreground">
          {busy ? <Loader2 className="size-5 animate-spin" /> : <Send className="size-4" />}
        </button>
      </form>
    </div>
  );
}
