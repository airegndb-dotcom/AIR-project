// Takes legal heir shares from the built sheet, for the server to be checked against.
// Run after a rule change in the heir part of src/sheet.html: npm run build && node tests/make-heir-cases.js
// SHEET=<file> uses another built sheet.
const { chromium } = require('playwright'), path = require('path'), fs = require('fs');
let seed = 23; const rnd = () => (seed = (seed * 48271) % 2147483647) / 2147483647;
const pick = a => a[Math.floor(rnd() * a.length)], int = (a, b) => a + Math.floor(rnd() * (b - a + 1));
const LAWS = ['hindu', 'muslim', 'isa', 'parsi'], OWNERS = ['Father', 'Mother', 'Husband', 'Wife', 'Grand Father', 'Grand Mother', 'Great Grand Father', 'Great Grand Mother'];
const DATES = ['', '2010-02-28', '2019-12-31', '2020-01-01', '2020-01-02', '2024-05-10'], yn = v => (v ? 'Yes' : 'No');
// f: boxes at the top. A person: { name, gens } where each generation that died has { dod, heirs }.
const base = (f = {}, sons = [], daughters = [], solo = {}) => ({
  f: { heirLaw: 'hindu', heirBros: '0', heirSis: '0', heirWives: '1', heirPropVal: '', heirQ1: 'Father', heirPurchaserName: 'Sample Owner', heirPurchaserDod: '2020-01-01', heirWife: 'No', heirMother: 'No', heirFather: 'No', heirQ2: 'Detailed', heirQ3: 'No', ...f },
  sons, daughters, solo });
const alive = (name = '') => ({ name, gens: [] }), dead = (heirs, ...more) => ({ name: '', gens: [heirs, ...more].map(heirs => ({ dod: '2015-03-04', heirs })) });
const many = (n, make = alive) => [...Array(n)].map((_, i) => make('Sample ' + (i + 1)));
const cases = [];

// Every law, for a man and a woman, with every mix of spouse and parents, and six kinds of family.
const FAMILIES = [
  [{}, [], []], [{ heirBros: '2', heirSis: '1' }, [], []], [{ heirSis: '2' }, [], []], [{ heirBros: '1' }, many(2), many(1)],
  [{ heirSis: '1' }, [], many(2)], [{}, [dead({ wife: 1, sons: 1, daughters: 2 })], [dead({ wife: 1, sons: 2 })]]];
for (const heirLaw of LAWS) for (const heirQ1 of ['Father', 'Mother']) for (let who = 0; who < 8; who++) for (const [f, s, d] of FAMILIES)
  cases.push(base({ heirLaw, heirQ1, heirWife: yn(who & 1), heirMother: yn(who & 2), heirFather: yn(who & 4), heirWives: pick(['1', '1', '2', '4']), heirPropVal: pick(['', '9000000', '1234567']), ...f }, s, d));

// Mixed families, with branches several generations deep.
const heirs = () => ({ wife: pick([0, 1, 1]), sons: int(0, 3), daughters: int(0, 3) });
const person = () => ({ name: pick(['', 'Sample Heir', 'மாதிரி வாரிசு', "O'Sample & Co"]), gens: [...Array(pick([0, 0, 0, 1, 1, 2, 3]))].map(() => ({ dod: pick(DATES), heirs: heirs() })) });
for (let i = 0; i < 190; i++)
  cases.push(base({ heirLaw: LAWS[i % 4], heirQ1: pick(OWNERS), heirPurchaserName: pick(['Sample Owner', '', ' ', 'மாதிரி']), heirPurchaserDod: pick(DATES), heirWife: pick(['Yes', 'No']), heirMother: pick(['Yes', 'No']), heirFather: pick(['Yes', 'No', 'No']),
    heirBros: String(pick([0, 0, 1, 2, 5])), heirSis: String(pick([0, 0, 1, 2, 7])), heirWives: String(int(1, 4)), heirPropVal: pick(['', '100', '8765432.5', '1e7', '0', '99999999999']), heirQ2: pick(['Detailed', 'Rough', '']), heirQ3: pick(['Yes', 'No', '']) },
    many(pick([0, 0, 1, 2, 3, 5]), person), many(pick([0, 0, 1, 2, 3, 4]), person), { wife: person(), mother: person(), father: person() }));

// Edges.
for (const heirLaw of LAWS) {
  const f = { heirLaw, heirWife: 'Yes', heirPropVal: '1000' };
  cases.push(base({ ...f, heirQ1: '' }), base(f, many(11), many(20)), base(f, many(1), many(1, () => dead({}))), base(f, [dead({ wife: 1 })], [dead({ wife: 1 })]), base(f, [], [dead({ wife: 1 })]),
    base({ ...f, heirQ1: 'Wife' }, [dead({ wife: 1, sons: 1 })]), base(f, [dead({ wife: 1, sons: 200, daughters: 200 })]),
    // The first generation has no heirs entered, but the next one has; and heirs of kinds the sheet no longer asks for.
    base(f, [dead({}, { wife: 1, sons: 2 })]), base(f, [dead({ sons: 2 }, {}, { sons: 3 })]), base(f, [dead({ father: 1, mother: 1, brother: 2, sister: 3 })], [dead({ wife: 1 }, { father: 1, sister: 1 })]),
    // Numbers typed in unusual ways.
    base({ ...f, heirBros: '1e1', heirSis: '2.9', heirWives: '2.9' }), base({ ...f, heirBros: '-3', heirSis: '', heirWives: '-2' }), base({ ...f, heirBros: '0', heirSis: '.9', heirWives: '0' }),
    base({ ...f, heirBros: '7', heirSis: '500', heirWife: 'No' }), { ...base(f, many(3), many(1)), count: ['2.5', '0.5'] }, { ...base(f), count: ['-2', ''] }, { ...base(f, many(20)), count: ['2e1', '0'] },
    ...['-5', '-0.1', '0.5', '1.5', '3', '1e21', '123456789012345678901234', '9007199254740993', '1e-9'].map(heirPropVal => base({ ...f, heirPropVal }, many(1), many(1))));
}
// Example entries, dates that cannot be right, and a later generation without a date of death.
const died = (name, ...dods) => ({ name, gens: dods.map(dod => ({ dod, heirs: { wife: 1, sons: 2 } })) });
for (const heirLaw of LAWS) {
  const f = { heirLaw, heirWife: 'Yes', heirPurchaserName: 'Test Owner', heirPurchaserDod: '2024-05-10' };
  cases.push(base(f, [alive('Sample Son')], [alive('Sample Daughter')], { wife: alive('Sample Spouse') }), base({ ...f, heirQ1: 'Wife', heirQ2: 'Rough' }, [died('A', '2021-01-01')], [], { wife: alive('Sample Spouse') }),
    ...['2099-05-10', '20240-05-10', '1700-01-01', '1800-01-01'].map(d => base({ ...f, heirPurchaserDod: d }, [died('A', d)], [died('B', '2015-03-04', d), alive('C')])),
    base(f, [died('A', '2015-03-04', ''), alive('B')]), base(f, [died('A', '2015-03-04', '')], [died('B', '2015-03-04', '')]), base({ ...f, heirWives: '3', heirBros: '1', heirSis: '1', heirMother: 'Yes' }), base({ ...f, heirWife: 'No', heirSis: '1' }),
    // Heirs who are counted, but do not all take a share; and later generations under Muslim law.
    base(f, [alive('A')], [died('B', '2015-03-04')]), base({ ...f, heirQ1: 'Mother' }, [died('A', '2015-03-04')], [died('B', '2015-03-04')]), base(f, [died('A', '2015-03-04', '2016-03-04'), died('B', '2015-03-04')]),
    base(f, [{ name: 'A', gens: [{ dod: '2015-03-04', heirs: { sons: 2 } }, { dod: '2016-03-04', heirs: {} }] }]));
}
cases.push(base({ heirLaw: 'muslim', heirQ1: 'Mother', heirWife: 'Yes', heirSis: '2', heirMother: 'Yes' }), base({ heirLaw: 'muslim', heirWife: 'Yes', heirWives: '500', heirMother: 'Yes', heirFather: 'Yes' }, [], many(3)));

(async () => {
  const b = await chromium.launch(), p = await b.newPage({ timezoneId: 'Asia/Kolkata', locale: 'en-IN' });
  await p.clock.setFixedTime('2026-01-15T06:00:00Z'); // the same result on any day and computer
  const open = async () => { await p.goto('file://' + path.resolve(process.env.SHEET || path.join(__dirname, '../dist/Lease_Calculation_Sheet.html'))); await p.click('.tab-btn[data-tab="heir"]'); };
  await open();
  // What the page shows, and the points that its Word report lists.
  await p.addScriptTag({ content: `window.shown = () => {
    const $ = id => document.getElementById(id), t = e => e.textContent.replace(/\\s+/g, ' ').trim(), out = $('heirLawOut'), points = [], W = window.__wordReport, real = { ...W };
    const cells = (table, part) => table && table[part] ? [...(part === 'tFoot' ? table.tFoot : table.tBodies[0]).rows].map(r => [...r.cells].map(c => { const d = c.querySelector('.law-note'); if (!d) return t(c); const k = c.cloneNode(true); k.querySelector('.law-note').remove(); return [t(k), t(d)]; })) : [];
    const table = out.querySelector('table'), final = $('heirFlowLegend').hidden ? null : $('heirFinalView').querySelector('table');
    let on = false;
    W.para = (x, ...a) => { on = /^Points to check/.test(x); return real.para(x, ...a); };
    W.bullet = x => { if (on) points.push(x); return real.bullet(x); };
    W.save = () => 'x'; $('hrGo').click(); Object.assign(W, real);
    return { law: out.querySelector('.law-title') ? t(out.querySelector('.law-title')) : null, stage: out.querySelector('.law-step.on') ? t(out.querySelector('.law-step.on')) : null,
      rows: table && table.tFoot ? cells(table, 'tBodies') : [], total: cells(table, 'tFoot').flat().slice(1, 3),
      notes: [...out.children].filter(e => e.className === 'law-note').map(e => t(e).replace(/^• /, '')), family: cells(final, 'tBodies').map(r => r.slice(1)), count: final ? t($('heirFlowCount')) : null, points };
  };` });
  const out = await p.evaluate(cases => {
    const $ = id => document.getElementById(id), KEY = 'sheetSave.heir';
    const put = (el, v) => { el.value = v; for (const e of ['input', 'change']) el.dispatchEvent(new Event(e, { bubbles: true })); if (el.value !== v) throw new Error('Not accepted: ' + v); };
    const box = level => level.querySelector('.heirDiedCk');
    // Ticks "Died" and types the heirs, one generation after the other.
    const fill = (card, person, data) => {
      if (!person || !card) return;
      const name = card.querySelector('.heirNameInput'); if (name) put(name, person.name);
      person.gens.forEach((g, i) => {
        box(card.querySelectorAll('.chain-level')[i]).click();
        const level = card.querySelectorAll('.chain-level')[i];
        for (const k in g.heirs) { const el = level.querySelector(`[data-h="${k}"]`); if (el) put(el, String(g.heirs[k])); else data()[i].heirs[k] = g.heirs[k]; }
        put(level.querySelector('[data-h="dod"]'), g.dod);
      });
      updateHeirTotals();
    };
    return cases.map((c, n) => {
      for (const chain of [wifeChain, motherChain, fatherChain]) { chain.length = 0; chain.push(newGen()); }
      Object.assign(heirNames, { wife: '', mother: '', father: '' });
      put($('heirQ1'), ''); put($('heirSons'), '0'); put($('heirDaughters'), '0');
      for (const k in c.f) put($(k), c.f[k]);
      put($('heirSons'), c.count ? c.count[0] : String(c.sons.length)); put($('heirDaughters'), c.count ? c.count[1] : String(c.daughters.length));
      const solo = [['heirWife', 'wife', wifeChain], ['heirMother', 'mother', motherChain], ['heirFather', 'father', fatherChain]].filter(([id]) => c.f[id] === 'Yes');
      const people = [...solo.map(([, k, chain]) => [c.solo[k], () => chain]), ...c.sons.map((s, i) => [s, () => sonHeirs[i].chain]), ...c.daughters.map((d, i) => [d, () => daughterHeirs[i].chain])];
      const cards = () => document.querySelectorAll('#heirFlowGrid .flow-child');
      if (c.f.heirQ1 && cards().length !== people.length) throw new Error('Case ' + n + ' has the wrong heirs');
      if (c.f.heirQ1) people.forEach(([person, data], i) => fill(cards()[i], person, data));
      localStorage.removeItem(KEY); window.dispatchEvent(new Event('pagehide'));
      const saved = JSON.parse(localStorage.getItem(KEY));
      if (!saved || saved.v !== 1) throw new Error('Case ' + n + ' was not saved');
      return { d: saved.d, ...shown() };
    });
  }, cases);
  // Opening a saved chart again must show the same as when it was typed.
  const code = await p.evaluate(() => String(window.shown));
  for (let i = 0; i < out.length; i += 40) {
    await p.evaluate(d => { window.__svStop = true; localStorage.clear(); window.addEventListener('pagehide', () => { localStorage.setItem('sheetSave.heir', JSON.stringify({ v: 1, d })); }); }, out[i].d);
    await open(); await p.addScriptTag({ content: 'window.shown = ' + code });
    const { d, ...before } = out[i], again = await p.evaluate(() => shown());
    if (JSON.stringify(again) !== JSON.stringify(before)) throw new Error('Case ' + i + ' opens differently');
  }
  await b.close();
  // What comes back often is kept once, and each case holds its number. test_heirs.py puts it back.
  const texts = [], gens = [], number = (list, x) => { if (list.indexOf(x) < 0) list.push(x); return list.indexOf(x); }, text = x => (x === null ? null : number(texts, x));
  for (const c of out) {
    c.law = text(c.law); c.stage = text(c.stage); c.notes = c.notes.map(text); c.points = c.points.map(text);
    for (const r of c.rows) r[2] = text(r[2]);
    for (const r of c.family) r[1] = text(r[1]);
    c.count = parseInt(c.count, 10) || 0; // the number at the start of "5 legal heirs (…)"
    for (const x of [...c.d.sons, ...c.d.daughters]) x.chain = x.chain.map(g => number(gens, JSON.stringify(g)));
    for (const k of ['wife', 'mother', 'father']) c.d[k] = c.d[k].map(g => number(gens, JSON.stringify(g)));
  }
  const lines = a => '[\n' + a.join(',\n') + '\n]';
  fs.writeFileSync(path.join(process.env.OUT || path.join(__dirname, '../server/offices/tests'), 'heir_cases.json'), '{"texts":' + lines(texts.map(x => JSON.stringify(x))) + ',"gens":' + lines(gens) + ',"cases":' + lines(out.map(o => JSON.stringify(o))) + '}\n');
  console.log(out.length, 'cases written');
})().catch(e => { console.error(e); process.exit(1); });
