// Stands in for the browser's storage, so everything typed in the sheet is kept on the server.
// It runs before the sheet's own scripts. The sheet itself is not changed. See sheetstore.py.
(() => {
  const script = document.currentScript, start = JSON.parse(document.getElementById('srvData').textContent);
  const session = window.sessionStorage, STASH = 'srvPending', RECORD = 'record';
  // The database may return the names in another order.
  const sorted = (key, value) => {
    if (!value || typeof value !== 'object' || Array.isArray(value)) return value;
    return Object.fromEntries(Object.entries(value).sort(([a], [b]) => (a < b ? -1 : 1)));
  };
  // How the page tells that an entry is an earlier one that was changed. Saved entries are never
  // edited, only added and deleted, and two can have the same number and minute. So the whole
  // entry tells them apart.
  const NAME = {
    'building-inspection-entries': x => x.docFull,
    todayTokens: x => x.tp,
    villivakkamSavedEntries: x => JSON.stringify(x, sorted),
    [RECORD]: x => x.tab + ' ' + x.title,
  };
  const nameOf = (area, text) => NAME[area](JSON.parse(text));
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
  // The server swaps characters that could act as page code, so texts are compared without them.
  const swapped = text => text.replace(/</g, '‹').replace(/>/g, '›').replace(/"/g, '”').replace(/&/g, '＆');
  const plain = value => {
    if (typeof value === 'string') return swapped(value);
    if (Array.isArray(value)) return value.map(plain);
    if (!value || typeof value !== 'object') return value;
    return Object.keys(value).sort().map(key => [plain(key), plain(value[key])]);
  };
  const like = text => JSON.stringify(plain(JSON.parse(text)));
  const same = (a, b) => a === b || (typeof a === 'string' && typeof b === 'string' && like(a) === like(b));
  const every = () => [...Object.values(lists).flat(), ...Object.values(singles)];

  const create = (area, local) => ({ area, key: crypto.randomUUID(), version: 0, text: null, local, stuck: null });
  const insert = (area, items) => (area === NEWEST_FIRST ? lists[area].unshift(...items) : lists[area].push(...items));

  // ---- Changes that were not sent before the page was reloaded ----
  function putBack(old) {
    const now = every().find(x => x.key === old.key);
    if (!now) {
      // A restored entry can have arrived while this page was opening. It then has the key of the
      // deleted one that it brought back, and would be here twice.
      const here = x => x.local !== null && nameOf(old.area, x.local) === nameOf(old.area, old.local);
      if (old.restored && lists[old.area]?.some(here)) return;
      if (old.local !== null && lists[old.area]) lists[old.area].push({ ...old, version: 0, text: null, sent: undefined, stuck: null });
      return;
    }
    // With the same version, an earlier text may still be on its way, so this one is sent again.
    if (same(now.text, old.local) && (now.version !== old.version || !old.unsure?.length)) return;
    // The server decides whether that is a clash, an approved entry, or its own earlier text.
    now.version = old.version;
    now.local = old.local;
    now.unsure = old.unsure && [...old.unsure, old.local].slice(-3);
  }
  // A colleague may have deleted entries of a restored backup that the older page still showed.
  function addMissing(restored) {
    const names = {};
    for (const [area, local] of restored) {
      names[area] ||= new Set(lists[area].filter(x => x.local !== null).map(x => nameOf(area, x.local)));
      const name = nameOf(area, local);
      if (names[area].has(name)) continue;
      names[area].add(name);
      insert(area, [{ ...create(area, local), restored: true }]);
    }
  }
  let after = null; // see Clear this tab, below
  try {
    const kept = JSON.parse(session.getItem(STASH) || 'null');
    session.removeItem(STASH);
    if (kept && kept.user === start.user && start.edit) {
      // After the server's data was restored from a backup, version numbers mean something else.
      // With version 0 the server asks which one to keep, if it has another text.
      for (const old of kept.items) putBack(kept.mark === start.mark ? old : { ...old, version: 0, unsure: undefined });
      addMissing(kept.restored || []);
      if (kept.mark === start.mark) after = kept.after || null;
    }
    // The sheet would say "restored" as soon as it opens again. See proven.
    const done = JSON.parse(session.getItem('sheetSave.done') || 'null');
    if (done) session.setItem('sheetSave.done', JSON.stringify({ ...done, text: '' }));
  } catch { /* a blocked session storage only loses this safety net */ }

  // ---- The storage ----
  // sent: what is on its way to the server at this moment.
  // unsure: what was sent without an answer. It may have arrived, and that is not a clash.
  const changed = x => x.local !== x.text || x.sent !== undefined || x.unsure?.length > 0;
  // ---- Clear this tab, Undo, and Restore backup ----
  // In a browser the sheet does these by replacing everything it holds. Here that would undo
  // colleagues' work. So Clear and Undo are done here, for the forms they are about, and Restore
  // only adds to the shared lists. The page opens again after each, and after.does says which one
  // it was: what happened is said when the server has it, and only then the undo copy goes.
  const TARGET = 'sheetSave.target', UNDO = 'sheetSave.undo';
  const FORMS = {
    'sheetSave.lease': { tab: 'lease', name: 'your lease calculation' },
    'sheetSave.heir': { tab: 'heir', name: 'your legal heir chart' },
    'sheetSave.entry': { tab: 'docCheck', name: 'your New Entry' },
    'sheetSave.calc': { tab: 'calc', name: 'your calculator' },
    'sheetSave.inspection': { tab: 'buildInsp', name: 'your inspection form' },
    [TARGET]: { tab: 'target', name: 'the target figures' },
  };
  const OWN = Object.keys(FORMS).filter(area => area !== TARGET);
  const formNames = areas => areas.map(area => FORMS[area].name).join(', ');
  // A form is text inside the storage. In the undo copy it is not, so that the sheet can list it.
  const unpack = local => { const text = JSON.parse(local); try { return JSON.parse(text); } catch { return text; } };
  const pack = data => (data === undefined ? null : JSON.stringify(typeof data === 'string' ? data : JSON.stringify(data)));
  const activeTab = () => document.querySelector('.tabpanel.active')?.id;
  const ask = window.confirm.bind(window);
  window.confirm = text => {
    if (/^Restore the backup/.test(text)) return mayRestore(text);
    if (/^Clear "/.test(text)) return clearTab(text);
    if (/^Undo (clear|restore)\?/.test(text)) return undo(text);
    return ask(text);
  };
  function openAgain(change) {
    try { session.setItem('sheetSave.done', JSON.stringify({ tab: activeTab(), text: '' })); } catch { /* reload says so */ }
    reload(change);
  }
  function clearTab(text) {
    storeScreen();
    const area = Object.keys(FORMS).find(area => FORMS[area].tab === activeTab()), x = singles[area];
    text = text.replace('The Work List goes back to its original rows and the unfinished New Entry is cleared. Today Token',
      'The unfinished New Entry is cleared. The Work List, Today Token');
    if (area === TARGET) text += '\n\nThese figures are shared: they are cleared for your WHOLE OFFICE.';
    if (x.local !== null && singles[UNDO].local !== null) text += '\n\nWhat you cleared or restored before can then no longer be undone.';
    if (!ask(text)) return false;
    openAgain(() => {
      if (x.local !== null) singles[UNDO].local = pack({ at: Date.now(), label: 'Undo clear', data: { [area]: unpack(x.local) } });
      x.local = null;
      after = { does: 'clear', names: formNames([area]), forms: { [area]: null } };
    });
    return false; // the sheet has nothing left to do
  }
  function undo(text) {
    const copy = singles[UNDO].local && unpack(singles[UNDO].local);
    if (!copy) return false;
    storeScreen();
    const clear = /^Undo clear/.test(text), areas = clear ? Object.keys(copy.data).filter(area => FORMS[area]) : OWN;
    const target = areas.includes(TARGET) && singles[TARGET].local !== null && !same(singles[TARGET].local, pack(copy.data[TARGET]));
    const question = clear ? `Undo clear?\n\nThis brings back ${formNames(areas)}. What you typed there since then is lost.`
      : 'Undo restore?\n\nYour own forms become what they were before the backup. What you typed in them since then is lost.';
    const replace = target ? '\n\nYour office has target figures now. Replace them with the ones that were cleared?' : '';
    if (!ask(question + ' The lists of your office stay as they are.' + replace)) return false;
    openAgain(() => {
      for (const area of areas) singles[area].local = pack(copy.data[area]);
      after = { does: clear ? 'undo clear' : 'undo restore', at: copy.at, names: formNames(areas), forms: Object.fromEntries(areas.map(area => [area, singles[area].local])) };
    });
    return false;
  }
  // The sheet itself puts the backup into the storage, see setItem and removeItem.
  let restoring = null;
  const adding = () => !!restoring && window.__svStop === true;
  function mayRestore(text) {
    restoring = null;
    if (rowsWait()) return false; // the page opens again, which would leave them behind
    text = text.replace('It REPLACES everything now in this browser:', 'Saved now:')
      + '\n\nThe Work List is not restored: it stays as your office has it now.'
      + ' Only your own unfinished forms are replaced. In the other lists your office shares, missing entries are added;'
      + ' entries that are already there stay as they are now, and undo does not take the added ones away.'
      + ' Target figures are only filled in if your office has none.';
    if (!ask(text)) return false;
    restoring = [];
    return true;
  }
  // The last thing the sheet stores for a restore is its undo copy. Undo gives only the forms back.
  function restored(text) {
    const copy = JSON.parse(text);
    for (const area in copy.data) if (!OWN.includes(area)) delete copy.data[area];
    singles[UNDO].local = pack(copy);
    after = { does: 'restore', forms: Object.fromEntries(OWN.map(area => [area, singles[area].local])) };
  }
  // Says what happened, once the server has all of it.
  const unsettled = x => x.stuck || x.sent !== undefined || unanswered(x);
  function proven() {
    if (!after || !state) return;
    const has = (x, text) => same(x.text, text) && x.sent === undefined && !x.unsure?.length;
    for (const area in after.forms) if (has(singles[area], after.forms[area])) delete after.forms[area];
    const open = Object.keys(after.forms);
    if (open.some(area => unsettled(singles[area])) || every().some(x => x.restored && unsettled(x))) return;
    const { does, names, at } = after, copy = singles[UNDO].local && unpack(singles[UNDO].local);
    after = null;
    if (open.length || unreadable()) return; // the person chose the other text: nothing came back
    if (does.startsWith('undo') && copy?.at === at) { // not a newer one, from another window
      singles[UNDO].local = null;
      document.getElementById('svUndo').hidden = true;
    }
    const done = document.getElementById('svDone');
    if (!done) return; // an older sheet
    done.textContent = {
      clear: `Cleared: ${names}.`,
      'undo clear': `Back again: ${names}.`,
      'undo restore': 'The restore was undone: your own forms are as they were before it. What it added to the lists of your office stays.',
      restore: 'The backup was restored: your own forms are as in the backup, and what was missing from the lists of your office was added.',
    }[does];
    document.addEventListener('input', () => { done.textContent = ''; }, { once: true });
  }
  function rowsWait() {
    if (!window.__workListWaits?.()) return false; // see doc-reader.js
    if (window.__workListState === 'off') return !ask('The Work List cannot be saved. What you changed in it will be lost. Go on?');
    alert('The Work List has changes that are not saved yet. Look at it, then try again.');
    return true;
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
      if (area === UNDO && adding()) return void restored(value);
      if (area === TARGET && adding() && singles[area].local !== null) return;
      if (lists[area]) setList(area, JSON.parse(value));
      else if (singles[area]) singles[area].local = JSON.stringify(value);
      else other[area] = value;
      later();
    },
    removeItem(area) {
      area = String(area);
      if (lists[area]) setList(area, []); // which removes nothing while a backup is restored
      else if (singles[area]) { if (area !== TARGET || !adding()) singles[area].local = null; }
      else delete other[area];
      later();
    },
  };
  Object.defineProperty(window, 'localStorage', { value: store, configurable: true });

  function setList(area, values) {
    // An entry that was put aside is not in the page's own list, so it is not deleted either.
    const old = lists[area].filter(x => x.local !== null && !x.aside), rest = new Set(old);
    const texts = values.map(v => JSON.stringify(v)), names = values.map(NAME[area]), found = values.map(() => null);
    const match = (keyOf, wanted) => {
      const at = new Map();
      for (const x of rest) {
        const key = keyOf(x);
        if (at.has(key)) at.get(key).push(x); else at.set(key, [x]);
      }
      wanted.forEach((key, i) => {
        const x = found[i] ? null : at.get(key)?.shift();
        if (x) { found[i] = x; rest.delete(x); }
      });
    };
    match(x => x.local, texts);
    match(x => nameOf(area, x.local), names);
    if (adding()) {
      if (restoring) values.forEach((v, i) => { if (found[i]) restoring.push([area, texts[i]]); });
      insert(area, texts.filter((text, i) => !found[i]).map(text => ({ ...create(area, text), restored: true })));
      return;
    }
    // The number of an entry itself was corrected: same place, same length.
    if (values.length === old.length) {
      old.forEach((x, i) => { if (!found[i] && rest.delete(x)) found[i] = x; });
    }
    const kept = texts.map((text, i) => Object.assign(found[i] || create(area, text), { local: text }));
    for (const x of rest) x.local = null;
    const gone = x => x.local === null && (x.text !== null || x.sent !== undefined);
    lists[area] = [...kept, ...lists[area].filter(x => x.aside || gone(x))];
    kept.forEach(putAside);
  }
  // An approved entry that gets another number in the page stays as it is. What was typed under the
  // new number becomes an entry of its own.
  function putAside(x) {
    if (!x.stuck?.locked || x.local === null || x.text === null || nameOf(x.area, x.local) === nameOf(x.area, x.text)) return;
    const list = lists[x.area];
    list[list.indexOf(x)] = create(x.area, x.local);
    list.push(Object.assign(x, { local: x.text, stuck: null, aside: true }));
  }

  // ---- Sending ----
  let kept = '', timer, leaving = false, sending = false, failed = '', retry = false, state = null;
  let replaced = false; // the server's data came from a backup since this page was opened
  // Deletions go first, so that a number is free before it is used again.
  const isRefused = x => x.refused?.local === x.local; // until it is changed
  const unanswered = x => x.local !== x.text || x.unsure?.length > 0;
  const deletionsFirst = (a, b) => (a.local !== null) - (b.local !== null);
  const waiting = () => (start.edit ? every().filter(x => unanswered(x) && !x.stuck && !isRefused(x)).sort(deletionsFirst) : []);
  // A browser lets only 64 KB in all arrive after the page is closed.
  const SMALL = 15000, ALL = 50000;
  const headers = () => ({
    'Content-Type': 'application/json',
    'X-CSRFToken': document.cookie.match(/(?:^|; )csrftoken=([^;]+)/)?.[1] || script.dataset.token,
    'X-Sheet-User': String(start.user),
    'X-Sheet-Mark': start.mark,
  });
  function later() {
    kept = '';
    clearTimeout(timer);
    if (leaving) return leave();
    if (waiting().length) timer = setTimeout(flush, 500);
    show();
  }
  async function send(x) {
    const local = x.local, unsure = (x.unsure || []).slice(-3);
    const body = JSON.stringify({
      area: x.area, key: x.key, version: x.version, data: JSON.parse(local),
      restored: x.restored, prev: unsure.map(text => JSON.parse(text)),
    });
    x.sent = local;
    x.unsure = [...unsure, local];
    x.small = leaving || new Blob([body]).size < SMALL;
    try {
      const reply = await fetch(script.dataset.url, { method: 'POST', redirect: 'error', keepalive: x.small, headers: headers(), body });
      const answer = await reply.json();
      if (reply.ok || reply.status === 409 || reply.status === 423) x.unsure = [];
      if (reply.status === 409 && !NAME[x.area] && !FORMS[x.area]) return takeAlong(x, answer);
      if (reply.status === 409) { x.stuck = answer; return; }
      if (reply.status === 423) { x.stuck = { locked: answer.error }; putAside(x); return; }
      if (reply.status === 400) { x.unsure = unsure; x.refused = { local, error: answer.error }; return; } // the others still go
      if (reply.status === 412) replaced = true;
      if (!reply.ok) throw Object.assign(new Error(answer.error), { status: reply.status });
      x.version = answer.version;
      x.text = local;
      tabs?.postMessage({ key: x.key, version: x.version });
      if (local === null) for (const y of lists[x.area] || []) y.refused = undefined; // its number is free now
      if (answer.key) { // it was here already
        x.key = answer.key;
        x.text = JSON.stringify(answer.data);
        if (x.local === local) x.local = x.text;
      }
    } finally {
      x.sent = undefined;
      proven();
    }
  }
  // The text size, the backup date and the undo copy are nothing to ask about: the last one counts.
  // Only a removal does not take away what the person's other window put there meanwhile.
  function takeAlong(x, theirs) {
    x.version = theirs.version;
    x.text = theirs.data === null ? null : JSON.stringify(theirs.data);
    if (x.local === null) x.local = x.text;
  }
  async function flush() {
    if (sending || replaced) return;
    sending = true;
    clearTimeout(timer);
    failed = '';
    try {
      for (let list = waiting(); list.length; list = waiting()) for (const x of list) await send(x);
    } catch (error) {
      retry = error.status !== 403; // another login: asking again would only keep that one signed in
      failed = error instanceof TypeError || error instanceof SyntaxError ? 'Check the connection, or sign in again in another tab.' : error.message;
    } finally {
      sending = false;
    }
    show();
  }

  // A person can have the sheet open twice. The older page then knows that its version is old.
  const tabs = window.BroadcastChannel && new BroadcastChannel('sheet-saved');
  if (tabs) tabs.onmessage = ({ data }) => { for (const x of every()) if (x.key === data.key) x.newer = data.version; };
  const isOld = x => x.newer > x.version;

  // What could not be saved is tried again by itself. This also notices a restored backup while
  // nobody types. It asks without the login, so that an open page does not keep anyone signed in.
  if (start.edit) setInterval(async () => {
    if (failed && retry) flush();
    try {
      const reply = await fetch(script.dataset.check, { credentials: 'omit', cache: 'no-store' });
      if (reply.ok && reply.headers.get('X-Sheet-Mark') !== start.mark) { replaced = true; show(); }
    } catch { /* no connection: a save says so */ }
  }, 30000);

  // ---- What the person sees ----
  const button = (text, onclick) => Object.assign(document.createElement('button'), { type: 'button', className: 'btn-reset', textContent: text, onclick });
  const title = x => {
    const data = JSON.parse(x.local ?? x.text);
    return NAME[x.area] ? data.title || data.docFull || data.tp || 'an entry' : FORMS[x.area]?.name || 'your settings';
  };
  function say(text, bad, ...buttons) {
    if (!state) return;
    const now = text + (shown?.key || '');
    if (state.dataset.text === now) return; // keeps the buttons in place while typing
    state.dataset.text = now;
    state.replaceChildren(text + ' ', ...buttons);
    state.style.color = bad ? 'var(--red)' : '';
  }
  let shown = null; // the entry the message is about
  function keepMine(x) {
    if (!x.stuck) return;
    x.version = x.stuck.version;
    x.key = x.stuck.key || x.key;
    x.stuck = null;
    flush();
  }
  function useTheirs(x) {
    x.local = x.text = x.stuck.data === null ? null : JSON.stringify(x.stuck.data);
    x.stuck = null;
  }
  // The sheet stops saving a tab when it could not read what was saved there. See status() in it.
  const unreadable = () => document.querySelector('#svStatus.sv-bad')?.textContent;
  function show() {
    const x = shown = every().find(x => x.stuck), no = every().find(isRefused), list = window.__workListState;
    if (window.__sheetIncomplete) say(window.__sheetIncomplete, true, button('Open the sheet again', () => location.reload()));
    else if (!start.edit) say('View only. Nothing you type here is saved.');
    else if (replaced) say('NOT SAVED. The data was restored from a backup. Copy what you typed since then. Then open the sheet again, and sign in if you are asked to.', true, button('Open the sheet again', () => location.reload()));
    else if (failed) say('NOT SAVED. ' + failed, true, button('Try again', flush));
    else if (x?.stuck.locked) say(x.stuck.locked + ' Your change was not saved. To keep it, save it under another number or name first.', true, button('Discard my change', () => reload(() => { x.local = x.text; })));
    else if (x) say(`${x.stuck.who} also changed ${title(x)}. Your version is not saved.`, true, button('Keep mine', () => keepMine(x)), button('Use theirs', () => reload(() => useTheirs(x))));
    else if (no) say(`NOT SAVED: ${title(no)}. ${no.refused.error}`, true);
    else if (unreadable()) say('NOT SAVED. ' + unreadable(), true);
    else if (list === 'off') say('The Work List cannot be saved. Tell your administrator.', true, button('Open the Work List', openWorkList));
    else if (list && list !== 'saving') say('Work List: NOT SAVED.', true, button('Open the Work List', openWorkList));
    else if (list || waiting().length) say('Saving…');
    else say(kept ? `“${kept}” saved. It is in Records.` : '✓ Saved on the server');
  }
  // doc-reader.js saves the work list. It puts its state in __workListState and then calls this.
  window.__showSaving = show;
  function openWorkList() {
    document.querySelector('.tab-btn[data-tab="docCheck"]').click();
    document.querySelector('[data-dcsub="dcWorkPanel"]').click();
    document.getElementById('upState').scrollIntoView({ block: 'center' });
  }
  // The sheet read its lists at the start, so it has to start again to show other ones. It would
  // save its old copy while closing, so nothing more is taken from it.
  let restarting = false;
  function storeScreen() { // makes the sheet store what is on screen now
    window.dispatchEvent(new Event('pagehide'));
    try { document.getElementById('biFrame').contentWindow.__biSave(); } catch { /* not opened */ }
  }
  function reload(change) {
    if (rowsWait()) return;
    storeScreen();
    change();
    if (!stash()) {
      after = null;
      alert('This browser does not allow the page to open again by itself. Wait until it says “Saved”, then reload it.');
      return void flush();
    }
    restarting = true;
    store.setItem = store.removeItem = () => {};
    location.reload();
  }
  function stash() {
    const small = ({ area, key, version, local, unsure, restored }) => ({ area, key, version, local, unsure: unsure || [], restored });
    const items = start.edit ? every().filter(changed).map(small) : [], { user, name, mark } = start;
    const put = more => {
      try { session.setItem(STASH, JSON.stringify({ user, name, mark, items, after, ...more })); return true; } catch { return false; }
    };
    if (restoring?.length && put({ restored: restoring })) return true;
    if (items.length || after) return put();
    try { session.removeItem(STASH); } catch { /* blocked, and there is nothing to keep */ }
    return true;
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
  } else if (wanted) tab = start.open.area === NEWEST_FIRST ? 'buildInsp' : 'docCheck';
  // Opening a saved inspection replaces the form, which may hold one that is not saved yet.
  function maySwitchInspection() {
    const draft = singles['sheetSave.inspection'].local;
    if (draft === null) return true;
    const form = JSON.parse(JSON.parse(draft)).d, text = x => String(x ?? '');
    const like = e => ['doc', 'year', 'date', 'village', 'street', 'extent'].every(k => text(e[k]) === text(form[k])) && e.rows.length === form.rows.length
      && e.rows.every((r, i) => ['desc', 'type', 'cls', 'area', 'basis', 'age'].every(k => text(r[k]) === text(form.rows[i][k])));
    return lists[NEWEST_FIRST].some(x => x.local !== null && like(JSON.parse(x.local)))
      || confirm(`Open inspection “${JSON.parse(wanted.local).docFull}”?\n\nIt replaces the inspection form you have not saved yet. To keep that, press Cancel and use Save & Print first.`);
  }

  // ---- A login that can only view ----
  // The sheet would show a new entry or an empty list, and say "saved", although nothing is kept.
  // So what stores something answers this instead. Calculating, printing and Word still work.
  const VIEW_ONLY = 'Not saved. Your login can only view.';
  const STORES = ['#pvSave', '#seAll', '#seBody [data-d]', '#dcAdd', '#dcDel', '#dcRefTxt', '#tkAdd', '#tkClear', '#tkBody [data-tkedit]', '#tkBody [data-tksave]',
    '#tkBody [data-tkdel]', '#startNewMonthBtn', '#targetLockToggleBtn', '#pushToTargetBtn', '#entries [data-del]'].join();
  function viewOnly(page) {
    page.addEventListener('click', event => {
      if (!event.target.closest?.(STORES)) return;
      event.preventDefault();
      event.stopImmediatePropagation();
      alert(VIEW_ONLY);
    }, true);
  }
  if (!start.edit) {
    viewOnly(document);
    document.addEventListener('DOMContentLoaded', () => {
      for (const box of document.querySelectorAll('#dcEditor [data-f]')) {
        box.readOnly = true;
        if (box.tagName === 'SELECT') box.disabled = true;
      }
      const hint = document.querySelector('#dcWorkPanel .dc-hint');
      if (hint) hint.textContent = 'Click a row to view it below. Your login can only view, so nothing can be changed here. Use Download CSV for a copy.';
      document.getElementById('biFrame')?.addEventListener('load', function () {
        this.contentWindow.__viewOnly = VIEW_ONLY; // Save & Print then only prints
        viewOnly(this.contentDocument);
      });
    });
  }

  document.addEventListener('DOMContentLoaded', () => {
    const $ = id => document.getElementById(id), bar = $('svBar');
    if (!bar) return;
    try { parent.history.replaceState(null, '', parent.location.pathname); } catch { /* not in a frame */ }
    // On a phone only the row of tabs moves sideways, not the whole page.
    document.head.append(Object.assign(document.createElement('style'), { textContent: '@media(max-width:900px){nav.tabs{overflow-x:auto}nav.tabs button{flex:none}}' }));
    for (const hint of document.querySelectorAll('.dc-hint')) if (hint.textContent.startsWith('Saved entries are kept in this browser')) hint.textContent = 'Saved entries are kept on the server for your office. Use Download CSV for a copy of your own.';
    $('svStatus').hidden = true; // it speaks of this browser only
    new MutationObserver(show).observe($('svStatus'), { attributeFilter: ['class'] });
    state = Object.assign(document.createElement('span'), { id: 'srvState' });
    state.setAttribute('role', 'status');
    bar.prepend(state);
    show();
    later();
    setTimeout(() => { proven(); later(); }, 200); // the sheet empties this line when it opens

    // Lease, Legal Heir and Target can be kept under a name, as often as needed.
    const keep = button('Save to office', () => {
      const name = current(), at = 'sheetSave.' + name;
      window.dispatchEvent(new Event('pagehide')); // makes the sheet store what is on screen now
      const text = store.getItem(at);
      if (text === null) return alert('Nothing has been entered in this tab yet. Enter the details, then press Save to office.');
      const last = keep.dataset[name]; // saved or opened under this name, so one question is enough
      const given = prompt(last ? `Save this tab again as “${last}”? It replaces what was saved under that name.\n\nTo keep both, change the number or name:` : 'Save this tab for your office. Number or name:', last || '')?.trim();
      if (!given) return;
      const same = lists[RECORD].find(x => x.local !== null && (y => y.tab === name && y.title === given)(JSON.parse(x.local)));
      if (same && given !== last && !confirm(`“${given}” is already saved. Replace it with what is on screen?`)) return;
      const local = JSON.stringify({ tab: name, title: given, text });
      if (same) same.local = local; else lists[RECORD].push(create(RECORD, local));
      keep.dataset[name] = given;
      later(); kept = given; show();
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
        if (maySwitchInspection()) page.querySelector(`#entries [data-open="${at}"]`)?.click();
      }, { once: true });
    }
    place();
  });
  // Nothing can be waited for any more: everything is sent at once, and also set aside in case it
  // does not arrive. The inspection page, in its frame, stores its form even later than this.
  const notSent = x => (x.sent === undefined ? unanswered(x) : x.local !== x.sent);
  const unsent = () => (start.edit ? every().filter(x => !x.stuck && notSent(x)) : []);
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
  addEventListener('online', () => { if (waiting().length) flush(); });
  // Asks before closing when something cannot arrive in time.
  addEventListener('beforeunload', event => {
    if (!start.edit || restarting || (adding() && stash())) return; // the sheet opens again at once and sends the rest
    storeScreen();
    // If a colleague changed the same entry, the answer to a save would find nobody to ask. The
    // same goes for the person's own second window.
    const shared = x => NAME[x.area] || x.area === TARGET;
    if (waiting().some(x => shared(x) || isOld(x))) { flush(); event.preventDefault(); return; }
    const size = new Blob(unsent().map(x => x.local ?? '')).size;
    const cannotArrive = x => x.stuck || isRefused(x) || (x.sent !== undefined && !x.small);
    if (failed || replaced || size > ALL || every().some(cannotArrive)) event.preventDefault();
  });
  window.__sheetStore = true; // see LOAD_CHECK in sheetstore.py
})();
