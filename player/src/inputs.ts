// Ingressi della pagina per gli shader: puntatore (uMouse) e scroll (uScroll).
// I listener stanno sulla finestra, non sul canvas: uno sfondo sotto ai contenuti (pointer-events: none)
// riceve lo stesso la posizione del puntatore. I valori si levigano qui, frame per frame: lo shader non
// ha memoria tra un frame e l'altro. Logica pura in update(), testabile senza DOM.

export interface Rect {
  left: number;
  top: number;
  width: number;
  height: number;
}

/** A riposo (harness, immagini fisse, nessun puntatore ancora): puntatore al centro e assente. */
export const REST_MOUSE: readonly number[] = [0.5, 0.5, 0, 0];
/** A riposo: il canvas a metà del suo passaggio nella finestra (come un canvas a tutta pagina), pagina in cima. */
export const REST_SCROLL: readonly number[] = [0.5, 0, 0];

/** true se una scena (o il common) legge uMouse o uScroll: solo allora servono listener e misure. */
export function usesInputs(sources: string[]): boolean {
  return sources.some((s) => /\bu(Mouse|Scroll)\b/.test(s));
}

/** Levigatura esponenziale indipendente dal frame rate (tau in secondi). */
function ease(cur: number, target: number, dt: number, tau: number): number {
  return cur + (target - cur) * (1 - Math.exp(-dt / tau));
}

const clamp01 = (v: number): number => Math.max(0, Math.min(1, v));

export class InputTracker {
  /** xy: puntatore in [0,1] sul canvas, origine in basso a sinistra (fuori dal canvas anche oltre 0..1);
   *  z: 1 col puntatore sopra il canvas; w: 1 col tasto premuto sopra il canvas (z e w levigati). */
  readonly mouse = [...REST_MOUSE];
  /** x: passaggio del canvas nella finestra, 0 = il bordo alto entra dal fondo, 1 = il bordo basso esce in
   *  cima; y: pagina scorsa, in altezze della finestra; z: velocità di scroll in altezze/s (levigata,
   *  positiva scendendo). */
  readonly scroll = [...REST_SCROLL];
  private cx = 0;
  private cy = 0;
  private seen = false; // un puntatore c'è stato: prima resta al centro
  private snapped = false;
  private inWin = false;
  private down = false;
  private touch = false;
  private prevTop: number | null = null;

  private readonly onPointer = (e: PointerEvent): void => {
    this.cx = e.clientX;
    this.cy = e.clientY;
    this.seen = this.inWin = true;
    this.touch = e.pointerType === "touch";
    if (e.type === "pointerdown") this.down = true;
    else if (e.type !== "pointermove") this.down = false; // pointerup, pointercancel
  };

  private readonly onOut = (e: PointerEvent): void => {
    if (!e.relatedTarget) this.inWin = false; // uscito dalla finestra
  };

  private readonly onBlur = (): void => {
    this.inWin = this.down = false;
  };

  attach(win: Window): void {
    for (const t of ["pointermove", "pointerdown", "pointerup", "pointercancel"]) {
      win.addEventListener(t, this.onPointer as EventListener, { passive: true });
    }
    win.addEventListener("pointerout", this.onOut as EventListener, { passive: true });
    win.addEventListener("blur", this.onBlur);
  }

  detach(win: Window): void {
    for (const t of ["pointermove", "pointerdown", "pointerup", "pointercancel"]) {
      win.removeEventListener(t, this.onPointer as EventListener);
    }
    win.removeEventListener("pointerout", this.onOut as EventListener);
    win.removeEventListener("blur", this.onBlur);
  }

  /** Aggiorna mouse e scroll: r = rettangolo del canvas (px CSS), vh = altezza della finestra,
   *  scrollY = scroll della pagina, dt = secondi dall'aggiornamento precedente (0 al primo). */
  update(r: Rect, vh: number, scrollY: number, dt: number): void {
    const m = this.mouse;
    const x = (this.cx - r.left) / (r.width || 1);
    const y = 1 - (this.cy - r.top) / (r.height || 1);
    // al tocco il puntatore esiste solo mentre il dito è giù
    const present = this.inWin && (!this.touch || this.down);
    const over = present && x >= 0 && x <= 1 && y >= 0 && y <= 1 ? 1 : 0;
    if (this.seen && !this.snapped) {
      m[0] = x; // primo puntatore: ci si salta, nessuna scia dal centro
      m[1] = y;
      this.snapped = true;
    } else if (present) {
      m[0] = ease(m[0], x, dt, 0.08);
      m[1] = ease(m[1], y, dt, 0.08);
    }
    m[2] = ease(m[2], over, dt, 0.2);
    m[3] = ease(m[3], over && this.down ? 1 : 0, dt, 0.08);

    const s = this.scroll;
    const h = vh || 1;
    s[0] = clamp01((h - r.top) / (h + r.height));
    s[1] = Math.max(0, scrollY / h);
    // velocità dallo spostamento del canvas: vale anche dentro un contenitore che scorre
    const v = this.prevTop === null || dt <= 0 ? 0 : (this.prevTop - r.top) / h / dt;
    this.prevTop = r.top;
    s[2] = ease(s[2], v, dt, 0.15);
  }
}
