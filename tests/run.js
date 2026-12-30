// Runs every *.test.js against the built sheet, as many at once as the computer has cores.
const { spawn } = require('child_process'), fs = require('fs'), os = require('os'), path = require('path');
require('./built.js');
fs.mkdirSync(path.join(__dirname, '../dist/test-output'), { recursive: true });
const files = fs.readdirSync(__dirname).filter(f => f.endsWith('.test.js')), LIMIT = 240; // seconds for one file
let allGood = files.length > 0;
const run = f => new Promise(done => {
  let out = ''; const p = spawn(process.execPath, [path.join(__dirname, f)], { timeout: LIMIT * 1000 });
  p.stdout.on('data', d => out += d); p.stderr.on('data', d => out += d);
  p.on('close', code => {
    const n = (out.match(/^PASS/gm) || []).length, bad = out.match(/^FAIL.*$/gm) || [];
    // A file that was stopped can have no code and no FAIL line, and must not count as good.
    if (p.killed) bad.push(`FAIL stopped after ${LIMIT} seconds, before its end`);
    console.log(`${f}: ${n} passed, ${bad.length} failed`);
    if (code !== 0 || bad.length) console.log(bad.join('\n') || out);
    allGood &&= code === 0 && !bad.length && n > 0;
    done();
  });
});
const next = async () => { while (files.length) await run(files.shift()); };
Promise.all(Array.from({ length: os.availableParallelism() }, next)).then(() => { process.exitCode = allGood ? 0 : 1; });
