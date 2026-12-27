#!/usr/bin/env python3
# -*- coding: utf-8 -*-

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

"""Shared publish-time rules for the Encre Agent plugin central repository.

Pure functions over already-parsed data (pyproject dict, manifest dict,
artifact digests) so both the CLI and the registry-repo CI can import this
module without ``encre-harness`` or any plugin code being installed.
"""

import hashlib
import re
import tomllib
from datetime import UTC
from pathlib import Path
from typing import Any

#: Community prefix: what ``encre-plugin init`` scaffolds and what authors are
#: expected to use (core plugins apply to the agent base/product/desktop).
PACKAGE_PREFIX = "ea-plugin-"

#: Reserved PyPI namespaces accepted by the central repository, mirroring the
#: canonical four-kind mapping in ``encre.plugins.types``: ``ea-skill-``
#: (pure skills), ``ea-connector-`` (IM/MCP/sub-agent connectors),
#: ``ea-tool-`` (agent tools) and ``ea-plugin-`` (core plugins).
RESERVED_PREFIXES = ("ea-plugin-", "ea-connector-", "ea-tool-", "ea-skill-")

#: Only third-party tiers may enter the central repository by default; the
#: vendor pipeline widens this to the bundled ``system-default`` tier.
CENTRAL_TIERS = {"user"}
VENDOR_TIERS = ("user", "system-default")

_ENTRY_TARGET_RE = re.compile(r"^[A-Za-z_][\w.]*:[A-Za-z_]\w*$")

#: The only ``encre.*`` import root a plugin may use: the frozen plugin SDK
#: facade (``encre.pluginapi``, including its lazily-loaded submodules).
#: Everything else under ``encre.*`` — including ``encre.tools.base`` — is
#: host-internal and may change without notice.
ALLOWED_IMPORT_ROOTS = ("encre.pluginapi",)

#: Permission tokens a plugin may declare.  These mirror ``SURFACE_PERMISSIONS``
#: in ``harness/encre/plugins/context.py`` — the runtime gate that decides
#: whether a registration is allowed — plus the ``*`` wildcard.  A token outside
#: this set grants nothing at all, so publishing one is always a mistake (the
#: 256 bundled packages used to ship invented ones such as ``fs:write``).
PERMISSION_TOKENS = frozenset(
    {
        "tools:register",
        "skills:register",
        "backends:register",
        "loop:intercept",
        "permissions:register",
        "commands:register",
        "sub_agents:register",
        "templates:register",
        "context:register",
        "connectors:register",
        "rules:register",
        "ui:register",
        "memory:register",
        "ws:register",
        "http:register",
        "lifecycle:register",
        "*",
    }
)

#: Resource keys whose value is a list of strings.
_LIST_RESOURCE_KEYS = frozenset(
    {
        "network",
        "network_listen",
        "file_read",
        "file_write",
        "process_spawn",
        "environment",
        "config_read",
    }
)
#: Resource keys whose value is a boolean.
_BOOL_RESOURCE_KEYS = frozenset({"screen", "memory_read", "memory_write", "session_read", "llm_call", "config_write"})

#: Keys ``manifest.resources`` may use.  The engine is fail-closed: anything a
#: plugin does not list here is denied, and an unknown key is silently ignored,
#: so a typo would look like a working grant until the first call fails.
RESOURCE_KEYS = frozenset(
    {
        "network",
        "network_listen",
        "file_read",
        "file_write",
        "process_spawn",
        "environment",
        "clipboard",
        "screen",
        "memory_read",
        "memory_write",
        "session_read",
        "llm_call",
        "config_read",
        "config_write",
        "system_info",
    }
)


def _live_permission_tokens() -> set[str]:
    """Tokens the installed runtime knows, so a newer engine never gets rejected."""
    try:
        from encre.plugins.context import SURFACE_PERMISSIONS
    except Exception:  # noqa: BLE001 - the CLI also ships as a standalone binary
        return set()
    return {str(token) for token in SURFACE_PERMISSIONS.values()}


#: Host-internal module prefixes plugins must never import.  The allow-list
#: above already rejects them, but naming the offending module explicitly in
#: the error message makes violations self-explanatory in CLI output.
FORBIDDEN_INTERNAL_PREFIXES = (
    "encre.tools.base",
    "encre.tools._encoding",
    "encre.tools.runtime",
    "encre.tools.tool_ui",
    "encre.backends",
    "encre.dag",
    "encre.swarm",
    "encre.sub_agent",
    "encre.task",
    "encre.notebook",
    "encre.search",
    "encre.ssrf",
    "encre.native",
    "encre.logging_config",
    "encre.utils",
    "encre.session",
    "encre.loop",
    "encre.contract",
    "encre.scheduler",
    "encre.computer",
    "encre.device",
    "encre.capabilities",
    "encre.config",
    "encre.secure_io",
    "encre.crypto",
    "encre.secret_prompt",
    "encre.setup",
    "encre.providers",
    "encre.commands",
    "encre._subprocess_compat",
    "encre.gateway",
)

#: First-line import statements: ``from X import ...`` or ``import X[, Y ...]``.
#: Multi-line parenthesized ``from`` imports only need the module path judged
#: on the first line, which this anchored match covers.
_IMPORT_LINE_RE = re.compile(r"^(?:from\s+([\w.]+)\s+import\b|import\s+(.+?)\s*$)")


def normalize_module(name: str) -> str:
    """Turn a plugin name into a PEP 508-compatible importable module slug.

    Strips all non-alphanumeric characters and replaces them with underscores,
    then lowercases the result.  This ensures the module is importable under
    any filesystem encoding.
    """
    return re.sub(r"[^0-9a-zA-Z]+", "_", name).strip("_").lower()


def sha256_file(path: Path, chunk: int = 1 << 20) -> str:
    """Compute the hex sha256 digest of a distribution file, streamed in 1 MiB chunks.

    Streaming avoids loading the entire wheel into memory, which matters for
    large packages on memory-constrained CI runners.
    """
    h = hashlib.sha256()
    with path.open("rb") as fh:
        while True:
            block = fh.read(chunk)
            if not block:
                break
            h.update(block)
    return h.hexdigest()


def read_pyproject(pkg_dir: Path) -> dict[str, Any]:
    """Parse ``pyproject.toml`` from a plugin source directory.

    Raises:
        FileNotFoundError: the file is missing.
        tomllib.TOMLDecodeError: the file is malformed.
    """
    with (pkg_dir / "pyproject.toml").open("rb") as fh:
        return tomllib.load(fh)


def find_ea_entrypoint(py: dict[str, Any]) -> tuple[str, str] | None:
    """Return the plugin's ``(ep_name, "module:factory")`` EA entry point.

    Looks at ``[project.entry-points."ea.plugins"]`` — the same group the
    registry's entry-point discovery consumes.  Returns ``None`` when the
    package declares no EA entry point.

    Multi-entry packages are not supported by the central repository (one
    catalog entry per distribution); this function returns the first entry and
    leaves multi-entry validation to ``validate_for_publish``.
    """
    group = (py.get("project", {}).get("entry-points") or {}).get("ea.plugins") or {}
    if not group:
        return None
    ((name, target),) = group.items()
    return str(name), str(target)


def validate_for_publish(
    py: dict[str, Any],
    manifest: dict[str, Any],
    *,
    extra_entry_points: int = 0,
    allowed_tiers: tuple[str, ...] | None = None,
) -> list[str]:
    """Check a plugin package against the central-repository publishing policy.

    Validates distribution name prefix, entry-point declaration, entry-point
    target format, entry-point/manifest identity contract, version agreement
    between manifest and pyproject, required metadata fields, tier eligibility,
    list-type constraints on permissions/tags/dependencies, that every declared
    permission token and ``resources`` key is one the engine actually grants,
    and the frontend prebuild rule (UI assets must ship prebuilt inside the
    wheel).

    Args:
        py: The parsed ``pyproject.toml`` dict.
        manifest: ``PluginManifest.to_dict()`` output from the package.
        extra_entry_points: Count of additional ``ea.plugins`` entries beyond
            the first (multi-plugin wheels).
        allowed_tiers: Tiers permitted into the index; ``None`` means the
            community default (``user`` only).  The vendor pipeline passes
            :data:`VENDOR_TIERS` so bundled ``system-default`` packages can be
            published to the same registry.

    Returns:
        List of violation messages; empty means the package may be published.
    """
    problems: list[str] = []
    tiers = set(allowed_tiers) if allowed_tiers else set(CENTRAL_TIERS)
    project = py.get("project", {})
    dist = str(project.get("name", ""))
    if not dist.startswith(RESERVED_PREFIXES):
        problems.append(f"PyPI distribution name {dist!r} must start with one of {RESERVED_PREFIXES}")
    ep = find_ea_entrypoint(py)
    if ep is None:
        problems.append('missing [project.entry-points."ea.plugins"] declaration')
    elif extra_entry_points:
        problems.append("multi-plugin wheels are not supported (one catalog entry per distribution)")
    elif not _ENTRY_TARGET_RE.match(ep[1]):
        problems.append(f"entry point target {ep[1]!r} must be 'module:factory'")

    name = str(manifest.get("name", "")).strip()
    version = str(manifest.get("version", "")).strip()
    if not name:
        problems.append("manifest.name is required")
    if ep is not None and name:
        # Market identity contract: after install the registry keys the plugin by
        # its entry-point name, and the catalog addresses it by manifest.name —
        # those must agree or a market install registers under one name and
        # confirms/updates/uninstalls under another.  Community scaffold makes
        # them identical (``demo``/``demo``); the official vendor packages key
        # the entry point by the bare suffix (``agentmail``) while manifest.name
        # carries the reserved namespace (``ea-skill-agentmail``), so the ep key
        # may equal the name minus its leading reserved prefix.
        bare = next((name.removeprefix(p) for p in RESERVED_PREFIXES if name.startswith(p)), name)
        if ep[0] != name and ep[0] != bare:
            problems.append(f"entry-point key {ep[0]!r} must equal manifest.name {name!r} (or its namespace-stripped form {bare!r})")
    if not version:
        problems.append("manifest.version is required")
    elif version != str(project.get("version", "")):
        problems.append(f"manifest.version {version!r} != pyproject version {project.get('version')!r}")
    if not str(manifest.get("description", "")).strip():
        problems.append("manifest.description is required for market display")
    if not str(manifest.get("author", "")).strip():
        problems.append("manifest.author is required for market display")
    if not str(manifest.get("license", "")).strip():
        problems.append("manifest.license is required")
    if not str(manifest.get("icon", "")).strip():
        problems.append("manifest.icon is required for market display")
    tier = str(manifest.get("tier", ""))
    if tier not in tiers:
        problems.append(f"manifest.tier {tier!r} not allowed in the central repository (use one of {sorted(tiers)})")
    for key in ("permissions", "tags", "dependencies"):
        value = manifest.get(key, [])
        if not isinstance(value, list):
            problems.append(f"manifest.{key} must be a list")
    declared = manifest.get("permissions") or []
    if isinstance(declared, list):
        known = PERMISSION_TOKENS | _live_permission_tokens()
        for token in declared:
            text = str(token)
            # ``surface:*`` is accepted by the runtime for any known surface.
            wildcard_ok = text.endswith(":*") and any(item.startswith(text[:-1]) for item in known if ":" in item)
            if text not in known and not wildcard_ok:
                problems.append(f"manifest.permissions entry {text!r} is not a permission the engine grants (allowed: {sorted(known)})")
    resources = manifest.get("resources", {})
    if resources and not isinstance(resources, dict):
        problems.append("manifest.resources must be an object of resource key -> grant")
    elif isinstance(resources, dict):
        for key, value in resources.items():
            if key not in RESOURCE_KEYS:
                problems.append(f"manifest.resources.{key!r} is not a resource the engine grants (allowed: {sorted(RESOURCE_KEYS)})")
                continue
            if key in _LIST_RESOURCE_KEYS:
                if not isinstance(value, list) or not all(isinstance(item, str) and item.strip() for item in value):
                    problems.append(f"manifest.resources.{key!r} must be a non-empty list of strings")
            elif key in _BOOL_RESOURCE_KEYS:
                if not isinstance(value, bool):
                    problems.append(f"manifest.resources.{key!r} must be a boolean")
            elif key == "clipboard":
                if not (isinstance(value, bool) or value in ("read", "write", "both")):
                    problems.append("manifest.resources.'clipboard' must be read/write/both/true/false")
            elif key == "system_info":
                if not (
                    isinstance(value, bool) or (isinstance(value, list) and all(isinstance(item, str) and item.strip() for item in value))
                ):
                    problems.append("manifest.resources.'system_info' must be a boolean or list of strings")
    if not str((manifest.get("engines") or {}).get("encre", "")).strip():
        problems.append("manifest must declare engines['encre']")
    bin_probes = manifest.get("bin_probes")
    if bin_probes is not None:
        if not isinstance(bin_probes, dict):
            problems.append("manifest.bin_probes must be an object of bin name -> probe spec")
        else:
            for bin_name, spec in bin_probes.items():
                label = f"manifest.bin_probes.{bin_name!r}"
                if not isinstance(bin_name, str) or not bin_name.strip():
                    problems.append("manifest.bin_probes keys must be non-empty strings")
                    continue
                if isinstance(spec, str):
                    valid = bool(spec.strip())
                elif isinstance(spec, list):
                    valid = bool(spec) and all(isinstance(item, str) and item.strip() for item in spec)
                elif isinstance(spec, dict):
                    valid = bool(spec.get("command")) and (
                        isinstance(spec.get("command"), str)
                        or (isinstance(spec.get("command"), list) and all(isinstance(item, str) for item in spec.get("command")))
                    )
                    if valid and spec.get("pattern") is not None:
                        try:
                            re.compile(str(spec.get("pattern")))
                        except re.error:
                            problems.append(f"{label}.pattern is not a valid regular expression")
                            valid = False
                else:
                    valid = False
                if not valid:
                    problems.append(
                        f"{label} must be a command string, argv list, or {{'command': ..., 'pattern': ...}}"
                    )
    auth = manifest.get("auth")
    if auth is not None:
        if not isinstance(auth, dict):
            problems.append("manifest.auth must be an object")
        else:
            if auth.get("kind") is not None and str(auth.get("kind")) not in {"cli", "token", "connector", "mcp"}:
                problems.append("manifest.auth.kind must be cli, token, connector or mcp")
            fields = auth.get("fields")
            if fields is not None:
                if not isinstance(fields, list):
                    problems.append("manifest.auth.fields must be a list")
                else:
                    seen_keys: set[str] = set()
                    for idx, field_spec in enumerate(fields):
                        label = f"manifest.auth.fields[{idx}]"
                        if not isinstance(field_spec, dict):
                            problems.append(f"{label} must be an object")
                            continue
                        key = str(field_spec.get("key") or "").strip()
                        if not key:
                            problems.append(f"{label}.key is required")
                        elif key in seen_keys:
                            problems.append(f"{label}.key {key!r} is duplicated")
                        seen_keys.add(key)
                        if field_spec.get("type") is not None and str(field_spec.get("type")) not in {"text", "password"}:
                            problems.append(f"{label}.type must be text or password")
                        if field_spec.get("env") is not None and not (
                            isinstance(field_spec.get("env"), str) and field_spec.get("env").strip()
                        ):
                            problems.append(f"{label}.env must be a non-empty string")
            auth_env = auth.get("env")
            if auth_env is not None and (
                not isinstance(auth_env, dict)
                or not all(isinstance(k, str) and k.strip() and isinstance(v, str) for k, v in auth_env.items())
            ):
                problems.append("manifest.auth.env must map env var names to string templates")
            status_spec = auth.get("status")
            if status_spec is not None:
                if isinstance(status_spec, dict):
                    cmd = status_spec.get("command") or status_spec.get("cmd")
                    ok_cmd = isinstance(cmd, str) and bool(cmd.strip()) or (
                        isinstance(cmd, list) and bool(cmd) and all(isinstance(item, str) and item.strip() for item in cmd)
                    )
                    if not ok_cmd:
                        problems.append("manifest.auth.status.command must be a command string or argv list")
                    pattern = status_spec.get("account_pattern")
                    if pattern is not None:
                        try:
                            re.compile(str(pattern))
                        except re.error:
                            problems.append("manifest.auth.status.account_pattern is not a valid regular expression")
                elif not (
                    isinstance(status_spec, str) and status_spec.strip()
                    or isinstance(status_spec, list) and bool(status_spec) and all(isinstance(item, str) and item.strip() for item in status_spec)
                ):
                    problems.append("manifest.auth.status must be a command string, argv list or object")
            for step_key in ("apply", "logout"):
                steps = auth.get(step_key)
                if steps is None:
                    continue
                items = [steps] if isinstance(steps, dict) else steps if isinstance(steps, list) else None
                if not items or not all(isinstance(step, dict) for step in items):
                    problems.append(f"manifest.auth.{step_key} must be a step object or list of step objects")
                    continue
                for idx, step in enumerate(items):
                    cmd = step.get("command")
                    ok_cmd = isinstance(cmd, str) and bool(cmd.strip()) or (
                        isinstance(cmd, list) and bool(cmd) and all(isinstance(item, str) and item.strip() for item in cmd)
                    )
                    if not ok_cmd:
                        problems.append(f"manifest.auth.{step_key}[{idx}].command must be a command string or argv list")
            connector = auth.get("connector")
            if connector is not None and (
                not isinstance(connector, dict) or not str(connector.get("name") or "").strip()
            ):
                problems.append("manifest.auth.connector must be an object with a non-empty name")

    # Frontend rule: anything the plugin wants rendered in the desktop must ship
    # PREBUILT inside the wheel — no build steps at install time.
    contributes = manifest.get("contributes") or {}
    wants_ui = bool(
        manifest.get("provides_ui") or contributes.get("ui") or contributes.get("ui_contributions") or contributes.get("ui_providers")
    )
    if wants_ui:
        pkg_data = py.get("tool", {}).get("setuptools", {}).get("package-data") or {}
        patterns = [p for plist in pkg_data.values() for p in (plist if isinstance(plist, list) else [plist])]
        if not any("ui" in str(p) for p in patterns):
            problems.append("plugin declares UI but package-data ships no ui/ assets (frontend must be prebuilt into the wheel)")
    return problems


def _is_allowed_import(module: str) -> bool:
    """Return True when *module* resolves to a sanctioned plugin import root."""
    return any(module == root or module.startswith(root + ".") for root in ALLOWED_IMPORT_ROOTS)


def check_import_compliance(source: str) -> list[str]:
    """Scan Python source for imports outside the sanctioned plugin surface.

    A simple anchored line scan (no third-party dependencies): every
    ``from X import ...`` / ``import X`` statement whose module path lies under
    ``encre.*`` must sit under one of :data:`ALLOWED_IMPORT_ROOTS`.  So
    ``import encre.pluginapi.runtime as x`` is legal while
    ``from encre import native`` is not; multi-line parenthesized imports only
    need their first-line module path judged.

    Args:
        source: The Python source text to scan.

    Returns:
        Violation messages (line number + offending statement); empty means the
        source imports only allowed roots or non-``encre`` modules.
    """
    problems: list[str] = []
    for lineno, raw in enumerate(source.splitlines(), start=1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        m = _IMPORT_LINE_RE.match(line)
        if not m:
            continue
        # ``import a.b as x, c`` lists several modules; judge each one.  A
        # ``from`` import contributes exactly one module path.
        modules = [m.group(1)] if m.group(1) is not None else [part.split(" as ")[0].strip() for part in m.group(2).split(",")]
        for mod in modules:
            if mod != "encre" and not mod.startswith("encre."):
                continue
            if _is_allowed_import(mod):
                continue
            forbidden = next((p for p in FORBIDDEN_INTERNAL_PREFIXES if mod.startswith(p)), None)
            reason = f"forbidden internal module {mod!r}" if forbidden else f"not one of the allowed import roots {ALLOWED_IMPORT_ROOTS}"
            problems.append(f"line {lineno}: {line} ({reason})")
    return problems


def check_import_compliance_tree(sources: dict[str, str]) -> dict[str, list[str]]:
    """Run :func:`check_import_compliance` over a batch of source files.

    Args:
        sources: Mapping of file path (or archive member name) to source text.

    Returns:
        Mapping restricted to files that produced at least one violation.
    """
    return {path: problems for path, problems in ((p, check_import_compliance(src)) for p, src in sources.items()) if problems}


def build_catalog_entry(
    manifest: dict[str, Any],
    *,
    pypi_package: str,
    artifacts: dict[str, dict[str, Any]],
    published_at: str,
) -> dict[str, Any]:
    """Assemble the ea-cwh catalog entry document for one published plugin.

    Extracts the relevant fields from the manifest dict and packages them into
    the catalog schema format.  The ``provides`` dict is filtered to non-empty
    lists so the catalog entry stays compact.  The downstream
    ``validate_catalog`` in ``ea-cwh`` enforces the full schema before the
    entry reaches the market.

    Args:
        manifest: ``PluginManifest.to_dict()`` output.
        pypi_package: The reserved-prefix PyPI distribution name.
        artifacts: ``{filename: {"sha256": ..., "size": ...}}``.
        published_at: ISO-8601 UTC timestamp of the PyPI upload.

    Returns:
        A catalog entry document.
    """
    provides = {
        "tools": list(manifest.get("provides_tools") or []),
        "skills": list(manifest.get("provides_skills") or []),
        "backends": list(manifest.get("provides_backends") or []),
        "context": list(manifest.get("provides_context") or []),
        "ui": list(manifest.get("provides_ui") or []),
        "connectors": [
            {"kind": str(item.get("kind")), "name": str(item.get("name"))}
            for item in (manifest.get("provides_connectors") or [])
            if isinstance(item, dict) and item.get("kind") in ("im", "mcp") and item.get("name")
        ],
        "memory": list(manifest.get("provides_memory") or []),
        "agents": [str(item.get("name")) for item in (manifest.get("provides_agent") or []) if isinstance(item, dict) and item.get("name")],
    }
    return {
        "name": manifest.get("name", ""),
        "pypi_package": pypi_package,
        "version": manifest.get("version", ""),
        "display_name": manifest.get("display_name", ""),
        "description": manifest.get("description", ""),
        "author": manifest.get("author", ""),
        "co_authors": list(manifest.get("co_authors") or []),
        "icon": manifest.get("icon", ""),
        "license": manifest.get("license", ""),
        "homepage": manifest.get("homepage", ""),
        "repository": manifest.get("repository", ""),
        "docs": manifest.get("docs", ""),
        "email": manifest.get("email", ""),
        "tags": list(manifest.get("tags") or []),
        "permissions": list(manifest.get("permissions") or []),
        "provides": {k: v for k, v in provides.items() if v},
        "tier": manifest.get("tier", "user"),
        "min_encre_version": (manifest.get("engines") or {}).get("encre", ""),
        "artifacts": artifacts,
        "published_at": published_at,
        "yanked": False,
    }


def merge_catalog(entries: list[dict[str, Any]], *, registry_url: str = "https://pypi.org") -> dict[str, Any]:
    """Merge per-plugin entries into a full catalog document.

    Sorting by plugin name keeps regenerated documents diff-stable, so CI diffs
    show real changes only rather than reordering noise.

    Args:
        entries: List of individual catalog entry dicts.
        registry_url: The canonical PyPI registry URL to stamp in the document.

    Returns:
        A catalog document with ``schema_version``, ``generated_at``,
        ``registry``, and a sorted ``plugins`` list.
    """
    from ea_cwh import SCHEMA_VERSION  # schema lives in the index package

    return {
        "schema_version": SCHEMA_VERSION,
        "generated_at": _utc_now(),
        "registry": registry_url,
        "plugins": sorted(entries, key=lambda e: str(e.get("name", ""))),
    }


def _utc_now() -> str:
    """Return the current UTC time as an ISO-8601 timestamp with second precision."""
    from datetime import datetime

    return datetime.now(UTC).isoformat(timespec="seconds")
