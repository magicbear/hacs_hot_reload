"""Clear Home Assistant loader caches and reload a custom integration."""

from __future__ import annotations

from collections.abc import Iterable
import importlib
import logging
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.loader import async_get_custom_components
from homeassistant.setup import async_setup_component

from .modules import purge_integration_modules, reload_integration_package

_LOGGER = logging.getLogger(__name__)

# hass.data keys used by homeassistant.loader (HassKey string values).
_DATA_CUSTOM_COMPONENTS = "custom_components"
_DATA_INTEGRATIONS = "integrations"
_DATA_COMPONENTS = "components"
_DATA_MISSING_PLATFORMS = "missing_platforms"


def _pop_domain_cache(store: Any, domain: str) -> None:
    if not isinstance(store, dict):
        return
    store.pop(domain, None)
    prefix = f"{domain}."
    for key in [item for item in store if isinstance(item, str) and item.startswith(prefix)]:
        store.pop(key, None)


def _clear_loader_caches(hass: HomeAssistant, domain: str) -> None:
    """Forget cached Integration / component objects for ``domain``."""
    hass.data.pop(_DATA_CUSTOM_COMPONENTS, None)
    _pop_domain_cache(hass.data.get(_DATA_INTEGRATIONS), domain)
    _pop_domain_cache(hass.data.get(_DATA_COMPONENTS), domain)
    _pop_domain_cache(hass.data.get(_DATA_MISSING_PLATFORMS), domain)


async def _unload_entries(hass: HomeAssistant, domain: str) -> list[Any]:
    """Unload running config entries so old ``async_unload_entry`` still sees old modules."""
    entries = list(hass.config_entries.async_entries(domain))
    unloaded: list[Any] = []
    for entry in entries:
        state = getattr(entry, "state", None)
        state_name = getattr(state, "name", str(state) if state is not None else "")
        if state_name in ("not_loaded", "NOT_LOADED"):
            unloaded.append(entry)
            continue
        try:
            ok = await hass.config_entries.async_unload(entry.entry_id)
        except Exception:  # noqa: BLE001
            _LOGGER.exception("Failed to unload config entry %s for %s", entry.entry_id, domain)
            continue
        if ok:
            unloaded.append(entry)
        else:
            _LOGGER.warning("Config entry %s for %s did not unload cleanly", entry.entry_id, domain)
    return unloaded


async def _setup_entries(hass: HomeAssistant, entries: Iterable[Any]) -> None:
    for entry in entries:
        try:
            await hass.config_entries.async_setup(entry.entry_id)
        except Exception:  # noqa: BLE001
            _LOGGER.exception(
                "Failed to set up config entry %s after hot reload",
                getattr(entry, "entry_id", entry),
            )


async def async_discover_new_domain(hass: HomeAssistant, domain: str) -> bool:
    """Make a newly downloaded custom integration visible without a restart.

    First install has no running config entries. Do not import or set the
    integration up here — that would load it before the user adds it (and
    before HA installs its pip requirements). Only drop loader caches so
    Settings → Devices & services → Add integration can find it.
    """
    if not domain:
        return False
    _LOGGER.info("Registering newly installed custom integration '%s' without restart", domain)
    await hass.async_add_executor_job(importlib.invalidate_caches)
    _clear_loader_caches(hass, domain)
    try:
        await async_get_custom_components(hass)
    except Exception:  # noqa: BLE001
        _LOGGER.exception("Failed to refresh custom_components cache for new domain %s", domain)
        return False
    return True


async def async_hot_reload_domain(hass: HomeAssistant, domain: str) -> bool:
    """Hot-reload one custom integration without restarting Home Assistant.

    Order matters:
    1. Unload config entries while the *old* modules are still imported.
    2. Drop ``custom_components.<domain>*`` from ``sys.modules``.
    3. Invalidate import caches and HA loader caches.
    4. Re-import the package and set the entries up again.
    """
    if not domain:
        return False

    _LOGGER.info("Hot-reloading custom integration '%s'", domain)

    unloaded = await _unload_entries(hass, domain)
    purge_integration_modules(domain)
    _clear_loader_caches(hass, domain)

    try:
        await async_get_custom_components(hass)
    except Exception:  # noqa: BLE001
        _LOGGER.exception("Failed to refresh custom_components cache for %s", domain)
        return False

    reloaded = await hass.async_add_executor_job(reload_integration_package, domain)
    if reloaded is None:
        return False

    if unloaded:
        await _setup_entries(hass, unloaded)
    elif domain not in hass.config.components:
        # YAML-only integrations have no config entries. Best-effort setup.
        try:
            await async_setup_component(hass, domain, hass.config.as_dict())
        except Exception:  # noqa: BLE001
            _LOGGER.debug("async_setup_component(%s) after hot reload failed", domain, exc_info=True)

    _LOGGER.info("Hot-reload of '%s' finished", domain)
    return True
