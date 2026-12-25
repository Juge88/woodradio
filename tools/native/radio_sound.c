/* The radio's "Deep" sound, as one LADSPA filter (used by tools/eq.sh).
 *
 * The other sounds are a fixed EQ into one limiter. That has two costs on a 4" speaker with a 3 W amp:
 * the deep bass is always cut, because at full blast the amp and speaker can't spare it - even though at
 * everyday volume they're nearly idle; and at full blast one limiter handles everything, so each bass hit
 * pushes the voices down with it. This does the same mids and treble as "fuller" (The Good One), but:
 *
 *   quiet    the bass the cabinet swallows is put back (the box's own roll-off is undone down to about
 *            60 Hz), plus a little extra lift the quieter it gets, because ears lose bass at low volume
 *   louder   as the bass nears its share of the amp, the deepest part steps back first - smoothly, with the
 *            level held for a second so it doesn't move with every beat - until it's the same bass as fuller
 *   loudest  bass has its own limiter and the rest its own compressor, so a kick drum can't duck a voice
 *
 * The amp plays one channel, so it's all worked out once, in mono.
 *
 * Numbers behind it: the speaker's data sheet (Dayton PC105-4: Fs 81.4 Hz, Qts 0.51, Vas 3.68 L) in a box
 * of about 3 L with polyfill gives a corner of 121 Hz, Q 0.76. The mid/treble bands are the ones measured
 * from this speaker on 2026-10-12. The amp starts clipping at -4 dBFS (2.5 W on 5 V).
 *
 * Build for the Pi 3:  arm-linux-gnueabihf-gcc -O3 -march=armv7-a -mfpu=neon-vfpv4 -mfloat-abi=hard \
 *                          -fno-math-errno -shared -fPIC -o radio_sound-armv7l.so radio_sound.c -lm
 */
#include <math.h>
#include <stdlib.h>
#include <string.h>
#include "ladspa_min.h"

#define BLK 16                      /* gains and moving filters are worked out every 16 samples (0.36 ms) */
#define PI 3.14159265358979323846

/* ---- the tuning ------------------------------------------------------------------------------------- */
#define BOX_HZ      121.0           /* the speaker's roll-off in this cabinet */
#define BOX_Q       0.76
#define SPLIT_HZ    170.0           /* bass / everything else */
#define CEIL_DB     (-4.0f)         /* where the amp starts to clip */
#define BASS_DB     (-7.0f)         /* the bass's own ceiling */
#define STEP_BACK   2.9f            /* how fast the deep bass steps back, per dB over its ceiling, per second */
#define HOLD_S      1.5f            /* ...then it stays put this long... */
#define COME_BACK   0.12f           /* ...and creeps back this much a second (1 = all of it) */
#define LIFT_FROM   (-18.0f)        /* the quiet-listening lift: none at this level (dBFS peak)... */
#define LIFT_FULL   (-45.0f)        /* ...all of it at this one */

enum { P_LOUD, P_REACH, P_LIFT, P_BASS, P_LEVEL, P_INL, P_INR, P_OUTL, P_OUTR, PORTS };

/* ---- small building blocks -------------------------------------------------------------------------- */
typedef struct { float b0, b1, b2, a1, a2, z1, z2; } Biquad;

static void bell(Biquad *q, float fs, float f, float gain_db, float oct) {      /* same maths as swh singlePara */
    double w = 2 * PI * f / fs, sw = sin(w), J = pow(10.0, gain_db * 0.025);
    double g = sw * sinh(0.34657359 * oct * w / sw), n = 1.0 / (1.0 + g / J);
    q->b0 = (float)((1 + g * J) * n); q->b1 = (float)(-2 * cos(w) * n); q->b2 = (float)((1 - g * J) * n);
    q->a1 = q->b1; q->a2 = (float)((1 - g / J) * n);
}
static inline float bq(Biquad *q, float x) {
    float y = q->b0 * x + q->z1;
    q->z1 = q->b1 * x - q->a1 * y + q->z2;
    q->z2 = q->b2 * x - q->a2 * y;
    return y;
}

/* state-variable filter: stays well behaved while its frequency moves, and exact down low */
typedef struct { double k, a1, a2, a3, s1, s2; } Svf;
static void svf_set(Svf *f, double fs, double hz, double q) {
    double x = PI * hz / fs, g = x * (1 + x * x / 3);                             /* tan(x), for small x */
    f->k = 1 / q; f->a1 = 1 / (1 + g * (g + f->k)); f->a2 = g * f->a1; f->a3 = g * f->a2;
}
static inline void svf_run(Svf *f, double x, double *lp, double *bp) {
    double v3 = x - f->s2, v1 = f->a1 * f->s1 + f->a2 * v3, v2 = f->s2 + f->a2 * f->s1 + f->a3 * v3;
    f->s1 = 2 * v1 - f->s1; f->s2 = 2 * v2 - f->s2;
    *lp = v2; *bp = v1;
}

/* the bass shape: undo the box down to fp, lift a little, and nothing below fh. s: 1 = quiet, 0 = loud */
typedef struct { Svf lt, sh, h1, h2; double c1, c0, m1, m0; } Bass;
static void bass_set(Bass *b, double fs, double s, double reach, double lift_db) {
    double fp = 103.0 * pow(reach / 103.0, s), qp = 1.13 * pow(0.82 / 1.13, s);       /* s = 0: fitted to fuller + Louder */
    double fh = 95.0 * pow(0.70 * reach / 95.0, s);
    double r = BOX_HZ / fp;
    svf_set(&b->lt, fs, fp, qp); b->c1 = r / BOX_Q; b->c0 = r * r;
    svf_set(&b->h1, fs, fh, 0.5412); svf_set(&b->h2, fs, fh, 1.3066);
    {                                                                            /* low shelf around 120 Hz */
        double A = pow(10.0, lift_db / 40), x = PI * 120.0 / fs, g = x * (1 + x * x / 3) / sqrt(A), k = 1 / 0.7;
        b->sh.k = k; b->sh.a1 = 1 / (1 + g * (g + k)); b->sh.a2 = g * b->sh.a1; b->sh.a3 = g * b->sh.a2;
        b->m1 = k * (A - 1); b->m0 = A * A - 1;
    }
}
static inline double bass_run(Bass *b, double x) {
    double lp, bp;
    svf_run(&b->lt, x, &lp, &bp); x = (x - b->lt.k * bp - lp) + b->c1 * bp + b->c0 * lp;
    svf_run(&b->sh, x, &lp, &bp); x = x + b->m1 * bp + b->m0 * lp;
    svf_run(&b->h1, x, &lp, &bp); x = x - b->h1.k * bp - lp;
    svf_run(&b->h2, x, &lp, &bp); return x - b->h2.k * bp - lp;
}

/* look-ahead limiter: works out the gain a few ms early, eases into it, holds, lets go slowly */
#define AVG 12                      /* blocks the gain change is spread over (4.4 ms) */
#define LAG 14                      /* blocks the sound is held back */
#define HIST 128
typedef struct {
    float ceil, up; int win;
    float need[HIST], avg[AVG], g, a, sum; int hp, ap;
    float line[(LAG + 1) * BLK]; int lp;
} Limiter;
static void lim_set(Limiter *l, float fs, float ceil_db, float hold_s, float release_s) {
    l->ceil = powf(10, ceil_db / 20); l->up = 1 - expf(-BLK / (release_s * fs));
    l->win = LAG + 2 + (int)(hold_s * fs / BLK); if (l->win > HIST) l->win = HIST;
    for (int i = 0; i < HIST; i++) l->need[i] = 1;
    for (int i = 0; i < AVG; i++) l->avg[i] = 1;
    l->g = l->a = 1; l->hp = l->ap = l->lp = 0; memset(l->line, 0, sizeof l->line);
}
static void lim_run(Limiter *l, float *x) {                                      /* in place, one block */
    float pk = 0, m = 1, s = 0, a0 = l->a;
    for (int i = 0; i < BLK; i++) { float v = fabsf(x[i]); if (v > pk) pk = v; }
    l->need[l->hp] = pk > l->ceil ? l->ceil / pk : 1; l->hp = (l->hp + 1) % HIST;
    for (int i = 1; i <= l->win; i++) { float v = l->need[(l->hp - i + HIST) % HIST]; if (v < m) m = v; }
    l->g += (1 - l->g) * l->up; if (l->g > m) l->g = m;
    l->avg[l->ap] = l->g; l->ap = (l->ap + 1) % AVG;
    for (int i = 0; i < AVG; i++) s += l->avg[i];
    l->a = s / AVG;
    for (int i = 0; i < BLK; i++) {
        float d = l->line[l->lp + i]; l->line[l->lp + i] = x[i];                 /* LAG blocks ago */
        x[i] = d * (a0 + (l->a - a0) * (i + 1) * (1.0f / BLK));
    }
    l->lp = (l->lp + BLK) % (LAG * BLK);
}

/* ---- the filter ------------------------------------------------------------------------------------- */
typedef struct {
    LADSPA_Data *port[PORTS];
    float fs;
    Biquad eq[4];
    Svf x1, xl, xh;                 /* the split */
    Bass now;                       /* the bass shape as it is right now */
    float set[4];                   /* reach, lift, bass, loud as last set up */
    double s, lift;                 /* the two moving things: how much of the deep bass is in, and the quiet lift */
    float hold, level, lhold;       /* s stays put this much longer; how loud the music is (peak, held) */
    float ms, env, cg;              /* compressor */
    Limiter lb, lo;
    float line[LAG * BLK]; int lp;  /* the rest waits for the bass's look-ahead */
    float in[BLK], out[BLK]; int n;
} Radio;

static void setup(Radio *r, float loud, float reach, float lift, float bass) {
    r->set[0] = reach; r->set[1] = lift; r->set[2] = bass; r->set[3] = loud;
}

static void reset(Radio *r) {
    float fs = r->fs; LADSPA_Data *p[PORTS]; memcpy(p, r->port, sizeof p);
    memset(r, 0, sizeof *r); memcpy(r->port, p, sizeof p); r->fs = fs;
    bell(&r->eq[0], fs, 14500, -9, 0.65f); bell(&r->eq[1], fs, 9400, 4, 0.6f);
    bell(&r->eq[2], fs, 5500, 5, 1.4f); bell(&r->eq[3], fs, 1470, -2, 0.5f);
    svf_set(&r->x1, fs, SPLIT_HZ, 0.70710678); svf_set(&r->xl, fs, SPLIT_HZ, 0.70710678); svf_set(&r->xh, fs, SPLIT_HZ, 0.70710678);
    lim_set(&r->lb, fs, BASS_DB, 0.020f, 0.22f); lim_set(&r->lo, fs, CEIL_DB, 0.006f, 0.25f);
    r->s = 1; r->cg = 1; r->level = -60; r->set[0] = -1;
}

static void block(Radio *r) {
    const float loud = r->set[3] > 0.5f, fs = r->fs, dt = BLK / fs;
    const float make = powf(10, (loud ? 8.0f : 0.0f) / 20), out = powf(10, (-4.0f + *r->port[P_LEVEL]) / 20);
    float lo[BLK], hi[BLK], pk = 0, qk = 0, ms = 0;
    for (int i = 0; i < BLK; i++) {
        float x = r->in[i], v = fabsf(x); if (v > pk) pk = v;
        x = bq(&r->eq[3], bq(&r->eq[2], bq(&r->eq[1], bq(&r->eq[0], x))));
        double lp, bp, l2, b2; svf_run(&r->x1, x, &lp, &bp);                      /* Linkwitz-Riley: both halves add back up flat */
        double h = x - r->x1.k * bp - lp;
        svf_run(&r->xl, lp, &l2, &b2); lo[i] = (float)l2;
        svf_run(&r->xh, h, &l2, &b2); hi[i] = (float)(h - r->xh.k * b2 - l2);
        ms += hi[i] * hi[i];
    }
    const float bg = make * out * powf(10, r->set[2] / 20);

    /* the quieter the music, the more lift (a pause isn't quiet listening) */
    float x = 20 * log10f(pk + 1e-6f);
    if (x >= r->level) { r->level += (x - r->level) * (1 - expf(-dt / 0.010f)); r->lhold = 4; }
    else if (r->lhold > 0) r->lhold -= dt;
    else if (x > -80 && r->level > x) r->level -= 1.0f * dt;
    double lift = (LIFT_FROM - r->level) / (LIFT_FROM - LIFT_FULL); lift = lift < 0 ? 0 : lift > 1 ? 1 : lift;
    r->lift += (lift * r->set[1] * r->s - r->lift) * (1 - exp(-dt / 0.3));

    bass_set(&r->now, fs, r->s, r->set[0], r->lift);
    for (int i = 0; i < BLK; i++) { float v; lo[i] = (float)bass_run(&r->now, lo[i]) * bg; v = fabsf(lo[i]); if (v > qk) qk = v; }

    /* more bass than its share of the amp? The deepest part steps back, just as far as it has to */
    x = 20 * log10f(qk + 1e-6f) - BASS_DB;
    if (x > 0) { r->s -= (x < 12 ? x : 12) * STEP_BACK * dt; if (r->s < 0) r->s = 0; r->hold = HOLD_S; }
    else if (r->hold > 0) r->hold -= dt;
    else if (x > -80) { r->s += COME_BACK * dt; if (r->s > 1) r->s = 1; }
    lim_run(&r->lb, lo);

    /* everything else: 3:1 above -14 dB with a soft knee when Louder is on, else untouched */
    float g = 1;
    if (loud) {
        r->ms += (ms / BLK - r->ms) * (1 - expf(-dt / 0.006f));
        float e = sqrtf(r->ms); r->env += (e - r->env) * (1 - expf(-dt / (e > r->env ? 0.030f : 0.250f)));
        float d = 20 * log10f(r->env + 1e-6f) + 14, rs = 2.0f / 3;
        if (d >= 6) g = powf(10, -d * rs / 20);
        else if (d > -6) g = powf(10, -rs * (d + 6) * (d + 6) / 24 / 20);
    }
    float c0 = r->cg; r->cg = g;
    for (int i = 0; i < BLK; i++) {
        float d = r->line[r->lp + i];
        r->line[r->lp + i] = hi[i] * (c0 + (g - c0) * (i + 1) * (1.0f / BLK)) * make * out;
        r->out[i] = d + lo[i];
    }
    r->lp = (r->lp + BLK) % (LAG * BLK);
    lim_run(&r->lo, r->out);
    if (!(fabsf(r->out[BLK - 1]) < 4)) {                                          /* a broken number? start clean (never in practice) */
        float k[4]; memcpy(k, r->set, sizeof k); reset(r); setup(r, k[3], k[0], k[1], k[2]);
    }
}

static LADSPA_Handle mk(const LADSPA_Descriptor *d, unsigned long fs) {
    (void)d; Radio *r = calloc(1, sizeof *r); if (r) { r->fs = (float)fs; reset(r); } return r;
}
static void conn(LADSPA_Handle h, unsigned long p, LADSPA_Data *d) { if (p < PORTS) ((Radio *)h)->port[p] = d; }
static void act(LADSPA_Handle h) { reset(h); }
static void run(LADSPA_Handle h, unsigned long n) {
    Radio *r = h; const float *L = r->port[P_INL], *R = r->port[P_INR]; float *oL = r->port[P_OUTL], *oR = r->port[P_OUTR];
    float reach = *r->port[P_REACH], lift = *r->port[P_LIFT], bass = *r->port[P_BASS], loud = *r->port[P_LOUD];
    reach = reach < 45 ? 45 : reach > 95 ? 95 : reach; lift = lift < 0 ? 0 : lift > 9 ? 9 : lift; bass = bass < -9 ? -9 : bass > 6 ? 6 : bass;
    if (reach != r->set[0] || lift != r->set[1] || bass != r->set[2] || loud != r->set[3]) setup(r, loud, reach, lift, bass);
    for (unsigned long i = 0; i < n; i++) {
        float y = r->out[r->n]; r->in[r->n] = (L[i] + R[i]) * 0.5f;
        oL[i] = oR[i] = y;
        if (++r->n == BLK) { r->n = 0; block(r); }
    }
}
static void rm(LADSPA_Handle h) { free(h); }

#define HB (LADSPA_HINT_BOUNDED_BELOW | LADSPA_HINT_BOUNDED_ABOVE)
static const LADSPA_PortDescriptor PD[PORTS] = {
    LADSPA_PORT_INPUT | LADSPA_PORT_CONTROL, LADSPA_PORT_INPUT | LADSPA_PORT_CONTROL, LADSPA_PORT_INPUT | LADSPA_PORT_CONTROL,
    LADSPA_PORT_INPUT | LADSPA_PORT_CONTROL, LADSPA_PORT_INPUT | LADSPA_PORT_CONTROL,
    LADSPA_PORT_INPUT | LADSPA_PORT_AUDIO, LADSPA_PORT_INPUT | LADSPA_PORT_AUDIO,
    LADSPA_PORT_OUTPUT | LADSPA_PORT_AUDIO, LADSPA_PORT_OUTPUT | LADSPA_PORT_AUDIO};
static const char *const PN[PORTS] = {"Louder", "Reach (Hz)", "Quiet lift (dB)", "Bass (dB)", "Level (dB)",
                                      "Input 1", "Input 2", "Output 1", "Output 2"};
static const LADSPA_PortRangeHint PH[PORTS] = {{HB, 0, 1}, {HB, 45, 95}, {HB, 0, 9}, {HB, -9, 6}, {HB, -24, 0}, {0, 0, 0}, {0, 0, 0}, {0, 0, 0}, {0, 0, 0}};
static const LADSPA_Descriptor D = {
    .UniqueID = 8780, .Label = "radio_deep", .Properties = LADSPA_PROPERTY_HARD_RT_CAPABLE, .Name = "Wood radio: Deep",
    .Maker = "Gwaltney radio", .Copyright = "None", .PortCount = PORTS, .PortDescriptors = PD, .PortNames = PN, .PortRangeHints = PH,
    .instantiate = mk, .connect_port = conn, .activate = act, .run = run, .cleanup = rm};
const LADSPA_Descriptor *ladspa_descriptor(unsigned long i) { return i ? 0 : &D; }
