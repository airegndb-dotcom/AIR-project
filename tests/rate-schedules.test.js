// The inspection page with a second rate schedule, as the office server gives it. All its rates are invented.
const path = require('path'), { chromium } = require('playwright'), python = require('./python.js');
const SHEET = 'file://' + path.join(__dirname, '../dist/Lease_Calculation_Sheet.html'), OUT = path.join(__dirname, '../dist/test-output/rate-schedules.docx');
let bad = 0; const ok = (name, good, seen) => { if (!good) bad++; console.log((good ? 'PASS ' : 'FAIL ') + name + (good ? '' : ' ' + JSON.stringify(seen))); };
const text = f => python.read(`import zipfile,re,sys,html
x=zipfile.ZipFile(sys.argv[1]).read('word/document.xml').decode()
print(html.unescape(re.sub('<[^>]+>','',x)))`, f);
const OLD = '16.08.2025 to 15.08.2026', NEW = '16.08.2026 to 15.08.2027', REF = 'Proc. No. TEST/1/2026 <b>dated</b> 01.08.2026';

(async () => {
  const b = await chromium.launch(), errors = [];
  const open = async schedules => {
    const c = await b.newContext({ acceptDownloads: true }); await c.route(/^https?:/, r => r.abort());
    if (schedules) await c.addInitScript(s => { window.__rateHistory = s; }, schedules);
    const p = await c.newPage(); require('./waits.js')(p); p.on('pageerror', e => errors.push(e.message));
    const load = async () => {
      await p.goto(SHEET); await p.click('.tab-btn[data-tab="buildInsp"]');
      await p.waitForFunction(() => { const w = document.getElementById('biFrame').contentWindow; return w && w.__biSave && w.document.readyState === 'complete'; });
      const f = p.frames().find(f => f !== p.mainFrame());
      await f.evaluate(() => { window.print = () => {}; window.confirm = t => !/^Printed/.test(t); });
      return f;
    };
    return { p, load, f: await load() };
  };
  const state = f => f.evaluate(() => ({ rate: $('#items [data-o="rate"]').textContent, value: $('#t_val').textContent, period: $('.period b').textContent, ref: $('#rateRef').textContent, table: $('#ref td + td').textContent, check: $('#ckItems [data-o="rate"]').textContent, note: $('#rateNote').hidden ? '' : $('#rateNote').textContent, basis: (buildReport(), $('#report .basis').textContent) }));
  // 1,000 sq.ft of RCC framed (E), new.
  const fill = async (f, doc, date) => { await f.evaluate(() => doReset()); await f.fill('#f_date', date); await f.fill('#f_doc', doc); await f.locator('#f_doc').blur(); await f.locator('#items [data-f="area"]').fill('1000'); return state(f); };

  // ---- Offline: nothing else than the built-in rates ----
  let { f } = await open();
  const plain = await fill(f, '1', '2026-01-15'), late = await fill(f, '1', '2026-09-01');
  ok('offline: built-in rates and their period', plain.rate === '₹ 2,380.00' && plain.period === OLD && !plain.note && plain.basis === 'Valuation as per Common Schedule of Plinth Area Rates, TNPWD Proc. No. HDO(B)/65325/2001 dt. 07.08.2025, for the period ' + OLD, plain);
  ok('offline: a later date keeps them, with the warning', late.rate === plain.rate && late.note === '⚠ The date of inspection (01-09-2026) is outside the rate period ' + OLD + '. The building rates may be out of date. Check the date. If it is right, ask your administrator, or whoever gave you this sheet, for the new rates before you use the value.', late);
  await f.click('#saveBtn');
  ok('offline: a saved entry has nothing new in it', !('rates' in await f.evaluate(() => entries[0])));
  const saved = await f.evaluate(() => entries[0]);
  const rates = await f.evaluate(() => Object.fromEntries(Object.entries(TYPES).map(([k, t]) => [k, [0, 1, 2].map(i => t.classes.map(c => c.rates[i] + 100))])));

  // ---- With a second schedule ----
  const two = await open([{ key: '2026-08-16#1', from: '2026-08-16', to: '2027-08-15', ref: REF, rates }]); f = two.f;
  for (const [date, rate, period, warned] of [['2025-08-15', 2380, OLD, true], ['2026-08-15', 2380, OLD, false], ['2026-08-16', 2480, NEW, false], ['2027-08-15', 2480, NEW, false], ['2027-08-16', 2480, NEW, true]]) {
    const s = await fill(f, '1', date);
    ok(`${date}: rate, value, period and warning`, s.rate === `₹ ${rate.toLocaleString('en-IN')}.00` && s.value === `₹ ${(rate * 1000).toLocaleString('en-IN')}` && s.period === period && /outside the rate period/.test(s.note) === warned, s);
    ok(`${date}: report, rate table and Check worksheet agree`, s.basis.endsWith(period) && s.basis.includes(period === NEW ? REF : 'dt. 07.08.2025') && s.table === `${(rate - 250).toLocaleString('en-IN')}.00` && s.check === s.rate, s);
  }
  let s = await fill(f, '2', '');
  ok('no date: the built-in rates, and it says so', s.rate === '₹ 2,380.00' && /No date of inspection/.test(s.note), s);
  s = await fill(f, '3', '2026-09-01');
  const [d] = await Promise.all([two.p.waitForEvent('download'), f.click('#wordBtn')]); await d.saveAs(OUT);
  const word = text(OUT);
  ok('the Word report names the schedule used', word.includes(REF) && word.includes(NEW) && !word.includes(OLD) && !word.includes('65325'), word.slice(0, 600));
  await f.click('#saveBtn');
  ok('a new entry records its schedule', await f.evaluate(() => entries[0].rates) === '2026-08-16#1');

  // ---- An entry saved before the second schedule was there ----
  const again = async () => { await f.click('.tab[data-tab="entries"]'); await f.click('#entries [data-open="0"]'); return state(f); };
  await f.evaluate(e => { entries = [e]; persist(); renderEntries(); }, saved);
  s = await again();
  ok('an earlier entry opens with the figures it was saved with', s.value === '₹ 23,80,000' && s.period === OLD && /saved with the building rates for/.test(s.note), s);
  ok('opening changes nothing in the saved entry', JSON.stringify(await f.evaluate(() => entries[0])) === JSON.stringify(saved));
  await f.evaluate(() => window.__biSave()); f = await two.load(); s = await state(f);
  ok('also after the page is loaded again', s.value === '₹ 23,80,000' && s.period === OLD, s);
  await f.click('#rateNew'); s = await state(f);
  ok('a button changes it to the rates for its date', s.value === '₹ 24,80,000' && s.period === NEW && !s.note && s.check === '₹ 2,480.00', s);
  s = await again(); await f.fill('#f_date', '2026-09-02'); s = await state(f);
  ok('so does another date', s.value === '₹ 24,80,000' && s.period === NEW, s);

  // ---- The second schedule had a mistake: it is withdrawn, and a third one has the same days ----
  const wrong = { key: '2026-08-16#1', from: '2026-08-16', to: '2027-08-15', ref: 'Withdrawn order', withdrawn: true, rates };
  const right = { key: '2026-08-16#2', from: '2026-08-16', to: '2027-08-15', ref: REF, withdrawn: false, rates: JSON.parse(JSON.stringify(rates), (k, v) => typeof v === 'number' ? v + 20 : v) };
  const made = { ...saved, docFull: '9/2026', doc: '9', rates: wrong.key, value: 2480000 };
  for (const [name, sets, rate, period] of [['replaced', [wrong, right], '₹ 2,500.00', NEW], ['not replaced yet', [wrong], '₹ 2,380.00', OLD]]) {
    f = (await open(sets)).f; s = await fill(f, '8', '2026-09-01');
    ok(name + ': new figures do not use withdrawn rates', s.rate === rate && s.period === period && !/withdrawn/.test(s.note), s);
    await f.evaluate(e => { entries = [e]; persist(); renderEntries(); }, made); s = await again();
    ok(name + ': an entry made with them keeps its figures, and it says so', s.value === '₹ 24,80,000' && s.ref === 'Withdrawn order' && /have been withdrawn since/.test(s.note), s);
    await f.evaluate(() => { entries[0].rates = '2026-08-16'; renderEntries(); }); s = await again();
    ok(name + ': also one that kept only the first day', s.value === '₹ 24,80,000' && s.ref === 'Withdrawn order', s);
    await f.click('#rateNew'); s = await state(f);
    ok(name + ': the button changes it to the rates in use', s.rate === rate && s.period === period, s);
  }

  // ---- An entry left on screen, while schedules change and the sheet is opened again ----
  const page = await b.newContext(), tab = await page.newPage(); require('./waits.js')(tab); tab.on('pageerror', e => errors.push(e.message));
  await page.route(/^https?:/, r => r.abort());
  // Playwright can only add scripts, so the newest one counts.
  const reopen = async sets => {
    await page.addInitScript(s => { window.__rateHistory = s; }, sets);
    await tab.goto(SHEET); await tab.click('.tab-btn[data-tab="buildInsp"]');
    await tab.waitForFunction(() => { const w = document.getElementById('biFrame').contentWindow; return w && w.__biSave && w.document.readyState === 'complete'; });
    f = tab.frames().find(x => x !== tab.mainFrame()); await f.evaluate(() => { window.print = () => {}; window.confirm = t => !/^Printed/.test(t); }); return state(f);
  };
  const leave = () => f.evaluate(() => window.__biSave());
  const first = { ...wrong, ref: REF, withdrawn: false };
  for (const how of ['opened', 'saved']) {
    // Made with the built-in rates, when there were no others.
    await reopen(null); await fill(f, '20', '2026-09-01'); await f.click('#saveBtn');
    if (how === 'opened') { await f.evaluate(() => doReset()); await again(); }
    await leave(); s = await reopen([first]);
    ok(how + ' with the only rates there were: later rates do not change it', s.value === '₹ 23,80,000' && s.period === OLD && /saved with the building rates for/.test(s.note), s);
    // Made with the second schedule while it was in use.
    s = await fill(f, '21', '2026-09-01'); await f.click('#saveBtn');
    if (how === 'opened') { await f.evaluate(() => doReset()); s = await again(); }
    ok(how + ' with the rates in use: no note', s.value === '₹ 24,80,000' && !s.note, s);
    await leave(); s = await reopen([wrong, right]);
    ok(how + ' with rates that are withdrawn later: the figures and a note stay', s.value === '₹ 24,80,000' && /have been withdrawn since/.test(s.note), s);
    await f.click('#saveBtn');
    ok(how + ': saving it again changes nothing', await f.evaluate(() => { const e = entries.find(x => x.doc === '21'); return e.value === 2480000 && e.rates === '2026-08-16#1'; }));
    await f.click('#rateNew'); await leave(); s = await reopen([wrong, right]);
    ok(how + ': the button is remembered too', s.value === '₹ 25,00,000' && !s.note, s);
  }
  // Only what was saved keeps its rates.
  await f.evaluate(() => { entries = []; persist(); renderEntries(); });
  for (const [name, change] of [['never saved', () => {}], ['another date', () => f.fill('#f_date', '2026-09-02')], ['cleared', () => fill(f, '30', '2026-09-01')]]) {
    await reopen([first]); await fill(f, '30', '2026-09-01'); if (name !== 'never saved') await f.click('#saveBtn');
    await change(); await leave(); s = await reopen([wrong, right]);
    ok(name + ': the form takes the new rates', s.value === '₹ 25,00,000' && !s.note, s);
  }
  ok('no page errors', !errors.length, errors);
  await b.close(); if (bad) process.exitCode = 1;
})().catch(e => { console.error(e); process.exit(1); });
