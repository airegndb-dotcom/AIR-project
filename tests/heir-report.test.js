const path=require('path'),SHEET='file://'+path.join(__dirname,'../dist/Lease_Calculation_Sheet.html'),OUT=path.join(__dirname,'../dist/test-output')+path.sep;
const {chromium}=require('playwright'),fs=require('fs'),{execFileSync}=require('child_process');
const U=()=>SHEET;let bad=0;const ok=(n,c,x)=>{if(!c)bad++;console.log((c?'PASS ':'FAIL ')+n+(c?'':' '+JSON.stringify(x)))};
const text=f=>execFileSync('python3',['-I','-c',`import zipfile,re,sys,html
x=zipfile.ZipFile(sys.argv[1]).read('word/document.xml').decode()
print('\\n'.join(html.unescape(''.join(re.findall(r'<w:t[^>]*>([^<]*)',p))) for p in x.split('</w:p>')))`,f]).toString();
(async()=>{const b=await chromium.launch();const c=await b.newContext({acceptDownloads:true,viewport:{width:1300,height:900}});const p=await c.newPage();p.setDefaultTimeout(6000);const errs=[];p.on('pageerror',e=>errs.push(e.message));
const dl=async(btn,n)=>{const [d]=await Promise.all([p.waitForEvent('download'),p.click(btn)]);await d.saveAs(OUT+'heir-report_'+n+'.docx');return d.suggestedFilename();};
const screen=()=>p.evaluate(()=>{const n=e=>e.textContent.replace(/\s+/g,' ').trim();return {roster:document.getElementById('heirFlowLegend').hidden?[]:[...document.querySelectorAll('#heirFinalView td')].map(n),shares:[...document.querySelectorAll('#heirLawOut td')].flatMap(td=>{const d=td.querySelector('.law-note');if(!d)return [n(td)];const k=td.cloneNode(true);k.querySelector('.law-note').remove();return [n(k)+' ('+n(d)+')']}),notes:[...document.querySelectorAll('#heirLawOut>.law-note')].map(x=>n(x).replace(/^•\s*/,''))}});
const go=async n=>{const f=await dl('#hrGo',n);const s=await screen(),t=text(OUT+'heir-report_'+n+'.docx');const L=t.split('\n').map(x=>x.replace(/^•/,''));const miss=[...s.roster,...s.shares.filter(x=>!/^No heir in this class/.test(x)),...s.notes].filter(x=>x&&!L.includes(x));ok(n+': every heir, share and note on screen is in the report',!miss.length,miss);return {t,f,m:await p.textContent('#hrMsg')};};
await p.goto(U());await p.click('.tab-btn[data-tab="heir"]');
let r=await go('h_sample');ok('sample: warns no heirs entered',/no heirs are entered. These branches/.test(r.t),r.m);ok('sample: warns no owner date',/order of deaths cannot/.test(r.t));
const set=o=>p.evaluate(o=>{const D=(d,h,n)=>{const g=newGen();if(d){g.died=true;g.dateOfDeath=d;Object.assign(g.heirs,h);}return g;};
 for(const k in o.f)document.getElementById(k).value=o.f[k];
 sonHeirs.length=0;daughterHeirs.length=0;o.s.forEach(x=>sonHeirs.push({name:x[0],chain:x[1]?[D(x[1],x[2]),newGen()]:[newGen()]}));o.d.forEach(x=>daughterHeirs.push({name:x[0],chain:x[1]?[D(x[1],x[2]),newGen()]:[newGen()]}));
 heirSons.value=o.s.length;heirDaughters.value=o.d.length;wifeChain.length=0;wifeChain.push(o.wd?D(o.wd,{sons:1}):newGen());heirNames.wife=o.w||'';updateHeirFlow();renderLawShares();},o);
const F={heirQ1:'Father',heirPurchaserName:'ராமசாமி & <Sons> "R"',heirPurchaserDod:'2024-05-10',heirWife:'Yes',heirMother:'No',heirFather:'No',heirPropVal:'9000000',heirQ2:'Detailed',heirQ3:'Yes',heirBros:'0',heirSis:'0',hrRef:'LH/12/2026',hrProp:'Plot 4, Padi',heirWives:'1'};
const S=[['Kumar'],['Ravi','2020-01-01',{wife:1,sons:2}]],D=[['Priya'],['Meena']];
for(const law of ['hindu','muslim','isa','parsi']){await set({f:{...F,heirLaw:law},w:'Lakshmi',s:S,d:D});r=await go('h_'+law);if(law==='hindu'){ok('file name',r.f==='Legal_Heir_Report_LH_12_2026.docx',r.f);ok('clean case has no points to check',!/Points to check/.test(r.t)&&!/to check/.test(r.m),r.m);ok('Tamil and symbols kept',r.t.includes('ராமசாமி & <Sons> "R" (Father)'));}}
await set({f:{...F,heirLaw:'hindu'},w:'Lakshmi',wd:'2025-01-01',s:[['Kumar'],['Ravi','2025-02-02',{wife:1,sons:1}]],d:[['Priya','2021-01-01',{wife:1}]]});r=await go('h_flags');
ok('flags wife marked deceased',/Wife \(Lakshmi\): marked “Surviving” and also/.test(r.t));ok('flags child who died after owner',/Son 2 \(Ravi\): died on or after/.test(r.t));ok('flags daughter whose husband alone is entered',/Daughter 1 \(Priya\): heirs are entered and counted, but none/.test(r.t),r.t.slice(0,900));
await set({f:{...F,heirLaw:'hindu',heirWife:'No'},s:[],d:[]});r=await go('h_none');ok('no heirs: says so',/No heirs are entered/.test(r.t)&&/No share is calculated/.test(r.t));
await p.selectOption('#heirQ1','');await p.click('#hrGo');ok('no purchaser: asks for it',/Select who purchased/.test(await p.textContent('#hrMsg')));
await set({f:{...F,heirPropVal:''},w:'Lakshmi',s:Array.from({length:12},(_,i)=>['Son name '+i]),d:Array.from({length:13},(_,i)=>['Daughter name '+i])});r=await go('h_long');
await p.click('h1');await p.waitForTimeout(500);await p.reload();ok('report fields saved',(await p.inputValue('#hrRef'))==='LH/12/2026'&&(await p.inputValue('#hrProp'))==='Plot 4, Padi');
await p.click('.tab-btn[data-tab="heir"]');await p.locator('#hrCard').scrollIntoViewIfNeeded();await p.locator('#hrCard').screenshot({path:OUT+'heir-report_hrcard.png'});
ok('no page errors',!errs.length,errs);if(bad)process.exitCode=1;await b.close();})().catch(e=>{console.error(e);process.exit(1)});
