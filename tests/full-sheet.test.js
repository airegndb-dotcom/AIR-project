// Questions before anything is removed or replaced, messages at the right place, and tables that
// stay readable on a phone. All names and numbers are invented.
const path = require('path'), { chromium } = require('playwright');
const SHEET = 'file://' + path.join(__dirname, '../dist/Lease_Calculation_Sheet.html');
const ok = (name, good, seen) => console.log((good ? 'PASS ' : 'FAIL ') + name + (good ? '' : ' ' + JSON.stringify(seen)));
const NAME = 'Sampleperson Longsecondname Verylongthirdname Fourthname';

(async () => {
  const browser = await chromium.launch(), errors = [], outside = [];
  // Office computers have other fonts than this one. DejaVu Sans is among the widest.
  const wide = async p => { for (const f of p.frames()) if (/^(file|about|blob)/.test(f.url())) await f.addStyleTag({ content: '*{font-family:"DejaVu Sans",Verdana,sans-serif !important}' }); };
  // What sticks out of the page or out of its card, with parts that can be moved sideways left out.
  const sticksOut = f => f.evaluate(() => {
    const moves = e => { for (let x = e.parentElement; x && x !== document.body; x = x.parentElement) if (/auto|scroll|hidden/.test(getComputedStyle(x).overflowX)) return true; return false; };
    const over = [...document.body.querySelectorAll('*')].filter(e => e.checkVisibility() && !moves(e) && getComputedStyle(e).position !== 'fixed' && (e.getBoundingClientRect().right > innerWidth + 1 || e.matches('section,.card,.panel,button,.btn') && e.clientWidth && e.scrollWidth > e.clientWidth + 1 && !/auto|scroll/.test(getComputedStyle(e).overflowX)));
    return [...over.slice(0, 3).map(e => `${e.tagName}#${e.id}.${e.className} ${e.textContent.trim().slice(0, 30)}`), ...(document.documentElement.scrollWidth > innerWidth ? ['the page is ' + (document.documentElement.scrollWidth - innerWidth) + ' too wide'] : [])];
  });
  const open = async (data = {}, width = 1366) => {
    const c = await browser.newContext({ viewport: { width, height: 768 } }), p = await c.newPage();
    require('./waits.js')(p); p.asked = []; p.yes = true;
    p.on('pageerror', e => errors.push(e.message)); p.on('dialog', d => { p.asked.push(d.message()); return p.yes ? d.accept() : d.dismiss(); });
    await c.route(/^https?:/, r => { outside.push(r.request().url()); return r.abort(); });
    await p.addInitScript(d => { if (!sessionStorage.started) { sessionStorage.started = 1; for (const k in d) localStorage[k] = JSON.stringify(d[k]); } }, data);
    await p.goto(SHEET);
    p.tab = t => p.evaluate(t => document.querySelector(`.tab-btn[data-tab="${t}"]`).click(), t);
    p.part = t => p.click(`[data-dcsub="${t}"]`);
    // Does it with the answer No and then with Yes. seen() tells what is there.
    p.both = async (name, act, seen, words) => {
      const before = JSON.stringify(await seen()); p.asked = []; p.yes = false; await act(); await p.waitForTimeout(60);
      const no = JSON.stringify(await seen()), asked = [...p.asked]; p.yes = true; await act(); await p.waitForTimeout(60);
      const yes = JSON.stringify(await seen());
      ok(`${name}: asks first, No keeps everything, Yes does it`, asked.length === 1 && words.test(asked[0]) && no === before && yes !== before, { asked, before, no, yes });
    };
    return p;
  };
  const entry = n => ({ tp: `TP/${100000000 + n}/2026`, nature: 'Sale', time: '01-12-2026 10:00', patta: [], docs: [['1', `R/Sample/BOOK 1/${n}/2025`]], parties: [['1', NAME, '50', 'Male', 'Individual', '000'], ['2', NAME, '50', 'Male', 'Individual', '000']] });
  const day = new Date(), today = `${day.getFullYear()}-${String(day.getMonth() + 1).padStart(2, '0')}-${String(day.getDate()).padStart(2, '0')}`;
  const token = n => ({ tp: `TP/${200000000 + n}/2026`, nature: 'Sale', status: 'Pending', date: '1-Dec-2026', remark: 'Bring the original', added: today });

  // ---- Present less Document ----
  let p = await open({ villivakkamSavedEntries: [entry(1), entry(2), entry(3)], todayTokens: [token(1), token(2), token(3)] });
  const stored = k => p.evaluate(k => JSON.parse(localStorage[k]).map(x => x.tp), k);
  await p.part('dcSavedPanel');
  await p.both('Saved Entries, Delete', () => p.click('#seBody [data-d="0"]'), () => stored('villivakkamSavedEntries'), /TP\/100000001\/2026/);
  ok('only that entry is gone', (await stored('villivakkamSavedEntries')).join() === 'TP/100000002/2026,TP/100000003/2026');
  const type = async () => { await p.part('dcPattaPanel'); await p.fill('#pvTp', 'TP/55/2026'); await p.evaluate(n => window.__ptSet([['1', n, '40', 'Male', 'Individual', '000']]), NAME); };
  const form = () => p.evaluate(() => [document.getElementById('pvTp').value, window.__ptGet().length]);
  await type(); await p.both('New Entry, Clear', () => p.click('#pvClear'), form, /Clear this entry/);
  p.asked = []; await p.click('#pvClear'); ok('an empty entry is cleared without a question', !p.asked.length, p.asked);
  await type();
  await p.both('Saved Entries, View over an unsaved entry', async () => { await p.part('dcSavedPanel'); await p.click('#seBody [data-v="0"]'); }, form, /TP\/100000002\/2026/);
  p.asked = []; await p.part('dcSavedPanel'); await p.click('#seBody [data-v="1"]'); ok('a saved entry that was only looked at is replaced without a question', !p.asked.length, p.asked);
  await p.click('#pvClear'); await type();
  await p.both('Today Token, Action over another unsaved entry', async () => { await p.part('dcTokenPanel'); await p.click('[data-tkact="0"]'); }, () => p.inputValue('#pvTp'), /TP\/55\/2026/);
  await p.part('dcTokenPanel');
  await p.both('Today Token, Clear all', () => p.click('#tkClear'), () => stored('todayTokens'), /all 3 tokens/);
  ok('with no tokens the buttons for them are off', await p.evaluate(() => ['tkCopy', 'tkClear', 'tkGen', 'tkRepPrint', 'tkRepCsv'].every(i => document.getElementById(i).disabled)));
  await p.part('dcSavedPanel');
  await p.both('Saved Entries, Delete all', () => p.click('#seAll'), () => stored('villivakkamSavedEntries'), /all 2 saved entries/);
  ok('with no entries, Delete all and Download CSV are off', await p.isDisabled('#seAll') && await p.isDisabled('#seCsv'));
  await p.part('dcWorkPanel'); await p.evaluate(() => { window.__dcRows().length = 0; window.__dcRefresh(); });
  const list = () => p.textContent('#dcBody');
  ok('an empty Work List says so', /No documents yet\. Press \+ Add document\./.test(await list()), await list());
  ok('and its CSV and print are off', await p.isDisabled('#dcCsv') && await p.isDisabled('#dcPrint'));
  await p.evaluate(() => { window.__dcRows().push({ tp: 'TP/9/2026', nature: 'Sale', village: 'SAMPLE' }); window.__dcRefresh(); });
  ok('with a document they are on', await p.isEnabled('#dcCsv') && await p.isEnabled('#dcPrint'));
  await p.fill('#dcWorkPanel input[type=search]', 'zzz'); ok('a search without a result says that', /^Nothing found\. Check the spelling/.test(await list()), await list());

  // ---- Lease, heirs, target, calculator ----
  await p.tab('lease'); await p.click('#inMonthlyRent'); await p.evaluate(() => { const e = document.getElementById('inCarParking') || document.querySelector('#lease input[data-num]'); e.value = '0'; e.focus(); });
  await p.waitForTimeout(80); await p.keyboard.type('25000');
  ok('typing over a 0 leaves no 0 in front', await p.evaluate(() => document.activeElement.value) === '25000', await p.evaluate(() => document.activeElement.value));
  await p.fill('#inMonthlyRent', '777'); await p.both('Lease, Reset', () => p.click('#btnReset'), () => p.inputValue('#inMonthlyRent'), /Reset to the original values/);
  p.asked = []; await p.click('#btnReset'); ok('an unchanged lease is reset without a question', !p.asked.length, p.asked);
  await p.tab('heir'); await p.evaluate(() => { const s = document.getElementById('heirQ2'); s.value = [...s.options].find(o => /detail/i.test(o.text)).value; s.dispatchEvent(new Event('change', { bubbles: true })); });
  await p.fill('#heirSons', '3'); await p.dispatchEvent('#heirSons', 'change');
  const names = () => p.evaluate(() => [...document.querySelectorAll('.heirNameInput')].map(e => e.value));
  const n = (await names()).length; for (let i = 0; i < n; i++) { await p.locator('.heirNameInput').nth(i).fill(`Heir "${i}" <b>`); await p.locator('.heirNameInput').nth(i).dispatchEvent('change'); }
  const all = await names(); await p.fill('#heirSons', '1'); await p.dispatchEvent('#heirSons', 'change'); await p.fill('#heirSons', '3'); await p.dispatchEvent('#heirSons', 'change');
  ok('names of heirs come back after another number was typed, with every character', all.length === n && all[1] === 'Heir "1" <b>' && JSON.stringify(all) === JSON.stringify(await names()), [all, await names()]);
  await p.fill('#heirSons', '1'); await p.fill('#heirPurchaserName', 'Another Owner'); await p.dispatchEvent('#heirPurchaserName', 'change'); await p.fill('#heirSons', '3');
  ok('but not after something else was filled in', (await names()).filter(x => /^Heir/.test(x)).length === n - 2, await names());
  await p.tab('target');
  await p.evaluate(() => { targetDocsRows[0].v2 = 9; dailyDocs[0].values[0] = 4; });
  await p.click('#target .subtab-btn >> nth=1');
  await p.both('Target, Push all totals over other figures', () => p.click('#pushToTargetBtn'), () => p.evaluate(() => targetDocsRows[0].v2), /Replace 1 figure /);
  p.asked = []; await p.click('#pushToTargetBtn'); ok('the same totals are pushed again without a question', !p.asked.length, p.asked);
  await p.both('Target, Close This Month', () => p.click('#startNewMonthBtn'), () => p.evaluate(() => [targetDocsRows[0], dailyDocs[0]]), /cannot be undone/);
  await p.tab('calc'); for (const x of ['30', '40']) { await p.fill('#ccExpr', x); await p.press('#ccExpr', 'Enter'); }
  const sum = () => p.evaluate(() => window.__ccGet().tape.length);
  await p.both('Calculator, Escape', () => p.press('#ccExpr', 'Escape'), sum, /Clear this sum/);
  for (const x of ['30', '40']) { await p.fill('#ccExpr', x); await p.press('#ccExpr', 'Enter'); } await p.both('Calculator, Clear', () => p.click('#ccClr'), sum, /Clear the history/);
  const roles = await p.evaluate(() => ['pvStatus', 'tkMsg', 'gvResultCount', 'startNewMonthNote', 'pushToTargetNote', 'ccSd', 'pvWarn'].map(i => document.getElementById(i).getAttribute('role')).join());
  ok('screen readers are told about results and warnings', roles === 'status,status,status,status,status,status,alert', roles);

  // ---- Inspection ----
  await p.tab('buildInsp'); await p.waitForFunction(() => { const w = document.getElementById('biFrame').contentWindow; return w && w.__biSave && w.document.readyState === 'complete'; }); await p.waitForTimeout(500);
  const f = p.frames()[1]; await f.evaluate(() => { window.print = () => {}; });
  const fill = async doc => { await f.fill('#f_doc', doc); await f.fill('#items [data-f=area]', '500'); };
  await f.fill('#items [data-f=area]', '500'); await f.click('#saveBtn');
  const note = await f.evaluate(() => { const d = document.getElementById('f_doc'), m = document.getElementById((d.getAttribute('aria-describedby') || 'none').split(' ')[0]), r = m && m.getBoundingClientRect(), top = window.frameElement.getBoundingClientRect().top;
    return { text: m && m.textContent, role: m && m.getAttribute('role'), invalid: d.getAttribute('aria-invalid'), focus: document.activeElement === d, below: r && r.top >= d.getBoundingClientRect().bottom - 1, seen: r && r.top + top > 0 && r.bottom + top < window.parent.innerHeight }; });
  ok('Save & Print without a number says so at the field, in sight', /Nothing was saved\. Enter the document no\./.test(note.text) && note.role === 'alert' && note.invalid === 'true' && note.focus && note.below && note.seen, note);
  await f.fill('#f_doc', '7'); ok('the message goes when a number is typed', await f.evaluate(() => !document.getElementById('docNote').textContent && !document.getElementById('f_doc').hasAttribute('aria-invalid')));
  const saved = () => f.evaluate(() => entries.map(e => [e.docFull, e.rows[0].area, e.rows.length]));
  p.yes = true; await f.click('#saveBtn'); ok('it is saved', (await saved()).length === 1, await saved());
  await f.fill('#items [data-f=area]', '600'); await f.fill('#f_doc', '7');
  await p.both('Inspection, saving over another entry', () => f.click('#saveBtn'), saved, /7\/\d+ is already saved/);
  await fill('8'); await f.click('.tab[data-tab=entries]');
  await p.both('Inspection, Open over an unsaved form', async () => { await f.click('.tab[data-tab=entries]'); await f.click('[data-open="0"]'); }, () => f.evaluate(() => docRaw), /replaces the inspection form/);
  await f.click('.tab[data-tab=inspection]');
  p.asked = []; p.yes = false; await f.fill('#items [data-f=area]', '650'); await f.click('#saveBtn');
  ok('an opened entry is saved again without that question', !p.asked.some(x => /already saved/.test(x)) && (await saved())[0][1] === '650', [p.asked, await saved()]);
  const rows = s => () => f.evaluate(s => document.querySelectorAll(s + ' tbody tr').length, s);
  await p.both('Inspection, × of a filled component', () => f.click('#items .rm >> nth=0'), () => f.evaluate(() => rows.length), /Remove component 1/);
  await f.click('.tab[data-tab=check]'); await f.click('#ckAdd'); await f.fill('#ckItems [data-f=area] >> nth=0', '500');
  await p.both('Check, × of a filled component', () => f.click('#ckItems .rm >> nth=0'), rows('#ckItems'), /Remove component 1/);
  await f.click('.tab[data-tab=entries]'); await p.both('Inspection, Delete of an entry', () => f.click('[data-del="0"]'), saved, /Delete entry 7\//);
  await f.click('.tab[data-tab=inspection]'); if (!await rows('#items')()) await f.click('#addRow');
  const texts = []; for (const t of ['madras', 'mangalore']) { await f.selectOption('#items [data-f=type] >> nth=0', t); texts.push(await f.evaluate(() => ['.w-type .sub', '.w-cls .sub'].map(s => document.querySelector('#items ' + s).textContent).join(' | '))); }
  ok('the whole type and class stand below the narrow boxes', /Madras terrace/.test(texts[0]) && /Mangalore tiled/.test(texts[1]) && texts.every(t => /\| \w · .+\. Depreciation/.test(t)), texts);
  await p.tab('target'); await p.click('#target .subtab-btn >> nth=0'); await p.click('#generateTargetReportBtn'); await p.emulateMedia({ media: 'print' });
  ok('the buttons of the target report are not printed', !await p.evaluate(() => [...document.querySelectorAll('.tr-actions')].some(x => x.checkVisibility()))); await p.emulateMedia({ media: null });
  ok('nothing is asked from the network', !outside.some(u => /fonts/.test(u)) && !await p.evaluate(() => /fonts\.g/.test(document.documentElement.outerHTML)), outside.slice(0, 3));

  // ---- Any normal font, and amounts in crores ----
  for (const font of ['the font of this computer', 'a wide font']) {
    const q = await open({ villivakkamSavedEntries: [entry(1), entry(2)], todayTokens: [token(1), token(2)] });
    await q.tab('buildInsp'); await q.waitForFunction(() => { const w = document.getElementById('biFrame').contentWindow; return w && w.__biSave && w.document.readyState === 'complete'; }); await q.waitForTimeout(500);
    const g = q.frames()[1]; if (font === 'a wide font') await wide(q);
    const put = o => g.evaluate(o => { for (const k in o) { const e = document.querySelector(k); e.value = o[k]; e.dispatchEvent(new Event('input', { bubbles: true })); e.dispatchEvent(new Event('change', { bubbles: true })); } }, o);
    await put({ '#items [data-f=area]': '48000', '#items [data-f=age]': '10', '#f_extent': '24000', '#f_gv': '71000', '#f_dland': '1500000000', '#f_dbldg': '90000000' });
    await put({ '#ckItems [data-f=area]': '48000', '#ckItems [data-f=age]': '10', '#ck_ext': '24000', '#ck_gv': '71000', '#ck_dland': '1500000000', '#ck_doc': '90000000' });
    const bad = [];
    // The layout changes where the page in the frame is 900, 1100, 1220, 1310 and 1800 px wide.
    const side = 1366 - await g.evaluate(() => innerWidth), widths = [1920, 1366, 1280, 1101, ...[900, 1100, 1220, 1310, 1800].flatMap(w => [w + side, w + side - 1]), 768, 360];
    for (const width of widths) for (const [t, id] of [['inspection', 'items'], ['check', 'ckItems']]) {
      await q.setViewportSize({ width, height: 768 }); await g.evaluate(t => document.querySelector(`.tab[data-tab=${t}]`).click(), t); await q.waitForTimeout(40);
      const r = await g.evaluate(id => { const b = document.getElementById(id).parentElement, lines = e => { const r = document.createRange(), n = e.firstChild; r.selectNodeContents(n && n.nodeType === 3 ? n : e); return new Set([...r.getClientRects()].map(x => Math.round(x.top))).size; };
        return { frame: innerWidth, over: b.scrollWidth - b.clientWidth, broken: [...b.querySelectorAll('td.num'), ...document.querySelectorAll('.v.grand')].filter(e => e.checkVisibility() && /\d/.test(e.textContent) && lines(e) > 1).map(e => e.textContent), cells: [...b.querySelectorAll('tbody tr:first-child td')].map(x => x.offsetWidth).join() }; }, id);
      const out = await sticksOut(g); if (r.frame >= 900 && r.over > 0 || r.broken.length || out.length) bad.push([width, id, r, out]);
    }
    ok('the tables of components fit from 900 px on, and no amount is broken, with ' + font, !bad.length, bad.slice(0, 3));
    for (const width of [1366, 768, 360]) {
      await q.setViewportSize({ width, height: 768 }); const found = [];
      const look = async name => { await q.waitForTimeout(60); const o = await sticksOut(q.mainFrame()); if (o.length) found.push([name, ...o]); };
      for (const t of ['docCheck', 'buildInsp', 'lease', 'stampSlab', 'heir', 'target', 'guideline', 'acts', 'calc']) {
        await q.tab(t); await look(t);
        if (t === 'docCheck') for (const x of ['dcPattaPanel', 'dcSavedPanel', 'dcWorkPanel', 'dcTokenPanel']) { await q.part(x); await look(x); }
        if (t === 'target') { await q.click('#target .subtab-btn >> nth=1'); await look('Daily Feed'); await q.click('#dailyViewMonthBtn'); await look('Month View'); await q.click('#dailyViewDayBtn'); await q.click('#target .subtab-btn >> nth=0'); }
      }
      ok(`nothing sticks out in the nine tabs at ${width} px with ${font}`, !found.length, found);
    }
    await q.context().close();
  }

  // ---- Paper, and tables that are longer or wider than the screen ----
  {
    const q = await open({ villivakkamSavedEntries: [entry(1)] });
    await q.evaluate(() => { document.getElementById('dcPrintArea').innerHTML = '<h1>x</h1><h2>x</h2><div class="pv-h3">x</div><table><tr><td>1</td></tr></table>'; });
    await q.emulateMedia({ media: 'print' });
    const paper = await q.evaluate(() => [...document.querySelectorAll('#dcPrintArea tr,#dcPrintArea h1,#dcPrintArea h2,#dcPrintArea .pv-h3')].map(e => { const c = getComputedStyle(e); return [e.tagName, e.tagName === 'TR' ? c.breakInside : c.breakAfter]; }));
    ok('on paper no row is cut and no heading stands alone at the foot', paper.length === 4 && paper.every(x => x[1] === 'avoid'), paper); await q.emulateMedia({ media: null });
    await q.part('dcWorkPanel'); const hint = await q.evaluate(() => [...document.querySelectorAll('#dcWorkPanel .dc-hint')].map(e => e.textContent).find(t => /Click a row/.test(t)));
    ok('the Work List says where its changes are kept', /Changes are saved in this browser\. Use Download CSV for a copy\.$/.test(hint), hint);
    await q.tab('buildInsp'); await q.waitForFunction(() => { const w = document.getElementById('biFrame').contentWindow; return w && w.__biSave && w.document.readyState === 'complete'; }); await q.waitForTimeout(400);
    const g = q.frames()[1]; await g.evaluate(() => { window.print = () => {}; });
    ok('an empty list of entries names the right button', /Save & Print/.test(await g.textContent('#noEntries')), await g.textContent('#noEntries'));
    await g.evaluate(() => { const s = document.getElementById('f_street'); document.getElementById('f_village').value = 'Nolambur'; s.dataset.cls = 'Residential'; s.value = 'SAMPLE NAGAR MAIN ROAD NORTH EXTENSION PHASE II (SAMPLE HOUSING SCHEME) | Residential'; });
    await g.fill('#f_doc', '7'); await g.fill('#items [data-f=area]', '48000'); await g.fill('#items [data-f=age]', '10'); await g.fill('#f_extent', '24000'); await g.fill('#f_dland', '1500000000'); await g.click('#saveBtn'); await g.click('.tab[data-tab=entries]');
    for (const width of [1366, 768, 360]) {
      await q.setViewportSize({ width, height: 768 }); await q.waitForTimeout(100);
      const r = await g.evaluate(() => { const b = document.getElementById('entries').parentElement.getBoundingClientRect(); return [...document.querySelectorAll('#entries tbody button')].map(x => { const o = x.getBoundingClientRect(), at = document.elementFromPoint(o.left + o.width / 2, o.top + o.height / 2); return [x.textContent, o.left >= b.left && o.right <= b.right + 1, at === x]; }); });
      ok(`Open, Print and Delete of an inspection are in sight at ${width} px`, r.length === 3 && r.every(x => x[1] && x[2]), r);
    }
    await q.setViewportSize({ width: 1366, height: 768 }); await g.click('[data-open="0"]'); await g.evaluate(() => buildReport()); await q.emulateMedia({ media: 'print' });
    const foot = await g.evaluate(() => getComputedStyle(document.querySelector('.report tfoot')).display); ok('the total of a report stands once, at its end', foot === 'table-row-group', foot); await q.emulateMedia({ media: null });
    const age = await g.evaluate(() => ['items', 'ckItems'].map(id => { document.getElementById(id).closest('.tabpane').hidden = false; const c = document.querySelector(`#${id} [data-o=dep] .sub`); c.style.width = '20px'; const w = document.createTreeWalker(c, NodeFilter.SHOW_TEXT); let n; while ((n = w.nextNode())) if (/\(n/.test(n.data)) { const r = document.createRange(); r.setStart(n, n.data.indexOf('(')); r.setEnd(n, n.data.indexOf(')') + 1); return new Set([...r.getClientRects()].map(x => Math.round(x.top))).size; } }));
    ok('"(n = 10)" stays in one line', age.join() === '1,1', age);
    await q.tab('target'); await q.click('#target .subtab-btn >> nth=1'); await q.click('#dailyViewMonthBtn');
    const month = await q.evaluate(() => [...document.querySelectorAll('#dailyMonthView .tablewrap')].map(b => { b.scrollTop = 9999; b.scrollLeft = 200; const o = b.getBoundingClientRect(), h = b.querySelector('thead tr'), t = [...h.children].map(x => Math.abs(x.getBoundingClientRect().top - o.top) < 3), f = h.children[0].getBoundingClientRect(); return { moved: b.scrollTop, heads: t.every(Boolean), corner: h.children[0].contains(document.elementFromPoint(f.left + 5, f.top + 5)) || o.top > innerHeight, high: o.height }; }));
    ok('Month View keeps its headings in sight', month.length === 3 && month.every(x => x.moved > 0 && x.heads && x.corner && x.high <= 645), month);
    await q.context().close();
  }

  // ---- Phones ----
  for (const width of [360, 320]) {
    const q = await open({ villivakkamSavedEntries: [entry(1), entry(2)], todayTokens: [token(1), token(2)] }, width), at = name => `${name} at ${width} px`;
    const page = () => q.evaluate(() => document.documentElement.scrollWidth - innerWidth);
    ok(at('the box for a share stands beside its words'), await q.evaluate(() => { const b = document.getElementById('feShare'), l = b.closest('label'), r = document.createRange(); r.selectNodeContents(l); r.setStartAfter(b); const a = b.getBoundingClientRect(), t = r.getClientRects()[0] || l.getBoundingClientRect(); return !b.offsetParent || a.right <= t.left + 1 && Math.abs(a.top + a.height / 2 - (t.top + t.height / 2)) < 12; }));
    await q.evaluate(n => { window.__ptSet([['1', n, '50', 'Female', 'Company/Firm/Trust', '0000000000']]); window.__ddSet([['1', 'R/Sample/BOOK 1/1000/2025', '05-06-2025', 'Sale Deed', n, n, '1,00,000', '25,000', 'Yes']]); }, NAME);
    const split = await q.evaluate(() => [...document.querySelectorAll('#dcPattaPanel table.pv-t td')].filter(td => td.checkVisibility() && /^(1,00,000|25,000|0000000000|Female|05-06-2025)$/.test(td.textContent.trim())).map(td => { const r = document.createRange(); r.selectNodeContents(td); return [td.textContent, new Set([...r.getClientRects()].map(x => Math.round(x.top))).size]; }));
    ok(at('amounts and words of an entry are not broken'), split.length >= 4 && split.every(x => x[0] === '05-06-2025' || x[1] === 1) && await page() <= 0, [split, await page()]);
    await q.fill('#pvTp', 'TP/100000009/2026');
    const tp = await q.evaluate(() => { const e = document.getElementById('pvTp'), c = getComputedStyle(e), t = document.createElement('canvas').getContext('2d'); t.font = c.font; return [t.measureText(e.value).width, e.clientWidth - parseFloat(c.paddingLeft) - parseFloat(c.paddingRight)]; });
    ok(at('the TP No. can be read in full'), tp[0] < tp[1], tp);
    const fade = await q.evaluate(async () => { const n = document.querySelector('#docCheck .subtabs'), see = () => ['::before', '::after'].map(x => getComputedStyle(n, x).opacity).join(), o = [n.scrollWidth > n.clientWidth + 4, see()]; n.scrollLeft = 9999; await new Promise(r => setTimeout(r, 100)); o.push(see()); n.scrollLeft = 0; return o; });
    ok(at('the row of parts fades where there is more'), !fade[0] || fade[1] === '0,1' && fade[2] === '1,0', fade); if (width === 320) ok('at 320 px it is longer than the page', fade[0], fade);
    await q.part('dcTokenPanel'); await q.click('#tkGen'); ok(at('the token report stays inside the page'), await page() <= 0, await page());
    // The name of a row is still in sight after the table is moved fully to the right.
    const stays = (box, cell) => q.evaluate(([box, cell]) => { const b = [...document.querySelectorAll(box)].find(x => x.checkVisibility()); b.scrollLeft = 9999; const c = [...b.querySelectorAll(cell)].find(x => x.checkVisibility()), r = c.getBoundingClientRect(), o = b.getBoundingClientRect(); return { moved: b.scrollLeft, from: Math.round(r.left - o.left), to: Math.round(o.right - r.right) }; }, [box, cell]);
    const good = r => r.moved > 0 && r.from >= -1 && r.to >= -1;
    await q.part('dcSavedPanel'); let r = await stays('#dcSavedPanel .dc-tw', '#seBody td:nth-child(2)'); ok(at('Saved Entries keep the TP No. in sight'), good(r), r);
    await q.tab('heir'); await q.fill('#heirPurchaserName', 'S. ' + 'Samplelongname'.repeat(5)); await q.waitForTimeout(100);
    r = await q.evaluate(() => { const t = document.querySelector('.flow-tree'), b = document.querySelector('.flow-root'); t.scrollLeft = 0; const x = b.getBoundingClientRect(), o = t.getBoundingClientRect(); return { left: x.left - o.left, right: o.right - x.right, cut: b.scrollWidth - b.clientWidth }; });
    ok(at('a long name in the heir chart can be read'), r.left >= -1 && r.cut <= 0, r);
    await q.fill('#heirSons', '6'); await q.dispatchEvent('#heirSons', 'change');
    r = await q.evaluate(() => { const t = document.querySelector('.flow-tree'); t.scrollLeft = 0; return Math.min(...[...t.querySelectorAll('.heirNameInput, .idx')].filter(x => x.checkVisibility()).map(x => x.getBoundingClientRect().left)) - t.getBoundingClientRect().left; });
    ok(at('the first heir of a wide chart can be reached'), r >= -1, r);
    r = await q.evaluate(() => { const b = document.getElementById('heirLawBox'), o = b.getBoundingClientRect(); return [...b.querySelectorAll('.field')].filter(x => x.checkVisibility()).map(x => o.right - x.getBoundingClientRect().right).sort((a, b) => a - b)[0]; });
    ok(at('the fields of the legal heir box fit'), r >= 0 && await page() <= 0, [r, await page()]);
    await q.tab('buildInsp'); await q.waitForFunction(() => { const w = document.getElementById('biFrame').contentWindow; return w && w.__biSave && w.document.readyState === 'complete'; }); await q.waitForTimeout(400);
    const g = q.frames()[1]; await g.evaluate(() => { window.print = () => {}; }); await g.fill('#f_doc', '7'); await g.fill('#items [data-f=area]', '500'); await g.click('#saveBtn'); await g.click('.tab[data-tab=entries]');
    r = await g.evaluate(() => { const t = document.getElementById('entries'), b = t.parentElement; b.scrollLeft = 9999; return { moved: b.scrollLeft, from: Math.round(t.querySelector('tbody td').getBoundingClientRect().left - b.getBoundingClientRect().left), to: 0 }; });
    ok(at('inspection Entries keep the number in sight'), good(r), r);
    for (const zoom of [false, true]) {
      if (zoom) await q.evaluate(() => { const b = [...document.querySelectorAll('#a11yBar button')].find(x => x.textContent.trim() === 'A+'); b.click(); b.click(); });
      const z = name => at(name) + (zoom ? ' with A+' : '');
      await q.tab('guideline'); r = await stays('.gv-scroll', 'tbody td:nth-child(2)'); ok(z('Guideline Value keeps the street in sight'), good(r), r);
      await q.tab('target'); await q.click('#target .subtab-btn >> nth=0'); r = await stays('#targetEditView .tablewrap', 'tbody td:first-child'); ok(z('Target keeps the name of a row in sight'), good(r), r);
      await q.click('#generateTargetReportBtn'); ok(z('the target report stays inside the page'), await page() <= 0, await page()); await q.click('#editTargetReportBtn');
      await q.click('#target .subtab-btn >> nth=1'); await q.click('#dailyViewMonthBtn'); r = await stays('#dailyMonthView .tablewrap', 'tbody td:first-child'); ok(z('Month View keeps the day in sight'), good(r), r);
      await q.click('#dailyViewDayBtn'); r = await q.evaluate(() => { const b = [...document.querySelectorAll('#dailyDayView .tablewrap')].find(x => x.checkVisibility()); return b.scrollWidth - b.clientWidth; }); ok(z('Day View needs no moving'), r <= 0, r);
    }
    await q.context().close();
  }
  ok('no page errors', !errors.length, errors);
  await browser.close();
})().catch(e => { console.error(e); process.exit(1); });
