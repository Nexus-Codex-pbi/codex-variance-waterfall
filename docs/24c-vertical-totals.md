# Narrow vertical total labels: 24c Desktop follow-up

The Desktop report for `fdb869c` at 360×350 found that the existing width-only
fit hid vertical opening/closing labels using a literal `#,0.0" kg"`. Horizontal
rendered both. Different Power BI container/font metrics matter: baseline Linux
Chromium at 360 px can show shortened one-line labels, but at 320 px content
width it hides both unscaled labels and the Auto closing label. The actual
renderer test matrix covers both widths.

The existing one-line fitter stays in place. Only the two vertical endpoint
labels may fall back to measured two-line number/unit text when the one-line
label is hidden, below 8 px, or has lost precision. A candidate must fit inside
its band pitch including its inside backing and its allocated vertical region;
if no candidate can fit above the established 6 px floor, the prior safe
one-line outcome remains. Unscaled model decimals/unit text and scaled Auto
labels are kept; tooltips and accessible names are not rewritten. No display-unit
semantics, axes, connectors, step labels, horizontal chart, panel renderer, or
production GUID changed.

Run after building the harness bundle:
`VW_OUT=<test output root> python3 tests/vertical_totals_24c.py`.
The coverage enters the real browser renderer with Dark, Light and HC; solid
and quantised bars; small and wide tiles; Inside/Outside/Auto; scaled and
unscaled units; and hidden labels. It asserts both exact strings, label
visibility, frame bounds and no crossings into adjacent marks or text.
Power BI Desktop retest still needs the isolated Dev candidate at 360×350
with the same measures, first None then Auto, and a screenshot of each.
