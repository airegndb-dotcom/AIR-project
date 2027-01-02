// The Word report of the Lease tab against the figures on the screen, and its points to check.
const path = require('path'), fs = require('fs'), { chromium } = require('playwright'), python = require('./python.js');
const SHEET = 'file://' + path.join(__dirname, '../dist/Lease_Calculation_Sheet.html'), OUT = path.join(__dirname, '../dist/test-output') + path.sep;
let bad = 0; const ok = (name, good, seen) => { if (!good) bad++; console.log((good ? 'PASS ' : 'FAIL ') + name + (good ? '' : ' ' + JSON.stringify(seen))); };
const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);
// Reads every part with a real XML parser, which throws if one is not well formed.
const read = f => JSON.parse(python.read(`import zipfile,sys,json
import xml.etree.ElementTree as E
z=zipfile.ZipFile(sys.argv[1]);assert z.testzip() is None
d={n:E.fromstring(z.read(n)) for n in z.namelist()}['word/document.xml']
W='{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
t=lambda e:''.join(x.text or '' for x in e.iter(W+'t'))
T=[[[t(c) for c in r.findall(W+'tc')] for r in b.findall(W+'tr')] for b in d.iter(W+'tbl')]
S=[len({sum(int(c.find(W+'tcPr/'+W+'tcW').get(W+'w')) for c in r.findall(W+'tc')) for r in b.findall(W+'tr')}) for b in d.iter(W+'tbl')]
kn=lambda q:q.find(W+'pPr/'+W+'keepNext') is not None
K=[[all(kn(q) for q in r.iter(W+'p')) for r in b.findall(W+'tr')] for b in d.iter(W+'tbl')]
B=list(d.find(W+'body'));L=B[-2].find(W+'pPr/'+W+'spacing')
print(json.dumps({'keep':K,'slab':[kn(q) for q in d.iter(W+'p') if t(q).startswith('Applicable slab')],'last':[B[-3].tag==W+'tbl',t(B[-2]),L.get(W+'line'),L.get(W+'lineRule')],'tables':T,'widths':S,'text':[t(p) for p in d.find(W+'body').findall(W+'p')]}))`, f));
const dmy = s => (s ? s.split('-').reverse().join('-') : 'Not entered');
const NAMES = { lrRef: 'TP/12/2026', lrLessor: 'திரு. மாதிரி <b>One</b> & "Co"', lrLessee: "Sample 'Two' > 1", lrProp: 'மனை 4, Test <Street> & Lane' };
const FULL = { inStartDate: '2026-04-01', inEndDate: '2029-03-31', inLeaseExtent: '100', inMonthlyRent: '10000', inEscalation: '5', inEscInterval: '1', inEscUnit: 'year', inCarCount: '2', inCarRate: '1000', inBikeCount: '3', inBikeRate: '500',
  inMaintMode: 'extent', inMaintRate: '2', inMaintFixed: '0', inServiceTax: '18', inStampNJ: '100', ...NAMES };

(async () => {
  fs.mkdirSync(OUT, { recursive: true });
  const b = await chromium.launch(), c = await b.newContext({ acceptDownloads: true, viewport: { width: 1300, height: 900 } }), p = await c.newPage(), errors = [];
  await c.route(/^https?:/, r => r.abort()); require('./waits.js')(p); p.on('pageerror', e => errors.push(e.message)); p.on('dialog', d => d.accept());
  await p.goto(SHEET); await p.click('.tab-btn[data-tab="lease"]');
  // Works the report out again from its own printed figures. Each may be half a rupee out.
  const byHand = (rent, charges, rest) => {
    const n = t => Number(t.replace(/[₹,%\s]/g, '')), near = (a, b, slack) => Math.abs(a - b) <= slack, [summary, duty] = rest.slice(-2), at = i => n(summary[i][1]);
    const sum = [1, 2, 3, 4, 5].reduce((a, i) => a + at(i), 0), tax = n(summary[4][0].match(/\((.*)%\)/)[1]), stamp = n(duty[2][0].match(/\((.*)%/)[1]);
    return rent.slice(1, -1).every(([, , monthly, months, days, amount]) => near(n(monthly) * (n(months) + n(days) / 30), n(amount), 0.5 * (n(months) + 2)))
      && near(rent.slice(1, -1).reduce((a, r) => a + n(r[5]), 0), n(rent.at(-1)[1]), rent.length)
      && charges.slice(1).every(([, extent, rate, months, amount]) => near((extent === '—' ? 1 : n(extent)) * n(rate) * n(months), n(amount), 0.51))
      && near((at(1) + at(3)) * tax / 100, at(4), 1 + Math.abs(tax) / 100) && near(sum, at(6), 3)
      && near(n(duty[1][1]) * stamp / 100, n(duty[2][1]), 1) && near(n(duty[2][1]) - n(duty[3][1]), n(duty[4][1]), 1.5)
      && near(n(duty[4][1]) + n(duty[5][1]) + n(duty[6][1]) + n(duty[7][1]), n(duty[8][1]), 2);
  };
  const note = async () => (await p.isVisible('#leaseDateNote')) ? (await p.textContent('#leaseDateNote')).replace(/^⚠ /, '') : '';
  const screen = () => p.evaluate(() => {
    const $ = id => document.getElementById(id), t = e => e.textContent.replace(/\s+/g, ' ').trim(), rows = id => [...$(id).rows].map(r => [...r.cells].map(t)), head = id => [...$(id).closest('table').tHead.rows[0].cells].map(t);
    const foot = [...$('paymentsBody').closest('table').tFoot.rows].filter(r => !r.hidden).map(r => [...r.cells].map(t)), now = new Date();
    return { today: [now.getDate(), now.getMonth() + 1, now.getFullYear()].map(n => String(n).padStart(2, '0')).join('-'), grand: t($('statGrandTotal')), payable: t($('statTotalPayable2')), term: ['termYears', 'termMonths', 'termDays'].map(i => t($(i))), months: t($('periodMonthsOut')), slab: t($('slabOut')),
      rent: [head('rentYearsBody'), ...rows('rentYearsBody'), ['Total Rent', t($('totalRentOut'))]], charges: [head('chargesBody'), ...rows('chargesBody')],
      payments: payments.length ? [head('paymentsBody').slice(0, 2), ...rows('paymentsBody').map(r => r.slice(0, 2)), ...foot] : null, summary: [['Item', 'Amount'], ...rows('summaryBody')], duty: [['Item', 'Amount'], ...rows('stampSummaryBody')] };
  });

  // Types into every box that is shown, in one go.
  const type = f => p.evaluate(f => {
    for (const k in f) { const e = document.getElementById(k); if (e.offsetParent && e.value !== f[k]) { e.value = f[k]; if (e.value !== f[k]) throw new Error(k + ' does not take ' + f[k]); e.dispatchEvent(new Event('input', { bubbles: true })); } }
  }, f);

  // Types a lease, makes its report and compares every table with the screen. Returns both.
  const lease = async (name, changes = {}, pays = []) => {
    const f = { ...FULL, ...changes };
    while (await p.locator('#paymentsBody .btn-remove').count()) await p.locator('#paymentsBody .btn-remove').first().click();
    for (const k of ['inEscUnit', 'inMaintMode']) await p.selectOption('#' + k, f[k]);
    await type(Object.fromEntries(Object.entries(f).filter(([k]) => k !== 'inEscUnit' && k !== 'inMaintMode')));
    for (const [type, amount] of pays) { await p.selectOption('#inPaymentType', type); await p.fill('#inPaymentAmount', String(amount)); await p.click('#btnAddPayment'); }
    const before = await screen(), [d] = await Promise.all([p.waitForEvent('download'), p.click('#lrGo')]), file = OUT + 'lease-report_' + name.replace(/\W+/g, '-') + '.docx';
    await d.saveAs(file); const r = read(file), s = await screen(), money = k => (f[k] < 0 ? '-' : '') + '₹ ' + Math.abs(f[k] || 0).toLocaleString('en-IN', { maximumFractionDigits: 2 }), fixed = f.inMaintMode === 'fixed';
    const usable = f.inStartDate && f.inEndDate && f.inStartDate <= f.inEndDate && !/cannot be right|more than/.test(await note()), [info, result, details, rent, charges, ...rest] = r.tables, given = [['Document / Reference No.', f.lrRef], ['Lessor', f.lrLessor], ['Lessee', f.lrLessee], ['Property', f.lrProp]].filter(x => x[1].trim());
    ok(`${name}: making the report changes no figure`, same(before, s));
    ok(`${name}: names, symbols and Tamil`, same(info, [['Date of report', s.today], ...given]), info);
    ok(`${name}: result`, same(result, [['Grand Total', s.grand], ['Total Payable (Stamp Duty + Registration Fee + BG Stamp Duty)', s.payable]]) && s.grand === s.summary.at(-1)[1] && s.payable === s.duty.at(-1)[1], result);
    const term = details[2][1]; details[2] = details[2].slice(0, 1);
    ok(`${name}: lease details`, same(details, [['Start date', dmy(f.inStartDate)], ['End date', dmy(f.inEndDate)], ['Lease term'], ['Months used in calculation', s.months], ['Lease extent', Number(f.inLeaseExtent).toLocaleString('en-IN') + ' sq. ft'], ['Monthly rent', money('inMonthlyRent')],
      ['Escalation', `${f.inEscalation}% every ${f.inEscInterval} ${f.inEscUnit}(s)`], ['Maintenance', fixed ? money('inMaintFixed') + ' per month (fixed)' : money('inMaintRate') + ' per sq. ft per month'], ['Service tax', f.inServiceTax + '% of the rent and parking']]), details);
    ok(`${name}: lease term`, usable ? term === `${s.term[0]} years, ${s.term[1]} months, ${s.term[2]} days (both dates counted)` : term === 'Not known (see Points to check)', term);
    ok(`${name}: rent of every year`, same(rent, s.rent) && rent.length > 2, [rent, s.rent]);
    ok(`${name}: other charges`, same(charges, s.charges) && charges.length === 4, charges);
    ok(`${name}: payments`, s.payments ? rest.length === 3 && same(rest[0], s.payments) : rest.length === 2 && r.text.includes('No deposits or other payments.'), rest);
    ok(`${name}: summary, stamp duty and slab`, same(rest.slice(-2), [s.summary, s.duty]) && r.text.includes('Applicable slab: ' + s.slab), rest.slice(-2));
    ok(`${name}: the sums can be done by hand from what is printed`, byHand(rent, charges, rest), [rent, charges, rest]);
    ok(`${name}: a short table stays on one page, a long one keeps its first and last rows together`, r.keep.every(k => k.slice(0, -1).every((x, i) => x === (k.length < 14 || i < 2 || i > k.length - 4)) && !k.at(-1)), r.keep);
    ok(`${name}: the slab line stays with its table, and the end of the report cannot make an empty page`, same(r.slab, [true]) && same(r.last, [true, '', '20', 'exact']), [r.slab, r.last]);
    ok(`${name}: rows of each table have one width`, r.widths.every(w => w === 1), r.widths);
    const heads = ['Lease Calculation Report', 'Points to check before using this report', 'Result'], at = heads.map(h => r.text.indexOf(h));
    const stampNote = await p.evaluate(() => { const e = document.getElementById('stampDateNote'); return e.hidden ? '' : e.textContent.replace(/^⚠ /, ''); });
    ok(`${name}: the Stamp Duty tab says the same about the dates`, stampNote === await note(), stampNote);
    r.points = at[1] < 0 ? [] : r.text.slice(at[1] + 1, at[2]).map(x => x.replace(/^•/, ''));
    ok(`${name}: points come first and are counted beside the button`, at[0] === 0 && at[2] > 0 && (at[1] < 0 || at[1] === 1) && (await p.textContent('#lrMsg')) === `Report created: ${d.suggestedFilename()}` + (r.points.length ? `. ${r.points.length} point${r.points.length > 1 ? 's' : ''} to check, listed in the report.` : ''), [at, await p.textContent('#lrMsg')]);
    return { ...r, s, term, note: await note(), file: d.suggestedFilename() };
  };

  // ---- Correct leases. The figures of the first are worked out by hand ----
  let r = await lease('both guarantees', {}, [['Advance', 50000], ['Bank Guarantee', 100000], ['Bank Guarantee Reverse', 200000]]);
  // Rent 1,20,000 + 1,26,000 + 1,32,300; parking 72,000 + 54,000; maintenance 7,200; tax 18% of 5,04,300; payments 1,50,000.
  ok('worked out by hand', r.tables[1][0][1] === '₹ 7,52,274' && r.tables[3].at(-1)[1] === '₹ 3,78,300' && r.tables[4][3][4] === '₹ 7,200', r.tables.slice(1, 5));
  ok('each guarantee is on its own line', same(r.tables[5].slice(2).map(x => x[1]), ['₹ 1,00,000', '₹ 2,00,000', '₹ 1,50,000', '₹ 2,00,000']), r.tables[5]);
  ok('a complete lease has no points and no message', !r.points.length && r.note === '' && r.file === 'Lease_Calculation_Report_TP_12_2026.docx', [r.points, r.note, r.file]);
  r = await lease('fixed maintenance', { inMaintMode: 'fixed', inMaintFixed: '7500' }, [['Security Deposit', 1234567]]);
  ok('fixed maintenance is shown as such', same(r.tables[4][3], ['Maintenance (fixed rate × months)', '—', '₹ 7,500', '36', '₹ 2,70,000']), r.tables[4][3]);
  r = await lease('no payments'); ok('no payments: no points', !r.points.length, r.points);
  r = await lease('18 years and 14 payments', { inEndDate: '2044-03-31' }, Array.from({ length: 14 }, () => ['Advance', 1000])); ok('both long tables were checked', r.keep[3].length === 20 && r.keep[5].length > 14, r.keep.map(k => k.length));
  r = await lease('one month', { inStartDate: '2026-04-01', inEndDate: '2026-04-30' });
  ok('one month: one row of rent', r.tables[3].length === 3 && r.tables[3][1][5] === '₹ 10,000' && r.term === '0 years, 1 months, 0 days (both dates counted)', r.tables[3]);
  r = await lease('part of a year', { inEndDate: '2032-02-27', inEscInterval: '2', inStampNJ: '0' }); ok('part of a year: days are shown', r.tables[3].length === 8 && /5 years, 10 months, 27 days/.test(r.term), r.term);

  // ---- Dates that give no term: the figures stay, and it is said on screen and at the top of the report ----
  const kept = await lease('kept term');
  const wrong = 'The end date is before the start date. The figures do not follow these dates: they are for 36 months.';
  r = await lease('dates the wrong way round', { inEndDate: '2025-03-31' });
  ok('wrong dates: message on screen', r.note === wrong + ' Correct the date.' && await p.evaluate(() => !document.getElementById('leaseDateNote').classList.contains('info')), r.note);
  ok('wrong dates: first point in the report', same(r.points, [wrong]), r.points);
  ok('wrong dates: no figure changes', same(r.tables.slice(3), kept.tables.slice(3)) && same(r.tables[1], kept.tables[1]));
  // After 2 years 6 months, the sheet goes on with 2 years. The report must not name a term that its own months contradict.
  await lease('two and a half years', { inEndDate: '2028-09-30' });
  r = await lease('wrong after two and a half years', { inEndDate: '2025-01-01' });
  ok('wrong dates: the report does not contradict itself', r.term === 'Not known (see Points to check)' && r.s.months === '24 months' && same(r.points, [wrong.replace('36', '24')]) && !r.tables.flat(2).some(x => /2y|6m/.test(x)), [r.term, r.s.months, r.points]);
  await lease('kept term again');
  for (const [name, x] of [['start', { inStartDate: '' }], ['end', { inEndDate: '' }]]) {
    r = await lease(`no ${name} date`, x); const say = `The ${name} date is missing or not complete. The figures do not follow these dates: they are for 36 months.`;
    ok(`no ${name} date: said in both places`, r.note === say + ' Enter the date.' && same(r.points, [say]), [r.note, r.points]);
  }
  r = await lease('no dates', { inStartDate: '', inEndDate: '' }); ok('no dates: said in both places', r.note === 'The start and end dates are not entered. The figures are for 36 months. Enter both dates.' && same(r.points, [r.note.replace(' Enter both dates.', '')]), [r.note, r.points]);
  r = await lease('dates put right'); ok('correct dates: the message goes', r.note === '' && !r.points.length, r.note);
  r = await lease('one day', { inEndDate: '2026-04-01' }); ok('the same day twice is a term of one day', r.note === '' && r.term === '0 years, 0 months, 1 days (both dates counted)', [r.note, r.term]);

  // The year of a date box can have six digits. No term can be worked out from these, on screen or on paper.
  const follow = ' The figures do not follow these dates: they are for 36 months.';
  for (const [name, x, why] of [['five-digit end year', { inEndDate: '20290-03-31' }, 'The year of the end date cannot be right.'], ['five-digit start year', { inStartDate: '20260-04-01', inEndDate: '20290-03-31' }, 'The year of the start date cannot be right.'],
    ['year 1899', { inStartDate: '1899-12-31', inEndDate: '1900-12-30' }, 'The year of the start date cannot be right.'], ['1000 years', { inEndDate: '3026-03-31' }, 'The dates give a term of more than 999 years.']]) {
    await lease('before ' + name); r = await lease(name, x);
    ok(`${name}: said in both places, and no figure follows it`, r.note === why + follow + ' Correct the date.' && same(r.points, [why + follow]) && r.s.months === '36 months' && same(r.tables.slice(3), kept.tables.slice(3)), [r.note, r.points, r.s.months]);
  }
  r = await lease('year 1900', { inStartDate: '1900-01-01', inEndDate: '1902-12-31' }); ok('the year 1900 can be used', r.note === '' && r.term === '3 years, 0 months, 0 days (both dates counted)', [r.note, r.term]);
  r = await lease('999 years', { inEndDate: '3025-03-31', inEscalation: '0' }); ok('999 years can be used', r.note === '' && r.term === '999 years, 0 months, 0 days (both dates counted)', [r.note, r.term]);

  // ---- Unusual amounts ----
  const NEGATIVE = Object.fromEntries(['inLeaseExtent', 'inMonthlyRent', 'inEscalation', 'inCarCount', 'inCarRate', 'inBikeCount', 'inBikeRate', 'inMaintRate', 'inMaintFixed', 'inServiceTax', 'inStampNJ'].map((k, i) => [k, String(-i - 2)]));
  for (const [mode, name] of [['extent', 'Maintenance rate'], ['fixed', 'Fixed maintenance']]) {
    r = await lease('every amount negative, maintenance ' + mode, { ...NEGATIVE, inMaintMode: mode });
    ok(`every amount negative, maintenance ${mode}: all are named`, r.points[0] === `Below zero, and used as entered: Lease extent, Monthly rent, Escalation, Car parking count, Car parking rate, Two-wheeler parking count, Two-wheeler rate, ${name}, Service tax, Stamp already paid.`, r.points);
  }
  r = await lease('every 2.5 years', { inEndDate: '2032-03-31', inEscInterval: '2.5' });
  ok('every 2.5 years: the rent goes up in year 4, and it is said', same(r.tables[3].slice(1, -1).map(x => x[1]), ['0%', '0%', '0%', '5%', '0%', '0%']) && same(r.points, ['The rent goes up only after whole years. “Escalate every 2.5 year(s)” is rounded, as the rent table shows.']), [r.tables[3], r.points]);

  r = await lease('2.25%', { inEscalation: '2.25', inServiceTax: '12.36' });
  ok('a percentage keeps two decimals', same(r.tables[3].slice(1, -1).map(x => x[1]), ['0%', '2.25%', '2.25%']) && r.s.summary[4][0] === 'Service Tax (12.36%)' && !r.points.length, [r.tables[3], r.s.summary]);
  r = await lease('12.50%', { inEscalation: '12.50', inServiceTax: '18.00' }); ok('a percentage has no needless zeros', r.tables[3][2][1] === '12.5%' && r.s.summary[4][0] === 'Service Tax (18%)', [r.tables[3], r.s.summary]);

  r = await lease('rates with paise', { inLeaseExtent: '1200', inMaintRate: '2.75', inCarRate: '99.5', inBikeRate: '1000.00', inMonthlyRent: '10000.05' });
  ok('typed rates keep their paise, worked-out amounts are whole', same(r.tables[4][3].slice(1), ['1,200', '₹ 2.75', '36', '₹ 1,18,800']) && r.tables[4][1][2] === '₹ 99.5' && r.tables[4][2][2] === '₹ 1,000'
    && same(r.tables[2].filter(x => /^(Monthly rent|Maintenance)$/.test(x[0])).map(x => x[1]), ['₹ 10,000.05', '₹ 2.75 per sq. ft per month']) && r.tables[3][1][5] === '₹ 1,20,001', r.tables.slice(2, 5));
  r = await lease('fixed maintenance with paise', { inMaintMode: 'fixed', inMaintFixed: '750.5' });
  ok('fixed maintenance keeps its paise', r.tables[4][3][2] === '₹ 750.5' && r.tables[2][7][1] === '₹ 750.5 per month (fixed)', [r.tables[4], r.tables[2]]);
  ok('the report says how the rent is worked out', r.text.includes('Annual rent = monthly rent × months + monthly rent ÷ 30 × days. Amounts are worked out in full and then shown in whole rupees.'), r.text);

  // ---- Example figures: the report names the same ones as the line on the tab ----
  const line = async tab => { await p.waitForTimeout(250); return p.evaluate(t => { const e = document.querySelector(`#${t} .exampleNote`); return !e || e.hidden ? '' : e.lastChild.textContent; }, tab); };
  for (const [name, x, left] of [['all', { inLeaseExtent: '8', inMonthlyRent: '197966', inMaintRate: '1555' }, 'Lease Extent, Monthly Rent, Maintenance Rate'], ['two', { inLeaseExtent: '8', inMaintRate: '1555' }, 'Lease Extent, Maintenance Rate'],
    ['rent', { inLeaseExtent: '8', inMonthlyRent: '197966', inMaintMode: 'fixed' }, 'Monthly Rent']]) {
    r = await lease('example figures, ' + name, x);
    ok(`example figures, ${name}: on the tab and in the report`, same(r.points, [`Still example figures: ${left}.`]) && await line('lease') === `Not changed yet: ${left}.`, [r.points, await line('lease')]);
  }

  // ---- Other points ----
  r = await lease('gaps', { lrLessor: '', lrProp: ' ', lrRef: '', lrLessee: '' }); ok('missing names and property', same(r.points, ['Not entered: lessor name, lessee name, property.']) && r.file === 'Lease_Calculation_Report.docx', r.points);
  await p.fill('#inMonthlyRent', '-500'); r = await p.evaluate(() => { document.getElementById('lrGo').click(); return document.getElementById('lrMsg').textContent; }); ok('a point more for a negative rent', /\. 2 points to check/.test(r), r);
  const points = async f => { for (const k in f) await p.fill('#' + k, f[k]); const [d] = await Promise.all([p.waitForEvent('download'), p.click('#lrGo')]); await d.saveAs(OUT + 'lease-report_points.docx'); const t = read(OUT + 'lease-report_points.docx').text; return t.slice(2, t.indexOf('Result')).map(x => x.replace(/^•/, '')); };
  r = await points({ ...NAMES, inCarRate: '-1', inServiceTax: '-2' }); ok('negative amounts are named', r[0] === 'Below zero, and used as entered: Monthly rent, Car parking rate, Service tax.', r);
  r = await points({ inMonthlyRent: '', inCarRate: '1', inServiceTax: '0', inStampNJ: '0' }); ok('no rent', same(r, ['The monthly rent is not entered, so the rent is 0.']), r);
  r = await points({ inMonthlyRent: '100', inStampNJ: '99999999' }); ok('more stamp paid than due', same(r, ['The net stamp duty is below zero, and this lowers the total payable.']), r);
  await p.selectOption('#inEscUnit', 'month'); r = await points({ inStampNJ: '0', inEscInterval: '18' }); ok('escalation that is not whole years', same(r, ['The rent goes up only after whole years. “Escalate every 18 month(s)” is rounded, as the rent table shows.']), r);
  await p.selectOption('#inEscUnit', 'year');
  for (const every of ['0', '', '-1']) { r = await points({ inEscInterval: every }); ok(`escalate every “${every}”`, same(r, [`The rent goes up only after whole years. “Escalate every ${every || '(empty)'} year(s)” is rounded, as the rent table shows.`]), r); }
  r = await points({ inEscInterval: '1', inStampNJ: '-100' }); ok('stamp paid below zero is not a net duty below zero', same(r, ['Below zero, and used as entered: Stamp already paid.']), r);
  for (const [amount, shown] of [['500000', '₹ 5,00,000'], ['-5', '-₹ 5']]) { r = await points({ inStampNJ: '0', inPaymentAmount: amount }); ok(`a payment of ${amount} that is typed but not added`, same(r, [`An amount is typed under Deposits but not added: ${shown}.`]), r); }
  await p.fill('#inPaymentAmount', '500000'); await p.click('#btnAddPayment'); r = await points({}); ok('no such point after it is added', !r.length, r);

  // ---- Odd numbers: a report is refused, or it has none of these words ----
  const NUMBERS = ['inLeaseExtent', 'inMonthlyRent', 'inEscalation', 'inEscInterval', 'inCarCount', 'inCarRate', 'inBikeCount', 'inBikeRate', 'inMaintRate', 'inServiceTax', 'inStampNJ', 'inPaymentAmount'], refused = 'The report could not be created: a figure is too large or cannot be worked out. Check the numbers entered.';
  const good = { ...FULL, inPaymentAmount: '0' }; delete good.inMaintFixed; delete good.inEscUnit; delete good.inMaintMode;
  const odd = async (name, changes) => {
    await p.evaluate(f => { for (const k in f) document.getElementById(k).value = f[k]; }, { ...good, ...changes }); // making the report calculates
    let saved = null; const seen = d => { saved = d; }; p.on('download', seen); await p.waitForTimeout(110); // Chromium drops downloads above 10 in a second
    await p.click('#lrGo'); const said = await p.textContent('#lrMsg');
    if (said !== refused) { for (let i = 0; !saved && i < 250; i++) await p.waitForTimeout(20); await saved.saveAs(OUT + 'lease-report_odd.docx'); }
    p.off('download', seen); const t = saved ? JSON.stringify(read(OUT + 'lease-report_odd.docx')) : '';
    ok(`odd input, ${name}`, saved ? !/NaN|Infinity|∞|undefined|\de[,+]/.test(t) : said === refused, [said, t.match(/.{30}(NaN|Infinity|∞|undefined|\de[,+]).{9}/)]);
    return !saved;
  };
  for (const value of ['', '0', '-1', '0.001']) await odd(`every box ${value || 'empty'}`, Object.fromEntries(NUMBERS.map(k => [k, value])));
  for (const k of NUMBERS) for (const value of ['1e21', '-1e300']) await odd(`${k} ${value}`, { [k]: value });
  ok('odd input: too large a rent is refused', await odd('rent', { inMonthlyRent: '1e300' }));
  ok('odd input: infinity less infinity is refused', await odd('two sums', { inMonthlyRent: '1e300', inEscalation: '1e300', inCarCount: '-1e300', inCarRate: '1e300' }));
  ok('odd input: ordinary figures are not refused', !await odd('none', {}));
  r = await points({ lrProp: 'Infinity Towers, NaN Street' }); ok('a property may be called Infinity', !r.length, r);
  await p.fill('#inEscInterval', '1'); await p.fill('#inEndDate', '2025-01-01'); await p.locator('#leaseDateNote').scrollIntoViewIfNeeded(); await p.screenshot({ path: OUT + 'lease-report_note.png' });
  await p.click('.tab-btn[data-tab="stampSlab"]'); ok('the message is seen on the Stamp Duty tab', await p.isVisible('#stampDateNote') && /end date is before/.test(await p.textContent('#stampDateNote'))); await p.click('.tab-btn[data-tab="lease"]');
  await p.click('#btnReset'); ok('after a reset: no dates, 36 months', await note() !== '' && (await p.textContent('#periodMonthsOut')) === '36 months', await note());
  ok('no page errors', !errors.length, errors);
  await b.close(); if (bad) process.exitCode = 1;
})().catch(e => { console.error(e); process.exit(1); });
