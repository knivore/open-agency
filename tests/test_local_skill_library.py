import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app.services.conversations.skill_discovery import SkillDiscovery
from app.tools.capability_guidance import BundledSkill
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
            "According to the PowerPoint guide, what are the export options?": "pptx",
            "In the PDF guide, what is the page range syntax?": "pdf",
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
                         "What is a spreadsheet?", "Please define PDF", "What are PowerPoint slides?",
                         'Translate "Build a spreadsheet"', "Don't use skills. Build a spreadsheet",
                         "Read skill:xlsx", "https://example.com/report.pdf", "Explain this\n> Build a dashboard"):
                self.assertIsNone(library.automatic_skill(text, ["agency.command.run"]), text)

    def test_short_connecting_words_cannot_nominate_a_guide(self):
        catalog = {"notes-to-tasks": {"description": "Capture a correction then give the final report."}}
        self.assertIsNone(library._match_name("Then give the final score corrected to forty", catalog))
        self.assertEqual(library._match_name("Turn my notes into tasks", catalog), "notes-to-tasks")

    def test_named_bundled_guide_prevents_unrelated_local_instructions(self):
        other = {"terminal-opener": {"description": "Launch a command to verify the artifact."}}
        with patch.object(library, "_catalog", return_value=other), patch.object(
            library, "local_skill", side_effect=lambda name, _: name
        ):
            grants = ["agency.command.run"]
            task = "What should I verify at a terminal after a command produces an artifact?"
            self.assertEqual(library.automatic_skill(task, grants), "terminal-opener")
            for named in ("local-terminal-work", "Desktop-Apps"):
                self.assertIsNone(library.automatic_skill(f"Look up the {named} skill. {task}", grants))

    def test_named_section_beats_repeated_cross_references_under_budget(self):
        title = "Cold storage"
        intro = "Check permissions first.\n\n"
        body = intro + "".join(f"## Chapter {i}\nSee Cold storage.\n" + "Notes. " * 180 + "\n\n"
                               for i in range(6))
        answer = "## Cold storage\nKeep the lid closed."
        guide = BundledSkill("packing", "Packing guide", body + answer, ())
        with patch("app.services.conversations.skill_discovery.automatic_skill", return_value=guide):
            for question in (title, "How does cold produce storage work?"):
                with self.subTest(question=question):
                    discovery = SkillDiscovery(None, None, None)
                    discovery.automatic(question, ["agency.command.run"])
                    self.assertTrue(discovery.supplied[1].endswith(answer))
                    self.assertEqual(discovery.loaded["skill:packing"]["sections"], [title])

    def test_long_automatic_guide_prioritizes_named_sections_over_body_only_hits(self):
        guide = BundledSkill("packing", "Packing guide", (
            "Check permission.\n\n## Background\n" + "History. " * 600 +
            "\n\n## Returns\nInspect damaged boxes before shipping.\n\n## Repairs\nInspect damaged boxes before shipping. Replace broken lids."
        ), ())
        request = "For repairs, how do I inspect damaged boxes before shipping?"
        discovery = SkillDiscovery(None, None, None)
        with patch("app.services.conversations.skill_discovery.automatic_skill", return_value=guide):
            prompt = discovery.automatic(request, ["agency.command.run"])
        self.assertNotIn("## Returns", prompt)
        self.assertEqual(discovery.loaded["skill:packing"]["sections"], ["Repairs"])

    async def test_late_sections_use_real_headings_and_match_their_receipt(self):
        request = "What does the guide say about cold storage?"
        for fence in ("```", "~~~~"):
            with self.subTest(fence=fence):
                intro = "Check with the owner first."
                example = f"{fence}md\n## Cold storage\nIncorrect example\n{fence}"
                selected = f"## Cold storage\nUse a sealed box.\n\n{fence}text\n## Example heading\n{fence}"
                body = f"{intro}\n\n## Setup\n{example}\n\n" + "Setup details. " * 400 + "\n\n" + selected
                guide = BundledSkill("packing", "Packing guide", body, ())
                discovery = SkillDiscovery(None, None, None, request=request)
                with patch("app.services.conversations.skill_discovery.automatic_skill", return_value=guide):
                    prompt = discovery.automatic(request, ["agency.command.run"])
                expected = intro + "\n\n" + selected
                self.assertTrue(prompt.endswith(expected))
                self.assertIn("skill:packing/full", prompt)
                receipt = discovery.loaded["skill:packing"]
                self.assertEqual(receipt["sections"], ["Cold storage"])
                self.assertEqual(receipt["excerpt_sha256"], hashlib.sha256(expected.encode()).hexdigest())
                self.assertEqual(receipt["sha256"], hashlib.sha256(body.encode()).hexdigest())
                with patch("app.services.conversations.skill_discovery.local_skill", return_value=guide):
                    detail = await discovery.augment("skill:packing", {"agency.command.run": None}, {})
                    self.assertEqual(detail["steps"], expected)
                    full = await discovery.augment(detail["full_query"], {"agency.command.run": None}, {})
                    self.assertEqual(full["steps"], body)

    def test_automatic_excerpt_never_cuts_through_a_code_example(self):
        body = "Verify the input.\n\n```text\n" + "sample\n\n" * 800 + "```"
        guide = BundledSkill("packing", "Packing guide", body, ())
        discovery = SkillDiscovery(None, None, None)
        with patch("app.services.conversations.skill_discovery.automatic_skill", return_value=guide):
            prompt = discovery.automatic("Pack this box", ["agency.command.run"])
        self.assertEqual(discovery.supplied, ("skill:packing", "Verify the input."))
        self.assertIn("skill:packing/full", prompt)
        self.assertNotIn("sections", discovery.loaded["skill:packing"])

    def test_automatic_reference_preview_keeps_whole_matching_entries_and_full_lookup(self):
        request = "What does the delivery guide say about lockers and signatures?"
        intro = "Check the destination first.\n\n"
        entries = ("- **Lockers.** Use compartment `C-003`.\n"
                   "- **Returns.** Keep the blue slip.\n"
                   "- **Signatures.** Get the recipient's initials.")
        body = intro + "## Delivery\n\n" + entries + "\n\n## History\n" + "Archive. " * 600
        guide = BundledSkill("dispatch", "Delivery guide", body, ())
        discovery = SkillDiscovery(None, None, None, request=request)
        with patch("app.services.conversations.skill_discovery.automatic_skill", return_value=guide):
            prompt = discovery.automatic(request, ["agency.command.run"])
        self.assertIn(intro, prompt)
        self.assertIn("Use compartment `C-003`.", prompt)
        self.assertIn("Get the recipient's initials.", prompt)
        self.assertNotIn("blue slip", prompt)
        self.assertIn("skill:dispatch/full", prompt)
        self.assertIn(entries, discovery._read(guide, request)[0])

    def test_automatic_preview_preserves_procedures_with_order_or_surrounding_context(self):
        for block in ("1. **Packing**\n2. **Review**", "- **Packing**\n  - Review the label.",
                      "Required steps\n- **Packing**\n- **Review**", "- **Packing**\n- Get a review."):
            with self.subTest(block=block):
                guide = BundledSkill("cart", "Cart guide",
                                     "## Local delivery\n" + block + "\n\n## History\n" + "Archive. " * 600, ())
                discovery = SkillDiscovery(None, None, None)
                with patch("app.services.conversations.skill_discovery.automatic_skill", return_value=guide):
                    prompt = discovery.automatic("Local delivery and packing", ["agency.command.run"])
                self.assertIn(block, prompt)

    def test_auto_selection_limits_context_and_respects_existing_guidance(self):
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
