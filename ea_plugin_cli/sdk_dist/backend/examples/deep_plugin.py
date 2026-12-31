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

from __future__ import annotations

__doc__ = """Reference plugin wiring every backend and frontend surface.

Copy this file into a real plugin package and trim what you do not need.  It
imports only from ``encre.pluginapi`` (the frozen SDK) and demonstrates:

* a tool registered at activation time,
* a slash command,
* the ``plugin_ui_action`` request/response channel back to the desktop UI,
* a ``broadcast`` push to every connected client,
* a custom HTTP route,
* lifecycle hooks, persistent state, logging and a per-plugin data directory.
"""


from typing import Any, ClassVar

from encre.pluginapi import EncrePlugin, EncreTool, PluginManifest

_CONTEXT: Any = None


def _note_path() -> Any:
    """Return the sticky-note file inside the plugin's own data directory."""
    return _CONTEXT.data_dir / "note.txt"


class StickyNoteTool(EncreTool):
    """Persist a short note across sessions."""

    name = "ea_demo_sticky_note"
    description = "Read or replace the demo plugin's sticky note."
    input_schema: ClassVar[dict[str, Any]] = {
        "type": "object",
        "properties": {
            "action": {"type": "string", "enum": ["read", "write"], "default": "read"},
            "text": {"type": "string", "description": "New note text when action=write"},
        },
        "required": ["action"],
    }
    category = "general"

    async def execute(self, action: str = "read", text: str = "", **_: Any) -> str:
        """Read or write the note and return a human-readable result."""
        path = _note_path()
        if action == "write":
            path.write_text(text, encoding="utf-8")
            return f"Saved {len(text)} characters."
        return path.read_text(encoding="utf-8") if path.exists() else "(empty)"


class DeepDemoPlugin(EncrePlugin):
    """Minimal plugin that reaches both backend and frontend surfaces."""

    manifest = PluginManifest(
        name="ea-tool-deep-demo",
        version="0.1.0",
        display_name="Deep Demo",
        description="Reference plugin wiring every plugin surface.",
        icon="",
        author="Dunimd",
        license="Apache-2.0",
        tags=["example", "reference"],
        tier="user",
        engines={"encre": ">=0.5.1"},
        permissions=[
            "tools:register",
            "commands:register",
            "ws:register",
            "http:register",
            "lifecycle:register",
        ],
        # Nothing here: the tool only touches ``context.data_dir``, which is
        # granted implicitly.  Reaching anything else needs a ``resources``
        # entry (``file_read``, ``network``, ``process_spawn``, ...).
        provides_tools=["ea_demo_sticky_note"],
        ui_permissions={"tool_meta": True},
    )

    def on_activate(self, context: Any = None) -> None:
        """Wire every surface; each register returns an undo closure."""
        global _CONTEXT
        if context is None:
            return
        _CONTEXT = context
        context.data_dir.mkdir(parents=True, exist_ok=True)

        context.tools.register(StickyNoteTool())

        context.commands.register(
            {
                "name": "demo-note",
                "description": "Read or write the demo sticky note.",
                "handler": self._on_command,
            }
        )

        # Desktop request/response: actions.send("ea-tool-deep-demo", action, payload).
        context.ws_handlers.register("plugin_ui_action", self._on_ui_action)

        context.http_routes.register("GET", "/plugins/ea-tool-deep-demo/status", self._on_http)

        context.lifecycle.register("shutdown", self._on_shutdown)

        context.logger.info("Deep demo plugin activated; data dir=%s", context.data_dir)

    def on_deactivate(self) -> None:
        """The host drains registered undos; nothing else to release here."""
        if _CONTEXT is not None:
            _CONTEXT.logger.info("Deep demo plugin deactivated")

    async def _on_command(self, _args: str, **_: Any) -> str:
        """Slash-command entry point."""
        path = _note_path()
        note = path.read_text(encoding="utf-8") if path.exists() else "(empty)"
        return f"Deep demo note: {note}"

    async def _on_ui_action(self, action: str, _payload: dict[str, Any]) -> dict[str, Any]:
        """Handle ``plugin_ui_action`` frames addressed to this plugin.

        The returned dict becomes a ``plugin_ui_result`` frame; ``ok`` sets
        the status and the remaining keys become ``data``.
        """
        if action == "refresh":
            path = _note_path()
            note = path.read_text(encoding="utf-8") if path.exists() else ""
            # Push an unsolicited frame to every connected desktop.
            await _CONTEXT.broadcast.send("plugin_ea-tool-deep-demo_refreshed", {"note": note})
            return {"ok": True, "data": {"note": note}}
        if action == "count":
            _CONTEXT.state.set("count", int(_CONTEXT.state.get("count", 0)) + 1)
            return {"ok": True, "data": {"count": _CONTEXT.state.get("count")}}
        return {"ok": False, "data": {"error": f"unknown action: {action}"}}

    def _on_http(self, path: str, _headers: dict[str, str]) -> tuple[int, bytes]:
        """Serve the plugin's status over HTTP."""
        count = _CONTEXT.state.get("count", 0) if _CONTEXT is not None else 0
        body = f'{{"plugin":"ea-tool-deep-demo","count":{count},"path":"{path}"}}'
        return 200, body.encode("utf-8")

    async def _on_shutdown(self, **_: Any) -> None:
        """Lifecycle hook fired while the server tears down."""
        if _CONTEXT is not None:
            _CONTEXT.logger.info("server shutting down")


def create_plugin() -> DeepDemoPlugin:
    """Entry point referenced by ``[project.entry-points."ea.plugins"]``."""
    return DeepDemoPlugin()
