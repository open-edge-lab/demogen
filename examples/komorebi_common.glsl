// Style della scena komorebi: luce di golden hour su un muro d'intonaco. Il layout del blocco dati
// (offset, griglia, sole) lo scrive scripts/komorebi_sim.py insieme ai dati.
// Concatenato DOPO la libreria tree-shaked nel `common` del payload.

#include "komorebi_layout.glsl"

const vec3 KB_SUNLIGHT = vec3(3.70, 1.25, 0.32);   // sole basso: ambra dorata, intensa
const vec3 KB_SKY      = vec3(0.075, 0.075, 0.11); // riempimento dal cielo, più freddo, nelle ombre
const vec3 KB_BOUNCE   = vec3(0.10, 0.05, 0.025);  // rimbalzo caldo da terra (più forte in basso)
const vec3 KB_PLASTER  = vec3(0.80, 0.70, 0.58);   // intonaco a calce, caldo
const vec3 KB_LEAF_TX  = vec3(0.08, 0.07, 0.015);  // luce che passa attraverso una foglia (verde-ambra)

// Palette a 16 colori: serve solo al ramo retro (retroFinalize), per convenzione con gli altri style.
const vec3 PALETTE[16] = vec3[16](
    vec3(0.10, 0.06, 0.06), vec3(0.18, 0.11, 0.09), vec3(0.28, 0.17, 0.12), vec3(0.38, 0.24, 0.16),
    vec3(0.50, 0.31, 0.19), vec3(0.62, 0.40, 0.23), vec3(0.74, 0.50, 0.28), vec3(0.85, 0.60, 0.33),
    vec3(0.93, 0.70, 0.40), vec3(0.98, 0.80, 0.52), vec3(1.00, 0.89, 0.68), vec3(1.00, 0.95, 0.84),
    vec3(0.26, 0.24, 0.30), vec3(0.36, 0.34, 0.40), vec3(0.44, 0.40, 0.20), vec3(0.60, 0.55, 0.28)
);
const int PALETTE_N = 16;

vec3 finalize(vec3 col, vec2 uv) {
#ifdef PROFILE_RETRO
    return retroFinalize(col, uv, gl_FragCoord.xy, PALETTE, PALETTE_N);
#else
    col = aces(col);
    // viraggio: ombre un filo più fredde, luci più calde
    float l = dot(col, vec3(0.2126, 0.7152, 0.0722));
    col *= mix(vec3(0.94, 0.95, 1.06), vec3(1.04, 0.99, 0.90), smoothstep(0.08, 0.75, l));
    col = vignette(col, uv, 0.28);
    col = grain(col, gl_FragCoord.xy, 0.012);
    return toSRGB(col);
#endif
}
