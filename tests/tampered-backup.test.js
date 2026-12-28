const path=require('path'),SHEET='file://'+path.join(__dirname,'../dist/Lease_Calculation_Sheet.html'),OUT=path.join(__dirname,'../dist/test-output')+path.sep;
const {chromium}=require('playwright'),fs=require('fs');
const U=()=>SHEET;
let bad=0;const ok=(n,c,x)=>{if(!c)bad++;console.log((c?'PASS ':'FAIL ')+n+(c||x===undefined?'':'  '+JSON.stringify(x).slice(0,300)));};
const tab=(p,t)=>p.click(`.tab-btn[data-tab="${t}"]`);
const W=p=>p.waitForTimeout(550);
async function mk(b){const c=await b.newContext({acceptDownloads:true,viewport:{width:1300,height:900}});const p=await c.newPage();p.setDefaultTimeout(6000);p.errs=[];p.dlg=[];p.net=[];
 p.on('pageerror',e=>p.errs.push(e.message));p.on('request',r=>{if(/^http/.test(r.url())&&!/^https:\/\/fonts\.(googleapis|gstatic)\.com\//.test(r.url()))p.net.push(r.url())});p.accept=true;
 p.on('dialog',d=>{p.dlg.push(d.message());p.accept?d.accept():d.dismiss()});return p;}
const figs=p=>p.evaluate(()=>['rentYearsBody','chargesBody','paymentsBody','summaryBody','stampSummaryBody','statGrandTotal','statTotalPayable2','slabOut'].map(i=>document.getElementById(i).innerText));
const state=async p=>{const o=await p.evaluate(()=>{const v=i=>document.getElementById(i).value,t=i=>document.getElementById(i).innerText;return {
 rent:v('inMonthlyRent'),start:v('inStartDate'),lessor:v('lrLessor'),pay:JSON.stringify(payments),total:t('statTotalPayable2'),
 heir:JSON.stringify([sonHeirs,daughterHeirs,heirNames,wifeChain]),heirF:[v('heirQ1'),v('heirSons'),v('heirPropVal'),v('heirPurchaserName')].join('|'),heirGrid:document.querySelectorAll('.flow-child').length,
 tgt:JSON.stringify([targetDocsRows,targetStampRows,targetFeeRows,targetRefRows,dailyDocs,dailyStamp,dailyFee,targetPeriodLocked]),grand:t('targetGrandBody')||document.getElementById('targetGrandBody').textContent,period:v('targetPeriod'),
 work:JSON.stringify(__dcRows()),stats:document.getElementById('dcStats').textContent,
 tp:v('pvTp'),nat:v('pvNature'),paste:v('pvPaste'),bn:v('bnN'),remark:v('rmText'),pt:JSON.stringify(__ptGet()),wt:JSON.stringify(__wtGet()),fee:JSON.stringify(__feGet()),
 calc:JSON.stringify(__ccGet()),calcTxt:document.getElementById('ccHist').textContent,tok:localStorage.todayTokens,ent:localStorage.villivakkamSavedEntries,bi:localStorage['building-inspection-entries']}});return o;};
const biForm=async p=>{await tab(p,'buildInsp');await p.waitForFunction(()=>{const w=document.getElementById('biFrame').contentWindow;return w&&w.__biSave&&w.document.readyState==='complete';});await p.waitForTimeout(1200);const f=p.frames()[1];return f.evaluate(()=>JSON.stringify([docRaw,$('#f_village').value,$('#f_street').value,$('#f_street').dataset.cls||'',$('#f_gv').value,$('#f_extent').value,$('#f_nature').value,$('#f_share').checked,rows.map(({id,...r})=>r),document.querySelector('#items').innerText,summary().total]));};
(async()=>{
 const b=await chromium.launch();
 // tokens saved by an earlier version
 let p=await mk(b);await p.goto(U());
 await p.evaluate(()=>{localStorage.todayTokens=JSON.stringify([{tp:'TP/1/2026',nature:'Sale',status:'',date:'',remark:'old',added:'2026-01-01'}])});
 await p.goto(U());ok('existing tokens are kept',(await p.textContent('#dcTokenBtn')).includes('(1)'));
 await p.click('body');await W(p);ok('untouched sheet stores nothing new',(await p.evaluate(()=>Object.keys(localStorage).filter(k=>k.startsWith('sheetSave')).length))===0,await p.evaluate(()=>Object.keys(localStorage)));
 const pristine=await state(p);
 // new entry draft
 const sub=t=>p.click(`.dc-sub-btn[data-dcsub="${t}"]`);
 await sub('dcPattaPanel');
 await p.fill('#pvTp','TP/999/2026');await p.selectOption('#pvNature',{index:2});
 await p.evaluate(()=>{__ptSet([['1','Test <b>Person</b>','40','Male','Individual','000']]);__wtSet([['1','Witness A','50','M','x','y','z','w']]);document.getElementById('rmText').value='remark "x"';document.getElementById('bnCard').hidden=false;});
 await p.fill('#bnN','North Rd');await p.fill('#feVal','500000');await p.dispatchEvent('#rmText','input');
 // work list
 await p.click('.dc-sub-btn >> text=/Work List/');await p.click('#dcAdd');await p.fill('#dcEditor [data-f="tp"]','TP/NEW/2026');await p.fill('#dcEditor [data-f="nature"]','Zzz nature');
 // lease
 await tab(p,'lease');await p.fill('#inMonthlyRent','54321');await p.fill('#inStartDate','2026-04-01');await p.fill('#inEndDate','2029-03-31');await p.fill('#lrLessor','ராமன் & "Sons" <x>');
 await p.selectOption('#inPaymentType','Security Deposit');await p.fill('#inPaymentAmount','100000');await p.click('#btnAddPayment');
 // heir
 await tab(p,'heir');await p.evaluate(()=>{document.querySelectorAll('.gender-icon')[0].dispatchEvent(new MouseEvent('dblclick',{bubbles:true}))});
 await p.fill('#heirPropVal','777000');await p.fill('#heirSons','5');await p.fill('#heirPurchaserName','Purchaser X');
 await p.evaluate(()=>{sonHeirs[3].name='Kumar';sonHeirs[0].chain[0].heirs.sons=2;updateHeirFlow()});
 // target
 await tab(p,'target');await p.click('.subtab-btn >> nth=1');const di=p.locator('#dayViewDocsBody input').first();await di.fill('12');await p.locator('#dayViewStampBody input').first().fill('3500');await p.click('#pushToTargetBtn');
 await p.click('.subtab-btn >> nth=0');await p.click('#targetLockToggleBtn');
 // calc
 await tab(p,'calc');await p.fill('#ccExpr','30l');await p.press('#ccExpr','Enter');await p.fill('#ccExpr','31l');await p.press('#ccExpr','Enter');await p.click('#ccNew');await p.fill('#ccExpr','5');await p.press('#ccExpr','Enter');
 // BI
 await tab(p,'buildInsp');await p.waitForFunction(()=>{const w=document.getElementById('biFrame').contentWindow;return w&&w.__biSave&&w.document.readyState==='complete';});await p.waitForTimeout(1200);
 await p.frames()[1].evaluate(()=>{setDoc('4321');$('#f_village').value='PADI';$('#f_street').value='TEST ST';$('#f_street').dataset.cls='Residential Class I';$('#f_gv').value='7100';$('#f_extent').value='1200';$('#f_nature').value='setfam';rows=[{...newRow(),desc:'G',area:'850',age:'10'},{...newRow(),desc:'1',area:'400',age:'5'}];render();document.body.click()});
 await W(p);
 const dl=async q=>{const [d]=await Promise.all([q.waitForEvent('download'),q.click('#svDown')]);const f=OUT+'tampered-backup_'+d.suggestedFilename().replace('.json','_'+Math.random().toString(36).slice(2,6)+'.json');await d.saveAs(f);return f;};
 const f1=await dl(p);const bk=JSON.parse(fs.readFileSync(f1));
 const q=await mk(b);await q.goto(U());
 // malicious
 const ev=JSON.parse(JSON.stringify(bk));const X='"><img src=x onerror="window.__pwn=1;try{parent.__pwn=1}catch(e){}">';
 const poison=o=>{for(const k in o){if(typeof o[k]==='string'&&!['f','opt','stage','type','btype','tag','nature','basis'].includes(k)&&!/^(heirQ|heirLaw|heirWife|heirMother|heirFather|in|sheet)/.test(k))o[k]=o[k]+X;else if(o[k]&&typeof o[k]==='object')poison(o[k]);}};
 poison(ev.data);ev.data['building-inspection-entries']=[{docFull:'1/2026'+X,date:X,village:X,street:X,rows:[],value:1}];
 fs.writeFileSync(OUT+'tampered-backup_evil.json',JSON.stringify(ev));await Promise.all([q.waitForNavigation(),q.setInputFiles('#svFile',OUT+'tampered-backup_evil.json')]);await q.waitForLoadState();
 for(const t of ['heir','target','calc','lease','docCheck','buildInsp']){await tab(q,t);await q.waitForTimeout(t==='buildInsp'?1500:80);}
 await tab(q,'docCheck');for(const s of await q.$$('.dc-sub-btn'))await s.click();await tab(q,'target');await q.click('#generateTargetReportBtn');await q.waitForTimeout(400);
 ok('tampered backup runs no code',!await q.evaluate(()=>window.__pwn));
 for(const x of [q]){ok('no page errors',!x.errs.length,x.errs);ok('no web requests',!x.net.length,x.net);}
 if(bad)process.exitCode=1;await b.close();
})().catch(e=>{console.error(e);process.exit(1)});
