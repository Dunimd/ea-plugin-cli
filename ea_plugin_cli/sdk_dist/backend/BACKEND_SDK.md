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
`provides_ui`, `provides_memory`, `provides_connectors`,
`provides_agent`, `contributes`, `tools_meta`, `danger_levels`,
`ui_permissions`, `resources`, `resource_limits`, `transport`
(`local` / `process` / `remote`), `endpoint`, `hidden`, `requires_bins`,
`binaries`, `bootstrap`, `bin_probes`, `env`, `auth`.

### Environment provisioning (`bootstrap`, `binaries`, `bin_probes`)

`manifest.bootstrap` is the plugin's declarative environment-initialisation
step list; installing a CLI is one case. Each step may declare `when`
(`"bin_missing:<bin>"` or `"always"`, default `"always"`), `command` (argv
list or string), optional `platforms` (`win32` / `darwin` / `linux`) and
`timeout`. Steps with `when: "always"` run on activation even when the package
declares no `requires_bins`, so a plugin can prepare any cloud/local
environment it needs; only trusted tiers (`mandatory` / `system-default`)
execute them, and execution is scheduled off the activation path.

`manifest.bin_probes` customises how the desktop probes a required CLI's
version for display: map a bin name to a command string, argv list, or
`{"command": [...], "pattern": "regex"}`. `{bin}` (or a leading bare bin
name) resolves to the detected executable; the pattern's first capture group
is shown as the version, otherwise the default `<resolved> --version` probe
parses the first version-like token.

### Authentication (`manifest.auth`)

`manifest.auth` declares a plugin's login / credential contract once; the
host stores the submitted copy encrypted (`plugin_config/<plugin>/auth`),
materialises it through the declared CLI commands, and exposes only masked
status to the desktop:

```python
auth = {
    "kind": "cli",                  # cli | token | connector | mcp
    "title": "GitHub",
    "description": "Sign in so the gh CLI can access your account.",
    "fields": [
        {
            "key": "token",
            "label": "Personal Access Token",
            "type": "password",     # text | password (secret defaults to True)
            "required": True,
            "placeholder": "ghp_…",
            "env": "GH_TOKEN",      # optional direct env mapping for this field
        },
    ],
    "env": {"GH_TOKEN": "{token}"},  # optional template map: ENV -> "{field}"
    "status": {                      # optional live login probe
        "command": ["gh", "auth", "status"],
        "timeout": 5,
        "ok_codes": [0],
        "account_pattern": r"Logged in to .* account (\\S+)",
    },
    "apply": [                       # optional: write creds into the CLI profile
        {"command": ["gh", "auth", "login", "--with-token"], "input": "{token}\\n"},
    ],
    "logout": [                      # optional: remove the CLI profile entry
        {"command": ["gh", "auth", "logout", "--hostname", "github.com"]},
    ],
    # For connector-backed auth instead of fields/apply:
    # "connector": {"kind": "mcp", "name": "github-mcp"},
}
```

- `fields` are rendered by the shared config dialog. Secret fields
  (`type == "password"` or `secret: true`) are never returned — snapshots
  report only `has_value`; non-secret fields carry their saved `value`.
- Saving (`plugin_auth_save`) merges submitted fields (omit / send `null` to
  keep, blank secret keeps the existing value), validates `required`, runs
  `apply` steps for trusted tiers, then writes the encrypted Encre copy. The
  copy is authoritative: editing it overwrites the CLI's own profile, and
  activation re-applies it after environment provisioning.
- `env` / field `env` values are injected into the matching CLI process only
  when the plugin's effective `resources.environment` grant also allows that
  variable name.
- `status` is probed live with the saved credentials in env (cached 60s);
  `plugin_auth_get` (with optional `refresh: true`) returns the masked
  status. No probe means `authenticated == configured`.
- `connector`-kind auth delegates to the named MCP/IM connector's config
  surface; `authenticated` is `null` and `configured` is `false`.
- Wire frames: client `plugin_auth_get` / `plugin_auth_save` /
  `plugin_auth_clear`; server `plugin_auth_loaded` / `plugin_auth_saved` /
  `plugin_auth_cleared` (payload `name`, `status`) and `plugin_auth_error`
  (`name`, `message`). Successful save/clear also broadcasts `plugin_changed`.
- `apply` / `logout` run only for trusted tiers (`mandatory` /
  `system-default`); user-tier packages still get encrypted storage and
  declared env injection.

Connector contributions (`provides_connectors` entries, both `im` and `mcp` subtypes) share the unified `connectors:register` permission; each descriptor keeps its `kind`.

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
| `context.gateway_adapters.register` (IM connector runtime) / connector contributions | `connectors:register` |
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
| `process_spawn` | program stems, `prefix*`, `*` | `spawn`, `subprocess`, plugin CLI launch |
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

Only `tier` `mandatory` (hardcoded runtime built-ins) is exempt from the
registration gate; bundled `system-default` packages declare their tokens like
everyone else.

### Sandboxed CLI tools (`requires_bins`)

A CLI-backed package declares the external executable in `requires_bins` and
the executable's real capabilities under `resources`. When the terminal tool
runs a command whose leading program matches that `requires_bins` entry, the
host maps the package's effective grants into the single Rust OS sandbox entry
(`SandboxSession.spawn_confined` with `grants_json` / `limits_json`) and the
CLI runs inside that confinement. Plugin worker processes use the same native
entry with `SandboxPolicy::plugin_with_grants`, so process spawning, network,
file roots and environment allowlists are enforced identically for CLIs,
workers and the in-process guard:

- `network` / `network_listen`: outbound / inbound network. The OS sandbox
  enforces this all-or-nothing (domain lists are declarative metadata; there is
  no per-domain filter without a proxy).
- `file_read` / `file_write`: concrete path globs widened beyond the
  workspace; wildcard-first patterns (`**`) are ignored by the OS grant — use
  real directories such as `~/.config/gh/**`.
- `environment`: secret-shaped variables (`*TOKEN*`, `*KEY*`, ...) survive the
  child's secret scrub only when listed here.
- `env` (manifest-level defaults): for trusted tiers (`mandatory` /
  `system-default`) the host injects these variables into matching CLI
  terminal commands (for example GitHub declares `GH_PROMPT_DISABLED=1`), in
  both the foreground terminal, background shells, and `run_oneshot` fallback.
  User-tier packages cannot inject env defaults into host CLI commands.
- `process_spawn`: required for the CLI to be governed. Its whitelist is
  match-checked against the command's program; a missing or disabled
  `process_spawn` grant refuses the command before any process is spawned.

Every capability row on the plugin detail page is a real user switch
(`plugin_configure` frame, persisted in `<data_dir>/plugins/state/options.json`):
disabling `resource/<key>` drops that grant from the CLI sandbox and from the
restart-time worker engine push; disabling `surface/<token>` gates that
surface in `surface_permitted`. Toggling `process_spawn` off blocks the CLI
outright, and a matching package that does not declare `process_spawn` is
also refused before any process is spawned (every CLI-backed package must
declare it).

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
| `data_dir` | `<data>/plugin_data/<name>` writable directory (private per plugin) |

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
| `runtime` | loop/workspace/progress/probe helpers, `get_network_policy`, `record_permission_decision` |
| `tools` | `EncreTool`, `build_tool`, `dumps`, `guard_tool_path`, `get_progress_emitter` |
| `ui` | `card`, `rows`, `ToolUi`, `ui_dict`, `CARD_*`, `BODY_*`, `RESULT_*` |
| `process` | `BackgroundShellManager`, `TerminalSessionManager`, `run_oneshot`, `create_subprocess_run`, `spawn_confined(...)`, `spawn_confined_shell(...)`, `discover_shells`, `default_shell_name`, `default_shell_path`, `resolve_shell`, `shell_available`, `shell_executable`, `shell_launch_argv`, `shell_one_shot_argv`, `list_processes`, `terminate_process_tree` |
| `encoding` | `decode_bytes`, `encode_text`, `get_windows_acp` |
| `system` | env/config helpers, `get_data_dir`, `get_log_dir`, `env_*`, `windows_hide_flags` |
| `device` | hardware/network/display/battery info providers |
| `web` | SSRF guard, search, browser sessions, CDP helpers |
| `media` | audio/image/video/document caching, MIME sniffing, OCR |
| `memory` | memory layers, consolidation, recall, embeddings |
| `native_glob` | Rust-backed `glob` / `grep` / SIMD search |
| `orchestration` | delegation, team, task planner, DAG executor; active-session sub-agent SDK entries: `submit_delegation`, `spawn_background_sub_agent`, `list_sub_agents`, `get_sub_agent_depth`, `get_parent_cache_context`, `create_sub_agent_task_divider` |
| `plugin_manage` | agent/skill specs, package install/uninstall |
| `gateway` | `BasePlatformAdapter`, `SendResult`, `MessageEvent`, `PlatformRegistry`, `Platform`, `PlatformConfig`, pairing, Slack/WhatsApp helpers; unified connector push: `list_connectors`, `deliver_to_connectors` |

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
sandboxed iframe (opaque origin, `sandbox="allow-scripts"`, CSP
`default-src 'none'; connect-src 'none'; form-action 'none'` — plugin JS/TS
logic runs normally, but direct network/backend/storage access is blocked). `entry_point` is resolved against the plugin's UI root: the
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

A `js_module` contribution loads a sandboxed frontend module (CSP-locked
frame, no direct network/host access) that can decorate existing first-party
slots:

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

### Compile-time frontend checks

The SDK ships a standalone checker (`encre-plugin-check`, `sdk/check.mjs`) that
runs the TypeScript compiler when `ui/tsconfig.json` exists and then scans the
sources against the live UI contract:

```sh
node sdk/check.mjs ./my-plugin            # worker modules (default)
node sdk/check.mjs ./my-plugin --iframe   # iframe provider sources
node sdk/check.mjs ./my-plugin --json     # machine-readable diagnostics
```

Every diagnostic reports `file:line:column`, a stable code and a fix hint:
unknown `ea-ui-*` classes (nearest alias suggested), unknown EA-UI RPC names,
worker-only RPCs used from iframe code, unknown slot ids, markup the sanitizer
strips (`<script>`, `on*`, external URLs, CSS `url()`), and direct
network/host/storage APIs the sandbox blocks (`fetch`, XHR, WebSocket,
`window.parent`, `localStorage`, ...). Exit code 1 on errors, so a build
pipeline can run it before producing a wheel.

### Filesystem facade

Plugins must not call `open`/`os.replace`/`tempfile` directly; use the facade:

```python
from encre.pluginapi import fs

fs.atomic_write("notes.json", payload_bytes)      # temp + fsync + rename, all OSes
fs.write_text("cache/state.txt", "ok")            # confined write
with fs.file_lock("notes.json"):                  # cross-process lock (msvcrt/fcntl)
    ...
```

The facade exposes `atomic_write`, `write_text`, `read_text`, `read_bytes`,
`iter_bytes`, `open_append`, `write_exclusive`, `rename`, `temp_file`,
`temp_dir`, `copy_file`, `copy_tree`, `remove_tree`, `makedirs`,
`ensure_private_dir`, `list_dir`, `remove`, `exists`, `file_lock` — one
implementation shared with the harness on Windows, macOS and Linux.
