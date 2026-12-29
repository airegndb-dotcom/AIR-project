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
  const refresh = async () => {
    const mine = ++latest;
    if (!form.elements.start_date.value || !form.elements.end_date.value) return;
    let html = '<p class="err">Could not update the figures. Check your connection, or sign in again.</p>';
    token();
    try {
      const answer = await fetch(form.dataset.preview, { method: 'POST', body: new FormData(form), redirect: 'error' });
      if (answer.ok) html = await answer.text();
    } catch { /* shows the message above */ }
    if (mine === latest) result.innerHTML = html; // our own server's escaped template
  };
  const later = () => { show(); clearTimeout(timer); timer = setTimeout(refresh, 300); };
  form.addEventListener('input', later);
  form.addEventListener('submit', token);
  form.addEventListener('click', e => {
    if (e.target.id === 'add-pay') document.getElementById('payments').append(document.getElementById('pay-row').content.cloneNode(true));
    else if (e.target.classList.contains('remove')) e.target.closest('.pay').remove();
    else return;
    later();
  });
  show();
  refresh();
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
  let saved = true;
  rates.addEventListener('input', e => {
    saved = false;
    if (e.target.dataset.old) { show(e.target); count(); }
  });
  rates.addEventListener('submit', () => { saved = true; });
  addEventListener('beforeunload', e => { if (!saved) e.preventDefault(); });
  // The browser may put back what was typed before a reload.
  addEventListener('pageshow', () => { boxes.forEach(show); count(); });
}
