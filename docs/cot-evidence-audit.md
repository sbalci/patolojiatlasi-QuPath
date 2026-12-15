# Audit exported Pathology-CoT evidence

This local Python tool checks whether an existing Pathology-CoT case export contains
the evidence its transcript references. It records reproducible file fingerprints,
checks the available spatial metadata, and keeps recording origin separate from
the human-authored or reviewed narrative.

## Why this belongs here

The December 6, 2026 discussion about [OpenAI Microscope](https://microscope.openai.com/about)
identified a useful distinction for pathology projects: a visualization of a neural
feature, an explanation attached to a particular image, and evidence that a diagnosis
or reasoning process is valid are different things. Microscope's About page describes
precomputed visualizations and says that Microscope itself is not currently available
for custom models. It is a useful teaching reference, but it does not audit our exports
or expose the internal reasoning of a model used in a bladder study.

This repository already exports reviewed image evidence through
[`PathologyCotExport`](../src/main/java/com/patolojiatlasi/qupath/pathologycot/PathologyCotExport.java).
The exporter writes its transcript before reading and writing the images. An interrupted
export can therefore contain references to missing crops. Reusing an output folder can
also leave older crop files behind. The audit identifies these conditions before a case
is used for teaching, annotation review, or a research dataset.

The tool does **not** alter the exporter, launch QuPath, run a pathology model, upload
images, or change any source files. It works with completed case folders rather than
raw blinded-focus fragments or authored `recording.json` files.

## Run it

Requires Python 3.10 or later; no packages or downloads are needed.

From the repository root on Windows:

```powershell
py -3 tools\audit-cot-evidence.py "D:\CoT\case-001" --out "D:\CoT\audit-001.json"
```

On Linux or macOS:

```bash
python3 tools/audit-cot-evidence.py /data/cot/case-001 --out /data/cot/audit-001.json
```

Keep the report with the reviewed case. To check a later copy against those observed bytes:

```powershell
py -3 tools\audit-cot-evidence.py "D:\CoT\case-001" --baseline "D:\CoT\audit-001.json" --out "D:\CoT\audit-002.json"
```

Without `--out`, the report goes to standard output. Choose a new file in an existing
directory. In the case folder, the audit reserves all exporter filenames, even when
an image or sidecar is missing. Run the audit after export has finished.

## What is checked

The supported contract is the exporter present at
[`a527c378`](https://github.com/sbalci/patolojiatlasi-QuPath/blob/a527c37887e88274b8e015bd8f3193826d8d2de9/src/main/java/com/patolojiatlasi/qupath/pathologycot/PathologyCotExport.java):

| File or field | Check |
|---|---|
| `conversation.json` | A nonblank task precedes the thumbnail in the first turn. The plan, crop and explanation pairs, and final conclusion follow in order. Each turn must contain exactly the expected parts. |
| `thumbnail.jpeg` | Present ordinary file; JPEG frame dimensions and start/end markers can be read. |
| `box_N.jpeg` / `cyto_box_N.jpeg` | Planned action, ordinal, filename, and image turn correspond; each referenced file exists. Unreferenced crop files are reported as possible stale exports. |
| `<inspect>` / `<peek>` boxes | Integer `[x0, y0, x1, y1]` bounds lie within the actual thumbnail dimensions. |
| `README.txt` | Present; fingerprinted as part of the case. The tool does not infer legal permission from its wording. |
| `provenance.json` | The audit checks `pathology-cot-case-provenance/1` metadata for consistency. An absent legacy file produces a warning. A file containing JSON `null` is invalid. |
| Audited file bytes | SHA-256 and byte count are recorded. With `--baseline`, added, missing, or changed files are reported. |

The plan starts with `Planlanan adımlar:` and has one numbered line per crop in
the exporter's format. A plan with no crops contains only the heading. Explanation
text and the text between the conclusion tags may be empty.

The report is deterministic for unchanged inputs: it contains no audit time, absolute
case path, diagnosis, free-text rationale, or full copied metadata. It still describes
a research artifact and should not automatically be considered anonymous. Hashes are
file fingerprints, not proof that the files came from a particular person or scanner.

Only the named transcript, governance note, optional provenance, thumbnail, and the
exporter's numbered crop files are inventoried. Unrelated files in the folder are not
covered by the baseline comparison. Image references containing directories, URLs,
or names outside the exporter convention are rejected. Symlinked source files are rejected.

### Recording origin

The audit mirrors the supported metadata distinctions in
[`PathologyCotProvenance`](../src/main/java/com/patolojiatlasi/qupath/pathologycot/PathologyCotProvenance.java):

| Report value | Required metadata interpretation |
|---|---|
| `authored_demonstration` | Declared authored origin agrees with `atlas-cot-authored/1` and any supplied mode, intent, and visible-indicator fields. |
| `blinded_observation` | Declared blinded origin agrees with `atlas-focus-contribution/5` and any supplied mode, intent, and visible-indicator fields. |
| `unknown` | Origin is absent, explicitly unknown, unsupported, or contradictory. Contradictory current metadata is also an audit error. |

No classification is inferred from an `assistant` role, a plausible explanation, or
export consent. In this export format, assistant turns can contain a pathologist's
reviewed notes. They are not observations of a model's internal reasoning. Metadata
consistency is also not cryptographic authentication of how a recording was obtained.

### Spatial limits

The existing exporter scales ROI bounds into the thumbnail and rounds them. These are
**thumbnail coordinates**, not full-resolution slide coordinates. The audit checks that
coordinate system only. A very small ROI can round to a zero-width or zero-height
thumbnail box; that receives a warning rather than an invented full-resolution region.

The current case folder does not preserve exact level-0 crop bounds, the crop's
downsample, or microns per pixel. The audit reports this absence explicitly and cannot
reconstruct those values from the JPEG dimensions. Keep the source recording and
reviewed tour separately if the protocol needs exact spatial provenance. Do not treat
this audit as a QuPath/GeoJSON coordinate round-trip acceptance test.

JPEG dimensions are read from frame headers. The tool does not decode the compressed
pixels, verify that the tissue is the expected tissue, or detect a damaged pixel stream
that retains plausible headers. A baseline detects later byte changes; the first audit
cannot establish whether a visually incorrect image was already present.

## Interpreting the result

| Status / exit code | Meaning |
|---|---|
| `complete`, exit `0` | The supported structural and metadata checks passed. |
| `complete_with_warnings`, exit `0` | Checks passed with a stated limitation, such as unknown legacy origin or thumbnail rounding. Review the warnings before including the case in a study. |
| `incomplete`, exit `1` | A required file/relationship is invalid, or a baseline differs. Review `errors` and `baseline_comparison`. |
| No complete report, exit `2` | Invocation, input directory, baseline, or report-writing failure. |

These statuses describe file-level evidence checks. They do not establish clinical
accuracy, adequacy of sampled tissue, independence of readers, sufficiency of evidence,
or faithful chain-of-thought. In a bladder study, eligibility criteria and diagnostic
reference standards must still be defined in the study protocol. This tool is usable
across organs because it makes no organ-specific diagnostic inference.

## Validation

```bash
python -m unittest discover -s tools/tests -p 'test_audit_cot_evidence.py' -v
```

The synthetic suite reproduces the exporter's transcript and filename pattern with an
embedded, generated JPEG. It checks mixed inspect/peek stops, interrupted exports,
stale crop files, reference mismatches, unsafe paths, inconsistent provenance, unknown
legacy origin, coordinate bounds and rounding, malformed JSON/JPEG headers, deterministic
read-only behavior, baseline drift, and refusal to overwrite an existing report. Tests
require no patient data, model weights, network access, QuPath, or third-party packages.

The dedicated workflow runs this suite on Linux and Windows. A passing synthetic suite
is not a completed GUI acceptance run on an actual QuPath case export; perform that
check on an approved local case before adopting the audit in a study workflow.

### Related reading

- [OpenAI Microscope: About](https://microscope.openai.com/about) — purpose, precomputed visualizations, and custom-model limitation.
- [OpenAI Microscope announcement](https://openai.com/index/microscope/) — research and educational motivation.
- [Blinded-focus analysis](../analysis/README.md) — navigation and dwell analysis, a separate input format and research question.
