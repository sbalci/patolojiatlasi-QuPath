"""Synthetic cases matching PathologyCotExport's real turn/file contract."""

import base64
import contextlib
import copy
import importlib.util
import io
import json
from pathlib import Path
import tempfile
import unittest

TOOL = Path(__file__).resolve().parents[1] / "audit-cot-evidence.py"
SPEC = importlib.util.spec_from_file_location("audit_cot_evidence", TOOL)
audit = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(audit)

# An ordinary 8x6 single-colour JPEG, generated for this test, not a patient image.
# Embedding the bytes keeps the tests free of Pillow or downloaded fixtures.
JPEG = base64.b64decode(
    "/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAgGBgcGBQgHBwcJCQgKDBQNDAsLDBkSEw8UHRofHh0aHBwgJC4nICIsIxwcKDcpLDAxNDQ0Hyc5PTgyPC4zNDL/"
    "2wBDAQkJCQwLDBgNDRgyIRwhMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjL/"
    "wAARCAAGAAgDASIAAhEBAxEB/8QAHwAAAQUBAQEBAQEAAAAAAAAAAAECAwQFBgcICQoL/8QAtRAAAgEDAwIEAwUFBAQAAAF9AQIDAAQRBRIhMUEGE1FhByJxFDKB"
    "kaEII0KxwRVS0fAkM2JyggkKFhcYGRolJicoKSo0NTY3ODk6Q0RFRkdISUpTVFVWV1hZWmNkZWZnaGlqc3R1dnd4eXqDhIWGh4iJipKTlJWWl5iZmqKjpKWm"
    "p6ipqrKztLW2t7i5usLDxMXGx8jJytLT1NXW19jZ2uHi4+Tl5ufo6erx8vP09fb3+Pn6/8QAHwEAAwEBAQEBAQEBAQAAAAAAAAECAwQFBgcICQoL/8QAtREA"
    "AgECBAQDBAcFBAQAAQJ3AAECAxEEBSExBhJBUQdhcRMiMoEIFEKRobHBCSMzUvAVYnLRChYkNOEl8RcYGRomJygpKjU2Nzg5OkNERUZHSElKU1RVVldYWVpj"
    "ZGVmZ2hpanN0dXZ3eHl6goOEhYaHiImKkpOUlZaXmJmaoqOkpaanqKmqsrO0tba3uLm6wsPExcbHyMnK0tPU1dbX2Nna4uPk5ebn6Onq8vP09fb3+Pn6/9oA"
    "DAMBAAIRAxEAPwC7RRRWh7J//9k="
)


def text_part(text):
    return {"type": "text", "text": text}


def image_part(name):
    return {"type": "image", "image": name}


def turn(role, *content):
    return {"role": role, "content": list(content)}


class AuditCaseTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / "case"
        self.root.mkdir()
        self.turns = [
            turn("user", text_part("Görev: sentetik vaka; <inspect>/<peek> bölgelerini incele."), image_part("thumbnail.jpeg")),
            turn("assistant", text_part("Planlanan adımlar:\n1. <inspect>[0,0,4,3]</inspect> (box_1.jpeg)\n2. <peek>[4,3,8,6]</peek> (cyto_box_2.jpeg)")),
            turn("user", image_part("box_1.jpeg")),
            turn("assistant", text_part("Private narrative should not enter the audit.")),
            turn("user", image_part("cyto_box_2.jpeg")),
            turn("assistant", text_part("Sentetik eğitim örneği.")),
            turn("assistant", text_part("<conclusion>Sentetik sonuç</conclusion>")),
        ]
        self.provenance = {"schema": audit.PROVENANCE_SCHEMA,
                           "recordingOrigin": "authored_demonstration", "anonymized": False,
                           "cotProvenance": {"sourceSchema": "atlas-cot-authored/1",
                                             "recordingMode": "authored", "captureIntent": "demonstration",
                                             "recordingIndicatorVisible": True}}
        self.save_json("conversation.json", self.turns)
        self.save_json("provenance.json", self.provenance)
        (self.root / "README.txt").write_text("Consented, non-anonymized synthetic export.", encoding="utf-8")
        for name in ("thumbnail.jpeg", "box_1.jpeg", "cyto_box_2.jpeg"):
            (self.root / name).write_bytes(JPEG)

    def save_json(self, name, value):
        (self.root / name).write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")

    def codes(self, report, severity="errors"):
        return {item["code"] for item in report[severity]}

    def test_current_export_contract_deterministic_read_only(self):
        before = {p.name: p.read_bytes() for p in self.root.iterdir()}
        first = audit.audit_case(self.root)
        self.assertEqual(first["status"], "complete")
        self.assertEqual(first, audit.audit_case(self.root))
        self.assertEqual(first["recording_origin"], "authored_demonstration")
        self.assertEqual(first["files"]["thumbnail.jpeg"]["jpeg_header_dimensions"], {"width": 8, "height": 6})
        self.assertEqual(first["regions"][1]["thumbnail_box_xyxy"], [4, 3, 8, 6])
        self.assertFalse(first["source_slide_geometry_available"])
        self.assertFalse(first["pixel_decode_validated"])
        serialized = json.dumps(first)
        self.assertNotIn(str(self.root), serialized)
        self.assertNotIn("Private narrative", serialized)
        self.assertEqual(before, {p.name: p.read_bytes() for p in self.root.iterdir()})

    def test_blinded_origin_uses_recording_metadata(self):
        self.provenance.update(recordingOrigin="blinded_observation", cotProvenance={
            "sourceSchema": "atlas-focus-contribution/5", "recordingMode": "blinded",
            "captureIntent": "observation", "recordingIndicatorVisible": False})
        self.save_json("provenance.json", self.provenance)
        self.assertEqual(audit.audit_case(self.root)["recording_origin"], "blinded_observation")

    def test_legacy_without_provenance_stays_unknown(self):
        (self.root / "provenance.json").unlink()
        report = audit.audit_case(self.root)
        self.assertEqual(report["recording_origin"], "unknown")
        self.assertEqual(report["status"], "complete_with_warnings")

    def test_present_null_provenance_is_invalid(self):
        self.save_json("provenance.json", None)
        report = audit.audit_case(self.root)
        self.assertEqual(report["status"], "incomplete")
        self.assertIn("unsupported_provenance", self.codes(report))
        self.assertNotIn("unknown_origin", self.codes(report, "warnings"))

    def test_explicit_unknown_not_upgraded_by_transcript(self):
        self.provenance = {"schema": audit.PROVENANCE_SCHEMA, "recordingOrigin": "unknown", "anonymized": False}
        self.save_json("provenance.json", self.provenance)
        report = audit.audit_case(self.root)
        self.assertEqual(report["recording_origin"], "unknown")
        self.assertIn("unknown_origin", self.codes(report, "warnings"))

    def test_no_exportable_stops_match_real_exporter_shape(self):
        self.turns = [self.turns[0], turn("assistant", text_part("Planlanan adımlar:")), self.turns[-1]]
        self.save_json("conversation.json", self.turns)
        (self.root / "box_1.jpeg").unlink()
        (self.root / "cyto_box_2.jpeg").unlink()
        report = audit.audit_case(self.root)
        self.assertEqual(report["status"], "complete_with_warnings")
        self.assertIn("no_evidence_crops", self.codes(report, "warnings"))
        self.turns[1]["content"][0]["text"] = "unrecognized plan"
        self.save_json("conversation.json", self.turns)
        self.assertIn("invalid_action_token", self.codes(audit.audit_case(self.root)))

    def test_turns_require_the_exported_part_sequence(self):
        first = self.turns[0]["content"]
        for index, parts in ((0, first[1:]), (0, first[::-1]), (0, [text_part("  "), first[1]]),
                             (1, self.turns[1]["content"] + [text_part("")]),
                             (2, self.turns[2]["content"] + [text_part("extra")]),
                             (3, [text_part("one"), text_part("two")]),
                             (6, [text_part("<conclusion>"), text_part("</conclusion>")])):
            with self.subTest(index=index, parts=parts):
                turns = copy.deepcopy(self.turns)
                turns[index]["content"] = parts
                self.save_json("conversation.json", turns)
                self.assertEqual(audit.audit_case(self.root)["status"], "incomplete")

    def test_exporter_allows_empty_explanation_and_diagnosis(self):
        self.turns[3]["content"] = [text_part("")]
        self.turns[-1]["content"] = [text_part("<conclusion></conclusion>")]
        self.save_json("conversation.json", self.turns)
        self.assertEqual(audit.audit_case(self.root)["status"], "complete")

    def test_contradictory_provenance_rejected(self):
        self.provenance["cotProvenance"]["recordingMode"] = "blinded"
        self.save_json("provenance.json", self.provenance)
        report = audit.audit_case(self.root)
        self.assertIn("inconsistent_provenance", self.codes(report))
        self.assertEqual(report["recording_origin"], "unknown")

    def test_number_is_not_boolean_indicator(self):
        self.provenance["cotProvenance"]["recordingIndicatorVisible"] = 1
        self.save_json("provenance.json", self.provenance)
        self.assertIn("inconsistent_provenance", self.codes(audit.audit_case(self.root)))

    def test_missing_crop_detects_interrupted_export(self):
        (self.root / "cyto_box_2.jpeg").unlink()
        self.assertIn("missing_file", self.codes(audit.audit_case(self.root)))

    def test_unreferenced_crop_detects_stale_export(self):
        (self.root / "box_9.jpeg").write_bytes(JPEG)
        self.assertIn("unreferenced_crop", self.codes(audit.audit_case(self.root)))

    def test_changed_image_reference_cannot_pass(self):
        self.turns[4]["content"][0]["image"] = "box_1.jpeg"
        self.save_json("conversation.json", self.turns)
        self.assertIn("image_plan_mismatch", self.codes(audit.audit_case(self.root)))

    def test_path_traversal_reference_is_not_opened(self):
        self.turns[2]["content"][0]["image"] = "../outside.jpeg"
        self.save_json("conversation.json", self.turns)
        report = audit.audit_case(self.root)
        self.assertIn("unsafe_image_reference", self.codes(report))
        self.assertNotIn("../outside.jpeg", report["files"])

    def test_symlink_crop_rejected(self):
        target = self.root / "box_1.jpeg"
        target.unlink()
        try:
            target.symlink_to(self.root / "thumbnail.jpeg")
        except OSError:
            self.skipTest("symlink creation unavailable on this platform")
        self.assertIn("not_regular_file", self.codes(audit.audit_case(self.root)))

    def test_out_of_bounds_coordinates_rejected(self):
        self.turns[1]["content"][0]["text"] = self.turns[1]["content"][0]["text"].replace("[4,3,8,6]", "[4,3,9,6]")
        self.save_json("conversation.json", self.turns)
        self.assertIn("out_of_bounds_box", self.codes(audit.audit_case(self.root)))

    def test_thumbnail_rounding_degeneracy_is_a_warning(self):
        self.turns[1]["content"][0]["text"] = self.turns[1]["content"][0]["text"].replace("[0,0,4,3]", "[0,0,0,3]")
        self.save_json("conversation.json", self.turns)
        report = audit.audit_case(self.root)
        self.assertEqual(report["status"], "complete_with_warnings")
        self.assertIn("rounded_zero_area_box", self.codes(report, "warnings"))

    def test_malformed_plan_does_not_silently_drop_region(self):
        self.turns[1]["content"][0]["text"] = self.turns[1]["content"][0]["text"].replace("[4,3,8,6]", "[NaN,3,8,6]")
        self.save_json("conversation.json", self.turns)
        self.assertIn("invalid_action_token", self.codes(audit.audit_case(self.root)))

    def test_heading_and_every_action_line_are_checked(self):
        plan = self.turns[1]["content"][0]["text"]
        for invalid in (plan.partition("\n")[2], plan + "\nextra", plan + "\n3. <wrong>",
                        plan.replace("1. ", "1."), plan.replace("\n2.", "\n\n2.")):
            with self.subTest(plan=invalid):
                self.turns[1]["content"][0]["text"] = invalid
                self.save_json("conversation.json", self.turns)
                self.assertIn("invalid_action_token", self.codes(audit.audit_case(self.root)))

    def test_malformed_json_and_empty_turns_report_errors(self):
        for value in ([], None, {}, [None, None, None]):
            with self.subTest(value=value):
                self.save_json("conversation.json", value)
                self.assertEqual(audit.audit_case(self.root)["status"], "incomplete")
        (self.root / "conversation.json").write_text("{", encoding="utf-8")
        self.assertIn("unreadable_file", self.codes(audit.audit_case(self.root)))

    def test_duplicate_json_metadata_rejected(self):
        (self.root / "provenance.json").write_text('{"recordingOrigin":"unknown","recordingOrigin":"blinded_observation"}', encoding="utf-8")
        self.assertIn("unreadable_file", self.codes(audit.audit_case(self.root)))

    def test_corrupt_or_truncated_jpeg_header_rejected(self):
        for data in (b"not JPEG", JPEG[:-2], b"\xff\xd8\xff\xd9"):
            with self.subTest(data=data[:10]):
                (self.root / "box_1.jpeg").write_bytes(data)
                self.assertIn("invalid_jpeg_header", self.codes(audit.audit_case(self.root)))

    def test_baseline_detects_changed_image_bytes_with_same_dimensions(self):
        before = audit.audit_case(self.root)
        data = bytearray(JPEG)
        data[50] ^= 1  # quantization-table byte; dimensions and filename stay unchanged
        (self.root / "box_1.jpeg").write_bytes(data)
        after = audit.audit_case(self.root)
        self.assertEqual(after["status"], "complete")
        audit.compare_baseline(after, before)
        self.assertEqual(after["baseline_comparison"]["changed"], ["box_1.jpeg"])
        self.assertIn("baseline_mismatch", self.codes(after))

    def test_baseline_detects_added_and_missing_metadata(self):
        before = audit.audit_case(self.root)
        (self.root / "provenance.json").unlink()
        after = audit.audit_case(self.root)
        audit.compare_baseline(after, before)
        self.assertEqual(after["baseline_comparison"]["missing"], ["provenance.json"])
        restored = copy.deepcopy(before)
        legacy = copy.deepcopy(before)
        del legacy["files"]["provenance.json"]
        audit.compare_baseline(restored, legacy)
        self.assertEqual(restored["baseline_comparison"]["added"], ["provenance.json"])

    def test_baseline_requires_usable_fingerprints(self):
        good = audit.audit_case(self.root)
        for bad in ({}, {"schema": audit.SCHEMA, "status": "incomplete"},
                    dict(good, files={"conversation.json": {"sha256": "invalid", "size_bytes": 1}})):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                audit.compare_baseline(copy.deepcopy(good), bad)

    def test_cli_exit_codes_and_never_overwrites(self):
        output = Path(self.temp.name) / "audit.json"
        self.assertEqual(audit.main([str(self.root), "--out", str(output)]), 0)
        original = output.read_bytes()
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(audit.main([str(self.root), "--out", str(output)]), 2)
        self.assertEqual(original, output.read_bytes())
        (self.root / "box_1.jpeg").unlink()
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(audit.main([str(self.root)]), 1)

    def test_output_cannot_impersonate_missing_case_files(self):
        for name in ("provenance.json", "README.txt", "thumbnail.jpeg", "box_1.jpeg",
                     "cyto_box_2.jpeg", "conversation.json", "box_99.jpeg", "PROVENANCE.JSON"):
            with self.subTest(name=name):
                path = self.root / name
                path.unlink(missing_ok=True)
                with contextlib.redirect_stderr(io.StringIO()):
                    self.assertEqual(audit.main([str(self.root), "--out", str(path)]), 2)
                self.assertFalse(path.exists())


if __name__ == "__main__":
    unittest.main()
