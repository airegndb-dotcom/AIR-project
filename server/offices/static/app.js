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
