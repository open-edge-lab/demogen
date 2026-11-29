// Funzioni per l'embed nelle pagine web: ingressi (uMouse/uScroll), tetti di fps e DPR, header.
import { describe, expect, it } from "vitest";

import { InputTracker, REST_MOUSE, REST_SCROLL, usesInputs } from "../src/inputs";
import { clampOr } from "../src/player";
import { buildHeader } from "../src/programs";
import { QualityController } from "../src/quality";

type Ev = { type: string; clientX: number; clientY: number; pointerType: string; relatedTarget?: unknown };

/** Finestra finta: registra i listener e li chiama con eventi sintetici. */
function fakeWindow() {
  const ls = new Map<string, (e: unknown) => void>();
  const win = {
    addEventListener: (t: string, f: (e: unknown) => void) => ls.set(t, f),
    removeEventListener: (t: string) => ls.delete(t),
  } as unknown as Window;
  const fire = (e: Partial<Ev> & { type: string }) =>
    ls.get(e.type)?.({ clientX: 0, clientY: 0, pointerType: "mouse", ...e });
  return { win, fire, ls };
}

const RECT = { left: 100, top: 50, width: 400, height: 200 };

describe("InputTracker — puntatore", () => {
  it("a riposo: centro, fuori, non premuto; scroll a metà passaggio", () => {
    const t = new InputTracker();
    expect(t.mouse).toEqual([...REST_MOUSE]);
    expect(t.scroll).toEqual([...REST_SCROLL]);
  });

  it("posizione in [0,1] con origine in basso a sinistra, primo puntatore senza scia", () => {
    const { win, fire } = fakeWindow();
    const t = new InputTracker();
    t.attach(win);
    fire({ type: "pointermove", clientX: 200, clientY: 100 }); // 1/4 da sinistra, 1/4 dall'alto
    t.update(RECT, 800, 0, 0.016);
    expect(t.mouse[0]).toBeCloseTo(0.25);
    expect(t.mouse[1]).toBeCloseTo(0.75);
    // "sopra" sale con la levigatura e arriva a 1
    for (let i = 0; i < 120; i++) t.update(RECT, 800, 0, 0.016);
    expect(t.mouse[2]).toBeCloseTo(1, 3);
    expect(t.mouse[3]).toBeCloseTo(0, 3);
  });

  it("levigatura indipendente dal frame rate", () => {
    const run = (fps: number): number => {
      const { win, fire } = fakeWindow();
      const t = new InputTracker();
      t.attach(win);
      fire({ type: "pointermove", clientX: 100, clientY: 250 }); // angolo in basso a sinistra
      t.update(RECT, 800, 0, 0);
      fire({ type: "pointermove", clientX: 500, clientY: 250 }); // salto a destra
      for (let i = 0; i < fps * 0.1; i++) t.update(RECT, 800, 0, 1 / fps);
      return t.mouse[0];
    };
    expect(run(30)).toBeCloseTo(run(120), 5);
    expect(run(60)).toBeGreaterThan(0.6); // dopo 100 ms (tau 80 ms) è oltre metà strada
  });

  it("premuto solo sopra il canvas; fuori dalla finestra non è più sopra", () => {
    const { win, fire } = fakeWindow();
    const t = new InputTracker();
    t.attach(win);
    fire({ type: "pointerdown", clientX: 300, clientY: 150 });
    for (let i = 0; i < 60; i++) t.update(RECT, 800, 0, 0.016);
    expect(t.mouse[3]).toBeCloseTo(1, 3);
    fire({ type: "pointerup", clientX: 300, clientY: 150 });
    fire({ type: "pointerout", relatedTarget: null });
    for (let i = 0; i < 120; i++) t.update(RECT, 800, 0, 0.016);
    expect(t.mouse[2]).toBeCloseTo(0, 3);
    expect(t.mouse[3]).toBeCloseTo(0, 3);
    // fuori dal canvas la posizione segue lo stesso (oltre 0..1), ma non è "sopra"
    fire({ type: "pointermove", clientX: 700, clientY: 150 });
    for (let i = 0; i < 120; i++) t.update(RECT, 800, 0, 0.016);
    expect(t.mouse[0]).toBeGreaterThan(1);
    expect(t.mouse[2]).toBeCloseTo(0, 3);
  });

  it("al tocco il puntatore c'è solo col dito giù", () => {
    const { win, fire } = fakeWindow();
    const t = new InputTracker();
    t.attach(win);
    fire({ type: "pointerdown", clientX: 300, clientY: 150, pointerType: "touch" });
    for (let i = 0; i < 120; i++) t.update(RECT, 800, 0, 0.016);
    expect(t.mouse[2]).toBeCloseTo(1, 3);
    fire({ type: "pointerup", clientX: 300, clientY: 150, pointerType: "touch" });
    for (let i = 0; i < 120; i++) t.update(RECT, 800, 0, 0.016);
    expect(t.mouse[2]).toBeCloseTo(0, 3);
  });

  it("detach toglie tutti i listener", () => {
    const { win, ls } = fakeWindow();
    const t = new InputTracker();
    t.attach(win);
    expect(ls.size).toBeGreaterThan(0);
    t.detach(win);
    expect(ls.size).toBe(0);
  });
});

describe("InputTracker — scroll", () => {
  it("passaggio nella finestra: 0 entra dal fondo, 1 esce in cima", () => {
    const t = new InputTracker();
    const at = (top: number) => {
      t.update({ left: 0, top, width: 1000, height: 400 }, 800, 0, 0);
      return t.scroll[0];
    };
    expect(at(800)).toBeCloseTo(0); // bordo alto sul fondo della finestra
    expect(at(-400)).toBeCloseTo(1); // bordo basso in cima
    expect(at(200)).toBeCloseTo(0.5); // centrato
    expect(at(2000)).toBe(0); // limitato
  });

  it("pagina scorsa in altezze della finestra, velocità positiva scendendo", () => {
    const t = new InputTracker();
    t.update({ left: 0, top: 0, width: 1000, height: 400 }, 800, 0, 0);
    // scende di 1/4 di finestra ogni 1/60 s per mezzo secondo: 15 altezze/s
    for (let i = 1; i <= 30; i++) t.update({ left: 0, top: -200 * i, width: 1000, height: 400 }, 800, 200 * i, 1 / 60);
    expect(t.scroll[1]).toBeCloseTo(7.5);
    expect(t.scroll[2]).toBeGreaterThan(14);
    // fermo: la velocità torna a zero
    for (let i = 0; i < 120; i++) t.update({ left: 0, top: -6000, width: 1000, height: 400 }, 800, 6000, 1 / 60);
    expect(Math.abs(t.scroll[2])).toBeLessThan(0.01);
  });
});

describe("usesInputs", () => {
  it("riconosce uMouse/uScroll come parole intere, non nei nomi più lunghi", () => {
    expect(usesInputs(["float d = length(fragCoord - uMouse.xy);"])).toBe(true);
    expect(usesInputs(["", "float s = uScroll.x;"])).toBe(true);
    expect(usesInputs(["float uMouseX = 1.0; vec2 iMouse;"])).toBe(false);
  });
});

describe("tetti per l'embed", () => {
  it("clampOr: numeri validi limitati, il resto al default", () => {
    expect(clampOr(30, 1, 240, 60)).toBe(30);
    expect(clampOr(1000, 1, 240, 60)).toBe(240);
    expect(clampOr(0.1, 0.25, 4, 2)).toBe(0.25);
    for (const bad of [NaN, undefined, null, 0, -5, Infinity]) expect(clampOr(bad, 1, 240, 60)).toBe(60);
  });

  it("setTargetFps cambia il pacing al volo", () => {
    const qc = new QualityController({ targetFps: 60, minScale: 0.5, bloom: false });
    qc.setTargetFps(30);
    expect(qc.targetFps).toBe(30);
    let rendered = 0;
    for (let i = 0; i < 120; i++) if (qc.shouldRender((i * 1000) / 60)) rendered++;
    expect(rendered).toBeGreaterThanOrEqual(59);
    expect(rendered).toBeLessThanOrEqual(61);
  });
});

describe("header", () => {
  it("dichiara uMouse (vec4) e uScroll (vec3)", () => {
    const h = buildHeader({ bpm: 120, retro: false, withText: false, hasMap: false });
    expect(h).toContain("uniform vec4  uMouse;");
    expect(h).toContain("uniform vec3  uScroll;");
  });
});
