#!/usr/bin/env python3
"""Synthetic end-to-end selftest for the blinded_focus analysis toolkit.

Builds 4 sessions on one slide, spanning every accepted schema and covering the Phase-2
annotation/cursor additions:

- ``s1`` — schema **/5**: 8-element path points (``[t, cx, cy, w, h, dsMilli, mouseX, mouseY]``,
  varying ``dsMilli`` + a known ``baseMagnification``, mouse mostly on-slide with a deliberate
  off-slide subset) *and* an ``annotations`` GeoJSON FeatureCollection (one rectangle covering
  grid cells rows 1-3 / cols 1-3) that overlaps the session's own dwell/path center, so
  ``dwellInAnnotationPct`` has something to concentrate into.
- ``s4`` — schema **/4**: 6-element path points (``dsMilli``, no mouse; unknown
  ``baseMagnification``, exercising ``point_zoom``'s ds-only fallback branch), *with* an
  ``annotations`` FeatureCollection (the same rectangle as ``s1``, for cross-user IoU/coincidence)
  and a scanpath deliberately built to bounce in and out of that rectangle (so
  ``annotationReentryCount`` has a known non-trivial answer).
- ``s2`` — schema **/3**: 5-element path points (no ``dsMilli``, w-proxy zoom fallback), no
  ``annotations`` at all.
- ``s3`` — schema **/2**: no ``path``, no ``annotations``.

One session (``s1``) is designated as ``--reference``. Runs :func:`blinded_focus.analyze.analyze`
into a temp dir and asserts the documented output contract:

- ``metrics.csv`` has 4 rows and exactly the spec'd columns, including the Phase-1 zoom/navigation
  family and the Phase-2 annotation/cursor family (populated for the sessions that have the
  relevant data, blank — never a crash — for the ones that don't).
- ``compare_<slug>.csv``'s cc matrix is symmetric with a 1.0 diagonal, and the similar pair's cc
  exceeds the dissimilar pair's.
- ``consensus_<slug>.png`` is a valid PNG.
- ``reference_<slug>.csv``'s reference-vs-itself row has high NSS/CC.
- ``scanpath_<slug>.csv``'s levenshtein-similarity diagonal is 1.0 (over the 3 path-carrying
  sessions s1/s2/s4; s3 is absent).
- ``magbands_<slug>.csv`` is written for the path-carrying sessions (s1, s2, s4).
- ``annotations_<slug>.csv``'s IoU matrix is symmetric, with a 1.0 self-diagonal for the sessions
  that actually drew an annotation (s1, s4 — identical rectangles, so their cross-IoU is also
  1.0), and a coincidence level of exactly 1.0 on the diagonal-reuse row (s1 and s4's identical
  annotated regions mean every visited cell is shared by both — impossible under the pre-fix
  whole-grid-denominator formula, which would instead report ~0.14).
- ``raster_from_path`` produces a non-empty grid for a >=2-point path and ``None`` for a
  0/1-point path; ``magnificationPercentage`` is in ``[0, 1]``; ``scanningRatePxPerMin`` is
  non-negative; the schema/3 5-element (w-proxy) path is handled without crashing.
- Direct, pipeline-independent regression asserts for the two literature-review bug fixes:
  ``magnification_percentage`` no longer counts held-zoom ties, and ``coincidence_level``
  normalizes by the visited footprint (>=1 reader), not the whole grid.
- Direct, pipeline-independent regression assert for the annotation-mask union fix:
  ``rasterize_feature_collection`` on two overlapping/nested annotation Features (an outer
  rectangle + a smaller rectangle nested inside it) must classify the overlap zone as **inside**
  the union mask -- the pre-fix pooled-rings even-odd test misclassified a point inside two
  overlapping Features as outside (even parity).
- ``--figures --res 256`` writes at least one valid PNG per session, including a
  scanpath-rasterized fine heatmap.
- The same pipeline also works when the input is a ``.zip`` archive instead of a directory.

Exits non-zero (via an uncaught ``AssertionError``/traceback) on any failure.
"""
import csv
import json
import math
import os
import shutil
import sys
import tempfile
import zipfile

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from blinded_focus.analyze import analyze, rasterize_feature_collection, annotations_area_px  # noqa: E402
from blinded_focus import io as bf_io  # noqa: E402
from blinded_focus import metrics as bf_metrics  # noqa: E402
from blinded_focus import analyze as bf_analyze  # noqa: E402 -- module alias for direct-unit access to private helpers (e.g. _calibration_stats)

GW, GH = 8, 8
IMG_W, IMG_H = 2000, 1500


def _gaussian_grid(r0, c0, sigma=1.3, scale=1000.0, noise=20.0, seed=0):
    rng = np.random.default_rng(seed)
    grid = np.zeros((GH, GW))
    for r in range(GH):
        for c in range(GW):
            d2 = (r - r0) ** 2 + (c - c0) ** 2
            grid[r, c] = scale * math.exp(-d2 / (2 * sigma ** 2))
    grid = grid + rng.normal(0, noise, grid.shape)
    grid = np.clip(grid, 0, None)
    return grid.flatten().tolist()


def _make_path(r0, c0, n=30, seed=42):
    """A synthetic 5-element (schema/3) scanpath dwelling around grid cell (r0, c0), in image px,
    with jitter. Constant ``w``/``h`` -> constant w-proxy zoom (exercises the fallback without
    varying it -- the varying-zoom exercise is :func:`_make_path_v4`/:func:`_make_path_v5`)."""
    rng = np.random.default_rng(seed)
    cx0 = (c0 + 0.5) / GW * IMG_W
    cy0 = (r0 + 0.5) / GH * IMG_H
    path = []
    t = 0
    for _ in range(n):
        t += 250  # ~4 samples/sec
        cx = min(max(cx0 + rng.normal(0, IMG_W / GW / 4), 0), IMG_W - 1)
        cy = min(max(cy0 + rng.normal(0, IMG_H / GH / 4), 0), IMG_H - 1)
        path.append([t, int(cx), int(cy), 400, 300])
    return path


def _ds_schedule(n):
    """Shared varying-``dsMilli`` schedule (two "scanning" segments separated by a "drilling"
    jump) reused by both the schema/4 and schema/5 synthetic-path builders below, so
    ``zoomVariance``/``zoomRange``/``scanningRatePxPerMin``/``drillingRatePerMin`` all have
    something non-trivial to compute for both."""
    return [2000] * 12 + [500] * 12 + [3000] * max(n - 24, 0)


def _make_path_v4(r0, c0, n=40, seed=101):
    """A synthetic 6-element (schema/4) scanpath dwelling around grid cell (r0, c0), with a
    varying ``dsMilli`` schedule (see :func:`_ds_schedule`) -- no mouse data."""
    rng = np.random.default_rng(seed)
    cx0 = (c0 + 0.5) / GW * IMG_W
    cy0 = (r0 + 0.5) / GH * IMG_H
    ds_schedule = _ds_schedule(n)
    path = []
    t = 0
    for i in range(n):
        t += 250  # ~4 samples/sec
        ds = ds_schedule[i] if i < len(ds_schedule) else ds_schedule[-1]
        cx = min(max(cx0 + rng.normal(0, IMG_W / GW / 4), 0), IMG_W - 1)
        cy = min(max(cy0 + rng.normal(0, IMG_H / GH / 4), 0), IMG_H - 1)
        path.append([t, int(cx), int(cy), 400, 300, ds])
    return path


def _make_path_v5(r0, c0, n=40, seed=101):
    """A synthetic 8-element (schema/5) scanpath: same varying-``dsMilli`` schedule as
    :func:`_make_path_v4`, dwelling around grid cell (r0, c0), with each point additionally
    carrying a cursor position (``mouseX``, ``mouseY``) -- on-slide (near the viewport center,
    small jitter) for most points, off-slide ``(-1, -1)`` sentinel for every 5th point -- so both
    ``cursorOverSlidePct`` (< 100%) and ``mouseViewportCouplingPx`` (computed only over on-slide
    points) have something non-trivial to exercise."""
    rng = np.random.default_rng(seed)
    cx0 = (c0 + 0.5) / GW * IMG_W
    cy0 = (r0 + 0.5) / GH * IMG_H
    ds_schedule = _ds_schedule(n)
    path = []
    t = 0
    for i in range(n):
        t += 250  # ~4 samples/sec
        ds = ds_schedule[i] if i < len(ds_schedule) else ds_schedule[-1]
        cx = min(max(cx0 + rng.normal(0, IMG_W / GW / 4), 0), IMG_W - 1)
        cy = min(max(cy0 + rng.normal(0, IMG_H / GH / 4), 0), IMG_H - 1)
        if i % 5 == 0:
            mouse_x, mouse_y = -1, -1  # off-slide sentinel, every 5th tick
        else:
            mouse_x = int(min(max(cx + rng.normal(0, 20), 0), IMG_W - 1))
            mouse_y = int(min(max(cy + rng.normal(0, 20), 0), IMG_H - 1))
        path.append([t, int(cx), int(cy), 400, 300, ds, mouse_x, mouse_y])
    return path


def _make_path_bouncing(inside_rc, outside_rc, n=40, seed=301, block=5):
    """A synthetic 6-element (schema/4) scanpath alternating in blocks of ``block`` samples
    between a grid cell inside the annotated region (``inside_rc``) and one outside it
    (``outside_rc``) -- built to exercise ``annotation_reentry_count``'s multi-visit run-counting
    with a known, non-trivial answer (several separate "inside" runs). With ``n=40``, ``block=5``
    this produces 8 alternating blocks (4 inside-runs), so the expected
    ``reentryCount = 4 - 1 = 3``."""
    rng = np.random.default_rng(seed)
    ir, ic = inside_rc
    orow, ocol = outside_rc
    cx_in, cy_in = (ic + 0.5) / GW * IMG_W, (ir + 0.5) / GH * IMG_H
    cx_out, cy_out = (ocol + 0.5) / GW * IMG_W, (orow + 0.5) / GH * IMG_H
    ds_schedule = [2000] * (n // 2) + [3000] * (n - n // 2)
    path = []
    t = 0
    for i in range(n):
        t += 250
        ds = ds_schedule[i]
        inside = (i // block) % 2 == 0
        cx0, cy0 = (cx_in, cy_in) if inside else (cx_out, cy_out)
        cx = min(max(cx0 + rng.normal(0, 10), 0), IMG_W - 1)
        cy = min(max(cy0 + rng.normal(0, 10), 0), IMG_H - 1)
        path.append([t, int(cx), int(cy), 400, 300, ds])
    return path


def _make_annotations_fc(row0, row1, col0, col1):
    """Build a GeoJSON FeatureCollection with one rectangular Polygon annotation covering the
    inclusive grid-cell range ``[row0, row1] x [col0, col1]``, in image-px coordinates -- mirrors
    the shape QuPath's GsonTools/FeatureCollection.wrap emits (Polygon geometry + minimal
    properties: ``name``, ``classification.name``), enough to exercise the rasterizer/area
    functions under test."""
    x0 = col0 / GW * IMG_W
    x1 = (col1 + 1) / GW * IMG_W
    y0 = row0 / GH * IMG_H
    y1 = (row1 + 1) / GH * IMG_H
    return {
        "type": "FeatureCollection",
        "features": [{
            "type": "Feature",
            "geometry": {
                "type": "Polygon",
                "coordinates": [[[x0, y0], [x1, y0], [x1, y1], [x0, y1], [x0, y0]]],
            },
            "properties": {"name": "tumor", "classification": {"name": "Tumor"}},
        }],
    }


def _fragment(
    session_id, schema, grid, duration_ms, sample_count, path=None,
    base_magnification=None, path_truncated=None, annotations=None,
    decision=None, slide_key=None,
):
    d = {
        "schema": f"atlas-focus-contribution/{schema}",
        "slideKey": slide_key or "sha256:selftest-slide-0001",
        "sessionId": session_id,
        "imageWidth": IMG_W, "imageHeight": IMG_H,
        "gridWidth": GW, "gridHeight": GH,
        "grid": grid,
        "durationMs": duration_ms,
        "sampleCount": sample_count,
        "date": "2026-07-22",
    }
    if path is not None:
        d["path"] = path
    # Only schema/4+ fragments carry these (mirrors the real recorder); the /2,/3 fixtures below
    # never pass these kwargs, so metrics.csv should render them blank for those sessions.
    if base_magnification is not None:
        d["baseMagnification"] = base_magnification
    if path_truncated is not None:
        d["pathTruncated"] = path_truncated
    if annotations is not None:
        d["annotations"] = annotations
    # Phase 3: a hand-entered decision object ({"diagnosis", "confidence", "decisionMs"}).
    # Deliberately independent of `annotations`/`path` -- a reader can submit a decision on any
    # schema fragment.
    if decision is not None:
        d["decision"] = decision
    return d


def _decision(diagnosis, confidence, decision_ms, prompt_shown_ms=None):
    """A synthetic hand-entered decision object -- {"diagnosis", "confidence", "decisionMs"} --
    matching what the QuPath extension's blinded-focus recorder writes into a fragment's
    ``decision`` field. ``prompt_shown_ms`` (Tier 3 C5, added 2026-07-23) is OPTIONAL and omitted
    by default -- a decision built without it is deliberately old-style, exercising the
    absent-``promptShownMs`` blank-degrade path in ``decisions.csv``."""
    d = {"diagnosis": diagnosis, "confidence": confidence, "decisionMs": decision_ms}
    if prompt_shown_ms is not None:
        d["promptShownMs"] = prompt_shown_ms
    return d


def build_fragments():
    grid_s1 = _gaussian_grid(2, 2, seed=1)
    grid_s2 = _gaussian_grid(2, 2, seed=2)  # similar hotspot location to s1
    grid_s3 = _gaussian_grid(6, 6, sigma=1.0, seed=3)  # different hotspot location
    grid_s4 = _gaussian_grid(4, 4, sigma=1.2, seed=4)  # yet another location, outside the shared annotation rect

    shared_annotation = _make_annotations_fc(1, 3, 1, 3)  # rows 1-3, cols 1-3 -> overlaps s1's dwell/path center

    # s1: schema/5, 8-element path (varying dsMilli + mouse, some off-slide) + a known
    # baseMagnification + an annotation overlapping its own dwell center. Also carries a Phase 3
    # decision (diagnosis="tumor", confidence=4 -> confidenceScaled=(4-1)/4=0.75), now WITH a Tier
    # 3 C5 promptShownMs=1200 -> responseLatencyMs = 5000-1200 = 3800.
    f1 = _fragment(
        "s1", 5, grid_s1, 40 * 250, 40,
        path=_make_path_v5(2, 2, n=40, seed=101),
        base_magnification=40.0, path_truncated=False,
        annotations=shared_annotation,
        decision=_decision("tumor", 4, 5000, prompt_shown_ms=1200),
    )
    # s2: schema/3, 5-element path (w-proxy zoom fallback; no dsMilli/baseMagnification/annotations).
    # Also carries a Phase 3 decision (diagnosis="benign", confidence=2) -- deliberately OLD-STYLE
    # (no promptShownMs), exercising the C5 blank-degrade path for a fragment recorded before the
    # recorder gained promptShownMs.
    f2 = _fragment(
        "s2", 3, grid_s2, 35 * 250, 35, path=_make_path(2, 2, n=35, seed=102),
        decision=_decision("benign", 2, 5000),
    )
    # s3: schema/2, no path, no annotations, and (deliberately) no decision either -- exercises
    # the blank-diagnosis/confidence/correct degrade path in decisions.csv.
    f3 = _fragment("s3", 2, grid_s3, 8000, 32, path=None)
    # s4: schema/4, 6-element path (varying dsMilli, no mouse, unknown baseMagnification ->
    # exercises point_zoom's ds-only fallback branch) that deliberately bounces in/out of the
    # SAME annotation rectangle as s1 (for cross-user IoU/coincidence + a known reentry count).
    f4 = _fragment(
        "s4", 4, grid_s4, 40 * 250, 40,
        path=_make_path_bouncing((2, 2), (6, 6), n=40, seed=301),
        path_truncated=False,
        annotations=shared_annotation,
    )
    return [f1, f2, f3, f4]


GRADED_SLIDE_KEY = "sha256:selftest-slide-graded-0001"
#: The display-only answer key's correctDx for GRADED_SLIDE_KEY.
GRADED_KEY_DX = "tumor"

COLLISION_SLIDE_KEY = "sha256:selftest-slide-collision-0001"
#: Shared display label a coordinator's --labels CSV (realistically) assigns to two DIFFERENT
#: sessions on the same slide -- the exact scenario the Finding-1 regression guards against.
COLLISION_LABEL = "Reader X"


def _n_nonzero_grid(n_nonzero, value=100.0):
    """A ``GW*GH``-length grid with the first ``n_nonzero`` cells set to ``value``, the rest 0.0
    -- gives ``coveragePct`` (``count(g>0)/len(g)*100``) a known, hand-derivable value."""
    g = [0.0] * (GW * GH)
    for i in range(n_nonzero):
        g[i] = value
    return g


def build_label_collision_fragments():
    """Regression fixture for the Finding-1 fix: two sessions on ONE slide that a coordinator's
    ``--labels`` CSV maps to the SAME display label -- a realistic mistake (e.g. two different
    readers both entered as "Reader X"). ``collide-a`` is dense (high ``coveragePct``, hand-graded
    ``correct=1``); ``collide-b`` is sparse (low ``coveragePct``, hand-graded ``correct=0``).

    Pre-fix, :func:`blinded_focus.analyze._nav_accuracy_rows` recovered each metrics row's
    sessionId via a ``(slide, display-label)`` lookup into ``decision_rows`` -- since both sessions
    share the same label, that lookup collapses to whichever session's decision row was built
    last (``collide-b``, in fragment/insertion order), so BOTH metrics rows would be
    (mis)attributed to ``collide-b``'s grade (``correct=0``). The "correct" group vanishes
    entirely (``meanCorrect`` renders blank) even though ``collide-a`` was genuinely graded
    correct. Post-fix (direct ``sessionId`` join, no label bridge), each session's own
    ``coveragePct`` lands in its own, correctly-graded group.

    Returns ``(fragments, labels_rows, graded_rows)``.
    """
    dense = _n_nonzero_grid(60)   # 60/64 -> 93.75% coverage
    sparse = _n_nonzero_grid(4)   # 4/64 -> 6.25% coverage
    frag_a = _fragment("collide-a", 2, dense, 6000, 30, slide_key=COLLISION_SLIDE_KEY)
    frag_b = _fragment("collide-b", 2, sparse, 6000, 30, slide_key=COLLISION_SLIDE_KEY)
    labels_rows = [("collide-a", COLLISION_LABEL), ("collide-b", COLLISION_LABEL)]
    graded_rows = [
        (COLLISION_SLIDE_KEY, "collide-a", 1),
        (COLLISION_SLIDE_KEY, "collide-b", 0),
    ]
    return [frag_a, frag_b], labels_rows, graded_rows


def build_graded_fragments():
    """A second, independent slide (6 sessions, no paths/annotations) purpose-built to exercise
    the navigation<->accuracy correlation (:func:`blinded_focus.analyze._nav_accuracy_rows`):

    - ``coveragePct`` (grid-only, always populated) is deliberately separable by outcome: g1-g3
      (graded ``correct=1``) get a dense grid (56/64 nonzero cells -> ~87.5% coverage), g4-g6
      (graded ``correct=0``) get a sparse grid (6/64 nonzero cells -> ~9.4% coverage) -- so
      ``meanCorrect > meanIncorrect`` (a positive ``meanDiff``) is the expected, hand-derivable
      result.
    - ``avgZoom`` (path-only) is blank for every session here (none carry a ``path``) -> n=0,
      exercising the "n < 5" blank-pointBiserialR guard.
    - ``dwellInAnnotationPct`` (grid-only, always populated) is exactly 0.0 for every session
      (none carry ``annotations``) -> zero variance, exercising the "zero variance" blank guard
      distinctly from the n=0 case above.

    Diagnoses are chosen so `correct` can NOT be reconstructed by string-matching `diagnosis`
    against the answer key ("tumor"): g1 (correct=1) is diagnosed "benign" (a MISMATCH that is
    still graded correct), and g4 (correct=0) is diagnosed "tumor" (an exact MATCH that is still
    graded incorrect) -- a hand-grade-only pipeline must report exactly the graded value in both
    cases; a string-matching one would get both backwards.

    Returns ``(fragments, graded_rows, key_rows)`` where ``graded_rows`` is a list of
    ``(slideKey, sessionId, correct)`` tuples (for a synthetic ``--graded`` CSV) and ``key_rows``
    is a list of ``(slideKey, correctDx)`` tuples (for a synthetic ``--key`` CSV).
    """
    def _sparse_grid(n_nonzero, value=100.0):
        g = [0.0] * (GW * GH)
        for i in range(n_nonzero):
            g[i] = value
        return g

    # (sessionId, diagnosis, confidence, nNonzeroCells, correct)
    spec = [
        ("g1", "benign", 4, 56, 1),   # dense/high-coverage, MISMATCHED diagnosis, graded correct
        ("g2", "tumor", 5, 55, 1),    # dense/high-coverage, matched diagnosis, graded correct
        ("g3", "tumor", 3, 54, 1),    # dense/high-coverage, matched diagnosis, graded correct
        ("g4", "tumor", 5, 6, 0),     # sparse/low-coverage, MATCHED diagnosis, graded INcorrect
        ("g5", "benign", 2, 7, 0),    # sparse/low-coverage, matched diagnosis, graded incorrect
        ("g6", "unknown", 1, 8, 0),   # sparse/low-coverage, matched diagnosis, graded incorrect
    ]
    fragments, graded_rows = [], []
    for i, (sid, dx, conf, n_nonzero, correct) in enumerate(spec):
        f = _fragment(
            sid, 2, _sparse_grid(n_nonzero), 6000, 30,
            slide_key=GRADED_SLIDE_KEY,
            decision=_decision(dx, conf, 4000 + i * 50),
        )
        fragments.append(f)
        graded_rows.append((GRADED_SLIDE_KEY, sid, correct))
    key_rows = [(GRADED_SLIDE_KEY, GRADED_KEY_DX)]
    return fragments, graded_rows, key_rows


IDLE_SLIDE_KEY = "sha256:selftest-slide-idle-0001"
#: Tier 2 B1/B2/B3/B4 fixture: a schema/4, 5-point/4-step path with ONE >60s idle gap (step1,
#: p1->p2) that is deliberately ZOOM-UNCHANGED (exercises B1's pan-exclusion of an idle-but-
#: unchanged step, distinct from a zoom-change step), plus a real non-idle zoom-change step (step2)
#: so drillingRatePerMin/drillingRateOctavesPerMin are non-trivial post-exclusion, not just "goes
#: to 0". Every number below is hand-derivable from these exact points -- see
#: docs/superpowers/sdd/t2-report.md for the full derivation.
#:
#: steps (path[i] -> path[i+1]):
#:   step0 (i=0): dt=1000 (active),  zoom 25->25  (unchanged), dist=100
#:   step1 (i=1): dt=70000 (IDLE),   zoom 25->25  (unchanged), dist=50
#:   step2 (i=2): dt=1000 (active),  zoom 25->100 (CHANGED),   dist=50
#:   step3 (i=3): dt=1000 (active),  zoom 100->100 (unchanged), dist=60
#: totalSpan=73000ms, idleMs=70000ms, activeSpanMs=3000ms (0.05 active-minutes).
def build_idle_fragment():
    grid = _n_nonzero_grid(10)
    path = [
        [0, 0, 0, 400, 300, 1600],
        [1000, 100, 0, 400, 300, 1600],
        [71000, 100, 50, 400, 300, 1600],
        [72000, 150, 50, 400, 300, 400],
        [73000, 210, 50, 400, 300, 400],
    ]
    return _fragment(
        "idle1", 4, grid, 73000, 5, path=path,
        base_magnification=40.0, path_truncated=False,
        slide_key=IDLE_SLIDE_KEY,
    )


ZOOMFID_SLIDE_KEY = "sha256:selftest-slide-zoomfid-0001"
#: Tier 2 B2 fixture, isolated from B1's idle complexity (no idle gap): a schema/4, 3-point/2-step
#: path with NO ``baseMagnification`` (exercises point_zoom's ds-only fallback -- B4
#: "proxy-downsample" -- and B3's per-session tercile auto-fallback, since a canonical scheme needs
#: baseMagnification too), and a clean doubling-each-step dsMilli schedule so
#: avgZoomLog2W/drillingRateOctavesPerMin are simple, hand-derivable numbers:
#:
#:   zoom (base_mag=None -> 1000/dsMilli): point0=1.0, point1=2.0, point2=4.0
#:   step0 (i=0): dt=1000, zoom0=1.0 -> log2=0.0
#:   step1 (i=1): dt=1000, zoom1=2.0 -> log2=1.0
#:   avgZoomLog2W = (1000*0.0 + 1000*1.0) / 2000 = 0.5
#:   drillingRateOctavesPerMin = (|1-0| + |2-1|) / (2000ms/60000) = 2.0 / (1/30) = 60.0
def build_zoom_fidelity_fragment():
    grid = _n_nonzero_grid(10)
    path = [
        [0, 0, 0, 400, 300, 1000],
        [1000, 0, 0, 400, 300, 500],
        [2000, 0, 0, 400, 300, 250],
    ]
    return _fragment(
        "zoomfid1", 4, grid, 2000, 3, path=path,
        slide_key=ZOOMFID_SLIDE_KEY,
    )


FIXATION_SLIDE_KEY = "sha256:selftest-slide-fixation-0001"
#: Tier 3 C1 fixture: a schema/3, 6-point hand-constructed path with a KNOWN fixation structure --
#: "3 tight points spanning 300ms = one fixation, then a jump, then 3 more (a second fixation)".
#: Every number below is hand-derivable (and independently verified against the Python
#: implementation before this fixture was written) -- see docs/superpowers/sdd/t3-report.md for the
#: full derivation.
#:
#: points (t, cx, cy, w, h):
#:   p0=(0,   100,100,400,300)
#:   p1=(100, 102, 99,400,300)
#:   p2=(300, 101,101,400,300)   -- span p0->p2 = 300ms >= MIN_FIXATION_MS(250); dispersion
#:                                  (102-100)+(101-99)=4 <= threshold(0.25*400=100) -> candidate OK
#:   p3=(350, 900,900,400,300)   -- THE JUMP: expanding [p0..p3] would have dispersion (900-100)+
#:                                  (900-99)=1601 > threshold -> expansion stops at p2.
#:     => FIXATION 1: startMs=0, durationMs=300, centerX=(100+102+101)/3=101.0,
#:        centerY=(100+99+101)/3=100.0, nPoints=3. start advances to p3 (index 3).
#:   p4=(450, 899,902,400,300)
#:   p5=(650, 901,898,400,300)   -- from start=p3: span p3->p5=300ms>=250; w_start=400,threshold=100;
#:                                  dispersion (901-899)+(902-898)=6<=100 -> candidate OK; no more
#:                                  points to expand into (n=6, cur_end=5=n-1).
#:     => FIXATION 2: startMs=350, durationMs=300, centerX=(900+899+901)/3=900.0,
#:        centerY=(900+902+898)/3=900.0, nPoints=3. start advances to 6 == n -> STOP.
#:
#: nFixations=2, both durationMs=300.0 -> meanFixationMs=300.0, medianFixationMs=300.0,
#: sdFixationMs=0.0 (identical durations -> zero sample spread). No idle gap (max step dt=250ms
#: <<IDLE_GAP_MS) -> activeSpanMs == total span == 650ms -> fixationsPerMin = 2/(650/60000) =
#: 184.61538461538458.
def build_fixation_fragment():
    grid = _n_nonzero_grid(10)
    path = [
        [0, 100, 100, 400, 300],
        [100, 102, 99, 400, 300],
        [300, 101, 101, 400, 300],
        [350, 900, 900, 400, 300],
        [450, 899, 902, 400, 300],
        [650, 901, 898, 400, 300],
    ]
    return _fragment(
        "fix1", 3, grid, 650, 6, path=path,
        slide_key=FIXATION_SLIDE_KEY,
    )


MOUSE_SLIDE_KEY = "sha256:selftest-slide-mouse-0001"
#: Tier 3 C2 fixture: 2 schema/5 sessions on one slide, hand-constructed mouse-cursor paths whose
#: resulting dwell grids are exactly hand-derivable (verified against the Python implementation
#: before this fixture was written -- see docs/superpowers/sdd/t4-report.md). Native grid is
#: GW=GH=8 (module constants), so a cell spans (IMG_W/8=250) x (IMG_H/8=187.5) image px; the
#: mouse-only fields below don't need a meaningful `grid`/viewport path, so both use the same
#: trivial 10-nonzero-cell dwell grid and a constant (unused) viewport center.
#:
#: mouse1: 3 points, mouse cursor dwells in cell(0,0) for both steps ((50,50)->(60,60)->(70,70),
#:   all inside x in[0,250), y in[0,187.5)) -> grid: cell(0,0)=2000 (dt=1000 x2 steps), rest 0.
#:   mouseCoveragePct = 1/64*100 = 1.5625; mouseEntropy ~= 0.0 (single nonzero cell).
#: mouse2: 3 points, step0 mouse at (50,50) [cell(0,0)], step1 mouse at (300,250) [cell(1,1):
#:   col=floor(300/250)=1, row=floor(250/187.5)=1] -> grid: cell(0,0)=1000 (from step0's point0),
#:   cell(1,1)=1000 (from step1's point1), rest 0. mouseCoveragePct = 2/64*100 = 3.125;
#:   mouseEntropy ~= 1.0 (2 equal-mass cells).
#:
#: Cross-reader (mouse_<slug>.csv): iou(mouse1,mouse2,thresh=0.1): mouse1 mask (>200) = {cell(0,0)};
#: mouse2 mask (>100) = {cell(0,0), cell(1,1)} -> union=2, intersection=1 -> iou=0.5 EXACTLY.
#: coincidenceLevel (normalise_max, thresh=0.1): counts per cell -- cell(0,0): both grids above
#: thresh -> count=2; cell(1,1): only mouse2 -> count=1 -> visited footprint={cell(0,0),cell(1,1)}
#: (size 2), coincident (count>=2)={cell(0,0)} (size 1) -> coincidenceLevel = 1/2 = 0.5 EXACTLY
#: (matches iou here by construction, not a coincidence of the formulas being identical).
def build_mouse_fixture():
    grid = _n_nonzero_grid(10)
    path1 = [
        [0, 1000, 750, 400, 300, 1000, 50, 50],
        [1000, 1000, 750, 400, 300, 1000, 60, 60],
        [2000, 1000, 750, 400, 300, 1000, 70, 70],
    ]
    path2 = [
        [0, 1000, 750, 400, 300, 1000, 50, 50],
        [1000, 1000, 750, 400, 300, 1000, 300, 250],
        [2000, 1000, 750, 400, 300, 1000, 310, 260],
    ]
    f1 = _fragment("mouse1", 5, grid, 2000, 3, path=path1, slide_key=MOUSE_SLIDE_KEY)
    f2 = _fragment("mouse2", 5, grid, 2000, 3, path=path2, slide_key=MOUSE_SLIDE_KEY)
    return [f1, f2]


MOUSE_ICC_SLIDE_KEY = "sha256:selftest-slide-mouse-icc-0001"
#: PT2 fixture (docs/superpowers/specs/2026-07-25-enrichment-polish.md P2): 2 schema/5 sessions
#: with a BYTE-IDENTICAL mouse path -- their post-resample mouse-dwell grids are therefore
#: identical arrays. Hand-derivation of ICC(2,1) for 2 identical columns in the two-way-ANOVA
#: formula `icc()` uses: col_means both == grand_mean -> ss_cols == 0 -> ms_cols == 0; row_means
#: == the (shared) per-cell value -> ss_rows == ss_total exactly -> ss_error == 0 -> ms_error == 0
#: -> denom == ms_rows == (ms_rows - ms_error) -> ICC == 1.0 EXACTLY (as long as the grid itself
#: isn't perfectly uniform, i.e. ms_rows != 0 -- true here since only cell(0,0) is dwelled on).
#: meanPairwiseMouseCC is also exactly 1.0 (cc of a grid against an identical copy of itself,
#: with nonzero variance, is a perfect Pearson correlation).
def build_mouse_icc_fixture():
    grid = _n_nonzero_grid(10)
    path = [
        [0, 1000, 750, 400, 300, 1000, 50, 50],
        [1000, 1000, 750, 400, 300, 1000, 60, 60],
        [2000, 1000, 750, 400, 300, 1000, 70, 70],
    ]
    f1 = _fragment("micc1", 5, grid, 2000, 3, path=[list(p) for p in path], slide_key=MOUSE_ICC_SLIDE_KEY)
    f2 = _fragment("micc2", 5, grid, 2000, 3, path=[list(p) for p in path], slide_key=MOUSE_ICC_SLIDE_KEY)
    return [f1, f2]


SEGLIN_SLIDE_KEY = "sha256:selftest-slide-seglin-0001"
#: Tier 3 C4 fixture: a single schema/3, 5-point path with a KNOWN hotspot split -- one clean
#: segment of exactly linearity==1.0 between two of the grid's top-5 hotspot cells, bracketed by
#: non-hotspot wandering points (excluded from the segment, per the spec's "between consecutive
#: boundary points" reading) -- verified against the Python implementation before this fixture was
#: written (see docs/superpowers/sdd/t4-report.md).
#:
#: Native grid (GW=GH=8, so cell size = IMG_W/8=250 x IMG_H/8=187.5 image px): cell(0,0)=1000,
#: cell(3,3)=900, cell(7,4)=800, cell(7,5)=700, cell(7,6)=600, everything else 0 -- these 5 cells
#: are (deterministically, no ties) top_hotspots(grid,8,8,5).
#:
#: path (t, cx, cy, w, h):
#:   p0=(0,   1000,1000,400,300) -- cell(5,4), NOT a hotspot (pre-boundary wandering)
#:   p1=(250, 50,  50,  400,300) -- cell(0,0) == hotspot -> BOUNDARY 1
#:   p2=(500, 425, 325, 400,300) -- cell(1,1), NOT a hotspot; EXACT midpoint of p1/p3 (colinear)
#:   p3=(750, 800, 600, 400,300) -- cell(3,3) == hotspot -> BOUNDARY 2
#:   p4=(1000,1200,1200,400,300) -- cell(6,4), NOT a hotspot (post-boundary wandering)
#:
#: boundary_idx=[1,3] (only 2 boundary points -> exactly 1 segment: path[1:4]=[p1,p2,p3]). Since
#: p2 is the exact arithmetic midpoint of p1 and p3, the segment is perfectly colinear/
#: same-direction -> net displacement == total segment path length -> linearity(segment)==1.0
#: EXACTLY -> meanSegmentLinearity == mean([1.0]) == 1.0 EXACTLY. (The WHOLE-path `linearity`
#: column, unaffected by this feature, is much lower -- p0/p4's excursions pull it down --
#: illustrating the Roa-Pena whole-vs-segment contrast the spec cites, though this fixture doesn't
#: assert that column's exact value.)
def build_seglin_fragment():
    grid = [0.0] * 64
    grid[0] = 1000.0    # row0, col0
    grid[27] = 900.0    # row3, col3
    grid[60] = 800.0    # row7, col4
    grid[61] = 700.0    # row7, col5
    grid[62] = 600.0    # row7, col6
    path = [
        [0, 1000, 1000, 400, 300],
        [250, 50, 50, 400, 300],
        [500, 425, 325, 400, 300],
        [750, 800, 600, 400, 300],
        [1000, 1200, 1200, 400, 300],
    ]
    return _fragment(
        "seglin1", 3, grid, 1000, 5, path=path,
        slide_key=SEGLIN_SLIDE_KEY,
    )


SEGLIN_DWELL_SLIDE_KEY = "sha256:selftest-slide-seglin-dwell-0001"
#: C4 dedup-fix regression fixture: a single schema/3, 5-point path with a DWELL RUN of 3
#: consecutive samples inside ONE hotspot cell, followed by a genuine transit to a SECOND hotspot
#: cell -- built to demonstrate the pre-fix-vs-post-fix numeric difference the fix is FOR (see
#: docs/superpowers/sdd/t4-report.md "C4 dedup fix" section for the full derivation).
#:
#: Reuses the same native grid as :func:`build_seglin_fragment` (GW=GH=8, IMG_W=2000, IMG_H=1500
#: -> cell = 250x187.5 image px): cell(0,0)=1000, cell(3,3)=900, cell(7,4)=800, cell(7,5)=700,
#: cell(7,6)=600 -- these 5 cells are (deterministically) ``top_hotspots(grid, 8, 8, 5)``.
#:
#: path (t, cx, cy, w, h):
#:   p0=(0,   50, 50,  400,300) -- cell(0,0) == hotspot -> BOUNDARY 1 (dwell tick 1, kept: first hit)
#:   p1=(100, 60, 55,  400,300) -- cell(0,0) == hotspot -- SAME cell as the last boundary -> collapsed
#:                                  (dwell tick 2, NOT a new boundary post-fix)
#:   p2=(200, 70, 60,  400,300) -- cell(0,0) == hotspot -- SAME cell again -> collapsed
#:                                  (dwell tick 3, NOT a new boundary post-fix)
#:   p3=(300, 400,100, 400,300) -- cell(0,1), NOT a hotspot (transit intermediate)
#:   p4=(400, 800,700, 400,300) -- cell(3,3) == hotspot, DIFFERENT cell than the last boundary
#:                                  (cell(0,0)) -> BOUNDARY 2
#:
#: PRE-FIX (every hotspot hit is its own boundary): boundary_idx=[0,1,2,4] -> 3 segments:
#:   seg(p0,p1): 2-point, linearity==1.0 EXACTLY (trivial, unconditional for any 2-point segment)
#:   seg(p1,p2): 2-point, linearity==1.0 EXACTLY (same)
#:   seg(p2,p3,p4): net(p2->p4)/[dist(p2,p3)+dist(p3,p4)] == 0.921500472912134
#:   -> meanSegmentLinearity_PREFIX = mean([1.0, 1.0, 0.921500472912134]) == 0.9738334909707113
#:   (confirmed against the actual pre-fix implementation before this fixture was written).
#:
#: POST-FIX (consecutive same-cell hits collapsed to their first index): boundary_idx=[0,4] -> a
#: SINGLE segment spanning all 5 points [p0,p1,p2,p3,p4]:
#:   net(p0->p4) = sqrt((800-50)^2+(700-50)^2) = sqrt(985000)
#:   total       = dist(p0,p1)+dist(p1,p2)+dist(p2,p3)+dist(p3,p4)
#:               = sqrt(125)+sqrt(125)+sqrt(110500)+sqrt(520000)
#:   -> meanSegmentLinearity_POSTFIX = net/total == 0.9224688773734908
#:   (hand-derived directly from the raw coordinates via net-displacement/total-path-length --
#:   independent of calling mean_segment_linearity itself -- then confirmed bit-identical against
#:   the fixed implementation).
#:
#: 0.9738334909707113 != 0.9224688773734908: the pre-fix value is measurably INFLATED toward 1.0
#: by the two trivial within-dwell 2-point segments, exactly the bug this fixture guards against.
def build_seglin_dwell_fragment():
    grid = [0.0] * 64
    grid[0] = 1000.0    # row0, col0
    grid[27] = 900.0    # row3, col3
    grid[60] = 800.0    # row7, col4
    grid[61] = 700.0    # row7, col5
    grid[62] = 600.0    # row7, col6
    path = [
        [0, 50, 50, 400, 300],
        [100, 60, 55, 400, 300],
        [200, 70, 60, 400, 300],
        [300, 400, 100, 400, 300],
        [400, 800, 700, 400, 300],
    ]
    return _fragment(
        "seglindwell1", 3, grid, 400, 5, path=path,
        slide_key=SEGLIN_DWELL_SLIDE_KEY,
    )


ROI_SEGLIN_SLIDE_KEY = "sha256:selftest-slide-roi-seglin-0001"
#: PT3 (docs/superpowers/specs/2026-07-25-enrichment-polish.md P3) fixture: a single schema/3
#: path (5-element points) + one annotation Feature exercising `mean_segment_linearity_roi`'s
#: dedup (a 3-point dwell run inside the ROI collapses to ONE boundary, not 3) and its
#: 2-boundary/1-segment case. Its own small custom grid dims (gw=gh=4, img_w=img_h=400 -> cell =
#: 100x100 image px), deliberately NOT the shared module GW/GH/IMG_W/IMG_H (8/8/2000/1500) --
#: every coordinate/cell mapping below is exactly hand-derivable (independently verified against
#: the implementation before this fixture was written; see docs/superpowers/sdd/pt3-report.md).
#:
#: Annotation: one rectangle covering exactly grid cell (row1, col1) -- x in [100,200], y in
#: [100,200] -- so cell(1,1)'s center (150,150) is the ONLY cell center inside it (neighbouring
#: cell centers are all 50px outside the rectangle on one axis). The rasterized union mask
#: therefore has exactly 1 True cell, flat index 1*4+1=5.
#:
#: path (t, cx, cy, w, h), 7 points, mapped to grid cells (col=floor(cx/400*4), row=floor(cy/400*4)):
#:   p0=(0,   50, 50)   -- cell(0,0)=0, OUTSIDE
#:   p1=(100, 150,150)  -- cell(1,1)=5, INSIDE -> BOUNDARY 1 (prev OUTSIDE)
#:   p2=(200, 160,140)  -- cell(1,1)=5, INSIDE -> dwell run, dedup (prev INSIDE -> NOT a new boundary)
#:   p3=(300, 140,160)  -- cell(1,1)=5, INSIDE -> dwell run, dedup (same)
#:   p4=(400, 350,50)   -- cell(0,3)=3, OUTSIDE -> exit
#:   p5=(500, 50,350)   -- cell(3,0)=12, OUTSIDE -> wander (detour, not a straight line back)
#:   p6=(600, 180,120)  -- cell(1,1)=5, INSIDE -> BOUNDARY 2 (prev OUTSIDE)
#:
#: boundary_idx = [1, 6] (only 2 boundaries -> exactly 1 segment, path[1:7] = p1..p6, 6 points).
#: meanSegmentLinearityROI = linearity(p1..p6), hand-derived directly from the raw coordinates
#: (net-displacement / total-path-length), independent of calling
#: mean_segment_linearity_roi itself:
#:   net   = dist(p1, p6) = dist((150,150),(180,120)) = sqrt(30^2+30^2) = 30*sqrt(2)
#:         = 42.42640687119285
#:   total = dist(p1,p2)+dist(p2,p3)+dist(p3,p4)+dist(p4,p5)+dist(p5,p6)
#:         = sqrt(200)+sqrt(800)+sqrt(56200)+sqrt(180000)+sqrt(69800)
#:         = 967.9527636781734
#:   -> meanSegmentLinearityROI = 42.42640687119285 / 967.9527636781734 = 0.0438310715803678
#:   (confirmed bit-identical against the implementation before this fixture was committed).
#:
#: Dedup-bite check: a NAIVE implementation with no run-dedup (every INSIDE point its own
#: boundary: boundary_idx=[1,2,3,6]) would instead produce 3 segments -- (p1,p2) and (p2,p3), both
#: trivial 2-point runs with linearity==1.0 EXACTLY, plus (p3,p4,p5,p6) with linearity==
#: 0.061120401465477904 -- mean([1.0, 1.0, 0.061120401465477904]) == 0.687040133821826, measurably
#: INFLATED toward 1.0 by the two trivial within-dwell segments (the same C4-dedup failure mode
#: `mean_segment_linearity` was already fixed for -- see build_seglin_dwell_fragment). This
#: fixture's correct value (0.0438310715803678) is clearly < 1 and clearly != the naive 0.687...
#: value, so a regression to per-sample (undeduped) boundaries is caught, not silently masked.
def build_roi_seglin_fragment():
    rs_gw = rs_gh = 4
    rs_img_w = rs_img_h = 400
    grid = [0.0] * 16  # the recorded dwell grid is unrelated to this fixture's ROI-entry metric
    path = [
        [0, 50, 50, 400, 300],
        [100, 150, 150, 400, 300],
        [200, 160, 140, 400, 300],
        [300, 140, 160, 400, 300],
        [400, 350, 50, 400, 300],
        [500, 50, 350, 400, 300],
        [600, 180, 120, 400, 300],
    ]
    ann_fc = {
        "type": "FeatureCollection",
        "features": [{
            "type": "Feature",
            "geometry": {
                "type": "Polygon",
                "coordinates": [[[100, 100], [200, 100], [200, 200], [100, 200], [100, 100]]],
            },
            "properties": {"name": "roi"},
        }],
    }
    return {
        "schema": "atlas-focus-contribution/3",
        "slideKey": ROI_SEGLIN_SLIDE_KEY,
        "sessionId": "roiseglin1",
        "imageWidth": rs_img_w, "imageHeight": rs_img_h,
        "gridWidth": rs_gw, "gridHeight": rs_gh,
        "grid": grid,
        "durationMs": 600,
        "sampleCount": 7,
        "date": "2026-07-25",
        "path": path,
        "annotations": ann_fc,
    }


MAGBAND_AGREEMENT_SLIDE_KEY = "sha256:selftest-slide-magband-agreement-0001"
#: PT4 fixture (docs/superpowers/specs/2026-07-25-enrichment-polish.md P4): 2 schema/4 sessions
#: with a BYTE-IDENTICAL 6-element (t,cx,cy,w,h,dsMilli) path and the SAME known
#: ``baseMagnification`` (40.0) -- their per-band dwell rasters are therefore identical arrays, the
#: same "hand-verifiable CC=1.0" design PT2's ``build_mouse_icc_fixture`` uses.
#:
#: Own small custom grid/image dims (gw=gh=4, img_w=img_h=400 -> cell = 100x100 image px), per the
#: C6-fixture convention. 3-point path (t, cx, cy, w, h, dsMilli):
#:   p0=(0,    50,50, 100,100, 8000) -> step0: true_mag = 40/(8000/1000) = 5.0  -> band index 3
#:     ("4-10x", MAG_BAND_CUTS=[1,2,4,10,20,40], searchsorted(...,5.0,'right')==3). Viewport rect
#:     (cx=50,cy=50,w=h=100) -> image px [0,100]x[0,100] -> native cell(0,0) EXACTLY.
#:   p1=(1000, 50,50, 100,100, 2000) -> step1: true_mag = 40/(2000/1000) = 20.0 -> band index 5
#:     ("20-40x", searchsorted(...,20.0,'right')==5 -- 20.0 equals cuts[4] exactly, side="right"
#:     places it just after). Same viewport position -> native cell(0,0) again.
#:   p2=(2000, 50,50, 100,100, 2000) -> endpoint (no owned step).
#:
#: raster_from_path(step_mask=step0)  -> dt=1000ms at native cell(0,0), 0 elsewhere (15 zero cells).
#: raster_from_path(step_mask=step1)  -> dt=1000ms at native cell(0,0), 0 elsewhere (identical shape).
#: Native gw=gh=4 == this slide's common (tw,th) (both sessions share the same grid dims), so
#: resample_nn is a no-op identity copy.
#:
#: Both sessions' path/baseMagnification are BYTE-IDENTICAL -> for EACH band, session1's resampled
#: raster == session2's resampled raster exactly (nonzero variance: one cell=1000.0, rest 0.0) ->
#: cc(g,g) == 1.0 EXACTLY (Pearson correlation of a non-constant vector against an identical copy).
#: mean_pairwise_cc([g,g]) == cc(g,g) == 1.0. coincidence_level([g,g], IOU_THRESH=0.1):
#: normalise_max(g) is identical for both -> counts==2 at cell(0,0) (the only cell >0.1*max),
#: 0 elsewhere -> visited=1, count(counts>=2)=1 -> coincidenceLevel == 1.0 EXACTLY.
#:
#: Expected magband_agreement_<slug>.csv: exactly 2 rows, band ascending --
#:   ("4-10x", nSessions=2, meanPairwiseCC=1.0, coincidenceLevel=1.0)
#:   ("20-40x", nSessions=2, meanPairwiseCC=1.0, coincidenceLevel=1.0)
#: (verified against the actual implementation before this fixture was written; see
#: docs/superpowers/sdd/pt4-report.md).
def build_magband_agreement_fixture():
    mba_gw = mba_gh = 4
    mba_img_w = mba_img_h = 400
    grid = [0.0] * 16  # the recorded dwell grid is unrelated to this fixture's PT4 metric
    path = [
        [0, 50, 50, 100, 100, 8000],
        [1000, 50, 50, 100, 100, 2000],
        [2000, 50, 50, 100, 100, 2000],
    ]

    def _frag(session_id):
        return {
            "schema": "atlas-focus-contribution/4",
            "slideKey": MAGBAND_AGREEMENT_SLIDE_KEY,
            "sessionId": session_id,
            "imageWidth": mba_img_w, "imageHeight": mba_img_h,
            "gridWidth": mba_gw, "gridHeight": mba_gh,
            "grid": list(grid),
            "durationMs": 2000,
            "sampleCount": 3,
            "date": "2026-07-25",
            "path": [list(p) for p in path],
            "baseMagnification": 40.0,
        }

    return [_frag("mba1"), _frag("mba2")]


MAGBAND_AGREEMENT_FRAC_SLIDE_KEY = "sha256:selftest-slide-magband-agreement-frac-0001"
#: PT4 parity-robustness fixture (per advisor review): 3 schema/4 sessions on ONE slide with a
#: FRACTIONAL (non-1.0/non-0.0) meanPairwiseCC, AND a native grid resolution that differs from the
#: slide's common (tw, th) grid for 2 of the 3 sessions -- so resample_nn's nearest-neighbour
#: UPSAMPLE path is actually exercised (unlike build_magband_agreement_fixture's 4x4==4x4 identity
#: no-op), and the "has any dwell in this band" check runs on the POST-resample grid, not the
#: native one.
#:
#: mbaf1, mbaf2: native gw=gh=4, img_w=img_h=400 (cell=100px). mbaf3: native gw=gh=8, img_w=img_h=400
#: (cell=50px) -- the LARGEST native grid on this slide, so _target_grid_dims picks (tw,th)=(8,8)
#: and mbaf1/mbaf2's native (4,4) grids get NN-upsampled (each native cell's value is COPIED,
#: unscaled, into a 2x2 block of the 8x8 target -- resample_nn's documented nearest-neighbour
#: semantics, confirmed via `ys=[0,0,1,1,2,2,3,3]`-style index mapping).
#:
#: All 3 share baseMagnification=40.0 and the SAME 2-band ds schedule (8000ms -> "4-10x" band
#: index3; 2000ms -> "20-40x" band index5; see build_magband_agreement_fixture's derivation), each
#: session dwelling at its OWN distinct image position (so the 3 post-resample rasters have
#: DISJOINT nonzero support at the (8,8) resolution -- a deliberately "readers look at different
#: places" scenario, the opposite end of the spectrum from the identical-dwell fixture above):
#:   mbaf1 dwells at native (4,4) cell(0,0) (cx=cy=50, w=h=100) -> upsampled to (8,8) rows{0,1} x
#:     cols{0,1} (flat idx {0,1,8,9}), value=1000.0 (=dt) at all 4 cells (COPIED, not divided).
#:   mbaf2 dwells at native (4,4) cell(0,1) (cx=150,cy=50, w=h=100) -> upsampled to (8,8) rows{0,1}
#:     x cols{2,3} (flat idx {2,3,10,11}), value=1000.0 at all 4 cells.
#:   mbaf3 dwells at native (8,8) cell(4,4) directly (cx=cy=225, w=h=50, no resampling needed since
#:     its native grid already equals (tw,th)) -> flat idx {36}, value=1000.0.
#:
#: Hand-derived (raw Pearson-correlation formula, verified independently of blinded_focus.metrics.cc
#: before this fixture was written; N=64 cells each):
#:   cc(mbaf1, mbaf2) == -1/15 == -0.06666666666666667 EXACTLY (disjoint 4-cell/4-cell supports,
#:     equal values -- symmetric raw-score formula: numerator=64*0-4000*4000=-16e6,
#:     denom=sqrt(240e6*240e6)=240e6 -> -16e6/240e6 == -1/15).
#:   cc(mbaf1, mbaf3) == cc(mbaf2, mbaf3) == -0.03253000243161777 (disjoint 4-cell/1-cell supports;
#:     numerator=64*0-4000*1000=-4e6, denom=sqrt(240e6*63e6)).
#:   meanPairwiseCC == mean(-0.06666666666666667, -0.03253000243161777, -0.03253000243161777)
#:                  == -0.0439088905099674 (both bands identical value, since every session uses
#:                  the SAME dwell position for both step0/step1 -- only the ds/band differs).
#:   coincidenceLevel == 0.0 EXACTLY: normalise_max of each grid is 1.0 only at its own disjoint
#:     support (0 elsewhere) -> no cell is ever >IOU_THRESH in 2+ grids -> count(counts>=2)==0.
def build_magband_agreement_frac_fixture():
    img_w = img_h = 400
    ds_schedule = [8000, 2000, 2000]  # step0 -> "4-10x" (idx3), step1 -> "20-40x" (idx5)

    def _path_at(cx, cy, w, h):
        return [
            [0, cx, cy, w, h, ds_schedule[0]],
            [1000, cx, cy, w, h, ds_schedule[1]],
            [2000, cx, cy, w, h, ds_schedule[2]],
        ]

    f1 = {
        "schema": "atlas-focus-contribution/4",
        "slideKey": MAGBAND_AGREEMENT_FRAC_SLIDE_KEY,
        "sessionId": "mbaf1",
        "imageWidth": img_w, "imageHeight": img_h,
        "gridWidth": 4, "gridHeight": 4,
        "grid": [0.0] * 16,
        "durationMs": 2000,
        "sampleCount": 3,
        "date": "2026-07-25",
        "path": _path_at(50, 50, 100, 100),   # native cell(0,0)
        "baseMagnification": 40.0,
    }
    f2 = {
        "schema": "atlas-focus-contribution/4",
        "slideKey": MAGBAND_AGREEMENT_FRAC_SLIDE_KEY,
        "sessionId": "mbaf2",
        "imageWidth": img_w, "imageHeight": img_h,
        "gridWidth": 4, "gridHeight": 4,
        "grid": [0.0] * 16,
        "durationMs": 2000,
        "sampleCount": 3,
        "date": "2026-07-25",
        "path": _path_at(150, 50, 100, 100),  # native cell(0,1)
        "baseMagnification": 40.0,
    }
    f3 = {
        "schema": "atlas-focus-contribution/4",
        "slideKey": MAGBAND_AGREEMENT_FRAC_SLIDE_KEY,
        "sessionId": "mbaf3",
        "imageWidth": img_w, "imageHeight": img_h,
        "gridWidth": 8, "gridHeight": 8,
        "grid": [0.0] * 64,
        "durationMs": 2000,
        "sampleCount": 3,
        "date": "2026-07-25",
        "path": _path_at(225, 225, 50, 50),   # native (8,8) cell(4,4) directly
        "baseMagnification": 40.0,
    }
    return [f1, f2, f3]


MAGBAND_AGREEMENT_PARTIAL_SLIDE_KEY = "sha256:selftest-slide-magband-agreement-partial-0001"
#: PT4 row-skip fixture (per advisor review): the spec's hard-constraints list explicitly names "a
#: band with only 1 dwelling session (row skipped)" as a blank-not-crash case -- neither
#: :func:`build_magband_agreement_fixture` nor :func:`build_magband_agreement_frac_fixture` above
#: exercises it (every canonical session in both dwells in BOTH bands). This fixture is built so
#: exactly ONE band has 2 dwelling sessions (row emitted) and the OTHER has only 1 (row skipped) --
#: the ``if len(grids_b) < 2: continue`` branch fires for real, not just vacuously.
#:
#: 2 schema/4 sessions, same small custom grid dims as :func:`build_magband_agreement_fixture`
#: (gw=gh=4, img_w=img_h=400), same baseMagnification=40.0, same dwell position (native cell(0,0),
#: cx=cy=50, w=h=100) so the shared band's per-session rasters are identical (hand-derivable
#: CC=1.0/coincidence=1.0, same argument as the trivial fixture):
#:   mbap1: 3-point path, 2 steps -- p0=(0,50,50,100,100,8000) [step0 -> band3 "4-10x"],
#:     p1=(1000,50,50,100,100,2000) [step1 -> band5 "20-40x"], p2=(2000,...) endpoint. Dwells in
#:     BOTH bands.
#:   mbap2: 2-point path, 1 step ONLY -- p0=(0,50,50,100,100,8000) [step0 -> band3 "4-10x" ONLY],
#:     p1=(1000,50,50,100,100,8000) endpoint. Dwells ONLY in band3 -- canonical_mag_band_labels
#:     returns a single-element list [3] (a 2-point path has exactly 1 step).
#:
#: band index3 ("4-10x"): grids = [mbap1's band3 raster, mbap2's band3 raster], both = cell(0,0)
#:   dwell dt=1000ms, rest 0 -- IDENTICAL -> nSessions=2, meanPairwiseCC=1.0, coincidenceLevel=1.0
#:   (row EMITTED).
#: band index5 ("20-40x"): only mbap1 dwells there -> grids list length 1 < 2 -> row SKIPPED.
#: n_canonical_sessions = 2 (both mbap1/mbap2 are canonical-scheme) -> file-level gate passes ->
#: file IS written, but with exactly 1 row.
def build_magband_agreement_partial_fixture():
    gw = gh = 4
    img_w = img_h = 400
    grid = [0.0] * 16
    f1 = {
        "schema": "atlas-focus-contribution/4",
        "slideKey": MAGBAND_AGREEMENT_PARTIAL_SLIDE_KEY,
        "sessionId": "mbap1",
        "imageWidth": img_w, "imageHeight": img_h,
        "gridWidth": gw, "gridHeight": gh,
        "grid": list(grid),
        "durationMs": 2000,
        "sampleCount": 3,
        "date": "2026-07-25",
        "path": [
            [0, 50, 50, 100, 100, 8000],
            [1000, 50, 50, 100, 100, 2000],
            [2000, 50, 50, 100, 100, 2000],
        ],
        "baseMagnification": 40.0,
    }
    f2 = {
        "schema": "atlas-focus-contribution/4",
        "slideKey": MAGBAND_AGREEMENT_PARTIAL_SLIDE_KEY,
        "sessionId": "mbap2",
        "imageWidth": img_w, "imageHeight": img_h,
        "gridWidth": gw, "gridHeight": gh,
        "grid": list(grid),
        "durationMs": 1000,
        "sampleCount": 2,
        "date": "2026-07-25",
        "path": [
            [0, 50, 50, 100, 100, 8000],
            [1000, 50, 50, 100, 100, 8000],
        ],
        "baseMagnification": 40.0,
    }
    return [f1, f2]


C6_SLIDE_KEY = "sha256:selftest-slide-c6-0001"
#: Tier 3 C6 fixture: its own small custom grid/image dims (GW=GH=4, IMG_W=IMG_H=400 -> cell =
#: 100x100 image px), deliberately NOT the shared module GW/GH/IMG_W/IMG_H (8/8/2000/1500) --
#: every documented number below is exactly hand-derivable at this resolution (verified against
#: the Python implementation before this fixture was written; see docs/superpowers/sdd/t6-report.md).
#:
#: 2 sessions on one slide (>=2 needed for compare_<slug>.csv's jsDivergence + consensus_count):
#:
#: c6a (schema/3, HAS a path + an overlapping-annotation pair): grid = 100.0 at flat idx0 (row0,
#:   col0) and idx1 (row0,col1), 0.0 elsewhere (14 cells).
#:   - precisionAtTopK/recall (frac=0.10, n=16 -> k=ceil(1.6)=2): cutoff = 2nd-largest value = 100
#:     (idx0/idx1 tie) -> topK={idx0,idx1}. ROI (below) = row0's 4 cells {idx0,idx1,idx2,idx3} ->
#:     intersection={idx0,idx1} (size2) -> precisionAtTopK=2/2=1.0, recall=2/4=0.5.
#:   - path alternates between cell1 (row0,col1, center (150,50)) and cell8 (row2,col0, center
#:     (50,250)), 9 points -> visited_sequence (native gw=gh=4, no consecutive dupes to dedup) =
#:     [1,8,1,8,1,8,1,8,1] -> visit_count_grid: idx1=5, idx8=4, rest 0. DIRECT-unit
#:     visit_count_jaccard(top_n=2): dwell top2={idx0,idx1} (tie at 100, ascending-index
#:     tie-break), visit top2={idx1,idx8} -> jaccard = |{idx1}| / |{idx0,idx1,idx8}| = 1/3 EXACTLY.
#:     (The pipeline itself uses HOTSPOT_TOP_N=5, a different -- and NOT independently
#:     hand-verified as "clean" -- number; the pipeline check only bounds-checks it in [0,1] and
#:     leaves exactness to the Python<->R parity diff. See t6-report.md.)
#:   - annotations: an outer rectangle [100,100]-[300,300] (area 200*200=40000) with a smaller
#:     rectangle [140,140]-[260,260] (area 120*120=14400) nested fully inside it. Both rasterize
#:     (native gw=gh=4) to the SAME 4 cells -- rows/cols {1,2} (centers 150,250 fall inside both
#:     rects; centers 50,350 fall inside neither) -- so the true raster UNION is those 4 cells:
#:     annotatedAreaUnionPx = 4 * (100*100) = 40000.0, vs the sum-based
#:     annotatedAreaPx = 40000 + 14400 = 54400.0 (double-counts the fully-nested overlap) ->
#:     union(40000) < sum(54400) EXACTLY, as expected for overlapping annotations.
#:
#: c6b (schema/2, NO path -- exercises visitCountJaccard's path-required blank): grid = 100.0 at
#:   idx1 (row0,col1) and idx10 (row2,col2), 0.0 elsewhere. No annotations (annotatedAreaUnionPx=
#:   annotatedAreaPx=0.0).
#:   - precisionAtTopK/recall: cutoff=100 (idx1/idx10 tie) -> topK={idx1,idx10}. Intersection with
#:     ROI({idx0..idx3}) = {idx1} (size1) -> precisionAtTopK=1/2=0.5, recall=1/4=0.25.
#:
#: compare_<slug>.csv jsDivergence(c6a,c6b): P=normalise_sum(c6a)=[0.5@idx0,0.5@idx1,0...],
#:   Q=normalise_sum(c6b)=[0.5@idx1,0.5@idx10,0...], M=(P+Q)/2 -> M_idx0=0.25, M_idx1=0.5,
#:   M_idx10=0.25 (elsewhere 0). KL(P||M) = 0.5*log2(0.5/0.25) + 0.5*log2(0.5/0.5) = 0.5*1+0 = 0.5.
#:   KL(Q||M) = 0.5*log2(0.5/0.5) + 0.5*log2(0.5/0.25) = 0+0.5*1 = 0.5. jsDivergence = 0.5*0.5+
#:   0.5*0.5 = 0.5 EXACTLY (this is the standard "2 distributions sharing exactly one support cell
#:   out of a 2-cell support each" pattern -- independent of the total grid length, since every
#:   cell where both P and Q are 0 contributes 0 to both KL sums by the zero-safe convention).
#:   Diagonal rows (c6a,c6a)/(c6b,c6b) are exactly 0.0.
#:
#: consensus_count_<slug>.csv (>=2 sessions; HOTSPOT_THRESH_FRAC=0.5, normalise_max per session --
#:   at this common (tw=gh=4) grid, resampled==native since both sessions already share (4,4)):
#:   normalise_max(c6a) = [1.0@idx0, 1.0@idx1, 0...]; normalise_max(c6b) = [1.0@idx1, 1.0@idx10,
#:   0...]. nReaders>0.5 per cell: idx0 -> c6a only -> 1; idx1 -> BOTH -> 2; idx10 -> c6b only -> 1;
#:   every other cell -> 0 (omitted). Exactly 3 rows: (row0,col0,1), (row0,col1,2), (row2,col2,1).
#:
#: ROI (passed via --roi, NOT --reference -- so BOTH sessions appear in reference_<slug>.csv with
#:   no reference-session special-casing): a rectangle x in [-10,410], y in [-10,140] -- covers
#:   row0's 4 cell-centers (y=50) with margin, safely excludes row1's (y=150, 10px clear of the
#:   y<=140 boundary) -- rasterizes to exactly {idx0,idx1,idx2,idx3}.
def _c6_fragment(session_id, schema, grid, gw, gh, img_w, img_h, duration_ms, sample_count,
                  path=None, annotations=None):
    d = {
        "schema": f"atlas-focus-contribution/{schema}",
        "slideKey": C6_SLIDE_KEY,
        "sessionId": session_id,
        "imageWidth": img_w, "imageHeight": img_h,
        "gridWidth": gw, "gridHeight": gh,
        "grid": grid,
        "durationMs": duration_ms,
        "sampleCount": sample_count,
        "date": "2026-07-24",
    }
    if path is not None:
        d["path"] = path
    if annotations is not None:
        d["annotations"] = annotations
    return d


def build_c6_fixture():
    c6_gw = c6_gh = 4
    c6_img_w = c6_img_h = 400

    grid_c6a = [0.0] * 16
    grid_c6a[0] = 100.0
    grid_c6a[1] = 100.0
    path_c6a = []
    t = 0
    for i in range(9):
        if i % 2 == 0:
            path_c6a.append([t, 150, 50, 400, 300])   # cell1 (row0, col1)
        else:
            path_c6a.append([t, 50, 250, 400, 300])   # cell8 (row2, col0)
        t += 250
    ann_fc_c6a = {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "geometry": {
                    "type": "Polygon",
                    "coordinates": [[[100, 100], [300, 100], [300, 300], [100, 300], [100, 100]]],
                },
                "properties": {"name": "outer"},
            },
            {
                "type": "Feature",
                "geometry": {
                    "type": "Polygon",
                    "coordinates": [[[140, 140], [260, 140], [260, 260], [140, 260], [140, 140]]],
                },
                "properties": {"name": "inner"},
            },
        ],
    }
    f_c6a = _c6_fragment(
        "c6a", 3, grid_c6a, c6_gw, c6_gh, c6_img_w, c6_img_h, 2000, 9,
        path=path_c6a, annotations=ann_fc_c6a,
    )

    grid_c6b = [0.0] * 16
    grid_c6b[1] = 100.0
    grid_c6b[10] = 100.0
    f_c6b = _c6_fragment(
        "c6b", 2, grid_c6b, c6_gw, c6_gh, c6_img_w, c6_img_h, 5000, 1,
    )

    return [f_c6a, f_c6b]


def build_c6_roi_fc():
    """The ROI FeatureCollection for :func:`build_c6_fixture` -- see that function's docstring for
    the exact rasterization derivation (rasterizes to exactly row0's 4 cells)."""
    return {
        "type": "FeatureCollection",
        "features": [{
            "type": "Feature",
            "geometry": {
                "type": "Polygon",
                "coordinates": [[[-10, -10], [410, -10], [410, 140], [-10, 140], [-10, -10]]],
            },
            "properties": {},
        }],
    }


# ---------------------------------------------------------------------------
# Final review (2026-07-24, docs/superpowers/sdd/enrichment-finalfix-report.md): pipeline-level
# fixtures for the 4 CONFIRMED findings -- zero-size-grid crashes (visit_count_grid,
# mouse_raster_from_path), precision@topK degrading to "whole grid" for a sparse/focused reader,
# and I-DT fixations bridging across an idle gap. Each fixture exercises the bug via the FULL
# ``analyze()`` pipeline (not just the direct-unit asserts above), on its own dedicated slide key.
# ---------------------------------------------------------------------------

def _finalfix_fragment(session_id, schema, grid, gw, gh, img_w, img_h, duration_ms, sample_count,
                        path=None, slide_key=None):
    """Minimal fragment builder for the final-review fixtures below -- unlike :func:`_fragment`
    (which hardcodes the module's ``GW``/``GH``/``IMG_W``/``IMG_H`` constants), every grid/image
    dimension is an explicit parameter, since Findings 1/2's zero-size-grid fixtures need
    ``gridWidth``/``gridHeight`` of ``0`` -- a shape the module constants never exercise."""
    d = {
        "schema": f"atlas-focus-contribution/{schema}",
        "slideKey": slide_key,
        "sessionId": session_id,
        "imageWidth": img_w, "imageHeight": img_h,
        "gridWidth": gw, "gridHeight": gh,
        "grid": grid,
        "durationMs": duration_ms,
        "sampleCount": sample_count,
        "date": "2026-07-24",
    }
    if path is not None:
        d["path"] = path
    return d


ZEROGRID_PATH_SLIDE_KEY = "sha256:selftest-slide-finalfix-zerogrid-path-0001"
#: Finding 1 fixture: a single schema/3 session recording ``gridWidth=0``/``gridHeight=5``
#: (``grid=[]``, schema-valid per :func:`blinded_focus.io._is_valid_fragment`'s
#: ``len(grid)==gw*gh`` check: ``0*5==0``) WITH a real path -- the combination the pre-fix code
#: crashed on: :func:`blinded_focus.metrics.visited_sequence` clamps every path point's cell index
#: to ``-1`` at this ``(gw=0, gh=5)`` resolution, so ``visit_count_grid``'s ``counts[idx] += 1`` on
#: a genuinely size-``0`` array raised ``IndexError``, aborting the whole batch run the instant
#: ``visitCountJaccard`` was computed for this session.
def build_zerogrid_path_fragment():
    path = [[t * 250, 100 + t, 100 + t, 400, 300] for t in range(10)]
    return _finalfix_fragment(
        "zg-path1", 3, [], 0, 5, 2000, 1500, 2250, 10, path=path,
        slide_key=ZEROGRID_PATH_SLIDE_KEY,
    )


ZEROGRID_MOUSE_SLIDE_KEY = "sha256:selftest-slide-finalfix-zerogrid-mouse-0001"
#: Finding 2 fixture: a single schema/5 session recording ``gridWidth=0``/``gridHeight=5`` WITH
#: on-slide mouse data -- the pre-fix code's zero-size-grid column clamp resolves to ``-1``, so
#: ``grid[row, -1] += dt`` on a genuinely size-``(gh, 0)`` array raised ``IndexError`` the moment
#: :func:`blinded_focus.analyze.analyze` reached ``mouse_raster_from_path`` for this session.
def build_zerogrid_mouse_fragment():
    path = [
        [0, 100, 100, 400, 300, 1000, 50, 50],
        [1000, 100, 100, 400, 300, 1000, 60, 60],
    ]
    return _finalfix_fragment(
        "zg-mouse1", 5, [], 0, 5, 2000, 1500, 1000, 2, path=path,
        slide_key=ZEROGRID_MOUSE_SLIDE_KEY,
    )


TOPK_SPARSE_SLIDE_KEY = "sha256:selftest-slide-finalfix-topk-sparse-0001"
#: Finding 3 fixture: a 10x10 (n=100) dwell grid where only 5 cells (flat indices 0-4, row0
#: col0-4) are nonzero (~100 each) -- a focused/sparse reader on a fine grid, the ORDINARY case the
#: bug affects. ``frac=0.10`` wants ``k=ceil(0.10*100)=10``, but only 5 cells are nonzero, so the
#: 10th-largest value (the cutoff) is ``0.0``. The ROI is the DISJOINT bottom half (rows 5-9, flat
#: indices 50-99) -- zero overlap with the reader's 5 attended cells by construction. PRE-FIX,
#: ``grid >= 0.0`` matched all 100 cells (the whole grid), so ``recall`` was reported as ``1.0``
#: (every ROI cell "covered" by the reader's bogus whole-grid top-K) even though the reader never
#: touched the ROI at all; ``precisionAtTopK`` was the ROI's area fraction (50/100=0.5).
def build_topk_sparse_fragment():
    gw = gh = 10
    grid = [0.0] * (gw * gh)
    for c in range(5):
        grid[c] = 100.0
    return _finalfix_fragment(
        "topk-sparse1", 2, grid, gw, gh, 1000, 1000, 1000, 5,
        slide_key=TOPK_SPARSE_SLIDE_KEY,
    )


def build_topk_sparse_roi_fc():
    """ROI = the bottom half of :func:`build_topk_sparse_fragment`'s 10x10 grid over a 1000x1000
    image (rows 5-9, ``y in [500, 1000]``) -- disjoint from the 5 nonzero cells in row 0."""
    return {
        "type": "FeatureCollection",
        "features": [{
            "type": "Feature",
            "geometry": {
                "type": "Polygon",
                "coordinates": [[[0, 500], [1000, 500], [1000, 1000], [0, 1000], [0, 500]]],
            },
            "properties": {},
        }],
    }


IDLE_FIXATION_SLIDE_KEY = "sha256:selftest-slide-finalfix-idle-fixation-0001"
#: Finding 4 fixture: a schema/3, 4-point path with a KNOWN idle-boundary fixation split -- "4s
#: dwell, then a 66s away-gap (idle, >``IDLE_GAP_MS``=60000ms) with an otherwise near-stationary
#: viewport either side, then a 1s dwell". Every number is hand-derived (see
#: docs/superpowers/sdd/enrichment-finalfix-report.md); independently re-verified against both
#: language implementations before this fixture was written.
#:
#: points (t, cx, cy, w, h):
#:   p0=(0,     100,100,400,300)
#:   p1=(4000,  100,100,400,300)  -- step0 (p0->p1) dt=4000, NOT idle
#:   p2=(70000, 101,101,400,300)  -- step1 (p1->p2) dt=66000 > IDLE_GAP_MS -> IDLE (hard boundary)
#:   p3=(71000, 100,100,400,300)  -- step2 (p2->p3) dt=1000, NOT idle
#:
#: PRE-FIX (no idle awareness): the whole path bridges into ONE fixation: startMs=0,
#: durationMs=71000, centerX=(100+100+101+100)/4=100.25, centerY=100.25, nPoints=4.
#: POST-FIX (idle hard boundary, this fixture's expected behavior): path splits into 2 idle-free
#: runs -- [p0,p1] and [p2,p3] -- each independently run through the unmodified I-DT loop:
#:   run [p0,p1]: span=4000>=MIN_FIXATION_MS(250); dispersion=0<=threshold(0.25*400=100) ->
#:     FIXATION 1: startMs=0, durationMs=4000, centerX=100.0, centerY=100.0, nPoints=2.
#:   run [p2,p3]: span=1000>=250; dispersion=(101-100)+(101-100)=2<=100 -> FIXATION 2:
#:     startMs=70000, durationMs=1000, centerX=100.5, centerY=100.5, nPoints=2.
#: nFixations=2; meanFixationMs=medianFixationMs=(4000+1000)/2=2500.0; sdFixationMs (ddof=1) of
#: [4000,1000]=sqrt(4500000)=2121.320343559643; idleMs=66000.0; activeSpanMs=71000-66000=5000.0;
#: fixationsPerMin=2/(5000/60000)=24.0.
def build_idle_fixation_fragment():
    grid = _n_nonzero_grid(10)
    path = [
        [0, 100, 100, 400, 300],
        [4000, 100, 100, 400, 300],
        [70000, 101, 101, 400, 300],
        [71000, 100, 100, 400, 300],
    ]
    return _finalfix_fragment(
        "idlefix1", 3, grid, GW, GH, IMG_W, IMG_H, 71000, 4, path=path,
        slide_key=IDLE_FIXATION_SLIDE_KEY,
    )


def write_fragments_to_dir(fragments, d):
    for f in fragments:
        with open(os.path.join(d, f"{f['sessionId']}.json"), "w", encoding="utf-8") as fh:
            json.dump(f, fh)


def write_fragments_to_zip(fragments, zip_path):
    with zipfile.ZipFile(zip_path, "w") as zf:
        for f in fragments:
            zf.writestr(f"{f['sessionId']}.json", json.dumps(f))


def _assert_png(path):
    assert os.path.isfile(path), f"missing PNG: {path}"
    with open(path, "rb") as fh:
        magic = fh.read(8)
    assert magic == b"\x89PNG\r\n\x1a\n", f"not a valid PNG (bad magic): {path}"


def _write_simple_csv(path, header, rows):
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(header)
        w.writerows(rows)


def check_decisions(out_dir):
    """Phase 3: ``decisions.csv`` exists with one row per (slide, session), hand-grade-only
    columns populated for the sessions that carry a ``decision`` (s1, s2) and blank for the ones
    that don't (s3, s4) -- and, absent ``--graded``, every row's ``correct`` is blank (nothing is
    ever auto-derived from ``diagnosis``).

    Tier 3 C5: ``promptShownMs``/``responseLatencyMs`` are populated only for s1 (the one fixture
    decision carrying a synthetic ``promptShownMs``); s2's decision is deliberately old-style (no
    ``promptShownMs``) and must degrade both new columns to blank, never crash."""
    path = os.path.join(out_dir, "decisions.csv")
    assert os.path.isfile(path), "decisions.csv missing"
    with open(path, newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    assert len(rows) == 4, f"expected 4 decisions rows (one per slide,session), got {len(rows)}"
    expected_cols = [
        "slide", "sessionId", "session", "diagnosis", "confidence", "confidenceScaled",
        "decisionMs", "decisionLatencyMs", "correctDx", "correct",
        "promptShownMs", "responseLatencyMs",
    ]
    assert list(rows[0].keys()) == expected_cols, list(rows[0].keys())

    by_session = {r["session"]: r for r in rows}
    s1 = by_session["s1"]
    assert s1["diagnosis"] == "tumor", s1["diagnosis"]
    assert s1["confidence"] == "4", s1["confidence"]
    assert s1["confidenceScaled"] == "0.75", s1["confidenceScaled"]
    assert s1["decisionMs"] not in ("", None), "s1 decisionMs should be non-empty"
    assert s1["decisionLatencyMs"] not in ("", None), "s1 decisionLatencyMs should be non-empty"
    # Tier 3 C5: s1 carries a synthetic promptShownMs=1200 (decisionMs=5000) -> responseLatencyMs
    # = decisionMs - promptShownMs = 3800.
    assert s1["promptShownMs"] == "1200", s1["promptShownMs"]
    assert s1["responseLatencyMs"] == "3800", s1["responseLatencyMs"]

    s2 = by_session["s2"]
    assert s2["diagnosis"] == "benign", s2["diagnosis"]
    # s2's decision is deliberately old-style (no promptShownMs) -- both new columns must degrade
    # to blank, never crash, and decisionMs/decisionLatencyMs must stay unaffected.
    assert s2["decisionMs"] not in ("", None), "s2 decisionMs should be non-empty (unaffected by C5)"
    assert s2["promptShownMs"] == "", f"s2 (old-style, no promptShownMs) should be blank, got {s2['promptShownMs']!r}"
    assert s2["responseLatencyMs"] == "", (
        f"s2 (old-style, no promptShownMs) should have blank responseLatencyMs, got {s2['responseLatencyMs']!r}"
    )

    s3 = by_session["s3"]
    assert s3["diagnosis"] == "", f"undecided session should have blank diagnosis, got {s3['diagnosis']!r}"
    assert s3["confidence"] == "", f"undecided session should have blank confidence, got {s3['confidence']!r}"
    assert s3["correct"] == "", f"undecided session should have blank correct, got {s3['correct']!r}"
    # No decision at all -> both C5 columns blank too, never crash.
    assert s3["promptShownMs"] == "", f"undecided session should have blank promptShownMs, got {s3['promptShownMs']!r}"
    assert s3["responseLatencyMs"] == "", (
        f"undecided session should have blank responseLatencyMs, got {s3['responseLatencyMs']!r}"
    )

    # Without --graded, every row's `correct` is blank -- HAND-GRADE ONLY, never auto-derived.
    for r in rows:
        assert r["correct"] == "", f"correct should be blank without --graded, got row {r}"
    return rows


def check_nav_accuracy(nongraded_out_dir, graded_out_dir):
    """Phase 3: without ``--graded``, ``nav_accuracy.csv`` is not written and the summary has no
    "Navigation" section; with ``--graded`` (the ``build_graded_fragments`` fixture), the file
    exists with the documented columns, a metric with n<5 (``avgZoom``, no session here has a
    path) and a metric with zero variance (``dwellInAnnotationPct``, constant 0.0 -- no session
    here has an annotation) both have a blank ``pointBiserialR``, and the deliberately-separable
    ``coveragePct`` metric has a non-blank, positive ``meanDiff`` (dense/correct sessions have
    higher coverage than sparse/incorrect ones)."""
    # --- without --graded: no nav_accuracy.csv, no summary section ---
    assert not os.path.isfile(os.path.join(nongraded_out_dir, "nav_accuracy.csv")), (
        "nav_accuracy.csv should not be written without --graded"
    )
    with open(os.path.join(nongraded_out_dir, "summary.md"), encoding="utf-8") as fh:
        nongraded_summary = fh.read()
    assert "Navigation" not in nongraded_summary, (
        "nav-accuracy summary section should be absent without --graded"
    )

    # --- with --graded: nav_accuracy.csv + summary section present ---
    nav_path = os.path.join(graded_out_dir, "nav_accuracy.csv")
    assert os.path.isfile(nav_path), "nav_accuracy.csv missing when graded decisions exist"
    with open(nav_path, newline="", encoding="utf-8") as fh:
        nav_rows = list(csv.DictReader(fh))
    expected_cols = [
        "metric", "n", "pointBiserialR", "meanCorrect", "meanIncorrect",
        "medianCorrect", "medianIncorrect", "meanDiff",
    ]
    assert list(nav_rows[0].keys()) == expected_cols, list(nav_rows[0].keys())
    by_metric = {r["metric"]: r for r in nav_rows}

    # n<5 guard (avgZoom: path-only, no session here has a path -> n=0)
    assert by_metric["avgZoom"]["n"] == "0", by_metric["avgZoom"]
    assert by_metric["avgZoom"]["pointBiserialR"] == "", (
        f"n=0 should yield a blank pointBiserialR, got {by_metric['avgZoom']}"
    )

    # zero-variance guard (dwellInAnnotationPct: constant 0.0 across all 6 graded sessions)
    assert by_metric["dwellInAnnotationPct"]["n"] == "6", by_metric["dwellInAnnotationPct"]
    assert by_metric["dwellInAnnotationPct"]["pointBiserialR"] == "", (
        f"zero-variance navMetric should yield a blank pointBiserialR, got "
        f"{by_metric['dwellInAnnotationPct']}"
    )

    # deliberately-separable metric: non-blank meanDiff, positive sign (correct > incorrect)
    cov = by_metric["coveragePct"]
    assert cov["n"] == "6", cov
    assert cov["meanDiff"] != "", "coveragePct meanDiff should be populated (n=3 in each group)"
    assert float(cov["meanDiff"]) > 0, (
        f"expected a positive meanDiff (dense/correct sessions have higher coveragePct than "
        f"sparse/incorrect ones), got {cov['meanDiff']}"
    )

    # --- Tier 1 A1: the extended NAV_ACCURACY_COLS + decisionLatencyMs (sourced from
    # decision_rows, not metrics_rows) all appear as rows ---
    for extra_col in ("durationMs", "cursorOverSlidePct", "mouseViewportCouplingPx", "decisionLatencyMs"):
        assert extra_col in by_metric, f"{extra_col} missing from nav_accuracy.csv (Tier 1 A1)"

    # durationMs: grid-only (always populated), but constant (6000) across every graded session
    # here -> zero variance -> blank pointBiserialR (same guard as dwellInAnnotationPct above).
    assert by_metric["durationMs"]["n"] == "6", by_metric["durationMs"]
    assert by_metric["durationMs"]["pointBiserialR"] == "", (
        f"durationMs is constant across the graded fixture -> zero variance -> blank r, "
        f"got {by_metric['durationMs']}"
    )

    # cursorOverSlidePct/mouseViewportCouplingPx: none of the graded fixture's sessions carry a
    # path at all -> n=0, exercising the same n<5 guard as avgZoom above.
    assert by_metric["cursorOverSlidePct"]["n"] == "0", by_metric["cursorOverSlidePct"]
    assert by_metric["cursorOverSlidePct"]["pointBiserialR"] == "", by_metric["cursorOverSlidePct"]
    assert by_metric["mouseViewportCouplingPx"]["n"] == "0", by_metric["mouseViewportCouplingPx"]

    # decisionLatencyMs: sourced directly from decision_rows (decisionMs=4000+i*50, correct
    # decreasing from 1 to 0) -- a real, non-degenerate n=6 correlation, unlike the two guards
    # above -- and its meanDiff should be negative (higher latency associates with the
    # graded-incorrect group in this synthetic fixture).
    lat = by_metric["decisionLatencyMs"]
    assert lat["n"] == "6", lat
    assert lat["pointBiserialR"] != "", (
        f"decisionLatencyMs has n=6 with real variance on both sides -> should be a real r, got {lat}"
    )
    assert float(lat["meanDiff"]) < 0, (
        f"graded fixture's decisionLatencyMs increases while correct decreases -> expected a "
        f"negative meanDiff, got {lat['meanDiff']}"
    )

    with open(os.path.join(graded_out_dir, "summary.md"), encoding="utf-8") as fh:
        graded_summary = fh.read()
    assert "## Navigation ↔ diagnostic accuracy" in graded_summary, (
        "nav-accuracy summary section missing from summary.md"
    )
    return nav_rows


def check_hand_grade_only(graded_out_dir):
    """Phase 3 invariant: ``correct`` in ``decisions.csv`` is never derivable by string-matching
    ``diagnosis`` against ``--key``'s ``correctDx`` -- it comes only from ``--graded``. g1 (graded
    correct=1) is diagnosed "benign", a MISMATCH against the key's "tumor"; g4 (graded correct=0)
    is diagnosed "tumor", an exact MATCH. A string-matching implementation would report both
    backwards; a hand-grade-only one reports exactly what ``--graded`` said."""
    path = os.path.join(graded_out_dir, "decisions.csv")
    with open(path, newline="", encoding="utf-8") as fh:
        rows = {r["sessionId"]: r for r in csv.DictReader(fh)}
    g1, g4 = rows["g1"], rows["g4"]
    assert g1["correctDx"] == GRADED_KEY_DX, g1
    assert g1["diagnosis"] == "benign" and g1["diagnosis"] != g1["correctDx"], (
        "g1 should have a diagnosis that MISMATCHES correctDx (regression guard fixture)"
    )
    assert g1["correct"] == "1", (
        f"g1 was hand-graded correct despite a diagnosis/correctDx mismatch -- got {g1['correct']}"
    )
    assert g4["correctDx"] == GRADED_KEY_DX, g4
    assert g4["diagnosis"] == g4["correctDx"] == "tumor", (
        "g4 should have a diagnosis that MATCHES correctDx (regression guard fixture)"
    )
    assert g4["correct"] == "0", (
        f"g4 was hand-graded incorrect despite a diagnosis/correctDx match -- got {g4['correct']}"
    )


def check_label_collision_regression(tmp):
    """Finding-1 regression guard: two sessions on one slide sharing a display label via
    ``--labels`` must still be joined to their OWN grade via the stable ``sessionId``, never the
    label -- see :func:`build_label_collision_fragments`. Pre-fix, both sessions' ``coveragePct``
    would collapse into whichever session's decision row was built last, emptying the "correct"
    group entirely (``meanCorrect`` blank) instead of correctly separating the two groups."""
    fragments, labels_rows, graded_rows = build_label_collision_fragments()
    in_dir = os.path.join(tmp, "in_collision")
    os.makedirs(in_dir, exist_ok=True)
    write_fragments_to_dir(fragments, in_dir)

    labels_csv_path = os.path.join(tmp, "labels_collision.csv")
    _write_simple_csv(labels_csv_path, ["sessionId", "label"], labels_rows)
    graded_csv_path = os.path.join(tmp, "graded_collision.csv")
    _write_simple_csv(graded_csv_path, ["slideKey", "sessionId", "correct"], graded_rows)

    out_dir = os.path.join(tmp, "out_collision")
    analyze([in_dir], out_dir, labels_csv=labels_csv_path, graded_csv=graded_csv_path)

    nav_path = os.path.join(out_dir, "nav_accuracy.csv")
    assert os.path.isfile(nav_path), "nav_accuracy.csv missing for the label-collision fixture"
    with open(nav_path, newline="", encoding="utf-8") as fh:
        nav_rows = list(csv.DictReader(fh))
    by_metric = {r["metric"]: r for r in nav_rows}
    cov = by_metric["coveragePct"]

    expected_dense = 60.0 / (GW * GH) * 100.0
    expected_sparse = 4.0 / (GW * GH) * 100.0

    assert cov["n"] == "2", f"expected both collision sessions joined (n=2), got {cov}"
    assert cov["meanCorrect"] != "", (
        "REGRESSION (Finding 1): meanCorrect is blank -- the pre-fix label-based join collapses "
        "both same-labeled sessions into the 'incorrect' group, emptying 'correct' entirely"
    )
    assert cov["meanIncorrect"] != "", "REGRESSION (Finding 1): meanIncorrect should not be blank"
    assert abs(float(cov["meanCorrect"]) - expected_dense) < 1e-6, (
        f"expected meanCorrect == collide-a's (graded correct=1) coveragePct "
        f"({expected_dense}), got {cov['meanCorrect']} -- sessionId join is misattributing groups"
    )
    assert abs(float(cov["meanIncorrect"]) - expected_sparse) < 1e-6, (
        f"expected meanIncorrect == collide-b's (graded correct=0) coveragePct "
        f"({expected_sparse}), got {cov['meanIncorrect']} -- sessionId join is misattributing groups"
    )


# ---------------------------------------------------------------------------
# Tier 2 (docs/superpowers/specs/2026-07-23-phase3-analysis-enrichment.md, B1-B4)
# ---------------------------------------------------------------------------

def check_tier2_direct_unit_asserts():
    """Direct, pipeline-independent unit checks for the new Tier 2 B1/B2/B3 metric functions --
    TDD-style asserts on hand-built inputs, bypassing the full ``analyze()`` pipeline entirely."""
    # --- B1: idle_step_mask/idle_ms/active_span_ms on a minimal 3-point/2-step path with one
    # >60s gap ---
    idle_path = [
        [0, 0, 0, 400, 300],
        [1000, 10, 0, 400, 300],       # step0: dt=1000 (active)
        [65000, 20, 0, 400, 300],      # step1: dt=64000 (IDLE, >60000)
    ]
    assert bf_metrics.idle_step_mask(idle_path) == [False, True], (
        f"expected [False, True], got {bf_metrics.idle_step_mask(idle_path)}"
    )
    assert bf_metrics.idle_ms(idle_path) == 64000.0, bf_metrics.idle_ms(idle_path)
    assert bf_metrics.active_span_ms(idle_path) == 1000.0, bf_metrics.active_span_ms(idle_path)
    assert bf_metrics.idle_step_mask([]) == [], "idle_step_mask should be [] for an empty path"
    assert bf_metrics.idle_ms([[0, 0, 0, 400, 300]]) == 0.0, "idle_ms should be 0.0 for a 1-point path"
    assert bf_metrics.active_span_ms([[0, 0, 0, 400, 300]]) == 0.0, (
        "active_span_ms should be 0.0 for a 1-point path"
    )
    # A path with NO idle gap must report idleMs==0 and activeSpanMs==total span exactly (the core
    # B1 no-drift invariant).
    no_gap_path = [[0, 0, 0, 400, 300], [1000, 10, 0, 400, 300], [2000, 20, 0, 400, 300]]
    assert bf_metrics.idle_ms(no_gap_path) == 0.0
    assert bf_metrics.active_span_ms(no_gap_path) == 2000.0

    # --- B1 targeted assert: search_focus_ratio's idle-exclusion, via an INVARIANCE property
    # rather than a hand-predicted numeric outcome (the "focused" rule is an OR of two
    # median-split conditions, so hand-predicting its exact value for an arbitrary extra point is
    # fragile -- an invariance check is not). A clean, non-degenerate 4-step baseline path (steps
    # alternate low-zoom/high-vel and high-zoom/low-vel, giving a genuine partial 0 < ratio < 1
    # split, not the trivial all-focused/all-unfocused outcome a naive fixture tends to produce)
    # gets ONE extra point appended, with deliberately extreme/bizarre zoom+velocity values:
    #   - appended with dt=70000 (IDLE, >IDLE_GAP_MS): must be excluded entirely -> ratio UNCHANGED
    #     from the baseline, no matter how extreme its own zoom/velocity are.
    #   - the SAME extreme point appended with dt=59999 (NOT idle, <=IDLE_GAP_MS): participates in
    #     both the threshold computation and total_dt -> ratio MUST differ from the baseline.
    focus_baseline_path = [
        [0, 0, 0, 400, 300, 1000],          # zoom0 = 1000/1000 = 1    (low)
        [1000, 1000, 0, 400, 300, 10],      # zoom1 = 1000/10 = 100   (high); step0 dist=1000 -> vel=1000 (high)
        [2000, 1001, 0, 400, 300, 1000],    # zoom2 = 1                (low); step1 dist=1 -> vel=1 (low)
        [3000, 2001, 0, 400, 300, 10],      # zoom3 = 100             (high); step2 dist=1000 -> vel=1000 (high)
        [4000, 2002, 0, 400, 300, 10],      # (endpoint only)          step3 dist=1 -> vel=1 (low)
    ]
    baseline_ratio = bf_metrics.search_focus_ratio(focus_baseline_path, None, IMG_W)
    assert 0.0 < baseline_ratio < 1.0, (
        f"expected a genuine partial focus split (not all-focused/all-unfocused) on the baseline "
        f"path, got {baseline_ratio}"
    )

    extreme_point = [999999999, -999999999, 400, 300, 1]  # zoom = 1000/1 = 1000 (extreme)

    idle_extended_path = focus_baseline_path + [[4000 + 70000] + extreme_point]
    ratio_with_idle_extra = bf_metrics.search_focus_ratio(idle_extended_path, None, IMG_W)
    assert ratio_with_idle_extra == baseline_ratio, (
        f"appending an IDLE (dt=70000 > IDLE_GAP_MS) step, however extreme its own zoom/velocity, "
        f"must leave search_focus_ratio unchanged from the baseline ({baseline_ratio}) -- "
        f"got {ratio_with_idle_extra}"
    )

    active_extended_path = focus_baseline_path + [[4000 + 59999] + extreme_point]
    ratio_with_active_extra = bf_metrics.search_focus_ratio(active_extended_path, None, IMG_W)
    assert ratio_with_active_extra != baseline_ratio, (
        f"appending the SAME extreme point as a NON-idle (dt=59999 <= IDLE_GAP_MS) step must "
        f"change search_focus_ratio from the baseline ({baseline_ratio}) -- got "
        f"{ratio_with_active_extra} (if these match, idle exclusion may not be taking effect at "
        f"all -- the two paths would be indistinguishable)"
    )

    # --- B2 targeted assert: avg_zoom_log2_w / drilling_rate_octaves_per_min degenerate (all-idle)
    # -> blank (NaN), not 0.0 (distinct from avg_zoom's/drilling_rate_per_min's 0.0-for-degenerate
    # convention -- a 0/0 weighted mean/rate has no defensible value) ---
    all_idle_path = [
        [0, 0, 0, 400, 300, 1000],
        [70000, 10, 0, 400, 300, 1000],
        [140000, 20, 0, 400, 300, 1000],
    ]
    assert math.isnan(bf_metrics.avg_zoom_log2_w(all_idle_path, None, IMG_W)), (
        "avg_zoom_log2_w should be blank (NaN) when every step is idle"
    )
    assert math.isnan(bf_metrics.drilling_rate_octaves_per_min(all_idle_path, None, IMG_W)), (
        "drilling_rate_octaves_per_min should be blank (NaN) when every step is idle "
        "(active duration is 0)"
    )
    assert math.isnan(bf_metrics.avg_zoom_log2_w([], None, IMG_W)), "blank for an empty path"
    assert math.isnan(bf_metrics.avg_zoom_log2_w([[0, 0, 0, 400, 300]], None, IMG_W)), (
        "blank for a 1-point path"
    )
    # But scanning/drilling/velocity/searchFocus KEEP their existing 0.0-for-degenerate convention
    # (unaffected by B2's NaN choice for the two new metrics).
    assert bf_metrics.scanning_rate_px_per_min(all_idle_path, None, IMG_W) == 0.0
    assert bf_metrics.drilling_rate_per_min(all_idle_path, None, IMG_W) == 0.0
    assert bf_metrics.path_velocity_px_per_sec(all_idle_path) == 0.0
    assert bf_metrics.search_focus_ratio(all_idle_path, None, IMG_W) == 0.0
    raster_all_idle = bf_metrics.raster_from_path(all_idle_path, IMG_W, IMG_H, 4, 4)
    assert raster_all_idle is not None and raster_all_idle.sum() == 0.0, (
        "raster_from_path should return an all-zero (not None) grid for an all-idle >=2-point path"
    )

    # --- B3 targeted assert: true_magnification / canonical_mag_band_labels / auto-fallback ---
    assert bf_metrics.true_magnification([0, 0, 0, 400, 300, 2000], 40.0) == 20.0
    assert bf_metrics.true_magnification([0, 0, 0, 400, 300], 40.0) is None, (
        "true_magnification should be None for a 5-element (schema/3, no dsMilli) point"
    )
    assert bf_metrics.true_magnification([0, 0, 0, 400, 300, 2000], None) is None, (
        "true_magnification should be None without a baseMagnification"
    )
    assert bf_metrics.canonical_mag_band_labels([], 40.0) == [], "empty path -> []"
    assert bf_metrics.canonical_mag_band_labels(
        [[0, 0, 0, 400, 300], [100, 10, 0, 400, 300]], 40.0
    ) is None, "5-element (no dsMilli) points -> None (not computable, signal to fall back)"
    bands_ok = bf_metrics.canonical_mag_band_labels(
        [[0, 0, 0, 400, 300, 2000], [100, 0, 0, 400, 300, 1000], [200, 0, 0, 400, 300, 500]], 40.0
    )
    # true mags: 40/2.0=20 (cuts<=20 -> 5 of 6 -> band5), 40/1.0=40 (cuts<=40 -> 6 -> band6),
    # 40/0.5=80 (cuts<=80 -> 6 -> band6, clamped to the top band).
    assert bands_ok == [5, 6], bands_ok

    bands_tercile, scheme_tercile = bf_metrics.magband_labels_for_scheme(
        [[0, 0, 0, 400, 300], [100, 10, 0, 400, 300], [200, 20, 0, 400, 300]], None, IMG_W, 3,
        scheme="canonical",
    )
    assert scheme_tercile == "tercile", (
        "5-element (no dsMilli) path should auto-fall back to tercile even under the canonical "
        f"default, got {scheme_tercile}"
    )
    assert len(bands_tercile) == 2, bands_tercile

    bands_canon, scheme_canon = bf_metrics.magband_labels_for_scheme(
        [[0, 0, 0, 400, 300, 2000], [100, 0, 0, 400, 300, 1000], [200, 0, 0, 400, 300, 500]],
        40.0, IMG_W, 3, scheme="canonical",
    )
    assert scheme_canon == "canonical", scheme_canon
    assert bands_canon == [5, 6], bands_canon

    bands_forced, scheme_forced = bf_metrics.magband_labels_for_scheme(
        [[0, 0, 0, 400, 300, 2000], [100, 0, 0, 400, 300, 1000], [200, 0, 0, 400, 300, 500]],
        40.0, IMG_W, 3, scheme="tercile",
    )
    assert scheme_forced == "tercile", (
        f"--magband-scheme tercile should force tercile even when canonical IS computable, "
        f"got {scheme_forced}"
    )
    assert len(bands_forced) == 2, bands_forced


def check_tier2_idle_fixture(tmp):
    """Tier 2 B1+B2+B3+B4 pipeline-level check: runs the hand-derivable idle fixture (see
    :func:`build_idle_fragment`) through the full ``analyze()`` pipeline and asserts every
    documented number against its hand-derived expected value."""
    frag = build_idle_fragment()
    in_dir = os.path.join(tmp, "in_idle")
    os.makedirs(in_dir, exist_ok=True)
    write_fragments_to_dir([frag], in_dir)
    out_dir = os.path.join(tmp, "out_idle")
    analyze([in_dir], out_dir)

    # dtype override: this is a single-row metrics.csv whose sole magnificationSource value is
    # the literal string "true" -- pandas' C parser auto-infers a column with only "true"/"false"
    # values as bool dtype (verified: a single-value "true" column reads back as Python True, not
    # the string), which the multi-row main fixture (mixed "true"/"proxy-downsample") never
    # triggers. Force str so the comparison below is against the actual written text.
    metrics = pd.read_csv(os.path.join(out_dir, "metrics.csv"), dtype={"magnificationSource": str})
    assert len(metrics) == 1, len(metrics)
    row = metrics.iloc[0]

    # --- B1: idleMs/activeSpanMs ---
    assert row["idleMs"] == 70000.0, f"expected idleMs == 70000.0, got {row['idleMs']}"
    assert row["activeSpanMs"] == 3000.0, f"expected activeSpanMs == 3000.0, got {row['activeSpanMs']}"

    # --- B1: scanningRatePxPerMin/drillingRatePerMin/pathVelocityPxPerSec, hand-derived (see
    # build_idle_fragment's docstring for the step-by-step derivation) ---
    assert abs(row["scanningRatePxPerMin"] - 3200.0) < 1e-6, (
        f"expected scanningRatePxPerMin == 3200.0 (pan=160px over 0.05 active-min, idle step's "
        f"50px pan excluded), got {row['scanningRatePxPerMin']}"
    )
    assert abs(row["drillingRatePerMin"] - 20.0) < 1e-6, (
        f"expected drillingRatePerMin == 20.0 (1 active zoom-change / 0.05 active-min), "
        f"got {row['drillingRatePerMin']}"
    )
    assert abs(row["pathVelocityPxPerSec"] - 60.0) < 1e-6, (
        f"expected pathVelocityPxPerSec == 60.0 (median of active [100,50,60] px/s), "
        f"got {row['pathVelocityPxPerSec']}"
    )

    # --- B2: avgZoomLog2W/drillingRateOctavesPerMin, hand-derived ---
    zoom25, zoom100 = 40.0 / (1600 / 1000.0), 40.0 / (400 / 1000.0)
    assert abs(zoom25 - 25.0) < 1e-9 and abs(zoom100 - 100.0) < 1e-9
    expected_avg_zoom_log2_w = (
        1000.0 * math.log2(zoom25) + 1000.0 * math.log2(zoom25) + 1000.0 * math.log2(zoom100)
    ) / 3000.0
    assert abs(row["avgZoomLog2W"] - expected_avg_zoom_log2_w) < 1e-6, (
        f"expected avgZoomLog2W == {expected_avg_zoom_log2_w}, got {row['avgZoomLog2W']}"
    )
    # Only step2 (path[2]->path[3], the sole zoom-change step) contributes a non-zero |Δlog2| term
    # among the 3 ACTIVE steps (step0/step3 are zoom-unchanged, each contributing 0); step1 (the
    # idle step, also zoom-unchanged here) is excluded from the sum regardless.
    expected_drilling_octaves = abs(math.log2(zoom100) - math.log2(zoom25)) / 0.05
    assert abs(row["drillingRateOctavesPerMin"] - expected_drilling_octaves) < 1e-6, (
        f"expected drillingRateOctavesPerMin == {expected_drilling_octaves}, "
        f"got {row['drillingRateOctavesPerMin']}"
    )

    # --- B4: magnificationSource ---
    assert row["magnificationSource"] == "true", row["magnificationSource"]

    # --- raster_from_path (direct): total dwell-weight sum equals the ACTIVE dt sum (3000), not
    # the total span (73000) -- the idle step contributes zero weight to any cell ---
    raster = bf_metrics.raster_from_path(frag["path"], IMG_W, IMG_H, 16, 16)
    assert raster is not None
    assert abs(float(raster.sum()) - 3000.0) < 1e-6, (
        f"expected raster_from_path total weight == 3000.0 (active dt only), got {raster.sum()}"
    )

    # --- B3: magbands_<slug>.csv -- canonical scheme (baseMagnification + dsMilli present), 7
    # bands, band5/band6 dwell hand-derived, idle step excluded from the sum ---
    magband_files = [f for f in os.listdir(out_dir) if f.startswith("magbands_")]
    assert len(magband_files) == 1, magband_files
    magbands = pd.read_csv(os.path.join(out_dir, magband_files[0]))
    assert (magbands["bandScheme"] == "canonical").all()
    assert len(magbands) == 7, len(magbands)
    by_band = dict(zip(magbands["band"], magbands["bandTimeMs"]))
    assert abs(by_band[5] - 2000.0) < 1e-6, (
        f"expected band5 (20-40x) bandTimeMs == 2000.0 (step0+step2, idle step1 excluded), "
        f"got {by_band[5]}"
    )
    assert abs(by_band[6] - 1000.0) < 1e-6, (
        f"expected band6 (>=40x) bandTimeMs == 1000.0 (step3 only), got {by_band[6]}"
    )
    for b in (0, 1, 2, 3, 4):
        assert abs(by_band[b]) < 1e-9, f"expected band{b} bandTimeMs == 0.0, got {by_band[b]}"
    by_band_pct = dict(zip(magbands["band"], magbands["bandTimePct"]))
    assert abs(by_band_pct[5] - (2000.0 / 3000.0 * 100.0)) < 1e-6, by_band_pct[5]
    assert abs(by_band_pct[6] - (1000.0 / 3000.0 * 100.0)) < 1e-6, by_band_pct[6]


def check_tier2_zoom_fidelity_fixture(tmp):
    """Tier 2 B2 pipeline-level check (isolated from B1's idle complexity): runs the clean
    doubling-zoom fixture (see :func:`build_zoom_fidelity_fragment`) through the full ``analyze()``
    pipeline and asserts ``avgZoomLog2W``/``drillingRateOctavesPerMin`` against their hand-derived
    values, plus B3's tercile auto-fallback (no ``baseMagnification``) and B4's "proxy-downsample"
    flag."""
    frag = build_zoom_fidelity_fragment()
    in_dir = os.path.join(tmp, "in_zoomfid")
    os.makedirs(in_dir, exist_ok=True)
    write_fragments_to_dir([frag], in_dir)
    out_dir = os.path.join(tmp, "out_zoomfid")
    analyze([in_dir], out_dir)

    metrics = pd.read_csv(os.path.join(out_dir, "metrics.csv"))
    assert len(metrics) == 1, len(metrics)
    row = metrics.iloc[0]

    assert abs(row["avgZoomLog2W"] - 0.5) < 1e-9, (
        f"expected avgZoomLog2W == 0.5 (see build_zoom_fidelity_fragment's docstring), "
        f"got {row['avgZoomLog2W']}"
    )
    assert abs(row["drillingRateOctavesPerMin"] - 60.0) < 1e-6, (
        f"expected drillingRateOctavesPerMin == 60.0, got {row['drillingRateOctavesPerMin']}"
    )
    assert row["idleMs"] == 0.0, "no idle gap in this fixture"
    assert abs(row["activeSpanMs"] - 2000.0) < 1e-9, row["activeSpanMs"]
    assert row["magnificationSource"] == "proxy-downsample", (
        "no baseMagnification on this fixture -> proxy-downsample"
    )

    magband_files = [f for f in os.listdir(out_dir) if f.startswith("magbands_")]
    assert len(magband_files) == 1, magband_files
    magbands = pd.read_csv(os.path.join(out_dir, magband_files[0]))
    assert (magbands["bandScheme"] == "tercile").all(), (
        "no baseMagnification -> canonical not computable -> auto-fallback to tercile"
    )
    assert len(magbands) == 3, len(magbands)


def check_tier2_magband_scheme_cli(tmp):
    """Tier 2 B3 CLI check: ``--magband-scheme tercile`` (``magband_scheme="tercile"``) FORCES the
    tercile scheme even for the idle fixture, whose ``baseMagnification``/``dsMilli`` make the
    canonical scheme computable and therefore the DEFAULT choice (see
    :func:`check_tier2_idle_fixture`)."""
    frag = build_idle_fragment()
    in_dir = os.path.join(tmp, "in_idle_tercile")
    os.makedirs(in_dir, exist_ok=True)
    write_fragments_to_dir([frag], in_dir)
    out_dir = os.path.join(tmp, "out_idle_tercile")
    analyze([in_dir], out_dir, magband_scheme="tercile")

    magband_files = [f for f in os.listdir(out_dir) if f.startswith("magbands_")]
    assert len(magband_files) == 1, magband_files
    magbands = pd.read_csv(os.path.join(out_dir, magband_files[0]))
    assert (magbands["bandScheme"] == "tercile").all(), (
        "--magband-scheme tercile should force tercile even when canonical is computable"
    )
    assert len(magbands) == 3, (
        f"tercile scheme should emit the default 3 bands, got {len(magbands)}"
    )


# ---------------------------------------------------------------------------
# Tier 3 C1 (docs/superpowers/specs/2026-07-23-phase3-analysis-enrichment.md, I-DT fixations)
# ---------------------------------------------------------------------------

def check_tier3_direct_unit_asserts():
    """Direct, pipeline-independent unit checks for the new Tier 3 C1 ``fixations_idt`` (and its
    summary-statistic wrappers) -- TDD-style asserts on hand-built inputs, bypassing the full
    ``analyze()`` pipeline entirely."""
    # --- degenerate inputs: not computable at all (None), never a crash ---
    assert bf_metrics.fixations_idt([]) is None, "fixations_idt should be None for an empty path"
    assert bf_metrics.fixations_idt(None) is None, "fixations_idt should be None for path=None"
    assert bf_metrics.fixations_idt([[0, 0, 0, 400]]) is None, (
        "fixations_idt should be None for a 1-point path"
    )
    assert math.isnan(bf_metrics.n_fixations(None)), "n_fixations should be blank (NaN) for None"
    assert math.isnan(bf_metrics.mean_fixation_ms(None))
    assert math.isnan(bf_metrics.median_fixation_ms(None))
    assert math.isnan(bf_metrics.sd_fixation_ms(None))
    assert math.isnan(bf_metrics.fixations_per_min(None, [[0, 0, 0, 400]]))

    # --- >=2 points but NO window ever reaches MIN_FIXATION_MS at all (too-short total span) ->
    # a real, well-defined [] (zero fixations found), NOT None/blank ---
    too_short_path = [[0, 0, 0, 400], [100, 0, 0, 400]]
    fx_short = bf_metrics.fixations_idt(too_short_path)
    assert fx_short == [], f"expected [] (zero fixations, not None) for a too-short path, got {fx_short}"
    assert bf_metrics.n_fixations(fx_short) == 0, "n_fixations should be 0 (not blank) for []"
    assert math.isnan(bf_metrics.mean_fixation_ms(fx_short)), (
        "mean_fixation_ms should be blank for zero fixations found"
    )
    assert math.isnan(bf_metrics.median_fixation_ms(fx_short))
    assert math.isnan(bf_metrics.sd_fixation_ms(fx_short))
    # active span IS positive here (100ms, no idle gap) -> fixationsPerMin is a well-defined 0.0,
    # not blank (a real "zero events over a real duration" rate).
    assert bf_metrics.fixations_per_min(fx_short, too_short_path) == 0.0, (
        "fixationsPerMin should be 0.0 (not blank) for zero fixations over a positive active span"
    )

    # --- >=2 points, total span DOES reach MIN_FIXATION_MS, but dispersion is always over
    # threshold for every candidate window (a jittery/noisy path) -> also a real [] ---
    always_over_threshold_path = [
        [0, 0, 0, 10],        # threshold = 0.25*10 = 2.5
        [125, 50, 50, 10],
        [250, 100, 100, 10],  # span p0->p2 = 250 >= 250; dispersion (100-0)+(100-0)=200 > 2.5
                               # -> reject, advance start by 1; from p1, span p1->p2=125<250, and
                               # no more points remain -> STOP with zero fixations.
    ]
    fx_disp = bf_metrics.fixations_idt(always_over_threshold_path)
    assert fx_disp == [], (
        f"expected [] for a path whose dispersion never drops to/below threshold, got {fx_disp}"
    )

    # --- zero ACTIVE SPAN (duplicate timestamps): fixations_idt still returns [] (well-defined,
    # not None -- the path has >=2 points), but fixationsPerMin must be blank (0/0 rate is
    # undefined), distinct from the too-short-path case above where active span was positive ---
    dup_ts_path = [[0, 0, 0, 400], [0, 0, 0, 400]]
    fx_dup = bf_metrics.fixations_idt(dup_ts_path)
    assert fx_dup == [], f"expected [] for a zero-duration 2-point path, got {fx_dup}"
    assert math.isnan(bf_metrics.fixations_per_min(fx_dup, dup_ts_path)), (
        "fixationsPerMin should be blank (NaN) when active span is zero, even with fixations=[]"
    )

    # --- step 4 ("advance start by ONE, not past the whole rejected window"): the first candidate
    # window [p0,p1] is over threshold and rejected; the NEXT window must be allowed to start at
    # p1 (not p2) -- i.e. p1 is reused as a fixation's first point despite having been part of the
    # rejected window. ---
    advance_by_one_path = [
        [0, 0, 0, 400],         # threshold(from p0) = 100
        [260, 1000, 0, 400],    # span p0->p1=260>=250; dispersion (1000-0)+0=1000 > 100 -> reject;
                                 # advance start to p1 (index 1), NOT to index 2.
        [520, 1001, 1, 400],    # from start=p1: span p1->p2=260>=250; w_start=w[p1]=400,
                                 # threshold=100; dispersion (1001-1000)+(1-0)=2<=100 -> candidate
                                 # OK; no more points to expand into.
    ]
    fx_adv = bf_metrics.fixations_idt(advance_by_one_path)
    assert fx_adv is not None and len(fx_adv) == 1, (
        f"expected exactly 1 fixation (starting at p1, after rejecting [p0,p1]), got {fx_adv}"
    )
    fxn = fx_adv[0]
    assert fxn["startMs"] == 260.0 and fxn["nPoints"] == 2, (
        f"expected the fixation to start at p1 (startMs=260, nPoints=2), got {fxn} -- if startMs "
        f"were 0 this would mean 'advance by one' was implemented as 'advance past the whole "
        f"window' instead"
    )
    assert abs(fxn["durationMs"] - 260.0) < 1e-9
    assert abs(fxn["centerImageX"] - 1000.5) < 1e-9
    assert abs(fxn["centerImageY"] - 0.5) < 1e-9

    # --- sdFixationMs: blank for exactly 1 fixation (not 0.0) -- distinct from the 0.0 sd of TWO
    # identical-duration fixations (see check_tier3_fixation_fixture) ---
    assert math.isnan(bf_metrics.sd_fixation_ms(fx_adv)), (
        "sd_fixation_ms should be blank (NaN) for a single fixation, not 0.0"
    )
    assert bf_metrics.n_fixations(fx_adv) == 1
    assert bf_metrics.mean_fixation_ms(fx_adv) == 260.0
    assert bf_metrics.median_fixation_ms(fx_adv) == 260.0

    # --- mean/median/sd over a THREE-fixation list with genuinely different durations, to exercise
    # the actual arithmetic (not just trivial all-equal/degenerate cases) ---
    synth_fixations = [
        {"durationMs": 300.0, "centerImageX": 0.0, "centerImageY": 0.0, "startMs": 0.0, "nPoints": 3},
        {"durationMs": 400.0, "centerImageX": 0.0, "centerImageY": 0.0, "startMs": 500.0, "nPoints": 3},
        {"durationMs": 500.0, "centerImageX": 0.0, "centerImageY": 0.0, "startMs": 1000.0, "nPoints": 3},
    ]
    assert bf_metrics.n_fixations(synth_fixations) == 3
    assert abs(bf_metrics.mean_fixation_ms(synth_fixations) - 400.0) < 1e-9
    assert abs(bf_metrics.median_fixation_ms(synth_fixations) - 400.0) < 1e-9
    # sample sd (ddof=1) of [300,400,500]: mean=400, sq devs=[10000,0,10000], sum=20000,
    # var=20000/2=10000, sd=100.0
    assert abs(bf_metrics.sd_fixation_ms(synth_fixations) - 100.0) < 1e-9, (
        bf_metrics.sd_fixation_ms(synth_fixations)
    )

    # ---- Final-review Finding 4 regression: an idle-flagged step (dt > IDLE_GAP_MS=60000) is a
    # HARD fixation-window boundary -- a window may never bridge it. Hand-derived (see
    # docs/superpowers/sdd/enrichment-finalfix-report.md): 4s dwell at (100,100), a 66s away-gap
    # (idle) with an otherwise near-stationary viewport either side, then a 1s dwell at ~(100,100).
    # PRE-FIX this bridged into ONE 71000ms fixation (nPoints=4); POST-FIX it must split into
    # exactly 2 fixations at the idle boundary.
    idle_gap_path = [
        [0, 100, 100, 400, 300],
        [4000, 100, 100, 400, 300],
        [70000, 101, 101, 400, 300],   # step1 (p1->p2) dt=66000 > IDLE_GAP_MS=60000 -> idle
        [71000, 100, 100, 400, 300],
    ]
    fx_idle = bf_metrics.fixations_idt(idle_gap_path)
    assert fx_idle is not None and len(fx_idle) == 2, (
        f"expected the idle gap to SPLIT the path into exactly 2 fixations (not 1 bridged "
        f"71000ms fixation), got {fx_idle}"
    )
    fx1, fx2 = fx_idle
    assert abs(fx1["startMs"] - 0.0) < 1e-9 and abs(fx1["durationMs"] - 4000.0) < 1e-9, fx1
    assert fx1["nPoints"] == 2 and abs(fx1["centerImageX"] - 100.0) < 1e-9, fx1
    assert abs(fx2["startMs"] - 70000.0) < 1e-9 and abs(fx2["durationMs"] - 1000.0) < 1e-9, fx2
    assert fx2["nPoints"] == 2 and abs(fx2["centerImageX"] - 100.5) < 1e-9, fx2
    assert abs(bf_metrics.n_fixations(fx_idle) - 2) < 1e-9
    assert abs(bf_metrics.mean_fixation_ms(fx_idle) - 2500.0) < 1e-9, (
        bf_metrics.mean_fixation_ms(fx_idle)
    )
    assert abs(bf_metrics.median_fixation_ms(fx_idle) - 2500.0) < 1e-9
    # sample sd (ddof=1) of [4000, 1000]: mean=2500, sq devs=[2250000,2250000], sum=4500000,
    # var=4500000, sd=sqrt(4500000)=2121.320343559643
    assert abs(bf_metrics.sd_fixation_ms(fx_idle) - 2121.320343559643) < 1e-6, (
        bf_metrics.sd_fixation_ms(fx_idle)
    )
    # activeSpanMs = (71000-0) - idleMs(66000) = 5000 -> fixationsPerMin = 2 / (5000/60000) = 24.0
    assert abs(bf_metrics.idle_ms(idle_gap_path) - 66000.0) < 1e-9
    assert abs(bf_metrics.active_span_ms(idle_gap_path) - 5000.0) < 1e-9
    assert abs(bf_metrics.fixations_per_min(fx_idle, idle_gap_path) - 24.0) < 1e-9, (
        bf_metrics.fixations_per_min(fx_idle, idle_gap_path)
    )
    # No-drift check: the pre-existing non-idle fixtures above (too_short_path, always_over_
    # threshold_path, dup_ts_path, advance_by_one_path, synth_fixations) contain NO step whose dt
    # exceeds IDLE_GAP_MS, so `idle_step_mask` is all-False for each and this fix is a no-op for
    # all of them -- already re-verified by the unmodified asserts above still passing.


def check_tier3_fixation_fixture(tmp):
    """Tier 3 C1 pipeline-level check: runs the hand-derivable fixation fixture (see
    :func:`build_fixation_fragment`) through the full ``analyze()`` pipeline and asserts every
    documented number -- ``metrics.csv``'s summary columns AND ``fixations_<slug>.csv``'s per-
    fixation rows -- against its hand-derived expected values."""
    frag = build_fixation_fragment()
    in_dir = os.path.join(tmp, "in_fixation")
    os.makedirs(in_dir, exist_ok=True)
    write_fragments_to_dir([frag], in_dir)
    out_dir = os.path.join(tmp, "out_fixation")
    analyze([in_dir], out_dir)

    metrics = pd.read_csv(os.path.join(out_dir, "metrics.csv"))
    assert len(metrics) == 1, len(metrics)
    row = metrics.iloc[0]

    assert row["nFixations"] == 2, f"expected nFixations == 2, got {row['nFixations']}"
    assert abs(row["meanFixationMs"] - 300.0) < 1e-9, row["meanFixationMs"]
    assert abs(row["medianFixationMs"] - 300.0) < 1e-9, row["medianFixationMs"]
    assert abs(row["sdFixationMs"] - 0.0) < 1e-9, (
        f"expected sdFixationMs == 0.0 (both fixations are exactly 300ms), got {row['sdFixationMs']}"
    )
    expected_fpm = 2.0 / (650.0 / 60000.0)
    assert abs(row["fixationsPerMin"] - expected_fpm) < 1e-6, (
        f"expected fixationsPerMin == {expected_fpm}, got {row['fixationsPerMin']}"
    )

    fixation_files = [f for f in os.listdir(out_dir) if f.startswith("fixations_")]
    assert len(fixation_files) == 1, fixation_files
    fixations = pd.read_csv(os.path.join(out_dir, fixation_files[0]))
    assert list(fixations.columns) == [
        "session", "idx", "startMs", "durationMs", "centerImageX", "centerImageY", "nPoints",
    ], fixations.columns.tolist()
    assert len(fixations) == 2, f"expected 2 fixation rows, got {len(fixations)}"

    f1 = fixations[fixations["idx"] == 1].iloc[0]
    assert f1["session"] == "fix1"
    assert abs(f1["startMs"] - 0.0) < 1e-9
    assert abs(f1["durationMs"] - 300.0) < 1e-9
    assert abs(f1["centerImageX"] - 101.0) < 1e-9
    assert abs(f1["centerImageY"] - 100.0) < 1e-9
    assert f1["nPoints"] == 3

    f2 = fixations[fixations["idx"] == 2].iloc[0]
    assert abs(f2["startMs"] - 350.0) < 1e-9
    assert abs(f2["durationMs"] - 300.0) < 1e-9
    assert abs(f2["centerImageX"] - 900.0) < 1e-9
    assert abs(f2["centerImageY"] - 900.0) < 1e-9
    assert f2["nPoints"] == 3


def check_tier4_direct_unit_asserts():
    """Direct, pipeline-independent unit checks for the new Tier 3 C2 (``mouse_raster_from_path``),
    C3 (``dtw_distance``), and C4 (``mean_segment_linearity``) functions -- TDD-style asserts on
    hand-built inputs, bypassing the full ``analyze()`` pipeline entirely."""
    # ---- C2: mouse_raster_from_path degenerate + sentinel-skip cases ----
    path_no_mouse = [[0, 0, 0, 400, 300], [100, 10, 0, 400, 300]]  # 5-element, no mouse data
    assert bf_metrics.mouse_raster_from_path(path_no_mouse, 100, 100, 2, 2) is None, (
        "mouse_raster_from_path should be None for a path with no schema/5 mouse data"
    )
    path_all_off = [
        [0, 0, 0, 400, 300, 1000, -1, -1],
        [100, 10, 0, 400, 300, 1000, -1, -1],
    ]
    assert bf_metrics.mouse_raster_from_path(path_all_off, 100, 100, 2, 2) is None, (
        "mouse_raster_from_path should be None when every sample is off-slide (zero on-slide points)"
    )
    # Sentinel-skip regression: point1's own dt-owning step is skipped because the step touches
    # the sentinel at point2 -- even though point1 ITSELF is on-slide. A wrong "bridge across the
    # sentinel" implementation would deposit weight at cell(1,1) too.
    path_mixed = [
        [0, 0, 0, 400, 300, 1000, 10, 10],    # on-slide, cell(0,0) [100x100 img, gw=gh=2 -> 50x50 cells]
        [100, 0, 0, 400, 300, 1000, 60, 60],  # on-slide, cell(1,1)
        [200, 0, 0, 400, 300, 1000, -1, -1],  # OFF-SLIDE sentinel
        [300, 0, 0, 400, 300, 1000, 20, 20],  # on-slide, cell(0,0)
    ]
    grid = bf_metrics.mouse_raster_from_path(path_mixed, 100, 100, 2, 2)
    assert grid is not None
    assert abs(grid[0] - 100.0) < 1e-9, (
        f"expected cell(0,0)==100 (step0's dt, owned by point0's on-slide cursor), got {grid}"
    )
    assert abs(grid[3] - 0.0) < 1e-9, (
        f"expected cell(1,1)==0 -- step1's dt must be dropped (touches the sentinel at point2), "
        f"not deposited at point1's own cell, got {grid}"
    )
    assert abs(grid[1]) < 1e-9 and abs(grid[2]) < 1e-9

    # Idle-exclusion regression (Tier 2 B1, reused via idle_step_mask): a step whose dt exceeds
    # IDLE_GAP_MS is skipped even though both its endpoints are on-slide -- the user stepped away,
    # so that interval's cursor position should contribute no dwell weight at all.
    path_idle = [
        [0, 0, 0, 400, 300, 1000, 10, 10],       # on-slide, cell(0,0)
        [70000, 0, 0, 400, 300, 1000, 60, 60],   # on-slide, cell(1,1) -- dt=70000 > IDLE_GAP_MS -> idle
        [70100, 0, 0, 400, 300, 1000, 20, 20],   # on-slide, cell(0,0) -- dt=100, active
    ]
    grid_idle = bf_metrics.mouse_raster_from_path(path_idle, 100, 100, 2, 2)
    assert grid_idle is not None
    assert abs(grid_idle[0] - 0.0) < 1e-9, (
        f"expected cell(0,0)==0 -- the idle step0 (dt=70000>IDLE_GAP_MS) must contribute no "
        f"weight even though point0's cursor sits there, got {grid_idle}"
    )
    assert abs(grid_idle[3] - 100.0) < 1e-9, (
        f"expected cell(1,1)==100 -- the active step1's dt, owned by point1's on-slide cursor, "
        f"got {grid_idle}"
    )

    # ---- Final-review Finding 2 regression: mouse_raster_from_path must NOT crash on a zero-size
    # grid (gw=0/gh=0) -- the column/row clamp resolves to -1 for a zero-size axis, so a naive
    # `grid[row, -1] += dt` on a genuinely size-(gh, 0) numpy array raises IndexError the moment
    # there is >=1 valid on-slide step. Returns None (the function's own "nothing measurable"
    # sentinel), matching mouseCoveragePct/mouseEntropy's blank-not-crash contract.
    path_zero_grid = [
        [0, 0, 0, 400, 300, 1000, 10, 10],
        [1000, 0, 0, 400, 300, 1000, 20, 20],
    ]
    assert bf_metrics.mouse_raster_from_path(path_zero_grid, 100, 100, 0, 5) is None, (
        "mouse_raster_from_path should return None (not crash) for a zero-size grid (gw=0)"
    )
    assert bf_metrics.mouse_raster_from_path(path_zero_grid, 100, 100, 5, 0) is None, (
        "mouse_raster_from_path should return None (not crash) for a zero-size grid (gh=0)"
    )

    # ---- C3: dtw_distance ----
    assert math.isnan(bf_metrics.dtw_distance([], [[0, 0, 0, 400]])), (
        "dtw_distance should be blank when path_a is empty"
    )
    assert math.isnan(bf_metrics.dtw_distance([[0, 0, 0, 400]], None)), (
        "dtw_distance should be blank when path_b is None"
    )
    # Invariance: pathB is pathA's (cx, cy) affine-transformed per axis with a POSITIVE scale
    # (2x + 100 on x, 3x - 50 on y) -- z-normalization removes both mean and scale, so pathB
    # z-normalizes IDENTICALLY to pathA on both axes -> the only-zero-cost alignment is the
    # diagonal i==j, which is also the DP's global minimum (every local cost is >=0) -> EXACTLY 0.0,
    # with zero manual arithmetic needed to derive this.
    path_a = [[0, 0, 0, 400], [100, 10, 5, 400], [200, 20, 10, 400], [300, 30, 15, 400]]
    path_b = [[t, 100 + 2 * cx, -50 + 3 * cy, w] for t, cx, cy, w in path_a]
    dtw_inv = bf_metrics.dtw_distance(path_a, path_b)
    assert abs(dtw_inv - 0.0) < 1e-9, f"expected dtwDistance == 0.0 (affine invariance), got {dtw_inv}"
    # Differing-shape known value: a horizontal 3-point line (cx=[0,1,2], cy=[0,0,0]) vs a vertical
    # 3-point line (cx=[0,0,0], cy=[0,1,2]) -- independently verified against the implementation
    # before this fixture was written: dtwDistance == 2*sqrt(2) == 2.8284271247461903.
    path_horiz = [[0, 0, 0, 400], [100, 1, 0, 400], [200, 2, 0, 400]]
    path_vert = [[0, 0, 0, 400], [100, 0, 1, 400], [200, 0, 2, 400]]
    dtw_cross = bf_metrics.dtw_distance(path_horiz, path_vert)
    assert abs(dtw_cross - 2.8284271247461903) < 1e-9, (
        f"expected dtwDistance == 2*sqrt(2) == 2.8284271247461903, got {dtw_cross}"
    )
    # Constant-axis z-norm guard: a path with cy all identical (sd==0 on that axis) must not
    # raise/NaN -- z-normalizes to all-0.0 on that axis (documented _zscore convention).
    path_const_y = [[0, 0, 5, 400], [100, 10, 5, 400], [200, 20, 5, 400]]
    dtw_const = bf_metrics.dtw_distance(path_const_y, path_const_y)
    assert abs(dtw_const - 0.0) < 1e-9, (
        f"self-comparison of a constant-y path should still be exactly 0.0, got {dtw_const}"
    )

    # ---- C4: mean_segment_linearity degenerate cases ----
    grid8 = [0.0] * 64
    grid8[0] = 1000.0
    grid8[27] = 900.0
    grid8[60] = 800.0
    grid8[61] = 700.0
    grid8[62] = 600.0
    IMG_W_T, IMG_H_T = 2000, 1500
    # <2 hotspots: a grid with only 1 cell total.
    assert math.isnan(bf_metrics.mean_segment_linearity(
        [[0, 0, 0, 400], [100, 1, 1, 400]], [5.0], 1, 1, 100, 100
    )), "mean_segment_linearity should be blank for a grid with <2 cells (<2 hotspots possible)"
    # <2 path points.
    assert math.isnan(bf_metrics.mean_segment_linearity(
        [[0, 0, 0, 400]], grid8, 8, 8, IMG_W_T, IMG_H_T
    )), "mean_segment_linearity should be blank for a <2-point path"
    # 0 boundary points: path never visits a hotspot cell.
    p_no_hit = [[0, 1400, 1000, 400], [100, 1410, 1010, 400]]
    assert math.isnan(bf_metrics.mean_segment_linearity(
        p_no_hit, grid8, 8, 8, IMG_W_T, IMG_H_T
    )), "mean_segment_linearity should be blank when the path never touches a hotspot cell"
    # exactly 1 boundary point: only 1 hotspot hit -> no "between consecutive boundaries" pair.
    p_one_hit = [[0, 1400, 1000, 400], [100, 50, 50, 400], [200, 1410, 1010, 400]]
    assert math.isnan(bf_metrics.mean_segment_linearity(
        p_one_hit, grid8, 8, 8, IMG_W_T, IMG_H_T
    )), "mean_segment_linearity should be blank with only 1 boundary point (no segment pair)"

    # ---- C4 dedup-fix regression: a dwell run (3 consecutive samples in ONE hotspot cell)
    # followed by a genuine transit to a SECOND hotspot must NOT inflate meanSegmentLinearity
    # toward 1.0 via trivial within-dwell 2-point segments -- see build_seglin_dwell_fragment's
    # docstring for the full hand derivation (independently derived from raw coordinates, not by
    # calling this function). PRE-FIX this fixture would have returned 0.9738334909707113 (mean of
    # [1.0, 1.0, 0.921500472912134] over 3 undeduped segments); POST-FIX it must collapse the
    # dwell run to a single boundary and return the ONE real transit segment's linearity instead.
    p_dwell = [
        [0, 50, 50, 400, 300],
        [100, 60, 55, 400, 300],
        [200, 70, 60, 400, 300],
        [300, 400, 100, 400, 300],
        [400, 800, 700, 400, 300],
    ]
    v_dwell = bf_metrics.mean_segment_linearity(p_dwell, grid8, 8, 8, IMG_W_T, IMG_H_T)
    assert abs(v_dwell - 0.9224688773734908) < 1e-9, (
        f"expected meanSegmentLinearity == 0.9224688773734908 (single collapsed transit segment "
        f"p0..p4), got {v_dwell}"
    )
    assert abs(v_dwell - 0.9738334909707113) > 1e-6, (
        "post-fix value must differ from the pre-fix-inflated 0.9738334909707113 -- if this "
        "assert fails, the dedup collapse regressed back to per-sample boundaries"
    )


def check_tier4_mouse_fixture(tmp):
    """Tier 3 C2 pipeline-level check: runs :func:`build_mouse_fixture` (2 schema/5 sessions, hand-
    derivable mouse dwell grids) through the full ``analyze()`` pipeline and asserts every
    documented number -- ``metrics.csv``'s ``mouseCoveragePct``/``mouseEntropy`` AND
    ``mouse_<slug>.csv``'s pairwise ``iou``/``coincidenceLevel`` -- against their hand-derived
    expected values."""
    fragments = build_mouse_fixture()
    in_dir = os.path.join(tmp, "in_mouse")
    os.makedirs(in_dir, exist_ok=True)
    write_fragments_to_dir(fragments, in_dir)
    out_dir = os.path.join(tmp, "out_mouse")
    analyze([in_dir], out_dir)

    metrics = pd.read_csv(os.path.join(out_dir, "metrics.csv"))
    assert len(metrics) == 2, len(metrics)
    row1 = metrics[metrics.session == "mouse1"].iloc[0]
    row2 = metrics[metrics.session == "mouse2"].iloc[0]

    assert abs(row1["mouseCoveragePct"] - (1.0 / 64.0 * 100.0)) < 1e-6, row1["mouseCoveragePct"]
    assert abs(row1["mouseEntropy"] - 0.0) < 1e-6, row1["mouseEntropy"]
    assert abs(row2["mouseCoveragePct"] - (2.0 / 64.0 * 100.0)) < 1e-6, row2["mouseCoveragePct"]
    assert abs(row2["mouseEntropy"] - 1.0) < 1e-6, row2["mouseEntropy"]

    mouse_files = [f for f in os.listdir(out_dir) if f.startswith("mouse_")]
    assert len(mouse_files) == 1, mouse_files
    mouse_df = pd.read_csv(os.path.join(out_dir, mouse_files[0]))
    assert len(mouse_df) == 4, f"expected 2x2=4 pairwise rows, got {len(mouse_df)}"

    cross = mouse_df[(mouse_df.sessionA == "mouse1") & (mouse_df.sessionB == "mouse2")].iloc[0]
    assert abs(cross["iou"] - 0.5) < 1e-9, f"expected iou(mouse1,mouse2) == 0.5, got {cross['iou']}"

    diag1 = mouse_df[(mouse_df.sessionA == "mouse1") & (mouse_df.sessionB == "mouse1")].iloc[0]
    assert abs(diag1["coincidenceLevel"] - 0.5) < 1e-9, (
        f"expected coincidenceLevel == 0.5 (diagonal-reuse row, first session), got {diag1['coincidenceLevel']}"
    )
    diag2 = mouse_df[(mouse_df.sessionA == "mouse2") & (mouse_df.sessionB == "mouse2")].iloc[0]
    assert pd.isna(diag2["coincidenceLevel"]), (
        "coincidenceLevel should be blank on every diagonal row except the first session's"
    )


def check_mouse_icc_fixture(tmp):
    """PT2 (docs/superpowers/specs/2026-07-25-enrichment-polish.md P2) pipeline-level check: runs
    :func:`build_mouse_icc_fixture` (2 schema/5 sessions with an identical mouse path, so their
    resampled mouse-dwell grids are identical arrays) through the full ``analyze()`` pipeline and
    asserts ``mouse_<slug>.csv``'s new ``mouseICC`` column is exactly ``1.0`` on the
    diagonal-reuse row (the first session) and blank on every other row -- plus the mirrored
    ``summary.md`` "cursor agreement" line."""
    fragments = build_mouse_icc_fixture()
    in_dir = os.path.join(tmp, "in_mouse_icc")
    os.makedirs(in_dir, exist_ok=True)
    write_fragments_to_dir(fragments, in_dir)
    out_dir = os.path.join(tmp, "out_mouse_icc")
    analyze([in_dir], out_dir)

    mouse_files = [f for f in os.listdir(out_dir) if f.startswith("mouse_")]
    assert len(mouse_files) == 1, mouse_files
    mouse_df = pd.read_csv(os.path.join(out_dir, mouse_files[0]))
    assert list(mouse_df.columns) == ["sessionA", "sessionB", "cc", "iou", "coincidenceLevel", "mouseICC"], (
        mouse_df.columns.tolist()
    )
    assert len(mouse_df) == 4, f"expected 2x2=4 pairwise rows, got {len(mouse_df)}"

    diag1 = mouse_df[(mouse_df.sessionA == "micc1") & (mouse_df.sessionB == "micc1")].iloc[0]
    assert abs(diag1["mouseICC"] - 1.0) < 1e-9, (
        f"expected mouseICC == 1.0 (identical mouse-dwell grids, diagonal-reuse row), "
        f"got {diag1['mouseICC']}"
    )
    diag2 = mouse_df[(mouse_df.sessionA == "micc2") & (mouse_df.sessionB == "micc2")].iloc[0]
    assert pd.isna(diag2["mouseICC"]), (
        "mouseICC should be blank on every diagonal row except the first session's"
    )
    cross = mouse_df[(mouse_df.sessionA == "micc1") & (mouse_df.sessionB == "micc2")].iloc[0]
    assert pd.isna(cross["mouseICC"]), "mouseICC should be blank on off-diagonal rows"

    with open(os.path.join(out_dir, "summary.md"), encoding="utf-8") as fh:
        summary_text = fh.read()
    assert "cursor agreement: mean pairwise mouse CC = 1.000, mouse ICC(2,1) = 1.000" in summary_text, (
        "expected the new PT2 'cursor agreement' summary.md line with meanPairwiseMouseCC/"
        "mouseICC both 1.000 (identical mouse-dwell grids)"
    )


def check_tier4_seglin_fixture(tmp):
    """Tier 3 C4 pipeline-level check: runs :func:`build_seglin_fragment` (a single path with a
    known 2-boundary hotspot split, colinear segment) through the full ``analyze()`` pipeline and
    asserts ``meanSegmentLinearity == 1.0`` exactly."""
    frag = build_seglin_fragment()
    in_dir = os.path.join(tmp, "in_seglin")
    os.makedirs(in_dir, exist_ok=True)
    write_fragments_to_dir([frag], in_dir)
    out_dir = os.path.join(tmp, "out_seglin")
    analyze([in_dir], out_dir)

    metrics = pd.read_csv(os.path.join(out_dir, "metrics.csv"))
    assert len(metrics) == 1, len(metrics)
    row = metrics.iloc[0]
    assert abs(row["meanSegmentLinearity"] - 1.0) < 1e-9, (
        f"expected meanSegmentLinearity == 1.0 (single colinear segment), got {row['meanSegmentLinearity']}"
    )
    # Bonus sanity (not exact-value asserted): the whole-path linearity is materially lower than
    # the segment's, illustrating the Roa-Pena whole-vs-segment contrast the spec cites.
    assert row["linearity"] < row["meanSegmentLinearity"], (
        row["linearity"], row["meanSegmentLinearity"],
    )


def check_tier4_seglin_dwell_fixture(tmp):
    """C4 dedup-fix pipeline-level check: runs :func:`build_seglin_dwell_fragment` (a dwell run of
    3 consecutive samples in one hotspot cell, then a genuine transit to a second hotspot) through
    the full ``analyze()`` pipeline and asserts ``meanSegmentLinearity`` equals the hand-derived
    POST-fix value (single collapsed transit segment), NOT the pre-fix-inflated value (mean of two
    trivial 1.0 within-dwell segments plus the real transit segment) -- see the fixture's docstring
    for the full derivation of both numbers."""
    frag = build_seglin_dwell_fragment()
    in_dir = os.path.join(tmp, "in_seglin_dwell")
    os.makedirs(in_dir, exist_ok=True)
    write_fragments_to_dir([frag], in_dir)
    out_dir = os.path.join(tmp, "out_seglin_dwell")
    analyze([in_dir], out_dir)

    metrics = pd.read_csv(os.path.join(out_dir, "metrics.csv"))
    assert len(metrics) == 1, len(metrics)
    row = metrics.iloc[0]
    assert abs(row["meanSegmentLinearity"] - 0.9224688773734908) < 1e-9, (
        f"expected meanSegmentLinearity == 0.9224688773734908 (post-fix, dwell run collapsed to "
        f"a single boundary), got {row['meanSegmentLinearity']}"
    )
    assert abs(row["meanSegmentLinearity"] - 0.9738334909707113) > 1e-6, (
        "must differ from the pre-fix-inflated value 0.9738334909707113 (mean including two "
        "trivial within-dwell 2-point segments) -- if this fails, the dedup regressed"
    )


def check_pt3_direct_unit_asserts():
    """PT3 (docs/superpowers/specs/2026-07-25-enrichment-polish.md P3): direct, pipeline-
    independent unit checks for ``mean_segment_linearity_roi`` -- TDD-style asserts on hand-built
    inputs, bypassing the full ``analyze()`` pipeline entirely. Masks are hand-built boolean lists
    (NOT run through ``rasterize_feature_collection``), so these asserts are independent of the
    rasterizer's own correctness -- the rasterizer's cell-center-containment behaviour is verified
    separately in :func:`check_pt3_roi_seglin_fixture`'s full-pipeline run."""
    gw = gh = 4
    img_w = img_h = 400
    mask_cell5 = [False] * 16
    mask_cell5[5] = True  # cell(row1, col1)

    # ---- no annotations at all (empty mask) -> blank ----
    p_any = [[0, 50, 50, 400], [100, 150, 150, 400]]
    assert math.isnan(bf_metrics.mean_segment_linearity_roi(
        p_any, [False] * 16, gw, gh, img_w, img_h
    )), "mean_segment_linearity_roi should be blank when the mask has no True cells at all"

    # ---- <2 path points -> blank ----
    assert math.isnan(bf_metrics.mean_segment_linearity_roi(
        [[0, 150, 150, 400]], mask_cell5, gw, gh, img_w, img_h
    )), "mean_segment_linearity_roi should be blank for a <2-point path"
    assert math.isnan(bf_metrics.mean_segment_linearity_roi(
        [], mask_cell5, gw, gh, img_w, img_h
    )), "mean_segment_linearity_roi should be blank for an empty path"

    # ---- path never enters the annotated region -> 0 boundaries -> blank ----
    p_never_enters = [[0, 50, 50, 400], [100, 350, 50, 400], [200, 50, 350, 400]]
    assert math.isnan(bf_metrics.mean_segment_linearity_roi(
        p_never_enters, mask_cell5, gw, gh, img_w, img_h
    )), "mean_segment_linearity_roi should be blank when the path never enters the ROI"

    # ---- exactly 1 ROI-entry boundary (enters once, never re-enters) -> blank ----
    p_one_entry = [[0, 50, 50, 400], [100, 150, 150, 400], [200, 160, 140, 400]]
    assert math.isnan(bf_metrics.mean_segment_linearity_roi(
        p_one_entry, mask_cell5, gw, gh, img_w, img_h
    )), "mean_segment_linearity_roi should be blank with only 1 ROI-entry boundary (no segment pair)"

    # ---- i==0-already-inside boundary case: the path STARTS inside the ROI (no preceding
    # OUTSIDE point exists at all), then exits, then re-enters -> boundary_idx=[0,2], 1 segment.
    # None of the fixtures above exercise this branch (every other path starts OUTSIDE) --
    # `inside and not prev_inside` is True at i=0 because `prev_inside` is initialized False, so
    # this is a real, distinct code path (spec: "i==0, or the previous point's cell was OUTSIDE").
    # Hand-derived: net=dist(p0,p2)=dist((150,150),(180,120))=sqrt(30^2+30^2)=42.42640687119285;
    # total=dist(p0,p1)+dist(p1,p2)=dist((150,150),(50,50))+dist((50,50),(180,120))
    #      =sqrt(20000)+sqrt(21800)=289.06958683964353 -> linearity=0.14676883630351673.
    p_start_inside = [
        [0, 150, 150, 400],   # cell(1,1), INSIDE -> BOUNDARY 1 (i==0, no preceding point)
        [100, 50, 50, 400],   # cell(0,0), OUTSIDE -> exit
        [200, 180, 120, 400], # cell(1,1), INSIDE -> BOUNDARY 2 (prev OUTSIDE)
    ]
    v_start_inside = bf_metrics.mean_segment_linearity_roi(
        p_start_inside, mask_cell5, gw, gh, img_w, img_h
    )
    assert abs(v_start_inside - 0.14676883630351673) < 1e-9, (
        f"expected meanSegmentLinearityROI == 0.14676883630351673 (i==0-already-inside boundary "
        f"case), got {v_start_inside}"
    )

    # ---- dedup regression + exact-value assert: see build_roi_seglin_fragment's docstring for
    # the full hand derivation (independently derived from raw coordinates, not by calling this
    # function). A dwell run of 3 consecutive inside-cell samples, followed by a genuine transit
    # out and back in, must collapse to exactly 2 boundaries (1 segment), NOT 4 boundaries (3
    # segments, 2 of them trivial 2-point 1.0-linearity runs) ----
    p_dwell_roi = [
        [0, 50, 50, 400, 300],
        [100, 150, 150, 400, 300],
        [200, 160, 140, 400, 300],
        [300, 140, 160, 400, 300],
        [400, 350, 50, 400, 300],
        [500, 50, 350, 400, 300],
        [600, 180, 120, 400, 300],
    ]
    v_roi = bf_metrics.mean_segment_linearity_roi(p_dwell_roi, mask_cell5, gw, gh, img_w, img_h)
    assert abs(v_roi - 0.0438310715803678) < 1e-9, (
        f"expected meanSegmentLinearityROI == 0.0438310715803678 (single collapsed-dedup transit "
        f"segment p1..p6), got {v_roi}"
    )
    assert abs(v_roi - 0.687040133821826) > 1e-6, (
        "value must differ from the naive no-dedup mean 0.687040133821826 (2 trivial 2-point "
        "1.0-linearity segments + the real transit) -- if this fails, the ROI-entry boundary "
        "detection regressed to per-sample (undeduped) boundaries"
    )


def check_pt3_roi_seglin_fixture(tmp):
    """PT3 (docs/superpowers/specs/2026-07-25-enrichment-polish.md P3) pipeline-level check: runs
    :func:`build_roi_seglin_fragment` (a single path + one rectangular annotation) through the
    full ``analyze()`` pipeline and asserts ``meanSegmentLinearityROI`` equals the hand-derived
    value, exercising both the dwell-run dedup (3 consecutive inside-cell points collapse to ONE
    boundary) and the rasterizer's cell-center-containment behaviour end-to-end (unlike
    :func:`check_pt3_direct_unit_asserts`, which hand-builds the mask directly)."""
    frag = build_roi_seglin_fragment()
    in_dir = os.path.join(tmp, "in_roi_seglin")
    os.makedirs(in_dir, exist_ok=True)
    write_fragments_to_dir([frag], in_dir)
    out_dir = os.path.join(tmp, "out_roi_seglin")
    analyze([in_dir], out_dir)

    metrics = pd.read_csv(os.path.join(out_dir, "metrics.csv"))
    assert len(metrics) == 1, len(metrics)
    row = metrics.iloc[0]
    assert abs(row["meanSegmentLinearityROI"] - 0.0438310715803678) < 1e-9, (
        f"expected meanSegmentLinearityROI == 0.0438310715803678 (single collapsed-dedup transit "
        f"segment p1..p6), got {row['meanSegmentLinearityROI']}"
    )
    assert abs(row["meanSegmentLinearityROI"] - 0.687040133821826) > 1e-6, (
        "value must differ from the naive no-dedup mean 0.687040133821826 -- if this fails, the "
        "ROI-entry boundary detection regressed to per-sample (undeduped) boundaries"
    )
    # meanSegmentLinearity (the hotspot-based, PRE-EXISTING column) must be untouched by this new
    # column's addition -- it has its own, unrelated hand-derivable value here, but the point of
    # this assert is only that the column exists and is a valid [0,1] number (not the ROI value).
    assert not pd.isna(row["meanSegmentLinearity"]), "meanSegmentLinearity should still be populated"


def check_pt4_magband_agreement_fixture(tmp):
    """PT4 (docs/superpowers/specs/2026-07-25-enrichment-polish.md P4) pipeline-level check: runs
    :func:`build_magband_agreement_fixture` (2 sessions, BYTE-IDENTICAL path/baseMagnification)
    through the full ``analyze()`` pipeline and asserts ``magband_agreement_<slug>.csv`` has
    exactly the 2 expected bands, ascending, each with the hand-derived exact
    ``meanPairwiseCC == 1.0`` / ``coincidenceLevel == 1.0`` (identical per-band dwell grids)."""
    fragments = build_magband_agreement_fixture()
    in_dir = os.path.join(tmp, "in_magband_agreement")
    os.makedirs(in_dir, exist_ok=True)
    write_fragments_to_dir(fragments, in_dir)
    out_dir = os.path.join(tmp, "out_magband_agreement")
    analyze([in_dir], out_dir)

    files = [f for f in os.listdir(out_dir) if f.startswith("magband_agreement_")]
    assert len(files) == 1, files
    df = pd.read_csv(os.path.join(out_dir, files[0]))
    assert list(df.columns) == ["band", "nSessions", "meanPairwiseCC", "coincidenceLevel"], (
        df.columns.tolist()
    )
    assert list(df["band"]) == ["4-10x", "20-40x"], (
        f"expected exactly bands ['4-10x', '20-40x'] in ascending-magnification order, got "
        f"{list(df['band'])}"
    )
    for _, r in df.iterrows():
        assert int(r["nSessions"]) == 2, r
        assert abs(r["meanPairwiseCC"] - 1.0) < 1e-9, (
            f"expected meanPairwiseCC == 1.0 (identical per-band dwell grids), got {r['meanPairwiseCC']}"
        )
        assert abs(r["coincidenceLevel"] - 1.0) < 1e-9, (
            f"expected coincidenceLevel == 1.0, got {r['coincidenceLevel']}"
        )


def check_pt4_magband_agreement_frac_fixture(tmp):
    """PT4 parity-robustness check (per advisor review): runs
    :func:`build_magband_agreement_frac_fixture` (3 sessions, disjoint per-session dwell positions,
    2 of 3 native grids resampled up to the slide's common (8,8) grid) through the full
    ``analyze()`` pipeline and asserts the hand-derived FRACTIONAL ``meanPairwiseCC`` (not 1.0, not
    0.0) and the exact ``coincidenceLevel == 0.0`` (disjoint supports -- no cell is ever shared by
    >=2 readers)."""
    fragments = build_magband_agreement_frac_fixture()
    in_dir = os.path.join(tmp, "in_magband_agreement_frac")
    os.makedirs(in_dir, exist_ok=True)
    write_fragments_to_dir(fragments, in_dir)
    out_dir = os.path.join(tmp, "out_magband_agreement_frac")
    analyze([in_dir], out_dir)

    files = [f for f in os.listdir(out_dir) if f.startswith("magband_agreement_")]
    assert len(files) == 1, files
    df = pd.read_csv(os.path.join(out_dir, files[0]))
    assert list(df["band"]) == ["4-10x", "20-40x"], list(df["band"])
    for _, r in df.iterrows():
        assert int(r["nSessions"]) == 3, r
        assert abs(r["meanPairwiseCC"] - (-0.0439088905099674)) < 1e-9, (
            f"expected meanPairwiseCC == -0.0439088905099674 (hand-derived disjoint-support "
            f"Pearson correlation across 3 sessions), got {r['meanPairwiseCC']}"
        )
        # Bite check (per advisor review): a regression that collapsed disjoint-support grids to a
        # degenerate 1.0/0.0 value must be caught, not silently pass a loose bounds check.
        assert abs(r["meanPairwiseCC"] - 1.0) > 1e-6, "meanPairwiseCC must not degenerate to 1.0"
        assert abs(r["meanPairwiseCC"]) > 1e-6, "meanPairwiseCC must not degenerate to 0.0"
        assert abs(r["coincidenceLevel"] - 0.0) < 1e-9, (
            f"expected coincidenceLevel == 0.0 (disjoint per-session dwell, no shared cell), "
            f"got {r['coincidenceLevel']}"
        )


def check_pt4_tercile_scheme_no_file(tmp):
    """PT4 (docs/superpowers/specs/2026-07-25-enrichment-polish.md P4): running
    :func:`build_magband_agreement_fixture` (2 sessions that WOULD be canonical-scheme by default,
    see :func:`check_pt4_magband_agreement_fixture`) under ``--magband-scheme tercile`` must yield
    NO ``magband_agreement_<slug>.csv`` at all -- every session's ``scheme_used`` becomes
    ``"tercile"`` under the forced CLI flag, so ``n_canonical_sessions == 0 < 2`` and the file-level
    gate fails, exactly like the null-``baseMagnification`` case."""
    fragments = build_magband_agreement_fixture()
    in_dir = os.path.join(tmp, "in_magband_agreement_tercile")
    os.makedirs(in_dir, exist_ok=True)
    write_fragments_to_dir(fragments, in_dir)
    out_dir = os.path.join(tmp, "out_magband_agreement_tercile")
    analyze([in_dir], out_dir, magband_scheme="tercile")

    assert not [f for f in os.listdir(out_dir) if f.startswith("magband_agreement_")], (
        "magband_agreement_<slug>.csv should NOT be written under --magband-scheme tercile, even "
        "when >=2 sessions would otherwise qualify for the canonical scheme"
    )
    # Sanity: the pre-existing magbands_<slug>.csv IS still written (untouched by this new gate),
    # forced to tercile for both sessions.
    magband_files = [f for f in os.listdir(out_dir) if f.startswith("magbands_")]
    assert len(magband_files) == 1, magband_files
    magbands = pd.read_csv(os.path.join(out_dir, magband_files[0]))
    assert (magbands["bandScheme"] == "tercile").all(), (
        "--magband-scheme tercile should force tercile for every session"
    )


def check_pt4_magband_agreement_partial_fixture(tmp):
    """PT4 row-skip check (per advisor review -- the hard-constraints list explicitly names "a band
    with only 1 dwelling session (row skipped)" as a blank-not-crash case): runs
    :func:`build_magband_agreement_partial_fixture` (2 sessions, one dwelling in both canonical
    bands, the other in only one) through the full ``analyze()`` pipeline and asserts
    ``magband_agreement_<slug>.csv`` has EXACTLY 1 row (``"4-10x"``, the shared band) -- the
    ``"20-40x"`` band, dwelled on by only 1 session, must be silently dropped, not emitted as a row
    of NaNs."""
    fragments = build_magband_agreement_partial_fixture()
    in_dir = os.path.join(tmp, "in_magband_agreement_partial")
    os.makedirs(in_dir, exist_ok=True)
    write_fragments_to_dir(fragments, in_dir)
    out_dir = os.path.join(tmp, "out_magband_agreement_partial")
    analyze([in_dir], out_dir)

    files = [f for f in os.listdir(out_dir) if f.startswith("magband_agreement_")]
    assert len(files) == 1, files
    df = pd.read_csv(os.path.join(out_dir, files[0]))
    assert list(df["band"]) == ["4-10x"], (
        f"expected exactly 1 row (band '4-10x'; '20-40x' has only 1 dwelling session and must be "
        f"dropped), got {list(df['band'])}"
    )
    row = df.iloc[0]
    assert int(row["nSessions"]) == 2, row
    assert abs(row["meanPairwiseCC"] - 1.0) < 1e-9, (
        f"expected meanPairwiseCC == 1.0 (identical per-band dwell grids), got {row['meanPairwiseCC']}"
    )
    assert abs(row["coincidenceLevel"] - 1.0) < 1e-9, row["coincidenceLevel"]


def check_tier6_direct_unit_asserts():
    """Direct, pipeline-independent unit checks for the new Tier 3 C6 functions (``js_divergence``,
    ``top_k_frac_mask``/``precision_recall_at_topk``, ``visit_count_grid``/``visit_count_jaccard``,
    ``annotated_area_union_px``) -- TDD-style asserts on hand-built inputs, bypassing the full
    ``analyze()`` pipeline entirely."""
    # ---- js_divergence: base-2, symmetric, bounded [0,1] ----
    # Identical distributions -> exactly 0.0 (zero-safe convention, no EPS floor).
    assert bf_metrics.js_divergence([3.0, 1.0, 0.0, 6.0], [3.0, 1.0, 0.0, 6.0]) == 0.0
    # Fully disjoint 2-cell distributions -> maximum base-2 JSD == 1.0 EXACTLY.
    jsd_disjoint = bf_metrics.js_divergence([1.0, 0.0], [0.0, 1.0])
    assert abs(jsd_disjoint - 1.0) < 1e-12, f"expected JSD([1,0],[0,1]) == 1.0, got {jsd_disjoint}"
    # Partial overlap (each a 2-of-4-cell uniform distribution, sharing exactly 1 cell) -> 0.5
    # EXACTLY -- hand-derived: P=[.5,.5,0,0], Q=[0,.5,.5,0], M=[.25,.5,.25,0];
    # KL(P||M)=.5*log2(2)+.5*log2(1)=.5; KL(Q||M)=.5*log2(1)+.5*log2(2)=.5; JSD=.5*.5+.5*.5=.5.
    jsd_partial = bf_metrics.js_divergence([1.0, 1.0, 0.0, 0.0], [0.0, 1.0, 1.0, 0.0])
    assert abs(jsd_partial - 0.5) < 1e-12, f"expected JSD == 0.5, got {jsd_partial}"
    # Symmetry: JSD(a,b) == JSD(b,a).
    jsd_rev = bf_metrics.js_divergence([0.0, 1.0, 1.0, 0.0], [1.0, 1.0, 0.0, 0.0])
    assert abs(jsd_partial - jsd_rev) < 1e-12, "js_divergence must be symmetric"
    # Both-all-zero -> pinned convention 0.0 (never NaN/crash).
    assert bf_metrics.js_divergence([0.0, 0.0], [0.0, 0.0]) == 0.0
    # One all-zero vs a real distribution -> 0.5 EXACTLY (P contributes 0 by the zero-safe
    # convention; Q contributes its own full self-entropy-vs-half-mass term) -- NOT 1.0, NOT NaN.
    jsd_one_zero = bf_metrics.js_divergence([0.0, 0.0], [1.0, 0.0])
    assert abs(jsd_one_zero - 0.5) < 1e-12, f"expected JSD(all-zero, point-mass) == 0.5, got {jsd_one_zero}"

    # ---- top_k_frac_mask / precision_recall_at_topk ----
    # Tie-inclusive cutoff: grid of 10 cells, 3 tied at the top value -> frac=0.10 wants k=1, but
    # the tie means the mask includes all 3 (superset of k, per the spec's ">=cutoff" rule).
    tie_grid = [5.0, 5.0, 5.0, 1.0, 1.0, 1.0, 1.0, 1.0, 1.0, 1.0]
    tie_mask = bf_metrics.top_k_frac_mask(tie_grid, 0.10)
    assert list(tie_mask) == [True, True, True, False, False, False, False, False, False, False], (
        list(tie_mask)
    )
    # Clean k=1 (no ties): 10 distinct descending values, ROI = first 2 cells.
    distinct_grid = [10.0, 9.0, 8.0, 7.0, 6.0, 5.0, 4.0, 3.0, 2.0, 1.0]
    roi_first_two = [True, True] + [False] * 8
    precision, recall = bf_metrics.precision_recall_at_topk(distinct_grid, roi_first_two, 0.10)
    assert abs(precision - 1.0) < 1e-12 and abs(recall - 0.5) < 1e-12, (precision, recall)
    # Blank when the ROI mask is empty.
    p_blank, r_blank = bf_metrics.precision_recall_at_topk(distinct_grid, [False] * 10, 0.10)
    assert math.isnan(p_blank) and math.isnan(r_blank), (p_blank, r_blank)
    # Blank when the grid (hence topK) is empty.
    p_empty, r_empty = bf_metrics.precision_recall_at_topk([], [], 0.10)
    assert math.isnan(p_empty) and math.isnan(r_empty), (p_empty, r_empty)

    # ---- Final-review Finding 3 regression: sparse/focused grid where fewer than k=ceil(0.10*n)
    # cells are nonzero -> cutoff falls to 0.0. PRE-FIX, `grid >= 0.0` matched EVERY cell (the whole
    # grid, not just the reader's top-K), so a reader whose top-K region never touched the ROI at
    # all still reported recall=1.0 (opposite of reality). A 10x10 (n=100) grid, only 5 cells
    # nonzero (~100, at flat indices 0-4 = row0 col0-4), ROI = the DISJOINT bottom half (row 5-9,
    # 50 cells, flat indices 50-99) -- zero overlap with the 5 attended cells by construction.
    n_sparse = 100
    k_sparse = 10  # ceil(0.10 * 100)
    sparse_grid = [0.0] * n_sparse
    for c in range(5):
        sparse_grid[c] = 100.0
    sparse_roi = [False] * n_sparse
    for i in range(50, 100):
        sparse_roi[i] = True
    sparse_mask = bf_metrics.top_k_frac_mask(sparse_grid, 0.10)
    assert int(sparse_mask.sum()) == 5, (
        f"expected top_k_frac_mask to select exactly the 5 strictly-positive cells (cutoff=0.0 "
        f"with k={k_sparse} > 5 nonzero cells), NOT the whole {n_sparse}-cell grid -- got "
        f"{int(sparse_mask.sum())} cells selected"
    )
    sparse_precision, sparse_recall = bf_metrics.precision_recall_at_topk(
        sparse_grid, sparse_roi, 0.10
    )
    assert abs(sparse_precision - 0.0) < 1e-12, (
        f"expected precisionAtTopK == 0.0 (the reader's 5 attended cells are disjoint from the "
        f"ROI), got {sparse_precision}"
    )
    assert abs(sparse_recall - 0.0) < 1e-12, (
        f"expected recall == 0.0 for a reader who never touched the ROI, got {sparse_recall} -- "
        f"the pre-fix bug reported this as 1.0 (the whole-grid-as-topK degradation)"
    )
    # No-drift check for the DENSE/non-degenerate case (cutoff > 0, the guard is a no-op): the
    # existing distinct_grid/roi_first_two case above (precision=1.0, recall=0.5) is unchanged by
    # this fix -- reasserted here as an explicit side-by-side confirmation, in addition to being
    # covered unmodified above.
    precision_dense_recheck, recall_dense_recheck = bf_metrics.precision_recall_at_topk(
        distinct_grid, roi_first_two, 0.10
    )
    assert abs(precision_dense_recheck - 1.0) < 1e-12 and abs(recall_dense_recheck - 0.5) < 1e-12, (
        "dense/non-degenerate precisionAtTopK/recall must NOT drift after the strictly-positive "
        f"guard, got {(precision_dense_recheck, recall_dense_recheck)}"
    )

    # ---- visit_count_grid / visit_count_jaccard ----
    dwell4 = [100.0, 10.0, 5.0, 1.0]
    visit_seq = [0, 1, 2, 1, 2, 1, 2, 1, 2, 1, 2]  # cell0 once, cell1 x5, cell2 x5
    visit_grid = bf_metrics.visit_count_grid(visit_seq, 2, 2)
    assert list(visit_grid) == [1.0, 5.0, 5.0, 0.0], list(visit_grid)
    # dwell top-2 = {0,1} (100,10); visit top-2 = {1,2} (5,5, ascending-index tie-break) ->
    # jaccard = |{1}| / |{0,1,2}| = 1/3 EXACTLY.
    jaccard = bf_metrics.visit_count_jaccard(dwell4, 2, 2, visit_seq, top_n=2)
    assert abs(jaccard - (1.0 / 3.0)) < 1e-12, f"expected visitCountJaccard == 1/3, got {jaccard}"
    # Degenerate: a zero-size grid (0 cells) -> both hotspot sets empty -> blank.
    assert math.isnan(bf_metrics.visit_count_jaccard([], 0, 0, [], top_n=5))

    # ---- Final-review Finding 1 regression: visit_count_grid must NOT crash on a zero-size grid
    # (gw=0) fed a NON-EMPTY visited-cell sequence -- this is exactly what analyze() produces when
    # a schema-valid fragment records gridWidth=0: visited_sequence's col-clamp resolves every
    # entry to -1, so a naive `counts[idx] += 1` on a genuinely size-0 array raises IndexError
    # (unlike the existing `visit_count_jaccard([], 0, 0, [], ...)` assert above, whose EMPTY seq
    # never entered the crashing loop body at all -- that assert alone does not exercise this bug).
    crash_seq = [-1, -1, -1]  # visited_sequence's actual output shape for gw=0
    zero_grid_counts = bf_metrics.visit_count_grid(crash_seq, 0, 5)
    assert list(zero_grid_counts) == [], (
        f"expected an EMPTY array (not a crash) for visit_count_grid on a zero-size grid, got "
        f"{list(zero_grid_counts)}"
    )
    assert math.isnan(bf_metrics.visit_count_jaccard([], 0, 5, crash_seq, top_n=5)), (
        "visitCountJaccard should still be blank (not crash) when the visited sequence is "
        "non-empty but the grid itself is zero-size"
    )

    # ---- Incidental parity fix (surfaced by the Finding 1/2 zero-size-grid guards above,
    # previously unreachable behind their crash): cc() on two zero-length grids -- e.g. the
    # self-comparison diagonal row in compare_<slug>.csv for a single zero-size-grid session --
    # must return 0.0 ("correlation undefined"), matching this function's own docstring contract
    # and the R port's pre-existing `length(a) < 2` guard, NOT NaN (numpy's std() of an empty
    # array is nan, not exactly 0.0, so the old `a.std() == 0` guard alone silently missed this
    # one degenerate case and fell through to a NaN corrcoef).
    assert bf_metrics.cc([], []) == 0.0, (
        f"expected cc([], []) == 0.0 (correlation undefined for an empty grid), got "
        f"{bf_metrics.cc([], [])}"
    )

    # ---- annotated_area_union_px: reuses the existing overlap_fc regression fixture (outer
    # [20,80]x[20,80] + inner [40,60]x[40,60] nested, 10x10 grid over a 100x100 image) already
    # built later in this file's inline overlap-mask test -- re-derived here standalone so this
    # function has no ordering dependency on it.
    overlap_gw = overlap_gh = 10
    overlap_img_w = overlap_img_h = 100
    overlap_fc = {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "geometry": {
                    "type": "Polygon",
                    "coordinates": [[[20, 20], [80, 20], [80, 80], [20, 80], [20, 20]]],
                },
                "properties": {"name": "tumor"},
            },
            {
                "type": "Feature",
                "geometry": {
                    "type": "Polygon",
                    "coordinates": [[[40, 40], [60, 40], [60, 60], [40, 60], [40, 40]]],
                },
                "properties": {"name": "focus"},
            },
        ],
    }
    overlap_mask = rasterize_feature_collection(overlap_fc, overlap_gw, overlap_gh, overlap_img_w, overlap_img_h)
    union_area = bf_metrics.annotated_area_union_px(overlap_mask, overlap_gw, overlap_gh, overlap_img_w, overlap_img_h)
    sum_area = annotations_area_px(overlap_fc)
    assert abs(union_area - 3600.0) < 1e-6, (
        f"expected annotatedAreaUnionPx == 3600.0 (36 raster cells x 10x10 px^2 each), got {union_area}"
    )
    assert abs(sum_area - 4000.0) < 1e-6, (
        f"expected sum-based annotatedAreaPx == 4000.0 (3600 outer + 400 inner, double-counting "
        f"the nested overlap), got {sum_area}"
    )
    assert union_area < sum_area, (
        f"annotatedAreaUnionPx ({union_area}) should be < the sum-based annotatedAreaPx "
        f"({sum_area}) for overlapping/nested annotations"
    )
    # 0.0 for an all-False (no annotations) mask.
    assert bf_metrics.annotated_area_union_px(
        np.zeros(overlap_gw * overlap_gh, dtype=bool), overlap_gw, overlap_gh, overlap_img_w, overlap_img_h
    ) == 0.0


def check_tier6_c6_fixture(tmp):
    """Tier 3 C6 pipeline-level check: runs :func:`build_c6_fixture` (2 sessions, an overlapping
    annotation pair, a path, and a ``--roi``-driven reference mask) through the full ``analyze()``
    pipeline and asserts every hand-derived number documented in the fixture's own docstring:
    ``compare_<slug>.csv``'s ``jsDivergence``, ``reference_<slug>.csv``'s ``precisionAtTopK``/
    ``recall``, ``metrics.csv``'s ``annotatedAreaUnionPx``/``annotatedAreaPx``, and
    ``consensus_count_<slug>.csv``'s per-cell reader counts. ``visitCountJaccard`` is only
    bounds-checked here (``[0, 1]``) -- the pipeline's ``HOTSPOT_TOP_N=5`` value is NOT the same
    hand-derived ``top_n=2`` case asserted exactly in :func:`check_tier6_direct_unit_asserts`; its
    exactness is instead carried by the Python<->R parity diff (see t6-report.md)."""
    fragments = build_c6_fixture()
    in_dir = os.path.join(tmp, "in_c6")
    os.makedirs(in_dir, exist_ok=True)
    write_fragments_to_dir(fragments, in_dir)
    roi_path = os.path.join(tmp, "c6_roi.geojson")
    with open(roi_path, "w", encoding="utf-8") as fh:
        json.dump(build_c6_roi_fc(), fh)
    out_dir = os.path.join(tmp, "out_c6")
    analyze([in_dir], out_dir, roi=roi_path)

    metrics = pd.read_csv(os.path.join(out_dir, "metrics.csv"))
    assert len(metrics) == 2, len(metrics)
    row_a = metrics[metrics.session == "c6a"].iloc[0]
    row_b = metrics[metrics.session == "c6b"].iloc[0]

    # --- annotatedAreaUnionPx / annotatedAreaPx (metrics.csv) ---
    assert abs(row_a["annotatedAreaUnionPx"] - 40000.0) < 1e-6, row_a["annotatedAreaUnionPx"]
    assert abs(row_a["annotatedAreaPx"] - 54400.0) < 1e-6, row_a["annotatedAreaPx"]
    assert row_a["annotatedAreaUnionPx"] < row_a["annotatedAreaPx"], (
        "annotatedAreaUnionPx should be < the sum-based annotatedAreaPx for overlapping annotations"
    )
    assert abs(row_b["annotatedAreaUnionPx"] - 0.0) < 1e-9, row_b["annotatedAreaUnionPx"]
    assert abs(row_b["annotatedAreaPx"] - 0.0) < 1e-9, row_b["annotatedAreaPx"]

    # --- visitCountJaccard (metrics.csv): c6a has a path -> populated, bounded [0,1]; c6b has no
    # path at all -> blank ---
    assert pd.notna(row_a["visitCountJaccard"]), "c6a has a path -- visitCountJaccard should be populated"
    assert 0.0 <= row_a["visitCountJaccard"] <= 1.0, row_a["visitCountJaccard"]
    assert pd.isna(row_b["visitCountJaccard"]), (
        f"c6b has no path -- visitCountJaccard should be blank, got {row_b['visitCountJaccard']}"
    )

    # --- compare_<slug>.csv: jsDivergence -- diagonal 0.0, cross-pair 0.5 EXACTLY (both directions) ---
    compare_files = [f for f in os.listdir(out_dir) if f.startswith("compare_")]
    assert len(compare_files) == 1, compare_files
    compare = pd.read_csv(os.path.join(out_dir, compare_files[0]))
    assert "jsDivergence" in compare.columns, compare.columns.tolist()
    diag_a = compare[(compare.sessionA == "c6a") & (compare.sessionB == "c6a")].iloc[0]
    diag_b = compare[(compare.sessionA == "c6b") & (compare.sessionB == "c6b")].iloc[0]
    assert abs(diag_a["jsDivergence"] - 0.0) < 1e-9, diag_a["jsDivergence"]
    assert abs(diag_b["jsDivergence"] - 0.0) < 1e-9, diag_b["jsDivergence"]
    cross_ab = compare[(compare.sessionA == "c6a") & (compare.sessionB == "c6b")].iloc[0]
    cross_ba = compare[(compare.sessionA == "c6b") & (compare.sessionB == "c6a")].iloc[0]
    assert abs(cross_ab["jsDivergence"] - 0.5) < 1e-9, (
        f"expected jsDivergence(c6a,c6b) == 0.5, got {cross_ab['jsDivergence']}"
    )
    assert abs(cross_ba["jsDivergence"] - 0.5) < 1e-9, (
        f"expected jsDivergence(c6b,c6a) == 0.5 (symmetric), got {cross_ba['jsDivergence']}"
    )

    # --- reference_<slug>.csv (--roi, no --reference -- both sessions appear): precisionAtTopK/
    # recall ---
    ref_files = [f for f in os.listdir(out_dir) if f.startswith("reference_")]
    assert len(ref_files) == 1, ref_files
    ref = pd.read_csv(os.path.join(out_dir, ref_files[0]))
    assert {"precisionAtTopK", "recall"} <= set(ref.columns), ref.columns.tolist()
    assert set(ref["session"]) == {"c6a", "c6b"}, (
        f"expected both sessions in reference_<slug>.csv (roi-only, no --reference), got "
        f"{ref['session'].tolist()}"
    )
    ref_a = ref[ref.session == "c6a"].iloc[0]
    ref_b = ref[ref.session == "c6b"].iloc[0]
    assert abs(ref_a["precisionAtTopK"] - 1.0) < 1e-9, ref_a["precisionAtTopK"]
    assert abs(ref_a["recall"] - 0.5) < 1e-9, ref_a["recall"]
    assert abs(ref_b["precisionAtTopK"] - 0.5) < 1e-9, ref_b["precisionAtTopK"]
    assert abs(ref_b["recall"] - 0.25) < 1e-9, ref_b["recall"]

    # --- consensus_count_<slug>.csv: exactly 3 rows ---
    cc_files = [f for f in os.listdir(out_dir) if f.startswith("consensus_count_")]
    assert len(cc_files) == 1, cc_files
    cc = pd.read_csv(os.path.join(out_dir, cc_files[0]))
    assert list(cc.columns) == ["cellRow", "cellCol", "nReaders"], cc.columns.tolist()
    got = {(int(r.cellRow), int(r.cellCol)): int(r.nReaders) for _, r in cc.iterrows()}
    assert got == {(0, 0): 1, (0, 1): 2, (2, 2): 1}, got


def check_finalfix_zerogrid_path_fixture(tmp):
    """Polish final-review root-cause fix (docs/superpowers/sdd/polish-finalfix-report.md): a
    schema-valid ``gridWidth=0``/``gridHeight=5`` fragment WITH a path is now REJECTED AT LOAD by
    :func:`blinded_focus.io._is_valid_fragment`'s ``gw>0 and gh>0`` guard -- it never enters the
    batch at all, so the ``visit_count_grid`` ``IndexError`` this fixture used to trigger (via
    :func:`blinded_focus.metrics.visited_sequence` clamping every point to cell index ``-1`` at
    this degenerate resolution) is unreachable by construction, not merely caught downstream.
    Confirms both the direct load-time rejection and that a batch consisting ONLY of this
    fragment completes with zero rows (no crash, no metrics.csv row -- exactly the degrade a
    malformed/unreadable fragment already gets)."""
    frag = build_zerogrid_path_fragment()
    in_dir = os.path.join(tmp, "in_zerogrid_path")
    os.makedirs(in_dir, exist_ok=True)
    write_fragments_to_dir([frag], in_dir)

    loaded = bf_io.load_fragments([in_dir])
    assert loaded == [], (
        f"a gridWidth=0 fragment must be rejected at load, got {len(loaded)} fragment(s)"
    )

    out_dir = os.path.join(tmp, "out_zerogrid_path")
    rows = analyze([in_dir], out_dir)  # must not raise
    assert rows == [], f"a batch with only a zero-dim-grid fragment must yield 0 rows, got {len(rows)}"
    metrics = pd.read_csv(os.path.join(out_dir, "metrics.csv"))
    assert len(metrics) == 0, len(metrics)


def check_finalfix_zerogrid_mouse_fixture(tmp):
    """Polish final-review root-cause fix (docs/superpowers/sdd/polish-finalfix-report.md): a
    schema/5 ``gridWidth=0``/``gridHeight=5`` fragment WITH on-slide mouse data is now REJECTED AT
    LOAD by the same ``gw>0 and gh>0`` guard -- the ``mouse_raster_from_path`` ``IndexError`` this
    fixture used to trigger is unreachable by construction. Mirrors
    :func:`check_finalfix_zerogrid_path_fixture`'s two-level assert (direct load rejection + a
    solo-fragment batch completing with zero rows)."""
    frag = build_zerogrid_mouse_fragment()
    in_dir = os.path.join(tmp, "in_zerogrid_mouse")
    os.makedirs(in_dir, exist_ok=True)
    write_fragments_to_dir([frag], in_dir)

    loaded = bf_io.load_fragments([in_dir])
    assert loaded == [], (
        f"a gridWidth=0 fragment must be rejected at load, got {len(loaded)} fragment(s)"
    )

    out_dir = os.path.join(tmp, "out_zerogrid_mouse")
    rows = analyze([in_dir], out_dir)  # must not raise
    assert rows == [], f"a batch with only a zero-dim-grid fragment must yield 0 rows, got {len(rows)}"
    metrics = pd.read_csv(os.path.join(out_dir, "metrics.csv"))
    assert len(metrics) == 0, len(metrics)


DEGENERATE_PLUS_NORMAL_SLIDE_KEY = "sha256:selftest-slide-polish-degenerate-plus-normal-0001"
#: Polish final-review fixture (Finding 2's realistic trigger): ONE ``gridWidth=0`` fragment (same
#: shape as :func:`build_zerogrid_path_fragment`, but sharing a slideKey with a normal session
#: instead of being alone on its own slide) + ONE normal, full-grid session -- exercises the
#: partial-skip path through :func:`blinded_focus.io.group_by_slide`/``analyze()``'s per-slide
#: loop: the degenerate fragment is silently dropped at :func:`blinded_focus.io.load_fragments`
#: time (never reaches ``by_session``/``sessions``), while the normal session on the SAME slide
#: processes completely unaffected -- a single-slide batch that is partly, not wholly, degenerate.
def build_degenerate_plus_normal_fragments():
    degenerate = _finalfix_fragment(
        "degen1", 3, [], 0, 5, 2000, 1500, 2250, 10,
        path=[[t * 250, 100 + t, 100 + t, 400, 300] for t in range(10)],
        slide_key=DEGENERATE_PLUS_NORMAL_SLIDE_KEY,
    )
    normal_grid = _n_nonzero_grid(10)
    normal = _finalfix_fragment(
        "normal1", 3, normal_grid, GW, GH, IMG_W, IMG_H, 2500, 10,
        path=[[t * 250, 100 + t, 100 + t, 400, 300] for t in range(10)],
        slide_key=DEGENERATE_PLUS_NORMAL_SLIDE_KEY,
    )
    return [degenerate, normal]


def check_polish_degenerate_plus_normal_fixture(tmp):
    """Polish final-review pipeline-level check: a slide carrying ONE degenerate
    (``gridWidth=0``) fragment ALONGSIDE one normal fragment must complete with exactly 1 row (the
    normal session) -- the degenerate fragment is dropped at load (never even reaches the slide's
    session grouping), and its presence must not perturb or abort processing of its normal slide-
    mate."""
    frags = build_degenerate_plus_normal_fragments()
    in_dir = os.path.join(tmp, "in_degenerate_plus_normal")
    os.makedirs(in_dir, exist_ok=True)
    write_fragments_to_dir(frags, in_dir)

    loaded = bf_io.load_fragments([in_dir])
    assert len(loaded) == 1 and loaded[0]["sessionId"] == "normal1", (
        f"expected only the normal session to survive load, got "
        f"{[f['sessionId'] for f in loaded]}"
    )

    out_dir = os.path.join(tmp, "out_degenerate_plus_normal")
    rows = analyze([in_dir], out_dir)  # must not raise
    assert len(rows) == 1, f"expected exactly 1 row (normal session only), got {len(rows)}"
    assert rows[0]["session"] == "normal1", rows[0]["session"]
    metrics = pd.read_csv(os.path.join(out_dir, "metrics.csv"))
    assert len(metrics) == 1, len(metrics)
    assert metrics.iloc[0]["session"] == "normal1", metrics.iloc[0]["session"]
    assert metrics.iloc[0]["pathPoints"] == 10, metrics.iloc[0]["pathPoints"]


CANONICAL_DEGENERATE_SLIDE_KEY = "sha256:selftest-slide-polish-canonical-degenerate-0001"
#: Polish final-review fixture (Finding 3's realistic trigger, now moot post-root-fix but locked in
#: as a regression guard): ONE ``gridWidth=0`` fragment sharing a slide with TWO normal,
#: canonical-scheme-computable sessions (known ``baseMagnification`` + ``dsMilli``-carrying path,
#: same recipe :func:`build_pt4_magband_agreement_fixture`-style fixtures use) -- exercises PT4's
#: ``magband_agreement_<slug>.csv`` (needs >=2 canonical-scheme sessions) alongside a degenerate
#: slide-mate that never reaches that computation at all (dropped at load).
def build_canonical_degenerate_fragments():
    degenerate = _finalfix_fragment(
        "cdegen1", 4, [], 0, 5, 2000, 1500, 10000, 40,
        path=_make_path_v4(2, 2, n=40, seed=501),
        slide_key=CANONICAL_DEGENERATE_SLIDE_KEY,
    )
    f1 = _fragment(
        "cnorm1", 4, _n_nonzero_grid(10), 10000, 40,
        path=_make_path_v4(2, 2, n=40, seed=601), base_magnification=40.0,
        slide_key=CANONICAL_DEGENERATE_SLIDE_KEY,
    )
    f2 = _fragment(
        "cnorm2", 4, _n_nonzero_grid(10), 10000, 40,
        path=_make_path_v4(2, 2, n=40, seed=602), base_magnification=40.0,
        slide_key=CANONICAL_DEGENERATE_SLIDE_KEY,
    )
    return [degenerate, f1, f2]


def check_polish_canonical_degenerate_fixture(tmp):
    """Polish final-review pipeline-level check: a slide with a degenerate (``gridWidth=0``)
    fragment PLUS two normal canonical-scheme sessions must complete, write
    ``magband_agreement_<slug>.csv`` from the two normal sessions alone (the degenerate one never
    reaches the per-band raster/resample step -- dropped at load), and not crash."""
    frags = build_canonical_degenerate_fragments()
    in_dir = os.path.join(tmp, "in_canonical_degenerate")
    os.makedirs(in_dir, exist_ok=True)
    write_fragments_to_dir(frags, in_dir)
    out_dir = os.path.join(tmp, "out_canonical_degenerate")
    rows = analyze([in_dir], out_dir)  # must not raise
    assert len(rows) == 2, f"expected 2 rows (degenerate session dropped at load), got {len(rows)}"
    sessions = sorted(r["session"] for r in rows)
    assert sessions == ["cnorm1", "cnorm2"], sessions

    slug = bf_io.slug(CANONICAL_DEGENERATE_SLIDE_KEY)
    agreement_path = os.path.join(out_dir, f"magband_agreement_{slug}.csv")
    assert os.path.isfile(agreement_path), (
        f"expected magband_agreement_{slug}.csv (2 canonical-scheme sessions), not found"
    )
    agreement = pd.read_csv(agreement_path)
    assert len(agreement) >= 1, "expected at least one band row"
    assert (agreement["nSessions"] == 2).all(), (
        f"every emitted band should reflect exactly the 2 normal sessions, got "
        f"{agreement['nSessions'].tolist()}"
    )


NONNUMERIC_BASEMAG_SLIDE_KEY = "sha256:selftest-slide-polish-nonnumeric-basemag-0001"
#: Polish final-review fixture (Finding 1): a schema/4 session with a VALID grid, a real
#: ``dsMilli``-carrying path (so ``point_zoom``'s ``has_ds`` branch is exercised, the actual crash
#: path -- see :func:`blinded_focus.metrics.point_zoom`'s docstring), and a
#: ``baseMagnification`` that is present but NON-NUMERIC (``"unknown"``) -- schema-valid, since the
#: field is typed loosely by the recorder. Must process exactly like ``base_magnification=None``:
#: ``magnificationSource=="proxy-downsample"``, canonical scheme not computable -> tercile
#: fallback, no crash anywhere in the ``avgZoom``/.../``magnificationSource`` chain.
def build_nonnumeric_basemag_fragment():
    return _fragment(
        "nonnum1", 4, _n_nonzero_grid(10), 10000, 40,
        path=_make_path_v4(2, 2, n=40, seed=701), base_magnification="unknown",
        slide_key=NONNUMERIC_BASEMAG_SLIDE_KEY,
    )


def check_polish_nonnumeric_basemag_fixture(tmp):
    """Polish final-review Finding 1 pipeline-level check: a fragment with a valid grid and a
    ``dsMilli``-carrying path but a non-numeric ``baseMagnification`` ("unknown") must complete
    the full ``analyze()`` pipeline (no crash anywhere in the ``point_zoom``-derived metric chain
    or the ``magnificationSource``/canonical-band assignment), with
    ``magnificationSource=="proxy-downsample"`` and the canonical scheme auto-falling back to
    ``"tercile"`` (mirrors the existing null-``baseMagnification`` degrade exactly)."""
    frag = build_nonnumeric_basemag_fragment()
    in_dir = os.path.join(tmp, "in_nonnumeric_basemag")
    os.makedirs(in_dir, exist_ok=True)
    write_fragments_to_dir([frag], in_dir)
    out_dir = os.path.join(tmp, "out_nonnumeric_basemag")
    rows = analyze([in_dir], out_dir)  # must not raise
    assert len(rows) == 1, len(rows)
    row = rows[0]
    assert row["magnificationSource"] == "proxy-downsample", row["magnificationSource"]
    # A non-numeric baseMagnification renders BLANK, matching R's as.numeric()->NA->blank -- closing
    # the prior Python-passthrough-string vs R-blank divergence (same non-numeric-field parity
    # discipline already applied to confidence/promptShownMs/sessionId).
    assert row["baseMagnification"] == "", (
        f"non-numeric baseMagnification should render blank for R-parity, "
        f"got {row['baseMagnification']!r}"
    )

    metrics = pd.read_csv(os.path.join(out_dir, "metrics.csv"))
    assert len(metrics) == 1, len(metrics)
    assert metrics.iloc[0]["magnificationSource"] == "proxy-downsample", (
        metrics.iloc[0]["magnificationSource"]
    )

    slug = bf_io.slug(NONNUMERIC_BASEMAG_SLIDE_KEY)
    magbands_path = os.path.join(out_dir, f"magbands_{slug}.csv")
    assert os.path.isfile(magbands_path), f"expected magbands_{slug}.csv, not found"
    magbands = pd.read_csv(magbands_path)
    assert (magbands["bandScheme"] == "tercile").all(), (
        f"a non-numeric baseMagnification is not canonical-computable -> must fall back to "
        f"tercile for every row, got {magbands['bandScheme'].unique().tolist()}"
    )


MOUSE_ICC_ALLZERO_SLIDE_KEY = "sha256:selftest-slide-polish-mouse-icc-allzero-0001"
#: Polish final-review fixture (refuted-but-worth-a-guard, per
#: docs/superpowers/sdd/polish-finalfix-report.md): 2 schema/5 sessions on one slide -- one whose
#: cursor is the off-viewer sentinel ``(-1, -1)`` at EVERY tick (so its point-based mouse-dwell
#: grid, :func:`blinded_focus.metrics.mouse_raster_from_path`, is a legitimate ALL-ZERO array, not
#: ``None`` -- there IS on-slide viewport data, just no on-slide CURSOR data) alongside one normal
#: session with real on-slide mouse movement. Locks in that ``icc()``'s two-way-ANOVA formula
#: handles a constant (all-zero) column without dividing by zero / returning NaN, and -- the actual
#: point of this fixture -- that Python and R compute the IDENTICAL ``mouseICC`` value for this
#: input (both close to 0, since one "rater" contributes zero variance and zero covariance with
#: the other).
def build_mouse_icc_allzero_fixture():
    grid = _n_nonzero_grid(10)
    real_path = [
        [0, 500, 400, 400, 300, 1000, 60, 50],
        [1000, 600, 450, 400, 300, 1000, 90, 80],
        [2000, 700, 500, 400, 300, 1000, 120, 110],
        [3000, 650, 470, 400, 300, 1000, 100, 90],
    ]
    offslide_path = [
        [0, 500, 400, 400, 300, 1000, -1, -1],
        [1000, 600, 450, 400, 300, 1000, -1, -1],
        [2000, 700, 500, 400, 300, 1000, -1, -1],
        [3000, 650, 470, 400, 300, 1000, -1, -1],
    ]
    f_real = _fragment(
        "micc-real", 5, grid, 3000, 4, path=[list(p) for p in real_path],
        slide_key=MOUSE_ICC_ALLZERO_SLIDE_KEY,
    )
    f_zero = _fragment(
        "micc-zero", 5, grid, 3000, 4, path=[list(p) for p in offslide_path],
        slide_key=MOUSE_ICC_ALLZERO_SLIDE_KEY,
    )
    return [f_real, f_zero]


def check_polish_mouse_icc_allzero_fixture(tmp):
    """Polish final-review pipeline-level check: a slide with one all-off-slide-cursor session
    (all-zero mouse-dwell grid) and one normal-mouse session must complete without crash, and
    ``mouse_<slug>.csv``'s ``mouseICC`` (diagonal-reuse row) must be a finite number close to 0.0
    (numerically compared against R's output separately, in the cross-language parity check)."""
    frags = build_mouse_icc_allzero_fixture()
    in_dir = os.path.join(tmp, "in_mouse_icc_allzero")
    os.makedirs(in_dir, exist_ok=True)
    write_fragments_to_dir(frags, in_dir)
    out_dir = os.path.join(tmp, "out_mouse_icc_allzero")
    analyze([in_dir], out_dir)  # must not raise

    slug = bf_io.slug(MOUSE_ICC_ALLZERO_SLIDE_KEY)
    mouse_path = os.path.join(out_dir, f"mouse_{slug}.csv")
    assert os.path.isfile(mouse_path), f"expected mouse_{slug}.csv, not found"
    mouse_df = pd.read_csv(mouse_path)
    diag_rows = mouse_df[mouse_df["mouseICC"].notna()]
    assert len(diag_rows) == 1, f"expected exactly 1 non-blank mouseICC row, got {len(diag_rows)}"
    icc_val = float(diag_rows.iloc[0]["mouseICC"])
    assert math.isfinite(icc_val), f"mouseICC should be finite, got {icc_val}"
    assert abs(icc_val) < 0.5, f"expected mouseICC near 0.0 for one all-zero + one real grid, got {icc_val}"


def check_finalfix_topk_sparse_fixture(tmp):
    """Final-review Finding 3 pipeline-level check: runs :func:`build_topk_sparse_fragment` (a
    focused/sparse reader whose top-K cutoff falls to 0.0) through the full ``analyze()``
    pipeline with ``--roi`` set to a region DISJOINT from every attended cell, and asserts
    ``reference_<slug>.csv``'s ``precisionAtTopK``/``recall`` are the correct ``0.0`` -- NOT the
    pre-fix bug's ``1.0``/ROI-area-fraction values."""
    frag = build_topk_sparse_fragment()
    in_dir = os.path.join(tmp, "in_topk_sparse")
    os.makedirs(in_dir, exist_ok=True)
    write_fragments_to_dir([frag], in_dir)
    roi_path = os.path.join(tmp, "topk_sparse_roi.geojson")
    with open(roi_path, "w", encoding="utf-8") as fh:
        json.dump(build_topk_sparse_roi_fc(), fh)
    out_dir = os.path.join(tmp, "out_topk_sparse")
    analyze([in_dir], out_dir, roi=roi_path)

    ref_files = [f for f in os.listdir(out_dir) if f.startswith("reference_")]
    assert len(ref_files) == 1, ref_files
    ref = pd.read_csv(os.path.join(out_dir, ref_files[0]))
    row = ref[ref.session == "topk-sparse1"].iloc[0]
    assert abs(row["precisionAtTopK"] - 0.0) < 1e-9, (
        f"expected precisionAtTopK == 0.0 (disjoint ROI), got {row['precisionAtTopK']} -- the "
        f"pre-fix bug would report 0.5 (the ROI's area fraction of the whole grid)"
    )
    assert abs(row["recall"] - 0.0) < 1e-9, (
        f"expected recall == 0.0 (reader never touched the ROI), got {row['recall']} -- the "
        f"pre-fix bug would report 1.0 unconditionally"
    )


def check_finalfix_idle_fixation_fixture(tmp):
    """Final-review Finding 4 pipeline-level check: runs the hand-derivable idle-gap fixation
    fixture (:func:`build_idle_fixation_fragment`) through the full ``analyze()`` pipeline and
    asserts every documented number -- ``metrics.csv``'s summary columns AND
    ``fixations_<slug>.csv``'s per-fixation rows -- against the hand-derived split (2 fixations),
    NOT the pre-fix bridged single 71000ms fixation."""
    frag = build_idle_fixation_fragment()
    in_dir = os.path.join(tmp, "in_idle_fixation")
    os.makedirs(in_dir, exist_ok=True)
    write_fragments_to_dir([frag], in_dir)
    out_dir = os.path.join(tmp, "out_idle_fixation")
    analyze([in_dir], out_dir)

    metrics = pd.read_csv(os.path.join(out_dir, "metrics.csv"))
    assert len(metrics) == 1, len(metrics)
    row = metrics.iloc[0]

    assert row["nFixations"] == 2, (
        f"expected nFixations == 2 (idle-split), got {row['nFixations']} -- the pre-fix bug "
        f"bridged the whole 71s span into a single fixation (nFixations==1)"
    )
    assert abs(row["meanFixationMs"] - 2500.0) < 1e-6, row["meanFixationMs"]
    assert abs(row["medianFixationMs"] - 2500.0) < 1e-6, row["medianFixationMs"]
    assert abs(row["sdFixationMs"] - 2121.320343559643) < 1e-6, row["sdFixationMs"]
    assert abs(row["idleMs"] - 66000.0) < 1e-6, row["idleMs"]
    assert abs(row["activeSpanMs"] - 5000.0) < 1e-6, row["activeSpanMs"]
    expected_fpm = 24.0
    assert abs(row["fixationsPerMin"] - expected_fpm) < 1e-6, (
        f"expected fixationsPerMin == {expected_fpm}, got {row['fixationsPerMin']}"
    )

    fixation_files = [f for f in os.listdir(out_dir) if f.startswith("fixations_")]
    assert len(fixation_files) == 1, fixation_files
    fixations = pd.read_csv(os.path.join(out_dir, fixation_files[0]))
    assert len(fixations) == 2, f"expected 2 fixation rows (idle-split), got {len(fixations)}"

    f1 = fixations[fixations["idx"] == 1].iloc[0]
    assert abs(f1["startMs"] - 0.0) < 1e-9
    assert abs(f1["durationMs"] - 4000.0) < 1e-9
    assert abs(f1["centerImageX"] - 100.0) < 1e-9
    assert abs(f1["centerImageY"] - 100.0) < 1e-9
    assert f1["nPoints"] == 2

    f2 = fixations[fixations["idx"] == 2].iloc[0]
    assert abs(f2["startMs"] - 70000.0) < 1e-9
    assert abs(f2["durationMs"] - 1000.0) < 1e-9
    assert abs(f2["centerImageX"] - 100.5) < 1e-9
    assert abs(f2["centerImageY"] - 100.5) < 1e-9
    assert f2["nPoints"] == 2


# ---------------------------------------------------------------------------
# P1 selftest coverage gaps (docs/superpowers/specs/2026-07-25-enrichment-polish.md): logged Minors
# from the enrichment-cycle final review -- consensus_count_<slug>.csv only ever exercised at 2
# sessions, meanDiff's n>=2-per-group guard only ever exercised at n=0 (avgZoom) and zero-variance
# (dwellInAnnotationPct) -- never the n=1 boundary -- and the calibration summary
# (calibrationGap/brierScore/confidenceAccuracyR) never independently value-asserted at all.
# ---------------------------------------------------------------------------

CONSENSUS3_SLIDE_KEY = "sha256:selftest-slide-consensus3-0001"
#: consensus_count_<slug>.csv 3-SESSION fixture (the Tier 3 C6 fixture above only covers 2). A
#: minimal 2x2 grid (gw=gh=2 for all 3 sessions -> _target_grid_dims picks (tw,th)=(2,2) too, so
#: resampled==native -- no resample-interaction to reason about). Every session's cell(0,0) is its
#: own per-session maximum (normalise_max -> 1.0 > HOTSPOT_THRESH_FRAC=0.5), so all 3 dwell on it;
#: each session ALSO has one other cell at norm value 0.6 (> 0.5, clear of the strict-> boundary),
#: unique to that session: d3a -> cell(0,1), d3b -> cell(1,0), d3c -> cell(1,1). Hand-derived
#: nReaders: (0,0) -> 3 (every session), (0,1) -> 1 (d3a only), (1,0) -> 1 (d3b only), (1,1) -> 1
#: (d3c only) -- exactly 4 rows.
def build_consensus3_fixture():
    grid_a = [100.0, 60.0, 0.0, 0.0]
    grid_b = [100.0, 0.0, 60.0, 0.0]
    grid_c = [100.0, 0.0, 0.0, 60.0]
    return [
        _finalfix_fragment("d3a", 2, grid_a, 2, 2, 200, 200, 3000, 5, slide_key=CONSENSUS3_SLIDE_KEY),
        _finalfix_fragment("d3b", 2, grid_b, 2, 2, 200, 200, 3000, 5, slide_key=CONSENSUS3_SLIDE_KEY),
        _finalfix_fragment("d3c", 2, grid_c, 2, 2, 200, 200, 3000, 5, slide_key=CONSENSUS3_SLIDE_KEY),
    ]


def check_consensus3_fixture(tmp):
    """P1 selftest coverage gap: runs :func:`build_consensus3_fixture` (3 sessions, not just the
    Tier 3 C6 fixture's 2) through the full ``analyze()`` pipeline and asserts
    ``consensus_count_<slug>.csv``'s per-cell reader counts reach ``nReaders==3`` for the one cell
    every session dwells on, plus the exact 4-row set (see the fixture's own docstring for the hand
    derivation)."""
    fragments = build_consensus3_fixture()
    in_dir = os.path.join(tmp, "in_consensus3")
    os.makedirs(in_dir, exist_ok=True)
    write_fragments_to_dir(fragments, in_dir)
    out_dir = os.path.join(tmp, "out_consensus3")
    analyze([in_dir], out_dir)

    cc_files = [f for f in os.listdir(out_dir) if f.startswith("consensus_count_")]
    assert len(cc_files) == 1, cc_files
    cc = pd.read_csv(os.path.join(out_dir, cc_files[0]))
    assert list(cc.columns) == ["cellRow", "cellCol", "nReaders"], cc.columns.tolist()
    got = {(int(r.cellRow), int(r.cellCol)): int(r.nReaders) for _, r in cc.iterrows()}
    assert got == {(0, 0): 3, (0, 1): 1, (1, 0): 1, (1, 1): 1}, got
    assert got[(0, 0)] == 3, (
        f"expected nReaders==3 for the cell all 3 sessions dwell on, got {got.get((0, 0))}"
    )


MEANDIFF_N1_SLIDE_KEY = "sha256:selftest-slide-meandiff-n1-0001"
#: meanDiff n=1-per-group BOUNDARY fixture: 3 graded sessions on their own slide -- ONE graded
#: correct=1 (n=1 in that group), TWO graded correct=0 (n=2). ``_nav_stat_row``'s meanDiff guard
#: (analyze.py) requires ``len(correct_vals) >= 2 AND len(incorrect_vals) >= 2`` -- with only 1
#: correct-group session this must render BLANK even though meanCorrect/meanIncorrect/medianCorrect/
#: medianIncorrect (which only need >= 1 value each) stay populated. Uses ``coveragePct``
#: (grid-only, always populated -- same metric ``check_nav_accuracy``'s existing n=3-per-group case
#: uses) with hand-derivable coverage fractions on the module's GW=GH=8 (64-cell) grid:
#: md1(correct=1)=56/64=87.5%, md2(correct=0)=6/64=9.375%, md3(correct=0)=8/64=12.5% ->
#: meanCorrect=87.5 (n=1), meanIncorrect=(9.375+12.5)/2=10.9375 (n=2), medianCorrect=87.5,
#: medianIncorrect=10.9375 (n=2 median == mean here).
def build_meandiff_n1_fragments():
    def _grid(n_nonzero, value=100.0):
        g = [0.0] * (GW * GH)
        for i in range(n_nonzero):
            g[i] = value
        return g

    spec = [
        ("md1", 56, 1),
        ("md2", 6, 0),
        ("md3", 8, 0),
    ]
    fragments, graded_rows = [], []
    for i, (sid, n_nonzero, correct) in enumerate(spec):
        f = _fragment(
            sid, 2, _grid(n_nonzero), 3000, 10,
            slide_key=MEANDIFF_N1_SLIDE_KEY,
            decision=_decision("tumor", 3, 4000 + i * 50),
        )
        fragments.append(f)
        graded_rows.append((MEANDIFF_N1_SLIDE_KEY, sid, correct))
    return fragments, graded_rows


def check_meandiff_n1_boundary(tmp):
    """P1 selftest coverage gap: the ``meanDiff`` n>=2-per-group guard (analyze.py's
    ``_nav_stat_row``) at the n=1 boundary -- distinct from :func:`check_nav_accuracy`'s existing
    n=0 (``avgZoom``) and zero-variance (``dwellInAnnotationPct``) blank-guard cases. With only 1
    graded-correct session, ``meanDiff`` must render BLANK while ``meanCorrect``/``meanIncorrect``/
    ``medianCorrect``/``medianIncorrect`` (needing only n>=1 each) stay populated -- and asserts
    their exact hand-derived values (see :func:`build_meandiff_n1_fragments`'s docstring)."""
    fragments, graded_rows = build_meandiff_n1_fragments()
    in_dir = os.path.join(tmp, "in_meandiff_n1")
    os.makedirs(in_dir, exist_ok=True)
    write_fragments_to_dir(fragments, in_dir)
    graded_csv_path = os.path.join(tmp, "meandiff_n1_graded.csv")
    _write_simple_csv(graded_csv_path, ["slideKey", "sessionId", "correct"], graded_rows)
    out_dir = os.path.join(tmp, "out_meandiff_n1")
    analyze([in_dir], out_dir, graded_csv=graded_csv_path)

    nav_path = os.path.join(out_dir, "nav_accuracy.csv")
    assert os.path.isfile(nav_path), "nav_accuracy.csv missing for the meanDiff n=1 fixture"
    with open(nav_path, newline="", encoding="utf-8") as fh:
        nav_rows = list(csv.DictReader(fh))
    by_metric = {r["metric"]: r for r in nav_rows}
    cov = by_metric["coveragePct"]
    assert cov["n"] == "3", cov
    assert cov["meanDiff"] == "", (
        f"expected BLANK meanDiff at the n=1-per-group boundary (1 correct, 2 incorrect), got {cov}"
    )
    assert cov["meanCorrect"] != "", "meanCorrect should stay populated with n=1 in that group"
    assert cov["meanIncorrect"] != "", "meanIncorrect should stay populated with n=2 in that group"
    assert cov["medianCorrect"] != "", "medianCorrect should stay populated with n=1 in that group"
    assert cov["medianIncorrect"] != "", "medianIncorrect should stay populated with n=2 in that group"
    assert abs(float(cov["meanCorrect"]) - 87.5) < 1e-9, cov["meanCorrect"]
    assert abs(float(cov["meanIncorrect"]) - 10.9375) < 1e-9, cov["meanIncorrect"]
    assert abs(float(cov["medianCorrect"]) - 87.5) < 1e-9, cov["medianCorrect"]
    assert abs(float(cov["medianIncorrect"]) - 10.9375) < 1e-9, cov["medianIncorrect"]


def check_calibration_direct_unit_asserts():
    """P1 selftest coverage gap: independent hand-derived value asserts on ``_calibration_stats``'s
    three summary numbers (``calibrationGap``/``brierScore``/``confidenceAccuracyR``) -- previously
    only reachable indirectly via ``summary.md``'s rounded-to-3-decimals text line, never asserted
    against a hand-derived value at all. 5 hand-built decision rows (``n == MIN_CORRELATION_N``
    exactly, the r-guard's own boundary): ``confidenceScaled = [1.0, 0.75, 0.5, 0.25, 0.0]`` paired
    with ``correct = [1, 1, 1, 0, 0]`` ->
    ``calibrationGap = mean(conf) - mean(correct) = 0.5 - 0.6 = -0.1``;
    ``brierScore = mean((conf-correct)**2) = 0.375/5 = 0.075``;
    ``confidenceAccuracyR`` (Pearson r, both sides non-degenerate variance) works out to exactly
    ``sqrt(0.75) == sqrt(3)/2`` (deviation cross-product 0.75, deviation-sum-of-squares product
    0.625*1.2=0.75, so ``r = 0.75/sqrt(0.75) = sqrt(0.75)`` -- a clean closed form, hand-verified
    independently of the implementation before this fixture was written)."""
    rows = [
        {"correct": 1, "confidenceScaled": 1.0},
        {"correct": 1, "confidenceScaled": 0.75},
        {"correct": 1, "confidenceScaled": 0.5},
        {"correct": 0, "confidenceScaled": 0.25},
        {"correct": 0, "confidenceScaled": 0.0},
    ]
    gap, brier, r, n = bf_analyze._calibration_stats(rows)
    assert n == 5, n
    assert abs(gap - (-0.1)) < 1e-9, gap
    assert abs(brier - 0.075) < 1e-9, brier
    assert abs(r - math.sqrt(0.75)) < 1e-9, r

    # Degenerate zero-eligible-rows case: all three stay NaN, n=0 (documented in the function's own
    # docstring but never previously asserted).
    gap0, brier0, r0, n0 = bf_analyze._calibration_stats([])
    assert n0 == 0, n0
    assert math.isnan(gap0) and math.isnan(brier0) and math.isnan(r0), (gap0, brier0, r0)


# ---------------------------------------------------------------------------
# Screening efficiency (Abe et al., *Cancer Cytopathology* 2026;e70132, doi:10.1002/cncy.70132):
# viewport-proxy analogues of the paper's "LPF main object" gaze-AOI biomarkers, computed against
# a --roi/--reference mask (blinded_focus.metrics.screening_efficiency). Design rationale + the
# construct-mapping table: docs/superpowers/2026-09-12-screening-efficiency-review.md.
# ---------------------------------------------------------------------------

SCREENING_SLIDE_KEY = "sha256:selftest-slide-screening-efficiency-0001"
#: img 2000x1500, grid gw=gh=8 (cell = 250 x 187.5 image px) -- own dims per the C6-fixture
#: convention, chosen so BOTH sessions share one native grid resolution (no NN resampling to
#: reason about: _target_grid_dims picks (tw,th)=(8,8) trivially).
SCREENING_IMG_W, SCREENING_IMG_H = 2000, 1500
SCREENING_GW = SCREENING_GH = 8
#: baseMagnification for both sessions (schema/4+ field) -- a round number so
#: true_magnification = 20.0 / (dsMilli/1000.0) works out to clean values below.
SCREENING_BASE_MAG = 20.0


def _screening_fragment(session_id, path, duration_ms, sample_count, grid=None):
    """schema/5 fragment builder for the screening-efficiency fixtures below -- 8-element path
    points ``[t, cx, cy, w, h, dsMilli, mouseX, mouseY]``; mouse is the off-slide sentinel
    ``(-1, -1)`` throughout (screening_efficiency never reads mouseX/mouseY -- only the shared
    schema is exercised, per the task brief's "own two /5 sessions" instruction). ``grid`` defaults
    to an all-zero 8x8 dwell array -- screening_efficiency never reads it either; only ``path`` +
    ``baseMagnification`` matter for the metric under test. Callers that need a non-degenerate
    ``--reference SESSIONID`` mask (Finding 1's regression fixture) pass an explicit ``grid``."""
    return {
        "schema": "atlas-focus-contribution/5",
        "slideKey": SCREENING_SLIDE_KEY,
        "sessionId": session_id,
        "imageWidth": SCREENING_IMG_W, "imageHeight": SCREENING_IMG_H,
        "gridWidth": SCREENING_GW, "gridHeight": SCREENING_GH,
        "grid": list(grid) if grid is not None else [0.0] * (SCREENING_GW * SCREENING_GH),
        "durationMs": duration_ms,
        "sampleCount": sample_count,
        "date": "2026-09-12",
        "path": [list(p) + [-1, -1] for p in path],
        "baseMagnification": SCREENING_BASE_MAG,
    }


#: ROI: a rectangle covering EXACTLY cell(row=4, col=4)'s cell-center-containment test
#: (rasterize_roi tests ``((col+0.5)/gw*img_w, (row+0.5)/gh*img_h)`` per cell). Cell(4,4)'s center
#: is ``((4.5/8)*2000, (4.5/8)*1500) = (1125, 843.75)``; neighbouring cell centers are >=125px
#: away in x (875, 1375) and >=93.75px away in y (656.25, 1031.25), so the rectangle
#: x=[1000,1250], y=[750,937.5] safely contains ONLY cell(4,4)'s center -> rasterizes to exactly
#: flat index ``4*8+4 == 36``.
def build_screening_roi_fc():
    return {
        "type": "FeatureCollection",
        "features": [{
            "type": "Feature",
            "geometry": {
                "type": "Polygon",
                "coordinates": [[[1000, 750], [1250, 750], [1250, 937.5], [1000, 937.5], [1000, 750]]],
            },
            "properties": {},
        }],
    }


#: Hand-derivation (verified independently against blinded_focus.metrics.fixations_idt's
#: documented I-DT algorithm before this fixture was run through the pipeline -- see
#: scratchpad/check_screening.py's standalone confirmation):
#:
#: "eff" (efficient reader): p0=(t=0, 100,100, ds=20000) off-ROI (cell(0,0)) -- a lone lead-in
#:   point, immediately rejected as its own fixation window (dispersion |100-1125|+|100-850|=1775
#:   >> threshold=0.25*400=100) -- then start advances by exactly 1. p1..p5 hold at
#:   (1125, 850, w=400,h=300, dsMilli=5000) for t=1000,1250,1500,1750,2000 (250ms apart, dispersion
#:   0 throughout -- centers cell(4,4), inside the ROI): the window [1,2] first reaches the 250ms
#:   MIN_FIXATION_MS threshold (span=250 exactly), qualifies (0<=100), then expands through
#:   1500/1750/2000 (still dispersion 0) -> ONE fixation: startMs=1000.0, durationMs=1000.0,
#:   center=(1125,850), nPoints=5. p6=(t=2250, 100,100, ds=20000) off-ROI, "leaves" -- only 1 point
#:   remains after the fixation closes, never reaches the 250ms span -> contributes nothing.
#:   fixations_idt(eff) == [that one fixation] -- ON-reference, count=1, visitCount=1.
#:   Zoom at startMs=1000.0: bisect_left finds path[1]=(...,dsMilli=5000) exactly ->
#:   downsample=5000/1000=5.0; true_magnification = 20.0/(5000/1000) = 4.0 < LPF_MAX_MAG=10.0 ->
#:   LPF. Expected reference_<slug>.csv row for "eff":
#:     timeToFirstRefFixMs=1000.0, timeToFirstRefFixLpfMs=1000.0, refFixTotalMs=1000.0,
#:     refFixTotalLpfMs=1000.0, refFixCount=1, refFixVisitCount=1,
#:     firstRefFixDownsample=5.0, firstRefFixMagnification=4.0.
#:
#: "ser" (serial reader): p0..p4 hold at (100,100, ds=5000) for t=0,250,500,750,1000 (off-ROI,
#:   cell(0,0)) -> ONE fixation startMs=0.0, durationMs=1000.0 (OFF-reference; its ds/mag are
#:   never read by screening_efficiency, since only ON-reference fixations get zoom-evaluated).
#:   p5..p9 hold at (1125,850, ds=500) for t=5000,5250,5500,5750,6000 ("late" -- a big jump from
#:   the first hold's t=1000, but well under IDLE_GAP_MS=60000 so no idle-boundary split; the huge
#:   position jump alone rejects the [4,5] minimal window on dispersion, same start+=1 retry logic
#:   as "eff"'s p0->p1 jump) -> ONE fixation startMs=5000.0, durationMs=1000.0, center=(1125,850)
#:   -- ON-reference (cell(4,4)). fixations_idt(ser) == [off-ref fix, on-ref fix] -- count=1
#:   (only the 2nd is on-ref), visitCount=1 (single run).
#:   Zoom at startMs=5000.0: path[5]=(...,dsMilli=500) -> downsample=500/1000=0.5;
#:   true_magnification = 20.0/(500/1000) = 40.0 -- NOT < LPF_MAX_MAG=10.0 -> NOT LPF, but
#:   magnification IS computable (lpf_computable stays True) -> refFixTotalLpfMs is a well-defined
#:   0.0 (no qualifying LPF fixation), NOT blank; timeToFirstRefFixLpfMs stays None (no qualifying
#:   fixation at all). Expected reference_<slug>.csv row for "ser":
#:     timeToFirstRefFixMs=5000.0, timeToFirstRefFixLpfMs=<blank/None>, refFixTotalMs=1000.0,
#:     refFixTotalLpfMs=0.0, refFixCount=1, refFixVisitCount=1,
#:     firstRefFixDownsample=0.5, firstRefFixMagnification=40.0.
def build_screening_fixture():
    path_eff = [
        [0, 100, 100, 400, 300, 20000],
        [1000, 1125, 850, 400, 300, 5000],
        [1250, 1125, 850, 400, 300, 5000],
        [1500, 1125, 850, 400, 300, 5000],
        [1750, 1125, 850, 400, 300, 5000],
        [2000, 1125, 850, 400, 300, 5000],
        [2250, 100, 100, 400, 300, 20000],
    ]
    path_ser = [
        [0, 100, 100, 400, 300, 5000],
        [250, 100, 100, 400, 300, 5000],
        [500, 100, 100, 400, 300, 5000],
        [750, 100, 100, 400, 300, 5000],
        [1000, 100, 100, 400, 300, 5000],
        [5000, 1125, 850, 400, 300, 500],
        [5250, 1125, 850, 400, 300, 500],
        [5500, 1125, 850, 400, 300, 500],
        [5750, 1125, 850, 400, 300, 500],
        [6000, 1125, 850, 400, 300, 500],
    ]
    f_eff = _screening_fragment("eff", path_eff, duration_ms=2250, sample_count=len(path_eff))
    f_ser = _screening_fragment("ser", path_ser, duration_ms=6000, sample_count=len(path_ser))
    return [f_eff, f_ser]


def check_screening_efficiency_direct_unit_asserts():
    """Direct, pipeline-independent unit checks for :func:`blinded_focus.metrics.screening_efficiency`
    -- TDD-style asserts on hand-built ``(path, base_mag, ref_mask, tw, th, img_w, img_h)`` inputs,
    bypassing the full ``analyze()`` pipeline entirely (mirrors the pipeline-level
    :func:`check_screening_efficiency_fixture` below, which exercises the SAME function through
    the reference/ROI comparison section instead)."""
    tw = th = SCREENING_GW
    img_w, img_h = float(SCREENING_IMG_W), float(SCREENING_IMG_H)
    mask = np.zeros(tw * th, dtype=bool)
    mask[4 * tw + 4] = True  # ROI == cell(4,4), same as build_screening_roi_fc

    def hold(t0, cx, cy, ds, n=5, step=250.0):
        return [[t0 + i * step, cx, cy, 400.0, 300.0, ds] for i in range(n)]

    all_none_keys = (
        "timeToFirstRefFixMs", "timeToFirstRefFixLpfMs", "refFixTotalMs", "refFixTotalLpfMs",
        "refFixCount", "refFixVisitCount", "firstRefFixDownsample", "firstRefFixMagnification",
    )

    # ---- fixations_idt(path) is None (path has < 2 points) -> all-None dict, whether path is a
    # single-point list or None outright (a grid-only /1-/2 fragment's `.get("path")`). ----
    for degenerate_path in ([[0, 1125, 850, 400, 300, 5000]], None, []):
        res = bf_metrics.screening_efficiency(
            degenerate_path, SCREENING_BASE_MAG, mask, tw, th, img_w, img_h
        )
        assert all(res[k] is None for k in all_none_keys), (degenerate_path, res)

    # ---- empty ref_mask (no True cell at all) -> all-None, even with a perfectly good path. ----
    good_path = hold(0.0, 1125.0, 850.0, 5000.0)
    res_empty_mask = bf_metrics.screening_efficiency(
        good_path, SCREENING_BASE_MAG, np.zeros(tw * th, dtype=bool), tw, th, img_w, img_h
    )
    assert all(res_empty_mask[k] is None for k in all_none_keys), res_empty_mask

    # ---- on/off/on visit-count run logic: 4 fixations forced by idle gaps (dt=100000 >
    # IDLE_GAP_MS=60000) between 4 static holds -- on-ref flags [True, True, False, True] (the
    # task brief's own worked example) -> refFixVisitCount == 2 (two runs: {fix1,fix2}, {fix4}),
    # refFixCount == 3. Every on-ref hold uses the SAME ds=5000 -> mag=4.0<10 -> LPF, so
    # refFixTotalMs == refFixTotalLpfMs == 3000.0 (3 x 1000ms) and timeToFirstRefFixMs ==
    # timeToFirstRefFixLpfMs == 0.0 (the very first fixation is itself on-ref and LPF). ----
    path_visit = (
        hold(0.0, 1125.0, 850.0, 5000.0)
        + hold(101000.0, 1125.0, 850.0, 5000.0)
        + hold(202000.0, 100.0, 100.0, 5000.0)
        + hold(303000.0, 1125.0, 850.0, 5000.0)
    )
    res_visit = bf_metrics.screening_efficiency(
        path_visit, SCREENING_BASE_MAG, mask, tw, th, img_w, img_h
    )
    assert res_visit["refFixCount"] == 3, res_visit
    assert res_visit["refFixVisitCount"] == 2, res_visit
    assert res_visit["refFixTotalMs"] == 3000.0, res_visit
    assert res_visit["refFixTotalLpfMs"] == 3000.0, res_visit
    assert res_visit["timeToFirstRefFixMs"] == 0.0, res_visit
    assert res_visit["timeToFirstRefFixLpfMs"] == 0.0, res_visit
    assert res_visit["firstRefFixDownsample"] == 5.0, res_visit
    assert res_visit["firstRefFixMagnification"] == 4.0, res_visit

    # ---- null base_mag: LPF fields (and firstRefFixMagnification) blank, but refFixTotalMs /
    # refFixCount / refFixVisitCount / timeToFirstRefFixMs / firstRefFixDownsample are all STILL
    # computed -- downsample never depends on base_mag, only magnification does. ----
    res_null_mag = bf_metrics.screening_efficiency(good_path, None, mask, tw, th, img_w, img_h)
    assert res_null_mag["refFixTotalMs"] == 1000.0, res_null_mag
    assert res_null_mag["refFixCount"] == 1, res_null_mag
    assert res_null_mag["refFixVisitCount"] == 1, res_null_mag
    assert res_null_mag["timeToFirstRefFixMs"] == 0.0, res_null_mag
    assert res_null_mag["firstRefFixDownsample"] == 5.0, res_null_mag
    assert res_null_mag["firstRefFixMagnification"] is None, res_null_mag
    assert res_null_mag["timeToFirstRefFixLpfMs"] is None, res_null_mag
    assert res_null_mag["refFixTotalLpfMs"] is None, res_null_mag

    # ---- schema/3 path (5-element points, no dsMilli at all): downsample AND magnification both
    # blank (true_magnification itself needs len(point)>=6), so both LPF fields blank too -- but
    # on-reference attribution (count/visitCount/totalMs/timeToFirst) needs only cx/cy, so those
    # stay fully populated. A valid, non-null base_mag confirms the blank is due to point shape,
    # not base_mag. ----
    path_5elem = [[i * 250.0, 1125.0, 850.0, 400.0, 300.0] for i in range(5)]
    res_5elem = bf_metrics.screening_efficiency(
        path_5elem, SCREENING_BASE_MAG, mask, tw, th, img_w, img_h
    )
    assert res_5elem["refFixTotalMs"] == 1000.0, res_5elem
    assert res_5elem["refFixCount"] == 1, res_5elem
    assert res_5elem["refFixVisitCount"] == 1, res_5elem
    assert res_5elem["timeToFirstRefFixMs"] == 0.0, res_5elem
    assert res_5elem["firstRefFixDownsample"] is None, res_5elem
    assert res_5elem["firstRefFixMagnification"] is None, res_5elem
    assert res_5elem["timeToFirstRefFixLpfMs"] is None, res_5elem
    assert res_5elem["refFixTotalLpfMs"] is None, res_5elem

    # ---- Finding 2 (.superpowers/sdd/task-screening-report.md): None dims (tw/th/img_w/
    # img_h) never raise -- Python's `int(tw)`/`float(img_w)` inside the `try/except` already
    # degrades a None to a caught TypeError -> all-None, so this locks in behaviour that was
    # already correct (the R port needed an explicit length-guard fix for the equivalent case;
    # see check_screening_efficiency_direct_unit_asserts in selftest.R). ----
    for bad_dims in (
        (None, th, img_w, img_h), (tw, None, img_w, img_h),
        (tw, th, None, img_h), (tw, th, img_w, None),
    ):
        res_none_dim = bf_metrics.screening_efficiency(good_path, SCREENING_BASE_MAG, mask, *bad_dims)
        assert all(res_none_dim[k] is None for k in all_none_keys), (bad_dims, res_none_dim)

    # ---- Finding 3 (.superpowers/sdd/task-screening-report.md): a ref_mask whose flat length
    # doesn't equal tw*th must degrade to all-None, not raise IndexError from the
    # `mask[row*tw_i+col]` lookup once fixation processing starts. ----
    wrong_len_mask = np.ones(tw * th - 1, dtype=bool)  # deliberately mismatched vs. tw*th
    res_wrong_len = bf_metrics.screening_efficiency(
        good_path, SCREENING_BASE_MAG, wrong_len_mask, tw, th, img_w, img_h
    )
    assert all(res_wrong_len[k] is None for k in all_none_keys), res_wrong_len


def check_screening_efficiency_fixture(tmp):
    """Pipeline-level check: runs :func:`build_screening_fixture` (2 schema/5 sessions, a
    ``--roi``-driven single-cell reference mask) through the full ``analyze()`` pipeline and
    asserts ``reference_<slug>.csv``'s EXACT new column order plus every hand-derived value
    documented in that function's own docstring, at ``1e-6`` tolerance. Also extends the fixture
    with a tiny ``--graded`` CSV (Selftests item 5): confirms at least one new screening column
    produces a populated ``nav_accuracy.csv`` row (``timeToFirstRefFixMs``, n=2 -- both sessions
    have at least one on-reference fixation) and that a column blank for one session
    (``timeToFirstRefFixLpfMs``, blank for "ser") correctly drops that session from its row
    (n=1)."""
    fragments = build_screening_fixture()
    in_dir = os.path.join(tmp, "in_screening")
    os.makedirs(in_dir, exist_ok=True)
    write_fragments_to_dir(fragments, in_dir)
    roi_path = os.path.join(tmp, "screening_roi.geojson")
    with open(roi_path, "w", encoding="utf-8") as fh:
        json.dump(build_screening_roi_fc(), fh)

    graded_csv_path = os.path.join(tmp, "screening_graded.csv")
    _write_simple_csv(
        graded_csv_path, ["slideKey", "sessionId", "correct"],
        [[SCREENING_SLIDE_KEY, "eff", "1"], [SCREENING_SLIDE_KEY, "ser", "0"]],
    )

    out_dir = os.path.join(tmp, "out_screening")
    analyze([in_dir], out_dir, roi=roi_path, graded_csv=graded_csv_path)

    ref_files = [f for f in os.listdir(out_dir) if f.startswith("reference_")]
    assert len(ref_files) == 1, ref_files
    ref = pd.read_csv(os.path.join(out_dir, ref_files[0]))

    # --- EXACT new column order (appended after the existing precisionAtTopK/recall pair) ---
    expected_cols = [
        "session", "nss", "aucJudd", "cc", "iou", "refCoveragePct",
        "timeOnRefMs", "timeOffRefMs", "precisionAtTopK", "recall",
        "timeToFirstRefFixMs", "timeToFirstRefFixLpfMs", "refFixTotalMs", "refFixTotalLpfMs",
        "refFixCount", "refFixVisitCount", "firstRefFixDownsample", "firstRefFixMagnification",
    ]
    assert list(ref.columns) == expected_cols, ref.columns.tolist()
    assert set(ref["session"]) == {"eff", "ser"}, ref["session"].tolist()

    row_eff = ref[ref.session == "eff"].iloc[0]
    row_ser = ref[ref.session == "ser"].iloc[0]

    # --- "eff": on-reference, LPF (mag=4.0 < 10.0) ---
    assert abs(row_eff["timeToFirstRefFixMs"] - 1000.0) < 1e-6, row_eff["timeToFirstRefFixMs"]
    assert abs(row_eff["timeToFirstRefFixLpfMs"] - 1000.0) < 1e-6, row_eff["timeToFirstRefFixLpfMs"]
    assert abs(row_eff["refFixTotalMs"] - 1000.0) < 1e-6, row_eff["refFixTotalMs"]
    assert abs(row_eff["refFixTotalLpfMs"] - 1000.0) < 1e-6, row_eff["refFixTotalLpfMs"]
    assert int(row_eff["refFixCount"]) == 1, row_eff["refFixCount"]
    assert int(row_eff["refFixVisitCount"]) == 1, row_eff["refFixVisitCount"]
    assert abs(row_eff["firstRefFixDownsample"] - 5.0) < 1e-6, row_eff["firstRefFixDownsample"]
    assert abs(row_eff["firstRefFixMagnification"] - 4.0) < 1e-6, row_eff["firstRefFixMagnification"]

    # --- "ser": on-reference "late", NOT LPF (mag=40.0) -- refFixTotalLpfMs is a well-defined 0.0
    # (magnification WAS computable, just not low-power), timeToFirstRefFixLpfMs is blank (no
    # qualifying fixation at all) -- the two distinct branches of the LPF-blank rule. ---
    assert abs(row_ser["timeToFirstRefFixMs"] - 5000.0) < 1e-6, row_ser["timeToFirstRefFixMs"]
    assert pd.isna(row_ser["timeToFirstRefFixLpfMs"]), (
        f"ser has no qualifying LPF fixation -> timeToFirstRefFixLpfMs should be blank, got "
        f"{row_ser['timeToFirstRefFixLpfMs']}"
    )
    assert abs(row_ser["refFixTotalMs"] - 1000.0) < 1e-6, row_ser["refFixTotalMs"]
    assert abs(row_ser["refFixTotalLpfMs"] - 0.0) < 1e-6, (
        f"ser's on-ref fixation has a COMPUTABLE (non-LPF) magnification -> refFixTotalLpfMs "
        f"should be a well-defined 0.0, not blank, got {row_ser['refFixTotalLpfMs']}"
    )
    assert int(row_ser["refFixCount"]) == 1, row_ser["refFixCount"]
    assert int(row_ser["refFixVisitCount"]) == 1, row_ser["refFixVisitCount"]
    assert abs(row_ser["firstRefFixDownsample"] - 0.5) < 1e-6, row_ser["firstRefFixDownsample"]
    assert abs(row_ser["firstRefFixMagnification"] - 40.0) < 1e-6, row_ser["firstRefFixMagnification"]

    # --- nav_accuracy.csv (Selftests item 5): the 6 non-zoom screening columns are stamped
    # in-memory onto metrics_rows and joined via NAV_ACCURACY_COLS, same as any other navigation
    # metric ---
    nav = pd.read_csv(os.path.join(out_dir, "nav_accuracy.csv"))
    by_metric = {r["metric"]: r for _, r in nav.iterrows()}
    for col in (
        "timeToFirstRefFixMs", "timeToFirstRefFixLpfMs", "refFixTotalMs", "refFixTotalLpfMs",
        "refFixCount", "refFixVisitCount",
    ):
        assert col in by_metric, f"{col} missing from nav_accuracy.csv"

    # timeToFirstRefFixMs: BOTH sessions have an on-reference fixation -> n=2.
    ttfr = by_metric["timeToFirstRefFixMs"]
    assert int(ttfr["n"]) == 2, ttfr
    assert abs(ttfr["meanCorrect"] - 1000.0) < 1e-6, ttfr  # "eff", correct=1
    assert abs(ttfr["meanIncorrect"] - 5000.0) < 1e-6, ttfr  # "ser", correct=0

    # timeToFirstRefFixLpfMs: "ser"'s value is blank -> excluded from the join entirely -> n=1
    # (only "eff" contributes) -- confirms a blank screening column degrades the SAME way any
    # other blank NAV_ACCURACY_COLS metric already does (_sanitize_nan/`v is None` skip), not a
    # new code path.
    ttfrl = by_metric["timeToFirstRefFixLpfMs"]
    assert int(ttfrl["n"]) == 1, ttfrl
    assert abs(ttfrl["meanCorrect"] - 1000.0) < 1e-6, ttfrl


#: Finding 1 (.superpowers/sdd/task-screening-report.md): the eff/ser paths are IDENTICAL to
#: build_screening_fixture -- only "eff"'s `grid` and the presence of a third, dims-less session
#: change. "eff" gets a single non-zero cell at flat index 4*8+4==36 (cell(4,4), the EXACT cell
#: build_screening_roi_fc's rectangle covers) so that a plain `--reference eff` run (NO --roi)
#: thresholds to the SAME single-cell mask the --roi fixture uses
#: (`ref_grid > IOU_THRESH * ref_grid.max()` keeps only the one nonzero cell) -- letting a
#: --reference-only run's "eff" screening columns be compared directly against
#: check_screening_efficiency_fixture's hand-derived --roi values above ("ser" is untouched,
#: still all-zero grid, irrelevant to the reference mask since only `resampled[reference]` builds
#: it).
def build_screening_reference_only_fixture():
    """Regression fixture for the leaked-img_w/img_h bug (Finding 1): a ``--reference eff`` run
    with NO ``--roi`` must derive ``img_w``/``img_h`` the SAME way the ``--roi`` branch does
    (``sessions[0]``'s own ``imageWidth``/``imageHeight``, i.e. "eff"'s own 2000x1500 here since
    "eff" sorts first alphabetically -- see below), not from whatever the EARLIER hotspots loop
    (``for sid in session_ids: img_w = f.get("imageWidth", 1)``) happened to leave lying around in
    the enclosing scope after its last iteration.

    A THIRD fragment, sessionId ``"zzz-nodim"`` (named to sort LAST: fragments are loaded from a
    directory via ``sorted(glob.glob(os.path.join(dir, "**", "*.json")))``, and each fragment is
    written to ``<sessionId>.json``, so ``"eff.json" < "ser.json" < "zzz-nodim.json"`` alphabetically
    -- making ``"zzz-nodim"`` the LAST entry of both the loaded fragment list and the
    insertion-ordered ``by_session``/``session_ids``), is schema/2 (grid-only, no ``"path"`` key at
    all) and carries NEITHER ``imageWidth`` NOR ``imageHeight``. On the PRE-FIX code, the hotspots
    loop's plain ``f.get("imageWidth", 1)`` / ``f.get("imageHeight", 1)`` for this LAST session
    leaves ``img_w = img_h = 1`` sitting in the enclosing scope once that loop finishes, and the
    ``--reference``-only branch below (no ``--roi``) never reassigns it (only the ``--roi`` branch
    does) -- so "eff"'s on-reference cell-mapping would be computed against a degenerate 1x1
    "image" instead of the true 2000x1500, corrupting the clamp+floor cell lookup and producing
    screening values that do NOT match the ``--roi`` run's "eff" row. With the fix (deriving
    ``img_w``/``img_h`` from ``sessions[0]`` -- "eff" itself -- right in this block, same as the
    ``--roi`` branch), the two runs agree exactly."""
    path_eff = [
        [0, 100, 100, 400, 300, 20000],
        [1000, 1125, 850, 400, 300, 5000],
        [1250, 1125, 850, 400, 300, 5000],
        [1500, 1125, 850, 400, 300, 5000],
        [1750, 1125, 850, 400, 300, 5000],
        [2000, 1125, 850, 400, 300, 5000],
        [2250, 100, 100, 400, 300, 20000],
    ]
    path_ser = [
        [0, 100, 100, 400, 300, 5000],
        [250, 100, 100, 400, 300, 5000],
        [500, 100, 100, 400, 300, 5000],
        [750, 100, 100, 400, 300, 5000],
        [1000, 100, 100, 400, 300, 5000],
        [5000, 1125, 850, 400, 300, 500],
        [5250, 1125, 850, 400, 300, 500],
        [5500, 1125, 850, 400, 300, 500],
        [5750, 1125, 850, 400, 300, 500],
        [6000, 1125, 850, 400, 300, 500],
    ]
    eff_grid = [0.0] * (SCREENING_GW * SCREENING_GH)
    eff_grid[4 * SCREENING_GW + 4] = 1.0  # cell(4,4) -- same cell the --roi fixture covers
    f_eff = _screening_fragment(
        "eff", path_eff, duration_ms=2250, sample_count=len(path_eff), grid=eff_grid
    )
    f_ser = _screening_fragment("ser", path_ser, duration_ms=6000, sample_count=len(path_ser))
    f_third = {
        "schema": "atlas-focus-contribution/2",
        "slideKey": SCREENING_SLIDE_KEY,
        "sessionId": "zzz-nodim",
        "gridWidth": SCREENING_GW, "gridHeight": SCREENING_GH,
        "grid": [0.0] * (SCREENING_GW * SCREENING_GH),
        "durationMs": 1000.0,
        "sampleCount": 4,
        "date": "2026-09-12",
        # deliberately NO imageWidth/imageHeight, NO path -- grid-only schema/2 fragment.
    }
    return [f_eff, f_ser, f_third]


def check_screening_efficiency_reference_only_regression(tmp):
    """Finding 1 regression test: a ``--reference eff`` run with NO ``--roi`` (three sessions on
    the slide, the third grid-only/dims-less and last-iterated -- see
    :func:`build_screening_reference_only_fixture`) must produce the EXACT SAME "eff" screening
    columns as the ``--roi``-driven :func:`check_screening_efficiency_fixture` above, at ``1e-6``
    tolerance -- both runs compare "eff" against the identical single-cell reference mask
    (cell(4,4)) using "eff"'s own true 2000x1500 image dimensions."""
    fragments = build_screening_reference_only_fixture()
    in_dir = os.path.join(tmp, "in_screening_refonly")
    os.makedirs(in_dir, exist_ok=True)
    write_fragments_to_dir(fragments, in_dir)

    out_dir = os.path.join(tmp, "out_screening_refonly")
    analyze([in_dir], out_dir, reference="eff")

    ref_files = [f for f in os.listdir(out_dir) if f.startswith("reference_")]
    assert len(ref_files) == 1, ref_files
    ref = pd.read_csv(os.path.join(out_dir, ref_files[0]))
    row_eff = ref[ref.session == "eff"].iloc[0]

    # Same hand-derived "eff" values as check_screening_efficiency_fixture's --roi run.
    assert abs(row_eff["timeToFirstRefFixMs"] - 1000.0) < 1e-6, row_eff["timeToFirstRefFixMs"]
    assert abs(row_eff["timeToFirstRefFixLpfMs"] - 1000.0) < 1e-6, row_eff["timeToFirstRefFixLpfMs"]
    assert abs(row_eff["refFixTotalMs"] - 1000.0) < 1e-6, row_eff["refFixTotalMs"]
    assert abs(row_eff["refFixTotalLpfMs"] - 1000.0) < 1e-6, row_eff["refFixTotalLpfMs"]
    assert int(row_eff["refFixCount"]) == 1, row_eff["refFixCount"]
    assert int(row_eff["refFixVisitCount"]) == 1, row_eff["refFixVisitCount"]
    assert abs(row_eff["firstRefFixDownsample"] - 5.0) < 1e-6, row_eff["firstRefFixDownsample"]
    assert abs(row_eff["firstRefFixMagnification"] - 4.0) < 1e-6, row_eff["firstRefFixMagnification"]


def run():
    tmp = tempfile.mkdtemp(prefix="bfa-selftest-")
    try:
        fragments = build_fragments()

        # --- schema/5 is accepted at load time ---
        assert fragments[0]["schema"] == "atlas-focus-contribution/5"
        assert "atlas-focus-contribution/5" in bf_io.SCHEMAS

        in_dir = os.path.join(tmp, "in")
        os.makedirs(in_dir, exist_ok=True)
        write_fragments_to_dir(fragments, in_dir)
        # Earlier releases repeated prior fragments in later ZIPs. Identical copies count once,
        # while a changed payload under the same entry name remains a distinct recording.
        old_zip_a, old_zip_b, changed_zip = (
            os.path.join(tmp, name) for name in ("old-a.zip", "old-b.zip", "changed.zip")
        )
        write_fragments_to_zip([fragments[0]], old_zip_a)
        write_fragments_to_zip([fragments[0]], old_zip_b)
        changed = dict(fragments[0], sampleCount=fragments[0]["sampleCount"] + 1)
        write_fragments_to_zip([changed], changed_zip)
        assert len(bf_io.load_fragments([old_zip_a, old_zip_b, changed_zip])) == 2
        out_dir = os.path.join(tmp, "out")

        analyze([in_dir], out_dir, reference="s1", make_figures=True, res=256)

        # --- decisions.csv (Phase 3): hand-grade-only, populated for s1/s2, blank for s3/s4,
        # `correct` blank throughout since no --graded was passed to this run ---
        check_decisions(out_dir)

        # --- metrics.csv: 4 rows + expected columns (Phase 1 + Phase 2) ---
        metrics = pd.read_csv(os.path.join(out_dir, "metrics.csv"))
        assert len(metrics) == 4, f"expected 4 metrics rows, got {len(metrics)}"
        expected_cols = [
            "slide", "session", "durationMs", "sampleCount", "coveragePct", "entropy",
            "comX", "comY", "peakDwell", "nHotspots", "pathPoints", "pathLengthPx",
            "nRevisits", "transitionEntropy",
            "avgZoom", "zoomVariance", "zoomRange", "magnificationPercentage",
            "scanningRatePxPerMin", "drillingRatePerMin", "pathVelocityPxPerSec",
            "linearity", "searchFocusRatio", "baseMagnification", "pathTruncated",
            "nAnnotations", "annotatedAreaPx", "dwellInAnnotationPct", "annotationReentryCount",
            "enrichmentRatio", "cursorOverSlidePct", "mouseViewportCouplingPx",
            "meanAbsTurnAngleDeg", "turnAngleEntropy", "mousePathLengthPx",
            "mouseVelocityPxPerSec", "activeFractionPct",
            "idleMs", "activeSpanMs", "avgZoomLog2W", "drillingRateOctavesPerMin",
            "magnificationSource",
            "nFixations", "meanFixationMs", "medianFixationMs", "sdFixationMs", "fixationsPerMin",
            "mouseCoveragePct", "mouseEntropy", "meanSegmentLinearity",
            "annotatedAreaUnionPx", "visitCountJaccard",
            "meanSegmentLinearityROI",
        ]
        assert list(metrics.columns) == expected_cols, metrics.columns.tolist()
        assert metrics["dwellInAnnotationPct"].between(0, 100).all(), metrics["dwellInAnnotationPct"].tolist()

        row_s1 = metrics[metrics.session == "s1"].iloc[0]
        row_s2 = metrics[metrics.session == "s2"].iloc[0]
        row_s3 = metrics[metrics.session == "s3"].iloc[0]
        row_s4 = metrics[metrics.session == "s4"].iloc[0]

        # --- Tier 3 C1: nFixations/meanFixationMs/fixationsPerMin populated (non-blank, >=0) for
        # the path-carrying sessions (s1, s2, s4), blank for s3 (no path at all) ---
        for r in (row_s1, row_s2, row_s4):
            assert pd.notna(r["nFixations"]) and r["nFixations"] >= 0, r["nFixations"]
            assert pd.notna(r["fixationsPerMin"]) and r["fixationsPerMin"] >= 0, r["fixationsPerMin"]
        assert pd.isna(row_s3["nFixations"]), (
            f"nFixations should be blank for a pathless session, got {row_s3['nFixations']}"
        )
        assert pd.isna(row_s3["fixationsPerMin"]), row_s3["fixationsPerMin"]

        # --- fixations_<slug>.csv (Tier 3 C1): written for the path-carrying sessions that found
        # at least one fixation each (s1/s2/s4's jittered synthetic paths all do) ---
        fixation_files = [f for f in os.listdir(out_dir) if f.startswith("fixations_")]
        assert len(fixation_files) == 1, fixation_files
        fixations = pd.read_csv(os.path.join(out_dir, fixation_files[0]))
        assert list(fixations.columns) == [
            "session", "idx", "startMs", "durationMs", "centerImageX", "centerImageY", "nPoints",
        ], fixations.columns.tolist()
        assert set(fixations["session"].unique()) <= {"s1", "s2", "s4"}, (
            fixations["session"].unique()
        )
        assert (fixations["durationMs"] > 0).all(), "every fixation must have a positive duration"
        assert (fixations["nPoints"] >= 1).all()
        for sess, grp in fixations.groupby("session"):
            idxs = grp.sort_values("idx")["idx"].tolist()
            assert idxs == list(range(1, len(idxs) + 1)), f"{sess}: idx should be 1..N: {idxs}"

        # --- compare_<slug>.csv: symmetric cc matrix, diagonal 1.0, similar > dissimilar ---
        compare_files = [f for f in os.listdir(out_dir) if f.startswith("compare_")]
        assert len(compare_files) == 1, compare_files
        compare = pd.read_csv(os.path.join(out_dir, compare_files[0]))
        pivot = compare.pivot(index="sessionA", columns="sessionB", values="cc")
        pivot = pivot.reindex(index=pivot.columns, columns=pivot.columns)
        assert np.allclose(pivot.values, pivot.values.T, atol=1e-6), "compare cc matrix not symmetric"
        diag = np.diag(pivot.values)
        assert np.allclose(diag, 1.0, atol=1e-6), f"diagonal cc != 1.0: {diag}"

        cc_s1_s2 = compare[(compare.sessionA == "s1") & (compare.sessionB == "s2")]["cc"].iloc[0]
        cc_s1_s3 = compare[(compare.sessionA == "s1") & (compare.sessionB == "s3")]["cc"].iloc[0]
        assert cc_s1_s2 > cc_s1_s3, (
            f"similar pair cc ({cc_s1_s2}) should exceed dissimilar pair cc ({cc_s1_s3})"
        )

        # --- consensus PNG ---
        consensus_png = compare_files[0].replace("compare_", "consensus_").replace(".csv", ".png")
        _assert_png(os.path.join(out_dir, consensus_png))

        # --- reference_<slug>.csv: reference-vs-itself NSS/CC high ---
        ref_files = [f for f in os.listdir(out_dir) if f.startswith("reference_")]
        assert len(ref_files) == 1, ref_files
        ref = pd.read_csv(os.path.join(out_dir, ref_files[0]))
        self_row = ref[ref.session == "s1"].iloc[0]
        assert self_row["cc"] > 0.99, f"reference-vs-itself cc too low: {self_row['cc']}"
        assert self_row["nss"] > 0.3, f"reference-vs-itself nss too low: {self_row['nss']}"

        # --- scanpath_<slug>.csv: levenshtein-sim diagonal 1.0 (s1, s2, s4 -- all have a path) ---
        scan_files = [f for f in os.listdir(out_dir) if f.startswith("scanpath_")]
        assert len(scan_files) == 1, scan_files
        scan = pd.read_csv(os.path.join(out_dir, scan_files[0]))
        scan_pivot = scan.pivot(index="sessionA", columns="sessionB", values="levenshteinSim")
        scan_pivot = scan_pivot.reindex(index=scan_pivot.columns, columns=scan_pivot.columns)
        scan_diag = np.diag(scan_pivot.values)
        assert np.allclose(scan_diag, 1.0, atol=1e-9), f"scanpath diagonal != 1.0: {scan_diag}"
        # s3 has no path -> excluded from the scanpath comparison entirely
        assert "s3" not in scan.sessionA.values, "schema/2 session should be absent from scanpath output"
        assert set(scan.sessionA.unique()) == {"s1", "s2", "s4"}, scan.sessionA.unique()

        # --- figures: at least one valid PNG per session, under <out>/<slug>/ ---
        slide_dirs = [d for d in os.listdir(out_dir) if os.path.isdir(os.path.join(out_dir, d))]
        assert len(slide_dirs) == 1, slide_dirs
        session_pngs = [f for f in os.listdir(os.path.join(out_dir, slide_dirs[0])) if f.endswith(".png")]
        assert len(session_pngs) >= 1, "no per-session figures written"
        for png in session_pngs:
            _assert_png(os.path.join(out_dir, slide_dirs[0], png))
        # s1/s2/s4 all have a path -> scanpath + coverage figures too
        assert any("scanpath" in p for p in session_pngs), "missing scanpath overlay figure"
        assert any("coverage" in p for p in session_pngs), "missing coverage-over-time figure"
        # Phase 1: scanpath-rasterized fine heatmap at --res (256 here), written per path session
        assert any("scanpath_raster" in p for p in session_pngs), (
            "missing scanpath-rasterized fine heatmap figure"
        )

        # --- magbands_<slug>.csv: written for the path-carrying sessions (s1, s2, s4). Tier 2 B3
        # (default --magband-scheme canonical): s1 has a known baseMagnification (40.0) AND every
        # path point carries dsMilli -> true magnification is computable -> CANONICAL scheme, 7
        # bands (this is an intentional Tier-2 output change vs pre-T2, where s1 used tercile like
        # every other session -- see t2-report.md). s2 (schema/3, no dsMilli at all) and s4
        # (schema/4, baseMagnification deliberately None) cannot compute a true magnification ->
        # auto-fallback to the pre-T2 TERCILE scheme, 3 bands each -- unchanged from before. ---
        magband_files = [f for f in os.listdir(out_dir) if f.startswith("magbands_")]
        assert len(magband_files) == 1, magband_files
        magbands = pd.read_csv(os.path.join(out_dir, magband_files[0]))
        assert list(magbands.columns) == ["session", "band", "bandTimeMs", "bandTimePct", "bandScheme"], (
            magbands.columns.tolist()
        )
        assert set(magbands["session"].unique()) == {"s1", "s2", "s4"}, (
            f"magbands sessions mismatch: {magbands['session'].unique()}"
        )
        magband_by_session = {sess: grp for sess, grp in magbands.groupby("session")}
        assert (magband_by_session["s1"]["bandScheme"] == "canonical").all(), (
            "s1 (known baseMagnification + dsMilli) should use the canonical scheme by default"
        )
        assert len(magband_by_session["s1"]) == 7, (
            f"s1 canonical scheme should emit 7 fixed bands, got {len(magband_by_session['s1'])}"
        )
        for sess in ("s2", "s4"):
            assert (magband_by_session[sess]["bandScheme"] == "tercile").all(), (
                f"{sess} (no computable true magnification) should auto-fall back to tercile"
            )
            assert len(magband_by_session[sess]) == 3, (
                f"{sess} tercile scheme should emit the default 3 bands, got "
                f"{len(magband_by_session[sess])}"
            )
        # s2/s4's tercile bandTimeMs/bandTimePct are unaffected by B1 (no idle gaps here) or B3
        # (they never used canonical) -- byte-identical to the pre-T2 baseline captured before this
        # task's edits.
        PRE_T2_MAGBANDS = {
            ("s2", 0): 0.0, ("s2", 1): 0.0, ("s2", 2): 8500.0,
            ("s4", 0): 0.0, ("s4", 1): 4750.0, ("s4", 2): 5000.0,
        }
        for _, r in magbands.iterrows():
            key = (r["session"], int(r["band"]))
            if key in PRE_T2_MAGBANDS:
                assert abs(r["bandTimeMs"] - PRE_T2_MAGBANDS[key]) < 1e-6, (
                    f"REGRESSION: {key} bandTimeMs drifted -- expected "
                    f"{PRE_T2_MAGBANDS[key]}, got {r['bandTimeMs']}"
                )

        # --- PT4 (docs/superpowers/specs/2026-07-25-enrichment-polish.md P4): no
        # magband_agreement_<slug>.csv on THIS slide -- only s1 is canonical-scheme (s2/s4 fall
        # back to tercile, per the magbands assert above), so n_canonical_sessions == 1 < 2 -> the
        # file-level gate fails and the file must not exist at all (not header-only). ---
        assert not [f for f in os.listdir(out_dir) if f.startswith("magband_agreement_")], (
            "magband_agreement_<slug>.csv should NOT be written when fewer than 2 sessions use "
            "the canonical magnification-band scheme (this slide has only 1: s1)"
        )

        # --- hotspots_<slug>.csv (Tier 1 A5): written for every session (grid always present),
        # rank ascending + dwellMs descending within each session ---
        hotspot_files = [f for f in os.listdir(out_dir) if f.startswith("hotspots_")]
        assert len(hotspot_files) == 1, hotspot_files
        hotspots = pd.read_csv(os.path.join(out_dir, hotspot_files[0]))
        assert list(hotspots.columns) == [
            "session", "rank", "cellRow", "cellCol", "centerImageX", "centerImageY",
            "dwellMs", "dwellFrac",
        ], hotspots.columns.tolist()
        assert set(hotspots["session"].unique()) == {"s1", "s2", "s3", "s4"}, (
            f"hotspots should cover every session (grid always present): {hotspots['session'].unique()}"
        )
        assert hotspots["dwellFrac"].between(0, 1).all(), hotspots["dwellFrac"].tolist()
        for sess, grp in hotspots.groupby("session"):
            grp_sorted = grp.sort_values("rank")
            ranks = grp_sorted["rank"].tolist()
            assert ranks == list(range(1, len(ranks) + 1)), f"{sess}: rank should be 1..N: {ranks}"
            dwells = grp_sorted["dwellMs"].tolist()
            assert all(dwells[i] >= dwells[i + 1] - 1e-9 for i in range(len(dwells) - 1)), (
                f"{sess}: hotspots not sorted descending by dwellMs: {dwells}"
            )

        # --- transitions_<slug>.csv (Tier 1 A5): path sessions only, <=15 rows/session, count desc ---
        transitions_files = [f for f in os.listdir(out_dir) if f.startswith("transitions_")]
        assert len(transitions_files) == 1, transitions_files
        transitions = pd.read_csv(os.path.join(out_dir, transitions_files[0]))
        assert list(transitions.columns) == ["session", "fromCell", "toCell", "count"], (
            transitions.columns.tolist()
        )
        assert set(transitions["session"].unique()) <= {"s1", "s2", "s4"}, (
            transitions["session"].unique()
        )
        assert "s3" not in transitions["session"].values, (
            "schema/2 (no path) session should be absent from transitions_<slug>.csv"
        )
        for sess, grp in transitions.groupby("session"):
            assert len(grp) <= 15, f"{sess}: expected <=15 transitions, got {len(grp)}"
            counts = grp["count"].tolist()
            assert counts == sorted(counts, reverse=True), (
                f"{sess}: transitions not sorted by count descending: {counts}"
            )

        # --- overlay_<slug>_scanpaths.png (Tier 1 A6): written when path sessions exist ---
        overlay_files = [f for f in os.listdir(out_dir) if f.startswith("overlay_")]
        assert len(overlay_files) == 1, overlay_files
        _assert_png(os.path.join(out_dir, overlay_files[0]))

        # --- annotations_<slug>.csv (Phase 2): symmetric IoU, 1.0 diagonal for annotated
        # sessions, 1.0 cross-IoU for s1/s4 (identical rectangles), and a coincidence level of
        # exactly 1.0 (the fixed visited-footprint formula; ~0.14 under the old whole-grid one) ---
        ann_files = [f for f in os.listdir(out_dir) if f.startswith("annotations_")]
        assert len(ann_files) == 1, ann_files
        ann = pd.read_csv(os.path.join(out_dir, ann_files[0]))
        ann_pivot = ann.pivot(index="sessionA", columns="sessionB", values="iou")
        ann_pivot = ann_pivot.reindex(index=ann_pivot.columns, columns=ann_pivot.columns)
        assert np.allclose(ann_pivot.values, ann_pivot.values.T, atol=1e-6), (
            "annotations iou matrix not symmetric"
        )
        # s1/s4 both drew the same non-empty rectangle -> self-IoU and cross-IoU are both 1.0.
        # s2/s3 drew nothing -> their self-IoU is 0.0 by iou()'s documented empty-union
        # convention -- deliberately NOT asserted to be 1.0 here (that would be a different,
        # unrequested change to iou()'s general semantics).
        for sid in ("s1", "s4"):
            self_iou = ann_pivot.loc[sid, sid]
            assert abs(self_iou - 1.0) < 1e-6, f"{sid} annotation self-IoU should be 1.0, got {self_iou}"
        assert abs(ann_pivot.loc["s1", "s4"] - 1.0) < 1e-6, (
            f"s1/s4 drew the same rectangle -> cross-IoU should be 1.0, got {ann_pivot.loc['s1', 's4']}"
        )
        s1_diag = ann[(ann.sessionA == "s1") & (ann.sessionB == "s1")].iloc[0]
        assert not pd.isna(s1_diag["coincidenceLevel"]), "annotations_<slug>.csv diagonal coincidenceLevel missing"
        assert abs(s1_diag["coincidenceLevel"] - 1.0) < 1e-6, (
            f"expected annotation coincidenceLevel == 1.0 (fixed visited-footprint denominator), "
            f"got {s1_diag['coincidenceLevel']}"
        )

        # --- summary.md written and non-trivial ---
        summary_path = os.path.join(out_dir, "summary.md")
        assert os.path.isfile(summary_path), "summary.md missing"
        assert os.path.getsize(summary_path) > 0, "summary.md is empty"

        # --- mixed schema/2 + schema/3 + schema/4 + schema/5 handled: s3 has blank scanpath metrics ---
        assert pd.isna(row_s3["pathPoints"]), f"schema/2 session should have no pathPoints, got {row_s3['pathPoints']}"
        assert row_s1["pathPoints"] == 40, f"schema/5 session pathPoints mismatch: {row_s1['pathPoints']}"

        # --- Phase 1 zoom/navigation columns: populated for path sessions, blank for s3 ---
        for col in (
            "avgZoom", "zoomVariance", "zoomRange", "magnificationPercentage",
            "scanningRatePxPerMin", "drillingRatePerMin", "pathVelocityPxPerSec",
            "linearity", "searchFocusRatio",
        ):
            assert pd.isna(row_s3[col]), f"schema/2 session should have blank {col}, got {row_s3[col]}"
            assert not pd.isna(row_s1[col]), f"schema/5 session (s1) missing {col}"
            assert not pd.isna(row_s2[col]), f"schema/3 session (s2, w-proxy) missing {col}"
            assert not pd.isna(row_s4[col]), f"schema/4 session (s4) missing {col}"

        for row, label in ((row_s1, "s1"), (row_s2, "s2"), (row_s4, "s4")):
            assert 0.0 <= row["magnificationPercentage"] <= 1.0, (label, row["magnificationPercentage"])
            assert row["scanningRatePxPerMin"] >= 0, (label, row["scanningRatePxPerMin"])
            assert row["drillingRatePerMin"] >= 0, (label, row["drillingRatePerMin"])
        # s1's and s4's dsMilli schedules vary (2000 -> 500 -> 3000, or 2000 -> 3000) -> non-zero
        # zoom spread; s2's w is constant -> zero zoom variance/range (still "handled", just
        # degenerate).
        assert row_s1["zoomVariance"] > 0, f"s1 has varying dsMilli, expected zoomVariance > 0: {row_s1['zoomVariance']}"
        assert row_s1["zoomRange"] > 0, f"s1 has varying dsMilli, expected zoomRange > 0: {row_s1['zoomRange']}"
        assert row_s4["zoomVariance"] > 0, f"s4 has varying dsMilli, expected zoomVariance > 0: {row_s4['zoomVariance']}"
        assert row_s4["zoomRange"] > 0, f"s4 has varying dsMilli, expected zoomRange > 0: {row_s4['zoomRange']}"
        assert row_s2["zoomVariance"] == 0, f"s2 has constant w, expected zoomVariance == 0: {row_s2['zoomVariance']}"

        # --- baseMagnification / pathTruncated passthrough (schema/4+ only) ---
        assert row_s1["baseMagnification"] == 40.0, row_s1["baseMagnification"]
        assert pd.isna(row_s2["baseMagnification"]), "schema/3 has no baseMagnification field"
        assert pd.isna(row_s3["baseMagnification"]), "schema/2 has no baseMagnification field"
        assert pd.isna(row_s4["baseMagnification"]), (
            "s4 deliberately omits baseMagnification to exercise point_zoom's ds-only fallback"
        )
        assert not pd.isna(row_s1["pathTruncated"]), "schema/5 session should have pathTruncated set"
        assert pd.isna(row_s2["pathTruncated"]), "schema/3 has no pathTruncated field"
        assert pd.isna(row_s3["pathTruncated"]), "schema/2 has no pathTruncated field"
        assert not pd.isna(row_s4["pathTruncated"]), "schema/4 session (s4) should have pathTruncated set"

        # --- Tier 2 B1: idleMs/activeSpanMs, and a HARDCODED-baseline no-drift check -----------
        # None of s1/s2/s4's synthetic ~250ms-step paths contain a >60s gap -> idleMs must be
        # exactly 0.0 for every one of them, and activeSpanMs must equal the path's total
        # wall-clock span -- this IS the B1 invariant "a session with no idle gap is unaffected".
        for row, frag, label in (
            (row_s1, fragments[0], "s1"), (row_s2, fragments[1], "s2"), (row_s4, fragments[3], "s4"),
        ):
            path_full = frag["path"]
            expected_span = float(path_full[-1][0]) - float(path_full[0][0])
            assert row["idleMs"] == 0.0, f"{label}: expected idleMs == 0.0 (no >60s gap), got {row['idleMs']}"
            assert abs(row["activeSpanMs"] - expected_span) < 1e-9, (
                f"{label}: expected activeSpanMs == total span ({expected_span}) when idleMs==0, "
                f"got {row['activeSpanMs']}"
            )
        assert pd.isna(row_s3["idleMs"]), "schema/2 (no path) should have blank idleMs"
        assert pd.isna(row_s3["activeSpanMs"]), "schema/2 (no path) should have blank activeSpanMs"

        # Pre-T2 (pre-B1) hardcoded reference values captured from the unmodified pipeline, before
        # any of this task's edits -- proves the B1 refactor is a byte-identical no-op for these
        # idle-free fixtures (rather than merely "close"), which is the core B1 regression the spec
        # requires guarding: "sessions with NO >60s gap must produce IDENTICAL numbers to before".
        PRE_T2_RATES = {
            "s1": {
                "scanningRatePxPerMin": 24641.026004640848, "drillingRatePerMin": 12.307692307692307,
                "pathVelocityPxPerSec": 401.756144943671, "searchFocusRatio": 0.7948717948717948,
            },
            "s2": {
                "scanningRatePxPerMin": 25872.270344398752, "drillingRatePerMin": 0.0,
                "pathVelocityPxPerSec": 361.70452912015685, "searchFocusRatio": 1.0,
            },
            "s4": {
                "scanningRatePxPerMin": 49810.710161413175, "drillingRatePerMin": 6.153846153846153,
                "pathVelocityPxPerSec": 77.25283166331187, "searchFocusRatio": 0.8205128205128205,
            },
        }
        for row, label in ((row_s1, "s1"), (row_s2, "s2"), (row_s4, "s4")):
            for col, expected in PRE_T2_RATES[label].items():
                assert abs(row[col] - expected) < 1e-9, (
                    f"REGRESSION (B1): {label}.{col} drifted for an idle-free path -- expected "
                    f"{expected} (pre-T2 value), got {row[col]}"
                )

        # --- Tier 2 B2: avgZoomLog2W/drillingRateOctavesPerMin -- populated for path sessions,
        # blank for s3 (no path) ---
        for row, label in ((row_s1, "s1"), (row_s2, "s2"), (row_s4, "s4")):
            assert not pd.isna(row["avgZoomLog2W"]), f"{label} missing avgZoomLog2W"
            assert not pd.isna(row["drillingRateOctavesPerMin"]), f"{label} missing drillingRateOctavesPerMin"
            assert row["drillingRateOctavesPerMin"] >= 0, (label, row["drillingRateOctavesPerMin"])
        assert pd.isna(row_s3["avgZoomLog2W"]), "schema/2 (no path) should have blank avgZoomLog2W"
        assert pd.isna(row_s3["drillingRateOctavesPerMin"]), (
            "schema/2 (no path) should have blank drillingRateOctavesPerMin"
        )

        # --- Tier 2 B4: magnificationSource -- "true" iff baseMagnification is present, else
        # "proxy-downsample"; blank without a path at all ---
        assert row_s1["magnificationSource"] == "true", row_s1["magnificationSource"]
        assert row_s2["magnificationSource"] == "proxy-downsample", row_s2["magnificationSource"]
        assert row_s4["magnificationSource"] == "proxy-downsample", row_s4["magnificationSource"]
        assert pd.isna(row_s3["magnificationSource"]), "schema/2 (no path) should have blank magnificationSource"

        # --- Phase 2 annotation columns ---
        # nAnnotations/annotatedAreaPx/dwellInAnnotationPct are grid-only (no path needed) ->
        # populated for every session, including the pathless schema/2 one (0/0.0, no annotations).
        assert row_s3["nAnnotations"] == 0, row_s3["nAnnotations"]
        assert row_s3["annotatedAreaPx"] == 0.0, row_s3["annotatedAreaPx"]
        assert row_s3["dwellInAnnotationPct"] == 0.0, row_s3["dwellInAnnotationPct"]
        assert pd.isna(row_s3["enrichmentRatio"]), "s3 has no annotations -> enrichmentRatio should be blank"
        # Path-dependent Phase 2 columns: blank without a path at all (schema/2, s3).
        assert pd.isna(row_s3["annotationReentryCount"]), "schema/2 (no path) should have blank annotationReentryCount"
        assert pd.isna(row_s3["cursorOverSlidePct"]), "schema/2 (no path) should have blank cursorOverSlidePct"
        assert pd.isna(row_s3["mouseViewportCouplingPx"]), "schema/2 (no path) should have blank mouseViewportCouplingPx"

        # s2 (schema/3, path present, no annotations, no mouse): reentry is numeric (0, nothing to
        # re-enter since there's no annotation at all), but cursor columns stay blank (5-element
        # path, no mouse data).
        assert row_s2["nAnnotations"] == 0, row_s2["nAnnotations"]
        assert row_s2["annotationReentryCount"] == 0, row_s2["annotationReentryCount"]
        assert pd.isna(row_s2["cursorOverSlidePct"]), "schema/3 path has no mouse data -> should be blank"
        assert pd.isna(row_s2["mouseViewportCouplingPx"]), "schema/3 path has no mouse data -> should be blank"

        # s4 (schema/4, path present w/ annotations, no mouse): annotations populated, reentry
        # non-trivial (the bouncing path was built for exactly this), cursor columns still blank.
        assert row_s4["nAnnotations"] == 1, row_s4["nAnnotations"]
        assert row_s4["annotatedAreaPx"] > 0, row_s4["annotatedAreaPx"]
        assert row_s4["annotationReentryCount"] >= 1, (
            f"s4's bouncing path should re-enter its own annotated region at least once, "
            f"got {row_s4['annotationReentryCount']}"
        )
        assert pd.isna(row_s4["cursorOverSlidePct"]), "schema/4 path has no mouse data -> should be blank"
        assert pd.isna(row_s4["mouseViewportCouplingPx"]), "schema/4 path has no mouse data -> should be blank"

        # s1 (schema/5, path present w/ mouse + annotations): everything populated.
        assert row_s1["nAnnotations"] == 1, row_s1["nAnnotations"]
        assert abs(row_s1["annotatedAreaPx"] - 421875.0) < 1.0, (
            f"expected the 3x3-cell rectangle's shoelace area (750*562.5=421875), got {row_s1['annotatedAreaPx']}"
        )
        assert row_s1["dwellInAnnotationPct"] > 50.0, (
            f"s1's dwell is centered inside its own annotation -> expected a high "
            f"dwellInAnnotationPct, got {row_s1['dwellInAnnotationPct']}"
        )
        assert not pd.isna(row_s1["cursorOverSlidePct"]), "schema/5 path has mouse data -> should be populated"
        assert 0.0 < row_s1["cursorOverSlidePct"] < 100.0, (
            f"s1's synthetic path has ~20% off-slide points by design: {row_s1['cursorOverSlidePct']}"
        )
        assert not pd.isna(row_s1["mouseViewportCouplingPx"]), "schema/5 path has mouse data -> should be populated"
        assert row_s1["mouseViewportCouplingPx"] >= 0.0, row_s1["mouseViewportCouplingPx"]

        # --- Tier 1 A2 (turn-angle) / A3 (mouse kinematics) / A4 (active fraction) columns ---
        for row, label in ((row_s1, "s1"), (row_s2, "s2"), (row_s4, "s4")):
            assert not pd.isna(row["meanAbsTurnAngleDeg"]), f"{label} missing meanAbsTurnAngleDeg"
            assert 0.0 <= row["meanAbsTurnAngleDeg"] <= 180.0, (label, row["meanAbsTurnAngleDeg"])
            assert not pd.isna(row["turnAngleEntropy"]), f"{label} missing turnAngleEntropy"
            assert -1e-6 <= row["turnAngleEntropy"] <= 1.0 + 1e-6, (label, row["turnAngleEntropy"])
            assert not pd.isna(row["activeFractionPct"]), f"{label} missing activeFractionPct"
        assert pd.isna(row_s3["meanAbsTurnAngleDeg"]), "schema/2 (no path) should have blank meanAbsTurnAngleDeg"
        assert pd.isna(row_s3["turnAngleEntropy"]), "schema/2 (no path) should have blank turnAngleEntropy"
        assert pd.isna(row_s3["activeFractionPct"]), "schema/2 (no path) should have blank activeFractionPct"

        # A4 hand-derived, NOT clamped at 100%: s1's synthetic path's first sample sits at
        # tRelMs=250 (not 0), so durationMs (== n*250) exceeds the wall-clock span (== (n-1)*250)
        # by construction -- a real, not-clamped-away >100% result.
        s1_frag, s1_path_full = fragments[0], fragments[0]["path"]
        expected_active_s1 = 100.0 * s1_frag["durationMs"] / (s1_path_full[-1][0] - s1_path_full[0][0])
        assert abs(row_s1["activeFractionPct"] - expected_active_s1) < 1e-6, (
            f"expected activeFractionPct == {expected_active_s1}, got {row_s1['activeFractionPct']}"
        )
        assert row_s1["activeFractionPct"] > 100.0, (
            f"activeFractionPct should not be clamped at 100%, got {row_s1['activeFractionPct']}"
        )

        # A3 mouse kinematics: populated only for s1 (schema/5, has mouse data), blank elsewhere.
        assert not pd.isna(row_s1["mousePathLengthPx"]), "s1 (schema/5) missing mousePathLengthPx"
        assert row_s1["mousePathLengthPx"] > 0, row_s1["mousePathLengthPx"]
        assert not pd.isna(row_s1["mouseVelocityPxPerSec"]), "s1 (schema/5) missing mouseVelocityPxPerSec"
        assert row_s1["mouseVelocityPxPerSec"] > 0, row_s1["mouseVelocityPxPerSec"]
        for row, label in ((row_s2, "s2"), (row_s3, "s3"), (row_s4, "s4")):
            assert pd.isna(row["mousePathLengthPx"]), f"{label} should have blank mousePathLengthPx (no mouse data)"
            assert pd.isna(row["mouseVelocityPxPerSec"]), (
                f"{label} should have blank mouseVelocityPxPerSec (no mouse data)"
            )

        # --- Tier 3 C2 (mouse-dwell grid): populated only for s1 (schema/5, has mouse data with
        # at least one on-slide point), blank elsewhere ---
        assert not pd.isna(row_s1["mouseCoveragePct"]), "s1 (schema/5) missing mouseCoveragePct"
        assert 0.0 <= row_s1["mouseCoveragePct"] <= 100.0, row_s1["mouseCoveragePct"]
        assert not pd.isna(row_s1["mouseEntropy"]), "s1 (schema/5) missing mouseEntropy"
        assert row_s1["mouseEntropy"] >= 0.0, row_s1["mouseEntropy"]
        for row, label in ((row_s2, "s2"), (row_s3, "s3"), (row_s4, "s4")):
            assert pd.isna(row["mouseCoveragePct"]), f"{label} should have blank mouseCoveragePct (no mouse data)"
            assert pd.isna(row["mouseEntropy"]), f"{label} should have blank mouseEntropy (no mouse data)"

        # --- Tier 3 C2: mouse_<slug>.csv written (s1 has mouse data), self-diagonal cc == 1.0 for
        # the one session with real (non-constant) mouse-dwell data, == 0.0 for the all-zero
        # placeholder grids of the mouse-data-less sessions (cc()'s documented "constant grid ->
        # 0.0" convention) ---
        mouse_files = [f for f in os.listdir(out_dir) if f.startswith("mouse_")]
        assert len(mouse_files) == 1, f"expected exactly one mouse_ file, got {mouse_files}"
        mouse_df = pd.read_csv(os.path.join(out_dir, mouse_files[0]))
        assert list(mouse_df.columns) == ["sessionA", "sessionB", "cc", "iou", "coincidenceLevel", "mouseICC"], (
            mouse_df.columns.tolist()
        )
        assert len(mouse_df) == 16, f"expected 4x4=16 pairwise rows, got {len(mouse_df)}"
        diag_s1 = mouse_df[(mouse_df.sessionA == "s1") & (mouse_df.sessionB == "s1")].iloc[0]
        assert abs(diag_s1["cc"] - 1.0) < 1e-9, (
            f"s1 (real mouse-dwell data) self-diagonal cc should be 1.0, got {diag_s1['cc']}"
        )
        for sid in ("s2", "s3", "s4"):
            diag = mouse_df[(mouse_df.sessionA == sid) & (mouse_df.sessionB == sid)].iloc[0]
            assert abs(diag["cc"] - 0.0) < 1e-9, (
                f"{sid}'s all-zero placeholder mouse grid should self-cc == 0.0 (constant), "
                f"got {diag['cc']}"
            )
        # PT2 (docs/superpowers/specs/2026-07-25-enrichment-polish.md P2): only s1 actually has
        # mouse data on this 4-session slide -- fewer than 2 mouse-carrying sessions -> mouseICC
        # must be blank (icc() is undefined for a single reader), even though the diagonal-reuse
        # row (s1, idx 0) is where coincidenceLevel IS populated.
        assert pd.isna(diag_s1["mouseICC"]), (
            f"mouseICC should be blank with only 1 mouse-data session on the slide, got {diag_s1['mouseICC']}"
        )

        # --- Tier 3 C4 (segment-level linearity): populated for s1/s2 (whose synthetic path
        # dwells right at their own recorded grid's center, so the path visits its own top-hotspot
        # cell many times -- and also drifts through a couple of neighboring hotspot cells, so
        # even post-C4-dedup-fix (consecutive same-cell hits collapsed to one boundary each) there
        # are still >=2 DISTINCT-hotspot boundaries); blank for s3 (no path at all) AND,
        # legitimately, for s4 (its recorded grid is centered elsewhere from its bouncing path by
        # deliberate fixture design -- see build_fragments' f4 comment -- so the path never visits
        # its own top-5 hotspot cells at all: 0 boundary points, a real documented degenerate case,
        # not a bug). Any populated value must still be a valid linearity in [0, 1] -- NOT asserted
        # exactly here (the dedup fix moved s1/s2 off their pre-fix 1.0 to ~0.68/~0.80
        # respectively; the dedicated build_seglin_dwell_fragment fixture below is what pins the
        # exact pre/post-fix numbers). ---
        for row, label in ((row_s1, "s1"), (row_s2, "s2")):
            assert not pd.isna(row["meanSegmentLinearity"]), f"{label} missing meanSegmentLinearity"
            assert -1e-9 <= row["meanSegmentLinearity"] <= 1.0 + 1e-9, (label, row["meanSegmentLinearity"])
        if not pd.isna(row_s4["meanSegmentLinearity"]):
            assert -1e-9 <= row_s4["meanSegmentLinearity"] <= 1.0 + 1e-9, row_s4["meanSegmentLinearity"]
        assert pd.isna(row_s3["meanSegmentLinearity"]), (
            "schema/2 (no path) should have blank meanSegmentLinearity"
        )

        # --- PT3 (docs/superpowers/specs/2026-07-25-enrichment-polish.md P3): ROI-entry segment
        # linearity -- s2 (has a path, but NO annotations at all) and s3 (no path, no annotations)
        # must both be blank (the "no annotations -> blank" case), regardless of path. s1/s4 have
        # annotations + paths but aren't guaranteed to actually cross an ROI-entry boundary twice
        # by this fixture's design (untested here -- see the dedicated build_roi_seglin_fragment
        # fixture below for an exact-value assert), so only bounds-check them if populated. ---
        assert pd.isna(row_s2["meanSegmentLinearityROI"]), (
            "meanSegmentLinearityROI should be blank for a session with a path but no annotations"
        )
        assert pd.isna(row_s3["meanSegmentLinearityROI"]), (
            "meanSegmentLinearityROI should be blank for a session with no path and no annotations"
        )
        for row, label in ((row_s1, "s1"), (row_s4, "s4")):
            if not pd.isna(row["meanSegmentLinearityROI"]):
                assert -1e-9 <= row["meanSegmentLinearityROI"] <= 1.0 + 1e-9, (
                    label, row["meanSegmentLinearityROI"],
                )

        # --- Tier 3 C3 (DTW): scanpath_<slug>.csv gains dtwDistance, diagonal exactly 0.0
        # (self-comparison, by construction of the DP), off-diagonal non-negative and non-blank ---
        scan_files = [f for f in os.listdir(out_dir) if f.startswith("scanpath_")]
        assert len(scan_files) == 1, scan_files
        scan_df = pd.read_csv(os.path.join(out_dir, scan_files[0]))
        assert list(scan_df.columns) == [
            "sessionA", "sessionB", "levenshteinSim", "transitionEntropy", "dtwDistance",
        ], scan_df.columns.tolist()
        assert not scan_df["dtwDistance"].isna().any(), "dtwDistance should never be blank here"
        for sid in ("s1", "s2", "s4"):
            diag = scan_df[(scan_df.sessionA == sid) & (scan_df.sessionB == sid)].iloc[0]
            assert abs(diag["dtwDistance"] - 0.0) < 1e-9, (
                f"{sid}'s self-diagonal dtwDistance should be exactly 0.0, got {diag['dtwDistance']}"
            )
        assert (scan_df["dtwDistance"] >= 0.0).all(), "dtwDistance should never be negative"

        # --- direct metrics-function unit checks (raster_from_path, w-proxy zoom, magPct/scanRate) ---
        s1_path = fragments[0]["path"]  # schema/5, 8-element points, varying dsMilli + mouse
        s2_path = fragments[1]["path"]  # schema/3, 5-element points, constant w

        raster = bf_metrics.raster_from_path(s1_path, IMG_W, IMG_H, 16, 16)
        assert raster is not None, "raster_from_path returned None for a >=2-point path"
        assert raster.size == 16 * 16, f"unexpected raster size: {raster.size}"
        assert raster.sum() > 0, "raster_from_path grid is all-zero"
        assert bf_metrics.raster_from_path([], IMG_W, IMG_H, 16, 16) is None, (
            "raster_from_path should return None for an empty path"
        )
        assert bf_metrics.raster_from_path(s1_path[:1], IMG_W, IMG_H, 16, 16) is None, (
            "raster_from_path should return None for a 1-point path"
        )

        magpct = bf_metrics.magnification_percentage(s1_path, 40.0, IMG_W)
        assert 0.0 <= magpct <= 1.0, f"magnificationPercentage out of [0,1]: {magpct}"
        scan_rate = bf_metrics.scanning_rate_px_per_min(s1_path, 40.0, IMG_W)
        assert scan_rate >= 0.0, f"scanningRatePxPerMin negative: {scan_rate}"

        # schema/3 5-element path (no dsMilli) -> point_zoom falls back to the w-proxy (img_w/w)
        zoom_5el = bf_metrics.point_zoom(s2_path[0], None, IMG_W)
        assert zoom_5el > 0, f"w-proxy zoom should be positive: {zoom_5el}"
        assert len(s2_path[0]) == 5, "s2's path points should be 5-element (schema/3)"
        assert len(s1_path[0]) == 8, "s1's path points should be 8-element (schema/5, incl. mouse)"
        assert bf_metrics.has_mouse_data(s1_path), "s1 (schema/5) should be detected as carrying mouse data"
        assert not bf_metrics.has_mouse_data(s2_path), "s2 (schema/3) should NOT be detected as carrying mouse data"

        # --- Fix B targeted assert: magnification_percentage no longer counts held-zoom ties ---
        tie_path = [
            [0, 100, 100, 400, 300, 1000],
            [250, 100, 100, 400, 300, 1000],
            [500, 100, 100, 400, 300, 1000],
        ]
        magpct_tie = bf_metrics.magnification_percentage(tie_path, None, IMG_W)
        assert magpct_tie == 0.0, (
            f"a constant-zoom path (all ties) must yield magnificationPercentage == 0.0 under "
            f"the strict '>' fix, got {magpct_tie}"
        )

        # --- Fix A targeted assert: coincidence_level uses the visited-footprint denominator ---
        g_a = np.array([1.0, 1.0, 0.0, 0.0])
        g_b = np.array([1.0, 0.0, 1.0, 0.0])
        # normalise_max(g_a) > 0.1 -> [T,T,F,F]; normalise_max(g_b) > 0.1 -> [T,F,T,F]
        # counts = [2,1,1,0] -> visited footprint (>=1) = 3 cells, coincident (>=2) = 1 cell -> 1/3
        old_broken_value = 1.0 / 4.0  # what the pre-fix whole-grid-denominator formula returned
        new_value = bf_metrics.coincidence_level([g_a, g_b], 0.1)
        assert abs(new_value - (1.0 / 3.0)) < 1e-9, (
            f"expected 1/3 (visited-footprint denominator), got {new_value}"
        )
        assert abs(new_value - old_broken_value) > 1e-6, (
            "coincidence_level should no longer match the old whole-grid-denominator formula"
        )

        # --- Fix C targeted assert: the annotation mask is the UNION of each Feature's own
        # rasterization, not a single even-odd test over every Feature's rings pooled together.
        # Two overlapping/nested annotation Features -- an outer rectangle (image px [20,80] x
        # [20,80]) and a smaller rectangle nested fully inside it (image px [40,60] x [40,60]) --
        # on a 10x10 grid over a 100x100 image (cell size 10px, centers at 5,15,...,95). The outer
        # rect's centers fall at grid indices 2-7 (px 25..75); the inner rect's centers fall at
        # indices 4-5 (px 45,55) -- the "overlap zone" that is inside BOTH Features.
        #
        # Hand-derived expected value: since the inner rect is fully nested inside the outer one,
        # the true union of the two Features is just the outer rectangle -- so the overlap-zone
        # cells (rows/cols 4-5) must be classified INSIDE the mask. Concentrating all dwell weight
        # (value 100 in each of the 4 overlap cells, 0 everywhere else -- 400 total) exactly on
        # those cells makes dwellInAnnotationPct's hand-derived expected value a clean 100.0%.
        #
        # Under the pre-fix bug (pool every Feature's rings into one flat list, single even-odd
        # test): a point inside both rectangles crosses one edge of each ring set (1 + 1 = 2
        # crossings) -> EVEN parity -> wrongly classified OUTSIDE. Since all the dwell weight sits
        # exactly on those wrongly-excluded cells, the pre-fix value would instead be 0.0%.
        overlap_gw = overlap_gh = 10
        overlap_img_w = overlap_img_h = 100
        overlap_fc = {
            "type": "FeatureCollection",
            "features": [
                {
                    "type": "Feature",
                    "geometry": {
                        "type": "Polygon",
                        "coordinates": [[[20, 20], [80, 20], [80, 80], [20, 80], [20, 20]]],
                    },
                    "properties": {"name": "tumor", "classification": {"name": "Tumor"}},
                },
                {
                    "type": "Feature",
                    "geometry": {
                        "type": "Polygon",
                        "coordinates": [[[40, 40], [60, 40], [60, 60], [40, 60], [40, 40]]],
                    },
                    "properties": {"name": "focus", "classification": {"name": "HighGradeFocus"}},
                },
            ],
        }
        overlap_grid = [0.0] * (overlap_gw * overlap_gh)
        for r in (4, 5):
            for c in (4, 5):
                overlap_grid[r * overlap_gw + c] = 100.0

        overlap_mask = rasterize_feature_collection(
            overlap_fc, overlap_gw, overlap_gh, overlap_img_w, overlap_img_h
        )
        overlap_mask_2d = overlap_mask.reshape(overlap_gh, overlap_gw)
        for r in (4, 5):
            for c in (4, 5):
                assert overlap_mask_2d[r, c], (
                    f"overlap-zone cell (row {r}, col {c}) -- inside both the outer and inner "
                    f"annotation Features -- should be inside the UNION mask"
                )

        overlap_pct = bf_metrics.dwell_in_mask_pct(overlap_grid, overlap_mask)
        assert abs(overlap_pct - 100.0) < 1e-6, (
            f"expected dwellInAnnotationPct == 100.0 (all dwell weight sits in the overlap zone, "
            f"which the union mask correctly includes); the pre-fix pooled-rings bug would instead "
            f"yield 0.0 (the overlap zone misclassified as outside) -- got {overlap_pct}"
        )

        # --- A2 targeted assert: turn-angle metrics on a hand-derivable minimal L-shaped path ---
        # 3 points: (0,0) -> (10,0) -> (10,10) -- one segment heading east (0deg), one heading
        # south (90deg) -- exactly one interior point -> exactly one turn of 90deg.
        l_path = [
            [0, 0, 0, 400, 300],
            [100, 10, 0, 400, 300],
            [200, 10, 10, 400, 300],
        ]
        mean_turn = bf_metrics.mean_abs_turn_angle_deg(l_path)
        assert abs(mean_turn - 90.0) < 1e-6, (
            f"minimal L-shaped path should have a mean abs turn angle of 90deg, got {mean_turn}"
        )
        turn_ent = bf_metrics.turn_angle_entropy(l_path)
        assert abs(turn_ent) < 1e-6, (
            f"a single-turn path concentrates all mass in one of 8 bins -> entropy ~= 0, got {turn_ent}"
        )
        # <3 points -> blank (NaN), not a crash.
        assert math.isnan(bf_metrics.mean_abs_turn_angle_deg(l_path[:2])), (
            "turn-angle metrics should be blank (NaN) for a <3-point path"
        )
        assert math.isnan(bf_metrics.turn_angle_entropy(l_path[:2])), (
            "turn-angle metrics should be blank (NaN) for a <3-point path"
        )
        assert math.isnan(bf_metrics.mean_abs_turn_angle_deg([])), "blank for an empty path"

        # --- A2 parity-critical assert: turn angles landing exactly on a turnAngleEntropy bin
        # boundary (45-degree multiples), from exact-integer diagonal/axis-aligned pixel deltas --
        # the realistic case an R port's degree-conversion association order (`x*180/pi` vs
        # `x*(180.0/pi)`) could silently disagree on, since floor((deg+180)/45) is a discontinuous
        # step function of `deg`. Path alternates heading 0deg (dx,dy=100,0) and heading 45deg
        # (dx,dy=100,100) -> turns alternate exactly -45deg/+45deg (two distinct bins, not one, so
        # entropy is a non-trivial ~1 bit rather than the degenerate 0 the L-path above exercises).
        boundary_path = [[0, 0, 0, 400, 300]]
        bx, by, bt = 0, 0, 0
        for i in range(21):  # odd count -> 20 turns (even) -> exact 10/10 split, 2 clean bins
            bdx, bdy = (100, 0) if i % 2 == 0 else (100, 100)
            bt += 100
            bx += bdx
            by += bdy
            boundary_path.append([bt, bx, by, 400, 300])
        boundary_turns = bf_metrics._turn_angles_deg(boundary_path)
        assert all(abs(abs(t) - 45.0) < 1e-9 for t in boundary_turns), (
            f"expected every turn to be exactly +/-45deg, got {boundary_turns}"
        )
        boundary_mean = bf_metrics.mean_abs_turn_angle_deg(boundary_path)
        assert abs(boundary_mean - 45.0) < 1e-6, boundary_mean
        boundary_ent = bf_metrics.turn_angle_entropy(boundary_path)
        # 2 equally-likely bins out of 8 -> 1 bit of entropy, normalized by log2(8)=3 -> 1/3.
        assert abs(boundary_ent - (1.0 / 3.0)) < 1e-6, (
            f"expected turnAngleEntropy == 1/3 (2 equally-likely bins out of 8), got {boundary_ent}"
        )

        # --- A3 targeted assert: mouse kinematics skip segments touching the (-1,-1) sentinel,
        # not bridge across them ---
        mk_path = [
            [0, 0, 0, 400, 300, 1000, 0, 0],
            [100, 10, 0, 400, 300, 1000, 10, 0],    # on-slide segment from point0: dist 10 [counted]
            [200, 20, 0, 400, 300, 1000, -1, -1],   # sentinel -- both adjoining segments skipped
            [300, 30, 0, 400, 300, 1000, 40, 0],
            [400, 40, 0, 400, 300, 1000, 50, 0],    # on-slide segment into point4: dist 10 [counted]
        ]
        mplen = bf_metrics.mouse_path_length_px(mk_path)
        assert abs(mplen - 20.0) < 1e-6, (
            f"expected mousePathLengthPx == 20.0 (sentinel-touching segments skipped, not "
            f"bridged), got {mplen}"
        )
        mvel = bf_metrics.mouse_velocity_px_per_sec(mk_path)
        assert mvel > 0, f"mouseVelocityPxPerSec should be positive over the 2 valid segments, got {mvel}"

        # schema/3 5-element path (no mouse data at all) -> both blank.
        assert math.isnan(bf_metrics.mouse_path_length_px(s2_path)), (
            "mouse kinematics should be blank for a path with no mouse data"
        )
        assert math.isnan(bf_metrics.mouse_velocity_px_per_sec(s2_path)), (
            "mouse kinematics should be blank for a path with no mouse data"
        )

        # all-off-slide path -> blank (no valid on-slide segment at all, distinct from a "0" path
        # length -- there is nothing measurable, not a measured-and-stationary cursor).
        off_path = [
            [0, 0, 0, 400, 300, 1000, -1, -1],
            [100, 10, 0, 400, 300, 1000, -1, -1],
        ]
        assert math.isnan(bf_metrics.mouse_path_length_px(off_path)), (
            "an all-off-slide path should yield a blank mousePathLengthPx, not 0.0"
        )
        assert math.isnan(bf_metrics.mouse_velocity_px_per_sec(off_path)), (
            "an all-off-slide path should yield a blank mouseVelocityPxPerSec"
        )

        # --- A4 targeted assert: activeFractionPct, hand-derivable, NOT clamped above 100% ---
        af_path = [[0, 0, 0, 400, 300], [5000, 10, 0, 400, 300]]  # span = 5000ms
        af = bf_metrics.active_fraction_pct(af_path, 7500)  # durationMs=7500 -> 150%
        assert abs(af - 150.0) < 1e-6, f"expected activeFractionPct == 150.0 (not clamped), got {af}"
        assert math.isnan(bf_metrics.active_fraction_pct(af_path[:1], 1000)), (
            "expected blank activeFractionPct for a <2-point path"
        )
        assert math.isnan(bf_metrics.active_fraction_pct(
            [[0, 0, 0, 400, 300], [0, 1, 1, 400, 300]], 1000
        )), "expected blank activeFractionPct for a zero-span path"
        assert math.isnan(bf_metrics.active_fraction_pct(af_path, None)), (
            "expected blank activeFractionPct for a missing durationMs"
        )

        # --- A5 targeted assert: top_hotspots deterministic tie-break (value desc, flat-index asc) ---
        tie_grid = [5.0, 5.0, 3.0, 5.0]  # 2x2 grid: ties at value 5.0 in flat cells 0, 1, 3
        top3 = bf_metrics.top_hotspots(tie_grid, 2, 2, n=3)
        assert [(r, c) for r, c, v in top3] == [(0, 0), (0, 1), (1, 1)], (
            f"expected value-desc/index-asc tie-break order, got {top3}"
        )

        # --- A5 targeted assert: top_transitions deterministic tie-break (count desc, then
        # fromCell/toCell asc) ---
        seq_tie = [0, 1, 0, 2, 0, 1]  # transitions: 0->1 (x2), 1->0 (x1), 0->2 (x1), 2->0 (x1)
        tt = bf_metrics.top_transitions(seq_tie, top_n=10)
        assert tt[0] == (0, 1, 2), f"expected the count=2 transition first, got {tt}"
        assert [(f, t) for f, t, c in tt[1:]] == [(0, 2), (1, 0), (2, 0)], (
            f"expected count-1 ties broken by (fromCell,toCell) ascending, got {tt}"
        )
        assert bf_metrics.top_transitions([]) == [], "top_transitions should be [] for an empty sequence"
        assert bf_metrics.top_transitions([0]) == [], "top_transitions should be [] for a 1-element sequence"

        # --- .zip input also works ---
        zip_path = os.path.join(tmp, "fragments.zip")
        write_fragments_to_zip(fragments, zip_path)
        zip_out = os.path.join(tmp, "out_zip")
        analyze([zip_path], zip_out, reference="s1")
        zip_metrics = pd.read_csv(os.path.join(zip_out, "metrics.csv"))
        assert len(zip_metrics) == 4, f"zip input: expected 4 metrics rows, got {len(zip_metrics)}"

        # --- Phase 3: navigation<->accuracy correlation, on a dedicated graded fixture ---
        graded_fragments, graded_rows, key_rows = build_graded_fragments()
        graded_in = os.path.join(tmp, "in_graded")
        os.makedirs(graded_in, exist_ok=True)
        write_fragments_to_dir(graded_fragments, graded_in)

        graded_csv_path = os.path.join(tmp, "graded.csv")
        _write_simple_csv(graded_csv_path, ["slideKey", "sessionId", "correct"], graded_rows)
        key_csv_path = os.path.join(tmp, "key.csv")
        _write_simple_csv(key_csv_path, ["slideKey", "correctDx"], key_rows)

        graded_out = os.path.join(tmp, "out_graded")
        analyze([graded_in], graded_out, key_csv=key_csv_path, graded_csv=graded_csv_path)

        check_nav_accuracy(out_dir, graded_out)
        check_hand_grade_only(graded_out)

        # --- Finding-1 regression: two sessions sharing a --labels display label on one slide ---
        check_label_collision_regression(tmp)

        # --- Tier 2 (B1-B4): idle exclusion, Drew-fidelity zoom, canonical mag bands, mag-source ---
        check_tier2_direct_unit_asserts()
        check_tier2_idle_fixture(tmp)
        check_tier2_zoom_fidelity_fixture(tmp)
        check_tier2_magband_scheme_cli(tmp)

        # --- Tier 3 C1: I-DT fixation extraction ---
        check_tier3_direct_unit_asserts()
        check_tier3_fixation_fixture(tmp)

        # --- Tier 3 C2/C3/C4: mouse-dwell map + cross-reader mouse agreement, DTW trajectory
        # similarity, segment-level linearity ---
        check_tier4_direct_unit_asserts()
        check_tier4_mouse_fixture(tmp)
        check_tier4_seglin_fixture(tmp)
        check_tier4_seglin_dwell_fixture(tmp)

        # --- Tier 3 C6: JSD, precision@k/recall, visit-count Jaccard, union area, reader-count map ---
        check_tier6_direct_unit_asserts()
        check_tier6_c6_fixture(tmp)

        # --- Final review (2026-07-24): zero-size-grid guards (visit-count, mouse-raster),
        # precision@k strictly-positive, fixation idle-boundary ---
        check_finalfix_zerogrid_path_fixture(tmp)
        check_finalfix_zerogrid_mouse_fixture(tmp)
        check_finalfix_topk_sparse_fixture(tmp)
        check_finalfix_idle_fixation_fixture(tmp)

        # --- Polish final-review (docs/superpowers/sdd/polish-finalfix-report.md): root-cause
        # zero-dim-grid rejection at load (io._is_valid_fragment), resample_nn/raster_from_path
        # defense-in-depth guards, and the non-numeric baseMagnification crash (point_zoom /
        # magnificationSource / true_magnification) ---
        check_polish_degenerate_plus_normal_fixture(tmp)
        check_polish_canonical_degenerate_fixture(tmp)
        check_polish_nonnumeric_basemag_fixture(tmp)
        check_polish_mouse_icc_allzero_fixture(tmp)

        # --- P1 selftest coverage gaps (docs/superpowers/specs/2026-07-25-enrichment-polish.md):
        # consensus_count_<slug>.csv at 3 sessions, meanDiff's n=1-per-group boundary, and
        # independent calibration-summary value asserts ---
        check_consensus3_fixture(tmp)
        check_meandiff_n1_boundary(tmp)
        check_calibration_direct_unit_asserts()

        # --- PT2 (docs/superpowers/specs/2026-07-25-enrichment-polish.md P2): mouseICC ---
        check_mouse_icc_fixture(tmp)

        # --- PT3 (docs/superpowers/specs/2026-07-25-enrichment-polish.md P3): ROI-entry segment
        # linearity ---
        check_pt3_direct_unit_asserts()
        check_pt3_roi_seglin_fixture(tmp)

        # --- PT4 (docs/superpowers/specs/2026-07-25-enrichment-polish.md P4): per-magnification-
        # band cross-reader agreement ---
        check_pt4_magband_agreement_fixture(tmp)
        check_pt4_magband_agreement_frac_fixture(tmp)
        check_pt4_magband_agreement_partial_fixture(tmp)
        check_pt4_tercile_scheme_no_file(tmp)

        # --- Screening efficiency (Abe et al. 2026, doi:10.1002/cncy.70132): viewport-proxy LPF
        # main-object biomarkers vs a --roi/--reference mask, in reference_<slug>.csv and
        # nav_accuracy.csv ---
        check_screening_efficiency_direct_unit_asserts()
        check_screening_efficiency_fixture(tmp)
        # Finding 1 (.superpowers/sdd/task-screening-report.md): --reference-only (no --roi)
        # must not leak img_w/img_h from the earlier hotspots loop.
        check_screening_efficiency_reference_only_regression(tmp)

        # Cell-center center_of_mass: a uniform grid must report exact geometric center (0.5, 0.5).
        from blinded_focus import metrics as _m
        _cx, _cy = _m.center_of_mass([1.0] * (8 * 6), 8, 6)
        assert abs(_cx - 0.5) < 1e-12 and abs(_cy - 0.5) < 1e-12, f"uniform CoM != (0.5, 0.5): {(_cx, _cy)}"
        _single = [0.0] * (4 * 4)
        _single[0] = 5.0
        _scx, _scy = _m.center_of_mass(_single, 4, 4)
        assert abs(_scx - 0.125) < 1e-12 and abs(_scy - 0.125) < 1e-12, f"single-cell CoM: {(_scx, _scy)}"

        print("OK: all selftest assertions passed")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    try:
        run()
    except AssertionError as exc:
        print(f"SELFTEST FAILED: {exc}", file=sys.stderr)
        sys.exit(1)
