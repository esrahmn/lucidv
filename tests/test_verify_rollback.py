"""Unit and integration tests for verify.py, rollback.py, install.py, and build determinism."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "scripts"))

import install as install_mod
import lucidv_lib as lib
import rollback as rollback_mod
import verify as verify_mod


class _FakeEnv:
    """Isolated temporary workspace mimicking vanilla/, baseline/, src/, and targets.json."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.vanilla = root / "vanilla"
        self.baseline = root / "baseline"
        self.src = root / "src"
        self.targets_file = root / "targets.json"

        self.targets = [
            {
                "path": "common/data/visualsettings.dat",
                "archive": "update/update.rpf",
                "kind": "visualsettings",
            },
            {
                "path": "common/data/ai/combatbehaviour.meta",
                "archive": "update/update.rpf",
                "kind": "combatbehaviour_meta",
                "base": "overlay",
            },
        ]
        self.targets_file.write_text(json.dumps({"targets": self.targets}), encoding="utf-8")

        self.vanilla_vis = b"misc.BloomIntensityClamp.HD 10\n"
        self.src_vis = b"misc.BloomIntensityClamp.HD 8\n"

        self.vanilla_ai = b"<root>vanilla</root>\n"
        self.base_ai = b"<root>overlay</root>\n"
        self.src_ai = b"<root>lucidv</root>\n"

        self._write(self.vanilla / "update.rpf/common/data/visualsettings.dat", self.vanilla_vis)
        self._write(self.src / "update.rpf/common/data/visualsettings.dat", self.src_vis)

        self._write(self.vanilla / "update.rpf/common/data/ai/combatbehaviour.meta", self.vanilla_ai)
        self._write(self.baseline / "update.rpf/common/data/ai/combatbehaviour.meta", self.base_ai)
        self._write(self.src / "update.rpf/common/data/ai/combatbehaviour.meta", self.src_ai)

    @staticmethod
    def _write(path: Path, data: bytes) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    def patch_lib(self):
        return mock.patch.multiple(
            lib,
            VANILLA=self.vanilla,
            BASELINE=self.baseline,
            SRC=self.src,
            TARGETS_FILE=self.targets_file,
        )


class TestVerifyRollbackInstall(unittest.TestCase):
    def test_verify_fails_when_installed_is_vanilla_instead_of_src(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            env = _FakeEnv(Path(td))
            installed = {
                "common/data/visualsettings.dat": (env.vanilla_vis, "root (no overlay)", ""),
                "common/data/ai/combatbehaviour.meta": (env.src_ai, "mods overlay", ""),
            }
            with env.patch_lib(), mock.patch.object(
                lib, "extract_effective", side_effect=lambda t: installed[t["path"]]
            ):
                rc = verify_mod.main(["--skip-archive-verify", "--no-changes"])
            self.assertEqual(rc, 1)

    def test_verify_fails_when_overlay_target_is_still_baseline(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            env = _FakeEnv(Path(td))
            installed = {
                "common/data/visualsettings.dat": (env.src_vis, "mods overlay", ""),
                "common/data/ai/combatbehaviour.meta": (env.base_ai, "mods overlay", ""),
            }
            with env.patch_lib(), mock.patch.object(
                lib, "extract_effective", side_effect=lambda t: installed[t["path"]]
            ):
                rc = verify_mod.main(["--skip-archive-verify", "--no-changes"])
            self.assertEqual(rc, 1)

    def test_verify_expect_baseline_passes_after_rollback_and_fails_on_src(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            env = _FakeEnv(Path(td))
            rolled_back = {
                "common/data/visualsettings.dat": (env.vanilla_vis, "mods overlay", ""),
                "common/data/ai/combatbehaviour.meta": (env.base_ai, "mods overlay", ""),
            }
            still_src = {
                "common/data/visualsettings.dat": (env.src_vis, "mods overlay", ""),
                "common/data/ai/combatbehaviour.meta": (env.src_ai, "mods overlay", ""),
            }
            with env.patch_lib(), mock.patch.object(
                lib, "extract_effective", side_effect=lambda t: rolled_back[t["path"]]
            ):
                rc_ok = verify_mod.main(["--expect", "baseline", "--skip-archive-verify", "--no-changes"])
            self.assertEqual(rc_ok, 0)

            with env.patch_lib(), mock.patch.object(
                lib, "extract_effective", side_effect=lambda t: still_src[t["path"]]
            ):
                rc_fail = verify_mod.main(["--expect", "baseline", "--skip-archive-verify", "--no-changes"])
            self.assertEqual(rc_fail, 1)

    def test_verify_no_changes_flag_skips_list_deep_changes(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            env = _FakeEnv(Path(td))
            installed = {
                "common/data/visualsettings.dat": (env.src_vis, "mods overlay", ""),
                "common/data/ai/combatbehaviour.meta": (env.src_ai, "mods overlay", ""),
            }
            with env.patch_lib(), mock.patch.object(
                lib, "extract_effective", side_effect=lambda t: installed[t["path"]]
            ), mock.patch.object(lib, "list_deep_changes", return_value=[]) as mock_changes:
                rc = verify_mod.main(["--skip-archive-verify", "--no-changes"])
                self.assertEqual(rc, 0)
                mock_changes.assert_not_called()

                rc2 = verify_mod.main(["--skip-archive-verify", "--changes"])
                self.assertEqual(rc2, 0)
                mock_changes.assert_called_once()

    def test_list_deep_changes_includes_non_visual_targets(self) -> None:
        fake_stdout = "\n".join(
            [
                "[1/2] scanning...",
                "  added     80.4K  update/update.rpf/common/data/clouds.xml",
                "  modified  18.8K  update/update.rpf/common/data/ai/combatbehaviour.meta",
                "  modified   5.8K  update/update.rpf/common/data/relationships.dat",
                "  modified   1.0K  update/update.rpf/common/data/unrelated.meta",
            ]
        )
        fake_proc = mock.Mock(returncode=0, stdout=fake_stdout)
        targets = [
            {"path": "common/data/ai/combatbehaviour.meta", "archive": "update/update.rpf", "kind": "combatbehaviour_meta"},
            {"path": "common/data/relationships.dat", "archive": "update/update.rpf", "kind": "relationships"},
        ]
        with mock.patch.object(lib, "run", return_value=fake_proc):
            lines = lib.list_deep_changes(targets)
        self.assertEqual(len(lines), 3)
        self.assertTrue(any("clouds.xml" in ln for ln in lines))
        self.assertTrue(any("combatbehaviour.meta" in ln for ln in lines))
        self.assertTrue(any("relationships.dat" in ln for ln in lines))

    def test_rollback_restores_base_and_verifies_expect_baseline(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            env = _FakeEnv(Path(td))
            put_calls: list[tuple[Path, str]] = []
            with env.patch_lib(), mock.patch.object(
                lib, "put_file", side_effect=lambda src, t: (put_calls.append((src, t["path"])), "")[1]
            ), mock.patch.object(
                rollback_mod.subprocess, "run", return_value=mock.Mock(returncode=0)
            ) as mock_sub:
                rc = rollback_mod.main(["--no-checkpoint"])
            self.assertEqual(rc, 0)
            self.assertEqual(
                put_calls,
                [
                    (env.vanilla / "update.rpf/common/data/visualsettings.dat", "common/data/visualsettings.dat"),
                    (env.baseline / "update.rpf/common/data/ai/combatbehaviour.meta", "common/data/ai/combatbehaviour.meta"),
                ],
            )
            cmd = mock_sub.call_args[0][0]
            self.assertIn("--expect", cmd)
            self.assertIn("baseline", cmd)

    def test_install_skips_unchanged_targets_unless_forced(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            env = _FakeEnv(Path(td))
            installed = {
                "common/data/visualsettings.dat": (env.vanilla_vis, "root (no overlay)", ""),
                "common/data/ai/combatbehaviour.meta": (env.src_ai, "mods overlay", ""),
            }
            put_calls: list[str] = []
            with env.patch_lib(), mock.patch.object(
                lib, "extract_effective", side_effect=lambda t: installed[t["path"]]
            ), mock.patch.object(
                lib, "put_file", side_effect=lambda src, t: (put_calls.append(t["path"]), "")[1]
            ), mock.patch.object(
                install_mod.subprocess, "run", return_value=mock.Mock(returncode=0)
            ):
                rc = install_mod.main(["--skip-build", "--no-checkpoint"])
                self.assertEqual(rc, 0)
                self.assertEqual(put_calls, ["common/data/visualsettings.dat"])

                put_calls.clear()
                rc_force = install_mod.main(["--skip-build", "--no-checkpoint", "--force"])
                self.assertEqual(rc_force, 0)
                self.assertEqual(
                    put_calls,
                    ["common/data/visualsettings.dat", "common/data/ai/combatbehaviour.meta"],
                )


class TestDeterministicRepoBuild(unittest.TestCase):
    def test_full_build_matches_committed_src_byte_for_byte(self) -> None:
        targets = lib.load_targets()
        if not all(lib.vanilla_path(t).exists() and lib.base_path(t).exists() for t in targets):
            self.skipTest("Local vanilla/ or baseline/ snapshots not present")

        orig_src = lib.SRC
        with tempfile.TemporaryDirectory(prefix="lucidv-test-build-") as td:
            built_root = Path(td)
            try:
                lib.SRC = built_root
                lib.build_all(quiet=True)
            finally:
                lib.SRC = orig_src

            for target in targets:
                srel = lib.src_rel_path(target)
                built = built_root / srel
                committed = orig_src / srel
                self.assertTrue(committed.exists(), f"Missing committed src file: {srel}")
                self.assertEqual(
                    lib.sha256_file(built),
                    lib.sha256_file(committed),
                    f"Build drift detected for {srel}",
                )


if __name__ == "__main__":
    unittest.main()
