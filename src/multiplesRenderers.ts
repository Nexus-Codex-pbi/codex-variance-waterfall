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
 * plot size and the grid scrolls vertically past it; panel names wrap to two lines; notices wrap and are
 * never truncated; anything that cannot fit (step value labels, then step names) is dropped, never
 * squeezed. High contrast uses only the system foreground/background, no opacity, no glow.
 */

import * as d3Selection from "d3-selection";
import { MultiplesModel, PanelModel, BridgeStep, Level, SmSettings, project, computeGrid, GridLayout } from "./multiples";

type Div = d3Selection.Selection<HTMLDivElement, unknown, null, undefined>;
type G = d3Selection.Selection<SVGGElement, unknown, null, undefined>;
type Svg = d3Selection.Selection<SVGSVGElement, unknown, null, undefined>;

export interface SmPalette {
    positive: string; negative: string; total: string; connector: string;
    text: string; muted: string; baseline: string; track: string; surface: string;
    hc: boolean; hcFg: string; hcBg: string;
    /** Bar colour for a delivered row (fx rules resolved by visual.ts); rowIndex -1 = no source row. */
    stepColor: (kind: "positive" | "negative", rowIndex: number) => string;
    /** Soft fill for earlier levels in Style A (a mix toward the surface, never opacity). */
    soften: (hex: string) => string;
}

export interface SmFonts {
    family: string; titleSize: number; valueSize: number; valueWeight: string; axisSize: number;
}

/** Datum bound to every focusable mark and panel title. */
export interface SmMarkDatum {
    panel: PanelModel;
    step?: BridgeStep;
    level?: Level;
}

export interface SmRenderContext {
    root: HTMLDivElement;
    width: number;
    height: number;
    model: MultiplesModel;
    settings: SmSettings;
    barWidthRatio: number;
    palette: SmPalette;
    fonts: SmFonts;
    format: (v: number) => string;
    /** Wrapping notice lines shown above the grid (scale, overflow, partial, host-truncated). */
    notices: string[];
    /** Strings for the per-panel states. */
    text: {
        noOpening: string; inconsistentOpening: string; overflow: string; otherIncomplete: string;
        hiddenLevels: (n: number) => string; partialPanel: string; independentMarker: string;
        blank: string; otherPanel: (n: number) => string; panelGroup: (label: string, summary: string) => string;
        selectPanel: (label: string) => string;
    };
    selectable: (d: SmMarkDatum) => boolean;
    ariaLabel: (d: SmMarkDatum) => string;
    /** metadata.segment: every closing covers only part of the data and says so. */
    partialTotals: boolean;
}

const PARTIAL = " (partial)";

const GAP = 12;
const MIN_PANEL_W = 132;
const MIN_PLOT_H = 64;
const MAX_PLOT_H = 360;

let canvasCtx: CanvasRenderingContext2D | null = null;
/** Text width via an offscreen canvas (no layout, no network). */
export function measureText(text: string, size: number, family: string, weight = "400"): number {
    if (!canvasCtx) canvasCtx = document.createElement("canvas").getContext("2d");
    if (!canvasCtx) return text.length * size * 0.6;
    canvasCtx.font = `${weight} ${size}px ${family}`;
    return canvasCtx.measureText(text).width;
}

/** Split text into at most two lines that fit `width`; the second line ends in an ellipsis when cut. */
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
        // A single word wider than the slot: break it by characters.
        let cut = text.length;
        while (cut > 1 && !fits(text.slice(0, cut))) cut--;
        line1 = text.slice(0, cut);
        const rest = text.slice(cut);
        return [line1, ellipsize(rest, width, size, family, weight)].filter(Boolean);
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
    if (step.kind === "zero") return p.muted;
    return p.stepColor(step.kind, step.rowIndex);
}

function signed(format: (v: number) => string, v: number): string {
    return (v > 0 ? "+" : "") + format(v);
}

/** A stated configuration state (Panel bound with the mode off, mode on with no Panel, no data): a
 *  centred, wrapping message; never a chart. `hint` is the author-only instruction (edit mode only). */
export function renderConfigState(root: HTMLDivElement, message: string, hint: string | null,
    family: string, color: string, hintColor: string): void {
    const box = d3Selection.select(root).append("div").classed("wf-sm-config", true).attr("role", "status")
        .style("font-family", family);
    box.append("p").classed("wf-sm-config-msg", true).style("color", color).text(message);
    if (hint) box.append("p").classed("wf-sm-config-hint", true).style("color", hintColor).text(hint);
}

/** Render the whole Small multiples surface into ctx.root (already emptied by the caller). */
export function renderMultiples(ctx: SmRenderContext): { grid: GridLayout; panels: number; marks: number } {
    const { model, palette: p, fonts: f } = ctx;
    const root = d3Selection.select(ctx.root) as Div;
    root.style("font-family", f.family).style("color", fg(p, p.text))
        .style("--wf-sm-focus", p.hc ? p.hcFg : p.text);

    // ── Notices: wrap, never truncate ───────────────────────────────
    const notes = root.append("div").classed("wf-sm-notes", true);
    ctx.notices.forEach(line => notes.append("p").classed("wf-sm-note", true).style("color", fg(p, p.muted)).text(line));
    const notesH = (notes.node() as HTMLDivElement).getBoundingClientRect().height;

    const scroller = root.append("div").classed("wf-sm-scroll", true);
    const availW = Math.max(1, ctx.width);
    const availH = Math.max(1, ctx.height - notesH - (ctx.notices.length ? 6 : 0));

    const style = ctx.settings.style;
    const panels = model.panels;
    const format = ctx.format;

    // Header geometry shared by every panel so plots line up (and shared scales mean equal pixels).
    const netText = (pm: PanelModel) => pm.status === "ok" ? signed(format, pm.net) : "";
    const netW = Math.max(0, ...panels.map(pm => measureText(netText(pm), f.titleSize, f.family, "700")));
    const labelText = (pm: PanelModel) => pm.isOther ? ctx.text.otherPanel(pm.otherCount) : (pm.label ?? ctx.text.blank);

    // Provisional grid to learn the panel width, then the real one with the measured chrome.
    const lineH = Math.ceil(f.titleSize * 1.3);
    const subSize = Math.max(11, f.titleSize - 1);  // 11px floor for functional text (impeccable)
    const subLineH = Math.ceil(subSize * 1.35);
    const axisLineH = Math.ceil(f.axisSize * 1.25);
    let grid = computeGrid(availW, availH, panels.length, ctx.settings.columns, GAP, MIN_PANEL_W, MIN_PLOT_H, MAX_PLOT_H, lineH * 2 + subLineH);
    const titleW = grid.panelWidth - netW - 8;
    const titleLines = panels.some(pm => measureText(labelText(pm), f.titleSize, f.family, "600") > titleW) ? 2 : 1;
    const subText = (pm: PanelModel) => pm.status === "ok" ? `${format(pm.opening)} → ${format(pm.closing)}${ctx.partialTotals ? PARTIAL : ""}` : "";
    const showSub = panels.every(pm => measureText(subText(pm) + (ctx.settings.independentScales ? `  ${ctx.text.independentMarker}` : ""), subSize, f.family) <= grid.panelWidth);
    const headH = titleLines * lineH;

    // Step-name rows (A and B draw names under the bars; C draws them beside the rows).
    const aligned = model.aligned;
    const showStepNamesIn = (index: number): boolean => style === "horizontalRanked" ? true
        : !aligned || index + grid.columns >= panels.length;
    const stepLabelSet = (pm: PanelModel): string[] => style === "baselineBars"
        ? pm.levels.slice(0, pm.levels.length - pm.hiddenLevels).map(l => l.label)
        : pm.bridge.map(b => b.label);
    const maxItems = Math.max(1, ...panels.map(pm => style === "baselineBars" ? pm.levels.length - pm.hiddenLevels : pm.bridge.length));
    const bandStep = grid.panelWidth / maxItems;
    const nameLines = style === "horizontalRanked" ? 0
        : panels.some(pm => stepLabelSet(pm).some(t => measureText(t, f.axisSize, f.family) > bandStep - 2)) ? 2 : 1;
    // A name column narrower than ~3.5 characters reads as fragments ("Vol u..."): drop names instead.
    const namesFit = style === "horizontalRanked" || bandStep >= Math.max(24, f.axisSize * 3.5);
    const namesH = namesFit ? nameLines * axisLineH + 4 : 0;
    const footNeeded = panels.some(pm => pm.status === "ok" && (pm.hiddenLevels > 0 || pm.unusable > 0 || pm.otherPartial));
    const chrome = headH + 4 + (showSub ? subLineH + 2 : 0) + (namesFit && style !== "horizontalRanked" ? namesH : 0) + (footNeeded ? subLineH * 2 : 0);
    grid = computeGrid(availW, availH, panels.length, ctx.settings.columns, GAP, MIN_PANEL_W, MIN_PLOT_H, MAX_PLOT_H, chrome);

    // Style C: one row height for every panel; a shared step-name column when the steps align.
    const cRows = Math.max(1, ...panels.map(pm => pm.bridge.length));
    const rowH = Math.max(Math.ceil(f.axisSize * 1.3) + 2, Math.min(28, Math.floor(grid.plotHeight / cRows)));
    const cLabelW = style === "horizontalRanked"
        ? Math.min(grid.panelWidth * 0.38, 6 + Math.max(0, ...panels.map(pm => Math.max(0, ...pm.bridge.map(b => measureText(b.label, f.axisSize, f.family))))))
        : 0;
    const sharedNames = style === "horizontalRanked" && aligned && grid.columns > 1;
    const gutter = sharedNames ? Math.ceil(cLabelW) : 0;
    if (sharedNames) grid = computeGrid(availW - gutter - GAP, availH, panels.length, ctx.settings.columns, GAP, MIN_PANEL_W, MIN_PLOT_H, MAX_PLOT_H, chrome);

    const gridEl = scroller.append("div").classed("wf-sm-grid", true)
        .style("grid-template-columns", (sharedNames ? `${gutter}px ` : "") + `repeat(${grid.columns}, minmax(0, 1fr))`)
        .style("column-gap", `${GAP}px`).style("row-gap", `${GAP}px`);

    // Value-label room reserved identically in every panel (equal plot geometry across the grid).
    const totalLabelW = Math.max(0, ...panels.filter(pm => pm.status === "ok")
        .map(pm => Math.max(measureText(format(pm.opening), f.valueSize, f.family, f.valueWeight),
            measureText(format(pm.closing) + (ctx.partialTotals ? PARTIAL : ""), f.valueSize, f.family, "700"))));

    let marks = 0;
    panels.forEach((pm, index) => {
        if (sharedNames && index % grid.columns === 0) {
            drawSharedNames(gridEl, pm, headH + 4 + (showSub ? subLineH + 2 : 0), rowH, gutter, f, p);
        }
        const label = labelText(pm);
        const summary = pm.status === "ok" ? `${format(pm.opening)} to ${format(pm.closing)}${ctx.partialTotals ? PARTIAL : ""}, ${signed(format, pm.net)}` : statusText(ctx, pm);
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
        head.append("span").classed("wf-sm-net", true)
            .style("font-size", `${f.titleSize}px`).style("line-height", `${lineH}px`)
            .style("color", pm.status === "ok" ? fg(p, pm.net > 0 ? p.positive : pm.net < 0 ? p.negative : p.muted) : fg(p, p.muted))
            .text((p.hc && pm.status === "ok" && pm.net !== 0 ? (pm.net > 0 ? "▲ " : "▼ ") : "") + netText(pm));
        if (showSub) {
            const sub = section.append("div").classed("wf-sm-sub", true).style("font-size", `${subSize}px`).style("line-height", `${subLineH}px`).style("color", fg(p, p.muted));
            sub.append("span").text(subText(pm));
            if (ctx.settings.independentScales && pm.status === "ok") {
                sub.append("span").classed("wf-sm-own-scale", true).style("color", fg(p, p.text)).text(ctx.text.independentMarker);
            }
        }
        if (pm.status !== "ok") {
            section.append("div").classed("wf-sm-state", true)
                .style("min-height", `${grid.plotHeight}px`).style("color", fg(p, p.muted)).style("border-color", fg(p, p.track))
                .text(statusText(ctx, pm));
            return;
        }
        const domain = ctx.settings.independentScales ? pm.domain : model.sharedDomain;
        const names = namesFit && showStepNamesIn(index);
        if (style === "horizontalRanked") {
            marks += drawHorizontal(ctx, section, pm, grid.panelWidth, rowH, sharedNames ? 0 : Math.ceil(cLabelW), totalLabelW, domain);
        } else if (style === "baselineBars") {
            marks += drawBaseline(ctx, section, pm, grid.panelWidth, grid.plotHeight, names ? namesH : 0, nameLines, domain, maxItems);
        } else {
            marks += drawVertical(ctx, section, pm, grid.panelWidth, grid.plotHeight, names ? namesH : 0, nameLines, domain, maxItems);
        }
        const feet: string[] = [];
        if (style === "baselineBars" && pm.hiddenLevels > 0) feet.push(ctx.text.hiddenLevels(pm.hiddenLevels));
        if (pm.unusable > 0 || pm.otherPartial) feet.push(ctx.text.partialPanel);
        if (feet.length) {
            const foot = section.append("div").classed("wf-sm-foot", true).style("font-size", `${subSize}px`).style("color", fg(p, p.muted));
            feet.forEach(t => foot.append("p").text(t));
        }
    });

    // Roving focus: one tab stop per panel plot.
    gridEl.selectAll<SVGSVGElement, unknown>("svg.wf-sm-plot").each((_, i, nodes) => {
        const items = nodes[i].querySelectorAll(".wf-sm-mark");
        items.forEach((node, k) => node.setAttribute("tabindex", k === 0 ? "0" : "-1"));
    });
    return { grid, panels: panels.length, marks };
}

function statusText(ctx: SmRenderContext, pm: PanelModel): string {
    switch (pm.status) {
        case "noOpening": return ctx.text.noOpening;
        case "inconsistentOpening": return ctx.text.inconsistentOpening;
        case "otherIncomplete": return ctx.text.otherIncomplete;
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

function drawNames(svg: Svg, labels: string[], centers: number[], y: number, step: number, lines: number, ctx: SmRenderContext): void {
    const f = ctx.fonts, p = ctx.palette;
    const lineH = Math.ceil(f.axisSize * 1.25);
    labels.forEach((text, i) => {
        const parts = lines > 1 ? wrapTwo(text, step - 2, f.axisSize, f.family) : [ellipsize(text, step - 2, f.axisSize, f.family, "400")];
        const t = svg.append("text").classed("wf-sm-name", true)
            .attr("x", centers[i]).attr("y", y).attr("text-anchor", "middle")
            .attr("font-size", `${f.axisSize}px`).attr("fill", fg(p, p.muted));
        parts.forEach((part, k) => t.append("tspan").attr("x", centers[i]).attr("dy", k === 0 ? `${f.axisSize}` : `${lineH}`).text(part));
        t.append("title").text(text);
    });
}

/** Style B: the vertical bridge in a panel box. */
function drawVertical(ctx: SmRenderContext, section: Div, pm: PanelModel, width: number, plotH: number, namesH: number, nameLines: number, domain: [number, number], slots: number): number {
    const p = ctx.palette, f = ctx.fonts, format = ctx.format;
    const svg = plotSvg(section, width, plotH + namesH);
    const top = f.valueSize + 6, bottom = plotH - (domain[0] < 0 ? f.valueSize + 6 : 2);
    const y = (v: number) => project(v, domain[0], domain[1], bottom, top);
    const items = pm.bridge;
    const step = width / Math.max(slots, items.length);
    const barW = Math.max(2, step * ctx.barWidthRatio);
    const x = (i: number) => i * step + (step - barW) / 2;
    if (domain[0] < 0 && domain[1] > 0) {
        svg.append("line").classed("wf-sm-zero", true).attr("x1", 0).attr("x2", width).attr("y1", y(0)).attr("y2", y(0))
            .attr("stroke", fg(p, p.track)).attr("stroke-width", 1);
    }
    for (let i = 0; i < items.length - 1; i++) {
        const ly = y(items[i].cumEnd);
        svg.append("line").classed("wf-sm-connector", true)
            .attr("x1", x(i) + barW).attr("x2", x(i + 1)).attr("y1", ly).attr("y2", ly)
            .attr("stroke", fg(p, p.connector)).attr("stroke-width", 1.5).attr("opacity", p.hc ? 1 : 0.55);
    }
    const stepLabels = items.map(b => b.kind === "end" ? format(b.value) + (ctx.partialTotals ? PARTIAL : "")
        : b.kind === "start" ? format(b.value) : signed(format, b.value));
    // Driver labels show all-or-none (a partial set reads as a pattern); anchors are judged on their own.
    const stepLabelsFit = stepLabels.every((t, i) => items[i].kind === "start" || items[i].kind === "end"
        || measureText(t, f.valueSize, f.family, f.valueWeight) <= step - 2);
    items.forEach((b, i) => {
        const y0 = y(b.cumStart), y1 = y(b.cumEnd);
        const yt = Math.min(y0, y1), h = Math.max(b.kind === "zero" ? 0 : 1, Math.abs(y1 - y0));
        const g = markGroup(ctx, svg, { panel: pm, step: b }, [i * step, 0, step, plotH]);
        if (b.kind === "zero") {
            g.append("line").classed("wf-sm-bar wf-sm-flat", true).attr("x1", x(i)).attr("x2", x(i) + barW).attr("y1", y1).attr("y2", y1)
                .attr("stroke", fg(p, p.muted)).attr("stroke-width", 2);
        } else {
            g.append("rect").classed("wf-sm-bar", true).attr("x", x(i)).attr("y", yt).attr("width", barW).attr("height", h)
                .attr("rx", Math.min(2, barW / 4)).attr("fill", stepFill(p, b));
        }
        const isTotal = b.kind === "start" || b.kind === "end";
        const labelW = measureText(stepLabels[i], f.valueSize, f.family, f.valueWeight);
        // A total may borrow a little of its neighbours' room only when they draw no labels of their own.
        if (isTotal ? labelW <= (stepLabelsFit ? step - 2 : step + Math.min(step, 12)) : stepLabelsFit) {
            // Below the bar unless that would cross into the step-name rows; then above it.
            const fitsBelow = yt + h + f.valueSize + 2 <= plotH;
            const above = b.cumEnd >= b.cumStart || isTotal && b.cumEnd >= 0 || !fitsBelow;
            const [lx, anchor] = keepInside(x(i) + barW / 2, labelW, width);
            g.append("text").classed("wf-sm-value", true)
                .attr("x", lx).attr("y", above ? Math.max(f.valueSize, yt - 4) : yt + h + f.valueSize + 2)
                .attr("text-anchor", anchor).attr("font-size", `${f.valueSize}px`)
                .style("font-weight", b.kind === "end" ? "700" : f.valueWeight).style("font-feature-settings", "\"tnum\"")
                .attr("fill", fg(p, b.kind === "end" ? p.text : p.muted)).text(stepLabels[i]);
        }
    });
    if (namesH) drawNames(svg, items.map(b => b.label), items.map((_, i) => x(i) + barW / 2), plotH + 2, step, nameLines, ctx);
    return items.length;
}

/** Style C: the horizontal bridge in a panel box (panels arrive ranked by net change). */
function drawHorizontal(ctx: SmRenderContext, section: Div, pm: PanelModel, width: number, rowH: number, labelW: number, totalLabelW: number, domain: [number, number]): number {
    const p = ctx.palette, f = ctx.fonts, format = ctx.format;
    const items = pm.bridge;
    const height = items.length * rowH;
    const svg = plotSvg(section, width, height);
    const pad = totalLabelW + 6;
    const left = labelW + (domain[0] < 0 ? pad : 2), right = Math.max(left + 8, width - pad);
    const x = (v: number) => project(v, domain[0], domain[1], left, right);
    const barH = Math.max(3, rowH * ctx.barWidthRatio);
    const yOf = (i: number) => i * rowH + (rowH - barH) / 2;
    svg.append("line").classed("wf-sm-axis", true).attr("x1", x(0)).attr("x2", x(0)).attr("y1", 0).attr("y2", height)
        .attr("stroke", fg(p, p.track)).attr("stroke-width", 1);
    for (let i = 0; i < items.length - 1; i++) {
        const lx = x(items[i].cumEnd);
        svg.append("line").classed("wf-sm-connector", true)
            .attr("x1", lx).attr("x2", lx).attr("y1", yOf(i) + barH).attr("y2", yOf(i + 1))
            .attr("stroke", fg(p, p.connector)).attr("stroke-width", 1.5).attr("opacity", p.hc ? 1 : 0.55);
    }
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
        if (b.kind === "zero") {
            g.append("line").classed("wf-sm-bar wf-sm-flat", true).attr("x1", x1).attr("x2", x1).attr("y1", yOf(i)).attr("y2", yOf(i) + barH)
                .attr("stroke", fg(p, p.muted)).attr("stroke-width", 2);
        } else {
            g.append("rect").classed("wf-sm-bar", true).attr("x", xl).attr("y", yOf(i)).attr("width", Math.max(1, w)).attr("height", barH)
                .attr("rx", Math.min(2, barH / 4)).attr("fill", stepFill(p, b));
        }
        if (b.kind === "start" || b.kind === "end") {
            const leftSide = b.cumEnd < 0;
            g.append("text").classed("wf-sm-value", true)
                .attr("x", leftSide ? Math.min(x0, x1) - 4 : Math.max(x0, x1) + 4).attr("y", i * rowH + rowH / 2)
                .attr("text-anchor", leftSide ? "end" : "start").attr("dominant-baseline", "central")
                .attr("font-size", `${Math.min(f.valueSize, rowH - 2)}px`).style("font-weight", b.kind === "end" ? "700" : f.valueWeight)
                .style("font-feature-settings", "\"tnum\"").attr("fill", fg(p, b.kind === "end" ? p.text : p.muted))
                .text(format(b.value) + (b.kind === "end" && ctx.partialTotals ? PARTIAL : ""));
        } else {
            // Signed step value beside the bar (right of it, else left of it, else dropped): carries the
            // direction in words, which high contrast's single ink cannot carry in colour.
            const label = signed(format, b.value);
            const size = Math.min(f.axisSize, rowH - 2);
            const w = measureText(label, size, f.family);
            const hi = Math.max(x0, x1), lo = Math.min(x0, x1);
            const side = hi + 4 + w <= width ? "right" : lo - 4 - w >= labelW ? "left" : null;
            if (side) {
                g.append("text").classed("wf-sm-value wf-sm-step-value", true)
                    .attr("x", side === "right" ? hi + 4 : lo - 4).attr("y", i * rowH + rowH / 2)
                    .attr("text-anchor", side === "right" ? "start" : "end").attr("dominant-baseline", "central")
                    .attr("font-size", `${size}px`).style("font-feature-settings", "\"tnum\"")
                    .attr("fill", fg(p, p.muted)).text(label);
            }
        }
    });
    return items.length;
}

/** Style C shared step names: one column per grid row when every panel's steps align. */
function drawSharedNames(gridEl: Div, pm: PanelModel, offset: number, rowH: number, width: number, f: SmFonts, p: SmPalette): void {
    const cell = gridEl.append("div").classed("wf-sm-names", true).attr("aria-hidden", "true");
    const svg = cell.append("svg").attr("width", width).attr("height", offset + pm.bridge.length * rowH);
    pm.bridge.forEach((b, i) => {
        const t = svg.append("text").classed("wf-sm-name", true).attr("x", width - 4).attr("y", offset + i * rowH + rowH / 2)
            .attr("text-anchor", "end").attr("dominant-baseline", "central").attr("font-size", `${f.axisSize}px`)
            .attr("fill", fg(p, p.muted)).text(ellipsize(b.label, width - 6, f.axisSize, f.family, "400"));
        t.append("title").text(b.label);
    });
}

/** Style A: reconstructed levels as zero-based bars against the opening baseline. */
function drawBaseline(ctx: SmRenderContext, section: Div, pm: PanelModel, width: number, plotH: number, namesH: number, nameLines: number, domain: [number, number], slots: number): number {
    const p = ctx.palette, f = ctx.fonts, format = ctx.format;
    const svg = plotSvg(section, width, plotH + namesH);
    const top = f.valueSize + 6, bottom = plotH - (domain[0] < 0 ? f.valueSize + 6 : 2);
    const y = (v: number) => project(v, domain[0], domain[1], bottom, top);
    const shown = pm.levels.slice(0, pm.levels.length - pm.hiddenLevels);
    const step = width / Math.max(slots, shown.length, 1);
    const barW = Math.max(2, step * ctx.barWidthRatio);
    const x = (i: number) => i * step + (step - barW) / 2;
    const zeroY = y(0);
    if (domain[0] < 0 && domain[1] > 0) {
        svg.append("line").classed("wf-sm-zero", true).attr("x1", 0).attr("x2", width).attr("y1", zeroY).attr("y2", zeroY)
            .attr("stroke", fg(p, p.track)).attr("stroke-width", 1);
    }
    const lastDrawn = shown.reduce((last, l, i) => l.level !== null ? i : last, -1);
    shown.forEach((l, i) => {
        const g = markGroup(ctx, svg, { panel: pm, level: l }, [i * step, 0, step, plotH]);
        if (l.level === null) {
            // The step's own reading was unusable: a gap with a short dashed tick, never a zero bar.
            g.append("line").classed("wf-sm-gap", true).attr("x1", x(i)).attr("x2", x(i) + barW).attr("y1", zeroY).attr("y2", zeroY)
                .attr("stroke", fg(p, p.muted)).attr("stroke-width", 1.5).attr("stroke-dasharray", "3 2");
            return;
        }
        const above = l.level >= pm.opening;
        const base = p.hc ? p.hcFg : (above ? p.positive : p.negative);
        const fill = p.hc ? (l.partial ? p.hcBg : p.hcFg) : (i === lastDrawn ? base : p.soften(base));
        const y0 = zeroY, y1 = y(l.level);
        const rect = g.append("rect").classed("wf-sm-bar", true).attr("x", x(i)).attr("y", Math.min(y0, y1)).attr("width", barW)
            .attr("height", Math.max(1, Math.abs(y1 - y0))).attr("rx", Math.min(2, barW / 4)).attr("fill", fill);
        if (l.partial) rect.classed("wf-sm-partial", true).attr("stroke", p.hc ? p.hcFg : base).attr("stroke-width", 1.5).attr("stroke-dasharray", p.hc ? null : "3 2");
        if (i === lastDrawn) {
            const text = format(l.level) + (ctx.partialTotals ? PARTIAL : "");
            const [lx, anchor] = keepInside(x(i) + barW / 2, measureText(text, f.valueSize, f.family, "700"), width);
            g.append("text").classed("wf-sm-value", true).attr("x", lx)
                .attr("y", l.level >= 0 ? Math.min(y0, y1) - 4 : Math.max(y0, y1) + f.valueSize + 2)
                .attr("text-anchor", anchor).attr("font-size", `${f.valueSize}px`).style("font-weight", "700")
                .style("font-feature-settings", "\"tnum\"").attr("fill", fg(p, p.text)).text(text);
        }
    });
    const by = y(pm.opening);
    svg.append("line").classed("wf-sm-baseline", true).attr("x1", 0).attr("x2", width).attr("y1", by).attr("y2", by)
        .attr("stroke", fg(p, p.baseline)).attr("stroke-width", 1.5).attr("stroke-dasharray", p.hc ? "6 3" : null)
        .style("pointer-events", "none");
    if (namesH) drawNames(svg, shown.map(l => l.label), shown.map((_, i) => x(i) + barW / 2), plotH + 2, step, nameLines, ctx);
    return shown.length;
}
