# HFTA Terrain Lab: accuracy, data, features and FarField Lab beta review

**Reviewed 1 November 2026.** This review covers the current laptop files, including Claude's later fixes. The application and FarField Lab were not modified. Audit scripts, source-page snapshots and results are in this directory. Conclusions distinguish code inspection, experiments performed here, published descriptions and work still needed.

## Decision

**Improve the numerical evidence and terrain pipeline before integrating the tool into FarField Lab's public beta.** The application already has a useful interface and a plausible HFTA-derived foundation. It is not yet demonstrated to be as accurate as original HFTA, JK ALHP or a full-wave reference solver. Eleven passing regression tests do not establish that equivalence.

The most valuable next release is a trustworthy, easy-to-understand horizontal-antenna planning tool. Keep verticals behind their existing experimental flag. Offer the full-angle continuation as an explicit research option rather than treating a smoother curve as validation. Retain Claude's changes; add separately identified core-range and full-range peaks instead of choosing one interpretation silently.

## 1. What the program actually does

The active app is FastAPI plus a standalone HTML/JavaScript interface, not the older Streamlit `app.py`.

1. Resolve a location from a grid, address, ZIP or map pin, or read an uploaded profile.
2. Construct a single terrain cross-section along a heading. The usual requested distance is 4.4 km. Its current 30 m spacing actually ends at 4.410 km.
3. For US locations, sample a cached one-arc-second output grid exported from USGS's dynamic 3DEP service. Otherwise, or on failure, use AWS Terrain Tiles.
4. Pass at most 148 terrain points, antenna heights, phases, frequency and soil constants to a compiled OpenHFTA library.
5. Preserve that library's output through 34.5°. Replace its last two bins and continue to 90° with a separate local-plane reflection model.
6. Calculate peaks, lobes, nulls, terrain slope, a sampled terrain horizon and mean differences over angle windows. Render a polar or rectangular pattern, terrain profile, tables and an optional azimuth sweep.

Current capabilities include seven generic horizontal models (dipole and 2/3/4/5/6/8-element Yagis), ten band presets from 160m to 10m, one to four antennas, in-phase or 180° feeding through custom heights, eight soil presets, a synthetic tower setback, map layers, curve pinning, share links and CSV/.PRO exports. Four experimental vertical models exist but **are hidden by default unless `ENABLE_VERTICALS=1`**.

Important boundaries:

- A generic element count is not a particular commercial antenna. There is no measured-pattern catalog, antenna geometry solver, impedance/SWR calculation or radial model in the active app.
- Azimuth selects a terrain slice. The sweep is not a measured 3D antenna pattern or an ionospheric coverage map.
- The band buttons use fixed frequencies: for example, 20m is 14.2 MHz. Exact frequency is not an input. Comparisons must match frequency, not merely the band name.
- No arrival-angle distribution, propagation-weighted score, height optimizer, VOACAP forecast, PDF report or durable multi-setup project is exposed by the active server. The bundled OpenHFTA CLI already contains .PRN parsing and FOM code that the web app does not call.

## 2. Original HFTA: the reference we should preserve

N6BV's manual describes a forward, single-azimuth terrain model for horizontal antennas, generic Yagis/dipoles and stacks, soil/reflection/diffraction controls, terrain overlays and tower setback. Its usual displayed range is 1–34°, at quarter-degree increments. It also combines antenna response with elevation-angle statistics and exports OUT.PRN for VOACAP-related use. [S1]

The author estimated practical trust at roughly **±3 dB**, noted limited physical validation and recommended checking adjacent antenna heights for ray-tracing artifacts. That is an engineering judgment about HFTA—not a measured error bound for our application. [S1]

This implies two different goals: reproduce legacy results for compatibility, and assess physical accuracy with independent references. Those goals can diverge. Changing legacy behavior may improve a physical approximation but must not be advertised as unchanged HFTA.

## 3. Comparison with other tools

The competitor columns below describe published functionality, not an independent validation of their numerical claims.

| Capability | Our current app | Original HFTA [S1] | JK ALHP [S3] | HFTA-X [S4] | K6TU TERA [S5–S7] |
|---|---|---|---|---|---|
| Primary role | Accessible terrain planning | Terrain assessment | Integrated antenna/terrain planning | Browser HFTA-style planning | Newer terrain solver |
| Terrain generation | USGS output grid; AWS fallback | Imported profiles | USGS/Copernicus | SRTM, about 30 m | USGS; GEDTM30 internationally |
| Antennas | Generic horizontal; verticals experimental/off | Generic horizontal | Mainly JK designs; **also a generic dipole now** | Generic dipole/Yagis and stacks | Both polarizations advertised |
| Complete 90° response | Hybrid, experimental above 34.5° | No | Advertised | Not established in this review | Range not independently checked |
| Stacks | Up to four; no coupling | Yes | Two to four, restrictions | Up to four | Verify specific configuration support |
| Arrival angles/FOM | Missing in web app | Yes | VOACAP-derived arrival-angle views | .PRN FOM and VOACAP | Not established here |
| Height optimization | Missing | Manual comparisons | Interactive comparisons | Advertised optimizer | Not established here |
| Projects/reports | Session pins; CSV/.PRO | Files/printing | Share/compare workflow | Browser projects; PDF/CSV/.PRO/OUT.PRN | Verify export details |
| Accuracy evidence available here | Consistency tests and this audit | Manual caveats | Method description | Author claims eight manual FOM cases within tenths of a dB | Author describes analytic and published-reference checks |

JK's current public explanation says it starts from model-specific free-space patterns, evaluates quarter-degree angles through 90°, and supplies precomputed VOACAP arrival-angle information. Its generic dipole is a possible comparison target; a JK Mid-Tri is not equivalent to our generic Yagi. Its interface and explanations are useful references, but matching its output by adjusting constants would not validate our model. [S3]

HFTA-X advertises .PRN statistics, height/stack optimization, saved projects and exports. Its author reports reproducing eight published manual FOM cases with matching rankings and differences of a few tenths of a dB. That is a useful benchmark to reproduce ourselves, not independent proof we have checked. [S4]

TERA's June introduction describes ray tracing with both polarizations. Its August update adds a terrain Method-of-Moments solver and reports comparisons with analytic problems and published Cedar Valley cases. The antenna is an illuminating source, not jointly solved with the terrain. Its September announcement changes international terrain to GEDTM30. These are author-reported capabilities; we did not run TERA or reproduce those comparisons. [S5–S7]

**NEC/4nec2 is complementary.** It provides wire-geometry, impedance, current/coupling, ground and convergence tools, plus propagation-pattern exports. Use it for antenna-model benchmarks and free-space pattern generation, not as an automatic substitute for arbitrary-terrain modeling. [S8]

## 4. Accuracy: what is established and what is not

| Layer | Current evidence | Judgment |
|---|---|---|
| Front-end/backend consistency | Regression checks, live UI inspection, source review | A useful baseline; not physics validation |
| OpenHFTA wrapper | Core-range output preserved; coherent stack normalization checks | Reasonable integration, with a point-budget bug identified below |
| Legacy compatibility | Upstream differential harness exists; original DLLs absent here | **Not independently established for this installed binary** |
| High-angle continuation | Flat-plane algebra and smoothness tests | Experimental; smoothness does not establish terrain accuracy |
| Verticals | Agreement with the same ray model's flat-ground formula | Experimental; not independently validated with realistic radial/ground systems |
| DEM/profile | Working USGS access and a controlled pipeline comparison | Meaningful data sensitivity; no local surveyed ground truth |
| Actual received signal | No controlled terrain-specific measurement benchmark here | No certified prediction error or contact-success probability |

The installed DLL SHA-256 is `d8273f231c1c3234c6219c38a021077c60870704ecc79e9373e9b68e6e6ffc84`. The wrapper supports shared libraries on other platforms, but a Windows DLL is not a Linux deployment artifact.

OpenHFTA's upstream workflow can fetch private reference DLLs when its test-data key is available. Without that key, those differential tests are skipped. A successful build or green workflow alone therefore does not show that an original-binary comparison ran. The local reference DLLs `YTWCore.dll` and `DFORRT.DLL` were not present. [S2; local `openhfta/Makefile` and test harness]

### Checks performed in this audit

All **11 existing tests passed**. Additional probes are reproducible in `run_audit.py`, `sensitivity_probe.py` and `usgs_profile_probe.py`. Results are in the corresponding JSON files.

The separate bundled OpenHFTA CLI unit suite was also attempted, but could not import because Matplotlib is absent from this environment (`upstream-unit-results.txt`). It is **not counted as passing or as a numerical failure**. Add an isolated test-dependency environment when running that suite. The active web calculation path and its 11 tests do not require Matplotlib.

- The mathematical, equal-power stack normalization test gives +3.0103 dB for two identical co-located sources and +6.0206 dB for four, with maximum errors below 0.000002 dB. This deliberately artificial test checks arithmetic, not physical antenna coupling.
- Moving an otherwise flat profile's absolute altitude between 0 and 3000 m changes the core by at most about 0.042 dB in the tested case. This is a small numerical sensitivity, not an accuracy guarantee.
- The two first core bins are explicitly forced to −30 dB. They are not independent physical predictions at 0.25° and 0.5°.
- The core uses a five-point magnitude smoothing window. Its high-end output runs out of populated samples; the tail drops in the flat-ground probe (7.292 dBi at 34.5°, 6.378 at 34.75°, 5.362 at 35°). This supports an edge-handling concern. It does not validate the substitute continuation.
- Flat terrain and its flat reference agree, including the experimental vertical calculations. This checks internal agreement; both paths still share formulas and assumptions.

## 5. Findings that should drive the next release

### P0: preserve important terrain features

`terrain.py:209–235` reduces long uploads to 148 uniformly spaced, interpolated samples. A deliberately narrow synthetic ridge at 107 m, rising from 100 to 130 m, disappears completely when 4401 samples are reduced. For a 35 ft antenna, the sampled horizon changes from **10.24° to −0.14°**.

This is a stress test of data preservation, not an electromagnetic validation case. It establishes that a valid input feature can be lost before any solver sees it.

**Change:** retain a dense source profile, create a separate engine profile with an explicit error budget, and preserve significant peaks, slope breaks and horizon constraints. Display/export both representations. Warn when 148 points cannot represent the terrain adequately. Test slope/reflection fidelity too: preserving only the highest horizon is insufficient.

### P0: repair the tower-setback point budget

`engine.py:83–94` inserts a new point for setback and then truncates to 148. With an already full profile and 100 ft setback, the final supplied distance is 14437.49 ft instead of 14535.70 ft. The terminal terrain feature is dropped. The experimental continuation receives a different-length moved profile, so the two methods can also diverge in representation.

**Change:** budget the additional point before conversion, preserve the terminal point, and give both methods the same transformed profile. Add a regression where the last point contains a distant obstruction.

### P0: establish a compatibility mode and independent fixtures

Keep a clearly defined original/core-range output alongside an optional full-angle estimate. Report **core peak** and **full-range estimated peak** separately when they differ. The current flagged full-range peak is better than an unmarked one, but an estimate should not silently set the lobe-filter threshold or dominate every comparison.

Build fixtures from authorized original-HFTA runs, published examples with matching input files, analytic reflection cases and an independently configured solver. Pin the core source, binary hash, compiler flags and environment. Source inspection shows the upstream port deliberately preserves compiler-sensitive legacy behavior; an ordinary compiler upgrade is a numerical change, not merely packaging.

### P0: distinguish the summary metrics

`analysis.py:64` averages differences in dB equally over selected angles. That is a legitimate **mean dB difference**, not the same statistic as an average-power ratio and not a path-weighted FOM.

For the audit's two-ridge example, over 1–10°:

- current mean-dB difference: **−2.83 dB**;
- ratio of mean linear gains over that same window: **−0.21 dB**.

Neither is a measurement of received signal, and neither uses arrival-angle probabilities. Deep nulls explain much of the difference. Name the statistic precisely, offer both views where useful, and implement a separately verified propagation-weighted score. The bundled CLI uses linear-power weighting for its FOM; verify the exact convention against original fixtures rather than relying on prose descriptions alone.

### P0: align documentation, flags and scope

The current server searches the full 90° range and flags experimental peaks. A sentence in the page's methodology still says horizontal headline peaks use only the original range, and ACCURACY.md's verification description retains an older separation claim. Fix those contradictions. Also replace unqualified source comments such as the high-angle model "does well" with a description of tested limits.

The 160m preset works computationally but is outside the roughly 3–30 MHz scope described in the bundled core theory. Include it explicitly in independent tests before claiming coverage accuracy there.

### P1: upgrade the terrain pipeline, not just the source label

USGS is already a strong source. The application currently exports a coarse geographic raster and bilinearly samples it again. Higher-detail information available from the service can be lost by this pipeline.

Controlled test: 32.23338, −101.48916; generic dipole at 35 ft; 14.2 MHz; Average soil; identical 30 m profile stations. The direct service request used bilinear interpolation too. It returned raster ID 107411 and a reported resolution value of 1.

| Heading | Pipeline | Core peak | Gain at 3° | First-km slope |
|---|---|---|---|---|
| 38° | Current one-arc-second grid | 13.60 dBi at 2.0° | 11.58 dBi | −3.41° |
| 38° | Direct USGS point sampling | 11.06 dBi at 5.0° | 10.42 dBi | −3.55° |
| 152° | Current one-arc-second grid | 7.93 dBi at 2.5° | 7.68 dBi | −2.47° |
| 152° | Direct USGS point sampling | 7.76 dBi at 23.0° | 3.03 dBi | −2.50° |

The tower-ground sample differs by 2.60 m. Maximum point differences are 7.24 m along 38° and 2.91 m along 152°. The 152° gain at 3° moves by **4.65 dB**, even though the average slope changes very little. These are pipeline differences, not measured errors. Direct samples are not automatically surveyed truth; this result needs replication at other terrain types and with source metadata controlled.

Recommended pipeline:

1. Acquire native-resolution bare-earth data where available, especially around the antenna and near reflection/horizon features. Evaluate 10 m baseline and 1 m local coverage; do not fetch an unnecessarily enormous area at 1 m.
2. Prefer cached raster windows/COGs for repeated bearings. Direct point queries are useful as a validation/reference path; these two profile requests took roughly 7–14 seconds after service caching, so they are not automatically a fast sweep implementation.
3. Preserve dense data separately from the solver's point budget. More source pixels are wasted if the next step blindly resamples them away.
4. Record product/raster ID, native resolution, output resolution, interpolation, datum, retrieval date, bounds, profile spacing, reduction method and fallback reason. "USGS" alone is not enough provenance.
5. Make cache writes atomic, validate stored arrays, version the cache by provider/product/processing rules, and allow refresh. Current cache files have no data-version/expiry metadata.
6. Bound network deadlines. Five attempts with two 60-second request timeouts per attempt plus backoff can keep a request alive for many minutes. A fresh 1/3-arc-second export also returned HTTP 502 during this audit, confirming that fallback/retry behavior needs testing.

USGS reports about 0.82 m RMSE for the conterminous-US 1/3-arc-second seamless product in its cited assessment, and about 0.53 m for the assessed dynamic service. Those are dataset-level figures with substantial geographic variation, not a guarantee for this site or for our resampling. [S9]

For international coverage, compare the existing AWS baseline with versioned bare-earth alternatives such as GEDTM30, and with Copernicus where appropriate. Do not declare one globally best. Copernicus is a surface model; vegetation/buildings can matter. GEDTM30 release metadata and uncertainty layers should be reviewed, including the distinction between older 120 m assets and newer 30 m products. Keep known-provider fallbacks and attribution. [S7, S10–S12]

### P1: show stability rather than false precision

The cached Texas profile at 38° gives peak angles of 2.5°, 2.0° and 5.5° for heights 34, 35 and 36 ft. At 152°, changing spacing from 30 m to 29.932 m changes the 35 ft antenna's gain at 3° from 7.68 to 0.38 dBi. Multiple lobes, profile thinning and ray-bin sensitivity can all contribute; these are not stable site-design conclusions yet.

Add a "Check stability" action that varies height, horizontal position and profile resolution in physically meaningful ways. Show a sensitivity envelope and whether the recommended setup changes. Do not label it a 95% confidence interval until its uncertainty model has been calibrated. Independent random noise on every DEM pixel is not a realistic terrain-error model.

### P1: keep the experimental models bounded

The high-angle continuation fits a ground plane around an estimated reflection point using a minimum 45 m window, applies typical rather than measured Yagi beamwidths, and offsets the result to join the core. It does not run the core's full diffraction paths. Its direct/reflected field does not inspect every remote obstruction. Extending a fitted plane behind the tower is not a measurement of terrain behind the tower. Acquire that terrain if a model needs it.

The vertical model discretizes an assumed current distribution into 24 sources, uses heuristic reflection weights and normalizes against a perfect-ground power reference. It omits actual radial systems and input-power/ground-loss behavior. In `rays.field`, disabling diffraction also removes direct-ray attenuation rather than separately enforcing geometric shadowing. Keep these models off in the initial public beta unless separately qualified.

## 6. Features that would improve decisions most

**First: target-aware comparisons.** Import compatible elevation-angle statistics, retain their source/path/band/time assumptions, and calculate a tested FOM. Later add fresh VOACAP workflows rather than presenting a climatological arrival-angle distribution as live conditions. OH6BG's EAA documentation explains how VOACAP output can produce HFTA-compatible angle-statistic files. [S13]

**Second: meaningful optimization.** Compare a practical height range and two-high stacks against a selected objective: an angle window or a path-weighted score. Include stability and setup constraints. An optimizer should not reward an isolated numerical spike or pretend a tenth of a foot is a useful installation decision.

**Third: better antenna inputs.** Add a documented free-space pattern import/catalog, with frequency, geometry/model identity, polarization, orientation, power normalization and phase-reference conventions. Arbitrary patterns require integration into the ray calculation, not a scalar dB correction applied afterward. Do not feed an already-ground-modified NEC curve through terrain reflection a second time. Mutual coupling in a complete stack needs its own modeling treatment.

**Fourth: reproducible projects.** Save multiple named setups with their exact inputs, raw/reduced terrain, data provenance, model version and curves. Allow a project export/import and a comparison report. A share link that re-downloads current DEM data is not a frozen numerical result.

Useful smaller additions: exact-MHz input; named site/portable locations; sector-width analysis instead of a single region-centroid bearing; OUT.PRN-compatible export; linked terrain/pattern cursors; clear limits on sampled horizons. A clear view in a 4.4 km profile does not establish an unobstructed distant horizon.

## 7. Appearance and usability: improve meaning before decoration

The current interface is already cleaner than classic HFTA. Its main weakness is information order: on desktop a separately scrolling station panel puts antenna/height below a large map; on a phone the setup controls precede most results. A peak card and warning prose occupy more attention than the decision the user came to make.

Suggested FarField beta layout:

```text
FarField Lab / Terrain analysis                      Saved project · Export
Site [map / precise pin]   Antenna [model]   Band + MHz   Height / stack
Question: [Compare heights] [Compare antennas] [Explore a direction]

Modeled benefit at target angles | Core peak | Stability | Terrain source

[Pattern: low-angle / full-angle view]     [Terrain: linked cursor]
Terrain vs flat, fixed comparison scale; experimental range opt-in

[Saved setups and differences] [Arrival angles] [All headings] [Details]
```

- Use FarField Lab's existing branding and light/dark theme. The current hard-coded cream/green page should not look like a different product pasted into the sidebar.
- Put antenna, band, height and direction together; collapse map/coordinate detail after a site is chosen. On phones, keep a compact setup summary and an obvious route back to settings.
- Prefer a precise explanation such as "Modeled mean difference over 1–10°" to a generic claim that a station will be louder. State when a score is propagation-weighted.
- Default to the useful low-angle detail, while keeping a full-quarter polar view available. Show uncalculated/experimental regions honestly; do not invent confidence to fill the plot.
- Label the rectangular −15 dBi plotting floor. The present clip hides deeper null geometry although readouts retain lower values. Let users choose a suitable floor.
- Pins are dotted lines too, so "dotted = experimental" becomes ambiguous when comparing. Use separate symbols/range shading and method labels per saved curve.
- Keep absolute dBi and relative-to-peak scaling clearly distinct. Pinning a stronger setup currently rescales the polar reference and can make an unchanged curve look smaller.
- Move detailed assumptions into an accessible drawer, but retain a concise method/data/stability badge near results. Use accessible contrast, keyboard controls and useful touch targets.
- Avoid multiple authoritative-looking peaks without their scope. The current full-range peak, core-range response and inferred DX utility are different questions.

## 8. FarField Lab beta integration

Reviewed beta commit: `574d39fd08e6475869ecec27167f400842bd282d`. It already separates pages under `views/` and uses `st.navigation` in `web.py`. Its reviewed requirements do not contain the terrain engine, plotting/service additions or a Linux build definition. [S14]

Recommended integration:

1. Extract a `terrain_lab` calculation package with typed requests/results, independent of FastAPI, browser state and Streamlit. Keep the existing FastAPI app as a thin development adapter if useful.
2. Add `views/terrain_view.py` to **beta only**. Prefer native Streamlit controls and an interactive plot/map component where needed; preserve chart behavior rather than blindly embedding the entire laptop app.
3. Share units, band and a station-location suggestion. **Require confirmation of the actual antenna pin:** a callsign address or grid center can be kilometers from the tower and is inadequate for close-in terrain.
4. Build/test the numerical shared library for Linux in a reproducible environment. Compare its output with the reviewed Windows binary on fixed fixtures. Pin compatible Python/NumPy/plotting dependencies.
5. Preserve serialization of the Fortran core: it uses global COMMON state. Do not remove its lock when adding Streamlit caching. Consider bounded worker processes if sweeps become slow.
6. Cache shared immutable DEM data; keep private project/session state separate. Bound disk/memory caches, request duration, sweep concurrency and retry budgets. The declared full 3DEP and AWS in-memory tile cache capacities alone can approach 255 MiB; actual usage varies.
7. Run FarField Lab's existing tests in addition to terrain tests and test two simultaneous sessions. No experimental terrain feature should change the measured A/B statistics.

Streamlit Community Cloud is Linux-based and supports external dependencies through `packages.txt`. A browser iframe pointing to `localhost:8502` would point at each visitor's machine, not this laptop service; it is not a deployment plan. [S15]

The longer-term advantage is **modeled versus measured comparison**. FarField Lab's paired RBN/WSPR tests can help investigate predictions. They do not directly measure takeoff angle, and receiver noise, propagation, power and timing remain confounders. Use controlled, matched tests; do not automatically calibrate a terrain model to unpaired spots.

## 9. Release gates and order

| Stage | Deliverable | Required evidence before advancing |
|---|---|---|
| A: correctness | Profile preservation, setback fix, consistent model metadata, independent benchmark fixtures | Tests prove no silent loss of important geometry/endpoints; legacy/analytic differences documented |
| B: data | Native-resolution acquisition, adaptive engine profile, provenance and bounded caching | Repeated flat/slope/cliff/ridge/forested/coastal tests; comparison with raw source and surveyed checks where available |
| C: decisions | Labeled mean/power metrics, .PRN/FOM, saved setups, basic height sweep | Correct units/normalization, weighted-score fixtures, stable rankings under perturbation |
| D: beta UI | Theme-matched terrain page and shared station context | Desktop/phone/keyboard review; no ambiguous model ranges; exact-pin workflow |
| E: hosted beta | Linux binary/build, shared-core safeguards, bounded workloads | Windows/Linux parity suite, simultaneous-session checks, existing FarField regressions pass, rollback available |

Proposed compatibility targets are a starting engineering specification, not an achieved accuracy statement: aim for roughly 0.1 dB agreement at well-conditioned core samples and about 0.3 dB in published FOM examples, with stable rankings. Report null/edge anomalies separately rather than hiding them inside an average error. Agree final tolerances after obtaining real reference fixtures. No universal ±3 dB or percentage-accuracy claim is justified for our program today.

**Recommended first implementation batch:** profile-preserving reduction, setback budgeting, provenance-rich sampling, separate core/estimated peak fields, metric naming, fixed-frequency override and a stability check. These improve trust more than another chart restyle. Keep verticals, arbitrary-pattern imports and a new full-wave solver outside that first batch.

## 10. Sources and reproducibility

Primary sources were checked on 1 November 2026. Competitor access was limited to public pages; no login/terms gate was accepted and no proprietary engine or model assets were copied into the app.

- **S1 — N6BV / ARRL, HFTA 1.04 manual:** https://www.arrl.org/files/file/Antenna%20Book%20Supplemental%20Files/24th%20Edition/HFTA.pdf . Feature scope, author accuracy judgment and stability advice. No original-program runs were performed here.
- **S2 — OpenHFTA source, theory, porting notes and CI:** https://github.com/RioDXGroup/openhfta ; https://github.com/RioDXGroup/openhfta/blob/main/.github/workflows/ci.yml . Public repository reports BSD-0-Clause licensing. Its original-reference artifacts are not included locally; preserve the provenance distinction.
- **S3 — JK Antennas ALHP public explanation:** https://jkantennas.com/jk-tools/alhp/ . Saved as `jk-alhp.html`; published features only, no independent numerical certification.
- **S4 — HFTA-X author description:** https://hfta.ea5ra.com/about . Saved as `hfta-x-about.html`; compatibility and benchmark numbers are author claims.
- **S5 — K6TU TERA introduction:** https://www.k6tu.net/2026/06/12/introducing-tera-a-new-generation-of-hf-terrain-analysis/ . Initial engine description.
- **S6 — K6TU TERA Method of Moments update:** https://www.k6tu.net/2026/08/10/tera-new-release-method-of-moments/ . Saved as `tera-mom.html`; newer solver/validation description.
- **S7 — K6TU international DEM update:** https://www.k6tu.net/2026/09/26/new-digital-elevation-model-for-non-us-locations/ . Saved as `tera-dem.html`; newer than its August ASTER description.
- **S8 — 4nec2 author feature list:** https://www.qsl.net/4nec2/features.htm . Antenna modeling, convergence and export capabilities.
- **S9 — USGS vertical-accuracy FAQ:** https://www.usgs.gov/faqs/what-vertical-accuracy-3d-elevation-program-3dep-dems . Product-level assessment, not a local guarantee.
- **S10 — AWS Terrain Tiles registry:** https://registry.opendata.aws/terrain-tiles/ . Existing fallback and attribution path.
- **S11 — Copernicus DEM provider documentation:** https://documentation.dataspace.copernicus.eu/APIs/SentinelHub/Data/DEM.html . Surface-model and access details should be checked for the chosen distribution.
- **S12 — GEDTM30 dataset record:** https://zenodo.org/records/14900181 . Follow versioned assets and uncertainty documentation; the referenced older record contains both a 30 m description and 120 m asset metadata.
- **S13 — OH6BG EAA documentation:** https://www.voacap.com/2023/antennas/eaa.html . A path from VOACAP results to angle-statistic files, with method/version limitations.
- **S14 — FarField Lab beta:** https://github.com/K5OHY/FarField-Lab/tree/beta ; navigation at https://github.com/K5OHY/FarField-Lab/blob/beta/web.py . Reviewed commit recorded above.
- **S15 — Streamlit Community Cloud dependencies:** https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/app-dependencies . Linux, Python and external dependency requirements.

Local evidence: `source-manifest.json`, `regression-results.txt`, `numerical-results.json`, `sensitivity-results.json`, `external-evidence.json`, `usgs-profile-comparison.json` and the two saved `.npz` profile comparisons. Audit scripts import the calculation code but do not change application source or restart the server. Local cache/service state affects external results; snapshot files retain the actual compared profiles.

`source-integrity.json` confirms that all 19 fingerprinted root source/configuration files were unchanged at the end of the review. No GitHub writes, beta integration or application-source edits were made. `IMPROVEMENT_BACKLOG.csv` turns the recommendations into work items with acceptance checks.
