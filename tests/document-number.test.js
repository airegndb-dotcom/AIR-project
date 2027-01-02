// The document number of Building Inspection: what is typed is kept as it was meant, or refused.
const path=require('path'),SHEET='file://'+path.join(__dirname,'../dist/Lease_Calculation_Sheet.html');
const {chromium}=require('playwright');
let bad=0;const ok=(n,c,x)=>{if(!c)bad++;console.log((c?'PASS ':'FAIL ')+n+(c||x===undefined?'':'  '+JSON.stringify(x).slice(0,400)));};
(async()=>{
 const b=await chromium.launch(),c=await b.newContext({viewport:{width:1366,height:900}});await c.route(u=>u.protocol.startsWith('http'),r=>r.abort());
 const p=await c.newPage();require('./waits.js')(p);p.on('dialog',d=>/^Printed/.test(d.message())?d.dismiss():d.accept());
 const open=async()=>{await p.goto(SHEET);await p.click('[data-tab=buildInsp]');await p.waitForFunction(()=>{const w=document.getElementById('biFrame').contentWindow;return w&&w.__biSave&&w.document.readyState==='complete';});const f=p.frames()[1];await f.evaluate(()=>{window.print=()=>{window.printed=(window.printed||0)+1;};});return f;};
 let f=await open();
 const type=async t=>{await f.focus('#f_doc');await f.fill('#f_doc','');await f.type('#f_doc',t);await f.press('#f_doc','Tab');};
 const box=()=>f.evaluate(()=>{const e=document.getElementById('f_doc');return {shown:e.value,full:docFull(),note:document.getElementById('docNote').textContent,invalid:e.getAttribute('aria-invalid')};});
 await f.fill('#f_date','2027-01-15');

 for(const [typed,full] of [['422','422/2027'],['422/2026','422/2026'],['422 / 2026','422/2026'],['422-2026','422/2026'],['Doc 422/2026','422/2026'],['Document No. 422/2026','422/2026'],['Doc 422','422/2027'],[' 0422 ','0422/2027']]){
  await type(typed);const s=await box();ok(`“${typed}” is ${full}`,s.full===full&&s.shown===full&&!s.note&&!s.invalid,s);}
 for(const typed of ['422/26','422/2026/1','R/Villivakkam/BOOK 1/422/2026','4a22','422, 423','422.5','-422','422/3026']){
  await type(typed);const s=await box();
  ok(`“${typed}” is refused at the box and stays as typed`,!s.full&&s.shown===typed&&s.invalid==='true'&&/This is not a document number\. Enter the number alone, like 422, or with its year, like 422\/2026\./.test(s.note),s);
  await f.click('#saveBtn');
  ok('and nothing is saved',await f.evaluate(()=>entries.length===0&&!window.printed&&document.activeElement.id==='f_doc'&&/^Nothing was saved\./.test(document.getElementById('docNote').textContent)),await box());}
 await f.fill('#f_doc','42');ok('the message goes while it is corrected',!(await box()).note);
 ok('a hint stands at the box',await f.evaluate(()=>{const h=document.getElementById('docHint');return h.checkVisibility()&&/422\/2026/.test(h.textContent)&&document.getElementById('f_doc').getAttribute('aria-describedby')==='docHint';}));

 await type('422/2026');await f.fill('#f_date','2028-03-01');ok('a typed year stays when the date changes',(await box()).full==='422/2026'&&(await box()).shown==='422/2026',await box());
 await type('422');await f.fill('#f_date','2025-09-01');ok('without one the year follows the date',(await box()).full==='422/2025',await box());

 await f.fill('#f_date','2027-01-15');await f.fill('#items [data-f=area]','500');await type('77/2026');await f.click('#saveBtn');
 ok('it is saved with the typed year',await f.evaluate(()=>entries[0].docFull)==='77/2026',await f.evaluate(()=>entries[0]));
 await p.waitForTimeout(700);ok('the saved form is not called unfinished',!await f.evaluate(()=>window.__biBusy()));
 f=await open();await p.waitForTimeout(300);ok('the year is there after opening the sheet again',(await box()).full==='77/2026',await box());
 await f.evaluate(()=>{doReset();});await f.click('.tab[data-tab=entries]');await f.click('#entries [data-open="0"]');ok('and after opening the entry',(await box()).full==='77/2026',await box());
 await f.evaluate(()=>{const e={...entries[0],docFull:'88/2027',doc:'88'};delete e.year;entries.unshift(e);persist();renderEntries();});
 await f.click('.tab[data-tab=entries]');await f.click('#entries [data-open="0"]');ok('an entry from before this still opens',(await box()).full==='88/2027',await box());
 await type('42/2');await p.waitForTimeout(700);f=await open();await p.waitForTimeout(300);ok('a number that is not finished is not lost',(await box()).shown==='42/2',await box());

 await p.click('[data-tab=acts]');await p.fill('#actPg','3/12');await p.press('#actPg','Enter');await p.waitForTimeout(150);ok('a page that is no number is not taken for page 3',/Page 3\/12 not found\. Enter a page from 1/.test(await p.textContent('#acts')));
 if(bad)process.exitCode=1;await b.close();
})().catch(e=>{console.log('FAIL '+e.message);process.exit(1);});
