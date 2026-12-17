export type DoorName = "main" | "side";
export type TimePeriod = "morning" | "afternoon" | "evening";
export type VoiceEngine = "gtts" | "edge_tts" | "cloned_voice";

export interface SystemStatus {
  project: string;
  mqtt_connected: boolean;
  workflow_state: string;
  robot_state: string;
  current_door: DoorName | null;
  pending_door: DoorName | null;
  dist_cm: number | null;
  owner_speaking: boolean;
  last_updated_ts: number | null;
  voice_engine: VoiceEngine;
  active_profile: string;
  modules: Record<string, Record<string, unknown>>;
}

export interface VisitorRecord {
  ts: number;
  iso_time: string;
  door: DoorName;
  confidence: number;
  snapshot_path?: string;
  crop_path?: string;
  snapshot_url?: string | null;
  crop_url?: string | null;
}

export interface GreetingsPayload {
  engine: VoiceEngine;
  tts_voice: string;
  active_profile: string;
  greetings: Record<TimePeriod, Record<DoorName, string>>;
}

export interface VoiceProfile {
  id: string;
  display_name: string;
  filename: string;
  size_bytes: number;
  created_at: string;
  clone_voice_id: string;
  audio_url: string;
}

export interface VoiceProfilesPayload {
  engine: VoiceEngine;
  tts_voice: string;
  active_profile: string;
  profiles: VoiceProfile[];
}

const STORAGE_BASE_URL_KEY = "smarthome_api_base_url";

export function getApiBaseUrl(): string {
  return (localStorage.getItem(STORAGE_BASE_URL_KEY) || "").replace(/\/+$/, "");
}

export function setApiBaseUrl(url: string): void {
  const clean = url.trim().replace(/\/+$/, "");
  if (clean) localStorage.setItem(STORAGE_BASE_URL_KEY, clean);
  else localStorage.removeItem(STORAGE_BASE_URL_KEY);
}

export function resolveAssetUrl(path?: string | null): string {
  if (!path) return "";
  if (path.startsWith("http://") || path.startsWith("https://")) return path;
  return `${getApiBaseUrl()}${path}`;
}

async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${getApiBaseUrl()}${path}`, {
    ...init,
    headers: {
      ...(init?.body instanceof FormData ? {} : { "Content-Type": "application/json" }),
      ...(init?.headers || {}),
    },
  });
  if (!res.ok) {
    const text = await res.text();
    throw new Error(text || `HTTP ${res.status}`);
  }
  return res.json() as Promise<T>;
}

export const api = {
  healthReady: () => requestJson<{ ready: boolean; mqtt_connected: boolean; project: string }>("/health/ready"),
  getStatus: () => requestJson<SystemStatus>("/api/status"),
  getVisitors: (door?: DoorName | "") =>
    requestJson<{ count: number; items: VisitorRecord[] }>(
      `/api/visitors?limit=40${door ? `&door=${door}` : ""}`
    ),
  setTakeover: (owner_speaking: boolean) =>
    requestJson<{ ok: boolean }>("/api/owner/takeover", {
      method: "POST",
      body: JSON.stringify({ owner_speaking }),
    }),
  returnHome: () => requestJson<{ ok: boolean }>("/api/robot/return", { method: "POST" }),
  estop: () => requestJson<{ ok: boolean }>("/api/robot/estop", { method: "POST" }),
  getGreetings: () => requestJson<GreetingsPayload>("/api/greetings"),
  updateGreeting: (period: TimePeriod, door: DoorName, text: string) =>
    requestJson<{ ok: boolean; regenerated_file?: string }>("/api/greetings", {
      method: "PUT",
      body: JSON.stringify({ period, door, text }),
    }),
  speakText: (text: string) =>
    requestJson<{ ok: boolean; played: boolean }>("/api/voice/speak", {
      method: "POST",
      body: JSON.stringify({ text }),
    }),
  getVoiceProfiles: () => requestJson<VoiceProfilesPayload>("/api/voice/profiles"),
  uploadVoiceProfile: (displayName: string, blob: Blob, filename = "sample.webm") => {
    const fd = new FormData();
    fd.append("display_name", displayName);
    fd.append("file", blob, filename);
    return requestJson<{ ok: boolean; profile: VoiceProfile }>("/api/voice/profiles/upload", {
      method: "POST",
      body: fd,
    });
  },
  deleteVoiceProfile: (id: string) =>
    requestJson<{ ok: boolean }>(`/api/voice/profiles/${encodeURIComponent(id)}`, {
      method: "DELETE",
    }),
  updateVoiceEngine: (engine: VoiceEngine, active_profile?: string) =>
    requestJson<{ ok: boolean }>("/api/voice/engine", {
      method: "PUT",
      body: JSON.stringify({ engine, active_profile }),
    }),
};
