from __future__ import annotations

import unittest

from generated_tools.note_evidence_check.tools import check_note_evidence


class CheckNoteEvidenceTests(unittest.TestCase):
    def test_valid_strings_are_ready_for_review(self):
        self.assertEqual(
            check_note_evidence("Demo note", "[N1]"),
            {
                "has_note": True,
                "has_source_reference": True,
                "ready_for_review": True,
            },
        )

    def test_blank_or_whitespace_values_are_not_ready(self):
        whitespace = chr(9) + " " + chr(10)
        self.assertEqual(
            check_note_evidence("   ", "[N1]"),
            {
                "has_note": False,
                "has_source_reference": True,
                "ready_for_review": False,
            },
        )
        self.assertEqual(
            check_note_evidence("Demo note", whitespace),
            {
                "has_note": True,
                "has_source_reference": False,
                "ready_for_review": False,
            },
        )
        self.assertEqual(
            check_note_evidence("", ""),
            {
                "has_note": False,
                "has_source_reference": False,
                "ready_for_review": False,
            },
        )

    def test_wrong_note_type_raises_clear_error(self):
        with self.assertRaisesRegex(TypeError, "note must be a string"):
            check_note_evidence(None, "[N1]")

    def test_wrong_source_reference_type_raises_clear_error(self):
        with self.assertRaisesRegex(TypeError, "source_reference must be a string"):
            check_note_evidence("Demo note", None)


if __name__ == "__main__":
    unittest.main()
