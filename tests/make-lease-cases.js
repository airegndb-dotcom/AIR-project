// Takes lease figures from the built sheet, for the server to be checked against.
// Run after a rule change in src/sheet.html: npm run build && node tests/make-lease-cases.js
const { chromium } = require('playwright'), path = require('path'), fs = require('fs');
let seed = 7; const rnd = () => (seed = (seed * 48271) % 2147483647) / 2147483647;
const pick = a => a[Math.floor(rnd() * a.length)], int = (a, b) => a + Math.floor(rnd() * (b - a + 1));
const TYPES = ['Advance', 'Security Deposit', 'Premium', 'Caution Deposit', 'Royalties', 'Bank Guarantee', 'Bank Guarantee Reverse'];
const day = t => new Date(t).toISOString().slice(0, 10);
const FIXED = [['2026-04-01', '2029-03-31'], ['2024-02-29', '2025-02-28'], ['2024-02-29', '2028-02-28'], ['2026-01-31', '2026-02-28'],
  ['2026-05-05', '2026-05-05'], ['2026-01-01', '2055-12-31'], ['2026-01-01', '2056-01-01'], ['2026-01-01', '2055-12-30'],
  ['2026-01-01', '2124-12-31'], ['2026-01-01', '2125-01-01'], ['2026-08-31', '2027-02-27'], ['2026-04-01', '2032-02-27']];
const cases = [...Array(300)].map((_, i) => {
  const s = Date.UTC(int(2015, 2035), int(0, 11), int(1, 31));
  const [start, end] = FIXED[i] || [day(s), day(s + int(0, pick([400, 4000, 12000, 40000])) * 864e5)];
  return { start_date: start, end_date: end, extent: pick([0, 8, 1200, 950.25]), monthly_rent: pick([0, 197966, int(500, 900000), int(500, 90000) + 0.5]),
    escalation: pick([0, 5, 7, 10, 2.25, 12.5]), esc_interval: int(1, 5) * pick([1, 1, 7]), esc_unit: pick(['year', 'year', 'month']),
    car_count: int(0, 4), car_rate: pick([1000, 1250.5]), bike_count: int(0, 9), bike_rate: pick([3500, 300]),
    maint_mode: pick(['extent', 'fixed']), maint_rate: pick([0, 2.75, 1555]), maint_fixed: int(0, 20000),
    service_tax: pick([0, 0, 18, 12.36]), stamp_paid: pick([0, 0, 100, 5000000]),
    payments: [...Array(int(0, 4))].map(() => [pick(TYPES), int(1, 5000000)]) };
});
// Escalation in months, and a Grand Total of exactly 40,00,000 and one rupee more: 1% registration fee just reaches its limit.
const plain = x => ({ start_date: '2026-04-01', end_date: '2036-03-31', extent: 0, monthly_rent: 10000, escalation: 5, esc_interval: 1, esc_unit: 'year', car_count: 0, car_rate: 0, bike_count: 0, bike_rate: 0,
  maint_mode: 'extent', maint_rate: 0, maint_fixed: 0, service_tax: 0, stamp_paid: 0, payments: [], ...x });
cases.push(...[12, 18, 24, 30, 36].map(esc_interval => plain({ esc_interval, esc_unit: 'month' })),
  ...[[], [['Advance', 1]]].map(payments => plain({ end_date: '2029-07-31', monthly_rent: 100000, escalation: 0, payments })));
const IDS = { extent: 'inLeaseExtent', monthly_rent: 'inMonthlyRent', escalation: 'inEscalation', esc_interval: 'inEscInterval', esc_unit: 'inEscUnit',
  car_count: 'inCarCount', car_rate: 'inCarRate', bike_count: 'inBikeCount', bike_rate: 'inBikeRate', maint_mode: 'inMaintMode', maint_rate: 'inMaintRate',
  maint_fixed: 'inMaintFixed', service_tax: 'inServiceTax', stamp_paid: 'inStampNJ', start_date: 'inStartDate', end_date: 'inEndDate' };
(async () => {
  const b = await chromium.launch(), p = await b.newPage({ timezoneId: 'Asia/Kolkata', locale: 'en-IN' });
  p.on('dialog', d => d.accept());
  await p.clock.setFixedTime('2026-01-15T06:00:00Z'); // the same result on any day and computer
  await p.goto('file://' + path.resolve(process.env.SHEET || path.join(__dirname, '../dist/Lease_Calculation_Sheet.html')));
  const out = await p.evaluate(([cases, IDS]) => cases.map(c => {
    const $ = id => document.getElementById(id);
    document.querySelectorAll('#paymentsBody .btn-remove').forEach(() => document.querySelector('#paymentsBody .btn-remove').click());
    for (const k in IDS) $(IDS[k]).value = c[k];
    c.payments.forEach(([t, a]) => { $('inPaymentType').value = t; $('inPaymentAmount').value = a; $('btnAddPayment').click(); });
    $('inMonthlyRent').dispatchEvent(new Event('input'));
    const rows = id => [...$(id).rows].map(r => [...r.cells].map(x => x.textContent));
    return { input: c, sheet: { term: ['termYears', 'termMonths', 'termDays'].map(i => +$(i).textContent), period: $('periodMonthsOut').textContent,
      slab: $('slabOut').textContent, rent: rows('rentYearsBody'), total_rent: $('totalRentOut').textContent, charges: rows('chargesBody'),
      summary: rows('summaryBody'), duty: rows('stampSummaryBody') } };
  }), [cases, IDS]);
  await b.close();
  // Rent rows are long for 100-year leases: keep the first, the last and a middle one.
  out.forEach(o => { const r = o.sheet.rent; o.sheet.rent_rows = r.length; o.sheet.rent = [...new Set([0, r.length >> 1, r.length - 1])].map(i => r[i]); });
  fs.writeFileSync(path.join(process.env.OUT || path.join(__dirname, '../server/offices/tests'), 'lease_cases.json'), '[\n' + out.map(o => JSON.stringify(o)).join(',\n') + '\n]\n');
  console.log(out.length, 'cases written');
})();
