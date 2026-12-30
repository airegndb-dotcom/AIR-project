// The office server's work list saving (doc-reader.js), against a pretend server.
const fs=require('fs'),path=require('path'),{chromium}=require('playwright');
const page=fs.readFileSync(path.join(__dirname,'../dist/Lease_Calculation_Sheet.html'),'utf8'),reader=fs.readFileSync(path.join(__dirname,'../server/offices/static/doc-reader.js'),'utf8');
let bad=0;const ok=(n,c,x)=>{if(!c)bad++;console.log((c?'PASS ':'FAIL ')+n+(c?'':' '+JSON.stringify(x)))};
(async()=>{const b=await chromium.launch();
const open=async()=>{const c=await b.newContext(),p=await c.newPage(),s={sent:[],clash:{},reply:null}; require('./waits.js')(p);
 p.on('dialog',d=>d.accept());
 await p.route('**/*',r=>{const q=r.request(),u=new URL(q.url());if(u.host!=='localhost')return r.abort();
  if(u.pathname==='/doc-reader.js')return r.fulfill({contentType:'text/javascript',body:reader});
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
if(bad)process.exitCode=1;await b.close();})().catch(e=>{console.error(e);process.exit(1)});
