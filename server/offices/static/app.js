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
// Back and Forward show a page as the server has it now, never as this browser kept it: another
// person may have signed in or saved since, and a form half filled again gives wrong figures.
// autocomplete="off" asks the browser not to fill the forms, and the reset does not rely on it.
let refilled = false, touched = false;
// A form that was refused is not sent again by Reload or Back: its address is opened instead.
// The page with a new password names another address, which says that it was shown only once.
history.replaceState(null, '', document.querySelector('[data-address]')?.dataset.address ?? location.href);
document.addEventListener('input', () => { touched = true; }, true);
window.addEventListener('pageshow', e => {
  if (e.persisted) { refilled = true; location.reload(); }
  // Only then can a browser fill a form. On a page that was opened, someone may type before this runs.
  else if (!touched && performance.getEntriesByType('navigation')[0]?.type !== 'navigate') document.querySelectorAll('form[autocomplete=off]').forEach(x => x.reset());
});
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
  const say = text => {
    notSent.hidden = !text; notSent.textContent = text;
    if (text) document.querySelectorAll('.msg.success').forEach(x => x.remove()); // an older "saved"
  };
  let stopped = false;
  const wrongBoxes = () => [...form.elements].filter(x => x.validity && (x.validity.badInput || x.validity.customError));
  let checking = false, checked = false, leaving = false;
  form.addEventListener('submit', async e => {
    if (checked) { token(form); checked = false; return; }
    e.preventDefault(); e.stopPropagation();
    if (checking) return;
    // A box that the browser cannot read is sent as an empty one, so it stops here.
    const wrong = wrongBoxes(); unmark();
    if (wrong.length) {
      form.dispatchEvent(new Event('stopped'));
      wrong.forEach(x => { x.setAttribute('aria-invalid', 'true'); if (x.validity.badInput) x.dataset.stopped = ''; });
      say(`Nothing was saved. ${wrong[0].validity.customError ? wrong[0].validationMessage : 'This date is not complete: ' + (wrong[0].labels[0]?.textContent.trim() || 'the marked box') + '.'}`);
      stopped = true; wrong[0].focus(); return;
    }
    checking = true;
    let problem = '';
    try {
      const answer = await fetch(form.dataset.session, { method: 'HEAD', redirect: 'manual', cache: 'no-store' });
      if (answer.type === 'opaqueredirect') problem = 'You were signed out. Sign in again in another tab, then press Save.';
      else if (answer.status === 403) problem = 'Someone else has signed in on this browser. Sign in again with your own login in another tab, then press Save.';
    } catch { problem = 'There is no connection to the server. Nothing was saved yet. Check it, then press Save again.'; }
    checking = false;
    say(problem);
    if (!problem) { checked = true; form.requestSubmit(e.submitter); }
  });
  const unmark = () => form.querySelectorAll('[data-stopped]').forEach(x => { x.removeAttribute('data-stopped'); x.removeAttribute('aria-invalid'); });
  form.addEventListener('input', () => { if (stopped && !wrongBoxes().length) { stopped = false; unmark(); say(''); } });
  form.addEventListener('input', e => { if (e.target.name) form.dataset.unsaved = ''; }); // not "Only changed rates"
  // What was typed before this script was there counts too.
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
  addEventListener('beforeunload', e => { if ('unsaved' in form.dataset && !leaving && !refilled) e.preventDefault(); leaving = false; });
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
  label.textContent = done ? 'Copied' : 'Could not copy. Select the text above and press Ctrl+C.';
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
    bar.querySelector('[role=status]').textContent = !found ? 'Nothing found. Check the spelling.' : input.value.trim() ? `${found} of ${rows.length}` : '';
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
    // One that is wrong stays in view, or saving would be refused for a box that nobody sees.
    const field = (name, used) => { const box = form.elements[name]; box.closest('.field').hidden = !used && box.getAttribute('aria-invalid') !== 'true'; };
    field('maint_fixed', fixed); field('maint_rate', !fixed);
  };
  // The total stays in view beside the save button.
  const total = () => {
    const now = result.querySelector('.stats .main b'), bar = document.getElementById('live-total');
    bar.textContent = now ? 'Total payable ' : '';
    if (now) bar.append(now.cloneNode(true));
    reach();
  };
  // What is wrong stands under its box, as after a refused save. A date is not marked while the form is being filled in.
  const say = (box, text) => {
    const row = box.closest('.field,.pay'); let note = row.querySelector('.err');
    if (text && !note && box.type === 'date') return;
    row.classList.toggle('bad', !!text);
    if (!text) { note?.remove(); box.removeAttribute('aria-invalid'); } else {
      if (!note) { note = document.createElement('div'); note.className = 'err'; if (row.matches('.pay')) row.append(note); else box.after(note); }
      note.id = box.id + '_error'; if (note.textContent.trim() !== text) { note.innerHTML = '<span></span>'; note.firstChild.textContent = text; }
      box.setAttribute('aria-invalid', 'true');
    }
    const ids = [text && note.id, document.getElementById(box.id + '_helptext')?.id].filter(Boolean).join(' ');
    if (ids) box.setAttribute('aria-describedby', ids); else box.removeAttribute('aria-describedby');
  };
  const refresh = async () => {
    const mine = ++latest;
    let html = '<p class="err">Could not update the figures. Check your connection, or sign in again.</p>';
    token(form);
    try {
      const answer = await fetch(form.dataset.preview, { method: 'POST', body: new FormData(form), redirect: 'error' });
      if (answer.ok) html = await answer.text();
    } catch { /* shows the message above */ }
    if (mine !== latest) return;
    result.innerHTML = html; // our own server's escaped template
    // The boxes named there are marked, and the others are not any more.
    const wrong = new Map([...result.querySelectorAll('.err a')].map(a => [a.hash.slice(1), a.dataset.said || a.textContent.replace(/^Payment \d+: /, '')]));
    for (const box of form.querySelectorAll('[inputmode],[type=date]')) say(box, wrong.get(box.id));
    show(); total();
  };
  const number = () => document.querySelectorAll('#payments [name=pay_amount]').forEach((x, i) => { x.id = 'pay-' + (i + 1); });
  const later = () => { show(); clearTimeout(timer); timer = setTimeout(refresh, 300); };
  keepTyped(form);
  form.addEventListener('input', later);
  form.addEventListener('reset', later);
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
    number();
    form.dataset.unsaved = ''; later();
  });
  // A box that holds 0 is replaced by typing, wherever it is clicked: never 50000 for 5000.
  for (const type of ['focusin', 'click']) form.addEventListener(type, e => { if (e.target.inputMode === 'decimal' && e.target.value === '0') e.target.select(); });
  total();
  later();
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
  const boxes = [...rates.querySelectorAll('input[data-old]')], rule = new RegExp(rates.dataset.number, 'i');
  // The number in a text, or NaN. The rule comes from the server (amounts.py), so both read the same.
  const read = text => { const m = rule.exec(text.trim()); return m ? +((m[1] && '-') + m[2].replace(/[^0-9]/g, '') + (m[3] || '')) : NaN; };
  const note = (now, old) => {
    if (now === old) return 'No change';
    const by = Math.abs(now - old), sign = now > old ? '+' : '−', tenths = Math.floor((by * 2000 + old) / (2 * old));
    return `${sign}₹ ${by} (${sign}${Math.floor(tenths / 10)}.${tenths % 10}%)`;
  };
  const show = box => {
    const now = read(box.value), good = Number.isInteger(now) && now >= 1 && now <= 999999, text = box.nextElementSibling;
    text.textContent = good ? note(now, +box.dataset.old) : 'Whole rupees only, like 2130';
    text.className = good && now !== +box.dataset.old ? 'changed' : '';
    box.parentElement.classList.toggle('bad', !good);
    box.setCustomValidity(good ? '' : 'A marked rate is not a whole number of rupees, like 2130 or 2,130.');
    if (good) box.removeAttribute('aria-invalid'); else box.setAttribute('aria-invalid', 'true');
  };
  const count = () => { document.getElementById('rate-count').textContent = `${boxes.filter(b => read(b.value) !== +b.dataset.old).length} of ${boxes.length} rates changed`; };
  rates.addEventListener('input', e => {
    if (e.target.dataset.old) { show(e.target); count(); }
  });
  keepTyped(rates);
  // The browser may put back what was typed before a reload.
  addEventListener('pageshow', () => { boxes.forEach(show); count(); });
  rates.addEventListener('stopped', () => showAll());

  // Filling in is like in a spreadsheet: Enter and the arrows move in the column, and a copied block can be pasted.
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
    showAll(); // or rows that are not in view would be filled
    const table = e.target.closest('table');
    let left = 0;
    lines.forEach((line, down) => line.forEach((text, right) => {
      const box = at % 3 + right < 3 && boxes[at + down * 3 + right];
      if (!box || box.closest('table') !== table) { left += !!text.trim(); return; } // never into the next kind of building
      const now = read(text); // what cannot be read stays as it is, and is pointed out
      box.value = Number.isInteger(now) ? now : text.trim(); box.dispatchEvent(new Event('input', { bubbles: true }));
    }));
    if (left) document.getElementById('rate-count').textContent += `. ${left} of the copied cells did not fit in this table and were left out.`;
  });
}
function showAll() {
  if (!onlyChanged?.checked) return;
  onlyChanged.checked = false; onlyChanged.dispatchEvent(new Event('change', { bubbles: true }));
}
const onlyChanged = document.getElementById('only-changed');
onlyChanged?.addEventListener('change', () => {
  document.querySelectorAll('table.rates').forEach(table => {
    let any = false;
    for (const row of table.tBodies[0].rows) { row.hidden = onlyChanged.checked && !row.querySelector('.changed, .bad'); any ||= !row.hidden; }
    table.closest('section').hidden = !any;
  });
});
