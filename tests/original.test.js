// The rules the owner did not ask to change must give what the original sheet gave. original_cases.json
// holds the figures of original/Original.html, taken once. To take them again:
// node tests/original.test.js take. All names and numbers are invented.
const path = require('path'), fs = require('fs'), { chromium } = require('playwright'), python = require('./python.js');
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
      total: ['ck_area', 'ck_cnt', 'ck_bv', 'ck_land', 'ck_val', 'ck_words'].map(i => $('#' + i).textContent), says: [...$('#ck_cmp').querySelectorAll('.sr')].reduce((t, e) => t.replace(e.textContent, ''), $('#ck_cmp').textContent).replace(/\s+/g, ' ').trim() };
  }), worksheets);

  // Building Inspection with a part share: every figure on the screen, not only the printed ones.
  seen.shares = await page.evaluate(() => [['1', '3', 'house'], ['2', '7', 'apartment'], ['5', '3', 'house'], ['', '', 'house']].map(([of, parts, kind]) => {
    const $ = s => document.querySelector(s), set = (s, v, event = 'input') => { const e = $(s); if (e.type === 'checkbox') e.checked = v; else e.value = v; e.dispatchEvent(new Event(event, { bubbles: true })); };
    window.confirm = () => true; $('#resetBtn').click(); set('#f_btype', kind, 'change');
    set('#f_extent', '1201'); set('#f_gv', '7103'); set('#f_share', true, 'change'); set('#f_sn', of); set('#f_sd', parts);
    $('#addRow').click(); [['851.5', '11'], ['403', '4']].forEach((v, i) => ['area', 'age'].forEach((f, k) => { const e = document.querySelectorAll('#items tbody tr')[i].querySelector(`[data-f="${f}"]`); e.value = v[k]; e.dispatchEvent(new Event('input', { bubbles: true })); }));
    return [of, parts, kind, Object.fromEntries([...document.querySelectorAll('[id^="sh_"],[id^="o_"]')].map(e => [e.id, e.textContent.replace(/\s+/g, ' ').trim()]))];
  }));

  // A street of the list brings its guideline value and class.
  seen.streets = await page.evaluate(() => {
    const $ = s => document.querySelector(s), set = (s, v, event) => { $(s).value = v; $(s).dispatchEvent(new Event(event, { bubbles: true })); };
    window.confirm = () => true; $('#resetBtn').click();
    const out = [];
    for (const village of [...$('#f_village').options].map(o => o.value).filter(Boolean).slice(0, 3)) for (const i of [0, 5]) {
      set('#f_village', village, 'change'); set('#f_street', 'nagar', 'input');
      document.querySelectorAll('#streetList li')[i].dispatchEvent(new MouseEvent('mousedown', { bubbles: true, cancelable: true }));
      out.push([village, $('#f_street').value, $('#f_gv').value.replace(/,/g, ''), $('#f_street').dataset.cls, $('#streetNote').textContent]);
    }
    return out;
  });

  // Two saved inspections, one of them short: the list of entries and what is kept for the office.
  seen.inspections = await page.evaluate(async () => {
    const $ = s => document.querySelector(s), set = (s, v, event = 'input') => { const e = $(s); if (e.type === 'checkbox') e.checked = v; else e.value = v; e.dispatchEvent(new Event(event, { bubbles: true })); };
    window.print = () => {}; window.confirm = () => true;
    for (const [doc, land, building] of [['11', '10,00,000', '5,00,000'], ['12', '9,99,00,000', '9,99,00,000']]) {
      $('#resetBtn').click(); set('#f_doc', doc); set('#f_date', '2026-05-10', 'change'); set('#f_btype', 'house', 'change'); set('#f_extent', '1201'); set('#f_gv', '7103'); set('#f_dland', land); set('#f_dbldg', building);
      $('#addRow').click(); [['851.5', '11'], ['403', '4']].forEach((v, i) => ['area', 'age'].forEach((f, k) => { const e = document.querySelectorAll('#items tbody tr')[i].querySelector(`[data-f="${f}"]`); e.value = v[k]; e.dispatchEvent(new Event('input', { bubbles: true })); }));
      $('#saveBtn').click(); await new Promise(r => setTimeout(r, 100));
    }
    return [[...document.querySelectorAll('#entries tbody tr')].map(r => [...r.cells].slice(0, -1).map(c => c.textContent.replace(/\s+/g, ' ').trim()).join(' | ')),
      entries.map(e => [e.docFull, e.area, e.value, e.land, e.total, e.comp])];
  });

  // From here on: what a document adds up to, the lists and their files.
  const press = s => p.evaluate(s => document.querySelector(s).click(), s);
  const type = (s, v, event = 'input') => p.evaluate(([s, v, event]) => { const e = document.querySelector(s); e.value = v; e.dispatchEvent(new Event(event, { bubbles: true })); }, [s, v, event]);
  const file = async s => { const [d] = await Promise.all([p.waitForEvent('download'), press(s)]); return d.path(); };
  // A leading ' that keeps a spreadsheet from running a text as a formula is no change of the figures.
  const csv = async s => fs.readFileSync(await file(s), 'utf8').replace(/^\uFEFF/, '').trim().split(/\r?\n/).map(l => (l.match(/("([^"]|"")*"|[^,]*)(,|$)/g) || [])
    .map(c => c.replace(/,$/, '').replace(/^"|"$/g, '').replace(/""/g, '"').replace(/^'(?=[=+\-@\t])/, '').replace(/\d\d-\d\d-\d{4},? \d\d:\d\d.*/, 'now')).join(' | '));
  await press('.tab-btn[data-tab="docCheck"]'); await fresh('Settlement');
  seen.life = await p.evaluate(() => [['2026-10-01', '2026-10-31'], ['2026-10-01', '2026-11-01'], ['2026-10-01', '2026-10-01'], ['2026-10-02', '2026-10-01'], ['2028-02-01', '2028-03-03']].map(([date, asOn]) => {
    window.__raSet({ opt: '1', date, asOn }); return [date, asOn, document.getElementById('raResult').textContent, document.getElementById('raLifeWrap').hidden];
  }));
  await p.evaluate(patta => {
    window.__raSet({ asOn: '2026-12-31' }); // else the day of the test is in the file
    window.__pvSet([patta.map((v, i) => i === 18 ? '2' : i === 19 ? '45.5' : v)]);
    window.__prSet([['1', 'Land', 'S', 'V', '0', '1200 Sq.Ft', '10/1', '50,00,000', 'Full'], ['2', 'Land', 'S', 'V', '0', '1300 Sq.Ft', '10/2', '20,00,001', 'Full']]);
    window.__ptSet([['1', 'Person "One", A', '50', 'Male', 'Individual', '0000000001']]);
    document.getElementById('pvTp').value = 'TP/5/2026';
  }, patta);
  await p.waitForTimeout(900); // the fee follows the properties a moment later
  seen.property = { extent: (await p.textContent('#pvOut')).match(/[\d,.]+\s*(?:sq\.?\s*ft|sq\.?\s*m\w*|ares?)/gi), value: await p.inputValue('#feVal'), ...await fee() };
  await press('#pvSave');
  await p.evaluate(rows => {
    const list = window.__dcRows(); while (list.length > 1) list.pop();
    rows.forEach((r, i) => { document.getElementById('dcAdd').click(); Object.assign(list[list.length - 1], { tp: 'TP/' + (i + 10) + '/2026', remark: 'remark ' + i, ...r }); });
    document.getElementById('dcSearch').dispatchEvent(new Event('input'));
  }, statuses);
  seen.lists = { count: (await p.textContent('#dcStats')).replace(/\s+/g, ' ').trim(), work: await csv('#dcCsv'), entries: await csv('#seCsv') };
  const printed = () => p.evaluate(() => [document.querySelector('#dcPrintArea p').textContent, ...[...document.querySelectorAll('#dcPrintArea tr')].map(r => [...r.cells].map(c => c.textContent.trim()).join(' | '))]);
  await type('#dcStatus', 'Registered', 'change'); await press('#dcPrint'); seen.lists.workPrint = await printed(); await type('#dcStatus', '', 'change');
  await p.evaluate(() => { const l = window.__tokens(); l.length = 0; });
  await type('#tkPaste', 'TP/1/2026\tSale\tPending\t2-Dec-2026\nTP/2/2026\tGift\tPending\t1-Dec-2026\nTP/3/2026\tSale\tRegistered\t2-Dec-2026'); await press('#tkAdd');
  await press('#tkGen'); seen.lists.report = await p.evaluate(() => [...document.querySelectorAll('#tkReport tr')].map(r => [...r.cells].map(c => c.textContent.trim()).join(' | ')).concat(document.querySelector('#tkReport').textContent.match(/\d+ documents \u00b7 \d+ days/)?.[0] ?? null));
  await press('#tkRepPrint'); seen.lists.tokenPrint = await printed();
  seen.lists.tokens = await csv('#tkRepCsv');

  // Target and Daily Feed, with another figure in every box.
  await press('.tab-btn[data-tab="target"]');
  const text = s => p.evaluate(s => [...document.querySelectorAll(s + ' tr')].map(r => [...r.cells].map(c => c.querySelector('input') ? c.querySelector('input').value : c.textContent.replace(/\s+/g, ' ').trim()).join(' | ')), s);
  const fill = (s, first, step) => p.evaluate(([s, first, step]) => { const n = document.querySelectorAll(s).length; for (let i = 0; i < n; i++) { const e = document.querySelectorAll(s)[i]; e.value = String(first + i * step); e.dispatchEvent(new Event('input', { bubbles: true })); } return n; }, [s, first, step]);
  const state = () => p.evaluate(() => [targetPeriod.value, dailyDaySelect.options.length, ...[targetDocsRows, targetStampRows, targetFeeRows].map(rows => rows.map(r => [r.v1, r.v2]))]);
  const T = seen.target = {}, NEW_TARGET = '#targetDocsBody tr td:nth-child(2) input, #targetStampBody tr td:nth-child(2) input, #targetFeeBody tr td:nth-child(2) input';
  const now = new Date(), month = String(now.getMonth() + 1).padStart(2, '0');
  await p.evaluate(() => { dailyDaySelect.innerHTML = ''; }); await type('#targetPeriod', `01-${month}-${now.getFullYear()} to`);
  ok('Daily Feed opens on today in the month of today', await p.inputValue('#dailyDaySelect') === String(now.getDate()), await p.inputValue('#dailyDaySelect'));
  await p.evaluate(() => { dailyDaySelect.value = '1'; });
  await type('#targetPeriod', '01-10-2026 to 31-10-2026 (October 2026)');
  await press('#target .subtab-btn:nth-child(2)'); await press('#dailyViewMonthBtn');
  T.boxes = await fill('#dailyMonthView tbody input', 3, 7); T.month = await text('#dailyMonthView');
  await press('#dailyViewDayBtn'); await type('#dailyDaySelect', '5', 'change'); T.day = [await text('#dailyDayView'), await p.textContent('#dayViewTotal')];
  await fill('#dailyDayView tbody input', 1000.25, 3); T.dayTyped = [await text('#dailyDayView'), await p.textContent('#dayViewTotal')];
  await press('#dailyViewMonthBtn'); T.monthAgain = (await text('#dailyMonthView')).filter(x => /^Monthly Total|^05-/.test(x));
  await press('#pushToTargetBtn'); await press('#target .subtab-btn:nth-child(1)'); T.pushed = await state();
  await fill(NEW_TARGET, 50021, 101); await fill('#targetRefBody tr:nth-child(1) td.num input', 1.5, 2); await fill('#targetRefBody tr:nth-child(2) td.num input', 11, 3);
  T.edit = await text('#targetEditView');
  await press('#generateTargetReportBtn'); T.report = await text('#targetReportView'); await press('#editTargetReportBtn');
  await press('#startNewMonthBtn'); T.november = await state(); T.closed = await text('#targetEditView');
  await type('#targetPeriod', '01-12-2026 to 31-12-2026 (December 2026)');
  await press('#target .subtab-btn:nth-child(2)'); await press('#dailyViewMonthBtn'); T.emptied = await text('#dailyMonthView');
  await fill('#dailyMonthView tbody input', 2, 5); await press('#pushToTargetBtn'); await press('#target .subtab-btn:nth-child(1)');
  await press('#startNewMonthBtn'); T.january = await state();
  T.days = [];
  for (const m of ['02-2027', '02-2028', '04-2027', '12-2027']) { await type('#targetPeriod', `01-${m} to`); T.days.push([m, (await state())[1]]); }

  // The Excel file of Guideline Value, read back: its size, the first rows and one with a composite value.
  await press('.tab-btn[data-tab="guideline"]'); await p.evaluate(() => { for (const i of ['gvAreaFilter', 'gvClassFilter']) { const e = document.getElementById(i); e.selectedIndex = 0; e.dispatchEvent(new Event('change')); } });
  await type('#gvStreetSearch', 'avenue');
  seen.excel = JSON.parse(python.read(`import zipfile,sys,json
import xml.etree.ElementTree as E
z=zipfile.ZipFile(sys.argv[1]);W='{http://schemas.openxmlformats.org/spreadsheetml/2006/main}'
one=lambda c:''.join(x.text or '' for x in c.iter() if x.tag in (W+'t',W+'v'))
r=[[c.get('r','')+'='+one(c) for c in x.iter(W+'c')] for x in E.fromstring(z.read('xl/worksheets/sheet1.xml')).iter(W+'row')]
print(json.dumps([len(r),r[:4],r[-1]]))`, await file('#gvXlsx')));

  // The Act is not in this copy, so a search is tried on invented pages.
  const ACT = path.join(__dirname, '../dist/test-output/act-' + (take ? 'original' : 'now') + '.html'), html = fs.readFileSync(SHEET, 'utf8'), at = /(id="actRegData">)[\s\S]*?(<\/script>)/;
  if (!at.test(html)) throw new Error('the pages of the Act were not found');
  const pages = [{ p: 1, s: '1', t: 'A lease of a house' }, { p: 2, s: '2', t: 'A House and its register' }, { p: 3, s: '', t: 'The register of a LEASE and a house' }];
  fs.mkdirSync(path.dirname(ACT), { recursive: true }); fs.writeFileSync(ACT, html.replace(at, (_, a, b) => a + JSON.stringify(pages) + b));
  await p.goto('file://' + ACT); await press('.tab-btn[data-tab="acts"]'); seen.act = [];
  for (const q of ['lease house', 'register', 'house REGISTER', 'lease sale', '']) {
    await type('#actSearch', q);
    seen.act.push([q, await p.evaluate(() => [...document.querySelectorAll('#actBody .act-page')].map(e => [e.id, [...e.querySelectorAll('mark')].map(m => m.textContent)]))]);
  }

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
    kept.shares.forEach((c, i) => same(`Building Inspection, share ${c[0] || '-'}/${c[1] || '-'}, ${c[2]}: every figure on the screen`, c, seen.shares[i]));
    same('Building Inspection: the guideline value of a street', kept.streets, seen.streets);
    same('Building Inspection: the list of saved entries', kept.inspections, seen.inspections);
    kept.life.forEach((c, i) => same(`life certificate, power of ${c[0]} on ${c[1]}`, c, seen.life[i].map(x => typeof x === 'string' ? x.replace(/ Correct one of them\.$/, '') : x))); // what to do was added since
    for (const k in kept.property) same('two properties and a patta: ' + k, kept.property[k], seen.property[k]);
    for (const k in kept.lists) same({ count: 'Work List: the counts', work: 'Work List: the CSV file', entries: 'Saved entries: the CSV file', report: 'Today Token: the report', tokens: 'Today Token: the CSV file', workPrint: 'Work List: the printed list, filtered', tokenPrint: 'Today Token: the printed report' }[k], kept.lists[k], seen.lists[k]);
    for (const k in kept.target) same('Target and Daily Feed: ' + k, kept.target[k], seen.target[k]);
    same('Guideline Value: the rows of the Excel file', kept.excel, seen.excel);
    kept.act.forEach((c, i) => same(`Act search: ${c[0] || 'nothing'}`, c, seen.act[i]));
    ok('every kind is there', Object.keys(kept).every(k => Object.keys(kept[k]).length === Object.keys(seen[k]).length));
  }
  if (take || errors.length) console.log(errors);
  await browser.close();
})().catch(e => { console.error(e); process.exit(1); });
