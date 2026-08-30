"""Compare integration pip requirements to decide if a hot reload is safe."""

from __future__ import annotations

from dataclasses import dataclass
import json
import os
import re
from typing import Any

from .const import NATIVE_SUFFIXES

# PEP 508 name up to extras/version/markers.
_REQ_NAME = re.compile(r"^\s*([A-Za-z0-9][A-Za-z0-9._-]*)")


def canonicalize_name(name: str) -> str:
    """PEP 503 package name canonicalization."""
    return re.sub(r"[-_.]+", "-", name).strip().lower()


def normalize_requirement(req: str) -> str:
    """Collapse whitespace so equivalent specifiers compare equal."""
    return " ".join(str(req).split())


def requirement_name(req: str) -> str | None:
    """Return the canonical distribution name from a requirement string."""
    match = _REQ_NAME.match(str(req).strip())
    if not match:
        return None
    return canonicalize_name(match.group(1))


def requirement_set(requirements: list[str] | tuple[str, ...] | None) -> frozenset[str]:
    """Normalized set of requirement specifiers."""
    if not requirements:
        return frozenset()
    return frozenset(normalize_requirement(item) for item in requirements if str(item).strip())


def requirement_names(requirements: list[str] | tuple[str, ...] | None) -> frozenset[str]:
    """Canonical names referenced by a requirements list."""
    names: set[str] = set()
    for item in requirements or []:
        name = requirement_name(item)
        if name:
            names.add(name)
    return frozenset(names)


@dataclass(frozen=True)
class RequirementDiff:
    """Difference between two requirement lists."""

    unchanged: bool
    added: frozenset[str]
    removed: frozenset[str]
    changed: frozenset[str]

    @property
    def summary(self) -> str:
        parts: list[str] = []
        if self.added:
            parts.append("added " + ", ".join(sorted(self.added)))
        if self.removed:
            parts.append("removed " + ", ".join(sorted(self.removed)))
        if self.changed:
            parts.append("changed " + ", ".join(sorted(self.changed)))
        return "; ".join(parts) if parts else "unchanged"


def diff_requirements(
    old: list[str] | tuple[str, ...] | None,
    new: list[str] | tuple[str, ...] | None,
) -> RequirementDiff:
    """Compare old vs new pip requirements.

    Any specifier change (including version bumps like ``foo>=1`` → ``foo>=2``)
    is treated as a dependency update. Already-imported third-party modules and
    C extensions cannot be swapped in-process, so a full Home Assistant restart
    is required in that case.
    """
    old_set = requirement_set(old)
    new_set = requirement_set(new)
    if old_set == new_set:
        return RequirementDiff(True, frozenset(), frozenset(), frozenset())

    old_by_name: dict[str, str] = {}
    new_by_name: dict[str, str] = {}
    for item in old_set:
        name = requirement_name(item)
        if name:
            old_by_name[name] = item
    for item in new_set:
        name = requirement_name(item)
        if name:
            new_by_name[name] = item

    added = frozenset(new_by_name) - frozenset(old_by_name)
    removed = frozenset(old_by_name) - frozenset(new_by_name)
    changed = frozenset(
        name
        for name in (frozenset(old_by_name) & frozenset(new_by_name))
        if old_by_name[name] != new_by_name[name]
    )
    return RequirementDiff(False, added, removed, changed)


def read_manifest(path: str) -> dict[str, Any]:
    """Load a manifest.json from disk. Returns {} if missing or invalid."""
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, json.JSONDecodeError, TypeError):
        return {}
    return data if isinstance(data, dict) else {}


def native_file_fingerprint(root: str) -> dict[str, tuple[int, int]]:
    """Map relative native-extension paths to (size, mtime_ns)."""
    fingerprints: dict[str, tuple[int, int]] = {}
    if not root or not os.path.isdir(root):
        return fingerprints
    for dirpath, _dirnames, filenames in os.walk(root):
        for filename in filenames:
            if not filename.endswith(NATIVE_SUFFIXES):
                continue
            full = os.path.join(dirpath, filename)
            try:
                stat = os.stat(full)
            except OSError:
                continue
            rel = os.path.relpath(full, root)
            fingerprints[rel] = (stat.st_size, getattr(stat, "st_mtime_ns", int(stat.st_mtime)))
    return fingerprints


def native_files_changed(
    old: dict[str, tuple[int, int]] | None,
    new: dict[str, tuple[int, int]] | None,
) -> bool:
    """True when bundled compiled libraries were added, removed, or replaced."""
    return dict(old or {}) != dict(new or {})
