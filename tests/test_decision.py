from __future__ import annotations

import json
import os
import tempfile
import types
import unittest

import bootstrap  # noqa: F401

from custom_components.hacs_hot_reload.decision import (
    InstallSnapshot,
    capture_snapshot,
    decide_hot_reload,
)


def _repo(**kwargs):
    data = types.SimpleNamespace(
        domain=kwargs.get("domain", "demo"),
        installed=kwargs.get("installed", False),
        full_name=kwargs.get("full_name", "someone/demo"),
        id=kwargs.get("id", "1"),
    )
    content = types.SimpleNamespace(
        path=types.SimpleNamespace(local=kwargs.get("local_path")),
    )
    return types.SimpleNamespace(
        data=data,
        content=content,
        ref=kwargs.get("ref", "v2"),
        integration_manifest=kwargs.get("manifest", {"domain": "demo", "requirements": []}),
        localpath=kwargs.get("local_path"),
    )


class DecisionTest(unittest.TestCase):
    def test_marketplace_is_never_hot_reloaded(self) -> None:
        decision = decide_hot_reload(_repo(domain="marketplace"), None)
        self.assertFalse(decision.can_hot_reload)

    def test_first_install_is_discovered_without_restart(self) -> None:
        snap = InstallSnapshot(domain="demo", was_installed=False, local_path=None)
        decision = decide_hot_reload(_repo(installed=False), snap)
        self.assertTrue(decision.can_hot_reload)
        self.assertFalse(decision.is_update)
        self.assertEqual(decision.reason, "first_install")

    def test_update_same_requirements_hot_reloads(self) -> None:
        snap = InstallSnapshot(
            domain="demo",
            was_installed=True,
            local_path=None,
            requirements=["pymodbus>=3.6.0"],
        )
        repo = _repo(
            installed=True,
            manifest={"domain": "demo", "requirements": ["pymodbus>=3.6.0"]},
        )
        decision = decide_hot_reload(repo, snap)
        self.assertTrue(decision.can_hot_reload)
        self.assertEqual(decision.reason, "requirements_unchanged")

    def test_requirement_bump_blocks_hot_reload(self) -> None:
        snap = InstallSnapshot(
            domain="demo",
            was_installed=True,
            local_path=None,
            requirements=["pymodbus>=3.6.0"],
        )
        repo = _repo(
            installed=True,
            manifest={"domain": "demo", "requirements": ["pymodbus>=3.10.0"]},
        )
        decision = decide_hot_reload(repo, snap)
        self.assertFalse(decision.can_hot_reload)
        self.assertTrue(decision.reason.startswith("requirements_changed"))

    def test_hacs_self_update_always_restarts(self) -> None:
        snap = InstallSnapshot(domain="hacs", was_installed=True, local_path=None)
        repo = _repo(domain="hacs", full_name="hacs/integration", installed=True)
        decision = decide_hot_reload(repo, snap)
        self.assertFalse(decision.can_hot_reload)
        self.assertEqual(decision.reason, "hacs_self_update")

    def test_snapshot_reads_existing_manifest(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(tmp, "manifest.json"), "w", encoding="utf-8") as handle:
                json.dump({"domain": "demo", "requirements": ["aiohttp"]}, handle)
            repo = _repo(installed=True, local_path=tmp, domain="demo")
            snap = capture_snapshot(repo)
            self.assertTrue(snap.was_installed)
            self.assertEqual(snap.requirements, ["aiohttp"])
            self.assertEqual(snap.domain, "demo")


if __name__ == "__main__":
    unittest.main()
