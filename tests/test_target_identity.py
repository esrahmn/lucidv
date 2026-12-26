"""Unit tests for archive-aware target identity, src/ layout, and patch disambiguation."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "scripts"))

import lucidv_lib as lib


class TestTargetIdentity(unittest.TestCase):
    def test_archive_dir_keeps_short_root_names_and_isolates_dlc_archives(self) -> None:
        self.assertEqual(lib.archive_dir("update/update.rpf"), Path("update.rpf"))
        self.assertEqual(lib.archive_dir("common.rpf"), Path("common.rpf"))
        self.assertEqual(lib.archive_dir("x64a.rpf"), Path("x64a.rpf"))
        dlc_a = lib.archive_dir("update/x64/dlcpacks/mpA/dlc.rpf")
        dlc_b = lib.archive_dir("update/x64/dlcpacks/mpB/dlc.rpf")
        self.assertNotEqual(dlc_a, dlc_b)
        self.assertEqual(dlc_a, Path("update/x64/dlcpacks/mpA/dlc.rpf"))
        self.assertEqual(dlc_b, Path("update/x64/dlcpacks/mpB/dlc.rpf"))

    def test_same_internal_path_across_two_archives_allowed_and_isolated(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            manifest = {
                "targets": [
                    {
                        "path": "data/visualsettings.dat",
                        "archive": "update/update.rpf",
                        "kind": "visualsettings",
                    },
                    {
                        "path": "data/visualsettings.dat",
                        "archive": "common.rpf",
                        "kind": "visualsettings",
                    },
                ]
            }
            tfile = root / "targets.json"
            tfile.write_text(json.dumps(manifest), encoding="utf-8")

            with mock.patch.multiple(lib, TARGETS_FILE=tfile, SRC=root / "src"):
                targets = lib.load_targets()
                self.assertEqual(len(targets), 2)
                self.assertEqual(
                    lib.src_path(targets[0]),
                    root / "src/update.rpf/data/visualsettings.dat",
                )
                self.assertEqual(
                    lib.src_path(targets[1]),
                    root / "src/common.rpf/data/visualsettings.dat",
                )

                # Bare ambiguous path must fail fast
                with self.assertRaises(lib.LucidVError):
                    lib.select_targets(targets, ["data/visualsettings.dat"])

                # Archive-qualified selections succeed
                sel_vpath = lib.select_targets(
                    targets, ["update/update.rpf/data/visualsettings.dat"]
                )
                self.assertEqual(sel_vpath, [targets[0]])
                sel_srel = lib.select_targets(
                    targets, ["common.rpf/data/visualsettings.dat"]
                )
                self.assertEqual(sel_srel, [targets[1]])

    def test_exact_duplicate_archive_and_path_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tfile = Path(td) / "targets.json"
            manifest = {
                "targets": [
                    {"path": "data/a.dat", "archive": "common.rpf", "kind": "visualsettings"},
                    {"path": "data/a.dat", "archive": "common.rpf", "kind": "visualsettings"},
                ]
            }
            tfile.write_text(json.dumps(manifest), encoding="utf-8")
            with mock.patch.object(lib, "TARGETS_FILE", tfile):
                with self.assertRaises(lib.LucidVError):
                    lib.load_targets()

    def test_build_all_disambiguates_same_path_across_archives(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            vanilla = root / "vanilla"
            src = root / "src"
            patches = root / "patches"
            patches.mkdir()

            manifest = {
                "targets": [
                    {
                        "path": "data/visualsettings.dat",
                        "archive": "update/update.rpf",
                        "kind": "visualsettings",
                    },
                    {
                        "path": "data/visualsettings.dat",
                        "archive": "common.rpf",
                        "kind": "visualsettings",
                    },
                    {
                        "path": "common/data/unique.dat",
                        "archive": "update/update.rpf",
                        "kind": "visualsettings",
                    },
                ]
            }
            tfile = root / "targets.json"
            tfile.write_text(json.dumps(manifest), encoding="utf-8")

            for rel in (
                "update.rpf/data/visualsettings.dat",
                "common.rpf/data/visualsettings.dat",
                "update.rpf/common/data/unique.dat",
            ):
                p = vanilla / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text("k.one 1.0\n", encoding="utf-8")

            # Valid patch: uses 'archive' field, archive-prefixed 'file', and unique bare 'file'
            (patches / "iter-001.json").write_text(
                json.dumps(
                    {
                        "id": "iter-001",
                        "edits": [
                            {
                                "archive": "update/update.rpf",
                                "file": "data/visualsettings.dat",
                                "key": "k.one",
                                "value": "2.0",
                            },
                            {
                                "file": "common.rpf/data/visualsettings.dat",
                                "key": "k.one",
                                "value": "3.0",
                            },
                            {
                                "file": "common/data/unique.dat",
                                "key": "k.one",
                                "value": "4.0",
                            },
                        ],
                    }
                ),
                encoding="utf-8",
            )

            with mock.patch.multiple(
                lib,
                TARGETS_FILE=tfile,
                VANILLA=vanilla,
                BASELINE=root / "baseline",
                SRC=src,
                PATCH_DIR=patches,
            ):
                summary = lib.build_all(quiet=True)
                self.assertEqual(len(summary), 3)
                self.assertEqual(
                    (src / "update.rpf/data/visualsettings.dat").read_text(encoding="utf-8"),
                    "k.one 2.0\n",
                )
                self.assertEqual(
                    (src / "common.rpf/data/visualsettings.dat").read_text(encoding="utf-8"),
                    "k.one 3.0\n",
                )
                self.assertEqual(
                    (src / "update.rpf/common/data/unique.dat").read_text(encoding="utf-8"),
                    "k.one 4.0\n",
                )

                # Adding an unqualified edit for the duplicated internal path must fail fast
                (patches / "iter-002.json").write_text(
                    json.dumps(
                        {
                            "id": "iter-002",
                            "edits": [
                                {
                                    "file": "data/visualsettings.dat",
                                    "key": "k.one",
                                    "value": "9.0",
                                }
                            ],
                        }
                    ),
                    encoding="utf-8",
                )
                with self.assertRaises(lib.LucidVError):
                    lib.build_all(quiet=True)

                # Unqualified glob matching same path in multiple archives must also fail fast
                (patches / "iter-002.json").write_text(
                    json.dumps(
                        {
                            "id": "iter-002",
                            "edits": [
                                {
                                    "file": "data/*.dat",
                                    "key": "k.one",
                                    "value": "9.0",
                                }
                            ],
                        }
                    ),
                    encoding="utf-8",
                )
                with self.assertRaises(lib.LucidVError):
                    lib.build_all(quiet=True)


if __name__ == "__main__":
    unittest.main()
