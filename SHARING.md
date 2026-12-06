# Sharing a blinded-research project

*Türkçe sürüm: [SHARING.tr.md](SHARING.tr.md).*

A guide for **study coordinators and participating researchers** who use the
`qupath-extension-atlas` QuPath extension to run **blinded slide-viewing studies** on
digital pathology whole-slide images: it explains how to hand out a **QuPath blinded-research
project** (silent, anonymized focus recording) and get the data back — for spatial · temporal ·
directional viewing research (eye-tracking-style analysis without an eye tracker).

**Quick start:** researchers → [section 1](#1-install-qupath--the-extension--before-opening-the-project),
then open the project and read slides normally, then email back the one `atlas-focus_*.zip`.
Coordinators → [Package to send](#package-to-send), then [consent model](#consent-model--and-the-observer-effect-tradeoff-read-this).

Two parts: a **researcher quick guide** (give this to whoever opens the project) and a
**coordinator guide** (for whoever prepares and sends it).

> **Short answer to "is QuPath enough, or do they need the extension?"** — **Both.** Plain QuPath
> alone is *not* enough. The `qupath-extension-atlas` extension provides (1) the Deep-Zoom reader
> that opens atlas slides and (2) the entire recording + consent mechanism. Without it, the atlas
> slides won't display and the recording flag does nothing.

---

## For the researcher (receiving the project)

### 1. Install QuPath + the extension — **before** opening the project

1. **QuPath 0.6 or newer** — download from [qupath.github.io](https://qupath.github.io) (runs on Java 21).
2. **The extension** (required — opens the slides *and* runs the recording). Easiest if the
   coordinator included the JAR in the package:
   - **Bundled JAR (simplest):** drag **`qupath-extension-atlas-<version>.jar`** (in the package)
     onto the QuPath window → confirm the install → **restart QuPath**. No internet or catalog
     needed for this step.
   - *Or* **Catalog:** QuPath → `Extensions ▸ Manage extension catalogs ▸ Add` →
     `https://github.com/sbalci/patolojiatlasi-QuPath` → then `Extensions ▸ Manage extensions ▸
     Install` → restart.
   - *Or* **Download the JAR** from the project's GitHub *Releases* and drag it on as above.
3. **Internet** — only if the project uses **atlas** slides (they stream from
   `images.patolojiatlasi.com`); nothing to download in advance. Local-slide projects don't need it.

> ⚠️ **Install the extension first.** If you open the project without it, nothing is damaged — but
> the slides won't display (an "unable to build server" message), the recording won't run, and the
> session is wasted. Just install the extension, reopen, and it works.

### 2. Open the project

1. Unzip the project folder somewhere stable (e.g. Documents). Keep it intact — don't move files
   out of it (`project.qpproj`, `data/`, `atlas-research.json`, …).
2. QuPath → `File ▸ Project… ▸ Open project…` → choose **`project.qpproj`**.
3. You may see a one-time **"Araştırma kaydı"** notice explaining that, if you accept, your viewed
   regions and time are recorded **anonymously and silently** (no identity, nothing shown on screen).
   Click **OK** to take part. *(Some studies obtain consent separately at enrollment — in that case
   no notice appears; ask your coordinator.)*
4. **If a slide won't open** and the project uses **your own local slides:** QuPath will offer to
   locate/update the file — point it at the folder where you saved the slide files the coordinator
   sent **separately** (`File ▸ Project… ▸ Import images`/the URI-update prompt). Atlas slides need
   no relinking (they stream from a URL).

### 3. Just read the slides — normally

Pan, zoom, and move between slides exactly as you normally would. **Everything is recorded
automatically and silently** — there are no buttons to press and no heatmap is shown (that's
deliberate: seeing where you'd looked would change how you look). Work naturally.

> ⚠️ **If your study asks you to draw annotations,** the annotation shapes *and any note/comment text
> you type on them* are saved into your returned data. **Never type an identifying detail** (patient
> name, MRN, accession/case number) into an annotation note — the geometry is anonymized, but free
> text you type is stored verbatim.

> ⚠️ **If your study asks you to record a diagnosis,** after finishing a slide you may be
> auto-prompted, or you can open **Extensions ▸ Araştırma ▸ Odak ısı haritası ▸ Bu slayt için
> tanı/karar gir…** yourself, to type a free-text diagnosis and an optional 1–5 confidence rating.
> **Never type an identifying detail** (patient name, MRN, accession/case number) into the
> diagnosis field — like an annotation note, it is stored verbatim in your returned data. Your
> coordinator can turn the auto-prompt off; either way, **the very last slide before you quit
> QuPath gets no auto-prompt** (a pop-up during shutdown isn't safe) — use the menu action above
> before closing if that slide still needs a decision recorded.

### 4. Send your data back

When you finish (close the project, or quit QuPath), the extension writes **one file** into the
project folder:

```
<your project folder>/atlas-focus_<date-time>_<id>.zip
```

**Email that one zip to the coordinator.** (If unsure, send the whole `atlas-focus/` sub-folder — it
always contains everything.) It's **anonymized** — no name, a random session id, and a date only —
so it's safe to send. This *data* zip is a **different file** from the *project* zip you received.

### FAQ

- **Do I really need the extension?** Yes — see the top. QuPath alone can't open the slides or record.
- **A slide won't load.** Atlas slide → check your internet. Your own slide → relink it (step 2.4).
- **Where's my data?** In the project folder: `atlas-focus/` and the `atlas-focus_*.zip`.
- **Is it anonymous?** Yes — no name, random id, date only.
- **Nothing happens when I "record".** Correct — it's blinded by design; the recording is invisible.
- **Can I check or toggle recording myself?** Normally you shouldn't need to — the project starts it
  for you. The optional manual toggle lives at **Extensions ▸ Araştırma ▸ Odak ısı haritası ▸
  Gezinme kaydı (araştırma)** if you ever need it (e.g. to confirm it's on).

---

## For the coordinator (preparing & sending the project)

### Package to send

Put these in the zip you distribute (keep it small — see slide notes below):

- The **project folder** (`project.qpproj`, `data/`, `atlas-research.json`).
- The **extension JAR** `qupath-extension-atlas-<version>.jar` (so recipients just drag-drop it —
  no catalog/internet install, and the version is guaranteed to match). MIT-licensed, fine to
  redistribute.
- A short **`README-first.txt`** (template at the bottom of this file).

### Slides — keep the project zip small

- **Atlas slides (works today):** build the project from the atlas browser
  (`Extensions ▸ Patoloji Atlası ▸ Slaytlara göz at… ▸ Proje oluştur…`) with the
  **"Araştırma projesi — gezinme kaydı (blinded)"** box checked. Entries are **DZI URLs**, so the
  project zip is tiny and slides stream on the recipient's machine (they need internet + the
  extension).
- **Your own local slides (SVS, etc.):** the project builder is atlas-only, so build a **normal
  QuPath project** from your slides, then flag it as a research project one of two ways:
  - **One-click (recommended):** with the project open, **Extensions ▸ Araştırma ▸ "Mevcut projeyi
    araştırma projesi yap (gezinme kaydı)…"** writes the sidecar for you, confirms once, and starts
    recording immediately in this session too.
  - **Manual:** add an `atlas-research.json` file yourself in the project folder:
    ```json
    { "schema": "atlas-research/1", "blindedTracking": true, "consented": false }
    ```
  Either way, the extension's project-open hook reads the sidecar regardless of slide source, so
  blinded recording turns on for every future open. **Share the slide files separately** (they're
  large — zipping them into the project is impractical); recipients relink them on open.

### Consent model — and the observer-effect tradeoff (read this)

Telling a reader, in the moment, that their viewing is being recorded can **change how they look**
(reactivity / Hawthorne effect) — which undermines the unbiased design. Choose deliberately:

- **(A) Enrollment consent + silent recording — recommended for validity.** Obtain written informed
  consent **once at enrollment** (IRB-approved; general wording, e.g. "your use of the slide software
  may be recorded anonymously"), then ship with `atlas-research.json` **`"consented": true`** so **no
  in-app notice appears** and behavior stays natural. Reduce reactivity further with: general framing
  (you needn't name gaze/dwell as the measure — IRBs permit incomplete, non-deceptive disclosure with
  a debrief), a **natural task** (real diagnostic/teaching work), and **habituation** (discard the
  first few warm-up sessions). Debrief participants afterward and offer data withdrawal.
- **(B) In-app per-session consent.** Ship with **`"consented": false`**; each reader sees the
  one-time notice on first open. Simplest as a digital consent record, but the most priming.
- **Useful fact:** for **comparative** questions (expert vs trainee, condition A vs B) the observer
  effect is a shared constant across groups and **largely cancels out** — comparisons stay valid even
  with some reactivity.

> ⚠️ **Consent footgun.** When *you* build/test the project, the consent prompt fires in **your own**
> QuPath. If you click **OK**, `consented:true` is written into `atlas-research.json` and kept. So:
> for model (B), **Cancel** it (or set `"consented": false`) **before zipping**; for model (A),
> leaving `true` is intentional. Ship the wrong value and every recipient either records with no
> notice (B intended) or is prompted when you didn't want it (A intended).

> **This is an ethics/IRB decision.** The incomplete-disclosure-plus-debrief design must be approved
> by your ethics board. This guide describes standard methodology; it doesn't prescribe your choice.

### Getting data back & analyzing it

- Recipients return `atlas-focus_*.zip` files (anonymized). Keep your **`sessionId → participant`
  map out-of-band** (a separate file held by a third party) — that's what makes the study
  **double-blind**: the analyst works blind to identity (and, if you use condition codes, to group).
- Analyze the returned zips with the tools in **[`analysis/`](analysis/README.md)**:
  - `analysis/python/` (numpy/pandas/matplotlib/scipy) or `analysis/R/` (jsonlite/ggplot2/irr) —
    per-user metrics, cross-user agreement/consensus, reference (expert/ROI) comparison, scanpath.
  - `tools/quicklook-blinded-focus.py` — zero-dependency heatmap PNGs for a fast look.
  - Use condition-coded `--labels sessionId,label` (never names).
- The recording captures five dimensions: **spatial** (dwell grid, hotspots, coincidence),
  **temporal** (dwell-ms + total duration, idle time), **zoom** (magnification bands, scanning vs
  drilling), **trajectory** (the ordered scanpath, schema/3: turn-angle, fixations, DTW), and
  **mouse/cursor** (schema/5: cursor coupling, mouse-dwell agreement). The enriched metric set
  (idle-exclusion caveats, fixation/DTW/mouse-agreement outputs, the canonical-vs-tercile
  magnification-band switch, etc.) is documented under "Phase 3 enrichment" in
  [`analysis/python/README.md`](analysis/python/README.md) /
  [`analysis/R/README.md`](analysis/R/README.md) — read it before comparing older vs newer output.

#### If your study records a per-slide diagnosis — the two-pass hand-grading workflow

A recorded diagnosis is always **free text**; nothing auto-grades it (no synonym matching, no
string comparison against an answer key). Grading is a deliberate, hand-done second pass:

1. **First pass — collect the diagnoses.** Run the analysis, optionally with `--key key.csv`
   (`slideKey,correctDx`, header row optional) if you want a reference answer shown for
   comparison. This writes `decisions.csv` — one row per (slide, session) with `diagnosis`,
   `confidence` (1–5 or blank), and `correctDx` alongside it — but its `correct` column is
   **blank**. `--key` is **display-only**: it never marks a row correct/incorrect.
2. **Hand-grade.** Open `decisions.csv`, compare each row's `diagnosis` to the reference answer
   yourself (clinical judgement — that's the point of leaving it free text, not a picklist), and
   write a new sheet `slideKey,sessionId,correct` (`correct` = `1`/`0`). The join is on the stable
   `sessionId`, **not** the display `session` label, so this sheet stays valid even if you
   re-label sessions later.
3. **Second pass — re-run with the grades.** Re-run with `--graded decisions_graded.csv` (your
   sheet from step 2). This re-writes `decisions.csv` with `correct` populated, and additionally
   writes `nav_accuracy.csv` plus a "Navigation ↔ diagnostic accuracy" section in `summary.md` —
   correlating navigation metrics (zoom, scanning rate, coverage, …) against correct/incorrect,
   under the guard rules documented in
   [`analysis/python/README.md`](analysis/python/README.md) /
   [`analysis/R/README.md`](analysis/R/README.md). Without `--graded`, no accuracy correlation is
   computed — it needs at least one hand-graded row.

---

## `README-first.txt` — drop this in each zip

```
QuPath blinded-research project — quick start

1. Install QuPath 0.6+  (https://qupath.github.io).
2. Install this extension: drag qupath-extension-atlas-<version>.jar onto the
   QuPath window, confirm, and RESTART QuPath.  (Do this BEFORE step 3.)
3. In QuPath: File > Project... > Open project... > project.qpproj
   - Accept the one-time "Araştırma kaydı" notice if it appears.
   - Atlas slides stream over the internet; for local slides, relink when asked.
4. Just review the slides normally. Recording is automatic, silent, anonymous.
5. When done, email the file  atlas-focus_<date>_<id>.zip  (in the project
   folder) back to the study coordinator.

Questions: see SHARING.md.
```
