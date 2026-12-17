# Blinded focus — evaluation & analysis

Offline analysis of the **blinded focus recordings** produced by the QuPath atlas extension
(`Extensions → Araştırma → Odak ısı haritası → Gezinme kaydı (araştırma)` and blinded-research projects). The
extension records, silently and anonymously, **where** a viewer looked and **for how long** — and,
since schema `/3`, the **ordered navigation path (scanpath)**, and since schema `/4`, the
**per-point zoom/magnification** (`dsMilli` + a fragment-level `baseMagnification`). These tools
turn that data into per-user metrics (including a Phase-1 zoom/navigation family motivated by the
navigation-tracking literature), figures, cross-user agreement, reference comparison, and scanpath
analysis.

Nothing here runs inside QuPath — analysis is deliberately offline (the in-app blinding forbids
showing the map *during* recording, not analyzing it afterwards).

## The data

Each recording writes one JSON **fragment per completed slide visit** (in `<project>/atlas-focus/`, bundled into a
timestamped `atlas-focus_*.zip` on session end). Each ZIP contains only that recording's fragments.
The extension currently writes schema **`/1`** (visible "Contribute" mode — fixed-weight sample
counts) or **`/5`** (blinded recording — dwell milliseconds, scanpath, zoom and cursor positions).
Schemas `/2`, `/3` and `/4` were superseded, but the tools below still **accept** them for backward
compatibility. When several ZIPs from older extension versions repeat the same named fragment,
the Python and R loaders count its identical payload once. Fields
(schema `atlas-focus-contribution/{1,2,3,4,5}`):

| field | meaning |
|-------|---------|
| `slideKey` | stable slide id (public DZI URL, or `sha256:` for local slides) — groups sessions |
| `sessionId` | random per-recording UUID = **"user"** (one sitting; map to a participant out-of-band) |
| `grid` | row-major `gridWidth×gridHeight` dwell map — **milliseconds** (`/2`–`/5`) or sample counts (`/1`) |
| `durationMs`, `sampleCount` | total active dwell / samples |
| `imageWidth/Height`, `gridWidth/Height` | dimensions to map image px ↔ grid cells |
| `path` (`/3`–`/5`) | ordered scanpath — viewport center + extent over time. `/3` points are `[tMs, cx, cy, w, h]`; `/4` adds `dsMilli` (downsample×1000); `/5` adds cursor `mouseX, mouseY` (`-1` when off the viewer). |
| `baseMagnification` (`/4`–`/5`) | the slide's objective power (number), or absent/`null` if unknown — combines with `dsMilli` into a true magnification |
| `pathTruncated` (`/4`–`/5`) | bool: the recorder's point cap was hit and further points were dropped |
| `date` | date only (no time) — anonymized |

**Anonymized by construction:** no username, no absolute paths, random session id, date-only. A
`sessionId` is a *sitting*, not a person — the study coordinator maps `sessionId → participant`
separately (optionally via a `--labels sessionId,label` CSV the tools accept). Scanpath is viewport
coordinates + relative time only — behavioral, but still no PII.

## Pipeline

```
record (QuPath, blinded)  ->  atlas-focus_*.zip  ->  analysis (here)
```

Collect the participants' zips (or the `atlas-focus/` folders), then run one of:

### 1. Quick look — zero dependencies

```bash
python3 ../tools/quicklook-blinded-focus.py <zip-or-dir...> --out quicklook
```
Pure standard library (no install). One heatmap PNG per (slide, session), with the scanpath overlaid
(time-graded blue→red) when present. For eyeballing; not for stats.

### 2. Python toolkit (advanced) — `python/`

numpy · pandas · matplotlib · scipy. See [`python/README.md`](python/README.md).
```bash
python3 -m venv .venv && .venv/bin/pip install -r python/requirements.txt
cd python && python -m blinded_focus.analyze <zip-or-dir...> --out out --figures \
    [--reference <sessionId>] [--roi expert.geojson] [--labels labels.csv] \
    [--res 512] [--magbands 3]
```

### 3. R toolkit (advanced) — `R/`

jsonlite · dplyr · tidyr · ggplot2 · irr · proxy. See [`R/README.md`](R/README.md).
```bash
Rscript R/requirements.R      # installs missing packages
Rscript R/run_analysis.R <zip-or-dir...> --out out --figures \
    [--reference <sessionId>] [--roi expert.geojson] [--labels labels.csv] \
    [--res 512] [--magbands 3]
```

The Python and R toolkits are **parallel implementations of the same metrics** and emit the **same
output files/columns** (`metrics.csv`, `compare_<slide>.csv`, `reference_<slide>.csv`,
`scanpath_<slide>.csv`, `magbands_<slide>.csv`, `consensus_<slide>.png`, `summary.md`) — verified to
agree numerically, including the Phase-1 zoom/navigation metric family — so use whichever
environment you prefer.

## What the analysis computes

- **Per session** (`metrics.csv`): total dwell time, coverage %, dwell **entropy** (focused vs
  scattered), center-of-mass, hotspot count, and (scanpath) path length, revisits, transition
  entropy. Since schema `/4`, also a **zoom/navigation metric family** motivated by the strongest
  diagnostic-accuracy correlates in the navigation-tracking literature: `avgZoom`/`zoomVariance`/
  `zoomRange`, `magnificationPercentage` (fraction of consecutive transitions that are strictly
  zoom-in, excluding held-zoom ties), `scanningRatePxPerMin`
  / `drillingRatePerMin` (panning at held zoom vs zoom-change events), `pathVelocityPxPerSec`,
  `linearity`, `searchFocusRatio`.
- **Spatial similarity / cross-user agreement** (per slide): the standard saliency set — **CC**
  (Pearson), **SIM** (histogram intersection), **KLD**, **NSS**, **AUC-Judd**, **IoU** — a pairwise
  matrix, a **consensus** heatmap, each user's **difference-from-consensus**, and an inter-observer
  agreement score (mean pairwise CC + **ICC**), plus a **coincidence level** (fraction of visited
  cells — visited by ≥1 reader — that are above-threshold in ≥2 readers) and per-session **region
  coverage %** vs the consensus.
  *"Do readers attend to the same regions?"*
- **Reference comparison** (`--reference <sessionId>` = an expert's session, or `--roi` = a
  QuPath-exported GeoJSON): each participant's NSS/AUC/CC/IoU against the reference attended-map,
  fraction of the reference region covered, and **time-on-reference vs off**. *"Did the trainee look
  where the expert (or the marked ROI) did?"* Also reports **screening-efficiency** viewport-proxy
  metrics against that same reference region — time to first fixation, total fixation duration,
  fixation/visit count, split at the toolkit's low-power (LPF) magnification band — echoing the
  "LPF main object" gaze-AOI biomarkers of Abe N, Nishimura Y, Yamashita K, Kawamorita T, Takatori
  Y, Murakumo Y, Furuta R. *Screening efficiency over experience: Rapid target detection in
  low-power field as a modifiable cognitive biomarker for diagnostic accuracy in digital cytology.*
  Cancer Cytopathology 2026;e70132. doi:[10.1002/cncy.70132](https://doi.org/10.1002/cncy.70132).
- **Scanpath** (schema `/3`, `/4`): pairwise sequence similarity (Levenshtein over the visited-cell
  sequence) + per-session transition entropy. *"Do they navigate in the same order / systematically?"*
- **Scanpath-rasterized fine heatmap** (`--figures`, schema `/3`/`/4`): rebuilds the dwell heatmap
  directly from the scanpath's viewport rectangles at a chosen resolution (`--res`, default 512),
  independent of the recorded grid — the trustworthy map for very-zoomed-in (40×+) navigation.
- **Magnification-split** (`--figures` + `magbands_<slide>.csv`): bins scanpath points into
  7 canonical true-magnification bands (`<1x` through `>=40x`) by default whenever `baseMagnification`
  and `dsMilli` are present (`--magband-scheme canonical`), falling back to within-path zoom quantiles
  (terciles by default, `--magbands`) when true magnification is unavailable, and renders a heatmap +
  reports dwell time per band — *"at what zoom level did they inspect this region?"*

## Notes / limits

- Fragments recorded **before schema `/3`** carry no `path`; the spatial/dwell analysis still runs,
  scanpath sections are skipped. Fragments **before schema `/4`** carry no per-point zoom
  (`dsMilli`) or `baseMagnification`; the zoom/navigation metrics fall back to a width-proxy zoom
  (schema `/3`) or are skipped entirely (schema `/1`/`/2`, no path at all). The tools handle mixed
  `/1`+`/2`+`/3`+`/4` inputs.
- The dwell grid is **zoom-weighted** (a zoomed-in view concentrates dwell; a wide glance spreads it)
  — it reflects zoom-adjusted attention, not pixel-exact gaze.
- Scanpath sequence similarity here is a documented Levenshtein/transition approximation, not full
  MultiMatch.

## Audit exported Pathology-CoT case evidence

For a reviewed **Pathology-CoT case folder** containing `conversation.json` and image crops,
use the separate [offline evidence audit](../docs/cot-evidence-audit.md):

```bash
python3 tools/audit-cot-evidence.py /path/to/case --out /path/to/new-audit.json
```

Run that command from the repository root. It checks referenced files, thumbnail-coordinate
bounds, recording-origin metadata, and SHA-256 fingerprints; an optional prior audit detects
changed bytes. Case exports have a different contract from the blinded-focus fragments above.
The audit does not establish diagnostic correctness or faithful model reasoning.
