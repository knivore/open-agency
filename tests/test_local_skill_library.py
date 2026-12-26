import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app.services.conversations.skill_discovery import SkillDiscovery
from app.tools import local_skill_library as library


class LocalSkillTests(unittest.IsolatedAsyncioTestCase):
    async def test_explicit_lookup_checks_grants_and_pinned_bytes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            folder = root / "example"
            folder.mkdir()
            page = folder / "SKILL.md"
            body = b"---\nname: example\n---\nAsk about constraints."
            page.write_bytes(body)
            entry = {"description": "Interview", "sha256": hashlib.sha256(body).hexdigest()}
            manifest = json.dumps({"skills": {"example": entry}}).encode()
            (root / "manifest.json").write_bytes(manifest)
            with patch.object(library, "_ROOT", root), patch.object(
                library, "_MANIFEST_SHA256", hashlib.sha256(manifest).hexdigest()
            ):
                library._catalog.cache_clear()
                self.addCleanup(library._catalog.cache_clear)
                request = "/skill example Plan a project"
                grants = {"agency.command.run": None}
                discovery = SkillDiscovery(None, None, None)
                self.assertFalse(discovery.invoked(request, []))
                self.assertIsNone(discovery.bundled_query("skill:example/../other", list(grants)))
                self.assertIn("Ask about constraints.", discovery.invoked(request, list(grants)))
                detail = await discovery.augment("skill:example/full", grants, {})
                self.assertIn("Ask about constraints.", detail["steps"])
                page.write_bytes(b"unregistered change")
                self.assertFalse(discovery.invoked(request, list(grants)))
                page.write_bytes(body)
                (root / "manifest.json").write_bytes(b"{}")
                library._catalog.cache_clear()
                self.assertFalse(discovery.invoked(request, list(grants)))

    def test_auto_selection_prefers_output_and_ignores_unrelated_or_quoted_content(self):
        names = ("xlsx", "docx", "pptx", "pdf", "impeccable", "ui-ux-pro-max", "graphify", "understand",
                 "grilling", "systematic-debugging", "python-testing", "planning-and-task-breakdown")
        catalog = {n: {"description": "pytest fixtures" if n == "python-testing" else ""} for n in names}
        examples = {
            "Build a monthly spreadsheet": "xlsx",
            "Convert this PDF to a Word document": "docx",
            "Make a PowerPoint deck from my Excel workbook": "pptx",
            "Design a dashboard": "ui-ux-pro-max",
            "Polish the dashboard": "impeccable",
            "Map dependencies in this repo": "graphify",
            "Create an interactive codebase map": "understand",
            "Interview me about my idea": "grilling",
            "Fix our flaky tests": "systematic-debugging",
            "Write Python tests with pytest fixtures": "python-testing",
            "Break this feature into small tasks": "planning-and-task-breakdown",
        }
        with patch.object(library, "_catalog", return_value=catalog), patch.object(
            library, "local_skill", side_effect=lambda name, _: name
        ):
            for question, expected in examples.items():
                with self.subTest(question=question):
                    self.assertEqual(library.automatic_skill(question, ["agency.command.run"]), expected)
                    self.assertIsNone(library.automatic_skill(question, []))
            for text in ("Hello", "Make coffee", "Create a PDF and a spreadsheet", "/skill other fix a bug",
                         'Translate "Build a spreadsheet"', "Don't use skills. Build a spreadsheet",
                         "Read skill:xlsx", "https://example.com/report.pdf", "Explain this\n> Build a dashboard"):
                self.assertIsNone(library.automatic_skill(text, ["agency.command.run"]), text)

    def test_auto_selection_limits_context_and_respects_existing_guidance(self):
        from app.tools.capability_guidance import BundledSkill

        example = BundledSkill("xlsx", "Spreadsheets", "Check formulas.\n\n" + "More guidance. " * 500, ())
        discovery = SkillDiscovery(None, None, None)
        discovery.loaded["skill:local-coding-workflow"] = {}
        with patch("app.services.conversations.skill_discovery.automatic_skill", return_value=example):
            prompt = discovery.automatic("Make a spreadsheet", ["agency.command.run"])
            self.assertLess(len(prompt), 5100)
            self.assertIn("Check formulas.", prompt)
            self.assertIn("skill:xlsx/full", prompt)
            self.assertTrue(discovery.loaded["skill:xlsx"]["automatic"])
            self.assertIn("skill:local-coding-workflow", discovery.loaded)
            self.assertFalse(discovery.automatic("Another request", ["agency.command.run"]))
