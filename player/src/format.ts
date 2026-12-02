// Parsing/validazione minima del payload .demo (la validazione completa è in Python).

import type { Profile } from "./programs";
import type { SceneSlot, Timeline } from "./timeline";

export interface DemoPayload {
  format: string;
  meta: {
    title: string;
    duration_s: number;
    loop: boolean;
    bpm: number;
    beats_per_bar: number;
  };
  timeline: Timeline & { scenes: SceneSlot[] };
  common: string;
  scenes: Record<string, string>;
  render: {
    profile: Profile;
    overrides?: Record<string, Profile>;
    retro?: { internal_resolution: [number, number]; upscale: string };
  };
  text?: string | null;
  post?: { bloom?: { threshold: number; intensity: number; radius: number } };
  quality?: { min_scale?: number; target_fps?: number };
  audio?: string; // Fase 2: sorgente GLSL con mainAudio(out vec4, in float t)
  data?: DataBlock; // dati precalcolati (es. una simulazione) letti dallo shader con dataAt(i)
}

/** Blocco dati del payload: `texels` texel RGBA little-endian, half float (f16) o float (f32), in base64. */
export interface DataBlock {
  format: "f16" | "f32";
  texels: number;
  b64: string;
}

/** Larghezza della texture dati: dataAt(i) legge il texel (i % 1024, i / 1024). */
export const DATA_WIDTH = 1024;
export const MAX_DATA_TEXELS = 65536;

export const MAX_PAYLOAD_BYTES = 1024 * 1024;
export const MAX_SCENE_BYTES = 256 * 1024;

const TRANSITIONS = ["cut", "crossfade", "flash", "fade_black"];
const pos = (v: unknown): boolean => typeof v === "number" && Number.isFinite(v) && v > 0;
const own = (o: object, k: string): boolean => Object.prototype.hasOwnProperty.call(o, k);

export function parsePayload(json: unknown, rawBytes?: number): DemoPayload {
  const p = json as DemoPayload;
  if (!p || typeof p !== "object") throw new Error("Payload is not an object");
  // il limite vale sempre: se il chiamante non conosce i byte grezzi, si misura il JSON
  const size = rawBytes ?? new TextEncoder().encode(JSON.stringify(json)).length;
  if (size > MAX_PAYLOAD_BYTES) {
    throw new Error(`Payload too large: ${size} > ${MAX_PAYLOAD_BYTES} bytes`);
  }
  if (p.format !== "demogen/1") throw new Error(`Unsupported format: ${p.format}`);
  if (!p.meta || typeof p.meta.bpm !== "number" || typeof p.meta.duration_s !== "number") {
    throw new Error("missing or invalid meta");
  }
  const tl = p.timeline;
  if (!tl || !Array.isArray(tl.scenes) || tl.scenes.length === 0) {
    throw new Error("missing timeline.scenes");
  }
  if (!pos(tl.bpm) || !pos(tl.beats_per_bar)) throw new Error("timeline.bpm and beats_per_bar must be > 0");
  for (const s of tl.scenes) {
    if (typeof s.id !== "string" || typeof s.start_bar !== "number" || !pos(s.bars)) {
      throw new Error("invalid SceneSlot (id string, start_bar number, bars > 0)");
    }
    if (s.transition_in !== undefined && !TRANSITIONS.includes(s.transition_in)) {
      throw new Error(`scene ${s.id}: invalid transition_in: ${s.transition_in}`);
    }
  }
  if (typeof p.common !== "string") throw new Error("missing common");
  if (!p.scenes || typeof p.scenes !== "object") throw new Error("missing scenes");
  for (const [id, src] of Object.entries(p.scenes)) {
    if (typeof src !== "string") throw new Error(`scene ${id} is not a string`);
    if (new TextEncoder().encode(src).length > MAX_SCENE_BYTES) {
      throw new Error(`scene ${id} too large`);
    }
  }
  for (const s of tl.scenes) {
    // hasOwnProperty, non `in`: "toString" o "constructor" non sono scene
    if (!own(p.scenes, s.id)) throw new Error(`scene ${s.id} has no source in scenes`);
  }
  if (p.render?.profile !== "modern" && p.render?.profile !== "retro") {
    throw new Error("invalid render.profile");
  }
  if (p.text !== undefined && p.text !== null && typeof p.text !== "string") {
    throw new Error("text must be a string");
  }
  if (p.audio !== undefined) {
    if (typeof p.audio !== "string") throw new Error("audio must be a GLSL string");
    if (new TextEncoder().encode(p.audio).length > MAX_SCENE_BYTES) {
      throw new Error("audio too large");
    }
  }
  if (p.data !== undefined) {
    const d = p.data;
    if (!d || (d.format !== "f16" && d.format !== "f32")) throw new Error("data.format must be f16 or f32");
    const n = d.texels;
    if (!Number.isInteger(n) || n < 1 || n > MAX_DATA_TEXELS) throw new Error(`data.texels must be 1..${MAX_DATA_TEXELS}`);
    if (typeof d.b64 !== "string") throw new Error("data.b64 must be a string");
    // byte decodificati senza decodificare: 3 ogni 4 caratteri, meno il padding
    const bytes = (d.b64.length / 4) * 3 - (d.b64.endsWith("==") ? 2 : d.b64.endsWith("=") ? 1 : 0);
    if (bytes !== n * (d.format === "f16" ? 8 : 16)) throw new Error("data.b64 does not match data.texels");
  }
  return p;
}

/** Texel del blocco dati, a righe intere di DATA_WIDTH (l'ultima completata con zeri): Uint16Array con i bit
 *  half float (f16) o Float32Array (f32), pronti per texImage2D. */
export function decodeData(d: DataBlock): Uint16Array | Float32Array {
  const bin = atob(d.b64);
  const f16 = d.format === "f16";
  const w = Math.min(d.texels, DATA_WIDTH);
  const bytes = new Uint8Array(w * Math.ceil(d.texels / DATA_WIDTH) * (f16 ? 8 : 16));
  for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
  return f16 ? new Uint16Array(bytes.buffer) : new Float32Array(bytes.buffer);
}

export const MAX_TEXT_BYTES = 256;

/** Byte UTF-8 dello scroller (troncati a 256): font.glsl indicizza byte, non caratteri UTF-16. */
function textBytes(text: string | null | undefined): Uint8Array {
  if (!text) return new Uint8Array(0);
  return new TextEncoder().encode(text).subarray(0, MAX_TEXT_BYTES);
}

/** Lunghezza in byte dello scroller come la vede lo shader (uTextLen). */
export function textByteLength(text: string | null | undefined): number {
  return textBytes(text).length;
}

/** Codifica il testo dello scroller in uText[64] (4 byte per int, max 256 byte). */
export function textToUniform(text: string | null | undefined): Int32Array {
  const out = new Int32Array(64);
  const bytes = textBytes(text);
  for (let i = 0; i < bytes.length; i += 4) {
    let v = 0;
    for (let k = 0; k < 4 && i + k < bytes.length; k++) {
      v |= (bytes[i + k] & 0xff) << (8 * k);
    }
    out[(i / 4) | 0] = v | 0;
  }
  return out;
}
