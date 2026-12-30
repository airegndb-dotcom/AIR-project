// ---- Menus at the top ----
const menuButton = document.querySelector('.menu-button'), menu = document.getElementById('menu'), me = document.querySelector('.me');
const openMenu = open => { menu.classList.toggle('open', open); menuButton.setAttribute('aria-expanded', open); };
if (menuButton) menuButton.addEventListener('click', () => openMenu(!menu.classList.contains('open')));
const closeMenus = keep => {
  if (menuButton && !menuButton.contains(keep) && !menu.contains(keep)) openMenu(false);
  if (me && !me.contains(keep)) me.open = false;
};
document.addEventListener('click', e => closeMenus(e.target));
window.addEventListener('blur', () => { if (document.activeElement?.tagName === 'IFRAME') closeMenus(null); }); // a click in the sheet
document.addEventListener('keydown', e => {
  if (e.key !== 'Escape') return;
  if (menu?.classList.contains('open')) { openMenu(false); menuButton.focus(); }
  if (me?.open) { me.open = false; me.querySelector('summary').focus(); }
});

// ---- Every page ----
document.querySelector('.errors, .field.bad :is(input, select, textarea)')?.focus();
// A table that is wider than the screen can also be scrolled with the keyboard.
const reach = () => document.querySelectorAll('.scroll').forEach(x => {
  if (x.scrollWidth > x.clientWidth) { x.tabIndex = 0; x.setAttribute('role', 'region'); x.setAttribute('aria-label', 'Table'); } else x.removeAttribute('tabindex');
});
reach();
window.addEventListener('resize', reach);

// ---- Asking before a step: <button data-confirm="Question?" data-confirm-text="What happens"> ----
const agreed = new WeakSet(), sent = new WeakSet();
document.addEventListener('submit', e => {
  const form = e.target, button = e.submitter;
  if (button?.dataset.confirm && !agreed.has(button)) { e.preventDefault(); ask(button, () => { agreed.add(button); form.requestSubmit(button); agreed.delete(button); }); return; }
  // A double click must not send a form twice.
  if (sent.has(form)) { e.preventDefault(); return; }
  sent.add(form); setTimeout(() => sent.delete(form), 3000);
});
function ask(button, go) {
  const { confirm: title, confirmText = '' } = button.dataset;
  if (!window.HTMLDialogElement) { if (window.confirm(title + '\n\n' + confirmText)) go(); return; }
  const make = (tag, text, className = '') => Object.assign(document.createElement(tag), { textContent: text, className });
  const box = make('dialog', ''), heading = make('h2', title), text = make('p', confirmText), row = make('div', '', 'buttons');
  heading.id = 'confirm-title'; text.id = 'confirm-text';
  box.setAttribute('aria-labelledby', heading.id); box.setAttribute('aria-describedby', text.id);
  const no = make('button', button.dataset.confirmNo || 'Cancel', 'plain'), yes = make('button', button.dataset.confirmYes || button.textContent.trim(), 'btn' + (button.classList.contains('danger') ? ' solid-danger' : ''));
  no.type = yes.type = 'button'; yes.id = 'confirm-yes';
  no.onclick = () => box.close(); yes.onclick = () => { box.close(); go(); };
  box.onclose = () => {
    box.remove();
    (button.getClientRects().length ? button : menuButton)?.focus(); // or it was in the menu, which has closed
  };
  row.append(no, yes); box.append(heading, text, row); document.body.append(box);
  box.showModal();
}

// ---- Long forms: <form data-session="a page for the same people"> with #not-sent ----
// data-unsaved says that the form holds something that is not saved. The server sets it when it
// shows a form again that it refused, and typing sets it here. While it is there, leaving asks.
// Signing in again in another tab changes this value, so the newest one is used.
function token(form) {
  const now = document.cookie.match(/(?:^|; )csrftoken=([^;]+)/);
  if (now) form.elements.csrfmiddlewaretoken.value = now[1];
}
// Before saving, it is checked that the person is still signed in. Otherwise the sign-in page
// would open in place of the form, and everything typed would be lost.
function keepTyped(form) {
  const notSent = document.getElementById('not-sent');
  let checking = false, checked = false, leaving = false;
  form.addEventListener('submit', async e => {
    if (checked) { token(form); checked = false; return; }
    e.preventDefault(); e.stopPropagation();
    if (checking) return;
    checking = true;
    let problem = '';
    try {
      const answer = await fetch(form.dataset.session, { method: 'HEAD', redirect: 'manual', cache: 'no-store' });
      if (answer.type === 'opaqueredirect') problem = 'You were signed out. Sign in again in another tab, then press Save.';
      else if (answer.status === 403) problem = 'Someone else has signed in on this browser. Sign in again with your own login in another tab, then press Save.';
    } catch { problem = 'There is no connection to the server. Nothing was saved yet. Check it, then press Save again.'; }
    checking = false;
    notSent.hidden = !problem; notSent.textContent = problem;
    if (!problem) { checked = true; form.requestSubmit(e.submitter); }
  });
  form.addEventListener('input', e => { if (e.target.name) form.dataset.unsaved = ''; }); // not "Only changed rates"
  // Back and Forward can bring typed text back into a fresh form.
  addEventListener('pageshow', () => { if ([...form.elements].some(x => x.name && x.type !== 'hidden' && 'defaultValue' in x && x.value !== x.defaultValue)) form.dataset.unsaved = ''; });
  // On the window, so that it runs after the questions above: this one is really sent.
  addEventListener('submit', e => { leaving = !e.defaultPrevented && (e.target === form || e.target.matches('.discard')); });
  // A link in this window asks in our own words. For reload, close and Back only the browser can ask.
  document.addEventListener('click', e => {
    const link = e.target.closest('a[href]');
    if (!link || link.target || link.getAttribute('href').startsWith('#') || !('unsaved' in form.dataset) || e.ctrlKey || e.metaKey || e.shiftKey) return;
    e.preventDefault();
    Object.assign(link.dataset, { confirm: 'Leave without saving?', confirmText: 'What you typed on this page will be lost.', confirmYes: 'Discard and leave', confirmNo: 'Keep editing' });
    ask(link, () => { leaving = true; location.href = link.href; });
  });
  // Only for this one step: if the page stays after all, the next step asks again.
  addEventListener('beforeunload', e => { if ('unsaved' in form.dataset && !leaving) e.preventDefault(); leaving = false; });
}

// ---- Passwords ----
const passwords = document.querySelectorAll('input[type=password]'), caps = document.querySelector('.caps');
document.querySelector('.show-password')?.addEventListener('change', e => passwords.forEach(x => { x.type = e.target.checked ? 'text' : 'password'; }));
if (caps) for (const x of passwords) {
  const look = e => {
    const on = !!e.getModifierState?.('CapsLock');
    if (caps.hidden !== on) return;
    caps.hidden = !on; caps.querySelector('span').textContent = on ? 'Caps Lock is on.' : '';
  };
  for (const type of ['keydown', 'keyup', 'click']) x.addEventListener(type, look);
}

// ---- Copy buttons: <button data-copy="#element"> ----
document.querySelectorAll('[data-copy]').forEach(button => button.addEventListener('click', async () => {
  const from = [...document.querySelectorAll(button.dataset.copy)], label = button.querySelector('span'), before = label.dataset.before ??= label.textContent;
  // Several are copied one below the other, each with its name.
  const text = from.length === 1 ? from[0].textContent : from.map(x => `${x.closest('dd').previousElementSibling.textContent}: ${x.textContent}`).join('\n');
  let done = true;
  try { await navigator.clipboard.writeText(text); } catch {
    // The clipboard is closed to pages without HTTPS, so the text is copied from a box as by hand.
    const box = Object.assign(document.createElement('textarea'), { value: text, className: 'sr' });
    button.after(box); box.select(); done = document.execCommand('copy'); box.remove(); button.focus();
  }
  label.setAttribute('role', 'status');
  label.textContent = done ? 'Copied' : 'Could not copy. Select the text above.';
  setTimeout(() => { label.textContent = before; }, 2500);
}));

// ---- Finding a row in a list that is all on the page: <input data-filter="#table"> ----
document.querySelectorAll('[data-filter]').forEach(input => {
  const table = document.querySelector(input.dataset.filter), rows = [...table.tBodies[0].rows], bar = input.closest('.filters');
  bar.hidden = rows.length < 8;
  const find = () => {
    const words = input.value.trim().toLowerCase().split(/\s+/);
    // Only the text is searched, not the names of the buttons.
    rows.forEach(r => { const text = [...r.cells].filter(c => !c.matches('.actions')).map(c => c.textContent).join(' ').toLowerCase(); r.hidden = !words.every(w => text.includes(w)); });
    const found = rows.filter(r => !r.hidden).length;
    table.closest('.card').hidden = !found;
    bar.querySelector('[role=status]').textContent = !found ? 'Nothing found. Change the search.' : input.value.trim() ? `${found} of ${rows.length}` : '';
  };
  input.addEventListener('input', find); addEventListener('pageshow', find);
});


// Lease form: payment rows and live figures. The server does all the calculation.
const form = document.getElementById('lease');
if (form) {
  const result = document.getElementById('result');
  let timer, latest = 0;
  const show = () => {
    const fixed = form.elements.maint_mode.value === 'fixed';
    form.elements.maint_fixed.closest('.field').hidden = !fixed;
    form.elements.maint_rate.closest('.field').hidden = fixed;
  };
  // The total stays in view beside the save button.
  const total = () => {
    const now = result.querySelector('.stats .main b'), bar = document.getElementById('live-total');
    bar.textContent = now ? 'Total payable ' : '';
    if (now) bar.append(now.cloneNode(true));
    reach();
  };
  const refresh = async () => {
    const mine = ++latest;
    if (!form.elements.start_date.value || !form.elements.end_date.value) return;
    let html = '<p class="err">Could not update the figures. Check your connection, or sign in again.</p>';
    token(form);
    try {
      const answer = await fetch(form.dataset.preview, { method: 'POST', body: new FormData(form), redirect: 'error' });
      if (answer.ok) html = await answer.text();
    } catch { /* shows the message above */ }
    if (mine !== latest) return;
    result.innerHTML = html; // our own server's escaped template
    total();
  };
  const later = () => { show(); clearTimeout(timer); timer = setTimeout(refresh, 300); };
  keepTyped(form);
  form.addEventListener('input', later);
  form.addEventListener('click', e => {
    const payments = document.getElementById('payments'), add = e.target.closest('#add-pay');
    if (add) {
      payments.append(document.getElementById('pay-row').content.cloneNode(true));
      payments.lastElementChild.querySelector('select').focus();
    } else if (e.target.classList.contains('remove')) {
      const row = e.target.closest('.pay'), next = row.nextElementSibling || row.previousElementSibling;
      row.remove();
      (next?.querySelector('.remove') || document.getElementById('add-pay')).focus();
    } else return;
    form.dataset.unsaved = ''; later();
  });
  show();
  total();
  refresh();
}

// sheet-store.js sets aside what it could not save before the page was left. Only the same login gets it back.
const signIn = document.querySelector('main [name=password]')?.closest('form');
if (signIn) {
  let kept = null;
  try { kept = JSON.parse(sessionStorage.getItem('srvPending')); } catch { /* blocked */ }
  if (kept?.items.length) {
    const text = `What ${kept.name} typed last in the sheet may not be saved. To keep it, sign in as ${kept.name}. It is lost if someone else signs in here.`;
    signIn.prepend(Object.assign(document.createElement('p'), { className: 'msg warn', id: 'not-kept', textContent: text }));
  }
}

// Building rates: shows each change while typing. The server works it out again (rates.py, note).
const rates = document.getElementById('rates');
if (rates) {
  const boxes = [...rates.querySelectorAll('input[data-old]')];
  const note = (now, old) => {
    if (now === old) return 'No change';
    const by = Math.abs(now - old), sign = now > old ? '+' : '−', tenths = Math.floor((by * 2000 + old) / (2 * old));
    return `${sign}₹ ${by} (${sign}${Math.floor(tenths / 10)}.${tenths % 10}%)`;
  };
  const show = box => {
    const good = /^[1-9][0-9]{0,5}$/.test(box.value.trim()), text = box.nextElementSibling;
    text.textContent = good ? note(+box.value, +box.dataset.old) : 'Whole rupees only';
    text.className = good && +box.value !== +box.dataset.old ? 'changed' : '';
    box.parentElement.classList.toggle('bad', !good);
    box.toggleAttribute('aria-invalid', !good);
  };
  const count = () => { document.getElementById('rate-count').textContent = `${boxes.filter(b => b.value.trim() !== b.dataset.old).length} of ${boxes.length} rates changed`; };
  rates.addEventListener('input', e => {
    if (e.target.dataset.old) { show(e.target); count(); }
  });
  keepTyped(rates);
  // The browser may put back what was typed before a reload.
  addEventListener('pageshow', () => { boxes.forEach(show); count(); });
}

if (rates) {
  // Filling in is like in a spreadsheet: Enter and the arrows move in the column, and a copied block can be pasted.
  const boxes = [...rates.querySelectorAll('input[data-old]')];
  rates.addEventListener('focusin', e => { if (e.target.dataset.old) e.target.select(); });
  rates.addEventListener('keydown', e => {
    const at = boxes.indexOf(e.target), step = { Enter: 3, ArrowDown: 3, ArrowUp: -3 }[e.key];
    if (at < 0 || !step) return;
    e.preventDefault();
    let next = boxes[at + step];
    while (next && !next.offsetParent) next = boxes[boxes.indexOf(next) + step]; // hidden: only changed rates are shown
    next?.focus();
  });
  rates.addEventListener('paste', e => {
    // Only line ends are cut away: an empty first cell still has its place.
    const at = boxes.indexOf(e.target), lines = e.clipboardData.getData('text').replace(/[\r\n]+$/, '').split(/\r?\n/).map(l => l.split('\t'));
    if (at < 0) return;
    // One amount replaces the box, unless it is put between digits that are there.
    if (lines.length === 1 && lines[0].length === 1 && e.target.selectionEnd - e.target.selectionStart < e.target.value.length) return;
    e.preventDefault();
    const table = e.target.closest('table');
    lines.forEach((line, down) => line.forEach((text, right) => {
      const box = at % 3 + right < 3 && boxes[at + down * 3 + right];
      if (!box || box.closest('table') !== table) return; // never into the next kind of building
      box.value = text.replace(/[₹,\s]/g, '').replace(/\.0*$/, ''); box.dispatchEvent(new Event('input', { bubbles: true }));
    }));
  });
}
const onlyChanged = document.getElementById('only-changed');
onlyChanged?.addEventListener('change', () => {
  document.querySelectorAll('table.rates').forEach(table => {
    let any = false;
    for (const row of table.tBodies[0].rows) { row.hidden = onlyChanged.checked && !row.querySelector('.changed, .bad'); any ||= !row.hidden; }
    table.closest('section').hidden = !any;
  });
});
