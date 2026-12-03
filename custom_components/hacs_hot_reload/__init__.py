"""HACS Hot Reload — patch HACS so integration updates apply without a restart."""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

import voluptuous as vol
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, ServiceCall, ServiceResponse, SupportsResponse
from .const import DOMAIN, PATCH_ATTR, SERVICE_RELOAD, SERVICE_VERIFY_HOOK
from .hacs_hook import async_setup_hacs_hook, get_backend_manager
from .reloader import async_hot_reload_domain

_LOGGER = logging.getLogger(__name__)

SERVICE_RELOAD_SCHEMA = vol.Schema({vol.Required("domain"): str})
SERVICE_VERIFY_SCHEMA = vol.Schema(
    {
        vol.Optional("domain"): str,
        vol.Optional("simulate_requirements_change"): bool,
    }
)


async def async_setup(hass: HomeAssistant, _config: dict[str, Any]) -> bool:
    """Set up from YAML is not used; config entry owns the hook."""
    hass.data.setdefault(DOMAIN, {})
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Enable the HACS install hook and optional manual reload service."""
    hass.data.setdefault(DOMAIN, {})
    hook = await async_setup_hacs_hook(hass)
    hass.data[DOMAIN]["hook"] = hook

    async def _handle_reload(call: ServiceCall) -> None:
        domain = call.data["domain"]
        ok = await async_hot_reload_domain(hass, domain)
        if not ok:
            _LOGGER.error("Manual hot reload of %s failed", domain)

    async def _verify_hook(call: ServiceCall) -> ServiceResponse:
        """Confirm the active store is patched, optionally run its install hook."""
        from .const import HACS_DOMAIN, MARKETPLACE_DOMAIN

        manager = get_backend_manager(hass, hook.backend_domain) if hook else None
        info: dict[str, Any] = {
            "patched": False,
            "hacs_loaded": HACS_DOMAIN in hass.data,
            "marketplace_loaded": bool(get_backend_manager(hass, MARKETPLACE_DOMAIN)),
            "backend": hook.backend_domain if hook else None,
        }
        repository_cls = hook.integration_class if hook else None
        if repository_cls is None:
            info["error"] = "store_not_importable"
            return info

        info["patched"] = bool(getattr(repository_cls, PATCH_ATTR, False))
        info["post_installation"] = getattr(
            repository_cls.async_post_installation, "__name__", "?"
        )
        domain = call.data.get("domain")
        if not domain:
            return info

        if manager is None:
            info["error"] = "store_not_loaded"
            return info

        repo = repository_cls(manager, f"local/{domain}")
        repo.data.domain = domain
        repo.data.installed = True
        repo.data.config_flow = True
        repo.data.id = f"verify-{domain}"
        repo.ref = "verify"
        repo.content.path.local = repo.localpath
        manifest_path = f"{repo.localpath}/manifest.json"

        def _read_manifest() -> dict[str, Any]:
            return json.loads(Path(manifest_path).read_text(encoding="utf-8"))

        try:
            repo.integration_manifest = await hass.async_add_executor_job(_read_manifest)
        except Exception as err:  # noqa: BLE001
            info["error"] = f"manifest:{err}"
            return info

        await repo.async_pre_install()
        if call.data.get("simulate_requirements_change"):
            manifest = dict(repo.integration_manifest or {})
            manifest["requirements"] = ["hacs-hot-reload-fake-dep==9.9.9"]
            repo.integration_manifest = manifest
        await repo.async_post_installation()
        info["pending_restart"] = bool(repo.pending_restart)
        info["domain"] = domain
        info["simulated_requirement_change"] = bool(
            call.data.get("simulate_requirements_change")
        )
        return info

    if not hass.services.has_service(DOMAIN, SERVICE_RELOAD):
        hass.services.async_register(
            DOMAIN,
            SERVICE_RELOAD,
            _handle_reload,
            schema=SERVICE_RELOAD_SCHEMA,
        )
    if not hass.services.has_service(DOMAIN, SERVICE_VERIFY_HOOK):
        hass.services.async_register(
            DOMAIN,
            SERVICE_VERIFY_HOOK,
            _verify_hook,
            schema=SERVICE_VERIFY_SCHEMA,
            supports_response=SupportsResponse.ONLY,
        )

    _LOGGER.info(
        "HACS Hot Reload is active: Marketplace/HACS integration installs/updates are hooked "
        "and will hot-reload automatically when pip requirements are unchanged"
    )
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Remove the HACS patch and the manual service."""
    hook = hass.data.get(DOMAIN, {}).get("hook")
    if hook is not None:
        hook.remove()
    if hass.services.has_service(DOMAIN, SERVICE_RELOAD):
        hass.services.async_remove(DOMAIN, SERVICE_RELOAD)
    if hass.services.has_service(DOMAIN, SERVICE_VERIFY_HOOK):
        hass.services.async_remove(DOMAIN, SERVICE_VERIFY_HOOK)
    hass.data.pop(DOMAIN, None)
    return True
