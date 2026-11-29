// Custom element <demogen-player src="...demo"> per l'embed (usato anche
// dall'HTML standalone del bundle).
//
// Attributi: src, autoplay ("none" = fermo), loop, poster (immagine mostrata subito e tolta con una
// dissolvenza al primo frame; resta se WebGL2 manca o lo shader non compila), fps, max-dpr, keep-playing
// (non fermarsi fuori dallo schermo). fps, max-dpr e loop si possono cambiare anche dopo il caricamento.

import { Player } from "./player";
import { parsePayload } from "./format";

// Base-safe: in ambienti senza DOM (node/SSR) l'import non deve crashare.
const ElementBase: typeof HTMLElement =
  typeof HTMLElement === "undefined" ? (class {} as unknown as typeof HTMLElement) : HTMLElement;

const POSTER_FADE_MS = 400;

export class DemogenPlayerElement extends ElementBase {
  static get observedAttributes(): string[] {
    return ["src", "autoplay", "loop", "fps", "max-dpr"];
  }

  player: Player | null = null;
  private canvas: HTMLCanvasElement | null = null;
  private poster: HTMLImageElement | null = null;
  private abort: AbortController | null = null;

  connectedCallback(): void {
    // idempotente: spostare l'elemento nel DOM non deve creare un secondo canvas/player
    if (this.player || this.abort) return;
    const abort = new AbortController();
    this.abort = abort;
    this.showPoster(); // subito, prima del fetch e della compilazione degli shader
    void this.boot(abort.signal).catch((e) => this.fail(e, abort.signal));
  }

  attributeChangedCallback(name: string): void {
    const p = this.player;
    if (!p) return; // prima del caricamento li legge boot()
    if (name === "fps") p.targetFps = this.num("fps");
    else if (name === "max-dpr") p.maxDpr = this.num("max-dpr");
    else if (name === "loop") p.setLoop(this.hasAttribute("loop"));
  }

  /** Attributo numerico (NaN se manca: il player usa il suo default). */
  private num(name: string): number {
    const v = this.getAttribute(name);
    return v === null ? NaN : Number(v);
  }

  private showPoster(): void {
    const src = this.getAttribute("poster");
    if (!src || this.poster) return;
    // sopra al canvas: fino al primo frame il canvas è vuoto (nero)
    if (getComputedStyle(this).position === "static") this.style.position = "relative";
    const img = document.createElement("img");
    img.alt = "";
    img.decoding = "async";
    img.setAttribute("aria-hidden", "true");
    img.style.cssText = "position:absolute;inset:0;width:100%;height:100%;object-fit:cover;z-index:1;" +
      `pointer-events:none;transition:opacity ${POSTER_FADE_MS}ms`;
    img.src = src;
    this.appendChild(img);
    this.poster = img;
  }

  private hidePoster(): void {
    const img = this.poster;
    if (!img) return;
    this.poster = null;
    img.style.opacity = "0";
    setTimeout(() => img.remove(), POSTER_FADE_MS + 50);
  }

  private async boot(signal: AbortSignal): Promise<void> {
    const src = this.getAttribute("src");
    let payload: unknown;
    if (src) {
      const res = await fetch(src, { signal });
      if (!res.ok) throw new Error(`fetch ${src}: HTTP ${res.status}`);
      payload = await res.json();
    } else {
      // Il parser upgrada l'elemento quando trova il tag di apertura, prima che i
      // figli (lo <script type="application/json">) siano nel DOM: se il documento
      // è ancora in parsing, aspetta DOMContentLoaded prima di leggerlo.
      if (document.readyState === "loading") {
        await new Promise<void>((resolve) =>
          window.addEventListener("DOMContentLoaded", () => resolve(), { once: true })
        );
      }
      const inline = this.querySelector('script[type="application/json"]');
      payload = inline ? JSON.parse(inline.textContent ?? "null") : null;
    }
    if (signal.aborted) return; // disconnesso durante il fetch: niente player orfano
    const canvas = document.createElement("canvas");
    canvas.style.width = "100%";
    canvas.style.height = "100%";
    canvas.style.display = "block";
    this.appendChild(canvas);
    this.canvas = canvas;
    const player = new Player(canvas, parsePayload(payload), {
      autoPlay: this.getAttribute("autoplay") !== "none",
      targetFps: this.num("fps"),
      maxDpr: this.num("max-dpr"),
      pauseWhenHidden: !this.hasAttribute("keep-playing"),
      onFirstFrame: () => {
        this.hidePoster();
        this.dispatchEvent(new CustomEvent("demogen-first-frame"));
      },
    });
    this.player = player;
    if (this.hasAttribute("loop")) player.setLoop(true);
    await player.load();
    if (signal.aborted) player.dispose();
    else this.dispatchEvent(new CustomEvent("demogen-ready"));
  }

  private fail(e: unknown, signal: AbortSignal): void {
    if (signal.aborted) return;
    const msg = e instanceof Error ? e.message : String(e);
    this.setAttribute("data-error", msg);
    this.dispatchEvent(new CustomEvent("demogen-error", { detail: e }));
    console.error("demogen-player:", msg);
  }

  disconnectedCallback(): void {
    this.abort?.abort();
    this.abort = null;
    this.player?.dispose();
    this.player = null;
    this.canvas?.remove();
    this.canvas = null;
    this.poster?.remove();
    this.poster = null;
  }
}

if (typeof customElements !== "undefined" && !customElements.get("demogen-player")) {
  customElements.define("demogen-player", DemogenPlayerElement);
}
