/* The OpenHFTA terrain core (https://github.com/RioDXGroup/openhfta, 0BSD) for one horizontal dipole, ported from
   Fortran to C in double precision so that it also runs in a browser (see build.sh). It follows YTWCore1, REFL, DIFFDIFF,
   YUTD, WD, FFCT, FRESNEL, ANGIN and ANGHORIZ step by step, quirks included; stacks, yagis and debug output are left out.
   A tangent or cosine is only worked out again when a ray changes direction, which gives the same numbers sooner.
   Answers differ a little from the original, which leans on 80-bit registers and 32-bit storage: see check.py. */
#define PI 3.141593
#define TWO_PI (PI * 2.0)
#define DEG (PI / 180.0)
#define HALF_PI (PI / 2.0)
#define UTD_MIN 0.1
#define SCALE 1.281            /* dipole gain factor; one element */
#define NORM (60.0 / 90.0)     /* dipole beamwidth */
#define MOST 152
#define EXPORT __attribute__((visibility("default")))

typedef struct { double r, i; } cx;

static inline double absd(double x) { return __builtin_fabs(x); }
static inline double root(double x) { return __builtin_sqrt(x); }

/* sin, cos and atan after fdlibm (Sun Microsystems, freely distributable); arguments stay below about 1e6 */
static inline void sincosd(double x, double *s, double *c) {
  double q = __builtin_floor(x * 6.36619772367581382433e-01 + .5);
  double r = x - q * 1.57079632673412561417e+00, t = q * 6.07710050650619224932e-11;
  r -= t;
  double z = r * r;
  double a = r + r * z * (-1.66666666666666324348e-01 + z * (8.33333333332248946124e-03 + z * (-1.98412698298579493134e-04 +
             z * (2.75573137070700676789e-06 + z * (-2.50507602534068634195e-08 + z * 1.58969099521155010221e-10)))));
  double b = 1 - z * .5 + z * z * (4.16666666666666019037e-02 + z * (-1.38888888888741095749e-03 + z * (2.48015872894767294178e-05 +
             z * (-2.75573143513906633035e-07 + z * (2.08757232129817482790e-09 + z * -1.13596475577881948265e-11)))));
  int n = (int)q & 3;
  *s = n == 0 ? a : n == 1 ? b : n == 2 ? -a : -b;
  *c = n == 0 ? b : n == 1 ? -a : n == 2 ? -b : a;
}
static double sind_(double x) { double s, c; sincosd(x, &s, &c); return s; }
static double cosd_(double x) { double s, c; sincosd(x, &s, &c); return c; }
static double tand_(double x) { double s, c; sincosd(x, &s, &c); return s / c; }

static double arctan(double x) {
  static const double T[11] = {3.33333333333329318027e-01, -1.99999999998764832476e-01, 1.42857142725034663711e-01, -1.11111104054623557880e-01,
    9.09088713343650656196e-02, -7.69187620504482999495e-02, 6.66107313738753120669e-02, -5.83357013379057348645e-02, 4.97687799461593236017e-02,
    -3.65315727442169155270e-02, 1.62858201153657823623e-02};
  double a = absd(x), base = 0, v;
  if (a < .4375) v = a;
  else if (a < .6875) base = 4.63647609000806093515e-01, v = (2 * a - 1) / (2 + a);
  else if (a < 1.1875) base = 7.85398163397448278999e-01, v = (a - 1) / (a + 1);
  else if (a < 2.4375) base = 9.82793723247329054082e-01, v = (a - 1.5) / (1 + 1.5 * a);
  else base = 1.57079632679489655800e+00, v = -1 / a;
  double z = v * v, w = 0;
  for (int i = 10; i >= 0; i--) w = w * z + T[i];
  v = base + (v - v * z * w);
  return x < 0 ? -v : v;
}

static double atn4(double x, double y) {
  const double P = 3.1415927;
  if (x == 0) return y != 0 ? (y > 0 ? P * .5 : -P * .5) : 0;
  double a = arctan(y / x);
  if (a < 0) { if (x < 0) return P + a; }
  else if (x + y < 0) return a - P;
  return a;
}

/* the terrain as the core sees it, from point 1; slope and angle belong to the stretch that ends at that point */
static double TOP[MOST];         /* the highest point from here to the end */
static double D[MOST], H[MOST], slope[MOST], angle[MOST], K, WAVE, EPS, EPSI;

static void fresnel(double a, double ampin, double phasein, double *amp, double *phase) {
  double s, c, ps, pc;
  sincosd(absd(a), &s, &c);
  double e = EPS - c * c, m = root(root(EPSI * EPSI + e * e)), p = atn4(e, EPSI) / 2;
  sincosd(p, &ps, &pc);
  double nr = s - pc * m, ni = -(ps * m), dr = pc * m + s, di = ps * m;
  *amp = root((ni * ni + nr * nr) / (dr * dr + di * di)) * ampin;
  *phase = atn4(nr, ni) - atn4(dr, di) + phasein;
}

static cx ffct(double X) {
  static const double B[9] = {0, .3, .5, .69999999, 1, 1.5, 2.3, 4, 5.5};
  static const cx L[9] = {{0, 0}, {0, 0}, {.5195, .0024999999}, {.3355, -.065499999}, {.2187, -.0757}, {.127, -.068}, {.0638, -.0506}, {.024599999, -.0296}, {.0093, -.0163}};
  static const cx Y[9] = {{0, 0}, {.5729, .26769999}, {.6768, .2682}, {.7439, .2549}, {.80949998, .2322}, {.873, .1982}, {.924, .1577}, {.96579999, .1073}, {.9797, .0828}};
  double x = absd(X);
  cx f;
  if (x <= .3) {
    double s, c, r = 1.253 * root(x);
    sincosd(x, &s, &c);
    double a = r - .6667 * x * x, b = r - 2 * x;
    f.r = c * a - s * b; f.i = c * b + s * a;
  } else if (x <= 5.5) {
    int i = 2;
    while (i <= 7 && x >= B[i]) i++;
    f.r = (x - B[i]) * L[i].r + Y[i].r; f.i = (x - B[i]) * L[i].i + Y[i].i;
  } else { f.r = 1 - .75 / x / x; f.i = .5 / x; }
  if (X < 0) f.i = -f.i;
  return f;
}

/* diffraction coefficient: magnitude and phase. Below the least useful magnitude the phase isn't needed, so it is skipped. */
static double yutd(double L, double phip, double incl, double phr, double least, double *phase) {
  double n = 2 - incl / PI;
  cx t[4], sum;
  *phase = 0;
  if (n - .5 < .001) return 0;
  double L2 = TWO_PI * L, in = 1 / n, w = phr - phip, sgn = 1;
  for (int k = 0; k < 4; k++) {
    if (k == 2) w = phr + phip;
    double frac = (w * .15915494 + sgn * .5) * in;
    int N = (int)((frac < 0 ? -.5 : .5) + frac);
    double delta = N * TWO_PI * n - w, c = cosd_(delta * .5), X = c * c * 2 * L2, psi = w * sgn + PI, s, co;
    sincosd(psi * .5 * in, &s, &co);
    if (absd(X) >= 1e-10) { t[k] = ffct(X); double ct = co / s; t[k].r *= ct; t[k].i *= ct; }
    else {
      t[k].r = t[k].i = 0;
      if (absd(co) >= .001) {
        double q = psi < 0 ? -root(L2) : root(L2);
        t[k].r = n * q * 1.7725; t[k].i = n * (q * 1.7725 - (PI - delta * sgn) * L2 * 2);
      }
    }
    sgn = -sgn;
  }
  double r = t[0].r + t[1].r - t[2].r - t[3].r, i = t[0].i + t[1].i - t[2].i - t[3].i, g = .056269769 / n / root(L);
  sum.r = (-r - i) * g; sum.i = (r - i) * g;
  double m = root(sum.r * sum.r + sum.i * sum.i);
  if (phip <= DEG * 10) m /= 2;
  if (m >= least) *phase = atn4(sum.r, sum.i);
  return m;
}

typedef struct { double amp, phase, height, angle, slant; int out, hit; } ray;

/* follow a ray over the terrain from point a to point b */
static void refl(int a, int b, double ang, double h, double phase, ray *o) {
  double s, c, slant = 0, y = 0, amp = 1;
  o->out = o->hit = 0;
  sincosd(ang, &s, &c);
  double t = s / c;
  for (int i = a + 1; i <= b; i++) {
    if (t >= 0 && h >= TOP[i]) { double far = D[b] - D[i - 1], q = far / c; slant += q; phase += q * K; amp = 1; y = t * far + h; h = y; i = b; o->out = H[b] + .01 < y; if (!o->out) o->hit = absd(y - H[b]) < .01; break; }      /* clear of everything ahead */
    double dx = D[i] - D[i - 1];
    y = t * dx + h;
    if (y + .001 > H[i]) { double q = dx / c; slant += q; phase += q * K; amp = 1; }
    else {
      double al = (h - H[i - 1]) / (slope[i] - t);
      phase += al / c * K;
      slant += al + D[i - 1];
      ang = angle[i] * 2 - ang;
      if (absd(ang) >= HALF_PI) { ang = -HALF_PI; break; }
      sincosd(ang, &s, &c); t = s / c;
      double q = (dx - al) / c;
      y = s * q + slope[i] * al + H[i - 1];
      slant += q; phase += q * K;
      fresnel(ang, 1, phase, &amp, &phase);
    }
    if (i == b) { if (H[b] + .01 < y) o->out = 1; else if (absd(y - H[b]) < .01) o->hit = 1; }
    h = y;
  }
  o->amp = amp; o->phase = phase; o->height = y; o->angle = ang; o->slant = slant;
}

static int angin(double s1, double s2, double inc, double *incl, double *phip, double *phr) {
  *incl = s1 < 0 ? absd(s1) + PI + s2 : PI - absd(s1) + s2;
  *phip = s1 - inc;
  *phr = TWO_PI - *incl - DEG * .25;
  double start = s2 > s1 ? TWO_PI - *incl - DEG * 30 : PI - *phip - DEG * 10;
  return (int)(4 * absd(*phr / DEG - start / DEG));
}
static double anghoriz(double s, double p) { return s < 0 ? PI - (absd(s) + p) : PI - (p - absd(s)); }
static int nearest(double x) { return (int)(x < 0 ? x - .5 : x + .5); }

static cx E[182];
static double SINBIN[182];       /* sine of each quarter degree */
static void add(int i, double phase, double amp) {
  double s, c;
  sincosd(phase, &s, &c);
  E[i].r += c * amp; E[i].i += s * amp;
}

/* where a ray goes that leaves edge m at each step of its sweep: the pattern bin it ends in (-1: nowhere useful),
   whether it clears the last point, and what the way adds to its phase and takes off its strength. It is the same for every ray that comes in. */
#define STEPS 1500
static struct { double phase, amp; int bin, out; } way[MOST][STEPS];
static int worked[MOST];         /* how many steps of an edge are filled in */

static void trace(int m, int NP, int q, double phr) {
  ray o;
  double up = anghoriz(angle[m], phr);
  way[m][q].bin = -1;
  if (up > HALF_PI) return;
  refl(m, NP, up, H[m], 0, &o);
  if (o.angle < 0 || o.angle > DEG * 35) return;
  int i = nearest(o.angle * 4 / DEG);
  way[m][q].bin = i; way[m][q].out = o.out; way[m][q].amp = o.amp; way[m][q].phase = o.phase - K * o.height * SINBIN[i];
}

/* everything that leaves edge m in the steps of its sweep, onto the pattern */
static void sweep(int m, int NP, int steps, double L, double phip, double incl, double phr, double amp0, double phase0, int mustexit) {
  if (steps > STEPS) steps = STEPS;
  for (int q = 0; q < steps; q++) {
    double p;
    phr += -(DEG * .25);
    if (q == worked[m]) { trace(m, NP, q, phr); worked[m]++; }
    int i = way[m][q].bin;
    if (i < 0 || (mustexit && !way[m][q].out)) continue;
    double mag = yutd(L, phip, incl, phr, UTD_MIN, &p);
    if (mag >= UTD_MIN) add(i, phase0 - p + way[m][q].phase, way[m][q].amp * mag * amp0);
  }
}

static double profile[MOST], power[140];
EXPORT double *input(void) { return profile; }
EXPORT double *output(void) { return power; }

/* Power gain at 0.25, 0.5, ... 35 degrees for a dipole ant feet above the first of n heights (feet), step feet apart. */
EXPORT void run(int n, double step, double ant, double mhz, double epsr, double sigma) {
  static unsigned char edge[MOST];
  static double launch[MOST], ph0[MOST];
  static int list[MOST];
  int NP = 2, ne = 0;
  WAVE = 983.5712 / mhz; K = PI * 2 / WAVE; EPS = epsr; EPSI = -(sigma * 18000 / mhz);
  for (int i = 0; i < 182; i++) { E[i].r = E[i].i = 0; SINBIN[i] = sind_(i * DEG / 4); }
  for (int i = 0; i < MOST; i++) D[i] = H[i] = slope[i] = angle[i] = launch[i] = ph0[i] = 0, edge[i] = worked[i] = 0;

  /* keep the points that differ by an eighth of a wavelength from the last one kept, then flat ground out to 100,000 ft */
  D[1] = 0; H[1] = profile[0]; D[2] = step; H[2] = profile[1];
  for (int i = 1; i < n; i++)
    if (WAVE * .125 <= absd(profile[i] - H[NP])) { NP++; D[NP] = i * step; H[NP] = profile[i]; }
  NP++; D[NP] = 100000; H[NP] = profile[n - 1];
  for (int i = 1; i <= NP; i++) {
    double dx = D[i] - D[i - 1], dy = H[i] - H[i - 1];
    slope[i] = dx == 0 ? 0 : dy / dx; angle[i] = atn4(dx, dy);
  }

  TOP[NP] = H[NP]; for (int i = NP - 1; i > 0; i--) TOP[i] = H[i] > TOP[i + 1] ? H[i] : TOP[i + 1];

  /* one diffraction, at each edge the antenna can see */
  double top = H[1] + ant;
  for (int m = 2; m < NP; m++) {
    double incl, phip, phr;
    if (!(absd(angle[m + 1] / DEG - angle[m] / DEG) > DEG * .5)) continue;
    double sx = D[m + 1] - D[m], sy = H[m + 1] - H[m];
    if (!(root(sx * sx + sy * sy) > WAVE * .01)) continue;
    edge[m] = 1; list[ne++] = m;
    double a = atn4(D[m], H[m] - top), y = top, t = tand_(a);
    int blocked = 0;
    for (int i = 1; i <= m; i++) { y += t * (D[i] - D[i - 1]); if (y + .001 < H[i]) { blocked = 1; break; } }
    if (blocked) continue;
    double far = D[m] / cosd_(a);
    launch[m] = a; ph0[m] = far * K;
    int steps = angin(angle[m], angle[m + 1], a, &incl, &phip, &phr);
    sweep(m, NP, steps, far / WAVE, phip, incl, phr, cosd_(a * NORM) * SCALE, far * K, 1);
  }

  /* two diffractions, where the second edge is in plain view of the first */
  for (int u = 0; u < ne; u++) {
    int a = list[u];
    if (!(ph0[a] > 0)) continue;
    for (int v = u + 1; v < ne; v++) {
      int b = list[v];
      double incl, phip, phr, p;
      ray o;
      if (b - a == 1) continue;
      double between = atn4(D[b] - D[a], H[b] - H[a]);
      refl(a, b, between, H[a], 0, &o);
      if (!o.hit) continue;
      angin(angle[a], angle[a + 1], launch[a], &incl, &phip, &phr);
      phr = angle[a] < 0 ? PI - between - absd(angle[a]) : absd(angle[a]) + PI - between;
      double m1 = yutd(ph0[a] / K / WAVE, phip, incl, phr, 0, &p) * cosd_(NORM * launch[a]) * SCALE, q = ph0[a] - p;
      int steps = angin(angle[b], angle[b + 1], between, &incl, &phip, &phr);
      sweep(b, NP, steps, o.slant / WAVE, phip, incl, phr, m1, K * o.slant + q, 1);
    }
  }

  /* direct and reflected rays, and rays that reflect onto an edge and diffract there */
  int last = 1;
  double phasework = 0, rgain = 0, rphase = 0, saved = 0;
  for (int q = -220; q <= 140; q++) {
    double a = q * DEG / 4, now = top, amp, phase = 0, y = 0, s, c;
    sincosd(a, &s, &c);
    double t = s / c;
    amp = cosd_(a * NORM) * SCALE;
    int gone = 0;
    for (int m = 2; m <= NP; m++) {
      if (t >= 0 && now > TOP[m]) { double far = D[NP] - D[m - 1]; y = t * far + now; phase += K * (far / c); break; }
      double dx = D[m] - D[m - 1];
      y = t * dx + now;
      if (y > H[m]) phase += K * (dx / c);
      else {
        double al = (now - H[m - 1]) / (slope[m] - t);
        phase += K * (al / c);
        a = angle[m] * 2 - a;
        if (a >= HALF_PI) { a = -(DEG * 90); break; }
        sincosd(a, &s, &c); t = s / c;
        double sl = (dx - al) / c;
        y = s * sl + slope[m] * al + H[m - 1];
        phasework = K * sl + phase;
        fresnel(a, amp, phasework, &rgain, &rphase);
        saved = rgain; phase = rphase;
        int e = 0;
        double pred = 0;
        if (last < m) {
          double was = y;
          for (int i = m + 1; i <= NP; i++) {
            pred = t * (D[i] - D[i - 1]) + was;
            if (absd(pred - H[i]) < 100 && edge[i]) { e = last = i; break; }
            was = pred;
          }
        }
        if (e) {
          /* turn the launch angle little by little until the reflected ray lands on the edge */
          double a0 = q / 4. * DEG, err = absd(pred - H[e]), before = 0, total = 0, next = 0;
          int sign = 1, tries = 0, landed = 0;
          for (;;) {
            double r = a0, h = top, sum = 0, rs, rc;
            total = 0; before = 0;
            sincosd(r, &rs, &rc);
            double rt = rs / rc;
            for (int i = 2; i <= e; i++) {
              double ex = D[i] - D[i - 1];
              next = rt * ex + h;
              if (next > H[i]) { double z = ex / rc; total += z; sum += z * K; }
              else {
                double l = (h - H[i - 1]) / (slope[i] - rt), z = l / rc;
                total += z; sum += z * K;
                r = angle[i] * 2 - r;
                if (i <= e - 1) before = r;
                if (r >= HALF_PI) { r = -(DEG * 90); sincosd(r, &rs, &rc); rt = rs / rc; continue; }
                sincosd(r, &rs, &rc); rt = rs / rc;
                z = (ex - l) / rc;
                total += z; sum += z * K;
                phasework = sum;
                fresnel(r, saved, phasework, &rgain, &rphase);
                amp = rgain;
                next = rs * z + slope[i] * l + H[i - 1];
              }
              h = next;
            }
            double off = absd(next - H[e]);
            if (!(off > .1)) { landed = 1; break; }
            if (err < off) sign = -1;
            a0 -= sign * (off > 10 ? .05 : .001) * DEG;
            if (off > 1000) break;
            tries++;
            if (angle[e] <= 0 || tries > 10000) break;
          }
          if (!landed) continue;               /* as in the core: the next stretch starts from the height before this one */
          double incl, phip, phr;
          int steps = angin(angle[e], angle[e + 1], before, &incl, &phip, &phr);
          if (absd(total - D[e] / cosd_(launch[e])) < WAVE * .1 && absd(a0) - absd(launch[e]) < .0044) { a = a0; sincosd(a, &s, &c); t = s / c; continue; }
          sweep(e, NP, steps, total / WAVE, phip, incl, phr, cosd_(a0 * NORM) * SCALE, K * total + rphase - phasework, 0);
          gone = 1;
          break;
        }
      }
      now = y;
    }
    if (gone) continue;
    int i = nearest(a * 4 / DEG);
    if (i >= 0 && i <= 181) add(i, phase - SINBIN[i] * K * y, amp);
  }

  double M[182];
  for (int i = 1; i <= 180; i++) {
    double m = root(E[i].r * E[i].r + E[i].i * E[i].i);
    M[i] = m <= .0001 ? .0001 * 1.4142135623730951 : m;
  }
  power[0] = power[1] = 1e-3;
  for (int i = 3; i <= 140; i++) {
    double m = (M[i - 2] + M[i - 1] + M[i] + M[i + 1] + M[i + 2]) / 5;
    power[i - 1] = m * m;
  }
}

/* The same for many profiles in a row, for Python: n heights each in P, 140 gains each in out. */
EXPORT void many(int count, int n, const double *P, double step, double ant, double mhz, double epsr, double sigma, double *out) {
  for (int j = 0; j < count; j++) {
    for (int i = 0; i < n; i++) profile[i] = P[j * n + i];
    run(n, step, ant, mhz, epsr, sigma);
    for (int i = 0; i < 140; i++) out[j * 140 + i] = power[i];
  }
}
