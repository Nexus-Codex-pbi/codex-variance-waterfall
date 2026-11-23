// Synthetic Power BI host for the Variance Waterfall test harness. Runs in the page, next to the
// compiled bundle (window.ReviewVisual.Visual). Adapted from the pbiProgressBarCard harness
// (branch feat/abc-classification); nothing is imported from it.
// This file never reaches the .pbiviz package (tests/package_check.sh greps for the sentinel).
const VW_HARNESS_SENTINEL = "VW_HARNESS_SENTINEL_9c31";

(function () {
    const TAGS = {
        '@@undef': undefined, '@@Inf': Infinity, '@@-Inf': -Infinity, '@@NaN': NaN,
        '@@MAX': Number.MAX_VALUE, '@@-MAX': -Number.MAX_VALUE, '@@MIN': Number.MIN_VALUE,
        '@@false': false, '@@true': true, '@@-0': -0,
    };
    // JSON cannot carry undefined / Infinity / NaN / booleans-as-measure-values: decode tagged strings.
    const decode = value => (typeof value === 'string' && Object.prototype.hasOwnProperty.call(TAGS, value)) ? TAGS[value] : value;
    const has = (r, key) => Object.prototype.hasOwnProperty.call(r, key);

    // Grouping columns. `category2` is a SECOND field in the Category well (legacy multiplicity case);
    // `panel` carries the new Small multiples role. Emitted in config.categoryOrder (default below), so a
    // fixture can put Panel FIRST and prove the visual resolves columns by source.roles, not position.
    const GROUPINGS = {
        category: { role: 'category', queryName: 't.category', displayName: 'Category' },
        category2: { role: 'category', queryName: 't.category2', displayName: 'Category 2' },
        panel: { role: 'panel', queryName: 't.panel', displayName: 'Publisher' },
    };
    // Measure columns in the order capabilities.json binds them (startValue, then variance). `start2` and
    // `variance2` are SECOND measures in the same well (legacy multiplicity case).
    const MEASURES = [
        ['startValue', 'start', 'Start Value'], ['startValue', 'start2', 'Start Value 2'],
        ['variance', 'variance', 'Variance'], ['variance', 'variance2', 'Variance 2'],
    ];

    // A typed value key: number 1, text "1", null and boolean stay distinct.
    const typedKey = v => v === null || v === undefined ? 'null'
        : typeof v === 'number' ? `n:${v}` : typeof v === 'string' ? `s:${v}` : `${typeof v}:${String(v)}`;

    // rows: [{category?, category2?, panel?, start?, start2?, variance?, variance2?}] -> categorical dataView.
    // A column exists only when some row carries its key.
    // options: {segment, formats: {variance: '#,0', ...}, categoryObjects: [...], categoryOrder: [...]}
    function buildDataView(rows, objects, options = {}) {
        const columns = [];
        const categories = [];
        const order = options.categoryOrder || ['category', 'category2', 'panel'];
        for (const key of order) {
            const g = GROUPINGS[key];
            if (!g || !rows.some(r => has(r, key))) continue;
            const values = rows.map(r => decode(has(r, key) ? r[key] : null));
            const numeric = values.some(v => typeof v === 'number');
            const source = { displayName: g.displayName, queryName: g.queryName, roles: { [g.role]: true }, type: numeric ? { numeric: true } : { text: true } };
            columns.push(source);
            const column = { source, values, identity: rows.map((r, i) => ({ index: i, key: `${g.queryName}=${typedKey(values[i])}` })) };
            // Per-instance (fx / conditional colour) objects ride the Category column, as on main.
            if (key === 'category' && options.categoryObjects) column.objects = options.categoryObjects;
            categories.push(column);
        }
        const values = [];
        const formats = options.formats || {};
        for (const [role, key, displayName] of MEASURES) {
            if (!rows.some(r => has(r, key))) continue;
            const source = {
                displayName, queryName: `t.${key}`, roles: { [role]: true }, type: { numeric: true },
                format: formats[key] !== undefined ? formats[key] : (formats[role] !== undefined ? formats[role] : undefined), isMeasure: true,
            };
            columns.push(source);
            values.push({ source, values: rows.map(r => decode(has(r, key) ? r[key] : null)) });
        }
        values.grouped = () => [{ values }];
        const categorical = { values };
        if (categories.length) categorical.categories = categories;
        if (options.noValues) delete categorical.values;
        // zeroRows: every bound column present, carrying no rows (a query that returned nothing).
        if (options.zeroRows) {
            categories.forEach(c => { c.values = []; c.identity = []; });
            values.forEach(v => { v.values = []; });
        }
        return { metadata: Object.assign({ columns, objects: objects || {} }, options.segment ? { segment: {} } : {}), categorical };
    }

    function makeHost(config, receipts) {
        const constant = !!config.constantIdentity;
        // The identity encodes the VALUE scope of every column handed to withCategory, as Power BI's
        // category identities do (a column identity names that column's value, not the row). An identity
        // built from the Category column alone therefore EQUALS the namesake in another panel: a
        // composite identity (Category AND Panel) is needed to keep them apart, which is what the
        // identity tests check. constantIdentity makes every identity the same key (negative control).
        const makeIdentity = (parts, measure) => {
            const key = constant ? 'row0' : measure ? `measure:${measure}` : parts.map(p => p.key).sort().join('&');
            // `canon` is the identity itself; getKey() is only its serialised text. Equality compares identities, so a
            // restored id (below) whose getKey() text differs still equals the mark's own id, as in Desktop.
            return {
                parts, canon: key, getKey: () => key,
                equals: o => !!o && (o.canon !== undefined ? o.canon : o.getKey()) === key,
                includes: o => !!o && (o.canon !== undefined ? o.canon : o.getKey()) === key,
                hasIdentity: () => true,
                getSelector: () => ({ data: parts.map(p => ({ key: p.key })) }),
                getSelectorsByColumn: () => ({}),
            };
        };
        const makeBuilder = () => {
            const parts = [];
            let measure = null;
            const builder = {
                withTable: () => builder, withSeries: () => builder,
                withMeasure: (m) => { measure = m; return builder; },
                withCategory: (column, i) => {
                    receipts.withCategoryCalls.push({ queryName: column && column.source ? column.source.queryName : null, index: i });
                    const id = column && column.identity ? column.identity[i] : null;
                    parts.push({ key: id ? id.key : `missing:${i}`, index: i });
                    return builder;
                },
                createSelectionId: () => makeIdentity(parts.slice(), measure),
            };
            return builder;
        };
        const keysOf = id => Array.isArray(id) ? id.map(x => x && x.getKey ? x.getKey() : null) : [id && id.getKey ? id.getKey() : null];
        let selected = false;
        // config.trackSelection (desktop round 3, opt-in so every older suite sees the host it was written for):
        // getSelectionIds() returns what select/clear left, and receipts.hostRestore(keys) plays a bookmark restore
        // the way Desktop does: ids REBUILT from saved selectors (equal identity, a different getKey() text), handed to
        // the registered callback and kept for getSelectionIds() on the next update.
        const track = !!config.trackSelection;
        let current = [];
        let onSelect = null;
        const restoredId = key => ({ canon: key, getKey: () => `restored|${key}`,
            equals: o => !!o && (o.canon !== undefined ? o.canon : o.getKey()) === key,
            includes: o => !!o && (o.canon !== undefined ? o.canon : o.getKey()) === key,
            hasIdentity: () => true, getSelector: () => ({ data: [] }), getSelectorsByColumn: () => ({}) });
        const selection = {
            // Tracks whether anything is selected (hasSelection) so Escape's "clear a selection" step is testable.
            select: (id, multi) => {
                receipts.selectCalls.push({ keys: keysOf(id), isArray: Array.isArray(id), multi: !!multi }); selected = true;
                if (track) {
                    const ids = Array.isArray(id) ? id : [id];
                    if (!multi) current = ids.slice();
                    else ids.forEach(x => { const at = current.findIndex(c => c.equals(x)); if (at >= 0) current.splice(at, 1); else current.push(x); });
                    selected = current.length > 0;
                    return Promise.resolve(current.slice());
                }
                return Promise.resolve([]);
            },
            clear: () => { receipts.clearCalls++; selected = false; current = []; return Promise.resolve([]); },
            getSelectionIds: () => track ? current.slice() : [],
            showContextMenu: (id, pos) => { receipts.contextMenus.push({ keys: id && id.getKey ? [id.getKey()] : [], empty: !(id && id.getKey), pos }); return Promise.resolve(); },
            registerOnSelectCallback: cb => { if (track) onSelect = cb; }, hasSelection: () => selected,
        };
        if (track) receipts.hostRestore = keys => { current = keys.map(restoredId); selected = current.length > 0; if (onSelect) onSelect(current.slice()); };
        const hc = !!config.highContrast;
        const page = config.pageBackground || '#ffffff';
        const host = {
            colorPalette: {
                isHighContrast: hc,
                foreground: { value: hc ? (config.hcForeground || '#ffffff') : '#14141f' },
                background: { value: hc ? (config.hcBackground || '#000000') : page },
                hyperlink: { value: '#ffff00' }, foregroundSelected: { value: '#ffff00' },
                getColor: () => ({ value: '#0078d4' }),
            },
            locale: 'en-US', allowInteractions: config.allowInteractions === false ? false : true,
            createSelectionIdBuilder: makeBuilder,
            createSelectionManager: () => selection,
            // The mock localisation returns config.strings[key] (render.py loads the real resjson), else the key.
            createLocalizationManager: () => ({ getDisplayName: key => (config.strings && config.strings[key] !== undefined) ? config.strings[key] : key }),
            tooltipService: {
                show: args => receipts.tooltipShows.push({
                    items: (args.dataItems || []).map(d => [d.displayName, d.value]),
                    keys: (args.identities || []).map(i => i.getKey()),
                    coordinates: args.coordinates || null,
                }),
                hide: () => { receipts.tooltipHides++; }, move: () => {}, enabled: () => true,
            },
            eventService: {
                renderingStarted: () => { receipts.started++; },
                renderingFinished: () => { receipts.finished++; },
                renderingFailed: (...args) => { receipts.failed.push(args.slice(1).map(v => String(v))); },
            },
            persistProperties: () => { receipts.persistCalls++; }, applyJsonFilter: () => {}, launchUrl: () => {},
        };
        let resolveLicence;
        receipts.licence = new Promise(resolve => { resolveLicence = resolve; });
        const plans = config.licencePlans || { isLicenseInfoAvailable: true, isLicenseUnsupportedEnv: false, plans: [{ state: 1, spIdentifier: 'review-plan' }] };
        if (config.noLicenseManager) { setTimeout(resolveLicence, 0); return host; }
        const delay = config.licenceDelayMs || 0;
        const later = value => delay ? new Promise(resolve => setTimeout(() => resolve(value), delay)) : Promise.resolve(value);
        host.licenseManager = {
            getAvailableServicePlans: () => {
                receipts.licenceCalls++;
                if (config.licenceReject) return later(null).then(() => Promise.reject(new Error('licence service error'))).finally(() => setTimeout(resolveLicence, 0));
                return later(plans).then(p => { setTimeout(resolveLicence, 0); return p; });
            },
            notifyLicenseRequired: () => { receipts.licenceNotices++; return Promise.resolve(true); },
            notifyFeatureBlocked: () => { receipts.licenceNotices++; return Promise.resolve(true); },
            clearLicenseNotification: () => Promise.resolve(),
        };
        return host;
    }

    const instances = {};

    function optionsFor(config) {
        const options = {
            type: 2, viewport: { width: config.width || 480, height: config.height || 260 },
            dataViews: config.noDataView ? [] : [buildDataView(config.rows || [], config.objects, config)],
        };
        if (config.editMode) { options.editMode = true; options.viewMode = 1; }
        return options;
    }

    // config: {width, height, pageBackground, highContrast, objects, rows, constantIdentity, segment, strings, ...}
    function mountVisual(config, hostId = 'host') {
        let root = document.getElementById(hostId);
        if (!root) {
            root = document.createElement('div');
            root.id = hostId;
            document.body.appendChild(root);
        }
        root.style.width = `${config.width || 480}px`;
        root.style.height = `${config.height || 260}px`;
        document.body.style.background = config.pageBackground || '#ffffff';
        const receipts = { failed: [], started: 0, finished: 0, selectCalls: [], clearCalls: 0, tooltipShows: [], tooltipHides: 0, contextMenus: [], persistCalls: 0, licenceCalls: 0, licenceNotices: 0, withCategoryCalls: [], updateMs: [] };
        const host = makeHost(config, receipts);
        const visual = new window.ReviewVisual.Visual({ element: root, host });
        const inst = { root, receipts, visual, config, host };
        instances[hostId] = inst;
        inst.options = optionsFor(config);
        const t0 = performance.now();
        visual.update(inst.options);
        receipts.updateMs.push(performance.now() - t0);
        return true;
    }

    // Re-run update() with changed data / objects / size on a mounted instance.
    function updateVisual(hostId, change = {}) {
        const inst = instances[hostId];
        const config = Object.assign(inst.config, change);
        inst.root.style.width = `${config.width}px`;
        inst.root.style.height = `${config.height}px`;
        inst.options = optionsFor(config);
        const t0 = performance.now();
        inst.visual.update(inst.options);
        inst.receipts.updateMs.push(performance.now() - t0);
    }

    const frame = () => new Promise(resolve => requestAnimationFrame(() => resolve()));
    // Settle rule: licence resolved, no running animations, two frames, 150 ms.
    async function settle(hostId = 'host') {
        const inst = instances[hostId];
        await inst.receipts.licence;
        await new Promise(r => setTimeout(r, 20));
        const deadline = Date.now() + 4000;
        while (document.getAnimations().length > 0 && Date.now() < deadline) await new Promise(r => setTimeout(r, 25));
        await frame(); await frame();
        await new Promise(r => setTimeout(r, 150));
        return true;
    }

    window.VW = { buildDataView, mountVisual, updateVisual, settle, instances, decode, typedKey, sentinel: VW_HARNESS_SENTINEL };
})();
