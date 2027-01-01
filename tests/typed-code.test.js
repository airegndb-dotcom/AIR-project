// What somebody types is only ever text: not code in the page, and not a formula in a CSV file.
// Google Translate can read the whole page, so it is loaded only after a yes, each time the page is opened.
const path=require('path'),{chromium}=require('playwright'),fs=require('fs');
const SHEET='file://'+path.join(__dirname,'../dist/Lease_Calculation_Sheet.html');
let bad=0;const ok=(n,c,x)=>{if(!c)bad++;console.log((c?'PASS ':'FAIL ')+n+(c?'':' '+JSON.stringify(x)));};
const CODE='"><img src=x onerror="window.__ran=1;parent.__ran=1">';
(async()=>{
 const b=await chromium.launch(),context=await b.newContext({acceptDownloads:true}),p=await context.newPage();require('./waits.js')(p);
 const errors=[];p.on('pageerror',e=>errors.push(e.message));p.on('dialog',d=>d.accept());
 await p.goto(SHEET);
 const tab=t=>p.click(`.tab-btn[data-tab="${t}"]`);

 // ---- The Legal Heir tab, with a family in which everybody has a name and somebody died ----
 await tab('heir');
 await p.selectOption('#heirQ2','Detailed');await p.selectOption('#heirQ3','Yes');
 for(const id of ['#heirWife','#heirMother','#heirFather'])await p.selectOption(id,'Yes');
 await p.fill('#heirPurchaserName','Purchaser'+CODE);await p.fill('#heirSons','2');await p.fill('#heirDaughters','1');
 await p.evaluate(c=>{sonHeirs[0].chain=[Object.assign(newGen(),{died:true,dateOfDeath:'2020'+c,heirs:{...newGen().heirs,sons:1}}),Object.assign(newGen(),{died:true,name:'Later'+c,dateOfDeath:'2021'+c}),newGen()];updateHeirFlow();},CODE);
 for(const x of await p.$$('.heirNameInput'))await x.fill('Heir'+CODE);
 await p.evaluate(()=>updateHeirFlow());await p.waitForTimeout(300);
 const view=await p.textContent('#heirFinalView');
 ok('names in the final view of the heirs are shown as typed',view.split('Heir'+CODE).length===7&&view.includes('Purchaser'+CODE)&&view.includes('Later'+CODE),view);
 ok('and in the guidance',(await p.textContent('#heirFlowResult')).includes('Purchaser'+CODE));
 ok('no name became part of the page',await p.locator('img[src=x]').count()===0&&!await p.evaluate(()=>window.__ran));

 // ---- Every other box ----
 const everywhere=frame=>frame.evaluate(code=>{
  for(const x of document.querySelectorAll('input:not([type]),input[type=text],input[type=search],textarea')){
   if(x.readOnly||x.disabled||!x.offsetParent)continue;
   x.value='Typed'+code;for(const e of ['input','change'])x.dispatchEvent(new Event(e,{bubbles:true}));
  }
 },CODE);
 for(const t of ['docCheck','lease','heir','target','calc','buildInsp']){
  await tab(t);if(t==='buildInsp')await p.waitForTimeout(1200);if(t==='docCheck')await p.evaluate(()=>document.getElementById('dcAdd').click());
  for(const s of await p.$$(`#${t} .dc-sub-btn, #${t} .subtab-btn`))if(await s.isVisible()){await s.click();await everywhere(p.mainFrame());}
  await everywhere(p.mainFrame());
  if(t==='buildInsp')for(const f of p.frames().slice(1))await everywhere(f);
  await p.waitForTimeout(200);
  const made=(await Promise.all(p.frames().map(f=>f.locator('img[src=x]').count()))).reduce((a,n)=>a+n,0);
  ok('code typed in every box stays text: '+t,made===0&&!await p.evaluate(()=>window.__ran),made);
 }

 // ---- CSV files ----
 const q=await context.newPage();require('./waits.js')(q);q.on('pageerror',e=>errors.push(e.message));q.on('dialog',d=>d.accept());
 await q.goto(SHEET);
 const csv=async id=>{const [d]=await Promise.all([q.waitForEvent('download'),q.evaluate(i=>document.getElementById(i).click(),id)]);return fs.readFileSync(await d.path(),'utf8');};
 const odd={tp:'=1+1',nature:'+A1',pr:'-A1',village:'@A1',street:'\tA1',street2:'\rA1',ts:'-5.5',sno:'+919800000000',extent:'1,200',built:'=A1,"x"',floor:'-',ref:'a=b',regno:'',refusal:'x\ry',statusOv:'Pending',remark:'=1\n2'};
 await q.evaluate(r=>{__dcRows().splice(0,99,r);__dcRefresh();},odd);
 const list=await csv('dcCsv');
 ok('work list: no cell is a formula, numbers stay',list.split('\r\n').slice(1).join('\r\n')===`'=1+1,'+A1,'-A1,'@A1,'\tA1,"'\rA1",-5.5,+919800000000,"1,200","'=A1,""x""",-,a=b,,"x\ry",Pending,"'=1\n2"`,list);
 await q.evaluate(()=>{localStorage.todayTokens=JSON.stringify([{tp:'=1+1',nature:'@A1',status:'',date:'01/01/2026',remark:'+A1',added:'2026-01-01'}]);
  localStorage.villivakkamSavedEntries=JSON.stringify([{tp:'=1+1',nature:'@A1',time:'x',patta:[],docs:[],parties:[]}]);});
 await q.reload();await q.evaluate(()=>document.getElementById('tkAll').click());
 const tokens=await csv('tkRepCsv');ok('token report too',/,'=1\+1,'@A1,'\+A1$/.test(tokens),tokens);
 await context.grantPermissions(['clipboard-read','clipboard-write']);await q.evaluate(()=>document.getElementById('tkCopy').click());await q.waitForTimeout(200);
 const copied=await q.evaluate(()=>navigator.clipboard.readText());ok('and the copied token list',copied==="1\t'=1+1\t'@A1\t\t01/01/2026",copied);
 const saved=await csv('seCsv');ok('saved entries too',/\n1,'=1\+1,'@A1,x,/.test(saved),saved);

 // ---- Google Translate ----
 const asked=[];await context.route(/google/,r=>{asked.push(r.request().url());return r.fulfill({contentType:'text/javascript',body:'window.googleHere=true'});});
 for(const time of ['first','second']){
  asked.length=0;await q.goto(SHEET);await q.click('#trBtn');
  ok(`translate asks, with Cancel chosen: ${time} time`,/read everything on this page/.test(await q.textContent('#gtAsk'))&&await q.evaluate(()=>document.activeElement.id)==='gtNo');
  await q.keyboard.press('Enter');
  ok('Cancel loads nothing',await q.isHidden('#gtWrap')&&!asked.length&&await q.locator('script[src]').count()===0,asked);
  await q.click('#trBtn');await q.keyboard.press('Escape');ok('nor does Escape',await q.isHidden('#gtWrap')&&!asked.length,asked);
  await q.click('#trBtn');await q.click('#gtYes');await q.waitForFunction(()=>window.googleHere);
  ok('only a yes loads it',asked.length===1&&await q.isHidden('#gtAsk'),asked);
  await q.click('#trBtn');await q.click('#trBtn');ok('and it is not asked again on this page',await q.isHidden('#gtAsk')&&asked.length===1);
 }
 ok('no page errors',!errors.length,errors);
 if(bad)process.exitCode=1;await b.close();
})().catch(e=>{console.error(e);process.exit(1);});
