"""Install a namespace package so tests can import submodules without HA."""

from __future__ import annotations

import os
import sys
import types

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
_PKG_DIR = os.path.join(_ROOT, "custom_components", "hacs_hot_reload")

if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

if "custom_components" not in sys.modules:
    cc = types.ModuleType("custom_components")
    cc.__path__ = [os.path.join(_ROOT, "custom_components")]
    sys.modules["custom_components"] = cc

existing = sys.modules.get("custom_components.hacs_hot_reload")
if existing is None or getattr(existing, "__file__", "").endswith("__init__.py"):
    pkg = types.ModuleType("custom_components.hacs_hot_reload")
    pkg.__path__ = [_PKG_DIR]
    pkg.__package__ = "custom_components.hacs_hot_reload"
    pkg.__file__ = os.path.join(_PKG_DIR, "namespace.py")
    sys.modules["custom_components.hacs_hot_reload"] = pkg
