from __future__ import annotations

import os
import tempfile
import unittest

import bootstrap  # noqa: F401

from custom_components.hacs_hot_reload.requirements import (
    diff_requirements,
    native_file_fingerprint,
    native_files_changed,
    normalize_requirement,
    requirement_name,
    requirement_set,
)


class RequirementCompareTest(unittest.TestCase):
    def test_unchanged_same_specifiers(self) -> None:
        diff = diff_requirements(
            ["pymodbus>=3.6.0", "aiohttp"],
            ["aiohttp", "pymodbus>=3.6.0"],
        )
        self.assertTrue(diff.unchanged)
        self.assertEqual(diff.summary, "unchanged")

    def test_version_bump_is_change(self) -> None:
        diff = diff_requirements(["pymodbus>=3.6.0"], ["pymodbus>=3.10.0"])
        self.assertFalse(diff.unchanged)
        self.assertEqual(diff.changed, frozenset({"pymodbus"}))

    def test_added_and_removed(self) -> None:
        diff = diff_requirements(["aiohttp"], ["orjson"])
        self.assertFalse(diff.unchanged)
        self.assertEqual(diff.added, frozenset({"orjson"}))
        self.assertEqual(diff.removed, frozenset({"aiohttp"}))

    def test_empty_equals_empty(self) -> None:
        self.assertTrue(diff_requirements([], None).unchanged)

    def test_canonicalize_name(self) -> None:
        self.assertEqual(requirement_name("Py_Modbus>=1"), "py-modbus")
        self.assertEqual(normalize_requirement("  foo>=1  "), "foo>=1")
        self.assertEqual(requirement_set([" foo>=1 ", "foo>=1"]), frozenset({"foo>=1"}))


class NativeFingerprintTest(unittest.TestCase):
    def test_fingerprint_and_change(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            so_path = os.path.join(tmp, "ext.so")
            with open(so_path, "wb") as handle:
                handle.write(b"v1")
            first = native_file_fingerprint(tmp)
            self.assertIn("ext.so", first)
            with open(so_path, "wb") as handle:
                handle.write(b"v2-longer")
            second = native_file_fingerprint(tmp)
            self.assertTrue(native_files_changed(first, second))
            self.assertFalse(native_files_changed(first, first))


if __name__ == "__main__":
    unittest.main()
