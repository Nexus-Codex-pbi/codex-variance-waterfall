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
 *   - Net change and every aggregate (Other step, Other panel) are EXACTLY rounded sums of the deltas
 *     (Shewchuk partials), never a difference of rounded endpoints; an intermediate overflow of an
 *     aggregate is rescaled, only an unrepresentable result is the overflow state.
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
    const overflow = pick(raw.panelOverflow, OVERFLOWS, "disclose");
    const maxPanels = clampInt(raw.maxPanels, SM_LIMITS.maxPanelsMin, SM_LIMITS.maxPanelsMax, SM_LIMITS.maxPanelsDefault);
    return {
        style,
        columns: clampInt(raw.columns, SM_LIMITS.columnsMin, SM_LIMITS.columnsMax, SM_LIMITS.columnsDefault),
        // Sum into Other takes one slot for Other: at Max panels 1 it drew only "Other (N panels)" (fix round 4). With
        // it the limit is at least 2, one panel and Other (the pane's description says so).
        maxPanels: overflow === "sumOther" ? Math.max(2, maxPanels) : maxPanels,
        independentScales: raw.independentScales === true,
        panelSort: style === "horizontalRanked" ? "netChange" : sort,
        panelOverflow: overflow,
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

export type PanelValueKind = "number" | "text" | "boolean" | "date" | "other";

function kindOfKey(key: string): PanelValueKind {
    return key.startsWith("n:") ? "number" : key.startsWith("s:") ? "text" : key.startsWith("d:") ? "date"
        : key.startsWith("boolean:") ? "boolean" : "other";
}

/** Display names for the displayed panels, in order. Typed identity keeps number 1 and text "1" (or a
 *  blank and the text "(Blank)") apart, but their captions read alike: only when two shown names collide,
 *  each colliding non-blank, non-Other panel gets its value type ("1 (number)", "1 (text)"); the blank
 *  keeps the blank caption. Anything still alike takes an ordinal. No collision, no change.
 *  Fix round 7 (review 7 item 10): the empty string has its own caption (`empty`, "(Empty text)"), never "", and an
 *  ordinal never lands on a caption another panel already shows: the literal text "7 (text) (1)" kept its name
 *  while the text "7" was numbered onto it. Every caption a panel shows as itself is reserved first; a generated
 *  name that meets one takes the next free ordinal. A text of only spaces counts as empty. */
export function panelDisplayNames(panels: PanelModel[], blank: string, otherName: (n: number) => string,
    kindName: (kind: PanelValueKind) => string, empty = blank): string[] {
    // A text of only spaces reads as empty too (a caption " " shows nothing): it takes the empty caption, numbered
    // apart from the empty string when both are shown. Fix round 8 (review 8 finding 4): "visually empty" includes
    // zero-width characters (a U+200B-only panel announced "Panel: , ..."), and captions are compared as they READ:
    // Unicode canonical composition (NFC), so precomposed "Café" and "Cafe" + U+0301 collide and take ordinals. Display
    // only: the panel keys (selection and data identity) are untouched.
    const isEmpty = (p: PanelModel) => typeof p.label === "string" && visuallyEmpty(p.label);
    const captioned = (p: PanelModel) => p.isOther || p.label === null || isEmpty(p);
    const base = panels.map(p => p.isOther ? otherName(p.otherCount) : p.label === null ? blank : isEmpty(p) ? empty : p.label as string);
    // One reading per distinct caption (fix round 9: 15,000 delivered categories read each caption up to eight times).
    const readings = new Map<string, string>();
    const reads = (n: string) => { let r = readings.get(n); if (r === undefined) { r = readKey(n); readings.set(n, r); } return r; };
    const tally = (names: string[]) => names.reduce((m, n) => m.set(reads(n), (m.get(reads(n)) || 0) + 1), new Map<string, number>());
    const count = (m: Map<string, number>, n: string) => m.get(reads(n)) as number;
    const first = tally(base);
    // No two captions read alike: every panel keeps its caption (what the steps below return in that case, fix round 9).
    if (first.size === base.length) return base;
    const typed = base.map((n, i) => count(first, n) > 1 && !captioned(panels[i])
        ? `${n} ${kindName(kindOfKey(panels[i].key))}` : n);
    const second = tally(typed);
    // A panel showing its own caption (not typed) that no other panel shows the same way keeps it: reserved.
    const own = new Map<string, number>();
    typed.forEach((n, i) => { if (n === base[i]) own.set(reads(n), (own.get(reads(n)) || 0) + 1); });
    const reserved = new Set<string>();
    typed.forEach((n, i) => { if (n === base[i] && own.get(reads(n)) === 1) reserved.add(reads(n)); });
    const used = new Set<string>(typed.filter((n, i) => count(second, n) < 2 && !(n !== base[i] && reserved.has(reads(n)))).map(reads));
    reserved.forEach(n => used.add(n));
    const seen = new Map<string, number>();
    return typed.map((n, i) => {
        const keeps = count(second, n) < 2 || (n === base[i] && reserved.has(reads(n)));
        if (keeps) return n;
        let k = seen.get(reads(n)) || 0;
        let name: string;
        do { k++; name = `${n} (${k})`; } while (used.has(reads(name)));
        seen.set(reads(n), k);
        used.add(reads(name));
        return name;
    });
}

/** Text that shows nothing: whitespace and zero-width or invisible format characters only (fix round 8). */
export function visuallyEmpty(text: string): boolean {
    return /^[\s​-‏⁠-⁤﻿­᠎͏]*$/.test(text);
}

/** How a caption reads, for collisions only (fix round 8): canonical composition (NFC), invisible characters removed. */
export function readKey(text: string): string {
    // ASCII text is its own reading: NFC leaves it unchanged and every removed character is outside ASCII (fix round 9).
    if (!/[^\x00-\x7f]/.test(text)) return text;
    const nfc = typeof text.normalize === "function" ? text.normalize("NFC") : text;
    return nfc.replace(/[​-‏⁠-⁤﻿­᠎͏]/g, "");
}

/** The running totals after each term, starting from `start`: each one the EXACTLY rounded sum of the opening and
 *  every term up to it (the net's own guarantee), so the closing always equals opening + net as displayed.
 *  Fix round 7 (review 7 item 1): Neumaier compensation kept one correction term, and deltas 2^120, 2^54, 1,
 *  -2^120, -2^54 from 0 closed at 0 while the net read +1. The Shewchuk partials are carried from one prefix to
 *  the next (one pass); a prefix whose partials overflow is summed again by exactSum's rescaling path. Returns
 *  null when any running total is not representable (overflow).
 *  Fix round 8 (review 8 finding 1): a summed Other panel's opening and steps are each a sum of several panels'
 *  inputs, and rounding each step's sum before accumulating gave running totals $0 then $3 where the exact balance
 *  is 1 then 3. `start` and each step may therefore be a LIST of original terms: every running total is the exactly
 *  rounded sum of all opening terms and every term of every step up to it. */
export function compensatedRunning(start: number | number[], terms: Array<number | number[]>): number[] | null {
    const startTerms = Array.isArray(start) ? start : [start];
    let partials: number[] | null = startTerms.length === 1 ? [startTerms[0]] : exactPartials(startTerms);
    // Every term so far, in order, for exactSum's rescaling path; built only once the partials overflow (fix round 9:
    // a 15,000-step panel allocated a one-term array per step and copied every term whether or not it was needed).
    let flat: number[] | null = partials ? null : startTerms.slice();
    const out: number[] = [];
    for (let k = 0; k < terms.length; k++) {
        const step = terms[k];
        let value: number | null;
        if (Array.isArray(step)) {
            for (let i = 0; i < step.length; i++) {
                if (flat) flat.push(step[i]);
                else if (partials) { partials = addPartial(partials, step[i]); if (!partials) flat = flatUpTo(startTerms, terms, k, i + 1); }
            }
        } else if (flat) {
            flat.push(step);
        } else if (partials) {
            partials = addPartial(partials, step);
            if (!partials) flat = flatUpTo(startTerms, terms, k, 1);
        }
        value = partials ? roundPartials(partials) : exactSum(flat as number[]);
        if (value === null || !Number.isFinite(value)) return null;
        out.push(value);
    }
    return out;
}

/** The opening terms, every term of the steps before `k`, then the first `count` terms of step k: the flat list
 *  compensatedRunning would have built term by term, rebuilt where the partials first overflow. */
function flatUpTo(startTerms: number[], terms: Array<number | number[]>, k: number, count: number): number[] {
    const flat = startTerms.slice();
    for (let j = 0; j < k; j++) {
        const s = terms[j];
        if (Array.isArray(s)) { for (const t of s) flat.push(t); } else flat.push(s);
    }
    const s = terms[k];
    if (Array.isArray(s)) { for (let i = 0; i < count; i++) flat.push(s[i]); } else flat.push(s);
    return flat;
}

/** One term added to a Shewchuk partials list (a new list); null when an intermediate partial overflows. */
function addPartial(partials: number[], term: number): number[] | null {
    const next: number[] = [];
    let x = term;
    for (let j = 0; j < partials.length; j++) {
        let y = partials[j];
        if (Math.abs(x) < Math.abs(y)) { const t = x; x = y; y = t; }
        const hi = x + y;
        if (!Number.isFinite(hi)) return null;
        const lo = y - (hi - x);
        if (lo !== 0) next.push(lo);
        x = hi;
    }
    next.push(x);
    return next;
}

/** Shewchuk partials of an exact float sum; null when an intermediate partial overflows. */
function exactPartials(terms: number[]): number[] | null {
    const partials: number[] = [];
    for (let x of terms) {
        let i = 0;
        for (let j = 0; j < partials.length; j++) {
            let y = partials[j];
            if (Math.abs(x) < Math.abs(y)) { const t = x; x = y; y = t; }
            const hi = x + y;
            if (!Number.isFinite(hi)) return null;
            const lo = y - (hi - x);
            if (lo !== 0) partials[i++] = lo;
            x = hi;
        }
        partials.length = i;
        partials.push(x);
    }
    return partials;
}

/** The correctly rounded value of a partials list (round-half-even across the partials). */
function roundPartials(p: number[]): number {
    let n = p.length;
    if (!n) return 0;
    let hi = p[--n], lo = 0;
    while (n > 0) {
        const x = hi, y = p[--n];
        hi = x + y;
        lo = y - (hi - x);
        if (lo !== 0) break;
    }
    if (n > 0 && ((lo < 0 && p[n - 1] < 0) || (lo > 0 && p[n - 1] > 0))) {
        const y = lo * 2, x = hi + y;
        if (y === x - hi) hi = x;
    }
    return hi;
}

const SUM_SCALE = Math.pow(2, -64);
/** Below this magnitude, multiplying by SUM_SCALE would drop bits (the result leaves the normal range). */
const SCALE_EXACT_MIN = Math.pow(2, -958);

/** Exactly rounded sum of finite terms. An overflow of an INTERMEDIATE partial (1e308 + 1e308 - 1e308)
 *  is not an answer: the LARGE terms are rescaled by 2^-64 (exact for them), summed exactly, the exact
 *  partials scaled back (exact again), and only then joined with the small terms, which were never
 *  scaled (scaling 1e-310 would flush it to zero). null only when the true sum is not representable. */
export function exactSum(terms: number[]): number | null {
    if (!terms.length) return 0;
    const direct = exactPartials(terms);
    if (direct) {
        const v = roundPartials(direct);
        return Number.isFinite(v) ? v : null;
    }
    const large: number[] = [], small: number[] = [];
    for (const t of terms) (Math.abs(t) >= SCALE_EXACT_MIN ? large : small).push(t);
    const scaled = exactPartials(large.map(t => t * SUM_SCALE));
    if (!scaled) return null;
    const back = scaled.map(q => q / SUM_SCALE);
    if (back.some(q => !Number.isFinite(q))) {
        // The large terms alone total beyond the float range; small terms cannot bring it back.
        return null;
    }
    const joined = exactPartials(back.concat(small));
    if (!joined) return null;
    const v = roundPartials(joined);
    return Number.isFinite(v) ? v : null;
}

/** Exact total of a list (null when the total is not representable). */
export function compensatedSum(terms: number[]): number | null {
    return exactSum(terms);
}

export type PanelStatus = "ok" | "noOpening" | "inconsistentOpening" | "overflow" | "otherIncomplete" | "otherIncompatible";

export interface BridgeStep {
    /** Unique within the render: panel key + original row ("#other" for the aggregate). */
    key: string;
    label: string;
    /** Original delivered row index; -1 for the aggregate Other step and the anchors. */
    rowIndex: number;
    /** "gap": a delivered step whose reading was unusable. It keeps its slot (so steps line up across
     *  panels) at the running level before it, with no value of its own (value 0, never summed). */
    kind: "start" | "positive" | "negative" | "zero" | "gap" | "other" | "end";
    value: number;
    cumStart: number;
    cumEnd: number;
    /** Count of steps folded into an aggregate Other step. */
    folded: number;
    /** The value or running total rests on incomplete input: an unusable row precedes it, or (in the
     *  aggregate Other panel) not every summed panel has this step. */
    partial: boolean;
    /** Aggregate Other panel: how many summed panels have this step (0 elsewhere). */
    covered: number;
    /** The driver's typed category key (display names only, fix round 8); absent on the anchors and the folded remainder. */
    catKey?: string;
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
    /** The driver's typed category key (display names only, fix round 8). */
    catKey?: string;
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
    /** Ordered category keys of this panel's delivered steps (unusable ones included: they keep their
     *  slot), for shared-axis alignment. */
    stepSignature: string;
    isOther: boolean;
    otherCount: number;
    /** Panels inside an Other panel whose coverage of an aligned category was incomplete. */
    otherPartial: boolean;
    /** Other panel: some summed panel lacks one of the combined steps (a cause of otherPartial that is not
     *  a blank row, so the grid's rows-omitted notice does not cover it). */
    otherCoverage: boolean;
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

/** `terms` (summed Other panel only): the original deltas this step's value sums, carried so every running total is
 *  exact over the inputs (fix round 8), never accumulated from the rounded `value`. */
interface RawStep { rowIndex: number; catKey: string; label: string; value: number | null; covered?: number; partial?: boolean; terms?: number[]; }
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
        otherPartial: false, otherCoverage: false, domain: [0, 1],
    };
}

/** Every original term of `steps` from `from` on, in order (a summed Other step's terms, else its value): the list
 *  `[].concat(...steps.map(termsOf))` built without one array per step (fix round 9). */
function flatTerms(steps: RawStep[], from = 0): number[] {
    const out: number[] = [];
    for (let i = from; i < steps.length; i++) {
        const s = steps[i];
        if (s.terms) { for (const t of s.terms) out.push(t); } else out.push(s.value as number);
    }
    return out;
}

/** Build one panel's bridge and levels from an opening and its delivered steps. */
function buildPanel(raw: RawPanel, label: string | null, opening: number, input: PanelInput, steps: number, isOther = false, otherCount = 0, otherPartial = false, openingTerms?: number[]): PanelModel {
    const usable = raw.steps.filter(s => s.value !== null);
    const unusable = raw.steps.length - usable.length;
    // A summed Other panel carries its original terms (fix round 8): every prefix, the closing, the net and the
    // folded remainder are exact over the inputs. Any other panel has one term per step, as before.
    const running = compensatedRunning(openingTerms ?? opening, usable.map(s => s.terms ?? (s.value as number)));
    if (!running) return Object.assign(emptyModel(raw, label, "overflow", unusable), { opening, isOther, otherCount });
    const closing = running.length ? running[running.length - 1] : opening;
    // Net change is the exact sum of the deltas, never closing - opening: the endpoints are rounded
    // (1e16 + 1 closes at 1e16), the change is still +1 and must rank above +0.5.
    const net = exactSum(flatTerms(usable));
    if (net === null) return Object.assign(emptyModel(raw, label, "overflow", unusable), { opening, isOther, otherCount });

    // A usable step after an unusable row has a running total built on incomplete input.
    const afterGap = new Set<number>();
    let gap = false;
    raw.steps.forEach((s, i) => { if (s.value === null) gap = true; else if (gap) afterGap.add(i); });
    const usableIdx = raw.steps.map((s, i) => s.value === null ? -1 : i).filter(i => i >= 0);
    const stepPartial = (j: number) => afterGap.has(usableIdx[j]) || !!usable[j].partial;

    // Bridge (B and C): the first `steps` DELIVERED steps in order, the usable remainder folded into Other.
    // An unusable step keeps its slot as a gap at the running level before it (as Style A keeps its level
    // slot), so a panel missing one driver still lines up with the other panels' columns.
    const bridge: BridgeStep[] = [{ key: `${raw.key}|#start`, label: input.startLabel, rowIndex: -1, kind: "start", value: opening, cumStart: 0, cumEnd: opening, folded: 0, partial: false, covered: 0 }];
    const slots = Math.min(raw.steps.length, steps);
    let visible = 0;
    for (let d = 0; d < slots; d++) {
        const s = raw.steps[d];
        const before = visible === 0 ? opening : running[visible - 1];
        if (s.value === null) {
            bridge.push({ key: `${raw.key}|r${s.rowIndex}`, label: s.label, rowIndex: s.rowIndex, kind: "gap", value: 0, cumStart: before, cumEnd: before, folded: 0, partial: true, covered: s.covered ?? 0, catKey: s.catKey });
            continue;
        }
        const v = s.value;
        bridge.push({ key: `${raw.key}|r${s.rowIndex}`, label: s.label, rowIndex: s.rowIndex, kind: v > 0 ? "positive" : v < 0 ? "negative" : "zero", value: v, cumStart: before, cumEnd: running[visible], folded: 0, partial: stepPartial(visible), covered: s.covered ?? 0, catKey: s.catKey });
        visible++;
    }
    if (usable.length > visible) {
        const rest = usable.slice(visible).map(s => s.value as number);
        const otherValue = exactSum(flatTerms(usable, visible));
        const before = visible === 0 ? opening : running[visible - 1];
        let restPartial = false;
        for (let j = visible; j < usable.length; j++) restPartial = restPartial || stepPartial(j);
        bridge.push({ key: `${raw.key}|#other`, label: input.otherLabel, rowIndex: -1, kind: "other", value: otherValue === null ? closing - before : otherValue, cumStart: before, cumEnd: closing, folded: rest.length, partial: restPartial, covered: 0 });
    }
    bridge.push({ key: `${raw.key}|#end`, label: input.endLabel, rowIndex: -1, kind: "end", value: closing, cumStart: 0, cumEnd: closing, folded: 0, partial: unusable > 0, covered: 0 });

    // Levels (A): every delivered step, unusable ones kept as gaps so later levels are flagged partial;
    // a step not every summed panel has (aggregate Other) is flagged at that level only.
    const levels: Level[] = [];
    let k = 0, seenGap = false;
    for (const s of raw.steps) {
        if (s.value === null) {
            levels.push({ key: `${raw.key}|r${s.rowIndex}`, label: s.label, rowIndex: s.rowIndex, level: null, delta: null, partial: true, catKey: s.catKey });
            seenGap = true;
            continue;
        }
        levels.push({ key: `${raw.key}|r${s.rowIndex}`, label: s.label, rowIndex: s.rowIndex, level: running[k], delta: s.value, partial: seenGap || !!s.partial, catKey: s.catKey });
        k++;
    }
    const shownLevels = Math.min(levels.length, steps);
    const domainValues = [opening, closing].concat(running, levels.slice(0, shownLevels).map(l => l.level ?? opening));
    return {
        key: raw.key, label, firstRow: raw.firstRow, rows: raw.rows, status: "ok", opening, closing, net,
        bridge, levels, hiddenLevels: levels.length - shownLevels, unusable,
        stepSignature: raw.steps.map(s => s.catKey).join("\u0001"), isOther, otherCount, otherPartial,
        otherCoverage: false, domain: domainOf(domainValues),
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

/** One order consistent with every sequence (each lists its keys in its own order), ties broken by first
 *  appearance; null when the sequences disagree (a cycle: A lists Jan before Feb, B lists Feb first). */
export function mergeOrders(sequences: string[][], firstSeen: (key: string) => number): string[] | null {
    const after = new Map<string, Set<string>>();
    const indegree = new Map<string, number>();
    const touch = (k: string) => { if (!after.has(k)) { after.set(k, new Set()); indegree.set(k, 0); } };
    for (const seq of sequences) {
        seq.forEach(touch);
        for (let i = 1; i < seq.length; i++) {
            const edges = after.get(seq[i - 1]);
            if (!edges.has(seq[i])) { edges.add(seq[i]); indegree.set(seq[i], indegree.get(seq[i]) + 1); }
        }
    }
    // `ready` stays sorted by first appearance (binary insertion), so each pick is the earliest key.
    const ready: string[] = [];
    const insert = (k: string) => {
        let lo = 0, hi = ready.length;
        while (lo < hi) { const mid = (lo + hi) >> 1; if (firstSeen(ready[mid]) < firstSeen(k)) lo = mid + 1; else hi = mid; }
        ready.splice(lo, 0, k);
    };
    indegree.forEach((d, k) => { if (d === 0) insert(k); });
    const out: string[] = [];
    while (ready.length) {
        const k = ready.shift();
        out.push(k);
        after.get(k).forEach(n => { indegree.set(n, indegree.get(n) - 1); if (indegree.get(n) === 0) insert(n); });
    }
    return out.length === indegree.size ? out : null;
}

/** Sum the omitted panels into one Other panel (explicit additive choice). Openings sum once per panel;
 *  deltas sum by category key, in the one step order every summed panel agrees with (otherwise the
 *  panel is the otherIncompatible state). A step some panel lacks stays missing there (that step is
 *  flagged partial with its coverage), never zero-filled. */
export function sumOtherPanel(omitted: PanelModel[], rawInput: PanelInput, steps: number): PanelModel {
    const label = rawInput.otherLabel;
    const fake: RawPanel = { key: "#otherPanel", raw: label, firstRow: omitted.length ? omitted[0].firstRow : 0, rows: [], steps: [] };
    if (omitted.some(p => p.status !== "ok")) {
        return Object.assign(emptyModel(fake, label, "otherIncomplete", 0), { isOther: true, otherCount: omitted.length });
    }
    const sums = new Map<string, { label: string; terms: number[]; panels: number; first: number }>();
    const sequences: string[][] = [];
    // Panels that deliver a row for a category at all (blank or not): a step "missing" only because its row is
    // blank is a blank row (the grid notice), not missing coverage.
    const present = new Map<string, Set<number>>();
    let unusable = 0;
    for (const p of omitted) {
        fake.rows.push(...p.rows);
        unusable += p.unusable;
        const seq: string[] = [];
        const pi = sequences.length;
        for (const row of p.rows) {
            const cat = rawInput.categoryValues[row];
            const value = asNumberOrNull(rawInput.varianceValues[row]);
            const ck = typedKey(cat);
            if (!present.has(ck)) present.set(ck, new Set<number>());
            (present.get(ck) as Set<number>).add(pi);
            if (value === null) continue;
            const key = ck;
            let entry = sums.get(key);
            if (!entry) { entry = { label: labelOf(cat) ?? "", terms: [], panels: 0, first: sums.size }; sums.set(key, entry); }
            entry.terms.push(value);
            if (seq.indexOf(key) < 0) { entry.panels++; seq.push(key); }
        }
        sequences.push(seq);
    }
    // One combined bridge needs ONE step order every summed panel agrees with. Merge the panels' own
    // orders (a step must come after every step a panel lists before it); a cycle means two panels list
    // shared steps in different orders, and no combined bridge exists: the Other panel becomes a state.
    const keys = mergeOrders(sequences, k => (sums.get(k) as { first: number }).first);
    if (!keys) {
        return Object.assign(emptyModel(fake, label, "otherIncompatible", unusable), { isOther: true, otherCount: omitted.length });
    }
    const opening = exactSum(omitted.map(p => p.opening));
    for (const key of keys) {
        const entry = sums.get(key);
        // A synthetic negative index keeps step keys unique; it is reset to -1 (no source row) below.
        fake.steps.push({ rowIndex: -(fake.steps.length + 2), catKey: key, label: entry.label, value: exactSum(entry.terms),
            covered: entry.panels, partial: entry.panels < omitted.length, terms: entry.terms.slice() });
    }
    if (opening === null || fake.steps.some(s => s.value === null)) {
        return Object.assign(emptyModel(fake, label, "overflow", unusable), { isOther: true, otherCount: omitted.length });
    }
    const coverageIncomplete = fake.steps.some(s => s.partial);
    // The original openings and deltas go in as terms (fix round 8, review 8 finding 1): the rounded per-step sums
    // accumulated to $0 then $3 where the exact balance is 1 then 3.
    const model = buildPanel(fake, label, opening, rawInput, steps, true, omitted.length, coverageIncomplete || unusable > 0,
        omitted.map(p => p.opening));
    // The closing is the exact total of every omitted opening and delta (= the sum of their closings),
    // computed in ONE pass rather than re-accumulated from the aggregated steps.
    const deltas = omitted.reduce((terms, p) => terms.concat(p.levels.filter(l => l.delta !== null).map(l => l.delta as number)), [] as number[]);
    const closing = exactSum(omitted.map(p => p.opening).concat(deltas));
    const net = exactSum(deltas);
    if (model.status === "ok" && (closing === null || net === null)) {
        return Object.assign(emptyModel(fake, label, "overflow", unusable), { isOther: true, otherCount: omitted.length });
    }
    if (model.status === "ok") {
        model.closing = closing;
        model.net = net;
        const end = model.bridge[model.bridge.length - 1];
        end.value = closing; end.cumEnd = closing; end.partial = unusable > 0;
        const last = model.bridge[model.bridge.length - 2];
        if (last && last.kind !== "start") last.cumEnd = closing;
    }
    model.unusable = unusable;
    model.otherCoverage = model.status === "ok" && keys.some(k => (present.get(k) as Set<number>).size < omitted.length);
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
    /** Unusable rows behind a DRAWN total: displayed panels with status ok, including an Other drawn as a
     *  sum (its count is the summed panels' rows). Rows in panels not shown, in panels with no totals
     *  (no opening, overflow) or in an Other that could not be summed are not counted: no total on screen
     *  is partial because of them, and "N of M panels not shown" already discloses the hidden panels. */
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
    // The aggregate Other panel sums many panels: on the shared scale it would squeeze every real panel,
    // so it draws on its own scale (and says so) and stays out of the shared domain.
    let lo = 0, hi = 0;
    valid.filter(p => !p.isOther).forEach(p => { lo = Math.min(lo, p.domain[0]); hi = Math.max(hi, p.domain[1]); });
    if (lo === hi) hi = lo + 1;
    const signatures = valid.map(p => p.stepSignature);
    return {
        panels, totalPanels: all.length, omittedPanels, summedPanels,
        unusableRows: panels.filter(p => p.status === "ok").reduce((s, p) => s + p.unusable, 0),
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
