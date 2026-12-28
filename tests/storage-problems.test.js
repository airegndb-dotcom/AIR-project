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
 let p=await mk(b);await p.goto(U());await tab(p,'lease');await p.fill('#inMonthlyRent','999');
 const dl=async q=>{const [d]=await Promise.all([q.waitForEvent('download'),q.click('#svDown')]);const f=OUT+'storage-problems_'+d.suggestedFilename().replace('.json','_'+Math.random().toString(36).slice(2,6)+'.json');await d.saveAs(f);return f;};
 const f1=await dl(p);const bk=JSON.parse(fs.readFileSync(f1));
 // corrupted saved section
 const r=await mk(b);await r.goto(U());await r.evaluate(()=>{localStorage['sheetSave.heir']='{oops';localStorage['sheetSave.target']='{"v":1,"d":{"f":{},"docs":[]}}'});await r.reload();
 ok('damaged saved part is reported, not overwritten',/could not be read/.test(await r.textContent('#svStatus')));await r.click('h1');await W(r);ok('damaged part left alone',(await r.evaluate(()=>localStorage['sheetSave.heir']))==='{oops');
 // storage full
 const s=await mk(b);await s.goto(U());await s.evaluate(()=>{Storage.prototype.setItem=function(){throw new Error('QuotaExceeded')}});await tab(s,'lease');await s.fill('#inMonthlyRent','111');await W(s);
 ok('storage full warns',/NOT SAVED/.test(await s.textContent('#svStatus')));const f2=await dl(s);ok('backup still complete when storage full',JSON.parse(fs.readFileSync(f2)).data['sheetSave.lease'].d.f.inMonthlyRent==='111');
 s.dlg=[];await s.setInputFiles('#svFile',f1);await s.waitForTimeout(400);ok('failed restore leaves screen as is',/Nothing was changed/.test(s.dlg.at(-1))&&(await s.inputValue('#inMonthlyRent'))==='111',s.dlg);
 // two windows
 const r2=await r.context().newPage();await r2.goto(U());await tab(r2,'lease');await r2.fill('#inMonthlyRent','222');await r2.waitForTimeout(700);ok('second window warned',/another window/.test(await r.textContent('#svStatus')),await r.textContent('#svStatus'));
 for(const x of [r,s]){ok('no page errors',!x.errs.length,x.errs);ok('no web requests',!x.net.length,x.net);}
 if(bad)process.exitCode=1;await b.close();
})().catch(e=>{console.error(e);process.exit(1)});
