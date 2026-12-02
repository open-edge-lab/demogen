import { describe, expect, it } from "vitest";

import { decodeData, parsePayload, textToUniform, MAX_PAYLOAD_BYTES } from "../src/format";

const basePayload = {
  format: "demogen/1",
  meta: { title: "t", duration_s: 8, loop: false, bpm: 120, beats_per_bar: 4 },
  timeline: {
    bpm: 120,
    beats_per_bar: 4,
    scenes: [{ id: "s1", start_bar: 0, bars: 4, transition_in: "cut", transition_bars: 0 }],
  },
  common: "",
  scenes: { s1: "void mainImage(out vec4 c, in vec2 p){ c = vec4(1.0); }" },
  render: { profile: "modern" },
};

describe("parsePayload", () => {
  it("accetta un payload valido", () => {
    const p = parsePayload(basePayload);
    expect(p.meta.bpm).toBe(120);
  });

  it("rifiuta formati sconosciuti", () => {
    expect(() => parsePayload({ ...basePayload, format: "demogen/2" })).toThrow(/Unsupported format/);
  });

  it("rifiuta scena senza sorgente", () => {
    expect(() =>
      parsePayload({ ...basePayload, scenes: {} }),
    ).toThrow(/has no source/);
  });

  it("rifiuta payload oltre il limite", () => {
    expect(() => parsePayload(basePayload, MAX_PAYLOAD_BYTES + 1)).toThrow(/too large/);
  });
});

describe("textToUniform", () => {
  it("compatta 4 caratteri ASCII per int (little-endian)", () => {
    const u = textToUniform("AB");
    // 'A'=0x41, 'B'=0x42 → 0x4241
    expect(u[0]).toBe(0x4241);
    expect(u[1]).toBe(0);
  });

  it("tronca a 256 caratteri e gestisce stringa vuota", () => {
    expect(textToUniform("").every((v) => v === 0)).toBe(true);
    const long = "x".repeat(300);
    const u = textToUniform(long);
    expect(u[63]).not.toBe(0); // 256 caratteri = 64 int pieni
  });
});

describe("data (blocco dati per dataAt)", () => {
  // 2 texel f16: 1.0 = 0x3C00, -2.0 = 0xC000, 0.5 = 0x3800, 0 = 0x0000
  const halfs = new Uint16Array([0x3c00, 0xc000, 0x3800, 0, 0x3c00, 0x3c00, 0x3c00, 0x3c00]);
  const b64 = Buffer.from(halfs.buffer).toString("base64");

  it("accetta un blocco f16 coerente e lo decodifica a righe intere", () => {
    const p = parsePayload({ ...basePayload, data: { format: "f16", texels: 2, b64 } });
    const t = decodeData(p.data!);
    expect(t).toBeInstanceOf(Uint16Array);
    expect(Array.from(t)).toEqual(Array.from(halfs));
  });

  it("f32: Float32Array, ultima riga completata con zeri", () => {
    const f = new Float32Array(4 * 1025).fill(0.25);
    const d = { format: "f32" as const, texels: 1025, b64: Buffer.from(f.buffer).toString("base64") };
    const t = decodeData(parsePayload({ ...basePayload, data: d }).data!);
    expect(t).toBeInstanceOf(Float32Array);
    expect(t.length).toBe(2 * 1024 * 4);
    expect(t[4 * 1024]).toBe(0.25);
    expect(t[4 * 1025]).toBe(0);
  });

  it("rifiuta formato, numero di texel e lunghezza sbagliati", () => {
    const bad = (data: unknown) => () => parsePayload({ ...basePayload, data } as never);
    expect(bad({ format: "u8", texels: 2, b64 })).toThrow(/data.format/);
    expect(bad({ format: "f16", texels: 0, b64 })).toThrow(/data.texels/);
    expect(bad({ format: "f16", texels: 1.5, b64 })).toThrow(/data.texels/);
    expect(bad({ format: "f16", texels: 3, b64 })).toThrow(/does not match/);
    expect(bad({ format: "f32", texels: 2, b64 })).toThrow(/does not match/);
  });
});
