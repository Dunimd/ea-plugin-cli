/**
 * Copyright © 2025-2026 Wenze Wei. All Rights Reserved.
 *
 * This file is part of Encre Agent.
 * The Encre Agent project belongs to the Dunimd Team.
 *
 * Licensed under the Apache License, Version 2.0 (the "License");
 * You may not use this file except in compliance with the License.
 * You may obtain a copy of the License at
 *
 *     http://www.apache.org/licenses/LICENSE-2.0
 *
 * Unless required by applicable law or agreed to in writing, software
 * distributed under the License is distributed on an "AS IS" BASIS,
 * WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
 * See the License for the specific language governing permissions and
 * limitations under the License.
 *
 * DISCLAIMER: Users must comply with applicable AI regulations.
 * Non-compliance may result in service termination or legal liability.
 */
/**
 * Encre Plugin UI SDK — single entry point for every plugin-facing surface.
 *
 * Re-exports the plugin UI contract in one place:
 *   - the `ea-ui-*` control classes (EA_UI_CLASS_MAP),
 *   - module-level components (EA_UI_MODULE_NAMES),
 *   - the JSON-safe RPC methods (EA_UI_RPC_NAMES),
 *   - slots and declarative contributions (PLUGIN_SLOTS and the builders below).
 *
 * The same module runs in both supported plugin frontends:
 *   - worker modules injected with `globalThis.Encre`;
 *   - iframe providers injected with `window.encre`.
 */
import { EA_UI_CLASS_MAP, EA_UI_MODULE_NAMES, EA_UI_RPC_NAMES, EA_UI_IFRAME_RPC_ALLOWLIST, PLUGIN_SLOTS, PLUGIN_LOCATION_KINDS, PLUGIN_CONTRIBUTION_KINDS, PLUGIN_SDK_VERSION, PLUGIN_UI_CONTRACT_VERSION, type EaUiClassAlias, type EaUiModuleName, type EaUiRpcName, type PluginSlotId, type PluginContributionKind, type PluginLocationKind } from "./contract.js";
export { EA_UI_CLASS_MAP, EA_UI_MODULE_NAMES, EA_UI_RPC_NAMES, EA_UI_IFRAME_RPC_ALLOWLIST, PLUGIN_SLOTS, PLUGIN_LOCATION_KINDS, PLUGIN_CONTRIBUTION_KINDS, PLUGIN_SDK_VERSION, PLUGIN_UI_CONTRACT_VERSION, };
export type { EaUiClassAlias, EaUiModuleName, EaUiRpcName, PluginSlotId, PluginContributionKind, PluginLocationKind };
/**
 * Options for an additive {@link setSlot} mount.
 *
 * Without options the call takes the slot over (the original behaviour).
 * With `mode: "append"` the fragment is mounted at `anchor` instead — an
 * element id or any CSS selector — so a plugin can place UI in a position
 * it declares rather than only in a first-party slot.
 */
export interface SlotOptions {
    /** `"append"` mounts additively at `anchor`; omitted replaces the slot. */
    mode?: "append";
    /** Anchor element id or CSS selector (defaults to the slot id). */
    anchor?: string;
    /** Location kind used for layout and styling. */
    kind?: PluginLocationKind;
    /** Sort order among sibling fragments at the same anchor. */
    order?: number;
    /** Optional title shown by section/tab/panel locations. */
    title?: string;
    /** Optional icon (EA-UI icon alias) for the location. */
    icon?: string;
}
export interface PluginWorkerHost {
    /** Plugin id injected by the worker preamble; authorises actions.send. */
    plugin?: string;
    ui?: {
        render?: (html: string) => unknown;
        setSlot?: (slot: string, html: string, opts?: SlotOptions | null) => unknown;
    };
    eaui?: {
        call?: (name: string, ...args: unknown[]) => Promise<unknown>;
    };
    actions?: {
        send?: (kind: string, plugin: string, action: string, payload?: unknown, requestId?: string) => unknown;
    };
    on?: (event: string, cb: (detail: unknown) => void) => void | (() => void);
}
export interface PluginIframeHost {
    base?: string;
    provider?: Record<string, unknown>;
    post?: (type: string, payload?: unknown) => void;
    call?: (name: string, ...args: unknown[]) => Promise<unknown>;
    on?: (event: string, cb: (detail: unknown) => void) => void;
}
export interface PluginDomEvent {
    /** `data-eaui-action` value from the clicked/changed element. */
    action: string;
    /** Parsed `data-eaui-payload` JSON (or `{}`). */
    payload: Record<string, unknown>;
    /** `data-eaui-value`, or the element's `value`/`checked`. */
    value: unknown;
    /** Lower-case tag name of the originating element. */
    tag: string;
}
export interface PluginUiDefinition {
    plugin?: string;
    /** Worker modules only: markup that replaces the plugin's own root element. */
    render?: () => string;
    /** Named slot overrides: slot id to markup producer. */
    slots?: Partial<Record<PluginSlotId, () => string>>;
    /** Sink for backend `plugin_ui_result` events and EA-UI callbacks. */
    onAction?: (event: {
        kind: string;
        action?: string;
        data?: unknown;
        ok?: boolean;
    }) => void;
    /**
     * Worker modules only: receives delegated click/input/change events from
     * elements carrying `data-eaui-action`. The worker has no DOM, so this is
     * how rendered markup becomes interactive.
     */
    onDom?: (event: PluginDomEvent) => void;
}
export interface PluginSettingsRow {
    id: string;
    type: "toggle" | "select" | "text" | "number" | "textarea" | "color" | "button";
    label: string;
    desc?: string;
    key?: string;
    options?: {
        id: string;
        label: string;
    }[];
    default?: string | boolean;
    placeholder?: string;
    min?: number;
    max?: number;
    step?: number;
    rows?: number;
    action?: string;
    button_label?: string;
}
export interface PluginContribution<T = Record<string, unknown>> {
    kind: PluginContributionKind;
    spec: T;
}
/**
 * Return the worker-module host bridge (`globalThis.Encre`), or null outside a worker.
 * @returns The worker host bridge, or `null` when the SDK is not running in a worker module.
 */
export declare function workerHost(): PluginWorkerHost | null;
/**
 * Return the iframe provider host bridge (`window.encre`), or null outside an iframe.
 * @returns The iframe host bridge, or `null` when the SDK is not running in an iframe provider.
 */
export declare function iframeHost(): PluginIframeHost | null;
/**
 * Return whichever host bridge is present, preferring the worker bridge.
 * @returns The worker bridge when present, otherwise the iframe bridge, otherwise `null`.
 */
export declare function host(): PluginWorkerHost | PluginIframeHost | null;
/**
 * Whether the SDK is running inside a worker module.
 * @returns `true` when `globalThis.Encre` is present.
 */
export declare function isWorkerRuntime(): boolean;
/**
 * Whether the SDK is running inside an iframe provider.
 * @returns `true` when only `window.encre` is present (no worker bridge).
 */
export declare function isIframeRuntime(): boolean;
/**
 * Replace the plugin's own worker root element with `html`.
 * @param html The validated markup to render into the plugin root.
 * @throws When the SDK is not running in a worker module or the markup fails validation.
 */
export declare function render(html: string): void;
/**
 * Take over one first-party slot with `html`, or mount it additively.
 * @param slot The slot id to populate (see {@link PluginSlotId}).
 * @param html The validated markup to place in the slot.
 * @param opts Optional additive mount (`mode: "append"` + `anchor`).
 * @throws When the slot is not in the contract, the anchor or location kind is
 *   invalid, no worker or iframe bridge is available, or the markup fails validation.
 */
export declare function setSlot(slot: string, html: string, opts?: SlotOptions): void;
/**
 * Invoke an EA-UI method by its stable contract name.
 * @param name The stable RPC method name from the plugin UI contract.
 * @param args Arguments forwarded to the EA-UI method.
 * @returns The method result, resolved through the active host bridge.
 * @throws When no bridge is present, the method is not allowed for iframe providers, or it times out.
 */
export declare function call<T = unknown>(name: EaUiRpcName, ...args: unknown[]): Promise<T>;
export declare const actions: {
    /**
     * Send a typed action to the owning plugin's backend handler.
     * @param kind The action kind used to route the action.
     * @param action The action id to be handled by the plugin backend.
     * @param payload Optional structured payload for the action.
     * @param plugin Optional plugin id; defaults to the worker's own plugin id when available.
     * @param requestId Optional correlation id echoed back on the result frame.
     * @throws When kind or action is empty, or no host bridge is present.
     */
    send(kind: string, action: string, payload?: Record<string, unknown>, plugin?: string, requestId?: string): void;
};
/**
 * Send an action and await its `plugin_ui_result`, correlated by request id.
 *
 * `actions.send` is fire-and-forget and every UI sees every result; this
 * helper adds a correlation id so a plugin can load its own state at mount
 * time (e.g. read persisted notes) without matching on action names.
 *
 * @param kind The action kind used to route the action.
 * @param action The action id to be handled by the plugin backend.
 * @param payload Optional structured payload for the action.
 * @param opts Optional plugin id and timeout override.
 * @returns The `data` field of the matching result frame.
 * @throws When no bridge is present, the backend reports failure, or the timeout elapses.
 */
export declare function request<T = unknown>(kind: string, action: string, payload?: Record<string, unknown>, opts?: {
    plugin?: string;
    timeoutMs?: number;
}): Promise<T>;
/**
 * Subscribe to host events (`ui_result`, `contributions_changed`, `eaui_event`).
 * @param eventName The host event name to subscribe to.
 * @param cb Callback invoked with the event detail.
 * @throws When no host bridge is present.
 */
export declare function on(eventName: string, cb: (detail: unknown) => void): () => void;
/** Declarative contribution builders; each returns a validated `PluginContribution`. */
export declare const ui: {
    settingsSection(input: {
        title: string;
        icon?: string;
        rows: PluginSettingsRow[];
    }): PluginContribution;
    settingsPage(input: {
        pageId: string;
        title: string;
        icon?: string;
        rows: PluginSettingsRow[];
    }): PluginContribution;
    contextMenu(input: {
        label: string;
        surface?: string;
        icon?: string;
        danger?: boolean;
        action?: string;
    }): PluginContribution;
    searchMode(input: {
        id: string;
        label: string;
        description?: string;
        icon?: string;
    }): PluginContribution;
    theme(css: string): PluginContribution;
    override(input: {
        slot: string;
        template: string;
        priority?: number;
    }): PluginContribution;
    jsModule(input: {
        path?: string;
        code?: string;
    }): PluginContribution;
};
/**
 * Define a worker/iframe plugin UI. Worker modules call this at module scope;
 * iframe providers can use the same file (render() is skipped where the host
 * owns the document).
 * @param definition The plugin UI definition.
 * @returns The same definition, after wiring actions, render, and slots.
 * @throws When the definition is not an object.
 */
export declare function definePluginUi(definition: PluginUiDefinition): PluginUiDefinition;
