// Stops with a message when dist/ is not the sheet that src/ gives now, as build.py makes it.
const fs = require('fs'), path = require('path'), root = path.join(__dirname, '..');
const text = f => fs.readFileSync(path.join(root, f), 'utf8').replace(/\r\n/g, '\n'), built = 'dist/Lease_Calculation_Sheet.html';
const page = f => text(f).replace('{{NUMBER_BOX}}', () => text('src/number-box.js'));
const now = page('src/sheet.html').replace('{{BUILDING_INSPECTION_BASE64}}', () => Buffer.from(page('src/building-inspection.html')).toString('base64'));
if (!fs.existsSync(path.join(root, built)) || text(built) !== now) { console.error(`${built} is missing or older than src/. Run "npm run build" first (on Windows: py build.py).`); process.exit(1); }
