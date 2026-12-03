// Style della scena snell window: sott'acqua in mare aperto, sguardo verso la superficie. Le onde e il cielo
// li scrive scripts/snell_sea.py nel blocco dati (layout in snell_layout.glsl); qui le costanti ottiche.
// Concatenato DOPO la libreria tree-shaked nel `common` del payload.

#include "snell_layout.glsl"

const float SW_N = 1.333;                           // indice di rifrazione dell'acqua
const float SW_BETA = 0.2498;                       // 1 - 1/n: deviazione del raggio rifratto per unità di pendenza
const vec3 SW_ABSORB = vec3(0.45, 0.10, 0.032);     // assorbimento (1/m): il rosso muore in pochi metri
const vec3 SW_SCATTER = vec3(0.032, 0.038, 0.046);  // diffusione (1/m), un filo più forte nel blu
const vec3 SW_SUN = vec3(1.0, 0.96, 0.88);          // sole sopra l'acqua (relativo)
const vec3 SW_SKY_ZEN = vec3(0.30, 0.52, 1.00);     // cielo allo zenit
const vec3 SW_SKY_HOR = vec3(0.78, 0.88, 1.00);     // cielo all'orizzonte, più chiaro

// Palette a 16 colori: serve solo al ramo retro (retroFinalize), per convenzione con gli altri style.
const vec3 PALETTE[16] = vec3[16](
    vec3(0.00, 0.02, 0.06), vec3(0.00, 0.05, 0.12), vec3(0.01, 0.09, 0.20), vec3(0.02, 0.14, 0.29),
    vec3(0.03, 0.20, 0.38), vec3(0.05, 0.27, 0.48), vec3(0.08, 0.35, 0.58), vec3(0.12, 0.44, 0.67),
    vec3(0.18, 0.53, 0.75), vec3(0.27, 0.63, 0.82), vec3(0.38, 0.72, 0.88), vec3(0.52, 0.81, 0.93),
    vec3(0.67, 0.89, 0.97), vec3(0.82, 0.95, 1.00), vec3(0.93, 0.99, 1.00), vec3(1.00, 1.00, 1.00)
);
const int PALETTE_N = 16;

vec3 finalize(vec3 col, vec2 uv) {
#ifdef PROFILE_RETRO
    return retroFinalize(col, uv, gl_FragCoord.xy, PALETTE, PALETTE_N);
#else
    col = aces(col);
    // viraggio: le luci verso il ciano chiaro, il blu profondo resta pieno
    float l = dot(col, vec3(0.2126, 0.7152, 0.0722));
    col *= mix(vec3(0.96, 0.99, 1.04), vec3(1.0, 1.02, 0.99), smoothstep(0.2, 0.9, l));
    col = vignette(col, uv, 0.32);
    col = grain(col, gl_FragCoord.xy, 0.010);
    return toSRGB(col);
#endif
}
