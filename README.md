# HACS 热重载

[![hacs_badge](https://img.shields.io/badge/HACS-Custom-orange.svg)](https://github.com/hacs/integration)
[![GitHub License](https://img.shields.io/github/license/magicbear/hacs_hot_reload)](LICENSE)

给 **自定义集成开发** 用的 Home Assistant 工具：Marketplace / HACS 新装或更新一个集成时，只要 pip 依赖没变，就不必重启整个 Home Assistant。

[中文](#中文) | [English](#english)

---

## 中文

### 它解决什么

开发 `custom_components` 时，Marketplace / HACS 更新已加载的集成后通常会弹出 **Restart required**。完整重启一次往往要几十秒到几分钟。

本集成支持 HA 2026.11 起内置的 **Marketplace**，也保留旧版 HACS 支持。加载时优先接管 `homeassistant.components.marketplace.repositories.integration.IntegrationRepository` 的 `async_pre_install` / `async_post_installation`；旧版 HA 则使用 HACS 的 `HacsIntegrationRepository`。

- **新装**：刷新 HA 的 `custom_components` 缓存，清掉 `pending_restart`，可以直接去「添加集成」。
- **更新**：若 `manifest.json` 里的 `requirements` 和捆绑的 `.so` / `.pyd` 没变，则卸载 config entry → 丢掉 `sys.modules` 里该集成自己的模块 → `importlib` 再导入 → 重新 setup。Marketplace / HACS 不再要求重启。
- **依赖变了**（例如 `pymodbus>=3.6` → `>=3.10`）：不热更，把重启提示交回当前商店。已经 import 进进程的第三方库和 C 扩展卸不掉。

日常改自己的 Python 代码、用 HACS 装自己的仓库，当作开发工具就够用。

### 安装

1. HA 2026.11 及以上：在 **设置 → Marketplace** 通过链接添加 `https://github.com/magicbear/hacs_hot_reload`。旧版 HA：在 HACS 添加同一自定义仓库（类别：**Integration**）。
2. 安装 **HACS 热重载**，并重启 **一次** Home Assistant（让本集成自己加载）
3. **设置 → 设备与服务 → 添加集成 → HACS 热重载**

之后用 Marketplace / HACS 安装或更新**其它**集成会自动走 hook，不必再调 service。

也可以把 `custom_components/hacs_hot_reload` 拷到配置目录后走同样的「添加集成」步骤。

### 行为一览

| Marketplace / HACS 动作 | pip `requirements` | 捆绑原生库 | 结果 |
|---|---|---|---|
| 新装 | n/a | n/a | 刷新缓存，不弹 Restart required |
| 更新 | 未变化 | 未变化 | 热重载该集成自己的模块，`pending_restart = False` |
| 更新 | 增删或改版本 | 或 `.so` / `.pyd` 变了 | 仍由当前商店提示重启 |
| 更新 HACS 自己 | — | — | 必须重启 |

可选服务 `hacs_hot_reload.reload` 只给「磁盘上手改文件、不走商店」用。

可调用 `hacs_hot_reload.verify_hook` 检查挂钩：返回 `backend`（`marketplace` 或 `hacs`）、`patched` 及商店加载状态。不提供 `domain` 时只检查状态；提供 `domain` 时会对该本地集成实际执行一次安装挂钩，可能重载该集成。

### 限制（开发工具，不是生产热补丁）

- 第三方 pip 包升级后必须重启，热更只覆盖 `custom_components.<domain>*`。
- 没写好 `async_unload_entry`、会漏后台线程的集成，热更后可能残留旧逻辑。
- 更新 **HACS 自身** 仍要重启。
- 本集成第一次装进 HA 时仍要重启一次，才能挂上 hook。

### 链接

- [文档](https://github.com/magicbear/hacs_hot_reload)
- [Issue](https://github.com/magicbear/hacs_hot_reload/issues)

---

## English

A **developer tool** for Home Assistant: after Marketplace or legacy HACS installs or updates a custom integration, skip the full Core restart when pip requirements did not change.

On HA 2026.11 and newer it patches the built-in Marketplace’s `IntegrationRepository.async_pre_install` / `async_post_installation`. On older HA it falls back to legacy HACS’s `HacsIntegrationRepository`. Restart issues are cleared in the active store’s namespace. You do not call a service after each update.

| Marketplace / HACS action | Pip `requirements` | Bundled `.so` / `.pyd` | Result |
|---|---|---|---|
| First install | n/a | n/a | Refresh loader cache; no Restart required |
| **Update** | Unchanged | Unchanged | Unload entries, drop `custom_components.<domain>*` from `sys.modules`, re-import, set up again |
| Update | Version bump / add / remove | or native lib changed | Keep the store restart warning |
| Updating HACS itself | — | — | Always restart |

### Install

1. On HA 2026.11+, add `https://github.com/magicbear/hacs_hot_reload` by link in **Settings → Marketplace**. On older HA, add it as a custom HACS repository (category: **Integration**).
2. Install **HACS Hot Reload** and restart Home Assistant **once**
3. **Settings → Devices & services → Add integration → HACS Hot Reload**

`hacs_hot_reload.verify_hook` reports the active `backend`, `patched`, and store loading state. Without a domain it only checks status; with a domain it runs the install hook against that local integration and may reload it. Marketplace manager lookup uses config-entry runtime data; HACS uses its legacy `hass.data` entry.

### Limits

This is a development aid, not a general production hot-patch. Already-imported third-party packages and C extensions cannot be swapped in-process. Integrations with a broken `async_unload_entry` can misbehave after a reload.
