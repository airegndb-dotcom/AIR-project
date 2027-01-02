// Adds the "Upload file" column to the sheet's work list, and saves its rows. The sheet file itself is not
// changed: this works through the same buttons and boxes a person would use.
(() => {
  const script = document.currentScript, $ = id => document.getElementById(id);
  const body = $('dcBody'), editor = $('dcEditor'), add = $('dcAdd');
  if (!body || !editor || !add || !window.__dcRows) { window.__workListScript = true; return; } // a sheet without a work list
  const box = name => editor.querySelector(`[data-f="${name}"]`);
  const label = name => box(name).closest('.field').querySelector('label').textContent.replace(/\s*\(required\)/, '');
  const el = (tag, props = {}, ...children) => {
    const node = Object.assign(document.createElement(tag), props);
    node.append(...children);
    return node;
  };
  const button = (text, onclick) => el('button', { type: 'button', className: 'btn-reset', textContent: text, onclick });
  const rows = window.__dcRows(); // the sheet's own list, changed by the sheet itself
  const MAX_FILE = 15 * 1024 * 1024; // the same as in reader.py
  let busy = false;
  // Signing in again in another tab changes the token, so the newest one is used. The server
  // refuses the request if that was a different login from the one that opened this page.
  const headers = () => ({
    'X-CSRFToken': document.cookie.match(/(?:^|; )csrftoken=([^;]+)/)?.[1] || script.dataset.token,
    'X-Sheet-User': script.dataset.user,
    'X-Sheet-Mark': script.dataset.mark,
  });

  document.head.append(el('style', { textContent:
    '#upState{align-self:center;font-size:13px}#upState.up-bad{color:var(--red);font-weight:600}.up-cell{white-space:nowrap}.up-cell small{display:block;max-width:150px;overflow:hidden;text-overflow:ellipsis;margin-top:3px}' +
    '#upPanel{border:2px solid var(--navy);border-radius:8px;padding:10px 14px;margin:14px 0;font-size:13px}' +
    '#upPanel section+section{border-top:1px solid var(--line);margin-top:10px;padding-top:10px}#upPanel p{margin:4px 0}' +
    '#upPanel .up-warn{color:var(--red);font-weight:600}#upPanel ul{margin:4px 0;padding-left:20px}#upPanel li{margin:4px 0;overflow-wrap:anywhere}' +
    '#upPanel pre{white-space:pre-wrap;max-height:260px;overflow:auto;background:#fff;border:1px solid var(--line);padding:8px}' }));
  const picker = el('input', { type: 'file', multiple: true, hidden: true, accept: '.pdf,.docx,.txt,.jpg,.jpeg,.png,.tif,.tiff,.bmp,.webp' });
  const panel = el('div', { id: 'upPanel', hidden: true });
  panel.setAttribute('role', 'status');
  document.body.append(picker);
  editor.before(panel); // not inside, so that it also shows when no row is open

  // ---- The column ----
  const heading = body.closest('table').querySelector('thead tr');
  heading.insertBefore(el('th', { textContent: 'Upload file' }), heading.children[2]);
  const decorate = () => {
    for (const row of body.rows) {
      if (!row.matches('.dc-row')) { row.cells[0].colSpan = 11; continue; }
      if (row.querySelector('.up-cell')) continue;
      const names = rows[row.dataset.i].files || [];
      const cell = el('td', { className: 'up-cell' }, button(names.length ? 'Upload more' : 'Upload', event => {
        event.stopPropagation();
        choose(row);
      }));
      if (names.length) cell.append(el('small', { textContent: '✓ ' + names.join(', '), title: names.join('\n') }));
      row.insertBefore(cell, row.children[2]);
    }
  };
  new MutationObserver(decorate).observe(body, { childList: true });
  decorate();
  const fresh = button('Upload to new row', () => choose(null));
  add.after(fresh);

  // ---- Reading ----
  // Without a row, one is added for the first file that something was found in.
  function choose(row) {
    if (busy) return;
    picker.value = '';
    picker.onchange = async () => {
      const chosen = [...picker.files];
      if (!chosen.length) return;
      if (row) body.querySelector(`tr[data-i="${row.dataset.i}"]`)?.click();
      panel.replaceChildren();
      panel.hidden = false;
      panel.scrollIntoView({ block: 'nearest' });
      const hold = on => { busy = panel.inert = editor.inert = body.inert = fresh.disabled = add.disabled = on; };
      hold(true); // keeps the row open until it is filled
      try {
        let open = !!row;
        for (const file of chosen) open = await read(file, open);
      } finally {
        hold(false);
      }
    };
    picker.click();
  }

  // Returns whether a row is open to fill in.
  async function read(file, open) {
    const part = el('section', {}, el('p', {}, el('b', { textContent: file.name })), el('p', { textContent: 'Reading… a scan can take a minute.' }));
    panel.append(part);
    const say = (text, className = '') => part.append(el('p', { textContent: text, className }));
    let answer;
    try {
      if (file.size > MAX_FILE) throw new Error('This file is larger than 15 MB. Scan it at a lower quality or split it.');
      const form = new FormData();
      form.append('file', file);
      const reply = await sent(form, part);
      if (!reply) return open;
      answer = await reply.json();
      if (!reply.ok) throw new Error(answer.error);
    } catch (error) {
      part.lastChild.remove();
      say(error instanceof TypeError || error instanceof SyntaxError || !error.message ? 'Could not read the file. Check the connection, or sign in again.' : error.message, 'up-warn');
      return open;
    }
    part.lastChild.remove();
    answer.notes.forEach(note => say(note));
    const { fields } = answer;
    if (!open && !Object.keys(fields).length) {
      say('No work list details were found in this file, so no row was added. Press + Add document and type them.');
      part.append(details(answer.text));
      return false;
    }
    if (!open) { add.disabled = false; add.click(); add.disabled = true; }
    const tp = box('tp').value.trim();
    const other = tp && fields.tp && fields.tp.toUpperCase() !== tp.toUpperCase();
    if (other) {
      say(`This file is for ${fields.tp}, but this row is ${tp}. Nothing was filled in.`, 'up-warn');
      const anyway = button('Fill in anyway', () => { anyway.remove(); delete fields.tp; fill(part, fields, file.name); });
      part.append(anyway);
    } else fill(part, fields, file.name);
    part.append(details(answer.text));
    return true;
  }
  // Another file is being read (429): this one is sent again until it is its turn. The panel
  // cannot be clicked meanwhile, so Cancel stands above it. Returns nothing after Cancel.
  async function sent(form, part) {
    const say = text => { part.lastChild.textContent = text; }, reading = part.lastChild.textContent;
    const stop = new AbortController(), cancel = button('Cancel', () => stop.abort());
    cancel.id = 'upCancel';
    try {
      for (;;) {
        const started = setTimeout(say, 1500, reading); // a refusal comes sooner
        const reply = await fetch(script.dataset.url, { method: 'POST', body: form, redirect: 'error', headers: headers(), signal: stop.signal })
          .finally(() => clearTimeout(started));
        // While the server restarts, the proxy answers with a page of its own.
        if (reply.status >= 500) throw new Error('The server is not ready. Try again in a minute.');
        if (reply.status !== 429) return reply;
        say('Waiting for another file to finish…');
        if (!cancel.isConnected) panel.before(cancel);
        await new Promise(done => { setTimeout(done, 3000); stop.signal.addEventListener('abort', done); });
      }
    } catch (error) {
      if (!stop.signal.aborted) throw error;
      say('Cancelled. This file was not read.');
      return null;
    } finally {
      cancel.remove();
    }
  }
  const details = text => el('details', {}, el('summary', { textContent: 'Show the text that was read' }), el('pre', { textContent: text }));

  // ---- Filling in ----
  const set = (name, value) => {
    box(name).value = value;
    box(name).dispatchEvent(new Event('input', { bubbles: true }));
  };
  // The letters of every script, their signs and the numbers count. So does what stands between
  // two numbers ("45/2", "1.25", "45, 46"), but not the comma of "1,200", nor spaces and other signs.
  const bare = text => text.normalize('NFC').toLowerCase()
    .replace(/(?<![\d/.,])\d{1,3}(?:,\d{2,3})*,\d{3}(?![\d/,])/g, number => number.replaceAll(',', ''))
    .replace(/(?<=\p{N})\s+(?=\p{N})/gu, '_')
    .replace(/(?<=[\p{L}\p{M}\p{N}])\s*([/,.–-])\s*(?=\p{N})/gu, (all, sign, at, whole) =>
      sign !== '/' && !/\p{N}[\p{L}\p{M}]*$/u.test(whole.slice(0, at)) ? '' : sign === '–' ? '-' : sign)
    .replace(/[^\p{L}\p{M}\p{N}/.,_-]|[/.,-](?!\p{N})/gu, '');
  const same = (a, b) => bare(a) === bare(b);

  function fill(part, fields, fileName) {
    const filled = [], differ = [], title = () => $('dcEdTitle').textContent.split(' — ').pop();
    for (const [name, value] of Object.entries(fields)) {
      if (!box(name)) continue;
      const now = box(name).value.trim();
      if (!now) { set(name, value); filled.push([name, value]); }
      else if (!same(now, value)) differ.push([name, value, now]);
    }
    const item = rows[parseInt(title(), 10) - 1];
    item.files = [...new Set([...(item.files || []), fileName])];
    body.querySelectorAll('.up-cell').forEach(cell => cell.remove());
    decorate();
    changed();
    const row = title(), here = () => title() === row || (alert('Open the same row first.'), false);
    if (filled.length) {
      const list = el('ul', {}, ...filled.map(([name, value]) => el('li', {}, el('b', { textContent: label(name) + ': ' }), value)));
      const undo = button('Undo', () => {
        if (!here()) return;
        filled.forEach(([name, value]) => { if (box(name).value === value) set(name, ''); });
        list.remove();
        undo.replaceWith('Undone.');
      });
      part.append(el('p', { textContent: `Filled in ${filled.length} field${filled.length > 1 ? 's' : ''}. Please check them:` }), list, undo);
    }
    if (differ.length) {
      part.append(el('p', { textContent: 'Different from what is already in the row, so not changed:' }), el('ul', {}, ...differ.map(([name, value, now]) => {
        const use = button('Use this', () => { if (here()) { set(name, value); use.replaceWith('✓ used'); } });
        return el('li', {}, el('b', { textContent: label(name) + ': ' }), `row has “${now}”, file has “${value}” `, use);
      })));
    }
    if (!filled.length && !differ.length) part.append(el('p', { textContent: Object.keys(fields).length ? 'Everything found is already in the row.' : 'No work list details were found in this file. Type them in the row.' }));
  }

  // ---- Saving ----
  const known = new Map(); // row -> what the server has
  const state = el('span', { id: 'upState' });
  state.setAttribute('role', 'status');
  let timer, saving = false, mode = '', retry = false;
  const off = !script.dataset.save, atStart = JSON.stringify(rows); // off: this work list cannot be saved

  const content = row => JSON.stringify({ ...row, _key: undefined, _version: undefined });
  const blank = row => !Object.values(row).some(value => typeof value === 'string' && value.trim());
  const now = row => (rows.includes(row) ? content(row) : 'null');
  const isRefused = row => known.get(row)?.refused?.text === now(row); // until it is changed
  const pending = () => [
    ...rows.filter(row => known.has(row) ? known.get(row).text !== content(row) || known.get(row).unsure?.length : !blank(row)).map(row => [row, false]),
    ...[...known.keys()].filter(row => !rows.includes(row)).map(row => [row, true]),
  ].filter(([row]) => !known.get(row)?.stuck && !isRefused(row));
  const stuck = () => [...known].find(([, item]) => item.stuck);
  const refused = () => [...known].find(([row]) => isRefused(row));
  const unsaved = () => off ? JSON.stringify(rows) !== atStart : pending().length > 0 || !!stuck() || !!refused();
  // kind: '' when all is saved, else saving, failed, clash, refused or off. The line at the top of the
  // sheet shows it on every tab, see sheet-store.js.
  function show(text, kind = '') {
    mode = window.__workListState = kind;
    state.textContent = text;
    state.className = kind && kind !== 'saving' ? 'up-bad' : '';
    window.__showSaving?.();
  }

  function changed() {
    clearTimeout(timer);
    if (off) return;
    if (!pending().length) { if (!saving && (mode === 'saving' || mode === 'refused')) settled(); return; } // typed and taken back
    show('Saving…', 'saving');
    timer = setTimeout(save, 700);
  }

  async function send(row, gone) {
    const item = known.get(row) || { key: crypto.randomUUID(), version: 0, text: '' };
    known.set(row, item);
    // unsure: what was sent without an answer. It may have arrived, and that is no clash.
    const text = content(row), sent = gone ? 'null' : text, unsure = (item.unsure || []).slice(-3);
    item.unsure = [...unsure, sent];
    const data = JSON.stringify({ key: item.key, version: item.version, delete: gone, row: JSON.parse(text), prev: unsure.map(x => JSON.parse(x)) });
    const reply = await fetch(script.dataset.save, {
      method: 'POST', redirect: 'error', keepalive: new Blob([data]).size < 50000, // a browser refuses it for more
      headers: { 'Content-Type': 'application/json', ...headers() },
      body: data,
    });
    const answer = await reply.json();
    if (reply.ok || reply.status === 409) item.unsure = []; else if (reply.status === 400) item.unsure = unsure;
    if (reply.status === 409) { item.stuck = answer; return; }
    if (reply.status === 400) { item.refused = { text: sent, error: answer.error }; return; } // the others still go
    if (!reply.ok) throw Object.assign(new Error(answer.error), { status: reply.status });
    item.version = answer.version;
    item.text = text;
    item.refused = null;
    if (gone) known.delete(row);
  }

  async function save() {
    if (saving || off) return;
    saving = true;
    clearTimeout(timer);
    try {
      for (let list = pending(); list.length; list = pending()) for (const [row, gone] of list) await send(row, gone);
      settled();
    } catch (error) {
      retry = error.status !== 403; // another login: asking again would only keep that one signed in
      const reason = error instanceof TypeError || error instanceof SyntaxError ? 'Check the connection, or sign in again in another tab.' : error.message;
      show('Not saved. ' + reason + ' ', 'failed');
      state.append(button('Try again', save));
    } finally {
      saving = false;
    }
  }

  // Two people changed one row: nothing is lost until this person has chosen. Several rows can
  // wait at once, so they are asked about one by one, and "saved" is only said after the last.
  function settled() {
    const next = stuck(), no = refused();
    if (!next && no) return show(`NOT SAVED: ${no[0].tp?.slice(0, 40) || 'row ' + (rows.indexOf(no[0]) + 1)}. ${no[1].refused.error}`, 'refused');
    if (!next) return show('✓ All changes saved');
    const [row, item] = next, theirs = item.stuck;
    show(`${theirs.who} also changed ${row.tp || 'this row'}${theirs.row ? '' : ' (deleted it)'}. Your version is not saved. `, 'clash');
    const done = () => { item.version = theirs.version; item.stuck = null; };
    state.append(
      button('Keep mine', () => { done(); save(); }),
      ' ',
      button('Use theirs', () => {
        done();
        const at = rows.indexOf(row);
        if (theirs.row) {
          delete row.files;
          Object.assign(row, theirs.row);
          item.text = content(row);
          if (at < 0) rows.push(row);
        } else {
          known.delete(row);
          if (at >= 0) rows.splice(at, 1);
        }
        $('dcClose').click(); // redraws the list
        save();
      }),
    );
  }

  fresh.after(state);
  if (off) show(`The Work List cannot be saved. Tell your administrator. ${script.dataset.problem}`, 'off');
  else {
    for (const row of rows) {
      if (row._key) known.set(row, { key: row._key, version: row._version, text: content(row) });
    }
    const hint = [...body.closest('.card').querySelectorAll('.dc-hint')].pop();
    if (hint) hint.textContent = 'Click a row to view and edit it below. Changes are saved automatically for your office.';
    new MutationObserver(changed).observe(body, { childList: true });
    addEventListener('online', () => { if (pending().length) save(); });
    addEventListener('pagehide', () => { if (pending().length) save(); });
    setInterval(() => { if (mode === 'failed' && retry) save(); }, 30000);
  }
  window.__workListWaits = () => { // asked by sheet-store.js before the page opens again
    if (pending().length) save();
    return unsaved();
  };
  addEventListener('beforeunload', event => { if (unsaved()) { save(); event.preventDefault(); } });

  // The result belongs to one row, so it goes away when another row is opened.
  let shown = '';
  new MutationObserver(() => {
    const row = $('dcEdTitle').textContent.split(' — ').pop();
    if ((row !== shown || editor.hidden) && !busy) panel.hidden = true;
    shown = editor.hidden ? '' : row;
  }).observe(editor, { childList: true, subtree: true, attributeFilter: ['hidden'] });
  window.__workListScript = true; // see LOAD_CHECK in sheetstore.py
})();
