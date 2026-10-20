// Client for the AgriLingo Flask backend (app.py).
export const API_URL: string =
  (import.meta.env["VITE_API_URL"] as string | undefined) ?? "http://localhost:5000";

export type Sensors = {
  soil_moisture: number | null;
  temperature: number | null;
  humidity: number | null;
  mq135: number | null;
  last_update: string | null;
  connected: boolean;
};
export type Weather = {
  temperature: number | null;
  humidity: number | null;
  apparent_temperature: number | null;
  precipitation: number | null;
  wind_speed: number | null;
  weather_code: number | null;
  updated_at: string | null;
  location_received: boolean;
  error: string | null;
};
export type Environment = { sensors: Sensors; weather: Weather };
export type ChatResult = { response: string; sources: unknown };
export type SpeechResult = {
  transcript: string;
  english_translation: string;
  rag_response: string;
  tamil_response: string;
  sources: unknown;
  audio: string;
  audio_mime_type: string;
};

export type LogLine = { time: string; level: "info" | "ok" | "error"; text: string };
const logListeners = new Set<(l: LogLine) => void>();
export const onLog = (fn: (l: LogLine) => void) => { logListeners.add(fn); return () => { logListeners.delete(fn); }; };
export const log = (level: LogLine["level"], text: string) => {
  const line = { time: new Date().toLocaleTimeString(), level, text };
  logListeners.forEach((fn) => fn(line));
};

const origFetch = (...a: Parameters<typeof fetch>) => globalThis.fetch(...a);
const fetch = async (url: string, init?: RequestInit) => {
  const path = url.replace(API_URL, "");
  log("info", `${init?.method ?? "GET"} ${path}`);
  try {
    const res = await origFetch(url, init);
    log(res.ok ? "ok" : "error", `${res.status} ${path}`);
    return res;
  } catch (e) {
    log("error", `${path} failed: ${(e as Error).message}`);
    throw e;
  }
};

async function handle<T>(res: Response): Promise<T> {
  const body = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(body.error ?? `Request failed (${res.status})`);
  const preview = JSON.stringify(body);
  log("ok", preview.length > 200 ? preview.slice(0, 200) + "…" : preview);
  return body as T;
}

export const getEnvironment = () => fetch(`${API_URL}/environment`).then(handle<Environment>);

export const sendLocation = (latitude: number, longitude: number) =>
  fetch(`${API_URL}/location`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ latitude, longitude }),
  }).then(handle<{ message: string }>);

export const sendChat = (message: string) =>
  fetch(`${API_URL}/chat`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ message }),
  }).then(handle<ChatResult>);

export const sendSpeech = (audio: Blob) => {
  const fd = new FormData();
  fd.append("audio", audio, "speech.webm");
  return fetch(`${API_URL}/speech`, { method: "POST", body: fd }).then(handle<SpeechResult>);
};

export const fmt = (v: number | null | undefined, unit = "") =>
  v === null || v === undefined ? "—" : `${v}${unit}`;
