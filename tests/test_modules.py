from __future__ import annotations

import sys
import types
import unittest

import bootstrap  # noqa: F401

from custom_components.hacs_hot_reload.modules import (
    integration_module_names,
    purge_integration_modules,
)


class ModulePurgeTest(unittest.TestCase):
    def setUp(self) -> None:
        self.added: list[str] = []

    def tearDown(self) -> None:
        for name in self.added:
            sys.modules.pop(name, None)

    def _plant(self, name: str) -> None:
        sys.modules[name] = types.ModuleType(name)
        self.added.append(name)

    def test_only_integration_modules_are_removed(self) -> None:
        self._plant("custom_components.demo")
        self._plant("custom_components.demo.sensor")
        self._plant("custom_components.other")
        self._plant("pymodbus")

        names = integration_module_names("demo")
        self.assertEqual(
            set(names),
            {"custom_components.demo", "custom_components.demo.sensor"},
        )

        removed = purge_integration_modules("demo")
        self.assertEqual(set(removed), set(names))
        self.assertNotIn("custom_components.demo", sys.modules)
        self.assertNotIn("custom_components.demo.sensor", sys.modules)
        self.assertIn("custom_components.other", sys.modules)
        self.assertIn("pymodbus", sys.modules)


if __name__ == "__main__":
    unittest.main()
