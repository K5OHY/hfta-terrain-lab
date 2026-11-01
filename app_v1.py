"""HFTA Web: terrain analysis for horizontally polarized HF antennas.

Run with:  streamlit run app.py
"""

import io
import re
import zipfile

import folium
import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from streamlit_folium import st_folium

import engine
import terrain

FT_PER_M = engine.FT_PER_M
BANDS = {
    "160 m (1.83 MHz)": 1.83, "80 m (3.65 MHz)": 3.65, "40 m (7.1 MHz)": 7.1,
    "30 m (10.1 MHz)": 10.1, "20 m (14.2 MHz)": 14.2, "17 m (18.1 MHz)": 18.1,
    "15 m (21.2 MHz)": 21.2, "12 m (24.9 MHz)": 24.9, "10 m (28.4 MHz)": 28.4,
}
COLORS = ["#2a6fdb", "#e0602b", "#2e9e5b", "#9b4dca", "#c9a227", "#d14d8b"]

st.set_page_config(page_title="HFTA Web", page_icon="📡", layout="wide")

# ---------------------------------------------------------------- state
ss = st.session_state
ss.setdefault("lat_in", 37.8816)
ss.setdefault("lon_in", -121.9142)
if "pending_click" in ss:  # map clicks land here, applied before widgets draw
    ss.lat_in, ss.lon_in = ss.pop("pending_click")


def parse_heights(text, to_ft):
    """'20, 40*' -> ([20, 40] in feet, [1, -1]); '*' means 180 degrees out of phase."""
    heights, phases = [], []
    for tok in re.split(r"[,\s]+", str(text).strip()):
        if not tok:
            continue
        phases.append(-1 if tok.endswith("*") else 1)
        heights.append(float(tok.rstrip("*")) * to_ft)
    if not 1 <= len(heights) <= 4:
        raise ValueError("Enter 1 to 4 heights")
    return heights, phases


def parse_bearings(text):
    return [float(b) % 360 for b in re.split(r"[,\s]+", text.strip()) if b]


@st.cache_data(show_spinner=False)
def map_profile(lat, lon, bearing):
    return terrain.profile(lat, lon, bearing)


@st.cache_data(show_spinner=False)
def run_pattern(dist_ft, hgt_ft, heights_ft, phases, freq, ant, soil, diff, move_ft):
    return engine.pattern(np.array(dist_ft), np.array(hgt_ft), heights_ft, phases,
                          freq, ant, soil, diff, move_ft)


# ---------------------------------------------------------------- sidebar
with st.sidebar:
    st.title("📡 HFTA Web")
    st.caption("How does the terrain around your antenna change its elevation "
               "pattern? Horizontally polarized dipoles, Yagis and stacks.")

    units = st.radio("Units", ["feet", "meters"], horizontal=True)
    to_ft = 1.0 if units == "feet" else FT_PER_M
    u = "ft" if units == "feet" else "m"

    band = st.selectbox("Band", list(BANDS) + ["Other"], index=4)
    freq = BANDS.get(band) or st.number_input("Frequency (MHz)", 1.8, 30.0, 14.2, 0.1)

    soil = st.selectbox("Ground", list(engine.SOIL_TYPES), index=3)
    diffraction = st.checkbox("Include diffraction", True,
                              help="HFTA's default. Turn off only to compare.")
    compare_flat = st.checkbox("Compare with flat ground", True)
    lo, hi = st.slider("Elevation angles you care about (°)", 0.0, 35.0, (3.0, 12.0), 0.5,
                       help="Used for the 'average gain' score. Pick the range typical "
                            "for your band and target area.")

    st.divider()
    source = st.radio("Terrain", ["From the map", "Upload .PRO files"])

# ---------------------------------------------------------------- location & bearings
profiles = {}  # name -> (dist_m, height_m)
if source == "From the map":
    c1, c2 = st.columns([3, 2])
    with c2:
        st.subheader("1. Location")
        st.caption("Click the map or type coordinates.")
        lat = st.number_input("Latitude", -85.0, 85.0, key="lat_in", format="%.5f")
        lon = st.number_input("Longitude", -180.0, 180.0, key="lon_in", format="%.5f")
        bearings_text = st.text_input("Bearings to analyze (°)", "0, 45, 90, 135, 180, 225, 270, 315",
                                      help="Comma separated, degrees true.")
        try:
            bearings = parse_bearings(bearings_text)
        except ValueError:
            st.error("Bearings must be numbers, e.g. 30, 60, 300")
            bearings = []
        try:
            st.metric("Ground elevation here", f"{terrain.elevation(lat, lon) * (FT_PER_M if u == 'ft' else 1):,.0f} {u}")
        except Exception as e:  # network, bad tile
            st.warning(f"Could not read elevation: {e}")
    with c1:
        m = folium.Map(location=[lat, lon], zoom_start=13, tiles="OpenTopoMap",
                       attr="OpenTopoMap (CC-BY-SA)")
        folium.Marker([lat, lon], tooltip="Antenna").add_to(m)
        for b in bearings:
            end = terrain.destination(lat, lon, b, 4410)
            folium.PolyLine([[lat, lon], list(end)], weight=2, color="#c0392b",
                            tooltip=f"{b:g}°").add_to(m)
        out = st_folium(m, height=420, use_container_width=True,
                        returned_objects=["last_clicked"], key="map")
        click = (out or {}).get("last_clicked")
        if click and (round(click["lat"], 5), round(click["lng"], 5)) != (round(lat, 5), round(lon, 5)):
            if click != ss.get("last_click_seen"):
                ss.last_click_seen = click
                ss.pending_click = (round(click["lat"], 5), round(click["lng"], 5))
                st.rerun()
else:
    st.subheader("1. Terrain profiles")
    files = st.file_uploader("HFTA .PRO files (one per bearing)", type=["pro", "PRO", "txt"],
                             accept_multiple_files=True)
    for f in files or []:
        try:
            profiles[f.name] = terrain.parse_pro(f.getvalue().decode("utf-8", "replace"))
        except Exception as e:
            st.error(f"{f.name}: {e}")

# ---------------------------------------------------------------- antennas
st.subheader("2. Antennas to compare")
st.caption(f"Heights in {u} above the ground at the tower. Up to 4 heights make a stack; "
           f"add * for 180° out of phase (e.g. `30, 60*`). 'Move back' shifts the tower "
           f"away from the direction of the bearing onto flat ground.")
default_cfg = pd.DataFrame([
    {"Use": True, "Name": "3-el low", "Antenna": "3-el Yagi", "Heights": "50" if u == "ft" else "15", "Move back": 0.0},
    {"Use": True, "Name": "3-el high", "Antenna": "3-el Yagi", "Heights": "100" if u == "ft" else "30", "Move back": 0.0},
    {"Use": True, "Name": "2 x 3-el stack", "Antenna": "3-el Yagi", "Heights": "50, 100" if u == "ft" else "15, 30", "Move back": 0.0},
    {"Use": False, "Name": "Dipole", "Antenna": "Dipole", "Heights": "40" if u == "ft" else "12", "Move back": 0.0},
])
if ss.get("cfg_units") != u:
    ss.cfg_units = u
    ss.cfg_df = default_cfg
cfg = st.data_editor(
    ss.cfg_df, num_rows="dynamic", use_container_width=True, hide_index=True,
    key=f"cfg_{u}",
    column_config={
        "Use": st.column_config.CheckboxColumn(width="small"),
        "Antenna": st.column_config.SelectboxColumn(options=list(engine.ANTENNA_TYPES), required=True),
        "Heights": st.column_config.TextColumn(help="e.g. 60  or  40, 80  or  30, 60*"),
        "Move back": st.column_config.NumberColumn(f"Move back ({u})", min_value=0.0, step=10.0),
    },
)

antennas, bad = [], []
for i, row in cfg.iterrows():
    if not row.get("Use") or not row.get("Antenna"):
        continue
    try:
        h, p = parse_heights(row["Heights"], to_ft)
        antennas.append(dict(name=row["Name"] or f"Antenna {i + 1}", ant=row["Antenna"],
                             heights_ft=h, phases=p, move_ft=float(row["Move back"] or 0) * to_ft,
                             label=row["Heights"]))
    except Exception as e:
        bad.append(f"{row['Name']}: {e}")
for b in bad:
    st.error(b)

# ---------------------------------------------------------------- run
st.subheader("3. Results")
run = st.button("Analyze", type="primary", disabled=not antennas)

if run:
    if source == "From the map":
        with st.spinner("Fetching terrain…"):
            profiles = {f"{b:g}°": map_profile(lat, lon, b) for b in bearings}
    results = {}
    with st.spinner("Computing patterns…"):
        for pname, (d_m, h_m) in profiles.items():
            d_ft, h_ft = tuple(d_m * FT_PER_M), tuple(h_m * FT_PER_M)
            flat_h = tuple(np.full(len(d_ft), h_ft[0]))
            rows = []
            for a in antennas:
                args = (tuple(a["heights_ft"]), tuple(a["phases"]), freq, a["ant"], soil, diffraction)
                g = run_pattern(d_ft, h_ft, *args, a["move_ft"])
                f = run_pattern(d_ft, flat_h, *args, 0.0) if compare_flat else None
                rows.append(dict(a, gain=g, flat=f))
            results[pname] = dict(d_m=d_m, h_m=h_m, rows=rows)
    ss.results = dict(results=results, freq=freq, units=u, lo=lo, hi=hi)

res = ss.get("results")
if not res:
    st.info("Pick a location, bearings and antennas, then press **Analyze**.")
    st.stop()

angles = engine.ANGLES
band_mask = (angles >= lo) & (angles <= hi)
to_disp = 1.0 if u == "m" else FT_PER_M

# summary table across all bearings
summary = []
for pname, r in res["results"].items():
    for row in r["rows"]:
        g = row["gain"]
        rec = {"Bearing": pname, "Antenna": row["name"],
               "Peak (dBi)": round(g.max(), 1), "Peak angle (°)": angles[g.argmax()],
               f"Avg {lo:g}–{hi:g}° (dBi)": round(g[band_mask].mean(), 1) if band_mask.any() else None}
        if row["flat"] is not None and band_mask.any():
            rec["vs flat (dB)"] = round(g[band_mask].mean() - row["flat"][band_mask].mean(), 1)
        summary.append(rec)
summary = pd.DataFrame(summary)

tab_names = list(res["results"]) + ["Summary", "All around"]
tabs = st.tabs(tab_names)

for tab, (pname, r) in zip(tabs, res["results"].items()):
    with tab:
        c1, c2 = st.columns([3, 2])
        fig = go.Figure()
        for i, row in enumerate(r["rows"]):
            color = COLORS[i % len(COLORS)]
            fig.add_scatter(x=angles, y=row["gain"], name=row["name"], line=dict(color=color, width=2.5))
            if row["flat"] is not None:
                fig.add_scatter(x=angles, y=row["flat"], name=f"{row['name']} (flat)",
                                line=dict(color=color, width=1.5, dash="dot"))
        fig.add_vrect(x0=lo, x1=hi, fillcolor="gray", opacity=0.08, line_width=0)
        fig.update_layout(title=f"Elevation pattern toward {pname}", height=420,
                          xaxis_title="Elevation angle (°)", yaxis_title="Gain (dBi)",
                          legend=dict(orientation="h", y=-0.2), margin=dict(t=50, b=10))
        fig.update_yaxes(range=[max(-10, min(row["gain"].min() for row in r["rows"])), None])
        c1.plotly_chart(fig, use_container_width=True)

        tf = go.Figure()
        d, h = r["d_m"] * to_disp, r["h_m"] * to_disp
        tf.add_scatter(x=d, y=h, fill="tozeroy", line=dict(color="#8a6d3b"), name="Terrain",
                       fillcolor="rgba(138,109,59,0.25)")
        for i, row in enumerate(r["rows"]):
            x = -row["move_ft"] / FT_PER_M * to_disp
            ys = [h[0] + hf / FT_PER_M * to_disp for hf in row["heights_ft"]]
            tf.add_scatter(x=[x] * len(ys), y=ys, mode="markers", name=row["name"],
                           marker=dict(color=COLORS[i % len(COLORS)], size=9, symbol="line-ew-open",
                                       line=dict(width=3)))
        tf.update_layout(title="Terrain profile", height=420, showlegend=False,
                         xaxis_title=f"Distance ({u})", yaxis_title=f"Height ({u})",
                         margin=dict(t=50, b=10))
        tf.update_yaxes(range=[h.min() - 0.05 * (np.ptp(h) + 10), h.max() + 0.25 * (np.ptp(h) + 30)])
        c2.plotly_chart(tf, use_container_width=True)
        st.dataframe(summary[summary.Bearing == pname].drop(columns="Bearing"),
                     hide_index=True, use_container_width=True)

with tabs[len(res["results"])]:
    st.dataframe(summary, hide_index=True, use_container_width=True)
    long = []
    for pname, r in res["results"].items():
        for row in r["rows"]:
            for a, g, f in zip(angles, row["gain"], row["flat"] if row["flat"] is not None else [None] * 140):
                long.append({"bearing": pname, "antenna": row["name"], "elevation_deg": a,
                             "gain_dbi": round(g, 2), "flat_gain_dbi": None if f is None else round(f, 2)})
    st.download_button("Download patterns (CSV)", pd.DataFrame(long).to_csv(index=False),
                       "hfta_patterns.csv", "text/csv")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for pname, r in res["results"].items():
            z.writestr(f"profile_{pname.replace('°', '')}.PRO", terrain.to_pro(r["d_m"], r["h_m"]))
    st.download_button("Download terrain profiles (.PRO, for HFTA)", buf.getvalue(), "profiles.zip")

with tabs[-1]:
    if source != "From the map":
        st.info("The all-around view needs a map location.")
    else:
        st.caption("Sweeps every bearing around the antenna and shows where terrain helps "
                   "(blue) or hurts (red) compared with flat ground.")
        c1, c2 = st.columns(2)
        pick = c1.selectbox("Antenna", [a["name"] for a in antennas]) if antennas else None
        step = c2.select_slider("Bearing step (°)", [5, 10, 15, 30], 10)
        if pick and st.button("Run all-around sweep"):
            a = next(a for a in antennas if a["name"] == pick)
            args = (tuple(a["heights_ft"]), tuple(a["phases"]), freq, a["ant"], soil, diffraction)
            brs = list(range(0, 360, step))
            grid = []
            prog = st.progress(0.0, "Sweeping…")
            for i, b in enumerate(brs):
                d_m, h_m = map_profile(lat, lon, float(b))
                d_ft, h_ft = tuple(d_m * FT_PER_M), tuple(h_m * FT_PER_M)
                g = run_pattern(d_ft, h_ft, *args, a["move_ft"])
                f = run_pattern(d_ft, tuple(np.full(len(d_ft), h_ft[0])), *args, 0.0)
                grid.append(g - f)
                prog.progress((i + 1) / len(brs), f"Bearing {b}°")
            prog.empty()
            ss.sweep = dict(z=np.array(grid).T, brs=brs, name=pick)
        sw = ss.get("sweep")
        if sw:
            lim = float(np.nanpercentile(np.abs(sw["z"]), 98)) or 1.0
            hm = go.Figure(go.Heatmap(x=sw["brs"], y=angles, z=sw["z"], colorscale="RdBu",
                                      zmin=-lim, zmax=lim, colorbar=dict(title="dB vs flat")))
            hm.add_hrect(y0=lo, y1=hi, line=dict(color="black", dash="dot", width=1))
            hm.update_layout(title=f"{sw['name']}: terrain gain vs flat ground", height=480,
                             xaxis_title="Bearing (°)", yaxis_title="Elevation angle (°)")
            st.plotly_chart(hm, use_container_width=True)

st.caption("Engine: [OpenHFTA](https://github.com/RioDXGroup/openhfta), a faithful "
           "reimplementation of N6BV's HFTA. Terrain: AWS Terrain Tiles. Horizontal "
           "polarization only; 0.25–35° elevation; one terrain slice per bearing.")
