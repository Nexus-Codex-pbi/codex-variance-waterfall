"use strict";

/**
 * Small multiples: the three panel renderers (A Bars against baseline, B Vertical bridge grid,
 * C Horizontal ranked grid) and the grid/notice chrome they share.
 *
 * DOM is built with d3-selection only (createElement/createElementNS), never from markup strings. Every
 * mark carries its datum ({panel, step} / {panel, level}) so visual.ts resolves identities, tooltips and
 * the context menu from the bound data, never from a caption or a sorted position.
 *
 * Layout contract (card #1137 decisions): the card is never scrolled sideways; panels keep a minimum
 * plot size and the grid scrolls vertically past it; leftover height is shared across the rows; panel
 * names wrap to two lines; notices wrap and are never truncated; anything that cannot fit (step value
 * labels, then step names) is abbreviated explicitly or dropped, never squeezed or clipped (the full
 * value stays in the tooltip). High contrast uses only the system foreground/background, no opacity.
 *
 * Same product as the single chart: Quantised Bars draws LED blocks, step value labels ride the
 * direction law, Connector Line and Show End Total are honoured where the look has them.
 */

import * as d3Selection from "d3-selection";
import * as d3Array from "d3-array";
import { MultiplesModel, PanelModel, BridgeStep, Level, SmSettings, project, computeGrid, GridLayout } from "./multiples";

type Div = d3Selection.Selection<HTMLDivElement, unknown, null, undefined>;
type G = d3Selection.Selection<SVGGElement, unknown, null, undefined>;
type Svg = d3Selection.Selection<SVGSVGElement, unknown, null, undefined>;

export interface SmPalette {
    positive: string; negative: string; total: string; connector: string;
    text: string; muted: string; baseline: string; track: string; surface: string;
    /** Zero axis and zero lines (chrome, >= 1.3:1 on the surface). */
    axis: string;
    /** Bars against baseline: the earlier levels' fill (a graphic, >= 3:1 on the surface). */
    driver: string;
    hc: boolean; hcFg: string; hcBg: string;
    /** Bar colour for a delivered row (fx rules resolved by visual.ts); rowIndex -1 = no source row. */
    stepColor: (kind: "positive" | "negative", rowIndex: number) => string;
    /** Soft fill for earlier levels in Style A (a mix toward the surface, never opacity). */
    soften: (hex: string) => string;
    /** Value-label ink, the single chart's resolver: direction ink for steps, theme ink for totals. */
    valueInk: (kind: "positive" | "negative" | "total") => string;
    /** Gridline colour, or null when Show Gridlines is off. */
    gridline: string | null;
    gridlineWidth: number;
    /** Show Background off only: the net figure's ink for a sign (text on the bare page). Absent: the bar colour. */
    netInk?: (sign: 1 | -1) => string;
}

export interface SmFonts {
    family: string; titleSize: number; valueSize: number; valueWeight: string; axisSize: number;
}

/** Datum bound to every focusable mark and panel title. */
export interface SmMarkDatum {
    panel: PanelModel;
    step?: BridgeStep;
    level?: Level;
    /** Fix round 6 (review 6 item 5): set when the mark draws its own value label, so its tooltip and accessible name
     *  print that reading at the label's precision ("Forecast: 1.000K" beside the label "1.000K", never "1.0K"). */
    labelled?: boolean;
}

export interface SmRenderContext {
    root: HTMLDivElement;
    /** Internal (renderMultiples' column search): lay out the grid and count the value labels in view without
     *  drawing any mark (fix round 7, review 7 item 2). */
    measure?: boolean;
    /** Internal: lay the grid out as scrolling whole rows even when it would fit (fix round 7, review 7 item 4). */
    forceScroll?: boolean;
    /** Internal: width taken by the scroll box's vertical scrollbar, kept out of the panels' width (item 3). */
    scrollbar?: number;
    width: number;
    height: number;
    model: MultiplesModel;
    settings: SmSettings;
    barWidthRatio: number;
    palette: SmPalette;
    fonts: SmFonts;
    format: (v: number) => string;
    /** In-plot value-label formats at fewer decimals than `format`, most precise first, down to 0 places (desk4,
     *  certified bug: a step label that does not fit at the format's decimals steps down before it is dropped; the
     *  header, tooltip and accessible name keep the format's decimals). Empty or absent: labels only use `format`. */
    stepFormats?: Array<(v: number) => string>;
    /** Internal (layoutOnce): the value-label format the grid chose, one for every in-plot value label of the grid
     *  (steps and totals alike, so a grid never mixes "+6%" with "+13.0%"). Absent: `format`. */
    stepFormat?: (v: number) => string;
    /** Accessible-text number: the configured format unless it prints a nonzero value as zero (then the
     *  real value), the same rule as the tooltip. */
    exact: (v: number, signed: boolean) => string;
    /** Wrapping warning lines shown above the grid (overflow, partial, host-truncated, independent scale). */
    notices: string[];
    /** The notices that are author hints (edit mode only): the first lines shed when the notices crowd the card. */
    hintNotices?: string[];
    /** Quiet key lines under the grid (what Style A draws, the shared-scale default). */
    keyLines: string[];
    showConnectors: boolean;
    showEndTotal: boolean;
    quantised: boolean;
    endLabel: string;
    /** Strings for the per-panel states. */
    text: {
        noOpening: string; inconsistentOpening: string; overflow: string; otherIncomplete: string;
        otherIncompatible: string; tooSmall: string; noRoom: string; closingCaption: (name: string) => string;
        hiddenLevels: (n: number) => string; partialCoverage: string; independentMarker: string;
        blank: string; otherPanel: (n: number) => string; panelGroup: (label: string, summary: string) => string;
        selectPanel: (label: string) => string;
        /** Key line when the step columns are too narrow for any name (the names stay in the marks' tooltips). */
        namesInTooltip: string;
        /** Cue under a grid that scrolls (the panels do not fit the card at their minimum height). */
        scrollCue: string;
        /** Key line of a Bars against baseline grid too short to draw its bars (it shows headers only). */
        compactKey: string;
        /** Header sub-line "{opening} → {closing}". */
        range: (opening: string, closing: string) => string;
        /** Group summary "{open} to {close}, {net}" (with "partial totals" when the panel rule says so). */
        summary: (open: string, close: string, net: string, partial: boolean) => string;
        /** " (partial)", appended to a total; trimmed when it stands alone in the sub-line. */
        partialMark: string;
        /** The panel's displayed name (title, group label, tooltip): disambiguated when names collide. */
        panelName: (pm: PanelModel) => string;
    };
    selectable: (d: SmMarkDatum) => boolean;
    ariaLabel: (d: SmMarkDatum) => string;
    /** metadata.segment: every closing covers only part of the data and says so. */
    partialTotals: boolean;
    /** Quoted literal text the number format prints around the number (`0.00% "FY25"`: "FY25"). Its digits are not
     *  the number's: a reading is nonzero only by the digits outside it (fix round 7, review 7 item 11). */
    literals?: string[];
}

let formatLiterals: string[] = [];
/** The printed number shows a nonzero digit (outside the format's quoted literals). */
export function showsNonZero(text: string, literals: string[] = formatLiterals): boolean {
    for (const l of literals) if (l) text = text.split(l).join("");
    return /[1-9]/.test(text);
}

/** One rule for "this panel's totals are partial", used by the header marker, the closing labels, the
 *  group summary and the panel/closing tooltips: host-truncated data, a blank measure in the panel, or an
 *  Other with incomplete input. A step's own running total keeps its step-level flag (a running total
 *  before the first gap is complete), and a step's own Change is a delivered value, never marked. */
export function panelPartial(pm: PanelModel, hostTruncated: boolean): boolean {
    return pm.status === "ok" && (hostTruncated || pm.unusable > 0 || pm.otherPartial);
}

const GAP = 12;
const MIN_PANEL_W = 132;
const MIN_PLOT_H = 64;
const MAX_PLOT_H = 360;
/** Horizontal row pitch ceiling: thicker rows stop reading as one bridge. */
const MAX_ROW_H = 36;
/** A lone panel (one panel in the grid) may use the box's height up to these caps instead of leaving an empty band
 *  under a 360 px plot / 36 px rows (follow-up 2). Two or more panels keep MAX_PLOT_H / MAX_ROW_H. */
const LONE_MAX_PLOT_H = 720;
const LONE_MAX_ROW_H = 72;
/** The key collapses to one line when it would take more than this share of the card's height. */
const KEY_MAX_SHARE = 0.25;
/** Past this share of the height the notices shed (fix round 3): author hints first, then each notice folds to one
 *  shortened line (whole text in its hover title and accessible name). Warnings wrap whole below it. */
const NOTES_MAX_SHARE = 0.5;
/** Header: the narrowest title the net may leave beside it before it moves to its own line, and the smallest
 *  font the net is scaled to when a line of its own is still too narrow. */
const MIN_TITLE_W = 48;
/** A scrolling grid on a card too short for one row at MIN_PLOT_H: the plot height its rows may shrink to. */
const MIN_SCROLL_PLOT_H = 24;
/** Bars against baseline needs this much plot to read its level bars: measured at 1024 px wide, a 36 px plot draws
 *  13.7 px bars whose levels differ by under 1 px, a 24 px plot 3 to 4 px slivers; 56 px draws 28 to 30 px bars.
 *  Below it the grid goes compact (headers with opening -> closing and net, no plot). */
const MIN_BASELINE_PLOT_H = 40;
/** The tallest level bar a Bars against baseline scale must be able to draw (tests/sm_overlap_check.py E3). */
const MIN_BASELINE_BAR_H = 16;
const MIN_NET_SIZE = 9;
/** Turned step names: the narrowest column (in name lines) that still takes one, and the longest name (in
 *  font sizes) before it is ellipsized. */
const ROT_NAME_MIN_SLOT = 1.5;
const ROT_NAME_BUDGET = 7;
/** LED geometry of the single chart (drawQuantisedColumn): 9 px blocks, 3 px gaps. */
const SEG = 9, SEG_GAP = 3;
const MIN_LED_SPAN = 3 * SEG + 2 * SEG_GAP;

let hatchSeq = 0;

let canvasCtx: CanvasRenderingContext2D | null = null;
const widthCache = new Map<string, number>();
/** Text width via an offscreen canvas (no layout, no network); memoised per font and text. */
export function measureText(text: string, size: number, family: string, weight = "400"): number {
    const font = `${weight} ${size}px ${family}`;
    const key = `${font}\u0000${text}`;
    const hit = widthCache.get(key);
    if (hit !== undefined) return hit;
    if (!canvasCtx) canvasCtx = document.createElement("canvas").getContext("2d");
    let w: number;
    if (!canvasCtx) {
        w = text.length * size * 0.6;
    } else {
        if (canvasCtx.font !== font) canvasCtx.font = font;
        w = canvasCtx.measureText(text).width;
    }
    if (widthCache.size > 20000) widthCache.clear();
    widthCache.set(key, w);
    return w;
}

/** Split text into at most two lines that fit `width`, breaking only between words. A word wider than
 *  the slot is ellipsized (as the single chart does), never split by characters. */
export function wrapTwo(text: string, width: number, size: number, family: string, weight = "400"): string[] {
    const fits = (s: string) => measureText(s, size, family, weight) <= width;
    if (fits(text)) return [text];
    const words = text.split(/\s+/).filter(Boolean);
    let line1 = "";
    let i = 0;
    for (; i < words.length; i++) {
        const next = line1 ? `${line1} ${words[i]}` : words[i];
        if (!fits(next)) break;
        line1 = next;
    }
    if (!line1) {
        // The first word alone is wider than the slot: ellipsize it; the remaining words take line two.
        line1 = ellipsize(words[0] || text, width, size, family, weight);
        i = 1;
    }
    const rest = words.slice(i).join(" ");
    return rest ? [line1, ellipsize(rest, width, size, family, weight)].filter(Boolean) : [line1];
}

function ellipsize(text: string, width: number, size: number, family: string, weight: string): string {
    if (measureText(text, size, family, weight) <= width) return text;
    let lo = 0, hi = text.length;
    while (lo < hi) {
        const mid = Math.ceil((lo + hi) / 2);
        if (measureText(text.slice(0, mid) + "…", size, family, weight) <= width) lo = mid;
        else hi = mid - 1;
    }
    return lo > 0 ? text.slice(0, lo) + "…" : "";
}

/** A centred label that would cross the panel edge is pinned to that edge instead (never clipped). */
/** The Small multiples key folded to ONE line that ends inside the key's box (fix round 3: a nowrap line cut by CSS
 *  ellipsis still ran its glyphs past the visual at 200 x 150). Lines are kept whole in priority order (the compact
 *  line, then the key lines as given, then the step-names line) while they fit; the first line that does not fit is
 *  shortened at a word with a visible ellipsis, and the rest are dropped. The whole text stays as the line's accessible
 *  name and hover title. Measured on the line itself, so the font in force is the one measured. */
function foldKey(k: Div, lines: string[], color: string, full = lines.join(" ")): void {
    k.selectAll("p").remove();
    k.classed("wf-sm-key-collapsed", true);
    const line = k.append("p").attr("role", "note").attr("aria-label", full).attr("title", full).style("color", color)
        .style("white-space", "nowrap").style("overflow", "hidden");
    const el = line.node() as HTMLParagraphElement;
    const fits = (t: string): boolean => { el.textContent = t; return el.scrollWidth <= el.clientWidth + 0.5; };
    let shown = "";
    for (const next of lines) {
        const joined = shown ? `${shown} ${next}` : next;
        if (fits(joined)) { shown = joined; continue; }
        if (!shown) {
            // Not even the first line fits: its longest word prefix that fits with the ellipsis (at least one word).
            const words = next.split(/\s+/).filter(Boolean);
            let lo = 1, hi = words.length - 1;
            while (lo <= hi) {
                const mid = (lo + hi) >> 1;
                if (fits(`${words.slice(0, mid).join(" ")}…`)) lo = mid + 1; else hi = mid - 1;
            }
            shown = `${words.slice(0, Math.max(1, hi)).join(" ")}…`;
            if (!fits(shown)) shown = "…";
        }
        break;
    }
    el.textContent = shown;
}

/** Shorten `text` at a word, with a visible ellipsis, until it ends inside `el`'s own box (its width, and its height
 *  when that is bounded); the whole text is kept as the hover title and accessible name. Measured on the element. */
export function fitTextToBox(el: HTMLElement, text: string): void {
    const fits = (t: string): boolean => { el.textContent = t; return el.scrollHeight <= el.clientHeight + 0.5 && el.scrollWidth <= el.clientWidth + 0.5; };
    if (fits(text)) return;
    el.setAttribute("title", text);
    el.setAttribute("aria-label", text);
    const words = text.split(/\s+/).filter(Boolean);
    let lo = 1, hi = words.length - 1;
    while (lo <= hi) {
        const mid = (lo + hi) >> 1;
        if (fits(`${words.slice(0, mid).join(" ")}\u2026`)) lo = mid + 1; else hi = mid - 1;
    }
    let shown = `${words.slice(0, Math.max(1, hi)).join(" ")}\u2026`;
    if (!fits(shown)) shown = fits("\u2026") ? "\u2026" : "";
    el.textContent = shown;
}

function keepInside(cx: number, w: number, width: number): [number, "start" | "middle" | "end"] {
    if (cx - w / 2 < 0) return [0, "start"];
    if (cx + w / 2 > width) return [width, "end"];
    return [cx, "middle"];
}

function fg(p: SmPalette, normal: string): string {
    return p.hc ? p.hcFg : normal;
}

function stepFill(p: SmPalette, step: BridgeStep): string {
    if (p.hc) return p.hcFg;
    if (step.kind === "start" || step.kind === "end") return p.total;
    if (step.kind === "other") return step.value >= 0 ? p.positive : p.negative;
    if (step.kind === "zero" || step.kind === "gap") return p.muted;
    return p.stepColor(step.kind, step.rowIndex);
}

/** Value-label ink for a bridge step: the direction law for drivers, theme ink for the totals. */
function stepInk(p: SmPalette, step: BridgeStep): string {
    if (p.hc) return p.hcFg;
    if (step.kind === "end") return p.text;
    if (step.kind === "start") return p.muted;
    if (step.kind === "zero" || step.kind === "gap") return p.muted;
    const positive = step.kind === "positive" || (step.kind === "other" && step.value >= 0);
    return p.valueInk(positive ? "positive" : "negative");
}

/** A signed value label. Fix round 6 (review 6 item 3), the sign rule, symmetric: a label carries a sign only when its
 *  printed number is nonzero. A change that rounds to zero at the display precision reads "0" ("0%") whichever its
 *  direction (the formatter already drops the "-" of a negative that rounds away; "+0%" beside "0%" read as if one
 *  move were real and the other not). Its tooltip and accessible name carry the exact signed value ("+0.08%"). */
function signed(format: (v: number) => string, v: number): string {
    const body = format(v);
    // One sign only: a format that prints its own ("+0.0%;-0.0%") already led with "+" (Desktop report 2026-11-23).
    return (v > 0 && showsNonZero(body) && body.charAt(0) !== "+" ? "+" : "") + body;
}

/** A total's value label in the header's own format (ctx.format, the form the panel's endpoint sub-line uses)
 *  when it fits maxW, else null: the label is dropped, never abbreviated to a coarser unit ("2K" under a header
 *  reading "1.5K" for 1,547). The header and the tooltip keep the value. A suffix (" (partial)") gives way
 *  first: the number without it, since the header's marker and the panel note already say so. desk4: when the grid
 *  stepped its value labels down a decimal (ctx.stepFormat, chosen by layoutOnce only when that draws labels the
 *  format's decimals could not), a total's label takes the same precision as the steps beside it. */
function fitValue(ctx: SmRenderContext, v: number, isSigned: boolean, suffix: string, maxW: number, size: number, weight: string): string | null {
    const fmt = ctx.stepFormat || ctx.format;
    const number = isSigned ? signed(fmt, v) : fmt(v);
    for (const text of suffix ? [number + suffix, number] : [number]) {
        if (measureText(text, size, ctx.fonts.family, weight) <= maxW) return text;
    }
    return null;
}

/** Fitted labels for the opening and closing bars. An abbreviation must not print two different
 *  endpoints alike (1,200 and 1,297 both as "1K" next to a +97 change): then neither label is drawn
 *  (the header sub-line and the tooltip carry the values). */
function fitTotals(items: BridgeStep[], fit: (b: BridgeStep) => string | null, mark: string): Map<BridgeStep, string | null> {
    const out = new Map<BridgeStep, string | null>();
    const start = items.find(b => b.kind === "start"), end = items.find(b => b.kind === "end");
    const st = start ? fit(start) : null, en = end ? fit(end) : null;
    const bare = (t: string) => mark && t.endsWith(mark) ? t.slice(0, -mark.length) : t;
    const alike = start && end && st !== null && en !== null && bare(st) === bare(en) && start.value !== end.value;
    if (start) out.set(start, alike ? null : st);
    if (end) out.set(end, alike ? null : en);
    return out;
}

/** Up to two round values inside the domain (zero excluded: it has its own line), the same in every
 *  panel that shares the domain. */
function gridValues(domain: [number, number]): number[] {
    const [lo, hi] = domain;
    if (!(hi > lo) || !Number.isFinite(hi - lo)) return [];
    // Fix round 7 (review 7 item 8): on a subnormal span (5e-324 .. -1e-323) d3's tick step is a reciprocal power of
    // ten that overflows, and ticks() threw "Invalid array length": no marks, no finish. A step that cannot be
    // represented leaves the grid without gridlines (the zero line and the marks still draw).
    const inc = d3Array.tickIncrement(lo, hi, 3);
    if (!Number.isFinite(inc) || inc === 0) return [];
    const ticks = d3Array.ticks(lo, hi, 3).filter(t => Number.isFinite(t) && t !== 0 && t > lo && t < hi);
    return ticks.length > 2 ? [ticks[Math.floor(ticks.length / 2) - 1], ticks[ticks.length - 1]].filter((t, i, a) => a.indexOf(t) === i) : ticks;
}

/** A stated configuration state (Panel bound with the mode off, mode on with no Panel, no data): a
 *  centred, wrapping message; never a chart. `hint` is the author-only instruction (edit mode only). */
export function renderConfigState(root: HTMLDivElement, message: string, hint: string | null,
    family: string, color: string, hintColor: string): void {
    const box = d3Selection.select(root).append("div").classed("wf-sm-config", true).attr("role", "status")
        .style("font-family", family);
    const msg = box.append("p").classed("wf-sm-config-msg", true).style("color", color).text(message);
    if (hint) box.append("p").classed("wf-sm-config-hint", true).style("color", hintColor).text(hint);
    // A card too short for the state (200 x 150 with a padding): the hint is shed first (its text kept as the box's
    // hover title and accessible description), then the message is shortened to the box (whole text in its title).
    const b = box.node() as HTMLDivElement;
    const over = (): boolean => b.scrollHeight > b.clientHeight + 0.5;
    if (hint && over()) {
        box.select(".wf-sm-config-hint").remove();
        box.attr("title", `${message} ${hint}`).attr("aria-description", hint);
    }
    if (over()) {
        const m = msg.node() as HTMLParagraphElement;
        msg.style("max-height", `${Math.max(0, b.clientHeight)}px`).style("overflow", "hidden");
        fitTextToBox(m, message);
    }
}

/** Render the whole Small multiples surface into ctx.root (already emptied by the caller). */
export function renderMultiples(ctx: SmRenderContext): { grid: GridLayout; panels: number; marks: number } {
    formatLiterals = ctx.literals || [];
    // Fix round 6 (review 6 item 4): the automatic column count is chosen by the card's aspect, so a card growing
    // from 250 to 300 px wide went from one column to two and its narrower panels dropped their value labels (three
    // panels, Vertical bridge: 17 labels to 6; Horizontal ranked: 17 to 0). Label density now takes part in the
    // choice: when the first layout does not show every label, every column count from 1 up to the Columns setting
    // (its pane text: "Most panels per row; narrow cards use fewer", default 2; 0 = no cap) that the card can hold is
    // laid out and the one showing the most labels is kept (on a tie the first layout's own count, then the nearer
    // one). Only labels in view count, so a grid that scrolls wins only by showing more on screen. Columns stays a
    // maximum: never more panels per row than it allows. tests/sm_density.py sweeps width and height in 10 px steps.
    // Fix round 7 (review 7 item 2): every candidate was a full render (bars, labels, names, accessible names), seven
    // renders per update at 36 panels x 30 steps (3.3 s against 0.4 s before the search). A candidate is now MEASURED:
    // its panels are laid out with empty plots of the same size, and only the value labels of the panels in view are
    // written (the same texts at the same places, nothing else), so the count is the one a full render's filter makes.
    // The chosen layout is then drawn once. A measured layout whose box ends inside a row (no whole row fits, where the
    // box is cut at a text line of the marks) is drawn in full to count.
    // The column search formats the same values once per candidate: the formatter is memoised for this render
    // (exact number keys, -0 kept apart from 0 since it can print "-0").
    const format = ctx.format, printed = new Map<number, string>();
    let negativeZero: string | undefined;
    ctx = Object.assign({}, ctx, {
        format: (v: number): string => {
            if (v === 0 && 1 / v < 0) return negativeZero === undefined ? (negativeZero = format(v)) : negativeZero;
            let text = printed.get(v);
            if (text === undefined) { text = format(v); printed.set(v, text); }
            return text;
        },
    });
    const clear = () => { while (ctx.root.firstChild) ctx.root.removeChild(ctx.root.firstChild); };
    if (ctx.model.panels.length < 2) return renderMultiplesOnce(ctx).result;
    const at = (c: number | null, measure: boolean): SmRenderContext => Object.assign({}, ctx, { measure },
        c === null ? {} : { settings: Object.assign({}, ctx.settings, { columns: c }) });
    // Fix round 8 (review 8 finding 9): the chosen layout was built twice (36 panels x 30 steps, Horizontal ranked,
    // real scrollbars, 1280 -> 1279: 2,304 mark nodes created for 1,152 kept). (1) The final render started at the
    // card's width, built every mark, found its content wider than the scroll box and laid out again narrower; the
    // winner's measurement had already learned that scrollbar width, so the final render starts from it (`learned`,
    // used only when the measurement took the plain path: no plots-on-scroll re-layout). (2) An inexact measurement is
    // counted on a full render.
    // Fix round 9 (Finding 9 residual): that full render was thrown away by the next candidate and built again when its
    // candidate won (three panels x five drivers at 120 x 200 -> 119: 3 builds of the marks per resize; 1 at bfba6a0
    // in real scrollbars). It is now taken off the root whole (`kept`) and put back when its candidate wins, and a
    // candidate the card cannot hold (the search stops there) is never counted, so it is never drawn in full.
    const kept = new Map<number | null, { nodes: DocumentFragment; result: Once["result"] }>();
    const learned = new Map<number | null, number>();
    const measure = (c: number | null): Once => {
        clear();
        const m = renderMultiplesOnce(at(c, true));
        if (m.learned !== undefined) learned.set(c, m.learned);
        return m;
    };
    const exact = (c: number | null, m: Once): Once => {
        if (!m.inexact) return m;
        clear();
        const full = renderMultiplesOnce(at(c, false));
        const nodes = document.createDocumentFragment();
        while (ctx.root.firstChild) nodes.appendChild(ctx.root.firstChild);
        kept.set(c, { nodes, result: full.result });
        return full;
    };
    const measured = (c: number | null): Once => exact(c, measure(c));
    const finish = (c: number | null): Once["result"] => {
        clear();
        const done = kept.get(c);
        if (done) {
            ctx.root.appendChild(done.nodes);
            return done.result;
        }
        const base = c === null ? ctx : at(c, false);
        const sb = learned.get(c);
        return renderMultiplesOnce(sb === undefined ? base : Object.assign({}, base, { scrollbar: sb })).result;
    };
    // Fix round 8 (review 8 A5): one pixel more hid panel headings (three panels, Columns 3: Bars against baseline
    // 480 wide, 229 -> 230 high, wholly visible headings 3 -> 2), since the ranking counted labels only. Candidates are
    // ranked by panel headings wholly in view first, then labels; the first layout is kept only when it shows every
    // label AND every heading whole. tests/sm_ladder.py sweeps 1 px ladders for all five counts.
    const first = measured(null);
    const total = ctx.model.panels.length;
    if (first.full && (first.heads ?? 0) >= total) return finish(null);
    const auto = first.result.grid.columns;
    const cap = ctx.settings.columns > 0 ? Math.min(ctx.settings.columns, total) : total;
    // Plots rank first (a compact candidate draws none), then whole headings, then labels.
    let best = { columns: auto, plots: first.compact ? 0 : 1, labels: first.labels, heads: first.heads ?? 0 };
    const better = (p: number, h: number, l: number, c: number) => p > best.plots || (p === best.plots && (h > best.heads
        || (h === best.heads && (l > best.labels
        || (l === best.labels && best.columns !== auto && Math.abs(c - auto) < Math.abs(best.columns - auto))))));
    for (let c = 1; c <= cap; c++) {
        if (c === auto) continue;
        const m = measure(c);
        if (m.result.grid.columns !== c) break;   // the card cannot hold c columns (nor any more)
        const tried = exact(c, m);
        if (tried.result.grid.columns !== c) break;
        const p = tried.compact ? 0 : 1;
        if (better(p, tried.heads ?? 0, tried.labels, c)) best = { columns: c, plots: p, labels: tried.labels, heads: tried.heads ?? 0 };
    }
    return finish(best.columns === auto ? null : best.columns);
}

/** One layout of the grid at the settings' column rule. `labels` counts the value labels inside the scroll box plus
 *  the step names every drawn panel shows (a name drawn once for a column counts for each panel it serves); `full` is
 *  true when every label the data has is drawn. */
type Once = { result: { grid: GridLayout; panels: number; marks: number }; labels: number; full: boolean; inexact?: boolean;
    compact?: boolean; plotsOnScroll?: boolean; narrowBy?: number; heads?: number;
    /** The scrollbar width this layout narrowed to on its plain path (no plots-on-scroll re-layout), for the final render. */
    learned?: number };

function renderMultiplesOnce(ctx: SmRenderContext): Once {
    const clear = () => { while (ctx.root.firstChild) ctx.root.removeChild(ctx.root.firstChild); };
    let once = layoutOnce(ctx);
    // Fix round 7 (review 7 item 3): a grid that scrolls shows a vertical scrollbar, which takes its width from the
    // scroll box; panels laid out at the card's width ran under it (203 px of content in 188). The layout is redone
    // once at the box's client width (the scrollbar measured on the box itself).
    if (once.narrowBy) {
        clear();
        const scrollbar = (ctx.scrollbar || 0) + once.narrowBy;
        once = layoutOnce(Object.assign({}, ctx, { scrollbar }));
        if (!once.plotsOnScroll && !once.narrowBy) once.learned = scrollbar;
    }
    // Fix round 7 (review 7 item 4): Bars against baseline went compact (no plot) when the whole grid fitted at a plot
    // too short for its bars, while a slightly shorter card scrolled with every plot drawn (480 wide: plots 3 / 3 / 3
    // / 0 / 3 at heights 350..400). A layout that scrolls with plots beats one that fits with none: the grid is laid
    // out again as scrolling whole rows of plots tall enough for the bars, and kept when it draws them.
    if (once.plotsOnScroll && !ctx.forceScroll) {
        clear();
        const scrolled = renderMultiplesOnce(Object.assign({}, ctx, { forceScroll: true }));
        // Fix round 8 (review 8 A5): ... unless scrolling shows fewer panel headings whole than a fit WITH plots does.
        // Plots rank before headings: a compact fit (every heading whole, no plot) never beats scrolling plots (H4:
        // 480 wide, heights 360..380 drew 0 plots when the compact fit's headings won).
        if (!scrolled.compact && (once.compact || (scrolled.heads ?? 0) >= (once.heads ?? 0))) return scrolled;
        clear();
        once = layoutOnce(Object.assign({}, ctx, { scrollbar: ctx.scrollbar }));
        if (once.narrowBy) { clear(); once = layoutOnce(Object.assign({}, ctx, { scrollbar: (ctx.scrollbar || 0) + once.narrowBy })); }
    }
    return once;
}

/** The scroll box's vertical scrollbar width in this document (0 where scrollbars overlay or are hidden). */
function scrollbarWidth(root: HTMLDivElement): number {
    const probe = document.createElement("div");
    probe.className = "wf-sm-scroll";
    probe.style.cssText = "position:absolute;visibility:hidden;width:100px;height:50px;overflow-y:scroll";
    root.appendChild(probe);
    const w = probe.offsetWidth - probe.clientWidth;
    root.removeChild(probe);
    return Math.max(0, w);
}

function layoutOnce(ctx: SmRenderContext): Once {
    const { model, palette: p, fonts: f } = ctx;
    const root = d3Selection.select(ctx.root) as Div;
    root.style("font-family", f.family).style("color", fg(p, p.text))
        .style("--wf-sm-focus", p.hc ? p.hcFg : p.text);

    const subSize = Math.max(11, f.titleSize - 1);  // 11px floor for functional text (impeccable)
    // ── Notices (top: warnings) and key (bottom: quiet defaults): wrap, never truncate ──
    const notes = root.append("div").classed("wf-sm-notes", true);
    const hints = new Set(ctx.hintNotices || []);
    ctx.notices.forEach(line => notes.append("p").classed("wf-sm-note", true).classed("wf-sm-hint", hints.has(line))
        .style("color", fg(p, p.muted)).text(line));
    // Notices crowding a small card (200 x 150 with a padding: 89 of 115 px) push the key and the cue past the visual.
    // Past NOTES_MAX_SHARE the author hints go (their text kept as the notes' hover title and accessible description),
    // then each notice folds to one line shortened at a word (whole text in its title). Warnings are never dropped.
    const notesNode = notes.node() as HTMLDivElement;
    if (ctx.notices.length && notesNode.getBoundingClientRect().height > ctx.height * NOTES_MAX_SHARE) {
        const shed = notes.selectAll<HTMLParagraphElement, unknown>(".wf-sm-hint");
        if (!shed.empty()) {
            const text = shed.nodes().map(e => e.textContent || "").join(" ");
            shed.remove();
            notes.attr("title", ctx.notices.join(" ")).attr("aria-description", text);
        }
        if (notesNode.getBoundingClientRect().height > ctx.height * NOTES_MAX_SHARE) {
            notes.selectAll<HTMLParagraphElement, unknown>(".wf-sm-note").each(function () {
                const full = this.textContent || "";
                this.style.whiteSpace = "nowrap";
                this.style.overflow = "hidden";
                fitTextToBox(this, full);
            });
        }
    }
    const key = ctx.keyLines.length ? root.append("div").classed("wf-sm-key", true).style("font-size", `${subSize}px`) : null;
    if (key) ctx.keyLines.forEach(line => key.append("p").style("color", fg(p, p.muted)).text(line));
    // One layout read for both: the remaining height is the grid's.
    const notesH = notesNode.getBoundingClientRect().height;
    let keyH = key ? (key.node() as HTMLDivElement).getBoundingClientRect().height : 0;
    // A short card cannot spend its height on the key (Bars against baseline at 180 x 200: key 104 px,
    // grid 72 px). Past KEY_MAX_SHARE of the height the key collapses to ONE line; its full text stays
    // as the line's accessible name and hover title, so the meaning is kept.
    if (key && keyH > ctx.height * KEY_MAX_SHARE) {
        foldKey(key, ctx.keyLines, fg(p, p.muted));
        keyH = (key.node() as HTMLDivElement).getBoundingClientRect().height;
    }

    const scroller = root.append("div").classed("wf-sm-scroll", true);
    if (key) ctx.root.appendChild(key.node() as HTMLDivElement);
    const availW = Math.max(1, ctx.width - (ctx.scrollbar || 0));
    // Whole pixels: the notes and key measure fractionally but the scroll box's height is whole, so a fractional
    // budget can lay out a grid a pixel taller than its box (and scroll).
    let availH = Math.max(1, Math.floor(ctx.height - notesH - (ctx.notices.length ? 6 : 0) - (key ? keyH + 4 : 0)));

    const style = ctx.settings.style;
    const panels = model.panels;
    const lone = panels.length === 1;
    const maxPlotH = lone ? LONE_MAX_PLOT_H : MAX_PLOT_H;
    const maxRowH = lone ? LONE_MAX_ROW_H : MAX_ROW_H;
    const format = ctx.format;
    const independent = (pm: PanelModel) => ctx.settings.independentScales || pm.isOther;

    // A panel whose every value rounds to zero at the display precision draws +0 bars on its own scale:
    // state it instead (the shared scale shows it honestly as near-zero bars).
    const tooSmall = (pm: PanelModel) => pm.status === "ok" && independent(pm)
        && pm.bridge.some(b => b.value !== 0) && [pm.opening, pm.closing].concat(pm.bridge.map(b => b.value)).every(v => !showsNonZero(format(v)));
    const drawable = (pm: PanelModel) => pm.status === "ok" && !tooSmall(pm);
    const bridgeOf = (pm: PanelModel) => ctx.showEndTotal ? pm.bridge : pm.bridge.filter(b => b.kind !== "end");

    // Header geometry shared by every panel so plots line up (and shared scales mean equal pixels).
    const netText = (pm: PanelModel) => pm.status === "ok" ? signed(format, pm.net) : "";
    const netW = Math.max(0, ...panels.map(pm => measureText(netText(pm), f.titleSize, f.family, "700")));
    const labelText = (pm: PanelModel) => ctx.text.panelName(pm);

    // Provisional grid to learn the panel width, then the real one with the measured chrome.
    const lineH = Math.ceil(f.titleSize * 1.3);
    const subLineH = Math.ceil(subSize * 1.35);
    const axisLineH = Math.ceil(f.axisSize * 1.25);
    let grid = computeGrid(availW, availH, panels.length, ctx.settings.columns, GAP, MIN_PANEL_W, MIN_PLOT_H, maxPlotH, lineH * 2 + subLineH);
    // The net sits beside the title while that leaves the title MIN_TITLE_W; otherwise it takes its own line under
    // the title (a nowrap net wider than the panel squeezed the title to nothing and left the panel), its font
    // scaled down to the panel width when even a line of its own is too narrow (never truncated: it is a number).
    const netStack = grid.panelWidth - netW - 8 < MIN_TITLE_W;
    const netSize = netStack && netW > grid.panelWidth ? Math.max(MIN_NET_SIZE, Math.floor(f.titleSize * grid.panelWidth / netW)) : f.titleSize;
    const titleW = netStack ? grid.panelWidth : grid.panelWidth - netW - 8;
    let titleLines = panels.some(pm => measureText(labelText(pm), f.titleSize, f.family, "600") > titleW) ? 2 : 1;
    const isPartial = (pm: PanelModel) => panelPartial(pm, ctx.partialTotals);
    // The header carries the panel's single visible partial marker, at the end of the endpoint sub-line.
    const PARTIAL = ctx.text.partialMark;
    const subText = (pm: PanelModel) => pm.status === "ok" ? ctx.text.range(format(pm.opening), format(pm.closing)) + (isPartial(pm) ? PARTIAL : "") : "";
    // When one panel's sub-line does not fit on one line, the range wraps for the WHOLE grid (it is never dropped:
    // a panel whose bars carry no total labels would show its opening and closing nowhere): the range on line one
    // and the own-scale tag on line two, or the range split after its arrow ("{opening} →" / "{closing}"), the tag
    // after it. Every panel gets the same number of lines so the plots line up.
    const subTokens = (pm: PanelModel): string[] => {
        if (pm.status !== "ok") return [];
        const marker = "\u0000";
        const [head, tail = ""] = ctx.text.range(format(pm.opening), marker).split(marker);
        return [head, format(pm.closing) + tail + (isPartial(pm) ? PARTIAL : "")];
    };
    const subW = (t: string) => measureText(t, subSize, f.family);
    // The width the panels are drawn at, decided BEFORE any sub-line measure: Horizontal ranked with aligned names
    // narrows them by the shared name gutter (the same arithmetic as that gutter, below); every other grid keeps
    // this width. Fix round 5 (review 5 item 2): the one-line test measured against the un-narrowed width, so at
    // 360 x 520 two "($875.0)K -> ($831.2)K (partial)" lines stayed on one line in panels the gutter then narrowed,
    // and the two headers overlapped. Both the one-line test and the wrap use this width.
    const gutter0 = style === "horizontalRanked" && model.aligned && grid.columns > 1
        ? Math.ceil(Math.min(grid.panelWidth * 0.38, 6 + Math.max(0, ...panels.map(pm => Math.max(0, ...bridgeOf(pm).map(b => measureText(b.label, f.axisSize, f.family))))))) + GAP
        : 0;
    const subPanelW = Math.max(1, (availW - gutter0 - GAP * (grid.columns - 1)) / grid.columns);
    const showSub = panels.every(pm => measureText(subText(pm) + (independent(pm) ? `  ${ctx.text.independentMarker}` : ""), subSize, f.family) <= subPanelW);
    const subLayout = (pm: PanelModel): string[][] => {
        const toks = subTokens(pm), tag = independent(pm) && pm.status === "ok" ? ctx.text.independentMarker : "";
        if (!toks.length) return [];
        const range = toks.join(""), W = subPanelW;
        if (subW(range) + (tag ? 8 + subW(tag) : 0) <= W) return [[range, tag]];
        const lines: string[][] = subW(range) <= W ? [[range, ""]] : [[toks[0].trimEnd(), ""], [toks[1], ""]];
        const last = lines[lines.length - 1];
        if (tag) {
            if (subW(last[0]) + 8 + subW(tag) <= W) last[1] = tag; else lines.push(["", tag]);
        }
        return lines;
    };
    // A single token wider than the panel (a 22-digit number) wraps inside itself: count its lines too.
    const lineCount = (ls: string[][]) => ls.reduce((n, [t, tag]) => n + Math.max(1, Math.ceil(subW(t) / subPanelW), Math.ceil(subW(tag) / subPanelW)), 0);
    const subLines = showSub ? 1 : Math.max(1, ...panels.map(pm => lineCount(subLayout(pm))));
    const subRow = showSub || panels.some(pm => pm.status === "ok");
    const subH = subLineH * subLines;
    let headH = titleLines * lineH + (netStack ? lineH : 0);

    // Step-name rows (A and B draw names under the bars; C draws them beside the rows). With aligned
    // steps the names are drawn once per column, under the LAST panel in it that draws a chart.
    const aligned = model.aligned;
    const lastChartInColumn = new Map<number, number>();
    // Style A: the closing is the last bar, normally the last driver's level ("<driver> / = <End>"). When a
    // panel's last shown driver is blank that level does not exist, and when a panel hides steps (Max
    // Categories) its last drawn level is not the closing; then EVERY panel draws the closing as its own last
    // slot (named by the End label) after its drivers, so the key's "the last bar is the closing" is true in
    // every panel and the panels keep one slot sequence (the once-per-column names fit every panel).
    const closingSlot = style === "baselineBars" && panels.some(pm => pm.status === "ok" && (pm.hiddenLevels > 0
        || (pm.levels.length > 0 && pm.levels[pm.levels.length - 1].level === null)));
    const ownClosing = (pm: PanelModel) => closingSlot && pm.status === "ok";
    const stepLabelSet = (pm: PanelModel): string[] => style === "baselineBars"
        ? pm.levels.slice(0, pm.levels.length - pm.hiddenLevels).map(l => l.label).concat(ownClosing(pm) ? [ctx.endLabel] : [])
        : bridgeOf(pm).map(b => b.label);
    const maxItems = Math.max(1, ...panels.map(pm => style === "baselineBars" ? pm.levels.length - pm.hiddenLevels + (ownClosing(pm) ? 1 : 0) : bridgeOf(pm).length));
    const bandStep = grid.panelWidth / maxItems;
    const nameLines = style === "horizontalRanked" ? 0
        : style === "baselineBars" ? 2
            : panels.some(pm => stepLabelSet(pm).some(t => measureText(t, f.axisSize, f.family) > bandStep - 2)) ? 2 : 1;
    // A name column narrower than ~3.5 characters reads as fragments ("Vol u..."): the names turn -90 degrees
    // instead, one line each, ellipsized to a length budget, down to a column one and a half lines wide.
    // Narrower than that no name is drawn and the key says where they are (each mark's tooltip names its step).
    // Columns wide enough for flat names still turn them when a flat name (the opening and closing included) would
    // be ellipsized and every name fits whole turned ("Forec..." read worse than a turned "Forecast").
    const longestTurned = Math.max(0, ...panels.map(pm => {
        const labels = stepLabelSet(pm);
        const caption = style === "baselineBars" && !ownClosing(pm) && labels.length
            ? [`${labels[labels.length - 1]} ${ctx.text.closingCaption(ctx.endLabel)}`] : [];
        return Math.max(0, ...labels.concat(caption).map(t => measureText(t, f.axisSize, f.family)));
    }));
    const flatCut = style !== "horizontalRanked" && panels.some(pm => {
        const labels = stepLabelSet(pm);
        const caption = style === "baselineBars" && !ownClosing(pm) && labels.length ? [ctx.text.closingCaption(ctx.endLabel)] : [];
        return labels.some(t => nameParts(t, bandStep, nameLines, ctx).join(" ") !== t.split(/\s+/).filter(Boolean).join(" "))
            || caption.some(t => measureText(t, f.axisSize, f.family) > bandStep - 2);
    });
    // Panel footers: hidden levels (A) and an Other whose summed panels lack a step. Blank rows are stated
    // once, by the grid notice with their count, plus the "(partial)" marks: never again per panel.
    // (Only Bars against baseline draws a hidden-steps footer, so only it reserves the lines for one.)
    const footNeeded = panels.some(pm => drawable(pm) && ((style === "baselineBars" && pm.hiddenLevels > 0) || pm.otherCoverage));
    let footLines = 2;
    // The 4 px under the header is budgeted but never drawn (the head has no margin); a lone panel does not leave
    // it as a band (follow-up 2). Grids of two or more keep it, so their pixels are unchanged.
    const headSlack = lone ? 0 : 4;
    let rowChrome = headH + headSlack + (subRow ? subH + 2 : 0) + (footNeeded ? subLineH * footLines : 0);
    // Turning costs name height: it is taken only when the grid still fits with it (or did not fit flat either).
    const fitsWith = (nH: number): boolean => {
        const g0 = computeGrid(availW, availH, panels.length, ctx.settings.columns, GAP, MIN_PANEL_W, MIN_PLOT_H, maxPlotH, rowChrome + (aligned ? 0 : nH));
        if (!aligned) return !g0.scrolls;
        const last = new Map<number, number>();
        panels.forEach((pm, i) => { if (drawable(pm)) last.set(i % g0.columns, i); });
        const nr = new Set(Array.from(last.values()).map(i => Math.floor(i / g0.columns))).size;
        return Math.floor((availH - GAP * (g0.rows - 1) - g0.rows * rowChrome - nr * nH) / g0.rows) >= MIN_PLOT_H;
    };
    const turnWhole = flatCut && longestTurned <= f.axisSize * ROT_NAME_BUDGET
        && (fitsWith(Math.ceil(longestTurned) + 6) || !fitsWith(nameLines * axisLineH + 4));
    const flatNames = style === "horizontalRanked" || (bandStep >= Math.max(24, f.axisSize * 3.5) && !turnWhole);
    const rotNames = !flatNames && bandStep >= Math.ceil(f.axisSize * ROT_NAME_MIN_SLOT);
    const longestName = rotNames ? longestTurned : 0;
    const rot = rotNames ? Math.ceil(Math.min(f.axisSize * ROT_NAME_BUDGET, longestName)) : 0;
    const namesFit = flatNames || rotNames;
    const namesH = rotNames ? rot + 6 : namesFit ? nameLines * axisLineH + 4 : 0;
    let keyEl = key;
    if (!namesFit) {
        // The key line costs grid height: take it before the final grid is laid out.
        const k = keyEl = key || root.append("div").classed("wf-sm-key", true).style("font-size", `${subSize}px`);
        const before = key ? (k.node() as HTMLDivElement).getBoundingClientRect().height : -4;
        k.append("p").classed("wf-sm-key-names", true).style("color", fg(p, p.muted)).text(ctx.text.namesInTooltip);
        availH = Math.max(1, Math.floor(availH - ((k.node() as HTMLDivElement).getBoundingClientRect().height - before)));
    }
    const namesEveryRow = style !== "horizontalRanked" && namesFit && !aligned;
    grid = computeGrid(availW, availH, panels.length, ctx.settings.columns, GAP, MIN_PANEL_W, MIN_PLOT_H, maxPlotH,
        rowChrome + (namesEveryRow ? namesH : 0));
    panels.forEach((pm, index) => { if (drawable(pm)) lastChartInColumn.set(index % grid.columns, index); });
    // Share the leftover height: aligned names are drawn under the last chart in each column, so they cost one
    // names row per grid row that holds such a chart (one row when every column ends in the bottom row; more
    // when a column's last chart sits higher, e.g. three panels over one).
    if (style !== "horizontalRanked" && namesFit && aligned) {
        const nameRows = new Set(Array.from(lastChartInColumn.values()).map(i => Math.floor(i / grid.columns))).size;
        const free = Math.floor((availH - GAP * (grid.rows - 1) - grid.rows * rowChrome - nameRows * namesH) / grid.rows);
        grid = Object.assign({}, grid, { plotHeight: Math.max(MIN_PLOT_H, Math.min(maxPlotH, free)), scrolls: free < MIN_PLOT_H });
    }
    const baselineLevels = (pm: PanelModel): number[] => pm.levels.slice(0, pm.levels.length - pm.hiddenLevels)
        .filter(l => l.level !== null).map(l => l.level as number).concat(ownClosing(pm) ? [pm.closing] : []);
    const sharedLevels = panels.filter(pm => drawable(pm) && !independent(pm)).flatMap(baselineLevels);
    // Item 4: the plot height at which every Bars against baseline scale draws its tallest bar MIN_BASELINE_BAR_H tall
    // (the compact rule's own measure, solved for the plot): a forced scrolling layout gives each row at least this.
    const barRoom = (d: [number, number], levels: number[]): number => {
        const most = Math.max(0, ...levels.map(Math.abs)), range = d[1] - d[0];
        const chrome = (f.valueSize + 6) + (d[0] < 0 ? f.valueSize + 6 : 2);
        return most === 0 || !(range > 0) ? MIN_BASELINE_PLOT_H : Math.ceil(MIN_BASELINE_BAR_H * range / most + chrome + 1);
    };
    const baselineNeed = style !== "baselineBars" ? MIN_PLOT_H : Math.max(MIN_BASELINE_PLOT_H, ...panels.filter(drawable)
        .map(pm => barRoom(independent(pm) ? pm.domain : model.sharedDomain, independent(pm) ? baselineLevels(pm) : sharedLevels)));
    // Item 4: laid out as scrolling whole rows on request (a fitting grid whose plots were too short for its bars).
    if (ctx.forceScroll && grid.rows > 1) grid = Object.assign({}, grid, { scrolls: true });
    // The grid is attempted whole while every row fits at the minimum plot height. Below that it scrolls by whole
    // panel rows (see the end of this function), so a row must read alone: aligned names go on every row.
    const namesAllRows = style !== "horizontalRanked" && namesFit && aligned && grid.scrolls;
    let cueTaken = grid.scrolls;
    if (cueTaken) availH = Math.max(1, availH - (subLineH + 4));
    if (namesAllRows) {
        grid = computeGrid(availW, availH, panels.length, ctx.settings.columns, GAP, MIN_PANEL_W, MIN_PLOT_H, maxPlotH, rowChrome + namesH);
        if (ctx.forceScroll && grid.rows > 1) grid = Object.assign({}, grid, { scrolls: true });
    }
    // A scrolling grid pays its cue line (above) and fills its box with whole rows: as many as fit at the minimum
    // plot height (at least one), their plots sharing the room so no band is left empty under the last whole row.
    // On a card too short for one row at the minimum the plots shrink to the room left (not below MIN_SCROLL_PLOT_H).
    if (grid.scrolls && style !== "horizontalRanked") {
        const perRow = rowChrome + (namesEveryRow || namesAllRows ? namesH : 0);
        // Item 4: Bars against baseline's rows are as tall as its bars need (else a scrolling grid of short plots went
        // compact while one row of tall enough plots fitted the box).
        const minPlot = style === "baselineBars" ? Math.max(MIN_PLOT_H, baselineNeed) : MIN_PLOT_H;
        const rowsIn = (h: number): number => Math.max(1, Math.min(grid.rows, Math.floor((h + GAP) / (perRow + minPlot + GAP))));
        // Fix round 8 (review 8 A5, measured): the key folds to one line past KEY_MAX_SHARE of the height, and a
        // NARROWER card wraps it onto more lines, so it folded at 255 px wide (15 px) and stayed open at 256 (74 px):
        // the box lost 56 px and showed one whole row instead of two. A scrolling grid also folds the key whenever
        // folding shows more whole rows, so for a fixed column count a wider card never shows fewer whole rows.
        if (key && !key.classed("wf-sm-key-collapsed") && rowsIn(availH + keyH - subLineH) > rowsIn(availH)) {
            const before = (key.node() as HTMLDivElement).getBoundingClientRect().height;
            foldKey(key, ctx.keyLines, fg(p, p.muted));
            availH = Math.max(1, Math.floor(availH + before - (key.node() as HTMLDivElement).getBoundingClientRect().height));
        }
        const shown = rowsIn(availH);
        const fill = Math.floor((availH - GAP * (shown - 1)) / shown) - perRow;
        grid = Object.assign({}, grid, { plotHeight: Math.max(MIN_SCROLL_PLOT_H, Math.min(maxPlotH, fill)) });
    }
    // Style C: one row pitch for every panel, sharing the leftover height up to maxRowH. A scrolling grid's row
    // keeps to its box (the pitch shrinks to the room, not below one text line), like B's plots above.
    const cRows = Math.max(1, ...panels.map(pm => bridgeOf(pm).length));
    const cFree = Math.floor((availH - GAP * (grid.rows - 1)) / grid.rows) - rowChrome;
    const cRoom = grid.scrolls ? Math.min(Math.max(grid.plotHeight, cFree), availH - rowChrome) : Math.max(grid.plotHeight, cFree);
    const rowH0 = Math.max(Math.ceil(f.axisSize * 1.3) + 2, Math.min(maxRowH, Math.floor(cRoom / cRows)));
    // Fix round 5 (review 5 item 4): a scrolling Horizontal grid kept the minimum pitch, so its box held one 108 px
    // row and left 96 px empty under the cue (12 stores at 480 x 260). As Bars against baseline and Vertical bridge
    // do above, it shows as many whole rows as fit at that pitch and shares the room among them, up to maxRowH.
    // A grid whose rows fit at the minimum plot height but not at C's minimum pitch (one text line per step: two
    // panels of 7 steps at 200 x 350) scrolled without being planned to: it now takes the cue line and shares too.
    if (style === "horizontalRanked" && !grid.scrolls && grid.rows * (rowChrome + cRows * rowH0) + GAP * (grid.rows - 1) > availH) {
        cueTaken = true;
        availH = Math.max(1, availH - (subLineH + 4));
        grid = Object.assign({}, grid, { scrolls: true });
    }
    const cShown = grid.scrolls ? Math.max(1, Math.min(grid.rows, Math.floor((availH + GAP) / (rowChrome + cRows * rowH0 + GAP)))) : 0;
    const rowH = grid.scrolls && style === "horizontalRanked"
        ? Math.max(rowH0, Math.min(maxRowH, Math.floor((Math.floor((availH - GAP * (cShown - 1)) / cShown) - rowChrome) / cRows)))
        : rowH0;
    // A grid goes compact (every panel keeps its header: name, net, opening -> closing, and its footer; no plot,
    // no names; the key says why) when Bars against baseline is too short to read its levels, or when a card is
    // too short to show even one row whole at the scrolling minimum (a row taller than its box is never seen whole).
    const minRowH = style === "horizontalRanked"
        ? rowChrome + cRows * rowH
        : rowChrome + (namesEveryRow || namesAllRows ? namesH : 0) + grid.plotHeight;
    // Fix round 5: the 40 px floor counted the plot, not the span its bars get once the value-label room above (and,
    // with a negative level, below) is taken. Review 5's two-panel currency data at 280 x 190 (openings -875K and
    // 2.04M on one scale) drew a 50 px plot whose tallest bar was 11.3 px. Bars against baseline also goes compact
    // when the tallest bar a scale can draw is under MIN_BASELINE_BAR_H.
    // Fix round 6 (review 6 item 2): the tallest bar was measured from the DOMAIN's larger end, but the domain holds
    // the opening and the running totals while Bars against baseline draws only its levels (zero to each shown level,
    // plus the closing in its own slot): three panels with a -2,400 opening and levels near 1,050 drew 7.5 px bars at
    // 300 x 200. Now it is the tallest bar actually drawn, |y(level) - y(0)| over the shown levels, per scale: an own
    // scale (independent, or Other) by its own levels; the shared scale by the tallest level of every panel on it
    // (a small panel squashed by a big one on a shared scale is honest, not a sliver).
    const baselineTallest = (d: [number, number], levels: number[]): number => {
        const span = grid.plotHeight - (f.valueSize + 6) - (d[0] < 0 ? f.valueSize + 6 : 2), range = d[1] - d[0];
        const most = Math.max(0, ...levels.map(Math.abs));
        // No nonzero level (every bar is a 1 px zero mark, or none is drawn): nothing a taller plot would show.
        return most === 0 ? Infinity : range > 0 ? span * most / range : span;
    };
    const slivers = style === "baselineBars" && panels.some(pm => drawable(pm)
        && baselineTallest(independent(pm) ? pm.domain : model.sharedDomain, independent(pm) ? baselineLevels(pm) : sharedLevels) < MIN_BASELINE_BAR_H);
    const compact = (style === "baselineBars" && (grid.plotHeight < MIN_BASELINE_PLOT_H || slivers)) || minRowH > availH;
    const plotsOnScroll = compact && style === "baselineBars" && !grid.scrolls && grid.rows > 1 && minRowH <= availH;
    if (compact) {
        if (cueTaken) availH += subLineH + 4;
        const k = keyEl || root.append("div").classed("wf-sm-key", true).style("font-size", `${subSize}px`);
        const before = keyEl ? (k.node() as HTMLDivElement).getBoundingClientRect().height : -4;
        k.selectAll(".wf-sm-key-names").remove();   // no plot: no tooltips to point at
        k.append("p").classed("wf-sm-key-compact", true).style("color", fg(p, p.muted)).text(ctx.text.compactKey);
        availH = Math.max(1, Math.floor(availH - ((k.node() as HTMLDivElement).getBoundingClientRect().height - before)));
        // A compact row taller than its box is never seen whole (300 x 200, long names: rows 70 px in a 48 px box).
        // Chrome is shed in this order, each step only while a row is still taller than the box: (1) the key
        // collapses to one line (its whole text kept as the line's accessible name and hover title); (2) panel
        // names take one line (whole name in the button's hover title and the panel's accessible name); (3) footers
        // take one line (whole text in the hover title). The opening -> closing line and the net are never shed.
        // A status panel (no data, error) says so in its own opening -> closing slot, which it leaves empty, and a
        // too-small panel needs no line (no compact panel draws bars; the key says so): no row grows past rowChrome.
        // Only a grid with no sub-line at all pays one line for its status text.
        if (!subRow && panels.some(pm => !drawable(pm))) rowChrome += subLineH + 2;
        // Measured against the box the rows will actually get: a grid that still scrolls loses the cue line.
        const box = (): number => grid.rows * rowChrome + GAP * (grid.rows - 1) > availH ? availH - (subLineH + 4) : availH;
        if (rowChrome > box()) {
            const kNode = k.node() as HTMLDivElement;
            const kBefore = kNode.getBoundingClientRect().height;
            const full = Array.from(kNode.querySelectorAll("p")).map(e => (e.getAttribute("aria-label") || e.textContent || "").trim()).filter(Boolean).join(" ");
            if (kNode.querySelectorAll("p").length > 1 || kNode.scrollHeight > kBefore + 0.5 || !k.classed("wf-sm-key-collapsed")) {
                // Shown by priority: the compact line says why there are no bars, then the key lines.
                foldKey(k, [ctx.text.compactKey].concat(ctx.keyLines), fg(p, p.muted), full);
                availH = Math.max(1, Math.floor(availH + kBefore - kNode.getBoundingClientRect().height));
            }
        }
        if (rowChrome > box() && titleLines > 1) { titleLines = 1; headH -= lineH; rowChrome -= lineH; }
        if (rowChrome > box() && footNeeded && footLines > 1) { footLines = 1; rowChrome -= subLineH; }
        const rowsH = grid.rows * rowChrome + GAP * (grid.rows - 1);
        if (rowsH > availH) availH = Math.max(1, availH - (subLineH + 4));   // still scrolls: the cue line again
        grid = Object.assign({}, grid, { plotHeight: 0, scrolls: rowsH > availH });
    }
    const showStepNamesIn = (index: number): boolean => style === "horizontalRanked" ? true
        : !aligned || namesAllRows || lastChartInColumn.get(index % grid.columns) === index;

    const cLabelW = style === "horizontalRanked"
        ? Math.min(grid.panelWidth * 0.38, 6 + Math.max(0, ...panels.map(pm => Math.max(0, ...bridgeOf(pm).map(b => measureText(b.label, f.axisSize, f.family))))))
        : 0;
    let sharedNames = style === "horizontalRanked" && aligned && grid.columns > 1 && !compact;
    if (sharedNames) {
        // The row pitch, the compact rule and the scroll cue above were set for grid.rows rows. A names gutter that
        // pushes a panel onto another row would overflow that budget (review 4 F3: 300 x 200, two panels side by
        // side became one column of two 141 px rows in a 127 px box, the Actual row cut). Then the columns stay as
        // laid out and every panel keeps its own names.
        const withGutter = computeGrid(availW - Math.ceil(cLabelW) - GAP, availH, panels.length, ctx.settings.columns, GAP, MIN_PANEL_W, MIN_PLOT_H, maxPlotH, rowChrome);
        if (withGutter.rows === grid.rows) grid = withGutter; else sharedNames = false;
    }
    const gutter = sharedNames ? Math.ceil(cLabelW) : 0;

    // Item 3: a grid that will scroll is laid out at the box's client width (a scrollbar narrows the box).
    if (grid.scrolls && ctx.scrollbar === undefined) {
        const sbw = scrollbarWidth(ctx.root);
        if (sbw > 0) return { result: { grid, panels: panels.length, marks: 0 }, labels: 0, full: false, narrowBy: sbw };
    }
    const gridEl = scroller.append("div").classed("wf-sm-grid", true)
        .style("grid-template-columns", (sharedNames ? `${gutter}px ` : "") + `repeat(${grid.columns}, minmax(0, 1fr))`)
        .style("column-gap", `${GAP}px`).style("row-gap", `${GAP}px`);

    // Style C total-label room, reserved identically in every panel and CAPPED so the track keeps most
    // of the panel: a label that does not fit is abbreviated or dropped, it never pushes the track.
    const trackRoom = grid.panelWidth - (sharedNames ? 0 : Math.ceil(cLabelW));
    const totalCap = Math.max(0, Math.floor(trackRoom * 0.25) - 6);
    const cValueSize = Math.min(f.valueSize, rowH - 2);
    const endText = (pm: PanelModel, v: number, end: boolean) =>
        fitValue(ctx, v, false, end && isPartial(pm) ? PARTIAL : "", totalCap, cValueSize, end ? "700" : f.valueWeight);
    const totalLabelW = style !== "horizontalRanked" ? 0 : Math.max(0, ...panels.filter(drawable)
        .map(pm => Math.max(...[endText(pm, pm.opening, false), endText(pm, pm.closing, true)]
            .map((t, i) => t ? measureText(t, cValueSize, f.family, i ? "700" : f.valueWeight) : 0))));
    const sharedGrid = gridValues(model.sharedDomain);
    // One label mode for the whole grid (fix round 7 E4): the most detailed that every drawn panel shows whole.
    const domainOf = (pm: PanelModel): [number, number] => independent(pm) ? pm.domain : model.sharedDomain;
    const modeAt = (c: SmRenderContext): LabelMode => style === "horizontalRanked"
        ? labelModeFor(panels.filter(drawable), pm => horizontalLabelsFit(c, pm, bridgeOf(pm), grid.panelWidth, rowH, sharedNames ? 0 : Math.ceil(cLabelW), totalLabelW, totalCap, domainOf(pm)))
        : style === "baselineBars"
            ? { drivers: false, totals: panels.filter(drawable).every(pm => baselineLabelFits(c, pm, grid.panelWidth, grid.plotHeight, domainOf(pm), maxItems, ownClosing(pm))) }
            : labelModeFor(panels.filter(drawable), (pm, on) => verticalLabels(c, pm, bridgeOf(pm), grid.panelWidth, grid.plotHeight, domainOf(pm), maxItems, on));
    let labelMode = modeAt(ctx);
    // desk4 (certified bug, owner shot 400x250 on 1a38abb: "+0.0%" drew only the totals where 0 places drew every
    // step): value labels that do not all place at the format's decimals step down a decimal at a time (to 0), one
    // precision for the whole grid, before any is dropped. The grid takes the most precise step that draws every label
    // the coarsest step draws; headers, tooltips and accessible names keep the format's decimals.
    const steps = style === "baselineBars" ? [] : ctx.stepFormats || [];
    const count = (m: LabelMode) => (m.drivers ? 2 : 0) + (m.totals ? 1 : 0);
    if (steps.length && !(labelMode.drivers && labelMode.totals)) {
        const atStep = steps.map(stepFormat => Object.assign({}, ctx, { stepFormat }) as SmRenderContext);
        const best = count(modeAt(atStep[atStep.length - 1]));
        if (best > count(labelMode)) {
            for (const c of atStep) {
                const m = modeAt(c);
                if (count(m) === best) { ctx = c; labelMode = m; break; }
            }
        }
    }

    // Fix round 8 (A5 follow-up): round 7 returned early here for a measured candidate that could show no label, and
    // A5 then had to redo it as a FULL render to count its headings (real scrollbars, 36 x 30 Vertical bridge, 1 px
    // resize: 4,608 marks created for 1,152 shown). The measured build below makes headers and empty plots for the rows
    // that can reach the card and no marks, so the headings are counted there instead.
    let marks = 0;
    pendingGapSvgs = [];
    const toMeasure: Array<{ section: HTMLElement; write: () => void }> = [];
    // Fix round 7 (review 7 item 2): a measured grid that scrolls builds only the rows that can reach the card. Every
    // row is at least its fixed head plus its plot tall (grid rows size to their own content), so rows past
    // `measureRows` start below the card: they hold no label in view, cannot fit whole in the box, and the rows
    // built still overflow it. Step names are counted from the model for every panel.
    const rowFloor = headH + (style === "horizontalRanked" || compact ? 0 : grid.plotHeight) + GAP;
    const measureRows = ctx.measure && grid.scrolls ? Math.floor(ctx.height / Math.max(1, rowFloor)) + 2 : Infinity;
    panels.forEach((pm, index) => {
        if (Math.floor(index / grid.columns) >= measureRows) return;
        if (sharedNames && index % grid.columns === 0) {
            drawSharedNames(gridEl, bridgeOf(pm), headH + 4 + (subRow ? subH + 2 : 0), rowH, gutter, f, p);
        }
        const label = labelText(pm);
        // The group summary states partial totals once, at the end (same rule as the header marker).
        const summary = pm.status === "ok"
            ? ctx.text.summary(ctx.exact(pm.opening, false), ctx.exact(pm.closing, false), ctx.exact(pm.net, true), isPartial(pm))
            : statusText(ctx, pm);
        const section = gridEl.append("section").classed("wf-sm-panel", true)
            .attr("role", "group").attr("aria-label", ctx.text.panelGroup(label, summary)) as unknown as Div;
        const head = section.append("div").classed("wf-sm-head", true).style("height", `${headH}px`);
        const title = head.append("button").attr("type", "button").classed("wf-sm-title", true)
            .style("font-size", `${f.titleSize}px`).style("line-height", `${lineH}px`)
            .style("-webkit-line-clamp", String(titleLines)).style("color", fg(p, p.text))
            .attr("title", label).text(label);
        const titleDatum: SmMarkDatum = { panel: pm };
        if (ctx.selectable(titleDatum)) {
            title.attr("aria-label", ctx.text.selectPanel(label)).datum(titleDatum);
        } else {
            title.attr("disabled", "").attr("aria-disabled", "true").datum(titleDatum);
        }
        // The sign carries direction; high contrast adds no glyph.
        head.classed("wf-sm-head-stack", netStack);
        head.append("span").classed("wf-sm-net", true)
            .style("font-size", `${netSize}px`).style("line-height", `${lineH}px`)
            .style("color", pm.status === "ok" ? fg(p, pm.net !== 0 && p.netInk ? p.netInk(pm.net > 0 ? 1 : -1)
                : pm.net > 0 ? p.positive : pm.net < 0 ? p.negative : p.muted) : fg(p, p.muted))
            .text(netText(pm));
        if (subRow && showSub) {
            const sub = section.append("div").classed("wf-sm-sub", true).style("font-size", `${subSize}px`).style("line-height", `${subLineH}px`)
                .style("height", `${subLineH}px`).style("color", fg(p, p.muted));
            sub.append("span").text(subText(pm));
            if (independent(pm) && pm.status === "ok") {
                sub.append("span").classed("wf-sm-own-scale", true).style("color", fg(p, p.text)).text(ctx.text.independentMarker);
            }
        } else if (subRow) {
            const sub = section.append("div").classed("wf-sm-sub wf-sm-sub-wrap", true).style("font-size", `${subSize}px`).style("line-height", `${subLineH}px`)
                .style("height", `${subH}px`).style("color", fg(p, p.muted));
            subLayout(pm).forEach(([text, tag]) => {
                const line = sub.append("div").classed("wf-sm-sub-line", true);
                line.append("span").text(text);
                if (tag) line.append("span").classed("wf-sm-own-scale", true).style("color", fg(p, p.text)).text(tag);
            });
        }
        if (!drawable(pm) && compact) {
            // (not classed wf-sm-compact: that marks a drawable panel shown as its header; a status panel has no
            // opening and closing to show)
            if (pm.status !== "ok") {
                const msg = statusText(ctx, pm);
                const slot = subRow ? section.select(".wf-sm-sub") : section.append("div").classed("wf-sm-sub", true)
                    .style("font-size", `${subSize}px`).style("line-height", `${subLineH}px`).style("height", `${subLineH}px`);
                slot.selectAll("*").remove();
                const span = slot.classed("wf-sm-state-line", true).attr("title", msg).style("color", fg(p, p.muted))
                    .append("span").style("display", "-webkit-box").style("-webkit-box-orient", "vertical").style("overflow", "hidden")
                    .style("white-space", "normal").style("max-height", `${subLineH * (subRow ? subLines : 1)}px`)
                    .style("-webkit-line-clamp", String(subRow ? subLines : 1)).text(msg);
                // The slot is nowrap (.wf-sm-sub): the message wraps to the slot's lines and is shortened at a word to
                // end inside them (a nowrap message ran past the visual at 200 x 150); the whole text is the title.
                fitTextToBox(span.node() as HTMLSpanElement, msg);
            }
            return;
        }
        if (!drawable(pm)) {
            section.append("div").classed("wf-sm-state", true)
                .style("min-height", `${grid.plotHeight}px`).style("color", fg(p, p.muted)).style("border-color", fg(p, p.track))
                .text(pm.status === "ok" ? ctx.text.tooSmall : statusText(ctx, pm));
            return;
        }
        const own = independent(pm);
        if (compact) section.classed("wf-sm-compact", true);
        const domain = own ? pm.domain : model.sharedDomain;
        const gridAt = own ? [] : sharedGrid;
        const names = namesFit && showStepNamesIn(index);
        if (compact) {
            // compact grid: the header carries the panel (see the compact rule above)
        } else if (ctx.measure) {
            // An empty plot of the drawn plot's size; its value labels are written only if the panel is in view.
            const items = bridgeOf(pm), nH = names ? namesH : 0;
            const svg = style === "horizontalRanked" ? plotSvg(section, grid.panelWidth, items.length * rowH) : plotSvg(section, grid.panelWidth, grid.plotHeight + nH);
            const labelW = sharedNames ? 0 : Math.ceil(cLabelW);
            toMeasure.push({
                section: section.node() as HTMLElement,
                write: () => style === "horizontalRanked" ? horizontalValueTexts(ctx, svg, pm, items, grid.panelWidth, rowH, labelW, totalLabelW, totalCap, domain, labelMode)
                    : style === "baselineBars" ? baselineValueTexts(ctx, svg, pm, grid.panelWidth, grid.plotHeight, domain, maxItems, ownClosing(pm), labelMode)
                        : verticalValueTexts(ctx, svg, pm, items, grid.panelWidth, grid.plotHeight, domain, maxItems, labelMode),
            });
        } else if (style === "horizontalRanked") {
            marks += drawHorizontal(ctx, section, pm, bridgeOf(pm), grid.panelWidth, rowH, sharedNames ? 0 : Math.ceil(cLabelW), totalLabelW, totalCap, domain, gridAt, labelMode);
        } else if (style === "baselineBars") {
            marks += drawBaseline(ctx, section, pm, grid.panelWidth, grid.plotHeight, names ? namesH : 0, nameLines, domain, maxItems, gridAt, ownClosing(pm), rot, labelMode);
        } else {
            marks += drawVertical(ctx, section, pm, bridgeOf(pm), grid.panelWidth, grid.plotHeight, names ? namesH : 0, nameLines, domain, maxItems, gridAt, rot, labelMode);
        }
        const feet: string[] = [];
        if (style === "baselineBars" && pm.hiddenLevels > 0) feet.push(ctx.text.hiddenLevels(pm.hiddenLevels));
        if (pm.otherCoverage) feet.push(ctx.text.partialCoverage);
        if (feet.length) {
            // The footer keeps the two lines the row budgets for it (a third line made a scrolling row taller than
            // its box, never seen whole): clamped, its whole text kept as the hover title and accessible text.
            const note = feet.join(" ");
            const foot = section.append("div").classed("wf-sm-foot", true).style("font-size", `${subSize}px`).style("color", fg(p, p.muted))
                .attr("title", note);
            foot.append("p").style("margin", "0").style("line-height", `${subLineH}px`).style("display", "-webkit-box")
                .style("-webkit-box-orient", "vertical").style("overflow", "hidden").style("-webkit-line-clamp", String(footLines)).text(note);
        } else if (footNeeded && grid.scrolls) {
            // A scrolling grid shows whole rows: every panel keeps the footer's budgeted room so every row has the
            // height the box was sized for (a row with a footer was 30 px taller than the box, never seen whole).
            section.append("div").classed("wf-sm-foot-space", true).attr("aria-hidden", "true").style("height", `${subLineH * footLines}px`);
        }
    });

    const gapSvgs = pendingGapSvgs;
    pendingGapSvgs = [];
    gapSvgs.forEach(clearGapDashes);

    // A mark's accessible name was written before its label was placed: a mark that drew its own value label states
    // that reading as the label prints it (fix round 6, review 6 item 5).
    gridEl.selectAll<SVGGElement, SmMarkDatum>("g.wf-sm-mark").each(function (d) {
        if (!this.querySelector("text.wf-sm-value")) return;
        d.labelled = true;
        this.setAttribute("aria-label", ctx.ariaLabel(d));
    });

    // A grid taller than its box (the panels do not fit at the minimum plot height) shows whole panel rows: the box
    // ends at the last row that fits whole, scrolling snaps to row tops, and a cue under the box says there is more.
    const sc = scroller.node() as HTMLDivElement;
    let inexact = false;
    if (sc.scrollHeight > sc.clientHeight + 0.5) {
        // Under the box, above the key (which may have been added here for the names or the compact line).
        (root.select(".wf-sm-key").empty() ? root.append("p") : root.insert("p", ".wf-sm-key")).classed("wf-sm-scroll-cue", true)
            .style("font-size", `${subSize}px`).style("color", fg(p, p.muted)).text(ctx.text.scrollCue);
        scroller.classed("wf-sm-snap", true);
        const top = (gridEl.node() as HTMLDivElement).getBoundingClientRect().top;
        const rowEnds = new Map<number, number>();
        Array.from((gridEl.node() as HTMLDivElement).children).forEach(el => {
            const r = el.getBoundingClientRect(), k = Math.round(r.top - top);
            rowEnds.set(k, Math.max(rowEnds.get(k) || 0, r.bottom - top));
        });
        const room = sc.clientHeight;
        const whole = Array.from(rowEnds.values()).filter(b => b <= room + 0.5);
        if (whole.length) {
            scroller.style("flex", "0 0 auto").style("height", `${Math.floor(Math.max(...whole))}px`);
        } else if (ctx.measure) {
            inexact = true;   // the box would end at a text line of the (undrawn) marks: counted by a full render
        } else {
            // No row fits whole (a card below the floor: 200 x 150 with a 64 px padding leaves a 22 px box for a
            // 40 px compact row). The box ends at the last text line that fits whole, so no line is half-drawn
            // at its edge (fix round 4); the cue says the rest scrolls.
            const scTop = sc.getBoundingClientRect().top;
            const lines: Array<[number, number]> = [];
            const walker = document.createTreeWalker(gridEl.node() as HTMLDivElement, NodeFilter.SHOW_TEXT);
            for (let n = walker.nextNode(); n; n = walker.nextNode()) {
                if (!(n.textContent || "").trim()) continue;
                const host = n.parentElement;
                if (!host || host.closest("title")) continue;
                const rects = host instanceof SVGElement ? [(host.closest("text") || host).getBoundingClientRect()]
                    : (() => { const r = document.createRange(); r.selectNodeContents(n); return Array.from(r.getClientRects()); })();
                rects.forEach(q => { if (q.width >= 0.5 && q.height >= 0.5) lines.push([q.top - scTop, q.bottom - scTop]); });
            }
            let end = room;
            for (let moved = true; moved;) {
                moved = false;
                for (const [t, b] of lines) if (t < end - 0.5 && b > end + 0.5) { end = Math.max(0, t); moved = true; }
            }
            if (end < room - 0.5) scroller.style("flex", "0 0 auto").style("height", `${Math.floor(end)}px`);
        }
    }

    // Item 3: content wider than the box's client width (a grid that scrolled although its plan did not): laid out
    // again once at the client width.
    if (!ctx.scrollbar && sc.scrollWidth > sc.clientWidth + 0.5 && sc.offsetWidth - sc.clientWidth > 0) {
        return { result: { grid, panels: panels.length, marks }, labels: 0, full: false, narrowBy: sc.offsetWidth - sc.clientWidth };
    }
    // Fix round 7 (review 7 item 5): at 90 x 60 with large type the notes, key and cue took the whole card: the scroll
    // box had no height and the cue was cut at the card's edge. A key, cue or notice line that would be cut is
    // shortened at a word to end inside the card (its whole text kept as its hover title and accessible name), or left
    // out when no line of it fits (its text kept as the visual's accessible description); then a scroll box with no
    // room for one line gives way to a single message that the card is too small, itself shortened, never cut.
    const edge = ctx.root.getBoundingClientRect().bottom;
    const dropped: string[] = [];
    Array.from(ctx.root.querySelectorAll<HTMLElement>(".wf-sm-notes > p, .wf-sm-scroll-cue, .wf-sm-key > p")).forEach(el => {
        const r = el.getBoundingClientRect();
        if (r.bottom <= edge + 0.5) return;
        const text = el.getAttribute("aria-label") || el.textContent || "";
        if (r.top + subLineH > edge + 0.5) { dropped.push(text); el.remove(); return; }
        el.style.maxHeight = `${Math.max(0, Math.floor(edge - r.top))}px`;
        el.style.overflow = "hidden";
        fitTextToBox(el, text);
        if (!(el.textContent || "").trim()) { dropped.push(text); el.remove(); }
    });
    if (dropped.length) ctx.root.setAttribute("aria-description", dropped.join(" "));
    if (sc.clientHeight < subLineH) {
        while (ctx.root.firstChild) ctx.root.removeChild(ctx.root.firstChild);
        ctx.root.removeAttribute("aria-description");
        renderConfigState(ctx.root, ctx.text.noRoom, null, f.family, fg(p, p.text), fg(p, p.muted));
        return { result: { grid: Object.assign({}, grid, { plotHeight: 0, scrolls: false }), panels: panels.length, marks: 0 }, labels: 0, full: false, compact: true };
    }
    // Roving focus: one tab stop per panel plot.
    gridEl.selectAll<SVGSVGElement, unknown>("svg.wf-sm-plot").each((_, i, nodes) => {
        const items = nodes[i].querySelectorAll(".wf-sm-mark");
        items.forEach((node, k) => node.setAttribute("tabindex", k === 0 ? "0" : "-1"));
    });
    // Fix round 6 (review 6 item 4): the labels a viewer SEES: value labels inside the scroll box (a label in a row
    // scrolled out of view is not shown), plus the step names.
    const box = (scroller.node() as HTMLDivElement).getBoundingClientRect();
    // Fix round 7 (review 7 item 2): every box is read in this one layout, before a measured candidate writes its
    // labels (a text written into an svg of fixed size moves no box), so the count forces no further layout unless a
    // plot straddles the box edge.
    const plotNodes = gridEl.selectAll<SVGSVGElement, unknown>("svg.wf-sm-plot").nodes();
    const plotRects = plotNodes.map(plot => plot.getBoundingClientRect());
    // Fix round 8 (review 8 A5): panel headings wholly inside the scroll box (read with the plot boxes, before a
    // measured candidate writes its labels). Candidates are ranked by these first, then by labels.
    const heads = Array.from(ctx.root.querySelectorAll<HTMLElement>(".wf-sm-head")).filter(h => {
        const r = h.getBoundingClientRect();
        return r.width > 0 && r.height > 0 && r.top >= box.top - 0.5 && r.bottom <= box.bottom + 0.5 && r.left >= box.left - 0.5 && r.right <= box.right + 0.5;
    }).length;
    if (ctx.measure) {
        toMeasure.filter(m => { const r = m.section.getBoundingClientRect(); return r.bottom > box.top && r.top < box.bottom; }).forEach(m => m.write());
    }
    // A plot's value labels lie within `near` of it (a label sits at most one line plus a gap outside its plot). A plot
    // farther than that from the box holds no label in it and one inside the box by that margin holds all of them in
    // it; only a plot between has its texts read (a plot out of view is not laid out until it nears the view, fix
    // round 7, and reading a text's box would lay it out).
    const near = f.valueSize * 2 + 4;
    const valueLabels = plotNodes.reduce((n, plot, k) => {
        const pr = plotRects[k];
        if (pr.bottom < box.top - near || pr.top > box.bottom + near) return n;
        if (pr.top >= box.top + near && pr.bottom <= box.bottom - near) return n + plot.querySelectorAll("text.wf-sm-value").length;
        return n + Array.from(plot.querySelectorAll<SVGTextElement>("text.wf-sm-value")).filter(t => {
            const r = t.getBoundingClientRect();
            return r.top >= box.top - 0.5 && r.bottom <= box.bottom + 0.5;
        }).length;
    }, 0);
    const nameLabels = compact || !namesFit ? 0 : panels.filter(drawable).reduce((n, pm) => n + stepLabelSet(pm).length, 0);
    const full = !compact && namesFit && labelMode.totals && (style === "baselineBars" || labelMode.drivers);
    return { result: { grid, panels: panels.length, marks }, labels: valueLabels + nameLabels, full, inexact, compact, plotsOnScroll, heads };
}

/** A measured plot's value label: the same element, class, place, size and weight as the drawn one (its colour and
 *  mark group do not change its box). */
function valueText(svg: Svg, x: number, y: number, anchor: string, size: number, weight: string | null, central: boolean): d3Selection.Selection<SVGTextElement, unknown, null, undefined> {
    const t = svg.append("text").classed("wf-sm-value", true).attr("x", x).attr("y", y).attr("text-anchor", anchor);
    if (central) t.attr("dominant-baseline", "central");
    t.attr("font-size", `${size}px`);
    if (weight !== null) t.style("font-weight", weight);
    t.style("font-feature-settings", "\"tnum\"");
    return t as unknown as d3Selection.Selection<SVGTextElement, unknown, null, undefined>;
}

/** drawVertical's value labels only. */
function verticalValueTexts(ctx: SmRenderContext, svg: Svg, pm: PanelModel, items: BridgeStep[], width: number, plotH: number,
    domain: [number, number], slots: number, mode: LabelMode): void {
    verticalLabels(ctx, pm, items, width, plotH, domain, slots, mode.drivers).labels.filter(l => l.total ? mode.totals : mode.drivers)
        .forEach(l => valueText(svg, l.x, l.y, l.anchor, ctx.fonts.valueSize, l.weight, false).text(l.text));
}

/** drawHorizontal's value labels only. */
function horizontalValueTexts(ctx: SmRenderContext, svg: Svg, pm: PanelModel, items: BridgeStep[], width: number, rowH: number, labelW: number,
    totalLabelW: number, totalCap: number, domain: [number, number], mode: LabelMode): void {
    const f = ctx.fonts, format = ctx.format;
    const pad = totalLabelW + 6;
    const left = labelW + (domain[0] < 0 ? pad : 2), right = Math.max(left + 8, width - pad);
    const x = (v: number) => project(v, domain[0], domain[1], left, right);
    const valueSize = Math.min(f.valueSize, rowH - 2);
    const PARTIAL = ctx.text.partialMark;
    const totals = fitTotals(items, b => fitValue(ctx, b.value, false, b.kind === "end" && panelPartial(pm, ctx.partialTotals) ? PARTIAL : "",
        Math.min(totalCap, Math.max(totalLabelW, 0)), valueSize, b.kind === "end" ? "700" : f.valueWeight), PARTIAL);
    items.forEach((b, i) => {
        if (b.kind === "gap") return;
        const x0 = x(b.cumStart), x1 = x(b.cumEnd);
        if (b.kind === "start" || b.kind === "end") {
            const text = mode.totals ? totals.get(b) ?? null : null;
            if (!text) return;
            const leftSide = b.cumEnd < 0;
            valueText(svg, leftSide ? Math.min(x0, x1) - 4 : Math.max(x0, x1) + 4, i * rowH + rowH / 2, leftSide ? "end" : "start", valueSize,
                b.kind === "end" ? "700" : f.valueWeight, true).text(text);
        } else if (mode.drivers) {
            const side = driverSide(ctx, b, x, width, rowH, labelW);
            if (!side) return;
            valueText(svg, side === "right" ? Math.max(x0, x1) + 4 : Math.min(x0, x1) - 4, i * rowH + rowH / 2, side === "right" ? "start" : "end",
                Math.min(f.axisSize, rowH - 2), null, true).text(signed(ctx.stepFormat || format, b.value));
        }
    });
}

/** drawBaseline's value labels only. */
function baselineValueTexts(ctx: SmRenderContext, svg: Svg, pm: PanelModel, width: number, plotH: number,
    domain: [number, number], slots: number, ownClosing: boolean, mode: LabelMode): void {
    if (!mode.totals) return;
    const f = ctx.fonts;
    const top = f.valueSize + 6, bottom = plotH - (domain[0] < 0 ? f.valueSize + 6 : 2);
    const y = (v: number) => project(v, domain[0], domain[1], bottom, top);
    const shown = pm.levels.slice(0, pm.levels.length - pm.hiddenLevels);
    const step = width / Math.max(slots, shown.length + (ownClosing ? 1 : 0), 1);
    const barW = Math.max(2, step * ctx.barWidthRatio);
    const x = (i: number) => i * step + (step - barW) / 2;
    const lastDrawn = shown.reduce((last, l, i) => l.level !== null ? i : last, -1);
    const closingIndex = ownClosing ? -1 : pm.hiddenLevels === 0 ? lastDrawn : -1;
    const put = (i: number, v: number, marked: boolean) => {
        const text = fitValue(ctx, v, false, marked ? ctx.text.partialMark : "", width, f.valueSize, "700");
        const at = text ? baselineLabelAt(ctx, pm, text, i, v, width, plotH, y, x, barW, shown, ownClosing) : null;
        if (text && at) valueText(svg, at.x, at.y, at.anchor, f.valueSize, "700", false).text(text);
    };
    if (!ownClosing && lastDrawn >= 0) {
        const l = shown[lastDrawn];
        put(lastDrawn, l.level as number, lastDrawn === closingIndex ? panelPartial(pm, ctx.partialTotals) : ctx.partialTotals || l.partial);
    }
    if (ownClosing && pm.bridge.some(b => b.kind === "end")) put(shown.length, pm.closing, panelPartial(pm, ctx.partialTotals));
}

function statusText(ctx: SmRenderContext, pm: PanelModel): string {
    switch (pm.status) {
        case "noOpening": return ctx.text.noOpening;
        case "inconsistentOpening": return ctx.text.inconsistentOpening;
        case "otherIncomplete": return ctx.text.otherIncomplete;
        case "otherIncompatible": return ctx.text.otherIncompatible;
        case "overflow": return ctx.text.overflow;
        default: return "";
    }
}

function plotSvg(section: Div, width: number, height: number): Svg {
    return section.append("svg").classed("wf-sm-plot", true)
        .attr("width", Math.max(1, Math.floor(width))).attr("height", Math.max(1, Math.ceil(height))) as unknown as Svg;
}

/** A focusable mark group: a transparent hit area plus the drawn shape; datum bound for interactions. */
function markGroup(ctx: SmRenderContext, parent: G | Svg, datum: SmMarkDatum, hit: [number, number, number, number]): G {
    const selectable = ctx.selectable(datum);
    const g = (parent as G).append("g").classed("wf-sm-mark", true)
        .attr("role", selectable ? "button" : "img")
        .attr("aria-label", ctx.ariaLabel(datum))
        .datum(datum) as unknown as G;
    g.append("rect").classed("wf-sm-hit", true)
        .attr("x", hit[0]).attr("y", hit[1]).attr("width", Math.max(1, hit[2])).attr("height", Math.max(1, hit[3]))
        .attr("fill", "transparent");
    return g;
}

/** A bar: LED blocks (the single chart's Quantised Bars) when it is at least three blocks long, solid
 *  below that so hairline steps stay visible. The `.wf-sm-bar` element carries the bar's extent and its
 *  fill/stroke; LED blocks inherit them. */
function drawBar(ctx: SmRenderContext, g: G, orient: "v" | "h", x: number, y: number, w: number, h: number, fill: string, rx: number): d3Selection.Selection<SVGElement, unknown, null, undefined> {
    const span = orient === "v" ? h : w;
    if (!ctx.quantised || span < MIN_LED_SPAN) {
        return g.append("rect").classed("wf-sm-bar", true).attr("x", x).attr("y", y).attr("width", w).attr("height", h)
            .attr("rx", rx).attr("fill", fill) as unknown as d3Selection.Selection<SVGElement, unknown, null, undefined>;
    }
    const bar = g.append("g").classed("wf-sm-bar wf-sm-quantised", true)
        .attr("x", x).attr("y", y).attr("width", w).attr("height", h).attr("fill", fill);
    const n = Math.max(1, Math.floor((span + SEG_GAP) / (SEG + SEG_GAP)));
    const segLen = (span - (n - 1) * SEG_GAP) / n;
    for (let k = 0; k < n; k++) {
        const off = k * (segLen + SEG_GAP);
        const led = bar.append("rect").classed("wf-sm-led", true).attr("rx", Math.min(2, rx + 1)).attr("ry", Math.min(2, rx + 1));
        if (orient === "v") led.attr("x", x).attr("y", y + off).attr("width", w).attr("height", segLen);
        else led.attr("x", x + off).attr("y", y).attr("width", segLen).attr("height", h);
    }
    return bar as unknown as d3Selection.Selection<SVGElement, unknown, null, undefined>;
}

function drawGridlines(ctx: SmRenderContext, svg: Svg, values: number[], orient: "v" | "h", pos: (v: number) => number, from: number, to: number): void {
    const p = ctx.palette;
    if (!p.gridline && !p.hc) return;
    if (p.hc && !p.gridline) return;
    values.forEach(v => {
        const c = pos(v);
        const line = svg.append("line").classed("wf-sm-gridline", true).attr("data-value", String(v))
            .attr("stroke", p.hc ? p.hcFg : (p.gridline as string)).attr("stroke-width", p.gridlineWidth)
            .attr("stroke-dasharray", p.hc ? "1 3" : null).style("pointer-events", "none");
        if (orient === "v") line.attr("x1", from).attr("x2", to).attr("y1", c).attr("y2", c);
        else line.attr("x1", c).attr("x2", c).attr("y1", from).attr("y2", to);
    });
}

function drawNames(svg: Svg, labels: string[][], centers: number[], y: number, step: number, lines: number, ctx: SmRenderContext, titles: string[], rot = 0): void {
    const f = ctx.fonts, p = ctx.palette;
    const lineH = Math.ceil(f.axisSize * 1.25);
    if (rot > 0) {
        // Turned -90 degrees about the top of the names row: read bottom to top, ending under the bar.
        labels.forEach((parts, i) => {
            const t = svg.append("text").classed("wf-sm-name wf-sm-name-rot", true)
                .attr("x", centers[i]).attr("y", y + 2).attr("text-anchor", "end").attr("dominant-baseline", "central")
                .attr("transform", `rotate(-90 ${centers[i]} ${y + 2})`)
                .attr("font-size", `${f.axisSize}px`).attr("fill", fg(p, p.muted))
                .text(ellipsize(parts.join(" "), rot, f.axisSize, f.family, "400"));
            t.append("title").text(titles[i]);
        });
        return;
    }
    labels.forEach((parts, i) => {
        const t = svg.append("text").classed("wf-sm-name", true)
            .attr("x", centers[i]).attr("y", y).attr("text-anchor", "middle")
            .attr("font-size", `${f.axisSize}px`).attr("fill", fg(p, p.muted));
        parts.slice(0, Math.max(1, lines)).forEach((part, k) => t.append("tspan").attr("x", centers[i]).attr("dy", k === 0 ? `${f.axisSize}` : `${lineH}`).text(part));
        t.append("title").text(titles[i]);
    });
}

function nameParts(text: string, step: number, lines: number, ctx: SmRenderContext): string[] {
    const f = ctx.fonts;
    return lines > 1 ? wrapTwo(text, step - 2, f.axisSize, f.family) : [ellipsize(text, step - 2, f.axisSize, f.family, "400")];
}

/** A delivered step with no numeric value, in a bridge slot: a short dashed, hollow outline at the running level
 *  (across the bar's thickness, a few pixels along the value axis, so it never reads as a connector or a zero
 *  step), and an en dash where its value label would go when there is room. Connectors pass it unbroken. */
function drawGapMark(ctx: SmRenderContext, g: G, orient: "v" | "h", level: number, from: number, thickness: number,
    room: { min: number; max: number }, avoid: number | null = null): void {   // room: the plot's extent along the value axis
    // avoid: a line drawn across the plot after the marks (Bars against baseline's opening line); the dash glyph never
    // sits on it, so the dash reads on the surface (fix round 2: it measured 2.77-3.93:1 where the line crossed it).
    const p = ctx.palette, f = ctx.fonts;
    const len = Math.max(6, Math.min(12, Math.round(f.valueSize * 0.9)));
    const ink = fg(p, p.muted);
    const rect = g.append("rect").classed("wf-sm-gap", true).attr("fill", "none").attr("stroke", ink)
        .attr("stroke-width", 1.25).attr("stroke-dasharray", "3 2").attr("rx", 1);
    const dash = "\u2013";
    // Fix round 8 (review 8 item 6, A6): the box stays inside the plot along the value axis. A running level at the
    // plot's edge drew half the box past it, across the header's "own scale" tag (39.1 x 2.8 px at 641x419).
    const inside = (v: number): number => Math.max(room.min, Math.min(room.max - len, v));
    if (orient === "v") {
        rect.attr("x", from).attr("y", inside(level - len / 2)).attr("width", Math.max(2, thickness)).attr("height", len);
        // room is the plot's vertical extent: the dash sits above the mark, else under it, else is left out.
        const top = level - len / 2 - 4, under = level + len / 2 + 2 + f.valueSize;
        let y = top - f.valueSize >= room.min ? top : under <= room.max ? under : null;
        const hits = (v: number) => avoid !== null && avoid >= v - f.valueSize - 1 && avoid <= v + 2;
        if (y !== null && hits(y)) {
            // past the line on the same side of the mark, else the other candidate, else beyond the line on that side
            const past = y === under ? avoid! + 3 + f.valueSize : avoid! - 3;
            const other = y === under ? top : under;
            const fits = (v: number) => v - f.valueSize >= room.min && v <= room.max && !hits(v);
            y = fits(past) ? past : fits(other) ? other : y;
        }
        if (y !== null) {
            g.append("text").classed("wf-sm-gap-dash", true).attr("x", from + thickness / 2).attr("y", y)
                .attr("text-anchor", "middle").attr("font-size", `${f.valueSize}px`).attr("fill", ink).text(dash);
        }
    } else {
        rect.attr("x", inside(level - len / 2)).attr("y", from).attr("width", len).attr("height", Math.max(2, thickness));
        const size = Math.min(f.axisSize, Math.max(6, thickness + 4));
        const w = measureText(dash, size, f.family);
        const right = level + len / 2 + 4;
        const x = right + w <= room.max ? right : level - len / 2 - 4 - w >= room.min ? level - len / 2 - 4 - w : null;
        if (x !== null) {
            g.append("text").classed("wf-sm-gap-dash", true).attr("x", x).attr("y", from + thickness / 2)
                .attr("dominant-baseline", "central").attr("font-size", `${size}px`).attr("fill", ink).text(dash);
        }
    }
}

/** A blank step's en dash is left out wherever its box meets a label's (fix round 4: in Bars against baseline the
 *  dash sat under the closing label pinned to the panel edge, so "1.28M" read "-1.28M"). Run after every label of
 *  the plot is drawn; the step keeps its hollow mark, its tooltip and its accessible name. */
/** Plots whose blank-step boxes and dashes are cleared after the whole grid is built (fix round 7, review 7 item 2:
 *  clearing each plot as it was drawn read client boxes once per panel, a forced layout of the growing grid every
 *  time; a plot's clearing moves only its own marks inside its own fixed-size svg, so the order does not matter). */
let pendingGapSvgs: Svg[] = [];

function clearGapDashes(svg: Svg): void {
    const node = svg.node() as SVGSVGElement;
    // No blank step in this plot: nothing to clear (and no layout read).
    if (!node.querySelector("rect.wf-sm-gap, text.wf-sm-gap-dash")) return;
    // A blank step's dashed box that meets or touches a value label gives way: the label keeps its place (one label
    // mode per grid) and the box's edge toward the label moves 2 px clear of it (its stroke included), keeping at
    // least 4 px of box at the running level, else the whole box moves past the label (fix round 4: Bars against
    // baseline's closing label, pinned to the panel edge, ran across the box at 300x200 and butted it at 640x360).
    const values = Array.from(node.querySelectorAll<SVGTextElement>("text.wf-sm-value")).map(e => e.getBoundingClientRect());
    node.querySelectorAll<SVGRectElement>("rect.wf-sm-gap").forEach(rect => {
        for (const l of values) {
            const r = rect.getBoundingClientRect();
            if (!(l.left <= r.right + 1 && r.left <= l.right + 1 && l.top <= r.bottom + 1 && r.top <= l.bottom + 1)) continue;
            const y = Number(rect.getAttribute("y")), h = Number(rect.getAttribute("height"));
            if ((l.top + l.bottom) / 2 < (r.top + r.bottom) / 2) {
                const cut = l.bottom + 2 - r.top;   // the label is above: the box's top comes down (trimmed, else moved)
                rect.setAttribute("y", String(y + cut));
                if (h - cut >= 4) rect.setAttribute("height", String(h - cut));
            } else {
                const cut = r.bottom - (l.top - 2);   // below: the box's bottom comes up (trimmed, else moved)
                if (h - cut >= 4) rect.setAttribute("height", String(h - cut)); else rect.setAttribute("y", String(y - cut));
            }
        }
    });
    // Client boxes (one frame for every text, turned names included); a 1 px clearance so the dash never touches.
    // Fix round 7 (review 7 item 6): a dash also gives way to another mark's bar and to a dash already kept (two
    // blank steps in narrow slots drew overlapping dashes); the gap mark keeps its accessible name.
    const labels = Array.from(node.querySelectorAll<SVGTextElement>("text.wf-sm-value, text.wf-sm-name")).map(e => e.getBoundingClientRect());
    const bars = Array.from(node.querySelectorAll<SVGElement>(".wf-sm-bar")).map(e => [e.closest(".wf-sm-mark"), e.getBoundingClientRect()] as [Element | null, DOMRect]);
    node.querySelectorAll<SVGTextElement>("text.wf-sm-gap-dash").forEach(d => {
        const b = d.getBoundingClientRect();
        const own = d.closest(".wf-sm-mark");
        const meets = labels.some(l => b.left < l.right + 1 && l.left < b.right + 1 && b.top < l.bottom + 1 && l.top < b.bottom + 1)
            || bars.some(([m, l]) => m !== own && Math.min(b.right, l.right) - Math.max(b.left, l.left) > 0 && Math.min(b.bottom, l.bottom) - Math.max(b.top, l.top) > 0);
        if (meets) d.remove(); else labels.push(b);
    });
}

/** Style B: the vertical bridge in a panel box. */
/** Which value labels a grid draws: chosen ONCE per grid (labelModeFor), never per panel or per row. */
interface LabelMode { drivers: boolean; totals: boolean }

/** The grid's label mode: the most detailed every drawn panel can show whole (driver and total labels, else
 *  drivers only, else totals only, else none). `fits(pm, drivers)` says whether the panel's drivers all place
 *  and whether its totals all place with driver labels on (`drivers` true) or off (a total may then borrow room). */
function labelModeFor<T>(panels: T[], fits: (pm: T, drivers: boolean) => { drivers: boolean; totals: boolean }): LabelMode {
    // Fix round 7 (review 7 item 2): the same answer as laying out every panel both ways, stopping at the first panel
    // that decides it (fits is pure; the column search asks this once per candidate).
    let totalsOn = true;
    for (const pm of panels) {
        const r = fits(pm, true);
        if (!r.drivers) return { drivers: false, totals: panels.every(q => fits(q, false).totals) };
        if (!r.totals) totalsOn = false;
    }
    return { drivers: true, totals: totalsOn };
}

interface ValueLabel { i: number; text: string; x: number; y: number; anchor: string; weight: string; total: boolean }

/** Style B value labels for one panel, placed (or dropped) exactly as drawVertical draws them, with driver labels
 *  on or off. `drivers` reports that every driver label fits its slot and has room; `totals` that every total does. */
function verticalLabels(ctx: SmRenderContext, pm: PanelModel, items: BridgeStep[], width: number, plotH: number,
    domain: [number, number], slots: number, driversOn: boolean): { labels: ValueLabel[]; drivers: boolean; totals: boolean } {
    const f = ctx.fonts, format = ctx.format;
    const top = f.valueSize + 6, bottom = plotH - (domain[0] < 0 ? f.valueSize + 6 : 2);
    const y = (v: number) => project(v, domain[0], domain[1], bottom, top);
    const step = width / Math.max(slots, items.length);
    const barW = Math.max(2, step * ctx.barWidthRatio);
    const x = (i: number) => i * step + (step - barW) / 2;
    const PARTIAL = ctx.text.partialMark;
    const suffix = (b: BridgeStep) => b.kind === "end" && panelPartial(pm, ctx.partialTotals) ? PARTIAL : "";
    const isTotal = (b: BridgeStep) => b.kind === "start" || b.kind === "end";
    const driverTexts = items.map(b => isTotal(b) || b.kind === "gap" ? null : signed(ctx.stepFormat || format, b.value));
    const stepLabelsFit = items.every((b, i) => driverTexts[i] === null || measureText(driverTexts[i] as string, f.valueSize, f.family, f.valueWeight) <= step - 2);
    const geo = items.map(b => {
        const y0 = y(b.cumStart), y1 = y(b.cumEnd);
        return { yt: Math.min(y0, y1), h: Math.max(b.kind === "zero" ? 0 : 1, Math.abs(y1 - y0)) };
    });
    const totals = fitTotals(items, b => fitValue(ctx, b.value, false, suffix(b), step - 2, f.valueSize, b.kind === "end" ? "700" : f.valueWeight), PARTIAL);
    const labels: ValueLabel[] = [];
    let drivers = stepLabelsFit, totalsOk = true;
    items.forEach((b, i) => {
        if (b.kind === "gap") return;
        const { yt, h } = geo[i];
        // Totals: inside their own slot, abbreviated when needed; a wider label may borrow its neighbour's
        // room only when lifted clear of the neighbour's bar, and only with driver labels off.
        let text: string | null = null;
        let lift = 0;
        if (isTotal(b)) {
            text = totals.get(b) ?? null;
            if (!text && !driversOn) {
                const full = (ctx.stepFormat || format)(b.value) + suffix(b);
                const w = measureText(full, f.valueSize, f.family, b.kind === "end" ? "700" : f.valueWeight);
                if (w <= step + Math.min(step, 12)) {
                    const n = i === 0 ? 1 : i === items.length - 1 ? i - 1 : -1;
                    if (n >= 0) { lift = Math.min(yt, geo[n].yt); text = full; }
                }
            }
        } else {
            text = stepLabelsFit ? driverTexts[i] : null;
        }
        let placed = false;
        if (text) {
            const weight = b.kind === "end" ? "700" : f.valueWeight;
            const labelW = measureText(text, f.valueSize, f.family, weight);
            const fitsBelow = yt + h + f.valueSize + 2 <= plotH;
            const above = lift > 0 || b.cumEnd >= b.cumStart || isTotal(b) && b.cumEnd >= 0 || !fitsBelow;
            const ly = above ? (lift > 0 ? lift : yt) - 4 : yt + h + f.valueSize + 2;
            if (!(above && ly < f.valueSize)) {   // no room above the neighbour: drop, never overlap
                const [lx, anchor] = keepInside(x(i) + barW / 2, labelW, width);
                labels.push({ i, text, x: lx, y: ly, anchor, weight, total: isTotal(b) });
                placed = true;
            }
        }
        if (isTotal(b)) totalsOk = totalsOk && placed; else drivers = drivers && placed;
    });
    return { labels, drivers, totals: totalsOk };
}

function drawVertical(ctx: SmRenderContext, section: Div, pm: PanelModel, items: BridgeStep[], width: number, plotH: number, namesH: number, nameLines: number,
    domain: [number, number], slots: number, gridAt: number[], rot: number, mode: LabelMode): number {
    const p = ctx.palette;
    const svg = plotSvg(section, width, plotH + namesH);
    const f = ctx.fonts;
    const top = f.valueSize + 6, bottom = plotH - (domain[0] < 0 ? f.valueSize + 6 : 2);
    const y = (v: number) => project(v, domain[0], domain[1], bottom, top);
    const step = width / Math.max(slots, items.length);
    const barW = Math.max(2, step * ctx.barWidthRatio);
    const x = (i: number) => i * step + (step - barW) / 2;
    drawGridlines(ctx, svg, gridAt, "v", y, 0, width);
    if (domain[0] < 0 && domain[1] > 0) {
        svg.append("line").classed("wf-sm-zero", true).attr("x1", 0).attr("x2", width).attr("y1", y(0)).attr("y2", y(0))
            .attr("stroke", fg(p, p.axis)).attr("stroke-width", 1);
    }
    if (ctx.showConnectors) {
        for (let i = 0; i < items.length - 1; i++) {
            const ly = y(items[i].cumEnd);
            svg.append("line").classed("wf-sm-connector", true)
                .attr("x1", x(i) + barW).attr("x2", x(i + 1)).attr("y1", ly).attr("y2", ly)
                .attr("stroke", fg(p, p.connector)).attr("stroke-width", 1.5).attr("opacity", p.hc ? 1 : 0.55);
        }
        // Through a blank slot too: the running level carries on past a step with no value.
        items.forEach((b, i) => {
            if (b.kind !== "gap") return;
            const ly = y(b.cumEnd);
            svg.append("line").classed("wf-sm-connector", true).attr("x1", x(i)).attr("x2", x(i) + barW).attr("y1", ly).attr("y2", ly)
                .attr("stroke", fg(p, p.connector)).attr("stroke-width", 1.5).attr("opacity", p.hc ? 1 : 0.55);
        });
    }
    const isTotal = (b: BridgeStep) => b.kind === "start" || b.kind === "end";
    const geo = items.map(b => {
        const y0 = y(b.cumStart), y1 = y(b.cumEnd);
        return { yt: Math.min(y0, y1), h: Math.max(b.kind === "zero" ? 0 : 1, Math.abs(y1 - y0)) };
    });
    // The grid's label mode decides which labels draw; each is placed by verticalLabels (the mode's pre-pass).
    const placed = new Map(verticalLabels(ctx, pm, items, width, plotH, domain, slots, mode.drivers).labels
        .filter(l => l.total ? mode.totals : mode.drivers).map(l => [l.i, l]));
    items.forEach((b, i) => {
        const { yt, h } = geo[i];
        const g = markGroup(ctx, svg, { panel: pm, step: b }, [i * step, 0, step, plotH]);
        if (b.kind === "gap") {
            // An unusable reading keeps its slot: its own "no value" mark at the running level.
            drawGapMark(ctx, g, "v", yt, x(i), barW, { min: 0, max: plotH });
            return;
        }
        if (b.kind === "zero") {
            g.append("line").classed("wf-sm-bar wf-sm-flat", true).attr("x1", x(i)).attr("x2", x(i) + barW).attr("y1", yt).attr("y2", yt)
                .attr("stroke", fg(p, p.muted)).attr("stroke-width", 2);
        } else {
            const bar = drawBar(ctx, g, "v", x(i), yt, barW, h, stepFill(p, b), Math.min(2, barW / 4));
            if (b.partial && !isTotal(b)) bar.classed("wf-sm-partial", true).attr("stroke", fg(p, p.text)).attr("stroke-width", 1).attr("stroke-dasharray", "3 2");
        }
        const l = placed.get(i);
        if (l) {
            g.append("text").classed("wf-sm-value", true)
                .attr("x", l.x).attr("y", l.y)
                .attr("text-anchor", l.anchor).attr("font-size", `${f.valueSize}px`)
                .style("font-weight", l.weight).style("font-feature-settings", "\"tnum\"")
                .attr("fill", stepInk(p, b)).text(l.text);
        }
    });
    if (namesH) {
        drawNames(svg, items.map(b => rot ? [b.label] : nameParts(b.label, step, nameLines, ctx)), items.map((_, i) => x(i) + barW / 2), plotH + 2, step, nameLines, ctx, items.map(b => b.label), rot);
    }
    pendingGapSvgs.push(svg);
    return items.length;
}

/** Style C: the horizontal bridge in a panel box (panels arrive ranked by net change). */
/** Style C: whether every total label and every driver label of a panel places (as drawHorizontal draws them). */
function horizontalLabelsFit(ctx: SmRenderContext, pm: PanelModel, items: BridgeStep[], width: number, rowH: number, labelW: number,
    totalLabelW: number, totalCap: number, domain: [number, number]): { drivers: boolean; totals: boolean } {
    const f = ctx.fonts;
    const pad = totalLabelW + 6;
    const left = labelW + (domain[0] < 0 ? pad : 2), right = Math.max(left + 8, width - pad);
    const x = (v: number) => project(v, domain[0], domain[1], left, right);
    const valueSize = Math.min(f.valueSize, rowH - 2);
    const PARTIAL = ctx.text.partialMark;
    const totals = fitTotals(items, b => fitValue(ctx, b.value, false, b.kind === "end" && panelPartial(pm, ctx.partialTotals) ? PARTIAL : "",
        Math.min(totalCap, Math.max(totalLabelW, 0)), valueSize, b.kind === "end" ? "700" : f.valueWeight), PARTIAL);
    let drivers = true, totalsOk = true;
    items.forEach(b => {
        if (b.kind === "gap") return;
        if (b.kind === "start" || b.kind === "end") { totalsOk = totalsOk && !!totals.get(b); return; }
        drivers = drivers && driverSide(ctx, b, x, width, rowH, labelW) !== null;
    });
    return { drivers, totals: totalsOk };
}

/** Style C driver value side: right of the bar, else left of it, else none (dropped). */
function driverSide(ctx: SmRenderContext, b: BridgeStep, x: (v: number) => number, width: number, rowH: number, labelW: number): "right" | "left" | null {
    const f = ctx.fonts;
    const lw = measureText(signed(ctx.stepFormat || ctx.format, b.value), Math.min(f.axisSize, rowH - 2), f.family);
    const hi = Math.max(x(b.cumStart), x(b.cumEnd)), lo = Math.min(x(b.cumStart), x(b.cumEnd));
    return hi + 4 + lw <= width ? "right" : lo - 4 - lw >= labelW ? "left" : null;
}

function drawHorizontal(ctx: SmRenderContext, section: Div, pm: PanelModel, items: BridgeStep[], width: number, rowH: number, labelW: number,
    totalLabelW: number, totalCap: number, domain: [number, number], gridAt: number[], mode: LabelMode): number {
    const p = ctx.palette, f = ctx.fonts, format = ctx.format;
    const height = items.length * rowH;
    const svg = plotSvg(section, width, height);
    const pad = totalLabelW + 6;
    const left = labelW + (domain[0] < 0 ? pad : 2), right = Math.max(left + 8, width - pad);
    const x = (v: number) => project(v, domain[0], domain[1], left, right);
    const barH = Math.max(3, rowH * ctx.barWidthRatio);
    const yOf = (i: number) => i * rowH + (rowH - barH) / 2;
    drawGridlines(ctx, svg, gridAt, "h", x, 0, height);
    svg.append("line").classed("wf-sm-axis", true).attr("x1", x(0)).attr("x2", x(0)).attr("y1", 0).attr("y2", height)
        .attr("stroke", fg(p, p.axis)).attr("stroke-width", 1);
    if (ctx.showConnectors) {
        for (let i = 0; i < items.length - 1; i++) {
            const lx = x(items[i].cumEnd);
            svg.append("line").classed("wf-sm-connector", true)
                .attr("x1", lx).attr("x2", lx).attr("y1", yOf(i) + barH).attr("y2", yOf(i + 1))
                .attr("stroke", fg(p, p.connector)).attr("stroke-width", 1.5).attr("opacity", p.hc ? 1 : 0.55);
        }
        items.forEach((b, i) => {
            if (b.kind !== "gap") return;
            const lx = x(b.cumEnd);
            svg.append("line").classed("wf-sm-connector", true).attr("x1", lx).attr("x2", lx).attr("y1", yOf(i)).attr("y2", yOf(i) + barH)
                .attr("stroke", fg(p, p.connector)).attr("stroke-width", 1.5).attr("opacity", p.hc ? 1 : 0.55);
        });
    }
    const valueSize = Math.min(f.valueSize, rowH - 2);
    const PARTIAL = ctx.text.partialMark;
    const totals = fitTotals(items, b => fitValue(ctx, b.value, false, b.kind === "end" && panelPartial(pm, ctx.partialTotals) ? PARTIAL : "",
        Math.min(totalCap, Math.max(totalLabelW, 0)), valueSize, b.kind === "end" ? "700" : f.valueWeight), PARTIAL);
    items.forEach((b, i) => {
        const x0 = x(b.cumStart), x1 = x(b.cumEnd);
        const xl = Math.min(x0, x1), w = Math.abs(x1 - x0);
        const g = markGroup(ctx, svg, { panel: pm, step: b }, [0, i * rowH, width, rowH]);
        if (labelW > 0) {
            const name = g.append("text").classed("wf-sm-name", true).attr("x", labelW - 4).attr("y", i * rowH + rowH / 2)
                .attr("text-anchor", "end").attr("dominant-baseline", "central").attr("font-size", `${f.axisSize}px`)
                .attr("fill", fg(p, p.muted)).text(ellipsize(b.label, labelW - 6, f.axisSize, f.family, "400"));
            name.append("title").text(b.label);
        }
        if (b.kind === "gap") {
            drawGapMark(ctx, g, "h", x1, yOf(i), barH, { min: labelW, max: width });
            return;
        }
        if (b.kind === "zero") {
            g.append("line").classed("wf-sm-bar wf-sm-flat", true).attr("x1", x1).attr("x2", x1).attr("y1", yOf(i)).attr("y2", yOf(i) + barH)
                .attr("stroke", fg(p, p.muted)).attr("stroke-width", 2);
        } else {
            const bar = drawBar(ctx, g, "h", xl, yOf(i), Math.max(1, w), barH, stepFill(p, b), Math.min(2, barH / 4));
            if (b.partial && b.kind !== "start" && b.kind !== "end") bar.classed("wf-sm-partial", true).attr("stroke", fg(p, p.text)).attr("stroke-width", 1).attr("stroke-dasharray", "3 2");
        }
        if (b.kind === "start" || b.kind === "end") {
            const end = b.kind === "end";
            const text = mode.totals ? totals.get(b) ?? null : null;
            if (text) {
                const leftSide = b.cumEnd < 0;
                g.append("text").classed("wf-sm-value", true)
                    .attr("x", leftSide ? Math.min(x0, x1) - 4 : Math.max(x0, x1) + 4).attr("y", i * rowH + rowH / 2)
                    .attr("text-anchor", leftSide ? "end" : "start").attr("dominant-baseline", "central")
                    .attr("font-size", `${valueSize}px`).style("font-weight", end ? "700" : f.valueWeight)
                    .style("font-feature-settings", "\"tnum\"").attr("fill", stepInk(p, b)).text(text);
            }
        } else if (mode.drivers) {
            // Signed step value beside the bar (right of it, else left of it): carries the direction in words,
            // which high contrast's single ink cannot carry in colour. The grid's mode has it on only when every
            // panel's driver values place.
            const label = signed(ctx.stepFormat || format, b.value);
            const size = Math.min(f.axisSize, rowH - 2);
            const hi = Math.max(x0, x1), lo = Math.min(x0, x1);
            const side = driverSide(ctx, b, x, width, rowH, labelW);
            if (side) {
                g.append("text").classed("wf-sm-value wf-sm-step-value", true)
                    .attr("x", side === "right" ? hi + 4 : lo - 4).attr("y", i * rowH + rowH / 2)
                    .attr("text-anchor", side === "right" ? "start" : "end").attr("dominant-baseline", "central")
                    .attr("font-size", `${size}px`).style("font-feature-settings", "\"tnum\"")
                    .attr("fill", stepInk(p, b)).text(label);
            }
        }
    });
    pendingGapSvgs.push(svg);
    return items.length;
}

/** Style C shared step names: one column per grid row when every panel's steps align. */
function drawSharedNames(gridEl: Div, items: BridgeStep[], offset: number, rowH: number, width: number, f: SmFonts, p: SmPalette): void {
    const cell = gridEl.append("div").classed("wf-sm-names", true).attr("aria-hidden", "true");
    const svg = cell.append("svg").attr("width", width).attr("height", offset + items.length * rowH);
    items.forEach((b, i) => {
        const t = svg.append("text").classed("wf-sm-name", true).attr("x", width - 4).attr("y", offset + i * rowH + rowH / 2)
            .attr("text-anchor", "end").attr("dominant-baseline", "central").attr("font-size", `${f.axisSize}px`)
            .attr("fill", fg(p, p.muted)).text(ellipsize(b.label, width - 6, f.axisSize, f.family, "400"));
        t.append("title").text(b.label);
    });
}

/** Style A: reconstructed levels as zero-based bars against the opening baseline (approved drawing:
 *  earlier levels neutral, the closing bar in its direction colour from the opening, the opening as a
 *  line). High contrast: closing solid, levels outlined, below-opening levels hatched. */
/** Style A: whether the panel's closing value label places (as drawBaseline draws it). */
function baselineLabelFits(ctx: SmRenderContext, pm: PanelModel, width: number, plotH: number, domain: [number, number],
    slots: number, ownClosing: boolean): boolean {
    // Fix round 8 (review 8 item 7, A7): the grid-wide choice asks the same question the drawing does: the label's text
    // fits AND baselineLabelAt finds it a place clear of the other bars. Asking only the first let one panel drop its
    // total after the grid chose "totals on" (641x419, two panels x 30 steps: one panel labelled, the other bare).
    const shown = pm.levels.slice(0, pm.levels.length - pm.hiddenLevels);
    const lastDrawn = shown.reduce((last, l, i) => l.level !== null ? i : last, -1);
    const closingIndex = ownClosing ? -1 : pm.hiddenLevels === 0 ? lastDrawn : -1;
    const f = ctx.fonts;
    const top = f.valueSize + 6, bottom = plotH - (domain[0] < 0 ? f.valueSize + 6 : 2);
    const y = (v: number) => project(v, domain[0], domain[1], bottom, top);
    const step = width / Math.max(slots, shown.length + (ownClosing ? 1 : 0), 1);
    const barW = Math.max(2, step * ctx.barWidthRatio);
    const x = (i: number) => i * step + (step - barW) / 2;
    const placed = (i: number, v: number, marked: boolean): boolean => {
        const text = fitValue(ctx, v, false, marked ? ctx.text.partialMark : "", width, f.valueSize, "700");
        return text !== null && baselineLabelAt(ctx, pm, text, i, v, width, plotH, y, x, barW, shown, ownClosing) !== null;
    };
    if (ownClosing) return !pm.bridge.some(b => b.kind === "end") || placed(shown.length, pm.closing, panelPartial(pm, ctx.partialTotals));
    if (lastDrawn < 0) return false;
    const l = shown[lastDrawn];
    const marked = lastDrawn === closingIndex ? panelPartial(pm, ctx.partialTotals) : ctx.partialTotals || l.partial;
    return placed(lastDrawn, l.level as number, marked);
}

/** Bars against baseline: where a level's value label goes, or null when it has no place. Fix round 7 (review 7 item
 *  6): a label wider than its slot ("300% (partial)" at 40 px type) was centred over its bar and ran across the
 *  neighbouring bars. A label that meets another mark's bar is moved past it (up for a level above zero, down for one
 *  below) while it stays inside the plot, else it is dropped (native density: a label never covers another mark). Its
 *  box is the text's width by one em above the baseline and 0.3 em below it. */
function baselineLabelAt(ctx: SmRenderContext, pm: PanelModel, text: string, i: number, v: number, width: number, plotH: number,
    y: (v: number) => number, x: (i: number) => number, barW: number, shown: PanelModel["levels"], ownClosing: boolean): { x: number; y: number; anchor: "start" | "middle" | "end" } | null {
    const f = ctx.fonts, zeroY = y(0), y1 = y(v);
    const w = measureText(text, f.valueSize, f.family, "700");
    const [lx, anchor] = keepInside(x(i) + barW / 2, w, width);
    const left = anchor === "start" ? lx : anchor === "middle" ? lx - w / 2 : lx - w;
    const bars: Array<[number, number, number, number]> = [];
    const bar = (k: number, level: number) => {
        const yl = y(level);
        bars.push([x(k), x(k) + barW, Math.min(zeroY, yl), Math.min(zeroY, yl) + Math.max(1, Math.abs(yl - zeroY))]);
    };
    shown.forEach((l, k) => { if (k !== i && l.level !== null) bar(k, l.level); });
    if (ownClosing && i !== shown.length && pm.bridge.some(b => b.kind === "end")) bar(shown.length, pm.closing);
    const up = v >= 0;
    let ly = up ? Math.max(f.valueSize, Math.min(zeroY, y1) - 4) : Math.max(zeroY, y1) + f.valueSize + 2;
    for (let pass = 0; pass <= bars.length; pass++) {
        const top = ly - f.valueSize, bottom = ly + f.valueSize * 0.3;
        const hit = bars.filter(([l, r, t, b]) => Math.min(r, left + w) - Math.max(l, left) > 0 && Math.min(b, bottom) - Math.max(t, top) > 0);
        if (!hit.length) return { x: lx, y: ly, anchor };
        ly = up ? Math.min(...hit.map(h => h[2])) - 1 - f.valueSize * 0.3 : Math.max(...hit.map(h => h[3])) + 1 + f.valueSize;
        if (up ? ly - f.valueSize < 0 : ly + f.valueSize * 0.3 > plotH) return null;
    }
    return null;
}

function drawBaseline(ctx: SmRenderContext, section: Div, pm: PanelModel, width: number, plotH: number, namesH: number, nameLines: number,
    domain: [number, number], slots: number, gridAt: number[], ownClosing: boolean, rot: number, mode: LabelMode): number {
    const p = ctx.palette, f = ctx.fonts, format = ctx.format;
    const svg = plotSvg(section, width, plotH + namesH);
    const top = f.valueSize + 6, bottom = plotH - (domain[0] < 0 ? f.valueSize + 6 : 2);
    const y = (v: number) => project(v, domain[0], domain[1], bottom, top);
    const shown = pm.levels.slice(0, pm.levels.length - pm.hiddenLevels);
    const step = width / Math.max(slots, shown.length + (ownClosing ? 1 : 0), 1);
    const barW = Math.max(2, step * ctx.barWidthRatio);
    const x = (i: number) => i * step + (step - barW) / 2;
    const zeroY = y(0);
    drawGridlines(ctx, svg, gridAt, "v", y, 0, width);
    if (domain[0] < 0 && domain[1] > 0) {
        svg.append("line").classed("wf-sm-zero", true).attr("x1", 0).attr("x2", width).attr("y1", zeroY).attr("y2", zeroY)
            .attr("stroke", fg(p, p.axis)).attr("stroke-width", 1);
    }
    let hatch: string | null = null;
    if (p.hc && shown.some(l => l.level !== null && l.level < pm.opening)) {
        hatch = `wf-sm-hatch-${++hatchSeq}`;
        const pattern = svg.append("defs").append("pattern").attr("id", hatch).attr("patternUnits", "userSpaceOnUse")
            .attr("width", 6).attr("height", 6).attr("patternTransform", "rotate(45)");
        pattern.append("rect").attr("width", 6).attr("height", 6).attr("fill", p.hcBg);
        pattern.append("line").attr("x1", 0).attr("y1", 0).attr("x2", 0).attr("y2", 6).attr("stroke", p.hcFg).attr("stroke-width", 2);
    }
    const lastDrawn = shown.reduce((last, l, i) => l.level !== null ? i : last, -1);
    // The last drawn bar IS the closing only when no level is hidden behind the bounded prefix and the closing
    // has no slot of its own.
    const closingIndex = ownClosing ? -1 : pm.hiddenLevels === 0 ? lastDrawn : -1;
    shown.forEach((l, i) => {
        const g = markGroup(ctx, svg, { panel: pm, level: l }, [i * step, 0, step, plotH]);
        if (l.level === null) {
            // The step's own reading was unusable: the bridges' blank mark (a hollow dashed outline, an en dash
            // above it) at the running level, i.e. the last drawn level before it (the opening when it is first).
            let run = pm.opening;
            for (let k = 0; k < i; k++) { const lv = shown[k].level; if (lv !== null) run = lv; }
            drawGapMark(ctx, g, "v", y(run), x(i), barW, { min: 0, max: plotH }, y(pm.opening));
            return;
        }
        const closing = i === closingIndex;
        const direction = l.level > pm.opening ? p.positive : l.level < pm.opening ? p.negative : p.total;
        const fill = p.hc ? (closing ? p.hcFg : l.level < pm.opening && hatch ? `url(#${hatch})` : p.hcBg)
            : (closing ? direction : p.driver);
        const y0 = zeroY, y1 = y(l.level);
        const bar = drawBar(ctx, g, "v", x(i), Math.min(y0, y1), barW, Math.max(1, Math.abs(y1 - y0)), fill, Math.min(2, barW / 4));
        if (p.hc && !closing) bar.attr("stroke", p.hcFg).attr("stroke-width", 1.5);
        if (l.partial) bar.classed("wf-sm-partial", true).attr("stroke", p.hc ? p.hcFg : direction).attr("stroke-width", 1.5).attr("stroke-dasharray", "3 2");
        if (i === lastDrawn && !ownClosing && mode.totals) {
            const marked = closing ? panelPartial(pm, ctx.partialTotals) : ctx.partialTotals || l.partial;
            const text = fitValue(ctx, l.level, false, marked ? ctx.text.partialMark : "", width, f.valueSize, "700");
            const at = text ? baselineLabelAt(ctx, pm, text, i, l.level, width, plotH, y, x, barW, shown, ownClosing) : null;
            if (text && at) {
                g.append("text").classed("wf-sm-value", true).attr("x", at.x)
                    .attr("y", at.y)
                    .attr("text-anchor", at.anchor).attr("font-size", `${f.valueSize}px`).style("font-weight", "700")
                    .style("font-feature-settings", "\"tnum\"").attr("fill", fg(p, p.text)).text(text);
            }
        }
    });
    const end = ownClosing ? pm.bridge.find(b => b.kind === "end") : undefined;
    if (end) {
        // The closing in its own last slot: the direction colour from the opening (HC: solid ink), its value on top.
        const i = shown.length;
        const g = markGroup(ctx, svg, { panel: pm, step: end }, [i * step, 0, step, plotH]);
        const direction = pm.closing > pm.opening ? p.positive : pm.closing < pm.opening ? p.negative : p.total;
        const y1 = y(pm.closing);
        drawBar(ctx, g, "v", x(i), Math.min(zeroY, y1), barW, Math.max(1, Math.abs(y1 - zeroY)), p.hc ? p.hcFg : direction, Math.min(2, barW / 4));
        const text = mode.totals ? fitValue(ctx, pm.closing, false, panelPartial(pm, ctx.partialTotals) ? ctx.text.partialMark : "", width, f.valueSize, "700") : null;
        const at = text ? baselineLabelAt(ctx, pm, text, i, pm.closing, width, plotH, y, x, barW, shown, ownClosing) : null;
        if (text && at) {
            g.append("text").classed("wf-sm-value", true).attr("x", at.x)
                .attr("y", at.y)
                .attr("text-anchor", at.anchor).attr("font-size", `${f.valueSize}px`).style("font-weight", "700")
                .style("font-feature-settings", "\"tnum\"").attr("fill", fg(p, p.text)).text(text);
        }
    }
    const by = y(pm.opening);
    svg.append("line").classed("wf-sm-baseline", true).attr("x1", 0).attr("x2", width).attr("y1", by).attr("y2", by)
        .attr("stroke", fg(p, p.baseline)).attr("stroke-width", 1.5).attr("stroke-dasharray", p.hc ? "6 3" : null)
        .style("pointer-events", "none");
    if (namesH) {
        // The closing bar is captioned "<driver>" over "= <closing name>", so its value never reads as
        // the last driver's own value.
        const parts = shown.map((l, i) => rot ? [i === closingIndex ? `${l.label} ${ctx.text.closingCaption(ctx.endLabel)}` : l.label] : i === closingIndex
            ? [ellipsize(l.label, step - 2, f.axisSize, f.family, "400"), ellipsize(ctx.text.closingCaption(ctx.endLabel), step - 2, f.axisSize, f.family, "400")]
            : nameParts(l.label, step, nameLines, ctx));
        const all = end ? parts.concat([rot ? [ctx.endLabel] : nameParts(ctx.endLabel, step, nameLines, ctx)]) : parts;
        const titles = shown.map(l => l.label).concat(end ? [ctx.endLabel] : []);
        drawNames(svg, all, titles.map((_, i) => x(i) + barW / 2), plotH + 2, step, nameLines, ctx, titles, rot);
    }
    pendingGapSvgs.push(svg);
    return shown.length + (end ? 1 : 0);
}
