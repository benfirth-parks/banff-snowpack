/* Compiled twin of the column model's hourly loop (column.py run_hours with ColumnExt or process.ProcessExt), ADR-545.
 *
 * It must give the Python version's numbers to the last bit, so every expression keeps numpy's order of operations,
 * sums are numpy's pairwise sums, exponentials on arrays go through numpy's own loop and the heat equation through
 * scipy's own LAPACK (both passed in as function pointers). Build without fused multiply-adds (-ffp-contract=off) and
 * without fast-math. fastcol.py generates the P_* parameter indices and the constants from its own list.
 *
 * The Python functions are the reference: change them first, then this file, then fastcol.REFERENCE_SHA. */
#include <math.h>
#include <stddef.h>
#include <string.h>

#define CAP 512
#define NR 17
enum { PP, DF, RG, FC, DH, SH, MF, CR, IFC }; /* order of fastcol.CLASSES; codes 0..8 are the same names */

typedef void (*uloop)(char **, const ptrdiff_t *, const ptrdiff_t *, void *);
typedef void (*gtsv_t)(int *, int *, double *, double *, double *, double *, int *, int *);

typedef struct {
    int n;
    double dz[CAP], ice[CAP], water[CAP], T[CAP], hard0[CAP], rho0[CAP], age[CAP], fac[CAP], dhp[CAP], rnd[CAP],
        wet_h[CAP], frz[CAP], nw[CAP], gbar[CAP], bond[CAP], frho[CAP], fage[CAP];
    int cls[CAP], code[CAP], code2[CAP]; /* code2: the start pit's second grain type (ADR-504), -1 none */
} Col;

typedef struct {
    int active, fresh, n_day, sun_days;
    double cold_h, rain, warm_h, tmax, day_sw[24];
} Spell;

typedef struct {
    const double *p;
    uloop exp_loop;
    void *exp_data;
    gtsv_t gtsv;
} Env;

#define G(name) (e->p[P_##name])
#define MIN2(a, b) ((a) < (b) ? (a) : (b))
#define MAX2(a, b) ((a) > (b) ? (a) : (b))

static double clip(double x, double lo, double hi) { return x < lo ? lo : (x > hi ? hi : x); }

static void vexp(const Env *e, const double *x, double *y, int n) {
    char *args[2] = {(char *)x, (char *)y};
    ptrdiff_t dim = n, st[2] = {sizeof(double), sizeof(double)};
    if (n > 0) e->exp_loop(args, &dim, st, e->exp_data);
}

static double pairwise(const double *a, int n) { /* numpy's DOUBLE_pairwise_sum, contiguous */
    if (n < 8) {
        double r = 0.0;
        for (int i = 0; i < n; i++) r += a[i];
        return r;
    }
    if (n <= 128) {
        double r[8];
        int i;
        for (int k = 0; k < 8; k++) r[k] = a[k];
        for (i = 8; i < n - (n % 8); i += 8)
            for (int k = 0; k < 8; k++) r[k] += a[i + k];
        double s = ((r[0] + r[1]) + (r[2] + r[3])) + ((r[4] + r[5]) + (r[6] + r[7]));
        for (; i < n; i++) s += a[i];
        return s;
    }
    int h = n / 2;
    h -= h % 8;
    return pairwise(a, h) + pairwise(a + h, n - h);
}

static double depth_of(const Col *c) { return pairwise(c->dz, c->n); }
static double rho_of(const Col *c, int i) { return (c->ice[i] + c->water[i]) / MAX2(c->dz[i], 1e-6); }

static void set_cls(Col *c, int i, int k) {
    c->cls[i] = k;
    c->code[i] = k;
    c->code2[i] = -1;
    c->hard0[i] = NAN;
}

#define EACH_ARR(X) X(dz) X(ice) X(water) X(T) X(hard0) X(rho0) X(age) X(fac) X(dhp) X(rnd) X(wet_h) X(frz) X(nw) \
    X(gbar) X(bond) X(frho) X(fage) X(cls) X(code) X(code2)

static void keep(Col *c, const char *mask) {
    int m = 0;
    for (int i = 0; i < c->n; i++) {
        if (!mask[i]) continue;
        if (m != i) {
#define MV(f) c->f[m] = c->f[i];
            EACH_ARR(MV)
#undef MV
        }
        m++;
    }
    c->n = m;
}

static void drop(Col *c, int j) {
    size_t k = (size_t)(c->n - j - 1);
#define SH1(f) memmove(&c->f[j], &c->f[j + 1], k * sizeof(c->f[0]));
    EACH_ARR(SH1)
#undef SH1
    c->n--;
}

static void merge(Col *c, int i) { /* element i + 1 into i */
    int j = i + 1;
    double wi = c->ice[i] + 1e-9, wj = c->ice[j] + 1e-9, w = wi + wj;
#define AV(f) c->f[i] = (c->f[i] * wi + c->f[j] * wj) / w;
    AV(T) AV(age) AV(fac) AV(dhp) AV(rnd) AV(wet_h) AV(gbar) AV(bond) AV(fage)
#undef AV
    if (!(c->dz[i] >= c->dz[j])) {
        c->hard0[i] = c->hard0[j];
        c->rho0[i] = c->rho0[j];
        c->frho[i] = c->frho[j];
    }
    if (c->dz[j] > c->dz[i]) {
        c->cls[i] = c->cls[j];
        c->code[i] = c->code[j];
        c->code2[i] = c->code2[j];
    }
    if (c->nw[j] != 0.0) c->nw[i] = 1.0;
    c->dz[i] += c->dz[j];
    c->ice[i] += c->ice[j];
    c->water[i] += c->water[j];
    c->frz[i] += c->frz[j];
    drop(c, j);
}

static int append(Col *c, double dz, double ice, double T, int k) {
    int i = c->n;
    if (i >= CAP) return -1;
    c->dz[i] = dz;
    c->ice[i] = ice;
    c->T[i] = T;
    c->hard0[i] = c->rho0[i] = NAN;
    c->water[i] = c->age[i] = c->fac[i] = c->dhp[i] = c->rnd[i] = c->wet_h[i] = c->frz[i] = c->gbar[i] = 0.0;
    c->bond[i] = c->frho[i] = c->fage[i] = 0.0;
    c->nw[i] = 1.0;
    c->cls[i] = c->code[i] = k;
    c->code2[i] = -1;
    c->n++;
    return 0;
}

static void tidy(const Env *e, Col *c) {
    char m[CAP];
    while (G(tidy_keep) != 0.0 && c->n > 1) { /* ADR-620: a vanishing element hands its water and ice over */
        int i = c->n - 1;
        while (i >= 0 && ((c->dz[i] > G(MIN_DZ) && c->ice[i] > 1e-4) || c->cls[i] == SH)) i--;
        if (i < 0) break;
        int j = i ? i - 1 : 1;
        c->dz[j] += c->dz[i];
        c->ice[j] += c->ice[i];
        c->water[j] += c->water[i];
        drop(c, i);
    }
    if (c->n) {
        int all = 1;
        for (int i = 0; i < c->n; i++) all &= m[i] = (c->dz[i] > G(MIN_DZ)) && (c->ice[i] > 1e-4);
        if (!all) keep(c, m);
    }
    while (c->n > G(MAX_ELEMENTS)) {
        int k = -1;
        double best = 0.0;
        for (int i = 0; i < c->n - 11; i++) {
            if (c->cls[i] != c->cls[i + 1] || c->cls[i] == SH) continue;
            double s = c->dz[i] + c->dz[i + 1];
            if (k < 0 || s < best) best = s, k = i;
        }
        if (k < 0) {
            k = 0;
            best = c->dz[0] + c->dz[1];
            for (int i = 1; i < c->n - 1; i++) {
                double s = c->dz[i] + c->dz[i + 1];
                if (s < best) best = s, k = i;
            }
        }
        merge(c, k);
    }
}

/* ------------------------------------------------------------------------------------------------ energy, water */

static double cond_of(const Env *e, const Col *c, int i) {
    double r = clip(rho_of(c, i), 50.0, 917.0) / 1000.0;
    double k = r < 0.156 ? 0.023 + 0.234 * r : 0.138 - 1.01 * r + 3.233 * r * r;
    k = clip(k, 0.02, 2.2) * G(col_conductivity_mult);
    if (G(col_cond_fc_mult) != 1.0 || G(col_cond_dh_mult) != 1.0)
        k = k * (c->cls[i] == FC ? G(col_cond_fc_mult) : c->cls[i] == DH ? G(col_cond_dh_mult) : 1.0);
    return k;
}

static double stable_factor(const Env *e, double ta, double ts, double vw, double b) {
    if (ta <= ts) return 1.0;
    double u = MAX2(vw, 0.5);
    double ri = G(G) * G(TURB_Z_M) * (ta - ts) / ((ta + 273.15) * u * u);
    return 1.0 / (1.0 + b * ri);
}

static void surface_temperature(const Env *e, const Col *c, double ta, double vw, double sw, double lw,
                                double albedo, double b, double *ts_out, double *q_out) {
    int m = c->n - 1;
    double cond = 2.0 * cond_of(e, c, m) / MAX2(c->dz[m], 1e-3);
    double h0 = G(col_turb_base) + G(col_turb_wind) * vw, h = h0;
    double q_in = (1.0 - albedo) * sw + G(EPS_SNOW) * (lw + G(col_lw_offset_wm2));
    double ts = MIN2(ta, 0.0), es = G(EPS_SNOW) * G(SIGMA), es4 = -4.0 * G(EPS_SNOW) * G(SIGMA);
    for (int k = 0; k < 3; k++) {
        if (b > 0.0) h = h0 * stable_factor(e, ta, ts, vw, b);
        double tk = ts + 273.15;
        double f = q_in - es * pow(tk, 4.0) + h * (ta - ts) + cond * (c->T[m] - ts);
        double df = es4 * pow(tk, 3.0) - h - cond;
        ts = ts - f / df;
    }
    if (ts >= 0.0) {
        if (b > 0.0) h = h0 * stable_factor(e, ta, 0.0, vw, b);
        double s = q_in - es * pow(273.15, 4.0) + h * ta + cond * c->T[m];
        *ts_out = 0.0;
        *q_out = MAX2(s, 0.0) * G(DT);
        return;
    }
    *ts_out = MAX2(ts, -60.0);
    *q_out = 0.0;
}

/* column._heat_system: diag, off (lower = upper) and x (without the surface's share); returns k_top */
static double heat_system(const Env *e, const Col *c, double tg, double *diag, double *off, double *x) {
    int n = c->n;
    double r[CAP], ki[CAP];
    for (int i = 0; i < n; i++) {
        double cap = MAX2(c->ice[i] * G(C_ICE), 50.0) / G(DT);
        r[i] = MAX2(c->dz[i], 1e-4) / (2.0 * cond_of(e, c, i));
        diag[i] = cap;
        x[i] = cap * c->T[i];
    }
    for (int i = 0; i < n - 1; i++) ki[i] = 1.0 / (r[i] + r[i + 1]);
    double kb = 1.0 / r[0], kt = 1.0 / r[n - 1];
    diag[0] += kb;
    x[0] += kb * tg;
    diag[n - 1] += kt;
    for (int i = 0; i < n - 1; i++) diag[i] += ki[i];
    for (int i = 0; i < n - 1; i++) {
        diag[i + 1] += ki[i];
        off[i] = -ki[i];
    }
    return kt;
}

static int solve(const Env *e, int n, const double *diag, const double *off, double *x) {
    double d[CAP], up[CAP], lo[CAP];
    for (int i = 0; i < n; i++)
        if (!isfinite(diag[i]) || !isfinite(x[i])) return -1;
    if (n == 1) {
        x[0] /= diag[0];
        return 0;
    }
    memcpy(d, diag, (size_t)n * sizeof(double));
    memcpy(up, off, (size_t)(n - 1) * sizeof(double));
    memcpy(lo, off, (size_t)(n - 1) * sizeof(double));
    int one = 1, info = 0;
    e->gtsv(&n, &one, lo, d, up, x, &n, &info);
    return info != 0 ? -1 : 0;
}

static int conduct(const Env *e, Col *c, double ts, double tg) {
    double diag[CAP], off[CAP], x[CAP];
    double kt = heat_system(e, c, tg, diag, off, x);
    x[c->n - 1] += kt * ts;
    if (solve(e, c->n, diag, off, x)) return -1;
    memcpy(c->T, x, (size_t)c->n * sizeof(double));
    return 0;
}

static int surface_joint(const Env *e, const Col *c, double ta, double vw, double sw, double lw, double albedo,
                         double tg, double *ts_out, double *q_out) { /* ADR-620 */
    int m = c->n - 1;
    double diag[CAP], off[CAP], x[CAP], u[CAP];
    double kt = heat_system(e, c, tg, diag, off, x);
    for (int i = 0; i < m; i++) u[i] = 0.0;
    u[m] = kt;
    if (solve(e, c->n, diag, off, x) || solve(e, c->n, diag, off, u)) return -1;
    double a = x[m], b = u[m];
    double h = G(col_turb_base) + G(col_turb_wind) * vw;
    double q_in = (1.0 - albedo) * sw + G(EPS_SNOW) * (lw + G(col_lw_offset_wm2));
    double ts = MIN2(ta, 0.0), es = G(EPS_SNOW) * G(SIGMA), es4 = -4.0 * G(EPS_SNOW) * G(SIGMA);
    for (int k = 0; k < 4; k++) {
        double tk = ts + 273.15;
        double f = q_in - es * pow(tk, 4.0) + h * (ta - ts) + kt * (a + (b - 1.0) * ts);
        double df = es4 * pow(tk, 3.0) - h + kt * (b - 1.0);
        ts = ts - f / df;
    }
    if (ts >= 0.0) {
        double s = q_in - es * pow(273.15, 4.0) + h * ta + kt * a;
        *ts_out = 0.0;
        *q_out = MAX2(s, 0.0) * G(DT);
        return 0;
    }
    *ts_out = MAX2(ts, -60.0);
    *q_out = 0.0;
    return 0;
}

static void phase(const Env *e, Col *c) {
    double LF = G(LF);
    for (int i = 0; i < c->n; i++) {
        double capk = MAX2(c->ice[i] * G(C_ICE), 1.0);
        if (c->T[i] < 0.0 && c->water[i] > 0.0) {
            double en = -c->T[i] * capk / LF, f = MIN2(c->water[i], en);
            c->water[i] -= f;
            c->ice[i] += f;
            c->frz[i] += f;
            c->T[i] += f * LF / capk;
        }
        if (c->T[i] > 0.0) {
            double m = c->T[i] * capk / LF;
            m = MIN2(c->ice[i], m);
            c->ice[i] -= m;
            c->water[i] += m;
            c->T[i] = 0.0;
        }
        c->T[i] = MIN2(c->T[i], 0.0);
        if (c->water[i] > 1e-6) c->T[i] = 0.0;
    }
}

static void percolate(const Env *e, Col *c, double w) {
    double hold = G(col_water_hold_frac), LF = G(LF);
    for (int i = c->n - 1; i >= 0; i--) {
        w += c->water[i];
        c->water[i] = 0.0;
        if (w <= 0) continue;
        if (c->T[i] < 0.0) {
            double capk = MAX2(c->ice[i] * G(C_ICE), 1.0), lim = -c->T[i] * capk / LF, f = MIN2(w, lim);
            w -= f;
            c->ice[i] += f;
            c->frz[i] += f;
            c->T[i] += f * LF / capk;
        }
        double cap = hold * c->ice[i], k = MIN2(w, cap);
        c->water[i] = k;
        w -= k;
        if (c->water[i] > 1e-6) c->T[i] = 0.0;
    }
}

static double melt_top(Col *c, double melt) {
    double made = 0.0;
    for (int i = c->n - 1; melt > 1e-9 && i >= 0; i--) {
        double take = MIN2(melt, c->ice[i]), frac = take / MAX2(c->ice[i], 1e-9);
        c->dz[i] *= 1.0 - frac;
        c->ice[i] -= take;
        made += take;
        melt -= take;
    }
    return made;
}

/* ------------------------------------------------------------------------------------------------ settlement */

static double bond_ref(const Env *e, int k) {
    return k == PP || k == DF ? G(col_bond_ref_new) : k == RG ? G(col_bond_ref_rg) : k == FC ? G(col_bond_ref_fc)
           : k == DH ? G(col_bond_ref_dh) : 0.0;
}

/* Ideas 25 and 26, state only. bond: hours of dry bonding at -10 C and 0.5 mm grains (8x slower per 20 K colder, speed
 * ~ size^-3: facets 1 mm 1/8, depth hoar 2 mm 1/64); wet snow starts again. frho, fage: density when the element
 * turned to facets, and hours since. */
static void bonding(const Env *e, Col *c) {
    (void)e;
    for (int i = 0; i < c->n; i++) {
        int k = c->cls[i], f = k == FC || k == DH;
        if (c->water[i] > 1e-6) c->bond[i] = 0.0;
        else c->bond[i] += exp(0.10397 * (c->T[i] + 10.0)) * (k == FC ? 0.125 : k == DH ? 0.015625 : 1.0);
        if (!f) c->frho[i] = c->fage[i] = 0.0;
        else if (c->frho[i] <= 0.0) c->frho[i] = rho_of(c, i), c->fage[i] = 0.0;
        else c->fage[i] += 1.0;
    }
}

static void settle(const Env *e, Col *c) {
    int n = c->n, any = 0;
    double rho[CAP], mass[CAP], above[CAP], cold[CAP], x1[CAP], x3[CAP], x4[CAP], xf[CAP], e1[CAP], e3[CAP], e4[CAP],
        ef[CAP], xr[CAP], er[CAP], s = 0.0;
    char facet[CAP];
    double c0 = G(col_viscosity_mult) * 7.62237e6, fmult = G(col_facet_visc_mult), fcold = G(col_facet_visc_cold);
    double pv = G(col_pit_visc_mult), pd = G(col_pit_destructive_mult), dt = G(DT);
    int pit_only = G(facet_visc_pit) != 0.0;
    double dv = G(col_deep_visc_mult), deep_w = 0.0, deep_f = 1.0; /* ADR-461 */
    if (dv != 1.0) {
        deep_w = (depth_of(c) - G(col_deep_visc_from_m)) / 0.5;
        deep_w = MIN2(MAX2(deep_w, 0.0), 1.0);
        if (deep_w > 0.0) deep_f = pow(dv, deep_w);
    }
    for (int i = n - 1; i >= 0; i--) {
        mass[i] = c->ice[i] + c->water[i];
        s = i == n - 1 ? mass[i] : s + mass[i];
        above[i] = s - mass[i];
    }
    for (int i = 0; i < n; i++) {
        rho[i] = rho_of(c, i);
        cold[i] = -MIN2(c->T[i], 0.0);
        x1[i] = 0.1 * cold[i] + 0.023 * clip(rho[i], 50.0, 700.0);
        x3[i] = -0.046 * (rho[i] - 150.0);
        x4[i] = -0.04 * cold[i];
        xf[i] = fcold * cold[i];
        facet[i] = (c->cls[i] == FC || c->cls[i] == DH) && !(pit_only && c->nw[i] != 0.0);
        any |= facet[i];
    }
    vexp(e, x1, e1, n);
    vexp(e, x3, e3, n);
    vexp(e, x4, e4, n);
    if (any) vexp(e, xf, ef, n);
    for (int i = 0; i < n; i++) {
        int young = c->cls[i] == PP || c->cls[i] == DF, pit = c->nw[i] == 0.0;
        double theta = c->water[i] / (1000.0 * MAX2(c->dz[i], 1e-6)), r = clip(rho[i], 50.0, 700.0);
        double sigma = G(G) * (above[i] + 0.5 * mass[i]);
        double eta = c0 * (young ? 1.0 : G(OLD_SNOW_F2)) / (1.0 + 60.0 * theta) * (r / 250.0) * e1[i];
        if (facet[i]) eta = eta * (fmult * ef[i]);
        if (pv != 1.0 && pit) eta = eta * pv;
        if (deep_w > 0.0 && !young && (pit || G(deep_visc_pit) == 0.0)) eta = eta * deep_f;
        if (G(col_bond_settle) != 0.0) { /* idea 25: snow with stronger bonds than usual for its grain settles slower */
            double ref = bond_ref(e, c->cls[i]);
            if (ref > 0.0) eta = eta * clip(pow(MAX2(c->bond[i], 1.0) / ref, G(col_bond_exp)), 0.5, 2.0);
        }
        double cr = sigma / eta, dm = 0.0;
        if (young) {
            dm = 2.778e-6 * (rho[i] > 150.0 ? e3[i] : 1.0) * (c->water[i] > 1e-6 ? 2.0 : 1.0) * e4[i]
                 * G(col_destructive_mult);
            if (pd != 1.0 && pit) dm = dm * pd;
        }
        xr[i] = -clip((cr + dm) * dt, 0.0, 0.5);
    }
    vexp(e, xr, er, n);
    for (int i = 0; i < n; i++) {
        double nd = c->dz[i] * er[i], fl = mass[i] / G(col_max_density_kg_m3);
        fl = MIN2(c->dz[i], fl);
        c->dz[i] = MAX2(nd, fl);
    }
}

/* ------------------------------------------------------------------------------------------------ grains */

/* the pack's mass-weighted mean temperature, as np.average gives it */
static double pack_mean_t(const Col *c) {
    double w[CAP], tw[CAP];
    for (int i = 0; i < c->n; i++) {
        w[i] = MAX2(c->ice[i], 1e-9);
        tw[i] = c->T[i] * w[i];
    }
    return pairwise(tw, c->n) / pairwise(w, c->n);
}

static void grain_changes(const Env *e, Col *c, const char *dry, const double *tf, const char *release) {
    int n = c->n, base = G(dh_base_on) != 0.0, old_facets = G(old_facets_on) != 0.0, persist = G(persist_on) != 0.0;
    double df_frac = G(col_df_facet_frac), df_old_h = 24.0 * G(col_df_max_days), df_old_fac = G(col_df_old_fac);
    double df_done = G(col_df_hours) / G(col_round_hours), top = 0.0, cum = 0.0;
    if (base) {
        double t = G(col_dh_base_frac) * depth_of(c);
        top = MIN2(G(col_dh_base_m), t);
    }
    double size_fac = G(col_dh_size_fac), mf_mult = G(col_mf_facet_mult); /* ADR-235, ADR-236 */
    if (mf_mult != 1.0 && G(col_mf_resist_tmin_c) > -99.0 && n && pack_mean_t(c) < G(col_mf_resist_tmin_c)) mf_mult = 1.0;
    for (int i = 0; i < n; i++) {
        int k = c->cls[i];
        cum = i ? cum + c->dz[i] : c->dz[i];
        int dh_ok = !base || cum - c->dz[i] <= top + 1e-9;
        if (k == SH) continue;
        if (!dry[i]) {
            if (c->wet_h[i] >= G(WET_MF_H) && k != MF) set_cls(c, i, MF);
            continue;
        }
        if (c->frz[i] >= G(col_crust_water_frac) * c->ice[i] && c->T[i] < -0.1) {
            if (k != CR) set_cls(c, i, CR);
            c->frz[i] = 0.0;
            continue;
        }
        if (c->T[i] < -0.1) c->frz[i] = 0.0;
        if (k == CR) continue;
        if (k == FC && !(release && release[i]) && ((old_facets && c->nw[i] == 0.0) || persist)) c->rnd[i] = MIN2(c->rnd[i], 0.99);
        int young = k == PP || k == DF;
        if ((young || k == RG || k == MF) && c->fac[i] >= (young ? df_frac : k == MF ? mf_mult : 1.0)) {
            set_cls(c, i, FC);
            c->rnd[i] = 0.0;
        } else if (k == FC && dh_ok && (c->dhp[i] >= 1.0 || (size_fac > 0.0 && c->fac[i] >= size_fac))) {
            set_cls(c, i, DH);
        } else if (k == FC && c->rnd[i] >= 1.0) {
            set_cls(c, i, RG);
            c->fac[i] = 0.0;
        } else if (k == PP && c->age[i] * tf[i] >= G(col_pp_hours)) {
            set_cls(c, i, DF);
        } else if (k == DF && c->rnd[i] >= df_done) {
            set_cls(c, i, RG);
        } else if (k == DF && df_old_h > 0.0 && c->age[i] >= df_old_h) {
            if (c->fac[i] >= df_old_fac) {
                set_cls(c, i, FC);
                c->rnd[i] = 0.0;
            } else {
                set_cls(c, i, RG);
                c->rnd[i] = MAX2(c->rnd[i], df_done);
            }
        }
    }
}

/* mid heights and the gradient of the hour; updates the day's average gradient */
static void gradients(const Env *e, Col *c, double ts, double tg, double *z, double *g_now) {
    int n = c->n;
    double cum = 0.0, hs = depth_of(c);
    for (int i = 0; i < n; i++) {
        cum = i ? cum + c->dz[i] : c->dz[i];
        z[i] = cum - c->dz[i] / 2;
    }
    for (int i = 0; i < n; i++) {
        double tb = i ? c->T[i - 1] : tg, tt = i < n - 1 ? c->T[i + 1] : ts;
        double zb = i ? z[i - 1] : 0.0, zt = i < n - 1 ? z[i + 1] : hs, d = zt - zb;
        g_now[i] = (tb - tt) / MAX2(d, 1e-3);
        c->gbar[i] = c->gbar[i] + (g_now[i] - c->gbar[i]) / G(GRAD_AVG_H);
    }
}

static void metamorphism(const Env *e, Col *c, double ts, double tg) {
    int n = c->n;
    double z[CAP], gn[CAP], x[CAP], tf[CAP], g0 = G(col_facet_gradient_k_m), gdh = G(col_dh_gradient_k_m);
    char dry[CAP];
    gradients(e, c, ts, tg, z, gn);
    for (int i = 0; i < n; i++) x[i] = G(col_temp_coeff) * MIN2(c->T[i], 0.0);
    vexp(e, x, tf, n);
    for (int i = 0; i < n; i++) {
        double grad = fabs(c->gbar[i]);
        dry[i] = c->water[i] <= 1e-6;
        c->age[i] += 1.0;
        if (dry[i] && grad >= g0) {
            double r = c->rnd[i] - 1.0 / G(col_facet_hours);
            c->fac[i] = c->fac[i] + (grad - g0) / g0 * tf[i] / G(col_facet_hours);
            c->rnd[i] = MAX2(r, 0.0);
        } else if (dry[i]) {
            c->rnd[i] = c->rnd[i] + tf[i] / G(col_round_hours);
        }
        if (dry[i] && grad >= gdh && c->fac[i] >= 1.0) c->dhp[i] = c->dhp[i] + tf[i] / G(col_dh_hours);
        c->wet_h[i] = dry[i] ? 0.0 : c->wet_h[i] + 1.0;
    }
    grain_changes(e, c, dry, tf, NULL);
}

/* ------------------------------------------------------------------------------------------------ process agent */

static double day_sum(const Env *e, const double *a, int n) { /* Python's sum(): compensated from Python 3.12 */
    double s = a[0], comp = 0.0;
    for (int i = 1; i < n; i++) {
        double x = a[i], t = s + x;
        if (G(sum_compensated) != 0.0) comp += fabs(s) >= fabs(x) ? (s - t) + x : (x - t) + s;
        s = t;
    }
    return (comp != 0.0 && isfinite(comp)) ? s + comp : s;
}

static void spell_update(const Env *e, Spell *s, double ta, double rain, double sw) {
    if (ta > 0.0) {
        if (!s->active) {
            s->active = 1;
            s->rain = s->warm_h = 0.0;
            s->tmax = -99.0;
            s->fresh = 1;
        }
        s->cold_h = 0.0;
        s->warm_h += 1.0;
    } else if (s->active) {
        s->cold_h += 1.0;
        if (s->cold_h >= G(SPELL_END_H)) s->active = 0;
    }
    if (s->active) {
        s->rain += rain;
        s->tmax = MAX2(s->tmax, ta);
    }
    s->day_sw[s->n_day++] = sw;
    if (s->n_day == 24) {
        int strong = day_sum(e, s->day_sw, 24) / 24.0 >= G(proc_cg_sun_wm2);
        s->sun_days = strong ? s->sun_days + 1 : 0;
        if (strong && s->sun_days >= G(proc_cg_sun_days)) s->fresh = 1;
        s->n_day = 0;
    }
}

static int spell_opens(const Env *e, const Spell *s) {
    if (s->sun_days >= G(proc_cg_sun_days)) return 1;
    if (s->warm_h <= 0.0) return 0;
    return s->rain >= G(proc_cg_rain_mm) || s->warm_h >= G(proc_cg_warm_h);
}

static void gate(const Env *e, Col *c, const char *dry, Spell *s) {
    int any = 0, top = -1, opens = spell_opens(e, s);
    for (int i = 0; i < c->n; i++) {
        if (!(dry[i] && c->T[i] < -0.1 && c->cls[i] != CR && c->cls[i] != SH)) continue;
        if (c->frz[i] > 0.0) top = i;
        if (c->frz[i] >= G(col_crust_water_frac) * c->ice[i]) {
            any = 1;
            if (!opens) c->frz[i] = 0.0;
        }
    }
    if (!opens || any || !s->fresh || top < 0) return;
    double need = G(col_crust_water_frac) * c->ice[top];
    c->frz[top] = MAX2(c->frz[top], need);
    s->fresh = 0;
}

static void process_metamorphism(const Env *e, Col *c, double ts, double tg, Spell *sp, double ta, double rain,
                                 double sw, int station) {
    int n = c->n;
    double z[CAP], gn[CAP], x[CAP], tfr[CAP], rho[CAP], grad[CAP], rate[CAP], w[CAP], tw[CAP];
    double g0 = G(col_facet_gradient_k_m), gdh = G(col_dh_gradient_k_m), dmax = G(proc_facet_density_max);
    double droom = MAX2(dmax - 150.0, 1.0), hs = depth_of(c), slow_f = G(col_slow_facet_frac);
    int kin = G(on_kinetics) != 0.0, slow_where = (int)G(slow_where), boosts;
    char dry[CAP], crust[CAP], release[CAP];
    int warm = 0, scoped = G(slow_dh_on) != 0.0, slow_d = scoped && G(col_slow_dh_frac) < 1.0;
    double dh_h = scoped && G(col_slow_dh_hours) > 0.0 ? G(col_slow_dh_hours) : G(col_dh_hours);
    gradients(e, c, ts, tg, z, gn);
    for (int i = 0; i < n; i++) {
        grad[i] = fabs(c->gbar[i]);
        dry[i] = c->water[i] <= 1e-6;
        rho[i] = rho_of(c, i);
        crust[i] = c->cls[i] == CR;
        rate[i] = 1.0;
    }
    boosts = G(proc_boost_pack_tmax_c) > 0.5;
    if (!boosts) {
        for (int i = 0; i < n; i++) {
            w[i] = MAX2(c->ice[i], 1e-9);
            tw[i] = c->T[i] * w[i];
        }
        boosts = pairwise(tw, n) / pairwise(w, n) < G(proc_boost_pack_tmax_c);
    }
    if (G(on_crust) != 0.0 && n > 1 && boosts) {
        for (int i = 0; i < n - 1; i++)
            if (crust[i + 1] && !crust[i]) grad[i] = grad[i] * G(proc_crust_boost_below);
        for (int i = 1; i < n; i++)
            if (crust[i - 1] && !crust[i]) grad[i] = grad[i] * G(proc_crust_boost_above);
    }
    if (G(on_wet) != 0.0 && n > 1 && boosts)
        for (int i = 1; i < n; i++)
            if (dry[i] && (c->water[i - 1] > 1e-6 || c->frz[i - 1] > 0.0)) {
                double a = fabs(gn[i]);
                grad[i] = MAX2(grad[i], a);
                rate[i] = rate[i] * G(proc_wet_facet_mult);
            }
    if (G(proc_st_warm_c) <= 0.5 && (station || G(st_warm_all) != 0.0)) { /* ADR-605 */
        for (int i = 0; i < n; i++) {
            w[i] = MAX2(c->ice[i], 1e-9);
            tw[i] = c->T[i] * w[i];
        }
        warm = pairwise(tw, n) / pairwise(w, n) >= G(proc_st_warm_c);
        if (warm)
            for (int i = 0; i < n; i++)
                if (z[i] > 0.5 * hs) rate[i] = rate[i] * G(proc_st_facet_mult);
    }
    for (int i = 0; i < n; i++) x[i] = G(col_temp_coeff) * MIN2(c->T[i], 0.0);
    vexp(e, x, tfr, n);
    for (int i = 0; i < n; i++) {
        int k = c->cls[i], young = k == PP || k == DF, strong = dry[i] && grad[i] >= g0;
        double tf = tfr[i], room = 1.0, weak = 1.0;
        if (kin) {
            double q = (MIN2(c->T[i], 0.0) - G(proc_facet_peak_c)) / G(proc_facet_peak_width_k);
            tf = 1.0 / (1.0 + q * q);
        }
        if (kin || (G(melt_brake) != 0.0 && k == MF)) room = clip((dmax - rho[i]) / droom, 0.0, 1.0);
        c->age[i] += 1.0;
        if (strong) {
            double ex = (grad[i] - g0) / g0;
            if (G(on_duration) != 0.0) ex = MIN2(ex, G(proc_facet_excess_cap));
            c->fac[i] = c->fac[i] + ex * tf * room * rate[i] / G(col_facet_hours);
        } else if (slow_f < 1.0 && dry[i] && grad[i] >= slow_f * g0) {
            int lower = z[i] <= 0.5 * hs;
            if (slow_where == 0 || (slow_where == 1 && k == RG) || (slow_where == 2 && lower)
                || (slow_where == 3 && (lower || young)))
                c->fac[i] = c->fac[i] + tf * room * rate[i] / (G(col_facet_hours) * G(col_slow_facet_mult));
        }
        if (G(on_surface) != 0.0 && dry[i] && (young || k == RG) && hs - z[i] <= G(proc_nsf_depth_m)
            && rho[i] <= G(proc_nsf_max_density) && fabs(gn[i]) >= G(proc_nsf_gradient_k_m))
            c->fac[i] = c->fac[i] + fabs(gn[i]) / G(proc_nsf_gradient_k_m) / G(proc_nsf_hours);
        if (G(on_round) != 0.0) weak = 2.0 * clip(1.0 - grad[i] / g0, 0.0, 1.0);
        release[i] = warm && G(proc_st_round_mult) > 0.0 && z[i] > 0.5 * hs && dry[i] && !strong && k == FC;
        if (release[i]) weak = weak * G(proc_st_round_mult);
        if (strong) {
            double r = c->rnd[i] - 1.0 / G(col_facet_hours);
            c->rnd[i] = MAX2(r, 0.0);
        } else if (dry[i]) {
            c->rnd[i] = c->rnd[i] + tfr[i] * weak / G(col_round_hours);
        }
        if (dry[i] && c->fac[i] >= 1.0) { /* ADR-212: slower under a moderate gradient */
            if (grad[i] >= gdh) c->dhp[i] = c->dhp[i] + tf * room / dh_h;
            else if (slow_d && grad[i] >= G(col_slow_dh_frac) * gdh)
                c->dhp[i] = c->dhp[i] + tf * room / (dh_h * G(col_slow_dh_mult));
        }
        c->wet_h[i] = dry[i] ? 0.0 : c->wet_h[i] + 1.0;
    }
    if (G(on_crustgate) != 0.0) {
        spell_update(e, sp, ta, rain, sw);
        gate(e, c, dry, sp);
    }
    if (G(melt_refreeze) != 0.0)
        for (int i = 0; i < n; i++)
            if (dry[i] && c->T[i] < 0.0 && rho[i] >= G(HARD_MELT_RHO) && c->cls[i] == MF) {
                double h = c->hard0[i];
                set_cls(c, i, CR);
                c->hard0[i] = h;
                c->frz[i] = 0.0;
            }
    grain_changes(e, c, dry, tfr, release);
    double mult = G(proc_crust_facet_mult);
    if (mult > 0.0)
        for (int i = 0; i < n; i++) {
            if (c->cls[i] != CR) continue;
            if (!crust[i]) {
                c->fac[i] = 0.0;
            } else if (c->water[i] <= 1e-6
                       && ((c->fac[i] >= mult && c->T[i] < -0.1 && (G(crust_facet_lower) == 0.0 || z[i] <= 0.5 * hs))
                           || (G(proc_crust_base_mult) > 0.0 && c->fac[i] >= G(proc_crust_base_mult) && c->T[i] < 0.0
                               && z[i] <= G(proc_crust_base_frac) * hs))) {
                set_cls(c, i, FC);
                c->fac[i] = 1.0;
                c->rnd[i] = 0.0;
            }
        }
}

static void wind_pack(const Env *e, Col *c, double vw, double q_melt) {
    if (vw < G(proc_drift_wind_ms) || q_melt > 0 || !c->n) return;
    double target = G(proc_slab_density_kg_m3), s = 0.1 * (vw - G(proc_drift_wind_ms) + 1.0), depth = 0.0;
    double share = s < 1.0 ? s : 1.0;
    for (int i = c->n - 1; i >= 0; i--) {
        if (depth >= G(PACK_DEPTH_M) || (c->cls[i] != PP && c->cls[i] != DF) || c->water[i] > 1e-6) break;
        depth += c->dz[i];
        double mass = c->ice[i], rho = mass / MAX2(c->dz[i], 1e-6);
        if (rho < target) {
            rho += share * (target - rho);
            c->dz[i] = mass / rho;
        }
        if (c->cls[i] == PP) {
            set_cls(c, i, DF);
        } else if (rho >= 0.85 * target) {
            double d = G(col_df_hours) / G(col_round_hours);
            set_cls(c, i, RG);
            c->rnd[i] = MAX2(c->rnd[i], d);
        }
    }
}

static double hoar_growth(const Env *e, double ts, double vw, double dew, double rate) {
    if (G(on_hoar) == 0.0) return ts < dew && vw <= G(col_sh_max_wind_ms) ? rate : 0.0;
    if (ts >= dew) return 0.0;
    double best = G(proc_sh_best_wind_ms), vmax = G(col_sh_max_wind_ms), calm = G(proc_sh_calm_frac), wind;
    if (vw <= best) wind = calm + (1.0 - calm) * vw / best;
    else if (vw < vmax) wind = (vmax - vw) / (vmax - best);
    else return 0.0;
    double x[2] = {22.46 * dew / (272.62 + dew), 22.46 * ts / (272.62 + ts)}, y[2];
    vexp(e, x, y, 2);
    double excess = 6.112 * y[0] - 6.112 * y[1];
    return rate * wind * clip(excess / G(proc_sh_vapour_ref_hpa), 0.0, 3.0);
}

static double dew_point(double ta, double rh) {
    double ev = MAX2(rh, 0.05) * 6.112 * exp(17.62 * ta / (243.12 + ta)), x = log(ev / 6.112);
    return 272.62 * x / (22.46 - x);
}

/* ------------------------------------------------------------------------------------------------ the hours */

static double ground_temp(const Env *e, const Col *c, int process, double tg, double ta, double *bar, int *have) {
    if (!process) return tg;
    *bar = *have ? *bar + (ta - *bar) / G(GROUND_AVG_H) : ta;
    *have = 1;
    if (G(on_ground) == 0.0) return tg;
    return tg + G(proc_ground_cool_frac) * MIN2(*bar, 0.0) * exp(-depth_of(c) / G(GROUND_E_FOLD_M));
}

int fastcol_cap(void) { return CAP; }

/* Steps the column over ``nh`` hours. wx: ta, vw, rh, sw, lw, p (after the plot factors and the catch), snow share,
 * new-snow density, scaled sensor depth (NaN: none), station weather (1/0), ground temperature shift, nh values each. state: 14 rows of CAP doubles; cls, code,
 * code2 (-1: none): CAP ints. notes: sensor_snow, precip_snow, rain, melt, any melt hour. Returns the element count, or -1 when the case is
 * outside what this file handles (the caller then runs the Python version).
 * hs: NULL, or nh doubles for the snow depth after each hour. at: ``nat`` hours in increasing order at which a copy
 * of the column is wanted (the regional map); copy k goes to snap (NR x CAP doubles), snap_int (cls, code, code2:
 * 3 x CAP ints) and snap_n (its element count). Neither changes the run. */
int fastcol_run(const double *p, void *exp_loop, void *exp_data, void *gtsv, int nh, const double *wx, double hs_off,
                double *state, int *cls, int *code, int *code2, int n0, double *notes, double *hs, const int *at,
                int nat, double *snap, int *snap_int, int *snap_n) {
    Env env = {p, (uloop)exp_loop, exp_data, (gtsv_t)gtsv}, *e = &env;
    static _Thread_local Col col;
    Col *c = &col;
    Spell sp;
    memset(&sp, 0, sizeof sp);
    sp.tmax = -99.0;
    const double *Ta = wx, *Vw = wx + nh, *Rh = wx + 2 * nh, *Sw = wx + 3 * nh, *Lw = wx + 4 * nh, *Pr = wx + 5 * nh,
                 *Sf = wx + 6 * nh, *Rn = wx + 7 * nh, *Hs = wx + 8 * nh, *St = wx + 9 * nh, *Gs = wx + 10 * nh;
    if (n0 > CAP) return -1;
    c->n = n0;
    double *rows[NR] = {c->dz, c->ice, c->water, c->T, c->hard0, c->rho0, c->age, c->fac, c->dhp, c->rnd, c->wet_h,
                        c->frz, c->nw, c->gbar, c->bond, c->frho, c->fage};
    for (int k = 0; k < NR; k++) memcpy(rows[k], state + (size_t)k * CAP, (size_t)n0 * sizeof(double));
    memcpy(c->cls, cls, (size_t)n0 * sizeof(int));
    memcpy(c->code, code, (size_t)n0 * sizeof(int));
    memcpy(c->code2, code2, (size_t)n0 * sizeof(int));
    int process = G(process) != 0.0;
    double tg = G(col_ground_temp_c), ts = 0.0, since = 240.0, alb_h = 240.0, fresh = 0.0, ta_bar = 0.0;
    int have_bar = 0, joint = G(surface_joint) != 0.0, k_at = 0;
    for (int i = 0; i < nh; i++) {
        double ta = Ta[i], vw = Vw[i], pr = Pr[i], sf = Sf[i], rain = pr * (1.0 - sf), rn = Rn[i], add = 0.0;
        if (isfinite(Hs[i])) {
            double gap = (Hs[i] - hs_off) - depth_of(c);
            if (gap > G(col_sensor_add_m) && sf > 0.0) {
                add = gap;
                notes[0] += gap;
            }
        } else {
            add = pr * sf / rn;
            notes[1] += pr * sf;
        }
        if (add > 0.0) { /* 1 snowfall */
            int m = c->n - 1;
            if (c->n > 1 && c->cls[m] == SH && c->dz[m] < G(SH_MIN_BURIED_M)) {
                merge(c, m - 1);
                m = c->n - 1;
                if (c->cls[m] == SH) set_cls(c, m, DF);
            }
            if (c->n && c->cls[m] == PP && c->nw[m] != 0.0 && since <= G(storm_gap_h)
                && c->dz[m] + add <= G(MAX_DZ_TOP)) {
                c->dz[m] += add;
                c->ice[m] += add * rn;
            } else {
                double left = add;
                while (left > 1e-6) {
                    double d = MIN2(left, G(MAX_DZ_TOP));
                    if (append(c, d, d * rn, MIN2(ta, 0.0), PP)) return -1;
                    left -= d;
                }
            }
            fresh = (since <= G(storm_gap_h) ? fresh : 0.0) + pr * sf;
            since = 0.0;
            if (fresh >= G(col_albedo_refresh_mm)) alb_h = fresh = 0.0;
            else alb_h += 1.0;
        } else {
            since += 1.0;
            alb_h += 1.0;
        }
        if (!c->n) goto hour_done;
        /* 2 surface energy balance and melt */
        int station = St[i] != 0.0;
        double old = G(col_albedo_old);
        if (station && G(proc_st_albedo_old) > 0.0) {
            old = MAX2(G(proc_st_albedo_old), old);
            old = MIN2(old, G(col_albedo_fresh));
        }
        double albedo = old + (G(col_albedo_fresh) - old) * exp(-alb_h / 24.0 / G(col_albedo_decay_days));
        double q_melt, melt = 0.0;
        double tg_h = tg;
        if (joint) {
            tg_h = ground_temp(e, c, process, process ? tg + Gs[i] : tg, ta, &ta_bar, &have_bar);
            if (surface_joint(e, c, ta, vw, Sw[i], Lw[i], albedo, tg_h, &ts, &q_melt)) return -1;
        } else {
            surface_temperature(e, c, ta, vw, Sw[i], Lw[i], albedo, station ? G(proc_st_turb_b) : 0.0, &ts, &q_melt);
        }
        if (q_melt > 0) {
            melt = melt_top(c, q_melt / G(LF));
            notes[4] = 1.0;
        }
        notes[3] += melt;
        notes[2] += rain;
        tidy(e, c);
        if (!c->n) goto hour_done;
        /* 3 conduction and phase change */
        if (!joint) tg_h = ground_temp(e, c, process, process ? tg + Gs[i] : tg, ta, &ta_bar, &have_bar);
        if (conduct(e, c, ts, tg_h)) return -1;
        phase(e, c);
        /* 4 water */
        int wet = melt + rain > 0;
        for (int k = 0; k < c->n && !wet; k++) wet = c->water[k] > 0;
        if (wet) percolate(e, c, melt + rain);
        /* 5 settlement, 6 metamorphism */
        settle(e, c);
        if (process) process_metamorphism(e, c, ts, tg_h, &sp, ta, rain, Sw[i], station);
        else metamorphism(e, c, ts, tg_h);
        bonding(e, c);
        if (process && G(on_wind) != 0.0) wind_pack(e, c, vw, q_melt);
        /* 7 surface hoar */
        int m = c->n - 1, top_sh = c->cls[m] == SH;
        if (top_sh && (vw > G(col_sh_destroy_wind_ms) || rain > 0.05 || q_melt > 0)) {
            if (c->n > 1) {
                merge(c, m - 1);
                if (c->cls[c->n - 1] == SH) c->cls[c->n - 1] = DF; /* the reported code stays, as in Python */
            } else {
                c->n = 0;
            }
        } else if (pr <= 0.01 && q_melt == 0.0) {
            double td = dew_point(ta, Rh[i]), d = G(col_sh_growth_m_h), grow = hoar_growth(e, ts, vw, td, d);
            if (grow > 0.0) {
                if (top_sh) {
                    c->dz[m] += grow;
                    c->ice[m] += grow * 100.0;
                } else if (append(c, grow, grow * 100.0, ts, SH)) {
                    return -1;
                }
            } else if (top_sh && ts > td) {
                double ic = c->ice[m] - d * 100.0;
                c->dz[m] -= d;
                c->ice[m] = MAX2(ic, 0.0);
            }
        }
        tidy(e, c);
    hour_done:
        if (hs) hs[i] = depth_of(c);
        if (k_at < nat && at[k_at] == i) {
            double *to = snap + (size_t)k_at * NR * CAP;
            int *ti = snap_int + (size_t)k_at * 3 * CAP;
            for (int k = 0; k < NR; k++) memcpy(to + (size_t)k * CAP, rows[k], (size_t)c->n * sizeof(double));
            memcpy(ti, c->cls, (size_t)c->n * sizeof(int));
            memcpy(ti + CAP, c->code, (size_t)c->n * sizeof(int));
            memcpy(ti + 2 * CAP, c->code2, (size_t)c->n * sizeof(int));
            snap_n[k_at++] = c->n;
        }
    }
    for (int k = 0; k < NR; k++) memcpy(state + (size_t)k * CAP, rows[k], (size_t)c->n * sizeof(double));
    memcpy(cls, c->cls, (size_t)c->n * sizeof(int));
    memcpy(code, c->code, (size_t)c->n * sizeof(int));
    memcpy(code2, c->code2, (size_t)c->n * sizeof(int));
    return c->n;
}

/* Solid share of each hour's precipitation (process.jennings_snow_share); an hour without humidity keeps ``out``. */
void fastcol_snow_share(int n, const double *ta, const double *rh, const double *abc, double shift, int smooth,
                        double *out) {
    for (int i = 0; i < n; i++) {
        if (!isfinite(rh[i])) continue;
        double h = MAX2(rh[i], 0.0);
        double x = abc[0] + abc[1] * (ta[i] - shift) + abc[2] * 100.0 * MIN2(h, 1.0);
        double s = 1.0 / (1.0 + exp(clip(x, -50.0, 50.0)));
        out[i] = smooth ? s : (s >= 0.5 ? 1.0 : 0.0);
    }
}

/* The borrowed pieces on their own, for fastcol.py's self-test. off: lower then upper diagonal, n - 1 each. */
int fastcol_kernels(void *exp_loop, void *exp_data, void *gtsv, int n, const double *x, double *y, double *sum,
                    double *off, double *diag, double *rhs) {
    Env env = {NULL, (uloop)exp_loop, exp_data, (gtsv_t)gtsv};
    int one = 1, info = 0;
    vexp(&env, x, y, n);
    *sum = pairwise(x, n);
    env.gtsv(&n, &one, off, diag, off + n - 1, rhs, &n, &info);
    return info;
}
