# Encre Backend Plugin SDK

The backend half of the Encre plugin SDK. It documents and type-stubs the
**frozen** Python surface a plugin may use, and shows how a plugin reaches
both the backend (harness) and the frontend (renderer) from one place.

## The one import rule

A plugin may import **only** from `encre.pluginapi` and its facade
submodules:

```python
from encre.pluginapi import EncrePlugin, PluginManifest, PluginContext
from encre.pluginapi.tools import EncreTool, build_tool, guard_tool_path
from encre.pluginapi.ui import card, rows
from encre.pluginapi.gateway import BasePlatformAdapter, SendResult
```

Anything else under `encre.*` is host-internal. `encre-plugin verify`
rejects those imports, and `rules.py` (`ALLOWED_IMPORT_ROOTS`) enforces the
same rule at publish time. `encre.pluginapi` re-exports the public surface of
every subsystem, so you never need a deeper path.

`dir(encre.pluginapi)` is authoritative: every public name is re-exported
there. The tables below cover the names plugins use most.

## Lifecycle

```python
class MyPlugin(EncrePlugin):
    manifest = PluginManifest(name="ea-tool-demo", version="0.1.0", ...)

    def on_activate(self, context: PluginContext | None = None) -> None:
        # Register capabilities; every register() returns an undo closure.
        ...

    def on_deactivate(self) -> None:
        # The host runs the recorded undos; release non-context resources.
        ...
```

There is no `shutdown()` hook. `on_activate` may be called with `None` in
static (manifest-only) mode, so guard it.

## Manifest (`PluginManifest` / `[tool.ea]`)

Required: `name`, `version`.

Common optional fields: `description`, `display_name`, `icon`, `author`,
`license`, `tags`, `tier` (`system-default` / `mandatory` / `user` / ...),
`dependencies`, `engines`, `activation`
(`eager` / `deferred` / `lazy`), `activation_events`, `permissions`,
`homepage`, `email`, `repository`, `docs`, `provides_tools`,
`provides_skills`, `provides_hooks`, `provides_backends`, `provides_context`,
`provides_ui`, `provides_gateways`, `provides_memory`, `provides_mcp`,
`provides_agent`, `contributes`, `tools_meta`, `danger_levels`,
`ui_permissions`, `resources`, `resource_limits`, `transport`
(`local` / `process` / `remote`), `endpoint`, `hidden`.

Required permission tokens match the surface you touch. A surface you never
touch needs no token, and an undeclared surface fails closed for tiers other
than `mandatory` / `system-default`.

| Surface | Permission |
|---|---|
| `context.tools.register` | `tools:register` |
| `context.backends.register` | `backends:register` |
| `context.loop.intercept` | `loop:intercept` |
| `context.permissions.register` | `permissions:register` |
| `context.commands.register` | `commands:register` |
| `context.sub_agents.register` | `sub_agents:register` |
| `context.templates.register` | `templates:register` |
| `context.context_providers.register` | `context:register` |
| `context.ui_providers` / `ui_contributions` | `ui:register` |
| `context.gateway_adapters.register` | `gateways:register` |
| `context.memory_stores.register` | `memory:register` |
| `context.ws_handlers.register` / `context.broadcast` | `ws:register` |
| `context.http_routes.register` | `http:register` |
| `context.lifecycle.register` | `lifecycle:register` |
| `context.services` | `loop:intercept` |

`context.events` is not a registered surface: subscribing to harness events is
open and needs no token.

The list is the engine's, not a suggestion — `SURFACE_PERMISSIONS` in
`harness/encre/plugins/context.py` is the single source of truth, and a token
that is not in it grants nothing.

### Resources (`manifest.resources`)

Permissions gate *registration*. Everything a plugin does to the machine at
runtime — files, sockets, processes, environment — is gated separately by
`resources`, and a call outside the grants raises `PermissionError`:

| Key | Value | Covers |
|---|---|---|
| `network` | hosts, `*.suffix`, or `*` | `context.resources.fetch` |
| `network_listen` | `host:port` or `*` | `context.resources.listen` |
| `file_read` | globs (`**` crosses directories) | `read_text`, direct `open` |
| `file_write` | globs | `write_text`, direct `open` |
| `process_spawn` | program stems, `prefix*`, `*` | `spawn`, `subprocess` |
| `environment` | variable names, `*` | `env`, `os.environ` |
| `clipboard` | `read` / `write` / `both` | `clipboard_read`, `clipboard_write` |
| `screen` | `true` | `screenshot` |
| `memory_read` / `memory_write` | `true` | `memory_read`, `memory_write` |
| `session_read` | `true` | `session_history` |
| `llm_call` | `true` | `llm_chat` |
| `config_read` | key globs | `config_get` |
| `config_write` | `true` | `config_set` |
| `system_info` | `true` or key list | `info` |

The plugin's own package directory is always readable and writable; you never
declare it. Declaring nothing means the plugin can touch nothing outside its
package.

`tier` `mandatory` (built-in) and `system-default` (bundled) skip the
registration gate; only third-party tiers are gated.

## Backend surfaces (`PluginContext`)

Every `register()` returns an undo closure; the host drains them on
deactivation. A missing capability degrades to a no-op, never a crash.

| Attribute | What you can do |
|---|---|
| `tools` | register `EncreTool` instances |
| `backends` | register LLM backend classes |
| `loop` | intercept turn phases |
| `events` | subscribe/emit harness events |
| `permissions` | register permission policies |
| `commands` | register slash commands |
| `sub_agents` | register sub-agent definitions |
| `templates` | register prompt templates |
| `context_providers` | inject context into the turn |
| `ui_providers` | contribute renderer surfaces |
| `ui_contributions` | declarative theme/JS/slot contributions |
| `gateway_adapters` | register IM adapters |
| `memory_stores` | register memory backends |
| `ws_handlers` | handle custom client WS message types |
| `http_routes` | serve custom HTTP routes |
| `lifecycle` | hooks on server lifecycle events |
| `broadcast` | push a frame to every connected frontend |
| `services` | replace core providers (compaction, compiler, ...) |
| `state` | persistent per-plugin key/value |
| `resources` | gated FS / network / system / memory access |
| `logger` | `encre.plugin.<name>` logger |
| `data_dir` | `<data>/plugins/<name>` writable directory |

### Reaching the frontend

Two channels, both live:

- **Pull / request-response** — the desktop calls
  `actions.send(id, action, payload)`; the SDK sends
  `{type:"plugin_ui_action", plugin, action, payload}`; the server routes it
  by the `plugin` field to the handler registered under the exact message
  type `"plugin_ui_action"`:

  ```python
  context.ws_handlers.register("plugin_ui_action", self._on_action)

  async def _on_action(self, action: str, payload: dict) -> dict:
      return {"ok": True, "data": {"action": action}}
  ```

  The handler's return value is sent back as:

  ```json
  {"type": "plugin_ui_result", "kind": "...", "plugin": "...",
   "action": "...", "request_id": "...", "ok": true, "data": {...}}
  ```

  A returned dict's `ok` key becomes the frame's `ok`; `data` (or the
  remaining keys) becomes `data`. Returning `None` sends nothing.

  Frontend side: `actions.send` is fire-and-forget, while
  `request(kind, action, payload)` returns a Promise resolved by the matching
  `request_id` — use it to load persisted state when the UI mounts.

- **Push** — unsolicited server→client frames:

  ```python
  await context.broadcast.send("plugin_ea-tool-demo_event", {"ready": True})
  ```

### Serving HTTP

```python
def handler(path: str, headers: dict[str, str]) -> tuple[int, bytes]:
    return 200, b'{"ok": true}'

context.http_routes.register("GET", "/plugins/demo/status", handler)
```

The host calls `handler(path, request_headers)`; return `(status, body)`.

## Capability seams (`context.services`)

The loop resolves its swappable collaborators through a named service
registry instead of constructing them inline. Replacing a provider takes
effect immediately on every consumer, because consumers hold a live
reference rather than the object itself. Declare `loop:intercept` (or `*`)
in the manifest.

| Seam | Consumer | What a provider must implement |
|---|---|---|
| `compact.engine` | compaction phases, model phase, recovery | `sanitize`, `should_compact`, `should_microcompact`, `should_precompute`, `precompute_summary`, `microcompact`, `compact` |
| `compact.pipeline` | pre-model / post-tool compaction | `run`, `cache_edits_stage` |
| `context.compiler` | prompt phase | `compile` |
| `prompt.builder` | prompt phase | the `EncrePromptTemplate` surface |
| `rollback.git` | write checkpoints | the `EncreRollbackGit` surface |

```python
def _my_summarizer(messages, *args, **kwargs):
    ...  # your compression strategy
    return compressed_messages

class BetterCompactionPlugin(EncrePlugin):
    def on_activate(self, context):
        engine = context.services.resolve("compact.engine")
        context.services.register("compact.engine", MyCompactEngine(engine))
        context.logger.info("seams: %s", context.services.names())
```

`register()` records an undo, so deactivation restores the previous
provider. `resolve()` reads the current provider; `names()` lists every
seam the running loop offers.

## Facade submodules

All of these are re-exported at `encre.pluginapi` as well.

| Module | Highlights |
|---|---|
| `runtime` | loop/workspace/progress/probe helpers, `_resolve_loop` |
| `tools` | `EncreTool`, `build_tool`, `dumps`, `guard_tool_path`, `get_progress_emitter` |
| `ui` | `card`, `rows`, `ToolUi`, `ui_dict`, `CARD_*`, `BODY_*`, `RESULT_*` |
| `process` | `BackgroundShellManager`, `TerminalSessionManager`, `run_oneshot`, `create_subprocess_run` |
| `encoding` | `decode_bytes`, `encode_text`, `get_windows_acp` |
| `system` | env/config helpers, `get_data_dir`, `get_log_dir`, `env_*` |
| `device` | hardware/network/display/battery info providers |
| `web` | SSRF guard, search, browser sessions, CDP helpers |
| `media` | audio/image/video/document caching, MIME sniffing, OCR |
| `memory` | memory layers, consolidation, recall, embeddings |
| `native_glob` | Rust-backed `glob` / `grep` / SIMD search |
| `orchestration` | delegation, swarm, task planner, DAG executor |
| `plugin_manage` | agent/skill specs, package install/uninstall |
| `gateway` | `BasePlatformAdapter`, `SendResult`, `MessageEvent`, `PlatformRegistry`, `Platform`, `PlatformConfig`, pairing, Slack/WhatsApp helpers |

## UI mounting — two different surfaces

Pick the surface that matches the outcome; they are not interchangeable.

### Full panel: `context.ui_providers.register(...)`

```python
context.ui_providers.register({
    "name": "pomodoro-panel",
    "title": "Pomodoro",
    "entry_point": "ui/panel.html",   # HTML, not JS
    "mount_point": "sidebar",         # sidebar | panel | chat-overlay | settings | search | agents
})
```

The renderer mounts each provider into its `mount_point` container inside a
sandboxed iframe. `entry_point` is resolved against the plugin's UI root: the
`<module>/ui/` directory that `encre-plugin init` scaffolds (the wheel ships it
as package data), or a top-level `<pkg>/ui/` for packages that keep the bundle
outside the module. `sidebar` resolves to the reserved plugin slot at the bottom
of the sidebar (a capped-height panel with its own scroll); `panel` and
`chat-overlay` resolve to the chat view. Inside that iframe the host injects
`window.encre`; send backend actions with:

```js
window.encre.post("action", {
  kind: "sidebar",
  action: "start",
  payload: { minutes: 25 },
  requestId: "req-1",
});
```

### Slot injection: `ui_contributions` + `setSlot`

A `js_module` contribution loads a worker module that can decorate existing
first-party slots:

```python
contributes={"ui_contributions": [
    {"kind": "js_module", "spec": {"path": "ui/plugin.js"}},
]}
```

```ts
definePluginUi({ render: () => `...` });
setSlot("assist.board", `<div class="ea-ui-card">...</div>`);
```

Slots are `assist.board`, `session.row`, `model.provider-row`, `market.card`,
`market.detail`, `chat.tool.card`. Contribution kinds are `theme`, `settings`,
`context_menu`, `search_mode`, `ui_override`, `js_module`.

## Frontend kit

The same vendored package ships the TypeScript SDK (`index.js`,
`index.d.ts`) documented in the parent `README.md`: `definePluginUi`, `ui.*`,
`render`, `setSlot`, `call`, `actions.send`, and the full `ea-ui-*` contract.

## Build & verify

```sh
encre-plugin build      # bundles ui/src/index.ts -> ui/plugin.js, validates
encre-plugin verify     # import-root + contract + manifest checks
encre-plugin publish    # twine upload
```

`encre-plugin init` scaffolds `plugin.py`, `ui/src/index.ts`, and vendors this
kit under `ui/vendor/encre-plugin-ui-sdk/`.
