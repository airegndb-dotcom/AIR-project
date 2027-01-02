/* Number boxes: one rule for every input with data-num, in the sheet and in the inspection page. build.py puts this
   file into both. The office pages read numbers in the same way: server/offices/amounts.py.
   server/offices/tests/amounts.json lists texts that both are tested with.
   1,00,000/- and ₹ 1,00,000 and Rs. 1,00,000 and 1 00 000 are read as 100000. 1,5 or 1.00.000 or 12abc is never guessed:
   the box is marked, the text stays in it, and .value gives "?" and the text. That counts as no number wherever the
   value is used, is saved with the entries, and is the same marked text again when the entry is opened. */
window.__num=(function(){
  var SP='[ \\u00a0\\u202f]',group=function(c){return '[0-9]{1,2}(?:'+c+'[0-9]{2})*'+c+'[0-9]{3}|[0-9]{1,3}(?:'+c+'[0-9]{3})+';};
  var WRITTEN=new RegExp('^(?:(?:\u20b9|rs\\.?|inr)'+SP+'*)?([-\u2212]?)([0-9]+|'+group(',')+'|'+group(SP)+')(\\.[0-9]*)?(?:'+SP+'*/'+SP+'*-)?$','i');
  var PLAIN=/^-?(?:[0-9]+\.?[0-9]*|\.[0-9]+)(?:e[+-]?[0-9]+)?$/i; /* what these boxes always took */
  var SAY='This cannot be read as a number. Write it like 100000, 1,00,000 or 2500.50.';
  var own=Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value'),seen=0,due=0,at=0,typed=0;
  /* the plain number as text, "" for an empty box, null when it is not clear what is meant */
  function read(t){
    t=String(t).trim();if(t.length>60)return null;
    if(t&&!PLAIN.test(t)){
      var m=WRITTEN.exec(t);if(!m)return null;
      t=(m[1]&&'-')+m[2].replace(/[^0-9]/g,'')+(m[3]||'');
    }
    return isFinite(t)?t:null;
  }
  /* data-num="pct" also takes a % sign; data-num="money" takes no minus, and a lone "." there holds no figure */
  function value(el,t){
    if(t==='.'&&el.dataset.num==='money')return t;
    var n=read(el.dataset.num==='pct'?t.replace(/\s*%\s*$/,''):t);
    return n===null||(el.dataset.num==='money'&&n.charAt(0)==='-')?'?'+t:n;
  }
  function wrong(v){return String(v).charAt(0)==='?';}
  function text(v){return String(v==null||(typeof v==='number'&&!isFinite(v))?'':v).replace(/^\?/,'');}
  function boxes(root){return [].filter.call((root||document).querySelectorAll('input[data-num]'),function(el){return wrong(el.value);});}
  Object.defineProperty(HTMLInputElement.prototype,'value',{configurable:true,enumerable:true,
    get:function(){var t=own.get.call(this);return this.hasAttribute('data-num')?value(this,t):t;},
    set:function(v){if(!this.hasAttribute('data-num'))own.set.call(this,v);else{own.set.call(this,text(v));soon(0);}}});

  function name(el){
    var label=el.labels[0]||(el.closest('.field')&&el.closest('.field').querySelector('label')),row=el.closest('tr[data-id]'),n=el.dataset.name||el.getAttribute('aria-label');
    if(!n&&label){label=label.cloneNode(true);label.querySelectorAll('.hint,input').forEach(function(x){x.remove();});n=label.textContent.replace(/\s+/g,' ').trim();}
    return (row?'Component '+(row.sectionRowIndex+1)+', ':'')+(n||'a box');
  }
  /* a box that is put away because it is not used does not count */
  function away(el,root){
    for(var p=el;p&&p!==root;p=p.parentElement)if((p.hidden&&!p.classList.contains('chain-container'))||p.style.display==='none')return true;
    return false;
  }
  /* what cannot be read there: ["Monthly Rent “1.00.000”"] */
  function list(root){return boxes(root).filter(function(el){return !away(el,root);}).map(function(el){return name(el)+' \u201c'+text(el.value)+'\u201d';});}
  function say(names){return names.length?'Cannot be read as a number and not counted: '+names.slice(0,8).join(', ')+(names.length>8?' and '+(names.length-8)+' more':'')+'.':'';}

  /* the message stands at the box, but not while an amount with commas is still being typed */
  function mark(){
    clearTimeout(due);due=0;
    var rest=typed+700-Date.now();if(rest>0)return soon(rest);
    document.querySelectorAll('input[data-num]').forEach(function(el){
      var bad=wrong(el.value),note=el.numNote;
      if(bad===!!(note&&note.isConnected))return;
      if(bad){
        note=el.numNote=document.createElement('div');note.className='num-note';note.id='numNote'+(++seen);note.setAttribute('role','alert');note.textContent=SAY;
        (el.closest('.input-wrap,[data-nums],.field-pair')||el).insertAdjacentElement('afterend',note);
        el.setAttribute('aria-invalid','true');el.setAttribute('aria-describedby',note.id);
      }else{note.remove();el.removeAttribute('aria-invalid');el.removeAttribute('aria-describedby');}
    });
    if(api.onmark)api.onmark();
  }
  function soon(ms){var t=Date.now()+ms;if(due&&at<=t)return;clearTimeout(due);at=t;due=setTimeout(mark,ms);}
  document.addEventListener('input',function(e){typed=e.target.matches('input[data-num]')&&wrong(e.target.value)?Date.now():0;soon(0);},true);
  document.addEventListener('change',function(){typed=0;soon(0);},true);
  new MutationObserver(function(all){if(all.some(function(m){return [].some.call(m.addedNodes,function(x){return x.nodeType===1&&x.className!=='num-note';});}))soon(60);}).observe(document.documentElement,{childList:true,subtree:true});
  /* a browser joins pasted lines, so 100 and 200 would become 100200 */
  document.addEventListener('beforeinput',function(e){
    if(!e.data||!/[\r\n]/.test(e.data)||!e.target.matches('input[data-num],#ccExpr'))return;
    e.preventDefault();document.execCommand('insertText',false,e.data.trim().replace(/\s*[\r\n]+\s*/g,' | '));
  },true);
  /* what is pasted or restored: the number, or NaN when there is none or it is not clear */
  function num(t){return parseFloat(read(t==null?'':t));}
  /* text with a figure in it that is not clear. A lone "-" or "Nil" is no figure. */
  function odd(t){return wrong(t)||(/[0-9]/.test(t)&&read(t)===null);}
  var api={read:read,num:num,odd:odd,wrong:wrong,text:text,list:list,say:say,mark:function(){typed=0;mark();},boxes:boxes,raw:function(el){return own.get.call(el);},
    /* what is kept for a box whose number is stored apart from it */
    keep:function(v){return wrong(v)?v:parseFloat(v)||0;}};
  return api;
})();
