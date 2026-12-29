// Arranges the top of the sheet inside the server and gives the inspection page the same look.
// It only moves what is there. Saving is in sheet-store.js.
(() => {
  const $ = id => document.getElementById(id), look = $('srvLook');
  const heading = document.querySelector('.wrap > header.top'), bar = $('svBar'), helps = $('a11yBar'), skip = $('skipMain');
  if (heading && bar && helps) {
    const top = Object.assign(document.createElement('div'), { id: 'srvTop' });
    heading.before(top);
    top.append(heading, bar, helps);
    if (skip) document.body.prepend(skip);
  }
  // A viewer changes nothing, so there is nothing to clear or to restore.
  let start = {};
  try { start = JSON.parse($('srvData').textContent); } catch { /* an older sheet */ }
  if (start.edit === false) for (const id of ['svClear', 'svUp', 'svUndo']) $(id)?.style.setProperty('display', 'none', 'important');
  $('biFrame')?.addEventListener('load', function () {
    const page = this.contentDocument;
    if (!page?.querySelector('.wrap')) return;
    page.head.append(Object.assign(page.createElement('link'), { rel: 'stylesheet', href: look.href }));
    page.body.classList.add('inspection');
  });
})();
