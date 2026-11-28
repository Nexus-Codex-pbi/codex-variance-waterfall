"use strict";

import powerbi from "powerbi-visuals-api";
import { FormattingSettingsService } from "powerbi-visuals-utils-formattingmodel";
import * as d3Selection from "d3-selection";
import * as d3Scale from "d3-scale";
import * as d3Array from "d3-array";
import "./../style/visual.less";

import VisualConstructorOptions = powerbi.extensibility.visual.VisualConstructorOptions;
import VisualUpdateOptions = powerbi.extensibility.visual.VisualUpdateOptions;
import IVisual = powerbi.extensibility.visual.IVisual;
import IVisualEventService = powerbi.extensibility.IVisualEventService;
import IVisualHost = powerbi.extensibility.visual.IVisualHost;
import ISelectionManager = powerbi.extensibility.ISelectionManager;
import ITooltipService = powerbi.extensibility.ITooltipService;
import ISandboxExtendedColorPalette = powerbi.extensibility.ISandboxExtendedColorPalette;
import ILocalizationManager = powerbi.extensibility.ILocalizationManager;
import ISelectionId = powerbi.visuals.ISelectionId;
import VisualTooltipDataItem = powerbi.extensibility.VisualTooltipDataItem;
import DataView = powerbi.DataView;
import DataViewCategorical = powerbi.DataViewCategorical;

import { dataViewWildcard, dataViewObjects } from "powerbi-visuals-utils-dataviewutils";
import { ColorHelper } from "powerbi-visuals-utils-colorutils";

import { VisualFormattingSettingsModel, textAlignFor } from "./settings";
import { unitScale, clamp } from "./utils";
import { formatModelNumber, formatModelNumberInUnits, formatModelNumberInUnitsCompact, numericSections } from "./shared/numberFormat";
import { toRgba, compositeOver, contrastInk, contrastRatio, mutedInk } from "./shared/colorHelpers";
import { cssHex, keepName, hueKeptInk } from "./textInk";
import { Theme, directionColor, accentToken } from "./shared/bandEngine";
import { surfaceTokens, TABULAR_NUMS, mix } from "./shared/designTokens";
import { resolveBorder } from "./shared/borderSettings";
import { makeCornerBrackets, CardSignatureHandle } from "./shared/cardSignature";
import { applyCardSignature } from "./shared/cardSignatureSettings";
import { resolveCodexTheme, backgroundColorIsUnset, neonColorFor, neonFilter, forcedInk, forcedChrome, isFxResolved, ResolvedCodexTheme, flareHexFor } from "./shared/codexThemeSettings";
import { settle } from "./shared/motion";
import { applyHighContrast, statusGlyph, HighContrastResolved } from "./shared/highContrast";
import { LicenseGate } from "./shared/licensing";
import { buildMultiples, resolveSmSettings, panelDisplayNames, MultiplesModel, PanelInput, PanelModel, PanelValueKind, typedKey, labelOf, visuallyEmpty } from "./multiples";
import { renderMultiples, renderConfigState, panelPartial, showsNonZero, SmMarkDatum, SmPalette } from "./multiplesRenderers";

type Selection<T extends d3Selection.BaseType> = d3Selection.Selection<T, unknown, null, undefined>;

// ─── v2 board look (01-17): D-16 default sentinels ───────────
// The v2 defaults ship the redesigned look ONLY while the corresponding
// property is still at its original shipped default — any user-set value
// (or fx rule) resolves exactly as before. These are the original
// shipped defaults, used as "untouched" sentinels.
const POSITIVE_COLOR_DEFAULT = "#007064";
const NEGATIVE_COLOR_DEFAULT = "#e60e22";
const TOTAL_COLOR_DEFAULT = "#130064";
const CONNECTOR_COLOR_DEFAULT = "#b4b2a9";

/** Represents one bar in the waterfall */
interface WaterfallBar {
    /** Scale position key — the bar's IDENTITY, never its caption (NEXUS
     *  cycle-14 §3). Derived from the raw category index the row was built
     *  from ("c<index>"), or a reserved token for the generated anchors, so
     *  two bars can share a caption and still own separate bands. */
    key: string;
    label: string;
    value: number;      // the variance amount (or total for start/end)
    cumStart: number;    // y-position bottom of bar
    cumEnd: number;      // y-position top of bar
    type: "total" | "positive" | "negative";
    selectionId: ISelectionId | null;
    categoryIndex: number;   // index in source categories, -1 for totals
}

type PadSide = "top" | "right" | "bottom" | "left";
const PAD_SIDES: PadSide[] = ["top", "right", "bottom", "left"];
/** Content padding in force. `saved`: any side has a saved value (else the layout is the pre-padding one). */
interface ContentPadding {
    top: number; right: number; bottom: number; left: number;
    saved: boolean; savedSides: Record<PadSide, boolean>; defaults: Record<PadSide, number>;
    /** Small multiples (padding amendment PA1): what the pane shows for an unsaved side, measured from the inside of
     *  the border and corner-signature strokes (its default minus the strokes' reach past the layer's edge). */
    shown?: Record<PadSide, number>;
    /** Small multiples with a saved padding: the strokes' inner edge per side, from the host's edge (padding is
     *  measured from here). Null when no padding is saved (the layer keeps today's place and padding). */
    edge?: Record<PadSide, number> | null;
}
/** Today's spacing, measured (the defaults of an unsaved side): the single chart lays out in the whole viewport
 *  (its title, notices and axis room are content, inside any padding); Small multiples' panel layer has always
 *  carried style/visual.less .wf-sm padding 6px 8px 8px. */
const PAD_DEFAULT_SINGLE: Record<PadSide, number> = { top: 0, right: 0, bottom: 0, left: 0 };
const PAD_DEFAULT_SM: Record<PadSide, number> = { top: 6, right: 8, bottom: 8, left: 8 };
/** Starvation floor: the content box a saved padding may not squeeze below (padding yields first). 132 px is the
 *  narrowest Small multiples panel (MIN_PANEL_W); 96 px holds a panel's header and the 64 px minimum plot. */
/** Small multiples tooltip: the most decimals a tiny nonzero value is raised to before exponent form (fix round 6). */
const SM_TIP_MAX_PLACES = 15;
const PAD_MIN_CONTENT_W = 132;
const PAD_MIN_CONTENT_H = 96;

export class Visual implements IVisual {
    private target: HTMLElement;
    private host: IVisualHost & { allowInteractions?: boolean };
    private eventService: IVisualEventService;
    private selectionManager: ISelectionManager;
    private tooltipService: ITooltipService;
    private colorPalette: ISandboxExtendedColorPalette;
    private localizationManager: ILocalizationManager;
    private isHighContrast: boolean;
    private svg: Selection<SVGSVGElement>;
    private backgroundRect: Selection<SVGRectElement>;
    private borderRect: Selection<SVGRectElement>;
    private titleEl: Selection<SVGTextElement>;
    private chartGroup: Selection<SVGGElement>;
    private formattingSettings = new VisualFormattingSettingsModel();
    private formattingSettingsService: FormattingSettingsService;

    // Current data for tooltip/selection lookups
    private currentBars: WaterfallBar[] = [];
    /** 1180.2.4 — categories dropped this render because their variance was blank
     * or non-numeric. Set during parse, read by the renderer to declare the
     * omission on the canvas. Not the same as a category whose variance is a real
     * zero, which legitimately draws no bar. */
    private unusableCategoryCount = 0;
    /** The host set metadata.segment: more rows exist than this render received, so every total
     *  drawn covers only part of the data and is disclosed as such (card #1137). */
    private hostTruncated = false;
    /** A Panel field is bound in the last update: the only thing that routes to Small multiples (fix round 2). */
    private panelBound = false;
    private currentDisplayUnits: string = "auto";
    private currentDecimalPlaces: number = 0;
    /** Decimal Places as saved in the report (labelSettings.decimalPlaces), or null when never set. */
    private savedDecimalPlaces: number | null = null;

    /** Places for value labels, tooltips and accessible names (Desktop report 2026-11-23, certified bug): the saved
     *  Decimal Places, else the measure format's own, as Power BI's Auto does ("+0.0%;-0.0%" prints 3.22% as "+3.2%",
     *  was "+3%"; "$#,0.00" keeps 2). Read after modelFormat is set. A format with no fraction reads 0, as before. */
    private placesInForce(): number {
        if (this.savedDecimalPlaces !== null) return clamp(this.savedDecimalPlaces, 0, 6);
        const fraction = /\.([0#]+)/.exec(numericSections(this.modelFormat || "0")[0] || "");
        return fraction ? clamp((fraction[1].match(/0/g) || []).length, 0, 6) : 0;
    }

    /** Places for value-axis ticks: the saved Decimal Places, else 0 (tickTexts raises them until ticks differ). The
     *  axis keeps its certified reading ("$0 · $5K · $10K"); only labels and tooltips follow the format's places. */
    private axisPlaces(): number {
        return this.savedDecimalPlaces !== null ? clamp(this.savedDecimalPlaces, 0, 6) : 0;
    }
    /** The bound measure's own Power BI format string and the host locale —
     *  the measure semantics every label used to throw away (cycle-14 §6). */
    private modelFormat: string | null = null;
    private hostLocale: string | undefined = undefined;

    // fx (TRANS-04) state
    private categoricalCategories: powerbi.DataViewCategoryColumn | undefined;
    private positiveColorHelper: ColorHelper | null = null;
    private negativeColorHelper: ColorHelper | null = null;
    // fx (TEXT-02) state — bar value/data label colour
    private valueFontColorHelper: ColorHelper | null = null;

    // ─── v2 board look (01-17) state ───────────────────────────
    // Theme + HC resolved once per update(); corner-bracket signature
    // created once (constructor) and re-tinted per render; data signature
    // gates the settle-once motion (§6 — columns settle ONCE, never loop).
    private theme: Theme = "dark";
    private surfaceHex = "#ffffff";
    private surfaceInk = "#000000";
    /** Nexus Codex Theme (#819) — resolved ONCE per update() and threaded
     *  through both renderers, so nothing resolves the mode twice. Auto
     *  reproduces the derivation above exactly; Dark/Light/Neon force it. */
    private codex: ResolvedCodexTheme | null = null;
    /** Show Background off (item B, amended): the codex the ink and chrome guards read and the tone the chrome
     *  tokens come from. With the fill shown these ARE codex / theme; with it off, in every mode, they are the
     *  Automatic answer for the bare page (the host palette background): the forced mode keeps only its accent
     *  and mark colours (bars, brackets, glow). */
    private inkCodex: ResolvedCodexTheme | null = null;
    private inkTheme: Theme = "dark";
    private bgOff = false;
    private hc: HighContrastResolved = applyHighContrast(null);
    private cornerSignature: CardSignatureHandle | null = null;
    private lastDataSignature: string | null = null;
    private shouldSettle: boolean = false;

    // Margins
    private readonly margin = { top: 24, right: 20, bottom: 60, left: 64 };

    private licenseGate: LicenseGate;

    private lastUpdateOptions: VisualUpdateOptions | null = null;
    private destroyed = false;
    private removeListeners: Array<() => void> = [];

    // ─── Small multiples (card #1137) ──────────────────────────
    // An HTML layer created on first use and removed (with its own listeners)
    // whenever the single-chart path draws, so a report that never turns the
    // mode on never carries it.
    private smRoot: HTMLDivElement | null = null;
    /** Content padding's layer for the single chart: a nested svg whose x/y/width/height ARE the padded content
     *  box (overflow visible: it places, it never clips). It exists only while a padding is saved (absent: the
     *  chart's DOM is exactly the pre-padding DOM) and holds the title, the chart and the notices. */
    private contentG: Selection<SVGSVGElement> | null = null;
    /** The padding of the last update (Small multiples reads it to pad its layer and size its grid). */
    private lastPadding: ContentPadding = { top: 0, right: 0, bottom: 0, left: 0, saved: false,
        savedSides: { top: false, right: false, bottom: false, left: false }, defaults: PAD_DEFAULT_SINGLE };
    private smRemoveListeners: Array<() => void> = [];
    private smCatCol: powerbi.DataViewCategoryColumn | null = null;
    private smPanelCol: powerbi.DataViewCategoryColumn | null = null;
    private smModel: MultiplesModel | null = null;
    /** Displayed panel names (disambiguated on collision), shared by titles, summaries and tooltips. */
    private smNames = new Map<string, string>();
    /** Displayed driver names by typed category key (fix round 8), disambiguated as panel names are. */
    private smStepNames = new Map<string, string>();
    /** The category values and texts smStepNames was built from (fix round 9). */
    private smStepNamesFor: { values: unknown[]; texts: string } | null = null;
    /** Same values in the same order: strict equality, a Date by its time (typedKey and labelOf read nothing else). */
    private static sameValues(a: unknown[], b: unknown[]): boolean {
        if (a.length !== b.length) return false;
        for (let i = 0; i < a.length; i++) {
            const x = a[i], y = b[i];
            if (x === y) continue;
            if (x instanceof Date && y instanceof Date && x.getTime() === y.getTime()) continue;
            return false;
        }
        return true;
    }
    private smIds = new Map<string, ISelectionId>();
    /** The grid's number reader: (value, compact). smFormat (in-panel text) reads it compact, smFormatTip (tooltips,
     *  accessible names) in the full form, so both share one precision choice (fix round 1 follow-up, ruling 4). */
    private smFormatAt: (v: number, compact: boolean) => string = v => String(v);
    private smFormat: (v: number) => string = v => this.smFormatAt(v, true);
    private smFormatTip: (v: number) => string = v => this.smFormatAt(v, false);
    /** Small multiples only: one update formats the same value many times (header, sub-line, label fit,
     *  accessible name, Auto-units precision check), and a resize or selection update formats them all
     *  again. Memoised on everything formatMeasure reads (model format, host locale, units, places,
     *  value), so a changed format or locale can never return a stale string. The single chart keeps
     *  calling formatMeasure directly. */
    private smFmtCache = new Map<string, string>();
    /** `compact` (fix round 1 follow-up, coordinator ruling 4): text drawn inside the panels (grid: headers, labels,
     *  axis) takes the compact form under display units, as the single chart does ("$12.5K"); tooltips and accessible
     *  names keep the full form ("$12.50K"). Without a display unit, or for a non-currency format, the two are equal. */
    private smFmt(v: number, units: string, decimals: number, compact = false): string {
        // -0 is formatted as 0: String(-0) is "0", so the two shared one cache entry and whichever came
        // first decided both ("-0.0%" for a true zero). Normalised, they are one input with one output.
        if (v === 0) v = 0;
        const key = `${this.modelFormat}\u0000${this.hostLocale}\u0000${units}|${decimals}|${compact ? "c" : ""}|${v}`;
        let out = this.smFmtCache.get(key);
        if (out === undefined) {
            out = this.formatMeasure(v, units, decimals, this.smModelNumber, { compact });
            // A negative that rounds to zero prints as zero ("0.0%", not "-0.0%"), decided by comparing the
            // magnitude's string with zero's, so no locale digit test is involved. A model format with its
            // own negative section keeps the shared formatter's rendering: the customer's format decides.
            if (v < 0 && numericSections(this.modelFormat || "0").length === 1) {
                const zero = this.smFmt(0, units, decimals, compact);
                if (this.formatMeasure(-v, units, decimals, this.smModelNumber, { compact }) === zero) out = zero;
            }
            if (this.smFmtCache.size > 50000) this.smFmtCache.clear();
            this.smFmtCache.set(key, out);
        }
        return out;
    }
    /** Small multiples prints exactly the shared formatModelNumber's text for every value and format (fix round 8,
     *  shared fa1de0ba: the cached Intl.NumberFormat path of fix round 7 is retired; the render memoises per value,
     *  see renderMultiples). */
    private smModelNumber = (n: number, format: string | null | undefined, locale?: string): string => formatModelNumber(n, format, locale);

    /** Every quoted or escaped literal of the model format, in any section ("FY25" of `0.00% "FY25"`, "€" of
     *  `0.00\€`): the digits of a literal are not the number's, so "does this print a nonzero digit" and the exponent
     *  fallback's affixes read them apart (fix round 8: only single-section percent formats were read). */
    private smLiterals(): string[] {
        const format = this.modelFormat || "";
        if (this.smLiteralsFor && this.smLiteralsFor[0] === format) return this.smLiteralsFor[1];
        const out = (format.match(/"[^"]*"|'[^']*'|\\./g) || []).map(q => q.charAt(0) === "\\" ? q.slice(1) : q.slice(1, -1))
            // A lone escaped digit is removed from nothing: stripping every "1" of the text would hide the number's own.
            .filter(l => l && !/^[0-9]$/.test(l));
        this.smLiteralsFor = [format, out];
        return out;
    }
    private smLiteralsFor: [string, string[]] | null = null;

    /** The locale's decimal separator, read once per locale (fix round 7, review 7 item 2: read per number with
     *  toLocaleString, which builds a new Intl.NumberFormat on every call, it cost about 0.6 s of a 36-panel render's
     *  accessible names). */
    private static smDecimalSep(locale?: string): string {
        const k = locale || "";
        let sep = Visual.smSeps.get(k);
        if (sep === undefined) {
            sep = (1.5).toLocaleString(locale).replace(/[0-9]/g, "").charAt(0) || ".";
            Visual.smSeps.set(k, sep);
        }
        return sep;
    }
    private static smSeps = new Map<string, string>();
    private smKeyboardTip = false;
    /** A tooltip this layer showed (pointer or keyboard) is still up: Escape and mark removal dismiss it. */
    private smTipShown = false;

    constructor(options: VisualConstructorOptions) {

        // NO FREE TIER — an unlicensed user gets the whole visual blocked.

        // The check is async, so re-run the last update once it resolves.

        this.licenseGate = new LicenseGate(options.host, () => {

            if (this.lastUpdateOptions) this.update(this.lastUpdateOptions);

        });
        this.formattingSettingsService = new FormattingSettingsService();
        this.target = options.element;
        this.host = options.host;
        this.eventService = options.host.eventService;
        this.selectionManager = options.host.createSelectionManager();
        // A selection restored by the host (a bookmark) redraws the dimming from the ids the host hands over.
        this.selectionManager.registerOnSelectCallback((ids: ISelectionId[]) => this.syncSelection(ids));
        this.tooltipService = options.host.tooltipService;
        this.colorPalette = options.host.colorPalette as ISandboxExtendedColorPalette;
        this.localizationManager = options.host.createLocalizationManager();
        this.isHighContrast = this.colorPalette.isHighContrast;

        // Context menu on right-click
        this.listen("contextmenu", (e: MouseEvent) => {
            if (this.inSmallMultiples(e)) return;
            e.preventDefault();
            if (this.host.allowInteractions === false) return;
            const bar = this.findBarFromEvent(e);
            this.selectionManager.showContextMenu(
                bar?.selectionId || {},
                { x: e.clientX, y: e.clientY }
            );
        });

        this.svg = d3Selection.select(this.target)
            .append("svg")
            .classed("variance-waterfall", true);

        // Dedicated background layer (D-05) — persistent SVG rect, first
        // child so it never paints over bars/labels/axes. Never whole-
        // root/target opacity.
        this.backgroundRect = this.svg.append("rect").classed("wf-background", true);

        // Iframe-internal title (Policy 1180.2.5) — persistent SVG text,
        // shown/hidden per update() via showTitle/titleText (D-14).
        this.titleEl = this.svg.append("text").classed("wf-title", true);

        // pointer-events is written with the border's other attributes in update(), not here: the corner accent now
        // reads its parent's box during update (shared round 2), which makes Blink serialise a style attribute set
        // here before x/y, where main 75cda48 serialised it last (same attributes, same values; legacy_raw dom bytes).
        this.borderRect = this.svg.append("rect").classed("wf-border", true).attr("fill", "none");
        this.chartGroup = this.svg.append("g").classed("chart-area", true);

        // v2 card signature (01-17): corner brackets created once, after
        // the SVG, so they stay the root's LAST children (paint above the
        // chart). The root needs a positioning context for the absolutely-
        // positioned bracket divs. Re-tinted per update().
        this.target.style.position = "relative";
        this.cornerSignature = makeCornerBrackets(this.target, "#8f8ab8", {
            variant: "cornerBracket",
            mirror: true,
            muted: true,
        });

        // Tooltip on bar hover
        this.listen("mousemove", (e: MouseEvent) => {
            if (this.inSmallMultiples(e)) return;
            const bar = this.findBarFromEvent(e);
            if (bar) {
                const items: VisualTooltipDataItem[] = [
                    { displayName: bar.label, value: this.valueText(bar.value) }
                ];
                if (bar.type !== "total") {
                    items.push({ displayName: "Running Total", value: this.valueText(bar.cumEnd) });
                }
                this.tooltipService.show({
                    coordinates: [e.clientX, e.clientY],
                    isTouchEvent: false,
                    dataItems: items,
                    identities: bar.selectionId ? [bar.selectionId] : []
                });
            } else {
                this.tooltipService.hide({ isTouchEvent: false, immediately: false });
            }
        });
        this.listen("mouseleave", () => {
            this.tooltipService.hide({ isTouchEvent: false, immediately: false });
        });

        // Cross-filtering on bar click
        this.listen("click", (e: MouseEvent) => {
            if (this.inSmallMultiples(e)) return;
            if (this.host.allowInteractions === false) return;
            const bar = this.findBarFromEvent(e);
            if (bar && bar.selectionId) {
                // Ctrl, Cmd or Shift adds to the selection, as Power BI's own visuals do (owner, 2026-11-21).
                this.selectionManager.select(bar.selectionId, e.ctrlKey || e.metaKey || e.shiftKey).then(() => this.syncSelection());
                e.stopPropagation();
            } else if (!bar) {
                this.selectionManager.clear().then(() => this.syncSelection());
            }
        });
        this.listen("keydown", (e: KeyboardEvent) => {
            // While Small multiples is on, its own document-level handler owns keys (Escape included);
            // with it off (smRoot null) this handler is exactly the single chart's.
            if (this.smRoot) return;
            if (this.host.allowInteractions === false) return;
            const bar = this.findBarFromEvent(e);
            if ((e.key === "Enter" || e.key === " ") && bar?.selectionId) {
                e.preventDefault();
                this.selectionManager.select(bar.selectionId, e.ctrlKey || e.metaKey).then(() => this.syncSelection());
            } else if (e.key === "Escape") {
                e.preventDefault();
                this.selectionManager.clear().then(() => this.syncSelection());
            } else if ((e.key === "ContextMenu" || (e.shiftKey && e.key === "F10")) && bar?.selectionId) {
                e.preventDefault();
                const box = (e.target as SVGElement).getBoundingClientRect();
                this.selectionManager.showContextMenu(bar.selectionId, { x: box.x, y: box.bottom });
            }
        });
    }

    private listen<K extends keyof HTMLElementEventMap>(type: K, handler: (event: HTMLElementEventMap[K]) => void): void {
        this.target.addEventListener(type, handler);
        this.removeListeners.push(() => this.target.removeEventListener(type, handler));
    }

    /**
     * Resolve a bar's fill colour, applying the Positive Colour fx rule
     * (TRANS-04) per-instance for category-linked positive bars via
     * ColorHelper.getColorForMeasure against categoricalCategories.objects.
     * Total bars and the aggregated "Other" bar (categoryIndex -1, no real
     * selectionId) always fall back to the static format-pane values.
     */
    private resolveBarColor(d: WaterfallBar, positiveColor: string, negativeColor: string, totalColor: string): string {
        if (d.type === "total") return totalColor;
        if (d.type === "positive" && d.categoryIndex >= 0 && this.positiveColorHelper) {
            const instanceObjects = this.categoricalCategories?.objects?.[d.categoryIndex];
            return this.positiveColorHelper.getColorForMeasure(instanceObjects, "positiveColor");
        }
        if (d.type === "negative" && d.categoryIndex >= 0 && this.negativeColorHelper) {
            const instanceObjects = this.categoricalCategories?.objects?.[d.categoryIndex];
            return this.negativeColorHelper.getColorForMeasure(instanceObjects, "negativeColor");
        }
        return d.type === "positive" ? positiveColor : negativeColor;
    }

    /** True while a Codex mode is forced (the RESOLVED mode, so high contrast, which the resolver collapses to
     *  Automatic, is never affected). Fix round 9 (V4, owner 2026-11-21): a colour the author set survives every
     *  theme mode verbatim outside high contrast. It replaces the "Keep report colours" toggle (added during this
     *  work, never certified), whose on state is now the only behaviour. */
    private forcedMode(codex: ResolvedCodexTheme | null): boolean {
        return !!codex && codex.mode !== "auto";
    }

    /** The shared forcedInk guard for every author TEXT ink (title, axis labels, value labels). Owner rule
     *  2026-11-23: under a forced mode an explicitly set text colour is kept while it reads (>= 4.5:1 on the mode's
     *  surface) and flips to the mode's ink when it would be dark on dark or light on light; an untouched default
     *  takes the mode's ink. Data colours (bars, a value-label fx rule) never come through here. A CSS colour name
     *  can only be an fx rule result (the pane's swatch always saves hex), so it is data and painted as set; the
     *  shared contrast maths also cannot read a name (it scores it as black). Callers keep high contrast ahead of this. */
    private guardInk(userHex: string, modeDefaultHex: string, codex: ResolvedCodexTheme, isDefault: boolean): string {
        if (!isDefault && !/^#[0-9a-f]{6}$/i.test(userHex)) return userHex;
        const guarded = forcedInk(userHex, modeDefaultHex, codex, isDefault);
        // Neil 2026-11-28 ("the hue switch needs to work properly"): under a forced mode an explicit hued text colour
        // that misses 4.5:1 keeps its hue at a lightness that reads (the netTextInk rule) for every author text role
        // (title, axis labels, value labels) in Light and Dark; near-neutral colours, defaults and Automatic unchanged.
        if (isDefault || codex.mode === "auto") return guarded;
        return hueKeptInk(userHex, guarded, codex.surfaceHex);
    }

    /** The shared forcedChrome guard (connector, gridline and axis-line pickers, all fx-capable). desk15 (ruling
     *  2026-11-24): under a forced mode chrome is kept while it separates from the surface (>= 1.3:1) and takes the
     *  mode's token when it does not, an explicit colour included; Automatic paints the user's value as before. A CSS
     *  colour name (an fx rule result) is judged as the colour it names and kept in its own spelling. */
    private guardChrome(userHex: string, modeTokenHex: string, codex: ResolvedCodexTheme, isDefault: boolean): string {
        return keepName(userHex, forcedChrome(cssHex(userHex), modeTokenHex, codex, isDefault));
    }

    /** A mark-and-text colour used as TEXT under a forced mode (the small multiples panel net figure in a report-set
     *  Increase / Decrease colour; desk15, ruling 2026-11-24): kept while it reads (>= 4.5:1 on `surface`), else a
     *  hued colour keeps its hue at a lightness that reads and a near-neutral one takes the shared forcedInk result.
     *  A CSS colour name is judged as the colour it names and kept in its own spelling. The bar keeps the colour. */
    private netTextInk(colour: string, codex: ResolvedCodexTheme, surface: string): string {
        const hex = cssHex(colour);
        if (!/^#[0-9a-f]{6}$/i.test(hex)) return colour;
        return keepName(colour, hueKeptInk(hex, forcedInk(hex, this.surfaceInk, codex, false, surface), surface));
    }

    /** Show Background off: an untouched chrome default (gridline, axis line, connector) sits on the bare page, so it
     *  must separate from the host palette background (>= 1.3:1, the chrome bar). A default that already does is
     *  returned verbatim (a translucent default is judged as composited); one that does not steps toward the page
     *  ink until it does. With the fill shown this is the identity, so those renders are unchanged. */
    private pageChrome(def: string): string {
        if (!this.bgOff) return def;
        const page = this.surfaceHex;
        const m = /^rgba?\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*(?:,\s*([\d.]+)\s*)?\)$/i.exec(def);
        const toHex = (n: number) => Math.round(n).toString(16).padStart(2, "0");
        const solid = m ? compositeOver(`#${toHex(+m[1])}${toHex(+m[2])}${toHex(+m[3])}`, (1 - (m[4] === undefined ? 1 : +m[4])) * 100, page) : def;
        if (!/^#[0-9a-f]{6}$/i.test(solid) || contrastRatio(solid, page) >= 1.3) return def;
        for (let step = 1; step <= 20; step++) {
            const c = mix(solid, this.surfaceInk, step / 20);
            if (contrastRatio(c, page) >= 1.3) return c;
        }
        return mutedInk(this.surfaceInk, page);
    }

    /** `def` stepped toward the surface ink until it reaches `floor` against the surface (a colour that already does,
     *  or is not hex, is returned verbatim). */
    private reachOnSurface(def: string, floor: number): string {
        const page = this.surfaceHex;
        if (!/^#[0-9a-f]{6}$/i.test(def) || !/^#[0-9a-f]{6}$/i.test(page) || contrastRatio(def, page) >= floor) return def;
        for (let step = 1; step <= 20; step++) {
            const c = mix(def, this.surfaceInk, step / 20);
            if (contrastRatio(c, page) >= floor) return c;
        }
        return this.surfaceInk;
    }

    /** Show Background off (fix round 2): an untouched DEFAULT semantic mark colour (increase, decrease, total) sits on
     *  the bare page, so it must separate from it as a graphic (>= 3:1); it steps toward the page ink until it does.
     *  A report-set swatch or an fx rule never comes through here (painted as set); with the fill shown this is the
     *  identity, so those renders are unchanged; high contrast never reaches it (the fill-off flag is off under HC). */
    private pageMark(def: string): string {
        return this.bgOff ? this.reachOnSurface(def, 3) : def;
    }

    /** Show Background off: a direction colour used as TEXT on the bare page, stepped toward the page ink until it
     *  reads (>= 4.5:1), the value-label ladder. */
    private pageDirectionInk(direction: string): string {
        if (!/^#[0-9a-f]{6}$/i.test(direction)) return direction;   // a CSS colour name: the report's, kept
        for (let step = 0; step <= 10; step++) {
            const ink = mix(direction, this.surfaceInk, step / 10);
            if (contrastRatio(ink, this.surfaceHex) >= 4.5) return ink;
        }
        return this.surfaceInk;
    }

    /**
     * Resolve a bar's OUTSIDE-position value-label colour, applying the
     * Value Font Colour fx rule (TEXT-02) per-instance for category-linked
     * bars via ColorHelper.getColorForMeasure against
     * categoricalCategories.objects. Total/"Other" bars (categoryIndex -1,
     * no real selectionId) always fall back to the static format-pane
     * value (or "#333" if that swatch is left empty — D-06 parity with the
     * pre-existing "leave empty to use auto colour" behaviour).
     */
    /** Desktop 2026-11-28 (Lyra, test-report-7949608d): Power BI Desktop saves a CONSTANT value-label swatch under
     *  the all-instances wildcard selector only, so the pane value arrives empty and the old `!customValueColor`
     *  branch painted the author's #1D3A7A verbatim (unguarded) on forced Dark. A colour that is identical on every
     *  category is the author's constant ink, not a data rule: return it so it takes the shared guard. A rule that
     *  resolves to one colour for every bar is indistinguishable and is harmlessly guarded the same way. */
    private wcvCache: { cats: unknown; colour: string } | null = null;
    private wildcardConstantValueColor(): string {
        const cats = this.categoricalCategories;
        if (this.wcvCache && this.wcvCache.cats === cats) return this.wcvCache.colour;
        const colour = this.computeWildcardConstantValueColor();
        this.wcvCache = { cats, colour };
        return colour;
    }
    private computeWildcardConstantValueColor(): string {
        const cats = this.categoricalCategories;
        if (!cats || !this.valueFontColorHelper || cats.values.length === 0) return "";
        let common = "";
        for (let i = 0; i < cats.values.length; i++) {
            const o = cats.objects?.[i];
            if (!dataViewObjects.getFillColor(o, { objectName: "labelSettings", propertyName: "valueFontColor" })) return "";
            const c = this.valueFontColorHelper.getColorForMeasure(o, "valueFontColor");
            if (!c || (common && c.toLowerCase() !== common.toLowerCase())) return "";
            common = c;
        }
        return common;
    }

    private resolveValueFontColor(d: WaterfallBar, customValueColor: string): string {
        // Forced modes only: Automatic keeps the certified behaviour (per-bar verbatim, totals on the auto ink).
        const forced = (this.inkCodex || this.codex)?.mode;
        if (!customValueColor && forced && forced !== "auto") customValueColor = this.wildcardConstantValueColor();
        if (d.categoryIndex >= 0 && this.valueFontColorHelper) {
            const instanceObjects = this.categoricalCategories?.objects?.[d.categoryIndex];
            const rule = dataViewObjects.getFillColor(instanceObjects, {
                objectName: "labelSettings", propertyName: "valueFontColor"
            });
            // #819 pass 2 — rule 3's fx exemption, on the suite-wide name.
            // A per-instance object is NOT by itself proof of a rule: this
            // card persists a CONSTANT swatch edit through the same wildcard
            // selector (altConstantSelector = undefined, below), so the
            // swatch can arrive on the same field. isFxResolved() separates
            // them — a resolved colour that differs from the pane swatch is
            // DATA and is painted verbatim under every mode; one that equals
            // it is the user's ink and falls through to forcedInk's guard.
            // The empty swatch is this card's "auto" sentinel, and
            // isFxResolved's null-guard reads paneHex === "" as "not fx", so
            // `!customValueColor` carries that case: against an empty swatch
            // a per-instance object can only be a rule.
            if (rule) {
                const resolved = this.valueFontColorHelper.getColorForMeasure(instanceObjects, "valueFontColor");
                if (!customValueColor || isFxResolved(resolved, customValueColor)) return resolved;
            }
        }
        // v2 (01-17): outside value labels ride the direction law (board
        // .wvlab) — lime/magenta for drivers, theme text for anchors —
        // replacing the old flat #333 auto colour. fx rules and a user-set
        // swatch still win.
        let auto = this.surfaceInk;
        if (d.type !== "total") {
            const direction = directionColor(d.type === "positive" ? 1 : -1, this.theme);
            for (let step = 0; step <= 10; step++) {
                const ink = mix(direction, this.surfaceInk, step / 10);
                if (contrastRatio(ink, this.surfaceHex) >= 4.5) { auto = ink; break; }
            }
        }
        // #819 rule 3: an explicitly picked swatch is GUARDED, not replaced —
        // a forced Codex mode keeps it while it still reads on the Codex
        // surface and falls back to the direction ink when it does not. An
        // empty swatch is this card's "default" sentinel ("leave default for
        // auto"). The fx rule above is a DATA colour and still wins outright.
        const inkCodex = this.inkCodex || this.codex;
        return inkCodex
            ? this.guardInk(customValueColor, auto, inkCodex, !customValueColor)
            : (customValueColor || auto);
    }

    // ─── v2 board look (01-17) helpers ─────────────────────────

    /** Ensure a <linearGradient> def exists for this base colour; returns
     *  the fill url. Stop formula mirrors the frozen engine's
     *  accentBarGradient() (designTokens — light / base at 45% / dark via
     *  mix()), expressed as SVG stops because a CSS gradient string cannot
     *  fill an SVG rect. Bevel always runs top-to-bottom (board: 180deg in
     *  both orientations). */
    private barFillFor(cache: Map<string, string>, base: string): string {
        let id = cache.get(base);
        if (!id) {
            id = `wf-grad-${base.replace("#", "")}`;
            let defs = this.chartGroup.select<SVGDefsElement>("defs.wf-grads");
            if (defs.empty()) {
                defs = this.chartGroup.append("defs").classed("wf-grads", true);
            }
            const grad = defs.append("linearGradient")
                .attr("id", id)
                .attr("x1", "0").attr("y1", "0").attr("x2", "0").attr("y2", "1");
            grad.append("stop").attr("offset", "0%").attr("stop-color", mix(base, "#ffffff", 0.55));
            grad.append("stop").attr("offset", "40%").attr("stop-color", base);
            grad.append("stop").attr("offset", "100%").attr("stop-color", mix(base, "#000000", 0.7));
            cache.set(base, id);
        }
        return `url(#${id})`;
    }

    /** Draw a column as stacked LED-block segments (v2 signature texture).
     *  orientation "v": blocks stack vertically within [y,y+h]; "h": blocks
     *  run horizontally within [x,x+w]. All blocks carry the column colour
     *  (a waterfall column IS one magnitude — every block lit). */
    private drawQuantisedColumn(
        group: d3Selection.Selection<SVGGElement, WaterfallBar, d3Selection.BaseType, unknown>,
        orientation: "v" | "h",
        x: (d: WaterfallBar) => number, y: (d: WaterfallBar) => number,
        w: (d: WaterfallBar) => number, h: (d: WaterfallBar) => number,
        color: (d: WaterfallBar) => string
    ): void {
        const SEG = 9, GAP = 3;
        group.each((d, i, nodes) => {
            const g = d3Selection.select(nodes[i] as SVGGElement);
            const bx = x(d), by = y(d), bw = w(d), bh = h(d);
            const col = this.isHighContrast ? this.colorPalette.foreground.value : color(d);
            const span = orientation === "v" ? bh : bw;
            if (span <= 0) return;
            const n = Math.max(1, Math.floor((span + GAP) / (SEG + GAP)));
            const segLen = (span - (n - 1) * GAP) / n;
            const glow = this.glowFor(col) || null;
            for (let k = 0; k < n; k++) {
                const off = k * (segLen + GAP);
                const rect = g.append("rect").attr("class", "wf-led")
                    .attr("fill", col).attr("rx", 2).attr("ry", 2);
                if (orientation === "v") {
                    rect.attr("x", bx).attr("y", by + off).attr("width", bw).attr("height", segLen);
                } else {
                    rect.attr("x", bx + off).attr("y", by).attr("width", segLen).attr("height", bh);
                }
                if (glow) rect.style("filter", glow);
            }
            this.settleColumn(g.node() as SVGElement, orientation === "v" ? "scaleY" : "scaleX");
        });
    }

    /** Keep glyphs continuous across LED gaps and the solid bar's bevel. */
    private addLabelBackings(
        groups: d3Selection.Selection<SVGGElement, WaterfallBar, SVGGElement, unknown>,
        inside: (d: WaterfallBar) => boolean,
        color: (d: WaterfallBar) => string
    ): void {
        groups.each((d, index, nodes) => {
            const group = d3Selection.select(nodes[index]);
            const label = group.select<SVGTextElement>(".bar-label").node();
            if (!label || label.style.display === "none" || !inside(d)) return;
            const box = label.getBBox();
            group.insert("rect", ".bar-label")
                .classed("wf-label-backing", true)
                .attr("x", box.x - 2).attr("y", box.y - 1)
                .attr("width", box.width + 4).attr("height", box.height + 2)
                .attr("fill", this.isHighContrast ? this.colorPalette.foreground.value : color(d))
                .style("pointer-events", "none");
        });
    }

    private textWidth(text: string, size: number, family: string, weight = "400"): number {
        const probe = this.svg.append("text")
            .attr("font-size", `${size}px`).attr("font-family", family)
            .style("font-weight", weight).attr("visibility", "hidden").text(text);
        const width = probe.node()?.getComputedTextLength() || 0;
        probe.remove();
        return width;
    }

    /** Truncate by rendered width; the complete caption stays on native hover. */
    private fitText(node: SVGTextElement, width: number): void {
        const full = node.textContent || "";
        if (node.getComputedTextLength() > Math.max(0, width)) {
            let lo = 0, hi = full.length;
            while (lo < hi) {
                const mid = Math.ceil((lo + hi) / 2);
                node.textContent = full.slice(0, mid) + "...";
                if (node.getComputedTextLength() <= width) lo = mid;
                else hi = mid - 1;
            }
            node.textContent = full.slice(0, lo) + "...";
            if (node.getComputedTextLength() > width) node.textContent = "";
        }
        d3Selection.select(node).append("title").text(full);
    }

    private fitValueLabels(
        groups: d3Selection.Selection<SVGGElement, WaterfallBar, SVGGElement, unknown>,
        maxWidth: number, maxHeight: number,
        places = 0, relabel?: (d: WaterfallBar, places: number) => string
    ): void {
        groups.select<SVGTextElement>(".bar-label").each((d, index, nodes) => {
            const node = nodes[index];
            const size = parseFloat(node.getAttribute("font-size") || "11");
            const fit = (): number => {
                const box = node.getBBox();
                return size * Math.min(1, maxWidth / Math.max(1, box.width), maxHeight / Math.max(1, box.height));
            };
            let fitted = fit();
            // desk4 (certified bug): a step label too wide to draw at the format's decimals steps down a decimal at a
            // time (to 0) before it is dropped; its tooltip and accessible name keep the format's decimals. A label that
            // fits at none keeps its text and is hidden, as before. desk15 (certified bug since 1a38abb): a total's
            // label steps down too (Forecast / Actual "1,200.0 kg" at 360 px wide was hidden, main drew "1,200"), as a
            // small multiples total takes the grid's stepped precision.
            if (fitted < 6 && relabel && places > 0) {
                const full = node.textContent;
                for (let p = places - 1; p >= 0 && fitted < 6; p--) {
                    node.textContent = relabel(d, p);
                    fitted = fit();
                }
                if (fitted < 6) node.textContent = full;
            }
            if (fitted < 6) node.style.display = "none";
            else node.setAttribute("font-size", `${fitted}px`);
        });
    }

    /** A narrow vertical column can fit its total and its unit on two lines even when
     * the one-line fitter has to drop digits or hide the label. Keep the exact formatted
     * value, within the same horizontal slot and its existing inside/outside region. */
    private fitStackedVerticalTotals(
        groups: d3Selection.Selection<SVGGElement, WaterfallBar, SVGGElement, unknown>,
        yScale: d3Scale.ScaleLinear<number, number>, maxWidth: number, top: number,
        position: string, fontSize: number, fullLabel: (bar: WaterfallBar) => string
    ): void {
        groups.filter(d => d.key === "#start" || d.key === "#end")
            .select<SVGTextElement>(".bar-label").each((d, index, nodes) => {
                const node = nodes[index];
                const text = d3Selection.select(node);
                const prior = node.textContent || "";
                const full = fullLabel(d);
                const size = node.getAttribute("font-size") || `${fontSize}px`;
                const hidden = node.style.display === "none";
                const minSize = 6;
                if (!hidden && prior === full && parseFloat(size) >= 8) return;
                // Break after the numeric value, never in a space-grouped number.
                const parts = full.match(/^(.+?\d[KMBT]?)(\s+)([^\d\s].*)$/iu);
                if (!parts || fontSize < minSize || maxWidth <= 0) return;

                const x = node.getAttribute("x");
                const baseline = node.getAttribute("dominant-baseline");
                const barTop = yScale(Math.max(d.cumStart, d.cumEnd));
                const barBottom = yScale(Math.min(d.cumStart, d.cumEnd));
                const inside = this.resolvePosition(position, barBottom - barTop, fontSize) === "inside";
                const lo = inside ? barTop + 2 : top + 2;
                const hi = inside ? barBottom - 2 : barTop - 4;
                if (hi <= lo) return;

                text.style("display", null).attr("dominant-baseline", "auto").text("");
                const first = text.append("tspan").attr("x", x).text(parts[1] + parts[2]);
                const second = text.append("tspan").attr("x", x).text(parts[3]);
                for (let px = Math.floor(fontSize * 2) / 2; px >= minSize; px -= 0.5) {
                    text.attr("font-size", `${px}px`);
                    first.attr("y", 0);
                    second.attr("y", Math.ceil(px * 1.25));
                    const box = node.getBBox();
                    if (box.width > maxWidth || box.height > hi - lo) continue;
                    const dy = (inside ? (lo + hi - box.height) / 2 : hi - box.height) - box.y;
                    first.attr("y", dy);
                    second.attr("y", dy + Math.ceil(px * 1.25));
                    return;
                }
                // A very small slot still uses the established single-line fit/hide rule.
                text.text(prior).attr("font-size", size).attr("dominant-baseline", baseline)
                    .style("display", hidden ? "none" : null);
            });
    }

    /** The places a value label may step down from (desk4): the format's own decimals when Decimal Places was never
     *  saved, else none (a saved Decimal Places is the author's choice and a label that cannot show it is dropped). */
    private stepDownPlaces(decimalPlaces: number): number {
        return this.savedDecimalPlaces === null ? decimalPlaces : 0;
    }

    private renderCompact(width: number, height: number): void {
        this.titleEl.style("display", "none");
        this.svg.selectAll(".wf-unusable-notice").remove();
        this.renderEmpty(width, height, "Resize");
    }

    /** Glow filter for driver/anchor columns — dark theme only, never
     *  under HC (§8 drops all glow). Empty string = no filter.
     *
     *  Under Neon this per-MARK halo yields to the group-level flare in
     *  barGroupGlow(): one filter on the `.wf-bar` group glows the column
     *  AND the value label drawn inside it, and stacking both would
     *  double the halo on the same pixels. */
    private glowFor(base: string): string {
        if (this.codex && this.codex.neon) return "";
        // Show Background off on a light page: no halo even in a dark mode (a dark-mode halo of a mark stepped to read
        // on a light page smudges the page under the value labels; fix round 2). The gate only ever removes a halo.
        return this.hc.active || this.theme === "light" || (this.bgOff && this.inkTheme === "light")
            ? ""
            : `drop-shadow(0 0 9px color-mix(in srgb, ${base} 50%, transparent))`;
    }

    /** Neon flare on a `.wf-bar` group — the visual's PRIMARY data mark.
     *  #819 rule 1: a column's colour is SEMANTIC (increase / decrease /
     *  anchor), so it is never flare-tinted — under BOTH scopes the halo
     *  is the column's own hue. The flare colour reaches accents only
     *  (the card signature). Axis text, axis titles, gridlines and
     *  connectors are drawn OUTSIDE `.wf-bar` and so never glow.
     *  Empty string = no filter. */
    private barGroupGlow(base: string): string {
        const codex = this.codex;
        if (!codex || !codex.neon || this.hc.active) return "";
        if (this.bgOff && this.inkTheme === "light") return "";   // fill off on a light page: no halo (see glowFor)
        const flare = neonFilter(base, codex.glow);
        return flare === "none" ? "" : flare;
    }

    /** Settle-once motion (§6) on a column — scale-in from its own base,
     *  gated on the data signature so resizes/format tweaks never replay
     *  it. Reduced-motion handled inside the shared settle() helper. */
    private settleColumn(node: SVGElement | null, kind: "scaleX" | "scaleY"): void {
        if (!this.shouldSettle || !node) return;
        node.style.setProperty("transform-box", "fill-box");
        node.style.setProperty("transform-origin", kind === "scaleY" ? "bottom" : "left");
        settle(node, [
            { transform: `${kind}(0.5)`, opacity: 0.4 },
            { transform: `${kind}(1)`, opacity: 1 },
        ], { duration: 400 });
    }

    /** Read the bound identity, independent of DOM order or the hit child. */
    private findBarFromEvent(e: Event): WaterfallBar | null {
        const group = (e.target as Element)?.closest?.(".wf-bar");
        if (!group || !this.chartGroup.node()?.contains(group)) return null;
        return d3Selection.select<Element, WaterfallBar>(group).datum() || null;
    }

    private prepareBarInteractions(): void {
        this.chartGroup.selectAll<SVGGElement, WaterfallBar>(".wf-bar")
            .attr("tabindex", d => this.host.allowInteractions !== false && d.selectionId ? 0 : null)
            .attr("role", d => d.selectionId ? "button" : null)
            .attr("aria-label", d => `${d.label}: ${this.valueText(d.value)}`)
            .style("--wf-focus", this.isHighContrast ? this.colorPalette.foreground.value : this.surfaceInk)
            .each((d, index, nodes) => {
                const group = d3Selection.select(nodes[index]);
                const box = nodes[index].getBBox();
                group.insert("rect", ":first-child").classed("wf-hit", true)
                    .attr("x", box.x).attr("y", box.y)
                    .attr("width", Math.max(1, box.width)).attr("height", Math.max(1, box.height))
                    .attr("fill", "transparent").style("pointer-events", "all");
            });
    }

    /** Selection reads as in Power BI's own visuals (owner, 2026-11-21): while a selection holds a drawn mark, the
     *  selected marks stay at full strength and every other mark dims. With nothing selected no style is written,
     *  so an unselected render is the render it was. Runs after every select/clear, every update and a restored
     *  selection, so an update equals a fresh mount. Opacity only: explicit colours are never rewritten. */
    private syncSelection(restored?: ISelectionId[]): void {
        if (this.destroyed) return;
        // Desktop report 2026-11-23 (certified bug): a bookmark restore hands back ids rebuilt from the saved
        // selectors, which are EQUAL to the marks' own ids but do not share their getKey() text, so matching by key
        // dimmed nothing. A mark is held when one selected id equals it (as Power BI's own visuals compare).
        const selected = ((restored ?? this.selectionManager.getSelectionIds()) || []) as ISelectionId[];
        const holds = (id: ISelectionId | null | undefined): boolean => !!id && selected.some(s => !!s && id.equals(s));
        const dim = this.isHighContrast ? "0.5" : "0.4";
        const apply = (marks: Element[], active: (el: Element) => boolean): void => {
            const on = marks.map(el => selected.length > 0 && active(el));
            const any = on.some(Boolean);
            marks.forEach((el, i) => {
                const style = (el as SVGElement).style;
                if (any && !on[i]) style.setProperty("opacity", dim);
                else if (style.getPropertyValue("opacity")) style.removeProperty("opacity");
            });
        };
        if (this.smRoot) {
            apply(Array.from(this.smRoot.querySelectorAll(".wf-sm-mark")), el => {
                const d = d3Selection.select<Element, SmMarkDatum>(el).datum();
                if (!d) return false;
                const own = this.smIdFor(d), panel = this.smIdFor({ panel: d.panel });
                return holds(own) || holds(panel);
            });
        } else {
            const chart = this.chartGroup.node();
            apply(chart ? Array.from(chart.querySelectorAll(".wf-bar")) : [], el => {
                const d = d3Selection.select<Element, WaterfallBar>(el).datum();
                return holds(d?.selectionId);
            });
        }
    }

    public update(options: VisualUpdateOptions) {
        if (this.destroyed) return;
        this.eventService.renderingStarted(options);
        this.lastUpdateOptions = options;

        if (this.licenseGate.blockedThisFrame(options.dataViews)) {
            this.target.style.display = "none";
            this.eventService.renderingFinished(options);
            return;
        }
        this.target.style.display = "";

        try {
        // High contrast mode detection
        this.isHighContrast = this.colorPalette.isHighContrast;

        // Populate settings from dataView
        const dataView: DataView = options.dataViews && options.dataViews[0];
        this.formattingSettings = this.formattingSettingsService.populateFormattingSettingsModel(
            VisualFormattingSettingsModel, dataView
        );
        const savedPlaces = dataView?.metadata?.objects?.labelSettings?.decimalPlaces;
        this.savedDecimalPlaces = typeof savedPlaces === "number" && isFinite(savedPlaces) ? savedPlaces : null;

        // Clear previous render
        this.chartGroup.selectAll("*").remove();
        this.svg.selectAll(".empty-message").remove();
        this.svg.selectAll(".wf-unusable-notice").remove();

        const fullWidth = options.viewport.width;
        const fullHeight = options.viewport.height;
        this.svg.attr("width", fullWidth).attr("height", fullHeight);

        // High contrast background
        if (this.isHighContrast) {
            this.svg.style("background-color", this.colorPalette.background.value);
        } else {
            this.svg.style("background-color", null);
        }

        // ─── Dedicated background layer (D-05) ─────────────────────────
        // Suite-wide shared Background card (Colour + Transparency,
        // sourced from _shared/formatting/), painted as a persistent SVG
        // rect (first child, behind `this.chartGroup`) — never whole-
        // root/target opacity; distinct from the pre-existing high-contrast
        // svg style above, which is left untouched. Its transparency
        // default is overridden to 100 in settings.ts specifically so an
        // OLD saved report (this property never previously existed)
        // renders alpha 0 — pixel-identical to painting nothing (D-06) —
        // while still exposing a real, working Colour + Transparency
        // control.
        this.backgroundRect.attr("width", fullWidth).attr("height", fullHeight);
        const background = this.formattingSettings.background;
        const bgHex = background.backgroundColor.value?.value ?? "#ffffff";
        const bgTransparencyPct = background.transparency.value ?? 100;
        const paletteBg = (this.colorPalette && (this.colorPalette as any).background && (this.colorPalette as any).background.value) || "#ffffff";
        // Background > Show Background off (suite roll 261116-fxb, item B, amended): the card paints no Codex
        // surface or Background fill in ANY mode, and every ink and chrome colour on the bare page (text, axis,
        // gridlines, connectors) is Automatic's answer for the host palette background, whatever the mode; a forced
        // mode keeps only its accent and mark colours. High contrast is unchanged (it never paints the fill).
        const backgroundOff = this.formattingSettings.background.show.value === false && !this.isHighContrast;

        // ─── The ONE theme derivation (v2 board look 01-17) ────────────
        // Composite the Background fill over whatever the page puts behind
        // it and read the tone. This is the AUTO answer — the shipped 1.x
        // behaviour, and the control the Codex card must reproduce byte
        // for byte.
        const autoSurfaceHex = backgroundOff ? paletteBg : compositeOver(bgHex, bgTransparencyPct, paletteBg);
        const autoTheme: Theme = contrastInk(autoSurfaceHex, "#000000", "#ffffff") === "#000000" ? "light" : "dark";
        this.hc = applyHighContrast(this.colorPalette, {
            fallbackColor: this.formattingSettings.waterfallCard.positiveColor.value.value,
        });

        // ─── Nexus Codex Theme (#819): a mode switch ABOVE that pick ───
        // Auto returns exactly the values derived above. Dark/Light/Neon
        // paint the Codex card surface at the card's OWN Surface
        // Transparency instead of the user's Background colour, and force
        // the token set. High contrast already collapsed to Auto inside
        // the resolver — no HC branch of our own.
        const codex = resolveCodexTheme(this.formattingSettings.codexTheme, {
            hcActive: this.hc.active,
            autoTheme,
            autoBgHex: bgHex,
            autoTransparencyPct: bgTransparencyPct,
            behindHex: paletteBg,
            // Fix round 8 B1 (shared round 2, owner 2026-11-20): Automatic follows a dark report theme only where the
            // report saved no Background colour. Background colour is ConstantOrRule (backgroundSettings.ts): a rule
            // the host resolved arrives as a value under metadata.objects.background.backgroundColor, so it reads as
            // set here and keeps the shipped Automatic. Background > Show off paints no card, so it never follows.
            autoBgIsUnset: !backgroundOff && backgroundColorIsUnset(options.dataViews?.[0]?.metadata?.objects),
        });
        this.codex = codex;
        // A forced mode OWNS the inks it paints against its own surface:
        // an axis grey chosen for a white card is not a choice about the
        // Codex dark surface. Bar fills (direction law, user swatches, fx
        // rules) stay the user's.
        const inkOverride = codex.mode !== "auto" && !backgroundOff;

        if (this.isHighContrast || backgroundOff) {
            this.backgroundRect.attr("fill", "none");
        } else {
            this.backgroundRect.attr("fill", toRgba(codex.bgHex, codex.transparencyPct));
        }

        // Visual's own Border card — SVG stroke-rect inset by half the
        // stroke so it sits fully inside the canvas; raised above content.
        const rb = resolveBorder(this.formattingSettings.visualBorder, {
            hcActive: this.isHighContrast,
            hcColor: this.colorPalette.foreground.value,
            palette: this.colorPalette,
            metadataObjects: options.dataViews?.[0]?.metadata?.objects,
        });
        this.svg.node()?.appendChild(this.borderRect.node() as Node); // keep on top
        if (rb) {
            const inset = rb.width / 2;
            this.borderRect
                .attr("x", inset).attr("y", inset)
                .attr("width", Math.max(0, fullWidth - rb.width))
                .attr("height", Math.max(0, fullHeight - rb.width))
                .attr("rx", rb.radius).attr("ry", rb.radius)
                .attr("stroke", rb.colorCss).attr("stroke-width", rb.width)
                .style("pointer-events", "none")
                .style("display", "");
        } else {
            this.borderRect.style("pointer-events", "none").style("display", "none");
        }

        // ─── v2 board look (01-17): the surface every ink is judged
        // against. In Auto these three are identical to the pre-#819
        // values (codex.surfaceHex === autoSurfaceHex, codex.theme ===
        // autoTheme); a forced mode swaps in the Codex surface so every
        // adaptive ink downstream re-reads against what the viewer sees.
        // Show Background off, every mode: the surface is the host palette background and the ink is the host
        // palette foreground while it reads there (>= 4.5:1, hex only: the shared contrast maths parses hex), else
        // the black/white ink that reads on that background. Not detectable from inside the visual: a page painted
        // dark under a light report theme (the palette still says light).
        const paletteInk = backgroundOff;
        this.surfaceHex = paletteInk ? paletteBg : codex.surfaceHex;
        const paletteFg = String(this.colorPalette?.foreground?.value || "");
        this.surfaceInk = paletteInk && /^#[0-9a-f]{6}$/i.test(paletteFg) && contrastRatio(paletteFg, paletteBg) >= 4.5
            ? paletteFg
            : contrastInk(this.surfaceHex, "#000000", "#ffffff");
        this.theme = codex.theme;
        this.inkTheme = backgroundOff ? autoTheme : codex.theme;
        this.bgOff = backgroundOff;
        this.inkCodex = backgroundOff
            ? { ...codex, mode: "auto", theme: autoTheme, bgHex: paletteBg, transparencyPct: 100, surfaceHex: paletteBg }
            : codex;
        const inkCodex = this.inkCodex;

        // Corner-bracket signature — accent (cyan) tinted per the board;
        // glow only on the dark theme, never under HC. Under Neon the
        // glow budget becomes the card's. The flare colour reaches the
        // bracket only through the AUTO slot: a report that turned Auto
        // Colour off and picked its own accent keeps that accent (the
        // shared resolver's precedence, mirrored from the KPI pilot).
        applyCardSignature(this.cornerSignature, this.formattingSettings.cardSignature, {
            autoHex: neonColorFor(accentToken(this.theme), codex),
            flareHex: flareHexFor(codex),
            hcActive: this.hc.active,
            hcColor: this.hc.color,
            glowMix: this.hc.active ? 0 : codex.neon ? codex.glow : (this.theme === "light" ? 0 : 50),
            muted: false,
        });

        // ─── Content padding (additive) ─────────────────────────────────
        // The single chart lays out (title, notices, chart, empty states) in the
        // padded box, translated by its top-left; Small multiples pads its panel
        // layer (below the title band). With no padding saved, both are exactly
        // the pre-padding layout (the single chart's box is the whole viewport).
        const smMode = this.smallMultiplesMode(dataView);
        const bw = rb ? rb.width : 0;
        const titleBand = this.formattingSettings.titleSettings;
        const titleBandH = !!titleBand.showTitle.value && !!titleBand.titleText.value ? (titleBand.titleFontSize.value || 14) + 12 : 0;
        // Small multiples (padding amendment PA1): a saved padding is measured from the inside of the border and
        // corner-signature strokes, so at 0 the content touches a stroke and is never under it. The layer sits at the
        // border's inside (bw) today; `extra` is how far a stroke reaches past that (the signature's 4 px brackets,
        // a 7 px glass tube; top: past the title band, or from the top edge when no title is shown).
        const smEdge = smMode ? this.strokeEdges(fullWidth, fullHeight, bw) : null;
        const smExtra: Record<PadSide, number> = smEdge
            ? { top: Math.max(0, smEdge.top - titleBandH), right: smEdge.right - bw, bottom: smEdge.bottom - bw, left: smEdge.left - bw }
            : { top: 0, right: 0, bottom: 0, left: 0 };
        const pad = smMode
            ? this.contentPadding(dataView, true, Math.max(0, fullWidth - 2 * bw - smExtra.left - smExtra.right),
                Math.max(0, fullHeight - titleBandH - bw - smExtra.top - smExtra.bottom), smExtra)
            : this.contentPadding(dataView, false, fullWidth, fullHeight);
        if (smMode) pad.edge = pad.saved && smEdge ? smEdge : null;
        this.lastPadding = pad;
        const width = smMode ? fullWidth : Math.max(0, fullWidth - pad.left - pad.right);
        const height = smMode ? fullHeight : Math.max(0, fullHeight - pad.top - pad.bottom);
        // The padded layer only when a side is non-zero: a saved 0 on every side is the unpadded chart, DOM included.
        this.placeContentLayer(!smMode && pad.saved && PAD_SIDES.some(side => pad[side] > 0) ? pad : null, width, height);

        // ─── Visual Title (iframe-internal, Policy 1180.2.5) ───────────
        // Reserves vertical space above the chart when shown; `titleH` is
        // threaded into renderVertical/renderHorizontal's top margin.
        const titleFmt = this.formattingSettings.titleSettings;
        const showTitle = !!titleFmt.showTitle.value && !!titleFmt.titleText.value;
        const titleFontSize = titleFmt.titleFontSize.value || 14;
        const titleH = showTitle ? titleFontSize + 12 : 0;
        let titleShift = 0;
        if (showTitle) {
            const tAlign = textAlignFor(String((titleFmt as any).titleAlign?.value || "left"));
            // Small multiples with a saved padding: the title lines up with the padded panel grid (its 8 px inset
            // is the layer's default left/right padding, so a padding equal to the default draws it where it was).
            // Top/bottom stay the grid's: Top is the gap under the title band, as the layer's 6 px always was.
            // PA1: with a saved padding the title's inset is measured from the inside of the strokes too.
            const tl = smMode && pad.edge ? pad.edge.left + pad.left : 8, tr = smMode && pad.edge ? pad.edge.right + pad.right : 8;
            const x = tAlign === "center" ? (smMode && pad.edge ? (tl + width - tr) / 2 : width / 2) : tAlign === "right" ? width - tr : tl;
            const anchor = tAlign === "center" ? "middle" : tAlign === "right" ? "end" : "start";
            // Adaptive default (D-16 sentinel): untouched shared-Title navy
            // swaps to the dark text token on dark surfaces. #819 rule 3: a
            // forced mode keeps an explicitly picked title ink while it reads
            // on the Codex surface, instead of discarding it outright.
            const setTitle = titleFmt.titleColor.value.value;
            const titleIsDefault = setTitle === "#1a1a2e";
            const guardedTitle = this.guardInk(setTitle, this.surfaceInk, inkCodex, titleIsDefault);
            // In forced Light, keep an explicit hue such as amber when it needs darker text.
            // The shared guard still handles neutral/default ink, Automatic, and Dark as before.
            const adaptiveTitle = inkCodex.mode === "light" && !titleIsDefault && /^#[0-9a-f]{6}$/i.test(setTitle)
                ? hueKeptInk(setTitle, guardedTitle, inkCodex.surfaceHex)
                : guardedTitle;
            this.titleEl
                .attr("x", x)
                .attr("y", titleFontSize + 4)
                .attr("text-anchor", anchor)
                .style("font-family", titleFmt.titleFontFamily.value || "Segoe UI, sans-serif")
                .style("font-size", `${titleFontSize}px`)
                .style("font-weight", titleFmt.titleBold.value ? "700" : "400")
                .style("font-style", titleFmt.titleItalic.value ? "italic" : "normal")
                .style("text-decoration", titleFmt.titleUnderline.value ? "underline" : "none")
                .style("fill", this.isHighContrast ? this.colorPalette.foreground.value : adaptiveTitle)
                .text(String(titleFmt.titleText.value))
                .style("display", null);
            this.fitText(this.titleEl.node() as SVGTextElement, Math.max(0, width - tl - tr));
            // PA1: a top stroke (a border of 8 px, the glass tube) can reach the title's glyphs: move the title (and
            // its band) down until its box clears the stroke.
            // Its box can also run a fraction of a pixel past its anchor (glyph advance rounding, 0.21 px measured at
            // the right edge): pull it inside the side strokes by that much.
            if (smMode && pad.edge) {
                const box = (this.titleEl.node() as SVGTextElement).getBBox();
                const shift = Math.max(0, Math.ceil(pad.edge.top - box.y));
                if (shift) { this.titleEl.attr("y", titleFontSize + 4 + shift); titleShift = shift; }
                const over = Math.ceil(Math.max(0, box.x + box.width - (width - pad.edge.right)));
                const under = Math.ceil(Math.max(0, pad.edge.left - box.x));
                if (over || under) this.titleEl.attr("x", x - over + under);
            }
        } else {
            this.titleEl.style("display", "none");
        }

        // ─── Small multiples (card #1137): dispatched BEFORE the single-chart
        // path, which it never re-enters. Without a bound Panel field and with
        // the mode off this returns false and removes nothing but its own layer.
        // The Small multiples layer's box: today's (inside the border, under the title band), or with a saved
        // padding the strokes' inner edge (PA1), under the title band wherever that is lower.
        const smBox = smMode && pad.edge
            ? { left: pad.edge.left, top: Math.max(titleH + titleShift, pad.edge.top), right: pad.edge.right, bottom: pad.edge.bottom }
            : { left: bw, top: titleH, right: bw, bottom: bw };
        if (this.dispatchSmallMultiples(options, dataView, width, height, smBox)) {
            this.syncSelection();
            this.eventService.renderingFinished(options);
            return;
        }

        // Validate data
        if (!dataView || !dataView.categorical || !dataView.categorical.categories
            || !dataView.categorical.categories.length
            || !dataView.categorical.values || !dataView.categorical.values.length) {
            this.renderEmpty(width, height);
            this.eventService.renderingFinished(options);
            return;
        }

        const categorical: DataViewCategorical = dataView.categorical;
        const categories = categorical.categories[0].values as string[];
        this.categoricalCategories = categorical.categories[0];

        // A bound category column carrying ZERO rows is empty input, not a
        // waterfall of length zero. The guard above only rejects a missing
        // category COLUMN, so a present-but-empty values array fell through and
        // drew two anchors at 0 — a fabricated opening and closing balance for a
        // query that returned nothing (NEXUS cycle-14 §2).
        if (!categories.length) {
            this.renderEmpty(width, height);
            this.eventService.renderingFinished(options);
            return;
        }

        // Find startValue and variance columns by role
        let startValueCol: powerbi.DataViewValueColumn | null = null;
        let varianceCol: powerbi.DataViewValueColumn | null = null;

        for (const col of categorical.values) {
            const roles = col.source.roles;
            if (roles && roles["startValue"]) startValueCol = col;
            if (roles && roles["variance"]) varianceCol = col;
        }

        if (!varianceCol) {
            this.renderEmpty(width, height);
            this.eventService.renderingFinished(options);
            return;
        }

        // The measure's own format string and the host locale (cycle-14 §6).
        // Variance is the measure the chart is about; the opening balance's
        // format is the fallback when only that one carries one.
        this.modelFormat = (varianceCol.source.format || (startValueCol && startValueCol.source.format)) || null;
        this.hostLocale = this.host.locale || undefined;

        // Extract settings
        const wf = this.formattingSettings.waterfallCard;
        const sort = this.formattingSettings.sortCard;
        const lbl = this.formattingSettings.labelCard;

        // ─── v2 board look (01-17): the direction law + cyan anchors ───
        // D-16 ladder per colour: a user-set swatch resolves exactly as
        // before; only the untouched shipped default hands over to the
        // shared engine — increases locked to lime, decreases to magenta
        // (directionColor, §2 — reserved for direction only), anchors/
        // subtotals in cyan (accentToken — never a driver colour).
        const positiveColor = wf.positiveColor.value.value !== POSITIVE_COLOR_DEFAULT
            ? wf.positiveColor.value.value
            : this.pageMark(directionColor(1, this.theme));
        const negativeColor = wf.negativeColor.value.value !== NEGATIVE_COLOR_DEFAULT
            ? wf.negativeColor.value.value
            : this.pageMark(directionColor(-1, this.theme));
        const totalColor = wf.totalColor.value.value !== TOTAL_COLOR_DEFAULT
            ? wf.totalColor.value.value
            : this.pageMark(accentToken(this.theme));
        const showConnectors = wf.connectorLine.value;
        // Connectors: 1.5px hairlines in the muted foreground (board) —
        // chrome, so a forced mode's default is that mode's own muted token
        // (#819 rule 2); an explicitly set Connector Color is GUARDED by the
        // chrome bar, not the ink bar (#819 pass 2): a hairline only has to
        // separate from the surface (≥ 1.3:1), not be readable at 4.5:1.
        // The untouched default stays outside the helper because
        // forcedChrome's Auto branch returns the user's hex verbatim and so
        // cannot express this repo's adaptive "swap to the mode token while
        // untouched" default (D-16).
        const setConnector = wf.connectorColor.value.value;
        const connectorDefault = surfaceTokens(this.inkTheme).muted;
        const connectorColor = setConnector === CONNECTOR_COLOR_DEFAULT
            ? this.pageChrome(connectorDefault)
            : this.guardChrome(setConnector, connectorDefault, inkCodex, false);
        const showEndTotal = wf.showEndTotal.value;
        const startLabel = wf.startLabel.value || "Forecast";
        const endLabel = wf.endLabel.value || "Actual";
        const barWidthRatio = clamp(wf.barWidth.value, 0.1, 1.0);

        const sortBy = String(sort.sortBy.value?.value || "variance_desc");
        const maxCategories = Math.max(1, Math.floor(sort.maxCategories.value || 10));

        const showValues = lbl.showValues.value;
        const valuePosition = String(lbl.valuePosition.value?.value || "auto");
        const fontSize = clamp(lbl.fontSize.value || 11, 6, 30);
        const displayUnits = String(lbl.displayUnits.value?.value || "auto");
        const decimalPlaces = this.placesInForce();
        const customValueColor = lbl.valueFontColor.value.value;

        // Axis & gridline settings
        const ax = this.formattingSettings.axisCard;
        const showAxisLabels = ax.showAxisLabels.value;
        // Adaptive defaults (D-16): the three static light-grey axis
        // defaults would vanish on a dark surface — swap to dark tokens
        // while untouched; any user pick wins.
        // #819 rule 3: "adapt while untouched" becomes "the mode default
        // while untouched, the report's own ink while it still READS on the
        // Codex surface" — a forced mode guards the axis furniture it paints
        // against its own surface rather than discarding it.
        const setAxisLabel = ax.axisLabelColor.value.value;
        const axisLabelColor = this.guardInk(setAxisLabel, mutedInk(this.surfaceInk, this.surfaceHex), inkCodex,
            setAxisLabel === "#5e5d5a");
        const axisLabelFontSize = clamp(ax.axisLabelFontSize.value || 10, 6, 30);
        // #819 rule 2: gridlines and axis lines are CHROME — under a forced
        // mode their default comes from that mode's own surface tokens, not
        // from the cream/taupe pair authored for the board's light look.
        // #819 pass 2: both have a picker behind them, so an explicitly set
        // colour is guarded by forcedChrome's ≥ 1.3:1 SEPARATION bar rather
        // than forcedInk's 4.5:1 readability bar — furniture only has to be
        // visible. The untouched default stays outside the helper (see the
        // Connector Color note above: forcedChrome's Auto branch cannot
        // express D-16's adaptive default).
        const setGridline = ax.gridlineColor.value.value;
        const gridlineDefault = this.inkTheme === "dark" ? "rgba(143,138,184,0.28)"
            : inkOverride ? surfaceTokens("light").track : "#e8e2d3";
        const gridlineColor = setGridline === "#e8e2d3"
            ? this.pageChrome(gridlineDefault)
            : this.guardChrome(setGridline, gridlineDefault, inkCodex, false);
        const gridlineWidth = Math.max(0.1, ax.gridlineWidth.value);
        const showGridlines = ax.showGridlines.value;
        const setAxisLine = ax.axisLineColor.value.value;
        const axisLineDefault = this.inkTheme === "dark" ? surfaceTokens("dark").muted
            : inkOverride ? surfaceTokens("light").muted : "#b4b2a9";
        const axisLineColor = setAxisLine === "#b4b2a9"
            ? this.pageChrome(axisLineDefault)
            : this.guardChrome(setAxisLine, axisLineDefault, inkCodex, false);
        const showAxisTitles = ax.showAxisTitles.value;
        const xAxisTitle = ax.xAxisTitle.value || "";
        const yAxisTitle = ax.yAxisTitle.value || "";

        // ─── Text treatment (font family/weight/style/decoration,
        // TEXT-01/TEXT-02) — each `?? default` fallback reproduces this
        // visual's PRE-EXISTING hardcoded style exactly when an old saved
        // report has none of these new properties set (D-06):
        //   bar value/data label: was hardcoded font-weight 600 -> bold defaults true
        //   axis/category tick label: no font-weight was ever set (normal) -> axisLabelBold defaults false
        // "Bold" renders 700; "not bold" renders each surface's own
        // pre-existing rest-weight, not a flat 400.
        const weightFor = (bold: boolean | undefined, restWeight: string): string => bold ? "700" : restWeight;

        const valueFontFamily = lbl.fontFamily.value || "Segoe UI, Tahoma, Geneva, Verdana, sans-serif";
        const valueWeight = weightFor(lbl.bold.value, "400");
        const valueStyle = lbl.italic.value ? "italic" : "normal";
        const valueDecoration = lbl.underline.value ? "underline" : "none";

        const axisLabelFontFamily = ax.axisLabelFontFamily.value || "Segoe UI, Tahoma, Geneva, Verdana, sans-serif";
        const axisLabelWeight = weightFor(ax.axisLabelBold.value, "400");
        const axisLabelStyle = ax.axisLabelItalic.value ? "italic" : "normal";
        const axisLabelDecoration = ax.axisLabelUnderline.value ? "underline" : "none";

        // 1180.2.4 Data Types — `Number(x) || 0` is the worst available coercion
        // here. Number(null) and Number("") are both 0, Number("n/a") is NaN which
        // `||` also turns into 0, and `||` swallows a legitimate 0 as well. Every
        // one of those collapsed to zero, and the `v !== 0` filter below then
        // DELETED the category from the waterfall — no bar, no gap, no notice, just
        // a driver silently missing from a chart whose whole job is accounting for
        // a total. Blank and non-numeric are now distinguished from a real zero.
        const asNumberOrNull = (raw: unknown): number | null => {
            if (raw === null || raw === undefined) return null;
            if (typeof raw === "string" && raw.trim() === "") return null;
            const n = typeof raw === "number" ? raw : Number(raw);
            return Number.isFinite(n) ? n : null;
        };

        // Build category-variance pairs
        //
        // The opening balance is the ONE number every other position in a
        // waterfall is measured from, so a missing one cannot be defaulted the
        // way an absent field can (NEXUS cycle-14 §2):
        //   - Start Value role NOT bound  -> documented zero baseline, unchanged.
        //   - Start Value role bound, first reading blank/non-numeric -> a
        //     MISSING MEASUREMENT. `?? 0` asserted an opening of 0, which drew a
        //     zero anchor, re-based every driver against it and closed the chart
        //     on a total that was never in the model. No baseline, no bridge:
        //     the visual says so instead of inventing one.
        const boundOpening: number | null = startValueCol
            ? asNumberOrNull(startValueCol.values[0])
            : null;
        if (startValueCol && boundOpening === null) {
            this.renderEmpty(width, height, this.localizationManager.getDisplayName("Empty_NoOpening")
                || "Start Value has no numeric opening balance for this selection — the waterfall cannot be based.");
            this.eventService.renderingFinished(options);
            return;
        }
        const startValue: number = boundOpening ?? 0;
        if (startValueCol && categories.some((_, index) =>
            asNumberOrNull(startValueCol.values[index]) !== startValue)) {
            this.renderEmpty(width, height,
                "Start Value must contain the same numeric opening balance for every category.");
            this.eventService.renderingFinished(options);
            return;
        }

        interface CatVar { cat: string; variance: number; catIndex: number; }
        let items: CatVar[] = [];
        this.unusableCategoryCount = 0;
        // The single chart ignores metadata.segment exactly as the certified release does (fix round 2): a saved
        // report must draw as it always has. The partial-data disclosure belongs to the Small multiples path only.
        this.hostTruncated = false;
        for (let i = 0; i < categories.length; i++) {
            const v = asNumberOrNull(varianceCol.values[i]);
            if (v === null) {
                // Blank or non-numeric: genuinely nothing to plot, but it is NOT a
                // zero contribution. Counted so the reader can be told.
                this.unusableCategoryCount++;
                continue;
            }
            // A real 0 still contributes no bar to a waterfall, which is correct —
            // but it is now distinguishable from missing data.
            if (v !== 0) {
                items.push({ cat: categories[i] == null ? "" : String(categories[i]), variance: v, catIndex: i });
            }
        }

        // Sort
        switch (sortBy) {
            case "variance_desc":
                items.sort((a, b) => b.variance - a.variance);
                break;
            case "variance_asc":
                items.sort((a, b) => a.variance - b.variance);
                break;
            case "category":
                items.sort((a, b) => a.cat.localeCompare(b.cat));
                break;
            case "absolute_desc":
                items.sort((a, b) => Math.abs(b.variance) - Math.abs(a.variance));
                break;
        }

        // Group overflow into "Other"
        if (items.length > maxCategories) {
            const visible = items.slice(0, maxCategories);
            const remainder = items.slice(maxCategories);
            const otherSum = remainder.reduce((s, r) => s + r.variance, 0);
            visible.push({ cat: this.localizationManager.getDisplayName("Overflow_Other") || "Other", variance: otherSum, catIndex: -1 });
            items = visible;
        }

        // Build waterfall bars with cumulative positions
        const bars: WaterfallBar[] = [];

        // Start total bar: from 0 to startValue
        bars.push({
            key: "#start",
            label: startLabel,
            value: startValue,
            cumStart: 0,
            cumEnd: startValue,
            type: "total",
            selectionId: null,
            categoryIndex: -1
        });

        // Variance bars
        let running = startValue;
        for (const item of items) {
            const prev = running;
            running += item.variance;
            const selId = item.catIndex >= 0
                ? this.host.createSelectionIdBuilder()
                    .withCategory(categorical.categories[0], item.catIndex)
                    .createSelectionId()
                : null;
            bars.push({
                // Identity, not caption: the raw source index this row was
                // built from survives sorting, and the aggregated overflow bar
                // (catIndex -1) gets its own reserved token.
                key: item.catIndex >= 0 ? `c${item.catIndex}` : "#other",
                label: item.cat,
                value: item.variance,
                cumStart: prev,
                cumEnd: running,
                type: item.variance >= 0 ? "positive" : "negative",
                selectionId: selId,
                categoryIndex: item.catIndex
            });
        }

        // End total bar
        if (showEndTotal) {
            bars.push({
                key: "#end",
                label: endLabel,
                value: running,
                cumStart: 0,
                cumEnd: running,
                type: "total",
                selectionId: null,
                categoryIndex: -1
            });
        }

        // Store for tooltip/selection event handlers
        this.currentBars = bars;
        this.currentDisplayUnits = displayUnits;
        this.currentDecimalPlaces = decimalPlaces;

        // ─── Conditional formatting (fx) wiring — Positive Colour
        // (TRANS-04). A bare `instanceKind: ConstantOrRule` declaration in
        // settings.ts does not make the fx button functional on its own —
        // it also needs a `selector` (dataViewWildcard, so a rule can match
        // this measure's category instances/totals) and an
        // `altConstantSelector` bound to a concrete selectionId for the
        // "set for all" swatch edit path. Resolved per-bar at render via
        // ColorHelper.getColorForMeasure against each category's own
        // per-instance object overrides (categoricalCategories.objects[categoryIndex]),
        // via resolveBarColor() below.
        const firstDataBar = bars.find(b => b.selectionId);
        wf.positiveColor.selector = dataViewWildcard.createDataViewWildcardSelector(
            dataViewWildcard.DataViewWildcardMatchingOption.InstancesAndTotals
        );
        wf.positiveColor.altConstantSelector = undefined; // card-level constant persistence: swatch edits apply to ALL instances + round-trip into the pane (first-instance binding persisted a row-0-only override); fx rules stay per-instance via the wildcard selector;
        this.positiveColorHelper = new ColorHelper(
            this.host.colorPalette,
            { objectName: "waterfallSettings", propertyName: "positiveColor" },
            // v2 (01-17): the helper's no-override fallback is the
            // D-16-resolved positive colour (lime when the swatch is at its
            // shipped default), so the fx ladder stays: rule > swatch > law.
            positiveColor
        );
        wf.negativeColor.selector = dataViewWildcard.createDataViewWildcardSelector(
            dataViewWildcard.DataViewWildcardMatchingOption.InstancesAndTotals
        );
        wf.negativeColor.altConstantSelector = undefined;
        this.negativeColorHelper = new ColorHelper(
            this.host.colorPalette,
            { objectName: "waterfallSettings", propertyName: "negativeColor" },
            negativeColor
        );

        // ─── Conditional formatting (fx) wiring — Bar Value/Data Label
        // Colour (TEXT-02). Same wildcard-selector + altConstantSelector +
        // ColorHelper.getColorForMeasure pattern as Positive Colour above,
        // resolved per-bar against each category's own per-instance object
        // overrides (categoryIndex -1 for total/"Other" bars falls back to
        // the static swatch — no real category to bind a rule against).
        lbl.valueFontColor.selector = dataViewWildcard.createDataViewWildcardSelector(
            dataViewWildcard.DataViewWildcardMatchingOption.InstancesAndTotals
        );
        lbl.valueFontColor.altConstantSelector = undefined; // card-level constant persistence: swatch edits apply to ALL instances + round-trip into the pane (first-instance binding persisted a row-0-only override); fx rules stay per-instance via the wildcard selector;
        this.wcvCache = null;
        this.valueFontColorHelper = new ColorHelper(
            this.host.colorPalette,
            { objectName: "labelSettings", propertyName: "valueFontColor" },
            lbl.valueFontColor.value.value
        );

        // v2 motion gate (§6): columns settle ONCE per data change — a
        // resize/format-pane update re-renders without replaying it.
        const dataSignature = bars.map((b) => `${b.label}:${b.value}`).join("|");
        this.shouldSettle = dataSignature !== this.lastDataSignature;
        this.lastDataSignature = dataSignature;

        const orientation = String(wf.orientation.value?.value || "vertical");
        const noticeHeight = this.unusableCategoryCount > 0 ? 20 : 0;
        if (noticeHeight) {
            const count = this.unusableCategoryCount;
            const notice = this.contentLayer().append("text")
                .classed("wf-unusable-notice", true)
                .attr("x", 8).attr("y", titleH + 14)
                .attr("font-size", "11px")
                .attr("fill", this.isHighContrast ? this.colorPalette.foreground.value : axisLabelColor)
                .text(`${count} ${count === 1 ? "category" : "categories"} omitted - no numeric value; totals are partial`);
            // Fix round 2: inside a padded layer (overflow visible) the notice ends inside the padded box, ellipsised
            // with the full text in its title. Unpadded it is drawn exactly as the certified release draws it.
            if (this.contentG) this.fitText(notice.node() as SVGTextElement, width - 16);
        }

        if (orientation === "horizontal") {
            this.renderHorizontal(bars, width, height, barWidthRatio,
                positiveColor, negativeColor, totalColor,
                showConnectors, connectorColor,
                showValues, valuePosition, fontSize, displayUnits, decimalPlaces,
                customValueColor, showAxisLabels, axisLabelColor, axisLabelFontSize,
                gridlineColor, gridlineWidth, showGridlines, axisLineColor,
                showAxisTitles, xAxisTitle, yAxisTitle, titleH + noticeHeight,
                valueFontFamily, valueWeight, valueStyle, valueDecoration,
                axisLabelFontFamily, axisLabelWeight, axisLabelStyle, axisLabelDecoration);
        } else {
            this.renderVertical(bars, width, height, barWidthRatio,
                positiveColor, negativeColor, totalColor,
                showConnectors, connectorColor,
                showValues, valuePosition, fontSize, displayUnits, decimalPlaces,
                customValueColor, showAxisLabels, axisLabelColor, axisLabelFontSize,
                gridlineColor, gridlineWidth, showGridlines, axisLineColor,
                showAxisTitles, xAxisTitle, yAxisTitle, titleH + noticeHeight,
                valueFontFamily, valueWeight, valueStyle, valueDecoration,
                axisLabelFontFamily, axisLabelWeight, axisLabelStyle, axisLabelDecoration);
        }
        this.prepareBarInteractions();
        this.syncSelection();

        this.eventService.renderingFinished(options);
        } catch (e) {
            this.eventService.renderingFailed(options, String(e));
        }
    }

    private renderVertical(
        bars: WaterfallBar[], width: number, height: number, barWidthRatio: number,
        positiveColor: string, negativeColor: string, totalColor: string,
        showConnectors: boolean, connectorColor: string,
        showValues: boolean, valuePosition: string, fontSize: number,
        displayUnits: string, decimalPlaces: number,
        customValueColor: string, showAxisLabels: boolean, axisLabelColor: string, axisLabelFontSize: number,
        gridlineColor: string, gridlineWidth: number, showGridlines: boolean, axisLineColor: string,
        showAxisTitles: boolean, xAxisTitle: string, yAxisTitle: string, titleH: number,
        valueFontFamily: string, valueWeight: string, valueStyle: string, valueDecoration: string,
        axisLabelFontFamily: string, axisLabelWeight: string, axisLabelStyle: string, axisLabelDecoration: string
    ): void {
        // In vertical mode: X = categories, Y = values
        const axisTitleFontSize = axisLabelFontSize + 2;
        // Reserve: title height + gap from tick row above + bottom canvas pad below
        const AXIS_TITLE_TICK_GAP = 10;
        const AXIS_TITLE_BOTTOM_PAD = 8;
        const AXIS_TITLE_LEFT_GAP = 10;
        const extraBottom = (showAxisTitles && xAxisTitle)
            ? axisTitleFontSize + AXIS_TITLE_TICK_GAP + AXIS_TITLE_BOTTOM_PAD
            : 0;
        const extraLeft = (showAxisTitles && yAxisTitle)
            ? axisTitleFontSize + AXIS_TITLE_LEFT_GAP
            : 0;
        const allVals = bars.flatMap(b => [b.cumStart, b.cumEnd]);
        const yScale = d3Scale.scaleLinear()
            .domain([d3Array.min(allVals) ?? 0, d3Array.max(allVals) ?? 0]).nice();
        const tickWidth = Math.max(0, ...this.tickTexts(yScale.ticks(6), displayUnits, this.axisPlaces()).map(text =>
            this.textWidth(text, axisLabelFontSize, axisLabelFontFamily, axisLabelWeight)));
        const effectiveMargin = {
            top: Math.max(this.margin.top, showValues ? fontSize + 10 : 12) + titleH,
            right: this.margin.right,
            bottom: (showAxisLabels ? axisLabelFontSize * 1.4 + 20 : 12) + extraBottom,
            left: 8 + extraLeft + (showAxisLabels ? tickWidth + 10 : 0)
        };

        const plotWidth = width - effectiveMargin.left - effectiveMargin.right;
        const plotHeight = height - effectiveMargin.top - effectiveMargin.bottom;
        if (plotWidth < 32 || plotHeight < 24) {
            this.renderCompact(width, height);
            return;
        }

        this.chartGroup.attr("transform", `translate(${effectiveMargin.left},${effectiveMargin.top})`);

        // Band positions key off each bar's IDENTITY, never its caption (NEXUS
        // cycle-14 §3). A display label is not unique: an ordinary category may
        // legitimately be called Forecast or Actual, both anchors may be named
        // Total, and two source rows may share a caption. Every one of those
        // collapsed onto a single band — rectangle, connector and label stacked
        // on one coordinate — because the domain was built from labels.
        const xScale = d3Scale.scaleBand<string>()
            .domain(bars.map(b => b.key))
            .range([0, plotWidth])
            .padding(1 - barWidthRatio);

        // AXIS STABILITY: the pad used to be 5% of the CURRENT range, so it grew
        // with the data and pushed .nice() across a rounding boundary mid-render
        // — every bar shifted at once, which reads as a jolt when the values
        // animate. .nice() already rounds the domain outward and supplies the
        // headroom the pad was there for, so the domain now only changes when the
        // data genuinely crosses a round boundary instead of drifting every frame.
        yScale.range([plotHeight, 0]);

        this.drawYAxis(yScale, plotHeight, plotWidth, axisLabelColor, axisLabelFontSize, gridlineColor, gridlineWidth, showGridlines, axisLineColor,
            axisLabelFontFamily, axisLabelWeight, axisLabelStyle, axisLabelDecoration);
        this.drawXAxis(xScale, bars, plotHeight, bars.length, axisLabelColor, axisLabelFontSize, axisLineColor,
            axisLabelFontFamily, axisLabelWeight, axisLabelStyle, axisLabelDecoration);
        if (!showAxisLabels) {
            this.chartGroup.selectAll(".y-tick,.x-label").remove();
        }

        // v2 (01-17): connectors are solid 1.5px hairlines at 55% opacity
        // (board .wconn) — the running level carried between columns.
        if (showConnectors) {
            for (let i = 0; i < bars.length - 1; i++) {
                const cur = bars[i], nxt = bars[i + 1];
                const cy = yScale(cur.cumEnd);
                this.chartGroup.append("line").classed("connector", true)
                    .attr("x1", (xScale(cur.key) ?? 0) + xScale.bandwidth())
                    .attr("y1", cy).attr("x2", xScale(nxt.key) ?? 0).attr("y2", cy)
                    .attr("stroke", connectorColor).attr("stroke-width", 1.5).attr("opacity", 0.55);
            }
        }

        const barGroup = this.chartGroup.selectAll(".wf-bar").data(bars).enter().append("g").classed("wf-bar", true);
        // #819 Neon: the flare rides the GROUP, so the column and the value
        // label sitting on it glow together (a live style — it covers the
        // rects and text appended below).
        barGroup.style("filter", d => this.barGroupGlow(this.resolveBarColor(d, positiveColor, negativeColor, totalColor)) || null);

        // v2 (01-17): columns render the beveled 3-stop gradient (mirrors
        // accentBarGradient) over the direction-law colour, glow on dark,
        // and settle once bottom-up (§6).
        const gradCache = new Map<string, string>();
        const quantised = this.formattingSettings.waterfallCard.quantisedMode.value;
        if (quantised) {
            this.drawQuantisedColumn(barGroup, "v",
                d => xScale(d.key) ?? 0,
                d => yScale(Math.max(d.cumStart, d.cumEnd)),
                () => xScale.bandwidth(),
                d => Math.abs(yScale(d.cumStart) - yScale(d.cumEnd)),
                d => this.resolveBarColor(d, positiveColor, negativeColor, totalColor));
        } else {
            barGroup.append("rect")
                .attr("x", d => xScale(d.key) ?? 0)
                .attr("y", d => yScale(Math.max(d.cumStart, d.cumEnd)))
                .attr("width", xScale.bandwidth())
                .attr("height", d => Math.abs(yScale(d.cumStart) - yScale(d.cumEnd)))
                .attr("fill", d => this.isHighContrast
                    ? this.colorPalette.foreground.value
                    : this.barFillFor(gradCache, this.resolveBarColor(d, positiveColor, negativeColor, totalColor)))
                .attr("rx", 3).attr("ry", 3)
                .style("filter", d => this.glowFor(this.resolveBarColor(d, positiveColor, negativeColor, totalColor)) || null)
                .each((d, i, nodes) => this.settleColumn(nodes[i] as SVGElement, "scaleY"));
        }

        // High contrast overrides for vertical bars and connectors
        if (this.isHighContrast) {
            const hcFg = this.colorPalette.foreground.value;
            barGroup.selectAll("rect").attr("fill", hcFg);
            this.chartGroup.selectAll(".connector").attr("stroke", hcFg);
        }

        if (showValues) {
            this.drawVerticalLabels(barGroup, xScale, yScale,
                positiveColor, negativeColor, totalColor,
                valuePosition, fontSize, displayUnits, decimalPlaces, customValueColor,
                valueFontFamily, valueWeight, valueStyle, valueDecoration);

            // High contrast overrides for value labels
            if (this.isHighContrast) {
                const hcFg = this.colorPalette.foreground.value;
                const hcBg = this.colorPalette.background.value;
                barGroup.select(".bar-label").attr("fill", (d: WaterfallBar) => {
                    const barTop = yScale(Math.max(d.cumStart, d.cumEnd));
                    const barBottom = yScale(Math.min(d.cumStart, d.cumEnd));
                    const pos = this.resolvePosition(valuePosition, barBottom - barTop, fontSize);
                    return pos === "inside" ? hcBg : hcFg;
                });
            }
            const labelWidth = Math.max(0, xScale.step() - 6);
            this.fitValueLabels(barGroup, labelWidth, Number.POSITIVE_INFINITY,
                this.stepDownPlaces(decimalPlaces), (d, places) => this.barLabel(d, displayUnits, places));
            // A backing uses two pixels either side; keep it inside the band pitch.
            this.fitStackedVerticalTotals(barGroup, yScale, Math.max(0, xScale.step() - 4), titleH - effectiveMargin.top,
                valuePosition, fontSize, d => this.barLabel(d, displayUnits, decimalPlaces));
            this.addLabelBackings(barGroup,
                d => this.resolvePosition(valuePosition, Math.abs(yScale(d.cumStart) - yScale(d.cumEnd)), fontSize) === "inside",
                d => this.resolveBarColor(d, positiveColor, negativeColor, totalColor));
        }

        // Axis titles (vertical mode: X = categories, Y = values)
        if (showAxisTitles) {
            const titleColor = this.isHighContrast ? this.colorPalette.foreground.value : axisLabelColor;
            if (xAxisTitle) {
                // The category row and title have separate measured allowances.
                const labelAllowance = showAxisLabels ? axisLabelFontSize * 1.4 + 12 : 0;
                const titleY = plotHeight + labelAllowance + AXIS_TITLE_TICK_GAP + axisTitleFontSize;
                this.chartGroup.append("text")
                    .classed("axis-title x-axis-title", true)
                    .attr("x", plotWidth / 2)
                    .attr("y", titleY)
                    .attr("text-anchor", "middle")
                    .attr("font-size", `${axisTitleFontSize}px`)
                    .attr("font-weight", "600")
                    .attr("fill", titleColor)
                    .attr("font-family", "Segoe UI, Tahoma, Geneva, Verdana, sans-serif")
                    .text(xAxisTitle);
            }
            if (yAxisTitle) {
                // Single transform string ensures translate applied BEFORE rotation
                // (d3 .attr() order is otherwise honoured but separate transform attrs
                // can lose the rotate when written sequentially in some pipelines).
                const titleX = -(effectiveMargin.left - 8 - axisTitleFontSize / 2);
                const titleY = plotHeight / 2;
                this.chartGroup.append("text")
                    .classed("axis-title y-axis-title", true)
                    .attr("transform", `translate(${titleX},${titleY}) rotate(-90)`)
                    .attr("text-anchor", "middle")
                    .attr("dominant-baseline", "middle")
                    .attr("font-size", `${axisTitleFontSize}px`)
                    .attr("font-weight", "600")
                    .attr("fill", titleColor)
                    .attr("font-family", "Segoe UI, Tahoma, Geneva, Verdana, sans-serif")
                    .text(yAxisTitle);
            }
        }
    }

    private renderHorizontal(
        bars: WaterfallBar[], width: number, height: number, barWidthRatio: number,
        positiveColor: string, negativeColor: string, totalColor: string,
        showConnectors: boolean, connectorColor: string,
        showValues: boolean, valuePosition: string, fontSize: number,
        displayUnits: string, decimalPlaces: number,
        customValueColor: string, showAxisLabels: boolean, axisLabelColor: string, axisLabelFontSize: number,
        gridlineColor: string, gridlineWidth: number, showGridlines: boolean, axisLineColor: string,
        showAxisTitles: boolean, xAxisTitle: string, yAxisTitle: string, titleH: number,
        valueFontFamily: string, valueWeight: string, valueStyle: string, valueDecoration: string,
        axisLabelFontFamily: string, axisLabelWeight: string, axisLabelStyle: string, axisLabelDecoration: string
    ): void {
        // Horizontal: categories on Y, values on X
        const axisTitleFontSize = axisLabelFontSize + 2;
        const AXIS_TITLE_TICK_GAP = 10;
        const AXIS_TITLE_BOTTOM_PAD = 8;
        const AXIS_TITLE_LEFT_GAP = 10;
        const extraBottom = (showAxisTitles && xAxisTitle)
            ? axisTitleFontSize + AXIS_TITLE_TICK_GAP + AXIS_TITLE_BOTTOM_PAD
            : 0;
        const extraLeft = (showAxisTitles && yAxisTitle)
            ? axisTitleFontSize + AXIS_TITLE_LEFT_GAP
            : 0;
        const allVals = bars.flatMap(b => [b.cumStart, b.cumEnd]);
        const xScale = d3Scale.scaleLinear()
            .domain([d3Array.min(allVals) ?? 0, d3Array.max(allVals) ?? 0]).nice();
        const categoryWidth = Math.min(width * 0.3, 2 + Math.max(0, ...bars.map(b =>
            this.textWidth(b.label, axisLabelFontSize, axisLabelFontFamily, axisLabelWeight))));
        const tickWidth = Math.max(0, ...this.tickTexts(xScale.ticks(6), displayUnits, this.axisPlaces()).map(text =>
            this.textWidth(text, axisLabelFontSize, axisLabelFontFamily, axisLabelWeight)));
        // Outside value labels: reserve only the width a label actually pushes
        // past the plot, measured against the scale, not the widest label on
        // both sides unconditionally (Neil 2026-09-12: "the axis values
        // shouldn't have so much padding all around them" — a third of the
        // tile was an empty gutter between the categories and the bars).
        const labelW = (b: WaterfallBar) => this.textWidth(this.barLabel(b, displayUnits, decimalPlaces), fontSize, valueFontFamily, valueWeight);
        const baseLeft = 8 + extraLeft + (showAxisLabels ? categoryWidth + 8 : 0);
        const baseRight = Math.max(12, tickWidth / 2 + 8);
        let outsideSpace = 0, rightSpace = 0;
        if (showValues && valuePosition !== "inside") {
            for (let pass = 0; pass < 2; pass++) {
                const pw = width - baseLeft - outsideSpace - baseRight - rightSpace;
                if (pw < 32) break;
                const trial = xScale.copy().range([0, pw]);
                let over = 0, overR = 0;
                for (const b of bars) {
                    const lo = trial(Math.min(b.cumStart, b.cumEnd)), hi = trial(Math.max(b.cumStart, b.cumEnd));
                    if (this.resolvePosition(valuePosition, hi - lo, (labelW(b) + 8) / 1.5) === "inside") continue;
                    if (b.type === "negative") over = Math.max(over, labelW(b) + 4 - lo);
                    else overR = Math.max(overR, hi + 4 + labelW(b) - pw);
                }
                outsideSpace = Math.ceil(over); rightSpace = Math.ceil(overR);
            }
        }
        const hMargin = {
            top: 20 + titleH, right: baseRight + rightSpace,
            bottom: Math.max(24, axisLabelFontSize + 16) + extraBottom,
            left: baseLeft + outsideSpace
        };
        const plotWidth = width - hMargin.left - hMargin.right;
        const plotHeight = height - hMargin.top - hMargin.bottom;
        if (plotWidth < 32 || plotHeight < 24) {
            this.renderCompact(width, height);
            return;
        }

        this.chartGroup.attr("transform", `translate(${hMargin.left},${hMargin.top})`);

        // Y axis = categories (band scale), X axis = values (linear).
        // Keyed by bar identity, not caption — see renderVertical (cycle-14 §3).
        const yScale = d3Scale.scaleBand<string>()
            .domain(bars.map(b => b.key))
            .range([0, plotHeight])
            .padding(1 - barWidthRatio);

        // AXIS STABILITY — see the vertical branch above. The proportional pad
        // grew with the data and tipped .nice() onto a new round number partway
        // through an animated sweep (observed: ~450K -> 500K between frames,
        // shifting every bar at once). .nice() supplies the outward rounding on
        // its own, so the domain now holds until the data crosses a boundary.
        xScale.range([0, plotWidth]);
        const labelPosition = (d: WaterfallBar): string => this.resolvePosition(valuePosition,
            Math.abs(xScale(d.cumEnd) - xScale(d.cumStart)),
            (this.textWidth(this.barLabel(d, displayUnits, decimalPlaces), fontSize, valueFontFamily, valueWeight) + 8) / 1.5);

        // Draw X axis (value axis, bottom)
        const xTicks = xScale.ticks(Math.max(1, Math.min(6, Math.floor(plotWidth / (tickWidth + 12)))));
        if (showGridlines) {
            this.chartGroup.selectAll(".grid-line").data(xTicks).enter()
                .append("line").classed("grid-line", true)
                .attr("x1", d => xScale(d)).attr("y1", 0)
                .attr("x2", d => xScale(d)).attr("y2", plotHeight)
                .attr("stroke", gridlineColor).attr("stroke-width", gridlineWidth);
        }

        if (showAxisLabels) {
            const xTickTexts = this.tickTexts(xTicks, displayUnits, this.axisPlaces());
            this.chartGroup.selectAll(".x-tick").data(xTicks).enter()
                .append("text").classed("x-tick", true)
                .attr("x", d => xScale(d)).attr("y", plotHeight + 14)
                .attr("text-anchor", "middle").attr("font-size", `${axisLabelFontSize}px`)
                .attr("fill", axisLabelColor).attr("font-family", axisLabelFontFamily)
                .style("font-weight", axisLabelWeight)
                .style("font-style", axisLabelStyle)
                .style("text-decoration", axisLabelDecoration)
                .text((_d, i) => xTickTexts[i]);
        }

        // X axis line
        this.chartGroup.append("line").classed("axis-line", true)
            .attr("x1", 0).attr("y1", plotHeight).attr("x2", plotWidth).attr("y2", plotHeight)
            .attr("stroke", axisLineColor).attr("stroke-width", 1);

        // Y axis category labels
        if (showAxisLabels) {
            this.chartGroup.selectAll(".y-label").data(bars).enter()
                .append("text").classed("y-label", true)
                .attr("x", -8 - outsideSpace).attr("y", d => (yScale(d.key) ?? 0) + yScale.bandwidth() / 2)
                .attr("text-anchor", "end").attr("dominant-baseline", "central")
                .attr("font-size", `${axisLabelFontSize}px`).attr("fill", axisLabelColor)
                .attr("font-family", axisLabelFontFamily)
                .style("font-weight", axisLabelWeight)
                .style("font-style", axisLabelStyle)
                .style("text-decoration", axisLabelDecoration)
                .text(d => d.label)
                .each((d, index, nodes) => {
                    const node = nodes[index];
                    const font = Math.min(axisLabelFontSize, (yScale.step() - 2) / 1.3);
                    if (font < 6) node.style.display = "none";
                    else node.setAttribute("font-size", `${font}px`);
                    this.fitText(node, categoryWidth);
                });
        }

        // Y axis line
        this.chartGroup.append("line").classed("axis-line", true)
            .attr("x1", 0).attr("y1", 0).attr("x2", 0).attr("y2", plotHeight)
            .attr("stroke", axisLineColor).attr("stroke-width", 1);

        // Connector lines (horizontal: vertical connectors between bars) —
        // v2 (01-17): solid 1.5px hairlines at 55% opacity (board .wconn).
        if (showConnectors) {
            for (let i = 0; i < bars.length - 1; i++) {
                const cur = bars[i], nxt = bars[i + 1];
                const cx = xScale(cur.cumEnd);
                this.chartGroup.append("line").classed("connector", true)
                    .attr("x1", cx).attr("y1", (yScale(cur.key) ?? 0) + yScale.bandwidth())
                    .attr("x2", cx).attr("y2", yScale(nxt.key) ?? 0)
                    .attr("stroke", connectorColor).attr("stroke-width", 1.5).attr("opacity", 0.55);
            }
        }

        // Bars (horizontal) — v2 (01-17): beveled direction-law gradient +
        // glow on dark + settle once (see renderVertical note).
        const barGroup = this.chartGroup.selectAll(".wf-bar").data(bars).enter().append("g").classed("wf-bar", true);
        // #819 Neon: same group-level flare as the vertical renderer.
        barGroup.style("filter", d => this.barGroupGlow(this.resolveBarColor(d, positiveColor, negativeColor, totalColor)) || null);

        const gradCache = new Map<string, string>();
        const quantisedH = this.formattingSettings.waterfallCard.quantisedMode.value;
        if (quantisedH) {
            this.drawQuantisedColumn(barGroup, "h",
                d => xScale(Math.min(d.cumStart, d.cumEnd)),
                d => yScale(d.key) ?? 0,
                d => Math.abs(xScale(d.cumEnd) - xScale(d.cumStart)),
                () => yScale.bandwidth(),
                d => this.resolveBarColor(d, positiveColor, negativeColor, totalColor));
        } else {
            barGroup.append("rect")
                .attr("x", d => xScale(Math.min(d.cumStart, d.cumEnd)))
                .attr("y", d => yScale(d.key) ?? 0)
                .attr("width", d => Math.abs(xScale(d.cumEnd) - xScale(d.cumStart)))
                .attr("height", yScale.bandwidth())
                .attr("fill", d => this.isHighContrast
                    ? this.colorPalette.foreground.value
                    : this.barFillFor(gradCache, this.resolveBarColor(d, positiveColor, negativeColor, totalColor)))
                .attr("rx", 3).attr("ry", 3)
                .style("filter", d => this.glowFor(this.resolveBarColor(d, positiveColor, negativeColor, totalColor)) || null)
                .each((d, i, nodes) => this.settleColumn(nodes[i] as SVGElement, "scaleX"));
        }

        // High contrast overrides for horizontal bars, connectors, axes, gridlines, and labels
        if (this.isHighContrast) {
            const hcFg = this.colorPalette.foreground.value;
            barGroup.selectAll("rect").attr("fill", hcFg);
            this.chartGroup.selectAll(".connector").attr("stroke", hcFg);
            this.chartGroup.selectAll(".grid-line").attr("stroke", hcFg).attr("opacity", 0.3);
            this.chartGroup.selectAll(".axis-line").attr("stroke", hcFg);
            this.chartGroup.selectAll(".x-tick").attr("fill", hcFg);
            this.chartGroup.selectAll(".y-label").attr("fill", hcFg);
        }

        // Value labels
        if (showValues) {
            barGroup.append("text").classed("bar-label", true)
                .attr("y", d => (yScale(d.key) ?? 0) + yScale.bandwidth() / 2)
                .attr("x", d => {
                    const barLeft = xScale(Math.min(d.cumStart, d.cumEnd));
                    const barRight = xScale(Math.max(d.cumStart, d.cumEnd));
                    const barW = barRight - barLeft;
                    const pos = labelPosition(d);
                    if (pos === "inside") return barLeft + barW / 2;
                    if (d.type === "negative") return barLeft - 4;
                    return barRight + 4;
                })
                .attr("text-anchor", d => {
                    const barLeft = xScale(Math.min(d.cumStart, d.cumEnd));
                    const barRight = xScale(Math.max(d.cumStart, d.cumEnd));
                    const barW = barRight - barLeft;
                    const pos = labelPosition(d);
                    if (pos === "inside") return "middle";
                    return d.type === "negative" ? "end" : "start";
                })
                .attr("dominant-baseline", "central")
                .attr("font-size", `${fontSize}px`)
                .style("font-weight", valueWeight)
                .style("font-style", valueStyle)
                .style("text-decoration", valueDecoration)
                // v2 (01-17): value labels in tabular numerals (board .wvlab).
                .style("font-feature-settings", TABULAR_NUMS)
                .attr("font-family", valueFontFamily)
                .attr("fill", d => {
                    const barLeft = xScale(Math.min(d.cumStart, d.cumEnd));
                    const barRight = xScale(Math.max(d.cumStart, d.cumEnd));
                    const barW = barRight - barLeft;
                    const pos = labelPosition(d);
                    if (pos === "inside") {
                        const c = this.resolveBarColor(d, positiveColor, negativeColor, totalColor);
                        return contrastInk(c, "#000000", "#ffffff");
                    }
                    return this.resolveValueFontColor(d, customValueColor);
                })
                .text(d => this.barLabel(d, displayUnits, decimalPlaces));

            // High contrast overrides for horizontal value labels
            if (this.isHighContrast) {
                const hcFg = this.colorPalette.foreground.value;
                const hcBg = this.colorPalette.background.value;
                barGroup.select(".bar-label").attr("fill", (d: WaterfallBar) => {
                    const barLeft = xScale(Math.min(d.cumStart, d.cumEnd));
                    const barRight = xScale(Math.max(d.cumStart, d.cumEnd));
                    const barW = barRight - barLeft;
                    const pos = labelPosition(d);
                    return pos === "inside" ? hcBg : hcFg;
                });
            }
            this.fitValueLabels(barGroup, Number.POSITIVE_INFINITY, Math.max(0, yScale.step() - 2),
                this.stepDownPlaces(decimalPlaces), (d, places) => this.barLabel(d, displayUnits, places));
            this.addLabelBackings(barGroup,
                d => labelPosition(d) === "inside",
                d => this.resolveBarColor(d, positiveColor, negativeColor, totalColor));
        }

        // Axis titles (horizontal mode: X = values, Y = categories)
        if (showAxisTitles) {
            const titleColor = this.isHighContrast ? this.colorPalette.foreground.value : axisLabelColor;
            if (xAxisTitle) {
                const titleY = plotHeight + axisLabelFontSize + AXIS_TITLE_TICK_GAP + axisTitleFontSize;
                this.chartGroup.append("text")
                    .classed("axis-title x-axis-title", true)
                    .attr("x", plotWidth / 2)
                    .attr("y", titleY)
                    .attr("text-anchor", "middle")
                    .attr("font-size", `${axisTitleFontSize}px`)
                    .attr("font-weight", "600")
                    .attr("fill", titleColor)
                    .attr("font-family", "Segoe UI, Tahoma, Geneva, Verdana, sans-serif")
                    .text(xAxisTitle);
            }
            if (yAxisTitle) {
                const titleX = -(hMargin.left - 8 - axisTitleFontSize / 2);
                const titleY = plotHeight / 2;
                this.chartGroup.append("text")
                    .classed("axis-title y-axis-title", true)
                    .attr("transform", `translate(${titleX},${titleY}) rotate(-90)`)
                    .attr("text-anchor", "middle")
                    .attr("dominant-baseline", "middle")
                    .attr("font-size", `${axisTitleFontSize}px`)
                    .attr("font-weight", "600")
                    .attr("fill", titleColor)
                    .attr("font-family", "Segoe UI, Tahoma, Geneva, Verdana, sans-serif")
                    .text(yAxisTitle);
            }
        }
    }

    private drawVerticalLabels(
        barGroup: d3Selection.Selection<SVGGElement, WaterfallBar, SVGGElement, unknown>,
        xScale: d3Scale.ScaleBand<string>,
        yScale: d3Scale.ScaleLinear<number, number>,
        positiveColor: string, negativeColor: string, totalColor: string,
        valuePosition: string, fontSize: number, displayUnits: string, decimalPlaces: number,
        customValueColor: string,
        valueFontFamily: string, valueWeight: string, valueStyle: string, valueDecoration: string
    ): void {
        barGroup.append("text")
            .classed("bar-label", true)
            .attr("x", d => (xScale(d.key) ?? 0) + xScale.bandwidth() / 2)
            .attr("y", d => {
                const barTop = yScale(Math.max(d.cumStart, d.cumEnd));
                const barBottom = yScale(Math.min(d.cumStart, d.cumEnd));
                const barHeight = barBottom - barTop;
                const pos = this.resolvePosition(valuePosition, barHeight, fontSize);
                if (pos === "inside") return barTop + barHeight / 2;
                if (d.type === "negative") return barBottom + fontSize + 2;
                return barTop - 4;
            })
            .attr("text-anchor", "middle")
            .attr("dominant-baseline", d => {
                const barTop = yScale(Math.max(d.cumStart, d.cumEnd));
                const barBottom = yScale(Math.min(d.cumStart, d.cumEnd));
                const pos = this.resolvePosition(valuePosition, barBottom - barTop, fontSize);
                return pos === "inside" ? "central" : "auto";
            })
            .attr("font-size", `${fontSize}px`)
            .attr("fill", d => {
                const barTop = yScale(Math.max(d.cumStart, d.cumEnd));
                const barBottom = yScale(Math.min(d.cumStart, d.cumEnd));
                const pos = this.resolvePosition(valuePosition, barBottom - barTop, fontSize);
                if (pos === "inside") {
                    const c = this.resolveBarColor(d, positiveColor, negativeColor, totalColor);
                    return contrastInk(c, "#000000", "#ffffff");
                }
                return this.resolveValueFontColor(d, customValueColor);
            })
            .style("font-weight", valueWeight)
            .style("font-style", valueStyle)
            .style("text-decoration", valueDecoration)
            // v2 (01-17): value labels in tabular numerals (board .wvlab).
            .style("font-feature-settings", TABULAR_NUMS)
            .attr("font-family", valueFontFamily)
            .text(d => this.barLabel(d, displayUnits, decimalPlaces));
    }

    private barLabel(d: WaterfallBar, units: string, decimals: number): string {
        const glyph = this.hc.active && d.type !== "total"
            ? statusGlyph(d.type === "positive" ? "up" : "down") + " " : "";
        // In-plot text: the compact form under display units, with enough digits to be honest (fix round 1).
        const body = this.formatMeasure(d.value, units, decimals, formatModelNumber,
            { compact: true, extra: this.labelExtraDigits(d.value, units, decimals) });
        // A format that prints its own sign ("+0.0%;-0.0%") already led with "+": one sign only ("+7.0%", never
        // "++7.0%"; fix round 1, the KPI Wall trap).
        const prefix = d.type !== "total" && d.value > 0 && body.charAt(0) !== "+" ? "+" : "";
        return glyph + prefix + body
            + (d.key === "#end" && this.unusableCategoryCount ? " (partial)" : "");
    }

    /**
     * Label text for a measure value (NEXUS cycle-14 §6).
     *
     * The old path was `toFixed` plus hand-rolled K/M/B suffixes, which never
     * looked at the model at all: a measure formatted `0.0%` printed 0.5 instead
     * of 50%, `$#,##0.00` lost its currency symbol, and no label ever used the
     * host locale's separators. Those are the measure's SEMANTICS, and dropping
     * them turns a currency bridge into a bare number.
     *
     * Division of responsibility:
     *   - model format string -> units (currency symbol, percentage) + digits
     *     when the report has not said otherwise, via the shared formatter;
     *   - host locale          -> grouping and decimal separators;
     *   - Display Units        -> which magnitude the mantissa is printed at;
     *   - Decimal Places       -> precision, always. It is a shipped control
     *     whose default is 0, so the format's own fraction section must not
     *     silently re-precision an existing report.
     */
    /** `fmt` is the shared formatModelNumber everywhere except the Small multiples cache (smFmt), which passes
     *  its cached-formatter equivalent; the single chart always uses the default. */
    private formatMeasure(value: number, units: string, decimals: number, fmt: typeof formatModelNumber = formatModelNumber,
        opts: { compact?: boolean; extra?: number } = {}): string {
        // A null/non-finite reading is a gap, never a number (class 3).
        if (value === null || value === undefined || !isFinite(value)) return "—";
        // Even an unformatted measure must use the host's separators and the
        // explicit precision control, rather than falling back to toFixed().
        const format = this.modelFormat || "0";
        const extra = Math.max(0, opts.extra || 0);
        if (format.indexOf("%") >= 0) {
            // Power BI stores a percentage as its decimal fraction, so the ×100
            // is a unit conversion, not a display unit — a percentage is never
            // abbreviated on top of it. The model format's own sections are kept
            // (`0.00%;(0.00%)` must print "(10.00%)"), with Decimal Places written
            // into each — rebuilding a bare `0.00%` here discarded the negative
            // section (NEXUS re-review 2026-09-13 W1).
            return fmt(value, Visual.withDecimals(format, decimals, extra), this.hostLocale);
        }
        const { divisor, suffix } = unitScale(value, units);
        const sectioned = Visual.withDecimals(format, decimals, extra);
        // Under display units the shared formatter scales and places the unit (owner rulings 2026-11-22): a currency
        // format prints 2 decimals there (tooltips, accessible names) and, for text inside the plot (`compact`: axis
        // ticks, bar labels), drops trailing fraction zeros ("$12.50K" / "$12.5K"); the format's own unit is dropped.
        const scaled = divisor !== 1 || suffix !== "";
        const print = (n: number): string => !scaled ? fmt(n, sectioned, this.hostLocale)
            : opts.compact ? formatModelNumberInUnitsCompact(n, sectioned, divisor, suffix, this.hostLocale)
                : formatModelNumberInUnits(n, sectioned, divisor, suffix, this.hostLocale);
        // A multi-section format (`#,0.00;(#,0.00)`) owns its own negative
        // rendering — the shared formatter routes a negative to its section,
        // so accounting parentheses come out of it and no sign is added here
        // (astra 14 §6: this path printed "-100.00" for "(100.00)").
        if (value < 0 && numericSections(sectioned).length > 1) {
            return print(value);
        }
        // The sign leads the whole figure, including the currency symbol: the
        // shared formatter prefixes the symbol to whatever the locale printed,
        // which reads "$-10.00". Print the magnitude and carry the sign here.
        // The digit test keeps a value that rounds away to nothing from
        // acquiring a "-0" (same guard the sibling visuals use).
        const body = print(Math.abs(value));
        return `${value < 0 && /[1-9]/.test(body) ? "-" : ""}${body}`;
    }

    /** Fix round 1 (owner Desktop report 2026-11-22, certified bug): value-axis tick texts at the least precision at
     *  which no two adjacent ticks read alike ("0 · 500 · 1K · 1.5K · 2K", never "1K · 2K · 2K"). Decimal Places stays
     *  the floor; each raise adds one optional digit (`#`), so a tick that is whole at the coarser step keeps its short
     *  text ("2K", not "2.0K"). Every axis text, and the widths measured for it, comes from here. */
    private tickTexts(ticks: number[], units: string, decimals: number): string[] {
        let texts: string[] = [];
        for (let extra = 0; extra <= Visual.MAX_EXTRA_DIGITS; extra++) {
            texts = ticks.map(v => this.formatMeasure(v, units, decimals, formatModelNumber, { compact: true, extra }));
            if (texts.every((t, i) => i === 0 || t !== texts[i - 1])) break;
        }
        return texts;
    }

    /** Fix round 1 follow-up (coordinator ruling 2, certified bug): the single chart's tooltip and accessible-name
     *  text for a value. Never coarser than its bar label: under K/M/B it takes the label's significant-digit rule
     *  (at least 3 significant digits, never fewer decimals than Decimal Places), printed in the full form, so a
     *  currency format keeps its 2 decimals ("Actual=1.76K", was "Actual=2K"; "$12.50K" unchanged). */
    private valueText(value: number): string {
        const units = this.currentDisplayUnits, decimals = this.currentDecimalPlaces;
        return this.formatMeasure(value, units, decimals, formatModelNumber, { extra: this.labelExtraDigits(value, units, decimals) });
    }

    /** Most optional digits a tick or bar label is raised by (fix round 1). */
    private static readonly MAX_EXTRA_DIGITS = 6;

    /** Fix round 1 (certified bug): under K/M/B a bar label carries at least three significant digits, so it never
     *  rounds a value to a misleading one (2,460 reads "2.46K", never "2K"; 12,345 "12.3K"; 123,456 "123K"). The
     *  raise is optional digits (`#`) after the Decimal Places floor, so a whole value keeps its short text (1,000
     *  reads "1K"). Without a display unit, and for a percentage, the label is the configured precision as before. */
    private labelExtraDigits(value: number, units: string, decimals: number): number {
        if ((this.modelFormat || "").indexOf("%") >= 0 || !isFinite(value) || value === 0) return 0;
        const { divisor } = unitScale(value, units);
        if (divisor === 1) return 0;
        const needed = Math.max(0, 2 - Math.floor(Math.log10(Math.abs(value) / divisor)));
        return Math.min(Visual.MAX_EXTRA_DIGITS, Math.max(0, needed - Math.max(0, decimals)));
    }

    /** The report's explicit Decimal Places written into the model format's own
     *  fraction section, so the format's currency and grouping tokens survive
     *  the precision override instead of being parsed out and rebuilt here.
     *  Applied to EVERY `;` section, else `#,0.00;(#,0.00)` at 0 decimals
     *  became `#,0;(#,0.00)` — the negative section kept its own precision. */
    private static withDecimals(format: string, decimals: number, optionalDigits = 0): string {
        // `optionalDigits` (fix round 1) adds `#` places after the required ones: printed only when nonzero.
        const places = Math.max(0, decimals);
        const fraction = places + optionalDigits > 0 ? "." + "0".repeat(places) + "#".repeat(optionalDigits) : "";
        return numericSections(format)
            .map((s) => /\.[0#]+/.test(s) ? s.replace(/\.[0#]+/, fraction) : s.replace(/([0#])(?![\s\S]*[0#])/, `$1${fraction}`))
            .join(";");
    }

    /** Resolve "auto" position: inside if bar is tall enough, otherwise outside */
    private resolvePosition(position: string, barHeight: number, fontSize: number): string {
        if (barHeight <= 0) return "outside";
        if (position === "inside") return "inside";
        if (position === "outside") return "outside";
        // auto: inside if bar is at least 1.5x font height
        return barHeight >= fontSize * 1.5 ? "inside" : "outside";
    }

    /** Draw Y axis with gridlines */
    private drawYAxis(
        yScale: d3Scale.ScaleLinear<number, number>, plotHeight: number, plotWidth: number,
        axisLabelColor: string, axisLabelFontSize: number,
        gridlineColor: string, gridlineWidth: number, showGridlines: boolean, axisLineColor: string,
        axisLabelFontFamily: string, axisLabelWeight: string, axisLabelStyle: string, axisLabelDecoration: string
    ): void {
        const ticks = yScale.ticks(Math.max(1, Math.min(6, Math.floor(plotHeight / (axisLabelFontSize + 8)))));
        const tickTexts = this.tickTexts(ticks, this.currentDisplayUnits, this.axisPlaces());

        // Gridlines
        if (showGridlines) {
            this.chartGroup.selectAll(".grid-line")
                .data(ticks)
                .enter()
                .append("line")
                .classed("grid-line", true)
                .attr("x1", 0)
                .attr("y1", d => yScale(d))
                .attr("x2", plotWidth)
                .attr("y2", d => yScale(d))
                .attr("stroke", gridlineColor)
                .attr("stroke-width", gridlineWidth);
        }

        // Tick labels
        this.chartGroup.selectAll(".y-tick")
            .data(ticks)
            .enter()
            .append("text")
            .classed("y-tick", true)
            .attr("x", -8)
            .attr("y", d => yScale(d))
            .attr("text-anchor", "end")
            .attr("dominant-baseline", "central")
            .attr("font-size", `${axisLabelFontSize}px`)
            .attr("fill", axisLabelColor)
            .attr("font-family", axisLabelFontFamily)
            .style("font-weight", axisLabelWeight)
            .style("font-style", axisLabelStyle)
            .style("text-decoration", axisLabelDecoration)
            // drawYAxis doesn't receive the format settings; use the resolved cache (set in update)
            .text((_d, i) => tickTexts[i]);

        // Axis line
        this.chartGroup.append("line").classed("axis-line", true)
            .attr("x1", 0).attr("y1", 0)
            .attr("x2", 0).attr("y2", plotHeight)
            .attr("stroke", axisLineColor)
            .attr("stroke-width", 1);

        // High contrast overrides for Y axis
        if (this.isHighContrast) {
            const hcFg = this.colorPalette.foreground.value;
            this.chartGroup.selectAll(".grid-line").attr("stroke", hcFg).attr("opacity", 0.3);
            this.chartGroup.selectAll(".y-tick").attr("fill", hcFg);
            this.chartGroup.selectAll(".axis-line").attr("stroke", hcFg);
        }
    }

    /** Draw X axis with category labels */
    private drawXAxis(
        xScale: d3Scale.ScaleBand<string>, bars: WaterfallBar[], plotHeight: number, barCount: number,
        axisLabelColor: string, axisLabelFontSize: number, axisLineColor: string,
        axisLabelFontFamily: string, axisLabelWeight: string, axisLabelStyle: string, axisLabelDecoration: string
    ): void {
        // Position by key and fit the caption to the available category pitch.

        // Axis line
        this.chartGroup.append("line").classed("axis-line", true)
            .attr("x1", 0).attr("y1", plotHeight)
            .attr("x2", xScale.range()[1]).attr("y2", plotHeight)
            .attr("stroke", axisLineColor)
            .attr("stroke-width", 1);

        // Labels
        this.chartGroup.selectAll(".x-label")
            .data(bars)
            .enter()
            .append("text")
            .classed("x-label", true)
            .attr("x", d => (xScale(d.key) ?? 0) + xScale.bandwidth() / 2)
            .attr("y", plotHeight + 12)
            .attr("text-anchor", "middle")
            .attr("dominant-baseline", "hanging")
            .attr("font-size", `${axisLabelFontSize}px`)
            .attr("fill", axisLabelColor)
            .attr("font-family", axisLabelFontFamily)
            .style("font-weight", axisLabelWeight)
            .style("font-style", axisLabelStyle)
            .style("text-decoration", axisLabelDecoration)
            .text(d => d.label)
            .each((d, index, nodes) => this.fitText(nodes[index], Math.max(0, xScale.step() - 6)));

        // High contrast overrides for X axis
        if (this.isHighContrast) {
            const hcFg = this.colorPalette.foreground.value;
            this.chartGroup.selectAll(".x-label").attr("fill", hcFg);
            this.chartGroup.selectAll(".axis-line").attr("stroke", hcFg);
        }
    }

    // ─── Small multiples (card #1137) ──────────────────────────────

    /** True when an event comes from the Small multiples layer (the legacy listeners stand aside). */
    private inSmallMultiples(e: Event): boolean {
        return !!this.smRoot && this.smRoot.contains(e.target as Node);
    }

    private smText(key: string, fallback: string): string {
        return this.localizationManager.getDisplayName(key) || fallback;
    }

    /** A localised template with {0}, {1}, ... placeholders, filled in ONE pass by a function replacer, so a
     *  value containing "$&" or "{1}" (a panel name, say) is inserted literally and never re-substituted. */
    private smFill(key: string, fallback: string, ...args: (string | number)[]): string {
        return this.smText(key, fallback).replace(/\{(\d)\}/g, (whole: string, i: string) => +i < args.length ? String(args[+i]) : whole);
    }

    private isEditMode(options: VisualUpdateOptions): boolean {
        return options.viewMode === powerbi.ViewMode.Edit || options.viewMode === powerbi.ViewMode.InFocusEdit;
    }

    /**
     * Decide the path. Returns false (single chart) whenever no Panel field is bound, whether the mode is on
     * or off. Otherwise this draws either a stated configuration state or the panels and returns true;
     * the caller fires the one renderingFinished, and an exception reaches update()'s catch.
     */
    private dispatchSmallMultiples(options: VisualUpdateOptions, dataView: DataView | undefined,
        width: number, height: number, box: Record<PadSide, number>): boolean {
        const sm = this.formattingSettings.smallMultiplesCard;
        // A persisted non-boolean (e.g. "bogus") is truthy; only a real `true` turns the mode on.
        const enabled = sm.enabled.value === true;
        const categories = dataView?.categorical?.categories || [];
        const panelCol = categories.find(c => !!c.source?.roles?.["panel"]) || null;
        // No Panel field bound: the single chart, exactly as with the toggle off (fix round 2 ruling). The toggle's
        // pane description says the mode needs a Panel field.
        if (!panelCol) {
            this.removeSmRoot();
            return false;
        }
        const root = this.ensureSmRoot(width, height, box);
        this.smModel = null;
        this.smIds.clear();
        this.smCatCol = null;
        this.smPanelCol = null;
        const edit = this.isEditMode(options);
        const family = "Segoe UI, Tahoma, Geneva, Verdana, sans-serif";
        const ink = this.isHighContrast ? this.colorPalette.foreground.value : this.surfaceInk;
        const muted = this.isHighContrast ? this.colorPalette.foreground.value : mutedInk(this.surfaceInk, this.surfaceHex);
        const state = (message: string, hint: string | null) => renderConfigState(root, message, edit ? hint : null, family, ink, muted);
        if (!enabled) {
            state(this.smText("SM_State_PanelOff", "Small multiples are turned off, so the Panel field is not drawn."),
                this.smText("SM_Hint_PanelOff", "Turn on Small multiples in the format pane to draw one bridge per Panel value, or remove the Panel field."));
            return true;
        }
        const catCol = categories.find(c => !!c.source?.roles?.["category"]) || null;
        let startCol: powerbi.DataViewValueColumn | null = null;
        let varianceCol: powerbi.DataViewValueColumn | null = null;
        for (const col of dataView?.categorical?.values || []) {
            const roles = col.source.roles;
            if (roles && roles["startValue"]) startCol = col;
            if (roles && roles["variance"]) varianceCol = col;
        }
        if (!catCol || !varianceCol || !catCol.values.length || !panelCol.values.length) {
            state(this.localizationManager.getDisplayName("Empty_Title")
                || "Add Category, Start Value, and Variance fields to build the waterfall.", null);
            return true;
        }
        this.renderSmallMultiples(root, options, catCol, panelCol, startCol, varianceCol,
            Math.max(0, width - box.left - box.right), Math.max(0, height - box.top - box.bottom));
        return true;
    }

    private ensureSmRoot(width: number, height: number, box: Record<PadSide, number>): HTMLDivElement {
        if (!this.smRoot) {
            const root = document.createElement("div");
            root.className = "wf-sm";
            this.target.insertBefore(root, (this.svg.node() as SVGSVGElement).nextSibling);
            this.smRoot = root;
            this.attachSmListeners(root);
        }
        const root = this.smRoot;
        // The marks a shown tooltip describes are about to go: dismiss it with them.
        this.smHideTip();
        while (root.firstChild) root.removeChild(root.firstChild);
        root.style.left = `${box.left}px`;
        root.style.top = `${box.top}px`;
        // Content padding: a saved padding replaces the layer's own (style/visual.less .wf-sm: 6px 8px 8px, the
        // defaults); none saved leaves the stylesheet's, so the layer's DOM is the pre-padding DOM.
        const pad = this.lastPadding;
        root.style.padding = pad.saved ? `${pad.top}px ${pad.right}px ${pad.bottom}px ${pad.left}px` : "";
        root.style.width = `${Math.max(0, width - box.left - box.right)}px`;
        root.style.height = `${Math.max(0, height - box.top - box.bottom)}px`;
        return root;
    }

    private removeSmRoot(): void {
        if (!this.smRoot) return;
        this.smRemoveListeners.forEach(remove => remove());
        this.smRemoveListeners = [];
        this.smHideTip();
        this.smRoot.remove();
        this.smRoot = null;
        this.smModel = null;
        this.smIds.clear();
        this.smCatCol = null;
        this.smPanelCol = null;
    }

    private renderSmallMultiples(root: HTMLDivElement, options: VisualUpdateOptions,
        catCol: powerbi.DataViewCategoryColumn, panelCol: powerbi.DataViewCategoryColumn,
        startCol: powerbi.DataViewValueColumn | null, varianceCol: powerbi.DataViewValueColumn,
        width: number, height: number): void {
        this.smCatCol = catCol;
        this.smPanelCol = panelCol;
        this.modelFormat = (varianceCol.source.format || (startCol && startCol.source.format)) || null;
        this.hostLocale = this.host.locale || undefined;

        const wf = this.formattingSettings.waterfallCard;
        const sort = this.formattingSettings.sortCard;
        const lbl = this.formattingSettings.labelCard;
        const ax = this.formattingSettings.axisCard;
        const sm = this.formattingSettings.smallMultiplesCard;
        const codex = this.inkCodex || this.codex;   // ink and chrome guards (Show Background off: the page's)

        // The single chart's colour resolution, repeated for this path (it never shares state with it).
        const positiveColor = wf.positiveColor.value.value !== POSITIVE_COLOR_DEFAULT ? wf.positiveColor.value.value : this.pageMark(directionColor(1, this.theme));
        const negativeColor = wf.negativeColor.value.value !== NEGATIVE_COLOR_DEFAULT ? wf.negativeColor.value.value : this.pageMark(directionColor(-1, this.theme));
        const totalColor = wf.totalColor.value.value !== TOTAL_COLOR_DEFAULT ? wf.totalColor.value.value : this.pageMark(accentToken(this.theme));
        const setConnector = wf.connectorColor.value.value;
        const connectorDefault = surfaceTokens(this.inkTheme).muted;
        const connectorColor = setConnector === CONNECTOR_COLOR_DEFAULT
            ? this.pageChrome(connectorDefault)
            : this.guardChrome(setConnector, connectorDefault, codex, false);
        const displayUnits = String(lbl.displayUnits.value?.value || "auto");
        const decimalPlaces = this.placesInForce();
        this.currentDisplayUnits = displayUnits;
        this.currentDecimalPlaces = decimalPlaces;
        this.smFormatAt = (v: number, compact: boolean) => this.smFmt(v, displayUnits, decimalPlaces, compact);

        const hc = this.isHighContrast;
        const hcFg = this.colorPalette.foreground.value;
        const hcBg = this.colorPalette.background.value;
        const surface = this.surfaceHex;
        const palette: SmPalette = {
            positive: positiveColor, negative: negativeColor, total: totalColor, connector: connectorColor,
            text: this.surfaceInk, muted: mutedInk(this.surfaceInk, surface), baseline: this.surfaceInk,
            track: surfaceTokens(this.inkTheme).track, surface, hc, hcFg, hcBg,
            // Fix round 2: the zero axis is chrome (>= 1.3:1 on the surface) and Bars against baseline's earlier
            // levels are graphics (>= 3:1), with the fill shown or not (the track token and a 55 % soften did not).
            axis: this.reachOnSurface(surfaceTokens(this.inkTheme).track, 1.3),
            driver: this.reachOnSurface(mix(mutedInk(this.surfaceInk, surface), surface, 0.55), 3),
            stepColor: (kind, rowIndex) => {
                const base = kind === "positive" ? positiveColor : negativeColor;
                const instance = rowIndex >= 0 ? catCol.objects?.[rowIndex] : undefined;
                const rule = instance && dataViewObjects.getFillColor(instance, {
                    objectName: "waterfallSettings", propertyName: kind === "positive" ? "positiveColor" : "negativeColor"
                });
                return rule || base;
            },
            soften: (hex: string) => mix(hex, surface, 0.55),
            // Step value labels ride the single chart's direction law (its own resolver, with the
            // pane's value colour winning); anchors keep the theme ink.
            valueInk: (kind) => this.resolveValueFontColor({ key: "", label: "", value: 0, cumStart: 0, cumEnd: 0,
                type: kind, selectionId: null, categoryIndex: -1 }, lbl.valueFontColor.value.value),
            gridline: ax.showGridlines.value ? (ax.gridlineColor.value.value === "#e8e2d3"
                ? this.pageChrome(this.inkTheme === "dark" ? "rgba(143,138,184,0.28)" : codex.mode !== "auto" ? surfaceTokens("light").track : "#e8e2d3")
                : this.guardChrome(ax.gridlineColor.value.value, this.inkTheme === "dark" ? "rgba(143,138,184,0.28)" : "#e8e2d3", codex, false)) : null,
            gridlineWidth: Math.max(0.1, ax.gridlineWidth.value),
            // Show Background off only: the panel net figure is text on the bare page, so it takes the direction
            // ladder the value labels use (>= 4.5:1). Absent with the fill shown: the renderer keeps the bar colour.
            // Under a forced mode a report-set Increase / Decrease colour is exempt from that ladder, as every other
            // guarded colour is (fix round 9 V4: the colour the author set is drawn verbatim).
            // desk15 (ruling 2026-11-24): the net figure is TEXT painted in the bar colour (a mark and text colour). Under
            // a forced mode a report-set Increase / Decrease colour stays on the bar as set, and the figure's text keeps
            // its hue at a lightness that reads (>= 4.5:1; a near-neutral colour takes the mode's ink): netTextInk.
            netInk: this.bgOff || (!hc && this.forcedMode(this.codex)) ? (sign: 1 | -1) => {
                const set = sign > 0 ? wf.positiveColor.value.value !== POSITIVE_COLOR_DEFAULT : wf.negativeColor.value.value !== NEGATIVE_COLOR_DEFAULT;
                const c = sign > 0 ? positiveColor : negativeColor;
                if (set && this.codex && this.forcedMode(this.codex)) return this.netTextInk(c, this.codex, surface);
                return this.bgOff ? this.pageDirectionInk(c) : c;
            } : undefined,
        };
        const fontSize = clamp(lbl.fontSize.value || 11, 6, 30);
        const fonts = {
            family: lbl.fontFamily.value || "Segoe UI, Tahoma, Geneva, Verdana, sans-serif",
            titleSize: Math.min(30, fontSize + 1),
            valueSize: fontSize,
            valueWeight: lbl.bold.value ? "700" : "400",
            axisSize: clamp(ax.axisLabelFontSize.value || 10, 6, 30),
        };

        const settings = resolveSmSettings({
            style: sm.style.value?.value, columns: sm.columns.value, maxPanels: sm.maxPanels.value,
            independentScales: sm.independentScales.value, panelSort: sm.panelSort.value?.value,
            panelOverflow: sm.panelOverflow.value?.value, maxCategories: sort.maxCategories.value,
        });
        const blank = this.smText("SM_Blank", "(Blank)");
        const otherLabel = this.localizationManager.getDisplayName("Overflow_Other") || "Other";
        const input: PanelInput = {
            categoryValues: catCol.values as unknown[],
            panelValues: panelCol.values as unknown[],
            startValues: startCol ? startCol.values as unknown[] : null,
            varianceValues: varianceCol.values as unknown[],
            blankLabel: blank,
            otherLabel,
            startLabel: wf.startLabel.value || "Forecast",
            endLabel: wf.endLabel.value || "Actual",
        };
        const model = buildMultiples(input, settings);
        this.smModel = model;
        // The units the grid's in-panel text prints in (None when Auto had to give up abbreviating, below).
        let gridUnits = displayUnits;
        // Auto display units abbreviate per value: 1,200 and 1,297 both print "1K", which would state a
        // panel's opening and closing as equal while its change reads +97. Panel headers must not do
        // that, so under Auto the precision rises (up to 2 places) until every panel's endpoints read
        // apart, and units drop to None if that is still not enough. An explicit unit is never changed.
        if (displayUnits === "auto") {
            // Only abbreviated values (K/M/B) carry extra places; 900 stays "900".
            const withPlaces = (places: number) => (v: number, compact = false) =>
                this.smFmt(v, "auto", unitScale(v, "auto").divisor > 1 ? places : decimalPlaces, compact);
            // Decided on the full form; the compact form only drops trailing zeros, so it never merges two readings.
            const lies = (fmt: (v: number) => string) => model.panels.some(p => p.status === "ok" && p.net !== 0
                && fmt(p.opening) === fmt(p.closing));
            let places = decimalPlaces;
            while (lies(withPlaces(places)) && places < Math.min(6, decimalPlaces + 2)) places++;
            const raised = withPlaces(places);
            if (lies(raised)) { this.smFormatAt = (v: number, compact: boolean) => this.smFmt(v, "none", decimalPlaces, compact); gridUnits = "none"; }
            else if (places !== decimalPlaces) this.smFormatAt = raised;
        }
        const format = this.smFormat;
        // desk4 (certified bug, owner shot 400x250 on 1a38abb): a step label that does not fit at the format's decimals
        // steps down a decimal at a time to 0 before it is dropped (the renderer picks one precision per grid). Only for
        // the format's own places: a saved Decimal Places is the author's choice and is never stepped down.
        const stepFormats = this.savedDecimalPlaces === null
            ? Array.from({ length: decimalPlaces }, (_, k) => decimalPlaces - 1 - k)
                .map(places => (v: number) => this.smFmt(v, gridUnits, places, true))
            : [];

        const edit = this.isEditMode(options);
        const notices: string[] = [];
        const hintNotices: string[] = [];
        // Quiet footer: the default-state key lines (the top line is for warnings).
        const keyLines: string[] = [];
        this.hostTruncated = !!options.dataViews?.[0]?.metadata?.segment;
        if (this.hostTruncated) {
            notices.push(this.smText("Segment_Notice_Panels", "Partial data: more rows exist than this visual received, so panel totals cover only the rows received."));
        }
        if (model.panels.length > 1) {
            if (settings.independentScales) {
                notices.push(this.smText("SM_Note_Independent", "Independent scales: each panel has its own scale, so compare shapes, not bar lengths."));
            } else {
                // A panel drawn on its own scale (the aggregate Other) is excluded by name.
                keyLines.push(model.panels.some(p => p.isOther && p.status === "ok")
                    ? this.smFill("SM_Note_Shared_Except", "Shared scale: bar lengths are comparable across panels, except panels marked \"{0}\".",
                        this.smText("SM_Own_Scale", "own scale"))
                    : this.smText("SM_Note_Shared", "Shared scale: bar lengths are comparable across panels."));
            }
        }
        if (settings.style === "baselineBars") {
            // High contrast has one ink, so the key names the shapes instead of a colour.
            keyLines.unshift(hc
                ? this.smText("SM_Key_Baseline_HC", "Bars show the running level after each driver; the dashed line is the opening. The solid bar is the closing; hatched bars are below the opening.")
                : this.smText("SM_Key_Baseline", "Bars show the running level after each driver; the line is the opening. The last bar is the closing, coloured by its direction from the opening."));
        }
        if (model.omittedPanels > 0) {
            notices.push(this.smFill("SM_Note_NotShown", "{0} of {1} panels not shown (Max panels {2}).", model.omittedPanels, model.totalPanels, settings.maxPanels));
            if (edit) {
                const hint = this.smText("SM_Hint_Overflow", "Raise Max panels in the format pane, or sum the rest into Other when the values add up.");
                notices.push(hint);
                hintNotices.push(hint);
            }
        }
        if (model.summedPanels > 0) {
            // "Summed" only when Other is drawn as a sum; a "Not summed" or too-large Other must not be
            // contradicted by the notice above it.
            const n = model.summedPanels;
            const summed = model.panels.some(p => p.isOther && p.status === "ok");
            notices.push(summed
                ? (n === 1 ? this.smText("SM_Note_Summed_One", "1 panel summed into Other (additive values).")
                    : this.smFill("SM_Note_Summed", "{0} panels summed into Other (additive values).", n))
                : (n === 1 ? this.smText("SM_Note_NotSummed_One", "1 panel over the limit could not be summed (see Other).")
                    : this.smFill("SM_Note_NotSummed", "{0} panels over the limit could not be summed (see Other).", n)));
        }
        if (model.unusableRows > 0) {
            const n = model.unusableRows;
            notices.push(n === 1 ? this.smText("SM_Note_Omitted_One", "1 row omitted: no numeric value, so totals are partial.")
                : this.smFill("SM_Note_Omitted", "{0} rows omitted: no numeric value, so totals are partial.", n));
        }

        const allow = this.host.allowInteractions !== false;
        const otherPanel = (n: number) => this.smFill("SM_Other_Panels", "{0} ({1} panels)", otherLabel, n);
        const kinds: Record<PanelValueKind, string> = {
            number: this.smText("SM_Kind_Number", "(number)"), text: this.smText("SM_Kind_Text", "(text)"),
            boolean: this.smText("SM_Kind_Boolean", "(true/false)"), date: this.smText("SM_Kind_Date", "(date)"),
            other: this.smText("SM_Kind_Other", "(value)"),
        };
        const names = panelDisplayNames(model.panels, blank, otherPanel, kind => kinds[kind], this.smText("SM_Empty_Text", "(Empty text)"));
        this.smNames = new Map(model.panels.map((p, i) => [p.key, names[i]]));
        // Driver captions (fix round 8, review 8 finding 4): the panel rule applied to the delivered categories, so a
        // driver of two spaces or zero-width text reads "(Empty text)", and drivers whose names read alike (NFC, or
        // the empty string beside spaces) take the same type and ordinal disambiguation. Display only.
        // Fix round 9: the names depend only on the delivered category values and these texts, so an update that
        // delivers the same values (a resize, a selection) keeps them: 30,000 rows spent about 70 ms here per update.
        const catValues = (this.smCatCol?.values || []) as unknown[];
        const emptyText = this.smText("SM_Empty_Text", "(Empty text)");
        const nameTexts = [blank, emptyText, kinds.number, kinds.text, kinds.boolean, kinds.date, kinds.other].join("\u0000");
        const prev = this.smStepNamesFor;
        if (!prev || prev.texts !== nameTexts || !Visual.sameValues(prev.values, catValues)) {
            const cats: PanelModel[] = [];
            const seenCat = new Set<string>();
            for (const v of catValues) {
                const k = typedKey(v);
                if (seenCat.has(k)) continue;
                seenCat.add(k);
                cats.push({ key: k, label: labelOf(v), isOther: false, otherCount: 0 } as PanelModel);
            }
            const catNames = panelDisplayNames(cats, blank, otherPanel, kind => kinds[kind], emptyText);
            this.smStepNames = new Map(cats.map((c, i) => [c.key, catNames[i]]));
            this.smStepNamesFor = { values: catValues.slice(), texts: nameTexts };
        }
        const text = {
            noOpening: this.smText("SM_Panel_NoOpening", "No numeric opening balance for this panel."),
            inconsistentOpening: this.smText("SM_Panel_Inconsistent", "Start Value differs within this panel, so it has no single opening balance."),
            overflow: this.smText("SM_Panel_Overflow", "Totals in this panel are too large to draw."),
            otherIncomplete: this.smText("SM_Panel_OtherIncomplete", "Not summed: a hidden panel has no valid opening balance."),
            otherIncompatible: this.smText("SM_Panel_OtherOrder", "Not summed: the hidden panels list their steps in different orders."),
            tooSmall: this.smText("SM_Panel_TooSmall", "Values are too small to show at this precision."),
            noRoom: this.smText("SM_State_NoRoom", "Too small to show the panels. Enlarge the visual or use smaller text."),
            closingCaption: (name: string) => this.smFill("SM_Closing_Caption", "= {0}", name),
            hiddenLevels: (n: number) => n === 1 ? this.smText("SM_Hidden_Steps_One", "1 more step not drawn; the header shows the full change.")
                : this.smFill("SM_Hidden_Steps", "{0} more steps not drawn; the header shows the full change.", n),
            partialCoverage: this.smText("SM_Panel_PartialCoverage", "Not every summed panel has every step, so totals are partial."),
            namesInTooltip: this.smText("SM_Names_InTooltip", "Step names are in each bar's tooltip."),
            scrollCue: this.smText("SM_Scroll_Cue", "Scroll to see every panel."),
            compactKey: this.smText("SM_Compact_Key", "Too short to draw the bars: each panel shows its opening \u2192 closing and its net."),
            independentMarker: this.smText("SM_Own_Scale", "own scale"),
            blank,
            otherPanel,
            panelName: (pm: PanelModel) => this.smNames.get(pm.key) ?? (pm.isOther ? otherPanel(pm.otherCount) : this.smCaption(pm.label)),
            panelGroup: (label: string, summary: string) => this.smFill("SM_Panel_Group", "{0}: {1}", label, summary),
            selectPanel: (label: string) => this.smFill("SM_Select_Panel", "Select panel {0}", label),
            range: (opening: string, closing: string) => this.smFill("SM_Sub_Range", "{0} \u2192 {1}", opening, closing),
            summary: (open: string, close: string, net: string, partial: boolean) => partial
                ? this.smFill("SM_Summary_Partial", "{0} to {1}, {2}, partial totals", open, close, net)
                : this.smFill("SM_Summary", "{0} to {1}, {2}", open, close, net),
            partialMark: this.smText("SM_Tip_PartialMark", " (partial)"),
        };
        // The layer's padding (content padding; by default the stylesheet's 6px 8px 8px) is not drawing room.
        const pad = this.lastPadding;
        renderMultiples({
            root, width: Math.max(0, width - pad.left - pad.right), height: Math.max(0, height - pad.top - pad.bottom), model, settings, barWidthRatio: clamp(wf.barWidth.value, 0.1, 1.0),
            palette, fonts, format, stepFormats, notices, hintNotices, keyLines, text, partialTotals: this.hostTruncated,
            showConnectors: wf.connectorLine.value, showEndTotal: wf.showEndTotal.value, quantised: wf.quantisedMode.value,
            endLabel: input.endLabel,
            exact: (v: number, signed: boolean) => this.smTipNumber(v, signed),
            literals: this.smLiterals(),
            selectable: d => allow && !!this.smIdFor(d),
            ariaLabel: d => this.smAriaLabel(d),
        });
    }

    /** Identity of a mark: (category row, panel row) for a delivered step, the panel's own identity for a
     *  panel title, none for anchors, Other steps and the Other panel. Built from the ROW, never a caption. */
    private smIdFor(d: SmMarkDatum): ISelectionId | null {
        const catCol = this.smCatCol, panelCol = this.smPanelCol;
        if (!catCol || !panelCol || d.panel.isOther) return null;
        const row = d.step ? d.step.rowIndex : d.level ? d.level.rowIndex : -2;
        let key: string;
        if (row === -2) key = `p${d.panel.firstRow}`;
        else if (row >= 0) key = `r${row}`;
        else return null;
        let id = this.smIds.get(key);
        if (!id) {
            const builder = this.host.createSelectionIdBuilder();
            id = row === -2
                ? builder.withCategory(panelCol, d.panel.firstRow).createSelectionId()
                : builder.withCategory(catCol, row).withCategory(panelCol, row).createSelectionId();
            this.smIds.set(key, id);
        }
        return id;
    }

    private smPanelName(d: SmMarkDatum): string {
        const named = this.smNames.get(d.panel.key);
        if (named !== undefined) return named;
        return d.panel.isOther
            ? this.smFill("SM_Other_Panels", "{0} ({1} panels)", this.localizationManager.getDisplayName("Overflow_Other") || "Other", d.panel.otherCount)
            : this.smCaption(d.panel.label);
    }

    /** A panel or driver caption that is never empty (fix round 7, review 7 item 10): a blank reads "(Blank)", the
     *  empty string "(Empty text)", so no accessible name reads "Panel: , ..." or ", : $5". */
    private smCaption(label: string | null): string {
        return label === null ? this.smText("SM_Blank", "(Blank)") : visuallyEmpty(label) ? this.smText("SM_Empty_Text", "(Empty text)") : label;
    }

    /** A driver's caption: its delivered category, null and the empty string told apart by the category value; a
     *  driver whose name reads like another's, or shows nothing, takes the caption built for it (fix round 8). */
    private smStepName(label: string, rowIndex: number, catKey?: string): string {
        const named = catKey !== undefined ? this.smStepNames.get(catKey) : undefined;
        if (named !== undefined) return named;
        if (label !== "" && !visuallyEmpty(label)) return label;
        const raw = rowIndex >= 0 ? this.smCatCol?.values?.[rowIndex] : undefined;
        return this.smCaption(raw === null || raw === undefined ? null : "");
    }

    private smSigned(v: number): string {
        return Visual.plusSigned(this.smFormat(v), v > 0);
    }

    /** A rise's "+" in front of a printed number, unless the format already printed its own ("+0.0%;-0.0%" reads
     *  "+3.2%", never "++3.2%"; Desktop report 2026-11-23, the single chart's fix round 1 rule in Small multiples). */
    private static plusSigned(body: string, rise: boolean): string {
        return (rise && body.charAt(0) !== "+" ? "+" : "") + body;
    }

    /** Tooltip number: the configured format, unless rounding would print a nonzero value as zero
     *  (a subnormal reads "+0" on the canvas); then the real value. `asSingle` (the tooltip and the marks'
     *  accessible names, fix round 4) formats as the single chart's tooltip does, with the configured units and
     *  places: the headers' raised Auto precision ("1.2K -> 1.3K", so two endpoints never read alike) printed
     *  "1.00K" in a tooltip where the single chart prints "1K". Fix round 5 (review 5 item 1): formatting at the
     *  configured places made a tooltip coarser than the mark's own label ("1K" beside a label reading "1.02K"), so
     *  `asSingle` keeps the grid's precision and strips only the trailing zero decimals the raise added ("1.00K" ->
     *  "1K", "1.02K" stays), never below the configured places. */
    private smTipNumber(v: number, signed: boolean, asSingle = false): string {
        const grid = asSingle ? this.smTipBody(v) : this.smFormatTip(v);
        // desk4 W6 (certified bug, failing since a66902b): never coarser than the single chart's tooltip for the same
        // value. The single chart keeps 3 significant digits under K/M/B ("Actual=1.57K"); the grid's raised Auto
        // precision printed "1.6K". When the single chart's reading carries more digits, it is the tooltip's.
        const single = isFinite(v) ? this.valueText(v) : "";
        const digits = (t: string) => (t.match(/[0-9]/g) || []).length;
        const body = single && digits(single) > digits(grid) && showsNonZero(single, this.smLiterals()) ? single : grid;
        const s = Visual.plusSigned(body, signed && v > 0);
        return v !== 0 && !showsNonZero(s, this.smLiterals()) ? Visual.plusSigned(this.smNonZero(v), signed && v > 0) : s;
    }

    /** Fix round 6 (review 6 item 3): a nonzero value that rounds to zero at the display precision is printed in the
     *  MODEL format at its own places or more ("-0.45%", "+0.08%" under 0.00% with Decimal Places 0), raised until a
     *  nonzero digit shows, never as the raw fraction (String(v) printed "-0.0045"). Past SM_TIP_MAX_PLACES decimals
     *  (a subnormal such as 5e-324) no format can show it, and the value is written in exponent form, in the format's
     *  unit (x100 and "%" for a percent format). */
    private smNonZero(v: number): string {
        const fraction = /\.([0#]+)/.exec(numericSections(this.modelFormat || "0")[0] || "");
        const from = Math.max(this.currentDecimalPlaces + 1, fraction ? fraction[1].length : 0);
        for (let places = from; places <= SM_TIP_MAX_PLACES; places++) {
            const out = this.smFmt(v, this.currentDisplayUnits, places);
            if (showsNonZero(out, this.smLiterals())) return out;
        }
        // Fix round 8 (review 8 finding 8): the exponent form keeps the selected section's affixes. `0.00% "FY25"` at
        // 1e-190 read "1e-188%" without FY25, and the subnormal currency fixture "-5e-324" without its symbol. The
        // section's own text (of +-1) supplies prefix, suffix, currency and parentheses; only its digits are replaced. The
        // x100 belongs to an unquoted, unescaped percent of that section only; display units divide as formatMeasure
        // does (never for a format that holds "%").
        const format = this.modelFormat || "0";
        const sections = numericSections(format);
        const section = (v < 0 && sections.length > 1 ? sections[1] : sections[0]) || "";
        const divisor = format.indexOf("%") >= 0 ? 1 : unitScale(v, this.currentDisplayUnits).divisor;
        const body = (Math.abs(v) / divisor * (Visual.smRawPercent(section) ? 100 : 1)).toExponential();
        // The section's text comes from a unit value of the same sign (+-1): the value itself prints zero, and a zero
        // loses its sign and the negative section's parentheses.
        return Visual.smWithDigits(this.smFmt(v < 0 ? -1 : 1, this.currentDisplayUnits, this.currentDecimalPlaces), body, v < 0, this.smLiterals());
    }

    /** True when a format section holds a percent token: a "%" outside quotes and not escaped (fix round 8, review 8
     *  finding 2: `0.0"%"` and `0.0\%` print the sign as text and never multiply by 100). */
    static smRawPercent(section: string): boolean {
        return section.replace(/"[^"]*"?|'[^']*'?|\\./g, "").indexOf("%") >= 0;
    }

    /** `text` (a number the format printed) with its digit run, the first one outside the format's literals, replaced
     *  by `digits`; a negative gets a leading "-" unless the text already carries "-" or the section's parentheses. */
    static smWithDigits(text: string, digits: string, negative: boolean, literals: string[]): string {
        const inLiteral: boolean[] = [];
        for (const l of literals) {
            if (!l) continue;
            for (let at = text.indexOf(l); at >= 0; at = text.indexOf(l, at + 1)) for (let k = at; k < at + l.length; k++) inLiteral[k] = true;
        }
        const re = /[0-9]+(?:[.,  '’][0-9]+)*/g;
        let m: RegExpExecArray | null, out = text;
        while ((m = re.exec(text)) !== null) {
            if (inLiteral[m.index]) continue;
            out = text.slice(0, m.index) + digits + text.slice(m.index + m[0].length);
            break;
        }
        if (out === text) out = digits;
        // The sign test reads the format's text, not the result: the exponent carries its own "-" ("5e-324").
        return negative && text.indexOf("-") < 0 && text.indexOf("(") < 0 ? "-" + out : out;
    }

    /** The grid's number (smFormat) with the zero decimals beyond the configured places removed. Equal to the
     *  configured format when the grid did not raise its precision, so the single chart's reading is kept there. */
    private smTipBody(v: number): string {
        const grid = this.smFormatTip(v);
        const single = this.smFmt(v, this.currentDisplayUnits, this.currentDecimalPlaces);
        if (grid === single) return single;
        const sep = Visual.smDecimalSep(this.hostLocale || undefined);
        const keep = this.currentDecimalPlaces;
        let done = false;
        return grid.replace(/[0-9]+/g, (digits, at: number) => {
            // The first digit run after the decimal separator is the fraction; trim its trailing zeros.
            if (done || at === 0 || grid.charAt(at - 1) !== sep || !/[0-9]/.test(grid.charAt(at - 2))) return digits;
            done = true;
            let k = digits.length;
            while (k > keep && digits.charAt(k - 1) === "0") k--;
            return digits.slice(0, k);
        }).replace(new RegExp(`(\\d)${sep.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}(?!\\d)`), "$1");
    }

    private smTooltipItems(d: SmMarkDatum): VisualTooltipDataItem[] {
        const n = (v: number) => this.smTipNumber(v, false, true);
        const sgn = (v: number) => this.smTipNumber(v, true, true);
        // A TOTAL's own reading (an opening, a closing, a Bars against baseline level) when the mark draws its label:
        // at the label's precision (the grid format the label uses), so "1.000K" is never stated as "1.0K" (fix round
        // 6, review 6 item 5). The grid raises precision for the totals so the endpoints read apart; a driver's change
        // keeps fix round 4's reading ("+1K", never "+1.0K"), as do running totals and unlabelled marks.
        const own = (v: number) => d.labelled ? this.smTipNumber(v, false) : this.smTipNumber(v, false, true);
        const partialMark = this.smText("SM_Tip_PartialMark", " (partial)");
        const noteName = this.smText("SM_Tip_Note", "Note");
        const missing = this.smText("SM_Tip_Missing", "Some rows in this panel have no numeric value");
        const truncated = this.smText("SM_Tip_Truncated", "more rows exist than this visual received");
        // Why a total is partial: unusable rows before it, host-truncated data, or both.
        const reasons = (gap: boolean, total: boolean) => [gap ? missing : "", total && this.hostTruncated ? truncated : ""].filter(Boolean);
        const items: VisualTooltipDataItem[] = [{ displayName: this.smText("SM_Tip_Panel", "Panel"), value: this.smPanelName(d) }];
        const addNote = (why: string[]) => { if (why.length) items.push({ displayName: noteName, value: why.join("; ") }); };
        if (d.step) {
            const s = d.step;
            const covered = d.panel.isOther && s.covered > 0 && s.covered < d.panel.otherCount
                ? this.smFill("SM_Tip_Covered", "{0} of {1} summed panels have this step", s.covered, d.panel.otherCount)
                : "";
            if (s.kind === "gap") {
                // The step's own reading was unusable: no value, said in words (as Style A's gap level).
                items.push({ displayName: this.smStepName(s.label, s.rowIndex, s.catKey), value: this.smText("SM_Tip_NoValue", "No numeric value") });
            } else if (s.kind === "start") {
                items.push({ displayName: s.label, value: own(s.value) });
            } else if (s.kind === "end") {
                const why = reasons(s.partial, true);
                // The closing is a panel total: marked by the panel rule, like the header and the summary.
                items.push({ displayName: s.label, value: own(s.value) + (panelPartial(d.panel, this.hostTruncated) ? partialMark : "") });
                addNote(why);
            } else {
                const why = reasons(s.partial && !covered, true).concat(covered ? [covered] : []);
                items.push({ displayName: this.smStepName(s.label, s.rowIndex, s.catKey), value: sgn(s.value) });
                // "Running Total" is the single chart's own tooltip literal (shared wording): left as it is there.
                items.push({ displayName: "Running Total", value: n(s.cumEnd) + (why.length ? partialMark : "") });
                if (s.kind === "other") items.push({ displayName: this.smText("SM_Tip_Folded", "Steps in Other"), value: String(s.folded) });
                addNote(why);
            }
        } else if (d.level) {
            const l = d.level;
            const why = l.level === null ? [] : reasons(l.partial, true);
            items.push({ displayName: this.smStepName(l.label, l.rowIndex, l.catKey), value: l.level === null ? this.smText("SM_Tip_NoValue", "No numeric value") : own(l.level) + (why.length ? partialMark : "") });
            if (l.delta !== null) items.push({ displayName: this.smText("SM_Tip_Change", "Change"), value: sgn(l.delta) });
            addNote(why);
        } else if (d.panel.status === "ok") {
            const why = reasons(d.panel.unusable > 0, true);
            const mark = panelPartial(d.panel, this.hostTruncated) ? partialMark : "";
            items.push({ displayName: this.smText("SM_Tip_Opening", "Opening"), value: n(d.panel.opening) });
            items.push({ displayName: this.smText("SM_Tip_Closing", "Closing"), value: n(d.panel.closing) + mark });
            items.push({ displayName: this.smText("SM_Tip_Change", "Change"), value: sgn(d.panel.net) + mark });
            addNote(why);
        }
        return items;
    }

    private smAriaLabel(d: SmMarkDatum): string {
        return this.smTooltipItems(d).map(i => `${i.displayName}: ${i.value}`).join(", ");
    }

    private smDatumFrom(e: Event): { datum: SmMarkDatum; el: Element; title: boolean } | null {
        const el = (e.target as Element)?.closest?.(".wf-sm-mark, .wf-sm-title");
        if (!el || !this.smRoot || !this.smRoot.contains(el)) return null;
        const datum = d3Selection.select<Element, SmMarkDatum>(el).datum();
        return datum ? { datum, el, title: el.classList.contains("wf-sm-title") } : null;
    }

    private smHideTip(): void {
        if (this.smTipShown || this.smKeyboardTip) this.tooltipService.hide({ isTouchEvent: false, immediately: true });
        this.smTipShown = false;
        this.smKeyboardTip = false;
    }

    private smShowTip(d: SmMarkDatum, x: number, y: number): void {
        this.smTipShown = true;
        const id = this.smIdFor(d);
        this.tooltipService.show({
            coordinates: [x, y], isTouchEvent: false,
            dataItems: this.smTooltipItems(d), identities: id ? [id] : []
        });
    }

    private attachSmListeners(root: HTMLDivElement): void {
        const on = <K extends keyof HTMLElementEventMap>(type: K, handler: (event: HTMLElementEventMap[K]) => void) => {
            root.addEventListener(type, handler);
            this.smRemoveListeners.push(() => root.removeEventListener(type, handler));
        };
        // Escape, in order: dismiss a tooltip this layer showed; else clear a selection; else leave it to the
        // host (not consumed). Listened on the visual's document, not the layer, so a POINTER tooltip is
        // dismissed while focus is outside the layer (the visual root or the page body). Keys that start in
        // other content of the document are ignored.
        const doc = root.ownerDocument;
        const onEscape = (e: KeyboardEvent) => {
            if (e.key !== "Escape" || !this.smRoot) return;
            const from = e.target as Node | null;
            if (from && !this.target.contains(from) && from !== doc.body && from !== doc.documentElement) return;
            if (this.smTipShown || this.smKeyboardTip) {
                e.preventDefault();
                this.smHideTip();
            } else if (this.host.allowInteractions !== false && this.selectionManager.hasSelection()) {
                e.preventDefault();
                this.selectionManager.clear().then(() => this.syncSelection());
            }
        };
        doc.addEventListener("keydown", onEscape);
        this.smRemoveListeners.push(() => doc.removeEventListener("keydown", onEscape));
        on("click", (e: MouseEvent) => {
            if (this.host.allowInteractions === false) return;
            const hit = this.smDatumFrom(e);
            const id = hit ? this.smIdFor(hit.datum) : null;
            if (id) {
                this.selectionManager.select(id, e.ctrlKey || e.metaKey || e.shiftKey).then(() => this.syncSelection());
            } else if (!hit) {
                this.selectionManager.clear().then(() => this.syncSelection());
            }
        });
        on("contextmenu", (e: MouseEvent) => {
            e.preventDefault();
            if (this.host.allowInteractions === false) return;
            const hit = this.smDatumFrom(e);
            const id = hit ? this.smIdFor(hit.datum) : null;
            this.selectionManager.showContextMenu(id || {}, { x: e.clientX, y: e.clientY });
        });
        on("mousemove", (e: MouseEvent) => {
            const hit = this.smDatumFrom(e);
            if (hit && !hit.title) {
                this.smKeyboardTip = false;
                this.smShowTip(hit.datum, e.clientX, e.clientY);
            } else if (!this.smKeyboardTip && this.smTipShown) {
                this.smTipShown = false;
                this.tooltipService.hide({ isTouchEvent: false, immediately: false });
            }
        });
        on("mouseleave", () => {
            if (!this.smKeyboardTip && this.smTipShown) {
                this.smTipShown = false;
                this.tooltipService.hide({ isTouchEvent: false, immediately: false });
            }
        });
        on("focusin", (e: FocusEvent) => {
            const hit = this.smDatumFrom(e);
            if (!hit || hit.title) return;
            const box = hit.el.getBoundingClientRect();
            this.smKeyboardTip = true;
            this.smShowTip(hit.datum, box.x + box.width / 2, box.y);
        });
        on("focusout", () => {
            if (!this.smKeyboardTip) return;
            this.smHideTip();
        });
        on("keydown", (e: KeyboardEvent) => {
            const hit = this.smDatumFrom(e);
            // Escape is handled once, by the document-level listener below.
            if (e.key === "Escape") return;
            if (!hit) return;
            const allow = this.host.allowInteractions !== false;
            const id = this.smIdFor(hit.datum);
            if ((e.key === "ContextMenu" || (e.shiftKey && e.key === "F10")) && allow) {
                e.preventDefault();
                const box = hit.el.getBoundingClientRect();
                this.selectionManager.showContextMenu(id || {}, { x: box.x, y: box.bottom });
                return;
            }
            if (hit.title) return; // a native <button>: Enter/Space arrive as click
            if ((e.key === "Enter" || e.key === " ") && id && allow) {
                e.preventDefault();
                this.selectionManager.select(id, e.ctrlKey || e.metaKey).then(() => this.syncSelection());
                return;
            }
            const step = e.key === "ArrowRight" || e.key === "ArrowDown" ? 1 : e.key === "ArrowLeft" || e.key === "ArrowUp" ? -1 : 0;
            const edge = e.key === "Home" ? "first" : e.key === "End" ? "last" : null;
            if (!step && !edge) return;
            const plot = hit.el.closest("svg.wf-sm-plot");
            if (!plot) return;
            const marks = Array.from(plot.querySelectorAll<SVGGElement>(".wf-sm-mark"));
            const at = marks.indexOf(hit.el as SVGGElement);
            const next = edge === "first" ? 0 : edge === "last" ? marks.length - 1 : Math.max(0, Math.min(marks.length - 1, at + step));
            e.preventDefault();
            if (next === at) return;
            marks.forEach((m, k) => m.setAttribute("tabindex", k === next ? "0" : "-1"));
            marks[next].focus();
        });
    }

    /** Render empty state message */
    private renderEmpty(width: number, height: number, message?: string): void {
        // Muted card signature on the landing/empty state (§4).
        applyCardSignature(this.cornerSignature, this.formattingSettings?.cardSignature, {
            autoHex: "#8f8ab8", muted: true,
            flareHex: flareHexFor(this.codex),
            hcActive: this.isHighContrast, hcColor: this.colorPalette.foreground.value,
            glowMix: 0,
        });
        const emptyText = message
            || this.localizationManager.getDisplayName("Empty_Title")
            || "Add Category, Start Value, and Variance fields to build the waterfall.";
        const fillColor = this.isHighContrast ? this.colorPalette.foreground.value
            : mutedInk(this.surfaceInk, this.surfaceHex);

        const fontSize = Math.max(1, Math.min(14, height - 8,
            14 * Math.max(0, width - 16) / Math.max(1, this.textWidth(emptyText, 14, "Segoe UI, Tahoma, Geneva, Verdana, sans-serif"))));
        this.contentLayer().append("text")
            .classed("empty-message", true)
            .attr("x", width / 2)
            .attr("y", height / 2)
            .attr("text-anchor", "middle")
            .attr("dominant-baseline", "central")
            .attr("font-size", `${fontSize}px`)
            .attr("fill", fillColor)
            .attr("font-family", "Segoe UI, Tahoma, Geneva, Verdana, sans-serif")
            .text(emptyText);
    }

    public destroy(): void {
        if (this.destroyed) return;
        // Drop the in-flight licence check FIRST: its redraw callback replays
        // update() against a torn-down target otherwise (NEXUS lifecycle finding).
        this.licenseGate.dispose();
        this.destroyed = true;
        this.lastUpdateOptions = null;
        this.currentBars = [];
        this.categoricalCategories = undefined;
        this.positiveColorHelper = null;
        this.negativeColorHelper = null;
        this.valueFontColorHelper = null;
        this.removeListeners.forEach(remove => remove());
        this.removeListeners = [];
        this.target.getAnimations({ subtree: true }).forEach(animation => animation.cancel());
        this.tooltipService.hide({ isTouchEvent: false, immediately: true });
        this.cornerSignature?.destroy();
        this.cornerSignature = null;
        this.removeSmRoot();
        this.svg.remove();
    }

    /**
     * Returns properties pane formatting model content hierarchies, properties and latest formatting values.
     */
    /** The layout path update() takes: Small multiples (its layer, also for its stated configuration states)
     *  when a Panel field is bound; the single chart otherwise, with the mode on or off (dispatchSmallMultiples). */
    private smallMultiplesMode(dataView: DataView | undefined): boolean {
        const categories = dataView?.categorical?.categories || [];
        this.panelBound = categories.some(c => !!c.source?.roles?.["panel"]);
        return this.panelBound;
    }

    /** PA1: the inner edge of the border and corner-signature strokes per side, in px from the host's edge. The
     *  signature is measured as drawn (its style, thickness and mirror come from the shared card): a stroke counts
     *  for the side it runs along (a box touching that edge, longer along it than across), its depth from that
     *  edge. Read only; nothing is written to the DOM. */
    private strokeEdges(W: number, H: number, bw: number): Record<PadSide, number> {
        const e: Record<PadSide, number> = { top: bw, right: bw, bottom: bw, left: bw };
        const host = this.target.getBoundingClientRect();
        const add = (l: number, t: number, r: number, b: number): void => {
            const w = r - l, h = b - t;
            if (w <= 0 || h <= 0) return;
            if (t <= 0.5 && w >= h) e.top = Math.max(e.top, Math.ceil(b));
            if (b >= H - 0.5 && w >= h) e.bottom = Math.max(e.bottom, Math.ceil(H - t));
            if (l <= 0.5 && h >= w) e.left = Math.max(e.left, Math.ceil(r));
            if (r >= W - 0.5 && h >= w) e.right = Math.max(e.right, Math.ceil(W - l));
        };
        (this.cornerSignature?.elements || []).forEach(el => {
            const cs = getComputedStyle(el);
            if (cs.display === "none" || cs.visibility === "hidden") return;
            const r = el.getBoundingClientRect();
            const l = r.left - host.left, t = r.top - host.top, rr = r.right - host.left, b = r.bottom - host.top;
            const bt = parseFloat(cs.borderTopWidth) || 0, bb = parseFloat(cs.borderBottomWidth) || 0;
            const bl = parseFloat(cs.borderLeftWidth) || 0, br = parseFloat(cs.borderRightWidth) || 0;
            if (bt) add(l, t, rr, t + bt);
            if (bb) add(l, b - bb, rr, b);
            if (bl) add(l, t, l + bl, b);
            if (br) add(rr - br, t, rr, b);
            const kids = Array.from(el.children) as HTMLElement[];
            kids.forEach(k => { const q = k.getBoundingClientRect(); add(q.left - host.left, q.top - host.top, q.right - host.left, q.bottom - host.top); });
            if (!bt && !bb && !bl && !br && !kids.length) add(l, t, rr, b);   // Accent Bar: the element is the stroke
        });
        return e;
    }

    /**
     * Content padding per side. A side with no saved value takes the spacing its mode has always had
     * (PAD_DEFAULT_*), so a report from before the card draws exactly as it did. A saved value is rounded
     * and clamped to 0..64 (negative to 0, over 64 to 64; NaN, text or another type count as not saved).
     * Starvation rule (saved padding only): when it would leave the content box narrower than
     * PAD_MIN_CONTENT_W or shorter than PAD_MIN_CONTENT_H (or than the whole room, if that is smaller), that
     * axis's padding yields first, both sides scaled down toward 0 until the box reaches that size; the
     * content's own states (compact, scrolling, "Resize") are judged after, in the box that results.
     */
    private contentPadding(dataView: DataView | undefined, sm: boolean, roomW: number, roomH: number,
        extra: Record<PadSide, number> = { top: 0, right: 0, bottom: 0, left: 0 }): ContentPadding {
        const saved = (dataView?.metadata?.objects?.["contentPadding"] || {}) as Record<string, unknown>;
        const defaults = sm ? PAD_DEFAULT_SM : PAD_DEFAULT_SINGLE;
        const savedSides = { top: false, right: false, bottom: false, left: false };
        const side = (name: PadSide): number => {
            const raw = saved[name];
            if (typeof raw !== "number" || !isFinite(raw)) return defaults[name];
            savedSides[name] = true;
            return Math.min(64, Math.max(0, Math.round(raw)));
        };
        const pad: ContentPadding = { top: side("top"), right: side("right"), bottom: side("bottom"), left: side("left"),
            saved: false, savedSides, defaults };
        pad.saved = PAD_SIDES.some(name => savedSides[name]);
        // PA1 (Small multiples): an unsaved side keeps today's place, measured from the inside of the strokes.
        pad.shown = { top: 0, right: 0, bottom: 0, left: 0 };
        PAD_SIDES.forEach(name => { pad.shown![name] = Math.max(0, defaults[name] - extra[name]); });
        if (!pad.saved) return pad;
        PAD_SIDES.forEach(name => { if (!savedSides[name]) pad[name] = pad.shown![name]; });
        const yieldAxis = (room: number, min: number, a: number, b: number): [number, number] => {
            const allowed = Math.max(0, room - Math.min(room, min));
            if (a + b <= allowed) return [a, b];
            const scale = allowed / (a + b);
            return [Math.floor(a * scale), Math.floor(b * scale)];
        };
        [pad.left, pad.right] = yieldAxis(roomW, PAD_MIN_CONTENT_W, pad.left, pad.right);
        [pad.top, pad.bottom] = yieldAxis(roomH, PAD_MIN_CONTENT_H, pad.top, pad.bottom);
        return pad;
    }

    /** Where the single chart draws: its padded layer while a padding is saved, else the svg itself. */
    private contentLayer(): Selection<SVGElement> {
        return (this.contentG || this.svg) as unknown as Selection<SVGElement>;
    }

    /** Create, move or remove the single chart's padded layer. With a padding saved the title and the chart go
     *  into the layer placed at the padded box (painted where they were: above the background, under the
     *  border); with none, they go back to the svg in their original order and the layer is removed. */
    private placeContentLayer(pad: ContentPadding | null, width: number, height: number): void {
        const svgNode = this.svg.node() as SVGSVGElement;
        const title = this.titleEl.node() as SVGTextElement, chart = this.chartGroup.node() as SVGGElement;
        if (pad) {
            if (!this.contentG) {
                this.contentG = d3Selection.select(svgNode.insertBefore(document.createElementNS("http://www.w3.org/2000/svg", "svg"),
                    (this.backgroundRect.node() as SVGRectElement).nextSibling)).classed("wf-content", true)
                    .attr("overflow", "visible") as unknown as Selection<SVGSVGElement>;
                const g = this.contentG.node() as SVGSVGElement;
                g.appendChild(title);
                g.appendChild(chart);
            }
            this.contentG.attr("x", pad.left).attr("y", pad.top).attr("width", width).attr("height", height);
        } else if (this.contentG) {
            const g = this.contentG.node() as SVGSVGElement;
            const after = (this.backgroundRect.node() as SVGRectElement).nextSibling;
            svgNode.insertBefore(title, after);
            svgNode.insertBefore(chart, title.nextSibling);
            while (g.firstChild) svgNode.insertBefore(g.firstChild, g);
            g.remove();
            this.contentG = null;
        }
    }

    public getFormattingModel(): powerbi.visuals.FormattingModel {
        this.formattingSettings.codexTheme.reveal();
        // Small multiples: its settings show only while the mode is on (hidden values are kept); while
        // it is on, the single-chart Orientation and Sort By (inactive in panels) step aside, and the
        // Horizontal ranked look, which always ranks by net change, drops Panel order.
        const fs = this.formattingSettings;
        const sm = fs.smallMultiplesCard;
        const on = sm.enabled.value === true;
        sm.slices.forEach(slice => { slice.visible = on; });
        // With no Panel field bound the single chart draws, so its controls stay (fix round 2).
        if (on && this.panelBound) {
            const style = String(sm.style.value?.value);
            sm.panelSort.visible = style !== "horizontalRanked";
            fs.waterfallCard.orientation.visible = false;
            fs.sortCard.sortBy.visible = false;
            // Bars against baseline draws levels, not a bridge: it has no connectors and no separate end
            // bar (its last bar is the closing). Those controls step aside; their saved values are kept.
            if (style === "baselineBars") {
                fs.waterfallCard.connectorLine.visible = false;
                fs.waterfallCard.connectorColor.visible = false;
                fs.waterfallCard.showEndTotal.visible = false;
            }
        }
        // Content padding: the pane shows the padding in force (an unsaved side: its mode's spacing), named
        // from resources.
        const cp = fs.contentPadding;
        cp.displayName = this.smText("Pad_Card", "Content padding");
        const shown = this.lastPadding, names: Record<string, string> = { top: "Pad_Top", right: "Pad_Right", bottom: "Pad_Bottom", left: "Pad_Left" };
        const fallback: Record<string, string> = { top: "Top", right: "Right", bottom: "Bottom", left: "Left" };
        PAD_SIDES.forEach(side => {
            cp[side].displayName = this.smText(names[side], fallback[side]);
            if (!shown.savedSides[side]) cp[side].value = shown.shown ? shown.shown[side] : shown.defaults[side];
        });
        return this.formattingSettingsService.buildFormattingModel(this.formattingSettings);
    }
}
