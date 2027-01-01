# Copyright © 2025-2026 Wenze Wei. All Rights Reserved.
#
# This file is part of Encre Agent.
# The Encre Agent project belongs to the Dunimd Team.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# You may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
#
# DISCLAIMER: Users must comply with applicable AI regulations.
# Non-compliance may result in service termination or legal liability.

"""Type stubs for ``encre.pluginapi`` — the only import root a plugin may use.

Drop this file next to your plugin sources (or point your IDE at it) to get
completion for the frozen plugin API.  It mirrors the runtime contract in
``harness/encre/pluginapi/``; ``BACKEND_SDK.md`` is the prose reference and
``examples/deep_plugin.py`` wires every surface end to end.

Facade submodules (``encre.pluginapi.runtime``, ``.tools``, ``.ui``,
``.gateway``, ...) are resolved lazily at runtime; their symbol tables are
listed in ``BACKEND_SDK.md`` instead of being duplicated here.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Iterable, Iterator
from enum import Enum
from os import PathLike
from pathlib import Path
from typing import Any

#: Undo closure returned by every ``register`` call.
_UNDO = Callable[[], None]

class PluginSource(Enum):
    BUNDLED: str
    MANDATORY: str
    INSTALLED: str
    PROJECT: str
    USER: str

class PluginKind(Enum):
    SKILL: str
    CONNECTOR: str
    TOOL: str
    CORE: str

class PluginState(Enum):
    DISCOVERED: str
    ACTIVATED: str
    FAILED: str
    LAZY: str
    PENDING: str

class _CliGrantDecision:
    plugin: str
    program: str
    grants: dict[str, Any] | None
    allowed: bool
    reason: str
    env: dict[str, str]

def resolve_cli_grants(command: str) -> _CliGrantDecision | None: ...

class CliReadiness:
    plugin: str
    display_name: str
    required_bins: list[str]
    installed_bins: list[str]
    missing_bins: list[str]
    installable_bins: list[str]
    auth_declared: bool
    authenticated: bool | None
    auth_status: dict[str, Any]
    stage: str
    ready: bool
    message: str
    install_errors: list[str]
    def public_payload(self) -> dict[str, Any]: ...

async def ensure_cli_ready_for_plugin(plugin_name: str, **kwargs: Any) -> CliReadiness | None: ...
async def ensure_cli_ready_for_skill(skill_name: str, **kwargs: Any) -> CliReadiness | None: ...

class ConnectorKind(Enum):
    IM: str
    MCP: str

def connector_entry(kind: ConnectorKind | str, name: str, **fields: Any) -> dict[str, Any]: ...

class PluginManifest:
    """Declarative plugin metadata (``[tool.ea]`` or a class attribute)."""

    name: str
    version: str
    description: str
    display_name: str
    icon: str
    author: str
    license: str
    tags: list[str]
    source: PluginSource
    tier: str
    dependencies: list[str]
    engines: dict[str, str]
    activation: str
    activation_events: list[str]
    permissions: list[str]
    homepage: str
    email: str
    repository: str
    docs: str
    provides_tools: list[str]
    provides_skills: list[str]
    provides_hooks: list[Any]
    provides_backends: list[str]
    contributes: dict[str, Any]
    transport: str
    allow_local: bool
    endpoint: str
    resource_limits: dict[str, Any]
    integrity: str
    factory: str
    pkg_dir: str
    provides_context: list[str]
    provides_ui: list[str]
    provides_memory: list[str]
    provides_connectors: list[dict[str, Any]]
    provides_agent: list[dict[str, Any]]
    tools_meta: list[dict[str, Any]]
    danger_levels: dict[str, str]
    resources: dict[str, Any]
    ui_permissions: dict[str, Any]
    requires_bins: list[str]
    binaries: list[dict[str, Any]]
    bootstrap: list[dict[str, Any]]
    bin_probes: dict[str, Any]
    env: dict[str, str]
    auth: dict[str, Any]
    hidden: bool

    def __init__(
        self,
        name: str = ...,
        version: str = ...,
        *,
        description: str = ...,
        display_name: str = ...,
        icon: str = ...,
        author: str = ...,
        license: str = ...,
        tags: list[str] | None = ...,
        tier: str = ...,
        dependencies: list[str] | None = ...,
        engines: dict[str, str] | None = ...,
        activation: str = ...,
        activation_events: list[str] | None = ...,
        permissions: list[str] | None = ...,
        homepage: str = ...,
        email: str = ...,
        repository: str = ...,
        docs: str = ...,
        provides_tools: list[str] | None = ...,
        provides_skills: list[str] | None = ...,
        provides_hooks: list[Any] | None = ...,
        provides_backends: list[str] | None = ...,
        contributes: dict[str, Any] | None = ...,
        transport: str = ...,
        allow_local: bool = ...,
        endpoint: str = ...,
        resource_limits: dict[str, Any] | None = ...,
        integrity: str = ...,
        factory: str = ...,
        pkg_dir: str = ...,
        provides_context: list[str] | None = ...,
        provides_ui: list[str] | None = ...,
        provides_memory: list[str] | None = ...,
        provides_connectors: list[dict[str, Any]] | None = ...,
        provides_agent: list[dict[str, Any]] | None = ...,
        tools_meta: list[dict[str, Any]] | None = ...,
        danger_levels: dict[str, str] | None = ...,
        resources: dict[str, Any] | None = ...,
        ui_permissions: dict[str, Any] | None = ...,
        requires_bins: list[str] | None = ...,
        binaries: list[dict[str, Any]] | None = ...,
        bootstrap: list[dict[str, Any]] | None = ...,
        bin_probes: dict[str, Any] | None = ...,
        env: dict[str, str] | None = ...,
        auth: dict[str, Any] | None = ...,
        hidden: bool = ...,
    ) -> None: ...

class _ToolsApi:
    def register(self, tool: Any) -> _UNDO: ...

class _BackendsApi:
    def register(self, name: str, backend_class: type) -> _UNDO: ...

class _LoopApi:
    def intercept(
        self,
        phase: str,
        handler: Callable[..., Any],
        *,
        priority: int = ...,
        timeout: float = ...,
    ) -> _UNDO: ...

class _EventsApi:
    def subscribe(self, event_type: str, handler: Callable[..., Any]) -> _UNDO: ...
    def emit(self, event_type: str, payload: dict[str, Any] | None = ...) -> None: ...

class _PermissionsApi:
    def register(self, policy: Any) -> _UNDO: ...

class _CommandsApi:
    def register(self, command: dict[str, Any]) -> _UNDO: ...

class _SubAgentsApi:
    def register(self, definition: Any) -> _UNDO: ...

class _TemplatesApi:
    def register(self, template: Any) -> _UNDO: ...

class _ContextProvidersApi:
    def register(self, provider: Any) -> _UNDO: ...

class _UIProvidersApi:
    def register(self, provider: Any) -> _UNDO: ...

class _UIContributionsApi:
    def register(self, contribution: dict[str, Any]) -> _UNDO: ...

class _GatewayAdaptersApi:
    def register(self, spec: Any) -> _UNDO: ...

class _MemoryStoresApi:
    def register(self, store: Any) -> _UNDO: ...

class _WSHandlersApi:
    def register(
        self,
        message_type: str,
        handler: Callable[[str, dict[str, Any]], Any | Awaitable[Any]],
    ) -> _UNDO: ...

class _HTTPRoutesApi:
    def register(
        self,
        method: str,
        path: str,
        handler: Callable[[str, dict[str, str]], Any | Awaitable[Any]],
    ) -> _UNDO: ...

class _LifecycleApi:
    def register(self, event: str, handler: Callable[..., Any]) -> _UNDO: ...

class _BroadcastApi:
    async def send(self, event_type: str, payload: dict[str, Any] | None = ...) -> None: ...

class ServiceRegistry:
    """Named capability seams of the running loop."""

    def register(self, name: str, provider: Any, *, builtin: bool = ...) -> Any: ...
    def resolve(self, name: str, default: Any = ...) -> Any: ...
    def require(self, name: str) -> Any: ...
    def has(self, name: str) -> bool: ...
    def names(self) -> list[str]: ...
    def builtin_names(self) -> list[str]: ...
    def snapshot(self) -> dict[str, Any]: ...
    def ref(self, name: str) -> ServiceRef: ...
    def replace(self, name: str, provider: Any) -> Callable[[], None]: ...
    def subscribe(self, listener: Callable[[str, Any], None]) -> Callable[[], None]: ...

class ServiceRef:
    """Live reference that always resolves to the current provider."""

    service_name: str
    def target(self) -> Any: ...

#: Built-in seam names registered by the loop at wiring time.
SEAMS: tuple[str, ...]

class _ServicesApi:
    def register(self, name: str, provider: Any) -> _UNDO: ...
    def resolve(self, name: str) -> Any: ...
    def names(self) -> list[str]: ...

class _StateApi:
    def get(self, key: str, default: Any = ...) -> Any: ...
    def set(self, key: str, value: Any) -> None: ...
    def delete(self, key: str) -> None: ...
    def clear(self) -> None: ...
    def keys(self) -> list[str]: ...
    def snapshot(self) -> dict[str, Any]: ...

class _ResourceApi:
    """Engine-gated access to everything outside the plugin package.

    Every method calls into the Rust engine, which answers from the manifest's
    ``resources`` grants.  A call that is not covered raises ``PermissionError``
    — the grants are binding, not advisory.  The plugin's own package directory
    is always granted for read and write.
    """

    async def fetch(
        self,
        url: str,
        *,
        method: str = ...,
        headers: dict[str, str] | None = ...,
        json: Any = ...,
        timeout: float = ...,
    ) -> dict[str, Any]:
        """``network`` grant.  Returns ``{"status", "headers", "text"}``.

        Redirects are not followed: each hop is a new host and must match the
        grant on its own.
        """

    def read_text(self, path: str, *, encoding: str = ...) -> str:
        """``file_read`` grant."""

    def write_text(self, path: str, text: str, *, encoding: str = ...) -> None:
        """``file_write`` grant."""

    def info(self, key: str) -> str:
        """``system_info`` grant: platform, machine, python, os, hostname."""

    def check(self, kind: str, target: str) -> bool:
        """Ask the engine without raising; returns whether the grant allows it."""

    def env(self, name: str) -> str:
        """``environment`` grant.  Secret-shaped names are always refused."""

    def spawn(self, program: str, *args: str, timeout: float = ...) -> dict[str, Any]:
        """``process_spawn`` grant.  Returns ``{"code", "stdout", "stderr", "timed_out"}``."""

    async def listen(self, host: str, port: int, handler: Any) -> Any:
        """``network_listen`` grant."""

    def clipboard_read(self) -> str:
        """``clipboard`` grant (read)."""

    def clipboard_write(self, text: str) -> None:
        """``clipboard`` grant (write)."""

    def screenshot(self, monitor: int = ...) -> bytes:
        """``screen`` grant."""

    def memory_read(self, section: str = ...) -> str:
        """``memory_read`` grant."""

    def memory_write(self, section: str, content: str) -> None:
        """``memory_write`` grant."""

    def session_history(self) -> list[dict[str, Any]]:
        """``session_read`` grant."""

    def config_get(self, key: str) -> Any:
        """``config_read`` grant (key globs)."""

    def config_set(self, key: str, value: Any) -> None:
        """``config_write`` grant."""

    def device_permission_allowed(self, category: str) -> bool: ...

    def device_permission_snapshot(self) -> dict[str, Any]: ...

    def plugin_config_get(self, key: str) -> Any:
        """This plugin's own configuration; always allowed."""

    def plugin_config_set(self, key: str, value: Any) -> None: ...

    async def llm_chat(
        self,
        messages: list[dict[str, Any]],
        *,
        max_tokens: int | None = ...,
        system: str | None = ...,
    ) -> str:
        """``llm_call`` grant.  OpenAI-format messages, returns assistant text."""

class PluginContext:
    """Per-plugin API surface handed to ``EncrePlugin.on_activate``."""

    plugin_name: str
    tools: _ToolsApi
    backends: _BackendsApi
    loop: _LoopApi
    events: _EventsApi
    permissions: _PermissionsApi
    commands: _CommandsApi
    sub_agents: _SubAgentsApi
    templates: _TemplatesApi
    context_providers: _ContextProvidersApi
    ui_providers: _UIProvidersApi
    ui_contributions: _UIContributionsApi
    gateway_adapters: _GatewayAdaptersApi
    memory_stores: _MemoryStoresApi
    watch_providers: _WatchProvidersApi
    ws_handlers: _WSHandlersApi
    http_routes: _HTTPRoutesApi
    lifecycle: _LifecycleApi
    broadcast: _BroadcastApi
    services: _ServicesApi
    state: _StateApi
    resources: _ResourceApi
    #: Namespaced logger (``encre.plugin.<name>``).
    logger: Any
    #: Per-plugin writable directory under ``<data>/plugin_data/<name>``.
    data_dir: Path

    def __init__(
        self,
        plugin_name: str,
        *,
        undo_sink: Callable[[str, _UNDO], None] | None = ...,
        manifest: Any = ...,
        **kwargs: Any,
    ) -> None: ...
    def record_undo(self, undo: _UNDO) -> _UNDO: ...
    def drain_undos(self) -> list[_UNDO]: ...

class _FsApi:
    """``encre.pluginapi.fs`` facade — confined filesystem primitives.

    Exact mirror of ``harness/encre/pluginapi/fs.py`` ``_EXPORTS`` (verified
    by ``test_pluginapi_pyi_parity.py``).  Atomic-write / lock / confine rules
    match ``encre.capabilities.fs``.
    """

    FsDenied: type[Exception]
    def atomic_write(self, path: str | PathLike, data: bytes, *, root: str | PathLike | None = ..., mkdirs: bool = ..., mode: int | None = ...) -> str: ...
    def compute_diff(self, before: str, after: str) -> str: ...
    def confine(self, path: str | PathLike, *, root: str | PathLike | None = ..., roots: Iterable[str | PathLike] | None = ...) -> str: ...
    def copy_file(self, src: str | PathLike, dst: str | PathLike, *, root: str | PathLike | None = ...) -> str: ...
    def copy_tree(self, src: str | PathLike, dst: str | PathLike, *, dirs_exist_ok: bool = ..., ignore = ..., symlinks: bool = ..., ignore_dangling_symlinks: bool = ..., root: str | PathLike | None = ...) -> str: ...
    def ensure_private_dir(self, path: str | PathLike, *, root: str | PathLike | None = ...) -> str: ...
    def exists(self, path: str | PathLike) -> bool: ...
    def file_lock(self, path: str | PathLike, *, timeout_seconds: float = ...) -> Iterator[None]: ...
    def file_size(self, path: str | PathLike) -> int: ...
    def is_dir(self, path: str | PathLike) -> bool: ...
    def is_file(self, path: str | PathLike) -> bool: ...
    def is_writable(self, path: str | PathLike, *, root: str | PathLike | None = ...) -> bool: ...
    def iter_bytes(self, path: str | PathLike, *, chunk_size: int = ...) -> Iterator[bytes]: ...
    def list_dir(self, path: str | PathLike) -> list[str]: ...
    def makedirs(self, path: str | PathLike, *, root: str | PathLike | None = ...) -> str: ...
    def move(self, src: str | PathLike, dst: str | PathLike, *, root: str | PathLike | None = ...) -> str: ...
    def open_append(self, path: str | PathLike, *, encoding: str = ..., newline: str | None = ...): ...
    def read_bytes(self, path: str | PathLike) -> bytes: ...
    def read_text(self, path: str | PathLike, encoding: str = ...) -> str: ...
    def remove(self, path: str | PathLike, *, root: str | PathLike | None = ...) -> bool: ...
    def remove_dir(self, path: str | PathLike, *, root: str | PathLike | None = ...) -> bool: ...
    def remove_tree(self, path: str | PathLike, *, ignore_errors: bool = ..., root: str | PathLike | None = ...) -> str: ...
    def rename(self, src: str | PathLike, dst: str | PathLike, *, root: str | PathLike | None = ...) -> str: ...
    def temp_dir(self, prefix: str = ..., *, directory: str | PathLike | None = ...) -> str: ...
    def temp_file(self, suffix: str = ..., prefix: str = ..., *, mode: str = ..., encoding: str | None = ..., directory: str | PathLike | None = ...): ...
    def use_roots(self, paths: Iterable[str | PathLike]) -> Iterator[tuple[str, ...]]: ...
    def writable_roots(self) -> tuple[str, ...]: ...
    def write_bytes(self, path: str | PathLike, data: bytes, *, root: str | PathLike | None = ..., mkdirs: bool = ..., mode: int | None = ...) -> str: ...
    def write_exclusive(self, path: str | PathLike, text: str, *, encoding: str = ..., mode: int = ...) -> str: ...
    def write_text(self, path: str | PathLike, text: str, *, encoding: str = ..., root: str | PathLike | None = ..., mkdirs: bool = ...) -> str: ...


#: ``from encre.pluginapi import fs`` — filesystem facade (see _FsApi).
fs: _FsApi

#: ``from encre.pluginapi import triggers`` — trigger registry / subscriptions.
triggers: Any

#: ``from encre.pluginapi import watch`` — watch provider contracts.
watch: Any

class WatchObservation:
    """One observation returned by a watch provider's ``poll``."""
    fingerprint: str
    summary: str
    state: dict[str, Any]
    def __init__(self, fingerprint: str, summary: str = ..., state: dict[str, Any] = ...) -> None: ...

class WatchProvider:
    """Base contract for a plugin-contributed watch source."""
    kind: str
    label: str
    description: str
    target_label: str
    params_schema: dict[str, Any]
    def validate(self, target: str, params: dict[str, Any]) -> None: ...
    async def poll(self, *, target: str, params: dict[str, Any], state: dict[str, Any]) -> WatchObservation: ...

class _WatchProvidersApi:
    """``context.watch_providers`` — register watch providers (declares ``watch:register``)."""
    def register(self, provider: WatchProvider) -> Callable[[], None]: ...

class EncrePlugin:
    """Plugin base class.  Override the hooks you need."""

    manifest: PluginManifest

    def get_tools(self) -> list[Any]: ...
    def get_skills(self) -> list[Any]: ...
    def get_hooks(self) -> list[tuple[str, Any]]: ...
    def get_backends(self) -> dict[str, Any]: ...
    def get_context_providers(self) -> list[Any]: ...
    def get_ui_providers(self) -> list[Any]: ...
    def get_gateway_adapters(self) -> list[Any]: ...
    def get_memory_stores(self) -> list[Any]: ...
    def get_tool_meta(self) -> list[dict[str, Any]]: ...
    def get_config_schema(self) -> dict[str, Any] | None: ...
    def validate_config(self, _config: dict[str, Any]) -> list[str]: ...
    def on_activate(self, context: PluginContext | None = ...) -> None: ...
    def on_deactivate(self) -> None: ...

class SkillPlugin(EncrePlugin):
    """Base class for declarative bundled-skill plugins."""

    manifest: PluginManifest
    name: str
    display_name: str
    icon: str
    description: str
    category: str
    requires_bins: list[str]
    bootstrap: list[dict[str, Any]]
    bin_probes: dict[str, Any]
    env: dict[str, str]
    auth: dict[str, Any]
    resources: dict[str, Any]

    def __init__(self, manifest: PluginManifest | None = ...) -> None: ...
    @classmethod
    def build_manifest(cls) -> PluginManifest: ...
    def read_skill_frontmatter(self, path: str | Path) -> dict[str, Any]: ...
    def skill_frontmatters(self) -> list[dict[str, Any]]: ...
    def register_skills(self, registry: Any) -> list[str]: ...
    def activate_skills(self, registry: Any) -> list[str]: ...
    def deactivate_skills(self, registry: Any | None = ...) -> list[str]: ...

class GatewayAdapterSpec:
    """Declarative IM adapter registration (exact mirror of contracts.gateway)."""

    name: str
    label: str
    adapter_factory: Callable[[PlatformConfig], Any]
    check_fn: Callable[[], bool]
    platform: Platform | str | None
    validate_config: Callable[[PlatformConfig], bool] | None
    required_env: list[str]
    install_hint: str
    max_message_length: int
    platform_hint: str
    emoji: str
    plugin_name: str
    ui: dict[str, Any]

    def __init__(
        self,
        name: str,
        label: str,
        adapter_factory: Callable[[PlatformConfig], Any],
        check_fn: Callable[[], bool],
        platform: Platform | str | None = ...,
        validate_config: Callable[[PlatformConfig], bool] | None = ...,
        required_env: list[str] = ...,
        install_hint: str = ...,
        max_message_length: int = ...,
        platform_hint: str = ...,
        emoji: str = ...,
        plugin_name: str = ...,
        ui: dict[str, Any] = ...,
    ) -> None: ...

class Platform(Enum):
    TELEGRAM: str
    DISCORD: str
    SLACK: str
    WECHAT: str
    ...

class PlatformConfig:
    """Configuration for one platform adapter (exact mirror of contracts.gateway)."""

    enabled: bool
    token: str
    extra: dict[str, Any]
    home_channel: Any

    def __init__(
        self,
        enabled: bool = ...,
        token: str = ...,
        extra: dict[str, Any] = ...,
        home_channel: Any = ...,
    ) -> None: ...

class PluginTransport:
    def __init__(self, *args: Any, **kwargs: Any) -> None: ...

class LocalTransport(PluginTransport):
    def __init__(self, plugin: Any) -> None: ...
class ProcessTransport(PluginTransport):
    """Out-of-process plugin transport (fail-closed isolation by default)."""

    def __init__(
        self,
        factory_target: str,
        pkg_dir: Path,
        resource_limits: dict[str, Any] | None = ...,
        resource_grants: dict[str, Any] | None = ...,
        plugin_name: str = ...,
        require_isolation: bool = True,
        allow_unisolated: bool = False,
        native_spawn_timeout: float = ...,
    ) -> None: ...
class RemoteTransport(PluginTransport):
    def __init__(
        self,
        endpoint: str,
        plugin_name: str = ...,
        auth_token: str = ...,
        timeout_s: float = ...,
    ) -> None: ...

class RemoteToolProxy:
    def __init__(self, meta: ToolMetadata, transport: PluginTransport) -> None: ...

class ToolMetadata:
    name: str
    description: str
    input_schema: dict[str, Any]
    category: str
    intents: list[str]

    def __init__(
        self,
        name: str,
        description: str,
        input_schema: dict[str, Any],
        category: str = ...,
        intents: list[str] = ...,
    ) -> None: ...

#: ``encre.pluginapi`` re-exports its facade submodules as attributes, resolved
#: lazily by the package ``__getattr__``.  They are typed loosely here because
#: the concrete surface differs per submodule; import the names you need with
#: ``from encre.pluginapi.<submodule> import ...``.
runtime: Any
encoding: Any
tools: Any
ui: Any
process: Any
system: Any
device: Any
web: Any
media: Any
memory: Any
native_glob: Any
orchestration: Any
git_policy: Any
plugin_manage: Any
gateway: Any
ssh: Any
storage: Any
skills: Any

class EncreTool:
    """Base tool contract (exact public surface of ``encre.tools.base.EncreTool``)."""

    name: str
    description: str
    input_schema: dict[str, Any]
    category: str
    intents: list[str]
    triggers: list[str]
    ui: dict[str, Any]

    def execute(self, **kwargs: Any) -> Awaitable[str]: ...
    def to_openai_format(self) -> dict[str, Any]: ...
    def to_anthropic_format(self) -> dict[str, Any]: ...
    def validate_input(self, args: dict[str, Any]) -> str | None: ...


def build_context(
    plugin_name: str,
    host: dict[str, Any] | None = ...,
    undo_sink: Callable[[str, _UNDO], None] | None = ...,
    manifest: Any = ...,
) -> PluginContext: ...
def create_transport(
    manifest: Any,
    plugin: Any = ...,
    pkg_dir: Path | None = ...,
    mode: str | None = ...,
) -> PluginTransport: ...
def load_gateway_config() -> Any: ...
def call_host_hook(name: str, *args: Any, **kwargs: Any) -> Any: ...
def build_tool(
    *,
    name: str,
    description: str,
    input_schema: dict[str, Any],
    execute: Callable[..., Any],
    intents: list[str] | None = ...,
    category: str | None = ...,
    triggers: list[str] | None = ...,
    always_available: bool | None = ...,
    max_result_size_chars: int | None = ...,
    semantic_type: str | None = ...,
    cost_level: str | None = ...,
    retryability: str | None = ...,
    safe_fallback: str | None = ...,
    source: str | None = ...,
    ui: dict[str, Any] | None = ...,
    is_concurrency_safe: Callable[[dict[str, Any]], bool] | None = ...,
    is_readonly: bool | Callable[[dict[str, Any]], bool] | None = ...,
    is_destructive: bool | Callable[[dict[str, Any]], bool] | None = ...,
    to_openai_format: Callable[..., dict[str, Any]] | None = ...,
    to_anthropic_format: Callable[..., dict[str, Any]] | None = ...,
    validate_input: Callable[[dict[str, Any]], str | None] | None = ...,
    backfill_observable_input: Callable[[dict[str, Any]], dict[str, Any]] | None = ...,
    should_defer: Callable[[dict[str, Any]], bool] | None = ...,
    get_effective_path: Callable[[dict[str, Any]], str | None] | None = ...,
) -> EncreTool: ...
def dumps(payload: Any, *, indent: int | None = ...) -> str: ...
def ui_dict(
    *,
    icon: str | None = ...,
    label: str | None = ...,
    card: str = ...,
    body: str = ...,
    hidden: bool = ...,
    prefix: bool = ...,
    result: str = ...,
    keys: tuple[str, ...] | list[str] | None = ...,
    terminal_labels: dict[str, str] | None = ...,
    hint: str | None = ...,
) -> Any: ...
def describe(registry: Any = ...) -> dict[str, Any]: ...
def manifest() -> dict[str, Any]: ...
def seams(registry: Any = ...) -> list[dict[str, Any]]: ...
def surfaces() -> list[dict[str, Any]]: ...
def symbol(name: str) -> dict[str, Any] | None: ...
def template(name: str = ..., kind: str = ...) -> dict[str, Any]: ...
def ui_contract() -> dict[str, Any]: ...
