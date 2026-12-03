"""Pure decision logic: when a HACS install may skip a Home Assistant restart."""

from __future__ import annotations

from dataclasses import dataclass, field
import os
from typing import Any

from .const import HACS_DOMAIN, HACS_SELF_REPO, MARKETPLACE_DOMAIN
from .requirements import (
    RequirementDiff,
    diff_requirements,
    native_file_fingerprint,
    native_files_changed,
    read_manifest,
)


@dataclass
class InstallSnapshot:
    """State captured before HACS overwrites ``custom_components/<domain>``."""

    domain: str | None
    was_installed: bool
    local_path: str | None
    requirements: list[str] = field(default_factory=list)
    native_files: dict[str, tuple[int, int]] = field(default_factory=dict)
    repo_id: str | None = None
    ref: str | None = None
    full_name: str | None = None


@dataclass(frozen=True)
class ReloadDecision:
    """Whether a just-installed repository can be hot-reloaded."""

    can_hot_reload: bool
    reason: str
    domain: str | None
    is_update: bool
    requirement_diff: RequirementDiff | None = None


def repo_local_path(repository: Any) -> str | None:
    path = getattr(getattr(getattr(repository, "content", None), "path", None), "local", None)
    if path:
        return str(path)
    localpath = getattr(repository, "localpath", None)
    return str(localpath) if localpath else None


def repo_domain(repository: Any) -> str | None:
    data = getattr(repository, "data", None)
    domain = getattr(data, "domain", None) if data is not None else None
    if domain:
        return str(domain)
    manifest = getattr(repository, "integration_manifest", None) or {}
    if isinstance(manifest, dict) and manifest.get("domain"):
        return str(manifest["domain"])
    return None


def capture_snapshot(repository: Any) -> InstallSnapshot:
    """Read the currently installed integration before HACS replaces it."""
    domain = repo_domain(repository)
    data = getattr(repository, "data", None)
    was_installed = bool(getattr(data, "installed", False)) if data is not None else False
    local_path = repo_local_path(repository)
    manifest: dict[str, Any] = {}
    natives: dict[str, tuple[int, int]] = {}
    if local_path and os.path.isdir(local_path):
        was_installed = True
        manifest = read_manifest(os.path.join(local_path, "manifest.json"))
        natives = native_file_fingerprint(local_path)
        domain = domain or manifest.get("domain")
    requirements = list(manifest.get("requirements") or [])
    return InstallSnapshot(
        domain=str(domain) if domain else None,
        was_installed=was_installed,
        local_path=local_path,
        requirements=requirements,
        native_files=natives,
        repo_id=str(getattr(data, "id", "") or "") or None,
        ref=getattr(repository, "ref", None),
        full_name=getattr(data, "full_name", None) if data is not None else None,
    )


def decide_hot_reload(repository: Any, snapshot: InstallSnapshot | None) -> ReloadDecision:
    """Decide if this install can skip a Home Assistant restart."""
    data = getattr(repository, "data", None)
    full_name = getattr(data, "full_name", None) if data is not None else None
    domain = repo_domain(repository) or (snapshot.domain if snapshot else None)

    if full_name == HACS_SELF_REPO or domain in (HACS_DOMAIN, MARKETPLACE_DOMAIN):
        return ReloadDecision(
            False, "hacs_self_update", domain, bool(snapshot and snapshot.was_installed)
        )

    if not domain:
        return ReloadDecision(
            False, "missing_domain", None, bool(snapshot and snapshot.was_installed)
        )

    is_update = bool(snapshot and snapshot.was_installed)
    if not is_update:
        # Current HACS never sets data.first_install=True, so its own
        # post_installation always creates a Restart required issue for
        # brand-new downloads. Refreshing the loader cache is enough;
        # Home Assistant will pip-install requirements on first setup.
        return ReloadDecision(True, "first_install", domain, False)

    new_manifest = getattr(repository, "integration_manifest", None) or {}
    if not isinstance(new_manifest, dict):
        new_manifest = {}
    local_path = repo_local_path(repository)
    if not new_manifest.get("requirements") and local_path:
        disk = read_manifest(os.path.join(local_path, "manifest.json"))
        if disk:
            new_manifest = disk

    new_requirements = list(new_manifest.get("requirements") or [])
    req_diff = diff_requirements(snapshot.requirements if snapshot else [], new_requirements)
    if not req_diff.unchanged:
        return ReloadDecision(
            False,
            f"requirements_changed:{req_diff.summary}",
            domain,
            True,
            req_diff,
        )

    new_natives = native_file_fingerprint(local_path) if local_path else {}
    if native_files_changed(snapshot.native_files if snapshot else {}, new_natives):
        return ReloadDecision(False, "native_libraries_changed", domain, True, req_diff)

    return ReloadDecision(True, "requirements_unchanged", domain, True, req_diff)
