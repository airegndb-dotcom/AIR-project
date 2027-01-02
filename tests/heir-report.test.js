// The Word report of the Legal Heir tab against the lists on the screen, and its points to check.
const path = require('path'), fs = require('fs'), { chromium } = require('playwright'), python = require('./python.js');
const SHEET = 'file://' + path.join(__dirname, '../dist/Lease_Calculation_Sheet.html');
const OUT = path.join(__dirname, '../dist/test-output') + path.sep;
let bad = 0;
const ok = (name, good, seen) => { if (!good) bad++; console.log((good ? 'PASS ' : 'FAIL ') + name + (good ? '' : ' ' + JSON.stringify(seen))); };
const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);

// Every table (cells, column widths, width of each row) and every paragraph outside the tables.
const read = file => JSON.parse(python.read(`import zipfile,sys,json
import xml.etree.ElementTree as E
z=zipfile.ZipFile(sys.argv[1]);assert z.testzip() is None
d={n:E.fromstring(z.read(n)) for n in z.namelist()}['word/document.xml']
W='{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
t=lambda e:''.join(x.text or '' for x in e.iter(W+'t'))
def table(b):
    rows=b.findall(W+'tr')
    return {'rows':[[t(c) for c in r.findall(W+'tc')] for r in rows],
      'columns':[int(c.get(W+'w')) for c in b.find(W+'tblGrid')],
      'widths':[sum(int(c.find(W+'tcPr/'+W+'tcW').get(W+'w')) for c in r.findall(W+'tc')) for r in rows]}
body=d.find(W+'body')
keep=[p.find(W+'pPr/'+W+'keepNext') is not None for p in body.findall(W+'p')]
print(json.dumps({'keep':keep,'tables':[table(b) for b in body.findall(W+'tbl')],'text':[t(p) for p in body.findall(W+'p')]}))`, file));

const LAWS = {
  hindu: 'Hindu / Buddhist / Jain / Sikh — Hindu Succession Act, 1956',
  muslim: 'Muslim (Sunni – Hanafi) — Mohammadan Law (Faraid)',
  isa: 'Christian / Jew / others (not Parsi) — Indian Succession Act, 1925, ss.31–49',
  parsi: 'Parsi — Indian Succession Act, 1925, ss.50–56',
};
const ADVICE = 'General guidance only, not legal advice. Verify the heirs and documents with a lawyer for this property.';
const WIDTHS = {
  info: [3000, 6638], family: [600, 3300, 4338, 1400],
  shares: [600, 3100, 3438, 1500, 1000], amounts: [600, 2700, 2838, 1300, 900, 1300],
};
const dmy = iso => iso.split('-').reverse().join('/');

(async () => {
  fs.mkdirSync(OUT, { recursive: true });
  const b = await chromium.launch();
  const c = await b.newContext({ acceptDownloads: true, viewport: { width: 1300, height: 900 } });
  const p = await c.newPage(), errors = [];
  await c.route(/^https?:/, r => r.abort());
  require('./waits.js')(p);
  p.on('pageerror', e => errors.push(e.message));
  await p.goto(SHEET);
  await p.click('.tab-btn[data-tab="heir"]');

  const screen = () => p.evaluate(() => {
    const $ = id => document.getElementById(id), n = e => e.textContent.replace(/\s+/g, ' ').trim(), out = $('heirLawOut');
    // A share is "1/4" with "each 1/8" below it. On paper this is "1/4 (each 1/8)".
    const cell = td => {
      const each = td.querySelector('.law-note'); if (!each) return n(td);
      return n({ textContent: td.textContent.replace(each.textContent, '') }) + ' (' + n(each) + ')';
    };
    const grid = t => [...t.rows].map(r => [...r.cells].map(cell));
    const listed = !$('heirFlowLegend').hidden, shares = out.querySelector('table'), on = out.querySelector('.law-step.on');
    const boxes = ['hrRef', 'hrProp', 'heirPurchaserName', 'heirQ1', 'heirPurchaserDod', 'heirLaw', 'heirQ3', 'heirPropVal', 'heirBros', 'heirSis', 'heirWives', 'heirWife'];
    const now = new Date();
    return {
      today: [now.getDate(), now.getMonth() + 1, now.getFullYear()].map(x => String(x).padStart(2, '0')).join('/'),
      typed: Object.fromEntries(boxes.map(i => [i, $(i).value.trim()])),
      count: listed ? n($('heirFlowCount')) : '',
      family: listed ? grid($('heirFinalView').querySelector('table')) : null,
      title: n(out.querySelector('.law-title')), stage: on ? n(on) : '',
      shares: shares.tFoot ? grid(shares) : null,
      notes: [...out.children].filter(e => e.className === 'law-note').map(e => n(e).replace(/^•\s*/, '')),
    };
  });

  // The first table, from the boxes on the screen.
  const entries = s => {
    const f = s.typed, count = id => Math.max(0, parseInt(f[id], 10) || 0), man = /Father|Husband/.test(f.heirQ1);
    return [
      ['Date of report', s.today],
      f.hrRef && ['Document / Reference No.', f.hrRef],
      f.hrProp && ['Property', f.hrProp],
      ['Deceased owner (purchaser)', `${f.heirPurchaserName || 'Name not entered'} (${f.heirQ1})`],
      ['Date of death', f.heirPurchaserDod ? dmy(f.heirPurchaserDod) : 'Not entered'],
      ['Governing law', LAWS[f.heirLaw]],
      ['Legal Heir Certificate', { Yes: 'Available', No: 'Not yet available' }[f.heirQ3] || 'Not stated'],
      count('heirBros') + count('heirSis') > 0 && ['Surviving brothers / sisters', `${count('heirBros')} / ${count('heirSis')}`],
      f.heirLaw === 'muslim' && man && f.heirWife === 'Yes' && ['Wives surviving', String(Math.max(1, count('heirWives')))],
      Number(f.heirPropVal) !== 0 && ['Property value', '₹ ' + Number(f.heirPropVal).toLocaleString('en-IN')],
    ].filter(Boolean);
  };

  // Works the report out again from its own printed figures.
  const agrees = (tables, s, points) => {
    const family = s.family ? tables[1] : null, shares = s.shares ? tables.at(-1) : null, part = t => { const [a, b = 1] = t.split(' ')[0].split('/').map(Number); return a / b; };
    if (family && (family.slice(1, -1).reduce((a, r) => a + Number(r[3]), 0) !== Number(family.at(-1)[1]) || !s.count.startsWith(family.at(-1)[1] + ' legal heir'))) return false;
    if (!shares) return true;
    const rows = shares.slice(1, -1), value = Number(s.typed.heirPropVal);
    if (Math.abs(rows.reduce((a, r) => a + part(r[3]), 0) - 1) > 1e-9) return false;
    if (value && !rows.every(r => Math.abs(part(r[3]) * value - Number(r[5].replace(/[₹,\s]/g, ''))) <= 0.5)) return false;
    return rows.every(r => {
      const branch = r[1].match(/^((?:Son|Daughter) \d+) \(deceased\) → (\d+)/); if (!branch) return true;
      return family.find(x => x[1].startsWith(branch[1] + ' of '))[3] === branch[2] || points.some(x => x.startsWith(branch[1]) && x.includes(`only ${branch[2]} of them`));
    });
  };

  // Makes the report and compares all of it with the screen: every table, and every line in its order.
  // nobody: what stands in place of an empty list of heirs.
  const report = async (name, points, nobody = 'No heirs are entered.') => {
    await p.waitForTimeout(110); // Chromium drops downloads above 10 in a second
    const [d] = await Promise.all([p.waitForEvent('download'), p.click('#hrGo')]);
    const file = `${OUT}heir-report_${name.replace(/\W+/g, '-')}.docx`;
    await d.saveAs(file);
    const r = read(file), s = await screen(), tables = r.tables.map(t => t.rows), message = await p.textContent('#hrMsg');
    ok(`${name}: the first table is what was entered`, same(tables[0], entries(s)), [tables[0], entries(s)]);
    ok(`${name}: the heirs and the shares are those on the screen`, same(tables.slice(1), [s.family, s.shares].filter(Boolean)), [tables.slice(1), s.family, s.shares]);
    const lines = [
      'Legal Heir Report', 'Result', s.count || nobody,
      ...(points.length ? ['Points to check before using this report', ...points.map(x => '•' + x)] : []),
      '1. Legal heirs', ...(s.family ? [] : [nobody]),
      '2. Shares', s.title, ...(s.stage ? ['Stage of succession: ' + s.stage] : []), ...(s.shares ? [] : ['No share is calculated from the details entered.']),
      '3. Notes', ...[...s.notes, ADVICE].map(x => '•' + x),
    ];
    ok(`${name}: every line, in order`, same(r.text, lines), [r.text, lines]);
    ok(`${name}: the advice does not stand alone on a page`, r.keep.slice(-2).join() === 'true,false', r.keep);
    const widths = [WIDTHS.info, ...(s.family ? [WIDTHS.family] : []), ...(s.shares ? [s.shares[0].length === 6 ? WIDTHS.amounts : WIDTHS.shares] : [])];
    ok(`${name}: widths of the tables`, same(r.tables.map(t => t.columns), widths) && r.tables.every(t => t.widths.every(w => w === 9638)), r.tables.map(t => [t.columns, t.widths]));
    ok(`${name}: the counts and the shares agree, or a point says why not`, agrees(tables, s, points), [tables, points]);
    const counted = points.length ? `. ${points.length} point${points.length > 1 ? 's' : ''} to check, listed in the report.` : '';
    ok(`${name}: the points are counted beside the button`, message === `Report created: ${d.suggestedFilename()}${counted}`, message);
    return { text: r.text, tables, s, file: d.suggestedFilename() };
  };

  // A person: [name, [date of death, heirs], …]. Each pair is a generation that died.
  const set = o => p.evaluate(o => {
    const chain = died => [...died.map(([dateOfDeath, heirs]) => { const g = newGen(); g.died = true; g.dateOfDeath = dateOfDeath; Object.assign(g.heirs, heirs); return g; }), newGen()];
    const people = list => list.map(([name, ...died]) => ({ name, chain: chain(died) }));
    for (const k in o.f) document.getElementById(k).value = o.f[k];
    sonHeirs.splice(0, Infinity, ...people(o.sons));
    daughterHeirs.splice(0, Infinity, ...people(o.daughters));
    heirSons.value = o.f.heirSons || o.sons.length;
    heirDaughters.value = o.daughters.length;
    for (const [key, list] of [['wife', wifeChain], ['mother', motherChain], ['father', fatherChain]]) {
      const [person] = people([o.solo[key] || ['']]);
      heirNames[key] = person.name;
      list.splice(0, Infinity, ...person.chain);
    }
    updateHeirFlow(); renderLawShares();
  }, o);
  const FULL = {
    heirLaw: 'hindu', heirQ1: 'Father', heirPurchaserName: 'ராமசாமி & <Sons> "R"', heirPurchaserDod: '2024-05-10', heirWife: 'Yes', heirMother: 'No', heirFather: 'No',
    heirPropVal: '9000000', heirQ2: 'Detailed', heirQ3: 'Yes', heirBros: '0', heirSis: '0', hrRef: 'LH/12/2026', hrProp: 'Plot 4, Padi', heirWives: '1',
  };
  const SONS = [['Kumar'], ['Ravi', ['2019-01-01', { wife: 1, sons: 2 }]]], DAUGHTERS = [['Priya'], ['Meena']];
  const make = async (name, points, { f = {}, sons = [], daughters = [], solo = { wife: ['Lakshmi'] }, nobody } = {}) => {
    await set({ f: { ...FULL, ...f }, sons, daughters, solo });
    return report(name, points, nobody);
  };
  const FAMILY = { sons: SONS, daughters: DAUGHTERS };

  // ---- The sheet as it opens ----
  let r = await report('sample', [
    "Still example figures: Purchaser's Name, Husband, Son 1, Son 2, Daughter 1.",
    'The owner’s date of death is not entered, so the order of deaths cannot be checked.',
    'Son 1, Daughter 1 (Sample Daughter): marked deceased, but no heirs are entered. These branches are counted as 0 heirs and have no share in the table.',
    'Son 1, Daughter 2: names are not entered.',
  ]);
  await p.waitForTimeout(250);
  const left = await p.evaluate(() => document.querySelector('#heir .exampleNote').lastChild.textContent);
  ok('sample: the tab and the report name the same example entries', r.text.includes('•Still example figures: ' + left.replace('Not changed yet: ', '')), left);

  // Under some laws the widow of a son who died takes nothing, but the list counts her.
  const only = (who, n, some, not) => `${who}: ${n} heirs are counted in the list of legal heirs, but only ${some} of them take${some === 1 ? 's' : ''} a share under the selected law (not: ${not}).`;
  const RAVI = only('Son 2 (Ravi)', 3, 2, 'Wife');

  // ---- Every law, and a family worked out by hand ----
  for (const heirLaw in LAWS) {
    r = await make(heirLaw, heirLaw === 'isa' ? [RAVI] : [], { ...FAMILY, f: { heirLaw } });
    if (heirLaw !== 'hindu') continue;
    ok('file name', r.file === 'Legal_Heir_Report_LH_12_2026.docx', r.file);
    ok('worked out by hand: heirs', same(r.tables[1], [
      ['#', 'Relation', 'Status', 'Effective Heirs'], ['1', 'Wife of Father — Lakshmi', 'Alive', '1'], ['2', 'Son 1 of Father — Kumar', 'Alive', '1'],
      ['3', 'Son 2 of Father — Ravi', 'Deceased (01/01/2019) → 3 legal heirs [Wife:1, Sons:2]', '3'], ['4', 'Daughter 1 of Father — Priya', 'Alive', '1'], ['5', 'Daughter 2 of Father — Meena', 'Alive', '1'], ['Total', '7'],
    ]), r.tables[1]);
    ok('worked out by hand: shares', same(r.tables[2].map(x => x.filter((_, i) => i !== 2 || x.length < 6)), [
      ['#', 'Heir', 'Share', '%', 'Amount'], ['1', 'Widow', '1/5', '20%', '₹ 18,00,000'], ['2', 'Son 1', '1/5', '20%', '₹ 18,00,000'], ['3', 'Daughter 1', '1/5', '20%', '₹ 18,00,000'], ['4', 'Daughter 2', '1/5', '20%', '₹ 18,00,000'],
      ['5', 'Son 2 (deceased) → 3 heirs', '1/5 (each 1/15)', '20%', '₹ 18,00,000'], ['Total', '1', '100%', ''],
    ]), r.tables[2]);
    ok('worked out by hand: result, title and stage', r.text[2] === '7 legal heirs (wife, 2 sons, 2 daughters) — includes 3 representative heirs standing in for 1 deceased person'
      && r.text.includes('Hindu Succession Act, 1956 — male intestate') && r.text.includes('Stage of succession: Class I heirs (s.8(a))'), r.text);
  }

  // ---- The first table ----
  const woman = { heirLaw: 'isa', heirQ1: 'Mother' };
  r = await make('top full', [RAVI], { ...FAMILY, f: { ...woman, heirPropVal: '1234567.5' } });
  ok('top table: worked out by hand', same(r.tables[0].slice(1), [
    ['Document / Reference No.', 'LH/12/2026'], ['Property', 'Plot 4, Padi'], ['Deceased owner (purchaser)', 'ராமசாமி & <Sons> "R" (Mother)'], ['Date of death', '10/05/2024'],
    ['Governing law', LAWS.isa], ['Legal Heir Certificate', 'Available'], ['Property value', '₹ 12,34,567.5'],
  ]), r.tables[0]);
  r = await make('top empty', ['The name of the deceased owner is not entered.', 'The owner’s date of death is not entered, so the order of deaths cannot be checked.', RAVI],
    { ...FAMILY, f: { ...woman, heirQ3: 'No', heirPropVal: '', hrRef: '', hrProp: '', heirPurchaserName: '', heirPurchaserDod: '' } });
  ok('top table: gaps are said, and empty lines are left out', same(r.tables[0].slice(1), [
    ['Deceased owner (purchaser)', 'Name not entered (Mother)'], ['Date of death', 'Not entered'], ['Governing law', LAWS.isa], ['Legal Heir Certificate', 'Not yet available'],
  ]), r.tables[0]);
  r = await make('certificate not stated', [], { ...FAMILY, f: { heirQ3: '' } });
  ok('top table: certificate not stated', r.tables[0].some(x => same(x, ['Legal Heir Certificate', 'Not stated'])), r.tables[0]);

  // ---- Points about those who died ----
  await make('who died', [
    'Daughter 1 (Priya): heirs are entered and counted, but none of them takes a share under the selected law, so this branch is not in the share table.',
    'Wife (Lakshmi): marked “Surviving” and also marked deceased. The share table treats this person as surviving.',
    'Son 2 (Ravi): died on or after the owner’s date of death, but the share table assumes death before the owner. The share may pass to different heirs.',
  ], { sons: [['Kumar'], ['Ravi', ['2025-02-02', { wife: 1, sons: 1 }]]], daughters: [['Priya', ['2021-03-01', { wife: 1 }]]], solo: { wife: ['Lakshmi', ['2025-01-01', { sons: 1 }]] } });
  await make('the same day as the owner', ['Son 1 (Ravi): died on or after the owner’s date of death, but the share table assumes death before the owner. The share may pass to different heirs.'],
    { sons: [['Ravi', ['2024-05-10', { sons: 1 }]]] });
  await make('no date of death', ['Son 1 (Ravi): date of death is not entered.'], { sons: [['Ravi', ['', { sons: 1 }]]] });
  await make('no date of death, second generation', ['Son 1 (Ravi): a later generation has also died, but a date of death is not entered.'],
    { sons: [['Ravi', ['2019-01-01', { sons: 1 }], ['', { sons: 2 }]]] });
  await make('no date of death, third generation twice', ['Son 1 (Ravi), Daughter 1 (Meena): later generations have also died, but a date of death is not entered.'], {
    sons: [['Ravi', ['2019-01-01', { sons: 1 }], ['2020-02-01', { sons: 2 }], ['', { sons: 1 }]]],
    daughters: [['Meena', ['2019-01-01', { sons: 1 }], ['', { sons: 2 }]]],
  });
  await make('muslim: heirs of children who died', [
    'Daughter 1 (Meena): heirs are entered and counted, but none of them takes a share under the selected law, so this branch is not in the share table.',
  ], { f: { heirLaw: 'muslim' }, sons: [['Ravi', ['2019-01-01', { sons: 1 }]]], daughters: [['Meena', ['2019-01-01', { sons: 2 }]]] });

  // ---- Heirs who are counted, but do not all take a share ----
  const CHILDREN = { sons: [['Kumar']], daughters: [['Meena', ['2019-01-01', { wife: 1, sons: 2 }]]] };
  for (const heirLaw of ['hindu', 'isa', 'parsi']) await make(`husband of a daughter who died, ${heirLaw}`, [only('Daughter 1 (Meena)', 3, 2, 'Husband')], { ...CHILDREN, f: { heirLaw } });
  await make('husband and one son', [only('Daughter 1 (Meena)', 2, 1, 'Husband')], { daughters: [['Meena', ['2019-01-01', { wife: 1, sons: 1 }]]], sons: [['Kumar']] });
  await make('widow of a son, mother owned it', [only('Son 1 (Ravi)', 3, 2, 'Wife')], { f: { heirQ1: 'Mother' }, sons: [['Ravi', ['2019-01-01', { wife: 1, sons: 2 }]], ['Kumar']] });
  await make('muslim: widow of a son, no child alive', [only('Son 1 (Ravi)', 3, 2, 'Wife')], { f: { heirLaw: 'muslim' }, sons: [['Ravi', ['2019-01-01', { wife: 1, sons: 2 }]]] });
  await make('a widow who takes a share is not named', [only('Son 1 (Ravi)', 5, 3, 'Father, Mother')], { sons: [['Ravi', ['2019-01-01', { wife: 1, sons: 2, father: 1, mother: 1 }]], ['Kumar']] });
  await make('muslim: a child is alive', [], { ...CHILDREN, f: { heirLaw: 'muslim' } });
  await make('muslim: two generations', ['Son 1 (Ravi): 3 heirs are counted in the list of legal heirs, but the share table counts the children of this son: 2.'],
    { f: { heirLaw: 'muslim' }, sons: [['Ravi', ['2019-01-01', { sons: 2 }], ['2020-02-01', { wife: 1, sons: 2 }]]] });
  await make('muslim: a later generation without heirs', ['Son 1 (Ravi): 0 heirs are counted in the list of legal heirs, but the share table counts the children of this son: 2.'],
    { f: { heirLaw: 'muslim' }, sons: [['Ravi', ['2019-01-01', { sons: 2 }], ['2020-02-01', {}]]] });

  // ---- Example names count in the Rough view too, where they are also printed ----
  await make('example names in the rough view', ["Still example figures: Purchaser's Name, Wife, Son 1, Daughter 1."],
    { f: { heirPurchaserName: 'Sample Owner', heirQ2: 'Rough' }, sons: [['Sample Son']], daughters: [['Meena', ['2020-01-01', { sons: 1 }]]], solo: { wife: ['Sample Spouse'] } });

  // ---- The list of heirs against the shares ----
  const alone = { heirWife: 'No' }, nobody = who => `No spouse, parent or child is entered. The shares below go to the ${who}.`;
  for (const heirLaw in LAWS) for (const heirQ1 of ['Father', 'Mother']) {
    r = await make(`only brothers and sisters, ${heirLaw}, ${heirQ1}`, [], { f: { ...alone, heirLaw, heirQ1, heirBros: '2', heirSis: '3' }, nobody: nobody('brothers and sisters') });
    ok(`only brothers and sisters, ${heirLaw}, ${heirQ1}: they have the whole`, /^Brothers \(2\).*sisters \(3\)/.test(r.tables[1][1][1]) && r.tables[1][1][3].startsWith('1') && r.tables[1][1][4] === '100%', r.tables[1]);
  }
  await make('only one brother', [], { f: { ...alone, heirBros: '1' }, nobody: nobody('brother') });
  await make('only sisters', [], { f: { ...alone, heirLaw: 'muslim', heirSis: '2' }, nobody: nobody('sisters') });
  await make('nobody', [], { f: alone });
  await make('wife, brother and sisters', ['The share table also gives a share to the brother and sisters. The list of legal heirs does not count them.'], { f: { heirLaw: 'isa', heirBros: '1', heirSis: '2' } });
  await make('a son, and brothers who take nothing', [], { f: { heirBros: '2' }, sons: [['Kumar']] });
  await make('parents who take nothing', ['Mother (Devi), Father (Mani): counted in the list of legal heirs, but take no share under the selected law.'],
    { f: { ...woman, heirMother: 'Yes', heirFather: 'Yes' }, sons: [['Kumar']], solo: { wife: ['Raman'], mother: ['Devi'], father: ['Mani'] } });
  await make('three wives', ['The shares are for 3 wives, but the list of legal heirs counts one wife.'], { f: { heirLaw: 'muslim', heirWives: '3' }, sons: [['Kumar']] });

  // ---- Input that cannot be right ----
  await make('value below zero', ['The property value is below zero, so the amounts are below zero too.'], { ...FAMILY, f: { heirPropVal: '-900000' } });
  await make('numbers of people', ['Surviving brothers: “-3” is counted as 0.', 'Surviving sisters: “1.9” is counted as 1.', 'Wives surviving: “0” is counted as 1.', 'Sons: “1.4” is counted as 1.'],
    { f: { heirLaw: 'muslim', heirBros: '-3', heirSis: '1.9', heirWives: '0', heirSons: '1.4' }, sons: [['Kumar']] });
  for (const day of ['2999-05-10', '20240-05-10', '1799-12-31'])
    await make('owner died ' + day, [`The owner’s date of death cannot be right: ${dmy(day)}.`], { f: { heirPurchaserDod: day }, sons: [['Kumar']] });
  await make('second generation died 20190', ['Son 1 (Ravi): a date of death cannot be right.'], { sons: [['Ravi', ['2019-01-01', { sons: 1 }], ['20190-01-01', { sons: 2 }]]] });

  // Odd numbers: a report is refused, or it has none of these words.
  const refusals = [], refused = 'The report could not be created: a figure is too large or cannot be worked out. Check the numbers entered.';
  for (const heirLaw in LAWS) for (const f of [{ heirPropVal: '1e300' }, { heirPropVal: '-1e300' }, { heirPropVal: '1e-9' }, { heirBros: '9'.repeat(60) }, { heirWives: '9'.repeat(60) }, { alone: 1, heirBros: '9'.repeat(60), heirSis: '9'.repeat(60) }]) {
    const { alone: noChild, ...typed } = f;
    await set({ f: { ...FULL, heirLaw, ...typed }, sons: [], daughters: noChild ? [] : [['Priya']], solo: { wife: ['Lakshmi'] } });
    let saved = null; const seen = d => { saved = d; };
    p.on('download', seen);
    await p.waitForTimeout(110);
    await p.click('#hrGo');
    const said = await p.textContent('#hrMsg');
    for (let i = 0; said !== refused && !saved && i < 250; i++) await p.waitForTimeout(20);
    p.off('download', seen);
    if (saved) await saved.saveAs(OUT + 'heir-report_odd.docx');
    const t = saved ? JSON.stringify(read(OUT + 'heir-report_odd.docx')) : '';
    if (said === refused) refusals.push(heirLaw);
    ok(`odd input, ${heirLaw}, ${JSON.stringify(f).slice(0, 40)}`, saved ? !/NaN|Infinity|∞|undefined/.test(t) : said === refused, [said.slice(0, 200), t.match(/.{30}(NaN|Infinity|∞|undefined).{9}/)]);
  }

  ok('odd input: shares that cannot be worked out are refused', refusals.length > 0, refusals);

  // ---- The rest of the page ----
  await make('long', [], {
    f: { heirPropVal: '' }, sons: Array.from({ length: 12 }, (_, i) => ['Son name ' + i]), daughters: Array.from({ length: 13 }, (_, i) => ['Daughter name ' + i]),
  });
  await p.selectOption('#heirQ1', '');
  await p.click('#hrGo');
  ok('no purchaser: asks for it', /Select who purchased/.test(await p.textContent('#hrMsg')));
  await p.click('h1');
  await p.waitForTimeout(500);
  await p.reload();
  ok('report fields saved', (await p.inputValue('#hrRef')) === 'LH/12/2026' && (await p.inputValue('#hrProp')) === 'Plot 4, Padi');
  await p.click('.tab-btn[data-tab="heir"]');
  await p.locator('#hrCard').scrollIntoViewIfNeeded();
  await p.locator('#hrCard').screenshot({ path: OUT + 'heir-report_hrcard.png' });
  ok('no page errors', !errors.length, errors);
  await b.close();
  if (bad) process.exitCode = 1;
})().catch(e => { console.error(e); process.exit(1); });
