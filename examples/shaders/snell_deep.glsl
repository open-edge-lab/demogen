// Scena "snell window", vista in giù: lo stesso mare della vista in su (snell_water.glsl: stesse onde, stesso
// cielo, stesso blocco dati), ma lo sguardo scende verso il blu profondo.
//
// - Le lame di luce sono fogli quasi paralleli alla luce rifratta (ldir): in prospettiva convergono nel suo punto
//   di fuga, sotto, dove l'acqua le ha già spente. La camera guarda dalla parte verso cui va la luce, un po' di
//   lato (SD_YAW), e il punto di fuga cade nel terzo basso.
// - Lame nette: le stesse lenti della vista in su (le onde di 0,7-3,5 m, al rallentatore), più forti (SD_LENS,
//   fuochi fra ~4 e 12 m, proprio lungo lo sguardo), con fuochi stretti (SD_EPS) e poca sfocatura con la
//   profondità (SD_BLUR), contrasto C^1,5 e la luce sotto SD_FLOOR tolta fra una lama e l'altra.
// - Lame sottili senza rumore: fra due campioni lungo il raggio non si prende un punto, si integra. Lì y = det J /
//   eps è quasi lineare e la media di C^1,5 = eps^(-3/2) (y² + 1)^(-3/4) sul tratto viene dalla sua primitiva in
//   forma chiusa (sdPrim): un fuoco che cade fra due campioni conta per intero, e quando le lame si spostano la
//   luce cambia con continuità. Con i campioni puntuali una lama sottile c'era o non c'era, e lo sfalsamento
//   lasciava una trama a righine. Il passo sulla superficie resta sotto ~0,3 m: più lungo, la trama torna.
// - Costo: ~29 campioni per pixel, e quasi tutto è nel ciclo. Lì si fa avanzare solo il seno della fase di ogni
//   lente (all'hessiana serve solo lui), con la ricorrenza di Chebyshev: sin(p + (n+1)s) = 2 cos(s) sin(p + ns) -
//   sin(p + (n-1)s), un MAD per gruppo di 4 lenti; e la primitiva si calcola una volta per campione. Al tetto di
//   SD_CAP campioni (di lato, tre pixel su quattro) il raggio si accorcia fino a SD_LEN_MIN invece di allungare il
//   passo: lì la luce lontana è quasi spenta. Vicino al punto di fuga i campioni sono pochi e il raggio resta
//   intero, perché la piega luminosa delle lame che si vede lì nasce in fondo (con 11 m per tutti spariva).
// - Niente superficie (resta fuori dall'inquadratura) e niente pulviscolo: il fondo è la luce diffusa raccolta
//   lungo il raggio, che scende verso il buio.
//
// Il mouse (uMouse) gira un poco lo sguardo (±4°); a riposo (harness, poster) è al centro.
// Unità: metri; y in alto, superficie media in y = 0, camera in y = -profondità.

const float SD_PITCH = -0.85;      // rad (-49°): lo sguardo scende
const float SD_FOV = 1.22;         // rad (70°), verticale
const float SD_YAW = 0.35;         // rad: lo sguardo un po' di lato rispetto alla direzione della luce
const float SD_LEN = 14.0;         // m di raggio di vista con le lame (più in là la luce è quasi spenta)
const float SD_LEN_MIN = 10.0;     // m: fin dove si accorcia il raggio al tetto di campioni
const int SD_CAP = 30;             // campioni al massimo per raggio
const float SD_STEP = 0.22;        // m percorsi sulla superficie fra due campioni (le lenti sono lunghe ≥ 0,7 m)
const float SD_LENS = 2.5;         // guadagno sulla curvatura delle lenti
const float SD_EPS = 0.016;        // larghezza dei fuochi (in det): più piccola, lame più sottili
const float SD_FLOOR = 0.5;        // la luce sotto questa concentrazione non fa lama: buio fra le lame
const float SD_BLUR = 0.3 * SW_BLUR; // sfocatura delle lame con la profondità, molto meno che nella vista in su

// Primitiva di (y² + 1)^(-3/4), cioè di C^1,5 con eps = 1, in forma chiusa approssimata: esatta lontano dal fuoco
// (2,622 - 2/√|y|, 2,622 = B(1/2, 1/4) / 2) e con pendenza 1 in zero; errore massimo ~10% a |y| ≈ 1
float sdPrim(float y) {
    float a = abs(y);
    return sign(y) * 2.622 * (1.0 - inversesqrt(sqrt(1.0 + 1.5256 * a + 2.954 * a * a)));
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
    vec3 sunA, ldir;
    float tIn = swSun(radians(ctl.x), sunA, ldir);

    // camera: guarda dove va la luce (di lato di SD_YAW), in giù; il mouse la gira un poco
    vec2 hd = length(ldir.xz) > 1e-3 ? normalize(ldir.xz) : vec2(0.0, 1.0);
    vec2 look = (uMouse.xy / iResolution.xy - 0.5) * (SW_LOOK * uMouse.z);
    float yaw = atan(hd.x, -hd.y) + SD_YAW + look.x, pitch = SD_PITCH + look.y;
    vec3 ro = vec3(0.0, -depth, 0.0);
    vec3 fw = vec3(sin(yaw) * cos(pitch), sin(pitch), -cos(yaw) * cos(pitch));
    vec3 rd = rayDir(q, ro, lookAt(ro, ro + fw, 0.0), SD_FOV);
    vec4 amp4[SW_AMP_TEX];
    swAmps(w, amp4);

    // fondo: la luce diffusa raccolta lungo il raggio, che scende verso il buio
    vec3 col = swAmbient(depth, rd.y, 80.0);

    // Lame: come nella vista in su, il raggio di sole che arriva nel campione è entrato in sp = A + B·i (lineare
    // nel percorso), quindi la fase di ogni lente avanza di un passo fisso. Il passo segue quanto il raggio di vista
    // si sposta sulla superficie (lat): verso il punto di fuga il raggio corre lungo la luce e bastano pochi
    // campioni, di lato ne attraversa molte e ne servono di più; al tetto si accorcia il raggio, non il passo.
    float cth = dot(ldir, -rd);
    float ph = mix(swPhase(cth, 0.72), 0.0796, 0.25);  // guardando in giù la luce torna indietro: più isotropa
    vec2 tl = ldir.xz / ldir.y;
    vec2 lat = rd.xz - tl * rd.y;
    float ll = max(length(lat), 1e-3);
    float len = clamp(float(SD_CAP) * SD_STEP / ll, SD_LEN_MIN, SD_LEN);
    int steps = qSteps(int(clamp(len * ll / SD_STEP, 10.0, float(SD_CAP))));
    float ds = len / float(steps);
    // partenza sfalsata, fissa nel tempo (rumore a gradiente intrecciato)
    float sd0 = fract(52.9829189 * fract(dot(fragCoord, vec2(0.06711056, 0.00583715)))) * ds;
    vec2 A = ro.xz + tl * depth + lat * sd0;
    vec2 B = lat * ds;
    float d0 = depth - rd.y * sd0, dd = -rd.y * ds;
    // le 8 lenti in due gruppi da 4: seno della fase ora (s) e un passo prima (sp), 2 cos(passo) (k) e pesi
    // dell'hessiana (ampiezza × sfocatura × k k). La sfocatura qui è debole: la si prende a metà raggio,
    // costante, e il ciclo fa solo prodotti scalari
    float dm = d0 + 0.5 * dd * float(steps);
    vec4 sA, sB, pA, pB, kA, kB, xxA, zzA, xzA, xxB, zzB, xzB;
    for (int c = 0; c < 8; c++) {
        vec4 a = SW_K[c];
        float p = dot(a.xy, A) + a.w - a.z * t, st = dot(a.xy, B);
        float qa = amp4[c >> 2][c & 3] * exp(-0.5 * dot(a.xy, a.xy) * SD_BLUR * SD_BLUR * dm * dm);
        vec3 v1 = vec3(sin(p), sin(p - st), 2.0 * cos(st));
        vec3 v3 = qa * vec3(a.x * a.x, a.y * a.y, a.x * a.y);
        int g = c & 3;
        if (c < 4) {
            sA[g] = v1.x; pA[g] = v1.y; kA[g] = v1.z; xxA[g] = v3.x; zzA[g] = v3.y; xzA[g] = v3.z;
        } else {
            sB[g] = v1.x; pB[g] = v1.y; kB[g] = v1.z; xxB[g] = v3.x; zzB[g] = v3.y; xzB[g] = v3.z;
        }
    }
    vec3 e = exp(-SW_EXT * (d0 / -ldir.y + sd0));  // la luce che arriva nel campione e torna alla camera
    vec3 f = exp(-SW_EXT * (dd / -ldir.y + ds));
    float d = d0;
    float y0 = 0.0, g0 = 0.0;  // y e primitiva al campione precedente
    vec3 acc = vec3(0.0);
    for (int i = 0; i <= SD_CAP; i++) {
        if (i > steps) break;
        vec3 hs = -vec3(dot(sA, xxA) + dot(sB, xxB), dot(sA, zzA) + dot(sB, zzB), dot(sA, xzA) + dot(sB, xzB));
        vec4 nA = kA * sA - pA, nB = kB * sB - pB;  // Chebyshev: il seno un passo avanti
        pA = sA;
        pB = sB;
        sA = nA;
        sB = nB;
        vec3 j = d * (SW_BETA * SD_LENS) * hs;
        float det = (1.0 - j.x) * (1.0 - j.y) - j.z * j.z;
        float ie = 1.0 / (SD_EPS + 0.004 * d);  // fuochi più larghi in profondità (il disco del sole)
        float y = det * ie, g = sdPrim(y);
        if (i > 0) {
            // tratto fra il campione precedente e questo: media di C^1,5 con y lineare, dalla primitiva
            float dy = y - y0;
            float cc = ie * sqrt(ie) * (abs(dy) > 1e-3 ? (g - g0) / dy : pow(y * y + 1.0, -0.75));
            acc += e * max(cc - SD_FLOOR, 0.0);
            e *= f;
        }
        y0 = y;
        g0 = g;
        d += dd;
    }
    col += acc * ds * SW_SCATTER * ph * SW_SUN * (sunAmt * tIn * 4.0);
    fragColor = vec4(finalize(col, uv), 1.0);
}
