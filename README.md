# HACS 热重载

[![hacs_badge](https://img.shields.io/badge/HACS-Custom-orange.svg)](https://github.com/hacs/integration)
[![GitHub License](https://img.shields.io/github/license/magicbear/hacs_hot_reload)](LICENSE)

给 **自定义集成开发** 用的 Home Assistant 工具：HACS 新装 / 更新一个集成时，只要 pip 依赖没变，就不必重启整个 Home Assistant。

[中文](#中文) | [English](#english)

---

## 中文

### 它解决什么

开发 `custom_components` 时，HACS 装完或覆盖文件后几乎总会弹出 **Restart required**。完整重启一次往往要几十秒到几分钟。

本集成在加载时给 HACS **打内存补丁**，接管 `HacsIntegrationRepository.async_pre_install` / `async_post_installation`：

- **新装**：刷新 HA 的 `custom_components` 缓存，清掉 `pending_restart`，可以直接去「添加集成」。
- **更新**：若 `manifest.json` 里的 `requirements` 和捆绑的 `.so` / `.pyd` 没变，则卸载 config entry → 丢掉 `sys.modules` 里该集成自己的模块 → `importlib` 再导入 → 重新 setup。HACS 不再要求重启。
- **依赖变了**（例如 `pymodbus>=3.6` → `>=3.10`）：不热更，把重启提示交回 HACS。已经 import 进进程的第三方库和 C 扩展卸不掉。

日常改自己的 Python 代码、用 HACS 装自己的仓库，当作开发工具就够用。

### 安装

1. 在 HACS 添加自定义仓库：`https://github.com/magicbear/hacs_hot_reload`（类别：**Integration**）
2. 安装 **HACS 热重载**，并重启 **一次** Home Assistant（让本集成自己加载）
3. **设置 → 设备与服务 → 添加集成 → HACS 热重载**

之后用 HACS 安装或更新**其它**集成会自动走 hook，不必再调 service。

也可以把 `custom_components/hacs_hot_reload` 拷到配置目录后走同样的「添加集成」步骤。

### 行为一览

| HACS 动作 | pip `requirements` | 捆绑原生库 | 结果 |
|---|---|---|---|
| 新装 | n/a | n/a | 刷新缓存，不弹 Restart required |
| 更新 | 未变化 | 未变化 | 热重载该集成自己的模块，`pending_restart = False` |
| 更新 | 增删或改版本 | 或 `.so` / `.pyd` 变了 | 仍由 HACS 提示重启 |
| 更新 HACS 自己 | — | — | 必须重启 |

可选服务 `hacs_hot_reload.reload` 只给「磁盘上手改文件、不走 HACS」用。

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

A **developer tool** for Home Assistant: after HACS installs or updates a custom integration, skip the full Core restart when pip requirements did not change.

On setup it monkey-patches HACS (`HacsIntegrationRepository.async_pre_install` / `async_post_installation`). You do not call a service after each HACS update.

| HACS action | Pip `requirements` | Bundled `.so` / `.pyd` | Result |
|---|---|---|---|
| First install | n/a | n/a | Refresh loader cache; no Restart required |
| **Update** | Unchanged | Unchanged | Unload entries, drop `custom_components.<domain>*` from `sys.modules`, re-import, set up again |
| Update | Version bump / add / remove | or native lib changed | Keep HACS restart warning |
| Updating HACS itself | — | — | Always restart |

### Install

1. Add custom repository `https://github.com/magicbear/hacs_hot_reload` in HACS (category: **Integration**)
2. Install **HACS Hot Reload** and restart Home Assistant **once**
3. **Settings → Devices & services → Add integration → HACS Hot Reload**

### Limits

This is a development aid, not a general production hot-patch. Already-imported third-party packages and C extensions cannot be swapped in-process. Integrations with a broken `async_unload_entry` can misbehave after a reload.
