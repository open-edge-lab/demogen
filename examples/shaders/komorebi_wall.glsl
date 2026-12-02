// Komorebi: l'ombra di una chioma mossa dal vento su un muro d'intonaco, nella luce bassa della golden hour.
// Il moto non è inventato qui. scripts/komorebi_sim.py simula vento, rami e foglie e lo shader legge i
// risultati dal blocco dati (dataAt):
// - rami e rametti: due angoli per elemento, ricostruiti dai modi principali a fotogrammi chiave
//   (Catmull-Rom); il rametto segue il ramo come nella simulazione (cinematica linearizzata);
// - foglie: torsione e oscillazione dalle armoniche dominanti del tremolio simulato (k interi: il loop
//   si chiude da solo);
// - ombre: tutto si proietta lungo il sole nel "piano del fascio" (KB_P1, KB_P2). Lì la penombra è un
//   disco largo quanto la distanza dal muro × il raggio del sole: le foglie lontane fanno chiazze
//   morbide e le immagini del sole fra i buchi, quelle del ramo vicino sagome nitide.
// - cielo: nuvole di passaggio. Per fotogramma chiave l'intensità del sole (cambia solo quella),
//   l'inviluppo del tremolio (sotto la nuvola il vento rinforza e le foglie tremano di più) e il carico
//   statico del vento (col vento forte ogni lamina si gira della sua risposta, nel texel 6 della foglia).
// Unità: metri sul muro, alto 1 m nell'inquadratura, origine al centro. Loop di KB_PERIOD secondi.
// Dal vivo (examples/web/komorebi.html) la pagina simula il vento e riscrive a ogni fotogramma gli stessi
// record: l'angolo di ogni ramo nel carico del modo costante, la posa esatta di ogni foglia con armoniche e
// risposte a zero, la griglia della posa, la luce. Lo shader non cambia: legge sempre e solo il blocco dati.

const float KB_TAU = 6.28318530718;

vec4 kbModes[KB_MQ]; // modi principali al tempo corrente

vec2 kbProj(vec3 v) { return vec2(dot(v, KB_P1), dot(v, KB_P2)); }

// Catmull-Rom fra quattro fotogrammi chiave.
vec4 kbCR(vec4 p0, vec4 p1, vec4 p2, vec4 p3, float f) {
    return 0.5 * (2.0 * p1 + (p2 - p0) * f + (2.0 * p0 - 5.0 * p1 + 4.0 * p2 - p3) * f * f
                  + (3.0 * p1 - p0 - 3.0 * p2 + p3) * f * f * f);
}

void kbLoadModes(float t) {
    float u = t * KB_RATE;
    int k = int(u);
    float f = u - float(k);
    int k0 = KB_OFF_MODES + ((k + KB_KEYS - 1) % KB_KEYS) * KB_MQ;
    int k1 = KB_OFF_MODES + (k % KB_KEYS) * KB_MQ;
    int k2 = KB_OFF_MODES + ((k + 1) % KB_KEYS) * KB_MQ;
    int k3 = KB_OFF_MODES + ((k + 2) % KB_KEYS) * KB_MQ;
    for (int j = 0; j < KB_MQ; j++) {
        kbModes[j] = kbCR(dataAt(k0 + j), dataAt(k1 + j), dataAt(k2 + j), dataAt(k3 + j), f);
    }
}

// Cielo al tempo t, fra due fotogrammi chiave: (sole che passa, inviluppo della torsione, inviluppo
// dell'oscillazione, carico statico). Curve lente: basta l'interpolazione lineare.
vec4 kbSky(float t) {
    float u = t * KB_RATE;
    int k = int(u);
    return mix(dataAt(KB_OFF_SKY + k % KB_KEYS), dataAt(KB_OFF_SKY + (k + 1) % KB_KEYS), u - float(k));
}

// Rotazione dell'elemento rispetto al genitore (record al texel o, direzione d): θ = carichi · modi (uno dei
// modi vale sempre 1 e porta l'angolo medio), r = θ1 a1 + θ2 a2 con a1 = a2 × d.
vec3 kbRot(int o, vec3 d) {
    vec3 a2 = dataAt(o + 2).xyz;
    vec2 th = vec2(0.0);
    for (int j = 0; j < KB_MQ; j++) {
        th += vec2(dot(dataAt(o + 3 + j), kbModes[j]), dot(dataAt(o + 3 + KB_MQ + j), kbModes[j]));
    }
    return th.x * cross(a2, normalize(d)) + th.y * a2;
}

// Frazione del disco del sole coperta da una striscia di mezza larghezza h a distanza x dal suo asse, con
// penombra di raggio rb. La parte del disco oltre una retta a distanza u·rb dal centro è circa
// smoothstep(-1, 1, u): liscia come il profilo vero (un kernel a scatola fa bande di Mach ai bordi).
float kbCover(float x, float h, float rb) {
    return smoothstep(-rb, rb, h - x) - smoothstep(-rb, rb, -h - x);
}

// Ombra di una foglia (record al texel lo) a distanza dq dal suo centro a riposo, nel fascio; rb = penombra.
// Ritorna la frazione di sole coperta. sky = kbSky(t).
float kbLeaf(int lo, vec2 dq, float rb, float tn, vec4 sky) {
    // tremolio: armoniche a frequenza intera nel loop per l'inviluppo del cielo, più la risposta della foglia
    // al carico statico del vento
    vec4 l1 = dataAt(lo + 1);
    vec4 l2 = dataAt(lo + 2);
    vec4 l3 = dataAt(lo + 3);
    vec4 l4 = dataAt(lo + 4);
    vec4 l5 = dataAt(lo + 5);
    vec4 l6 = dataAt(lo + 6);
    float hw0 = l6.x;
    vec4 w = KB_TAU * fract(l3 * tn);
    vec4 cw = cos(w);
    vec4 sw = sin(w);
    float al = sky.y * (dot(l4.xz, cw.xy) + dot(l4.yw, sw.xy)) + l6.y * sky.w;
    float be = sky.z * (dot(l5.xz, cw.zw) + dot(l5.yw, sw.zw)) + l6.z * sky.w;
    // angoli piccoli: serie al quarto ordine
    float a2 = al * al;
    float b2 = be * be;
    float ca = 1.0 - a2 * (0.5 - a2 / 24.0), sa = al * (1.0 - a2 / 6.0);
    float cb = 1.0 - b2 * (0.5 - b2 / 24.0), sb = be * (1.0 - b2 / 6.0);

    // riferimento della foglia ruotato e proiettato: nervatura T, larghezza W; il centro della lamina
    // gira col picciolo intorno all'attacco
    vec2 T = cb * l1.xy + sb * l1.zw;
    vec2 W = ca * (cb * l1.zw - sb * l1.xy) + sa * l2.xy;
    vec2 d = dq - l2.z * (T - l1.xy);

    // lamina ovale con punta (più stretta verso l'apice): l'ellisse proiettata è {A u : |u| <= 1} con
    // A = [hl T, hw W], cioè d^T Q^-1 d <= 1 con Q = A A^T. Q + ε² I tiene ben posta una foglia vista di
    // taglio: diventa una linea spessa ε invece di allungarsi.
    float hl = l2.w;
    float s = dot(d, T) / max(dot(T, T), 1e-6);
    float hw = hw0 * (1.0 - 0.38 * smoothstep(-0.3 * hl, hl, s));
    vec2 Th = hl * T;
    vec2 Wh = hw * W;
    const float EPS2 = 2.5e-7;  // (0,5 mm)²
    float qa = Th.x * Th.x + Wh.x * Wh.x + EPS2;
    float qb = Th.x * Th.y + Wh.x * Wh.y;
    float qc = Th.y * Th.y + Wh.y * Wh.y + EPS2;
    float qd = qa * qc - qb * qb;
    vec2 g = vec2(qc * d.x - qb * d.y, qa * d.y - qb * d.x) / qd;   // Q^-1 d
    float E = sqrt(max(dot(d, g), 0.0));
    // semiassi (radici degli autovalori di Q) e asse maggiore u
    float tr = qa + qc;
    float disc = sqrt(max(tr * tr - 4.0 * qd, 0.0));
    float lmax = 0.5 * (tr + disc);
    float rho = sqrt(max(0.5 * (tr - disc), EPS2));  // semiasse minore
    vec2 u = normalize(qa >= qc ? vec2(lmax - qc, qb) : vec2(qb, lmax - qa) + vec2(1e-12, 0.0));
    // distanza firmata approssimata dal bordo, (E - 1) / |∇E| con ∇E = Q^-1 d / E: buona vicino alla lamina,
    // ma lungo il prolungamento di un'ellisse sottile (una foglia di taglio) sottostima di molto. La lamina
    // sta nel rettangolo |u| <= a, |v| <= b: la distanza vera non è mai minore di |du| - a e |dv| - b.
    float sd = (E - 1.0) * E / max(length(g), 1e-6);
    sd = max(sd, max(abs(dot(d, u)) - sqrt(lmax), abs(dot(d, vec2(-u.y, u.x))) - rho));
    return kbCover(max(rho + sd, 0.0), rho, rb);
}

// Intonaco: onde sinusoidali che si deformano a vicenda (il segno della cazzuola), niente hash: costa poco
// e non ha giunture. Le onde fini entrano solo finché sono più larghe di ~2 pixel (detailFade).
float kbWave(vec2 p, vec2 k, vec2 kw, float warp) {
    return sin(dot(p, k) + warp * sin(dot(p, kw)));
}

float kbPlaster(vec2 p, float px) {
    float h = 0.50 * kbWave(p, vec2(7.1, 3.3), vec2(-2.9, 5.7), 1.3);
    h += 0.30 * kbWave(p, vec2(-11.3, 13.7), vec2(9.1, 4.3), 0.9);
    h += 0.18 * kbWave(p, vec2(29.0, -23.0), vec2(17.0, 31.0), 0.7) * detailFade(KB_TAU / (37.0 * px));
    h += 0.10 * kbWave(p, vec2(-61.0, 47.0), vec2(53.0, 67.0), 0.6) * detailFade(KB_TAU / (77.0 * px));
    return h;
}

void mainImage(out vec4 fragColor, in vec2 fragCoord) {
    vec2 uv = fragCoord / iResolution.xy;
    vec2 p = (fragCoord - 0.5 * iResolution.xy) / iResolution.y;
    float px = 1.0 / iResolution.y;                 // metri di muro per pixel
    float t = wrapTime(iTime, KB_PERIOD);
    float tn = t / KB_PERIOD;
    vec4 sky = kbSky(t);

    // intonaco: ondulazione della cazzuola e grana, macchie larghe
    float h = kbPlaster(p, px);
    vec3 nrm = normalize(vec3(-dFdx(h), -dFdy(h), 0.0) / px * 0.0025 + vec3(0.0, 0.0, 1.0));
    float stain = kbWave(p, vec2(2.3, -1.1), vec2(1.7, 2.9), 1.6) * kbWave(p, vec2(-1.3, 3.1), vec2(3.7, 0.9), 1.1);

    vec2 q = vec2(dot(p, KB_P1.xy), dot(p, KB_P2.xy)); // il punto del muro nel piano del fascio
    float aa = px * KB_P2.y;                            // un pixel nel fascio: la penombra minima
    vec3 trans = vec3(1.0);                             // luce del sole che arriva (per canale)

    ivec2 cell = ivec2(floor((p - vec2(KB_GRID_X0, KB_GRID_Y0)) / KB_CELL));
    if (cell.x >= 0 && cell.y >= 0 && cell.x < KB_GRID_NX && cell.y < KB_GRID_NY) {
        kbLoadModes(t);
        vec4 ct = dataAt(KB_OFF_CELL + cell.y * KB_GRID_NX + cell.x);
        int eTex = KB_OFF_ELIST + int(ct.x + 0.5);
        int lTex = KB_OFF_LLIST + int(ct.z + 0.5);  // avanza di un texel per gruppo di 4 foglie
        int ne = int(ct.y + 0.5);
        vec4 ebuf = vec4(0.0);
        // ultimo ramo ricostruito: nella cella i rametti seguono il loro ramo
        int cacheP = -1;
        vec3 cacheR = vec3(0.0);
        vec3 cacheB = vec3(0.0);
        for (int i = 0; i < KB_MAX_ELEMS; i++) {
            if (i >= ne) break;
            if ((i & 1) == 0) ebuf = dataAt(eTex + i / 2);
            int e = int(ebuf.x + 0.5);
            int cnt = int(ebuf.y + 0.5);
            ebuf = ebuf.zwxy;

            // elemento: rotazione del genitore → spostamento della base, più la propria
            int o = KB_OFF_ELEM + e * KB_ELEM_TEX;
            vec4 e0 = dataAt(o);
            vec4 e1 = dataAt(o + 1);
            vec3 rp = vec3(0.0);
            vec3 uB = vec3(0.0);
            bool root = e1.w < -0.5;
            if (!root) {
                int pi = int(e1.w + 0.5);
                if (pi != cacheP) {
                    int op = KB_OFF_ELEM + pi * KB_ELEM_TEX;
                    cacheP = pi;
                    cacheB = dataAt(op).xyz;
                    cacheR = kbRot(op, dataAt(op + 1).xyz);
                }
                rp = cacheR;
                uB = cross(rp, e0.xyz - cacheB);
            }
            vec3 r = rp + kbRot(o, e1.xyz);
            if (root) {
                cacheP = e;
                cacheR = r;
                cacheB = e0.xyz;
            }

            // legno: capsula fra base e punta, penombra dalla profondità a metà ramo
            vec3 base = e0.xyz + uB;
            vec2 qb = q - kbProj(base);
            vec2 bt = kbProj(e1.xyz + cross(r, e1.xyz));
            float hh = clamp(dot(qb, bt) / dot(bt, bt), 0.0, 1.0);
            float rbw = max((base.z + 0.5 * e1.z) * KB_BLUR, aa);
            trans *= 1.0 - kbCover(length(qb - bt * hh), e0.w * (1.0 - 0.45 * hh), rbw);

            // foglie dell'elemento, a gruppi di 4 (quattro letture indipendenti). Il centro a riposo C della
            // lamina è rigido con l'elemento: P(C + r × C) = (C · A1, C · A2)
            vec3 A1 = KB_P1 + cross(KB_P1, r);
            vec3 A2 = KB_P2 + cross(KB_P2, r);
            for (int j = 0; j < KB_MAX_LEAVES; j += 4) {
                if (j >= cnt) break;
                ivec4 lo = KB_OFF_LEAF + 7 * ivec4(dataAt(lTex) + 0.5);
                lTex++;
                vec4 c0 = dataAt(lo.x);
                vec4 c1 = dataAt(lo.y);
                vec4 c2 = dataAt(lo.z);
                vec4 c3 = dataAt(lo.w);
                mat4x3 C = mat4x3(c0.xyz, c1.xyz, c2.xyz, c3.xyz);
                vec4 dx = qb.x - A1 * C;
                vec4 dy = qb.y - A2 * C;
                vec4 rb = max((base.z + vec4(c0.z, c1.z, c2.z, c3.z)) * KB_BLUR, vec4(aa));
                vec4 rr = vec4(c0.w, c1.w, c2.w, c3.w) + rb;
                // dentro la portata, e non un posto vuoto in fondo al gruppo
                vec4 hit = step(dx * dx + dy * dy, rr * rr) * step(float(j) + vec4(0.0, 1.0, 2.0, 3.0), vec4(float(cnt) - 0.5));
                // solo le foglie colpite (un while: il compilatore non lo srotola, la forma resta una volta)
                while (dot(hit, vec4(1.0)) > 0.5) {
                    if (hit.x > 0.5) {
                        trans *= 1.0 - kbLeaf(lo.x, vec2(dx.x, dy.x), rb.x, tn, sky) * (vec3(1.0) - KB_LEAF_TX);
                    }
                    hit.x = 0.0;
                    lo = lo.yzwx;
                    dx = dx.yzwx;
                    dy = dy.yzwx;
                    rb = rb.yzwx;
                    hit = hit.yzwx;
                }
            }
        }
    }

    // luce: sole radente dorato sull'intonaco; nell'ombra il cielo, più freddo, e il rimbalzo caldo da terra
    float ndl = max(dot(nrm, KB_SUN), 0.0);
    float fall = 1.0 - 0.22 * smoothstep(-0.9, 1.0, p.x + 0.25 * p.y);   // il fascio è più caldo a sinistra
    vec3 albedo = KB_PLASTER * (0.93 + 0.07 * stain + 0.06 * h);
    // texel di controllo: (intensità del sole, peso del cielo registrato). Nel loop (1, 1): il sole segue le
    // nuvole registrate. Dal vivo la pagina scrive (luce del suo cursore, 0): il cursore segue il loop della
    // pagina o la mano
    vec4 ctl = dataAt(KB_CTRL);
    float through = mix(1.0, sky.x, ctl.y);   // intensità del sole fra le nuvole
    vec3 sun = KB_SUNLIGHT * ctl.x * through * ndl * fall * trans;
    vec3 amb = KB_SKY * (0.9 + 0.3 * nrm.y) + KB_BOUNCE * (0.55 - 0.45 * p.y);
    vec3 col = albedo * (sun + amb);

    fragColor = vec4(finalize(col, uv), 1.0);
}
