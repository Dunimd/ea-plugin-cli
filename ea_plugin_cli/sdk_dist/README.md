# @encre/plugin-ui-sdk

One SDK for every Encre Agent plugin frontend surface. It merges the control
class aliases, module-level components, EA-UI RPC methods, slots and
declarative contribution builders into one import.

```ts
import {
  definePluginUi,
  ui,
  actions,
  call,
  setSlot,
  PLUGIN_SLOTS,
} from "./vendor/encre-plugin-ui-sdk/index.js";

definePluginUi({
  render: () => `
    <div class="ea-ui-card" style="padding:12px">
      <div class="ea-ui-row">
        <div class="ea-ui-row-info">
          <div class="ea-ui-row-title">Hello from the plugin</div>
          <div class="ea-ui-row-desc">This card uses first-party classes.</div>
        </div>
        <button class="ea-ui-button" data-eaui-action="run">Run</button>
      </div>
    </div>`,
});
```

## Surfaces

- `EA_UI_CLASS_MAP` / `EA_UI_CLASS_ALIASES`: stable `ea-ui-*` classes.
- `EA_UI_MODULE_NAMES`: module-level controls exposed by the host.
- `EA_UI_RPC_NAMES` / `call()`: host capabilities. Worker modules can call
  every method; iframe providers get the safe subset listed in
  `EA_UI_IFRAME_RPC_ALLOWLIST`.
- `PLUGIN_SLOTS`: first-party slots that may be overridden (`setSlot` or the
  declarative `ui.override` builder). `setSlot(slot, html, {mode:"append",
  anchor, kind, order, title, icon})` mounts additively at any element id or
  CSS selector instead of taking the slot over.
- `actions.send()`: the unified backend action channel (fire-and-forget).
- `request(kind, action, payload?)`: the same channel with a Promise correlated
  by `request_id` — use it to load state when the UI mounts.
- `on(event, cb)`: subscribe to `ui_result` / `contributions_changed` /
  `eaui_event` / `dom_event`; returns an unsubscribe function.
- `onDom({action, payload, value, tag})`: worker-only shortcut used by
  `definePluginUi` for `data-eaui-action` clicks and input changes. The host
  strips inline handlers, so this (not `onclick`) is how worker HTML reacts.
- `ui.settingsSection()`, `ui.settingsPage()`, `ui.contextMenu()`,
  `ui.searchMode()`, `ui.theme()`, `ui.override()`, `ui.jsModule()`:
  declarations the backend can register without shipping raw markup.

## Runtimes

- **Worker module**: the host injects `Encre`; `render()` replaces the
  plugin's own root, `setSlot()` takes a slot.
- **Iframe provider**: the host injects `window.encre`; the SDK routes
  `call()` / `setSlot()` / `actions.send()` through the parent bridge with a
  per-provider identity. Iframe UIs own their document, so `render()` is not
  used there.

## Backend

`backend/` ships the Python half of the SDK: `pluginapi.pyi` (type stubs for
the frozen `encre.pluginapi` surface), `BACKEND_SDK.md` (manifest, permission
tokens, every `PluginContext` surface — including the `services` capability
seams — the `plugin_ui_action` / `plugin_ui_result` round trip, and HTTP
routes), and `examples/deep_plugin.py` (a plugin wiring tools, commands, WS
actions, broadcast, HTTP and lifecycle end to end).

Plugins reach the backend and the frontend from one package:

```python
from encre.pluginapi import EncrePlugin, PluginManifest

class Demo(EncrePlugin):
    manifest = PluginManifest(name="ea-tool-demo", version="0.1.0",
                              permissions=["ws:register"])

    def on_activate(self, context=None):
        if context is None:
            return
        # frontend -> backend request/response
        context.ws_handlers.register("plugin_ui_action", self._on_action)

    async def _on_action(self, action, payload):
        # backend -> every connected frontend
        await self._context.broadcast.send("plugin_ea-tool-demo_event", {})
        return {"ok": True, "data": {"action": action}}
```

## Build

```sh
node sdk/build.mjs
```

The CLI copies this package into a scaffolded plugin's `ui/vendor/` and
bundles `ui/src/index.ts` into `ui/plugin.js` during `encre-plugin build`.
Unknown `ea-ui-*` aliases or RPC names fail the build before a wheel is
created.
