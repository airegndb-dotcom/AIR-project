// Stands in for the browser's storage, so everything typed in the sheet is kept on the server.
// It runs before the sheet's own scripts. The sheet itself is not changed. See sheetstore.py.
(() => {
  const script = document.currentScript, start = JSON.parse(document.getElementById('srvData').textContent);
  const session = window.sessionStorage, STASH = 'srvPending', RECORD = 'record';
  // How the page tells that an entry is an earlier one that was changed.
  const NAME = { 'building-inspection-entries': x => x.docFull, todayTokens: x => x.tp, villivakkamSavedEntries: x => x.tp + ' ' + x.time, [RECORD]: x => x.tab + ' ' + x.title };
  const NEWEST_FIRST = 'building-inspection-entries';
  const lists = {}, singles = {}, other = {};
  // text: what the server has. local: what the page has. Both are null when there is nothing.
  const item = (area, { key, version, data }) => {
    const text = data === null ? null : JSON.stringify(data);
    return { area, key, version, text, local: text, stuck: null };
  };
  for (const area in start.lists) {
    lists[area] = start.lists[area].map(x => item(area, x));
    if (area === NEWEST_FIRST) lists[area].reverse();
  }
  for (const area in start.singles) singles[area] = item(area, start.singles[area]);
  // The database may return the parts of an entry in another order, and the server swaps characters
  // that could act as page code, so texts are compared without looking at either.
  const plain = v => typeof v === 'string' ? v.replace(/</g, '‹').replace(/>/g, '›').replace(/"/g, '”').replace(/&/g, '＆')
    : Array.isArray(v) ? v.map(plain) : v && typeof v === 'object' ? Object.keys(v).sort().map(k => [plain(k), plain(v[k])]) : v;
  const same = (a, b) => a === b || (typeof a === 'string' && typeof b === 'string' && JSON.stringify(plain(JSON.parse(a))) === JSON.stringify(plain(JSON.parse(b))));
  const every = () => [...Object.values(lists).flat(), ...Object.values(singles)];

  // ---- Changes that were not sent before the page was reloaded ----
  try {
    const kept = JSON.parse(session.getItem(STASH) || 'null');
    session.removeItem(STASH);
    if (kept && kept.user === start.user && start.edit) for (const old of kept.items) {
      const now = every().find(x => x.key === old.key);
      if (now) {
        if (same(now.text, old.local)) continue;
        // The first half may have arrived just before the page closed. That is no clash.
        if (now.version !== old.version && !old.unsure.some(text => same(now.text, text))) now.stuck = { who: 'Someone', version: now.version, data: now.text === null ? null : JSON.parse(now.text) };
        now.local = old.local;
      } else if (old.local !== null && lists[old.area]) lists[old.area].push({ ...old, version: 0, text: null, sent: undefined, stuck: null });
    }
  } catch { /* a blocked session storage only loses this safety net */ }

  // ---- The storage ----
  // sent: what is on its way to the server at this moment.
  // unsure: what was sent without an answer. It may have arrived, and that is not a clash.
  const changed = x => x.local !== x.text || x.sent !== undefined;
  // The sheet restores a backup, undoes or clears by replacing everything it holds. Here that
  // would undo colleagues' work, so then shared lists only ever grow, and the target figures are
  // only filled in when there are none, or cleared when that is what the person asked for.
  const adding = () => window.__svStop === true;
  const TARGET = 'sheetSave.target', UNDO = 'sheetSave.undo';
  let clearsTarget = false;
  const ask = window.confirm.bind(window);
  window.confirm = text => {
    clearsTarget = false;
    if (/^Restore the backup/.test(text)) text = text.replace('It REPLACES everything now in this browser:', 'Saved now:') + '\n\nOnly your own unfinished forms are replaced. In the lists your office shares, missing entries are added; entries that are already there stay as they are now, and undo does not take the added ones away. Target figures are only filled in if your office has none.';
    text = text.replace('The Work List goes back to its original rows and the unfinished New Entry is cleared. Today Token', 'The unfinished New Entry is cleared. The Work List, Today Token');
    const target = /^Clear "/.test(text) && !!document.querySelector('#target.active');
    if (target) text += '\n\nThese figures are shared: they are cleared for your WHOLE OFFICE.';
    const yes = ask(text);
    clearsTarget = target && yes;
    return yes;
  };
  // The undo copy leaves out what an undo does not put back. It would also be too large.
  function lighter(text) {
    const undo = JSON.parse(text);
    for (const area in lists) delete undo.data[area];
    if (!clearsTarget) delete undo.data[TARGET];
    return JSON.stringify(undo);
  }
  const store = {
    getItem(area) {
      area = String(area);
      if (lists[area]) {
        const rows = lists[area].filter(x => x.local !== null).map(x => x.local);
        return rows.length ? `[${rows.join(',')}]` : null;
      }
      if (singles[area]) return singles[area].local === null ? null : JSON.parse(singles[area].local);
      return Object.hasOwn(other, area) ? other[area] : null;
    },
    setItem(area, value) {
      area = String(area); value = String(value);
      if (area === UNDO) value = lighter(value);
      if (area === TARGET && adding() && singles[area].local !== null) return;
      if (lists[area]) setList(area, JSON.parse(value));
      else if (singles[area]) singles[area].local = JSON.stringify(value);
      else other[area] = value;
      later();
    },
    removeItem(area) {
      area = String(area);
      if (lists[area]) { if (!adding()) setList(area, []); }
      else if (singles[area]) { if (area !== TARGET || !adding() || clearsTarget) singles[area].local = null; }
      else delete other[area];
      later();
    },
  };
  Object.defineProperty(window, 'localStorage', { value: store, configurable: true });

  function setList(area, values) {
    const name = NAME[area], old = lists[area].filter(x => x.local !== null), rest = new Set(old);
    const found = values.map(() => null), texts = values.map(v => JSON.stringify(v));
    const match = test => values.forEach((v, i) => {
      if (found[i]) return;
      for (const x of rest) if (test(x, i)) { found[i] = x; rest.delete(x); return; }
    });
    match((x, i) => x.local === texts[i]);
    match((x, i) => name(JSON.parse(x.local)) === name(values[i]));
    if (adding()) {
      const fresh = values.map((v, i) => i).filter(i => !found[i]).map(i => ({ ...create(area, texts[i]), restored: true }));
      if (area === NEWEST_FIRST) lists[area].unshift(...fresh); else lists[area].push(...fresh);
      return;
    }
    // The number of an entry itself was corrected: same place, same length.
    if (values.length === old.length) values.forEach((v, i) => { if (!found[i] && rest.has(old[i])) { found[i] = old[i]; rest.delete(old[i]); } });
    const kept = values.map((v, i) => {
      const x = found[i] || create(area, texts[i]);
      x.local = texts[i];
      return x;
    });
    for (const x of rest) x.local = null;
    lists[area] = [...kept, ...lists[area].filter(x => x.local === null && (x.text !== null || x.sent !== undefined))];
  }
  const create = (area, local) => ({ area, key: crypto.randomUUID(), version: 0, text: null, local, stuck: null });

  // ---- Sending ----
  let timer, leaving = false, sending = false, failed = '', state = null;
  const waiting = () => start.edit ? every().filter(x => x.local !== x.text && !x.stuck && x.refused?.local !== x.local) : [];
  // A browser lets only 64 KB in all arrive after the page is closed.
  const SMALL = 15000, ALL = 50000;
  const headers = () => ({
    'Content-Type': 'application/json',
    'X-CSRFToken': document.cookie.match(/(?:^|; )csrftoken=([^;]+)/)?.[1] || script.dataset.token,
    'X-Sheet-User': String(start.user),
  });
  function later() {
    clearTimeout(timer);
    if (leaving) return leave();
    if (waiting().length) timer = setTimeout(flush, 500);
    show();
  }
  async function send(x) {
    const local = x.local, unsure = (x.unsure || []).slice(-3), body = JSON.stringify({ area: x.area, key: x.key, version: x.version, data: JSON.parse(local), restored: x.restored, prev: unsure.map(text => JSON.parse(text)) });
    x.sent = local;
    x.unsure = [...unsure, local];
    x.small = leaving || new Blob([body]).size < SMALL;
    try {
      const reply = await fetch(script.dataset.url, { method: 'POST', redirect: 'error', keepalive: x.small, headers: headers(), body });
      const answer = await reply.json();
      x.unsure = [];
      if (reply.status === 409) { x.stuck = answer; return; }
      if (reply.status === 423) { x.stuck = { locked: answer.error }; return; }
      if (reply.status === 400) { x.refused = { local, error: answer.error }; return; } // the others still go
      if (!reply.ok) throw new Error(answer.error);
      x.version = answer.version;
      x.text = local;
      if (answer.key) { // it was here already
        x.key = answer.key;
        x.text = JSON.stringify(answer.data);
        if (x.local === local) x.local = x.text;
      }
    } finally {
      x.sent = undefined;
    }
  }
  async function flush() {
    if (sending) return;
    sending = true;
    clearTimeout(timer);
    failed = '';
    try {
      for (let list = waiting(); list.length; list = waiting()) for (const x of list) await send(x);
    } catch (error) {
      failed = error instanceof TypeError || error instanceof SyntaxError ? 'Check the connection, or sign in again in another tab.' : error.message;
    } finally {
      sending = false;
    }
    show();
  }

  // ---- What the person sees ----
  const button = (text, onclick) => Object.assign(document.createElement('button'), { type: 'button', className: 'btn-reset', textContent: text, onclick });
  const title = x => {
    const data = JSON.parse(x.local ?? x.text);
    return NAME[x.area] ? data.title || data.docFull || data.tp || 'an entry' : x.area === 'sheetSave.target' ? 'the target figures' : 'your unfinished form';
  };
  function say(text, bad, ...buttons) {
    if (!state) return;
    if (state.dataset.text === text) return; // keeps the buttons in place while typing
    state.dataset.text = text;
    state.replaceChildren(text + ' ', ...buttons);
    state.style.color = bad ? 'var(--red)' : '';
  }
  function show() {
    const x = every().find(x => x.stuck), no = every().find(x => x.refused && x.refused.local === x.local);
    if (!start.edit) say('View only. Nothing you type here is saved.');
    else if (failed) say('NOT SAVED. ' + failed, true, button('Try again', flush));
    else if (x?.stuck.locked) say(x.stuck.locked + ' Your change was not saved. To keep it, save it under another number or name first.', true, button('Discard my change', () => reload(() => { x.local = x.text; })));
    else if (x) say(`${x.stuck.who} also changed ${title(x)}. Your version is not saved.`, true,
      button('Keep mine', () => { x.version = x.stuck.version; x.key = x.stuck.key || x.key; x.stuck = null; flush(); }),
      button('Use theirs', () => reload(() => { x.local = x.text = x.stuck.data === null ? null : JSON.stringify(x.stuck.data); x.stuck = null; })));
    else if (no) say(`NOT SAVED: ${title(no)}. ${no.refused.error}`, true);
    else if (waiting().length) say('Saving…');
    else say('✓ Saved on the server');
  }
  // The sheet read its lists at the start, so it has to start again to show other ones. It would
  // save its old copy while closing, so nothing more is taken from it.
  function reload(change) {
    window.dispatchEvent(new Event('pagehide')); // makes the sheet store what is on screen now
    try { document.getElementById('biFrame').contentWindow.__biSave(); } catch { /* not opened */ }
    change();
    store.setItem = store.removeItem = () => {};
    location.reload();
  }
  function stash() {
    const items = start.edit ? every().filter(changed).map(({ area, key, version, local, unsure, restored }) => ({ area, key, version, local, unsure: unsure || [], restored })) : [];
    try { if (items.length) session.setItem(STASH, JSON.stringify({ user: start.user, items })); else session.removeItem(STASH); return true; } catch { return false; }
  }

  // ---- Opening something from the Records page ----
  const wanted = start.open && lists[start.open.area].find(x => x.key === start.open.key);
  let tab = '';
  if (start.open) history.replaceState(null, '', location.pathname);
  if (wanted && start.open.area === RECORD) {
    const saved = JSON.parse(wanted.local), draft = singles['sheetSave.' + saved.tab];
    const text = JSON.stringify(saved.text), what = saved.tab === 'target' ? 'the target figures your whole office sees now' : 'what is now in this tab';
    if (draft.local === null || draft.local === text || confirm(`Open “${saved.title}”?\n\nIt replaces ${what}. To keep that, press Cancel and use Save to office first.`)) draft.local = text;
    tab = saved.tab;
  } else if (wanted) tab = start.open.area === 'building-inspection-entries' ? 'buildInsp' : 'docCheck';

  document.addEventListener('DOMContentLoaded', () => {
    const $ = id => document.getElementById(id), bar = $('svBar');
    if (!bar) return;
    try { parent.history.replaceState(null, '', parent.location.pathname); } catch { /* not in a frame */ }
    // On a phone only the row of tabs moves sideways, not the whole page.
    document.head.append(Object.assign(document.createElement('style'), { textContent: '@media(max-width:900px){nav.tabs{overflow-x:auto}nav.tabs button{flex:none}}' }));
    for (const hint of document.querySelectorAll('.dc-hint')) if (hint.textContent.startsWith('Saved entries are kept in this browser')) hint.textContent = 'Saved entries are kept on the server for your office. Use Download CSV for a copy of your own.';
    $('svStatus').hidden = true; // it speaks of this browser only
    state = Object.assign(document.createElement('span'), { id: 'srvState' });
    state.setAttribute('role', 'status');
    bar.prepend(state);
    show();
    later();

    // Lease, Legal Heir and Target can be kept under a name, as often as needed.
    const keep = button('Save to office', () => {
      const name = current(), at = 'sheetSave.' + name;
      window.dispatchEvent(new Event('pagehide')); // makes the sheet store what is on screen now
      const text = store.getItem(at);
      if (text === null) return alert('Nothing has been entered in this tab yet.');
      const given = prompt('Save this tab for your office. Number or name:', keep.dataset[name] || '')?.trim();
      if (!given) return;
      const same = lists[RECORD].find(x => x.local !== null && (y => y.tab === name && y.title === given)(JSON.parse(x.local)));
      if (same && !confirm(`“${given}” is already saved. Replace it with what is on screen?`)) return;
      const local = JSON.stringify({ tab: name, title: given, text });
      if (same) same.local = local; else lists[RECORD].push(create(RECORD, local));
      keep.dataset[name] = given;
      later();
    });
    keep.id = 'srvKeep';
    const current = () => ({ lease: 'lease', stampSlab: 'lease', heir: 'heir', target: 'target' })[document.querySelector('.tabpanel.active')?.id];
    const place = () => { keep.hidden = !start.edit || !current(); };
    state.after(keep);
    document.addEventListener('click', e => { if (e.target.closest?.('.tab-btn')) setTimeout(place); });
    if (tab) {
      document.querySelector(`.tab-btn[data-tab="${tab}"]`).click();
      if (start.open.area === RECORD) keep.dataset[tab] = JSON.parse(wanted.local).title;
      else if (start.open.area === 'todayTokens') $('dcTokenBtn').click();
      else if (tab === 'docCheck') $('dcSavedBtn').click();
      else $('biFrame').addEventListener('load', function () {
        const page = this.contentDocument, at = lists[start.open.area].filter(x => x.local !== null).indexOf(wanted);
        page.querySelector('.tab[data-tab="entries"]')?.click();
        page.querySelector(`#entries [data-open="${at}"]`)?.click();
      }, { once: true });
    }
    place();
  });
  // Nothing can be waited for any more: everything is sent at once, and also set aside in case it
  // does not arrive. The inspection page, in its frame, stores its form even later than this.
  const unsent = () => start.edit ? every().filter(x => !x.stuck && x.local !== (x.sent === undefined ? x.text : x.sent)) : [];
  function leave() {
    stash();
    for (const x of unsent()) send(x).catch(() => {});
  }
  // Added late, so it runs after the sheet itself has stored what is on screen.
  addEventListener('DOMContentLoaded', () => addEventListener('pagehide', event => {
    if (!event.isTrusted) return;
    leaving = true;
    leave();
  }));
  addEventListener('pageshow', event => { if (event.persisted) { leaving = false; later(); } });
  // Asks before closing when something cannot arrive in time.
  addEventListener('beforeunload', event => {
    if (!start.edit || (adding() && stash())) return; // the sheet opens again at once and sends the rest
    const size = new Blob(unsent().map(x => x.local ?? '')).size;
    if (failed || size > ALL || every().some(x => x.stuck || (x.refused && x.refused.local === x.local) || (x.sent !== undefined && !x.small))) event.preventDefault();
  });
})();
