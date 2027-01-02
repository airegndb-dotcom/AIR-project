// Every number box, in every tab: the usual ways of writing an amount are read, everything else is marked and named, and
// nothing that was typed is dropped or changed in silence. The rule is in src/number-box.js.
if (!process.env.SHEET) require('./built.js');
const path = require('path'), fs = require('fs'), { chromium } = require('playwright'), python = require('./python.js');
const SHEET = 'file://' + path.resolve(process.env.SHEET || path.join(__dirname, '../dist/Lease_Calculation_Sheet.html'));
let bad = 0, n = 0; const ok = (name, good, seen) => { n++; if (!good) bad++; console.log((good ? 'PASS ' : 'FAIL ') + name + (good || seen === undefined ? '' : '  ' + JSON.stringify(seen).slice(0, 500))); };
const SAY = 'This cannot be read as a number. Write it like 100000, 1,00,000 or 2500.50.';
const READ = { '1,00,000': '100000', '1,00,000/-': '100000', '₹ 1,00,000': '100000', 'Rs. 1,00,000': '100000', 'Rs.1,00,000/-': '100000', '1 00 000': '100000', '1,00,000.50': '100000.50', '100000': '100000', '2500.5': '2500.5' };
const REFUSED = ['1.00.000', '1,5', '12abc', 'abc', '1,00,00', '5 lakh', 'Rs.'];

(async () => {
  const b = await chromium.launch(), errors = [], wait = ms => new Promise(r => setTimeout(r, ms));
  const open = async () => {
    const c = await b.newContext({ acceptDownloads: true, viewport: { width: 1366, height: 900 } }); await c.route(/^https?:/, r => r.abort());
    const p = await c.newPage(); require('./waits.js')(p); p.on('pageerror', e => errors.push(e.message)); p.said = []; p.on('dialog', d => { p.said.push(d.message()); d.accept(); });
    p.tab = t => p.click(`.tab-btn[data-tab="${t}"]`);
    p.inspection = async () => {
      await p.tab('buildInsp'); await p.waitForFunction(() => { const w = document.getElementById('biFrame').contentWindow; return w && w.__biSave && w.document.readyState === 'complete'; });
      const f = p.frames()[1]; await f.evaluate(() => { window.print = () => {}; }); return f;
    };
    p.type = async (f, sel, text) => { await f.locator(sel).first().click(); await p.keyboard.press('Control+A'); await p.keyboard.press('Delete'); await p.keyboard.type(text); };
    // As Chromium pastes into a one-line box: it tells the page first, then puts the lines on one line.
    p.paste = async (f, sel, text) => {
      await f.locator(sel).first().click(); await p.keyboard.press('Control+A');
      await f.evaluate(t => { if (document.activeElement.dispatchEvent(new InputEvent('beforeinput', { inputType: 'insertFromPaste', data: t, bubbles: true, cancelable: true }))) document.execCommand('insertText', false, t.replace(/[\r\n]+/g, ' ')); }, text);
    };
    p.word = async (f, button) => {
      await wait(120); const d = p.waitForEvent('download'); await f.click(button);
      const at = path.join(__dirname, '../dist/test-output/number-box.docx'); fs.mkdirSync(path.dirname(at), { recursive: true }); await (await d).saveAs(at);
      return python.read("import zipfile,re,sys,html\nx=zipfile.ZipFile(sys.argv[1]).read('word/document.xml').decode()\nprint(html.unescape(re.sub('<[^>]+>','',re.sub('</w:p>',chr(10),x))))", at);
    };
    await p.goto(SHEET); return p;
  };
  const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);
  const look = (f, sel) => f.evaluate(s => { const e = document.querySelector(s), id = e.getAttribute('aria-describedby'); return { value: e.value, note: id ? document.getElementById(id).textContent : '', marked: e.getAttribute('aria-invalid') === 'true' }; }, sel);
  const line = (f, sel) => f.evaluate(s => { const e = document.querySelector(s); return e && e.checkVisibility() ? e.textContent : ''; }, sel);
  const after = (f, sel) => f.evaluate(s => getComputedStyle(document.querySelector(s), '::after').content, sel);

  // ---- the same texts as the server ----
  const TEXTS = require('../server/offices/tests/amounts.json');
  let p = await open(); await p.tab('lease');
  const said = await p.evaluate(TEXTS => {
    const wrong = [], box = document.getElementById('inMonthlyRent'), pct = document.getElementById('inEscalation');
    const use = (e, t) => { e.focus(); e.select(); document.execCommand('insertText', false, t); return e.value; };
    for (const [t, n] of Object.entries({ ...TEXTS.read, ...TEXTS.sheet_only })) if (use(box, t) === '' || Number(box.value) !== n) wrong.push([t, box.value]);
    for (const t of [...TEXTS.refused, ...Object.keys(TEXTS.percent_only)]) if (use(box, t) !== '?' + t) wrong.push([t, box.value]);
    for (const [t, n] of Object.entries(TEXTS.percent_only)) if (Number(use(pct, t)) !== n) wrong.push([t, pct.value]);
    return wrong;
  }, TEXTS);
  ok('the sheet reads and refuses the same texts as the server', !said.length, said);
  await p.tab('calc'); for (const [t, n] of Object.entries(TEXTS.read)) { await p.fill('#ccExpr', t); const res = await p.textContent('#ccRes'); ok(`calculator, as on the server: ${t}`, Number(res.replace(/[=,\s]/g, '').replace('−', '-')) === n, res); }

  // ---- every box ----
  p = await open(); await p.tab('heir'); await p.tab('target'); await p.click('#targetLockToggleBtn'); await p.evaluate(() => document.getElementById('dailyViewMonthBtn').click());
  let f = await p.inspection();
  const every = f => f.evaluate(([READ, REFUSED]) => {
    // Boxes that are put away are shown first, so that each can be typed into.
    const show = () => { document.querySelectorAll('[hidden]').forEach(x => { x.hidden = false; }); document.querySelectorAll('[style*="none"]').forEach(x => { x.style.display = 'block'; }); };
    show(); document.querySelectorAll('#docCheck,#lease,#heir,#target,.subtabpanel,.dc-sub').forEach(x => { x.style.setProperty('display', 'block', 'important'); });
    // Not amounts: a document number, a page of the Act, and the calculator, which has its own tests below.
    const other = ['f_doc', 'actPg', 'ccExpr'];
    const lost = [...document.querySelectorAll('input')].filter(e => (e.type === 'number' || /decimal|numeric/.test(e.inputMode)) && !e.hasAttribute('data-num') && !other.includes(e.id)).map(e => e.id || e.outerHTML);
    const boxes = [...document.querySelectorAll('input[data-num]')].filter(e => !e.readOnly).sort((a, b) => !!b.dataset.h - !!a.dataset.h), wrong = [], count = {};
    const reveal = e => { for (; e; e = e.parentElement) { e.hidden = false; if (e.style.display === 'none') e.style.display = 'block'; } }; // a figure can put a box away again
    // The browser's own text entry, but not for the hundreds of cells of the Target tab: they are all made alike.
    const put = (e, t) => { if (e.closest('#target')) { e.value = t; e.dispatchEvent(new Event('input', { bubbles: true })); return; } document.activeElement.blur(); reveal(e); e.focus(); e.select(); document.execCommand('insertText', false, t); };
    for (const e of boxes) {
      if (!e.isConnected) continue;
      const where = e.id || e.getAttribute('aria-label') || e.dataset.name, at = e.closest('.tabpanel,.tabpane').id; count[at] = (count[at] || 0) + 1; if (at !== 'target') show();
      // A hundred thousand heirs would be drawn one by one.
      const texts = /^heir(Sons|Daughters)$/.test(e.id) || e.dataset.h ? { 'Rs. 3/-': '3', '₹ 2': '2' } : READ;
      const few = at === 'target' ? 2 : 99; // hundreds of cells, all made by the same line
      for (const t of Object.keys(texts).slice(-few)) { put(e, t); if (Number(e.value) !== Number(texts[t])) wrong.push([where, t, e.value]); }
      for (const t of REFUSED.slice(0, few)) { put(e, t); if (e.value !== '?' + t) wrong.push([where, t, e.value]); }
      window.__num.mark(); reveal(e); const note = document.getElementById(e.getAttribute('aria-describedby')); if (e.getAttribute('aria-invalid') !== 'true' || !note || !note.checkVisibility()) wrong.push([where, 'not marked']);
      put(e, '1'); window.__num.mark(); if (e.hasAttribute('aria-invalid')) wrong.push([where, 'still marked']);
    }
    return { lost, wrong: wrong.slice(0, 8), count };
  }, [READ, REFUSED]);
  let r = await every(p), c = r.count; ok('sheet: every box reads the usual ways of writing and marks the others', !r.wrong.length, r.wrong); ok('sheet: no number box is without the rule', !r.lost.length, r.lost);
  ok('sheet: boxes of all tabs were tried', c.docCheck === 6 && c.lease === 13 && c.heir === 15 && c.target > 300, c); console.log('     boxes tried:', JSON.stringify(c));
  r = await every(f); c = r.count; ok('inspection and Check: the same', !r.wrong.length, r.wrong); ok('inspection: no number box is without the rule', !r.lost.length, r.lost);
  ok('inspection: boxes of both tabs were tried', c['tab-inspection'] === 10 && c['tab-check'] === 6, c); console.log('     boxes tried:', JSON.stringify(c));

  // ---- lease, by the keyboard ----
  p = await open(); await p.tab('lease'); const rent = () => p.evaluate(() => document.getElementById('rentYearsBody').rows[0].cells[2].textContent);
  for (const t in READ) { await p.type(p, '#inMonthlyRent', t); await p.keyboard.press('Tab'); const want = { '1,00,000.50': '₹ 1,00,001', '2500.5': '₹ 2,501' }[t] || '₹ 1,00,000'; ok(`rent typed as ${t}`, await rent() === want && !(await look(p, '#inMonthlyRent')).marked, [await rent(), await look(p, '#inMonthlyRent')]); }
  await p.fill('#inStartDate', '2026-04-01'); await p.fill('#inEndDate', '2029-03-31');
  await p.type(p, '#inMonthlyRent', '1,00,00'); await wait(200); ok('no mark while an amount is being typed', !(await look(p, '#inMonthlyRent')).marked); await p.keyboard.type('0'); await wait(800); ok('and none after it', !(await look(p, '#inMonthlyRent')).marked);
  await p.type(p, '#inMonthlyRent', '1.00.000'); await p.keyboard.press('Tab'); await wait(50); let s = await look(p, '#inMonthlyRent'); ok('the box says it cannot be read', s.marked && s.note === SAY, s);
  for (const t of ['lease', 'stampSlab']) { await p.tab(t); const l = await line(p, `#${t} .numLine`); ok(`${t}: the box is named above the figures`, l === 'The figures are not complete. Cannot be read as a number and not counted: Monthly Rent “1.00.000”. Correct the marked boxes' + (t === 'lease' ? '.' : ' in Lease Calculation.'), l); }
  ok('the totals are not shown as complete', /not complete/.test(await after(p, '#lease .stat .label')) && /not complete/.test(await after(p, '#lease .total-row td')) && /not complete/.test(await after(p, '#stampSlab .stat .label')));
  await p.tab('lease'); let w = await p.word(p, '#lrGo');
  ok('lease report: it is a point to check', /Points to check[^]*Cannot be read as a number and not counted: Monthly Rent “1\.00\.000”\./.test(w), w.slice(0, 900)); ok('lease report: the details show what was typed', /Monthly rent\nNot read: “1\.00\.000”/.test(w)); ok('lease report: not called empty', !/monthly rent is not entered/i.test(w));
  ok('lease report: every total is named as not complete', /Grand Total \(not complete\)/.test(w) && /Total Payable[^\n]*\(not complete\)/.test(w) && !/\nGrand Total\n/.test(w));
  await wait(600); await p.reload(); await p.tab('lease'); await wait(200); s = await look(p, '#inMonthlyRent'); ok('it is kept, and marked again after a reload', s.value === '?1.00.000' && s.marked && await p.evaluate(() => { const e = document.getElementById('inMonthlyRent'); e.select(); return getSelection().toString(); }) === '1.00.000', s);
  await p.type(p, '#inMonthlyRent', '1,00,000/-'); await p.keyboard.press('Tab'); await wait(100); w = await p.word(p, '#lrGo'); ok('corrected: every mark is gone', !(await look(p, '#inMonthlyRent')).marked && !await line(p, '#lease .numLine') && await after(p, '#lease .stat .label') === 'none' && !/not complete|Cannot be read/.test(w));
  await wait(600); ok('it is saved as the plain number', await p.evaluate(() => JSON.parse(localStorage['sheetSave.lease']).d.f.inMonthlyRent) === '100000');
  await p.selectOption('#inMaintMode', 'fixed'); await p.type(p, '#inMaintFixed', '1,5'); await p.keyboard.press('Tab'); await wait(50); ok('a box in use is named', /Fixed/.test(await line(p, '#lease .numLine')), await line(p, '#lease .numLine'));
  await p.selectOption('#inMaintMode', 'extent'); await wait(100); ok('a box that is not used is not named', !await line(p, '#lease .numLine'), await line(p, '#lease .numLine'));
  const before = await p.locator('#paymentsBody tr').count(); await p.type(p, '#inPaymentAmount', '1,5'); await p.click('#btnAddPayment'); await wait(20); ok('a payment that cannot be read is not added, and says so', (await look(p, '#inPaymentAmount')).marked && await p.locator('#paymentsBody tr').count() === before);
  await p.type(p, '#inPaymentAmount', '₹ 5,00,000/-'); await p.click('#btnAddPayment'); ok('a payment as the office writes it is added', /₹ 5,00,000/.test(await p.textContent('#paymentsBody')));
  await p.paste(p, '#inMonthlyRent', '100\n200'); s = await look(p, '#inMonthlyRent'); ok('two pasted lines are not joined to one number', s.value === '?100 | 200', s);
  await p.paste(p, '#inMonthlyRent', ' 1,00,000/-\r\n'); s = await look(p, '#inMonthlyRent'); ok('a line break at the end does no harm', s.value === '100000', s);
  await p.type(p, '#inCarCount', '2'); for (const k of ['ArrowUp', 'ArrowUp', 'ArrowDown']) await p.keyboard.press(k); ok('the arrow keys go one up or down', (await look(p, '#inCarCount')).value === '3'); await p.type(p, '#inCarCount', '0'); await p.keyboard.press('ArrowDown'); ok('and not below the lowest', (await look(p, '#inCarCount')).value === '0');

  // ---- heirs ----
  p = await open(); await p.tab('heir'); const sons = () => p.evaluate(() => sonHeirs.map(x => x.name).join()), family = await sons();
  await p.type(p, '#heirSons', '1.5.1'); await p.keyboard.press('Tab'); await p.fill('#heirPurchaserName', 'Test Person'); await wait(100); ok('a number of sons that cannot be read removes no son', await sons() === family && /Sons[^“]* “1\.5\.1”/.test(await line(p, '#heir .numLine')), [await sons(), await line(p, '#heir .numLine')]);
  await p.type(p, '#heirSons', '2'); await p.type(p, '#heirPropVal', '₹ 10,00,000/-'); ok('the property value is read', /₹ /.test(await p.textContent('#heirLawOut')));
  await p.locator('.gender-icon.is-dead').first().dblclick(); await p.type(p, '.chain-container:not([hidden]) [data-h=sons]', '1,5'); await p.keyboard.press('Tab'); await wait(700); let l = await line(p, '#heir .numLine'); ok('an heir of a later generation is named with the person', /Son 1: Sons “1,5”/.test(l), l);
  await p.reload(); await p.tab('heir'); await wait(200); l = await line(p, '#heir .numLine'); ok('it is kept after a reload', /Son 1: Sons “1,5”/.test(l), l);
  w = await p.word(p, '#hrGo'); ok('heir report: named among the points, the total is not complete', /Points to check[^]*not counted: Son 1: Sons “1,5”/.test(w) && /Total \(not complete\)/.test(w), w.slice(0, 700));

  // ---- target and daily feed ----
  p = await open(); await p.tab('target'); await p.click('#targetLockToggleBtn'); await p.type(p, '#targetStampBody input[data-num]', '1.00.000'); await p.keyboard.press('Tab'); await wait(700); l = await line(p, '#target .numLine'); ok('target: named with its row and column', /not counted: .+, சென்ற மாதம் முடிய “1\.00\.000”\./.test(l), l);
  await p.click('#targetLockToggleBtn'); ok('target: kept when the table is drawn again', (await look(p, '#targetStampBody input[data-num]')).value === '?1.00.000'); await wait(600); await p.reload(); await p.tab('target'); await wait(100); ok('target: kept after a reload', (await look(p, '#targetStampBody input[data-num]')).value === '?1.00.000');
  const NC = ' (not complete)', sums = '#targetEditView tr:is(.total-row,.grand-row)', cells = s => p.evaluate(s => [...document.querySelectorAll(s)].map(r => [...r.cells].slice(-3).map(c => /not complete/.test(c.textContent)).join()), s);
  s = await cells(sums); ok('target: only the sums with that figure are marked', s.join(' ') === 'false,false,false true,false,true false,false,false true,false,true', s);
  w = await p.word(p, '#trGo'); ok('target report: named, and shown as typed', /Points to check[^]*“1\.00\.000”\.[^]*1\. Revenue[^]*“1\.00\.000”/.test(w), w.slice(0, 900));
  s = await cells('#targetReportView tr:is(.tr-total,.tr-grand)'); ok('the printed report marks the same sums', s.join(' ') === 'true,false,true false,false,false true,false,true false,false,false false,false,false', s);
  ok('and so does Word', w.split(NC).length === 1 + 5, w.split(NC).length);
  await p.locator('.subtab-btn').nth(1).click(); await p.click('#startNewMonthBtn').catch(async () => { await p.locator('.subtab-btn').first().click(); await p.click('#startNewMonthBtn'); await p.locator('.subtab-btn').nth(1).click(); });
  s = await p.textContent('#startNewMonthNote'); ok('the month is not closed with it', /The month was not closed\. Cannot be read/.test(s) && !p.said.length, [s, p.said]);
  await p.type(p, '#dayViewStampBody input', '1,5'); await wait(100); await p.click('#pushToTargetBtn'); s = await p.textContent('#pushToTargetNote'); ok('nothing is pushed with it', /Nothing was pushed\. Cannot be read.*“1,5”/.test(s), s);
  w = await p.word(p, '#dfGo'); ok('daily report: named, and shown as typed', /Points to check[^]*“1,5”\.[^]*2\. Stamp duty[^]*“1,5”[^]*Day Total\n0 \(not complete\)\n3\./.test(w) && /Day Total \(all categories\)\n0 \(not complete\)/.test(w) && w.split(NC).length === 3, w.slice(0, 1500));

  // ---- New Entry: fees and loan ----
  p = await open(); await p.tab('docCheck'); await p.evaluate(() => { for (const x of ['Sale Deed', 'Receipt']) { const o = document.createElement('option'); o.value = o.textContent = x; pvNature.append(o); } pvNature.value = 'Sale Deed'; pvNature.dispatchEvent(new Event('change')); });
  await p.fill('#pvTp', 'TP/1/2026'); const fee = () => p.textContent('#feOut'); await p.type(p, '#feVal', 'Rs. 10,00,000/-'); ok('fees: the value is read', /Value₹ 10,00,000/.test(await fee()), await fee());
  await p.type(p, '#feSp', '7%'); ok('fees: a % sign is read', /Stamp duty @ 7%₹ 70,000/.test(await fee()), await fee());
  await p.type(p, '#feVal', '10.00.000'); s = await p.textContent('#feCross'); ok('fees: nothing is worked out from what cannot be read', !await fee() && /Cannot be read.*“10\.00\.000”.*not worked out/.test(s), s);
  await p.evaluate(() => window.__ptSet([['1', 'Test']])); await p.click('#pvSave'); s = await p.textContent('#pvStatus'); ok('the entry is not saved with it', /^Not saved\. Cannot be read.*“10\.00\.000”/.test(s) && !await p.evaluate(() => localStorage.villivakkamSavedEntries), s);
  await wait(600); await p.reload(); await p.tab('docCheck'); await wait(300); s = await look(p, '#feVal'); ok('fees: kept after a reload', s.value === '?10.00.000' && s.marked, s);
  await p.evaluate(() => { const o = document.createElement('option'); o.value = o.textContent = 'Receipt'; pvNature.append(o); pvNature.value = 'Receipt'; pvNature.dispatchEvent(new Event('change')); window.__lnParse('1,00,000'); });
  await p.type(p, '#lnAmt', '1,00,000.00'); s = await p.textContent('#lnCheck'); ok('loan: paise are not read as rupees', await p.evaluate(() => window.__lnGet().amt) === '100000' && !/does not match/.test(s), s);
  await p.type(p, '#lnAmt', '1.00.000'); s = await p.textContent('#lnCheck'); ok('loan: what cannot be read is not compared', /cannot be read/.test(s) && await p.isDisabled('#lnGo'), s);

  await p.evaluate(() => { navigator.clipboard.writeText = t => { window.copied = t; return Promise.resolve(); }; window.print = () => { window.printed = document.getElementById('dcPrintArea').textContent; }; });
  await p.evaluate(() => window.__lnSet({ amt: '?1.00.000' })); await p.click('#pvCopy'); await p.click('#pvPrint'); s = await p.evaluate(() => [window.copied, window.printed]);
  ok('loan: Copy text and Print say what could not be read', s.every(x => /Loan Amount as per Registered Document \(₹\)(: )?Not read: “1\.00\.000”/.test(x)), s);

  // ---- New Entry: pasted amounts ----
  p = await open(); await p.tab('docCheck'); await p.evaluate(() => { navigator.clipboard.writeText = t => { window.copied = t; return Promise.resolve(); }; window.print = () => { window.printed = document.getElementById('dcPrintArea').textContent; }; for (const x of ['Sale Deed', 'Receipt']) { const o = document.createElement('option'); o.value = o.textContent = x; pvNature.append(o); } });
  const add = async t => { await p.evaluate(t => { const d = new DataTransfer(); d.setData('text', t); pvPaste.dispatchEvent(new ClipboardEvent('paste', { clipboardData: d, bubbles: true, cancelable: true })); }, t); return p.textContent('#pvStatus'); };
  const nature = x => p.evaluate(x => { pvNature.value = x; pvNature.dispatchEvent(new Event('change')); }, x);
  const paper = async () => { await p.click('#pvCopy'); await p.click('#pvPrint'); return p.evaluate(() => [window.copied, window.printed]); };
  await nature('Receipt'); const LOAN = 'Loan Details\nLoan Amount as per Registered Document (₹)\n', loan = () => p.evaluate(() => window.__lnGet().paste);
  for (const [t, want] of [['7,00,000', '700000'], ['₹ 7,00,000/-', '700000'], ['Rs. 7,00,000.00', '700000.00'], ['7 00 000', '700000'], ['700000.50', '700000.50']]) { await p.evaluate(() => window.__lnSet({})); await p.evaluate(t => window.__lnParse(t), LOAN + t); s = await loan(); ok(`pasted loan amount ${t} is read`, s === want, s); }
  for (const t of ['1.00.000', '1,5', '7 lakhs', '-5']) {
    s = await add(LOAN + t); ok(`pasted loan amount ${t} is not guessed`, await loan() === '?' + t && /cannot be read/.test(s), [await loan(), s]);
    await p.type(p, '#lnAmt', '1'); s = [await p.textContent('#lnWords'), await p.textContent('#lnCheck')]; ok(`${t}: shown as pasted, and nothing matches it`, s[0].includes(`Not read: “${t}”`) && /nothing is compared/.test(s[1]) && await p.isDisabled('#lnGo'), s); await p.fill('#lnAmt', '');
    s = await paper(); ok(`${t}: Copy text and Print say so`, s.every(x => x.includes(`Not read: “${t}”`)), s);
  }
  await p.evaluate(() => window.__lnSet({ paste: '1.00.000', ok: true })); s = await loan(); ok('an entry saved earlier with such an amount says so too', s === '?1.00.000' && !await p.evaluate(() => window.__lnGet().ok), s);
  s = await add(LOAN + '9,00,000'); await p.type(p, '#lnAmt', '900000'); ok('the right amount pasted afterwards is compared', !await p.isDisabled('#lnGo') && s === 'Loan details added.', s);

  await nature('Sale Deed'); const HEAD = 'Property Type\tConveyed Extent\tMarket Value (₹)\n', row = mv => ['1', 'House', 'Villivakkam', 'Padi', '1,200', '1,200 sq.ft', '12,345', mv, 'Private sale'];
  for (const [mv, value] of [['10,00,000', '10,00,000'], ['1000000', '10,00,000'], ['1000000.00', '10,00,000'], ['₹ 10,00,000/-', '10,00,000'], ['Rs. 10,00,000', '10,00,000'], ['10.00.000', ''], ['10,00,00', ''], ['₹ 10 lakhs', ''], ['10 lakhs', '']]) {
    await p.evaluate(() => window.__prClear()); const said = await add(HEAD + row(mv).join('\t')); s = await p.evaluate(() => window.__prGet()[0]);
    ok(`market value ${mv}: every column keeps its place`, same(s, row(mv)), s); ok(`market value ${mv}: ${value ? 'read' : 'named in the status'}`, value ? !/No readable/.test(said) : said.includes(`No readable Market Value in row 1 (“${mv}”)`), said);
    await wait(750); s = [await p.inputValue('#feVal'), await p.textContent('#feCross')]; ok(`market value ${mv}: the fee card ${value ? 'takes it' : 'does not guess'}`, s[0] === value && (!!value || s[1].includes(`Property 1, Market Value “${mv}”`)), s);
  }
  const columns = (...x) => p.evaluate(x => { window.__prClear(); window.__prParse(['1', 'House', 'Villivakkam', 'Padi', '300', '1,200 sq.ft', '12,345', ...x].join('\n')); return window.__prGet()[0].slice(5); }, x);
  s = await columns('10.00.000'); ok('market value: without a sale type, the survey number is not taken for it', same(s, ['1,200 sq.ft', '12,345', '10.00.000', '']), s);
  s = await columns('1000000', 'Private', 'sale'); ok('market value: nor with a sale type on two lines', same(s, ['1,200 sq.ft', '12,345', '1000000', 'Private sale']), s);
  // Every pattern of blank cells, alone and with a second row before or after it, in the ways a row is copied.
  s = await p.evaluate(() => {
    const H = ['Sr. No.', 'Property Type', 'Sub Registrar Office', 'Village', 'UDS', 'Conveyed Extent', 'Survey No.', 'Market Value (₹)', 'Sale Type'], out = {}, next = ['2', 'Land', 'SRO Z', 'Korattur', '10', '50 cents', '88/1', '2,00,000', 'Gift'];
    const first = [['1', 'House', 'Villivakkam', 'Padi', '300', '1,200 sq.ft', '12', '10,00,000', 'Private sale'], ['1', 'Flat', 'SRO A', 'Mogappair', '-', '2 cents', '12,345', '85000', 'Sale'], ['7', 'Plot', 'SRO B', 'Padi', '45', '900 sq.ft', '123', '500', 'Auction']];
    const tabs = R => R.map(x => x.join('\t')).join('\r\n') + '\r\n', lines = R => R.map(x => x.join('\n')).join('\n');
    const ways = { Excel: tabs, portal: R => H.concat('Action').join('\t') + '\n' + tabs(R.map(x => x.concat(''))), 'a tab and a line after each cell': R => R.map(x => x.join('\t\n')).join('\n'), lines: R => H.join('\n') + '\n' + lines(R), 'lines without a heading': lines, spaces: R => tabs(R.map(x => x.filter(Boolean))) };
    for (const [way, text] of Object.entries(ways)) {
      const seen = out[way] = { rows: 0, same: 0, wrong: [], silent: [] };
      for (const full of first) for (let m = 0; m < 512; m++) for (const R of (r => [[r], [r, next], [next, r]])(full.map((x, i) => m >> i & 1 ? '' : x))) {
        const r = R.find(x => x !== next); if (r.filter(Boolean).length < 3) continue;
        const t = text(R); window.__prClear(); window.__prParse(t, way === 'spaces'); const got = window.__prGet(), want = x => x[0] === '2' ? next[7] : x[0] === r[0] ? r[7] : '';
        seen.rows++; if (JSON.stringify(got) === JSON.stringify(R)) seen.same++;
        if (got.some((x, i) => x[7] && x[7] !== (got.length === R.length ? R[i][7] : want(x)))) seen.wrong.push(t);
        if (got.some(x => !x[7]) && !window.__prOdd.length) seen.silent.push(t);
      }
    }
    return out;
  });
  for (const [way, x] of Object.entries(s)) ok(`blank cells, ${way}: no other figure is taken for the Market Value, and a row without one is named`, x.rows > 4000 && !x.wrong.length && !x.silent.length && (!/Excel|portal/.test(way) || x.same === x.rows), [x.rows, x.same, x.wrong.slice(0, 2), x.silent.slice(0, 2)]);
  await p.evaluate(() => window.__prClear()); s = await add('1\tHouse\tVillivakkam\tPadi\t300\t1,200 sq.ft\t12\t\tPrivate sale'); ok('a blank Market Value: the survey number 12 stays in its column, and the status says so', same(await p.evaluate(() => window.__prGet()), [['1', 'House', 'Villivakkam', 'Padi', '300', '1,200 sq.ft', '12', '', 'Private sale']]) && /No readable Market Value in row 1\./.test(s), s);
  await p.evaluate(() => window.__prClear()); s = await add(HEAD.replace(/\t/g, '     ') + '1     House     Villivakkam     Padi     300     1,200 sq.ft     12          Private sale'); ok('also when it is pasted with spaces', await p.evaluate(() => window.__prGet()[0][7]) === '' && /No readable Market Value in row 1\./.test(s), s);
  s = await add(HEAD + '1 House Villivakkam Padi 300 1,200 sq.ft 12 10,00,000 Private sale'); ok('a row whose columns cannot be told apart is not added, and the status says so', /^No property row was added/.test(s), s);
  await p.evaluate(rows => window.__prSet(rows), [row('10,00,000'), ['2', ...row('5.00.000').slice(1)]]); await wait(750); s = [await p.inputValue('#feVal'), await p.textContent('#feCross')]; ok('market value: a sum without one of the properties is not used', s[0] === '' && /Property 2, Market Value “5\.00\.000”/.test(s[1]), s);
  await p.evaluate(() => window.__prClear()); s = await add(HEAD + ['1', 'Flat', ...row('10,00,000').slice(2)].join('\t')); await wait(750);
  ok('a second property is added', /^Added 1/.test(s), s);
  const DUES = (a, b, c, d, e) => `Fee Details\nStamp Duty Payable\n${a}\nRegistration Fee Payable\n${b}\nOther Fee Details\nSr. No.\tParticulars\tAmount (₹)\n1\tComputer fee\t100\nTotal(₹)\t${c}\nAmount to be paid in office\nRemaining Stamp Duty(₹)\tRemaining fee(₹)\n${d}\t${e}`, dues = async (...x) => { await p.evaluate(() => window.__dvClear()); await add(DUES(...x)); await wait(750); return p.textContent('#feCross'); };
  s = await dues('₹ 70,000/-', '20000', '100', '70,000.00', '20,100'); ok('valuation: pasted amounts are read', /Correct — matches/.test(s), s);
  s = await dues('70.000', '20,000', '100', '7,0000', '20,100'); ok('valuation: 70.000 and 7,0000 are not taken for 70 and 70000', !/Correct/.test(s) && await p.isHidden('#feGo'), s);
  s = await dues('70,000', '20,000', '1.0.0', '70,000', '2.01.00'); ok('valuation: what cannot be read is named', /not counted: Other fees, Total “1\.0\.0”, Remaining fee “2\.01\.00”/.test(s) && await p.isHidden('#feGo'), s);
  const patta = (a, m) => { const r = Array(27).fill('x'); r[18] = a; r[19] = m; return p.evaluate(r => { window.__pvSet([r]); return document.getElementById('pvOut').textContent; }, r); };
  s = await patta('5', '1,200'); ok('patta extent: 1,200 sq.mt. is not read as 1', /= 1,700 sq\.mt\./.test(s), s.slice(0, 300)); s = await patta('5.30', '-'); ok('patta extent: read', /= 530 sq\.mt\. = 5,705 sq\.ft\./.test(s), s.slice(0, 300));
  s = await patta('1.23.45', '10'); ok('patta extent: what cannot be read is said', /Not read: “1\.23\.45”/.test(s) && !/= [\d,]+ sq\.ft/.test(s), s.slice(0, 300));

  // ---- saved data and backups ----
  p = await open(); await p.tab('target'); await p.type(p, '#targetPeriod', 'x'); await p.tab('heir'); await p.type(p, '#heirPropVal', '5'); await p.tab('lease'); await p.type(p, '#inMonthlyRent', '5'); await p.type(p, '#inPaymentAmount', '700'); await p.click('#btnAddPayment'); await wait(700);
  const put = (key, change) => p.evaluate(([key, change]) => { const o = JSON.parse(localStorage['sheetSave.' + key]); new Function('d', change)(o.d); localStorage['sheetSave.' + key] = JSON.stringify(o); }, [key, change]);
  await put('target', "d.stamp[0].v1='1,00,000';d.stamp[0].v2='1.00.000';"); await put('heir', "d.father[0].heirs[Object.keys(d.father[0].heirs)[0]]='1,5';"); await put('lease', "d.pay[0].amount='1,00,000';"); await p.reload();
  s = await p.evaluate(() => [targetStampRows[0].v1, targetStampRows[0].v2, fatherChain[0].typed && Object.values(fatherChain[0].typed)[0], payments.map(x => x.amount)]); ok('saved text is read like a box, or kept as text', same(s, [100000, '?1.00.000', '?1,5', [100000]]), s);
  await p.tab('lease'); await p.type(p, '#inMonthlyRent', '6'); await wait(700); await put('lease', "d.pay[0].amount='1.00.000';"); await p.reload(); s = await p.textContent('body'); ok('a saved payment that cannot be read is not dropped in silence', /Saved data for Lease Calculation could not be read/.test(s));

  // ---- calculator ----
  await p.tab('calc'); const calc = async t => { await p.type(p, '#ccExpr', t); return p.textContent('#ccRes'); };
  for (const [t, want] of [['1,00,000/-', '= 1,00,000'], ['Rs. 1,00,000', '= 1,00,000'], ['₹ 1,00,000', '= 1,00,000'], ['1 00 000', '= 1,00,000'], ['30L', '= 30,00,000'], ['100/-5', '= -20'], ['2,90,27,000*7%', '= 20,31,890'], ['1,5', 'Not counted: “1,5”'], ['12abc', 'Not counted: “12abc”'], ['1.00.000', 'Not counted: “1.00.000”']]) { const seen = await calc(t); ok(`calculator: ${t}`, seen === want, seen); }
  await calc('5'); await p.keyboard.press('Enter'); s = await calc('1,5'); ok('calculator: a total says what it leaves out', s === 'Total = 5. Not counted: “1,5”', s);
  await p.paste(p, '#ccExpr', '100\n200'); s = await p.textContent('#ccRes'); ok('calculator: two pasted lines are not joined', /Not counted/.test(s), s);

  // ---- boxes in line ----
  await p.tab('lease'); await p.type(p, '#inMonthlyRent', '1.00.000'); await p.type(p, '#inEscInterval', '1,5'); await p.keyboard.press('Tab'); await wait(100);
  const lined = () => p.evaluate(() => { const rows = {}; for (const f of document.querySelector('#lease .form-grid').children) { const b = f.querySelector('input,select'); if (b && b.offsetParent) (rows[Math.round(f.getBoundingClientRect().top)] ||= []).push(Math.round(b.getBoundingClientRect().bottom)); } return Object.values(rows).map(x => Math.max(...x) - Math.min(...x)); });
  s = await lined(); ok('a marked box stays in line with its neighbours', s.length > 2 && s.every(x => x < 2), s);
  s = await p.evaluate(() => [inEscInterval, inEscUnit].map(x => Math.round(x.getBoundingClientRect().top))); ok('and the two boxes of one field stay side by side', s[0] === s[1], s);
  await p.setViewportSize({ width: 800, height: 900 }); await wait(100); s = await lined(); ok('also after the window is made smaller', s.every(x => x < 2), s); await p.setViewportSize({ width: 1366, height: 900 });

  // ---- inspection ----
  p = await open(); f = await p.inspection(); const shown = () => f.evaluate(() => __num.raw(document.getElementById('f_dland')));
  await p.type(f, '#f_dland', '-5'); ok('a minus in a money box is marked, not dropped', (await look(f, '#f_dland')).value === '?-5'); await p.type(f, '#f_dland', '1000000'); ok('commas are put in while typing', await shown() === '10,00,000', await shown());
  await p.type(f, '#f_dland', '1000'); for (const k of ['ArrowLeft', 'ArrowLeft', '5', '6']) await p.keyboard.press(k); ok('also in the middle of a number', await shown() === '1,05,600', await shown());
  await p.type(f, '#f_doc', '7'); await p.type(f, '#f_gv', '7,100/-'); await p.type(f, '#f_extent', '1,200'); await p.type(f, '#f_dland', '₹ 85,20,000/-'); await p.type(f, '#items [data-f=area]', '1,000'); await p.type(f, '#items [data-f=age]', '0'); await p.type(f, '#f_dbldg', '90,00,000');
  await p.type(f, '#f_dbldg', '1234'); for (let i = 0; i < 20 && await f.evaluate(() => __num.raw(f_dbldg)) !== '123'; i++) await p.keyboard.press('Control+Z'); s = await f.evaluate(() => __num.raw(f_dbldg)); ok('Ctrl+Z takes back the last key in a money box', s === '123', s);
  await p.keyboard.press('Control+A'); await p.keyboard.type('9000000'); await p.keyboard.press('Control+A'); await p.keyboard.press('Delete'); await p.keyboard.press('Control+Z'); s = (await look(f, '#f_dbldg')).value; ok('and brings back what was deleted', s.replace(/,/g, '') === '9000000', s);
  const deficit = () => f.textContent('#deficit'); ok('inspection: all of it is read', await f.textContent('#t_land') === '₹ 85,20,000' && /Calculation is correct/.test(await deficit()), [await f.textContent('#t_land'), await deficit()]);
  for (const [sel, name] of [['#f_extent', 'Extent \\(sq\\.ft\\)'], ['#f_gv', 'Guideline value[^“]*'], ['#items [data-f=area]', 'Component 1, Area \\(sq\\.ft\\)'], ['#items [data-f=age]', 'Component 1, Age \\(years\\)'], ['#f_dland', 'As per document land value \\(₹\\)']]) {
    const was = (await look(f, sel)).value; await p.type(f, sel, '1.00.000'); await wait(20); const t = await line(f, '#tab-inspection .num-line');
    ok(`inspection: ${sel} is named and nothing is called correct`, new RegExp(`not counted: ${name} “1\\.00\\.000”`).test(t) && !/correct|Compounding/.test(await deficit()) && /not complete/.test(await after(f, '#t_words')), [t, await deficit()]);
    if (sel === '#f_extent') ok('inspection: its copy in Land details shows what was typed', (await look(f, '#o_extent')).value === '1.00.000');
    await f.click('#saveBtn'); s = await f.textContent('#saveMsg'); ok(`inspection: ${sel} is not saved`, /^Nothing was saved\. Cannot be read/.test(s) && !await f.evaluate(() => entries.length), s); await p.type(f, sel, was);
  }
  await p.type(f, '#items [data-f=area]', '1"><img src=x onerror=alert(1)>'); await wait(600); w = await p.word(f, '#wordBtn'); ok('inspection report: named among the points', /Points to check[^]*Component 1, Area \(sq\.ft\) “1"/.test(w) && /Not complete: /.test(w) && !/area is not entered/.test(w), w.slice(0, 900));
  s = (/Total value \(₹\)\n([^]*?)2\. Building/.exec(w) || ['', ''])[1].trim().split('\n'); ok('inspection report: the first table marks what lacks the area', s.length === 6 && s.map(x => /\(not complete\)/.test(x)).join() === 'false,false,false,true,true,true', s);
  await f.evaluate(() => { buildReport(); render(); }); ok('typed text never becomes page code', !await f.evaluate(() => document.querySelector('#items img,#report img')) && /Not complete/.test(await f.textContent('#report .warnbox')));
  await p.type(f, '#items [data-f=area]', '1.00.000'); await wait(600); await p.reload(); f = await p.inspection(); await wait(150); s = await look(f, '#items [data-f=area]'); ok('inspection: kept and marked after a reload', s.value === '?1.00.000' && s.marked, s);
  await f.click('.tab[data-tab=check]'); await p.type(f, '#ck_gv', 'Rs. 7,100'); await p.type(f, '#ck_ext', '1,200/-'); await p.type(f, '#ck_dland', '85,20,000'); await p.type(f, '#ck_doc', '1'); ok('Check: read', await f.textContent('#ck_land') === '₹ 85,20,000' && /correct/.test(await f.textContent('#ck_cmp')), await f.textContent('#ck_land'));
  await p.type(f, '#ck_ext', '1.2.0'); await wait(20); s = await line(f, '#tab-check .num-line'); ok('Check: named, and nothing is called correct', /Extent \(sq\.ft\) “1\.2\.0”/.test(s) && !/correct/.test(await f.textContent('#ck_cmp')), s);

  ok('no script errors', !errors.length, errors); await b.close(); console.log(`${n - bad} passed, ${bad} failed`); process.exitCode = bad ? 1 : 0;
})().catch(e => { console.log('FAIL', e.message); process.exit(1); });
