const path=require('path'),SHEET='file://'+path.join(__dirname,'../dist/Lease_Calculation_Sheet.html'),OUT=path.join(__dirname,'../dist/test-output')+path.sep;
const {chromium}=require('playwright'),python=require('./python.js');let bad=0;const ok=(n,c,x)=>{if(!c)bad++;console.log((c?'PASS ':'FAIL ')+n+(c?'':' '+JSON.stringify(x)))};
const text=f=>python.read(`import zipfile,re,sys,html
x=zipfile.ZipFile(sys.argv[1]).read('word/document.xml').decode()
print('\\n'.join(html.unescape(''.join(re.findall(r'<w:t[^>]*>([^<]*)',p))) for p in x.split('</w:p>')))`, f);
const U=()=>SHEET;
(async()=>{const b=await chromium.launch();const p=await(await b.newContext({acceptDownloads:true,viewport:{width:1300,height:1000}})).newPage();require('./waits.js')(p);const errs=[];p.on('pageerror',e=>errs.push(e.message));
const dl=async(l,n)=>{const [d]=await Promise.all([p.waitForEvent('download'),l.click()]);await d.saveAs(OUT+'inspection-report_'+n+'.docx');return d.suggestedFilename();};
await p.goto(U());
await p.click('.tab-btn[data-tab="buildInsp"]');await p.waitForFunction(()=>{const w=document.getElementById('biFrame').contentWindow;return w&&w.__biSave&&w.document.readyState==='complete';});await p.waitForTimeout(1000);let f=p.frames()[1];await f.evaluate(()=>{document.getElementById('biLogin').remove()});
const set=o=>f.evaluate(o=>{doReset();setDoc(o.doc||'');for(const k in o.f)$('#f_'+k).value=o.f[k];if(o.share){$('#f_share').checked=true;$('#shareBox').hidden=false;}$('#f_street').dataset.cls=o.cls||'';rows=o.rows.map(r=>({...newRow(),...r}));render();},o);
const run=async n=>{const fn=await dl(f.locator('#wordBtn'),n);const t=text(OUT+'inspection-report_'+n+'.docx'),L=t.split('\n').join(' ').replace(/\s+/g,' ');
 const parts=await f.evaluate(()=>{buildReport();const o=[],w=document.createTreeWalker($('#report'),NodeFilter.SHOW_TEXT);while(w.nextNode()){const x=w.currentNode.textContent.replace(/\s+/g,' ').trim();if(x&&w.currentNode.parentNode.tagName!=='SUP')o.push(x);}return o;});
 // The sums, worked out again from the printed figures.
 const sums=await f.evaluate(()=>{const g=t=>[...t.rows].map(r=>[...r.cells].map(c=>Number(c.textContent.replace(/\(.*/,'').replace(/[,%₹\s]/g,'')))),v=g(document.querySelector('#report table.val'))[1],c=g([...document.querySelectorAll('#report table')].find(t=>t.tFoot)),rows=c.slice(1,-1),near=(a,b,s)=>Math.abs(a-b)<=s,share=shareInfo().f;
  const note=(document.querySelector('.valnote')||{textContent:''}).textContent.replace(/,/g,''),full=c[c.length-1].at(-1);
  return near(v[2]+v[4],v[5],0)&&near(v[0]*v[1]*share,v[2],1)&&near(full*share,v[4],1)&&rows.every(r=>near(r[4]*r[8],r[9],r[4]*0.005+1))&&near(rows.reduce((a,r)=>a+r[9],0),full,0)&&(share===1?!note:note.includes('for the share of '+shareInfo().txt.split(' ')[0]+'.')&&note.includes('and ₹ '+full+'.'));});
 ok(n+': the sums can be done by hand from what is printed',sums);
 const miss=parts.filter(x=>!L.includes(x));ok(n+': every text on the printed report ('+parts.length+') is in Word',!miss.length,miss);return {t,fn,m:await f.textContent('#saveMsg')};};
const base={date:'2026-05-10',village:'PADI',street:'டெஸ்ட் ST & <Rd>',gv:'7,100',extent:'1200',nature:'sale',loc:'0'};
const R=[{desc:'G',area:'850',age:'10'},{desc:'1',area:'400.5',age:'5'}];
await set({doc:'7415',f:{...base,dland:'80,00,000',dbldg:'5,00,000'},cls:'Residential Class I',rows:R});let r=await run('b_short');
const kept=JSON.parse(python.read(`import zipfile,re,sys,json
x=zipfile.ZipFile(sys.argv[1]).read('word/document.xml').decode();x=x[x.index('4. Valuation check'):];i=x.index('<w:tbl>')
p=x[:i].split('</w:p>')[1:-1];t=x[i:x.index('</w:tbl>')].split('</w:tr>')[:-1]
print(json.dumps([len(p),all('<w:keepNext/>' in a for a in p),['<w:keepNext/>' in a for a in t]]))`,OUT+'inspection-report_b_short.docx'));
ok('Word: the heading and warning of the valuation check stay with its table',kept[0]>0&&kept[1]&&kept[2].slice(0,-1).every(Boolean)&&kept[2].length===4,kept);
await p.emulateMedia({media:'print'});const stays=await f.evaluate(()=>{const s=q=>getComputedStyle(document.querySelector('#report '+q));return [s('.rh').breakAfter,s('.warnbox').breakAfter,s('.warnbox').breakInside,s('table.chk').breakInside];});await p.emulateMedia({media:null});
ok('and on paper',stays.every(x=>x==='avoid'),stays);
ok('file name',r.fn==='Building_Inspection_Report_7415_2026.docx',r.fn);ok('shortfall: fee shown, no points to check',/Compounding fee/.test(r.t)&&!/Points to check/.test(r.t),r.m);ok('nothing saved by Word button',await f.evaluate(()=>entries.length===0));
await set({doc:'1',f:{...base,dland:'99,00,00,000',dbldg:'99,00,00,000'},rows:R});r=await run('b_ok');ok('correct document says return it',/Calculation is correct\. Return/.test(r.t));
// Every paragraph from the depreciation line to the signature is kept with the next one, so the signature is never alone on a page.
const last=python.read(`import zipfile,re,sys
x=zipfile.ZipFile(sys.argv[1]).read('word/document.xml').decode();x=x[x.rindex('</w:tbl>'):]
p=x.split('</w:p>');i=next(i for i,a in enumerate(p) if 'Depreciated rate' in a);j=max(k for k,a in enumerate(p) if '<w:t' in a and re.search('<w:t[^>]*>[^<]',a))
print(j-i,all('<w:keepNext/>' in a for a in p[i:j]))`,OUT+'inspection-report_b_ok.docx').trim();ok('the signature is kept with the lines above it',/^[4-9] True$/.test(last),last);
await set({doc:'2',f:{...base,sn:'2',sd:'6',btype:'apartment',nature:'setfam',dland:'100'},share:1,rows:[{type:'lig',desc:'2',area:'1400',basis:'carpet',age:'3'},{type:'hig',desc:'3',area:'900',age:''}]});r=await run('b_share');
ok('share, LIG, age and missing building value flagged',/LIG type above/.test(r.t)&&/Component 2 .*age is not entered/.test(r.t)&&/building value is not entered/.test(r.t),r.t.slice(0,1500));
await set({doc:'3',f:{...base,sn:'7',sd:'6'},share:1,rows:R});r=await run('b_badshare');ok('bad share flagged',/fraction is missing or not valid/.test(r.t));ok('no document values: said so',/valuation check is not included/.test(r.t));
for(const [d,w] of [['2025-08-15',1],['2025-08-16',0],['2026-08-15',0],['2026-08-16',1]]){await set({doc:'4',f:{...base,date:d},rows:R});r=await run('b_date');ok('rate period '+d+(w?' flagged':' fine'),/outside the rate period/.test(r.t)===!!w);
 const n=f.locator('#rateNote');await f.fill('#f_date','');const off=await n.isHidden();await f.fill('#f_date',d);ok('rate period '+d+(w?' warned':' not warned')+' on screen',off&&await n.isVisible()===!!w,[off,await n.textContent()]);}
await set({f:{date:''},rows:[]});r=await run('b_empty');ok('empty form flagged',/Not entered: document no., village, street/.test(r.t)&&/No building component/.test(r.t),r.t.slice(0,900));
await set({doc:'9999',f:{...base,extent:'123456',dland:'1',dbldg:'1'},rows:Array.from({length:22},(_,i)=>({desc:'Block name '+i,area:'12345.67',age:'1'}))});r=await run('b_long');
// Odd numbers: a report is refused, or it has none of these words.
const refused='a figure is too large or cannot be worked out';
for(const [k,values] of Object.entries({extent:['1e15','1e21','1e300','-5','-1e300'],gv:['1e300','-1'],dland:['1e21','1e300','-1'],sn:['-1','1e300'],area:['1e15','1e21','1e300','1e999','-1'],age:['1e300','-5','1e999']}))for(const v of values){
 const own=k==='area'||k==='age';
 await set({doc:'5',f:{...base,dland:'1',dbldg:'1',sn:'1',sd:'6',...(own?{}:{[k]:v})},share:k==='sn',rows:own?[{...R[0],[k]:v}]:R});
 let saved=null;const seen=d=>{saved=d;};p.on('download',seen);await p.waitForTimeout(110); // Chromium drops downloads above 10 in a second
 await f.locator('#wordBtn').click();const said=await f.textContent('#saveMsg'),no=said.includes(refused);
 for(let i=0;!no&&!saved&&i<250;i++)await p.waitForTimeout(20);p.off('download',seen);
 if(saved)await saved.saveAs(OUT+'inspection-report_odd.docx');const t=saved?text(OUT+'inspection-report_odd.docx'):'';
 if(v[0]==='-'&&(k==='extent'||k==='sn'))ok('odd input, '+k+' '+v+': below zero is said',t.includes('Below zero, and used as entered: '+(k==='sn'?'share':'extent')+'.'),t.slice(0,900));
 if(k==='age'&&v==='-5')ok('age below zero is said',/Component 1 \(.*\): age is below zero and is counted as 0\./.test(t),t.slice(0,900));
 if(k==='area'&&v==='-1')ok('area below zero is said',/area is not entered or not above 0/.test(t),t.slice(0,900));
 if(k==='sn'&&v==='-1')ok('a total below zero is written in words',/\(Rupees Minus Eighteen Lakh Seventy Six Thousand Six Only\)/.test(t),t.match(/Rupees.*/g));
 ok('odd input, '+k+' '+v,saved?!/NaN|Infinity|∞|undefined/.test(t):no,[said,t.match(/.{0,60}(NaN|Infinity|∞|undefined).{0,20}/g)]);
}
await f.locator('#wordBtn').scrollIntoViewIfNeeded();await p.screenshot({path:OUT+'inspection-report_bibtn.png'});
ok('no page errors',!errs.length,errs);if(bad)process.exitCode=1;await b.close();})().catch(e=>{console.error(e);process.exit(1)});
