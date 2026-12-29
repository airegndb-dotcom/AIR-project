// Takes building inspection figures from the built sheet, for the server to be checked against.
// Run after a rule change in src/building-inspection.html: npm run build && node tests/make-inspection-cases.js
// SHEET=<file> uses another built sheet.
const { chromium } = require('playwright'), path = require('path'), fs = require('fs');
let seed = 11; const rnd = () => (seed = (seed * 48271) % 2147483647) / 2147483647;
const pick = a => a[Math.floor(rnd() * a.length)], int = (a, b) => a + Math.floor(rnd() * (b - a + 1));
const CLASSES = { rcc: 11, madras: 7, mangalore: 7, acsheet: 7, metal: 7, lig: 1, hig: 1, godown: 4 };
const KIND = { house: ['rcc', 'madras', 'mangalore', 'acsheet', 'metal'], apartment: ['lig', 'hig'], godown: ['godown'] };
const NATURES = ['sale', 'setfam', 'setnon', 'relfam', 'relnon', 'partfam', 'partnon', 'poanon'];
const kindOf = t => Object.keys(KIND).find(k => KIND[k].includes(t));
const area = () => pick(['', '0', '5', '50', '500', '750', '1500', '1500.01', '0.01', '.5', '1e3', String(int(100, 9000)), String(int(10000, 900000) / 100)]);
const age = () => pick(['', '0', '1', '2', '3', '5', '2.5', '100', String(int(0, 70))]);
const row = t => ({ type: t, cls: String(int(0, CLASSES[t] - 1)), basis: pick(['sba', 'carpet']), area: area(), age: age() });
const one = (type, x = {}) => ({ type, cls: '0', basis: 'sba', area: '500', age: '2', ...x });
const base = x => ({ loc: 0, btype: 'house', nature: 'sale', gv: '7100', extent: '1200', dland: '', dbldg: '', share: false, sn: '', sd: '', rows: [one('rcc')], ...x });
const cases = [];

// Every rate once: each type, class, location and basis.
for (const type in CLASSES) for (let cls = 0; cls < CLASSES[type]; cls++) for (let loc = 0; loc < 3; loc++)
  for (const basis of kindOf(type) === 'apartment' ? ['sba', 'carpet'] : ['sba'])
    cases.push(base({ loc, btype: kindOf(type), rows: [{ type, cls: String(cls), basis, area: pick(['5', '50', '500', '1234.56']), age: String(int(0, 40)) }], dbldg: String(int(0, 900000)) }));

// Mixed inspections.
for (let i = 0; i < 260; i++) {
  const btype = pick(Object.keys(KIND)), sd = int(1, 12), share = pick([true, false]);
  // Half are priced close to the sheet's own value (see "near" below), where the fee has its edges.
  cases.push(base({ loc: int(0, 2), btype, nature: pick(NATURES), rows: [...Array(int(1, 5))].map(() => row(pick(KIND[btype]))),
    gv: pick(['', '0', '3300', '4355', '7100.5', String(int(500, 20000))]), extent: pick(['', '0', '1200', '871.2', String(int(1, 500000) / 100)]),
    share, sn: share ? String(int(1, sd)) : '', sd: share ? String(sd) : '',
    ...(i % 2 ? { near: [pick([null, 0, -1, 1, int(1, 60000)]), pick([null, 0, -1, 1, int(1, 60000)])] }
      : { dland: pick(['', '', '0', String(int(1, 9000000))]), dbldg: pick(['', '', '0', String(int(1, 9000000)), '1250000.75']) }) }));
}

// Edges. near: document value = calculated value less this many rupees.
const share = (sn, sd) => base({ share: true, sn, sd, near: [5000, 5000] });
cases.push(base({ rows: [] }), base({ rows: [], dbldg: '100' }), base({ rows: [one('rcc', { area: '', age: '' })], gv: '', extent: '' }),
  // Exactly half a rupee.
  base({ rows: [one('rcc')] }), base({ rows: [one('rcc', { area: '5', age: '1' })] }), base({ gv: '0.5', extent: '1' }), base({ gv: '0.5', extent: '3' }), base({ gv: '1.5', extent: '1' }),
  base({ gv: '1', extent: '0.49999999999999994' }), base({ gv: '1', extent: '-2.5' }), base({ gv: '1', extent: '-0.4' }),
  // Fee edges: the gap to the next 500 just at, above and below 200, and duty of exactly 500.
  ...[1, 11, 12, 3333, 3334, 3344, 5555, 5556, 5557, 11111, 11112].flatMap(n => [base({ near: [n, null] }), base({ near: [null, n] }), base({ near: [n, n], nature: 'partnon' })]),
  ...NATURES.flatMap(nature => [base({ nature, near: [15000, null] }), base({ nature, near: [25000, 25000] }), base({ nature, near: [-100, 700] })]),
  // Paise that add up to a hair under a whole rupee of duty.
  base({ dland: '8519999.99', dbldg: '993806.01' }),
  // Shares, also ones that make no sense.
  ...[['1', '3'], ['2', '3'], ['1', '2'], ['5', '5'], ['3', '2'], ['', ''], ['1', ''], ['', '4'], ['0', '4'], ['1.9', '4.9'], ['1e3', '4'], ['.5', '2'], ['-1', '2'], ['-4', '-2'], ['-2', '-4'], ['1', '-2'], ['1', '100000000']].map(([a, b]) => share(a, b)),
  { ...share('1', '2'), share: false },
  // Unusual numbers.
  base({ rows: [one('rcc', { area: '-500' })] }), base({ rows: [one('rcc', { age: '-5' })] }), base({ rows: [one('rcc', { age: '99999' })] }), base({ rows: [one('rcc', { age: '0.5' }), one('metal', { age: '33.25', cls: '3' })] }),
  base({ rows: [one('rcc', { area: '1e15' })] }), base({ rows: [one('rcc', { area: '1e40', age: '7' })], gv: '99999999', extent: '1e30', dland: '1', dbldg: '1' }),
  base({ dland: '.', dbldg: '.5' }), base({ dland: '00012', dbldg: '0' }), base({ dland: '99999999999999999999999' }),
  base({ rows: [...Array(40)].map((_, i) => one('rcc', { area: '100.1', age: String(i) })) }),
  base({ btype: 'apartment', rows: [...Array(12)].map(() => one('lig', { area: '0.1', basis: 'carpet' })) }),
  // An older entry with several building types, opened and saved again.
  { ...base({ rows: [one('rcc'), one('godown', { cls: '2' }), one('hig', { basis: 'carpet' })], dbldg: '1000' }), older: true });

(async () => {
  const b = await chromium.launch(), p = await b.newPage({ timezoneId: 'Asia/Kolkata', locale: 'en-IN' });
  await p.clock.setFixedTime('2026-01-15T06:00:00Z'); // the same result on any day and computer
  await p.goto('file://' + path.resolve(process.env.SHEET || path.join(__dirname, '../dist/Lease_Calculation_Sheet.html')));
  await p.click('.tab-btn[data-tab="buildInsp"]');
  await p.waitForFunction(() => { const w = document.getElementById('biFrame').contentWindow; return w && w.__biSave && w.document.readyState === 'complete'; });
  const frame = p.frames().find(f => f !== p.mainFrame());
  const out = await frame.evaluate(cases => {
    const $$ = id => document.getElementById(id);
    window.print = () => {}; window.confirm = () => false;
    const put = (el, v, ev = 'input') => { el.value = v; el.dispatchEvent(new Event(ev, { bubbles: true })); };
    const cell = (i, f) => $$('items').tBodies[0].rows[i].querySelector(`[data-f="${f}"]`);
    return cases.map((c, n) => {
      entries = []; rows = []; render();
      put($$('f_date'), '2026-01-15'); put($$('f_doc'), String(n + 1)); put($$('f_btype'), c.btype, 'change');
      put($$('f_loc'), String(c.loc), 'change'); put($$('f_nature'), c.nature, 'change');
      for (const k of ['gv', 'extent']) put($$('f_' + k), c[k]);
      $$('f_share').checked = c.share; $$('f_share').dispatchEvent(new Event('change', { bubbles: true }));
      put($$('f_sn'), c.sn); put($$('f_sd'), c.sd);
      if (c.older) {
        entries = [{ docFull: n + 1 + '/2026', doc: String(n + 1), date: '2026-01-15', loc: c.loc, btype: ['house', 'godown', 'apartment'], gv: c.gv, extent: c.extent, rows: c.rows, value: 1 }];
        renderEntries(); document.querySelector('#entries [data-open]').click();
      } else c.rows.forEach((r, i) => {
        $$('addRow').click(); put(cell(i, 'type'), r.type);
        if (cell(i, 'cls').value !== r.cls) put(cell(i, 'cls'), r.cls);
        if (cell(i, 'basis') && r.basis === 'carpet') put(cell(i, 'basis'), 'carpet');
        put(cell(i, 'area'), r.area); put(cell(i, 'age'), r.age);
      });
      const S = summary(), less = (v, d) => d === null ? '' : String(Math.max(0, v - d));
      put($$('f_dland'), c.near ? less(S.land, c.near[0]) : c.dland); put($$('f_dbldg'), c.near ? less(S.bldg, c.near[1]) : c.dbldg);
      localStorage.removeItem(KEY); $$('saveBtn').click();
      const saved = JSON.parse(localStorage.getItem(KEY) || '[]');
      if (saved.length !== 1 || saved[0].rows.length !== c.rows.length) throw new Error('Case ' + n + ' was not saved: ' + $$('saveMsg').textContent);
      return { ...saved[0], saved: 0 };
    });
  }, cases);
  await b.close();
  fs.writeFileSync(path.join(process.env.OUT || path.join(__dirname, '../server/offices/tests'), 'inspection_cases.json'), '[\n' + out.map(o => JSON.stringify(o)).join(',\n') + '\n]\n');
  console.log(out.length, 'cases written');
})().catch(e => { console.error(e); process.exit(1); });
