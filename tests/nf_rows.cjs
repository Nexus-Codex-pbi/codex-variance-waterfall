#!/usr/bin/env node
// Fix round 8 (Step S): the B3 rows (this repo's oracle rows plus the shared placement rows) with the text the shared
// formatModelNumber (src/shared/numberFormat.ts, en-US) prints for each, as JSON on stdout. tests/sm_tests.py group F5
// compares Small multiples' smModelNumber against these, row by row. Values are encoded as strings where JSON cannot
// hold them ("Infinity", "-Infinity", "NaN", "-0").
const fs = require('fs');
const os = require('os');
const path = require('path');
const { execSync } = require('child_process');
const ROOT = path.resolve(__dirname, '..');
const ts = require(path.join(execSync('npm root -g').toString().trim(), 'powerbi-visuals-tools', 'node_modules', 'typescript'));
const js = ts.transpileModule(fs.readFileSync(path.join(ROOT, 'src/shared/numberFormat.ts'), 'utf8'),
    { compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2020 } }).outputText;
const file = path.join(fs.mkdtempSync(path.join(os.tmpdir(), 'vwnfrows-')), 'numberFormat.js');
fs.writeFileSync(file, js);
const NF = require(file);
// `node tests/nf_rows.cjs --format` reads [[value, format], ...] on stdin and prints the shared formatter's texts
// (en-US) as a JSON list (fix round 8: H12 checks an announced total that no longer round-trips against this).
if (process.argv[2] === '--format') {
    const pairs = JSON.parse(fs.readFileSync(0, 'utf8'));
    // No process.exit here: it ends the process before a piped stdout past 64 KB is flushed (measured: the JSON was
    // cut at char 65522).
    process.stdout.write(JSON.stringify(pairs.map(([v, f]) => String(NF.formatModelNumber(v, f, 'en-US')))));
} else {
const own = JSON.parse(fs.readFileSync(path.join(__dirname, 'nf_before_after.oracle.json'), 'utf8')).rows.map(r => [r[0], r[1]]);
const placement = JSON.parse(fs.readFileSync(path.resolve(ROOT, '..', '_shared', 'tests', 'numberFormat.placement.oracle.json'), 'utf8'))
    .rows.map(r => [r[1], r[2]]);
const dec = v => typeof v === 'string' && /^(-?Infinity|NaN|-0)$/.test(v) ? Number(v) : v;
const enc = v => Object.is(v, -0) ? '-0' : Number.isFinite(v) ? v : String(v);
const out = own.concat(placement).filter(r => typeof dec(r[0]) === 'number').map(([v, f]) => {
    const n = dec(v);
    let text;
    try { text = String(NF.formatModelNumber(n, f, 'en-US')); } catch (e) { text = 'THROW'; }
    return [enc(n), f, text];
});
process.stdout.write(JSON.stringify(out));
}
