// Scena "snell window": qualche metro sott'acqua in mare aperto, lo sguardo verso la superficie.
//
// Fisica (onde e cielo da scripts/snell_sea.py: costanti delle onde in snell_layout.glsl, ampiezze, cielo e
// controllo nel blocco dati, che la pagina dal vivo riscrive):
// - la superficie è una somma di onde d'acqua profonda (ω² = g k, frequenze intere nel loop: niente giunture),
//   al rallentatore: scorrono a circa un terzo della velocità vera (time_scale dello script);
// - guardando in su si vede il cielo solo dentro la finestra di Snell (48,6° dallo zenit): il raggio esce
//   rifratto (n = 1,333); fuori c'è la riflessione totale del blu profondo;
// - l'acqua assorbe per canale (il rosso muore in pochi metri) e diffonde soprattutto in avanti
//   (Henyey-Greenstein): le lame di luce si vedono meglio guardando verso il sole;
// - le lame sono caustiche nel volume: le onde di un metro o due fanno da lenti e concentrano il sole in fogli
//   di luce. In ogni punto la luce vale 1 / |det J| con J = I - d β H (H hessiana della superficie nel punto da
//   cui è entrato il raggio, d profondità): è massima dove i raggi vicini si incrociano;
// - il pulviscolo (neve marina) scende piano e si schiarisce dentro le lame.
//
// Resa: opaca, come una camera che mette a fuoco l'acqua e non la superficie. Onde corte sciolte (SW_DOF),
// bordo della finestra sfumato, sole senza disco, lame larghe e lente, pulviscolo sfocato, neri sollevati e
// grana (finalize). Il moto resta lento e senza tremolii su grandi aree: le lame vere, con le lenti di 30-70 cm
// alla velocità vera, facevano pulsare quasi tutto lo schermo 1,5-2,5 volte al secondo, e il pulviscolo
// ondeggiava tutto insieme col mare lungo (~0,15 Hz, la banda del mal di mare): davano nausea.
//
// Il mouse (uMouse) gira un poco lo sguardo (±4°); a riposo (harness, poster) è al centro.
//
// Unità: metri; y in alto, superficie media in y = 0, camera in y = -profondità.

const float SW_PITCH = 0.82;      // rad (47°): lo sguardo sale verso la superficie, il sole sta in alto
const float SW_FOV = 1.22;        // rad (70°), verticale
const float SW_SUN_R = 0.045;     // rad: alone del sole, morbido: la camera non mette a fuoco il cielo
const float SW_SHAFT_LEN = 10.0;  // m: più in là l'acqua ha già spento le lame
// La superficie è fuori fuoco (la camera mette a fuoco l'acqua a qualche metro): le onde che sotto-tendono meno
// di SW_DOF rad si sciolgono. È un angolo, non un numero di pixel: l'immagine è la stessa a ogni risoluzione.
const float SW_DOF = 0.10;
// Le lenti delle lame sono onde lunghe (lame larghe e lente) che da sole metterebbero il fuoco oltre i 12 m:
// guadagno artistico sulla loro curvatura, così le lame si formano a qualche metro
const float SW_LENS = 2.0;

// Pendenza della superficie nel punto s (piano xz): gradiente della somma delle onde. Direzioni, frequenze e
// fasi sono costanti (SW_K, SW_W nel layout generato); le ampiezze arrivano dal blocco dati, 4 per texel (amp4),
// già col vento del momento. ipx = pixel per metro di superficie: le onde sotto i ~4 px si spengono invece di
// sfarfallare.
vec2 swSlope(vec2 s, float t, float ipx, float L, vec4 amp4[SW_AMP_TEX]) {
    vec2 grad = vec2(0.0);
    for (int i = 0; i < SW_WAVES; i++) {
        vec4 k = SW_K[i];
        float amp = amp4[i >> 2][i & 3] * min(detailFade(SW_W[i].x * ipx),
                                              smoothstep(0.5 * SW_DOF, SW_DOF, SW_W[i].x / L));
        grad += amp * cos(dot(k.xy, s) - k.z * t + k.w) * k.xy;
    }
    return grad;
}

// cielo visto dall'aria in direzione r (r.y > 0): gradiente e sole. Il sole è un alone morbido, senza disco:
// un disco nitido, deformato dalle onde, faceva scintille piccole e dure (grafica, non acqua)
vec3 swSkyAir(vec3 r, vec3 sunA, float sunAmt) {
    vec3 col = mix(SW_SKY_HOR, SW_SKY_ZEN, sqrt(max(r.y, 0.0))) * mix(0.7, 1.0, sunAmt);
    float a2 = 2.0 * max(1.0 - dot(r, sunA), 0.0);   // ≈ angolo² dal sole
    float a = sqrt(a2);
    float glow = 1.2 * exp(-0.5 * a2 / (SW_SUN_R * SW_SUN_R)) + 0.30 * exp(-a * 10.0) + 0.06 * exp(-a * 4.0);
    return col * 0.45 + SW_SUN * sunAmt * glow;
}

// Caustica in un punto p dell'acqua: la stessa delle lame (1 / |det J| dall'hessiana delle lenti nel punto di
// superficie da cui è entrato il raggio di sole), con il contrasto delle lame (wsh). Calcolata intera, senza le
// rotazioni del ciclo: serve solo al centro delle particelle di pulviscolo.
float swCaustic(vec3 p, float t, vec3 ldir, vec4 amp4[SW_AMP_TEX], float wsh) {
    float d = max(-p.y, 0.0);
    vec2 s = p.xz + ldir.xz / ldir.y * d;
    float cb = 0.5 * SW_BLUR * SW_BLUR * d * d;
    vec3 hs = vec3(0.0);
    for (int c = 0; c < SW_CAUSTIC; c++) {
        vec4 k = SW_K[c];
        float a = amp4[c >> 2][c & 3] * exp(-cb * dot(k.xy, k.xy)) * sin(dot(k.xy, s) - k.z * t + k.w);
        hs -= a * vec3(k.x * k.x, k.y * k.y, k.x * k.y);
    }
    vec3 j = d * (SW_BETA * SW_LENS) * hs;
    float det = (1.0 - j.x) * (1.0 - j.y) - j.z * j.z;
    float eps = 0.10 + 0.03 * d;
    float cc = inversesqrt(det * det + eps * eps);
    return cc * mix(1.0, sqrt(cc), wsh);
}

// Pulviscolo (neve marina): due strati di particelle a distanza fissa dalla camera, al più una per cella su un
// piano perpendicolare allo sguardo a riposo (base B0), entrambi fuori fuoco: macchie morbide, niente puntini.
// Scendono piano, una cella nel loop (niente giunture), e ognuna oscilla appena nella sua cella. Niente
// ondeggiare tutti insieme col mare lungo: un moto comune di tutto il campo visivo a ~0,15 Hz è proprio quello
// che dà il mal di mare. Una particella si schiarisce quando passa in una lama: la sua luce è la caustica nel
// suo centro, calcolata solo per i pixel vicini a una particella (pochi: costa quasi niente).
const vec2 SW_DUST_R = vec2(0.7, 1.8);         // m: distanza degli strati
const vec2 SW_DUST_CELL = vec2(0.12, 0.20);    // m: lato della cella
const vec2 SW_DUST_SIG = vec2(0.0090, 0.0042); // rad: raggio della macchia (fuori fuoco)
const vec2 SW_DUST_GAIN = vec2(0.40, 0.50);

vec3 swDust(vec3 ro, vec3 rd, mat3 B0, float t, float pxr, vec3 ldir, vec4 amp4[SW_AMP_TEX], float wsh,
            vec3 sunL, vec3 ambL) {
    vec3 v = transpose(B0) * rd;                      // il raggio nella base B0 (x destra, y su, z avanti)
    vec3 acc = vec3(0.0);
    for (int l = 0; l < 2; l++) {
        float r = SW_DUST_R[l], cell = SW_DUST_CELL[l];
        if (v.z < 0.2) break;
        vec2 drift = vec2(0.0, -cell * t / SW_PERIOD);
        vec2 g = (v.xy * (r / v.z) - drift) / cell;   // in celle
        vec2 id = floor(g);
        float h0 = hash21(id + float(l) * 19.0);
        if (h0 < 0.82) continue;                      // quasi tutte le celle sono vuote
        vec2 o = fract(h0 * vec2(97.13, 251.71));     // posizione e fase dallo stesso hash
        vec2 c = id + 0.3 + 0.4 * o + 0.04 * sin(SW_TAU * t / SW_PERIOD + SW_TAU * o);
        // macchia gaussiana di almeno 0,8 px; se la particella è più piccola la sua luce si spalma sulla macchia
        // (energia costante): a bassa risoluzione il pulviscolo si spegne invece di sfarfallare
        float s0 = SW_DUST_SIG[l] * pxr, sig = max(s0, 0.8);   // px
        vec2 dp = (g - c) * (cell / r) * pxr;
        float spot = exp(-dot(dp, dp) / (2.0 * sig * sig)) * (s0 * s0) / (sig * sig);
        if (spot < 0.004) continue;
        vec3 P = ro + B0 * vec3(c * cell + drift, r);
        if (P.y > -0.05) continue;                    // sopra la superficie: niente
        float size = mix(0.6, 1.4, fract(h0 * 7.13));
        vec3 ext = exp(-SW_EXT * (-P.y / -ldir.y + r));
        float cc = swCaustic(P, t, ldir, amp4, wsh);
        acc += spot * size * SW_DUST_GAIN[l] * (sunL * cc * ext + ambL * exp(-SW_EXT * r));
    }
    return acc;
}

void mainImage(out vec4 fragColor, in vec2 fragCoord) {
    vec2 uv = fragCoord / iResolution.xy;
    vec2 q = (2.0 * fragCoord - iResolution.xy) / iResolution.y;
    float t = wrapTime(iTime, SW_PERIOD);
    vec4 ctl = dataAt(SW_CTRL);                     // altezza del sole (°), profondità (m), luce, peso del cielo
    vec4 sky = swSky(t);
    float w = mix(1.0, sky.y, ctl.w);               // vento del momento, multiplo del medio
    float sunAmt = ctl.z * mix(1.0, sky.x, ctl.w);  // sole che passa fra le nuvole
    float depth = ctl.y;

    // sole: direzione verso il sole in aria e direzione della luce rifratta in acqua (verso il basso)
    vec3 sunA, ldir;
    float tIn = swSun(radians(ctl.x), sunA, ldir);  // Fresnel all'ingresso

    // camera: lo sguardo segue un po' il mouse (±4°); a riposo, o col mouse fuori, torna al centro
    vec2 look = (uMouse.xy / iResolution.xy - 0.5) * (SW_LOOK * uMouse.z);
    float yaw = look.x, pitch = SW_PITCH + look.y;
    vec3 ro = vec3(0.0, -depth, 0.0);
    vec3 fw = vec3(sin(yaw) * cos(pitch), sin(pitch), -cos(yaw) * cos(pitch));
    vec3 rd = rayDir(q, ro, lookAt(ro, ro + fw, 0.0), SW_FOV);

    // superficie: dove il raggio incontra il piano medio
    float vy = max(rd.y, 0.03);
    float L = min(depth / vy, 80.0);
    vec2 s = ro.xz + rd.xz * L;
    float fp = max(length(fwidth(s)), 1e-4);
    vec4 amp4[SW_AMP_TEX];
    swAmps(w, amp4);  // col vento del momento
    vec2 grad = swSlope(s, t, 1.0 / fp, L, amp4);
    vec3 nrm = normalize(vec3(-grad.x, 1.0, -grad.y));

    // finestra di Snell: il raggio esce in aria, oppure (oltre l'angolo limite) torna giù riflesso. k2 è il
    // coseno² dell'angolo di uscita: negativo oltre l'angolo limite. Il passaggio fra cielo e riflessione è
    // sfumato su un tratto largo di k2 (più largo del Fresnel vero): il bordo della finestra e le chiazze delle
    // onde restano macchie morbide, come fuori fuoco
    vec3 down = reflect(rd, -nrm);
    vec3 deep = swAmbient(0.0, min(down.y, -0.05), 60.0);
    float ci = dot(rd, nrm);
    float k2 = 1.0 - SW_N * SW_N * (1.0 - ci * ci);
    vec3 ra = normalize(SW_N * rd + (sqrt(max(k2, 0.0)) - SW_N * ci) * nrm);   // refract(rd, -nrm, SW_N)
    vec3 surf = mix(deep, swSkyAir(ra, sunA, sunAmt), smoothstep(-0.15, 0.40, k2));
    vec3 col = surf * exp(-SW_EXT * L);
    if (rd.y < 0.03) col = vec3(0.0);
    col += swAmbient(depth, rd.y, min(L, 80.0));

    // Lame di luce: caustiche nel volume lungo il raggio di vista, `steps` campioni da 0 a `len` m. Nel campione
    // i, a profondità d, il raggio di sole è entrato in sp = A + B·sd (lineare nel percorso sd): la fase di ogni
    // onda cresce di un passo fisso, quindi la si fa avanzare ruotando (cos, sin) invece di ricalcolare il seno.
    // Le onde più corte deviano a caso i raggi (pendenza β σ = SW_BLUR): a profondità d una lente di numero
    // d'onda k perde contrasto come q = exp(-k² (d SW_BLUR)² / 2); con d lineare nel percorso q si aggiorna con
    // due prodotti (q ← q r, r ← r s). Anche l'estinzione è geometrica (e ← e f). Niente seni né esponenziali
    // nel ciclo: è la parte che pesa di più.
    float cth = dot(ldir, -rd);
    float ph = mix(swPhase(cth, 0.72), 0.0796, 0.1);
    // contrasto delle lame (C^1,5) solo oltre ~18° dal sole: lì tagliano il blu. Verso il sole lo sguardo corre
    // dentro le lame e un fuoco che passa accende un'area grande e chiara: con C^1,5 diventava un lampo (gate)
    float wsh = 1.0 - smoothstep(0.80, 0.95, cth);
    int steps = qSteps(int(mix(10.0, 24.0, smoothstep(0.08, 0.5, ph))));
    float len = min(L, SW_SHAFT_LEN);
    float ds = len / float(steps);
    // partenza sfalsata, fissa nel tempo: rumore a gradiente intrecciato, che a parità di campioni lascia
    // molta meno grana di un hash (i vicini di ogni pixel coprono tutto il passo). Ci vogliono passi più corti
    // della larghezza delle lame (fino a 24 su 10 m): con meno campioni il rumore resta come una trama a righine
    // diagonali, senza sfalsamento le lame si spezzano in strati di macchie
    float sd0 = fract(52.9829189 * fract(dot(fragCoord, vec2(0.06711056, 0.00583715)))) * ds;
    vec2 tl = ldir.xz / ldir.y;                     // risalita lungo il sole: s = p.xz + tl · d
    vec2 A = ro.xz + tl * depth + (rd.xz - tl * rd.y) * sd0;
    vec2 B = (rd.xz - tl * rd.y) * ds;
    float d0 = depth - rd.y * sd0, dd = -rd.y * ds;
    // le 8 lenti in due gruppi da 4 (vec4): niente array indicizzati, tutto resta nei registri
    vec4 cA, sA, cB, sB;   // (cos, sin) della fase nel campione corrente
    vec4 rcA, rsA, rcB, rsB; // rotazione di un passo
    vec4 qA, rA, mA, qB, rB, mB; // ampiezza × sfocatura (q), rapporto (r), rapporto dei rapporti (m)
    vec4 xxA, zzA, xzA, xxB, zzB, xzB; // kx², kz², kx kz
    for (int c = 0; c < 8; c++) {
        vec4 a = SW_K[c];
        float ph = dot(a.xy, A) + a.w - a.z * t, st = dot(a.xy, B);
        float cb = 0.5 * dot(a.xy, a.xy) * SW_BLUR * SW_BLUR;
        vec4 v1 = vec4(cos(ph), sin(ph), cos(st), sin(st));
        vec3 v2 = vec3(amp4[c >> 2][c & 3] * exp(-cb * d0 * d0), exp(-cb * (2.0 * d0 * dd + dd * dd)),
                       exp(-2.0 * cb * dd * dd));
        vec3 v3 = vec3(a.x * a.x, a.y * a.y, a.x * a.y);
        int g = c & 3;
        if (c < 4) {
            cA[g] = v1.x; sA[g] = v1.y; rcA[g] = v1.z; rsA[g] = v1.w;
            qA[g] = v2.x; rA[g] = v2.y; mA[g] = v2.z; xxA[g] = v3.x; zzA[g] = v3.y; xzA[g] = v3.z;
        } else {
            cB[g] = v1.x; sB[g] = v1.y; rcB[g] = v1.z; rsB[g] = v1.w;
            qB[g] = v2.x; rB[g] = v2.y; mB[g] = v2.z; xxB[g] = v3.x; zzB[g] = v3.y; xzB[g] = v3.z;
        }
    }
    vec3 e = exp(-SW_EXT * (d0 / -ldir.y + sd0));
    vec3 f = exp(-SW_EXT * (dd / -ldir.y + ds));
    float d = d0;
    vec3 acc = vec3(0.0);
    for (int i = 0; i < 24; i++) {
        if (i >= steps) break;
        vec4 hA = qA * sA, hB = qB * sB;
        vec3 hs = -vec3(dot(hA, xxA) + dot(hB, xxB), dot(hA, zzA) + dot(hB, zzB), dot(hA, xzA) + dot(hB, xzB));
        vec4 nA = cA * rcA - sA * rsA, nB = cB * rcB - sB * rsB;
        sA = cA * rsA + sA * rcA;
        sB = cB * rsB + sB * rcB;
        cA = nA;
        cB = nB;
        qA *= rA;
        rA *= mA;
        qB *= rB;
        rB *= mB;
        vec3 j = max(d, 0.0) * (SW_BETA * SW_LENS) * hs;
        float det = (1.0 - j.x) * (1.0 - j.y) - j.z * j.z;
        float eps = 0.10 + 0.03 * d;             // il disco del sole sfuoca appena i fuochi
        // C^1,5 invece di C: le lame staccano di più dal blu fra l'una e l'altra (scelta di resa, non fisica)
        float cc = inversesqrt(det * det + eps * eps);
        acc += e * (cc * mix(1.0, sqrt(cc), wsh));
        e *= f;
        d += dd;
    }
    col += acc * ds * SW_SCATTER * ph * SW_SUN * (sunAmt * tIn * mix(5.5, 4.0, wsh));

    // pulviscolo: le particelle diffondono in avanti, più luminose guardando verso il sole
    mat3 B0 = lookAt(ro, ro + vec3(0.0, sin(SW_PITCH), -cos(SW_PITCH)), 0.0);
    float pxr = 0.5 * iResolution.y / tan(0.5 * SW_FOV);
    vec3 sunL = SW_SUN * (sunAmt * tIn * (0.4 + 4.0 * ph));
    col += swDust(ro, rd, B0, t, pxr, ldir, amp4, wsh, sunL, SW_AMB * 35.0);

    fragColor = vec4(finalize(col, uv), 1.0);
}
