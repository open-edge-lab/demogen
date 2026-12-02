import { describe, expect, it } from "vitest";

import { Compositor } from "../src/compositor";
import { isSoftwareRenderer } from "../src/gl";
import { buildFragment, buildHeader } from "../src/programs";

describe("buildHeader", () => {
  it("include uniform di sync, BPM e forward declaration di mainImage", () => {
    const h = buildHeader({ bpm: 128, retro: false, withText: true, hasMap: true });
    expect(h).toContain("#version 300 es");
    expect(h).toContain("uniform float uBeat;");
    expect(h).toContain("uniform highp int uText[64];");
    expect(h).toContain("#define BPM 128.0000");
    expect(h).not.toContain("PROFILE_RETRO");
    expect(h).toContain("void mainImage(out vec4 fragColor, in vec2 fragCoord);");
  });

  it("aggiunge PROFILE_RETRO solo per il profilo retro", () => {
    expect(buildHeader({ bpm: 120, retro: true, withText: false, hasMap: false })).toContain(
      "#define PROFILE_RETRO",
    );
    expect(buildHeader({ bpm: 120, retro: false, withText: false, hasMap: false })).not.toContain(
      "PROFILE_RETRO",
    );
  });

  it("map: forward declaration se la scena la definisce, default altrimenti", () => {
    const withMap = buildHeader({ bpm: 120, retro: false, withText: false, hasMap: true });
    expect(withMap).toContain("float map(vec3 p);");
    expect(withMap).not.toContain("return 1e9");
    const noMap = buildHeader({ bpm: 120, retro: false, withText: false, hasMap: false });
    expect(noMap).toContain("float map(vec3 p) { return 1e9; }");
  });

  it("uData e dataAt solo se il payload ha un blocco dati", () => {
    const h = buildHeader({ bpm: 120, retro: false, withText: false, hasMap: false, dataLen: 300 });
    expect(h).toContain("uniform highp sampler2D uData;");
    expect(h).toContain("#define DATA_LEN 300");
    expect(h).toContain("vec4 dataAt(int i)");
    for (const dataLen of [undefined, 0]) {
      expect(buildHeader({ bpm: 120, retro: false, withText: false, hasMap: false, dataLen })).not.toContain("uData");
    }
  });
});

describe("buildFragment", () => {
  it("ordine: header, common, main, corpo utente", () => {
    const frag = buildFragment("H", "C", "void mainImage(out vec4 c, in vec2 p){ c = vec4(1.0); }");
    expect(frag.indexOf("H")).toBeLessThan(frag.indexOf("C"));
    expect(frag.indexOf("C")).toBeLessThan(frag.indexOf("void main()"));
    expect(frag.indexOf("void main()")).toBeLessThan(frag.indexOf("void mainImage(out vec4 c"));
    expect(frag).toContain("mainImage(demogen_FragColor, gl_FragCoord.xy + uJitter)");
  });
});

describe("isSoftwareRenderer", () => {
  it("riconosce SwiftShader/llvmpipe come CPU", () => {
    expect(isSoftwareRenderer("ANGLE (Google, Vulkan 1.3.0 (SwiftShader Device (Subzero)))")).toBe(true);
    expect(isSoftwareRenderer("llvmpipe (LLVM 17.0.6, 256 bits)")).toBe(true);
  });
  it("non marchia le GPU reali come software", () => {
    expect(isSoftwareRenderer("Apple M3 Pro")).toBe(false);
    expect(isSoftwareRenderer("ANGLE (Intel, Intel(R) UHD Graphics 620, Direct3D11)")).toBe(false);
  });
});

describe("Compositor.setData", () => {
  // solo le chiamate che setData fa: niente contesto vero
  function fakeGl() {
    const calls: { x: number; y: number; w: number; src: number }[] = [];
    const gl = {
      TEXTURE0: 0x84c0, TEXTURE7: 0x84c7, TEXTURE_2D: 0x0de1, RGBA: 0x1908, FLOAT: 0x1406,
      activeTexture: () => {}, bindTexture: () => {},
      texSubImage2D: (_t: number, _l: number, x: number, y: number, w: number, h: number, _f: number, _ty: number,
        _v: Float32Array, src: number) => {
        expect(h).toBe(1);
        calls.push({ x, y, w, src });
      },
    };
    return { gl, calls };
  }

  it("riscrive i texel da offset in poi, spezzando sulle righe da 1024", () => {
    const { gl, calls } = fakeGl();
    const values = new Float32Array(4 * 1500);
    Compositor.prototype.setData.call({ gl, data: {} } as unknown as Compositor, 900, values);
    // 124 texel in fondo alla riga 0, 1024 della riga 1, gli ultimi 352 nella riga 2
    expect(calls).toEqual([
      { x: 900, y: 0, w: 124, src: 0 },
      { x: 0, y: 1, w: 1024, src: 4 * 124 },
      { x: 0, y: 2, w: 352, src: 4 * 1148 },
    ]);
  });

  it("senza blocco dati non fa niente", () => {
    const { gl, calls } = fakeGl();
    Compositor.prototype.setData.call({ gl, data: null } as unknown as Compositor, 0, new Float32Array(8));
    expect(calls).toEqual([]);
  });
});
