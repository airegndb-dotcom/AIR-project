// Finds Python 3 on Linux, macOS and Windows. PYTHON names another one.
//   node tests/python.js build.py   runs a script, as "npm run build" does
//   read(code, file)                runs code that reads a file, for the Word report tests
// The sheet and its tests need only Python itself, no packages.
const { spawnSync, execFileSync } = require('child_process'), fs = require('fs'), path = require('path');
const own = ['bin/python', 'Scripts/python.exe'].map(f => path.join(__dirname, '../server/.venv', f)).filter(fs.existsSync);
const usual = process.platform === 'win32' ? ['py', 'python'] : ['python3', 'python'];
// On Windows, "python" can be a link to the shop, so each one must really answer.
const python = process.env.PYTHON || [...own, ...usual].find(p => spawnSync(p, ['-c', 'import sys; sys.exit(sys.version_info < (3, 9))']).status === 0);
if (!python) { console.error('Python 3 was not found. Install it, or set PYTHON to its full path.'); process.exit(1); }
// UTF-8 is stated because Windows would write the output in another encoding and stop at a rupee sign.
const read = (code, file) => execFileSync(python, ['-X', 'utf8', '-I', '-', file], { input: code, encoding: 'utf8' }).replace(/\r\n/g, '\n');
module.exports = { python, read };
if (require.main === module) {
  const run = spawnSync(python, process.argv.slice(2), { stdio: 'inherit' });
  if (run.error) console.error(run.error.message);
  process.exitCode = run.status ?? 1;
}
