// Fails when the built sheet no longer gives the figures the server is checked against, so that a
// rule changed in the sheet alone is noticed. Run: npm run build && npm run test:cases
// Changes no file. After a wanted change, run the make-*-cases.js named below and update the server.
if (!process.env.SHEET) require('./built.js');
const { spawnSync } = require('child_process'), fs = require('fs'), os = require('os'), path = require('path');
const kept = path.join(__dirname, '../server/offices/tests'), OUT = fs.mkdtempSync(path.join(os.tmpdir(), 'cases-'));
const read = (folder, file) => { const x = JSON.parse(fs.readFileSync(path.join(folder, file), 'utf8')); return Array.isArray(x) ? { cases: x } : x; };
// Where two values first differ, such as "sheet.duty.1.1".
const where = (a, b, at = []) => {
  if (a === b) return null;
  if (!a || !b || typeof a !== 'object' || typeof b !== 'object') return `${at.join('.')}: kept ${JSON.stringify(a)}, now ${JSON.stringify(b)}`;
  for (const k of new Set([...Object.keys(a), ...Object.keys(b)])) { const x = where(a[k], b[k], [...at, k]); if (x) return x; }
  return null;
};
let bad = 0;
try {
  for (const name of ['lease', 'inspection', 'heir']) {
    const file = name + '_cases.json', script = `make-${name}-cases.js`;
    const run = spawnSync(process.execPath, [path.join(__dirname, script)], { env: { ...process.env, OUT }, encoding: 'utf8', timeout: 120000 });
    if (run.status !== 0 || !fs.existsSync(path.join(OUT, file))) { bad++; console.log(`FAIL ${name}: ${script} stopped\n${run.stdout}${run.stderr}`); continue; }
    const before = read(kept, file), now = read(OUT, file), count = now.cases.length;
    const different = now.cases.filter((c, i) => where(before.cases[i], c)).length, first = where(before, now);
    if (first) { bad++; console.log(`FAIL ${name}: the sheet gives something else in ${different} of ${count} cases. First: ${first.slice(0, 400)}\n     If this is wanted: node tests/${script}, then update server/offices.`); }
    else console.log(`PASS ${name}: ${count} cases are as the server expects`);
  }
} finally { fs.rmSync(OUT, { recursive: true, force: true }); }
process.exitCode = bad ? 1 : 0;
