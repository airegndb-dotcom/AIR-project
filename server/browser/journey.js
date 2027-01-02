// Uses the whole application the way an office does: several logins in Chromium against a real
// server with a new, temporary database. Run from the main folder: npm run test:server
// create_demo builds the sheet from src/ into the same temporary folder, so server/private/ is not used.
// JOURNEY_DB names an empty PostgreSQL database to use instead of SQLite.
const { chromium } = require('playwright'), { spawn, execFileSync } = require('child_process'), { python } = require('../../tests/python.js');
const fs = require('fs'), os = require('os'), path = require('path');
const server = path.join(__dirname, '..'), port = 8100 + process.pid % 800, site = `http://localhost:${port}`;
const folder = fs.mkdtempSync(path.join(os.tmpdir(), 'journey-'));
const assistant = require('./assistant.js'), standIn = assistant.start(python, server, port + 1000);
const env = { ...process.env, ...standIn.env, APP_DEV: '1', APP_DB_NAME: process.env.JOURNEY_DB || '', APP_DB_FILE: path.join(folder, 'test.sqlite3'), APP_SHEETS: path.join(folder, 'sheets'), PYTHONUNBUFFERED: '1' };
const manage = (...args) => execFileSync(python, ['manage.py', ...args], { cwd: server, env, encoding: 'utf8' });
let bad = 0;
const ok = (name, good, seen) => { if (!good) bad++; console.log((good ? 'PASS ' : 'FAIL ') + name + (good ? '' : ' ' + JSON.stringify(seen))); };

(async () => {
  manage('migrate', '-v0'); manage('create_demo');
  const app = spawn(python, ['manage.py', 'runserver', String(port), '--noreload'], { cwd: server, env, stdio: ['ignore', 'pipe', 'pipe'] });
  let log = ''; app.stdout.on('data', d => log += d); app.stderr.on('data', d => log += d);
  const browser = await chromium.launch();
  try {
    for (let i = 0; i < 100; i++) { if (await fetch(site).then(() => true, () => false)) break; await new Promise(r => setTimeout(r, 100)); }
    const errors = [];
    const login = async name => {
      const context = await browser.newContext({ acceptDownloads: true }), page = await context.newPage();
      const me = { name, context, page, answers: [], asked: [] };
      page.setDefaultTimeout(8000);
      page.on('pageerror', e => errors.push(`${name}: ${e.message}`));
      page.on('dialog', d => { me.asked.push(d.type() === 'beforeunload' ? 'beforeunload' : d.message()); if (d.type() === 'beforeunload' && me.stay) return d.dismiss(); if (me.refuses?.test(d.message())) return d.dismiss(); return d.type() === 'prompt' ? d.accept(me.answers.shift() ?? '') : d.accept(); });
      // The browser only asks Google for fonts and translation, which these checks do not need.
      await context.route(u => u.hostname !== 'localhost', r => r.abort());
      // Every answer renews the login, so one that comes late would sign in again. Forms ask 0.3 s after typing.
      const asking = new Set();
      // What a page still sends while it is left never ends here, so a new page starts the list again.
      context.on('request', r => { if (r.isNavigationRequest()) asking.clear(); asking.add(r); });
      for (const end of ['requestfinished', 'requestfailed']) context.on(end, r => { asking.delete(r); });
      me.signOut = async () => {
        for (let quiet = 0; quiet < 6; quiet = asking.size ? 0 : quiet + 1) await new Promise(r => setTimeout(r, 100));
        await context.clearCookies();
      };
      await page.goto(site + '/login/');
      await page.fill('[name=username]', name); await page.fill('[name=password]', 'demo-' + name);
      await page.click('main button');
      me.sheet = async (query = '') => {
        await me.page.goto(site + '/sheet/' + query);
        const frame = await (await me.page.waitForSelector('iframe.sheet')).contentFrame();
        await frame.waitForSelector('#srvState');
        await frame.waitForFunction(() => document.readyState === 'complete');
        return me.frame = frame;
      };
      me.tab = t => me.frame.click(`.tab-btn[data-tab="${t}"]`);
      me.state = () => me.frame.textContent('#srvState');
      me.saved = async () => { await me.frame.evaluate(() => new Promise(done => setTimeout(done, 600))); await me.frame.waitForFunction(() => /Saved on the server|saved\. It is in Records/.test(document.getElementById('srvState').textContent)); };
      me.type = (id, value) => me.frame.evaluate(([id, value]) => { const e = document.getElementById(id); e.value = value; e.dispatchEvent(new Event('input', { bubbles: true })); e.dispatchEvent(new Event('change', { bubbles: true })); }, [id, value]);
      // Does something that opens the sheet again by itself, and waits until that page has saved all.
      me.reopens = async act => { await me.frame.evaluate(() => { window.old = true; }); await act(); await me.frame.waitForFunction(() => !window.old && document.readyState === 'complete' && document.getElementById('srvState')); await me.saved(); };
      me.arrived = text => me.page.waitForResponse(r => /sheet\/(store|work-list)/.test(r.url()) && (r.request().postData() || '').includes(text));
      me.says = (id, text) => me.frame.waitForFunction(([id, text]) => document.getElementById(id).textContent.includes(text), [id, text]);
      // Tries to close the page and stays. Returns whether the browser asked.
      me.asksToClose = async () => { me.asked = []; me.stay = true; await me.page.close({ runBeforeUnload: true }); await new Promise(r => setTimeout(r, 700)); me.stay = false; return me.asked.includes('beforeunload'); };
      me.value = id => me.frame.evaluate(id => document.getElementById(id).value, id);
      return me;
    };
    // Signing in opens the sheet, and the first time its rows move to the database. One of them is too long.
    const own = fs.readdirSync(env.APP_SHEETS).map(f => path.join(env.APP_SHEETS, f)).find(f => /office-/.test(f)), whole = fs.readFileSync(own, 'utf8');
    fs.writeFileSync(own, whole.replace('var dcRows = [', `var dcRows = [{"tp":"TP/9/2026","remark":"${'x'.repeat(5001)}"},`));
    const [staff, officer, viewer, admin] = await Promise.all(['staff', 'officer', 'viewer', 'admin'].map(login));

    // ---- The administrator sees no office data ----
    ok('the administrator lands on the admin portal', (await admin.page.textContent('body')).includes('Demo Registrar Office'));
    for (const url of ['/sheet/', '/sheet/file/', '/records/']) {
      const r = await admin.page.goto(site + url);
      ok(`the administrator cannot open ${url}`, r.status() === 403, r.status());
    }

    await admin.page.goto(site + '/admin/'); await admin.page.click('nav >> text=Administrators'); await admin.page.waitForURL(/history/);
    ok('but sees the sign-ins of administrators', /\(admin\)\s*Signed in/.test(await admin.page.textContent('table')) && !/staff/.test(await admin.page.textContent('table')));

    // ---- Google Translate ----
    const google = []; viewer.context.on('request', r => { if (/google/.test(r.url())) google.push(r.url()); });
    await viewer.sheet(); await viewer.frame.click('#trBtn');
    ok('Translate asks first', /read everything on this page/.test(await viewer.frame.textContent('#gtAsk')) && !google.length, google);
    await viewer.frame.click('#gtNo'); ok('Cancel contacts nobody', await viewer.frame.isHidden('#gtWrap') && !google.length, google);
    await viewer.frame.click('#trBtn'); await viewer.frame.click('#gtYes'); await viewer.says('gtMsg', 'could not load');
    ok('only a yes asks Google', google.length === 1 && google[0].startsWith('https://translate.google.com/'), google);

    // ---- An own sheet with a row that cannot be saved ----
    await staff.sheet();
    ok('the sheet says that the work list cannot be saved', /^The Work List cannot be saved\. Tell your administrator/.test(await staff.state()), await staff.state());
    await staff.frame.click('#srvState button');
    ok('and which row is wrong', /Row 1 \(TP\/9\/2026\): “Schedule \/ remark” is longer/.test(await staff.frame.textContent('#upState')), await staff.frame.textContent('#upState'));
    await staff.frame.click('#dcAdd'); await staff.frame.fill('#dcEditor [data-f="tp"]', 'TP/10/2026'); await staff.page.waitForTimeout(1000);
    ok('and asks before what was typed there is lost', /^The Work List cannot/.test(await staff.state()) && await staff.asksToClose(), [await staff.state(), staff.asked]);
    fs.writeFileSync(own, whole);

    // ---- Unfinished forms ----
    await staff.sheet();
    await staff.tab('lease'); await staff.type('lrLessor', 'Sample Lessor One'); await staff.saved();
    await staff.sheet();
    ok('an unfinished lease is back after a reload', await staff.value('lrLessor') === 'Sample Lessor One', await staff.value('lrLessor'));
    await officer.sheet();
    ok('a colleague does not see it', await officer.value('lrLessor') !== 'Sample Lessor One');
    ok('nothing is kept in the browser', await staff.page.evaluate(() => Object.keys(localStorage).length) === 0);
    const reports = async (me, id) => { const [d] = await Promise.all([me.page.waitForEvent('download'), me.frame.click(id)]); return d.suggestedFilename(); };

    // ---- Lease kept under a name ----
    await staff.tab('lease'); staff.answers = ['Lease one']; await staff.frame.click('#srvKeep'); await staff.saved();
    ok('Save to office says where the report is', (await staff.state()).trim() === '“Lease one” saved. It is in Records.', await staff.state());
    await staff.type('inMonthlyRent', '1234'); await staff.saved();
    ok('the next change is reported as usual', /Saved on the server/.test(await staff.state()), await staff.state());

    // ---- The state never moves a button ----
    const places = () => staff.frame.evaluate(() => [...document.querySelectorAll('#srvTop button')].filter(b => b.checkVisibility() && !b.closest('#srvState')).map(b => { const r = b.getBoundingClientRect(); return [b.textContent.trim(), Math.round(r.left), Math.round(r.top)].join(); }).join('; '));
    const say = t => staff.frame.evaluate(t => { const s = document.getElementById('srvState'); const old = s.textContent; s.textContent = t; return old; }, t);
    for (const width of [1366, 768, 360]) {
      await staff.page.setViewportSize({ width, height: 768 }); await staff.page.waitForTimeout(150);
      const old = await say('✓ Saved on the server'), before = await places(), seen = [];
      for (const t of ['Saving…', '“A lease with a very long name that goes on and on for a whole line” saved. It is in Records.']) { await say(t); seen.push(await places()); }
      await say(old); ok(`the buttons at the top stay in place at ${width} px`, seen.every(x => x === before), [before, seen]);
    }
    const before = await places(); await staff.page.route('**/sheet/store/', r => r.abort()); await staff.type('inMonthlyRent', '1235');
    await staff.frame.waitForFunction(() => /NOT SAVED/.test(document.getElementById('srvState').textContent)); await staff.frame.evaluate(() => scrollTo(0, 900));
    const problem = await staff.frame.evaluate(() => { const r = document.getElementById('srvState').getBoundingClientRect(); return [r.top >= 0, r.bottom <= innerHeight + 1, r.height > 20]; });
    await staff.frame.evaluate(() => scrollTo(0, 0)); const after = await places();
    ok('NOT SAVED stays in sight on a long page and moves no button', problem.every(Boolean) && before === after, [problem, before, after]);
    await staff.page.unroute('**/sheet/store/'); await staff.frame.click('#srvState button'); await staff.saved(); await staff.page.setViewportSize({ width: 1280, height: 720 });
    await staff.type('lrLessor', 'Sample Lessor Two'); staff.answers = ['Lease two']; await staff.frame.click('#srvKeep'); await staff.saved();
    const keepAgain = async () => { staff.asked = []; staff.answers = ['Lease two']; await staff.frame.click('#srvKeep'); await staff.saved(); return staff.asked; };
    const once = await keepAgain(); ok('saving again under the same name asks one question, which says that it replaces', once.length === 1 && /Save this tab again as “Lease two”\? It replaces/.test(once[0]), once);
    await staff.sheet(); await staff.tab('lease'); const surprise = await keepAgain(); ok('a name that is taken is still asked about', surprise.length === 2 && /already saved/.test(surprise[1]), surprise);
    await officer.page.goto(site + '/records/?kind=lease');
    const names = await officer.page.locator('tbody a, table a').allTextContents();
    ok('the office sees both saved leases', names.includes('Lease one') && names.includes('Lease two'), names);
    await officer.page.click('text="Lease one"');
    officer.frame = await (await officer.page.waitForSelector('iframe.sheet')).contentFrame();
    await officer.frame.waitForSelector('#srvState');
    ok('opening one shows its figures', await officer.value('lrLessor') === 'Sample Lessor One', await officer.value('lrLessor'));
    ok('it opens on the lease tab', await officer.frame.isVisible('#lease'));

    // ---- Legal heirs ----
    await staff.tab('heir'); await staff.type('heirPurchaserName', 'Sample Owner'); await staff.type('heirSons', '3');
    staff.answers = ['Family one']; await staff.frame.click('#srvKeep'); await staff.saved();
    ok('an heir chart is saved', !/NOT SAVED/.test(await staff.state()), await staff.state());
    const column = n => [...document.querySelectorAll('#heirLawOut tr, #shares tr')].map(r => r.cells[n]?.textContent.replace(/\s+/g, '')).slice(1, -1);
    const shares = [await staff.frame.evaluate(column, 3), await staff.frame.evaluate(column, 4)];
    await officer.page.goto(site + '/records/?kind=heir'); await officer.page.click('text="Heirs and shares"');
    const worked = [await officer.page.evaluate(column, 3), await officer.page.evaluate(column, 4)];
    ok('the server works out the same shares', shares[0].length > 0 && JSON.stringify(shares) === JSON.stringify(worked), [shares, worked]);

    // ---- Target figures are shared ----
    await staff.tab('target'); await staff.type('targetRefNo', 'REF-77'); await staff.saved();
    await officer.sheet();
    ok('the office shares the target figures', await officer.value('targetRefNo') === 'REF-77', await officer.value('targetRefNo'));
    // Two people change them at the same time.
    await officer.type('targetRefNo', 'REF-officer'); await officer.saved();
    await staff.type('targetRefNo', 'REF-staff');
    await staff.frame.waitForFunction(() => /also changed/.test(document.getElementById('srvState').textContent));
    ok('a clash names the other person', /Demo Officer also changed the target figures/.test(await staff.state()), await staff.state());
    ok('closing with an unanswered clash asks first', await staff.asksToClose(), staff.asked);
    await staff.reopens(() => staff.frame.click('#srvState button:has-text("Use theirs")'));
    staff.frame = await (await staff.page.waitForSelector('iframe.sheet')).contentFrame(); await staff.frame.waitForSelector('#srvState');
    ok('"Use theirs" shows their figures', await staff.value('targetRefNo') === 'REF-officer', await staff.value('targetRefNo'));

    // ---- Tokens and saved entries ----
    await staff.tab('docCheck'); await staff.frame.click('#dcTokenBtn');
    const paste = await staff.frame.evaluate(() => [...document.querySelectorAll('textarea')].filter(x => x.offsetParent).map(x => x.id));
    ok('the token box is there', paste.length > 0, paste);
    await staff.frame.evaluate(() => { localStorage.setItem('todayTokens', JSON.stringify([{ tp: 'TP/5/2026', nature: 'Sale', status: '', date: '' }, { tp: 'TP/6/2026', nature: 'Gift', status: '', date: '' }])); });
    await staff.saved();
    await officer.sheet();
    ok('tokens are shared', /\(2\)/.test(await officer.frame.textContent('#dcTokenBtn')), await officer.frame.textContent('#dcTokenBtn'));
    await officer.type('pvTp', 'TP/9/2026'); await officer.type('pvPaste', '');
    // Both add a token at the same moment: neither is lost.
    const append = tp => { const l = JSON.parse(localStorage.getItem('todayTokens') || '[]'); l.push({ tp, nature: 'Sale', status: '', date: '' }); localStorage.setItem('todayTokens', JSON.stringify(l)); };
    await Promise.all([staff.frame.evaluate(append, 'TP/7/2026'), officer.frame.evaluate(append, 'TP/8/2026')]);
    await Promise.all([staff.saved(), officer.saved()]); await staff.sheet();
    ok('tokens added by two people at once are both kept', /\(4\)/.test(await staff.frame.textContent('#dcTokenBtn')), await staff.frame.textContent('#dcTokenBtn'));

    // ---- A colleague approves a token while it is being changed ----
    const approve = async (...tps) => { for (const tp of tps) { await officer.page.goto(site + '/records/?kind=todayTokens&q=' + tp); await officer.page.click('button:text-is("Approve and lock")'); await officer.page.click('#confirm-yes'); await officer.page.waitForLoadState(); } };
    const token = tp => staff.frame.evaluate(tp => JSON.parse(localStorage.getItem('todayTokens')).findIndex(x => x.tp === tp), tp);
    const renumber = async (at, tp) => { await staff.frame.click(`[data-tkedit="${at}"]`); await staff.frame.fill('[data-ed="tp"]', tp); await staff.frame.click(`[data-tksave="${at}"]`); };
    await staff.tab('docCheck'); await staff.frame.click('#dcTokenBtn'); await staff.frame.click('#tkAll');
    const [five, six] = [await token('TP/5/2026'), await token('TP/6/2026')];
    await approve('TP/5/2026', 'TP/6/2026');
    await renumber(five, 'TP/55/2026'); await staff.saved();
    await staff.frame.fill(`[data-tkrem="${six}"]`, 'Typed too late'); await staff.says('srvState', 'approved and locked');
    await renumber(six, 'TP/66/2026'); await staff.saved();
    await officer.sheet();
    const tokens = async me => me.frame.evaluate(() => JSON.parse(localStorage.getItem('todayTokens')).map(x => x.tp + ' ' + (x.remark || '')).sort().join());
    ok('under another number it becomes a new token, and the approved one stays', await tokens(officer) === 'TP/5/2026 ,TP/55/2026 ,TP/6/2026 ,TP/66/2026 Typed too late,TP/7/2026 ,TP/8/2026 ', await tokens(officer));
    ok('the page that did this has them all, so its backup has too', await tokens(staff) === await tokens(officer), await tokens(staff));
    for (const at of [Math.max(five, six), Math.min(five, six)]) { await staff.frame.click(`[data-tkedit="${at}"]`); await staff.frame.click(`[data-tkdel="${at}"]`); }
    await staff.saved(); await officer.sheet();
    ok('and deleting the new ones leaves the approved ones alone', await tokens(officer) === 'TP/5/2026 ,TP/6/2026 ,TP/7/2026 ,TP/8/2026 ', await tokens(officer));

    // ---- A token that the server refuses, beside a good one ----
    await staff.sheet(); await staff.frame.click('.tab-btn[data-tab="lease"]');
    const tokenList = change => staff.frame.evaluate(change => { const l = JSON.parse(localStorage.getItem('todayTokens')); localStorage.setItem('todayTokens', JSON.stringify(change ? [...l, { tp: 'TP/70/2026', remark: 'x'.repeat(1000001) }, { tp: 'TP/71/2026' }] : l.filter(x => !/7[01]/.test(x.tp)))); }, change);
    await Promise.all([staff.arrived('TP/71'), tokenList(true)]); await staff.says('srvState', 'NOT SAVED: TP/70/2026. This is too large'); await officer.sheet();
    ok('a refused token is named and does not hold back the next one', /TP\/71/.test(await tokens(officer)) && !/TP\/70/.test(await tokens(officer)), await tokens(officer));
    ok('closing then asks first', await staff.asksToClose(), staff.asked);
    await tokenList(false);
    await staff.saved();
    const badEntry = change => staff.frame.evaluate(change => { const k = 'villivakkamSavedEntries', l = JSON.parse(localStorage.getItem(k) || '[]'); localStorage.setItem(k, JSON.stringify(change ? [...l, { tp: 'TP/78/2026' }] : l.filter(x => x.tp !== 'TP/78/2026'))); }, change);
    await badEntry(true); await staff.says('srvState', 'NOT SAVED: TP/78/2026. This entry could not be understood');
    ok('also when the refused entry is small', await staff.asksToClose(), staff.asked);
    await badEntry(false); await staff.saved(); await tokenList(true); await staff.says('srvState', 'NOT SAVED: TP/70/2026'); await tokenList(false);
    ok('closing right after a change of a shared list asks first', await staff.asksToClose(), staff.asked);
    await staff.saved();

    // The page opens again for a colleague's figures while a token is being edited.
    await officer.sheet(); await officer.type('targetRefNo', 'REF-token-1'); await officer.saved(); await staff.type('targetRefNo', 'REF-token-2');
    await staff.frame.waitForFunction(() => /also changed/.test(document.getElementById('srvState').textContent));
    await staff.tab('docCheck'); await staff.frame.click('#dcTokenBtn'); await staff.frame.click('#tkAll');
    const seven = await token('TP/7/2026');
    await staff.frame.click(`[data-tkedit="${seven}"]`); await staff.frame.fill(`[data-of="${seven}"][data-ed="remark"]`, 'Typed meanwhile');
    await Promise.all([staff.page.waitForEvent('framenavigated'), staff.frame.click('#srvState button:has-text("Use theirs")')]); await staff.page.waitForTimeout(1500); await staff.sheet();
    const meanwhile = await staff.frame.evaluate(() => JSON.parse(localStorage.getItem('todayTokens')).filter(x => x.remark === 'Typed meanwhile').length);
    ok('text typed in a token is kept when a colleague’s figures are taken', meanwhile === 1, meanwhile);

    // Numbers of tokens that are used again.
    const change = f => staff.frame.evaluate(f => localStorage.setItem('todayTokens', JSON.stringify(new Function('l', f)(JSON.parse(localStorage.getItem('todayTokens'))))), f);
    await change("return l.filter(x => x.tp !== 'TP/8/2026')"); await change("return [...l, { tp: 'TP/8/2026', remark: 'Typed new' }]"); await staff.saved(); await officer.sheet();
    ok('a token that was deleted can be entered again at once', /TP\/8\/2026 Typed new/.test(await tokens(officer)), await tokens(officer));
    await change("l.push({ tp: 'TP/80/2026' }); return l"); await staff.saved();
    await change("l.find(x => x.tp === 'TP/80/2026').tp = 'TP/8/2026'; return l"); await staff.says('srvState', 'NOT SAVED: TP/8/2026');
    await change("return l.filter(x => x.remark !== 'Typed new')"); await staff.saved(); await officer.sheet();
    ok('a number that was taken is saved once it is free', (await tokens(officer)).split(',').filter(x => /TP\/8\/|TP\/80/.test(x)).join() === 'TP/8/2026 ', await tokens(officer));

    // ---- The Work List, with two people ----
    const work = async me => { await me.tab('docCheck'); await me.frame.click('[data-dcsub="dcWorkPanel"]'); };
    const openRow = (me, tp) => me.frame.click(`#dcBody tr:has-text("${tp}") .dc-open`);
    // Without the three sample rows that the demo office starts with.
    const rowsOf = me => me.frame.evaluate(() => window.__dcRows().map(r => r.tp).filter(tp => !/^TP\/10000000[1-3]\//.test(tp)));
    const field = (me, name) => me.frame.inputValue(`#dcEditor [data-f="${name}"]`);
    const put = (me, name, value) => me.frame.fill(`#dcEditor [data-f="${name}"]`, value);
    const says = (me, id, text) => me.says(id, text);
    const listState = me => me.frame.textContent('#upState');
    const addRow = async (me, tp) => { await me.frame.click('#dcAdd'); await put(me, 'tp', tp); await put(me, 'nature', 'Sale'); await me.saved(); };
    await staff.sheet(); await work(staff); await addRow(staff, 'TP/100000021/2026'); await addRow(staff, 'TP/100000022/2026');
    await officer.sheet(); await work(officer);
    ok('a colleague sees the new rows', (await rowsOf(officer)).join() === 'TP/100000021/2026,TP/100000022/2026', await rowsOf(officer));
    await openRow(officer, 'TP/100000021'); await put(officer, 'village', 'Officer village'); await officer.saved();
    await openRow(staff, 'TP/100000021'); await put(staff, 'village', 'Staff village'); await says(staff, 'upState', 'also changed');
    ok('a clash in the list names the person and the row', /Demo Officer also changed TP\/100000021\/2026/.test(await listState(staff)), await listState(staff));
    ok('and the top line does not say "Saved"', /^Work List: NOT SAVED/.test(await staff.state()), await staff.state());
    await staff.tab('lease'); await Promise.all([staff.arrived('During a clash'), staff.type('lrLessor', 'During a clash')]); await staff.page.waitForTimeout(200);
    ok('also not on another tab, after that one was saved', /^Work List: NOT SAVED/.test(await staff.state()), await staff.state());
    await staff.frame.click('#srvState button:has-text("Open the Work List")');
    ok('its button opens the list', await staff.frame.isVisible('#upState'));
    await staff.frame.click('#upState button:has-text("Keep mine")'); await staff.saved();
    await officer.sheet(); await work(officer); await openRow(officer, 'TP/100000021');
    ok('"Keep mine" reaches the colleague', await field(officer, 'village') === 'Staff village', await field(officer, 'village'));
    await staff.context.route('**/sheet/work-list/', r => r.abort());
    await put(staff, 'remark', 'Typed without a connection'); await says(staff, 'upState', 'Not saved');
    ok('when the list cannot be saved, the top line says so', /^Work List: NOT SAVED/.test(await staff.state()), await staff.state());
    await staff.context.unroute('**/sheet/work-list/'); await staff.frame.click('#upState button:has-text("Try again")'); await staff.saved();
    // One row that the server refuses does not hold back the others. This one is also more than a closing page may send.
    await put(staff, 'remark', 'அ'.repeat(30000)); await says(staff, 'srvState', 'NOT SAVED');
    const refusal = await listState(staff);
    ok('a refused row is named, with its field', /TP\/100000021\/2026.*Schedule \/ remark.*longer than 5000/.test(refusal), refusal);
    await openRow(staff, 'TP/100000022'); await Promise.all([staff.arrived('Still arrives'), put(staff, 'remark', 'Still arrives')]); await staff.page.waitForTimeout(200);
    ok('and the message stays', /^Work List: NOT SAVED/.test(await staff.state()) && await listState(staff) === refusal, [await staff.state(), await listState(staff)]);
    await officer.sheet(); await work(officer); await openRow(officer, 'TP/100000022');
    ok('a later row is still saved', await field(officer, 'remark') === 'Still arrives', await field(officer, 'remark'));
    await openRow(staff, 'TP/100000021'); await put(staff, 'remark', 'Short'); await staff.saved();
    await openRow(staff, 'TP/100000022'); await staff.frame.click('#dcDel'); await staff.saved();
    await put(officer, 'remark', 'Changed too late'); await says(officer, 'upState', '(deleted it)');
    await officer.frame.click('#upState button:has-text("Use theirs")'); await officer.saved(); await officer.sheet();
    ok('a deleted row is gone for the colleague', (await rowsOf(officer)).join() === 'TP/100000021/2026', await rowsOf(officer));

    // ---- Uploading a document to the Work List ----
    const upload = async (press, name, content) => {
      const [chooser] = await Promise.all([staff.page.waitForEvent('filechooser'), press()]);
      await chooser.setFiles({ name, mimeType: 'text/plain', buffer: Buffer.from(content) });
      await staff.frame.waitForFunction(name => { const p = document.getElementById('upPanel'); return !p.inert && p.textContent.includes(name); }, name, { timeout: 30000 }); // one step waits its turn for 6 seconds
      return staff.frame.textContent('#upPanel');
    };
    const toNew = () => staff.frame.click('button:text-is("Upload to new row")');
    const toRow = tp => () => staff.frame.locator('#dcBody tr', { hasText: tp }).locator('.up-cell button').click();
    const deed = tp => `DEED OF ABSOLUTE SALE\n${tp}\nSCHEDULE OF PROPERTY\nSamplevakkam Village, Survey No. 45/2A, T.S. No. 12/3,\nan extent of 1,200 sq.ft and built-up area of 850 sq.ft.\n`;
    let seen = await upload(toNew, 'empty.txt', ' ');
    ok('a file that cannot be read adds no row, and says why', /No text was found/.test(seen) && await staff.frame.isVisible('#upPanel') && (await rowsOf(staff)).length === 1, [seen, await rowsOf(staff)]);
    let uploads = 0; staff.page.on('request', r => { if (r.url().endsWith('/sheet/read/')) uploads++; });
    seen = await upload(toNew, 'large.txt', Buffer.alloc(15 * 1024 * 1024 + 1, 'a'));
    ok('a file over 15 MB is not sent, and says what to do', /larger than 15 MB\. Scan it at a lower quality or split it/.test(seen) && !uploads, [seen, uploads]);
    seen = await upload(toNew, 'other.txt', 'Nothing of use here.');
    ok('a file without details adds no row', /no row was added/.test(seen) && (await rowsOf(staff)).length === 1, [seen, await rowsOf(staff)]);
    seen = await upload(toNew, 'new.txt', deed('TP/100000023/2026')); await staff.saved();
    ok('a file fills in a new row', await field(staff, 'tp') === 'TP/100000023/2026' && await field(staff, 'village') === 'Samplevakkam' && (await rowsOf(staff)).length === 2, [seen, await rowsOf(staff)]);
    let refusals = 2;
    await staff.page.route('**/sheet/read/', route => refusals-- > 0 ? route.fulfill({ status: 429, contentType: 'application/json', body: '{"error":"Busy"}' }) : route.continue());
    const waits = staff.frame.waitForFunction(() => /Waiting for another file to finish/.test(document.getElementById('upPanel').textContent) && !!document.getElementById('upCancel'));
    seen = await upload(toNew, 'waits.txt', 'Nothing of use here.'); await waits;
    ok('a file waits for another one and is then read by itself', refusals === -1 && /no row was added/.test(seen) && !await staff.frame.isVisible('#upCancel'), [seen, refusals]);
    refusals = 99;
    const cancelled = staff.frame.click('#upCancel');
    seen = await upload(toNew, 'cancelled.txt', deed('TP/100000098/2026')); await cancelled;
    ok('a waiting file can be cancelled', /Cancelled\. This file was not read/.test(seen) && (await rowsOf(staff)).length === 2, [seen, await rowsOf(staff)]);
    await staff.page.unroute('**/sheet/read/');
    await staff.page.route('**/sheet/read/', route => route.fulfill({ status: 503, contentType: 'text/html', body: '' }));
    seen = await upload(toNew, 'restart.txt', deed('TP/100000097/2026'));
    ok('a file sent while the server restarts says what to do', /The server is not ready\. Try again in a minute/.test(seen) && (await rowsOf(staff)).length === 2, [seen, await rowsOf(staff)]);
    await staff.page.unroute('**/sheet/read/');
    seen = await upload(toRow('TP/100000021'), 'same.txt', deed('TP/100000021/2026'));
    ok('a file fills in only the empty fields of a row', await field(staff, 'sno') === '45/2A' && await field(staff, 'village') === 'Staff village' && /row has “Staff village”, file has “Samplevakkam”/.test(seen), [seen, await field(staff, 'sno'), await field(staff, 'village')]);
    await staff.saved(); await staff.frame.click('#upPanel button:text-is("Undo")'); await staff.saved();
    ok('Undo empties them again', await field(staff, 'sno') === '' && await field(staff, 'village') === 'Staff village' && await field(staff, 'nature') === 'Sale', await field(staff, 'sno'));
    seen = await upload(toRow('TP/100000021'), 'wrong.txt', deed('TP/100000099/2026'));
    ok('a file for another TP number changes nothing', /This file is for TP\/100000099\/2026, but this row is TP\/100000021\/2026/.test(seen) && await field(staff, 'tp') === 'TP/100000021/2026' && await field(staff, 'sno') === '', seen);
    await officer.sheet(); await work(officer); await openRow(officer, 'TP/100000023');
    ok('the colleague gets the row that was read', await field(officer, 'sno') === '45/2A', await field(officer, 'sno'));
    await staff.sheet();

    // ---- Building inspection, in its own frame ----
    await staff.tab('buildInsp');
    const inspect = async me => { const f = await (await me.frame.waitForSelector('#biFrame')).contentFrame(); await f.waitForSelector('#saveBtn', { state: 'attached' }); return f; };
    let bi = await inspect(staff);
    await bi.evaluate(() => { window.print = () => {}; });
    await bi.fill('#f_doc', '123'); await bi.locator('#f_doc').blur();
    await bi.click('#saveBtn'); await staff.saved();
    await officer.page.goto(site + '/records/?kind=building-inspection-entries');
    const row = officer.page.locator('tr', { hasText: 'Building inspection' });
    ok('an inspection reaches the records', await row.count() === 1, await row.count());
    ok('the server agrees with its figures', /Figures checked/.test(await row.textContent()), await row.textContent());
    const number = (await row.locator('a').textContent()).trim();

    // ---- Approval locks it ----
    await row.locator('button', { hasText: 'Approve and lock' }).click(); await officer.page.click('#confirm-yes');
    ok('the officer approves it', /Approved/.test(await officer.page.textContent('table')));
    await staff.sheet(); await staff.tab('buildInsp'); bi = await inspect(staff);
    await bi.click('.tab[data-tab="entries"]'); await bi.click('#entries [data-del="0"]');
    await staff.frame.waitForFunction(() => /locked/.test(document.getElementById('srvState').textContent));
    ok('an approved inspection cannot be deleted', (await staff.state()).includes(number + ' is approved and locked'), await staff.state());
    await staff.reopens(() => staff.frame.click('#srvState button:has-text("Discard my change")'));
    await staff.sheet(); await staff.tab('buildInsp'); bi = await inspect(staff);
    ok('it is put back', await bi.textContent('#entryCount') === '1', await bi.textContent('#entryCount'));
    await officer.page.goto(site + '/records/');
    await officer.page.click('.reopen summary'); await officer.page.fill('input[name=reason]', 'Wrong floor area'); await officer.page.click('.reopen button');
    ok('reopening is in the history', await officer.page.goto(site + '/history/').then(async () => /Wrong floor area/.test(await officer.page.textContent('body'))));
    await officer.page.goto(site + '/records/?kind=building-inspection-entries'); await officer.page.click(`table a:text-is("${number}")`);
    officer.frame = await (await officer.page.waitForSelector('iframe.sheet')).contentFrame();
    await officer.frame.waitForSelector('#srvState'); bi = await inspect(officer); await officer.page.waitForTimeout(500);
    ok('an inspection opens from the records', await bi.evaluate(() => docFull()) === number, await bi.evaluate(() => docFull()));

    await bi.fill('#f_extent', '4321'); await officer.saved(); officer.asked = [];
    await officer.page.goto(site + '/records/?kind=building-inspection-entries'); await officer.page.click(`table a:text-is("${number}")`);
    await officer.page.waitForTimeout(2500);
    ok('an unfinished inspection is not replaced without asking', officer.asked.some(x => /It replaces the inspection form/.test(x) && /press Cancel and use Save & Print first/.test(x)), officer.asked);

    // ---- A viewer ----
    await viewer.sheet();
    ok('a viewer is told that nothing is saved', /View only/.test(await viewer.state()), await viewer.state());
    let sent = 0; viewer.page.on('request', r => { if (r.method() === 'POST') sent++; });
    await viewer.tab('target'); await viewer.type('targetRefNo', 'viewer'); await viewer.page.waitForTimeout(900);
    ok('a viewer sends nothing', sent === 0, sent);
    ok('a viewer has no Clear and no Restore', !await viewer.frame.isVisible('#svClear') && !await viewer.frame.isVisible('#svUp') && await viewer.frame.isVisible('#svDown'));

    { // Every button of every tab: nothing is stored, and nothing says that it was.
      const entry = add => staff.frame.evaluate(add => { const all = (JSON.parse(localStorage.getItem('villivakkamSavedEntries')) || []).filter(e => e.tp !== 'TP/997/2026'); if (add) all.push({ tp: 'TP/997/2026', nature: 'Sale', patta: [], docs: [], parties: [] }); localStorage.setItem('villivakkamSavedEntries', JSON.stringify(all)); }, add);
      await staff.sheet(); await entry(true); await staff.saved();
      await viewer.sheet(); await viewer.tab('buildInsp'); const look = await inspect(viewer), frames = [viewer.frame, look], NO = 'Not saved. Your login can only view.';
      for (const f of frames) await f.evaluate(() => { window.printed = 0; window.print = () => { window.printed++; }; });
      const held = async () => JSON.stringify([await viewer.frame.evaluate(() => ['todayTokens', 'villivakkamSavedEntries'].map(k => (JSON.parse(localStorage.getItem(k)) || []).length).concat(document.querySelectorAll('.dc-open').length, document.querySelectorAll('#seBody [data-d]').length)), await look.evaluate(() => entries.length)]);
      const before = await held(); viewer.asked = []; sent = 0;
      const press = (f, selector) => f.evaluate(selector => { const e = [...document.querySelectorAll(selector)].find(e => e.checkVisibility()); if (!e) return false; e.click(); return true; }, selector);
      const refused = async (name, f, selector) => { viewer.asked = []; const there = await press(f, selector); ok(`a viewer: ${name} answers that nothing is saved`, there && viewer.asked.join() === NO, [there, viewer.asked]); };
      await viewer.tab('docCheck'); await viewer.frame.click('[data-dcsub="dcPattaPanel"]');
      await viewer.type('pvTp', 'TP/999/2026'); await viewer.type('pvNature', 'Sale'); await refused('Save entry', viewer.frame, '#pvSave');
      ok('and what was typed stays', await viewer.value('pvTp') === 'TP/999/2026');
      await viewer.frame.click('#dcSavedBtn'); for (const [n, s] of [['Delete all', '#seAll'], ['Delete an entry', '#seBody [data-d]']]) await refused(n, viewer.frame, s);
      await viewer.frame.click('[data-dcsub="dcWorkPanel"]'); await refused('+ Add document', viewer.frame, '#dcAdd');
      ok('the Work List does not say that changes are saved', await viewer.frame.evaluate(() => { const t = document.querySelector('#dcWorkPanel .dc-hint').textContent; return /can only view/.test(t) && !/are saved/.test(t); }));
      await press(viewer.frame, '.dc-open'); await refused('Delete of the Work List', viewer.frame, '#dcDel'); await refused('Insert refusal wording', viewer.frame, '#dcRefTxt');
      ok('its boxes cannot be changed', await viewer.frame.evaluate(() => [...document.querySelectorAll('#dcEditor [data-f]')].every(e => e.readOnly || e.disabled)));
      await viewer.frame.click('#dcTokenBtn'); await viewer.type('tkPaste', '1 TP/998/2026 Sale Deed Pending 01-Jan-2026'); await refused('Add to Today Token', viewer.frame, '#tkAdd');
      await viewer.frame.evaluate(() => { const b = document.getElementById('tkAll'); if (/Show all/.test(b.textContent)) b.click(); });
      for (const [n, s] of [['Edit a token', '[data-tkedit]'], ['Delete a token', '[data-tkdel]'], ['Clear all', '#tkClear']]) if (await viewer.frame.locator(s).count()) await refused(n, viewer.frame, s);
      await viewer.tab('target'); await refused('closing the month', viewer.frame, '#startNewMonthBtn');
      await viewer.frame.click('[data-subtab="targetDailyFeedPanel"]'); await refused('Push all totals', viewer.frame, '#pushToTargetBtn');
      await viewer.tab('buildInsp'); await look.fill('#f_doc', '422/2026'); await look.fill('#items [data-f=area]', '500'); viewer.asked = []; await look.click('#saveBtn');
      ok('a viewer: Save & Print prints and says that nothing is saved', await look.evaluate(() => window.printed) === 1 && await look.textContent('#saveMsg') === NO && !viewer.asked.length, [viewer.asked, await look.textContent('#saveMsg')]);
      await look.click('.tab[data-tab="entries"]'); await refused('Delete an inspection', look, '#entries [data-del]');
      // And now all of them, without choosing.
      const said = new Set(), claims = /\bsaved\b(?! entr)|added|updated|this browser|deleted|closed|pushed/i;
      let pressed = 0; viewer.asked = [];
      for (const tab of ['docCheck', 'buildInsp', 'lease', 'stampSlab', 'heir', 'target', 'guideline', 'acts', 'calc']) {
        await viewer.tab(tab);
        for (const f of tab === 'buildInsp' ? [look] : [viewer.frame]) {
          const parts = await f.evaluate(() => [...document.querySelectorAll('.tabpanel.active :is(.dc-sub-btn,.subtab-btn),.tab')].length) || 1;
          for (let i = 0; i < parts; i++) {
            const n = await f.evaluate(async i => {
              const room = document.querySelector('.tabpanel.active') || document, part = [...document.querySelectorAll('.tabpanel.active :is(.dc-sub-btn,.subtab-btn),.tab')][i]; part?.click();
              let n = 0;
              for (const b of [...room.querySelectorAll('button')]) if (b.isConnected && b.checkVisibility() && !b.disabled && !b.matches('.dc-sub-btn,.subtab-btn,.tab,#pvPrint,#pvCopy,#tkCopy')) { b.click(); n++; await new Promise(r => setTimeout(r, 5)); part?.checkVisibility() && part.click(); }
              return n;
            }, i);
            pressed += n;
            for (const line of await f.evaluate(() => [...document.querySelectorAll('[role=status],[role=alert],.dc-hint,#pvStatus,#tkMsg')].filter(e => e.checkVisibility() && e.textContent.trim()).map(e => e.textContent.trim()))) if (claims.test(line)) said.add(line);
          }
        }
      }
      const honest = line => /^Not saved|^Nothing was saved|can only view|kept on the server for your office|^Paste the token list|^Fill TP No\.|^Type an amount|^View only/.test(line);
      await viewer.page.waitForTimeout(900);
      ok('a viewer: every button was pressed and nothing was sent or changed', pressed > 60 && sent === 0 && await held() === before, [pressed, sent, before, await held()]);
      ok('and no text says that something is saved', [...said].every(honest), [...said].filter(line => !honest(line)));
      ok('and each answer is the same', viewer.asked.every(x => x === NO || !claims.test(x)), viewer.asked.filter(x => x !== NO));
      await entry(false); await staff.saved(); await viewer.sheet();
    }

    const many = await viewer.frame.evaluate(() => {
      const entries = nature => JSON.stringify(Array.from({ length: 1500 }, (_, i) => ({ tp: 'TP/' + i, nature, patta: [], docs: [], parties: [] }))), from = performance.now();
      for (const nature of ['Sale', 'Gift']) localStorage.setItem('villivakkamSavedEntries', entries(nature));
      return [performance.now() - from, JSON.parse(localStorage.getItem('villivakkamSavedEntries')).length];
    });
    ok('a list of 1500 entries is taken over at once', many[0] < 2000 && many[1] === 1500, many);

    // ---- The Check worksheet, and a closed month ----
    await staff.sheet(); await staff.tab('buildInsp'); let check = await inspect(staff);
    await check.evaluate(() => { document.querySelector('.tab[data-tab="check"]').click(); ck_gv.value = '7100'; ck_gv.dispatchEvent(new Event('input', { bubbles: true })); }); await staff.saved();
    await staff.sheet(); await staff.tab('buildInsp'); check = await inspect(staff); await check.waitForFunction(() => ck_gv.value !== '', null, { timeout: 4000 }).catch(() => {});
    ok('the Check worksheet is back after a reload', /^7,?100$/.test(await check.inputValue('#ck_gv')));
    await staff.tab('target'); staff.answers = ['Month one']; await staff.frame.click('#srvKeep'); await staff.saved(); await staff.frame.click('#startNewMonthBtn'); await staff.saved();
    staff.asked = []; staff.answers = ['']; await staff.frame.click('#srvKeep');
    ok('a closed month takes its name with it', staff.asked.length === 1 && /^Save this tab for your office/.test(staff.asked[0]), staff.asked);

    // ---- Clearing a tab ----
    await staff.tab('lease'); await staff.type('lrLessor', 'To clear'); await staff.saved();
    await staff.reopens(() => staff.frame.click('#svClear'));
    const opened = await staff.frame.evaluate(() => [document.querySelector('.tab-btn.active').dataset.tab, document.getElementById('svDone').textContent]); await staff.sheet();
    ok('after Clear this tab the same tab is open and says so', opened.join() === 'lease,Cleared: your lease calculation.', opened);
    ok('Clear this tab empties only the unfinished form', await staff.value('lrLessor') === '' && /\(4\)/.test(await staff.frame.textContent('#dcTokenBtn')), [await staff.value('lrLessor'), await staff.frame.textContent('#dcTokenBtn')]);
    ok('and can be undone', await staff.frame.isVisible('#svUndo'));

    // What Clear took away comes back in every tab, whatever was typed since, and also after the page was opened again.
    const done = me => me.frame.textContent('#svDone'), stored = (me, area) => me.frame.evaluate(area => localStorage.getItem('sheetSave.' + area), area);
    const calc = x => staff.frame.evaluate(x => { __ccSet({ x: '', tape: [{ e: String(x), v: x }], past: [] }); document.dispatchEvent(new Event('click')); }, x);
    for (const [tab, area, name, put] of [
      ['lease', 'lease', 'your lease calculation', x => staff.type('lrLessor', 'Lessor ' + x)],
      ['heir', 'heir', 'your legal heir chart', x => staff.type('hrRef', 'REF ' + x)],
      ['docCheck', 'entry', 'your New Entry', x => staff.type('pvPaste', 'Pasted ' + x)],
      ['calc', 'calc', 'your calculator', calc],
      ['buildInsp', 'inspection', 'your inspection form', async x => { const f = await (await staff.frame.waitForSelector('#biFrame')).contentFrame(); await f.waitForSelector('#f_sn', { state: 'attached' }); await f.evaluate(x => { const e = document.getElementById('f_sn'); e.value = x; e.dispatchEvent(new Event('input', { bubbles: true })); }, x); }],
      ['target', 'target', 'the target figures', x => staff.type('targetRefNo', 'REF ' + x)],
    ]) {
      await staff.tab(tab); await put(1); await staff.saved(); const before = await stored(staff, area);
      await staff.reopens(() => staff.frame.click('#svClear'));
      const cleared = [await done(staff), await stored(staff, area)];
      await put(2); await staff.saved(); await staff.sheet(); await staff.tab(tab); staff.asked = [];
      staff.refuses = /^Undo clear/; await staff.frame.click('#svUndo'); staff.refuses = null;
      const kept = await staff.frame.isVisible('#svUndo') && await done(staff) === '' && await stored(staff, area) !== before;
      await staff.reopens(() => staff.frame.click('#svUndo'));
      const now = [await done(staff), await staff.frame.isVisible('#svUndo')]; await staff.sheet();
      ok(`Undo brings back ${name}`, cleared.join() === `Cleared: ${name}.,` && kept && now.join() === `Back again: ${name}.,false` && !!before && await stored(staff, area) === before && await stored(staff, 'undo') === null, [cleared, kept, now, before, await stored(staff, area)]);
      ok('and the question names it', staff.asked[0].includes(`This brings back ${name}.`) && /Replace them with the ones that were cleared\?/.test(staff.asked[0]) === (tab === 'target'), staff.asked);
    }
    // Clearing a tab that is empty already leaves the earlier copy alone.
    await staff.tab('lease'); await staff.reopens(() => staff.frame.click('#svClear')); await staff.reopens(() => staff.frame.click('#svClear')); await staff.reopens(() => staff.frame.click('#svUndo'));
    ok('clearing twice can still be undone', await staff.value('lrLessor') === 'Lessor 1', await staff.value('lrLessor'));
    // A colleague typed new target figures that this page does not know yet.
    await staff.tab('target'); await staff.reopens(() => staff.frame.click('#svClear'));
    await officer.sheet(); await officer.tab('target'); await officer.type('targetRefNo', 'REF of the officer'); await officer.saved();
    await staff.frame.evaluate(() => { window.old = true; }); await staff.frame.click('#svUndo');
    await staff.frame.waitForFunction(() => !window.old && /Demo Officer also changed the target figures/.test(document.getElementById('srvState')?.textContent)); await staff.page.waitForTimeout(400);
    ok('Undo does not say that it is back while a colleague\'s figures are there', await done(staff) === '' && await staff.frame.isVisible('#svUndo'), await done(staff));
    await staff.reopens(() => staff.frame.click('#srvState button:has-text("Use theirs")')); await staff.page.waitForTimeout(400);
    ok('and with "Use theirs" the cleared ones can still come back', await done(staff) === '' && await staff.frame.isVisible('#svUndo') && await staff.value('targetRefNo') === 'REF of the officer', await done(staff));
    await staff.reopens(() => staff.frame.click('#svUndo')); await officer.sheet();
    ok('then they do, for everybody', await done(staff) === 'Back again: the target figures.' && await officer.value('targetRefNo') === 'REF 1', [await done(staff), await officer.value('targetRefNo')]);
    await staff.tab('lease'); await staff.type('lrLessor', '');
    await staff.reopens(() => staff.frame.click('#svClear'));

    // ---- Backup, and a lost connection ----
    await staff.tab('lease');
    ok('a backup can be downloaded', /\.json$/.test(await reports(staff, '#svDown')));
    // Two entries with the same number, saved in the same minute, are still two entries.
    const [download] = await Promise.all([staff.page.waitForEvent('download'), staff.frame.click('#svDown')]), file = path.join(folder, 'twins.json');
    await download.saveAs(file);
    const older = JSON.parse(fs.readFileSync(file, 'utf8')), twin = nature => ({ tp: 'TP/77/2026', nature, time: '01-10-2026 10:15', patta: [], docs: [], parties: [] });
    older.data = { villivakkamSavedEntries: [twin('First'), twin('Second')] }; fs.writeFileSync(file, JSON.stringify(older));
    const twins = () => staff.frame.evaluate(() => JSON.parse(localStorage.getItem('villivakkamSavedEntries')).filter(x => x.tp === 'TP/77/2026').map(x => x.nature).sort().join());
    const bringBack = async () => { await staff.reopens(() => staff.frame.setInputFiles('#svFile', file)); await staff.sheet(); };
    staff.asked = []; await bringBack();
    ok('the question says that the Work List is not restored', staff.asked.some(x => /The Work List is not restored/.test(x)), staff.asked);
    const both = await twins();
    await staff.frame.evaluate(() => { const k = 'villivakkamSavedEntries'; localStorage.setItem(k, JSON.stringify(JSON.parse(localStorage.getItem(k)).filter(x => x.nature !== 'Second'))); });
    older.data = { villivakkamSavedEntries: [twin('Second')] }; fs.writeFileSync(file, JSON.stringify(older)); // an older backup, with only that one
    await staff.saved(); await bringBack();
    ok('a backup brings back one of two entries with the same number and minute', both === 'First,Second' && await twins() === both, [both, await twins()]);
    // The new page can get such an entry from the server while the old page's copy still waits in the browser.
    await staff.frame.evaluate(() => {
      const { user, name, mark } = JSON.parse(document.getElementById('srvData').textContent), area = 'villivakkamSavedEntries';
      const local = JSON.stringify(JSON.parse(localStorage.getItem(area)).find(x => x.nature === 'Second'));
      const items = [{ area, key: crypto.randomUUID(), version: 0, local, unsure: [local], restored: true }];
      addEventListener('pagehide', () => sessionStorage.setItem('srvPending', JSON.stringify({ user, name, mark, items })));
    });
    await staff.sheet();
    ok('and shows it once, also if it arrived while the page was opening', await twins() === both, await twins());
    // A backup with an own form and other target figures.
    await staff.tab('lease'); await staff.type('lrLessor', 'Before the backup'); await staff.saved();
    const form = JSON.parse(await stored(staff, 'lease')), target = JSON.parse(await stored(staff, 'target'));
    form.d.f.lrLessor = 'From the backup'; target.d.f.targetRefNo = 'REF of the backup';
    older.data = { ...older.data, 'sheetSave.lease': form, 'sheetSave.target': target }; fs.writeFileSync(file, JSON.stringify(older));
    await staff.reopens(() => staff.frame.setInputFiles('#svFile', file));
    ok('a restored backup brings the own form, and never the target figures of the office', await staff.value('lrLessor') === 'From the backup' && await staff.value('targetRefNo') === 'REF 1' && /^The backup was restored: your own forms/.test(await done(staff)) && await twins() === both && !/Entries|Tokens|target/.test(await stored(staff, 'undo')), [await twins(), await staff.value('lrLessor'), await staff.value('targetRefNo'), await done(staff)]);
    await staff.reopens(() => staff.frame.click('#svUndo'));
    ok('and that can be undone', await staff.value('lrLessor') === 'Before the backup' && await staff.value('targetRefNo') === 'REF 1' && await twins() === both && /^The restore was undone/.test(await done(staff)) && !await staff.frame.isVisible('#svUndo'), [await staff.value('lrLessor'), await done(staff)]);
    older.data = { villivakkamSavedEntries: older.data.villivakkamSavedEntries }; fs.writeFileSync(file, JSON.stringify(older));
    // Such an entry is the deleted one again, so deleting it once more deletes it on the server too.
    const without = nature => staff.frame.evaluate(nature => { const k = 'villivakkamSavedEntries'; localStorage.setItem(k, JSON.stringify(JSON.parse(localStorage.getItem(k)).filter(x => x.nature !== nature))); }, nature);
    await without('Second'); await staff.saved();
    await staff.frame.evaluate(twin => {
      const { user, name, mark } = JSON.parse(document.getElementById('srvData').textContent), local = JSON.stringify(twin);
      const items = [{ area: 'villivakkamSavedEntries', key: crypto.randomUUID(), version: 0, local, unsure: [], restored: true }];
      addEventListener('pagehide', () => sessionStorage.setItem('srvPending', JSON.stringify({ user, name, mark, items })));
    }, twin('Second'));
    await staff.sheet(); await staff.saved(); const again2 = await twins(); await without('Second'); await staff.saved(); await staff.sheet();
    ok('a restored entry can be deleted again', again2 === both && await twins() === 'First', [again2, await twins()]);
    await bringBack();
    ok('and restoring again adds nothing twice', await twins() === both, await twins());
    await staff.tab('lease');
    await staff.context.setOffline(true); await staff.type('lrLessor', 'Typed offline');
    await staff.frame.waitForFunction(() => /NOT SAVED/.test(document.getElementById('srvState').textContent));
    await staff.context.setOffline(false); await staff.saved(); await staff.sheet();
    ok('typing during a lost connection is saved later', await staff.value('lrLessor') === 'Typed offline', await staff.value('lrLessor'));

    // The server gets a change, but its answer is lost, and the person changes it back.
    await staff.type('lrLessor', 'Stays'); await staff.saved();
    let lost = 0; await staff.context.route('**/sheet/store/', async r => { if (lost++) return r.fallback(); await r.fetch(); await r.abort(); });
    await staff.type('lrLessor', 'Changed'); await staff.frame.waitForFunction(() => /NOT SAVED/.test(document.getElementById('srvState').textContent));
    await staff.type('lrLessor', 'Stays'); await staff.saved(); await staff.context.unroute('**/sheet/store/'); await staff.sheet();
    ok('"Saved" is true after a lost answer', await staff.value('lrLessor') === 'Stays', await staff.value('lrLessor'));
    // Clear and Undo at once, faster than the answers come.
    const restart = async button => { await staff.frame.evaluate(() => { window.old = true; }); await staff.frame.click(button); await staff.frame.waitForFunction(() => !window.old && document.readyState === 'complete' && document.getElementById('srvState'), null, { polling: 50 }); };
    await staff.context.route('**/sheet/store/', async r => { await new Promise(done => setTimeout(done, 400)); await r.continue().catch(() => {}); });
    await staff.tab('lease'); await restart('#svClear'); staff.asked = []; await restart('#svUndo');
    ok('Undo says that the lists of the office stay', staff.asked.length === 1 && /The lists of your office stay as they are/.test(staff.asked[0]) && !/\b0 (tokens|saved|inspection)/.test(staff.asked[0]), staff.asked); await staff.saved(); await staff.context.unroute('**/sheet/store/'); await staff.sheet();
    ok('Clear and a quick Undo lose nothing', await staff.value('lrLessor') === 'Stays', await staff.value('lrLessor'));
    // Without a connection nothing is back yet, although the server never heard of the Clear.
    await staff.tab('lease'); await staff.context.route('**/sheet/store/', r => r.abort());
    await restart('#svClear'); await restart('#svUndo'); await staff.says('srvState', 'NOT SAVED');
    ok('Undo says nothing before the server has it', await done(staff) === '' && await staff.frame.isVisible('#svUndo'), await done(staff));
    await staff.context.unroute('**/sheet/store/'); await staff.frame.click('#srvState button:has-text("Try again")'); await staff.saved();
    ok('and then it does', await done(staff) === 'Back again: your lease calculation.' && await staff.value('lrLessor') === 'Stays', [await done(staff), await staff.value('lrLessor')]);

    // ---- Leaving right after typing ----
    await staff.type('lrLessor', 'Last words'); await staff.page.goto(site + '/records/'); await staff.sheet(); await staff.saved(); await staff.sheet();
    ok('leaving the page at once loses nothing', await staff.value('lrLessor') === 'Last words', await staff.value('lrLessor'));

    // The inspection, in its frame, stores its form last of all, after the sheet has sent everything.
    await staff.tab('buildInsp'); const late = await (await staff.frame.waitForSelector('#biFrame')).contentFrame(); await late.waitForSelector('#f_sn', { state: 'attached' });
    await staff.frame.evaluate(() => addEventListener('pagehide', e => { if (e.isTrusted) document.getElementById('biFrame').contentDocument.getElementById('f_sn').value = '77/7'; }));
    await staff.page.goto(site + '/records/'); await staff.sheet(); await staff.saved(); await staff.sheet();
    ok('nor in the inspection', /77\/7/.test(await stored(staff, 'inspection')), await stored(staff, 'inspection'));
    await staff.tab('buildInsp'); await staff.reopens(() => staff.frame.click('#svClear')); await staff.sheet();
    // What arrived already is not sent again.
    await staff.frame.evaluate(() => {
      const { user, name, mark, singles } = JSON.parse(document.getElementById('srvData').textContent), area = 'sheetSave.lease', x = singles[area];
      const local = JSON.stringify(localStorage.getItem(area)), items = [{ area, key: x.key, version: x.version - 1, local, unsure: [local] }];
      addEventListener('pagehide', () => sessionStorage.setItem('srvPending', JSON.stringify({ user, name, mark, items })));
    });
    let posts = 0; const count = r => { if (/sheet\/store/.test(r.url())) posts++; }; staff.page.on('request', count); await staff.sheet(); await staff.saved(); staff.page.off('request', count);
    ok('what arrived already is not sent again', posts === 0, posts);

    // Closing while an earlier save is still on its way: the last words count, also in a new window.
    await staff.context.route('**/sheet/store/', async r => { await new Promise(done => setTimeout(done, 700)); await r.continue().catch(() => {}); });
    await staff.type('lrLessor', 'First half'); await staff.page.waitForTimeout(1050); await staff.type('lrLessor', 'First half and the rest'); await staff.page.waitForTimeout(450);
    await staff.page.close(); await staff.context.unroute('**/sheet/store/'); await new Promise(r => setTimeout(r, 1200));
    staff.page = await staff.context.newPage(); await staff.sheet();
    ok('closing during a save loses nothing', await staff.value('lrLessor') === 'First half and the rest', await staff.value('lrLessor'));

    // ---- The lease form keeps what was typed ----
    const page = staff.page, dialog = page.locator('dialog');
    // The browser's own question, which is the only one possible for a reload or closing the tab.
    let stay = true, questions = 0;
    page.on('dialog', d => { if (d.type() !== 'beforeunload') return d.accept(); questions++; return stay ? d.dismiss() : d.accept(); });
    const reload = async () => { await page.evaluate(() => { setTimeout(() => location.reload()); }); await page.waitForTimeout(500); };
    const focus = () => page.evaluate(() => { const e = document.activeElement; return e.id || e.name || e.className + [...document.querySelectorAll('.pay')].indexOf(e.closest('.pay')); });
    await page.goto(site + '/lease/new/'); await reload();
    ok('an empty lease form asks nothing', questions === 0 && await page.inputValue('[name=lessor]') === '', questions);
    await page.fill('[name=lessor]', 'Typed first'); await reload();
    ok('a reload asks first and can be stopped', questions === 1 && await page.inputValue('[name=lessor]') === 'Typed first', questions);
    await page.click('#menu a:has-text("Records")');
    ok('a menu link asks first', /Leave without saving/.test(await dialog.textContent()));
    await dialog.locator('text="Keep editing"').click();
    ok('and the form can be kept', /lease\/new/.test(page.url()) && await page.inputValue('[name=lessor]') === 'Typed first' && questions === 1);
    await page.setViewportSize({ width: 360, height: 700 }); await page.click('.menu-button'); await page.click('#menu a:has-text("Records")'); await dialog.locator('text="Keep editing"').click(); await dialog.waitFor({ state: 'detached' });
    ok('on a phone the focus goes back to the menu button', await page.evaluate(() => document.activeElement.className) === 'menu-button'); await page.setViewportSize({ width: 1280, height: 720 });
    const at = []; await page.click('#add-pay'); at.push(await focus()); await page.click('#add-pay');
    for (let i = 0; i < 2; i++) { await page.locator('.remove').first().focus(); await page.keyboard.press('Enter'); at.push(await focus()); }
    ok('the keyboard keeps its place when payments are added and removed', at.join() === 'pay_type,plain remove0,add-pay', at);
    await page.fill('[name=lessee]', 'Sample'); await page.fill('[name=start_date]', '2026-04-01'); await page.fill('[name=end_date]', '2020-04-01');
    await page.click('text="Save calculation"'); await page.waitForSelector('.errors');
    ok('saving asks nothing', questions === 1, questions);
    await page.click('#menu a:has-text("Records")');
    ok('after a refused save, leaving asks although nothing was typed since', /Leave without saving/.test(await dialog.textContent()));
    await dialog.locator('text="Discard and leave"').click(); await page.waitForURL(/records/);
    ok('there is one question, not two', questions === 1, questions);
    await page.goto(site + '/lease/new/'); await page.fill('[name=lessor]', 'Typed before Back'); stay = false; await page.goBack(); await page.goForward();
    ok('Back asks first, and then the form is empty as a whole', questions === 2 && await page.inputValue('[name=lessor]') === '', questions);
    // Back never fills a form by halves: names and dates without the rent would give a wrong duty.
    {
      const shown = () => page.evaluate(() => ({ typed: [...document.querySelectorAll('#lease [name]:not([type=hidden])')].filter(x => x.type !== 'select-one').map(x => x.value).join('|'), figures: (document.querySelector('#result .stats .main b') || document.querySelector('#result p')).textContent, unsaved: 'unsaved' in document.getElementById('lease').dataset }));
      const settled = async () => { await page.waitForLoadState(); await page.waitForTimeout(900); return shown(); };
      const typeAll = async rent => {
        for (const [k, v] of Object.entries({ lessor: 'Back Lessor', lessee: 'Back Lessee', start_date: '2026-04-01', end_date: '2029-03-31', monthly_rent: rent })) await page.fill(`[name=${k}]`, v);
        await page.click('#add-pay'); await page.locator('[name=pay_amount]').last().fill('1,00,000/-'); await page.waitForTimeout(900);
      };
      const leases = async () => { const other = await staff.context.newPage(); await other.goto(site + '/lease/?q=Back+Lessor'); const n = await other.locator('td.lead a').count(); await other.close(); return n; };
      const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);
      await page.goto(site + '/records/'); await page.goto(site + '/lease/new/'); const empty = await settled();
      const filled = { }; await typeAll('25000'); Object.assign(filled, await shown());
      await page.reload(); ok('after Reload the form is empty', same(await settled(), empty), await shown());
      await typeAll('25000'); await page.click('#menu a:has-text("Records")'); await dialog.locator('text="Discard and leave"').click(); await page.waitForURL(/records/);
      await page.goBack(); ok('after Discard and Back the form is empty', same(await settled(), empty), await shown());
      // Typed on a slow line, before the script has come.
      await page.route('**/app.js', async r => { await new Promise(d => setTimeout(d, 1500)); await r.continue(); });
      page.goto(site + '/lease/new/', { waitUntil: 'commit' }); await page.waitForURL(/new/, { waitUntil: 'commit' }); await page.fill('[name=lessor]', 'Early'); await page.waitForLoadState(); await page.waitForTimeout(600); await page.unroute('**/app.js');
      ok('text typed before the script is there is kept, and leaving asks', await page.inputValue('[name=lessor]') === 'Early' && (await shown()).unsaved, await shown());
      await page.fill('[name=lessor]', '');
      // Refused once, then saved: Back must not end at the browser's "send again?" page.
      await typeAll('x'); await page.click('text="Save calculation"'); await page.waitForSelector('.errors'); await page.fill('[name=monthly_rent]', '25000');
      await page.click('text="Save calculation"'); await page.waitForURL(/lease\/\d+\/$/); const lease = page.url();
      await page.goBack(); ok('after Save and Back a new form is empty', /new/.test(page.url()) && same(await settled(), empty) && filled.figures !== empty.figures, await shown());
      await page.click('text="Save calculation"'); await page.waitForSelector('.errors');
      ok('and Save there makes no second lease', await leases() === 1);
      // A browser that fills the boxes by itself, whatever the page asks.
      await page.goto(lease); await page.goto(lease + 'edit/'); const stored = await settled();
      await page.addInitScript(() => { if (performance.getEntriesByType('navigation')[0].type === 'back_forward') document.addEventListener('DOMContentLoaded', () => { const x = document.querySelector('[name=end_date]'); if (x) x.value = '2031-03-31'; }); });
      await typeAll('31000'); await page.click('text="Save calculation"'); await page.waitForURL(lease); await page.goBack();
      const now1 = await settled(); ok('after Save and Back an edited lease is complete as saved', /31000/.test(now1.typed) && /2029-03-31/.test(now1.typed) && now1.typed.split('100000').length === 3 && !now1.unsaved && now1.figures !== stored.figures, now1);
      await page.fill('[name=lessee]', 'Left by a link'); await page.click('.savebar a'); await dialog.locator('text="Discard and leave"').click(); await page.waitForURL(lease); await page.goBack();
      ok('after a link and Back it is as saved too', same(await settled(), now1), await shown());
      await page.click('text="Save calculation"'); await page.waitForURL(lease); ok('and Save changes nothing', await leases() === 1 && /31,000/.test(await page.textContent('main')));
      // A page that the browser kept as it was is loaded again.
      await page.goto(lease + 'edit/'); await settled(); await page.evaluate(() => { document.querySelector('[name=lessor]').value = 'Kept'; document.getElementById('lease').dataset.unsaved = ''; });
      await Promise.all([page.waitForNavigation(), page.evaluate(() => { dispatchEvent(new PageTransitionEvent('pageshow', { persisted: true })); })]);
      ok('a page kept by the browser is loaded again without a question', same(await settled(), now1) && questions === 4, [questions, await shown()]);
      await page.fill('[name=car_count]', '5'); await page.click('text="Save calculation"'); await page.waitForURL(lease); await page.emulateMedia({ media: 'print' });
      ok('a warning is printed too, a message that something was saved is not', await page.isVisible('.msg.warn') && !await page.isVisible('.msg.success') && await page.locator('.msg').count() === 2); await page.emulateMedia({ media: null });
    }
    questions = 2; await page.goto(site + '/lease/new/');
    await page.fill('[name=lessor]', 'Typed before signing out'); await page.fill('[name=lessee]', 'Sample Lessee');
    await page.fill('[name=start_date]', '2026-04-01'); await page.fill('[name=end_date]', '2029-03-31'); await page.fill('[name=monthly_rent]', '10000');
    await page.click('.savebar a');
    ok('Cancel asks first', /Leave without saving/.test(await dialog.textContent()));
    await dialog.locator('text="Keep editing"').click();
    await staff.signOut(); await page.click('text="Save calculation"');
    await page.waitForSelector('#not-sent:not([hidden])');
    ok('signed out: the form says so and keeps the text', /You were signed out/.test(await page.textContent('#not-sent')) && await page.inputValue('[name=lessor]') === 'Typed before signing out');
    const again = await staff.context.newPage(); await again.goto(site + '/login/');
    await again.fill('[name=username]', 'staff'); await again.fill('[name=password]', 'demo-staff'); await again.click('main button'); await again.waitForURL(/sheet/);
    await page.click('text="Save calculation"'); await page.waitForURL(/lease\/\d+\/$/);
    ok('after signing in again it is saved', /Typed before signing out/.test(await page.textContent('main')) && questions === 2, questions);

    // ---- Nothing typed is left out, changed or guessed ----
    const made = page.url(), figures = () => page.textContent('#result');
    const until = words => page.waitForFunction(w => document.getElementById('result').textContent.includes(w), words).then(() => true, () => false);
    await page.goto(made + 'edit/'); await until('Rent by year');
    await page.click('#add-pay'); await page.fill('[name=pay_amount]', '1,00,000/-');
    ok('a deposit written as 1,00,000/- counts', await until('₹ 1,00,000'), await figures());
    await page.fill('[name=pay_amount]', '1,5');
    const under = (box, part) => page.$eval(box, (b, part) => { const n = document.getElementById(b.getAttribute('aria-describedby')); return n ? [n.textContent.trim(), b.closest(part).contains(n) && n.checkVisibility()] : null; }, part);
    ok('one that is not clear is named, and the old figures go', await until('Payment 1: This cannot be read') && !/Total payable/.test(await page.textContent('.side')) && await page.getAttribute('#pay-1', 'aria-invalid') === 'true', await figures());
    const NO = 'This cannot be read as a number. Write it like 100000, 1,00,000 or 2500.50.'; let words = await under('#pay-1', '.pay'); ok('the words stand at the payment', words?.[0] === NO && words[1], words);
    await page.fill('#id_monthly_rent', '1.00.000'); await until('Monthly rent (₹): This cannot'); words = await under('#id_monthly_rent', '.field'); ok('and under the rent box', words?.[0] === NO && words[1], words);
    await page.fill('#id_monthly_rent', '25,000'); await page.waitForFunction(() => !document.getElementById('id_monthly_rent').hasAttribute('aria-invalid')); ok('they go when it is corrected', await under('#id_monthly_rent', '.field').catch(() => null) === null && !await page.$('.field .err'), await page.$eval('#id_monthly_rent', b => b.closest('.field').outerHTML));
    await page.click('text="Save calculation"'); await page.waitForSelector('.errors'); words = await under('#pay-1', '.pay'); ok('the refused form says it at the payment too', words?.[0] === NO && words[1], words);
    ok('saving is refused and the text stays', await page.inputValue('#pay-1') === '1,5' && /Payment 1/.test(await page.textContent('.errors')));
    await page.fill('#pay-1', 'Rs. 1,00,000'); await until('Rent by year'); await page.fill('[name=end_date]', '');
    ok('without the end date no old figures stay beside Save', await until('Enter the start date') && !/Total payable/.test(await page.textContent('.side')), await figures());
    await page.focus('[name=end_date]'); await page.keyboard.type('12'); await page.click('text="Save calculation"');
    ok('half a date is not sent as an empty one', /Nothing was saved. This date is not complete: End date/.test(await page.textContent('#not-sent')) && await page.evaluate(() => document.activeElement.name) === 'end_date', await page.textContent('#not-sent'));
    await page.fill('[name=end_date]', '2029-03-31');
    await page.locator('[name=car_count]').click({ position: { x: 4, y: 20 } }); await page.keyboard.type('5');
    ok('typing into a box with 0 replaces it', await page.inputValue('[name=car_count]') === '5', await page.inputValue('[name=car_count]'));
    ok('a figure that does not count is named', await until('Car parking (count) 5 is not used'), await figures());
    await page.fill('[name=maint_fixed]', 'x').catch(() => {}); await page.selectOption('[name=maint_mode]', 'fixed'); await page.fill('[name=maint_fixed]', 'x'); await until('cannot be read'); await page.selectOption('[name=maint_mode]', 'extent'); await page.waitForTimeout(500);
    ok('a wrong box is not hidden', await page.isVisible('[name=maint_fixed]')); await page.fill('[name=maint_fixed]', '0');
    // Meanwhile the officer saves the same calculation.
    await officer.page.goto(made + 'edit/'); await officer.page.fill('[name=lessor]', 'Typed by the officer'); await officer.page.click('text="Save calculation"'); await officer.page.waitForURL(made);
    await page.click('text="Save calculation"'); await page.waitForSelector('.errors li a[target]');
    const both2 = await page.textContent('.errors');
    ok('a conflict on a lease names the person and what differs', /Demo Officer \(officer\) changed/.test(both2) && /Lessor: Typed by the officer → Typed before signing out/.test(both2), both2);
    await page.click('text="Save calculation"'); await page.waitForURL(made);
    ok('and a second save replaces it', /Typed before signing out/.test(await page.textContent('main')) && /1,00,000/.test(await page.textContent('main')));

    // ---- One person with two windows, another login, and a restored backup ----
    {
      const me = await login('staff');
      await me.context.addInitScript(() => { const real = setInterval; window.setInterval = (run, wait, ...more) => real(run, wait === 30000 ? 500 : wait, ...more); });
      const stop = what => me.context.route(what, r => r.abort()), go = what => me.context.unroute(what), store = '**/sheet/store/', list = '**/sheet/work-list/';
      const signIn = async (name, { context } = me) => {
        await context.clearCookies(); const page = await context.newPage(); await page.goto(site + '/login/');
        await page.fill('[name=username]', name); await page.fill('[name=password]', 'demo-' + name); await page.click('main button'); await page.waitForURL(url => !/login/.test(url.pathname)); await page.close();
      };
      await me.sheet(); await me.tab('lease'); await stop(store); await me.type('lrLessor', 'Tried again'); await me.says('srvState', 'NOT SAVED'); await go(store); await me.saved();
      ok('what could not be saved is tried again without a click', true);
      await work(me); await openRow(me, 'TP/100000021'); await stop(list); await put(me, 'floor', 'Tried again'); await me.says('upState', 'Not saved');
      await me.frame.evaluate(() => { window.old = true; }); me.asked = []; await me.frame.setInputFiles('#svFile', file); await me.page.waitForTimeout(700);
      ok('Restore waits for the Work List', /^The Work List has changes/.test(me.asked.join()) && await me.frame.evaluate(() => window.old), me.asked);
      await me.tab('lease'); me.asked = []; await me.frame.click('#svClear'); await me.page.waitForTimeout(700);
      ok('and so does Clear', /The Work List has changes/.test(me.asked.join()) && await me.frame.evaluate(() => window.old) && await me.value('lrLessor') === 'Tried again', me.asked);
      await work(me); await go(list); await me.saved();
      ok('also in the Work List', true);

      // A browser lets only little arrive after closing.
      await me.tab('lease'); await me.type('lrProp', 'x'.repeat(60000));
      ok('closing right after pasting a very long text asks first', await me.asksToClose(), me.asked); await me.saved();
      let release; const held = new Promise(r => { release = r; }); await me.context.route(store, async r => { await held; await r.continue().catch(() => {}); });
      await Promise.all([me.page.waitForRequest(/sheet\/store/), me.type('lrProp', 'y'.repeat(20000))]);
      ok('and while a long one is on its way', await me.asksToClose(), me.asked);
      release(); await go(store); await me.saved(); await me.type('lrProp', ''); await me.saved();

      // The answer to a save is lost, and then someone else signs in on this browser.
      let arrived, blocked = true;
      const lost = new Promise(done => { arrived = done; });
      const loses = async r => { if (!blocked) return r.fallback(); if (arrived) { await r.fetch(); arrived(); arrived = null; } await r.abort(); };
      await signIn('officer'); await signIn('staff'); // so that the page has worked with a renewed login before
      await me.tab('lease'); await me.saved(); await me.context.route(store, loses); await me.type('lrLessor', 'Lost answer'); await lost; await signIn('officer'); blocked = false;
      await me.type('lrLessor', 'Lost answer, and more'); await me.says('srvState', 'Someone else has signed in');
      await work(me); await openRow(me, 'TP/100000021'); await put(me, 'floor', 'By the wrong login'); await me.says('upState', 'Someone else has signed in');
      ok('nothing is saved for another login', true);
      await officer.sheet(); await work(officer); await openRow(officer, 'TP/100000021');
      ok('and the colleague does not get it', await field(officer, 'floor') === 'Tried again' && await officer.value('lrLessor') !== 'Lost answer, and more', [await field(officer, 'floor'), await officer.value('lrLessor')]);
      await go(store); await signIn('staff'); await me.frame.click('#upState button:has-text("Try again")'); await me.tab('lease'); await me.type('lrLessor', 'Lost answer, and the rest');
      await me.saved();
      ok('after signing in again it is saved, and the own lost save is no clash', /Saved on the server/.test(await me.state()), await me.state());

      // Two windows of one person. The older one is closed right after typing.
      const newer = await login('staff'); await newer.page.waitForURL(/sheet/); await newer.page.close(); newer.page = await me.context.newPage();
      await newer.sheet(); await newer.tab('lease'); await newer.type('lrLessor', 'From the newer window'); await newer.saved();
      await me.type('lrLessor', 'From the older window');
      ok('closing the older window right after typing asks first', await me.asksToClose(), me.asked);
      await me.says('srvState', 'You, in another window, also changed'); await newer.page.close();
      await me.frame.click('#srvState button:has-text("Keep mine")'); await me.saved();

      // The text size and the backup date are the same person's business in both windows: no question.
      const window2 = { ...me, page: await me.context.newPage() };
      await window2.page.goto(site + '/sheet/'); window2.frame = await (await window2.page.waitForSelector('iframe.sheet')).contentFrame(); await window2.frame.waitForFunction(() => /Saved on/.test(document.getElementById('srvState')?.textContent));
      for (const f of [me.frame, window2.frame]) await f.evaluate(() => { const k = 'a11yZoom', n = window.name ||= String(Math.random()); localStorage.setItem(k, n); localStorage.setItem('sheetSave.lastBackup', n); });
      await me.saved(); await window2.frame.waitForFunction(() => /Saved on|also changed/.test(document.getElementById('srvState').textContent));
      ok('two windows with another text size and backup date ask nothing', /Saved on/.test(await me.state()) && /Saved on/.test(await window2.frame.textContent('#srvState')), [await me.state(), await window2.frame.textContent('#srvState')]);
      await me.reopens(() => me.frame.click('#svClear'));
      const undoOf = (f, value) => f.evaluate(value => { if (value) localStorage.setItem('sheetSave.undo', value); return localStorage.getItem('sheetSave.undo'); }, value);
      await window2.frame.evaluate(() => new Promise(r => setTimeout(r, 300))); await undoOf(window2.frame, JSON.stringify({ at: Date.now(), label: 'Undo clear', data: { 'sheetSave.calc': { v: 1, d: {} } } }));
      await window2.frame.evaluate(() => new Promise(r => setTimeout(r, 1200))); await me.reopens(() => me.frame.click('#svUndo')); await me.sheet();
      ok('Undo in one window leaves the newer undo copy of the other', /sheetSave.calc/.test(await undoOf(me.frame)), await undoOf(me.frame));
      await me.tab('lease'); await me.type('lrLessor', 'For the last Undo'); await me.saved(); await me.reopens(() => me.frame.click('#svClear'));
      await window2.frame.evaluate(() => { localStorage.removeItem('sheetSave.undo'); return new Promise(r => setTimeout(r, 1500)); }); await me.sheet();
      ok('and an old window does not remove it', /For the last Undo/.test(await undoOf(me.frame)), await undoOf(me.frame));
      await me.frame.evaluate(() => localStorage.removeItem('sheetSave.undo')); await me.saved();
      await window2.page.close(); await me.frame.evaluate(() => localStorage.setItem('a11yZoom', '1')); await me.saved();

      // A tab whose saved text the sheet cannot read is not saved by the sheet.
      await me.frame.evaluate(() => localStorage.setItem('sheetSave.calc', '{"v":1,"d":{"tape":null}}')); await me.saved(); await me.sheet();
      ok('a tab that the sheet cannot read is not shown as saved', /^NOT SAVED\. Saved data for Calculator could not be read/.test(await me.state()), await me.state());
      await me.tab('calc'); await me.reopens(() => me.frame.click('#svClear'));

      // Someone signs in after the browser was left with unsaved text.
      await me.tab('lease'); await stop(store); await me.type('lrLessor', 'Left behind'); await me.says('srvState', 'NOT SAVED');
      await me.context.clearCookies(); await me.page.goto(site + '/login/');
      ok('the sign-in page says whose text is not saved', /What staff typed last in the sheet may not be saved/.test(await me.page.textContent('main')), await me.page.textContent('main'));
      await go(store); await me.page.fill('[name=username]', 'staff'); await me.page.fill('[name=password]', 'demo-staff'); await me.page.click('main button'); await me.page.waitForURL(/sheet/);
      await me.sheet(); await me.saved();
      ok('and the same person gets it back', await me.value('lrLessor') === 'Left behind', await me.value('lrLessor'));

      // Somebody else signs in in the same tab instead.
      await me.tab('lease'); await stop(store); await me.type('lrLessor', 'Only for staff');
      const tokensOf = change => me.frame.evaluate(change => { const l = JSON.parse(localStorage.getItem('todayTokens')); if (change) localStorage.setItem('todayTokens', JSON.stringify([...l, { tp: 'TP/90/2026' }])); return l.map(x => x.tp).join(); }, change);
      await tokensOf(true); await me.says('srvState', 'NOT SAVED');
      await me.context.clearCookies(); await me.page.goto(site + '/login/'); await go(store);
      const enter = async name => { await me.page.fill('[name=username]', name); await me.page.fill('[name=password]', 'demo-' + name); await me.page.click('main button'); await me.page.waitForURL(/sheet/); await me.sheet(); await me.saved(); };
      await enter('officer');
      ok('another login does not get the unsent text of the first', await me.value('lrLessor') !== 'Only for staff' && !/TP\/90/.test(await tokensOf()), [await me.value('lrLessor'), await tokensOf()]);
      await me.context.clearCookies(); await me.page.goto(site + '/login/'); await enter('staff');

      // One of the two scripts does not arrive.
      const reader = '**/doc-reader.js*', keeper = '**/sheet-store.js*';
      await stop(reader); await me.sheet(); await work(me); await me.frame.click('#dcAdd'); await me.page.waitForTimeout(600);
      ok('without doc-reader.js the sheet says that the work list is not saved', /did not load completely\. Nothing in the Work List is saved/.test(await me.state()) && !/✓/.test(await me.state()), await me.state());
      ok('and asks before closing', await me.asksToClose(), me.asked);
      await go(reader); await stop(keeper); await me.sheet(); await me.tab('lease'); await me.type('lrLessor', 'Typed for nothing'); await me.page.waitForTimeout(600);
      ok('without sheet-store.js it says that nothing is saved', /did not load completely\. Nothing is saved/.test(await me.state()) && !await me.frame.isVisible('#svStatus'), await me.state());
      ok('and asks too, and leaves nothing in the browser', await me.asksToClose() && await me.page.evaluate(() => localStorage.length) === 0, [me.asked, await me.page.evaluate(() => JSON.stringify(localStorage).slice(0, 200))]);
      await go(keeper); await me.sheet(); await me.saved();

      // The administrator restores a backup while the sheet is open. Everybody then has to sign in again.
      await me.tab('lease'); await me.saved(); await officer.sheet(); await officer.tab('lease'); await officer.saved(); manage('mark_restored'); await signIn('staff'); for (const [name, who] of Object.entries({ staff, officer, viewer, admin })) await signIn(name, who);
      await me.says('srvState', 'The data was restored from a backup');
      ok('an open sheet notices a restored backup by itself', /^NOT SAVED/.test(await me.state()), await me.state());
      await me.type('lrLessor', 'Typed after the backup'); await work(me); await openRow(me, 'TP/100000021'); await put(me, 'floor', 'From an old page'); await me.says('upState', 'restored from a backup');
      await officer.type('lrLessor', 'Typed at once'); await officer.says('srvState', 'Copy what you typed since then');
      ok('typing shows it at once', true);
      ok('and keeps the text on the screen', await me.value('lrLessor') === 'Typed after the backup' && await field(me, 'floor') === 'From an old page');
      me.asked = []; await Promise.all([me.page.waitForEvent('framenavigated'), me.frame.click('#srvState button:has-text("Open the sheet again")')]);
      ok('opening it again asks, because the Work List has unsaved text', me.asked.includes('beforeunload'), me.asked);
      me.frame = await (await me.page.waitForSelector('iframe.sheet')).contentFrame(); await me.says('srvState', 'also changed');
      ok('the server then asks which text to keep', await me.value('lrLessor') === 'Typed after the backup', await me.value('lrLessor'));
      await me.frame.click('#srvState button:has-text("Keep mine")'); await me.saved();

      // The sheet opens again while nobody is signed in. Its frame cannot show the sign-in page, so the whole window does.
      const comesBack = async (name, act, kept = true) => {
        await act(); await me.page.waitForURL(url => /\/login\/$/.test(url.pathname)); await me.page.waitForSelector('main [name=password]');
        const note = await me.page.textContent('main');
        ok(`${name} while signed out shows the sign-in page`, me.page.frames().length === 1 && /What staff typed last/.test(note) === kept, note);
        await me.page.fill('[name=username]', 'staff'); await me.page.fill('[name=password]', 'demo-staff'); await me.page.click('main button'); await me.page.waitForURL(url => /\/sheet\/$/.test(url.pathname));
        me.frame = await (await me.page.waitForSelector('iframe.sheet')).contentFrame(); await me.frame.waitForSelector('#srvState'); await me.frame.waitForFunction(() => document.readyState === 'complete');
      };
      await me.sheet(); await me.tab('lease'); await me.saved(); manage('mark_restored'); await me.says('srvState', 'The data was restored from a backup'); await me.type('lrLessor', 'Typed after the restore');
      await comesBack('opening the sheet again', () => me.frame.click('#srvState button:has-text("Open the sheet again")')); await me.says('srvState', 'also changed');
      ok('and after signing in the text is back', await me.value('lrLessor') === 'Typed after the restore', await me.value('lrLessor'));
      await me.frame.click('#srvState button:has-text("Keep mine")'); await me.saved();
      // The last text is typed right before the button is pressed, so it was never sent.
      const typeAnd = (id, text, button) => me.frame.evaluate(([id, text, button]) => { const e = document.getElementById(id); e.value = text; e.dispatchEvent(new Event('input', { bubbles: true })); [...document.querySelectorAll('button')].find(x => x.matches(button) || x.textContent === button).click(); }, [id, text, button]);
      const second = { ...me, page: await me.context.newPage() }; await second.page.goto(site + '/sheet/'); second.frame = await (await second.page.waitForSelector('iframe.sheet')).contentFrame(); await second.frame.waitForSelector('#srvState');
      await second.frame.evaluate(() => { const e = document.getElementById('lrLessor'); e.value = 'From the second window'; e.dispatchEvent(new Event('input', { bubbles: true })); }); await second.frame.evaluate(() => new Promise(r => setTimeout(r, 1500))); await second.page.close();
      await me.type('lrLessor', 'From the first window'); await me.says('srvState', 'also changed'); await me.context.clearCookies();
      await comesBack('"Use theirs"', () => typeAnd('hrRef', 'Never sent', 'Use theirs')); await me.saved();
      ok('and keeps the other text, and what was typed elsewhere', await me.value('lrLessor') === 'From the second window' && await me.value('hrRef') === 'Never sent', [await me.value('lrLessor'), await me.value('hrRef')]);
      const said = () => me.frame.textContent('#svDone');
      await me.tab('lease'); await me.context.clearCookies(); await comesBack('Clear', () => typeAnd('hrRef', 'Before Clear', '#svClear')); await me.saved();
      ok('and clears after signing in', await me.value('lrLessor') === '' && await me.value('hrRef') === 'Before Clear' && /^Cleared/.test(await said()), [await me.value('lrLessor'), await me.value('hrRef'), await said()]);
      await me.context.clearCookies(); await comesBack('Undo', () => typeAnd('hrRef', 'Before Undo', '#svUndo')); await me.saved();
      ok('and undoes after signing in', await me.value('lrLessor') === 'From the second window' && await me.value('hrRef') === 'Before Undo' && /^Back again/.test(await said()), [await me.value('lrLessor'), await said()]);
      const [copy] = await Promise.all([me.page.waitForEvent('download'), me.frame.click('#svDown')]), saved = path.join(folder, 'signed-out.json'); await copy.saveAs(saved);
      await me.type('lrLessor', 'After the copy'); await me.saved(); await me.context.clearCookies(); await comesBack('Restore', () => me.frame.setInputFiles('#svFile', saved)); await me.saved();
      ok('and restores after signing in', await me.value('lrLessor') === 'From the second window' && /^The backup was restored/.test(await said()), [await me.value('lrLessor'), await said()]);
      // Another login, whose administrator has no sheet, was used in another tab meanwhile.
      await signIn('admin'); await me.frame.evaluate(() => location.reload()); await me.page.waitForFunction(() => !document.querySelector('iframe'));
      ok('and for a login without a sheet the window says so', /cannot|not allowed|permission/i.test(await me.page.textContent('body')), await me.page.textContent('body'));
      for (const [name, who] of Object.entries({ staff, officer, viewer, admin })) await signIn(name, who);
      await me.context.close();
    }

    // ---- Other pages ----
    await viewer.page.goto(site + '/sheet/');
    ok('a viewer is told that nothing is saved', await viewer.page.isVisible('text="View only: nothing you type is saved"'));
    await admin.page.goto(site + '/admin/'); await admin.page.click('table a');
    await admin.page.click('tr:has-text("Demo Viewer") >> text="Reset password"');
    ok('resetting a password asks first', /Reset the password of Demo Viewer/.test(await admin.page.locator('dialog').textContent()));
    await admin.page.keyboard.press('Escape'); await admin.page.waitForSelector('dialog', { state: 'detached' });
    ok('Escape cancels it', await admin.page.locator('dialog').count() === 0 && /\/admin\/office\//.test(admin.page.url()));

    // A page shown by a button: Reload and Back open the office again, not an empty page.
    {
      const login = admin.page, info = () => login.textContent('main'), office = login.url();
      await login.fill('#create-login [name=first_name]', 'Back Sample'); await login.fill('#create-login [name=username]', 'back.sample'); await login.click('#create-login button'); await login.waitForSelector('#temp-password'); await login.waitForLoadState(); await login.reload();
      ok('Reload after a login was created opens the office and says why', login.url() === office && /shown only once. Reset it again/.test(await info()), await info());
      await login.click('tr:has-text("back.sample") >> text="Reset password"'); await login.click('#confirm-yes'); await login.waitForURL(/admin\/user/); await login.waitForSelector('#temp-password');
      await login.click('text="Done"'); await login.waitForURL(office); await login.goBack(); await login.waitForLoadState();
      ok('Back after a password was reset opens the office and says why', login.url() === office && /shown only once. Reset it again/.test(await info()), await info());
      await login.click('tr:has-text("back.sample") >> text="Reset password"'); await login.click('#confirm-yes'); await login.waitForSelector('#temp-password'); await login.waitForLoadState(); await login.reload();
      ok('and so does Reload', login.url() === office && /shown only once. Reset it again/.test(await info()), await info());
    }

    // ---- The administrator enters new building rates (invented: every rate 100 more) ----
    await admin.page.goto(site + '/admin/rates/'); await admin.page.click('text="New rates"'); await admin.page.waitForURL(/rates\/./); await admin.page.waitForLoadState('load');
    await admin.page.fill('[name=start]', '2026-08-16'); await admin.page.fill('[name=end]', '2027-08-15'); await admin.page.fill('[name=reference]', 'Proc. No. TEST/1/2026 dated 01.08.2026');
    const boxes = admin.page.locator('#rates input[data-old]');
    ok('there is a box for each of the 135 rates', await boxes.count() === 135, await boxes.count());
    await boxes.nth(0).fill('12.5');
    await boxes.nth(0).locator('..').locator('text="Whole rupees only, like 2130"').waitFor().catch(() => {});
    ok('a rate that is not whole is pointed out at once', /Whole rupees only/.test(await boxes.nth(0).locator('..').textContent()));
    await boxes.evaluateAll(all => all.forEach(b => { b.value = +b.dataset.old + 100; b.dispatchEvent(new Event('input', { bubbles: true })); }));
    const typing = await boxes.nth(0).locator('..').locator('small').first().textContent(), counted = await admin.page.textContent('#rate-count');
    ok('the change shows while typing', typing === '+₹ 100 (+4.7%)' && counted === '135 of 135 rates changed', [typing, counted]);
    // The same amounts again, as a block copied from a spreadsheet.
    const block = await boxes.evaluateAll(all => [0, 1, 3, 4].map(n => all[n].value));
    await boxes.nth(0).fill('1'); await boxes.nth(4).fill('1');
    await boxes.nth(0).evaluate((box, t) => { const data = new DataTransfer(); data.setData('text', t); box.dispatchEvent(new ClipboardEvent('paste', { clipboardData: data, bubbles: true, cancelable: true })); }, `₹ ${block[0]}\t${block[1]}\r\n${block[2]}\t${block[3]}\r\n`);
    const pasted = await boxes.evaluateAll(all => [0, 1, 3, 4].map(n => all[n].value));
    await boxes.nth(0).press('Enter');
    ok('rates can be pasted as a block, and Enter goes to the box below', pasted.join() === block.join() && await boxes.nth(3).evaluate(b => b === document.activeElement), pasted);
    // Other blocks: amounts with paise, an empty first cell, and one amount alone.
    const pasteAt = (n, t) => boxes.nth(n).evaluate((box, t) => { box.focus(); box.select(); const data = new DataTransfer(); data.setData('text', t); box.dispatchEvent(new ClipboardEvent('paste', { clipboardData: data, bubbles: true, cancelable: true })); }, t);
    const values = () => boxes.evaluateAll(all => all.slice(0, 6).map(b => b.value)), was = await values();
    await pasteAt(0, '2,130.00\t1890.0\t1810\r\n'); let now = await values();
    ok('amounts with .00 can be pasted', now.slice(0, 3).join() === '2130,1890,1810', now);
    await pasteAt(0, '\t1111\t1112\r\n\t1113\t1114\r\n'); now = await values();
    ok('an empty first cell keeps its place', now.join() === ',1111,1112,,1113,1114', now);
    await pasteAt(0, '2130.50'); now = await values();
    ok('paise are not cut off', now[0] === '2130.50' && /Whole rupees only/.test(await boxes.nth(0).locator('..').textContent()), now);
    await pasteAt(0, '2130.00\r\n'); now = await values(); ok('one amount can be pasted too', now[0] === '2130', now);
    await pasteAt(0, was.slice(0, 3).join('\t') + '\n' + was.slice(3).join('\t'));

    // The page reads the same as the server: offices/tests/test_amounts.py.
    const readAs = await boxes.nth(0).evaluate((box, all) => all.map(t => { box.value = t; box.dispatchEvent(new Event('input', { bubbles: true })); return box.nextElementSibling.textContent; }), ['2,230', '2,230/-', '₹ 2,230', 'Rs. 2230.00', '1,5', '1.00.000', '-2230', '2230.5', '2e3', '1 5', '']);
    ok('the usual ways of writing are read, and nothing is guessed', readAs.slice(0, 4).every(t => /^\+₹ 100/.test(t)) && readAs.slice(4).every(t => t === 'Whole rupees only, like 2130'), readAs);
    await pasteAt(0, '1,5\t2,230/-'); now = await values(); ok('nor in a pasted block', now[0] === '1,5' && now[1] === '2230', now);
    await pasteAt(0, was.slice(0, 3).join('\t') + '\n' + was.slice(3).join('\t'));
    const last = boxes.nth(32); await last.evaluate(box => { const d = new DataTransfer(); d.setData('text', box.value + '\t7\n8'); box.focus(); box.select(); box.dispatchEvent(new ClipboardEvent('paste', { clipboardData: d, bubbles: true, cancelable: true })); });
    ok('copied cells that do not fit are counted', /2 of the copied cells did not fit/.test(await admin.page.textContent('#rate-count')), await admin.page.textContent('#rate-count'));

    // Every note stays on its line and inside its cell.
    const notes = () => admin.page.evaluate(() => [...document.querySelectorAll('.rates td')].slice(0, 40).flatMap(td => {
      const cell = td.getBoundingClientRect(), box = td.querySelector('input, b').getBoundingClientRect(), under = innerWidth <= 1300;
      return [...td.querySelectorAll('small')].filter(x => { const r = document.createRange(); r.selectNodeContents(x); const s = r.getBoundingClientRect(); return s.right > cell.right + 0.5 || (under && s.top < box.bottom - 1) || (s.height > 22 && (innerWidth > 640 || x.className === 'old')); }).map(x => x.textContent);
    }));
    const narrow = async () => { const wrong = []; for (const width of [1366, 1301, 1300, 1000, 768, 641, 360, 320]) { await admin.page.setViewportSize({ width, height: 800 }); wrong.push(...(await notes()).map(t => width + ': ' + t)); if (await admin.page.evaluate(() => document.documentElement.scrollWidth > innerWidth)) wrong.push(width + ' is too wide'); } await admin.page.setViewportSize({ width: 1280, height: 720 }); return wrong; };
    let broken = await narrow();
    ok('notes beside the rates stay whole at every width', !broken.length, broken.slice(0, 12));

    // Signed out while typing.
    await admin.signOut(); await admin.page.click('text="Save draft"'); await admin.page.waitForSelector('#not-sent:not([hidden])');
    ok('signed out: the rates stay on the page, and it says so', /You were signed out/.test(await admin.page.textContent('#not-sent')) && (await values()).join() === was.join());
    const back = await admin.context.newPage(), signIn = async who => { await back.goto(site + '/login/'); await back.fill('[name=username]', who); await back.fill('[name=password]', 'demo-' + who); await back.click('main button'); await back.waitForURL(u => !/login/.test(u.pathname)); };
    await signIn('viewer'); await admin.page.click('text="Save draft"'); await admin.page.waitForFunction(() => /Someone else has signed in/.test(document.getElementById('not-sent').textContent));
    ok('another login in this browser: nothing is lost either', (await values()).join() === was.join());
    await admin.signOut(); await signIn('admin'); await back.close();
    await admin.page.click('text="Save draft"');
    await admin.page.waitForSelector('text="Draft saved. It is not used until published."');
    ok('the server works out the same change', await boxes.nth(0).locator('..').locator('small').first().textContent() === typing);
    const rate = async (me, date) => { const f = await inspect(me); await f.evaluate(() => doReset()); await f.fill('#f_date', date); return f.evaluate(() => [calc({ type: 'rcc', cls: 0, area: '1', age: '0' }).base, document.querySelector('.period b').textContent, $('#rateNote').hidden]); };
    await staff.sheet(); await staff.tab('buildInsp');
    let used = await rate(staff, '2026-09-01');
    ok('a draft is not used, and the page warns', used[0] === 2130 && !used[2], used);
    // An inspection saved with the old rates before the new ones are published.
    const saveOne = async doc => { bi = await inspect(staff); await bi.evaluate(() => { window.print = () => {}; }); await bi.fill('#f_doc', doc); await bi.locator('#f_doc').blur(); await bi.locator('#items [data-f="area"]').first().fill('1000'); await bi.click('#saveBtn'); await staff.saved(); };
    await saveOne('501');
    await admin.page.click('text="Save and check before publishing"');
    await admin.page.waitForURL(/publish/); broken = await narrow(); ok('also on the page for checking', !broken.length, broken.slice(0, 12));
    ok('the confirmation counts the changes', /135 of 135 rates/.test(await admin.page.textContent('main')));
    await admin.page.check('[name=checked]'); await admin.page.click('button:text-is("Publish")');
    ok('the rates are published', /16-08-2026 to 15-08-2027 are published/.test(await admin.page.textContent('main')), (await admin.page.textContent('main')).slice(0, 400));
    await staff.sheet(); await staff.tab('buildInsp'); used = await rate(staff, '2026-09-01');
    ok('the page uses them for a later date', used[0] === 2230 && used[1] === '16.08.2026 to 15.08.2027' && used[2], used);
    await saveOne('502'); const order = await staff.frame.evaluate(() => JSON.parse(localStorage.getItem('building-inspection-entries')).map(x => x.docFull).join()); await staff.sheet();
    ok('inspections stay in their order, the newest first', /^502/.test(order) && await staff.frame.evaluate(() => JSON.parse(localStorage.getItem('building-inspection-entries')).map(x => x.docFull).join()) === order, order);
    await staff.tab('buildInsp');
    used = await rate(staff, '2026-08-15');
    ok('and the earlier ones for an earlier date', used[0] === 2130 && used[1] === '16.08.2025 to 15.08.2026' && used[2], used);
    await officer.page.goto(site + '/records/?q=502');
    ok('the server agrees with figures at the new rates', /Figures checked/.test(await officer.page.textContent('table')), await officer.page.textContent('table'));
    await officer.page.goto(site + '/records/?q=501');
    ok('an inspection saved before keeps its figures and is pointed out', /Saved with the building rates for 16-08-2025/.test(await officer.page.textContent('table')), await officer.page.textContent('table'));
    await officer.page.goto(site + '/history/');
    ok('publishing is in the history', /Building rates published/.test(await officer.page.textContent('table')));
    // The published rates had a mistake.
    await admin.page.goto(site + '/admin/rates/'); await admin.page.click('table a:has-text("16-08-2026")'); await admin.page.click('text="Withdraw…"');
    ok('withdrawing says what happens', /cannot be put back into use/.test(await admin.page.textContent('main')));
    await admin.page.fill('[name=reason]', 'Class A mistyped'); await admin.page.check('[name=checked]'); await admin.page.click('button:text-is("Withdraw rates")');
    ok('the rates are withdrawn and stay with the reason', /Withdrawn by Demo Administrator .*Class A mistyped/s.test(await admin.page.textContent('main')), (await admin.page.textContent('main')).slice(0, 500));
    await staff.sheet(); await staff.tab('buildInsp'); used = await rate(staff, '2026-09-01');
    ok('new inspections no longer use them', used[0] === 2130 && !used[2], used);
    const kept = await (await inspect(staff)).evaluate(() => { document.querySelector(`#entries [data-open="${entries.findIndex(e => e.doc === '502')}"]`).click(); return [$('#items [data-o="rate"]').textContent, $('#rateNote').textContent]; });
    ok('an inspection made with them keeps its figures and says so', kept[0] === '₹ 2,480.00' && /withdrawn since/.test(kept[1]), kept);
    await officer.page.goto(site + '/records/?q=502');
    ok('the records say so too', /Made with withdrawn building rates/.test(await officer.page.textContent('table')), await officer.page.textContent('table'));
    await admin.page.click('text="Correct in a new draft"');
    ok('a correction starts from a copy of them', await boxes.nth(0).inputValue() === '2230' && await admin.page.inputValue('[name=start]') === '2026-08-16');
    // The question of the browser itself only comes when something typed would be lost.
    const leaving = []; admin.page.on('dialog', d => { if (d.type() === 'beforeunload') leaving.push(d.message()); });
    await admin.page.check('#only-changed'); await admin.page.reload();
    ok('looking at the changed rates only is not typing', leaving.length === 0, leaving);
    await boxes.nth(0).fill('2231'); await admin.page.reload();
    ok('a typed rate is', leaving.length === 1, leaving);
    // Pasting while only the changed rates are shown.
    await boxes.evaluateAll(all => all.forEach(b => { b.value = b.dataset.old; b.dispatchEvent(new Event('input', { bubbles: true })); }));
    await admin.page.fill('[name=reference]', 'Order'); await admin.page.click('text="Save draft"'); await admin.page.waitForSelector('text=/^Draft saved/');
    await boxes.nth(0).fill('2240'); await admin.page.check('#only-changed'); const hiddenRow = !await boxes.nth(3).isVisible();
    await pasteAt(0, '2241\t2242\n12.5\t2244'); now = await values();
    ok('pasting shows the rows that it fills', hiddenRow && await boxes.nth(3).isVisible() && !await admin.page.isChecked('#only-changed') && now[3] === '12.5', now);
    await admin.page.click('text="Save draft"');
    ok('a save that a box stops says so and shows the box', /Nothing was saved. A marked rate/.test(await admin.page.textContent('#not-sent')) && await boxes.nth(3).evaluate(b => b === document.activeElement) && await admin.page.locator('text=/^Draft saved/').count() === 0);
    await boxes.nth(0).fill('2241'); const still = await admin.page.isVisible('#not-sent'); await boxes.nth(3).fill('1300');
    ok('the message goes when no box is wrong any more', still && !await admin.page.isVisible('#not-sent'));
    await admin.page.reload();
    // Refused by the server: what was typed is on the page, but not saved.
    await admin.page.fill('[name=start]', '2026-01-01'); await admin.page.click('text="Save draft"'); await admin.page.waitForSelector('.errors');
    await admin.page.click('#menu a:has-text("Offices")');
    ok('leaving refused rates asks', /Leave without saving/.test(await admin.page.textContent('dialog')));
    await admin.page.click('#confirm-yes'); await admin.page.waitForURL(/admin\/$/);
    ok('and asks once', leaving.length === 2, leaving);
    // Two administrators change the same draft.
    manage('shell', '-c', "from offices.models import User; u = User(username='second', first_name='Second Administrator', role=User.ADMIN, must_change_password=False); u.set_password('demo-second'); u.save()");
    const second = await login('second'), first = second.page.locator('#rates input[data-old]').first(); await second.page.waitForURL(/admin/);
    await admin.page.goto(site + '/admin/rates/'); await admin.page.click('table a >> nth=0'); await admin.page.waitForSelector('#rates');
    await second.page.goto(admin.page.url()); await first.fill('2250'); await second.page.click('text="Save draft"'); await second.page.waitForSelector('text=/^Draft saved/');
    await boxes.nth(0).fill('2260'); await admin.page.click('text="Save draft"'); await admin.page.waitForSelector('.errors');
    const clash = await admin.page.textContent('.errors');
    ok('a conflict names the other person and keeps what was typed', /Second Administrator saved this draft/.test(clash) && await boxes.nth(0).inputValue() === '2260', clash);
    const [saved] = await Promise.all([admin.context.waitForEvent('page'), admin.page.click('.errors a')]); await saved.waitForLoadState();
    ok('the saved version opens in another tab', await saved.locator('#rates input[data-old]').first().inputValue() === '2250' && leaving.length === 2); await saved.close();
    await admin.page.click('text="Save draft"'); await admin.page.waitForSelector('text=/^Draft saved/'); await second.page.reload();
    ok('a second save is a decision and works', await first.inputValue() === '2260' && leaving.length === 2, leaving); await second.context.close();
    await boxes.nth(0).fill('2232'); await admin.page.click('text="Discard draft"'); await admin.page.click('.discard ~ dialog button, dialog button:not(#confirm-yes)'); await admin.page.reload();
    ok('also after the draft was not discarded', leaving.length === 3, leaving);
    await boxes.nth(0).fill('2233'); await admin.page.click('text="Discard draft"'); await admin.page.click('#confirm-yes'); await admin.page.waitForURL(/rates\/$/);
    ok('discarding asks once', leaving.length === 3, leaving);
    ok('a draft can be discarded, after a question', /The draft was discarded/.test(await admin.page.textContent('main')));

    // ---- No page is wider than the screen ----
    const lease = await officer.page.goto(site + '/lease/').then(() => officer.page.locator('table a').first().getAttribute('href')), chart = await officer.page.goto(site + '/records/?kind=heir').then(() => officer.page.getAttribute('a[href$="/heirs/"]', 'href'));
    const drafts = await admin.page.goto(site + '/admin/rates/').then(() => admin.page.locator('table a').evaluateAll(all => all.map(a => a.pathname)));
    const pages = [
      [officer, '/dashboard/', '/lease/', '/lease/?q=nothing', '/lease/new/', lease, lease + 'edit/', '/records/', chart, '/history/', '/password/', '/sheet/', '/nothing/'],
      [admin, '/admin/', new URL(await admin.page.getAttribute('.brand', 'href'), site).pathname, '/admin/office/1/', '/admin/rates/', ...drafts, '/password/'],
    ];
    const wide = [], untidy = [];
    // Names without a space that are longer than a column.
    manage('shell', '-c', "import uuid; from offices.models import *; u = User.objects.get(username='officer'); c = LeaseCase.objects.latest('pk'); c.pk = None; c.form_key = None; c.number = 'L/LONG'; c.lessor = c.lessee = 'Sample' * 30; c.save(); SheetItem.objects.create(office=u.office, area='record', key=uuid.uuid4(), title='Sample' * 30, data={'tab': 'target'}, updated_by=u)");
    for (const [me, ...urls] of pages) for (const url of urls) {
      await me.page.goto(new URL(url, site).href); await me.page.evaluate(() => document.getElementById('add-pay')?.click());
      for (const width of [320, 360, 390, 683, 768, 1024, 1280, 1366]) {
        await me.page.setViewportSize({ width, height: 800 });
        const over = await me.page.evaluate(() => Math.max(document.documentElement.scrollWidth - innerWidth, ...[...document.querySelectorAll('.scroll')].map(x => x.scrollWidth - x.clientWidth)));
        if (over > 0) wide.push(`${url} at ${width}: ${over}`);
        untidy.push(...(await me.page.evaluate(() => {
          const seen = x => x.checkVisibility(), top = x => Math.round(x.getBoundingClientRect().top), css = (x, name) => getComputedStyle(x)[name], found = [];
          // A choice that is cut off can read like another one.
          for (const s of [...document.querySelectorAll('select')].filter(seen)) {
            const free = s.cloneNode(true); free.style.cssText = 'position:absolute;width:max-content;min-width:0'; s.after(free);
            if (free.offsetWidth > s.offsetWidth + 1) found.push('cut: ' + s.name); free.remove();
          }
          for (const row of [...document.querySelectorAll('.card>table tbody tr:last-child')].filter(seen)) if (new Set([...row.cells].map(c => css(c, 'borderBottomWidth'))).size > 1) found.push('line under a part of the last row');
          for (const c of document.querySelectorAll('td[data-label=Document]')) { const r = document.createRange(); r.selectNodeContents(c); if (c.textContent.length < 18 && new Set([...r.getClientRects()].map(x => Math.round(x.top))).size > 1) found.push('document number in two lines'); }
          if (innerWidth <= 640) for (const row of document.querySelectorAll('.list tr')) if (new Set([...row.querySelectorAll('td[data-label]')].map(c => css(c, 'paddingLeft'))).size > 1) found.push('values not in line');
          const dates = [...document.querySelectorAll('.search input[type=date]')], find = document.querySelector('.search [name=q]');
          if (innerWidth <= 640 && dates.length && (top(dates[0]) !== top(dates[1]) || top(find) !== top(find.nextElementSibling))) found.push('filter');
          return [...new Set(found)];
        })).map(x => `${url} at ${width}: ${x}`));
      }
      // On paper: A4 upright, and on its side for the lists with a filter.
      await me.page.emulateMedia({ media: 'print' });
      const paper = await me.page.evaluate(() => document.querySelector('main .filters') ? 1032 : 680); await me.page.setViewportSize({ width: paper, height: 800 });
      const beyond = await me.page.evaluate(() => document.documentElement.scrollWidth - innerWidth); if (beyond > 0) wide.push(`${url} printed: ${beyond}`);
      if (await me.page.evaluate(() => [...document.querySelectorAll('td[data-label=Document]')].some(c => { const r = document.createRange(); r.selectNodeContents(c); return c.textContent.length < 18 && new Set([...r.getClientRects()].map(x => Math.round(x.top))).size > 1; }))) untidy.push(`${url} printed: document number in two lines`);
      await me.page.emulateMedia({ media: null });
    }
    ok('every page and table fits from 320 to 1366 px, and on paper', !wide.length && /lease\/\d+\/$/.test(lease), [lease, wide]);
    ok('no choice is cut off, and rows and lines are even', !untidy.length, untidy);
    // A list on one page is searched while typing.
    for (let i = 0; i < 8; i++) { await admin.page.goto(site + '/admin/'); await admin.page.fill('[name=name]', 'Sample Office ' + i); await admin.page.click('text="Create office"'); await admin.page.waitForLoadState(); }
    await admin.page.goto(site + '/admin/'); await admin.page.fill('[data-filter]', 'zzzz');
    ok('a search without a match says so', await admin.page.textContent('.filters [role=status]') === 'Nothing found. Check the spelling.' && !await admin.page.isVisible('#offices'));
    await admin.page.fill('[data-filter]', 'sample office 3');
    ok('and one with a match shows it', await admin.page.textContent('.filters [role=status]') === '1 of 9' && await admin.page.isVisible('#offices'), await admin.page.textContent('.filters [role=status]'));
    await officer.page.setViewportSize({ width: 1366, height: 768 }); await officer.sheet(); await officer.tab('target'); await officer.page.waitForTimeout(300);
    const top = await officer.frame.evaluate(() => ({ rows: new Set([...document.querySelectorAll('nav.tabs button')].map(b => Math.round(b.getBoundingClientRect().height))).size, tab: document.querySelector('nav.tabs button').offsetHeight, end: document.querySelector('nav.tabs').getBoundingClientRect().bottom, heading: document.querySelector('h1').checkVisibility() && document.querySelector('h1').textContent, fonts: [...document.fonts].filter(f => f.status === 'loaded').map(f => f.family.replaceAll('"', '')) }));
    ok('the top of the sheet is short and all tabs are on one line', top.rows === 1 && top.tab < 45 && top.end < 100 && top.heading === 'AIR', top);
    ok('the sheet has the same letters as the other pages', top.fonts.includes('Inter') && top.fonts.includes('Noto Sans Tamil'), top.fonts);
    ok('and none are smaller than 11 px', await officer.frame.evaluate(() => { const T = document.createTreeWalker(document.body, 4); while (T.nextNode()) { const e = T.currentNode.parentElement; if (T.currentNode.data.trim() && e.checkVisibility() && parseFloat(getComputedStyle(e).fontSize) < 11) return false; } return true; }));
    // The sheet keeps nothing for a tab in which nothing was typed.
    officer.asked.length = 0; await officer.frame.evaluate(() => { const get = localStorage.getItem; localStorage.getItem = key => key === 'sheetSave.target' ? null : get.call(localStorage, key); document.getElementById('srvKeep').click(); localStorage.getItem = get; });
    ok('an empty tab is not saved, and it says what to do', officer.asked.join() === 'Nothing has been entered in this tab yet. Enter the details, then press Save to office.', officer.asked);
    await officer.page.setViewportSize({ width: 390, height: 800 }); await officer.sheet();
    const tabs = await officer.frame.locator('nav.tabs button').evaluateAll(all => all.map(b => b.dataset.tab)), wideTabs = [];
    for (const name of tabs) {
      await officer.tab(name); await officer.page.waitForTimeout(name === 'buildInsp' ? 1500 : 100);
      const over = await officer.frame.evaluate(() => Math.max(document.documentElement.scrollWidth - innerWidth, (d => d?.body ? d.documentElement.scrollWidth - d.defaultView.innerWidth : 0)(document.querySelector('.tabpanel.active iframe')?.contentDocument)));
      if (over > 0) wideTabs.push(`${name}: ${over}`);
    }
    ok('all nine tabs of the sheet fit at 390 px', tabs.length === 9 && !wideTabs.length, wideTabs);

    await assistant.check({ ok, site, staff, officer, viewer, admin });

    // ---- Disabling a login ----
    await admin.page.goto(site + '/admin/'); await admin.page.click('table a:has-text("Demo Registrar Office")');
    const person = admin.page.locator('tr:has-text("Demo Viewer")');
    await viewer.page.goto(site + '/records/'); const openPage = viewer.page.url();
    await person.locator('text="Disable"').click(); await admin.page.click('#confirm-yes'); await person.locator('text="Enable"').waitFor();
    ok('a disabled login can be enabled again', /Disabled/.test(await person.textContent()));
    await viewer.page.goto(site + '/records/');
    ok('and its open window is signed out', /\/records\/$/.test(openPage) && /\/login\//.test(viewer.page.url()), [openPage, viewer.page.url()]);

    ok('no script errors', !errors.length, errors);
    const fault = log.search(/" 500 /); ok('no server errors', fault < 0, log.slice(Math.max(0, fault - 300), fault + 3500));
  } catch (error) {
    bad++; console.log('FAIL the journey stopped: ' + error.stack + '\n' + log.slice(-1500));
  } finally {
    await browser.close(); app.kill(); standIn.stop(); fs.rmSync(folder, { recursive: true, force: true, maxRetries: 20, retryDelay: 200 }); // Windows keeps files of a closing program
  }
  process.exit(bad ? 1 : 0);
})();
