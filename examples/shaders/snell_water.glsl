// Scena "snell window": qualche metro sott'acqua in mare aperto, lo sguardo verso la superficie.
//
// Fisica (onde e cielo da scripts/snell_sea.py: costanti delle onde in snell_layout.glsl, ampiezze, cielo e
// controllo nel blocco dati, che la pagina dal vivo riscrive):
// - la superficie è una somma di onde d'acqua profonda (ω² = g k, frequenze intere nel loop: niente giunture);
// - guardando in su si vede il cielo solo dentro la finestra di Snell (48,6° dallo zenit): il raggio esce
//   rifratto (n = 1,333) e Fresnel decide quanto passa; fuori c'è la riflessione totale del blu profondo;
// - l'acqua assorbe per canale (il rosso muore in pochi metri) e diffonde soprattutto in avanti
//   (Henyey-Greenstein): le lame di luce si vedono meglio guardando verso il sole;
// - le lame sono caustiche nel volume: le onde corte fanno da lenti e concentrano il sole in fogli di luce.
//   In ogni punto la luce vale 1 / |det J| con J = I - d β H (H hessiana della superficie nel punto da cui è
//   entrato il raggio, d profondità): è massima dove i raggi vicini si incrociano, nei fuochi a qualche metro;
// - il pulviscolo (neve marina) scende piano, ondeggia col mare lungo e si accende dentro le lame.
//
// Il mouse (uMouse) gira un poco lo sguardo; a riposo (harness, poster) è al centro.
//
// Unità: metri; y in alto, superficie media in y = 0, camera in y = -profondità.

const float SW_PITCH = 0.96;      // rad (55°): lo sguardo sale verso la superficie
const float SW_FOV = 1.22;        // rad (70°), verticale
const float SW_SUN_AZ = -0.32;    // rad: il sole un po' di lato rispetto allo sguardo
const float SW_SUN_R = 0.006;     // rad: disco del sole, un filo più grande del vero (~5 px a 1080p)
const float SW_SHAFT_LEN = 12.0;  // m: più in là l'acqua ha già spento le lame
const float SW_TAU = 6.2831853;
const vec3 SW_EXT = SW_ABSORB + SW_SCATTER;     // estinzione
const vec3 SW_AMB = vec3(0.4, 0.68, 1.0) * 0.0042; // luce diffusa che scende dal cielo (sorgente nel volume)

// cielo registrato al tempo t (sole, vento), fra due fotogrammi chiave
vec4 swSky(float t) {
    float u = t * SW_RATE;
    int k = int(u);
    return mix(dataAt(SW_OFF_SKY + k % SW_KEYS), dataAt(SW_OFF_SKY + (k + 1) % SW_KEYS), u - float(k));
}

// Pendenza della superficie nel punto s (piano xz): gradiente della somma delle onde. Direzioni, frequenze e
// fasi sono costanti (SW_K, SW_W nel layout generato); le ampiezze arrivano dal blocco dati, 4 per texel (amp4),
// già col vento del momento. ipx = pixel per metro di superficie: le onde sotto i ~4 px si spengono invece di
// sfarfallare.
vec2 swSlope(vec2 s, float t, float ipx, vec4 amp4[SW_AMP_TEX]) {
    vec2 grad = vec2(0.0);
    for (int i = 0; i < SW_WAVES; i++) {
        vec4 k = SW_K[i];
        float amp = amp4[i >> 2][i & 3] * detailFade(SW_W[i].x * ipx);
        grad += amp * cos(dot(k.xy, s) - k.z * t + k.w) * k.xy;
    }
    return grad;
}

// luce diffusa raccolta lungo un tratto d'acqua che parte a profondità d0 in direzione v (componente vy) per L m:
// la sorgente cala con la profondità come exp(-kd d), la luce raccolta come exp(-σt s)
vec3 swAmbient(float d0, float vy, float L) {
    vec3 kd = SW_ABSORB + 0.2 * SW_SCATTER;
    vec3 x = SW_EXT - kd * vy;
    return SW_AMB * exp(-kd * max(d0, 0.0)) * (1.0 - exp(-x * L)) / x;
}

// cielo visto dall'aria in direzione r (r.y > 0): gradiente, disco del sole e alone
vec3 swSkyAir(vec3 r, vec3 sunA, float sunAmt) {
    vec3 col = mix(SW_SKY_HOR, SW_SKY_ZEN, sqrt(max(r.y, 0.0))) * mix(0.7, 1.0, sunAmt);
    float a2 = 2.0 * max(1.0 - dot(r, sunA), 0.0);   // ≈ angolo² dal sole
    float disk = 1.0 - smoothstep(SW_SUN_R * SW_SUN_R * 0.6, SW_SUN_R * SW_SUN_R * 1.4, a2);
    float glow = 0.25 * exp(-sqrt(a2) * 45.0) + 0.03 * exp(-sqrt(a2) * 8.0);
    return col * 0.45 + SW_SUN * sunAmt * (30.0 * disk + 4.0 * glow);
}

float swPhase(float c, float g) {
    float d = 1.0 + g * g - 2.0 * g * c;
    return (1.0 - g * g) / (12.566371 * d * sqrt(d));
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
    vec3 j = d * SW_BETA * hs;
    float det = (1.0 - j.x) * (1.0 - j.y) - j.z * j.z;
    float eps = 0.035 + 0.012 * d;
    float cc = inversesqrt(det * det + eps * eps);
    return cc * mix(1.0, sqrt(cc), wsh);
}

// Pulviscolo (neve marina): tre strati di particelle a distanza fissa dalla camera, al più una per cella su un
// piano perpendicolare allo sguardo a riposo (base B0). Gli strati scendono piano, due celle nel loop (niente
// giunture), e ondeggiano tutti insieme col mare lungo: il moto orbitale delle onde lunghe, che cala con la
// profondità come exp(-k d), sposta di qualche centimetro tutta l'acqua. Lo strato vicino è fuori fuoco (più
// largo e tenue). Una particella brilla quando passa in una lama: la sua luce è la caustica nel suo centro,
// calcolata solo per i pixel vicini a una particella (pochi: costa quasi niente).
const vec3 SW_DUST_R = vec3(0.7, 1.8, 4.0);          // m: distanza degli strati
const vec3 SW_DUST_CELL = vec3(0.10, 0.16, 0.30);    // m: lato della cella
const vec3 SW_DUST_SIG = vec3(0.0060, 0.0011, 0.0010); // rad: raggio della macchia (il primo strato è sfocato)
const vec3 SW_DUST_GAIN = vec3(0.35, 1.0, 1.4);

vec3 swDust(vec3 ro, vec3 rd, mat3 B0, float t, float pxr, vec3 ldir, vec4 amp4[SW_AMP_TEX], float wsh,
            vec3 sunL, vec3 ambL) {
    // moto orbitale delle due onde lunghe alla profondità della camera, sul piano degli strati
    vec3 sway = vec3(0.0);
    for (int n = 0; n < 2; n++) {
        int i = n == 0 ? SW_SWELL_A : SW_SWELL_B;
        vec4 k = SW_K[i];
        float kl = length(k.xy);
        float th = dot(k.xy, ro.xz) - k.z * t + k.w;
        float a = amp4[i >> 2][i & 3] * exp(-kl * -ro.y);
        sway += a * (cos(th) * vec3(k.x / kl, 0.0, k.y / kl) + sin(th) * vec3(0.0, 1.0, 0.0));
    }
    vec2 sw2 = vec2(dot(sway, B0[0]), dot(sway, B0[1]));
    vec3 v = transpose(B0) * rd;                      // il raggio nella base B0 (x destra, y su, z avanti)
    vec3 acc = vec3(0.0);
    for (int l = 0; l < 3; l++) {
        float r = SW_DUST_R[l], cell = SW_DUST_CELL[l];
        if (v.z < 0.2) break;
        vec2 drift = sw2 - vec2(0.0, 2.0 * cell * t / SW_PERIOD);
        vec2 g = (v.xy * (r / v.z) - drift) / cell;   // in celle
        vec2 id = floor(g);
        float fl = float(l) * 19.0;
        float h0 = hash21(id + fl);
        if (h0 < 0.5) continue;                       // metà delle celle è vuota
        vec2 o = fract(h0 * vec2(97.13, 251.71));     // posizione e frequenze dallo stesso hash
        // ogni particella oscilla un poco nella sua cella (frequenze intere nel loop)
        vec2 c = id + 0.25 + 0.5 * o + 0.06 * sin(SW_TAU * t / SW_PERIOD * (1.0 + floor(3.0 * o.yx)) + SW_TAU * o);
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
    float el = radians(ctl.x);
    vec3 sunA = vec3(sin(SW_SUN_AZ) * cos(el), sin(el), -cos(SW_SUN_AZ) * cos(el));
    vec3 ldir = refract(-sunA, vec3(0.0, 1.0, 0.0), 1.0 / SW_N);
    float tIn = 1.0 - (0.02 + 0.98 * pow(1.0 - sunA.y, 5.0));  // Fresnel all'ingresso

    // camera: lo sguardo segue un po' il mouse (±8°); a riposo, o col mouse fuori, torna al centro
    vec2 look = (uMouse.xy / iResolution.xy - 0.5) * (0.28 * uMouse.z);
    float yaw = look.x, pitch = SW_PITCH + look.y;
    vec3 ro = vec3(0.0, -depth, 0.0);
    vec3 fw = vec3(sin(yaw) * cos(pitch), sin(pitch), -cos(yaw) * cos(pitch));
    vec3 rd = rayDir(q, ro, lookAt(ro, ro + fw, 0.0), SW_FOV);

    // superficie: dove il raggio incontra il piano medio
    float vy = max(rd.y, 0.03);
    float L = min(depth / vy, 80.0);
    vec2 s = ro.xz + rd.xz * L;
    float fp = max(length(fwidth(s)), 1e-4);
    // ampiezze col vento del momento: solo le onde corte (risposta SW_W.y) seguono il cielo registrato
    vec4 amp4[SW_AMP_TEX];
    for (int i = 0; i < SW_AMP_TEX; i++) {
        amp4[i] = dataAt(SW_OFF_AMP + i) * (1.0 + vec4(SW_W[4 * i].y, SW_W[4 * i + 1].y, SW_W[4 * i + 2].y,
                                                         SW_W[4 * i + 3].y) * (w - 1.0));
    }
    vec2 grad = swSlope(s, t, 1.0 / fp, amp4);
    vec3 nrm = normalize(vec3(-grad.x, 1.0, -grad.y));

    // finestra di Snell: il raggio esce in aria, oppure (oltre l'angolo limite) torna giù riflesso
    vec3 surf;
    vec3 down = reflect(rd, -nrm);
    vec3 deep = swAmbient(0.0, min(down.y, -0.05), 60.0);
    vec3 ra = refract(rd, -nrm, SW_N);
    if (dot(ra, ra) < 1e-6) {
        surf = deep;
    } else {
        float c = max(dot(ra, nrm), 0.0);
        float R = 0.02 + 0.98 * pow(1.0 - c, 5.0);
        surf = swSkyAir(ra, sunA, sunAmt) * (1.0 - R) + deep * R;
    }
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
    int steps = qSteps(int(mix(6.0, 14.0, smoothstep(0.08, 0.5, ph))));
    float len = min(L, SW_SHAFT_LEN);
    float ds = len / float(steps);
    // partenza sfalsata, fissa nel tempo: rumore a gradiente intrecciato, che a parità di campioni lascia
    // molta meno grana di un hash (i vicini di ogni pixel coprono tutto il passo)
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
    for (int i = 0; i < 14; i++) {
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
        vec3 j = max(d, 0.0) * SW_BETA * hs;
        float det = (1.0 - j.x) * (1.0 - j.y) - j.z * j.z;
        float eps = 0.035 + 0.012 * d;             // il disco del sole sfuoca appena i fuochi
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
