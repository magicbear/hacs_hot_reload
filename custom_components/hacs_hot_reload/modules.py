"""importlib helpers for reloading a custom integration's own Python modules."""

from __future__ import annotations

import importlib
import logging
import sys
from types import ModuleType

_LOGGER = logging.getLogger(__name__)


def integration_module_names(domain: str) -> list[str]:
    """sys.modules keys that belong to ``custom_components.<domain>``."""
    root = f"custom_components.{domain}"
    prefix = f"{root}."
    names = [name for name in sys.modules if name == root or name.startswith(prefix)]
    names.sort(key=len, reverse=True)
    return names


def purge_integration_modules(domain: str) -> list[str]:
    """Drop the integration's modules from ``sys.modules``.

    Third-party / base-library modules are intentionally left alone. If those
    changed, the caller must refuse the hot reload and ask for a full restart.
    """
    removed = integration_module_names(domain)
    for name in removed:
        sys.modules.pop(name, None)
    importlib.invalidate_caches()
    if removed:
        _LOGGER.debug("Purged %s module(s) for custom_components.%s", len(removed), domain)
    return removed


def reload_integration_package(domain: str) -> ModuleType | None:
    """Re-import ``custom_components.<domain>`` after a purge.

    Uses ``importlib.import_module`` (not ``reload``) because the modules were
    removed from ``sys.modules``. ``reload`` only works on still-loaded modules
    and does not recursively refresh submodules.
    """
    importlib.invalidate_caches()
    name = f"custom_components.{domain}"
    try:
        module = importlib.import_module(name)
    except Exception:  # noqa: BLE001 - caller decides whether to restart
        _LOGGER.exception("Failed to import %s after purge", name)
        return None
    return module
