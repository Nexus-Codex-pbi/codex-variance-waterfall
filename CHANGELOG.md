# Codex Variance Waterfall: release notes

## Unreleased

- Number formats: the predefined "Currency" format prints with its symbol and 2 decimals ("$1,234.50", was "1234.5"), and a locale-tag currency such as `[$€-407]0.00` prints its symbol ("€1234.50", was "[$€-41237]4.50") (shared formatter fcb35c4f).
- Value axis: adjacent ticks never read alike; tick precision rises until they differ ("0 · 500 · 1K · 1.5K · 2K · 2.5K", was "0 · 500 · 1K · 2K · 2K · 3K"). Under K/M/B a bar label carries at least 3 significant digits and never fewer decimals than Decimal Places (2,460 reads "2.46K", was "2K"; 1,000 still reads "1K").
- Currency under display units: tooltips and screen-reader text print 2 decimals ("$12.50K", was "$13K"); axis ticks and bar labels drop trailing zeros ("$12.5K"), in the single chart and in small multiples (panel text "$12.5K | +$1.85K", was "$12.50K | +$1.85K"); `Currency` and `[$€-407]0.00` print their symbol under K/M ("$12.50K", "€12.50K"; were "12.5K" and "[$€-417]3K").
- A format that prints its own sign (`+0.0%;-0.0%`, `+#,0;-#,0`) labels a rise with one sign ("+7.0%", was "++7.0%"; high contrast "▲ +7.0%", was "▲ ++7.0%").
- Tooltips and screen-reader text are never coarser than the bar label: under K/M/B a value carries at least 3 significant digits and never fewer decimals than Decimal Places ("Actual=1.76K", was "Actual=2K"; "Running Total=16.9K", was "17K"); currency keeps its 2 decimals ("$12.50K").
- Bookmarks: restoring a bookmark with selected steps dims the other bars again, in the single chart and in small multiples (nothing dimmed before).
- Small multiples: a format that prints its own sign (`+0.0%;-0.0%`) reads one sign on a rise in panel deltas, step labels, tooltips and screen-reader text ("+3.2%", was "++3%").
- Value labels, tooltips and screen-reader text keep the measure format's decimals when Decimal Places is not set (`+0.0%;-0.0%`: 3.22% reads "+3.2%", was "+3%"), in the single chart and small multiples; a set Decimal Places still wins, and single-chart value-axis ticks are unchanged.
- A value label that does not fit at the measure format's decimals steps down to fewer decimals (to 0) before it is dropped, in small multiples (one precision per grid) and the single chart; tooltips and screen-reader text keep the format's decimals (small multiples at 400x250: "+6%" on every step, was no step labels; tooltip "+3.2%").
- Small multiples tooltips and screen-reader text are never coarser than the single chart's tooltip for the same value ("Actual=1.57K", was "Actual=1.6K").
- Codex Theme Mode Dark / Light: a title, axis label or value label colour you set is kept while it reads on the mode's surface and flips to the mode's text colour when it would be dark on dark or light on light (a navy title on Dark now reads light, was navy on the dark card; an orange title on Light now reads dark); bar, connector and gridline colours and conditional-formatting colour names stay as set.
