// The office server's work list saving (doc-reader.js), against a pretend server.
const fs=require('fs'),path=require('path'),{chromium}=require('playwright');
const page=fs.readFileSync(path.join(__dirname,'../dist/Lease_Calculation_Sheet.html'),'utf8'),reader=fs.readFileSync(path.join(__dirname,'../server/offices/static/doc-reader.js'),'utf8');
let bad=0;const ok=(n,c,x)=>{if(!c)bad++;console.log((c?'PASS ':'FAIL ')+n+(c?'':' '+JSON.stringify(x)))};
(async()=>{const b=await chromium.launch();
const open=async()=>{const c=await b.newContext(),p=await c.newPage(),s={sent:[],clash:{},reply:null}; require('./waits.js')(p);
 p.on('dialog',d=>d.accept());
 await p.route('**/*',r=>{const q=r.request(),u=new URL(q.url());if(u.host!=='localhost')return r.abort();
  if(u.pathname==='/doc-reader.js')return r.fulfill({contentType:'text/javascript',body:reader});
  if(u.pathname==='/read')return r.fulfill({json:{fields:s.found,notes:[],text:'a'}});
  if(u.pathname==='/save'){const d=q.postDataJSON();s.sent.push({...d,token:q.headers()['x-csrftoken'],user:q.headers()['x-sheet-user']});
   if(s.reply)return r.fulfill(s.reply);
   const t=s.clash[d.row.tp];if(t&&d.version<t.version)return r.fulfill({status:409,json:t});
   return r.fulfill({json:{version:d.version+1}});}
  return r.fulfill({contentType:'text/html',body:page.replace(/<\/body>(?![\s\S]*<\/body>)/,'<script src="/doc-reader.js" data-url="/read" data-save="/save" data-token="old-token" data-user="7"></script></body>')});});
 await p.goto('http://localhost/');
 const h={c,p,s,state:()=>p.evaluate(()=>document.getElementById('upState').textContent),rows:()=>p.evaluate(()=>window.__dcRows().map(r=>r.village)),
  edit:(i,v)=>p.evaluate(([i,v])=>{document.querySelector(`tr.dc-row[data-i="${i}"]`).click();const e=document.querySelector('#dcEditor [data-f=village]');e.value=v;e.dispatchEvent(new Event('input',{bubbles:true}));},[i,v]),
  press:t=>p.evaluate(t=>{const x=[...document.querySelectorAll('#upState button')].find(b=>b.textContent===t);if(x)x.click();return !!x;},t),wait:()=>p.waitForTimeout(1300)};
 await h.edit(0,'start');await h.wait();return h;};
const theirs=(tp,village)=>({error:'x',who:'Other Person',version:9,row:village&&{tp,village}});

let h=await open(),tp=await h.p.evaluate(()=>window.__dcRows().map(r=>r.tp));
ok('rows are saved',/All changes saved/.test(await h.state()),await h.state());
h.s.clash={[tp[0]]:theirs(tp[0],'T0'),[tp[1]]:theirs(tp[1],'T1')};
await h.edit(0,'M0');await h.edit(1,'M1');await h.wait();
ok('two clashes: the first is asked about',(await h.state()).includes(tp[0]),await h.state());
await h.edit(2,'M2');await h.wait();
ok('editing another row does not hide the question',(await h.state()).includes(tp[0])&&/Keep mine/.test(await h.state()),await h.state());
await h.press('Use theirs');await h.wait();
ok('then the second is asked about, not reported as saved',(await h.state()).includes(tp[1])&&!/All changes saved/.test(await h.state()),await h.state());
await h.press('Keep mine');await h.wait();
ok('saved once both are answered',/All changes saved/.test(await h.state()),await h.state());
ok('each choice is kept',JSON.stringify(await h.rows())==='["T0","M1","M2"]',await h.rows());
ok('my version is sent on top of theirs',h.s.sent.some(x=>x.row.village==='M1'&&x.version===9),h.s.sent.slice(-3));

h=await open();h.s.clash={[tp[0]]:theirs(tp[0],null)};await h.edit(0,'M0');await h.wait();
ok('a row they deleted is asked about',/deleted it/.test(await h.state()),await h.state());
await h.press('Use theirs');await h.wait();ok('and goes away when theirs is used',(await h.rows()).length===2,await h.rows());

h=await open();h.s.clash={[tp[0]]:theirs(tp[0],'T0')};await h.edit(0,'M0');await h.wait();
await h.p.evaluate(()=>{window.__dcRows().splice(0,1);window.__dcRefresh();});await h.press('Use theirs');await h.wait();
ok('theirs comes back if I deleted the row while being asked',(await h.rows()).includes('T0')&&!h.s.sent.some(x=>x.delete),await h.rows());

h=await open();ok('the page token is used without a cookie',h.s.sent[0].token==='old-token'&&h.s.sent[0].user==='7',h.s.sent[0]);
h.s.reply={status:403,contentType:'text/html',body:'<h1>403</h1>'};await h.edit(0,'late');await h.wait();
ok('a signed-out save says so',/Not saved.*sign in again/.test(await h.state()),await h.state());
h.s.reply=null;await h.c.addCookies([{name:'csrftoken',value:'new-token',url:'http://localhost/'}]);await h.press('Try again');await h.wait();
ok('after signing in again, Try again works with the new token',/All changes saved/.test(await h.state())&&h.s.sent.at(-1).token==='new-token',[await h.state(),h.s.sent.at(-1).token]);
h.s.reply={status:403,json:{error:'Someone else has signed in.'}};await h.edit(0,'x');await h.wait();
ok('the server\'s own reason is shown',/Someone else has signed in/.test(await h.state()),await h.state());

// What the panel says about a file whose details are already in the row, or are not.
const read=async(now,found)=>{h.s.found=found;await h.p.evaluate(now=>{document.querySelector('tr.dc-row[data-i="0"]').click();for(const [k,v] of Object.entries(now)){const e=document.querySelector(`#dcEditor [data-f=${k}]`);e.value=v;e.dispatchEvent(new Event('input',{bubbles:true}));}},now);
 await h.p.evaluate(()=>document.getElementById('upPanel').replaceChildren());
 const w=h.p.waitForEvent('filechooser');await h.p.evaluate(()=>document.querySelector('tr.dc-row[data-i="0"] .up-cell button').click());
 await (await w).setFiles({name:'a.txt',mimeType:'text/plain',buffer:Buffer.from('a')});
 await h.p.waitForFunction(()=>/Everything found|Different from|Filled in/.test(document.getElementById('upPanel').textContent));
 return h.p.evaluate(()=>document.getElementById('upPanel').textContent);};
h=await open();
for(const [what,now,found] of [['two Tamil villages','மாம்பாக்கம்','பெரும்பாக்கம்'],['two villages with one other sign','பாலூர்','பேலூர்']]){const t=await read({village:now},{village:found});
 ok(what+' are different',/Different from/.test(t)&&t.includes(found)&&!/Everything found/.test(t),t);}
for(const [k,now,found] of [['sno','45/2அ','45/2ஆ'],['sno','45/2','452'],['sno','45/2, 3','45/23'],['sno','45/2பி–45/2டி','45/2பி, 45/2டி'],['sno','45/2கி-46/1','45/2கி, 46/1'],['extent','1.25 acres','12.5 acres']]){const t=await read({[k]:now},{[k]:found});
 ok(now+' and '+found+' are different',/Different from/.test(t)&&!/Everything found/.test(t),t);}
for(const [k,now,found] of [['village','கொளத்தூர்','கொளத்தூர்'.normalize('NFD')],['village','anna  nagar','Anna Nagar'],['sno','45 / 2A','45/2a'],['extent','Ac. 1.25','ac 1.25'],['extent','1,200 sq.ft','1200 Sq. Ft.']]){const t=await read({[k]:now},{[k]:found});
 ok(now+' and '+found+' are the same',/Everything found is already in the row/.test(t)&&!/Different from/.test(t),t);}
// Every Tamil letter with each of its signs, before a dash and before a comma.
const from=reader.indexOf('  const bare = '),{same}=new Function(reader.slice(from,reader.indexOf('  function fill('))+'return {same};')();
const wrong=[];for(const x of 'அஆஇஈஉஊஎஏஐஒஓஔகஙசஜஞடணதநனபமயரறலளழவஷஸஹ')for(const sign of ['','ா','ி','ீ','ு','ூ','ெ','ே','ை','ொ','ோ','ௌ','்']){const n=`45/2${x}${sign}`;
 if(same(`${n}-46/1`,`${n}, 46/1`)||same(`${n}–46/1`,`${n}461`)||!same(`${n}–46/1`,`${n} - 46/1`))wrong.push(n);}
ok('a dash after any Tamil letter is no comma',wrong.length===0,wrong.slice(0,9));
if(bad)process.exitCode=1;await b.close();})().catch(e=>{console.error(e);process.exit(1)});
