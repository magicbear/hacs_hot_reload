"""Constants for HACS Hot Reload."""

from __future__ import annotations

DOMAIN = "hacs_hot_reload"
HACS_DOMAIN = "hacs"
MARKETPLACE_DOMAIN = "marketplace"
HACS_SELF_REPO = "hacs/integration"

SERVICE_RELOAD = "reload"
SERVICE_VERIFY_HOOK = "verify_hook"

# Native extensions cannot be unloaded from a running CPython process.
NATIVE_SUFFIXES = (".so", ".pyd", ".dylib", ".dll")

# Marker stored on patched HACS classes so setup is idempotent.
PATCH_ATTR = "_hacs_hot_reload_patched"
