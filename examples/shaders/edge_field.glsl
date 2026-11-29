// Edge field: sfondo vivo di una hero che risponde a chi visita la pagina (esempio dell'embed web: poster,
// pausa fuori dallo schermo, uMouse/uScroll, fps e DPR massimi). Semplice: la griglia di puntini del sito.
// - due onde larghissime e lente gonfiano e schiariscono i puntini a zone (come edge blueprint);
// - vicino al puntatore i puntini si gonfiano e virano al ciano, tenendo premuto al rosa; sotto, un alone tenue;
// - scorrendo, la griglia sale più lenta della pagina (parallasse) e si allunga un poco con la velocità.
// A riposo (anteprime, gate, poster) resta la griglia che respira: il puntatore aggiunge, non rivela niente.
// Unità = px CSS su uno schermo alto 900 px, misurate dal centro: il poster ritagliato (object-fit: cover)
// coincide con il primo frame dal vivo a qualsiasi proporzione. Loop di 32 s senza giunture.

const float EF_PERIOD = 32.0;
const float EF_TAU = 6.28318530718;
const float EF_REF_H = 900.0;
const float EF_STEP = 28.0;      // passo dei puntini
const float EF_HALO = 170.0;     // raggio dell'alone del puntatore
const float EF_PARALLAX = 0.35;  // la griglia resta indietro di questa frazione dello scroll

// respiro 0..1 in un punto: due onde piane lente che si incrociano (frequenze intere nel periodo)
float efBreath(vec2 u, float P) {
    float a = dot(u, vec2(0.857, 0.514)) * 0.0058 - EF_TAU * P;
    float b = dot(u, vec2(-0.371, 0.928)) * 0.0083 + EF_TAU * 2.0 * P;
    float w = 0.5 + 0.25 * sin(a) + 0.25 * sin(b);
    return w * w;
}

void mainImage(out vec4 fragColor, in vec2 fragCoord) {
    vec2 res = iResolution.xy;
    float pu = EF_REF_H / res.y;                     // unità per pixel del canvas
    vec2 c = (fragCoord - 0.5 * res) * pu;           // posizione in unità, dal centro
    float P = loopT(iTime, EF_PERIOD);

    // parallasse: uScroll.y = altezze di finestra già scorse (la hero è alta una finestra)
    float lag = EF_PARALLAX * EF_REF_H * uScroll.y;
    vec2 g = c + vec2(0.0, lag);
    vec2 id = floor(g / EF_STEP);
    vec2 cg = (id + 0.5) * EF_STEP;                  // centro del puntino nella griglia
    vec2 cc = cg - vec2(0.0, lag);                   // ...e sullo schermo

    // puntatore nelle stesse unità; z = sopra la hero (sfuma da solo), w = premuto
    vec2 mp = (uMouse.xy - 0.5 * res) * pu;
    vec2 dm = cc - mp;
    float near = uMouse.z * exp(-dot(dm, dm) / (EF_HALO * EF_HALO));
    float hot = near * (1.0 + 0.5 * uMouse.w);

    float br = efBreath(cg, P);                      // un valore per puntino: niente sfumature dentro
    float r = 0.9 + 0.6 * br + 2.0 * hot;
    vec2 d = g - cg;
    d.y /= 1.0 + 0.12 * min(abs(uScroll.z), 4.0);    // scia verticale quando la pagina scorre veloce
    float cov = 1.0 - smoothstep(r - 0.5 * pu, r + 0.5 * pu, length(d));
    // sotto ~2 px di passo la griglia diventa la sua copertura media invece di fare moiré
    float fade = detailFade(EF_STEP / pu);
    cov = mix(3.14159265 * r * r / (EF_STEP * EF_STEP), cov, fade);

    vec3 ink = mix(vec3(1.0), OE_CYAN300, 0.8 * br);
    ink = mix(ink, mix(OE_CYAN, OE_PINK400, uMouse.w), clamp(hot, 0.0, 1.0));
    float alpha = clamp(0.08 + 0.26 * br + 0.5 * hot, 0.0, 1.0);
    vec3 col = mix(OE_BG, ink, cov * alpha);

    // alone continuo sotto al puntatore, per pixel
    vec2 dp = c - mp;
    col += OE_SKY * 0.04 * uMouse.z * exp(-dot(dp, dp) / (2.0 * EF_HALO * EF_HALO));
    fragColor = vec4(finalize(col, fragCoord / res), 1.0);
}
