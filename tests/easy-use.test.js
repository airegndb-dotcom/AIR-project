// Work without a mouse, work on a phone, the line about example figures, and names for screen readers.
const path=require('path'),SHEET='file://'+path.join(__dirname,'../dist/Lease_Calculation_Sheet.html');
const {chromium}=require('playwright');
let bad=0;const ok=(n,c,x)=>{if(!c)bad++;console.log((c?'PASS ':'FAIL ')+n+(c||x===undefined?'':'  '+JSON.stringify(x).slice(0,400)));};
const TABS=['docCheck','buildInsp','lease','stampSlab','heir','target','guideline','acts','calc'];
(async()=>{
 const b=await chromium.launch(),open=async w=>{const c=await b.newContext({viewport:{width:w,height:800}});await c.route(u=>u.protocol.startsWith('http'),r=>r.abort());const p=await c.newPage();require('./waits.js')(p);p.errs=[];p.on('pageerror',e=>p.errs.push(e.message));p.on('dialog',d=>d.accept());await p.goto(SHEET);return p;};
 const tab=(p,t)=>p.click(`.tab-btn[data-tab="${t}"]`),wait=p=>p.waitForTimeout(250);
 const note=(p,t)=>p.evaluate(t=>{const n=document.querySelector(`#${t} .exampleNote`);return n&&n.checkVisibility()?n.textContent.trim():'';},t);
 let p=await open(1366);

 // ---- keyboard ----
 await tab(p,'heir');const icon=p.locator('.gender-icon').first(),chain=p.locator('.chain-container').first();
 await icon.focus();
 for(const key of ['Enter','Space']){await p.keyboard.press(key);ok(`heir: ${key} opens`,await chain.isVisible()&&await icon.getAttribute('aria-expanded')==='true');
  await p.keyboard.press(key);ok(`heir: ${key} closes`,!await chain.isVisible()&&await icon.getAttribute('aria-expanded')==='false');}
 await icon.click();ok('heir: one click still does nothing',!await chain.isVisible());
 await icon.dblclick();ok('heir: a double click opens',await chain.isVisible());
 await chain.locator('.heirDiedCk').first().check();ok('heir: the name of the button says deceased',/deceased:/.test(await icon.getAttribute('aria-label')),await icon.getAttribute('aria-label'));
 await tab(p,'docCheck');const head=p.locator('#bnHead');
 for(const key of ['Enter','Space']){await head.focus();await p.keyboard.press(key);await wait(p);ok(`Boundary Details: ${key} opens`,await p.isVisible('#bnCard')&&await head.getAttribute('aria-expanded')==='true'&&await p.evaluate(()=>document.activeElement.id)==='bnN');
  await head.focus();await p.keyboard.press(key);await wait(p);ok(`Boundary Details: ${key} closes`,!await p.isVisible('#bnCard')&&await head.getAttribute('aria-expanded')==='false');}
 await head.dblclick();ok('Boundary Details: a double click opens',await p.isVisible('#bnCard'));
 await p.click('[data-dcsub=dcWorkPanel]');await p.locator('.dc-open').first().focus();await p.keyboard.press('Enter');ok('work list: Enter opens a row',await p.isVisible('#dcEditor'));
 await tab(p,'calc');await p.waitForFunction(()=>document.activeElement.id==='ccExpr'); // the tab puts the cursor there a moment after it opens
 await p.fill('#ccExpr','5');await p.press('#ccExpr','Enter');await p.locator('.cc-x').first().focus();await p.keyboard.press('Enter');ok('calculator: Enter removes a line',await p.waitForFunction(()=>!document.querySelector('.cc-x')).then(()=>true,()=>false));
 await tab(p,'lease');await p.focus('#goStampTab');await p.keyboard.press('Enter');ok('Enter goes to the stamp duty tab',await p.isVisible('#stampSlab'));
 ok('only the open tab is marked',await p.evaluate(()=>[...document.querySelectorAll('[aria-current]')].map(x=>x.dataset.tab).join())==='stampSlab');
 await tab(p,'lease');await p.focus('#inStartDate');await p.keyboard.press('Shift+Tab');await p.keyboard.press('Tab');
 ok('the field in use has a clear edge',await p.evaluate(()=>{const s=getComputedStyle(document.activeElement);return document.activeElement.id==='inStartDate'&&s.outlineStyle==='solid'&&parseFloat(s.outlineWidth)>=2;}));

 // ---- example figures ----
 p=await open(1366);await tab(p,'lease');
 ok('lease: the line is there at the start',/example figures.*Lease Extent, Monthly Rent, Maintenance Rate/.test(await note(p,'lease')),await note(p,'lease'));
 await tab(p,'stampSlab');ok('stamp duty: the line is there',/example/.test(await note(p,'stampSlab')));
 await tab(p,'lease');await p.fill('#inLeaseExtent','900');await p.fill('#inMonthlyRent','25000');await wait(p);
 ok('lease: it stays while one figure is left',/Not changed yet: Maintenance Rate\./.test(await note(p,'lease')),await note(p,'lease'));
 await p.fill('#inMaintRate','2');await wait(p);ok('lease: it goes when none is left',await note(p,'lease')==='');
 await p.waitForTimeout(600);await p.reload();await tab(p,'lease');await wait(p);ok('lease: it stays away after opening the sheet again',await note(p,'lease')==='',await note(p,'lease'));
 await p.click('#btnReset');await wait(p);ok('lease: it is back with the original values',/example/.test(await note(p,'lease')));
 await p.fill('#inLeaseExtent','900');await p.fill('#inMonthlyRent','25000');await p.selectOption('#inMaintMode','fixed');await wait(p);ok('lease: a rate that is not used does not count',await note(p,'lease')==='');
 await tab(p,'heir');ok('heir: the line names what is left',/Purchaser's Name, Husband, Son 1, Son 2, Daughter 1/.test(await note(p,'heir')),await note(p,'heir'));
 await p.fill('#heirPurchaserName','Test Person');await p.selectOption('#heirWife','No');await p.fill('#heirSons','0');await wait(p);ok('heir: it stays for the deceased daughter',/yet: Daughter 1\./.test(await note(p,'heir')),await note(p,'heir'));
 await p.fill('#heirDaughters','0');await wait(p);ok('heir: it goes when no example is left',await note(p,'heir')==='',await note(p,'heir'));

 // ---- phone ----
 for(const w of [390,320]){
  p=await open(w);
  for(const t of TABS){
   await p.evaluate(t=>{document.querySelector('nav.tabs').scrollLeft=0;document.querySelector(`.tab-btn[data-tab="${t}"]`).click();},t); // without the scrolling that a test click does
   if(t==='buildInsp')await p.waitForTimeout(1300);await wait(p);
   const wide=await p.evaluate(()=>document.documentElement.scrollWidth-innerWidth);ok(`${t} fits ${w} px`,wide<=0,wide);
   ok(`${t}: its tab is in sight at ${w} px`,await p.evaluate(()=>{const a=document.querySelector('.tab-btn.active').getBoundingClientRect();return a.left>=-1&&a.right<=innerWidth+1;}));
   if(t==='buildInsp'){const f=p.frames()[1],in2=await f.evaluate(()=>document.documentElement.scrollWidth-innerWidth);ok(`the inspection form fits ${w} px`,in2<=0,in2);}
  }
 }

 // ---- names and size of letters, in every tab ----
 p=await open(1366);const look=()=>{const nameless=[],small=new Set();
  for(const e of document.querySelectorAll('input:not([type=hidden]):not([type=file]),select,textarea'))if(!e.labels.length&&!e.getAttribute('aria-label'))nameless.push(e.id||e.outerHTML.slice(0,80));
  const T=document.createTreeWalker(document.body,4);while(T.nextNode()){const e=T.currentNode.parentElement;if(T.currentNode.data.trim()&&e.checkVisibility()&&parseFloat(getComputedStyle(e).fontSize)<11)small.add(e.className||e.tagName);}
  return {nameless:nameless.slice(0,5),small:[...small]};};
 const CLICK={docCheck:['[data-dcsub=dcSavedPanel]','[data-dcsub=dcWorkPanel]','[data-dcsub=dcTokenPanel]'],target:['.subtab-btn >> nth=1','#dailyViewMonthBtn']};
 for(const t of TABS){await tab(p,t);if(t==='buildInsp')await p.waitForTimeout(1300);
  for(const c of ['',...(CLICK[t]||[])]){if(c)await p.click(c);await wait(p);const r=await p.evaluate(look);ok(`${t} ${c}: every field has a name`,!r.nameless.length,r.nameless);ok(`${t} ${c}: nothing under 11 px`,!r.small.length,r.small);}}
 const r=await p.frames()[1].evaluate(look);ok('inspection: every field has a name',!r.nameless.length,r.nameless);
 await tab(p,'target');await p.click('.subtab-btn >> nth=0');await wait(p);
 const cell=await p.locator('#targetStampBody tr').first().locator('input').nth(1).getAttribute('aria-label');ok('a target cell is named by row and column',/ஆவணங்கள் மூலம், சென்ற மாதம் முடிய/.test(cell),cell);
 const called=s=>p.locator(s).first().getAttribute('aria-label');
 await tab(p,'calc');await wait(p);ok('the box of the calculator says what it is for',await called('#ccExpr')==='Amount or sum',await called('#ccExpr'));
 await p.evaluate(()=>{const x=document.createElement('input');x.id='tryName';x.placeholder='0';document.querySelector('#calc .cc-box').append(x);});await wait(p);ok('an example figure is no name',await called('#tryName')!=='0',await called('#tryName'));
 for(const [id,seen] of [['fsDec','A-'],['fsRes','A'],['fsInc','A+']])ok(`the name of ${seen} has its text`,(await called('#'+id)).startsWith(seen+' ')&&await p.textContent('#'+id)===seen,await called('#'+id));
 await tab(p,'heir');await p.selectOption('#heirQ2','Detailed');await wait(p);
 const heirs=await p.locator('.flow-child').evaluateAll(all=>all.map(x=>[x.querySelector('.heirNameInput').getAttribute('aria-label'),x.querySelector('.gender-icon').getAttribute('aria-label').split(',')[0]]));
 ok('every heir name box is named after its heir',heirs.length>2&&heirs.every(([box,button])=>box==='Name of '+button)&&new Set(heirs.map(String)).size===heirs.length,heirs);

 // ---- one style of heading, and the message of New Entry ----
 const style=e=>{const c=getComputedStyle(e);return [c.fontSize,c.fontWeight,c.textTransform].join();},heads=new Set();
 for(const t of TABS){await tab(p,t);if(t==='buildInsp'){await p.waitForTimeout(1300);heads.add(await p.frames()[1].locator('h2:visible').first().evaluate(style));}
  for(const s of await p.locator('.card h2:visible,.cc-box h2:visible').evaluateAll((all,f)=>all.map(eval('('+f+')')),String(style)))heads.add(s);}
 ok('headings look the same in all tabs',heads.size===1&&/none/.test([...heads][0]),[...heads]);
 await tab(p,'docCheck');await p.click('[data-dcsub=dcSavedPanel]');ok('no saved entries: it says what to do',/No saved entries yet. Open New Entry, paste the details and press Save entry\./.test(await p.textContent('#seBody')));
 await p.click('[data-dcsub=dcPattaPanel]');await p.click('#pvSave');await wait(p);
 const say=()=>p.evaluate(()=>{const e=document.getElementById('pvStatus'),above=e.previousElementSibling.hidden?e.previousElementSibling.previousElementSibling:e.previousElementSibling;return {text:e.textContent,red:getComputedStyle(e).color==='rgb(178, 59, 59)',gap:Math.round(e.getBoundingClientRect().top-above.getBoundingClientRect().bottom)};});
 const refused=await say();ok('a refused entry is said in red, with space above',/^Nothing to save/.test(refused.text)&&refused.red&&refused.gap>=8,refused);
 await p.evaluate(()=>{document.getElementById('pvStatus').textContent='Property details added.';});await wait(p);const fine=await say();ok('and the next message is not red',!fine.red,fine);

 // ---- the largest letters on a phone ----
 {const p=await open(360);await tab(p,'heir');await p.fill('#heirPurchaserName','Test Person');
  for(let i=0;i<8;i++)await p.click('#fsInc');
  for(const t of TABS){await p.evaluate(t=>document.querySelector(`.tab-btn[data-tab="${t}"]`).click(),t);if(t==='buildInsp')await p.waitForTimeout(1300);await wait(p);
   const wide=await p.evaluate(()=>[document.documentElement.scrollWidth-innerWidth,[...document.querySelectorAll('.tabpanel.active *')].filter(e=>e.checkVisibility()&&e.getBoundingClientRect().right>innerWidth+1&&!e.closest('.tablewrap,nav,#heirLawOut,.flow-tree,.dc-tw')).slice(0,4).map(e=>e.id||e.className||e.tagName)]);ok(`${t} fits 360 px with the largest letters`,wide[0]<=0,wide);}
  await tab(p,'heir');ok('the table of all heirs moves sideways by itself',await p.locator('#heirFinalView table').evaluate(e=>getComputedStyle(e.parentElement).overflowX)==='auto');await p.context().close();}

 // ---- each message says what to do next ----
 {const p=await open(1366),text=s=>p.textContent(s),said=[];let answer='';p.removeAllListeners('dialog');p.on('dialog',d=>{answer=d.message();d.accept().catch(()=>{});});
  const next=async(name,s,words)=>{const x=typeof s==='string'&&s[0]==='#'?await text(s):s;said.push(x);ok(`${name}: it says what to do`,x.includes(words),x);};
  await tab(p,'lease');await p.fill('#inStartDate','2026-04-01');await p.fill('#inEndDate','2020-01-01');await wait(p);await next('dates the wrong way round','#leaseDateNote',' Correct the date.');
  await p.fill('#inStartDate','');await wait(p);await next('one date missing','#leaseDateNote',' Enter the date.');
  await p.fill('#inEndDate','');await wait(p);await next('no dates','#leaseDateNote',' Enter both dates.');
  await p.fill('#inMonthlyRent','1.00.000');await p.press('#inMonthlyRent','Tab');await wait(p);await next('an amount that cannot be read','#lease .numLine','Correct the marked boxes.');
  await tab(p,'guideline');await p.fill('#gvStreetSearch','zzzz');await wait(p);await next('guideline search','#gvResultCount','Nothing found. Check the spelling or choose All Areas.');
  await tab(p,'acts');await p.fill('#actSearch','zzzz');await next('search in the Act','#actInfo','Check the spelling, use fewer words or press Show all.');
  await p.fill('#actPg','999');await p.press('#actPg','Enter');await wait(p);await next('page of the Act','#actInfo','Enter a page from 1 to');
  await p.fill('#actSec','999');await p.press('#actSec','Enter');await wait(p);await next('section of the Act','#actInfo','Check the number or use the search box.');
  await tab(p,'docCheck');await p.click('[data-dcsub=dcTokenPanel]');await p.fill('#tkPaste','nothing here');await p.click('#tkAdd');await next('no token found','#tkMsg','looks like TP/61/2026');
  ok('nothing to print: the buttons are off',await p.isDisabled('#tkRepPrint')&&await p.isDisabled('#tkRepCsv'));
  await p.click('[data-dcsub=dcWorkPanel]');await p.fill('#dcWorkPanel input[type=search]','zzzz');await wait(p);await next('search in the work list','#dcWorkPanel tbody','Check the spelling or change the filters above.');
  await p.click('[data-dcsub=dcPattaPanel]');await p.click('#pvSave');await next('nothing to save','#pvStatus','Paste the details first.');
  await tab(p,'heir');await p.evaluate(()=>{const W=window.__wordReport;W.save=()=>{throw new TypeError('x is not a function');};});
  await tab(p,'target');await p.click('.subtab-btn >> nth=0');await p.click('#trGo');await next('a report that fails','#trMsg','could not be created. Try again. If it happens again, tell your administrator.');
  await p.locator('input[type=file][accept*=json]').first().setInputFiles({name:'x.json',mimeType:'application/json',buffer:Buffer.from('{}')});await wait(p);await wait(p);await next('a file that is no backup',answer,'Choose another backup file.');
  ok('no message shows the words of the program',!said.some(x=>/is not a function|undefined|NaN/.test(x)),said);
  await tab(p,'buildInsp');await p.waitForTimeout(1300);const f=p.frames()[1];
  await f.fill('#f_date','2030-01-01');await wait(p);await next('building rates out of date',await f.textContent('#rateNote'),'Check the date. If it is right, ask your administrator, or whoever gave you this sheet, for the new rates');
  ok('main part and headings of tables are named',await f.evaluate(()=>!!document.querySelector('[role=main]'))&&await p.evaluate(()=>document.querySelectorAll('[role=main]').length===1&&![...document.querySelectorAll('th')].some(e=>!e.textContent.trim()))&&await f.evaluate(()=>![...document.querySelectorAll('th')].some(e=>!e.textContent.trim())));
  await p.context().close();}

 // ---- the calculator, and less motion ----
 {const p=await open(1366);await tab(p,'calc');await p.waitForFunction(()=>document.activeElement.id==='ccExpr');
  const box=()=>p.evaluate(()=>{const e=document.getElementById('ccExpr'),r=document.getElementById('ccRes');return [e.getAttribute('aria-invalid'),e.getAttribute('aria-describedby'),r.getAttribute('role'),r.textContent];});
  await p.fill('#ccExpr','12..5');let s=await box();ok('calculator: nothing is called wrong while someone types',s[0]===null&&!/Write it/.test(s[3]),s);await p.waitForTimeout(800);s=await box();ok('calculator: an amount that cannot be read is marked and explained',s[0]==='true'&&s[1]==='ccRes'&&s[2]==='status'&&/Write it like 100000/.test(s[3]),s);
  await p.fill('#ccExpr','12..6');await p.press('#ccExpr','Enter');s=await box();ok('and at once after Enter',s[0]==='true'&&/Check the amount\. Write it like/.test(s[3]),s);
  await p.fill('#ccExpr','125');s=await box();ok('and the mark goes',s[0]===null&&s[1]===null&&/125/.test(s[3]),s);
  ok('the message of the Act is read out',await p.getAttribute('#actInfo','role')==='status');
  await tab(p,'acts');ok('Go to Section shows all of its example',await p.evaluate(()=>{const e=document.getElementById('actSec');e.value=e.placeholder;const fits=e.scrollWidth<=e.clientWidth;e.value='';return fits;}));
  await tab(p,'stampSlab');ok('space above the note below the table',await p.evaluate(()=>[...document.querySelectorAll('#stampSlab .tablewrap + .note')].every(n=>n.getBoundingClientRect().top-n.previousElementSibling.getBoundingClientRect().bottom>=12)));
  await tab(p,'heir');ok('the Total rows have a line below',await p.evaluate(()=>['#heirFinalView','#heirLawOut'].every(s=>{const c=document.querySelector(s+' tfoot td');return c&&getComputedStyle(c).borderBottomStyle==='solid';})));
  await p.emulateMedia({reducedMotion:'reduce'});ok('no change of colour is slowed down with reduced motion',await p.evaluate(()=>getComputedStyle(document.querySelector('.tab-btn')).transitionProperty==='none'));
  await p.context().close();}


 // ---- the main part, hidden headings, two tables of one tab, gliding, and large letters on a phone ----
 {let p=await open(1366);await tab(p,'buildInsp');await p.waitForTimeout(1300);const f=p.frames()[1];
  const part=()=>{const m=document.querySelector('[role=main]');return [document.querySelectorAll('[role=main]').length,!!m.querySelector('header,nav.tabs:not([role])'),[...document.querySelectorAll('.tabpanel,.tabpane')].every(x=>m.contains(x))];};
  for(const [name,at] of [['sheet',p],['inspection',f]]){const s=await at.evaluate(part);ok(`${name}: the main part starts below the header and holds every tab`,s.join()==='1,false,true',s);}
  const hid=await p.evaluate(()=>{const h=document.querySelector('#paymentsBody').closest('table').tHead.querySelector('.sr');return [h.textContent,getComputedStyle(h).position,h.getBoundingClientRect().width];});ok('the heading above the Remove buttons is there for screen readers only',hid[0]==='Remove'&&hid[1]==='absolute'&&hid[2]<=1,hid);
  await p.emulateMedia({media:'print'});ok('and not on paper',await p.evaluate(()=>getComputedStyle(document.querySelector('.sr')).display)==='none');await p.emulateMedia({media:'screen'});
  await p.evaluate(()=>{const seen=[];Element.prototype.scrollIntoView=function(o){seen.push(o&&o.behavior);};window.seen=seen;});
  for(const [motion,want] of [['no-preference','smooth'],['reduce','auto']]){await p.emulateMedia({reducedMotion:motion});await p.evaluate(()=>{seen.length=0;});
   await tab(p,'docCheck');await p.click('[data-dcsub=dcWorkPanel]');await p.locator('.dc-open').first().click();
   const s=await p.evaluate(()=>seen.filter(Boolean));ok(`motion ${motion}: the page goes there ${want}`,s.length>=1&&s.every(x=>x===want),s);}
  ok('no place glides without asking',!/behavior:\s*['"]smooth/.test(require('fs').readFileSync(path.join(__dirname,'../src/sheet.html'),'utf8')+require('fs').readFileSync(path.join(__dirname,'../src/building-inspection.html'),'utf8')));
  await p.context().close();

  p=await open(360);await tab(p,'target');await p.waitForTimeout(400);
  let names=await p.evaluate(()=>[...document.querySelectorAll('#targetDataPanel .tablewrap')].map(x=>x.getAttribute('aria-label')).filter(Boolean));
  ok('the tables of the Target tab have different names',names.length>1&&new Set(names).size===names.length,names);
  for(let i=0;i<6;i++)await p.click('#fsInc');
  const pairs=async list=>p.evaluate(list=>{const r=list.map(s=>document.querySelector(s).getBoundingClientRect());return [Math.abs(r[0].top-r[1].top)<r[0].height/2&&r[1].left>=r[0].right&&r[1].right<=innerWidth,...r.map(x=>[x.left,x.right,x.top])];},list);
  for(const [go,list] of [[async()=>{},['#svClear','#svDown']],[()=>p.click('[data-tab=docCheck]'),['#pvShow','#pvSave']],[()=>p.click('#dcTokenBtn'),['#tkAll','#tkCopy']],[()=>tab(p,'target'),['#generateTargetReportBtn','#viewSeptArchiveBtn']]]){await go();const s=await pairs(list);ok(`largest letters on a phone: ${list.join(' and ')} stand beside each other`,s[0]===true,s);}
  await p.context().close();}

 ok('no page errors',!p.errs.length,p.errs);
 if(bad)process.exitCode=1;await b.close();
})().catch(e=>{console.log('FAIL '+e.message);process.exit(1);});
