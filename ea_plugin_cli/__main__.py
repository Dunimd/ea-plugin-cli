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

__doc__ = """encre-plugin: the Encre Agent plugin-market unified CLI.

Commands:
    init <name>        Scaffold an ea-plugin-* package directory
    sdk [--out DIR]    Materialise the plugin UI SDK package
    describe           Print the live plugin API surface as JSON
    build [pkg_dir]    Frontend compile + policy-check + wheel/sdist + digests
    verify [pkg_dir]   Isolated install + entry-point probe + runtime activation
    sign [pkg_dir]     Ed25519-sign a package or check its signature
    dev <pkg_dir>      Install a local package into the Encre data dir
    status [name]      Show installed / discovered plugin state
    enable|disable <name>  Toggle a plugin in the installed ledger
    uninstall <name>   Remove a locally installed plugin
    logs [-n N]        Tail the Encre log
    publish [pkg_dir]  PyPI upload + registry PR
    catalog regen|check  Rebuild or validate catalog.json

Build info (``dist/ea-build-info.json``) is the handoff between stages:
it carries the catalog entry with per-artifact sha256 digests so the
registry CI and the market installer never have to re-hash by hand.
"""

import argparse
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from datetime import UTC
from pathlib import Path
from typing import Any

from .rules import (
    ALLOWED_IMPORT_ROOTS,
    RESERVED_PREFIXES,
    VENDOR_TIERS,
    build_catalog_entry,
    check_import_compliance_tree,
    find_ea_entrypoint,
    merge_catalog,
    normalize_module,
    read_pyproject,
    sha256_file,
    validate_for_publish,
)

BUILD_INFO = "ea-build-info.json"

_PROBE = """
import importlib, json, sys
from pathlib import Path
# Two editable distributions (encre-agent and encre-harness) both claim the
# top-level "encre" name.  The finder that sorts first wins and exposes only
# its own tree, so the harness half (or the core half) disappears.  When the
# package lives inside a checkout, prefer the real source trees and drop the
# editable finders: "encre" then resolves to harness/encre, whose pkgutil
# namespace hook merges core/encre.
_here = Path.cwd().resolve()
for _base in (_here, *_here.parents):
    if (_base / "harness" / "encre" / "__init__.py").is_file() and (_base / "core" / "encre").is_dir():
        sys.meta_path[:] = [f for f in sys.meta_path if "editable" not in type(f).__module__.lower()]
        sys.path[:0] = [str(_base / "harness"), str(_base / "core")]
        break
module_name, _, factory = sys.argv[1].partition(":")
plugin = getattr(importlib.import_module(module_name), factory)()
print(json.dumps(plugin.manifest.to_dict()))
"""


def _encre_env(pkg_dir: Path | None = None, extra: dict[str, str] | None = None) -> dict[str, str]:
    """Build an environment where the host interpreter can import Encre."""
    env = {**os.environ}
    parts: list[str] = []
    if pkg_dir is not None:
        parts.append(str(pkg_dir))
    base = (pkg_dir or Path.cwd()).resolve()
    for cand in (base, *base.parents):
        if (cand / "harness" / "encre" / "__init__.py").is_file() and (cand / "core" / "encre").is_dir():
            parts.extend([str(cand / "harness"), str(cand / "core")])
            break
    if os.environ.get("PYTHONPATH"):
        parts.append(os.environ["PYTHONPATH"])
    if parts:
        env["PYTHONPATH"] = os.pathsep.join(dict.fromkeys(parts))
    if extra:
        env.update(extra)
    return env


def _run_runtime_script(
    script: str, args: list[str], *, pkg_dir: Path | None = None, extra_env: dict[str, str] | None = None, cwd: Path | None = None
) -> subprocess.CompletedProcess[str]:
    """Run a snippet against the real Encre Python runtime (host interpreter)."""
    return subprocess.run(
        [_host_python(), "-c", script, *args],
        cwd=str(cwd or pkg_dir or Path.cwd()),
        env=_encre_env(pkg_dir, extra_env),
        text=True,
        capture_output=True,
    )


def _default_data_dir(args: argparse.Namespace | None = None) -> Path:
    explicit = getattr(args, "data_dir", None) if args is not None else None
    root = explicit or os.environ.get("ENCRE_DATA_DIR") or str(Path.home() / ".dunimd" / "encre")
    return Path(root).expanduser().resolve()


def _ledger_path(data_dir: Path) -> Path:
    return data_dir / "plugins" / "installed.json"


def _read_ledger(data_dir: Path) -> dict[str, dict[str, Any]]:
    path = _ledger_path(data_dir)
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    plugins = raw.get("plugins") if isinstance(raw, dict) else None
    return plugins if isinstance(plugins, dict) else {}


def _write_ledger(data_dir: Path, plugins: dict[str, dict[str, Any]]) -> None:
    path = _ledger_path(data_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps({"version": 1, "plugins": plugins}, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp, path)


_SIGN_SCRIPT = r"""
import json, sys
from pathlib import Path
from encre.plugins import signing

mode, pkg, key_arg = sys.argv[1], Path(sys.argv[2]), sys.argv[3]
if mode == "check":
    ok, reason = signing.verify_package_signature(pkg, signing.load_trusted_keys())
    print(json.dumps({"ok": ok, "reason": reason, "digest": signing.package_digest(pkg)}))
    raise SystemExit(0 if ok else 2)
key_path = Path(key_arg).expanduser()
if not key_path.is_file():
    raise SystemExit(f"signing key not found: {key_path} (pass --key or --create-key)")
key_id, pem, _pub = signing.load_or_create_private_key(key_path)
payload = signing.sign_package(pkg, pem, key_id)
print(json.dumps({"ok": True, "key_id": payload["key_id"], "digest": payload["digest"], "sidecar": str(pkg / signing.SIGNATURE_FILENAME)}))
"""

_RUNTIME_PROBE = r"""
import importlib, json, sys
from pathlib import Path

pkg = Path(sys.argv[1]).resolve()
module_name, _, factory = sys.argv[2].partition(":")
sys.path.insert(0, str(pkg))
plugin = getattr(importlib.import_module(module_name), factory)()
manifest = plugin.manifest
manifest.pkg_dir = str(pkg)
name = manifest.name
from encre.plugins.registry import PluginRegistry
reg = PluginRegistry()
reg.register(plugin)
ok = bool(reg.activate(name, host=reg.default_host_dict()))
state = reg._states.get(name)
reason = reg._failed.get(name, "") if not ok else ""
if ok:
    try:
        reg.deactivate(name)
    except Exception:
        pass
print(json.dumps({"ok": ok, "name": name, "state": getattr(state, "value", str(state)), "reason": reason}, ensure_ascii=False))
raise SystemExit(0 if ok else 3)
"""


def _sign_pkg(pkg_dir: Path, *, key: str | None = None, create_key: bool = False, check: bool = False) -> dict[str, Any]:
    key_path = Path(key).expanduser() if key else Path.home() / ".encre" / "signing" / "ea-plugin-ed25519.pem"
    if create_key and not key_path.is_file():
        key_path.parent.mkdir(parents=True, exist_ok=True)
        r = _run_runtime_script(
            "import sys\nfrom pathlib import Path\nfrom encre.plugins import signing\nprint(signing.load_or_create_private_key(Path(sys.argv[1]))[0])",
            [str(key_path)],
            pkg_dir=pkg_dir,
        )
        if r.returncode != 0:
            _fail(f"failed to create signing key {key_path}:\n{r.stderr}")
    mode = "check" if check else "sign"
    r = _run_runtime_script(_SIGN_SCRIPT, [mode, str(pkg_dir), str(key_path)], pkg_dir=pkg_dir)
    if r.returncode != 0:
        try:
            payload = json.loads(r.stdout.strip().splitlines()[-1]) if r.stdout.strip() else {}
        except Exception:
            payload = {}
        reason = payload.get("reason") or r.stderr.strip() or r.stdout.strip() or "signature check failed"
        _fail(reason)
    try:
        return json.loads(r.stdout.strip().splitlines()[-1])
    except Exception:
        _fail(f"unexpected signing output: {r.stdout!r}")


def _fail(msg: str, code: int = 1) -> None:
    """Print an error message to stderr and terminate with the given exit code."""
    print(f"error: {msg}", file=sys.stderr)
    raise SystemExit(code)


def _host_python() -> str:
    """Resolve the Python interpreter the CLI shells out to for build/verify/publish.

    A PyInstaller-frozen executable is not itself a Python interpreter, so the
    compiled ``encre-plugin`` binary searches PATH for a real Python >= 3.11.
    An unfrozen run (dev environments with editable installs or project venvs)
    keeps ``sys.executable`` unchanged.
    """
    if not getattr(sys, "frozen", False):
        return sys.executable
    probe = "import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)"
    for name in ("python", "python3", "py"):
        cand = shutil.which(name)
        if cand and subprocess.run([cand, "-c", probe], capture_output=True).returncode == 0:
            return cand
    _fail("no Python 3.11+ interpreter found on PATH — the downloaded encre-plugin shells out to a real Python for build/verify/publish")
    return ""  # unreachable; _fail always raises


def _ensure_pytools(py: str, *mods: str) -> None:
    """Install missing PyPA helper modules into the host interpreter on first use.

    The download-and-run promise means nobody pip-installs a toolchain before
    using the exe, so a missing helper (build / twine) is installed into the
    host interpreter silently when absent.  ``--user`` is tried first; if
    refused (inside a venv) it falls back to a plain install.
    """
    missing = [m for m in mods if subprocess.run([py, "-c", f"import {m}"], capture_output=True).returncode != 0]
    if not missing:
        return
    print(f"one-time setup: installing {', '.join(missing)} for the publishing toolchain ...")
    r = _run([py, "-m", "pip", "install", "--quiet", "--user", *missing])
    if r.returncode != 0:
        # --user is refused inside venvs; fall back to a plain install.
        r = _run([py, "-m", "pip", "install", "--quiet", *missing])
    if r.returncode != 0:
        _fail(
            f"could not install {', '.join(missing)} into {py} — install manually:\n  {py} -m pip install {' '.join(missing)}\n{r.stderr}"
        )


def _run(cmd: list[str], cwd: Path | None = None, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    """Execute a subprocess, capturing stdout/stderr without raising on failure."""
    return subprocess.run(cmd, cwd=str(cwd) if cwd else None, text=True, capture_output=True, check=False, env=env)


#: Largest README pinned into a catalog entry or a wheel — the market's About
#: sheet is a page of prose, not a file dump (matches the ea-cwh index cap).
_README_MAX_BYTES = 256 * 1024


def _read_pkg_readme(pkg_dir: Path) -> str:
    """Read the package root's README (any casing), size-capped.

    Args:
        pkg_dir: The plugin package's source directory.

    Returns:
        The README text, ``""`` when the package ships none or it is oversized —
        an empty sheet simply means the entry carries no ``readme`` and the
        market falls back to its quiet note.
    """
    try:
        for entry in sorted(pkg_dir.iterdir()):
            if not entry.is_file():
                continue
            if entry.name.lower() not in ("readme.md", "readme.markdown"):
                continue
            if entry.stat().st_size > _README_MAX_BYTES:
                return ""
            return entry.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    return ""


def _pypi_releases(dist: str) -> list[dict[str, Any]]:
    """Pull the distribution's published version history from PyPI.

    The index must carry every past release so the market can install any of
    them; PyPI's JSON API is the authoritative record, and each file already
    ships its sha256 digest there — a pinned old version can then install
    through the exact same hash-verified path as the newest one.  Offline or
    unpublished names degrade to an empty list; the caller falls back to
    whatever the local index still knows.

    Args:
        dist: The reserved-prefix PyPI distribution name.

    Returns:
        ``{version, artifacts, published_at}`` records, newest first, capped
        at 100.
    """
    import urllib.request

    try:
        with urllib.request.urlopen(f"https://pypi.org/pypi/{dist}/json", timeout=10) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except Exception:
        return []
    releases: list[dict[str, Any]] = []
    for version, files in (data.get("releases") or {}).items():
        artifacts = {
            str(f.get("filename", "")): {
                "sha256": str((f.get("digests") or {}).get("sha256", "")),
                "size": int(f.get("size") or 0),
            }
            for f in files or []
            if str(f.get("filename", "")).endswith((".whl", ".gz")) and (f.get("digests") or {}).get("sha256")
        }
        if not artifacts:
            continue
        uploads = [str(f.get("upload_time_iso_8601") or f.get("upload_time") or "") for f in files or []]
        releases.append(
            {
                "version": str(version),
                "artifacts": artifacts,
                "published_at": max(uploads) if uploads else "",
            }
        )
    releases.sort(key=lambda r: r.get("published_at") or "", reverse=True)
    return releases[:100]


def _read_skill_details(pkg_dir: Path, module: str) -> list[dict[str, str]]:
    """Extract each bundled skill's front-matter name and description.

    The index must introduce an UNINSTALLED plugin exactly as fully as an
    installed one, so every skill sheet's front matter (``name`` /
    ``description``) is pinned into the catalog entry — the market can then
    show the skill's own words before anything is on disk.

    Args:
        pkg_dir: The plugin package's source directory.
        module: The importable module directory name inside the package.

    Returns:
        ``{name, description}`` records for every markdown skill sheet under
        ``<module>/skills/``.
    """
    details: list[dict[str, str]] = []
    skills_dir = pkg_dir / module / "skills"
    try:
        children = sorted(skills_dir.iterdir()) if skills_dir.is_dir() else []
    except OSError:
        children = []
    for child in children:
        doc = child / "SKILL.md" if child.is_dir() else child
        if not doc.is_file() or doc.suffix.lower() != ".md":
            continue
        try:
            text = doc.read_text(encoding="utf-8", errors="replace")[:8192]
        except OSError:
            continue
        front: dict[str, str] = {}
        if text.startswith("---"):
            for line in text[3:].split("---", 1)[0].splitlines():
                m = re.match(r"^\s*([A-Za-z_][\w-]*)\s*:\s*(.*)$", line)
                if m and m.group(1).lower() in ("name", "description"):
                    front[m.group(1).lower()] = m.group(2).strip().strip("'\"")
        if not front.get("name"):
            front["name"] = child.name if child.is_dir() else doc.stem
        details.append({"name": front["name"], "description": front.get("description", "")})
    return details


def _load_manifest(pkg_dir: Path) -> dict[str, Any]:
    """Run the package's entry-point factory in a subprocess and return its manifest dict.

    The frozen CLI exe has no ``encre`` importable inside it, so the factory is
    invoked as a subprocess against the host interpreter.  The market never
    imports plugin code this way — it reads the catalog entry baked at build
    time instead.
    """
    py = read_pyproject(pkg_dir)
    ep = find_ea_entrypoint(py)
    if ep is None:
        _fail('no [project.entry-points."ea.plugins"] entry found')
    env = {**os.environ, "PYTHONPATH": os.pathsep.join(filter(None, [str(pkg_dir), os.environ.get("PYTHONPATH")]))}
    r = subprocess.run([_host_python(), "-c", _PROBE, ep[1]], cwd=str(pkg_dir), env=env, text=True, capture_output=True)
    if r.returncode != 0:
        _fail(f"loading plugin factory {ep[1]!r} failed:\n{r.stderr}")
    try:
        return json.loads(r.stdout)
    except json.JSONDecodeError as exc:
        _fail(f"factory {ep[1]!r} printed non-JSON: {r.stdout[:200]!r} ({exc})")
        return {}  # unreachable


# ── plugin UI SDK / frontend compilation ─────────────────────────────

UI_SOURCES = ("ui/src/index.ts", "ui/src/index.tsx", "ui/src/index.js", "ui/src/index.mjs")
UI_OUTPUT = "ui/plugin.js"
UI_INLINE_MAX = 512 * 1024
_UI_ROW_TYPES = {"toggle", "select", "text", "number", "textarea", "color", "button"}

#: Characters a mount anchor may contain: element ids, CSS classes, attribute
#: selectors and simple combinators.  Anchors are not enumerated by design, so
#: the gate only rejects values that cannot be a selector at all.
_ANCHOR_RE = re.compile(r"^[A-Za-z0-9_#.\[\]=\"'^$*:()>+~,\s-]{1,200}$")

#: Fields every manifest must state explicitly (identity, provenance, activation).
_MANIFEST_REQUIRED = (
    "name",
    "version",
    "description",
    "icon",
    "author",
    "license",
    "tags",
    "tier",
    "engines",
    "activation",
    "permissions",
)
_PLUGIN_TIERS = {"user", "system-default"}
_PLUGIN_NAME_RE = re.compile(r"^[^:\\/\x00-\x1f\x7f]{1,128}$")
_PLUGIN_VERSION_RE = re.compile(r"^\d+[!+.a-zA-Z0-9]*$")
_DANGER_LEVELS = {"safe", "high", "critical"}

#: Kinds ``permission_set_plugin_resources`` reads as string lists.
_RESOURCE_LIST_KINDS = {
    "network",
    "network_listen",
    "file_read",
    "file_write",
    "process_spawn",
    "environment",
    "config_read",
}
#: Kinds it reads as booleans.
_RESOURCE_FLAG_KINDS = {
    "screen",
    "memory_read",
    "memory_write",
    "session_read",
    "llm_call",
    "config_write",
}
_CLIPBOARD_VALUES = {"none", "read", "write", "both"}


def _sdk_dir() -> Path:
    """Locate the embedded SDK distribution (source checkout or frozen exe)."""
    here = Path(__file__).resolve().parent
    candidates = [here / "sdk_dist"]
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        candidates.insert(0, Path(sys._MEIPASS) / "ea_plugin_cli" / "sdk_dist")  # type: ignore[attr-defined]
    candidates.append(Path(__file__).resolve().parents[2] / "sdk" / "dist")
    for cand in candidates:
        if (cand / "contract.json").is_file():
            return cand
    _fail("plugin UI SDK is missing (sdk_dist/contract.json not found); reinstall ea-plugin-cli")
    return Path()  # unreachable


def _ui_contract() -> dict[str, Any]:
    try:
        return json.loads((_sdk_dir() / "contract.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        _fail(f"cannot read plugin UI contract: {exc}")
        return {}


def _esbuild_cmd(pkg_dir: Path) -> list[str]:
    """Resolve an esbuild invocation without requiring a pinned install."""
    env_bin = os.environ.get("ENCRE_ESBUILD")
    if env_bin and Path(env_bin).is_file():
        return [env_bin]
    on_path = shutil.which("esbuild")
    if on_path:
        return [on_path]
    repo = Path(__file__).resolve().parents[2]
    names = ("esbuild.cmd", "esbuild") if os.name == "nt" else ("esbuild",)
    for root in (pkg_dir / "node_modules/.bin", repo / "desktop/node_modules/.bin"):
        for name in names:
            cand = root / name
            if cand.is_file():
                return [str(cand)]
    npx = shutil.which("npx")
    if npx:
        if os.name == "nt" and npx.lower().endswith((".cmd", ".bat")):
            return [os.environ.get("COMSPEC", "cmd.exe"), "/c", npx, "--yes", "esbuild@0.28.0"]
        return [npx, "--yes", "esbuild@0.28.0"]
    _fail("esbuild not found — install it (`npm i -D esbuild`) or set ENCRE_ESBUILD")
    return []  # unreachable


def _validate_ui_text(text: str) -> dict[str, Any]:
    """Check plugin UI text against the host's single contract.

    Unknown `ea-ui-*` classes, RPC names, slot ids and malformed mount anchors
    fail the gate: shipping a typo produces an unstyled or dead control at
    runtime, which is exactly the failure this SDK is meant to prevent.

    The gate is shared: ``build`` runs it over the compiled frontend, and
    ``verify`` runs the very same function over the assets packed in the wheel,
    so a hand-edited ``ui/plugin.js`` cannot slip past the build-time check.
    """
    contract = _ui_contract()
    classes = set((contract.get("classes") or {}).keys())
    modules = set(contract.get("modules") or [])
    rpc = set(contract.get("rpc") or [])
    slots = set((contract.get("slots") or {}).values())

    used_classes = set(re.findall(r"\bea-ui-[a-z0-9-]+", text))
    unknown_classes = sorted(used_classes - classes - modules)
    if unknown_classes:
        _fail(
            "unknown plugin UI class(es): "
            + ", ".join(unknown_classes)
            + "\n  these names are not in the host contract; use EA_UI_CLASS_MAP / EA_UI_MODULE_NAMES"
        )

    # Only dotted names are checked: plain `call("myAction")` is plugin code,
    # not an EA-UI RPC.
    used_rpc = set(re.findall(r"\bcall\s*\(\s*[\"']([a-z0-9-]+\.[a-z0-9-]+)[\"']", text))
    unknown_rpc = sorted(used_rpc - rpc)
    if unknown_rpc:
        _fail("unknown EA-UI RPC method(s): " + ", ".join(unknown_rpc) + "\n  see EA_UI_RPC_NAMES")

    used_slots = set(re.findall(r"\bsetSlot\s*\(\s*[\"']([a-z0-9_.-]+)[\"']", text))
    used_slots |= set(re.findall(r"\bslot\s*:\s*[\"']([a-z0-9_.-]+)[\"']", text))
    unknown_slots = sorted(used_slots - slots)
    if unknown_slots:
        _fail("unknown plugin slot id(s): " + ", ".join(unknown_slots) + "\n  see PLUGIN_SLOTS")

    # Mount anchors are deliberately NOT enumerated (a plugin may anchor on any
    # element id or CSS selector), so the gate checks syntax only: an empty or
    # malformed selector can never resolve and would mount nothing at runtime.
    used_anchors = set(re.findall(r"\banchor\s*:\s*[\"']([^\"']*)[\"']", text))
    bad_anchors = sorted(anchor for anchor in used_anchors if not _ANCHOR_RE.match(anchor) or not anchor.strip())
    if bad_anchors:
        _fail(
            "invalid plugin UI mount anchor(s): "
            + ", ".join(repr(anchor) for anchor in bad_anchors)
            + "\n  anchors are element ids or CSS selectors (1-200 selector characters)"
        )
    return {
        "classes": sorted(used_classes),
        "rpc": sorted(used_rpc),
        "slots": sorted(used_slots),
        "anchors": sorted(used_anchors),
    }


def _validate_ui_contract(source: Path, output: Path) -> dict[str, Any]:
    """Run :func:`_validate_ui_text` over a plugin's frontend source and output."""
    text = source.read_text(encoding="utf-8", errors="replace") + "\n" + output.read_text(encoding="utf-8", errors="replace")
    return _validate_ui_text(text)


def _module_dir(pkg_dir: Path) -> Path:
    """Locate the Python package directory that owns `ui/` assets."""
    try:
        py = read_pyproject(pkg_dir)
    except SystemExit:
        py = {}
    except Exception:
        py = {}
    name = normalize_module(str((py.get("project") or {}).get("name", "")))
    cand = pkg_dir / name
    if name and cand.is_dir():
        return cand
    for found in pkg_dir.glob("*/ui"):
        if found.is_dir():
            return found.parent
    for found in pkg_dir.glob("*/ui/src/index.*"):
        return found.parent.parent
    return pkg_dir


def _resolve_ui_asset(pkg_dir: Path, rel: str) -> Path | None:
    """Resolve a manifest UI path against the module dir first, then project root."""
    for base in (_module_dir(pkg_dir), pkg_dir):
        target = (base / rel).resolve()
        if target.is_file():
            return target
    return None


def _build_frontend(pkg_dir: Path) -> dict[str, Any] | None:
    """Compile `ui/src/index.*` into the prebuilt `ui/plugin.js` asset.

    The install side never runs a build; this is the only place plugin
    frontend code is compiled.
    """
    module_dir = _module_dir(pkg_dir)
    source = next((module_dir / rel for rel in UI_SOURCES if (module_dir / rel).is_file()), None)
    if source is None:
        return None
    output = module_dir / UI_OUTPUT
    output.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        *_esbuild_cmd(pkg_dir),
        str(source),
        "--bundle",
        "--format=iife",
        "--platform=browser",
        "--target=es2020",
        "--legal-comments=none",
        f"--outfile={output}",
    ]
    r = _run(cmd, cwd=pkg_dir)
    if r.returncode != 0:
        _fail(f"plugin frontend build failed:\n{r.stdout}\n{r.stderr}")
    if not output.is_file() or output.stat().st_size == 0:
        _fail("plugin frontend build produced no output")
    if output.stat().st_size > UI_INLINE_MAX:
        _fail(f"{UI_OUTPUT} is {output.stat().st_size} bytes; the runtime inline limit is {UI_INLINE_MAX}")
    report = _validate_ui_contract(source, output)
    print(f"frontend: {source.relative_to(pkg_dir)} -> {output.relative_to(pkg_dir)} ({output.stat().st_size} bytes)")
    return {
        "source": str(source.relative_to(pkg_dir)),
        "output": str(output.relative_to(pkg_dir)),
        "bytes": output.stat().st_size,
        **report,
    }


def _validate_ui_references(manifest: dict[str, Any], pkg_dir: Path) -> None:
    """Validate the manifest's declarative UI entries before packaging."""
    contributes = manifest.get("contributes") if isinstance(manifest, dict) else None
    entries = (contributes or {}).get("ui_contributions") if isinstance(contributes, dict) else None
    if not entries:
        return
    if not isinstance(entries, list):
        _fail("contributes.ui_contributions must be a list")
    for idx, entry in enumerate(entries):
        if not isinstance(entry, dict):
            _fail(f"ui_contributions[{idx}] must be an object")
        kind = str(entry.get("kind", "") or "")
        spec = entry.get("spec")
        if not kind or not isinstance(spec, dict):
            _fail(f"ui_contributions[{idx}] needs kind + object spec")
        if kind not in {"theme", "settings", "context_menu", "search_mode", "ui_override", "js_module"}:
            _fail(f"ui_contributions[{idx}] has unknown kind {kind!r}")
        if kind == "js_module":
            if spec.get("code"):
                continue
            rel = spec.get("path")
            if not isinstance(rel, str) or not rel:
                _fail(f"ui_contributions[{idx}] js_module needs path (or inline code)")
            if _resolve_ui_asset(pkg_dir, rel) is None:
                _fail(f"ui_contributions[{idx}] js_module path does not exist: {rel}")
        elif kind == "ui_override":
            if not spec.get("slot"):
                _fail(f"ui_contributions[{idx}] ui_override needs slot")
            if spec.get("template"):
                continue
            rel = spec.get("template_path")
            if not isinstance(rel, str) or not rel:
                _fail(f"ui_contributions[{idx}] ui_override needs template or template_path")
            if _resolve_ui_asset(pkg_dir, rel) is None:
                _fail(f"ui_contributions[{idx}] template_path does not exist: {rel}")
        elif kind == "settings":
            rows = spec.get("rows")
            if not isinstance(rows, list) or not rows:
                _fail(f"ui_contributions[{idx}] settings needs rows")
            for r_i, row in enumerate(rows):
                if not isinstance(row, dict) or not row.get("id") or not row.get("label"):
                    _fail(f"ui_contributions[{idx}].rows[{r_i}] needs id + label")
                if row.get("type") not in _UI_ROW_TYPES:
                    _fail(f"ui_contributions[{idx}].rows[{r_i}] has invalid type {row.get('type')!r}")
                if row.get("type") == "select" and not isinstance(row.get("options"), list):
                    _fail(f"ui_contributions[{idx}].rows[{r_i}] select needs options")
        elif kind == "theme":
            if not isinstance(spec.get("css"), str) or not spec.get("css").strip():
                _fail(f"ui_contributions[{idx}] theme needs non-empty css")
        elif kind == "context_menu":
            if not spec.get("label"):
                _fail(f"ui_contributions[{idx}] context_menu needs label")
        elif kind == "search_mode":
            if not spec.get("id") or not spec.get("label"):
                _fail(f"ui_contributions[{idx}] search_mode needs id + label")


def _ui_module_referenced(manifest: dict[str, Any], rel: str) -> bool:
    contributes = manifest.get("contributes") if isinstance(manifest, dict) else None
    entries = (contributes or {}).get("ui_contributions") if isinstance(contributes, dict) else None
    for entry in entries or []:
        if not isinstance(entry, dict) or entry.get("kind") != "js_module":
            continue
        spec = entry.get("spec") if isinstance(entry.get("spec"), dict) else {}
        if isinstance(spec.get("path"), str) and spec["path"].replace("\\", "/").lstrip("/") == rel:
            return True
    return False


def _validate_manifest(manifest: dict[str, Any]) -> None:
    """Validate a probed manifest against the host's plugin contract.

    The engine only ever sees the manifest through the fields checked here, so
    a missing or mistyped declaration is a runtime failure waiting to happen:
    the permission engine silently denies what it cannot parse, and a manifest
    without identity fields produces an unusable market entry.

    The permission checks mirror the native consumers — ``resources`` must use
    the kinds understood by ``permission_set_plugin_resources``, ``ui_permissions``
    the keys understood by ``permission_set_plugin_ui``, and ``danger_levels``
    the tool danger vocabulary — so a plugin cannot declare a grant the engine
    will ignore.
    """
    if not isinstance(manifest, dict):
        _fail("manifest probe did not return a JSON object")
    missing = [key for key in _MANIFEST_REQUIRED if key not in manifest]
    if missing:
        _fail("manifest is missing required field(s): " + ", ".join(missing))
    icon = manifest.get("icon")
    if not isinstance(icon, str) or not icon.strip():
        _fail("manifest icon must be a non-empty string (lucide name, emoji or package asset path)")
    name = manifest.get("name")
    if not isinstance(name, str) or not _PLUGIN_NAME_RE.match(name):
        _fail(f"manifest name {name!r} is not a valid plugin identity (no ':', '/', '\\\\' or control chars; <=128 chars)")
    version = manifest.get("version")
    if not isinstance(version, str) or not _PLUGIN_VERSION_RE.match(version):
        _fail(f"manifest version {version!r} is not a PEP 440-ish version string")
    tier = manifest.get("tier")
    if tier not in _PLUGIN_TIERS:
        _fail(f"manifest tier {tier!r} must be one of {sorted(_PLUGIN_TIERS)}")
    for key in ("tags", "permissions", "activation_events", "dependencies"):
        value = manifest.get(key, [])
        if not isinstance(value, list) or any(not isinstance(item, str) for item in value):
            _fail(f"manifest {key} must be a list of strings")
    engines = manifest.get("engines", {})
    if not isinstance(engines, dict) or any(not isinstance(k, str) or not isinstance(v, str) for k, v in engines.items()):
        _fail("manifest engines must map engine names to version strings")
    if not isinstance(manifest.get("activation", ""), str) or not manifest.get("activation"):
        _fail("manifest activation must be a non-empty string")
    if not isinstance(manifest.get("contributes", {}), dict):
        _fail("manifest contributes must be an object")
    transport = manifest.get("transport", "local")
    if transport not in {"local", "remote", "stdio", "http", "websocket"}:
        _fail("manifest transport must be one of local/remote/stdio/http/websocket")
    for key in ("allow_local", "require_isolation", "allow_unisolated", "hidden"):
        if key in manifest and not isinstance(manifest.get(key), bool):
            _fail(f"manifest {key} must be a boolean")
    if not isinstance(manifest.get("endpoint", ""), str):
        _fail("manifest endpoint must be a string")
    limits = manifest.get("resource_limits", {})
    if not isinstance(limits, dict):
        _fail("manifest resource_limits must be an object")
    for key in ("provides_connectors", "provides_agent", "provides_hooks", "tools_meta"):
        value = manifest.get(key, [])
        if not isinstance(value, list) or any(not isinstance(item, dict) for item in value):
            _fail(f"manifest {key} must be a list of objects")
    for entry in manifest.get("provides_connectors", []):
        if entry.get("kind") not in ("im", "mcp") or not str(entry.get("name") or "").strip():
            _fail("manifest provides_connectors entries require kind ('im' or 'mcp') and a non-empty name")
    for key in ("provides_tools", "provides_skills", "provides_backends", "provides_context", "provides_ui", "provides_memory"):
        value = manifest.get(key, [])
        if not isinstance(value, list) or any(not isinstance(item, str) for item in value):
            _fail(f"manifest {key} must be a list of strings")
    _validate_declared_permissions(manifest)


def _validate_declared_permissions(manifest: dict[str, Any]) -> None:
    """Check the permission grants the manifest declares against the engine's vocabulary."""
    danger = manifest.get("danger_levels", {})
    if not isinstance(danger, dict) or any(
        not isinstance(tool, str) or not tool or level not in _DANGER_LEVELS for tool, level in danger.items()
    ):
        _fail(f"manifest danger_levels must map tool names to one of {sorted(_DANGER_LEVELS)}")
    resources = manifest.get("resources", {})
    if not isinstance(resources, dict):
        _fail("manifest resources must be an object")
    for kind, value in resources.items():
        if kind in _RESOURCE_LIST_KINDS:
            if not isinstance(value, list) or any(not isinstance(item, str) or not item.strip() for item in value):
                _fail(f"manifest resources[{kind}] must be a list of non-empty strings")
        elif kind in _RESOURCE_FLAG_KINDS:
            if not isinstance(value, bool):
                _fail(f"manifest resources[{kind}] must be a boolean")
        elif kind == "clipboard":
            if isinstance(value, bool):
                continue
            if value not in _CLIPBOARD_VALUES:
                _fail(f"manifest resources.clipboard must be a boolean or one of {sorted(_CLIPBOARD_VALUES)}")
        elif kind == "system_info":
            if isinstance(value, bool):
                continue
            if not isinstance(value, list) or any(not isinstance(item, str) or not item.strip() for item in value):
                _fail("manifest resources.system_info must be a boolean or a list of non-empty strings")
        else:
            _fail(
                f"manifest resources.{kind} is not a grant the permission engine understands "
                f"(known kinds: {', '.join(sorted(_RESOURCE_LIST_KINDS | _RESOURCE_FLAG_KINDS | {'clipboard', 'system_info'}))})"
            )
    ui_permissions = manifest.get("ui_permissions", {})
    if not isinstance(ui_permissions, dict):
        _fail("manifest ui_permissions must be an object")
    for key, value in ui_permissions.items():
        if key in {"all", "providers", "tool_meta"}:
            if not isinstance(value, bool):
                _fail(f"manifest ui_permissions.{key} must be a boolean")
        elif key == "contributions":
            if not isinstance(value, list) or any(not isinstance(item, str) or not item.strip() for item in value):
                _fail("manifest ui_permissions.contributions must be a list of contribution kinds")
        else:
            _fail(
                f"manifest ui_permissions.{key} is not a surface the permission engine understands "
                "(known keys: all, providers, tool_meta, contributions)"
            )


def _verify_wheel_digest(wheel: Path, pkg_dir: Path) -> None:
    """Fail when *wheel* no longer matches the digest recorded at build time.

    ``dist/ea-build-info.json`` pins the sha256 of every built artifact and is
    what ``publish`` hands to the registry.  A wheel edited after the build
    would ship bytes the catalog never described, so the mismatch is fatal.
    """
    info = pkg_dir / "dist" / BUILD_INFO
    if not info.is_file():
        return
    try:
        entry = json.loads(info.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    meta = (entry.get("artifacts") or {}).get(wheel.name)
    expected = str((meta or {}).get("sha256", "")) if isinstance(meta, dict) else ""
    if not expected:
        return
    if sha256_file(wheel) != expected:
        _fail(f"{wheel.name} does not match the sha256 recorded in dist/{BUILD_INFO}; rebuild before verifying")


def _scan_wheel_ui_contract(wheel: Path) -> None:
    """Run the plugin UI contract gate over the compiled assets inside *wheel*.

    ``build`` validates the frontend it just compiled; a wheel is what actually
    ships, and its ``ui/plugin.js`` can be replaced between the two steps.  The
    scan reads the archive members directly and reuses :func:`_validate_ui_text`,
    so both stages enforce one contract.
    """
    with zipfile.ZipFile(wheel) as zf:
        for name in zf.namelist():
            if not name.endswith(("ui/plugin.js", "ui/index.js")):
                continue
            _validate_ui_text(zf.read(name).decode("utf-8", errors="replace"))


def _verify_wheel_ui_assets(wheel: Path, manifest: dict[str, Any]) -> None:
    """Ensure every file-backed UI reference is actually inside the wheel."""
    contributes = manifest.get("contributes") if isinstance(manifest, dict) else None
    entries = (contributes or {}).get("ui_contributions") if isinstance(contributes, dict) else None
    if not entries:
        return
    with zipfile.ZipFile(wheel) as zf:
        names = set(zf.namelist())
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        spec = entry.get("spec") if isinstance(entry.get("spec"), dict) else {}
        rel = spec.get("path") if entry.get("kind") == "js_module" else spec.get("template_path")
        if not isinstance(rel, str) or not rel:
            continue
        wanted = rel.replace("\\", "/").lstrip("/")
        if not any(name == wanted or name.endswith("/" + wanted) for name in names):
            _fail(f"wheel is missing declared UI asset: {rel}")


# ── init ──────────────────────────────────────────────────────────────


def _template_builder() -> Any:
    """Return ``encre.pluginapi.template`` without requiring a full harness.

    ``encre.pluginapi`` is the canonical generator and no longer reaches the
    gateway layer, but the CLI must still scaffold in a bare checkout where the
    harness is not installed, so the dependency-free ``_describe`` module is
    loaded straight from the source tree as a fallback.
    """
    try:
        from encre.pluginapi import template as build_template

        return build_template
    except Exception:
        candidate = Path(__file__).resolve().parents[2] / "harness" / "encre" / "pluginapi" / "_describe.py"
        if not candidate.is_file():
            raise
        spec = importlib.util.spec_from_file_location("_encre_plugin_authoring", candidate)
        if spec is None or spec.loader is None:
            raise
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module.template


def cmd_init(args: argparse.Namespace) -> None:
    """Scaffold a complete package from the live ``plugin_api`` template.

    The generator is the single source of truth: ``plugin_api`` and this
    command return byte-identical files.  ``--kind`` selects the package
    prefix and shape (``ea-plugin-*`` for ``full/backend/ui``, ``ea-tool-*``
    for ``tool``, ``ea-skill-*`` for ``skill``); an ``ea-`` prefix on the
    input is stripped so ``init ea-tool-pomodoro --kind tool`` no longer
    produces ``ea-plugin-ea-tool-pomodoro``.
    """
    build_template = _template_builder()

    kind = getattr(args, "kind", "ui")
    try:
        package = build_template(args.name, kind)
    except ValueError as exc:
        _fail(str(exc))
        return
    dist = str(package["dist"])
    module = str(package["module"])
    root = (Path(args.dir) if args.dir else Path.cwd()) / dist
    if root.exists():
        _fail(f"{root} already exists")

    for relative, content in package["files"].items():
        target = root / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(str(content), encoding="utf-8")

    if package.get("needs_sdk"):
        vendor = root / module / "ui" / "vendor" / "encre-plugin-ui-sdk"
        vendor.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(_sdk_dir(), vendor)

    print(f"created {dist}/ (module {module}, {kind} template)")
    for step in package["next_steps"]:
        print(f"  next: {step}")
    if kind in ("backend", "full"):
        print("  guide: ui/panel.html + plugin.py are complete; edit in place")


# ── sdk ───────────────────────────────────────────────────────────────


def cmd_sdk(args: argparse.Namespace) -> None:
    """Materialise the plugin UI SDK for frontend development."""
    out = Path(args.out).resolve()
    if out.exists() and any(out.iterdir()):
        _fail(f"{out} is not empty")
    out.mkdir(parents=True, exist_ok=True)
    src = _sdk_dir()
    for item in src.iterdir():
        target = out / item.name
        if item.is_dir():
            shutil.copytree(item, target)
        else:
            shutil.copy2(item, target)
    contract = _ui_contract()
    print(
        f"plugin UI SDK {contract.get('sdk_version', '?')} -> {out}\n"
        f"  {len(contract.get('classes') or {})} classes, "
        f"{len(contract.get('modules') or [])} modules, "
        f"{len(contract.get('rpc') or [])} RPC methods, "
        f"{len(contract.get('slots') or {})} slots"
    )


def cmd_describe(args: argparse.Namespace) -> None:
    """Print the live plugin API surface as JSON (read-only).

    Delegates to :func:`encre.pluginapi.describe`, the same runtime
    reflection used by the ``plugin_api`` tool and the system prompt, so the
    CLI never keeps its own copy of the plugin surface.
    """
    del args
    try:
        from encre.pluginapi import describe
    except ImportError as exc:
        _fail(f"encre harness is not importable ({exc}); install it first")
        return
    print(json.dumps(describe(), ensure_ascii=False, indent=2))


# ── build ─────────────────────────────────────────────────────────────


def _build_one(pkg_dir: Path, *, allowed_tiers: tuple[str, ...] | None = None, no_isolation: bool = False) -> dict[str, Any]:
    """Validate policy, build the wheel/sdist, and return the catalog entry dict.

    Writes ``dist/ea-build-info.json`` alongside the wheel so the publish
    stage never re-hashes.  ``allowed_tiers`` widens the gate for the vendor
    pipeline; ``no_isolation`` skips the per-package venv/setuptools download
    (the batch build reuses the interpreter's already-present build backend).
    Raises SystemExit on policy or build failure.
    """
    py = read_pyproject(pkg_dir)
    manifest = _load_manifest(pkg_dir)
    group = (py.get("project", {}).get("entry-points") or {}).get("ea.plugins") or {}
    problems = validate_for_publish(py, manifest, extra_entry_points=max(0, len(group) - 1), allowed_tiers=allowed_tiers)
    if problems:
        print(f"publish policy violations ({pkg_dir.name}):")
        for p in problems:
            print(f"  - {p}")
        raise SystemExit(1)
    dist = str(py["project"]["name"])
    # Compile plugin frontend first: the manifest may reference ui/plugin.js,
    # and the wheel must contain the compiled asset (installs never build).
    frontend = _build_frontend(pkg_dir)
    _validate_ui_references(manifest, pkg_dir)
    if (pkg_dir / "encre-plugin.sig").is_file():
        _sign_pkg(pkg_dir, check=True)
    if frontend and not _ui_module_referenced(manifest, UI_OUTPUT):
        _fail(
            f"compiled {UI_OUTPUT} is not referenced by the manifest; declare "
            f'{{"kind":"js_module","spec":{{"path":"{UI_OUTPUT}"}}}} in contributes.ui_contributions'
        )
    host = _host_python()
    if no_isolation:
        # A no-isolation build runs the backend in the host interpreter, so
        # wheel/setuptools must be importable there (the batch build relies
        # on this to skip a per-package venv + network fetch 249 times over).
        _ensure_pytools(host, "build", "wheel", "setuptools")
    else:
        _ensure_pytools(host, "build")
    dist_dir = pkg_dir / "dist"
    # Clean stale distributions from earlier builds: leftover old-version
    # wheels would otherwise leak into the artifacts dict and make twine
    # re-upload files PyPI already has ("file already exists" abort).
    if dist_dir.is_dir():
        for stale in dist_dir.iterdir():
            if stale.suffix in {".whl", ".gz"} or stale.name == BUILD_INFO:
                stale.unlink()
    cmd = [host, "-m", "build", "--outdir", "dist"] + (["--no-isolation"] if no_isolation else [])
    # Wheels pack data files only UNDER a package, so the root README.md is
    # copied into the module directory for the build (and removed afterwards
    # unless it already lived there) — installed wheel copies can then serve
    # their own About sheet without asking the central index.
    find_includes = ((((py.get("tool") or {}).get("setuptools") or {}).get("packages") or {}).get("find") or {}).get("include") or []
    module = str(find_includes[0]).removesuffix("*") if find_includes else ""
    module = module or dist.replace("-", "_")
    module_dir = pkg_dir / module
    injected_readme = module_dir / "README.md"
    readme_injected = bool(module) and module_dir.is_dir() and (pkg_dir / "README.md").is_file() and not injected_readme.exists()
    if readme_injected:
        shutil.copy2(pkg_dir / "README.md", injected_readme)
    try:
        # PYTHONSAFEPATH: `python -m build` otherwise prepends the package dir to
        # sys.path, where a repo-level build.py would shadow pypa-build.
        r = _run(cmd, cwd=pkg_dir, env={**os.environ, "PYTHONSAFEPATH": "1"})
        if r.returncode != 0:
            print(f"python -m build failed:\n{r.stdout}\n{r.stderr}", file=sys.stderr)
            raise SystemExit(1)
        artifacts = {
            f.name: {"sha256": sha256_file(f), "size": f.stat().st_size}
            for f in sorted((pkg_dir / "dist").iterdir())
            if f.suffix in {".whl", ".gz"} and f.name != BUILD_INFO
        }
    finally:
        if readme_injected:
            injected_readme.unlink(missing_ok=True)
    if not artifacts:
        print("build produced no wheel/sdist", file=sys.stderr)
        raise SystemExit(1)
    entry = build_catalog_entry(manifest, pypi_package=dist, artifacts=artifacts, published_at=_now())
    # The index pins the plugin's own README so the store can introduce it
    # before anything is installed.
    readme_text = _read_pkg_readme(pkg_dir)
    if readme_text:
        entry["readme"] = readme_text
    # Version history: PyPI is the authoritative record; when unreachable
    # (offline rebuild) the locally cached index is the fallback, so a
    # re-publish can never silently erase the history the registry holds.
    releases = _pypi_releases(dist)
    if not releases:
        try:
            from ea_cwh import get as catalog_get

            releases = [r for r in ((catalog_get(str(manifest.get("name") or dist)) or {}).get("releases") or []) if isinstance(r, dict)]
        except Exception:
            releases = []
    current = {"version": entry["version"], "artifacts": artifacts, "published_at": entry["published_at"]}
    releases = [r for r in releases if str(r.get("version")) != entry["version"]]
    releases.insert(0, current)
    entry["releases"] = releases[:100]
    # Skill sheets' own front matter, so an uninstalled plugin introduces
    # its skills exactly as the installed copy does.
    details = _read_skill_details(pkg_dir, module)
    if details:
        entry["skill_details"] = details
    info = pkg_dir / "dist" / BUILD_INFO
    info.write_text(json.dumps(entry, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return entry


def cmd_build(args: argparse.Namespace) -> None:
    """Build a single package: policy-check, produce wheel/sdist, write build-info JSON."""
    pkg_dir = Path(args.pkg_dir).resolve()
    entry = _build_one(pkg_dir)
    if getattr(args, "sign", False):
        payload = _sign_pkg(pkg_dir, key=getattr(args, "key", None), create_key=getattr(args, "create_key", False))
        print(f"signed: key_id={payload.get('key_id')} digest={str(payload.get('digest', ''))[:16]}")
    print(f"built {len(entry['artifacts'])} artifact(s); catalog entry -> dist/{BUILD_INFO}")


def cmd_sign(args: argparse.Namespace) -> None:
    """Sign a package directory or verify its existing encre-plugin.sig."""
    pkg_dir = Path(args.pkg_dir).resolve()
    payload = _sign_pkg(
        pkg_dir,
        key=args.key,
        create_key=args.create_key,
        check=args.check,
    )
    if args.check:
        print(f"signature ok: digest={payload.get('digest', '')}")
    else:
        print(f"signed {pkg_dir.name}: key_id={payload.get('key_id')} digest={payload.get('digest', '')}")


def _copy_package_tree(src: Path, dst: Path) -> None:
    ignore = shutil.ignore_patterns("__pycache__", "*.pyc", "dist", "*.egg-info", ".git")
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(src, dst, ignore=ignore, copy_function=shutil.copy2)


def cmd_dev(args: argparse.Namespace) -> None:
    """Install/link a local package into the real Encre data directory."""
    pkg_dir = Path(args.pkg_dir).resolve()
    manifest = _load_manifest(pkg_dir)
    _validate_manifest(manifest)
    if (pkg_dir / "encre-plugin.sig").is_file():
        _sign_pkg(pkg_dir, check=True)
    name = str(manifest.get("name") or "")
    if not name:
        _fail("manifest.name is required")
    data_dir = _default_data_dir(args)
    plugins_dir = data_dir / "plugins"
    plugins_dir.mkdir(parents=True, exist_ok=True)
    target = plugins_dir / name
    if args.link:
        if target.exists() or target.is_symlink():
            if target.is_dir() and not target.is_symlink():
                shutil.rmtree(target)
            else:
                target.unlink()
        try:
            os.symlink(pkg_dir, target, target_is_directory=True)
        except OSError as exc:
            _fail(f"cannot create symlink {target}: {exc}; rerun without --link to copy instead")
    else:
        _copy_package_tree(pkg_dir, target)
    ledger = _read_ledger(data_dir)
    prev = ledger.get(name) if isinstance(ledger.get(name), dict) else {}
    ledger[name] = {
        **prev,
        "version": str(manifest.get("version") or ""),
        "source": "user",
        "installed_at": prev.get("installed_at") or __import__("time").strftime("%Y-%m-%dT%H:%M:%S%z"),
        "enabled": prev.get("enabled", True),
        "pkg_dir": str(target),
    }
    _write_ledger(data_dir, ledger)
    print(f"installed {name} v{manifest.get('version', '')} -> {target}")
    print("discovery auto-activates by default; if Encre is already running use Hot Reload or restart it")


def cmd_uninstall(args: argparse.Namespace) -> None:
    """Remove a locally installed plugin directory and its ledger record."""
    data_dir = _default_data_dir(args)
    plugins_dir = (data_dir / "plugins").resolve()
    ledger = _read_ledger(data_dir)
    name = args.name
    record = ledger.get(name) if isinstance(ledger.get(name), dict) else {}
    target = Path(str(record.get("pkg_dir") or (plugins_dir / name))).resolve()
    if not str(target).startswith(str(plugins_dir) + os.sep):
        _fail(f"refusing to remove path outside {plugins_dir}: {target}")
    if target.is_symlink() or target.is_file():
        target.unlink()
    elif target.is_dir():
        shutil.rmtree(target)
    if name in ledger:
        ledger.pop(name, None)
        _write_ledger(data_dir, ledger)
    else:
        _fail(f"plugin {name!r} is not in the installed ledger ({_ledger_path(data_dir)})")
    print(f"uninstalled {name}")


def cmd_set_enabled(args: argparse.Namespace, enabled: bool) -> None:
    """Toggle a plugin's persisted enabled flag in the installed ledger."""
    data_dir = _default_data_dir(args)
    ledger = _read_ledger(data_dir)
    name = args.name
    rec = ledger.get(name)
    if not isinstance(rec, dict):
        target = data_dir / "plugins" / name
        if not target.is_dir():
            _fail(f"plugin {name!r} is not installed under {data_dir / 'plugins'}")
        rec = {"version": "", "source": "user", "enabled": True, "pkg_dir": str(target)}
    rec["enabled"] = bool(enabled)
    ledger[name] = rec
    _write_ledger(data_dir, ledger)
    verb = "enabled" if enabled else "disabled"
    print(f"{verb} {name} in ledger; restart or hot-reload Encre to apply live")


def cmd_status(args: argparse.Namespace) -> None:
    """Show installed ledger and last discovered snapshot for a plugin."""
    data_dir = _default_data_dir(args)
    ledger = _read_ledger(data_dir)
    cache_path = data_dir / "plugins" / "state" / "cache.json"
    states: dict[str, Any] = {}
    try:
        raw = json.loads(cache_path.read_text(encoding="utf-8"))
        for entry in raw.get("plugins") or []:
            if isinstance(entry, dict) and entry.get("name"):
                states[str(entry["name"])] = entry
    except (OSError, json.JSONDecodeError):
        pass
    names = [args.name] if args.name else sorted(set(ledger) | set(states))
    rows = []
    for name in names:
        rec = ledger.get(name) if isinstance(ledger.get(name), dict) else {}
        st = states.get(name) if isinstance(states.get(name), dict) else {}
        rows.append(
            {
                "name": name,
                "installed": bool(rec),
                "enabled": rec.get("enabled", True) if rec else None,
                "version": rec.get("version") or st.get("version", ""),
                "state": st.get("state", "unknown"),
                "failed_reason": st.get("failed_reason") or st.get("error") or "",
            }
        )
    if args.json:
        print(json.dumps(rows, indent=2, ensure_ascii=False))
    else:
        if not rows:
            print("no plugins installed or discovered")
            return
        for row in rows:
            print(f"{row['name']}  installed={row['installed']} enabled={row['enabled']} state={row['state']} version={row['version']}")


def cmd_logs(args: argparse.Namespace) -> None:
    """Tail the Encre runtime log from the active data directory."""
    data_dir = _default_data_dir(args)
    log_path = data_dir / "encre.log"
    if not log_path.is_file():
        _fail(f"log not found: {log_path}")
    lines = log_path.read_text(encoding="utf-8", errors="replace").splitlines()
    print("\n".join(lines[-max(1, int(args.lines)) :]))


# ── vendor (batch build the official packages) ────────────────────────


def cmd_vendor(args: argparse.Namespace) -> None:
    """Batch-build every official EA package into a registry-ready staging directory.

    Walks ``--src`` for ``ea-tool-*`` / ``ea-skill-*`` / ``ea-plugin-*``
    directories, builds each wheel with the vendor tier gate (bundled
    ``system-default`` allowed), and drops ``catalog.d/<name>.json`` + the
    wheels under ``--out``.  This is a GENERATOR: it never uploads to PyPI
    or opens a PR — run ``encre-plugin publish`` (or the registry PR flow)
    per package after reviewing the staging output.
    """
    src = Path(args.src).resolve()
    out = Path(args.out).resolve()
    catalog_dir = out / "catalog.d"
    wheels_dir = out / "wheels"
    catalog_dir.mkdir(parents=True, exist_ok=True)
    wheels_dir.mkdir(parents=True, exist_ok=True)
    if not src.is_dir():
        _fail(f"no such package source: {src}")

    dirs = [
        d
        for d in sorted(src.iterdir())
        if d.is_dir()
        and (d / "pyproject.toml").is_file()
        and d.name.startswith(RESERVED_PREFIXES)
        and (not args.filter or any(f in d.name for f in args.filter))
    ]
    if not dirs:
        _fail(f"no {RESERVED_PREFIXES} packages under {src}")

    built, failed = 0, []
    for pkg in dirs:
        try:
            entry = _build_one(pkg, allowed_tiers=VENDOR_TIERS, no_isolation=not args.isolation)
        except SystemExit:
            failed.append(pkg.name)
            if not args.keep_going:
                _fail(f"{pkg.name} failed (use --keep-going to continue past failures)")
            continue
        name = str(entry["name"])
        (catalog_dir / f"{name}.json").write_text(json.dumps(entry, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        for fname in entry["artifacts"]:
            src_file = pkg / "dist" / fname
            if src_file.is_file():
                shutil.copy2(src_file, wheels_dir / fname)
        built += 1

    print(f"vendor build: {built} built, {len(failed)} failed -> {out}")
    if failed:
        print("failed packages: " + ", ".join(failed), file=sys.stderr)
    print(
        "next: review catalog.d/, then `encre-plugin publish` each wheel "
        "(twine + registry PR); or point the registry CI at this staging dir."
    )


# ── verify ────────────────────────────────────────────────────────────


def _scan_wheel_imports(wheel: Path) -> dict[str, list[str]]:
    """Run the import-compliance scan over every ``.py`` file inside a built wheel.

    The wheel — not the source tree — is what ships, so the gate reads the
    archive members directly and keys violations by member name.

    Args:
        wheel: Path to the ``.whl`` built by ``encre-plugin build``.

    Returns:
        Mapping of archive member name to its import violations; empty when
        every ``encre.*`` import sits under :data:`ALLOWED_IMPORT_ROOTS`.
    """
    sources: dict[str, str] = {}
    with zipfile.ZipFile(wheel) as zf:
        for name in zf.namelist():
            if name.endswith(".py"):
                sources[name] = zf.read(name).decode("utf-8", errors="replace")
    return check_import_compliance_tree(sources)


def _require_import_compliance(wheel: Path) -> None:
    """Fail when *wheel* imports an ``encre.*`` module that is not public API."""
    violations = _scan_wheel_imports(wheel)
    if violations:
        detail = "\n".join(f"  {path}: {msg}" for path, msgs in violations.items() for msg in msgs)
        _fail(
            "import compliance violations — plugins may only import "
            f"{', '.join(ALLOWED_IMPORT_ROOTS)} (other encre.* modules are host-internal):\n{detail}"
        )


def cmd_verify(args: argparse.Namespace) -> None:
    """Install the built wheel into an isolated venv and probe the entry-point factory.

    The probe venv uses ``--system-site-packages`` so the Encre Agent SDK
    (not yet on PyPI during the 0.5.x transition) remains visible.  The probe
    imports the entry-point factory, constructs the plugin, and validates the
    probed manifest against the host's plugin contract.

    Gates, in order: manifest schema, declarative UI references, wheel UI
    assets, the plugin UI contract over the packed frontend, import compliance,
    isolated install, and the entry-point probe.
    """
    pkg_dir = Path(args.pkg_dir).resolve()
    py = read_pyproject(pkg_dir)
    source_manifest = _load_manifest(pkg_dir)
    _validate_manifest(source_manifest)
    _validate_ui_references(source_manifest, pkg_dir)
    ep = find_ea_entrypoint(py)
    if ep is None:
        _fail("no ea.plugins entry point to verify")
    wheels = sorted((pkg_dir / "dist").glob("*.whl"))
    if not wheels:
        _fail("no wheel in dist/ — run `encre-plugin build` first")
    _verify_wheel_digest(wheels[-1], pkg_dir)
    _verify_wheel_ui_assets(wheels[-1], source_manifest)
    _scan_wheel_ui_contract(wheels[-1])
    _require_import_compliance(wheels[-1])
    sig = pkg_dir / "encre-plugin.sig"
    if sig.is_file():
        signed = _sign_pkg(pkg_dir, check=True)
        print(f"signature ok: key_id={signed.get('key_id', '')} digest={str(signed.get('digest', ''))[:16]}")
    else:
        print("note: package is unsigned (no encre-plugin.sig); runtime will fall back to first-run digest pinning")
    tmp = Path(tempfile.mkdtemp(prefix="ea-verify-"))
    try:
        py_bin = "Scripts/python.exe" if os.name == "nt" else "bin/python"
        host = _host_python()
        # System site-packages stay visible: the probe venv must prove the
        # WHEEL is well-formed, not re-resolve the Encre Agent SDK (which is
        # not on PyPI yet during the 0.5.x transition — a bare venv could
        # only fail for reasons unrelated to the package under test).
        r = _run([host, "-m", "venv", "--system-site-packages", str(tmp)])
        if r.returncode != 0:
            _fail(f"venv creation failed: {r.stderr}")
        venv_py = tmp / py_bin
        r = _run([str(venv_py), "-m", "pip", "install", "--quiet", str(wheels[-1])] + (["--no-deps"] if args.no_deps else []))
        if r.returncode != 0:
            _fail(f"wheel install failed:\n{r.stderr}")
        r = _run([str(venv_py), "-c", _PROBE, ep[1]])
        if r.returncode != 0:
            hint = ""
            if "No module named 'encre'" in r.stderr or "ModuleNotFoundError" in r.stderr:
                hint = (
                    "\n  hint: the probe venv cannot see the Encre Agent SDK — until "
                    "`encre-harness` is on PyPI, run verify with\n        PYTHONPATH "
                    "pointing at your local harness/ and core/ source trees."
                )
            _fail(f"entry point probe failed:\n{r.stderr}{hint}")
        manifest = json.loads(r.stdout)
        if not manifest.get("name") or not manifest.get("version"):
            _fail("probe manifest is missing name/version")
        _validate_manifest(manifest)
        # Runtime-equivalent activation through the real Encre registry
        # (manifest, integrity/signature, SDK guard, on_activate lifecycle).
        rt = _run_runtime_script(_RUNTIME_PROBE, [str(pkg_dir), ep[1]], pkg_dir=pkg_dir, cwd=tmp)
        if rt.returncode != 0:
            detail = rt.stderr.strip() or rt.stdout.strip()
            try:
                payload = json.loads(rt.stdout.strip().splitlines()[-1])
                detail = payload.get("reason") or detail
            except Exception:
                payload = {}
            if "No module named 'encre'" in rt.stderr or "ModuleNotFoundError" in rt.stderr:
                _fail(
                    "runtime activation probe needs the Encre runtime on the host "
                    "interpreter (PYTHONPATH to harness/ and core/ in a checkout)\n"
                    f"  {detail}"
                )
            _fail(f"runtime activation probe failed: {detail}")
        print(f"verify ok: {manifest.get('name')} v{manifest.get('version')} imports, activates and declares a valid manifest")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# ── publish ───────────────────────────────────────────────────────────

# Canonical registry (central repository) for the Encre Agent plugin market.
REGISTRY_URL = "https://github.com/mf2023/ea-cwh.git"


def _registry_cache_dir() -> Path:
    """Return the persistent home directory for the CLI-managed registry clone."""
    base = os.environ.get("LOCALAPPDATA") or os.environ.get("XDG_CACHE_HOME")
    root = Path(base) if base else Path.home() / ".cache"
    return root / "encre-plugin-cli" / "registry"


def _resolve_registry(args: argparse.Namespace) -> Path:
    """Resolve or create a local registry checkout for the PR operation.

    A missing cache clone is fetched shallowly from ``--registry-url``; an
    existing one is re-synced onto the remote's default branch so the entry
    commit is always cut from current main.
    """
    import re

    url = args.registry_url
    if not re.fullmatch(r"(https?://|file://|ssh://|git@)[^\s]+", url or ""):
        _fail(f"--registry-url does not look like a git remote: {url!r}")
    if args.registry_dir:
        registry = Path(args.registry_dir).resolve()
        if not (registry / ".git").exists():
            _fail(f"{registry} is not a git checkout")
    else:
        registry = _registry_cache_dir()
        if not (registry / ".git").exists():
            registry.parent.mkdir(parents=True, exist_ok=True)
            r = _run(["git", "clone", "--quiet", url, str(registry)])
            if r.returncode != 0:
                _fail(f"cloning the registry failed:\n{r.stderr}")
    for cmd in (
        ["git", "fetch", "--quiet", "origin"],
        ["git", "checkout", "--quiet", "-f", "main"],
        ["git", "reset", "--quiet", "--hard", "origin/main"],
    ):
        r = _run(cmd, cwd=registry)
        if r.returncode != 0:
            _fail(f"`{' '.join(cmd)}` in {registry} failed:\n{r.stderr}")
    return registry


def cmd_publish(args: argparse.Namespace) -> None:
    """Upload the built wheel to PyPI and open a catalog PR against the registry.

    Reads ``dist/ea-build-info.json`` (produced by ``build``) for the catalog
    entry and artifact list.  ``--dry-run`` prints the payload without acting.
    ``--no-upload`` skips twine and only opens the registry PR.

    Publishing re-runs the manifest, plugin UI contract and import gates on the
    wheel that is about to be uploaded, so "built once, published later" cannot
    smuggle a changed artifact past the build-time checks.
    """
    pkg_dir = Path(args.pkg_dir).resolve()
    info_path = pkg_dir / "dist" / BUILD_INFO
    if not info_path.exists():
        _fail(f"dist/{BUILD_INFO} missing — run `encre-plugin build` first")
    entry = json.loads(info_path.read_text(encoding="utf-8"))
    dist_files = [str(f) for f in sorted((pkg_dir / "dist").iterdir()) if f.suffix in {".whl", ".gz"}]
    if args.dry_run:
        print(f"[dry-run] would upload: {dist_files}")
        print(json.dumps(entry, indent=2, ensure_ascii=False))
        return
    # Build -> validate -> upload.  The shipped wheel is re-gated here instead
    # of trusting the build step: what a publisher uploads is what every user
    # installs, so the contract, import and manifest checks must all pass again.
    wheels = sorted((pkg_dir / "dist").glob("*.whl"))
    if not wheels:
        _fail("no wheel in dist/ — run `encre-plugin build` first")
    _validate_manifest(_load_manifest(pkg_dir))
    _verify_wheel_digest(wheels[-1], pkg_dir)
    _scan_wheel_ui_contract(wheels[-1])
    _require_import_compliance(wheels[-1])
    if (pkg_dir / "encre-plugin.sig").is_file():
        _sign_pkg(pkg_dir, check=True)
    if args.no_upload:
        print("skipping PyPI upload (--no-upload); registry PR half only")
    else:
        host = _host_python()
        _ensure_pytools(host, "twine")
        r = _run([host, "-m", "twine", "upload", *dist_files])
        if r.returncode != 0:
            _fail(f"twine upload failed:\n{r.stdout}\n{r.stderr}")
        print(f"uploaded {entry['pypi_package']} {entry['version']} to PyPI")
    registry = _resolve_registry(args)
    _registry_pr(registry, entry)


def _registry_pr(registry: Path, entry: dict[str, Any]) -> None:
    """Drop the catalog entry into the registry checkout and open a PR via gh CLI.

    The branch is cut from origin/main BEFORE the entry is written, so the PR
    can only ever carry the single catalogue file — never leftover worktree
    state.  If ``gh pr create`` fails, the branch is left pushed so the author
    can open the PR manually.
    """
    name, version = str(entry["name"]), str(entry["version"])
    branch = f"publish/{name}-{version}"
    r = _run(["git", "checkout", "-B", branch, "origin/main"], cwd=registry)
    if r.returncode != 0:
        _fail(f"cannot branch the registry checkout:\n{r.stderr}")
    cdir = registry / "catalog.d"
    cdir.mkdir(exist_ok=True)
    target = cdir / f"{name}.json"
    target.write_text(json.dumps(entry, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    rel = str(target.relative_to(registry))
    for cmd in (
        ["git", "add", rel],
        ["git", "commit", "-m", f"catalog: {name} {version}"],
        ["git", "push", "-u", "origin", branch],
    ):
        r = _run(cmd, cwd=registry)
        if r.returncode != 0:
            print(f"warning: `{' '.join(cmd)}` failed:\n{r.stderr}", file=sys.stderr)
            print("entry written locally; open the PR manually", file=sys.stderr)
            return
    body = (
        f"Published `{entry['pypi_package']}=={version}` to PyPI.\n\n"
        f"CI verifies the merged catalog schema and every artifact digest "
        f"against PyPI before this may merge."
    )
    try:
        r = _run(["gh", "pr", "create", "--fill", "--title", f"catalog: {name} {version}", "--body", body, "--head", branch], cwd=registry)
    except FileNotFoundError:
        print("warning: gh CLI not found; branch pushed — open the PR manually", file=sys.stderr)
        return
    if r.returncode != 0:
        print(f"warning: gh pr create failed:\n{r.stderr}", file=sys.stderr)
        print(f"branch `{branch}` pushed — open the PR manually", file=sys.stderr)
    else:
        print(r.stdout.strip())


# ── catalog ───────────────────────────────────────────────────────────


def cmd_catalog_regen(args: argparse.Namespace) -> None:
    """Merge all catalog.d/*.json entry files into a single catalog.json document.

    Imports ``validate_catalog`` from the ``ea_cwh`` package.  Refuses to write
    when validation reports violations.  Sorting by name keeps diffs stable
    across regenerations.
    """
    from ea_cwh import validate_catalog

    registry = Path(args.registry)
    files = sorted((registry / "catalog.d").glob("*.json"))
    if not files:
        _fail(f"no entry files under {registry / 'catalog.d'}")
    entries = [json.loads(f.read_text(encoding="utf-8")) for f in files]
    doc = merge_catalog(entries, registry_url=args.registry_url)
    problems = validate_catalog(doc)
    if problems:
        print("catalog violations (refusing to write):", file=sys.stderr)
        for p in problems:
            print(f"  - {p}", file=sys.stderr)
        raise SystemExit(1)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"wrote {len(doc['plugins'])} entries -> {out}")


def cmd_catalog_check(args: argparse.Namespace) -> None:
    """Validate a catalog.json file against the ea-cwh schema and exit non-zero on violation."""
    from ea_cwh import validate_catalog

    doc = json.loads(Path(args.file).read_text(encoding="utf-8"))
    problems = validate_catalog(doc)
    for p in problems:
        print(f"  - {p}")
    if problems:
        raise SystemExit(1)
    print("catalog ok")


# ── plumbing ──────────────────────────────────────────────────────────


def _now() -> str:
    """Return the current UTC time as an ISO-8601 timestamp with second precision."""
    from datetime import datetime

    return datetime.now(UTC).isoformat(timespec="seconds")


def main(argv: list[str] | None = None) -> None:
    """Top-level CLI entry point: parse subcommands and dispatch to the matching handler.

    Subcommands are registered via argparse subparsers.  Each handler is a
    module-level function referenced by a ``set_defaults(fn=...)`` entry.
    When invoked under ``__main__``, ``sys.exit(main())`` is called so
    SystemExit propagates naturally.
    """
    parser = argparse.ArgumentParser(prog="encre-plugin", description="Encre Agent plugin market unified CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("init", help="scaffold a complete plugin package")
    p.add_argument("name")
    p.add_argument("--dir", help="parent directory (default: cwd)")
    p.add_argument(
        "--kind",
        choices=["ui", "backend", "full", "tool", "skill"],
        default="ui",
        help=(
            "ui (worker js_module, default), backend (tool/command/WS, no panel), "
            "full (working backend + sidebar panel), tool (ea-tool-*), "
            "skill (ea-skill-* with SKILL.md)"
        ),
    )
    p.set_defaults(fn=cmd_init)

    p = sub.add_parser("sdk", help="materialise the plugin UI SDK package")
    p.add_argument("--out", default="encre-plugin-ui-sdk")
    p.set_defaults(fn=cmd_sdk)

    p = sub.add_parser("describe", help="print the live plugin API surface as JSON (read-only)")
    p.set_defaults(fn=cmd_describe)

    p = sub.add_parser("build", help="policy check + plugin UI compile + wheel/sdist + sha256 digests")
    p.add_argument("pkg_dir", nargs="?", default=".")
    p.add_argument("--sign", action="store_true", help="also sign the package after building")
    p.add_argument("--key", help="Ed25519 private key PEM for --sign (default: ~/.encre/signing/ea-plugin-ed25519.pem)")
    p.add_argument("--create-key", action="store_true", help="create the signing key if it does not exist")
    p.set_defaults(fn=cmd_build)

    p = sub.add_parser("sign", help="Ed25519-sign a plugin package or check its signature")
    p.add_argument("pkg_dir", nargs="?", default=".")
    p.add_argument("--key", help="private key PEM (default: ~/.encre/signing/ea-plugin-ed25519.pem)")
    p.add_argument("--create-key", action="store_true", help="create the private key if missing")
    p.add_argument("--check", action="store_true", help="verify the existing sidecar against trusted keys")
    p.set_defaults(fn=cmd_sign)

    for _cmd, _help, _enabled in (
        ("dev", "install/link a local plugin package into the Encre data directory", None),
        ("enable", "enable a plugin in the installed ledger", True),
        ("disable", "disable a plugin in the installed ledger", False),
    ):
        p = sub.add_parser(_cmd, help=_help)
        if _enabled is None:
            p.add_argument("pkg_dir")
            p.add_argument("--data-dir", help="Encre data directory (default: ENCRE_DATA_DIR or ~/.dunimd/encre)")
            p.add_argument("--link", action="store_true", help="symlink instead of copying")
            p.set_defaults(fn=cmd_dev)
        else:
            p.add_argument("name")
            p.add_argument("--data-dir", help="Encre data directory (default: ENCRE_DATA_DIR or ~/.dunimd/encre)")
            p.set_defaults(fn=lambda a, enabled=_enabled: cmd_set_enabled(a, enabled))

    p = sub.add_parser("uninstall", help="remove a locally installed plugin")
    p.add_argument("name")
    p.add_argument("--data-dir", help="Encre data directory (default: ENCRE_DATA_DIR or ~/.dunimd/encre)")
    p.set_defaults(fn=cmd_uninstall)

    p = sub.add_parser("status", help="show installed / discovered plugin state")
    p.add_argument("name", nargs="?")
    p.add_argument("--data-dir", help="Encre data directory (default: ENCRE_DATA_DIR or ~/.dunimd/encre)")
    p.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_status)

    p = sub.add_parser("logs", help="tail the Encre log")
    p.add_argument("-n", "--lines", type=int, default=80)
    p.add_argument("--data-dir", help="Encre data directory (default: ENCRE_DATA_DIR or ~/.dunimd/encre)")
    p.set_defaults(fn=cmd_logs)

    p = sub.add_parser("vendor", help="batch-build the official EA packages into a registry-ready staging dir")
    p.add_argument("--src", default="core/ea_tools", help="official package source tree (default: core/ea_tools)")
    p.add_argument("--out", default="dist/vendor", help="staging output dir (default: dist/vendor)")
    p.add_argument("--filter", action="append", help="only packages whose name contains this substring (repeatable)")
    p.add_argument("--keep-going", action="store_true", help="continue past per-package failures")
    p.add_argument("--isolation", action="store_true", help="build each wheel in a fresh isolated env (slower, needs network)")
    p.set_defaults(fn=cmd_vendor)

    p = sub.add_parser("verify", help="isolated install + entry-point smoke test")
    p.add_argument("pkg_dir", nargs="?", default=".")
    p.add_argument("--no-deps", action="store_true", help="skip dependency resolution")
    p.set_defaults(fn=cmd_verify)

    p = sub.add_parser("publish", help="upload to PyPI + registry PR")
    p.add_argument("pkg_dir", nargs="?", default=".")
    p.add_argument("--registry-dir", help="existing registry checkout (default: cached clone of --registry-url)")
    p.add_argument("--registry-url", default=REGISTRY_URL, help=f"registry git remote (default: {REGISTRY_URL})")
    p.add_argument("--no-upload", action="store_true", help="skip twine; open the registry PR only")
    p.add_argument("--dry-run", action="store_true", help="print instead of uploading")
    p.set_defaults(fn=cmd_publish)

    p = sub.add_parser("catalog", help="central index maintenance")
    csub = p.add_subparsers(dest="catalog_command", required=True)
    c = csub.add_parser("regen", help="merge catalog.d/*.json into catalog.json")
    c.add_argument("--registry", required=True)
    c.add_argument("--out", required=True)
    c.add_argument("--registry-url", default="https://pypi.org")
    c.set_defaults(fn=cmd_catalog_regen)
    c = csub.add_parser("check", help="validate a catalog.json file")
    c.add_argument("file")
    c.set_defaults(fn=cmd_catalog_check)

    args = parser.parse_args(argv)
    args.fn(args)


if __name__ == "__main__":
    main()
