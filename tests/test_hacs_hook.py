"""Marketplace and legacy HACS install-hook compatibility without HA runtime."""

from __future__ import annotations

import importlib
import json
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

import bootstrap  # noqa: F401

PREFIX = 'custom_components.hacs_hot_reload'
core = types.ModuleType('homeassistant.core')
core.HomeAssistant = object
core.callback = lambda fn: fn
issues = types.ModuleType('homeassistant.helpers.issue_registry')
issues.async_delete_issue = MagicMock()
reloader = types.ModuleType(f'{PREFIX}.reloader')
reloader.async_discover_new_domain = AsyncMock()
reloader.async_hot_reload_domain = AsyncMock()
with patch.dict(sys.modules, {
    'homeassistant': types.ModuleType('homeassistant'),
    'homeassistant.core': core,
    'homeassistant.helpers': types.ModuleType('homeassistant.helpers'),
    'homeassistant.helpers.issue_registry': issues,
    f'{PREFIX}.reloader': reloader,
}):
    hooks = importlib.import_module(f'{PREFIX}.hacs_hook')


def repository_class():
    class Data:
        # Marketplace's attrs model has no first_install field.
        __slots__ = ('domain', 'installed', 'full_name', 'id', 'config_flow')
        def __init__(self):
            self.domain, self.installed = 'demo', True
            self.full_name, self.id = 'test/demo', '123'

    class Repository:
        def __init__(self, path):
            self.data = Data()
            self.content = types.SimpleNamespace(path=types.SimpleNamespace(local=path))
            self.integration_manifest = {'domain': 'demo', 'requirements': []}
            self.ref = 'v2'
            self.pending_restart = True
            self.pre_calls = self.post_calls = 0

        async def async_pre_install(self):
            self.pre_calls += 1

        async def async_post_installation(self):
            self.post_calls += 1
            self.pending_restart = True

    return Repository


class HookTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        Path(self.tmp.name, 'manifest.json').write_text(json.dumps({'domain':'demo', 'requirements':[]}))
        self.cls = repository_class()
        self.repo = self.cls(self.tmp.name)
        self.hass = types.SimpleNamespace(data={}, config_entries=MagicMock(), bus=MagicMock())

        async def executor(fn, *args):
            return fn(*args)

        self.hass.async_add_executor_job = executor
        self.hook = hooks.HacsHotReloadHook(self.hass)
        self.addCleanup(self.hook.remove)
        self.reload = AsyncMock(return_value=True)
        self.discover = AsyncMock(return_value=True)
        self.delete = MagicMock()
        for name, replacement in (
            ('async_hot_reload_domain', self.reload),
            ('async_discover_new_domain', self.discover),
            ('async_delete_issue', self.delete),
        ):
            patcher = patch.object(hooks, name, replacement)
            patcher.start()
            self.addCleanup(patcher.stop)

    def apply(self, backend='marketplace'):
        def load(name):
            if backend == 'marketplace' and name.startswith('homeassistant.components.marketplace.'):
                return types.SimpleNamespace(IntegrationRepository=self.cls)
            if backend == 'hacs' and name.startswith('custom_components.hacs.'):
                return types.SimpleNamespace(HacsIntegrationRepository=self.cls)
            raise ImportError(name)
        with patch.object(hooks, 'import_module', side_effect=load):
            self.assertTrue(self.hook.apply())
        self.assertEqual(self.hook.backend_domain, backend)

    async def test_marketplace_update_clears_its_restart_issue(self):
        self.apply()
        await self.repo.async_pre_install()
        await self.repo.async_post_installation()
        self.assertEqual(self.repo.pre_calls, 1)
        self.assertEqual(self.repo.post_calls, 0)
        self.reload.assert_awaited_once_with(self.hass, 'demo')
        self.assertFalse(self.repo.pending_restart)
        self.delete.assert_called_once_with(self.hass, 'marketplace', 'restart_required_123_v2')

    async def test_legacy_hacs_remains_supported(self):
        self.apply('hacs')
        await self.repo.async_pre_install()
        await self.repo.async_post_installation()
        self.delete.assert_called_once_with(self.hass, 'hacs', 'restart_required_123_v2')

    async def test_requirements_change_keeps_original_restart_behavior(self):
        self.apply()
        await self.repo.async_pre_install()
        self.repo.integration_manifest['requirements'] = ['demo-lib==2']
        await self.repo.async_post_installation()
        self.reload.assert_not_awaited()
        self.assertEqual(self.repo.post_calls, 1)
        self.assertTrue(self.repo.pending_restart)
        self.delete.assert_not_called()

    async def test_native_change_keeps_original_restart_behavior(self):
        self.apply()
        await self.repo.async_pre_install()
        Path(self.tmp.name, 'native.so').write_bytes(b'new native code')
        await self.repo.async_post_installation()
        self.reload.assert_not_awaited()
        self.assertEqual(self.repo.post_calls, 1)
        self.delete.assert_not_called()

    async def test_failed_reload_keeps_original_restart_behavior(self):
        self.apply()
        self.reload.return_value = False
        await self.repo.async_pre_install()
        await self.repo.async_post_installation()
        self.assertEqual(self.repo.post_calls, 1)
        self.assertTrue(self.repo.pending_restart)
        self.delete.assert_not_called()

    async def test_first_install_only_refreshes_discovery(self):
        self.apply()
        self.repo.data.installed = False
        self.repo.content.path.local = None
        await self.repo.async_pre_install()
        await self.repo.async_post_installation()
        self.discover.assert_awaited_once_with(self.hass, 'demo')
        self.reload.assert_not_awaited()
        self.assertFalse(self.repo.pending_restart)

    async def test_original_preinstall_validation_is_preserved(self):
        original = AsyncMock(side_effect=ValueError('owned by another repository'))
        self.cls.async_pre_install = original
        self.apply()
        with self.assertRaisesRegex(ValueError, 'owned by another'):
            await self.repo.async_pre_install()
        original.assert_awaited_once_with(self.repo)

    def test_apply_is_idempotent_and_remove_restores_methods(self):
        pre, post = self.cls.async_pre_install, self.cls.async_post_installation
        self.apply()
        patched = self.cls.async_post_installation
        self.apply()
        self.assertIs(self.cls.async_post_installation, patched)
        self.hook.remove()
        self.assertIs(self.cls.async_pre_install, pre)
        self.assertIs(self.cls.async_post_installation, post)
        self.assertFalse(getattr(self.cls, hooks.PATCH_ATTR))

    def test_marketplace_manager_comes_from_runtime_data(self):
        manager = object()
        self.hass.config_entries.async_entries.return_value = [types.SimpleNamespace(runtime_data=manager)]
        self.assertIs(hooks.get_backend_manager(self.hass, 'marketplace'), manager)
        self.hass.config_entries.async_entries.assert_called_once_with('marketplace')

    def test_legacy_manager_comes_from_hass_data(self):
        manager = object()
        self.hass.data['hacs'] = manager
        self.assertIs(hooks.get_backend_manager(self.hass, 'hacs'), manager)

    async def test_verify_service_uses_marketplace_runtime_manager(self):
        base_cls = self.cls
        path = self.tmp.name

        class VerifyRepository(base_cls):
            def __init__(self, manager, full_name):
                super().__init__(path)
                self.localpath = path

        self.cls = VerifyRepository
        self.apply()
        self.hass.data['hacs_hot_reload'] = {'hook': self.hook}
        self.hass.config_entries.async_entries.return_value = [
            types.SimpleNamespace(runtime_data=object())
        ]
        self.hass.services = MagicMock()
        self.hass.services.has_service.return_value = False
        fake_core = types.ModuleType('homeassistant.core')
        for name in ('HomeAssistant', 'ServiceCall', 'ServiceResponse'):
            setattr(fake_core, name, object)
        fake_core.SupportsResponse = types.SimpleNamespace(ONLY='only')
        fake_config = types.ModuleType('homeassistant.config_entries')
        fake_config.ConfigEntry = object
        spec = importlib.util.spec_from_file_location(
            f'{PREFIX}.entry_test',
            Path(__file__).parents[1] / 'custom_components/hacs_hot_reload/__init__.py',
            submodule_search_locations=None,
        )
        entry_module = importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules, {
            'voluptuous': MagicMock(),
            'homeassistant': types.ModuleType('homeassistant'),
            'homeassistant.core': fake_core,
            'homeassistant.config_entries': fake_config,
            f'{PREFIX}.hacs_hook': hooks,
            f'{PREFIX}.reloader': reloader,
        }):
            spec.loader.exec_module(entry_module)
            await entry_module.async_setup_entry(self.hass, object())
        handler = next(
            args.args[2] for args in self.hass.services.async_register.call_args_list
            if args.args[1] == 'verify_hook'
        )
        result = await handler(types.SimpleNamespace(data={'domain': 'demo'}))
        self.assertTrue(result['patched'])
        self.assertTrue(result['marketplace_loaded'])
        self.assertEqual(result['backend'], 'marketplace')
        self.assertNotIn('error', result)
        self.assertFalse(result['pending_restart'])

    async def test_waiting_listener_is_removed_on_unload(self):
        with patch.object(hooks, 'import_module', side_effect=ImportError):
            hook = await hooks.async_setup_hacs_hook(self.hass)
        unsubscribe = self.hass.bus.async_listen.return_value
        hook.remove()
        unsubscribe.assert_called_once()

    async def test_waits_for_marketplace_then_patches(self):
        with patch.object(hooks, 'import_module', side_effect=ImportError):
            hook = await hooks.async_setup_hacs_hook(self.hass)
        self.addCleanup(hook.remove)
        listener = self.hass.bus.async_listen.call_args.args[1]
        module = types.SimpleNamespace(IntegrationRepository=self.cls)
        with patch.object(hooks, 'import_module', return_value=module):
            listener(types.SimpleNamespace(data={'component':'marketplace'}))
        self.assertEqual(hook.backend_domain, 'marketplace')
        self.assertTrue(getattr(self.cls, hooks.PATCH_ATTR))
        self.hass.bus.async_listen.return_value.assert_called_once()


if __name__ == '__main__':
    unittest.main()
