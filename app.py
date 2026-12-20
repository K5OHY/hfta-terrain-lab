"""HFTA Web: how the terrain around your tower shapes your antenna's pattern.

Run with:  streamlit run app.py
"""

import io

import folium
import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from streamlit_folium import st_folium

import analysis
import engine
import places
import terrain

FT_PER_M = engine.FT_PER_M
BANDS = {"160M": 1.83, "80M": 3.65, "40M": 7.1, "30M": 10.1, "20M": 14.2,
         "17M": 18.1, "15M": 21.2, "12M": 24.9, "10M": 28.4}
ANTENNAS = {  # label -> OpenHFTA type
    "Dipole": "Dipole", "2-element Yagi": "2-el Yagi", "3-element Yagi": "3-el Yagi",
    "4-element Yagi": "4-el Yagi", "5-element Yagi": "5-el Yagi",
    "6-element Yagi": "6-el Yagi", "8-element Yagi": "8-el Yagi",
}
STACKS = {"Single": 1, "Stack of 2": 2, "Stack of 3": 3}
DISTANCES_KM = [2.0, 3.0, 4.4, 6.0, 8.0, 10.0]
NAVY, AMBER, RED = "#1f3a68", "#d08a2e", "#b03a2e"
PIN_COLORS = ["#2e9e5b", "#9b4dca", "#d14d8b", "#2a9fd6", "#7f8c2d"]
FLOOR_DB = -15.0

st.set_page_config(page_title="HFTA Web", page_icon="📡", layout="wide")
ss = st.session_state

# ------------------------------------------------------------------ state
# First visit: settings can come from a shared link (?lat=..&lon=..&brg=..).
if "init" not in ss:
    ss.init = True
    qp = st.query_params

    def q(key, default, cast=float):
        try:
            return cast(qp[key]) if key in qp else default
        except (TypeError, ValueError):
            return default

    ss.lat_in = q("lat", 41.43889)
    ss.lon_in = q("lon", -73.40383)
    ss.brg = int(q("brg", 45)) % 360
    ss.ant = next((k for k, v in ANTENNAS.items() if v == q("ant", "", str) or k == q("ant", "", str)),
                  "3-element Yagi")
    ss.band = q("band", "20M", str).upper() if q("band", "20M", str).upper() in BANDS else "20M"
    ss.stack = {1: "Single", 2: "Stack of 2", 3: "Stack of 3"}.get(q("n", 1, int), "Single")
    ss.u = "m / km" if q("u", "ft", str) == "m" else "ft / mi"
    ss.h_ft = q("h", 70.0)  # links always carry feet
    ss.gnd = q("gnd", "Average", str) if q("gnd", "Average", str) in engine.SOIL_TYPES else "Average"
    ss.pins = []

for k, v in ss.pop("pending", {}).items():  # updates from buttons/map, applied before widgets draw
    ss[k] = v

# ------------------------------------------------------------------ sidebar: your station
with st.sidebar:
    st.markdown("### 📡 HFTA Web")
    st.caption("How does the terrain around your tower change where your signal goes?")

    st.segmented_control("Units", ["ft / mi", "m / km"], key="u", label_visibility="collapsed")
    if not ss.get("u"):
        ss.u = "ft / mi"
    metric = ss.u.startswith("m")
    u = "m" if metric else "ft"
    to_ft = FT_PER_M if metric else 1.0

    st.markdown("**Terrain from**")
    src = st.segmented_control("Terrain from", ["Tower location", "Profile file"],
                               default="Tower location", key="src", label_visibility="collapsed")
    src = src or "Tower location"

    if src == "Tower location":
        with st.form("find", border=False):
            query = st.text_input("Find the tower", placeholder="Grid (FN31pk), address, or ZIP",
                                  help="A Maidenhead grid square works anywhere. Addresses and "
                                       "ZIP codes are looked up with OpenStreetMap.")
            if st.form_submit_button("Find", use_container_width=True) and query:
                try:
                    lat, lon, label = places.find(query)
                    ss.pending = {"lat_in": round(lat, 5), "lon_in": round(lon, 5)}
                    ss.found = label
                    st.rerun()
                except ValueError as e:
                    st.error(str(e))
        if ss.get("found"):
            st.caption(f"Found: {ss.found}. Click the map to fine-tune; use the tower base.")
        c1, c2 = st.columns(2)
        c1.number_input("Latitude", -85.0, 85.0, key="lat_in", format="%.5f", step=0.0001)
        c2.number_input("Longitude", -180.0, 180.0, key="lon_in", format="%.5f", step=0.0001)
        lat, lon = ss.lat_in, ss.lon_in

        st.markdown("**Beam heading**")
        st.slider("Beam heading (° true)", 0, 359, key="brg", label_visibility="collapsed")
        brg = ss.brg
        st.caption(f"**{brg}° {places.compass_name(brg)}**. Quick headings from your location:")
        cols = st.columns(2)
        for i, (name, (tlat, tlon)) in enumerate(places.DX_AREAS.items()):
            hdg = round(places.bearing_to(lat, lon, tlat, tlon)) % 360
            if cols[i % 2].button(f"{name} {hdg}°", key=f"dx_{name}", use_container_width=True):
                ss.pending = {"brg": hdg}
                st.rerun()
    else:
        up = st.file_uploader("HFTA .PRO profile", type=["pro", "PRO", "txt"])
        brg = None

    st.markdown("**Antenna**")
    st.selectbox("Antenna", list(ANTENNAS), key="ant", label_visibility="collapsed")
    st.caption("Horizontally polarized. Verticals are planned.")

    st.markdown("**Band**")
    st.segmented_control("Band", list(BANDS), key="band", label_visibility="collapsed")
    if not ss.get("band"):
        ss.band = "20M"
    freq = BANDS[ss.band]

    st.markdown("**Antennas on the tower**")
    st.segmented_control("Antennas on the tower", list(STACKS), key="stack",
                         label_visibility="collapsed")
    if not ss.get("stack"):
        ss.stack = "Single"
    n_stack = STACKS[ss.stack]

    # Height slider in the chosen units; the canonical value is kept in feet.
    hkey = f"h_{u}"
    if ss.get("h_unit") != u:
        ss.pop("h_ft_in", None)
        ss.pop("h_m_in", None)
        ss.h_unit = u
    if hkey + "_in" not in ss:
        ss[hkey + "_in"] = int(round(ss.h_ft / to_ft))
    lo_h, hi_h = (3, 80) if metric else (10, 250)
    ss[hkey + "_in"] = min(max(ss[hkey + "_in"], lo_h), hi_h)
    top = st.slider(f"Height of {'top antenna' if n_stack > 1 else 'antenna'} ({u})",
                    lo_h, hi_h, key=hkey + "_in")
    if top != int(round(ss.h_ft / to_ft)):  # only on a real move, so ft/m switching doesn't drift
        ss.h_ft = top * to_ft

    with st.expander("More settings"):
        st.selectbox("Ground type", list(engine.SOIL_TYPES), key="gnd")
        dist_km = st.select_slider("Terrain distance (km)", DISTANCES_KM, value=4.4,
                                   help="The engine takes 148 terrain points, so beyond 4.4 km "
                                        "the points are spaced more than 30 m apart.")
        low = st.slider("Low angles (°)", 0.0, 35.0, (1.0, 10.0), 0.5)
        high = st.slider("Higher angles (°)", 0.0, 35.0, (10.0, 25.0), 0.5)
        custom = st.text_input(f"Custom heights ({u})", "",
                               help="Overrides the stack, e.g. `40, 80` or `30, 60*` "
                                    "(* = 180° out of phase). Up to 4.")
        move_back = st.number_input(f"Move tower back ({u})", 0.0, 2000.0, 0.0, 10.0,
                                    help="Moves the tower away from the heading onto flat "
                                         "ground at the same base height.")
        diffraction = st.checkbox("Include diffraction", True)

    st.caption("Results update automatically as you change any setting.")

# ------------------------------------------------------------------ antenna heights
if custom.strip():
    try:
        heights_ft, phases = [], []
        for tok in custom.replace(",", " ").split():
            phases.append(-1 if tok.endswith("*") else 1)
            heights_ft.append(float(tok.rstrip("*")) * to_ft)
        if not 1 <= len(heights_ft) <= 4:
            raise ValueError
    except ValueError:
        st.sidebar.error("Custom heights: enter 1 to 4 numbers, e.g. 40, 80")
        st.stop()
else:
    heights_ft = [ss.h_ft * (i + 1) / n_stack for i in range(n_stack)]
    phases = [1] * n_stack

lam_ft = 983.57 / freq
if len(heights_ft) > 1 and min(np.diff(sorted(heights_ft))) < lam_ft / 2:
    st.sidebar.warning(f"Stack spacing is under a half wavelength on {ss.band} "
                       f"({lam_ft / 2 / to_ft:.0f} {u}). Mutual coupling isn't modeled, "
                       f"so treat the result with caution.")

# keep the address bar shareable
qp_state = {"brg": brg, "ant": ANTENNAS[ss.ant], "band": ss.band, "h": round(ss.h_ft),
            "n": n_stack, "gnd": ss.gnd, "u": u}
if src == "Tower location":
    qp_state.update(lat=f"{lat:.5f}", lon=f"{lon:.5f}")
st.query_params.update({k: str(v) for k, v in qp_state.items() if v is not None})


# ------------------------------------------------------------------ data
@st.cache_data(show_spinner=False)
def map_profile(lat, lon, bearing, length_m):
    step = max(30.0, length_m / (engine.MAX_POINTS - 1))
    return terrain.profile(lat, lon, bearing, length_m, step)


@st.cache_data(show_spinner=False)
def run_pattern(dist_ft, hgt_ft, heights_ft, phases, freq, ant, soil, diff, move_ft):
    return engine.pattern(np.array(dist_ft), np.array(hgt_ft), list(heights_ft), list(phases),
                          freq, ant, soil, diff, move_ft)


if src == "Tower location":
    with st.expander("Map: click to move the tower", expanded=not ss.get("map_closed", False)):
        m = folium.Map(location=[lat, lon], zoom_start=13, tiles="OpenTopoMap",
                       attr="OpenTopoMap (CC-BY-SA)")
        folium.Marker([lat, lon], tooltip="Tower").add_to(m)
        end = terrain.destination(lat, lon, brg, dist_km * 1000)
        folium.PolyLine([[lat, lon], list(end)], weight=3, color=RED,
                        tooltip=f"{brg}° {places.compass_name(brg)}").add_to(m)
        out = st_folium(m, height=360, use_container_width=True,
                        returned_objects=["last_clicked"], key="map")
        click = (out or {}).get("last_clicked")
        if click and click != ss.get("last_click_seen"):
            ss.last_click_seen = click
            new = (round(click["lat"], 5), round(click["lng"], 5))
            if new != (round(lat, 5), round(lon, 5)):
                ss.pending = {"lat_in": new[0], "lon_in": new[1]}
                st.rerun()
    try:
        with st.spinner("Reading terrain…"):
            d_m, h_m = map_profile(lat, lon, float(brg), dist_km * 1000)
    except Exception as e:
        st.error(f"Couldn't read terrain here: {e}")
        st.stop()
    where = f"{brg}° {places.compass_name(brg)}"
    terrain_label = "AWS Terrain Tiles"
else:
    if not up:
        st.info("Upload an HFTA .PRO terrain profile to begin.")
        st.stop()
    d_m, h_m = terrain.parse_pro(up.getvalue().decode("utf-8", "replace"))
    where = up.name
    terrain_label = "Profile file"

d_ft, h_ft = tuple(d_m * FT_PER_M), tuple(h_m * FT_PER_M)
ant = ANTENNAS[ss.ant]
args = (tuple(heights_ft), tuple(phases), freq, ant, ss.gnd, diffraction)
gain = run_pattern(d_ft, h_ft, *args, move_back * to_ft)
flat = run_pattern(d_ft, tuple(np.full(len(d_ft), h_ft[0])), *args, 0.0)
angles = engine.ANGLES

# ------------------------------------------------------------------ headline
height_txt = " / ".join(f"{h / to_ft:.0f}" for h in sorted(heights_ft)) + f" {u}"
st.markdown(f"## {ss.ant} · {ss.band} · {height_txt} · {where}")
st.caption(f"Engine: OpenHFTA (HFTA-compatible) · Terrain: {terrain_label} · "
           f"Ground: {ss.gnd.lower()} · {freq} MHz")

pk = int(gain.argmax())
fpk = int(flat.argmax())
d_low = analysis.mean_delta(gain, flat, angles, *low)
d_high = analysis.mean_delta(gain, flat, angles, *high)
slope = analysis.ground_slope(d_m, h_m)


def ang(i):
    return "≥35°" if i == len(angles) - 1 else f"{angles[i]:g}°"


cards = st.columns(4)
with cards[0].container(border=True):
    st.metric("Peak gain", f"{gain[pk]:.1f} dBi")
    st.caption(f"at {ang(pk)} elevation")
with cards[1].container(border=True):
    st.metric("Low angles vs flat", "—" if d_low is None else f"{d_low:+.1f} dB")
    st.caption(f"average over {low[0]:g}–{low[1]:g}°"
               + ("" if d_high is None else f"; {d_high:+.1f} dB over {high[0]:g}–{high[1]:g}°"))
with cards[2].container(border=True):
    st.metric("Flat ground peak", f"{flat[fpk]:.1f} dBi")
    st.caption(f"at {ang(fpk)}, same antenna and height")
with cards[3].container(border=True):
    word = "Rises" if slope > 0.05 else "Falls" if slope < -0.05 else "Flat"
    st.metric("Ground in front", f"{word} {abs(slope):.1f}°" if word != "Flat" else "Flat")
    hz = analysis.horizon_angle(d_m, h_m, max(heights_ft) / FT_PER_M)
    st.caption(f"first {min(1.2, d_m[-1] / 1000):.1f} km of the heading; "
               + (f"terrain blocks the view below {hz:.1f}° from the antenna" if hz > 0
                  else "clear horizon from the antenna"))

tone, text = analysis.verdict(d_low, *low, where if src == "Tower location" else "this profile")
{"good": st.success, "bad": st.error}.get(tone, st.info)(text)

# ------------------------------------------------------------------ terrain profile
dist_div, dist_u = (1000.0, "km") if metric else (1609.344, "mi")
to_disp = 1.0 if metric else FT_PER_M
x = d_m / dist_div
base = h_m[0] * to_disp
rel = h_m * to_disp - base
tower_x = -(move_back * to_ft / FT_PER_M) / dist_div
tops = [h / to_ft for h in heights_ft]
ymin = min(rel.min(), 0) - 0.08 * (np.ptp(rel) + 20)
ymax = max(rel.max(), max(tops)) + 0.15 * (np.ptp(rel) + 20)

tf = go.Figure()
tf.add_scatter(x=x, y=rel, fill="tozeroy", line=dict(color=NAVY, width=2),
               fillcolor="rgba(31,58,104,0.18)", name="Your terrain",
               hovertemplate=f"%{{x:.2f}} {dist_u}: %{{y:+.0f}} {u}<extra></extra>")
tf.add_scatter(x=x, y=rel + base, yaxis="y2", line=dict(width=0), opacity=0,
               showlegend=False, hoverinfo="skip")
tf.add_scatter(x=[tower_x, tower_x], y=[0, max(tops)], mode="lines",
               line=dict(color=RED, width=3), name="Tower", hoverinfo="skip")
tf.add_scatter(x=[tower_x] * len(tops), y=tops, mode="markers", name="Antenna",
               marker=dict(color=RED, symbol="line-ew", size=16, line=dict(width=4, color=RED)),
               hovertemplate=f"%{{y:.0f}} {u} above base<extra></extra>")
tf.add_annotation(x=tower_x, y=max(tops), text=f"{max(tops):.0f} {u} ({max(tops) + base:,.0f} {u} MSL)",
                  showarrow=False, xanchor="left", xshift=8, font=dict(color=RED))
tf.update_layout(
    title="Terrain profile", height=360, margin=dict(t=50, b=10, l=10, r=10), showlegend=False,
    xaxis=dict(title=f"Distance from tower ({dist_u})"),
    yaxis=dict(title=f"Height vs tower base ({u})", range=[ymin, ymax], zeroline=True),
    yaxis2=dict(title=f"Height above sea level ({u})", overlaying="y", side="right",
                range=[ymin + base, ymax + base], showgrid=False, tickformat=",.0f"),
)
st.plotly_chart(tf, use_container_width=True)
spacing = (d_m[1] - d_m[0]) if len(d_m) > 1 else 0
st.caption(f"Ground at the tower: {h_m[0]:,.0f} m / {h_m[0] * FT_PER_M:,.0f} ft. "
           f"Terrain sampled every {spacing:.0f} m to {d_m[-1] / 1000:.1f} km.")

# ------------------------------------------------------------------ elevation pattern
c1, c2 = st.columns([3, 1])
c1.markdown("#### Elevation pattern")
view = c2.segmented_control("View", ["Rectangular", "Polar"], default="Rectangular",
                            key="view", label_visibility="collapsed") or "Rectangular"
nulls = analysis.deep_nulls(gain, angles)
series = [("Your terrain", gain, NAVY, "solid", 3), ("Flat ground", flat, AMBER, "dash", 2)]
series += [(p["label"], p["gain"], PIN_COLORS[i % len(PIN_COLORS)], "dot", 2)
           for i, p in enumerate(ss.pins)]
pf = go.Figure()
if view == "Rectangular":
    pf.add_vrect(x0=low[0], x1=low[1], fillcolor="#2e9e5b", opacity=0.07, line_width=0,
                 annotation_text="low angles", annotation_position="top left")
    for name, g, color, dash, w in series:
        pf.add_scatter(x=angles, y=np.maximum(g, FLOOR_DB), name=name,
                       line=dict(color=color, dash=dash, width=w),
                       hovertemplate="%{x}°: %{y:.1f} dBi<extra>" + name + "</extra>")
    pf.add_scatter(x=[angles[pk]], y=[gain[pk]], mode="markers", name="Peak",
                   marker=dict(color=NAVY, size=10), showlegend=False)
    if nulls:
        pf.add_scatter(x=[a for _, a in nulls], y=[max(g, FLOOR_DB) for g, _ in nulls],
                       mode="markers", name="Deep null",
                       marker=dict(symbol="circle-x-open", size=12, color=NAVY))
    pf.update_layout(xaxis=dict(title="Elevation (takeoff) angle (°)", range=[0, 35.5]),
                     yaxis=dict(title="Gain (dBi)", range=[FLOOR_DB, max(gain.max(), flat.max()) + 2]))
else:
    for name, g, color, dash, w in series:
        pf.add_scatterpolar(theta=angles, r=np.maximum(g, FLOOR_DB), name=name, mode="lines",
                            line=dict(color=color, dash=dash, width=w))
    pf.update_layout(polar=dict(sector=[0, 40],
                                radialaxis=dict(range=[FLOOR_DB, max(gain.max(), flat.max()) + 2],
                                                title="dBi"),
                                angularaxis=dict(rotation=0, direction="counterclockwise")))
pf.update_layout(height=430, margin=dict(t=20, b=10, l=10, r=10),
                 legend=dict(orientation="h", y=-0.2))
st.plotly_chart(pf, use_container_width=True)
st.caption("Solid navy: your terrain. Dashed amber: the same antenna and height over flat "
           f"{ss.gnd.lower()} ground. ⊗ marks a deep null (more than 10 dB below the lobes on "
           "either side). The engine covers 0.25° to 35°.")

c1, c2 = st.columns(2)
with c1:
    st.markdown("#### Main lobes")
    a, b = st.columns(2)
    for col, title, g in ((a, "Your terrain", gain), (b, "Flat ground", flat)):
        col.markdown(f"**{title}**")
        col.markdown("\n".join(
            f"{i + 1}. **{v:.1f} dBi** at {'≥35' if ag >= 35 else f'{ag:g}'}°"
            for i, (v, ag) in enumerate(analysis.lobes(g, angles))))
    st.caption("Each lobe's peak gain and elevation angle, low to high "
               "(lobes within 10 dB of the strongest, separated by a dip of at least 3 dB).")
with c2:
    st.markdown("#### Gain at selected angles")
    pick = [1, 2, 3, 5, 7, 10, 15, 20, 25, 30, 35]
    idx = [int(np.argmin(abs(angles - p))) for p in pick]
    st.dataframe(pd.DataFrame({
        "Elevation": [f"{p}°" for p in pick],
        "Your terrain (dBi)": [round(gain[i], 1) for i in idx],
        "Flat (dBi)": [round(flat[i], 1) for i in idx],
        "Difference (dB)": [round(gain[i] - flat[i], 1) for i in idx],
    }), hide_index=True, use_container_width=True, height=420)

# ------------------------------------------------------------------ compare & extras
with st.expander("Compare setups", expanded=bool(ss.pins)):
    st.caption("Pin the current result, then change the location, height, heading or antenna. "
               "Pinned results stay on the pattern chart as dotted lines.")
    c1, c2 = st.columns([3, 1])
    label = c1.text_input("Label", f"{ss.ant}, {height_txt}, {where}", label_visibility="collapsed")
    if c2.button("📌 Pin this setup", use_container_width=True):
        ss.pins.append({"label": label, "gain": gain.copy()})
        st.rerun()
    for i, p in enumerate(list(ss.pins)):
        c1, c2 = st.columns([5, 1])
        c1.write(f"• {p['label']}: peak {p['gain'].max():.1f} dBi, "
                 f"{analysis.mean_delta(p['gain'], gain, angles, *low):+.1f} dB vs current at "
                 f"{low[0]:g}–{low[1]:g}°")
        if c2.button("Remove", key=f"rm_{i}"):
            ss.pins.pop(i)
            st.rerun()

if src == "Tower location":
    with st.expander("All-around view: every heading at once"):
        st.caption("Sweeps headings around the tower and colors where terrain helps (blue) or "
                   "hurts (red) compared with flat ground, for the current antenna and height.")
        step = st.select_slider("Heading step (°)", [5, 10, 15, 30], 10)
        if st.button("Run sweep"):
            brs = list(range(0, 360, step))
            grid = []
            prog = st.progress(0.0, "Sweeping…")
            for i, b in enumerate(brs):
                dm, hm = map_profile(lat, lon, float(b), dist_km * 1000)
                dft, hft = tuple(dm * FT_PER_M), tuple(hm * FT_PER_M)
                g = run_pattern(dft, hft, *args, move_back * to_ft)
                f = run_pattern(dft, tuple(np.full(len(dft), hft[0])), *args, 0.0)
                grid.append(g - f)
                prog.progress((i + 1) / len(brs), f"Heading {b}°")
            prog.empty()
            ss.sweep = dict(z=np.array(grid).T, brs=brs, title=f"{ss.ant}, {height_txt}, {ss.band}")
        sw = ss.get("sweep")
        if sw:
            lim = min(10.0, float(np.nanpercentile(np.abs(sw["z"]), 98)) or 1.0)
            hm = go.Figure(go.Heatmap(x=sw["brs"], y=angles, z=sw["z"], colorscale="RdBu",
                                      zmin=-lim, zmax=lim, colorbar=dict(title="dB vs flat")))
            hm.add_hrect(y0=low[0], y1=low[1], line=dict(color="black", dash="dot", width=1))
            hm.update_layout(title=sw["title"], height=460, xaxis_title="Heading (°)",
                             yaxis_title="Elevation angle (°)")
            st.plotly_chart(hm, use_container_width=True)

with st.expander("Downloads"):
    c1, c2 = st.columns(2)
    c1.download_button("Pattern (CSV)", pd.DataFrame({
        "elevation_deg": angles, "terrain_dbi": gain.round(2), "flat_dbi": flat.round(2)
    }).to_csv(index=False), "pattern.csv", "text/csv", use_container_width=True)
    c2.download_button("Terrain profile (.PRO for HFTA)", terrain.to_pro(d_m, h_m),
                       f"profile_{brg if brg is not None else 'file'}.PRO",
                       use_container_width=True)

st.caption("Estimates only. Terrain is a single slice along the heading; nearby buildings, "
           "trees, other antennas, feed lines and local ground conditions aren't modeled, and "
           "stacked antennas are assumed fed in phase with no coupling. Engine: "
           "[OpenHFTA](https://github.com/RioDXGroup/openhfta), a reimplementation of N6BV's "
           "HFTA. Terrain: [AWS Terrain Tiles](https://registry.opendata.aws/terrain-tiles/). "
           "Map: OpenTopoMap.")
