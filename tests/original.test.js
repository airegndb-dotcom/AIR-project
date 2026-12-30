// The rules the owner did not ask to change must give what the original sheet gave. original_cases.json
// holds the figures of original/Original.html, taken once. To take them again:
// node tests/original.test.js take. All names and numbers are invented.
const path = require('path'), fs = require('fs'), { chromium } = require('playwright');
const take = process.argv[2] === 'take', KEPT = path.join(__dirname, 'original_cases.json');
const SHEET = path.join(__dirname, take ? '../original/Original.html' : '../dist/Lease_Calculation_Sheet.html');
const ok = (name, good, seen) => console.log((good ? 'PASS ' : 'FAIL ') + name + (good ? '' : ' ' + JSON.stringify(seen)));
const table = (...rows) => rows.map(r => r.join('\t')).join('\n'), lines = (...rows) => rows.join('\n');

const NATURES = ['Sale', 'Sale Composite', 'Settlement', 'Release', 'Partition', 'Power of Attorney', 'Gift', 'Mortgage', 'Lease'];
const fees = NATURES.flatMap(nature => ['f', 'n'].map(relation => ({ nature, relation, value: '50,00,000' }))).concat(
  [['1', '3', '10,00,001'], ['2', '6', '23,45,678'], ['5', '3', '10,00,000'], ['2', '', '10,00,000'], ['0', '4', '10,00,000'], ['4', '4', '99']]
    .map(([of, parts, value]) => ({ nature: 'Settlement', relation: 'n', value, of, parts })));
const due = (duty, fee, dutyNow = duty, feeNow = fee + 60) => lines('Stamp Duty Payable', String(duty), 'Registration Fee Payable', String(fee),
  'Other Fee Details', 'Sr. No.', 'Particulars', 'Amount (₹)', '1', 'Computer Fee', '60', 'Total(₹)', '60', 'Amount to be paid in office', 'Remaining Stamp Duty', String(dutyNow), 'Remaining fee', String(feeNow));
const checks = { right: due(350000, 100000), 'wrong duty': due(350001, 100000), 'wrong fee': due(350000, 90000), 'wrong remaining fee': due(350000, 100000, 350000, 100000) };
const statuses = [{}, { regno: '1234' }, { regno: '1234/2026' }, { regno: '12' }, { regno: '123456' }, { regno: 'Draft' }, { regno: 'present less' }, { regno: 'Refused' }, { regno: 'sarkar poramboke' },
  { regno: 'sarkar porambolm' }, { refusal: 'RFL/1' }, { regno: '1234', refusal: 'RFL/1' }, { regno: '1234', statusOv: 'Returned' }, { refusal: 'RFL/1', statusOv: 'Registered' }];
const patta = Array(26).fill('').map((_, i) => 'P' + (i + 1));
// One paste of each kind, with what the government site gives: [kind, nature, what is chosen under "Paste into", text].
const pastes = [
  ['patta', 'Sale', 'ex', patta.join('\t')],
  ['previous registrations', 'Sale', 'ex', table(['1', 'R/Sample/BOOK 1/12/2025', '01-02-2025', 'Sale', 'Person One', 'Person Two', '0', '0', 'Yes'])],
  ['executants', 'Sale', 'ex', table(['1', 'Person One', '50', 'Male', 'Individual', '0000000001'], ['2', 'Person Two', '40', 'Female', 'Individual', '0000000002'])],
  ['claimants', 'Sale', 'cl', table(['1', 'Person Three', '30', 'Male', 'Individual', '0000000003'])],
  ['representative and GPA', 'Sale', 'rp', lines(table(['Representative Name'], ['1', 'Person Four', 'Power Agent', 'Executant', 'Person One', '0000000004']), 'GPA Details', table(['1', 'Executant', 'Person One', 'Person Four', '55/2020', 'Sample Office', '02-Feb-2020']))],
  ['witnesses', 'Sale', 'wt', table(['Witness Type'], ['1', 'Person Five', '45', 'Male', 'Execution', '0000000005', 'Voter Card', 'ABC1', 'Yes'])],
  ['property', 'Sale', 'ex', table(['Property Type'], ['1', 'Land', 'Sample Office', 'SAMPLE', '0', '1200 Sq.Ft', '10/1', '50,00,000', 'Full'])],
  ['survey', 'Sale', 'ex', table(['Survey Type'], ['1', 'Survey Number', '10/1', '2400 Sq.Ft', '2400 Sq.Ft', '1200 Sq.Ft', '50,00,000'])],
  ['old survey numbers', 'Sale', 'ex', table(['Sr. No.', 'Survey No. / Sub Division No.', 'Old Survey No.', 'Pymash No.', 'Town Survey No.', 'Street'], ['1', '10/1', '9/1', '8', '7', 'First Street'])],
  ['building', 'Sale', 'ex', lines('Building Name', '1', '12', 'Sample House', '10')],
  ['property location', 'Sale', 'ex', lines('Property Location', 'Registration Village', 'SAMPLE', 'Taluk', 'SAMPLE TALUK', 'Pincode', '600000')],
  ['building details', 'Sale', 'ex', lines('Door No.', '12', 'Tax Receipt No.', 'T-1', 'Building Name', 'Sample House')],
  ['linear measurement', 'Sale', 'ex', lines('Linear Measurement Details', 'Boundary Shape', 'Regular', 'North Measurement', '30', 'East Measurement', '40')],
  ['boundaries', 'Sale', 'ex', lines('What is in the North', 'Road', 'What is in the South', 'House of Person Six', 'What is in the East', 'Plot 1', 'What is in the West', 'Plot 2')],
  ['loan', 'Receipt', 'ex', lines('Loan Details', 'Loan Amount as per document', '5,00,000')],
  ['PAN', 'Sale', 'ex', table(['PAN Card/Form 60'], ['1', 'Person One', 'Executant', 'PAN Card', 'ABCDE1234F', '-', '-', 'Yes'])],
  ['supporting details', 'Sale', 'ex', table(['Supporting Details'], ['1', 'Person One', 'Identity', 'Uidai', '0000', '-', '-', '-', '-', '-', 'No'])],
  ['previous document', 'Sale', 'ex', lines('1', 'R/Sample/BOOK 1/13/2024')],
  ['other details', 'Sale', 'ex', lines('Execution Date', '01-Dec-2026', 'Number of duplicate copies presented', '1', 'No. of CD Copy', '0')],
  ['EC detail', 'Sale', 'ex', table(['EC Detail Link', 'Start Date - End Date'], ['1', 'EC/1/2026', '01-01-2000 - 01-01-2026', '1'])],
  ['previous document with remarks', 'Sale', 'ex', table(['Previous Document', 'Document Remarks'], ['1', 'R/Sample/BOOK 1/14/2023', 'None', 'No'])],
  ['patta number', 'Sale', 'ex', table(['Sr. No.', 'Schedule Code', 'Patta No.'], ['1', 'S1', '321', '10/1'])],
  ['FMB sketch', 'Sale', 'ex', table(['FMB /TSLR sketch'], ['1', 'S1', '10/1', 'View'])],
  ['valuation', 'Sale', 'ex', due(350000, 100000)],
  ['remark', 'Sale', 'ex', 'The property is a house with a small garden behind it and a wall around it.'],
  ['signatures', 'Sale', 'ex', lines('Presenter/ Return To Party', 'Thumb Impression and Photo', 'Executant', '1', 'Person One', 'Yes')],
  ['name check', 'Sale', 'ex', lines('Executant Verification', 'Schedule 1', '10/1', 'Person One', 'Person One', '100', 'Yes')],
  ['TP number', '', 'ex', 'Step 2 for Deed of Settlement [TP/100000009/2026]'],
];
const sums = [['30l', '1.5cr', '10%'], ['30,00,000', '20,00,000', '50,000'], ['49,50,000', '50,000'], ['1cr', '1,01,010'], ['30,00,000', '20,00,000'], ['49,00,000', '99,999'], ['49,00,000', '1,00,000'], ['5k'], ['7%*29027000'], ['(2+3)*4', '10/4'], ['2c', '1cr']];
const guideline = [['', '', ''], [1, '', ''], ['', 1, ''], ['', 2, ''], ['', '', 'jj'], ['', '', 'n.a.g-ar'], [2, '', 'street']];
const row = (type, cls, area, age, basis = 'sba') => ({ type, cls, area, age, basis });
const worksheets = [
  { place: 0, kind: 'house', gv: '4500', extent: '1200', land: '5400000', building: '100', rows: [row(null, 0, 1000, 10), row(null, 1, 500.5, 0)] },
  { place: 1, kind: 'house', gv: '4500', extent: '1200', land: '5400000', building: '99999999', rows: [row(null, 0, 1000, 10)] },
  { place: 2, kind: 'house', gv: '1000', extent: '10.5', land: '10499', building: '99999999', rows: [row(null, 0, 1000, 10)] },
  { place: 0, kind: 'apartment', gv: '', extent: '', land: '', building: '1', rows: [row(1, 0, 800, 5, 'carpet'), row(0, 0, 1600, 3)] },
  { place: 2, kind: 'godown', gv: '10', extent: '3', land: '', building: '', rows: [row(null, 0, 5000, 61)] },
];

(async () => {
  const browser = await chromium.launch(), p = await browser.newPage(), errors = [], seen = {}; require('./waits.js')(p);
  p.on('pageerror', e => errors.push(e.message)); p.on('dialog', d => d.accept());
  await p.route(/^https?:/, r => r.abort());
  await p.goto('file://' + SHEET);
  const fresh = nature => p.evaluate(nature => { document.getElementById('pvClear').click(); window.__svSet([]); window.__nsSet([]); const n = document.getElementById('pvNature'); n.value = nature; n.dispatchEvent(new Event('change')); }, nature);
  const paste = (stage, text) => p.evaluate(([stage, text]) => { document.getElementById('pvStage').value = stage; document.getElementById('pvPaste').value = text; document.getElementById('pvShow').click(); }, [stage, text]);
  const fee = () => p.evaluate(() => ({ duty: document.getElementById('feSp').value, fee: document.getElementById('feRp').value, result: document.getElementById('feOut').textContent, note: document.getElementById('feNote').textContent, check: document.getElementById('feCross').textContent }));

  seen.fees = [];
  for (const c of fees) {
    await fresh(c.nature);
    await p.evaluate(c => {
      const set = (id, v, event) => { const e = document.getElementById(id); if (e.type === 'checkbox') e.checked = v; else e.value = v; e.dispatchEvent(new Event(event)); };
      // The original kept the percentages of the entry before. That was a fault, so they are emptied here.
      document.getElementById('feSp').value = document.getElementById('feRp').value = '';
      set('feRel', c.relation, 'change'); set('feShare', !!c.of, 'change'); set('feSn', c.of || '', 'input'); set('feSd', c.parts || '', 'input'); set('feVal', c.value, 'input');
    }, c);
    seen.fees.push({ ...c, ...await fee() });
  }
  seen.checks = {};
  for (const name in checks) {
    await fresh('Sale'); await p.fill('#docCheck #feVal', '50,00,000').catch(() => {});
    await p.evaluate(() => { const v = document.getElementById('feVal'); v.value = '50,00,000'; v.dispatchEvent(new Event('input')); const s = document.getElementById('feShare'); s.checked = false; s.dispatchEvent(new Event('change')); });
    await paste('ex', checks[name]); await p.evaluate(() => document.getElementById('feShare').dispatchEvent(new Event('change')));
    seen.checks[name] = (await fee()).check;
  }
  seen.statuses = await p.evaluate(rows => rows.map(r => [r, window.__dcStatus(r)]), statuses);
  seen.pastes = {};
  for (const [kind, nature, stage, text] of pastes) {
    await fresh(nature); await paste(stage, text);
    seen.pastes[kind] = await p.evaluate(() => {
      const held = {}, empty = {};
      for (const k of ['pv', 'dd', 'pt', 'ptCl', 'ptRp', 'ptWt', 'rp', 'wt', 'pr', 'sv', 'ns', 'bd', 'pl', 'bf', 'lm', 'ln', 'bn', 'pn', 'sd', 'pd', 'od', 'po', 'ec', 'pa', 'fm', 'dv', 'rm', 'sg', 'ev']) {
        const v = window['__' + k.slice(0, 2) + 'Get' + k.slice(2)](), t = JSON.stringify(v);
        if (/[^\s"{}[\],:]/.test(t.replace(/"\w+":/g, '').replace(/null|false/g, ''))) held[k] = v;
      }
      return { says: document.getElementById('pvStatus').textContent, tp: document.getElementById('pvTp').value, nature: document.getElementById('pvNature').value, held };
    });
  }
  seen.tokens = await p.evaluate(() => {
    const $ = id => document.getElementById(id), put = t => { $('tkPaste').value = t; $('tkAdd').click(); return [$('tkMsg').textContent, window.__tokens ? JSON.parse(localStorage.todayTokens).map(x => [x.tp, x.nature, x.status, x.date]) : 0]; };
    const one = 'TP/1/2026\tSale\tPending\t1-Dec-2026', two = 'TP/2/2026\tGift\tPending\t1-Dec-2026';
    return [put(one), put(one + '\n' + two), put(two), put('nothing')].map(x => x[1]);
  });

  await p.evaluate(() => document.querySelector('.tab-btn[data-tab="calc"]').click());
  seen.sums = [];
  for (const list of sums) {
    await p.evaluate(() => document.getElementById('ccClr').click());
    for (const x of list) { await p.fill('#ccExpr', x); await p.press('#ccExpr', 'Enter'); }
    await p.click('#ccSale');
    seen.sums.push([list, await p.evaluate(() => ['ccRes', 'ccTds', 'ccSd'].map(i => { const e = document.getElementById(i); return e.hidden ? '' : e.textContent; }))]);
  }
  seen.guideline = await p.evaluate(sets => sets.map(([area, cls, street]) => {
    const $ = id => document.getElementById(id); // 1 is the first name in the list
    $('gvAreaFilter').selectedIndex = area || 0; $('gvClassFilter').selectedIndex = cls || 0; $('gvStreetSearch').value = street;
    $('gvAreaFilter').dispatchEvent(new Event('change')); $('gvStreetSearch').dispatchEvent(new Event('input'));
    const first = $('gvBody').rows[0];
    return [$('gvAreaFilter').value, $('gvClassFilter').value, street, $('gvResultCount').textContent, first ? [...first.cells].map(c => c.textContent) : null];
  }), guideline);

  await p.evaluate(() => document.querySelector('.tab-btn[data-tab="buildInsp"]').click());
  const page = await (await p.waitForSelector('#biFrame')).contentFrame();
  await page.waitForSelector('.tab[data-tab="check"]');
  seen.worksheets = await page.evaluate(sets => sets.map(c => {
    const $ = s => document.querySelector(s), set = (e, v, event = 'input') => { e.value = v; e.dispatchEvent(new Event(event, { bubbles: true })); };
    window.confirm = () => true; $('.tab[data-tab="check"]').click(); $('#ckReset').click();
    set($('#ck_loc'), c.place, 'change'); set($('#ck_btype'), c.kind, 'change');
    while (document.querySelectorAll('#ckItems tbody tr').length < c.rows.length) $('#ckAdd').click();
    c.rows.forEach((r, i) => {
      const at = f => document.querySelectorAll('#ckItems tbody tr')[i].querySelector(`[data-f="${f}"]`);
      if (r.type !== null) set(at('type'), at('type').options[r.type].value);
      if (at('cls').options.length > r.cls) set(at('cls'), at('cls').options[r.cls].value);
      if (at('basis')) set(at('basis'), r.basis);
      set(at('area'), r.area); set(at('age'), r.age);
    });
    for (const [id, v] of [['gv', c.gv], ['ext', c.extent], ['dland', c.land], ['doc', c.building]]) set($('#ck_' + id), v);
    return { ...c, values: [...document.querySelectorAll('#ckItems tbody tr')].map(r => ['rate', 'dep', 'val'].map(o => r.querySelector(`[data-o="${o}"]`).textContent)),
      total: ['ck_area', 'ck_cnt', 'ck_bv', 'ck_land', 'ck_val', 'ck_words'].map(i => $('#' + i).textContent), says: $('#ck_cmp').textContent.replace(/\s+/g, ' ').trim() };
  }), worksheets);

  if (take) fs.writeFileSync(KEPT, JSON.stringify(seen, null, 1) + '\n');
  else {
    const kept = JSON.parse(fs.readFileSync(KEPT, 'utf8')), same = (name, a, b) => ok(name, JSON.stringify(a) === JSON.stringify(b), { original: a, now: b });
    kept.fees.forEach((c, i) => same(`fees: ${c.nature}, ${c.relation === 'f' ? 'family' : 'not family'}${c.of ? `, share ${c.of}/${c.parts} of ${c.value}` : ''}`, c, seen.fees[i]));
    for (const k in kept.checks) same('fees against the valuation: ' + k, kept.checks[k], seen.checks[k]);
    kept.statuses.forEach((c, i) => same(`Work List status of ${JSON.stringify(c[0])}: ${c[1]}`, c, seen.statuses[i]));
    for (const k in kept.pastes) same('paste: ' + k, kept.pastes[k], seen.pastes[k]);
    same('Today Token takes each number once', kept.tokens, seen.tokens);
    kept.sums.forEach((c, i) => same('Calculator: ' + c[0].join(' and '), c, seen.sums[i]));
    kept.guideline.forEach((c, i) => same('Guideline Value: ' + (c.slice(0, 3).filter(Boolean).join(', ') || 'no filter'), c, seen.guideline[i]));
    kept.worksheets.forEach((c, i) => same(`Check worksheet ${i + 1}: ${c.kind}, place ${c.place}`, c, seen.worksheets[i]));
    ok('every kind is there', Object.keys(kept).every(k => Object.keys(kept[k]).length === Object.keys(seen[k]).length));
  }
  if (take || errors.length) console.log(errors);
  await browser.close();
})().catch(e => { console.error(e); process.exit(1); });
