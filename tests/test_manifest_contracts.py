"""Contract tests for scripts/targets.json domain metadata and scripts/compatibility.json."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "scripts"))

import lucidv_lib as lib


class TestManifestContracts(unittest.TestCase):
    def test_src_targets_are_not_gitignored(self) -> None:
        if not (REPO / ".git").exists():
            self.skipTest("Not a Git checkout")
        paths = [str(lib.src_path(t).relative_to(REPO)) for t in lib.load_targets()]
        proc = subprocess.run(
            ["git", "check-ignore", "--", *paths],
            cwd=REPO,
            capture_output=True,
            text=True,
        )
        self.assertEqual(
            proc.stdout.strip(),
            "",
            f"Generated src/ targets are unexpectedly gitignored:\n{proc.stdout}",
        )

    def test_all_targets_declare_valid_domains(self) -> None:
        targets = lib.load_targets()
        for target in targets:
            self.assertIn("domains", target, f"Target missing 'domains': {lib.target_id(target)}")
            self.assertTrue(target["domains"])
            for domain in target["domains"]:
                self.assertIn(domain, lib.VALID_DOMAINS)

    def test_load_targets_rejects_unknown_domain(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tfile = Path(td) / "targets.json"
            tfile.write_text(
                json.dumps(
                    {
                        "targets": [
                            {
                                "path": "common/data/visualsettings.dat",
                                "archive": "update/update.rpf",
                                "kind": "visualsettings",
                                "domains": ["nonexistent_domain"],
                            }
                        ]
                    }
                ),
                encoding="utf-8",
            )
            with mock.patch.object(lib, "TARGETS_FILE", tfile):
                with self.assertRaises(lib.LucidVError):
                    lib.load_targets()

    def test_compatibility_manifest_matches_overlay_targets_and_disjoint_from_unmanaged(self) -> None:
        targets = lib.load_targets()
        compat = json.loads(lib.COMPATIBILITY_FILE.read_text(encoding="utf-8"))

        manifest_overlay = {
            lib.target_id(t) for t in targets if t.get("base") == "overlay"
        }
        compat_overlay = {entry["target"] for entry in compat.get("overlay_targets", [])}
        self.assertEqual(manifest_overlay, compat_overlay)

        all_target_ids = {lib.target_id(t) for t in targets}
        unmanaged = set(compat.get("unmanaged_overlay_files", []))
        self.assertEqual(
            all_target_ids & unmanaged,
            set(),
            "Managed target must not also appear in unmanaged_overlay_files",
        )


if __name__ == "__main__":
    unittest.main()
