// Runs every *.test.js side by side against the built sheet.
const { spawn } = require('child_process'), fs = require('fs'), path = require('path');
const sheet = path.join(__dirname, '../dist/Lease_Calculation_Sheet.html');
if (!fs.existsSync(sheet)) { console.error('Run "npm run build" first.'); process.exit(1); }
fs.mkdirSync(path.join(__dirname, '../dist/test-output'), { recursive: true });
Promise.all(fs.readdirSync(__dirname).filter(f => f.endsWith('.test.js')).map(f => new Promise(done => {
  let out = ''; const p = spawn(process.execPath, [path.join(__dirname, f)], { timeout: 90000 });
  p.stdout.on('data', d => out += d); p.stderr.on('data', d => out += d);
  p.on('close', code => {
    const n = (out.match(/^PASS/gm) || []).length, bad = out.match(/^FAIL.*$/gm) || [];
    console.log(`${f}: ${n} passed, ${bad.length} failed`);
    if (code || bad.length) console.log(bad.join('\n') || out);
    done(!code && !bad.length && n > 0);
  });
}))).then(r => process.exit(r.every(Boolean) ? 0 : 1));
