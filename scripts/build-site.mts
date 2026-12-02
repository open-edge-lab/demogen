// Sito statico per GitHub Pages: le pagine di examples/web con accanto il player compilato. La pagina iniziale è
// examples/web/index.html (homepage con anteprime e descrizioni in inglese e italiano), la stessa che si apre dal
// repo. Nel repo le pagine caricano ../../player/dist/ (si aprono con doppio click dopo la build); qui quel percorso
// diventa player/, così sul sito il player ha un indirizzo stabile da usare negli embed.
//
//   npm run build && npm run site          ->  out/site/  (lo pubblica .github/workflows/pages.yml)
//   node scripts/build-site.mts <cartella> ->  altra cartella di uscita
//
// Solo sintassi TypeScript "cancellabile" (Node >= 22.18 la esegue senza build), come scripts/run.mts.

import { copyFileSync, cpSync, existsSync, mkdirSync, readdirSync, readFileSync, rmSync, statSync, writeFileSync } from "node:fs";
import { join, resolve } from "node:path";

const ROOT = resolve(import.meta.dirname, "..");
const WEB = join(ROOT, "examples", "web");
const DIST = join(ROOT, "player", "dist");
const OUT = resolve(ROOT, process.argv[2] ?? join("out", "site"));
const HOME = "index.html";

// File di examples/web che restano fuori dal sito (sorgenti e documentazione, non pagine).
const SKIP = new Set(["README.md", "retro8bit.timeline.json"]);
const PLAYER_FILES = ["demogen-player.min.js", "demogen-player.esm.js"];
const DIST_REF = "../../player/dist/";

function fail(msg: string): never {
  console.error(`build-site: ${msg}`);
  process.exit(1);
}

/** La homepage deve portare a ogni pagina, con un'anteprima che esiste (una pagina nuova non resta orfana). */
function checkHome(pages: string[]): void {
  const home = readFileSync(join(WEB, HOME), "utf8");
  for (const name of pages) {
    if (name !== HOME && !home.includes(`href="${name}"`)) {
      fail(`examples/web/${name} is not linked from ${HOME}: add it to the homepage with a preview and a description`);
    }
  }
  for (const [, src] of home.matchAll(/<img[^>]*\ssrc="([^"]+)"/g)) {
    if (!existsSync(join(WEB, src))) fail(`${HOME}: preview ${src} missing`);
  }
}

function main(): void {
  for (const f of PLAYER_FILES) {
    if (!existsSync(join(DIST, f))) fail(`player/dist/${f} missing: run npm run build first`);
  }
  if (!existsSync(join(WEB, HOME))) fail(`examples/web/${HOME} missing`);
  const names = readdirSync(WEB).filter((n) => !SKIP.has(n));
  const pages = names.filter((n) => n.endsWith(".html"));
  checkHome(pages);

  // svuota la cartella senza toglierla: su Windows una cartella aperta (un server di prova, Esplora file) non si
  // può cancellare, il suo contenuto sì
  mkdirSync(OUT, { recursive: true });
  for (const name of readdirSync(OUT)) rmSync(join(OUT, name), { recursive: true, force: true });
  mkdirSync(join(OUT, "player"), { recursive: true });
  for (const f of PLAYER_FILES) copyFileSync(join(DIST, f), join(OUT, "player", f));

  for (const name of names) {
    const src = join(WEB, name);
    if (statSync(src).isDirectory()) {
      cpSync(src, join(OUT, name), { recursive: true }); // previews/
      continue;
    }
    if (!name.endsWith(".html")) {
      copyFileSync(src, join(OUT, name));
      continue;
    }
    const html = readFileSync(src, "utf8").split(DIST_REF).join("player/");
    if (html.includes("../../")) fail(`examples/web/${name} still points outside examples/web after the rewrite`);
    writeFileSync(join(OUT, name), html, "utf8");
  }
  console.log(`build-site: ${pages.length} pages (homepage ${HOME}) -> ${OUT}`);
}

main();
