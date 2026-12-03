"""Runtime patch that lets Marketplace/HACS install/update integrations without a restart.

The store requests a restart when updating loaded integrations. This hook:

1. Snapshots the on-disk ``manifest.json`` *before* files are overwritten.
2. After install, compares pip ``requirements`` (and bundled native libs).
3. If those are unchanged, hot-reloads the integration's own Python via
   importlib and clears HACS ``pending_restart`` so the UI does not ask
   for a full Home Assistant restart.
4. If requirements or native libraries changed, leaves HACS restart state
   alone — already-imported third-party packages cannot be swapped in-process.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from importlib import import_module
import logging
from typing import Any

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.issue_registry import async_delete_issue

from .const import HACS_DOMAIN, MARKETPLACE_DOMAIN, PATCH_ATTR
from .decision import InstallSnapshot, capture_snapshot, decide_hot_reload
from .reloader import async_discover_new_domain, async_hot_reload_domain

_LOGGER = logging.getLogger(__name__)

PreInstall = Callable[[Any], Awaitable[None]]
PostInstall = Callable[[Any], Awaitable[None]]


def get_backend_manager(hass: HomeAssistant, domain: str | None) -> Any:
    """Find Marketplace's config-entry runtime data or legacy HACS's data."""
    if domain == MARKETPLACE_DOMAIN:
        for entry in hass.config_entries.async_entries(MARKETPLACE_DOMAIN):
            if manager := getattr(entry, "runtime_data", None):
                return manager
        return None
    return hass.data.get(domain) if domain else None


def _clear_restart_issue(
    hass: HomeAssistant, repository: Any, backend_domain: str
) -> None:
    data = getattr(repository, "data", None)
    repo_id = getattr(data, "id", None) if data is not None else None
    ref = getattr(repository, "ref", None)
    if repo_id is None or ref is None:
        return
    try:
        async_delete_issue(hass, backend_domain, f"restart_required_{repo_id}_{ref}")
    except Exception:  # noqa: BLE001
        _LOGGER.debug("Could not delete HACS restart issue for %s", repo_id, exc_info=True)


class HacsHotReloadHook:
    """Wraps HACS integration install hooks for one Home Assistant instance."""

    def __init__(self, hass: HomeAssistant) -> None:
        self.hass = hass
        self._snapshots: dict[int, InstallSnapshot] = {}
        self._original_pre: PreInstall | None = None
        self._original_post: PostInstall | None = None
        self._integration_cls: type | None = None
        self._unsub_component_loaded: Callable[[], None] | None = None
        self.backend_domain: str | None = None

    @property
    def integration_class(self) -> type | None:
        """Repository class patched for Marketplace or legacy HACS."""
        return self._integration_cls

    def _snapshot_key(self, repository: Any) -> int:
        return id(repository)

    async def _patched_pre_install(self, repository: Any) -> None:
        try:
            snapshot = await self.hass.async_add_executor_job(capture_snapshot, repository)
            self._snapshots[self._snapshot_key(repository)] = snapshot
        except Exception:  # noqa: BLE001
            _LOGGER.exception("Failed to snapshot integration before HACS install")
        if self._original_pre is not None:
            await self._original_pre(repository)

    async def _patched_post_installation(self, repository: Any) -> None:
        snapshot = self._snapshots.pop(self._snapshot_key(repository), None)
        decision = await self.hass.async_add_executor_job(
            decide_hot_reload, repository, snapshot
        )

        if decision.can_hot_reload and decision.domain:
            action = "update" if decision.is_update else "first install"
            _LOGGER.info(
                "HACS %s of %s (%s); taking over pending_restart",
                action,
                decision.domain,
                decision.reason,
            )
            try:
                if decision.is_update:
                    ok = await async_hot_reload_domain(self.hass, decision.domain)
                else:
                    ok = await async_discover_new_domain(self.hass, decision.domain)
            except Exception:  # noqa: BLE001
                _LOGGER.exception(
                    "Hot load of %s failed; falling back to HACS restart", decision.domain
                )
                ok = False
            if ok:
                repository.pending_restart = False
                if hasattr(getattr(repository, "data", None), "first_install"):
                    repository.data.first_install = False
                _clear_restart_issue(
                    self.hass, repository, self.backend_domain or HACS_DOMAIN
                )
                _LOGGER.info(
                    "Took over HACS restart state for %s (pending_restart=False)",
                    decision.domain,
                )
                return
            _LOGGER.warning(
                "Hot load of %s did not succeed; keeping HACS restart-required behavior",
                decision.domain,
            )

        elif decision.is_update:
            _LOGGER.info(
                "HACS update of %s cannot hot-reload (%s); leaving pending_restart to HACS",
                decision.domain or "unknown",
                decision.reason,
            )

        if self._original_post is not None:
            await self._original_post(repository)

    def apply(self) -> bool:
        """Patch the built-in Marketplace, or legacy HACS on older HA versions."""
        if self._integration_cls is not None:
            return True
        repository_cls = None
        for domain, module_name, class_name in (
            (
                MARKETPLACE_DOMAIN,
                "homeassistant.components.marketplace.repositories.integration",
                "IntegrationRepository",
            ),
            (
                HACS_DOMAIN,
                "custom_components.hacs.repositories.integration",
                "HacsIntegrationRepository",
            ),
        ):
            try:
                repository_cls = getattr(import_module(module_name), class_name)
            except (ImportError, AttributeError):
                continue
            self.backend_domain = domain
            break
        if repository_cls is None:
            _LOGGER.debug("Neither Marketplace nor HACS is available; skip hot-reload patch")
            return False

        if getattr(repository_cls, PATCH_ATTR, False):
            self._integration_cls = repository_cls
            _LOGGER.debug("%s integration repository already patched", self.backend_domain)
            return True

        self._integration_cls = repository_cls
        self._original_pre = repository_cls.async_pre_install
        self._original_post = repository_cls.async_post_installation

        hook = self

        async def async_pre_install(repository: Any) -> None:
            await hook._patched_pre_install(repository)

        async def async_post_installation(repository: Any) -> None:
            await hook._patched_post_installation(repository)

        repository_cls.async_pre_install = async_pre_install
        repository_cls.async_post_installation = async_post_installation
        setattr(repository_cls, PATCH_ATTR, True)
        _LOGGER.info("Hooked %s install path for automatic hot reload", self.backend_domain)
        return True

    def remove(self) -> None:
        """Restore original HACS methods if we still own the patch."""
        if self._unsub_component_loaded is not None:
            self._unsub_component_loaded()
            self._unsub_component_loaded = None
        cls = self._integration_cls
        if cls is None or self._original_pre is None:
            return
        if self._original_pre is not None:
            cls.async_pre_install = self._original_pre  # type: ignore[method-assign]
        if self._original_post is not None:
            cls.async_post_installation = self._original_post  # type: ignore[method-assign]
        setattr(cls, PATCH_ATTR, False)
        self._integration_cls = None
        self.backend_domain = None
        self._original_pre = None
        self._original_post = None
        self._snapshots.clear()
        _LOGGER.info("Removed Marketplace/HACS hot-reload hook")


@callback
def async_get_hook(hass: HomeAssistant) -> HacsHotReloadHook | None:
    """Return the hook stored on hass.data if present."""
    from .const import DOMAIN

    return hass.data.get(DOMAIN, {}).get("hook")


async def async_setup_hacs_hook(hass: HomeAssistant) -> HacsHotReloadHook | None:
    """Patch Marketplace/HACS now, or wait for its component to load."""
    from .const import DOMAIN

    existing = hass.data.get(DOMAIN, {}).get("hook")
    if isinstance(existing, HacsHotReloadHook):
        existing.apply()
        return existing

    hook = HacsHotReloadHook(hass)
    hass.data.setdefault(DOMAIN, {})["hook"] = hook

    if hook.apply():
        return hook

    def _on_component_loaded(event: Any) -> None:
        if event.data.get("component") not in (MARKETPLACE_DOMAIN, HACS_DOMAIN):
            return
        if hook.apply() and hook._unsub_component_loaded is not None:
            hook._unsub_component_loaded()
            hook._unsub_component_loaded = None

    hook._unsub_component_loaded = hass.bus.async_listen(
        "component_loaded", _on_component_loaded
    )
    _LOGGER.info("Marketplace/HACS not available yet; will hook it when it starts")
    return hook
