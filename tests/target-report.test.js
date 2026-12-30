const path=require('path'),SHEET='file://'+path.join(__dirname,'../dist/Lease_Calculation_Sheet.html'),OUT=path.join(__dirname,'../dist/test-output')+path.sep;
const {chromium}=require('playwright'),fs=require('fs'),{execFileSync}=require('child_process');
let bad=0;const ok=(n,c,x)=>{if(!c)bad++;console.log((c?'PASS ':'FAIL ')+n+(c?'':' '+JSON.stringify(x)))};
// parses every part with a real XML parser (throws if one is not well formed), then returns the tables, the text and each table's row widths
const read=f=>JSON.parse(execFileSync('python3',['-I','-c',`import zipfile,sys,json
import xml.etree.ElementTree as E
z=zipfile.ZipFile(sys.argv[1]);assert z.testzip() is None
d={n:E.fromstring(z.read(n)) for n in z.namelist()}['word/document.xml']
W='{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
t=lambda e:''.join(x.text or '' for x in e.iter(W+'t'))
T=[[[t(c) for c in r.findall(W+'tc')] for r in b.findall(W+'tr')] for b in d.iter(W+'tbl')]
S=[len({sum(int(c.find(W+'tcPr/'+W+'tcW').get(W+'w')) for c in r.findall(W+'tc')) for r in b.findall(W+'tr')}) for b in d.iter(W+'tbl')]
print(json.dumps({'parts':len(z.namelist()),'tables':T,'widths':S,'text':[t(p) for p in d.iter(W+'p')]}))`,f],{env:{...process.env,PYTHONIOENCODING:'utf-8'}}).toString());
const same=(a,b)=>JSON.stringify(a)===JSON.stringify(b);
(async()=>{fs.mkdirSync(OUT,{recursive:true});const b=await chromium.launch();const c=await b.newContext({acceptDownloads:true,viewport:{width:1300,height:900}});const p=await c.newPage();p.setDefaultTimeout(6000);const errs=[];p.on('pageerror',e=>errs.push(e.message));
const dl=async(btn,n)=>{const [d]=await Promise.all([p.waitForEvent('download'),p.click(btn)]);const f=OUT+'target-report_'+n+'.docx';await d.saveAs(f);return {f:d.suggestedFilename(),...read(f)};};
const grids=()=>p.evaluate(()=>[...document.querySelectorAll('#targetReportView table')].map(t=>[...t.rows].map(r=>[...r.cells].map(e=>e.textContent.replace(/\s+/g,' ').trim()))));
const state=()=>p.evaluate(()=>JSON.stringify([targetDocsRows,targetStampRows,targetFeeRows,targetRefRows,dailyDocs,dailyStamp,dailyFee,targetPeriodLocked,targetSroName.value,targetPeriod.value,targetRefNo.value,dailyDaySelect.value]));
await p.goto(SHEET);await p.click('.tab-btn[data-tab="target"]');

// ---- Target report, untouched sheet ----
let r=await dl('#trGo','empty');ok('empty sheet: report is made and is well formed',r.parts===6&&r.tables.length===3,r.parts);
ok('no target: no explanation',!r.text.some(x=>/crores/.test(x)));ok('file name carries the month',r.f==='Target_Report_October_2026.docx',r.f);ok('message names the file',(await p.textContent('#trMsg'))==='Report created: '+r.f);
ok('making the report leaves the entry view open',await p.isVisible('#targetEditView')&&!await p.isVisible('#targetReportView'));

// ---- Target report, invented figures typed on the screen ----
const NAME='Fees <b>new</b> & "old" \'x\'',SRO='Test <Town> & "West"';
await p.click('#targetLockToggleBtn');
const put=(body,row,vals)=>vals.reduce((q,v,i)=>q.then(()=>v===null?0:p.locator(`#${body} tr`).nth(row).locator('input').nth(i).fill(String(v))),Promise.resolve());
await put('targetStampBody',0,[null,12345678.5,2500000]);await put('targetStampBody',13,[null,100.25,0]);await put('targetFeeBody',10,[NAME,45000,1200]);
await put('targetDocsBody',0,[null,310,42]);await put('targetDocsBody',3,[null,77,8]);await put('targetRefBody',0,[null,10,2,12]);await put('targetRefBody',1,[null,11.5,12.5,13.5]);
await p.fill('#targetSroName',SRO);await p.fill('#targetRefNo','எண். 12/2026 <&">');
const before=await state();r=await dl('#trGo','filled');
ok('making the report changes no entry',before===await state());
const onEdit=await p.evaluate(()=>[...document.querySelectorAll('#targetGrandBody td.num')].map(e=>e.textContent));
await p.click('#generateTargetReportBtn');const g=await grids();
ok('every row and figure matches the Target report on screen',same(r.tables.slice(1),g),[r.tables.slice(1),g]);
ok('grand total matches the entry screen',onEdit[2]==='1,48,91,978.75'&&r.tables[1].some(x=>/^I & II/.test(x[1])&&same(x.slice(2),onEdit)),onEdit);
ok('target and entered percentage are copied',same(r.tables[1].filter(x=>['இலக்கு','சதவீதம்'].includes(x[1])).map(x=>x.slice(2)),[['10','2','12'],['11.5','12.5','13.5']]));
const HOW='The target (இலக்கு) is in crores of rupees. The target and the row சதவீதம் are as typed. The last row is worked out: revenue ÷ target.';
ok('the unit of the target and the two percentages are explained',r.text.includes(HOW)&&await p.textContent('#targetReportView .tr-note')===HOW,r.text);
{const n=x=>Number(x.replace(/[,%]/g,'')),t=r.tables[1],row=w=>t.find(x=>x[1]&&x[1].startsWith(w)).slice(2).map(n),[money,target,done]=['I & II','இலக்கு','அடைந்த'].map(row);
ok('the percentage can be worked out by hand',done.every((x,i)=>Math.abs(money[i]/1e7/target[i]*100-x)<0.0051)&&Math.abs(money[0]+money[1]-money[2])<0.001,[money,target,done]);}
ok('rows of each table have one width',r.widths.every(w=>w===1),r.widths);
ok('<, & and quotes kept in category name',r.tables[1].some(x=>x[1]===NAME&&x[4]==='46,200'));
ok('<, & and quotes kept in office and reference',r.text.includes('சார்பதிவாளர் அலுவலகம், '+SRO+'.')&&r.text.includes('எண். 12/2026 <&">'));
ok('signature lines are separate',same(r.text.filter(Boolean).slice(-2),['சார்பதிவாளர்,',SRO+', சென்னை']),r.text.slice(-3));
await p.fill('#targetPeriod','');const r2=await dl('#trGo','noperiod');ok('no period: says so',r2.f==='Target_Report.docx'&&r2.tables[0].some(x=>same(x,['Period','Not entered'])),r2.f);
ok('report on screen stays open',await p.isVisible('#targetReportView'));
await p.fill('#targetPeriod','01-10-2026 to 31-10-2026 (October 2026)');await p.click('#editTargetReportBtn');
await p.click('#viewSeptArchiveBtn');ok('no Word button beside the September archive',!await p.isVisible('#trGo'));await p.click('#closeSeptArchiveBtn');ok('Word button back after closing the archive',await p.isVisible('#trGo'));

// ---- Daily Feed report ----
await p.click('.subtab-btn[data-subtab="targetDailyFeedPanel"]');await p.selectOption('#dailyDaySelect','5');
const day=(body,row,v)=>p.locator(`#${body} tr`).nth(row).locator('input').fill(String(v));
await day('dayViewDocsBody',0,9);await day('dayViewDocsBody',3,4);await day('dayViewStampBody',0,1234567.5);await day('dayViewStampBody',13,250);await day('dayViewFeeBody',10,1800);
await p.selectOption('#dailyDaySelect','6');await day('dayViewStampBody',0,999);await p.selectOption('#dailyDaySelect','5');
const before2=await state();r=await dl('#dfGo','day5');ok('Daily Feed: making the report changes no entry',before2===await state());
ok('Daily Feed: file name and message carry the day',r.f==='Daily_Feed_Report_05-10-2026.docx'&&(await p.textContent('#dfMsg'))==='Report created: '+r.f,r.f);
ok('Daily Feed: day, office and period shown',same(r.tables[0].slice(1),[['Sub Registrar Office',SRO],['Period','01-10-2026 to 31-10-2026 (October 2026)'],['Day','05-10-2026']]),r.tables[0]);
const s=await p.evaluate(()=>['Docs','Stamp','Fee'].map(k=>[...document.querySelectorAll('#dayView'+k+'Body input')].map(i=>i.value)));
const plain=x=>x.replace(/,/g,'');
ok('Daily Feed: every figure matches the day on screen',same(r.tables.slice(1,4).map(t=>t.slice(1,-1).map(x=>plain(x[1]))),s),s);
const names=await p.evaluate(()=>[targetDocsRows,targetStampRows,targetFeeRows].map(a=>a.map(x=>x.label)));
ok('Daily Feed: every category is named, symbols kept',same(r.tables.slice(1,4).map(t=>t.slice(1,-1).map(x=>x[0])),names)&&names[2][10]===NAME);
ok('Daily Feed: day total matches the screen',r.tables[4][0][1]===await p.textContent('#dayViewTotal')&&r.tables[4][0][1]==='12,36,630.5',r.tables[4]);
ok('Daily Feed: rows of each table have one width',r.widths.every(w=>w===1)&&r.parts===6,r.widths);
await p.click('#dailyViewMonthBtn');ok('Daily Feed: no button in Month View, where no day is selected',!await p.isVisible('#dfGo'));
const m=await p.evaluate(()=>['Docs','Stamp','Fee'].map(k=>document.querySelectorAll('#daily'+k+'Body tr')[4].querySelector('.tbl-total').textContent));
ok('Daily Feed: section totals match Month View',same(r.tables.slice(1,4).map(t=>t[t.length-1][1]),m)&&same(m,['13','12,34,817.5','1,800']),m);
await p.locator('#dailyFeeBody tr').nth(4).locator('input').nth(0).fill('60');await p.click('#dailyViewDayBtn');r=await dl('#dfGo','day5b');ok('Daily Feed: a figure typed in Month View is in the report',r.tables[3][1][1]==='60'&&r.tables[4][0][1]==='12,36,690.5',r.tables[4]);
await p.selectOption('#dailyDaySelect','31');r=await dl('#dfGo','day31');ok('Daily Feed: last day, nothing entered',r.f==='Daily_Feed_Report_31-10-2026.docx'&&r.tables[4][0][1]==='0',r.tables[4]);
// Odd numbers: a report is refused, or it has none of these words.
const odd=async(btn,msg,name)=>{let saved=null;const seen=d=>{saved=d;};p.on('download',seen);await p.waitForTimeout(110); // Chromium drops downloads above 10 in a second
 await p.click(btn);const said=await p.textContent(msg),no=said.includes('a figure is too large or cannot be worked out');
 for(let i=0;!no&&!saved&&i<250;i++)await p.waitForTimeout(20);p.off('download',seen);const f=OUT+'target-report_odd.docx';if(saved)await saved.saveAs(f);
 const t=saved?JSON.stringify(read(f)):'';ok('odd input: '+name,saved?!/NaN|Infinity|∞|undefined/.test(t):no,[said,t.match(/.{0,40}(NaN|Infinity|∞|undefined)/)]);};
for(const v of ['1e300','-1e300','1.7e308','0.001','-5']){await day('dayViewStampBody',0,v);await day('dayViewStampBody',1,v);await odd('#dfGo','#dfMsg','Daily Feed '+v);}
await day('dayViewStampBody',0,0);await day('dayViewStampBody',1,0);
await p.locator('#dfCard').scrollIntoViewIfNeeded();await p.locator('#dfCard').screenshot({path:OUT+'target-report_dfcard.png'});
await p.click('.subtab-btn[data-subtab="targetDataPanel"]');for(const v of ['1.7e308','-5']){await p.evaluate(v=>{for(const r of targetStampRows.slice(0,2)){r.v1=Number(v);r.v2=Number(v);}},v);await odd('#trGo','#trMsg','Target Report '+v);}
await p.locator('#trCard').scrollIntoViewIfNeeded();await p.screenshot({path:OUT+'target-report_trcard.png'});
ok('no page errors',!errs.length,errs);if(bad)process.exitCode=1;await b.close();})().catch(e=>{console.error(e);process.exit(1)});
