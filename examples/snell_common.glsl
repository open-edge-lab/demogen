// Style della scena snell window: sott'acqua in mare aperto. Due viste dello stesso mare: lo sguardo in su verso la
// superficie (shaders/snell_water.glsl, snell.timeline.json) e in giù verso il blu profondo
// (shaders/snell_deep.glsl, snell_deep.timeline.json). Le onde e il cielo li scrive scripts/snell_sea.py nel
// blocco dati (layout in snell_layout.glsl); qui le costanti ottiche e quello che le due viste hanno in comune.
// Concatenato DOPO la libreria tree-shaked nel `common` del payload.

#include "snell_layout.glsl"

const float SW_N = 1.333;                           // indice di rifrazione dell'acqua
const float SW_BETA = 0.2498;                       // 1 - 1/n: deviazione del raggio rifratto per unità di pendenza
const vec3 SW_ABSORB = vec3(0.45, 0.10, 0.032);     // assorbimento (1/m): il rosso muore in pochi metri
const vec3 SW_SCATTER = vec3(0.032, 0.038, 0.046);  // diffusione (1/m), un filo più forte nel blu
const vec3 SW_SUN = vec3(1.0, 0.96, 0.88);          // sole sopra l'acqua (relativo)
const vec3 SW_SKY_ZEN = vec3(0.30, 0.52, 1.00);     // cielo allo zenit
const vec3 SW_SKY_HOR = vec3(0.78, 0.88, 1.00);     // cielo all'orizzonte, più chiaro
const float SW_SUN_AZ = -0.32;                      // rad: azimut del sole (0 = davanti allo sguardo in su)
const float SW_LOOK = 0.14;                         // rad: quanto il mouse gira lo sguardo (±4°)
const float SW_TAU = 6.2831853;
const vec3 SW_EXT = SW_ABSORB + SW_SCATTER;         // estinzione
const vec3 SW_AMB = vec3(0.4, 0.68, 1.0) * 0.0042;  // luce diffusa che scende dal cielo (sorgente nel volume)

// cielo registrato al tempo t (sole, vento), fra due fotogrammi chiave
vec4 swSky(float t) {
    float u = t * SW_RATE;
    int k = int(u);
    return mix(dataAt(SW_OFF_SKY + k % SW_KEYS), dataAt(SW_OFF_SKY + (k + 1) % SW_KEYS), u - float(k));
}

// ampiezze delle onde col vento del momento (w = multiplo del vento medio): solo le onde corte (risposta
// SW_W.y) lo seguono. 4 per texel, come nel blocco dati
void swAmps(float w, out vec4 amp4[SW_AMP_TEX]) {
    for (int i = 0; i < SW_AMP_TEX; i++) {
        amp4[i] = dataAt(SW_OFF_AMP + i) * (1.0 + vec4(SW_W[4 * i].y, SW_W[4 * i + 1].y, SW_W[4 * i + 2].y,
                                                         SW_W[4 * i + 3].y) * (w - 1.0));
    }
}

// sole all'altezza el (rad): direzione verso il sole in aria (sunA) e della luce rifratta in acqua (ldir, verso
// il basso); ritorna la trasmissione di Fresnel all'ingresso
float swSun(float el, out vec3 sunA, out vec3 ldir) {
    sunA = vec3(sin(SW_SUN_AZ) * cos(el), sin(el), -cos(SW_SUN_AZ) * cos(el));
    ldir = refract(-sunA, vec3(0.0, 1.0, 0.0), 1.0 / SW_N);
    return 1.0 - (0.02 + 0.98 * pow(1.0 - sunA.y, 5.0));
}

// luce diffusa raccolta lungo un tratto d'acqua che parte a profondità d0 in direzione v (componente vy) per L m:
// la sorgente cala con la profondità come exp(-kd d), la luce raccolta come exp(-σt s)
vec3 swAmbient(float d0, float vy, float L) {
    vec3 kd = SW_ABSORB + 0.2 * SW_SCATTER;
    vec3 x = SW_EXT - kd * vy;
    return SW_AMB * exp(-kd * max(d0, 0.0)) * (1.0 - exp(-x * L)) / x;
}

// funzione di fase di Henyey-Greenstein (c = coseno dell'angolo di diffusione)
float swPhase(float c, float g) {
    float d = 1.0 + g * g - 2.0 * g * c;
    return (1.0 - g * g) / (12.566371 * d * sqrt(d));
}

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
    // resa opaca, come una pellicola: un filo meno saturo, ombre fredde e luci appena calde, i neri sollevati
    // verso un blu-verde profondo (niente nero pieno: l'acqua è sempre un po' lattiginosa), la grana di komorebi
    float l = dot(col, vec3(0.2126, 0.7152, 0.0722));
    col = mix(vec3(l), col, 0.96);
    col *= mix(vec3(0.95, 0.99, 1.05), vec3(1.05, 1.0, 0.95), smoothstep(0.15, 0.8, l));
    col = col * 0.94 + 0.06 * vec3(0.02, 0.22, 0.36);
    col = vignette(col, uv, 0.32);
    col = grain(col, gl_FragCoord.xy, 0.012);
    return toSRGB(col);
#endif
}
