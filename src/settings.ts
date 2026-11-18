"use strict";

import powerbi from "powerbi-visuals-api";

import { formattingSettings } from "powerbi-visuals-utils-formattingmodel";

import FormattingSettingsCard = formattingSettings.SimpleCard;
import FormattingSettingsSlice = formattingSettings.Slice;
import FormattingSettingsModel = formattingSettings.Model;

import { BackgroundSettings } from "./shared/backgroundSettings";
import { CodexThemeSettings } from "./shared/codexThemeSettings";
import { BorderSettings } from "./shared/borderSettings";
import { TitleSettings } from "./shared/titleSettings";
import { LicenceSettings } from "./shared/licenceSettings";
import { alignSlice, alignSelfFor, textAlignFor } from "./shared/textFormatting";
import { CardSignatureSettings } from "./shared/cardSignatureSettings";

const ConstantOrRule = powerbi.VisualEnumerationInstanceKinds.ConstantOrRule;

// TitleSettings + text-formatting helpers now live in _shared/formatting/
// (D-13, D-14). Re-exported so visual.ts can import them from "./settings"
// (stable import path).
export { TitleSettings, alignSlice, alignSelfFor, textAlignFor };

/**
 * Waterfall Appearance Card
 */
class WaterfallSettingsCard extends FormattingSettingsCard {
    positiveColor = new formattingSettings.ColorPicker({
        name: "positiveColor",
        displayName: "Positive Color",
        description: "Color for positive variance bars",
        value: { value: "#007064" },
        instanceKind: ConstantOrRule
    });

    negativeColor = new formattingSettings.ColorPicker({
        name: "negativeColor",
        displayName: "Negative Color",
        description: "Color for negative variance bars",
        value: { value: "#e60e22" },
        instanceKind: ConstantOrRule
    });

    totalColor = new formattingSettings.ColorPicker({
        name: "totalColor",
        displayName: "Total Color",
        description: "Color for start and end total bars",
        value: { value: "#130064" },
        instanceKind: ConstantOrRule
    });

    connectorLine = new formattingSettings.ToggleSwitch({
        name: "connectorLine",
        displayName: "Connector Lines",
        description: "Show dashed connector lines between bars",
        value: true
    });

    connectorColor = new formattingSettings.ColorPicker({
        name: "connectorColor",
        displayName: "Connector Color",
        description: "Color of connector lines",
        value: { value: "#b4b2a9" },
        instanceKind: ConstantOrRule
    });

    showEndTotal = new formattingSettings.ToggleSwitch({
        name: "showEndTotal",
        displayName: "Show End Total",
        description: "Show the final actual total bar",
        value: true
    });

    startLabel = new formattingSettings.TextInput({
        name: "startLabel",
        displayName: "Start Label",
        description: "Label for the opening total bar",
        placeholder: "Forecast",
        value: "Forecast"
    });

    endLabel = new formattingSettings.TextInput({
        name: "endLabel",
        displayName: "End Label",
        description: "Label for the closing total bar",
        placeholder: "Actual",
        value: "Actual"
    });

    barWidth = new formattingSettings.NumUpDown({
        name: "barWidth",
        displayName: "Bar Width Ratio",
        description: "Bar width as ratio of band (0.1 to 1.0)",
        value: 0.6
    });

    orientation = new formattingSettings.ItemDropdown({
        name: "orientation",
        displayName: "Orientation",
        description: "Chart direction: vertical bars or horizontal bars",
        items: [
            { displayName: "Vertical", value: "vertical" },
            { displayName: "Horizontal", value: "horizontal" }
        ],
        value: { displayName: "Vertical", value: "vertical" }
    });

    // v2 design signature (board: "LED-block bridge — the suite's signature
    // texture"). Default ON to match the Codex design suite look.
    quantisedMode = new formattingSettings.ToggleSwitch({
        name: "quantisedMode",
        displayName: "Quantised Bars",
        description: "Render columns as LED-block segments (the suite's signature texture)",
        value: true
    });

    name: string = "waterfallSettings";
    displayName: string = "Waterfall";
    slices: Array<FormattingSettingsSlice> = [
        this.orientation,
        this.quantisedMode,
        this.positiveColor,
        this.negativeColor,
        this.totalColor,
        this.connectorLine,
        this.connectorColor,
        this.showEndTotal,
        this.startLabel,
        this.endLabel,
        this.barWidth
    ];
}

/**
 * Sort & Grouping Card
 */
class SortSettingsCard extends FormattingSettingsCard {
    sortBy = new formattingSettings.ItemDropdown({
        name: "sortBy",
        displayName: "Sort By",
        description: "How to order variance categories",
        items: [
            { displayName: "Variance (High to Low)", value: "variance_desc" },
            { displayName: "Variance (Low to High)", value: "variance_asc" },
            { displayName: "Category (A-Z)", value: "category" },
            { displayName: "Absolute (High to Low)", value: "absolute_desc" }
        ],
        value: { displayName: "Variance (High to Low)", value: "variance_desc" }
    });

    maxCategories = new formattingSettings.NumUpDown({
        name: "maxCategories",
        displayName: "Max Categories",
        description: "Maximum number of categories to display (remainder grouped as Other)",
        value: 10
    });

    name: string = "sortSettings";
    displayName: string = "Sort & Grouping";
    slices: Array<FormattingSettingsSlice> = [this.sortBy, this.maxCategories];
}

/**
 * Small multiples Card (additive, card #1137). Off by default; every sub-setting is shown only while the
 * mode is on (visual.ts sets `visible` in getFormattingModel, which keeps the stored values). Numeric
 * bounds mirror SM_LIMITS in multiples.ts, where saved out-of-range values are clamped again.
 */
function smRange(min: number, max: number): powerbi.visuals.NumUpDownFormat {
    return {
        minValue: { type: powerbi.visuals.ValidatorType.Min, value: min },
        maxValue: { type: powerbi.visuals.ValidatorType.Max, value: max }
    };
}

export class SmallMultiplesSettingsCard extends FormattingSettingsCard {
    enabled = new formattingSettings.ToggleSwitch({
        name: "enabled",
        displayName: "Small multiples",
        description: "Draw one bridge per value of the Panel field. Needs a field in Panel; without one the single chart is drawn",
        value: false
    });

    style = new formattingSettings.ItemDropdown({
        name: "style",
        displayName: "Look",
        description: "How each panel draws its bridge",
        items: [
            { displayName: "Bars against baseline", value: "baselineBars" },
            { displayName: "Vertical bridge grid", value: "verticalBridge" },
            { displayName: "Horizontal ranked grid", value: "horizontalRanked" }
        ],
        value: { displayName: "Vertical bridge grid", value: "verticalBridge" }
    });

    columns = new formattingSettings.NumUpDown({
        name: "columns",
        displayName: "Columns (0 = auto)",
        description: "Most panels per row (0 to 12); narrow cards use fewer",
        value: 2,
        options: smRange(0, 12)
    });

    maxPanels = new formattingSettings.NumUpDown({
        name: "maxPanels",
        displayName: "Max panels",
        description: "Most panels drawn (1 to 36; at least 2 with Sum into Other, one panel and Other)",
        value: 12,
        options: smRange(1, 36)
    });

    independentScales = new formattingSettings.ToggleSwitch({
        name: "independentScales",
        displayName: "Independent scales",
        description: "Give each panel its own value scale (off: one shared scale, bars comparable across panels)",
        value: false
    });

    panelSort = new formattingSettings.ItemDropdown({
        name: "panelSort",
        displayName: "Panel order",
        description: "Order of the panels in the grid",
        items: [
            { displayName: "Data order", value: "data" },
            { displayName: "Net change (High to Low)", value: "netChange" },
            { displayName: "End total (High to Low)", value: "endTotal" },
            { displayName: "Panel (A-Z)", value: "alphabetical" }
        ],
        value: { displayName: "Data order", value: "data" }
    });

    panelOverflow = new formattingSettings.ItemDropdown({
        name: "panelOverflow",
        displayName: "Panels over the limit",
        description: "Panels past Max panels: state how many are hidden, or sum them into one Other panel (additive values only)",
        items: [
            { displayName: "Show count of hidden panels", value: "disclose" },
            { displayName: "Sum into Other (additive values)", value: "sumOther" }
        ],
        value: { displayName: "Show count of hidden panels", value: "disclose" }
    });

    topLevelSlice = this.enabled;
    name: string = "smallMultiples";
    displayName: string = "Small multiples";
    slices: Array<FormattingSettingsSlice> = [
        this.style,
        this.columns,
        this.maxPanels,
        this.independentScales,
        this.panelSort,
        this.panelOverflow
    ];
}

/**
 * Content padding Card (additive): insets the visual's content inside the visual, per side, 0 to 64 px. The
 * root stays edge-to-edge (Policy 1180.2.5). A side with no saved value takes the spacing the current mode has
 * always had (visual.ts contentPadding: the single chart 0, Small multiples' panel layer 6/8/8/8), which
 * getFormattingModel shows in the pane, so a report from before this card draws as it did.
 */
export class ContentPaddingCard extends FormattingSettingsCard {
    top = new formattingSettings.NumUpDown({ name: "top", displayName: "Top", value: 0, options: smRange(0, 64) });
    right = new formattingSettings.NumUpDown({ name: "right", displayName: "Right", value: 0, options: smRange(0, 64) });
    bottom = new formattingSettings.NumUpDown({ name: "bottom", displayName: "Bottom", value: 0, options: smRange(0, 64) });
    left = new formattingSettings.NumUpDown({ name: "left", displayName: "Left", value: 0, options: smRange(0, 64) });

    name: string = "contentPadding";
    displayName: string = "Content padding";
    slices: Array<FormattingSettingsSlice> = [this.top, this.right, this.bottom, this.left];
}

/**
 * Label Formatting Card
 */
class LabelSettingsCard extends FormattingSettingsCard {
    showValues = new formattingSettings.ToggleSwitch({
        name: "showValues",
        displayName: "Show Values",
        description: "Display value labels on bars",
        value: true
    });

    valuePosition = new formattingSettings.ItemDropdown({
        name: "valuePosition",
        displayName: "Value Position",
        description: "Where to place value labels",
        items: [
            { displayName: "Inside", value: "inside" },
            { displayName: "Outside", value: "outside" },
            { displayName: "Auto", value: "auto" }
        ],
        value: { displayName: "Auto", value: "auto" }
    });

    // Bar value/data label text — FontControl composite reuses the
    // existing bare "fontSize" property name (D-06/D-07: additive-only, no
    // schema rename) alongside NEW sibling properties (family/bold/italic/
    // underline). Bold defaults true to match the previously-hardcoded
    // font-weight:600 on all bar-label render sites (render-nothing-default
    // parity — see weightFor idiom in visual.ts).
    fontSize = new formattingSettings.NumUpDown({
        name: "fontSize",
        displayName: "Font Size",
        description: "Label font size in points",
        value: 11
    });

    fontFamily = new formattingSettings.FontPicker({
        name: "fontFamily",
        displayName: "Font Family",
        value: "Segoe UI, Tahoma, Geneva, Verdana, sans-serif"
    });

    bold = new formattingSettings.ToggleSwitch({ name: "bold", displayName: "Bold", value: true });
    italic = new formattingSettings.ToggleSwitch({ name: "italic", displayName: "Italic", value: false });
    underline = new formattingSettings.ToggleSwitch({ name: "underline", displayName: "Underline", value: false });

    valueFont = new formattingSettings.FontControl({
        name: "valueFont", displayName: "Font",
        fontFamily: this.fontFamily, fontSize: this.fontSize,
        bold: this.bold, italic: this.italic, underline: this.underline,
    });

    displayUnits = new formattingSettings.ItemDropdown({
        name: "displayUnits",
        displayName: "Display Units",
        description: "How to format numeric labels",
        items: [
            { displayName: "Auto", value: "auto" },
            { displayName: "None", value: "none" },
            { displayName: "Thousands", value: "thousands" },
            { displayName: "Millions", value: "millions" }
        ],
        value: { displayName: "Auto", value: "auto" }
    });

    decimalPlaces = new formattingSettings.NumUpDown({
        name: "decimalPlaces",
        displayName: "Decimal Places",
        description: "Number of decimal places for labels",
        value: 0
    });

    valueFontColor = new formattingSettings.ColorPicker({
        name: "valueFontColor",
        displayName: "Value Font Color",
        description: "Color of value labels when positioned outside bars (leave default for auto)",
        value: { value: "" },
        instanceKind: ConstantOrRule
    });

    name: string = "labelSettings";
    displayName: string = "Data Labels";
    slices: Array<FormattingSettingsSlice> = [
        this.showValues,
        this.valuePosition,
        this.valueFont,
        this.valueFontColor,
        this.displayUnits,
        this.decimalPlaces
    ];
}

/**
 * Axis & Gridlines Card
 */
class AxisSettingsCard extends FormattingSettingsCard {
    showAxisLabels = new formattingSettings.ToggleSwitch({
        name: "showAxisLabels",
        displayName: "Show Axis Labels",
        description: "Show or hide category and value axis labels",
        value: true
    });

    axisLabelColor = new formattingSettings.ColorPicker({
        name: "axisLabelColor",
        displayName: "Axis Label Color",
        description: "Color of axis tick labels (both X and Y)",
        value: { value: "#5e5d5a" },
        instanceKind: ConstantOrRule
    });

    // Axis/category tick label text — FontControl composite reuses the
    // existing "axisLabelFontSize" property name (D-06/D-07: additive-only,
    // no schema rename) alongside NEW sibling properties (family/bold/
    // italic/underline). Bold defaults false (off-state renders the
    // pre-existing unset/normal font-weight — no font-weight was ever
    // hardcoded on tick labels, unlike axis titles' weight:600).
    axisLabelFontSize = new formattingSettings.NumUpDown({
        name: "axisLabelFontSize",
        displayName: "Axis Label Font Size",
        description: "Font size for axis labels in pixels",
        value: 10
    });

    axisLabelFontFamily = new formattingSettings.FontPicker({
        name: "axisLabelFontFamily",
        displayName: "Axis Label Font Family",
        value: "Segoe UI, Tahoma, Geneva, Verdana, sans-serif"
    });

    axisLabelBold = new formattingSettings.ToggleSwitch({ name: "axisLabelBold", displayName: "Axis Label Bold", value: false });
    axisLabelItalic = new formattingSettings.ToggleSwitch({ name: "axisLabelItalic", displayName: "Axis Label Italic", value: false });
    axisLabelUnderline = new formattingSettings.ToggleSwitch({ name: "axisLabelUnderline", displayName: "Axis Label Underline", value: false });

    axisLabelFont = new formattingSettings.FontControl({
        name: "axisLabelFont", displayName: "Axis Label Font",
        fontFamily: this.axisLabelFontFamily, fontSize: this.axisLabelFontSize,
        bold: this.axisLabelBold, italic: this.axisLabelItalic, underline: this.axisLabelUnderline,
    });

    gridlineColor = new formattingSettings.ColorPicker({
        name: "gridlineColor",
        displayName: "Gridline Color",
        description: "Color of the horizontal/vertical gridlines",
        value: { value: "#e8e2d3" },
        instanceKind: ConstantOrRule
    });

    gridlineWidth = new formattingSettings.NumUpDown({
        name: "gridlineWidth",
        displayName: "Gridline Width",
        description: "Width of gridlines in pixels",
        value: 0.5
    });

    showGridlines = new formattingSettings.ToggleSwitch({
        name: "showGridlines",
        displayName: "Show Gridlines",
        value: true
    });

    axisLineColor = new formattingSettings.ColorPicker({
        name: "axisLineColor",
        displayName: "Axis Line Color",
        description: "Color of the axis lines",
        value: { value: "#b4b2a9" },
        instanceKind: ConstantOrRule
    });

    showAxisTitles = new formattingSettings.ToggleSwitch({
        name: "showAxisTitles",
        displayName: "Show Axis Titles",
        description: "Display titles below X axis and beside Y axis",
        value: false
    });

    xAxisTitle = new formattingSettings.TextInput({
        name: "xAxisTitle",
        displayName: "X Axis Title",
        placeholder: "X axis title",
        value: ""
    });

    yAxisTitle = new formattingSettings.TextInput({
        name: "yAxisTitle",
        displayName: "Y Axis Title",
        placeholder: "Y axis title",
        value: ""
    });

    name: string = "axisSettings";
    displayName: string = "Axis & Gridlines";
    slices: Array<FormattingSettingsSlice> = [
        this.showAxisLabels,
        this.axisLabelColor,
        this.axisLabelFont,
        this.gridlineColor,
        this.gridlineWidth,
        this.showGridlines,
        this.axisLineColor,
        this.showAxisTitles,
        this.xAxisTitle,
        this.yAxisTitle
    ];
}

/**
 * Background card plus a top-level "Show Background" toggle (suite roll 261116-fxb, item B; default on = today).
 * Extended here so src/shared stays untouched. Off: no fill is painted in any mode, whatever Colour/Transparency say.
 */
export class VwBackgroundSettings extends BackgroundSettings {
    show = new formattingSettings.ToggleSwitch({
        name: "show",
        displayName: "Show Background",
        // Fix round 2: off, text and marks are inked for the report theme's background colour (the host palette),
        // not for the page canvas behind the visual, which the host does not expose.
        description: "Off: no fill is painted and the visual is drawn for the report theme's background colour. Turn off only when the report theme background matches the page",
        value: true
    });
    topLevelSlice = this.show;
}

/**
 * Codex Theme card plus "Keep report colours" (suite roll 261116-fxb, item A). A conditional-formatting rule result
 * and a static swatch arrive on the same metadata.objects field (and fill the same slice), so the shared forced-mode
 * guard cannot exempt a rule on its own; this opt-in keeps every colour the report set. Extended here so src/shared
 * stays untouched. Shown only while a mode is forced (the guard does nothing in Automatic). Absent or false = today.
 */
export class VwCodexThemeSettings extends CodexThemeSettings {
    keepReportColours = new formattingSettings.ToggleSwitch({
        name: "keepReportColours",
        displayName: "Keep report colours",
        description: "In Dark, Light and Neon modes, keep every colour set in this report (including conditional formatting) instead of replacing low-contrast ones",
        value: false
    });

    slices: FormattingSettingsSlice[] = [
        this.mode,
        this.surfaceTransparency,
        this.keepReportColours,
        this.neon,
        this.neonColor,
        this.neonScope,
        this.glowStrength
    ];

    reveal(): void {
        super.reveal();
        this.keepReportColours.visible = this.currentMode() !== "auto";
    }
}

/**
 * Visual Formatting Settings Model
 */
export class VisualFormattingSettingsModel extends FormattingSettingsModel {
    cardSignature = new CardSignatureSettings();
    titleSettings = new TitleSettings();
    waterfallCard = new WaterfallSettingsCard();
    smallMultiplesCard = new SmallMultiplesSettingsCard();
    sortCard = new SortSettingsCard();
    labelCard = new LabelSettingsCard();
    axisCard = new AxisSettingsCard();
    background = new VwBackgroundSettings();
    codexTheme = new VwCodexThemeSettings();
    visualBorder = new BorderSettings();
    contentPadding = new ContentPaddingCard();

    constructor() {
        super();
        // D-06 default-preservation override (per-visual instance only —
        // _shared/formatting/backgroundSettings.ts itself is untouched,
        // D-11): pbiVarianceWaterfall's PRE-EXISTING default was "no
        // background painted" — the SVG only ever got a background-color
        // CSS style under high contrast (colorPalette.background.value);
        // the non-high-contrast path explicitly cleared it to `null`
        // (confirmed via the pre-plan `this.svg.style("background-color",
        // null)` branch). The frozen shared Background card's own default
        // (opaque white, transparency 0) would regress every old saved
        // report that never touched this brand-new property to a
        // suddenly-opaque white background. Overriding the TRANSPARENCY
        // default to 100 on this instance makes toRgba(...) resolve to
        // alpha 0 regardless of colour — pixel-identical to "nothing
        // painted" — while still exposing a real, working Colour +
        // Transparency control for any report that opts in.
        this.background.transparency.value = 100;
    }

    licence = new LicenceSettings();

    cards = [this.titleSettings, this.waterfallCard, this.smallMultiplesCard, this.sortCard, this.labelCard, this.axisCard, this.background,
        this.codexTheme, this.cardSignature, this.visualBorder, this.contentPadding,

        this.licence
    ];
}
