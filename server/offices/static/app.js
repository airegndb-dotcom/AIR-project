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
document.querySelector('.errors')?.focus();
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
  box.onclose = () => { box.remove(); button.focus(); };
  row.append(no, yes); box.append(heading, text, row); document.body.append(box);
  box.showModal();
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
  const from = document.querySelector(button.dataset.copy), label = button.querySelector('span'), before = label.dataset.before ??= label.textContent;
  let done = true;
  try { await navigator.clipboard.writeText(from.textContent); } catch {
    // The clipboard is closed to pages without HTTPS, so the text is selected and copied as by hand.
    getSelection().selectAllChildren(from);
    done = document.execCommand('copy');
  }
  label.setAttribute('role', 'status');
  label.textContent = done ? 'Copied' : 'Press Ctrl+C to copy';
  setTimeout(() => { label.textContent = before; }, 2500);
}));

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
  // Signing in again in another tab changes this value, so the newest one is used.
  const token = () => {
    const now = document.cookie.match(/(?:^|; )csrftoken=([^;]+)/);
    if (now) form.elements.csrfmiddlewaretoken.value = now[1];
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
    token();
    try {
      const answer = await fetch(form.dataset.preview, { method: 'POST', body: new FormData(form), redirect: 'error' });
      if (answer.ok) html = await answer.text();
    } catch { /* shows the message above */ }
    if (mine !== latest) return;
    result.innerHTML = html; // our own server's escaped template
    total();
  };
  const later = () => { show(); clearTimeout(timer); timer = setTimeout(refresh, 300); };
  // Before saving, it is checked that the person is still signed in. Otherwise the sign-in page
  // would open in place of the form, and everything typed would be lost.
  const notSent = document.getElementById('not-sent');
  let checking = false, checked = false, typed = false;
  form.addEventListener('submit', async e => {
    if (checked) { token(); typed = checked = false; return; }
    e.preventDefault(); e.stopPropagation();
    if (checking) return;
    checking = true;
    let problem = '';
    try {
      const answer = await fetch(form.dataset.session, { method: 'HEAD', redirect: 'manual', cache: 'no-store' });
      if (answer.type === 'opaqueredirect') problem = 'You were signed out. Sign in again in another tab, then press Save.';
    } catch { problem = 'There is no connection to the server. Nothing was saved yet. Check it, then press Save again.'; }
    checking = false;
    notSent.hidden = !problem; notSent.textContent = problem;
    if (!problem) { checked = true; form.requestSubmit(e.submitter); }
  });
  form.addEventListener('input', () => { typed = true; later(); });
  document.addEventListener('click', e => {
    const link = e.target.closest('.leave');
    if (!link || !typed || e.ctrlKey || e.metaKey) return;
    e.preventDefault();
    const go = (link.matches('a') ? link : link.querySelector('a')).href;
    Object.assign(link.dataset, { confirm: 'Leave without saving?', confirmText: 'What you typed on this page will be lost.', confirmYes: 'Discard and leave', confirmNo: 'Keep editing' });
    ask(link, () => { location.href = go; });
  });
  form.addEventListener('click', e => {
    if (e.target.closest('#add-pay')) document.getElementById('payments').append(document.getElementById('pay-row').content.cloneNode(true));
    else if (e.target.classList.contains('remove')) e.target.closest('.pay').remove();
    else return;
    typed = true; later();
  });
  show();
  total();
  refresh();
}
