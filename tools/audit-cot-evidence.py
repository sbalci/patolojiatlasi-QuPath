#!/usr/bin/env python3
"""Audit an existing PathologyCotExport case folder, entirely offline.

Python 3.10+, standard library only. This checks exported evidence and metadata,
not diagnostic correctness, hidden model reasoning, or pixel-level JPEG decoding.
See docs/cot-evidence-audit.md for the supported exporter contract and limitations.
"""

import argparse
import hashlib
import json
from pathlib import Path
import re
import struct
import sys

SCHEMA = "pathology-cot-evidence-audit/1"
PROVENANCE_SCHEMA = "pathology-cot-case-provenance/1"
CROP_NAME = re.compile(r"(?:cyto_)?box_[1-9][0-9]*\.jpeg\Z")
IMAGE_NAME = re.compile(r"(?:thumbnail|(?:cyto_)?box_[1-9][0-9]*)\.jpeg\Z")
PLAN_HEADER = "Planlanan adımlar:"
COORD = r"(0|[1-9][0-9]{0,9})"
PLAN_LINE = re.compile(
    r"([1-9][0-9]{0,9})\. <(inspect|peek)>\[" + ",".join([COORD] * 4)
    + r"\]</\2> \(((?:cyto_)?box_[1-9][0-9]*\.jpeg)\)"
)
SOF_MARKERS = {0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7,
               0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF}
LIMITS = [
    "SHA-256 records the bytes observed now; it does not authenticate their source.",
    "JPEG dimensions come from headers; compressed pixels are not decoded or validated.",
    "Action boxes are rounded thumbnail pixels, not level-0 slide coordinates.",
    "These exports do not retain exact crop bounds, crop downsample, or microns per pixel.",
    "Human-authored or reviewed assistant turns are not observed model reasoning.",
    "Completeness and metadata consistency do not establish diagnostic or CoT validity.",
]


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON key")
        result[key] = value
    return result


def _invalid_constant(_value):
    raise ValueError("non-finite JSON number")


def load_json(data):
    return json.loads(data.decode("utf-8"), object_pairs_hook=_unique_object,
                      parse_constant=_invalid_constant)


def jpeg_dimensions(stream):
    """Read a JPEG frame header. This is deliberately not a JPEG decoder."""
    stream.seek(0)
    if stream.read(2) != b"\xff\xd8":
        raise ValueError("missing JPEG start marker")
    stream.seek(-2, 2)
    if stream.read(2) != b"\xff\xd9":
        raise ValueError("missing JPEG end marker")
    stream.seek(2)
    while True:
        if stream.read(1) != b"\xff":
            raise ValueError("invalid JPEG marker")
        marker = stream.read(1)
        while marker == b"\xff":
            marker = stream.read(1)
        if not marker or marker[0] in (0xD9, 0xDA):
            raise ValueError("missing JPEG frame dimensions")
        if marker[0] == 0x01 or 0xD0 <= marker[0] <= 0xD7:
            continue
        length_bytes = stream.read(2)
        if len(length_bytes) != 2:
            raise ValueError("truncated JPEG segment")
        length = struct.unpack(">H", length_bytes)[0]
        if length < 2:
            raise ValueError("invalid JPEG segment length")
        segment = stream.read(length - 2)
        if len(segment) != length - 2:
            raise ValueError("truncated JPEG segment")
        if marker[0] in SOF_MARKERS:
            if len(segment) < 6:
                raise ValueError("truncated JPEG frame")
            height, width = struct.unpack(">HH", segment[1:5])
            if not width or not height:
                raise ValueError("zero JPEG dimensions")
            return {"width": width, "height": height}


def audit_case(case_dir):
    root = Path(case_dir).resolve()
    if not root.is_dir():
        raise ValueError("case input must be an existing directory")
    report = {"schema": SCHEMA, "files": {}, "regions": [], "errors": [],
              "warnings": [], "recording_origin": "unknown", "limits": LIMITS,
              "coordinate_system": "thumbnail_pixels_xyxy",
              "source_slide_geometry_available": False,
              "pixel_decode_validated": False}

    def issue(level, code, message):
        report[level].append({"code": code, "message": message})

    def read_file(name, required=True, parse=False):
        path = root / name
        if not path.exists() and not path.is_symlink():
            if required:
                issue("errors", "missing_file", "Missing required file: " + name)
            return None
        if path.is_symlink() or not path.is_file():
            issue("errors", "not_regular_file", "Expected an ordinary file: " + name)
            return None
        try:
            with path.open("rb") as stream:
                before = path.stat()
                digest = hashlib.sha256()
                size = 0
                for block in iter(lambda: stream.read(1024 * 1024), b""):
                    digest.update(block)
                    size += len(block)
                entry = {"sha256": digest.hexdigest(), "size_bytes": size}
                report["files"][name] = entry
                if name.endswith(".jpeg"):
                    try:
                        entry["jpeg_header_dimensions"] = jpeg_dimensions(stream)
                    except (ValueError, OSError) as error:
                        issue("errors", "invalid_jpeg_header", name + ": " + str(error))
                parsed = None
                if parse:
                    stream.seek(0)
                    parsed = load_json(stream.read())
                after = path.stat()
                if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
                    issue("errors", "file_changed_during_read", "File changed during audit: " + name)
                return parsed
        except (OSError, ValueError, UnicodeError):
            issue("errors", "unreadable_file", "Unreadable or invalid JSON file: " + name)
            return None

    turns = read_file("conversation.json", parse=True)
    read_file("README.txt")
    provenance = read_file("provenance.json", required=False, parse=True)
    if "provenance.json" not in report["files"]:
        issue("warnings", "unknown_origin", "Recording origin is unavailable; do not infer it from transcript roles.")
    elif not isinstance(provenance, dict) or provenance.get("schema") != PROVENANCE_SCHEMA:
        issue("errors", "unsupported_provenance", "Expected pathology-cot-case-provenance/1 metadata.")
    else:
        declared = provenance.get("recordingOrigin")
        evidence = provenance.get("cotProvenance")
        inferred = "unknown"
        if isinstance(evidence, dict):
            for source, origin, mode, intent, visible in [
                ("atlas-cot-authored/1", "authored_demonstration", "authored", "demonstration", True),
                ("atlas-focus-contribution/5", "blinded_observation", "blinded", "observation", False),
            ]:
                indicator = evidence.get("recordingIndicatorVisible")
                if (evidence.get("sourceSchema") == source
                        and evidence.get("recordingMode") in (None, mode)
                        and evidence.get("captureIntent") in (None, intent)
                        and (indicator is None or (type(indicator) is bool and indicator is visible))):
                    inferred = origin
        if declared == "unknown":
            issue("warnings", "unknown_origin", "The exporter explicitly records unknown origin.")
        elif declared in ("authored_demonstration", "blinded_observation") and declared == inferred:
            report["recording_origin"] = declared
        else:
            issue("errors", "inconsistent_provenance", "Recording origin disagrees with supported recording metadata.")
        if provenance.get("anonymized") is not False:
            issue("errors", "inconsistent_anonymization", "This exporter contract requires anonymized=false.")

    references = []
    if not isinstance(turns, list) or len(turns) < 3:
        issue("errors", "invalid_transcript", "Expected the exporter turn list with at least three turns.")
        turns = []
    for index, turn in enumerate(turns):
        if (not isinstance(turn, dict) or turn.get("role") not in ("user", "assistant")
                or not isinstance(turn.get("content"), list) or not turn["content"]):
            issue("errors", "invalid_turn", "Invalid transcript turn at index " + str(index))
            continue
        if index == 0:
            expected_parts = ["text", "image"]
        elif index % 2 == 0 and index != len(turns) - 1:
            expected_parts = ["image"]
        else:
            expected_parts = ["text"]
        actual_parts = [part.get("type") if isinstance(part, dict) else None for part in turn["content"]]
        if actual_parts != expected_parts:
            issue("errors", "invalid_content", "Unexpected content sequence at turn " + str(index))
        for part in turn["content"]:
            if not isinstance(part, dict):
                issue("errors", "invalid_content", "Invalid content part at turn " + str(index))
            elif part.get("type") == "image":
                name = part.get("image")
                if not isinstance(name, str) or not IMAGE_NAME.fullmatch(name):
                    issue("errors", "unsafe_image_reference", "Image reference must be an exporter filename at turn " + str(index))
                else:
                    references.append((index, name))
            elif part.get("type") != "text" or not isinstance(part.get("text"), str):
                issue("errors", "invalid_content", "Unsupported content part at turn " + str(index))

    def text_at(index):
        if index >= len(turns) or not isinstance(turns[index], dict):
            return ""
        parts = turns[index].get("content")
        if not isinstance(parts, list):
            return ""
        return "\n".join(part["text"] for part in parts if isinstance(part, dict)
                         and part.get("type") == "text" and isinstance(part.get("text"), str))

    if not text_at(0).strip():
        issue("errors", "missing_task", "Expected a nonempty task before the thumbnail.")
    header, *lines = text_at(1).split("\n")
    if header != PLAN_HEADER:
        issue("errors", "invalid_action_token", "Missing or malformed action plan heading.")
    for number, line in enumerate(lines, 1):
        match = PLAN_LINE.fullmatch(line)
        if not match:
            issue("errors", "invalid_action_token", "Malformed action at step " + str(number))
            continue
        ordinal, action = int(match[1]), match[2]
        name = match[7]
        expected = ("cyto_box_" if action == "peek" else "box_") + str(number) + ".jpeg"
        if ordinal != number or name != expected:
            issue("errors", "action_order_mismatch", "Planned action order or crop filename disagrees with exporter numbering.")
        report["regions"].append({"action": action, "crop_file": name,
                                   "thumbnail_box_xyxy": [int(match[k]) for k in range(3, 7)]})
    expected_refs = [(0, "thumbnail.jpeg")] + [(2 * i, r["crop_file"])
                                                for i, r in enumerate(report["regions"], 1)]
    if references != expected_refs:
        issue("errors", "image_plan_mismatch", "Transcript image turns do not match the planned crop sequence exactly.")
    roles = [t.get("role") if isinstance(t, dict) else None for t in turns]
    expected_roles = ["user", "assistant"] + ["user", "assistant"] * len(lines) + ["assistant"]
    if roles != expected_roles or not re.fullmatch(r"<conclusion>.*</conclusion>", text_at(len(turns) - 1), re.DOTALL):
        issue("errors", "turn_order_mismatch", "Turn order or final conclusion does not match PathologyCotExport.")
    if not lines and header == PLAN_HEADER:
        issue("warnings", "no_evidence_crops", "No exportable region crops were recorded.")

    image_names = {"thumbnail.jpeg"} | {name for _, name in references}
    image_names.update(r["crop_file"] for r in report["regions"])
    for name in sorted(image_names):
        read_file(name)
    for path in sorted(root.iterdir()):
        if CROP_NAME.fullmatch(path.name) and path.name not in image_names:
            issue("errors", "unreferenced_crop", "Unreferenced crop may be left from an older export: " + path.name)
            read_file(path.name)
    thumbnail = report["files"].get("thumbnail.jpeg", {}).get("jpeg_header_dimensions")
    if thumbnail:
        for region in report["regions"]:
            x0, y0, x1, y1 = region["thumbnail_box_xyxy"]
            if not (0 <= x0 <= x1 <= thumbnail["width"] and 0 <= y0 <= y1 <= thumbnail["height"]):
                issue("errors", "out_of_bounds_box", "Thumbnail box is invalid for " + region["crop_file"])
            elif x0 == x1 or y0 == y1:
                issue("warnings", "rounded_zero_area_box", "Thumbnail rounding produced a zero-area box for " + region["crop_file"])
    report["status"] = "incomplete" if report["errors"] else ("complete_with_warnings" if report["warnings"] else "complete")
    return report


def compare_baseline(report, baseline):
    """Compare observed bytes with an earlier complete report; never authenticate origin."""
    if (not isinstance(baseline, dict) or baseline.get("schema") != SCHEMA
            or baseline.get("status") not in ("complete", "complete_with_warnings")
            or baseline.get("errors") != [] or not isinstance(baseline.get("files"), dict)
            or not baseline["files"]):
        raise ValueError("baseline must be a complete report from this audit schema")
    old, new = baseline["files"], report["files"]
    for name, record in old.items():
        if (not isinstance(name, str) or name not in ("conversation.json", "provenance.json", "README.txt")
                and not IMAGE_NAME.fullmatch(name)):
            raise ValueError("invalid filename in baseline")
        if (not isinstance(record, dict) or not isinstance(record.get("sha256"), str)
                or not re.fullmatch(r"[0-9a-f]{64}", record["sha256"])
                or type(record.get("size_bytes")) is not int or record["size_bytes"] < 0):
            raise ValueError("invalid file fingerprint in baseline")
    comparison = {"added": sorted(new.keys() - old.keys()), "missing": sorted(old.keys() - new.keys()),
                  "changed": sorted(name for name in old.keys() & new.keys()
                                    if any(old[name][key] != new[name][key] for key in ("sha256", "size_bytes")))}
    report["baseline_comparison"] = comparison
    if any(comparison.values()):
        report["errors"].append({"code": "baseline_mismatch", "message": "Observed case files differ from the earlier audit."})
        report["status"] = "incomplete"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case_dir", help="existing Pathology-CoT case export directory")
    parser.add_argument("--out", type=Path, help="new JSON report (existing files are never overwritten); default: stdout")
    parser.add_argument("--baseline", type=Path, help="earlier complete audit report for byte comparison")
    args = parser.parse_args(argv)
    try:
        report = audit_case(args.case_dir)
        if args.baseline:
            compare_baseline(report, load_json(args.baseline.read_bytes()))
        output = json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
        if args.out:
            # Exclusive creation alone cannot protect missing exporter files.
            name = args.out.name.rstrip(" .").lower()
            if (args.out.parent.resolve() == Path(args.case_dir).resolve()
                    and (name in ("conversation.json", "provenance.json", "readme.txt")
                         or IMAGE_NAME.fullmatch(name))):
                raise ValueError("report output cannot use a reserved case filename")
            with args.out.open("x", encoding="utf-8", newline="\n") as stream:
                stream.write(output)
        else:
            sys.stdout.write(output)
        return 1 if report["errors"] else 0
    except (OSError, ValueError, UnicodeError) as error:
        print("Audit could not complete: " + str(error), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
