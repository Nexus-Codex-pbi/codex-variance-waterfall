"use strict";

/**
 * Small multiples: the pure panel model. No DOM, no Power BI host.
 *
 * Input is the delivered categorical payload resolved by ROLE (category, panel, startValue, variance).
 * Output is one model per panel: validated opening, the panel's steps in delivered order with their
 * original row indexes, compensated running totals, the reconstructed levels Style A draws, panel
 * ordering, the overflow rule and the scale domain. visual.ts turns this into identities and DOM.
 *
 * Rules (decisions recorded with the build, card #1137):
 *   - Panels partition by TYPED identity: number 1, text "1" and null are three panels; null gets an
 *     explicit label from the caller.
 *   - The opening is validated WITHIN each panel: a bound blank/text opening or two different openings
 *     invalidate only that panel, which keeps its slot and says why.
 *   - Variance coercion is the legacy 1180.2.4 rule (579e51f): blank / non-numeric / non-finite is an
 *     unusable reading, counted and disclosed, never a zero. A real zero is a usable step.
 *   - Steps stay in delivered order (the legacy category sort is stored but inactive here), so every
 *     style reconstructs the same levels from the same deltas.
 *   - Running totals use Neumaier compensated summation; any non-finite running total is an overflow
 *     diagnostic, never a coordinate.
 */

export type SmStyle = "baselineBars" | "verticalBridge" | "horizontalRanked";
export type PanelSort = "data" | "netChange" | "endTotal" | "alphabetical";
export type PanelOverflow = "disclose" | "sumOther";

/** Bounds every pane numeric is clamped to; the capabilities validators carry the same numbers. */
export const SM_LIMITS = {
    columnsMin: 0, columnsMax: 12, columnsDefault: 2,
    maxPanelsMin: 1, maxPanelsMax: 36, maxPanelsDefault: 12,
    /** Steps drawn per panel (the legacy Max Categories, clamped): bounds rendered marks. */
    stepsMin: 1, stepsMax: 30,
} as const;

export interface SmSettings {
    style: SmStyle;
    columns: number;           // 0 = automatic
    maxPanels: number;
    independentScales: boolean;
    panelSort: PanelSort;      // the EFFECTIVE order (Style C forces netChange)
    panelOverflow: PanelOverflow;
    stepsPerPanel: number;
}

const STYLES: SmStyle[] = ["baselineBars", "verticalBridge", "horizontalRanked"];
const SORTS: PanelSort[] = ["data", "netChange", "endTotal", "alphabetical"];
const OVERFLOWS: PanelOverflow[] = ["disclose", "sumOther"];

function pick<T extends string>(value: unknown, allowed: T[], fallback: T): T {
    return typeof value === "string" && (allowed as string[]).indexOf(value) >= 0 ? value as T : fallback;
}

function clampInt(value: unknown, min: number, max: number, fallback: number): number {
    if (typeof value !== "number" || !Number.isFinite(value)) return fallback;
    return Math.min(max, Math.max(min, Math.floor(value)));
}

/** Persisted values -> effective settings. Missing or invalid values fall back to the defaults;
 *  out-of-range numerics are clamped. Nothing here writes back to the report. */
export function resolveSmSettings(raw: {
    style?: unknown; columns?: unknown; maxPanels?: unknown; independentScales?: unknown;
    panelSort?: unknown; panelOverflow?: unknown; maxCategories?: unknown;
}): SmSettings {
    const style = pick(raw.style, STYLES, "verticalBridge");
    const sort = pick(raw.panelSort, SORTS, "data");
    return {
        style,
        columns: clampInt(raw.columns, SM_LIMITS.columnsMin, SM_LIMITS.columnsMax, SM_LIMITS.columnsDefault),
        maxPanels: clampInt(raw.maxPanels, SM_LIMITS.maxPanelsMin, SM_LIMITS.maxPanelsMax, SM_LIMITS.maxPanelsDefault),
        independentScales: raw.independentScales === true,
        panelSort: style === "horizontalRanked" ? "netChange" : sort,
        panelOverflow: pick(raw.panelOverflow, OVERFLOWS, "disclose"),
        stepsPerPanel: clampInt(raw.maxCategories, SM_LIMITS.stepsMin, SM_LIMITS.stepsMax, 10),
    };
}

/** The legacy 1180.2.4 reading rule, unchanged: blank, non-numeric and non-finite are null. */
export function asNumberOrNull(raw: unknown): number | null {
    if (raw === null || raw === undefined) return null;
    if (typeof raw === "string" && raw.trim() === "") return null;
    const n = typeof raw === "number" ? raw : Number(raw);
    return Number.isFinite(n) ? n : null;
}

/** Typed identity key: number 1, text "1", boolean and null never collide. */
export function typedKey(value: unknown): string {
    if (value === null || value === undefined) return "null";
    if (value instanceof Date) return `d:${value.getTime()}`;
    if (typeof value === "number") return `n:${Object.is(value, -0) ? 0 : value}`;
    if (typeof value === "string") return `s:${value}`;
    return `${typeof value}:${String(value)}`;
}

/** Display text for a grouping value; null when the value is blank (the caller labels it). */
export function labelOf(value: unknown): string | null {
    if (value === null || value === undefined) return null;
    if (value instanceof Date) return value.toISOString().slice(0, 10);
    return String(value);
}

/** Neumaier compensated running sum: the running totals after each term, starting from `start`.
 *  Returns null when any running total is not finite (overflow). */
export function compensatedRunning(start: number, terms: number[]): number[] | null {
    let sum = start, c = 0;
    const out: number[] = [];
    for (const term of terms) {
        const t = sum + term;
        if (Math.abs(sum) >= Math.abs(term)) c += (sum - t) + term;
        else c += (term - t) + sum;
        sum = t;
        const value = sum + c;
        if (!Number.isFinite(value) || !Number.isFinite(sum)) return null;
        out.push(value);
    }
    return out;
}

/** Compensated total of a list (null on overflow). */
export function compensatedSum(terms: number[]): number | null {
    if (!terms.length) return 0;
    const running = compensatedRunning(0, terms);
    return running ? running[running.length - 1] : null;
}

export type PanelStatus = "ok" | "noOpening" | "inconsistentOpening" | "overflow" | "otherIncomplete";

export interface BridgeStep {
    /** Unique within the render: panel key + original row ("#other" for the aggregate). */
    key: string;
    label: string;
    /** Original delivered row index; -1 for the aggregate Other step and the anchors. */
    rowIndex: number;
    kind: "start" | "positive" | "negative" | "zero" | "other" | "end";
    value: number;
    cumStart: number;
    cumEnd: number;
    /** Count of steps folded into an aggregate Other step. */
    folded: number;
}

export interface Level {
    key: string;
    label: string;
    rowIndex: number;
    /** null when this step's own reading was unusable (drawn as a gap). */
    level: number | null;
    delta: number | null;
    /** An unusable step precedes this one: the level is reconstructed from incomplete deltas. */
    partial: boolean;
}

export interface PanelModel {
    key: string;
    label: string | null;
    /** First delivered row of the panel (its data order and its identity row). */
    firstRow: number;
    rows: number[];
    status: PanelStatus;
    opening: number;
    closing: number;
    net: number;
    /** Bridge for Styles B and C: start, visible steps, optional Other, end. */
    bridge: BridgeStep[];
    /** Reconstructed levels for Style A, every delivered step in order (zero steps keep a level). */
    levels: Level[];
    /** Levels not drawn by Style A (bounded prefix); the header still uses the full endpoint. */
    hiddenLevels: number;
    unusable: number;
    /** Ordered category keys of this panel's usable steps, for shared-axis alignment. */
    stepSignature: string;
    isOther: boolean;
    otherCount: number;
    /** Panels inside an Other panel whose coverage of an aligned category was incomplete. */
    otherPartial: boolean;
    domain: [number, number];
}

export interface PanelInput {
    categoryValues: unknown[];
    panelValues: unknown[];
    startValues: unknown[] | null;
    varianceValues: unknown[];
    blankLabel: string;
    otherLabel: string;
    startLabel: string;
    endLabel: string;
}

interface RawStep { rowIndex: number; catKey: string; label: string; value: number | null; }
interface RawPanel { key: string; raw: unknown; firstRow: number; rows: number[]; steps: RawStep[]; }

/** Partition the delivered rows into panels, in first-appearance order. */
export function partition(input: PanelInput): RawPanel[] {
    const byKey = new Map<string, RawPanel>();
    const order: RawPanel[] = [];
    const n = Math.min(input.categoryValues.length, input.panelValues.length, input.varianceValues.length);
    for (let i = 0; i < n; i++) {
        const raw = input.panelValues[i];
        const key = typedKey(raw);
        let panel = byKey.get(key);
        if (!panel) {
            panel = { key, raw, firstRow: i, rows: [], steps: [] };
            byKey.set(key, panel);
            order.push(panel);
        }
        panel.rows.push(i);
        const cat = input.categoryValues[i];
        panel.steps.push({ rowIndex: i, catKey: typedKey(cat), label: labelOf(cat) ?? "", value: asNumberOrNull(input.varianceValues[i]) });
    }
    return order;
}

function domainOf(values: number[]): [number, number] {
    let lo = 0, hi = 0;
    for (const v of values) { if (v < lo) lo = v; if (v > hi) hi = v; }
    if (lo === hi) hi = lo + 1;
    return [lo, hi];
}

function emptyModel(raw: RawPanel, label: string | null, status: PanelStatus, unusable: number): PanelModel {
    return {
        key: raw.key, label, firstRow: raw.firstRow, rows: raw.rows, status, opening: 0, closing: 0, net: 0,
        bridge: [], levels: [], hiddenLevels: 0, unusable, stepSignature: "", isOther: false, otherCount: 0,
        otherPartial: false, domain: [0, 1],
    };
}

/** Build one panel's bridge and levels from an opening and its delivered steps. */
function buildPanel(raw: RawPanel, label: string | null, opening: number, input: PanelInput, steps: number, isOther = false, otherCount = 0, otherPartial = false): PanelModel {
    const usable = raw.steps.filter(s => s.value !== null);
    const unusable = raw.steps.length - usable.length;
    const running = compensatedRunning(opening, usable.map(s => s.value as number));
    if (!running) return Object.assign(emptyModel(raw, label, "overflow", unusable), { opening, isOther, otherCount });
    const closing = running.length ? running[running.length - 1] : opening;
    const net = closing - opening;
    if (!Number.isFinite(net)) return Object.assign(emptyModel(raw, label, "overflow", unusable), { opening, isOther, otherCount });

    // Bridge (B and C): the first `steps` usable steps in delivered order, the remainder folded into Other.
    const bridge: BridgeStep[] = [{ key: `${raw.key}|#start`, label: input.startLabel, rowIndex: -1, kind: "start", value: opening, cumStart: 0, cumEnd: opening, folded: 0 }];
    const visible = usable.length > steps ? steps : usable.length;
    for (let i = 0; i < visible; i++) {
        const s = usable[i];
        const before = i === 0 ? opening : running[i - 1];
        const v = s.value as number;
        bridge.push({ key: `${raw.key}|r${s.rowIndex}`, label: s.label, rowIndex: s.rowIndex, kind: v > 0 ? "positive" : v < 0 ? "negative" : "zero", value: v, cumStart: before, cumEnd: running[i], folded: 0 });
    }
    if (usable.length > visible) {
        const rest = usable.slice(visible).map(s => s.value as number);
        const otherValue = compensatedSum(rest);
        const before = visible === 0 ? opening : running[visible - 1];
        bridge.push({ key: `${raw.key}|#other`, label: input.otherLabel, rowIndex: -1, kind: "other", value: otherValue === null ? closing - before : otherValue, cumStart: before, cumEnd: closing, folded: rest.length });
    }
    bridge.push({ key: `${raw.key}|#end`, label: input.endLabel, rowIndex: -1, kind: "end", value: closing, cumStart: 0, cumEnd: closing, folded: 0 });

    // Levels (A): every delivered step, unusable ones kept as gaps so later levels are flagged partial.
    const levels: Level[] = [];
    let k = 0, seenGap = false;
    for (const s of raw.steps) {
        if (s.value === null) {
            levels.push({ key: `${raw.key}|r${s.rowIndex}`, label: s.label, rowIndex: s.rowIndex, level: null, delta: null, partial: seenGap });
            seenGap = true;
            continue;
        }
        levels.push({ key: `${raw.key}|r${s.rowIndex}`, label: s.label, rowIndex: s.rowIndex, level: running[k], delta: s.value, partial: seenGap });
        k++;
    }
    const shownLevels = Math.min(levels.length, steps);
    const domainValues = [opening, closing].concat(running, levels.slice(0, shownLevels).map(l => l.level ?? opening));
    return {
        key: raw.key, label, firstRow: raw.firstRow, rows: raw.rows, status: "ok", opening, closing, net,
        bridge, levels, hiddenLevels: levels.length - shownLevels, unusable,
        stepSignature: usable.map(s => s.catKey).join("\u0001"), isOther, otherCount, otherPartial,
        domain: domainOf(domainValues),
    };
}

/** Validate each panel's opening WITHIN the panel, then build it. */
export function buildPanels(input: PanelInput, steps: number): PanelModel[] {
    return partition(input).map(raw => {
        const label = labelOf(raw.raw);
        const unusable = raw.steps.filter(s => s.value === null).length;
        if (input.startValues) {
            const first = asNumberOrNull(input.startValues[raw.firstRow]);
            if (first === null) return emptyModel(raw, label, "noOpening", unusable);
            for (const row of raw.rows) {
                if (asNumberOrNull(input.startValues[row]) !== first) return emptyModel(raw, label, "inconsistentOpening", unusable);
            }
            return buildPanel(raw, label, first, input, steps);
        }
        return buildPanel(raw, label, 0, input, steps);
    });
}

/** UTF-16 code-unit order (what JavaScript's < does), never locale order: reproducible everywhere. */
function codeUnitCompare(a: string, b: string): number {
    return a < b ? -1 : a > b ? 1 : 0;
}

/** Panel order. Invalid panels (no number to rank by) keep data order after the valid ones. Ties break
 *  on the first delivered row, so a rename never moves a panel past an equal one. */
export function orderPanels(panels: PanelModel[], sort: PanelSort): PanelModel[] {
    const byRow = (a: PanelModel, b: PanelModel) => a.firstRow - b.firstRow;
    const list = panels.slice();
    if (sort === "data") return list.sort(byRow);
    if (sort === "alphabetical") {
        return list.sort((a, b) => {
            if (a.label === null || b.label === null) return a.label === b.label ? byRow(a, b) : a.label === null ? 1 : -1;
            return codeUnitCompare(a.label, b.label) || byRow(a, b);
        });
    }
    const metric = (p: PanelModel) => sort === "netChange" ? p.net : p.closing;
    return list.sort((a, b) => {
        const av = a.status === "ok", bv = b.status === "ok";
        if (av !== bv) return av ? -1 : 1;
        if (!av) return byRow(a, b);
        return (metric(b) - metric(a)) || byRow(a, b);
    });
}

/** Sum the omitted panels into one Other panel (explicit additive choice). Openings sum once per panel;
 *  deltas sum by aligned category key in first-appearance order. A category missing from some panel
 *  stays missing (the Other step is marked partial), never zero-filled. */
export function sumOtherPanel(omitted: PanelModel[], rawInput: PanelInput, steps: number): PanelModel {
    const label = rawInput.otherLabel;
    const fake: RawPanel = { key: "#otherPanel", raw: label, firstRow: omitted.length ? omitted[0].firstRow : 0, rows: [], steps: [] };
    if (omitted.some(p => p.status !== "ok")) {
        return Object.assign(emptyModel(fake, label, "otherIncomplete", 0), { isOther: true, otherCount: omitted.length });
    }
    const keys: string[] = [];
    const sums = new Map<string, { label: string; terms: number[]; panels: number }>();
    let unusable = 0;
    for (const p of omitted) {
        fake.rows.push(...p.rows);
        unusable += p.unusable;
        const seen = new Set<string>();
        for (const row of p.rows) {
            const cat = rawInput.categoryValues[row];
            const value = asNumberOrNull(rawInput.varianceValues[row]);
            if (value === null) continue;
            const key = typedKey(cat);
            let entry = sums.get(key);
            if (!entry) { entry = { label: labelOf(cat) ?? "", terms: [], panels: 0 }; sums.set(key, entry); keys.push(key); }
            entry.terms.push(value);
            if (!seen.has(key)) { entry.panels++; seen.add(key); }
        }
    }
    const opening = compensatedSum(omitted.map(p => p.opening));
    let coverageIncomplete = false;
    for (const key of keys) {
        const entry = sums.get(key);
        const total = compensatedSum(entry.terms);
        if (entry.panels < omitted.length) coverageIncomplete = true;
        // A synthetic negative index keeps step keys unique; it is reset to -1 (no source row) below.
        fake.steps.push({ rowIndex: -(fake.steps.length + 2), catKey: key, label: entry.label, value: total });
    }
    if (opening === null || fake.steps.some(s => s.value === null)) {
        return Object.assign(emptyModel(fake, label, "overflow", unusable), { isOther: true, otherCount: omitted.length });
    }
    const model = buildPanel(fake, label, opening, rawInput, steps, true, omitted.length, coverageIncomplete || unusable > 0);
    // The closing is the compensated total of every omitted opening and delta (= the sum of their
    // closings), computed in ONE pass rather than re-accumulated from the aggregated steps.
    const closing = compensatedSum(omitted.reduce((terms, p) => terms.concat([p.opening], p.levels.filter(l => l.delta !== null).map(l => l.delta as number)), [] as number[]));
    if (closing !== null && model.status === "ok") {
        model.closing = closing;
        model.net = closing - model.opening;
        const end = model.bridge[model.bridge.length - 1];
        end.value = closing; end.cumEnd = closing;
        const last = model.bridge[model.bridge.length - 2];
        if (last && last.kind !== "start") last.cumEnd = closing;
    }
    model.unusable = unusable;
    // Bridge steps of an Other panel have no source row: they are never selectable.
    model.bridge.forEach(b => { b.rowIndex = -1; });
    model.levels.forEach(l => { l.rowIndex = -1; });
    return model;
}

export interface MultiplesModel {
    panels: PanelModel[];         // displayed, in display order (Other last when present)
    totalPanels: number;
    omittedPanels: number;        // panels neither drawn nor summed (disclose)
    summedPanels: number;         // panels folded into Other (sumOther)
    unusableRows: number;
    sharedDomain: [number, number];
    /** Every displayed valid panel has the same ordered step categories. */
    aligned: boolean;
}

export function buildMultiples(input: PanelInput, settings: SmSettings): MultiplesModel {
    const steps = settings.stepsPerPanel;
    const all = orderPanels(buildPanels(input, steps), settings.panelSort);
    let panels = all;
    let omittedPanels = 0, summedPanels = 0;
    if (all.length > settings.maxPanels) {
        if (settings.panelOverflow === "sumOther") {
            const keep = Math.max(0, settings.maxPanels - 1);
            const rest = all.slice(keep);
            panels = all.slice(0, keep).concat([sumOtherPanel(rest, input, steps)]);
            summedPanels = rest.length;
        } else {
            panels = all.slice(0, settings.maxPanels);
            omittedPanels = all.length - settings.maxPanels;
        }
    }
    const valid = panels.filter(p => p.status === "ok");
    let lo = 0, hi = 0;
    valid.forEach(p => { lo = Math.min(lo, p.domain[0]); hi = Math.max(hi, p.domain[1]); });
    if (lo === hi) hi = lo + 1;
    const signatures = valid.map(p => p.stepSignature);
    return {
        panels, totalPanels: all.length, omittedPanels, summedPanels,
        unusableRows: all.reduce((s, p) => s + p.unusable, 0),
        sharedDomain: [lo, hi],
        aligned: signatures.length > 0 && signatures.every(s => s === signatures[0]),
    };
}

/** Overflow-safe linear projection of v from [lo, hi] onto [r0, r1]. Finite for every finite input:
 *  when hi - lo is not representable (e.g. -MAX..MAX) both sides are halved first. */
export function project(v: number, lo: number, hi: number, r0: number, r1: number): number {
    let span = hi - lo, off = v - lo;
    if (!Number.isFinite(span) || !Number.isFinite(off)) { span = hi / 2 - lo / 2; off = v / 2 - lo / 2; }
    const t = span > 0 ? off / span : 0;
    const out = r0 + t * (r1 - r0);
    return Number.isFinite(out) ? out : r0;
}

export interface GridLayout {
    columns: number;
    rows: number;
    panelWidth: number;
    /** Height of the drawing area in each panel (the shared scale's pixel range). */
    plotHeight: number;
    /** True when the panels need more height than the card offers (the grid scrolls). */
    scrolls: boolean;
}

/** Grid geometry. Columns: the setting is a MAXIMUM (0 = automatic) that never squeezes a panel below
 *  minPanelWidth; rows then scroll vertically rather than shrinking plots below minPlotHeight. */
export function computeGrid(width: number, height: number, count: number, columnsSetting: number,
    gap: number, minPanelWidth: number, minPlotHeight: number, maxPlotHeight: number, chromeHeight: number): GridLayout {
    const n = Math.max(1, count);
    const fit = Math.max(1, Math.floor((Math.max(0, width) + gap) / (minPanelWidth + gap)));
    const wanted = columnsSetting > 0 ? columnsSetting : Math.ceil(Math.sqrt(n * Math.max(1, width) / Math.max(1, height)));
    const columns = Math.max(1, Math.min(n, fit, wanted));
    const rows = Math.ceil(n / columns);
    const panelWidth = Math.max(1, (width - gap * (columns - 1)) / columns);
    const free = (height - gap * (rows - 1)) / rows - chromeHeight;
    const plotHeight = Math.max(minPlotHeight, Math.min(maxPlotHeight, Math.floor(free)));
    return { columns, rows, panelWidth, plotHeight, scrolls: free < minPlotHeight };
}
