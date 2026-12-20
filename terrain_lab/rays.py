"""Ray-optics elevation pattern over a terrain profile (our own model).

Same idea as HFTA: for each elevation angle, the far field is the direct ray
plus a specular reflection off every profile segment that can "see" both the
antenna and the far-field direction, each with the Fresnel coefficient for
the segment's local grazing angle and the path phase. A direct ray that is
blocked or grazes a ridge gets single knife-edge diffraction loss
(ITU-R P.526, dominant edge). Beyond the end of the profile the ground is
taken as flat at the last height.

Each reflection is weighted by how much of its first Fresnel zone the
reflecting stretch of ground covers, and the reflections at one angle are
capped at one full reflection in total, so rough ground doesn't over-count.

Sources are points at heights z (m) above the tower base, each with a complex
weight, so the same code handles stacked horizontal antennas (point sources)
and verticals (a discretised current distribution).
"""

import numpy as np

C = 299.792458  # m * MHz


def eps_complex(freq_mhz, epsr, sigma):
    return epsr - 1j * 60 * (C / freq_mhz) * sigma


def fresnel(psi, eps_c, pol):
    """Reflection coefficient at grazing angle psi (radians)."""
    s, c = np.sin(psi), np.cos(psi)
    root = np.sqrt(eps_c - c ** 2)
    if pol == "v":
        return (eps_c * s - root) / (eps_c * s + root)
    return (s - root) / (s + root)


def knife_edge_db(nu):
    """ITU-R P.526 single knife-edge loss J(nu) in dB (0 for nu <= -0.78)."""
    nu = np.asarray(nu, dtype=float)
    v = np.where(nu > -0.78, nu, -0.78)
    out = 6.9 + 20 * np.log10(np.sqrt((v - 0.1) ** 2 + 1) + v - 0.1)
    return np.where(nu > -0.78, out, 0.0)


def field(dist_m, ground_m, src_z, src_w, freq_mhz, epsr, sigma, pol, elem, angles_deg,
          diffraction=True):
    """Complex far field (arbitrary scale) at each elevation angle.

    dist_m, ground_m: profile from the tower (dist_m[0] = 0).
    src_z, src_w: source heights above the tower base (m) and complex weights.
    elem(elev_rad) -> amplitude factor of one source toward that ray elevation.
    """
    d = np.asarray(dist_m, dtype=float)
    g = np.asarray(ground_m, dtype=float) - float(ground_m[0])
    th = np.radians(np.asarray(angles_deg, dtype=float))[:, None]          # (A, 1)
    cos_t, sin_t = np.cos(th), np.sin(th)
    lam = C / freq_mhz
    k = 2 * np.pi / lam
    eps_c = eps_complex(freq_mhz, epsr, sigma)
    n = len(d)

    # Segments: the ground behind the tower (the local slope near the tower,
    # continued backward), the profile, and a flat extension past its end.
    # At steep angles over sloping ground the reflection point lies behind the
    # tower, so without the back segment that reflection would be lost.
    near = d <= max(90.0, d[min(2, n - 1)])
    back_slope = np.polyfit(d[near], g[near], 1)[0] if near.sum() >= 2 else 0.0
    BACK = 2000.0
    x0 = np.concatenate([[-BACK], d[:-1], [d[-1]]])
    y0 = np.concatenate([[-BACK * back_slope], g[:-1], [g[-1]]])
    x1 = np.concatenate([[0.0], d[1:], [1e12]])
    y1 = np.concatenate([[0.0], g[1:], [g[-1]]])
    alpha = np.arctan2(y1 - y0, x1 - x0)
    nx, ny = -np.sin(alpha), np.cos(alpha)

    # length of the nearly-planar run each segment belongs to (slope within 1.5°),
    # used to weight its reflection by how much of the Fresnel zone it covers
    adeg = np.degrees(alpha)
    run_len = np.empty(len(alpha))
    for i in range(len(alpha)):
        lo = i
        while lo > 0 and abs(adeg[lo - 1] - adeg[i]) < 1.5:
            lo -= 1
        hi = i
        while hi < len(alpha) - 1 and abs(adeg[hi + 1] - adeg[i]) < 1.5:
            hi += 1
        run_len[i] = np.hypot(x1[hi] - x0[lo], y1[hi] - y0[lo])

    # forward horizon from each segment end: max slope angle to points two or more ahead
    dd = d[None, :] - d[:, None]
    with np.errstate(divide="ignore", invalid="ignore"):
        pair = np.where(dd > 0, np.arctan2(g[None, :] - g[:, None], dd), -np.inf)
    idx = np.arange(n)
    ahead2 = idx[None, :] >= idx[:, None] + 2
    fh_from = lambda rows, segs: np.array(
        [pair[r][ahead2[s]].max() if ahead2[s].any() else -np.inf for r, s in zip(rows, segs)])
    seg_ids = np.arange(n - 1)
    with np.errstate(divide="ignore"):
        from_base = np.arctan2(g[1:], d[1:]).max() if n > 1 else -np.inf   # terrain seen from the tower base
    fh0 = np.concatenate([[from_base], fh_from(seg_ids, seg_ids), [-np.inf]])
    fh1 = np.concatenate([[from_base], fh_from(seg_ids + 1, seg_ids), [-np.inf]])

    # ridge points (local convex edges) for diffraction of the direct ray
    ridge = np.zeros(n, dtype=bool)
    if n > 2:
        ridge[1:-1] = g[1:-1] - (g[:-2] + g[2:]) / 2 > 0.3

    total = np.zeros(th.shape[0], dtype=complex)
    for z, w in zip(src_z, src_w):
        # horizon seen from the source, cumulative along the profile
        with np.errstate(divide="ignore"):
            a_pts = np.arctan2(g[1:] - z, d[1:])
        cm = np.concatenate([[-np.inf], np.maximum.accumulate(a_pts)])     # up to point i
        cm_seg = np.concatenate([[-np.inf], cm[: n - 1], [cm[n - 1]]])     # nothing blocks behind the tower

        # direct ray, with knife-edge loss from the dominant obstacle
        direct = elem(th[:, 0]) * np.exp(1j * k * z * sin_t[:, 0])
        if diffraction and n > 1:
            h_obs = g[None, 1:] - (z + d[None, 1:] * np.tan(th))           # (A, P)
            nu = h_obs * np.sqrt(2 / (lam * d[None, 1:]))
            cand = ridge[None, 1:] | (h_obs > 0)
            nu = np.where(cand, nu, -np.inf).max(axis=1)
            direct = direct * 10 ** (-knife_edge_db(nu) / 20)

        # specular reflections
        dist = (0 - x0) * nx + (z - y0) * ny                                 # (S,)
        ax, ay = -2 * dist * nx, z - 2 * dist * ny                          # image source
        sin_psi = np.sin(th - alpha)                                         # (A, S)
        ok = (dist > 0) & (sin_psi > 1e-9)
        with np.errstate(divide="ignore", invalid="ignore"):
            s = np.where(ok, dist / sin_psi, 0.0)
        xs = ax + s * cos_t
        ys = ay + s * sin_t
        ok &= (xs >= x0) & (xs < x1)
        beta = np.arctan2(ys - z, xs)                                        # incident ray elevation
        ok &= beta >= cm_seg - 1e-9
        frac = np.clip((xs - x0) / np.maximum(x1 - x0, 1e-9), 0, 1)
        both = np.isfinite(fh0) & np.isfinite(fh1)
        fh = np.where(both, np.where(both, fh0, 0) + (np.where(both, fh1, 0) - np.where(both, fh0, 0)) * frac, fh0)
        ok &= th > fh
        psi = th - alpha
        gam = fresnel(np.where(ok, psi, 0.1), eps_c, pol)
        phase = k * (ax * cos_t + ay * sin_t)
        # Fresnel-zone weighting: a facet shorter than the first Fresnel zone
        # reflects only part of the energy; the total is capped at one full reflection
        r1 = np.hypot(xs, ys - z)
        zone = 2 * np.sqrt(lam * np.maximum(r1, 1e-3)) / np.maximum(sin_psi, 1e-6)
        wt = np.where(ok, np.minimum(1.0, run_len / zone), 0.0)
        tot = wt.sum(axis=1, keepdims=True)
        wt = np.where(tot > 1, wt / np.maximum(tot, 1e-12), wt)
        refl = np.where(ok, wt * gam * elem(beta) * np.exp(1j * phase), 0).sum(axis=1)
        total += w * (direct + refl)
    return total


def flat_field(src_z, src_w, freq_mhz, epsr, sigma, pol, elem, angles_deg, perfect=False):
    """Closed-form two-ray field over flat ground (or perfect ground)."""
    th = np.radians(np.asarray(angles_deg, dtype=float))
    k = 2 * np.pi * freq_mhz / C
    gam = (1.0 if pol == "v" else -1.0) if perfect else fresnel(th, eps_complex(freq_mhz, epsr, sigma), pol)
    out = np.zeros(len(th), dtype=complex)
    for z, w in zip(src_z, src_w):
        out += w * (elem(th) * np.exp(1j * k * z * np.sin(th)) + gam * elem(-th) * np.exp(-1j * k * z * np.sin(th)))
    return out
