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

from collections.abc import Awaitable, Callable
from enum import Enum
from pathlib import Path
from typing import Any

#: Undo closure returned by every ``register`` call.
_UNDO = Callable[[], None]

class PluginSource(Enum):
    INSTALLED: str
    BUILTIN: str
    USER: str
    PROJECT: str

class PluginState(Enum):
    DISCOVERED: str
    ACTIVATED: str
    DISABLED: str
    FAILED: str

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
    min_ea_version: str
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
    provides_gateways: list[str]
    provides_memory: list[str]
    provides_mcp: list[dict[str, Any]]
    provides_agent: list[dict[str, Any]]
    tools_meta: list[dict[str, Any]]
    danger_levels: dict[str, str]
    resources: dict[str, Any]
    ui_permissions: dict[str, Any]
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
        min_ea_version: str = ...,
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
        provides_gateways: list[str] | None = ...,
        provides_memory: list[str] | None = ...,
        provides_mcp: list[dict[str, Any]] | None = ...,
        provides_agent: list[dict[str, Any]] | None = ...,
        tools_meta: list[dict[str, Any]] | None = ...,
        danger_levels: dict[str, str] | None = ...,
        resources: dict[str, Any] | None = ...,
        ui_permissions: dict[str, Any] | None = ...,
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
    def net_request(self, url: str, *, method: str = ..., headers: dict[str, str] | None = ..., body: bytes | str | None = ..., timeout: float = ...) -> Any: ...
    def read_file(self, path: str, *, encoding: str = ...) -> str: ...
    def write_file(self, path: str, data: str | bytes) -> None: ...
    def list_dir(self, path: str) -> list[str]: ...
    def system_info(self, key: str) -> Any: ...
    def memory_read(self, key: str, default: Any = ...) -> Any: ...
    def memory_write(self, key: str, value: Any) -> None: ...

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
    ws_handlers: _WSHandlersApi
    http_routes: _HTTPRoutesApi
    lifecycle: _LifecycleApi
    broadcast: _BroadcastApi
    services: _ServicesApi
    state: _StateApi
    resources: _ResourceApi
    #: Namespaced logger (``encre.plugin.<name>``).
    logger: Any
    #: Per-plugin writable directory under ``<data>/plugins/<name>``.
    data_dir: Path

    def record_undo(self, undo: _UNDO) -> _UNDO: ...
    def drain_undos(self) -> list[_UNDO]: ...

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

class GatewayAdapterSpec:
    """Declarative IM adapter registration (name, factory, config keys)."""

    name: str
    factory: Any
    config: dict[str, Any]

class Platform(Enum):
    TELEGRAM: str
    DISCORD: str
    SLACK: str
    WECHAT: str
    ...

class PlatformConfig:
    """Resolved per-platform credentials/options."""

    def __init__(self, **kwargs: Any) -> None: ...
    def get(self, key: str, default: Any = ...) -> Any: ...

class PluginTransport:
    def __init__(self, *args: Any, **kwargs: Any) -> None: ...

class LocalTransport(PluginTransport): ...
class ProcessTransport(PluginTransport): ...
class RemoteTransport(PluginTransport): ...

class RemoteToolProxy:
    def __init__(self, *args: Any, **kwargs: Any) -> None: ...

class ToolMetadata:
    name: str
    description: str
    schema: dict[str, Any]

def build_context(
    plugin_name: str,
    host: dict[str, Any] | None = ...,
    undo_sink: Callable[[str, _UNDO], None] | None = ...,
    manifest: Any = ...,
) -> PluginContext: ...
def create_transport(kind: str, **kwargs: Any) -> PluginTransport: ...
def load_gateway_config(name: str) -> PlatformConfig: ...
