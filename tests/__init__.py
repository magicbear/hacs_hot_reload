"""Load integration submodules without executing Home Assistant setup."""

from __future__ import annotations

import os
import sys
import types

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
_PKG_DIR = os.path.join(_ROOT, "custom_components", "hacs_hot_reload")

if "custom_components" not in sys.modules:
    cc = types.ModuleType("custom_components")
    cc.__path__ = [os.path.join(_ROOT, "custom_components")]
    sys.modules["custom_components"] = cc

if "custom_components.hacs_hot_reload" not in sys.modules:
    pkg = types.ModuleType("custom_components.hacs_hot_reload")
    pkg.__path__ = [_PKG_DIR]
    pkg.__package__ = "custom_components.hacs_hot_reload"
    pkg.__file__ = os.path.join(_PKG_DIR, "__init__.py")
    sys.modules["custom_components.hacs_hot_reload"] = pkg
