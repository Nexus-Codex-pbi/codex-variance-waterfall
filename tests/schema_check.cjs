// P2: capabilities.json against main. dataRoles 3 -> 4 (panel appended, first three deep-equal);
// objects +2 (smallMultiples, contentPadding: exactly these, contentPadding = four numeric sides) with every
// pre-existing object deep-equal; the FIRST mapping's
// `categorical` deep-equal to main's sole mapping's (legacy payload verbatim) and its conditions keep the
// panel role at max 0; every other top-level key deep-equal; properties added to pre-existing objects listed in
// ADDED_PROPS (nothing else in those objects changed or reordered); each mapping condition has at most one role
// with min >= 1; ajv against the installed API schema. Usage: node tests/schema_check.cjs [baseRef=main]
const { execSync } = require('child_process');
const path = require('path');
const assert = require('assert');
const repo = path.resolve(__dirname, '..');
const ref = process.argv[2] || 'main';
const before = JSON.parse(execSync(`git show ${ref}:capabilities.json`, { cwd: repo }).toString());
const after = JSON.parse(require('fs').readFileSync(path.join(repo, 'capabilities.json'), 'utf8'));
const same = (a, b) => { try { assert.deepStrictEqual(a, b); return true; } catch { return false; } };
const checks = [];
const check = (name, ok, detail = '') => { checks.push(ok); console.log(`${ok ? 'ok  ' : 'FAIL'} ${name}${detail ? ' ' + detail : ''}`); };

const rb = before.dataRoles, ra = after.dataRoles;
check('dataRoles count', rb.length === 3 && ra.length === 4, `${rb.length} -> ${ra.length}`);
check('first three dataRoles deep-equal main', same(rb, ra.slice(0, rb.length)));
check('appended role is panel/Grouping', ra[3] && ra[3].name === 'panel' && ra[3].kind === 'Grouping', JSON.stringify(ra[3]));

const mb = before.dataViewMappings, ma = after.dataViewMappings;
check('main has one mapping, branch has two', mb.length === 1 && ma.length === 2, `${mb.length} -> ${ma.length}`);
check('first mapping categorical deep-equal main sole mapping', same(mb[0].categorical, ma[0].categorical));
const keysOtherThan = (m, k) => Object.keys(m).filter(x => x !== k && x !== 'conditions');
check('first mapping has no other keys than main', same(keysOtherThan(mb[0], 'categorical'), keysOtherThan(ma[0], 'categorical')));
const legacyConds = ma[0].conditions || [];
check('first mapping conditions pin panel max 0', legacyConds.length > 0 && legacyConds.every(c => c.panel && c.panel.max === 0), JSON.stringify(legacyConds));
const allConds = ma.flatMap(m => m.conditions || []);
const minRoles = allConds.map(c => Object.values(c).filter(r => (r.min || 0) >= 1).length);
check('every condition has at most one role with min >= 1', minRoles.every(n => n <= 1), JSON.stringify(minRoles));
const second = ma[1] || {};
const secCats = (((second.categorical || {}).categories || {}).select || []).map(s => s.for && s.for.in);
check('second mapping selects categories [category, panel]', same(secCats, ['category', 'panel']), JSON.stringify(secCats));
check('second mapping values deep-equal legacy values', same((second.categorical || {}).values, mb[0].categorical.values));

const ob = Object.keys(before.objects), oa = Object.keys(after.objects);
const added = oa.filter(k => !ob.includes(k));
const removed = ob.filter(k => !oa.includes(k));
const changed = ob.filter(k => oa.includes(k) && !same(before.objects[k], after.objects[k]));
check('objects +2 exactly contentPadding and smallMultiples', same([...added].sort(), ['contentPadding', 'smallMultiples']), `${ob.length} -> ${oa.length}; added [${added}]`);
const cp = (after.objects.contentPadding || {}).properties || {};
check('contentPadding is top/right/bottom/left, each numeric', same(Object.keys(cp), ['top', 'right', 'bottom', 'left'])
    && Object.values(cp).every(v => same(v.type, { numeric: true })), JSON.stringify(cp));
check('no object removed', removed.length === 0, `[${removed}]`);
// Suite roll 261116-fxb: properties added to pre-existing objects (additive: no existing property renamed, retyped,
// re-described or moved). Each must be absent on main and present here with exactly this name and type; with them
// taken out, every pre-existing object is identical to main INCLUDING key order (JSON text compared).
const ADDED_PROPS = {
    'codexTheme.keepReportColours': { displayName: 'Keep report colours', type: { bool: true } },
    'background.show': { displayName: 'Show Background', type: { bool: true } },
};
const stripAdded = (k, o) => {
    if (!o || !o.properties) return o;
    const props = { ...o.properties };
    for (const key of Object.keys(ADDED_PROPS)) { const [obj, prop] = key.split('.'); if (obj === k) delete props[prop]; }
    return { ...o, properties: props };
};
const addedBad = Object.entries(ADDED_PROPS).filter(([key, want]) => {
    const [obj, prop] = key.split('.');
    const got = ((after.objects[obj] || {}).properties || {})[prop], was = ((before.objects[obj] || {}).properties || {})[prop];
    return !(obj in before.objects) || was !== undefined || !got || got.displayName !== want.displayName || !same(got.type, want.type);
}).map(([key]) => key);
check('added properties: absent on main, present with their name and type', addedBad.length === 0,
    `[${Object.keys(ADDED_PROPS)}] wrong [${addedBad}]`);
const changedStripped = ob.filter(k => oa.includes(k) && JSON.stringify(stripAdded(k, after.objects[k])) !== JSON.stringify(before.objects[k]));
check('pre-existing objects identical to main (added properties out, key order kept)', changedStripped.length === 0, `changed [${changedStripped}]`);
const preOrder = oa.filter(k => ob.includes(k));
check('pre-existing objects keep their order', JSON.stringify(preOrder) === JSON.stringify(ob), `[${preOrder}]`);
const top = [...new Set([...Object.keys(before), ...Object.keys(after)])]
    .filter(k => !['objects', 'dataRoles', 'dataViewMappings'].includes(k) && !same(before[k], after[k]));
check('other top-level keys deep-equal', top.length === 0, `[${top}]`);

const Ajv = require(path.join(repo, 'node_modules', 'ajv'));
const ajv = new (Ajv.default || Ajv)({ strict: false, allErrors: true, logger: false });
const schema = require(path.join(repo, 'node_modules', 'powerbi-visuals-api', 'schema.capabilities.json'));
const valid = ajv.validate(schema, after);
check('ajv valid against installed API schema', valid, valid ? '' : JSON.stringify(ajv.errors).slice(0, 800));
const n = checks.filter(Boolean).length;
console.log(`SCHEMA: ${n}/${checks.length} checks pass`);
process.exitCode = n === checks.length ? 0 : 1;
