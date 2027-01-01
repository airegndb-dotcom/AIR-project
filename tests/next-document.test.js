// What was typed for one document must not reach the next one. Also: what the sheet says after a
// tab was cleared, and the questions of the calculator. All names and numbers are invented.
const path = require('path'), { chromium } = require('playwright');
const SHEET = 'file://' + path.join(__dirname, '../dist/Lease_Calculation_Sheet.html');
const held = Object.assign({}, ...Object.values(require('./original_cases.json').pastes).map(x => x.held)); // one of every kind
held.ptRp = held.ptWt = held.pt;
const ok = (name, good, seen) => console.log((good ? 'PASS ' : 'FAIL ') + name + (good ? '' : ' ' + JSON.stringify(seen)));

(async () => {
  const browser = await chromium.launch(), c = await browser.newContext({ viewport: { width: 1366, height: 768 } }), p = await c.newPage(), errors = [];
  let asked = [], answer = true; const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);
  require('./waits.js')(p); p.on('pageerror', e => errors.push(e.message)); p.on('dialog', d => { asked.push(d.message()); return answer ? d.accept() : d.dismiss(); });
  await c.route(/^https?:/, r => r.abort());
  await p.goto(SHEET); await p.waitForTimeout(800);
  const tab = t => p.evaluate(t => document.querySelector(`.tab-btn[data-tab="${t}"]`).click(), t), text = id => p.textContent('#' + id);

  // ---- New Entry ----
  // Everything the form holds: the lists behind it, its boxes, and what is shown.
  const form = () => p.evaluate(keys => {
    const o = {}, part = document.getElementById('dcPattaPanel');
    for (const k of keys) o[k] = window['__' + k.slice(0, 2) + 'Get' + k.slice(2)]();
    o.fee = window.__feGet(); o.auth = window.__raGet();
    for (const e of part.querySelectorAll('input[id],select[id],textarea[id]')) o['#' + e.id] = e.type === 'checkbox' ? e.checked : e.value;
    for (const e of part.querySelectorAll('[id$=Out]')) o['shown ' + e.id] = e.hidden || !e.innerText.trim() ? '' : e.innerText;
    return o;
  }, Object.keys(held));
  const differs = (a, b) => Object.keys(a).filter(k => JSON.stringify(a[k]) !== JSON.stringify(b[k]));
  const fill = async (tp = 'TP/1/2026', nature = 'Receipt') => {
    await p.evaluate(([held, tp, nature]) => {
      const $ = id => document.getElementById(id), put = (id, v, event) => { $(id)[$(id).type === 'checkbox' ? 'checked' : 'value'] = v; $(id).dispatchEvent(new Event(event, { bubbles: true })); };
      put('pvTp', tp, 'input'); put('pvNature', nature, 'change');
      for (const k in held) window['__' + k.slice(0, 2) + 'Set' + k.slice(2)](held[k]);
      window.__raSet({ opt: '3', regIn: 'Sample Office', docNo: '55/2020', date: '2020-02-02', asOn: '2026-01-01', life: '2025-12-01' });
      put('feRel', 'n', 'change'); put('feShare', true, 'change'); put('feSn', '1', 'input'); put('feSd', '3', 'input');
      put('feVal', '9,00,000', 'input'); put('feSp', '3.5', 'input'); put('feRp', '1.5', 'input'); $('pvStage').value = 'wt';
    }, [held, tp, nature]);
  };
  const empty = await form();
  await fill(); const full = await form(), untouched = Object.keys(held).filter(k => JSON.stringify(full[k]) === JSON.stringify(empty[k]));
  ok('the test fills every part of the form', !untouched.length && Object.keys(held).length === 29, [untouched, Object.keys(held).length]);
  await p.click('#pvSave'); await p.waitForTimeout(900);
  ok('Save entry leaves nothing for the next document', !differs(empty, await form()).length, differs(empty, await form()));
  asked = []; await p.click('#pvClear'); ok('after Save entry there is nothing to ask about', !asked.length, asked);
  await fill('TP/2/2026'); await p.click('#pvClear'); await p.waitForTimeout(900);
  ok('Clear leaves nothing for the next document', !differs(empty, await form()).length, differs(empty, await form()));
  // A small entry is opened after a full one
  await p.evaluate(() => { document.getElementById('pvTp').value = 'TP/3/2026'; const n = document.getElementById('pvNature'); n.value = 'Gift'; n.dispatchEvent(new Event('change')); window.__rmSet('Only a remark'); });
  await p.waitForTimeout(800); const small = await form(); await p.click('#pvSave');
  const view = async i => { await p.click('[data-dcsub="dcSavedPanel"]'); await p.click(`#seBody [data-v="${i}"]`); await p.click('[data-dcsub="dcPattaPanel"]'); await p.waitForTimeout(800); };
  await view(0); const again = await form(); full['#pvStage'] = 'ex';
  ok('a saved entry opens with all its parts, also percentages typed by hand', !differs(full, again).length, differs(full, again).map(k => [k, full[k], again[k]]));
  await p.evaluate(() => { document.getElementById('pvStage').value = 'wt'; document.getElementById('pvPaste').value = 'typed for the first document'; });
  await view(1); ok('the next saved entry shows nothing of the one before', !differs(small, await form()).length, differs(small, await form()));
  // The old survey numbers are printed and copied like the rest
  await view(0); const paper = await p.evaluate(async () => {
    let copied = ''; Object.defineProperty(navigator, 'clipboard', { value: { writeText: async t => { copied = t; } }, configurable: true }); window.print = () => {};
    document.getElementById('pvCopy').click(); document.getElementById('pvPrint').click();
    return [copied, document.getElementById('dcPrintArea').textContent];
  });
  const marks = await p.evaluate(() => window.__raText());
  ok('the authority is copied once', marks && paper[0].split(marks).length === 2);
  ok('old survey numbers are in the copied text and on paper', paper.every(t => /Pymash/.test(t) && /First Street/.test(t)), paper.map(t => t.length));
  await p.click('#pvClear');
  for (const [name, key, value] of [['old survey numbers', 'nsSet', held.ns], ['boundaries', 'bnSet', held.bn]]) {
    await p.evaluate(([k, v]) => { document.getElementById('pvTp').value = 'TP/9/2026'; document.getElementById('pvNature').value = 'Sale'; window['__' + k](v); }, [key, value]);
    await p.click('#pvSave'); ok(`${name} alone can be saved`, /^Entry added to Saved Entries/.test(await text('pvStatus')), await text('pvStatus'));
  }
  await p.evaluate(() => { document.getElementById('pvTp').value = 'TP/9/2026'; document.getElementById('pvNature').value = 'Sale'; window.__rmSet('A remark'); });
  await p.fill('#pvPaste', 'not added yet'); await p.click('#pvSave');
  ok('text that was not added to the entry stops Save, and stays', /^Not saved yet/.test(await text('pvStatus')) && await p.inputValue('#pvPaste') === 'not added yet' && (await form())['rm'] === 'A remark', await text('pvStatus'));
  await p.fill('#pvPaste', ''); await p.click('#pvClear');
  // "Verified" belongs to one document, even when the next has the same amounts
  const verify = () => p.evaluate(() => { const v = document.getElementById('feVal'); document.getElementById('pvTp').value = 'TP/9/2026'; const n = document.getElementById('pvNature'); n.value = 'Sale'; n.dispatchEvent(new Event('change')); v.value = '50,00,000'; v.dispatchEvent(new Event('input')); window.__dvSet({ pay: [['Stamp Duty Payable', '350000'], ['Registration Fee Payable', '100000']], due: ['350000', '100000'], total: '0' }); document.getElementById('feRel').dispatchEvent(new Event('change')); return document.getElementById('feCross').textContent; });
  const first = await verify(); await p.click('#feGo'); const done = await text('feCross'); await p.click('#pvClear'); const second = await verify();
  ok('fees that were verified for one document are not verified for the next', /Correct/.test(first) && /Verified/.test(done) && /Correct/.test(second), [first, done, second].map(x => x.slice(0, 30)));
  await p.click('#pvClear');

  // ---- Lease Calculation ----
  await tab('lease'); await p.evaluate(() => ['lrRef', 'lrLessor', 'lrLessee', 'lrProp'].forEach(i => { document.getElementById(i).value = 'Person One'; }));
  await p.fill('#inMonthlyRent', '777'); await p.click('#btnReset');
  ok('Reset also empties the names for the report', await p.evaluate(() => ['lrRef', 'lrLessor', 'lrLessee', 'lrProp'].every(i => !document.getElementById(i).value)));

  // ---- Building Inspection: Check is a worksheet of its own ----
  await tab('buildInsp'); const f = await (await p.waitForSelector('#biFrame')).contentFrame();
  await p.waitForFunction(() => { const w = document.getElementById('biFrame').contentWindow; return w && w.__biSave && w.document.readyState === 'complete'; }); await p.waitForTimeout(400);
  await f.evaluate(() => { window.print = () => {}; });
  const inspection = () => f.evaluate(() => [...document.querySelectorAll('#tab-inspection input,#tab-inspection select')].map(e => e.type === 'checkbox' ? e.checked : e.value).concat(document.querySelector('#tab-inspection .total').textContent));
  const check = () => f.evaluate(() => [...document.querySelectorAll('#tab-check input,#tab-check select')].map(e => e.value).concat(document.querySelector('#tab-check .total').textContent));
  await f.selectOption('#f_loc', '1'); await f.fill('#f_doc', '422'); await f.fill('#items [data-f=area]', '1000'); await f.fill('#items [data-f=age]', '10');
  const before = await inspection();
  await f.click('.tab[data-tab="check"]'); ok('Check starts with the place of the inspection', await f.inputValue('#ck_loc') === '1');
  await f.selectOption('#ck_loc', '2'); await f.selectOption('#ck_btype', 'apartment'); await f.click('#ckAdd');
  for (const [box, v] of [['#ck_gv', '5000'], ['#ck_ext', '100'], ['#ck_dland', '1'], ['#ck_doc', '2'], ['#ckItems [data-f=area]', '900'], ['#ckItems [data-f=age]', '3'], ['#ckItems [data-f=desc]', 'G']]) await f.fill(box, v);
  await f.evaluate(() => document.activeElement.blur());
  ok('nothing done in Check changes the inspection', JSON.stringify(before) === JSON.stringify(await inspection()), { before, now: await inspection() });
  const sheet = await check();
  await f.click('.tab[data-tab="inspection"]'); await f.selectOption('#f_loc', '0'); await f.fill('#items [data-f=area]', '2000'); await f.click('.tab[data-tab="check"]');
  ok('and nothing done in the inspection changes Check', JSON.stringify(sheet) === JSON.stringify(await check()), { sheet, now: await check() });
  await f.click('.tab[data-tab="inspection"]'); await f.click('#saveBtn'); await p.waitForTimeout(300);
  ok('Save & Print of the inspection leaves Check as it is', JSON.stringify(sheet) === JSON.stringify(await check()), { sheet, now: await check() });
  ok('and the next inspection starts empty', await f.evaluate(() => ['f_doc', 'f_gv', 'f_extent', 'f_dland', 'f_dbldg', 'f_street', 'f_village', 'f_bua', 'f_age', 'f_sn', 'f_sd'].every(i => !document.getElementById(i).value) && !document.getElementById('f_share').checked), await inspection());
  await f.click('.tab[data-tab="check"]'); await f.selectOption('#f_loc', '1').catch(() => f.evaluate(() => { document.getElementById('f_loc').value = '1'; })); await f.click('#ckReset');
  ok('Clear in Check starts again from the place of the inspection', await f.inputValue('#ck_loc') === '1' && await f.inputValue('#ck_gv') === '', await check());

  // ---- Calculator ----
  await tab('calc'); const add = async (...x) => { for (const v of x) { await p.fill('#ccExpr', v); await p.press('#ccExpr', 'Enter'); } }, amounts = () => p.evaluate(() => window.__ccGet().tape.length);
  asked = []; await add('30'); await p.press('#ccExpr', 'Escape'); ok('Escape with one amount asks nothing', !asked.length && !await amounts(), asked);
  await add('30'); await p.click('#ccClr'); ok('Clear with one amount asks nothing', !asked.length && !await amounts(), asked);
  await add('30', '40'); await p.press('#ccExpr', 'Escape'); ok('with two amounts Escape asks once', asked.length === 1 && !await amounts(), asked);
  asked = []; await add('30', '40'); await p.click('#ccClr'); ok('with two amounts Clear asks once', asked.length === 1 && !await amounts(), asked);
  asked = []; await add('30', '40'); await p.click('#ccNew'); await p.click('#ccClr'); ok('an earlier sum of two amounts is asked about too', asked.length === 1 && !(await p.evaluate(() => window.__ccGet().past.length)), asked);
  await add('100'); await p.click('#ccSale'); const deed = () => p.isVisible('#ccSd'), shown = await deed(); await add('200'); await p.click('#ccNew');
  ok('the Sale Deed result goes with its sum', shown && !await deed()); await p.click('#ccClr');

  // ---- Clear this tab ----
  await add('30', '40', '50'); await p.waitForTimeout(700);
  const opened = async act => { await Promise.all([p.waitForEvent('load'), act()]); await p.waitForTimeout(500); return p.evaluate(() => [document.querySelector('.tab-btn.active').dataset.tab, document.getElementById('svDone').textContent, window.__ccGet().tape.length]); };
  let r = await opened(() => p.click('#svClear')); ok('Clear this tab stays on the tab and says so', r.join('|') === 'calc|Calculator was cleared.|0', r);
  r = await opened(() => p.click('#svUndo')); ok('and so does Undo', r.join('|') === 'calc|What was cleared is back.|3', r);
  await p.reload(); await p.waitForTimeout(400); ok('an ordinary reload says nothing', await text('svDone') === '', await text('svDone'));

  // ---- Text that is being typed while its table is drawn again ----
  const TK = [1, 2, 3].map(n => `TP/${n}00/2026\tSale\tPending\t1-Dec-2026`).join('\n');
  await tab('docCheck'); await p.click('[data-dcsub="dcTokenPanel"]'); await p.fill('#tkPaste', TK); await p.click('#tkAdd');
  const tokens = () => p.evaluate(() => JSON.parse(localStorage.todayTokens).map(x => [x.tp, x.remark].join())), box = (i, k) => `[data-of="${i}"][data-ed="${k}"]`;
  await p.click('[data-tkedit="0"]'); await p.fill(box(0, 'remark'), 'first'); await p.click('[data-tkedit="1"]');
  ok('Today Token: Edit on a second row keeps what is typed in the first', await p.inputValue(box(0, 'remark')) === 'first' && await p.isVisible(box(1, 'tp')));
  await p.fill(box(1, 'tp'), 'TP/222/2026'); await p.fill('#tkSearch', 'TP/300'); const rowsNow = await p.locator('#tkBody tr').count();
  ok('and a search keeps both, in sight', rowsNow === 3 && await p.inputValue(box(0, 'remark')) === 'first' && await p.inputValue(box(1, 'tp')) === 'TP/222/2026', rowsNow);
  await p.click('#tkAll'); await p.fill('#tkPaste', 'TP/400/2026'); await p.click('#tkAdd'); ok('and so do Show all and new tokens', await p.inputValue(box(0, 'remark')) === 'first');
  await p.click('[data-tksave="1"]'); await p.fill('#tkSearch', ''); ok('Save stores one row and leaves the other open', (await tokens()).join('|') === 'TP/100/2026,|TP/222/2026,|TP/300/2026,|TP/400/2026,' && await p.inputValue(box(0, 'remark')) === 'first', await tokens());
  await p.click('[data-tkedit="2"]'); await p.fill(box(2, 'remark'), 'third'); await p.click('[data-tkdel="0"]');
  ok('deleting another row keeps the open one at its own token', (await tokens()).length === 3 && await p.inputValue(box(1, 'tp')) === 'TP/300/2026' && await p.inputValue(box(1, 'remark')) === 'third', await tokens());
  await p.click('[data-tkcancel="1"]'); ok('Cancel changes nothing', (await tokens())[1] === 'TP/300/2026,', await tokens());
  await p.click('[data-tkedit="0"]'); await p.fill(box(0, 'remark'), 'kept'); await p.fill(box(0, 'tp'), 'TP/22'); await p.reload(); await p.waitForTimeout(400);
  ok('leaving the page keeps the text, but not half a number', (await tokens())[0] === 'TP/222/2026,kept', await tokens());
  await p.click('[data-dcsub="dcTokenPanel"]'); await p.click('[data-tkedit="1"]'); await p.fill(box(1, 'remark'), 'before clearing'); await tab('calc'); await add('5', '6'); await p.waitForTimeout(600);
  await opened(() => p.click('#svClear')); ok('and so does clearing another tab', (await tokens())[1] === 'TP/300/2026,before clearing', await tokens());

  // Work List, Target and Daily Feed store every letter at once.
  await tab('docCheck'); await p.click('[data-dcsub="dcWorkPanel"]'); await p.click('#dcAdd'); await p.keyboard.press('Tab');
  await p.focus('#dcEditor [data-f="tp"]'); await p.keyboard.type('TP/1/2026'); await p.focus('#dcEditor [data-f="remark"]'); await p.keyboard.type('typed');
  await p.fill('#dcSearch', 'nothing like this'); await p.selectOption('#dcStatus', 'Refused');
  const kept = await p.evaluate(() => [document.querySelector('#dcEditor [data-f="remark"]').value, window.__dcRows().at(-1).tp, window.__dcRows().at(-1).remark, document.getElementById('dcEditor').hidden]);
  ok('Work List: a search and a filter keep the open document and its text', kept.join() === 'typed,TP/1/2026,typed,false', kept);
  await tab('target'); await p.click('#target .subtab-btn >> nth=1'); await p.click('#dailyViewDayBtn'); await p.locator('#dailyDocsDayBody input, #dailyDayView tbody input').first().focus(); await p.keyboard.type('12');
  const day = +await p.inputValue('#dailyDaySelect'); await p.evaluate(() => { const s = document.getElementById('dailyDaySelect'); s.value = s.value === '3' ? '4' : '3'; s.dispatchEvent(new Event('change')); });
  await p.click('#dailyViewMonthBtn'); await p.locator('#dailyMonthView tbody input').first().focus(); await p.keyboard.type('7'); await p.click('#dailyViewDayBtn'); await p.click('#dailyViewMonthBtn');
  const feed = await p.evaluate(day => [dailyDocs[day - 1].values[0], dailyDocs[0].values[0]], day);
  ok('Daily Feed: another day and Month View keep the figures', day === 1 ? /7/.test(feed[1]) : /12/.test(feed[0]) && /7/.test(feed[1]), [day, feed]);
  const target = await p.evaluate(() => { document.querySelectorAll('#target .subtab-btn')[0].click(); const e = [...document.querySelectorAll('#targetEditView input.tbl-input')].find(x => x.inputMode === 'decimal'); e.value = '31'; e.dispatchEvent(new Event('input', { bubbles: true })); renderTargetTab(); return [targetDocsRows[0].v1, targetDocsRows[0].v2]; });
  ok('Target keeps a figure when its table is drawn again', target.includes(31), target);

  await (async () => { // names of its own
  // ---- The heading of another document ----
  await tab('docCheck'); await p.click('[data-dcsub="dcPattaPanel"]'); await p.click('#pvClear'); answer = true;
  const paste = async t => { await p.fill('#pvPaste', t); await p.click('#pvShow'); return p.evaluate(() => [pvTp.value, pvNature.value, JSON.stringify(window.__prGet()), pvPaste.value]); };
  const second = 'Step 2 for Deed of Settlement [TP/2/2026]';
  asked = []; await paste('Step 2 for Deed of Sale [TP/1/2026]'); const one = await paste('Property Type\n1\tLand\tSample Office\tSAMPLE\t0\t1200 Sq.Ft\t10/1\t50,00,000\tFull');
  ok('a first document and its property are taken without a question', !asked.length && one[0] === 'TP/1/2026' && one[1] === 'Sale' && /50,00,000/.test(one[2]), [asked, one]);
  await paste('Step 3 for Deed of Sale [TP/1/2026]'); ok('and so is its own number again', !asked.length, asked);
  answer = false; const kept1 = await paste(second); answer = true;
  ok('the heading of another document asks first', asked.length === 1 && /TP\/2\/2026.*\n\n.*TP\/1\/2026, which is not saved/.test(asked[0]), asked);
  ok('Cancel changes nothing and keeps the pasted text', same(kept1, [...one.slice(0, 3), second]) && /Nothing was changed/.test(await text('pvStatus')), [kept1, await text('pvStatus')]);
  asked = []; const moved = await paste(second); ok('OK takes the new number and nature', asked.length === 1 && moved[0] === 'TP/2/2026' && moved[1] === 'Settlement' && moved[3] === '', [asked, moved]);
  await p.click('#pvSave'); await p.click('[data-dcsub="dcSavedPanel"]'); await p.locator('#seBody [data-v]').first().click(); answer = false; asked = [];
  const viewed = await paste('Step 2 for Deed of Sale [TP/3/2026]'); answer = true; ok('a saved entry that is open asks too', asked.length === 1 && viewed[0] && viewed[0] !== 'TP/3/2026', [asked, viewed]);
  await p.click('#pvClear');

  // ---- A token number that is empty, wrong or already in the list ----
  await p.click('[data-dcsub="dcTokenPanel"]'); await p.fill('#tkSearch', ''); await p.evaluate(() => { window.__tokens().length = 0; }); await p.fill('#tkPaste', 'TP/501/2026\nTP/502/2026'); await p.click('#tkAdd');
  await p.click('[data-tkedit="1"]'); await p.fill(box(1, 'remark'), 'typed');
  for (const [wrong, why] of [['', /Enter the number like/], ['502', /Enter the number like/], [' tp/501/2026 ', /TP\/501\/2026 is already in the list/]]) {
    await p.fill(box(1, 'tp'), wrong); await p.click('[data-tksave="1"]');
    const said = await p.evaluate(() => { const e = document.activeElement; return [e.dataset.ed, e.value, e.getAttribute('aria-invalid'), document.getElementById(e.getAttribute('aria-describedby'))?.textContent]; });
    ok(`Today Token: "${wrong}" is refused, with the reason, and the row stays open`, said[0] === 'tp' && said[1] === wrong && said[2] === 'true' && why.test(said[3]) && await p.inputValue(box(1, 'remark')) === 'typed' && (await tokens()).join('|') === 'TP/501/2026,|TP/502/2026,', [said, await tokens()]);
  }
  await p.reload(); await p.waitForTimeout(400); ok('leaving the page takes no number twice', (await tokens()).join('|') === 'TP/501/2026,|TP/502/2026,typed', await tokens());
  await p.click('[data-dcsub="dcTokenPanel"]'); await p.click('[data-tkedit="1"]'); await p.fill(box(1, 'tp'), 'TP/503/2026'); await p.click('[data-tksave="1"]'); ok('a new number is taken', (await tokens())[1] === 'TP/503/2026,typed', await tokens());
  await p.evaluate(() => { document.getElementById('tkGen').disabled = true; }); await p.waitForTimeout(300);
  const off = await p.evaluate(() => { const s = getComputedStyle(document.getElementById('tkGen')); return [s.backgroundColor, s.color]; });
  await p.evaluate(() => { document.getElementById('tkGen').disabled = false; }); await p.waitForTimeout(300); const on = await p.evaluate(() => { const s = getComputedStyle(document.getElementById('tkGen')); return [s.backgroundColor, s.color]; });
  ok('a button that cannot be used does not look like one that can', off[0] !== on[0] && off[1] !== on[1], [off, on]);

  // ---- The Check worksheet is kept like the unfinished inspection ----
  const insp = async () => { await tab('buildInsp'); const f = await (await p.waitForSelector('#biFrame')).contentFrame(); await f.waitForFunction(() => window.__biSave && window.__ckGet && document.readyState === 'complete'); await f.evaluate(() => document.getElementById('biLogin')?.remove()); return f; };
  let f = await insp(); const sheetOf = f => f.evaluate(() => [window.__ckGet(), ck_cnt.textContent, ck_bv.textContent, ck_land.textContent, ck_cmp.textContent]);
  await f.click('.tab[data-tab="check"]'); await f.selectOption('#ck_loc', '1'); await f.selectOption('#ck_btype', 'apartment'); await f.click('#ckAdd');
  await f.evaluate(() => { [['1', '850', '12'], ['2', '400', '3']].forEach((v, i) => ['desc', 'area', 'age'].forEach((k, n) => { const e = document.querySelectorAll('#ckItems tbody tr')[i].querySelector(`[data-f="${k}"]`); e.value = v[n]; e.dispatchEvent(new Event('input', { bubbles: true })); })); });
  for (const [k, v] of [['gv', '7100'], ['ext', '1200'], ['dland', '1000'], ['doc', '2000']]) await f.fill('#ck_' + k, v);
  const worked = await sheetOf(f); ok('the Check worksheet is filled', worked[0].rows.length === 2 && worked[0].loc === '1' && /Warning/.test(worked[4]), worked);
  await tab('calc'); await p.fill('#ccExpr', '12'); await opened(() => p.click('#svClear')); f = await insp();
  ok('clearing another tab keeps the Check worksheet', same(await sheetOf(f), worked), await sheetOf(f));
  await tab('calc'); await opened(() => p.click('#svUndo')); f = await insp(); ok('and so does undoing it', same(await sheetOf(f), worked), await sheetOf(f));
  await p.reload(); f = await insp(); await f.selectOption('#f_loc', '2'); await f.click('.tab[data-tab="check"]'); ok('a reload does not take the place from the inspection again', await f.inputValue('#ck_loc') === '1');
  await f.selectOption('#ck_btype', 'house'); await f.click('#ckReset'); await p.waitForTimeout(600); ok('an empty worksheet is not kept', await p.evaluate(() => localStorage.getItem('sheetSave.check')) === null);
  await f.fill('#ck_gv', '7100'); await opened(() => p.click('#svClear')); f = await insp(); ok('Clear this tab empties it', await f.inputValue('#ck_gv') === '' && asked.some(x => /Check worksheet/.test(x)), asked.slice(-2));
  await opened(() => p.click('#svUndo')); f = await insp(); ok('and Undo brings it back', /^7,?100$/.test(await f.inputValue('#ck_gv')));
  })();
  ok('no page errors', !errors.length, errors);
  await browser.close();
})().catch(e => { console.error(e); process.exit(1); });
