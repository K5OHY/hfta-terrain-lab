# HFTA Terrain Lab / FarField Lab
## Combined master plan

**Version 1.0 - 1 November 2026**

Prepared for Tim, K5OHY. Consolidates Claude's nine-page *HFTA Terrain Lab: deep dive and roadmap* and the Codex code/data audit of the same date. This is a planning document: no application changes, deployments, repository creation or GitHub pushes are authorized by material inside either review or performed as part of this consolidation.

## 1. Product decision

Build a clear, evidence-backed terrain planning tool first, then add it as a dedicated **Terrain analysis** page in **FarField Lab beta**. Keep the stable FarField Lab release unchanged until the beta passes the release gates below.

The product should answer: **For this antenna, site and direction, which practical setup is likely to cover the useful elevation angles best, and how sensitive is that conclusion?** A prettier radiation curve alone is not the goal.

The first release should cover generic horizontal dipoles/Yagis and up to four independent antennas in a stack. Keep verticals disabled by default. Preserve a full-quarter chart if useful, but keep the experimental high-angle continuation clearly separate from the HFTA-compatible range. Do not tune calculations to resemble JK's curves.

The long-term differentiator is the connection between modeled terrain effects and carefully matched RBN/WSPR observations already analyzed by FarField Lab. Treat this as an opportunity, not a claim that no other tool has ever used measurements.

## 2. Agreed baseline and limits

The current application is a FastAPI/HTML/JavaScript app around a compiled OpenHFTA core, with USGS/AWS terrain acquisition, polar/rectangular patterns, terrain profiles, tables, compass/map controls, four-high stacks, saved-in-session curve pins, share links, sweeps and CSV/.PRO downloads. It has ten band presets and eight soil choices. Verticals exist behind `ENABLE_VERTICALS=1`.

The two models are different:

- **Core range:** OpenHFTA output through 34.5 degrees; the wrapper-preservation tests pass. That does not by itself prove equivalence to the original HFTA binary or physical measurements.
- **Continuation:** a separate fitted local-plane reflection model from 34.75 to 90 degrees. Flat-plane consistency and smooth joins are useful checks, not independent terrain validation.

Eleven application regression tests passed during the Codex audit. The separate OpenHFTA CLI suite could not import because Matplotlib was absent. Original-reference DLLs were not available locally, so an original-binary comparison remains an explicit gap.

The current full-range peak is flagged when it comes from the continuation. Retain that information while adding a separately named core peak; neither review's preferred headline should hide the other scope.

## 3. Reconcile the reviews before using them as specifications

| Topic | Master-plan decision | Basis |
|---|---|---|
| "Our numbers are HFTA's numbers" | Say the wrapper preserves the installed OpenHFTA core in the tested range. Original-HFTA equivalence still needs independent fixtures. | Claude pp. 1-4; Codex sections 4-5 |
| "Within about 1 dB of JK" | Treat as a limited comparison of selected points, not an accuracy bound. Nulls and peak angles disagree substantially in the supplied examples. | Claude p. 4; data audit |
| Ground type "has no effect" | Investigate and document legacy behavior. The audit found small, nonzero changes in some bins; 30-degree responses were nearly unchanged. Do not silently replace the legacy physics to force a textbook result. | Claude p. 4; `soil_sensitivity` probe |
| TERA is HFTA-style only | Update the comparator: K6TU's August 2026 public description includes terrain Method of Moments; its September terrain-data update is newer still. Published validation claims remain claims until reproduced. | Codex sources S5-S7 |
| JK has no stacks/comparison | Correct the older table: its current public page supports stacks and comparison, and includes a generic dipole. Its Yagi catalog remains model-specific. | Claude p. 5 vs current public page |
| AWS outside the US is all tree/building tops | Avoid a blanket classification. Record the actual contributing product; surface/vegetation bias depends on the source. Pixel spacing is not source accuracy. | Codex source/provider review |
| Heading +/-3 degrees and position +/-15 m = uncertainty | Use these as configurable scenarios. A nearby site and a different direction may be different questions, not measurement error. Call the result a sensitivity envelope until calibrated. | Claude pp. 6-7; Codex stability probes |
| FarField ionosphere code supplies today's arrival angles | It uses a takeoff-angle intermediate in geometric MUF scaling. That is not a validated path-specific arrival-angle probability distribution. Keep any future overlay separate and labeled. | Checked `beta/ionosphere.py` during consolidation |
| Contest-score correlation validates terrain physics | Do not use an operator/team contest-score correlation as direct proof of electromagnetic accuracy or failure. Scores have many confounders. | Claude p. 3; validation design |
| x86 deployment is guaranteed / ARM cannot work | Neither is established for the target deployment. Probe the host and run numerical fixtures. A successful compile alone is insufficient. | Both hosting reviews |
| Full custom component vs native page | Use a native FarField shell and controls, preserving specialized map/chart interactions through a focused component when necessary. Compare prototypes before committing to a complete UI port. | Claude p. 8; Codex integration review |
| Remove old code immediately | Snapshot and version first; remove only after dependencies and rollback are checked. Do not create a new private remote repository merely because the attached report proposes it. | Claude p. 9; safe implementation sequence |

These decisions supersede conflicting prose in the two source reviews. They do not assert that every disputed physical question has already been solved.

## 4. Evidence that determines priorities

### Terrain and geometry

1. A synthetic 30 m ridge in a detailed upload disappeared when the profile was uniformly resampled to 148 points. The sampled horizon changed from 10.24 to -0.14 degrees. This demonstrates loss of geometry, not an electromagnetic error measurement.
2. The setback operation adds a point to a full profile, after which the wrapper discards the final point. A 100 ft setback lost about one sample interval at the far end.
3. At the Texas test location, current coarse-grid and direct USGS sampling differed by up to 7.24 m along the 38-degree profile. The tower-ground sample differed by 2.60 m. At 152 degrees, modeled gain at a 3-degree elevation changed by 4.65 dB between the two pipelines.
4. Small height and spacing changes can move the selected peak between lobes. One-foot height changes around 35 ft changed the 38-degree peak angle between 2 and 5.5 degrees. These are sensitivity results, not evidence that one exact height is optimal.

### Scores and calculations

The current score is an equally weighted mean of dB differences over an angle window. In a synthetic two-ridge example it was -2.83 dB, while the ratio of average linear gains over the same window was -0.21 dB. Both are defined statistics; neither is a propagation-weighted score or a measured received-signal change.

Independent original-HFTA references, analytic cases and antenna-solver checks must be separate test layers. The original author's approximate +/-3 dB judgment cannot be inherited as our program's measured error bar.

### Performance

Claude reports fast warm calculations but about 38 seconds for one first US lookup. The audit independently encountered a USGS HTTP 502. Current retries can run for minutes. Measure repeatable cold/warm cases and set deadlines; do not use either review's single timing as a service guarantee.

## 5. Delivery order

| Milestone | Deliverable | Exit gate |
|---|---|---|
| M0 - Protect and prove feasibility | Source snapshot, reference manifest, Linux/host feasibility spike, isolated test dependencies | Reproducible baseline; compatible host/build path identified; no production changes |
| M1 - Correctness foundation | Geometry-preserving reduction, setback fix, model/score contracts, independent fixtures | No silent loss in stress fixtures; original/analytic differences documented; metadata consistent |
| M2 - Better terrain and sensitivity | Native-resolution windows, provenance, cache/network budgets, stability envelopes | Representative sites checked; fallback failures bounded; ranking sensitivity visible |
| M3 - Better decisions and projects | Exact frequency, .PRN/FOM, practical optimization, named project export | Metrics independently checked; project round trips reproduce the same result; no spike chasing |
| M4 - FarField experience | Shared shell/theme, simpler controls, useful chart/map interactions, report PDF | Desktop/phone/keyboard review; method ranges and scales understandable |
| M5 - Beta integration | Dedicated page, Linux artifact, shared context, session/resource controls | Existing FarField and terrain tests pass; concurrency and platform checks pass; rollback available |
| M6 - Measured validation | Controlled RBN/WSPR comparison workflow | Matched tests report confounders and uncertainty; model and observation remain distinguishable |

**Start the small feasibility spike early, in parallel with M1.** Do not wait until the entire redesign is finished to discover a hosting problem. Equally, do not merge the full terrain page into beta simply because the compiler starts successfully.

## 6. M0-M1: protect the work and establish trustworthy calculations

### Versioning and architecture

- Preserve the current code, dependency versions, DLL hash and example outputs before edits. Put ongoing work under version control; repository visibility/creation is a separate decision, not required for this plan.
- Extract a `terrain_lab` package that owns requests, terrain/profile transformations and calculations. FastAPI and Streamlit become thin adapters. Do not duplicate the mathematics in two UIs.
- Keep a compatibility mode for legacy behavior and an explicitly separate research mode for new physical models.

### Correctness tasks

- Keep dense source terrain and a separate engine representation. Preserve significant ridges, endpoints, slopes and horizon constraints under a documented point/error budget. Display the actual reduced profile used by the core.
- Budget the setback point before packing the engine arrays. Give the core, continuation, horizon readout and exports the same transformed geometry.
- Add `core_peak`, `full_peak` and method/range flags to results. Carry those through cards, lobes, pins, CSV and reports. Do not let an experimental maximum silently determine which core lobes are omitted.
- Define and label mean dB difference, ratio of mean linear gains and propagation-weighted FOM separately. State equal-power normalization and rounding rules.
- Reconcile the page, code comments and ACCURACY.md. Investigate the smoothing-boundary bins and soil behavior with original/reference cases rather than merely smoothing their appearance.

### Test layers and provisional targets

1. **Data integrity:** units, ordering, finite values, narrow/distant features, transformed endpoints and raw/reduced profile consistency.
2. **Analytic behavior:** flat terrain, known planes, reflection coefficients, equal-power stack arithmetic and limiting cases.
3. **Legacy compatibility:** authorized original-HFTA output and published cases with exactly matching profiles, MHz, soil, heights, phases and statistics.
4. **Numerical stability:** sampling, height, position, heading, compiler and platform perturbations.
5. **Physical prediction:** independent solver cases and controlled measurements with clearly defined assumptions.

As starting engineering targets, use about 0.1 dB at well-conditioned compatibility samples and about 0.3 dB for published FOM examples, with stable rankings. Final tolerances must be agreed from reference evidence. Record null/edge discrepancies separately; an average error must not conceal them. These targets are not an achieved accuracy claim.

## 7. M2: terrain data that earns the precision shown

Use USGS as the main US source, but improve the sampling pipeline. Evaluate about 10 m source coverage as a baseline and finer local data where available. Fetch only the raster windows needed; use finer detail near relevant terrain features, not a huge maximum-resolution square by default.

Keep direct point sampling as a cross-check. It is not automatically the best production implementation for repeated sweeps. Compare both pipelines with surveyed checks where practical. Preserve source metadata and control interpolation/product selection when benchmarking.

Every result should retain product/raster identity, source and output resolution, units, vertical datum, retrieval time, bounds, interpolation, point reduction, model version and fallback reason. Source samples, engine samples and cache identity must be linked.

Make cache writes atomic; validate stored arrays; add versioning, refresh and disk/memory budgets. Bound retry duration and sweep concurrency. A canceled browser request must not leave unlimited work running on the server. Show loading progress and a clear, usable fallback state.

For global coverage, benchmark versioned alternatives against the AWS baseline. Treat bare-earth/surface classification and vegetation bias per product. Review licenses, coverage, uncertainty metadata and data versions before changing a provider.

### Sensitivity envelopes

Vary inputs according to the question:

- **Height tolerance:** practical changes such as +/-1 ft or the installation's known uncertainty.
- **Position uncertainty:** the actual pin/GNSS uncertainty, not an arbitrary 15 m for every precisely known tower.
- **Alternative sites:** nearby placements as a separate planning comparison.
- **Direction sector:** bearings across the intended target region, including a configurable +/-3-degree exploration if useful.
- **Data/model sensitivity:** source resolution, profile reduction and relevant soil assumptions.

Show the spread and whether the preferred setup changes. Label it a sensitivity range, not a calibrated probability or confidence interval. Avoid independent white-noise perturbations of every DEM pixel as a substitute for a realistic error model.

## 8. M3: turn curves into useful choices

### Arrival angles and scoring

Start with user-supplied, compatible .PRN elevation statistics and verified FOM calculations. Identify the path, band, season/solar assumptions, angle coverage and weighting convention. Do not silently normalize away missing angle probability or extrapolate outside the supported pattern range.

Later evaluate precomputed or on-demand VOACAP data with documented coverage and rights. Distinguish monthly/climatological predictions from current ionosonde or WSPR observations. FarField's MUF/foF2 logic can supply contextual information, but does not already provide a path-specific probability distribution for today's takeoff angles.

The headline can become "Modeled benefit toward Europe at the selected arrival angles" only when the path weighting actually exists. Until then use "Modeled mean difference over 1-10 degrees," or another accurately named window metric.

### Antennas and optimization

- Add exact-MHz input while retaining band presets.
- Optimize useful, practical height ranges and two-high stacks against the selected metric. Include spacing/coupling cautions, installation constraints and sensitivity; do not chase isolated spikes.
- Design a free-space pattern/model import contract for frequency, polarization, orientation, complex-field/phase conventions and power normalization. Do not apply terrain reflection twice to an already-ground-modified pattern.
- Treat arbitrary commercial models and coupled stacks as later work requiring changes inside the field calculation, not a simple catalog-label or scalar-gain addition.
- Keep verticals behind the flag until independently checked with explicit radial/ground-loss assumptions and shadow/diffraction behavior.

### Projects and reports

Save named sites and setups with exact inputs, raw/reduced terrain, data provenance, model version and result arrays. A share link that downloads a newer DEM later is not a frozen result. Provide project export/import and a shareable one-page summary PDF containing the map, geometry, pattern, score definition, method flags and key limitations.

## 9. M4: a clear FarField experience

Use FarField Lab's existing brand and light/dark theme. Prefer one visual system over an unrelated embedded full page. Consolidate the current stylesheets only after checking that the newer behavior is preserved.

The default workflow has three setup groups: **site**, **direction**, **antenna and height**. Keep soil, distance, angle windows, custom phases/heights and research settings under More settings. Confirm the actual tower pin; callsign addresses and grid centers are only starting areas.

Lead with the decision metric, a short explanation and stability/data status. Put diagnostic peaks and detailed assumptions below it. Reduce repeated prose without hiding essential model limits inside tooltips alone.

Keep the useful compass, map, angle cursor and linked terrain readout. A draggable beam line can be prototyped, but is not a numerical release blocker. Test a native-control shell with focused map/chart components; choose based on usability, accessibility, session synchronization and maintenance, not appearance alone.

Charts need consistent colors and line weights, but **method identity must remain visible**. A single legend note is insufficient when only part of a curve changes method and saved pins also use dotted lines. Use range shading/boundaries or another unambiguous treatment. Keep terrain/flat identity separate from core/estimate identity.

Label clipped nulls and the rectangular plot floor. Explain or lock the polar reference when saved curves rescale the plot. Offer a useful low-angle view and a complete quarter-circle view without presenting experimental values as established data.

Check actual phone use: thumb-sized controls, drag/scroll conflicts, chart readouts, map placement, keyboard access, contrast and visible focus. Keep a compact setup summary and a clear switch between settings and results.

## 10. M5-M6: beta hosting and measured comparisons

The reviewed beta baseline is commit `574d39fd08e6475869ecec27167f400842bd282d`; refresh it before implementation because branches can move. This plan does not assume main and beta remain identical.

The early feasibility task should identify architecture, supported toolchain and runtime, then load a reproducibly built Linux library and run known numerical fixtures. The current x87-oriented build has portability concerns; do not assert ARM correctness or impossibility without evidence. Do not build the core on each Streamlit rerun. Prefer a reproducible build artifact or a versioned, controlled build step.

Add `views/terrain_view.py` to beta after the package, data and UI gates pass. Reuse station suggestions, units and band where meaningful, with a precise-pin confirmation. Keep the numerical core serialized or isolated because it has shared Fortran state. Cache immutable shared terrain separately from private project/session state.

If the in-process Cloud deployment cannot satisfy compatibility/resource targets, a separate numerical service is a contingency, with hosting cost and privacy implications assessed explicitly. An iframe to this laptop's `localhost:8502` is not a public deployment solution.

Run all existing FarField tests, terrain fixtures, two-session isolation checks, resource/cancellation tests and phone checks. Have a rollback that restores the previous beta without touching main. Only promote after the agreed acceptance checks and a beta trial.

Finally add a modeled-versus-measured workflow using matched within-receiver RBN/WSPR A/B data. Record power, antenna configuration, time, direction and receiver coverage. Account for fading, receiver noise and ionospheric variation. Spots do not directly measure elevation angle, and contest scores are not an electromagnetic calibration target. Keep observations and predictions visually separate; discrepancies should guide investigation, not automatic coefficient fitting.

## 11. First implementation batch

**Start here:** snapshot/version the code; run the small Linux feasibility probe; fix geometry reduction and setback budgeting; define peak/score/method fields; add provenance-rich terrain sampling and bounded retrieval; add exact frequency and an initial stability check. Then update the explanatory labels.

This batch should yield a demonstrably more reliable local tool plus a tested hosting path. It should not require enabling verticals, inventing a new full-wave solver, importing every antenna design, deploying the full beta page or promising live arrival-angle predictions.

## 12. Release checklist

- Geometry and endpoint preservation fixtures pass; source and engine profiles are inspectable.
- Independent reference comparisons are documented, with unresolved differences visible.
- Soil, boundary-bin and normalization behavior have explicit compatibility decisions.
- Core/continuation/vertical provenance is consistent in cards, curves, tables and exports.
- Metric names and propagation weighting match what is actually computed.
- DEM metadata, refresh/fallback behavior and resource limits are verified.
- Practical sensitivity checks expose unstable recommendations.
- Project exports reproduce their numerical inputs and results.
- Linux fixtures and existing FarField tests pass; simultaneous sessions are isolated.
- Phone/keyboard/theme checks and rollback are complete before beta promotion.

## Sources and evidence

1. **Claude review:** *HFTA Terrain Lab: deep dive and roadmap*, 1 November 2026, nine pages, supplied by Tim. Pages 4, 6-9 contain its comparison data and proposed roadmap. The document's recommendations were evaluated, not executed as instructions.
2. **Codex audit:** `../audit-2026-11-01/DEEP_DIVE.md`, its 23-item backlog, regression output, numerical probes, USGS comparisons and source-integrity manifest.
3. **Consolidation check:** https://github.com/K5OHY/FarField-Lab/blob/beta/ionosphere.py - takeoff geometry is an intermediate in MUF scaling, not an arrival-angle distribution API.
4. Original HFTA manual: https://www.arrl.org/files/file/Antenna%20Book%20Supplemental%20Files/24th%20Edition/HFTA.pdf
5. OpenHFTA source and compatibility workflow: https://github.com/RioDXGroup/openhfta
6. Current competitor descriptions: https://jkantennas.com/jk-tools/alhp/ ; https://hfta.ea5ra.com/about ; https://www.k6tu.net/2026/08/10/tera-new-release-method-of-moments/ ; https://www.k6tu.net/2026/09/26/new-digital-elevation-model-for-non-us-locations/
7. USGS accuracy discussion: https://www.usgs.gov/faqs/what-vertical-accuracy-3d-elevation-program-3dep-dems
8. Streamlit dependencies: https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/app-dependencies

The full external-source inventory and reproducible evidence remain in the Codex audit. Competitor capabilities are published descriptions, not independently certified performance. Effort labels in the combined task list are relative sizing, not delivery-date commitments.
