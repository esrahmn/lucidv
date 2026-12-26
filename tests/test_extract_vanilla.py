"""Unit tests for manifest-driven extract_vanilla.py and patcher module exports."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "scripts"))

import extract_vanilla
import lucidv_lib as lib
import patchers


class TestExtractVanilla(unittest.TestCase):
    def test_parse_vanilla_source_handles_default_and_vanilla_from(self) -> None:
        self.assertEqual(
            extract_vanilla.parse_vanilla_source(
                {"archive": "update/update.rpf", "path": "common/data/visualsettings.dat"}
            ),
            ("update/update.rpf", "common/data/visualsettings.dat"),
        )
        self.assertEqual(
            extract_vanilla.parse_vanilla_source(
                {
                    "archive": "update/update.rpf",
                    "path": "common/data/pedperception.meta",
                    "vanilla_from": "common.rpf/data/pedperception.meta",
                }
            ),
            ("common.rpf", "data/pedperception.meta"),
        )
        self.assertEqual(
            extract_vanilla.parse_vanilla_source(
                {
                    "archive": "update/update.rpf",
                    "path": "common/data/foo.xml",
                    "vanilla_from": "update.rpf/common/data/foo.xml",
                }
            ),
            ("update/update.rpf", "common/data/foo.xml"),
        )
        self.assertEqual(
            extract_vanilla.parse_vanilla_source(
                {
                    "archive": "update/x64/dlcpacks/mpA/dlc.rpf",
                    "path": "common/data/foo.xml",
                }
            ),
            ("update/x64/dlcpacks/mpA/dlc.rpf", "common/data/foo.xml"),
        )
        with self.assertRaises(lib.LucidVError):
            extract_vanilla.parse_vanilla_source(
                {"archive": "common.rpf", "path": "a", "vanilla_from": "not_an_archive/a"}
            )

    def test_manifest_plan_covers_every_target_vanilla_path(self) -> None:
        targets = lib.load_targets()
        plan_targets_only = extract_vanilla.vanilla_extraction_plan(targets, include_research=False)
        produced: set[Path] = set()
        for archive_rel, internals in plan_targets_only.items():
            for internal in internals:
                produced.add(lib.VANILLA / lib.archive_dir(archive_rel) / internal)

        for target in targets:
            expected = lib.vanilla_path(target)
            self.assertIn(expected, produced, f"Extraction plan missing vanilla file: {expected}")

        self.assertNotIn("data/levels/gta5/time.xml", plan_targets_only.get("common.rpf", []))

        plan_with_research = extract_vanilla.vanilla_extraction_plan(targets, include_research=True)
        self.assertIn("data/levels/gta5/time.xml", plan_with_research["common.rpf"])

    def test_dry_run_does_not_invoke_rage(self) -> None:
        with mock.patch.object(extract_vanilla, "extract") as mock_extract:
            rc = extract_vanilla.main(["--dry-run"])
        self.assertEqual(rc, 0)
        mock_extract.assert_not_called()

    def test_lucidv_lib_reexports_patcher_functions(self) -> None:
        for name in (
            "LucidVError",
            "apply_timecycle_edit",
            "apply_tcmods_edit",
            "apply_visualsettings_edit",
            "apply_combatbehaviour_edit",
            "apply_pedperception_edit",
            "apply_loadouts_edit",
            "apply_agitated_responses_edit",
            "apply_popcycle_edit",
            "apply_relationships_edit",
        ):
            self.assertIs(getattr(lib, name), getattr(patchers, name))


if __name__ == "__main__":
    unittest.main()
