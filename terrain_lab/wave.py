"""A vertical antenna's elevation pattern over a terrain profile (our own full-wave model).

HFTA follows rays, which suits horizontal antennas. Low down, a vertical works against a ground that is neither a mirror nor
black, and close to a shore or on a slope the wave has no single reflection point. So this solves the wave itself, in the
vertical plane through the antenna: the magnetic field on the ground, cell by cell, from the boundary integral equation for
an impedance surface (the soil's Leontovich impedance), with a wave arriving from each elevation angle. By reciprocity what
the antenna picks up from an angle is what it sends there.

  * Within NEAR wavelengths of the antenna, every piece of ground acts on every other (a method of moments).
  * Farther out the wave is followed inward from the far end; what bounces back outward there is left out.
  * Past the end of the profile the ground is level for good, and is added in closed form. So is level ground behind the antenna:
    the terrain behind is not read, as in HFTA.

It is two-dimensional: hills are ridges square to the heading. Checks are in VERTICALS.md and test_vertical.py.
Conventions: exp(+jwt), heights in meters above the tower base.
"""

import numpy as np

C = 299.792458           # m * MHz
NEAR = 12.0              # wavelengths of ground, out from the antenna, solved with everything acting on everything
BACK = 3.0               # wavelengths of ground behind the antenna
FINE = .12               # how small the cells get on steep land: this many wavelengths over the slope squared
_GX = np.array([-.906179845938664, -.538469310105683, 0.0, .538469310105683, .906179845938664])   # 5-point Gauss rule
_GW = np.array([.236926885056189, .478628670499366, .568888888888889, .478628670499366, .236926885056189]) / 2


def impedance(freq_mhz, epsr, sigma):
    """Surface impedance of the ground over that of free space, for a wave near grazing."""
    e = epsr - 60j * (C / freq_mhz) * sigma
    return np.sqrt(e - 1) / e


def _hankel(z):
    """H0 and H1 of the second kind, both times exp(+jz) (Abramowitz & Stegun 9.4.1-9.4.6; large complex z by the series 9.2.7)."""
    z = np.asarray(z)
    if np.iscomplexobj(z):                                 # only used where |z| is large
        t = 1 / (8 * z)
        amp = np.sqrt(2 / (np.pi * z))
        h0 = amp * np.exp(.25j * np.pi) * (1 + 1j * t * (1 + 1j * t * (4.5 + 1j * t * 37.5)))
        h1 = amp * np.exp(.75j * np.pi) * (1 - 3j * t * (1 + 1j * t * (2.5 + 1j * t * 17.5)))
        return h0, h1
    h0, h1 = np.empty(z.shape, complex), np.empty(z.shape, complex)
    big = z >= 3
    x = z[big]
    u = 3 / x
    amp = 1 / np.sqrt(x)
    f0 = .79788456 + u * (-.00000077 + u * (-.00552740 + u * (-.00009512 + u * (.00137237 + u * (-.00252885 + u * .00013558)))))
    q0 = -.78539816 + u * (-.04166397 + u * (-.00003954 + u * (.00262573 + u * (-.00054125 + u * (-.00029333 + u * .00013558)))))
    f1 = .79788456 + u * (.00000156 + u * (.01659667 + u * (.00017105 + u * (-.00249511 + u * (.00113653 - u * .00020033)))))
    q1 = -2.35619449 + u * (.12499612 + u * (.00005650 + u * (-.00637879 + u * (.00074348 + u * (.00079824 - u * .00029166)))))
    h0[big] = amp * f0 * np.exp(-1j * q0)
    h1[big] = amp * f1 * np.exp(-1j * q1)
    x = z[~big]
    if x.size:
        t = (x / 3) ** 2
        lg = 2 / np.pi * np.log(x / 2)
        j0 = 1 + t * (-2.2499997 + t * (1.2656208 + t * (-.3163866 + t * (.0444479 + t * (-.0039444 + t * .0002100)))))
        y0 = lg * j0 + .36746691 + t * (.60559366 + t * (-.74350384 + t * (.25300117 + t * (-.04261214 + t * (.00427916 - t * .00024846)))))
        j1 = x * (.5 + t * (-.56249985 + t * (.21093573 + t * (-.03954289 + t * (.00443319 + t * (-.00031761 + t * .00001109))))))
        y1 = lg * j1 + (-.6366198 + t * (.2212091 + t * (2.1682709 + t * (-1.3164827 + t * (.3123951 + t * (-.0400976 + t * .0027873)))))) / x
        turn = np.exp(1j * x)
        h0[~big] = (j0 - 1j * y0) * turn
        h1[~big] = (j1 - 1j * y1) * turn
    return h0, h1


def _kernel(rx, ry, nx, ny, z, k, at_antenna):
    """What a unit of field on the ground at distance (rx, ry) adds here, times exp(+jk|r|). At the antenna: the x derivative of it."""
    r = np.sqrt(rx * rx + ry * ry)
    if np.iscomplexobj(r):
        r = np.where(r.real < 0, -r, r)
    h0, h1 = _hankel(k * r)
    rn = rx * nx + ry * ny
    if not at_antenna:
        return -.25j * k * h1 * rn / r - .25 * k * z * h0, r
    h2 = 2 / (k * r) * h1 - h0
    return -.25j * k * (h1 * nx - rn * rx * k / r * h2) / r + .25 * k * k * z * h1 * rx / r, r


class _Cells:
    """Flat pieces of ground, by their ends."""
    def __init__(self, x, y, z):
        self.x, self.y = (x[1:] + x[:-1]) / 2, (y[1:] + y[:-1]) / 2
        self.dx, self.dy = np.diff(x), np.diff(y)
        self.len = np.hypot(self.dx, self.dy)
        self.nx, self.ny = -self.dy / self.len, self.dx / self.len
        self.z = z

    def act(self, ox, oy, k, inward, at_antenna=False, near=3.0):
        """Matrix of what each piece adds at the points (ox, oy). inward: with the phase of a wave traveling in along the ground taken out."""
        def one(i, j, qx, qy):
            rx, ry = ox[i] - qx, oy[i] - qy
            v, r = _kernel(rx, ry, self.nx[j], self.ny[j], self.z[j], k, at_antenna)
            return v * np.exp(-1j * k * (r + rx if inward else r)) * self.len[j]
        i, j = np.indices((len(ox), len(self.x)), sparse=True)
        away = np.maximum(np.hypot(ox[i] - self.x[j], oy[i] - self.y[j]), 1e-9)
        close = away < near * self.len[j]
        out = np.empty(close.shape, complex)
        fi, fj = np.nonzero(~close)
        out[fi, fj] = one(fi, fj, self.x[fj], self.y[fj])
        ci, cj = np.nonzero(close)
        own = away[ci, cj] < 1e-6
        ci, cj = ci[~own], cj[~own]
        out[close] = 0
        out[ci, cj] = sum(w * one(ci, cj, self.x[cj] + t * self.dx[cj] / 2, self.y[cj] + t * self.dy[cj] / 2) for t, w in zip(_GX, _GW))
        return out


def _ends(d, lam, x0, step):
    """Cell edges from x0 out to d."""
    x = [x0]
    while x[-1] < d:
        x.append(x[-1] + step(x[-1]))
    return np.array(x)


def _tail(cell_x, cell_y, z, k, lam, cos, sin, ox, oy, out, inward, at_antenna=False):
    """What endless level ground past an end of the cells adds: the integral turned into the complex plane, where it dies away."""
    edge = np.concatenate([[0], np.geomspace(.02 * lam, 3e7 * lam, 150)])
    g = np.sqrt(edge[1:] * np.maximum(edge[:-1], edge[1] / 4))
    q = cell_x - 1j * g * out
    rx, ry = ox[:, None] - q, (oy - cell_y)[:, None]
    v, r = _kernel(rx, ry, 0.0, 1.0, z, k, at_antenna)
    v = v * np.exp(-1j * k * (r + out * rx)) * np.diff(edge) * -1j
    u0 = 2 * sin / (sin + z) * np.exp(1j * k * (cell_y * sin - q[:, None] * (out - cos)))
    t = v @ u0
    return t if inward else t * np.exp(1j * k * out * ox)[:, None]


def _beyond(x0, y0, z, k, lam, cos, sin, xs, ys):
    """The endless level ground past the far end, as seen by points at (xs, ys): a function (ox, oy, inward, at_antenna) -> what it adds.

    _tail's path holds only where the points see that ground nearly edge-on. Points much lower or higher than it (a profile that
    ends up on a mountain) need it cell by cell first, out to where they do. The field on it is that of level ground."""
    dy2 = (np.asarray(ys, float) - y0) ** 2
    gap = np.maximum(x0 - np.asarray(xs, float), 0)
    far = max(0.0, float((k * dy2 / 4 - gap).max()))
    edge = [x0]
    while edge[-1] < x0 + far:
        t = edge[-1] - x0
        turn = k * float((dy2 / np.maximum(gap + t, lam / 4) ** 2).max()) / 2        # how fast the phase to the worst point runs
        edge.append(edge[-1] + min(1.0 / max(turn, 1e-12), lam / 4 + t / 4))
    if len(edge) > 1:
        e = np.array(edge)
        cells = _Cells(e, np.full(len(e), y0), np.full(len(e) - 1, z))
        run = k * np.outer(cells.dx, 1 - cos)
        u0 = 2 * sin / (sin + z) * np.exp(1j * k * (y0 * sin - np.outer(cells.x, 1 - cos))) * np.sinc(run / (2 * np.pi))

    def add(ox, oy, inward, at_antenna=False):
        out = _tail(edge[-1], y0, z, k, lam, cos, sin, ox, oy, 1, inward, at_antenna)
        if len(edge) > 1:
            more = cells.act(ox, oy, k, True, at_antenna) @ u0
            out = out + (more if inward else more * np.exp(1j * k * ox)[:, None])
        return out
    return add


def field(dist_m, ground_m, src_z, src_w, freq_mhz, soil, angles_deg):
    """Relative field strength (complex) sent to each elevation angle by a vertical current src_w at heights src_z over the base.

    soil(x) -> surface impedance at distances x (m) from the antenna; see impedance().
    """
    d = np.asarray(dist_m, float)
    g = np.asarray(ground_m, float) - float(ground_m[0])
    z0, w0 = np.asarray(src_z, float), np.asarray(src_w, float)
    lam = C / freq_mhz
    k = 2 * np.pi / lam
    th = np.radians(np.asarray(angles_deg, float))
    cos, sin = np.cos(th), np.sin(th)
    fine = lambda x: min(max(.01 * lam, .12 * abs(x)), lam / 12)

    # ground: level behind the antenna after one wavelength of the slope it stands on
    end = d[-1] + 4 * lam
    split = min(NEAR * lam, end)
    slope = (np.interp(lam, d, g) - g[0]) / lam
    out_ = _ends(split, lam, 0.0, fine)
    back = -_ends(BACK * lam, lam, 0.0, fine)[::-1]
    height = lambda x: np.where(x < 0, slope * np.maximum(x, -lam), np.interp(x, d, g))
    xn = np.concatenate([back[:-1], out_])
    near = _Cells(xn, height(xn), None)
    near.z = np.asarray(soil(near.x), complex)
    # Farther out the cells may grow, but not on steep land, where the phase along a slope still turns quickly.
    steep = np.abs(np.diff(g)) / np.maximum(np.diff(d), 1e-9)
    around = np.array([steep[(d[1:] > a - 300) & (d[:-1] < a + 300)].max(initial=0) for a in d])
    grow = lambda x: min(max(x / 400, lam / 4), 30.0, max(FINE * lam / max(np.interp(x, d, around), .05) ** 2, lam / 10))
    xf = _ends(end, lam, xn[-1], grow) if xn[-1] < end else xn[-1:]
    last_x, last_y = xf[-1], float(height(xf[-1:])[0])
    last_z = complex(np.asarray(soil(np.array([last_x])), complex)[0])
    seen = np.concatenate([(near.x), (xf[1:] + xf[:-1]) / 2])
    tail = _beyond(last_x, last_y, last_z, k, lam, cos, sin, seen, height(seen))

    far = None
    if len(xf) > 1:
        far = _Cells(xf, height(xf), None)
        far.z = np.asarray(soil(far.x), complex)
        n = len(far.x)
        # the arriving wave with exp(jkx) taken out changes slowly, so quarter-wave cells do; `smooth` averages what is left of its phase
        turn = k * (np.outer(far.dy, sin) - np.outer(far.dx, 1 - cos))
        smooth = np.sinc(turn / (2 * np.pi))
        b = np.exp(1j * k * (np.outer(far.y, sin) - np.outer(far.x, 1 - cos))) + tail(far.x, far.y, True)
        A = far.act(far.x, far.y, k, True)
        s = far.len / 2
        t = (np.arange(24) + .5) / 24                      # a cell on itself: the part of it farther out carries the wave in
        own = np.zeros(n, complex)
        for tt in t:                                       # r = s t^2 tames the logarithm at the middle
            h0, _ = _hankel(k * s * tt * tt)
            own += -.25 * k * far.z * h0 * (1 + np.exp(-2j * k * s * tt * tt)) * 2 * tt * s / 24
        u = np.empty((n, len(th)), complex)
        block = 48
        for hi in range(n, 0, -block):                     # from the far end in
            lo = max(0, hi - block)
            rhs = b[lo:hi] + A[lo:hi, hi:] @ u[hi:]
            for i in range(hi - 1, lo - 1, -1):
                m = i - lo
                u[i] = (rhs[m] + A[i, i + 1:hi] @ u[i + 1:hi]) / (.5 - own[i] * smooth[i]) * smooth[i]
        # u now holds the field averaged over each cell

    ox = np.zeros(len(z0))
    arriving = np.exp(1j * k * (np.outer(near.x, cos) + np.outer(near.y, sin)))
    rhs = arriving + tail(near.x, near.y, False)
    rhs += _tail(xn[0], near.y[0], near.z[0], k, lam, cos, sin, near.x, near.y, -1, False)
    if far is not None:
        rhs += np.exp(1j * k * near.x)[:, None] * (far.act(near.x, near.y, k, True) @ u)
    m = len(near.x)
    A = near.act(near.x, near.y, k, False)
    A[np.arange(m), np.arange(m)] = -.25 * k * near.z * near.len * (1 - 2j / np.pi * (np.log(k * near.len / 4) + .5772156649 - 1))
    un = np.linalg.solve(.5 * np.eye(m) - A, rhs)

    e = 1j * k * cos * np.exp(1j * k * np.outer(z0, sin)) + tail(ox, z0, False, True)
    e = e + _tail(xn[0], near.y[0], near.z[0], k, lam, cos, sin, ox, z0, -1, False, True)
    e = e + near.act(ox, z0, k, False, True) @ un
    if far is not None:
        e = e + far.act(ox, z0, k, True, True) @ u
    return w0 @ e / (1j * k)


def flat_field(src_z, src_w, freq_mhz, z, angles_deg):
    """The same over level ground, in closed form: the direct wave and its Fresnel reflection."""
    th = np.radians(np.asarray(angles_deg, float))
    k = 2 * np.pi * freq_mhz / C
    s = np.sin(th)
    p = np.exp(1j * k * np.outer(src_z, s))
    return np.asarray(src_w) @ (p + (s - z) / (s + z) / p) * np.cos(th)
