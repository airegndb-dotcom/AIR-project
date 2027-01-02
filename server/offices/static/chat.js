// The assistant's panel. Everything that comes from an answer is put on the page as text: no
// HTML, no address and no picture of an answer is ever used. The links under it are our own.
(() => {
  const start = JSON.parse(document.getElementById('chat-start').textContent),
    { urls } = start;
  const panel = document.getElementById('chat'),
    opener = document.getElementById('ask'),
    KEEP = 'chat',
    LETTERS = 2000;
  // In place of the page: a phone, or an enlarged window. chat.css knows the same sizes.
  const small = matchMedia('(max-width:640px),(max-width:1199px) and (max-height:560px)');
  let language = start.language,
    talk = null,
    busy = null,
    view = 'talk',
    turns = [];
  const word = (name, n) => (start.words[language][name] ?? name).replace('{n}', n);

  // ---- What this tab keeps while the person goes from page to page ----
  let kept = {};
  try {
    kept = JSON.parse(sessionStorage.getItem(KEEP)) || {};
    if (kept.user !== start.user) {
      kept = {};
      sessionStorage.removeItem(KEEP);
    } // somebody else's
  } catch {
    /* blocked, or not ours */
  }
  const keep = more => {
    kept = { ...kept, ...more, user: start.user };
    try {
      sessionStorage.setItem(KEEP, JSON.stringify(kept));
    } catch {
      /* blocked */
    }
  };
  let leaving = false;
  document.querySelector('.me form')?.addEventListener('submit', () => {
    leaving = true;
    try {
      sessionStorage.removeItem(KEEP);
    } catch {
      /* blocked */
    }
  });

  // ---- The parts of the panel ----
  function make(tag, props = {}, ...children) {
    const { data, ...rest } = props,
      node = Object.assign(document.createElement(tag), rest);
    Object.assign(node.dataset, data);
    node.append(...children);
    return node;
  }
  const button = (name, className, onclick) =>
    make('button', { type: 'button', className, onclick, textContent: word(name) });
  const said = make('div', { className: 'sr' }); // read out once, when an answer is complete
  said.setAttribute('role', 'status');
  const box = make('textarea', { id: 'chat-box', maxLength: LETTERS, rows: 2 });
  const body = make('div', { className: 'body', tabIndex: 0 });
  const unsaved = make('p', { className: 'unsaved', hidden: true });
  const say = text => {
    said.textContent = '';
    setTimeout(() => {
      said.textContent = text;
    }, 60);
  };

  function frame() {
    panel.lang = language;
    const title = make('h2', { id: 'chat-title', textContent: word('title') });
    panel.setAttribute('aria-labelledby', title.id);
    const languages = make(
      'div',
      { className: 'languages' },
      ...[
        ['en', 'English'],
        ['ta', 'தமிழ்'],
      ].map(([code, name]) => {
        const one = make('button', {
          type: 'button',
          textContent: name,
          lang: code,
          onclick: () => speak(code),
        });
        one.setAttribute('aria-pressed', code === language);
        return one;
      }),
    );
    const close = make(
      'button',
      { type: 'button', className: 'plain close', onclick: () => open(false) },
      document.getElementById('chat-icons').content.cloneNode(true),
    );
    close.setAttribute('aria-label', word('close'));
    const tools = make(
      'div',
      { className: 'tools' },
      button('new', 'link', () => fresh()),
      button(view === 'list' ? 'back' : 'chats', 'link', () => {
        view = view === 'list' ? 'talk' : 'list';
        frame();
        if (view === 'list') list();
        panel.querySelector('.tools button:last-of-type').focus();
      }),
    );
    unsaved.textContent = word('not_saved');
    body.setAttribute('role', 'region');
    body.setAttribute('aria-label', word('title'));
    const label = make('label', { htmlFor: box.id, textContent: word('label') }),
      hint = make('p', { className: 'note', id: 'chat-hint', textContent: word('hint') });
    box.setAttribute('aria-describedby', hint.id);
    const send = make('button', { className: 'btn send', textContent: word('send') }),
      halt = button('stop', 'plain stop', stop);
    send.hidden = !!busy;
    halt.hidden = !busy;
    const form = make(
      'form',
      {
        autocomplete: 'off',
        onsubmit: e => {
          e.preventDefault();
          ask_(box.value);
        },
      },
      make('div', {}, label, box),
      make('div', { className: 'row' }, hint, send, halt),
    );
    const typing = document.activeElement === box;
    panel.replaceChildren(make('header', {}, title, languages, close), tools, unsaved, body, form, said);
    if (typing) box.focus();
    if (view === 'talk') show();
  }

  // ---- An answer as paragraphs, lists and bold. Everything else stays the text it is. ----
  function bold(into, text) {
    text.split(/\*\*/).forEach((part, i, all) => {
      if (part) into.append(i % 2 && i < all.length - 1 ? make('b', { textContent: part }) : part);
    });
    return into;
  }
  function write(into, text) {
    const parts = [];
    let block = null;
    for (const line of text.split('\n')) {
      const point = line.match(/^\s*(?:[-*•]|(\d{1,3})[.)])\s+(.*)$/),
        tag = point && (point[1] ? 'OL' : 'UL');
      if (!line.trim()) {
        if (block?.tagName === 'P') block = null;
        continue;
      }
      if (point) {
        if (block?.tagName !== tag) {
          parts.push((block = make(tag)));
          if (point[1]) block.start = +point[1];
        }
        block.append(bold(make('li'), point[2]));
      } else if (/^\s+\S/.test(line) && block?.lastElementChild?.tagName === 'LI')
        bold(block.lastElementChild, ' ' + line.trim());
      else {
        const words = line.replace(/^#+\s+/, '');
        if (block?.tagName === 'P') bold(block, ' ' + words);
        else parts.push((block = bold(make('p'), words)));
      }
    }
    into.replaceChildren(...parts);
    into.lang = /[\u0b80-\u0bff]/.test(text) ? 'ta' : 'en';
  }
  const plain = turn =>
    turn.text.replaceAll('**', '') +
    (turn.sources?.length ? `\n\n${word('sources')}: ${turn.sources.map(x => x.title).join('; ')}` : '');

  function sources(turn) {
    const items = turn.sources.map(x => {
      const link = make('a', { target: '_blank', rel: 'noopener', textContent: x.title });
      link.href = x.url;
      link.append(make('span', { className: 'sr', textContent: ` (${word('new_tab')})` }));
      return make('li', {}, link);
    });
    return make(
      'div',
      { className: 'sources' },
      make('h3', { textContent: word('sources') }),
      make('ul', {}, ...items),
    );
  }
  function draw(turn, last) {
    const node = make(
      'section',
      { className: 'turn' },
      make('h3', { className: 'sr', textContent: word('you') }),
      make('p', { className: 'question', textContent: turn.question }),
      make('h3', { className: 'sr', textContent: word('answer') }),
    );
    turn.words = make('div', { className: 'text' });
    write(turn.words, turn.text);
    node.append(turn.words);
    if (turn.waits) node.append(make('p', { className: 'note', textContent: word(turn.waits) }));
    if (busy === turn) return node;
    if (turn.fail) node.append(make('p', { className: 'fail', textContent: word('fail_' + turn.fail) }));
    if (turn.sources?.length) node.append(sources(turn));
    else if (turn.state) node.append(make('p', { className: 'note', textContent: word('no_source') }));
    if (turn.state && turn.state !== 'done')
      node.append(make('p', { className: 'fail', textContent: word('was_' + turn.state) }));
    if (turn.near?.day !== undefined)
      node.append(make('p', { className: 'note', textContent: word('near_day', turn.near.day) }));
    if (turn.near?.month) node.append(make('p', { className: 'note', textContent: word('near_month') }));
    const row = make('div', { className: 'row' });
    if (turn.state) row.append(button('copy', 'plain', e => copy(turn, e.currentTarget)));
    if (['day', 'month', 'off', 'spent'].includes(turn.fail))
      row.append(
        make('a', {
          className: 'btn plain',
          href: urls.guide,
          target: '_blank',
          rel: 'noopener',
          textContent: 'Guide',
        }),
      );
    else if (last && !busy && !['lost', 'too_long', 'unfit'].includes(turn.fail))
      row.append(button('again', 'plain', () => ask_(turn.question, turn.turn || turn.instead, turn)));
    if (row.children.length) node.append(row);
    return node;
  }
  function show() {
    if (view !== 'talk') return;
    if (turns.length) body.replaceChildren(...turns.map((turn, i) => draw(turn, i === turns.length - 1)));
    else {
      const examples = [1, 2, 3].map(n => button('example_' + n, 'plain', () => ask_(word('example_' + n))));
      body.replaceChildren(
        make('p', { textContent: word('about') }),
        make('div', { className: 'examples' }, ...examples),
        make('p', { className: 'note', textContent: word('privacy') }),
        make('p', { className: 'note', textContent: word('kept') }),
      );
    }
  }
  const down = () => {
    body.scrollTop = body.scrollHeight;
  };

  async function copy(turn, from) {
    const text = plain(turn);
    let done = true;
    try {
      await navigator.clipboard.writeText(text);
    } catch {
      // closed to pages without HTTPS
      const all = make('textarea', { value: text, className: 'sr' });
      from.after(all);
      all.select();
      done = document.execCommand('copy');
      all.remove();
      from.focus();
    }
    from.textContent = word(done ? 'copied' : 'not_copied');
    say(from.textContent);
    setTimeout(() => {
      from.textContent = word('copy');
    }, 2500);
  }

  // ---- The server ----
  class Failed extends Error {
    constructor(code) {
      super(code);
      this.code = code;
    }
  }
  async function call(url, fields, signal) {
    const options = { redirect: 'manual', cache: 'no-store', signal };
    if (fields) {
      const token = document.cookie.match(/(?:^|; )csrftoken=([^;]+)/);
      options.method = 'POST';
      options.headers = {
        'X-CSRFToken': token ? token[1] : '',
        'X-Sheet-User': start.user,
        'X-Sheet-Mark': start.mark,
      };
      options.body = new URLSearchParams(fields);
    }
    let answer;
    try {
      answer = await fetch(url, options);
    } catch {
      throw new Failed('no_connection');
    }
    if (answer.ok) return answer;
    if (answer.type === 'opaqueredirect') throw new Failed('signed_out');
    throw new Failed(
      {
        400: 'wrong',
        403: 'other_person',
        404:
          url.startsWith(urls.talks) && ![urls.ask, urls.stop, urls.language, urls.talks].includes(url)
            ? 'lost'
            : 'off',
        412: 'restored',
      }[answer.status] || 'broken',
    );
  }

  async function* events(answer) {
    const reader = answer.body.pipeThrough(new TextDecoderStream()).getReader();
    let waiting = '';
    for (;;) {
      let part;
      try {
        part = await reader.read();
      } catch {
        throw new Failed('no_connection');
      }
      if (part.done) return;
      const lines = (waiting + part.value).split('\n\n');
      waiting = lines.pop();
      for (const line of lines) if (line.startsWith('data: ')) yield JSON.parse(line.slice(6));
    }
  }

  async function ask_(question, instead, old) {
    question = question.trim();
    if (!question || busy) return;
    const turn = { question, text: '', waits: 'thinking', instead };
    turns = turns.filter(x => x !== old && !x.fail);
    turns.push(turn);
    busy = turn;
    view = 'talk';
    if (box.value.trim() === question) box.value = '';
    keep({ draft: box.value, asked: question });
    turn.abort = new AbortController();
    frame();
    down();
    say(word('thinking'));
    let end = null,
      drawn = false;
    const redraw = () => {
      // at most once for each picture on the screen
      if (drawn) return;
      drawn = true;
      requestAnimationFrame(() => {
        drawn = false;
        if (busy !== turn || view !== 'talk') return;
        const near = body.scrollHeight - body.scrollTop - body.clientHeight < 60;
        write(turn.words, turn.text);
        const note = turn.words.nextElementSibling;
        if (note) {
          note.textContent = turn.waits ? word(turn.waits) : '';
          note.hidden = !turn.waits;
        }
        if (near) down();
      });
    };
    try {
      const answer = await call(
        urls.ask,
        { question, talk: talk || '', instead: instead || '' },
        turn.abort.signal,
      );
      for await (const event of events(answer)) {
        if (event.type === 'text') {
          turn.text += event.text;
          turn.waits = '';
        } else if (event.type === 'clear') turn.text = '';
        else if (event.type === 'step') turn.waits = 'searching';
        else {
          end = event;
          break;
        }
        redraw();
      }
      if (!end) throw new Failed('broken');
    } catch (error) {
      end = { type: 'fail', code: turn.halted ? 'stopped' : error.code || 'broken' };
    }
    if (leaving || turn.gone) return;
    busy = null;
    turn.waits = '';
    if (end.type === 'end') {
      Object.assign(turn, end);
      talk = end.talk;
      keep({ talk, asked: '' });
      say(`${plain(turn)}${turn.state === 'done' ? '' : ' ' + word('was_' + turn.state)}`);
    } else {
      turn.fail = end.code;
      turn.text = '';
      // What was typed goes back into the box, unless something new is there already.
      if (!box.value.trim()) box.value = question;
      keep({ draft: box.value, asked: '' });
      say(word('fail_' + turn.fail));
    }
    const near = body.scrollHeight - body.scrollTop - body.clientHeight < 60,
      onStop = document.activeElement?.matches('#chat .stop');
    frame();
    if (near) down();
    if (onStop || (document.activeElement === document.body && !panel.hidden)) box.focus();
  }
  function stop() {
    const turn = busy;
    if (!turn) return;
    turn.halted = true;
    call(urls.stop, {}).catch(() => turn.abort.abort());
    setTimeout(() => {
      if (busy === turn) turn.abort.abort();
    }, 4000);
  }

  function fresh() {
    if (busy) {
      stop();
      busy.gone = true;
      busy = null;
    }
    talk = null;
    turns = [];
    view = 'talk';
    keep({ talk, asked: '' });
    frame();
    box.focus();
  }

  async function load(id) {
    const { turns: found } = await (await call(`${urls.talks}${id}/`)).json();
    talk = id;
    turns = found;
    view = 'talk';
    keep({ talk });
  }
  async function list() {
    body.replaceChildren();
    let found;
    try {
      found = (await (await call(urls.talks)).json()).talks;
    } catch (error) {
      body.replaceChildren(make('p', { className: 'fail', textContent: word('fail_' + error.code) }));
      return;
    }
    if (view !== 'list') return;
    const failed = error => {
      body.prepend(make('p', { className: 'fail', textContent: word('fail_' + (error.code || 'broken')) }));
    };
    const rows = found.map(x => {
      const pick = make(
        'button',
        {
          type: 'button',
          className: 'link open',
          onclick: async () => {
            if (busy) return;
            try {
              await load(x.id);
              frame();
              down();
              box.focus();
            } catch (error) {
              failed(error);
            }
          },
        },
        x.title,
        make('small', { textContent: new Date(x.at).toLocaleDateString('en-GB').replaceAll('/', '-') }),
      );
      const drop = button('delete', 'plain danger', () =>
        ask(drop, async () => {
          try {
            await call(`${urls.talks}${x.id}/delete/`, {});
          } catch (error) {
            failed(error);
            return;
          }
          if (talk === x.id) {
            talk = null;
            turns = [];
            keep({ talk });
          }
          say(word('deleted'));
          await list();
          panel.querySelector('.tools button').focus();
        }),
      );
      Object.assign(drop.dataset, { confirm: word('sure'), confirmText: x.title, confirmNo: word('keep') });
      drop.setAttribute('aria-label', `${word('delete')}: ${x.title}`);
      return make('li', {}, pick, drop);
    });
    body.replaceChildren(
      rows.length
        ? make('ul', { className: 'talks' }, ...rows)
        : make('p', { textContent: word('no_chats') }),
      make('p', { className: 'note', textContent: word('kept') }),
    );
  }

  function speak(code) {
    language = code;
    call(urls.language, { language }).catch(() => {}); // only a wish for the next page
    frame();
    if (view === 'list') list();
    panel.querySelector(`.languages [lang=${code}]`).focus();
  }

  // ---- Opening and closing ----
  const rest = () => document.querySelectorAll('.skip,.top,#main');
  function place() {
    const covers = !panel.hidden && small.matches;
    rest().forEach(x => {
      x.inert = covers;
    });
  }
  // The red bar of the sheet may be covered on a phone, so the panel says it as well.
  setInterval(() => {
    if (panel.hidden) return;
    let red = false;
    try {
      red = !!document
        .querySelector('iframe.sheet')
        ?.contentDocument.querySelector('#srvState[style*="red"]');
    } catch {
      /* not opened */
    }
    unsaved.hidden = !(red && small.matches);
  }, 1000);
  function open(yes, byHand = true) {
    panel.hidden = !yes;
    document.body.classList.toggle('chatting', yes);
    opener.setAttribute('aria-expanded', yes);
    place();
    keep({ open: yes });
    if (yes) {
      frame();
      down();
    }
    if (byHand) (yes ? box : opener).focus();
  }
  small.addEventListener('change', place);
  opener.setAttribute('aria-controls', panel.id);
  opener.hidden = false;
  opener.addEventListener('click', () => open(panel.hidden));
  panel.addEventListener('keydown', e => {
    if (e.isComposing) return; // Escape and Enter belong to the Tamil keyboard then
    if (e.key === 'Escape') open(false);
    if (e.key === 'Enter' && e.target === box && !e.shiftKey) {
      e.preventDefault();
      ask_(box.value);
    }
  });
  box.addEventListener('input', () => keep({ draft: box.value }));
  // A question whose answer was left behind by going to another page comes back into the box.
  box.value = kept.draft || kept.asked || '';
  if (kept.open && !small.matches)
    (async () => {
      open(true, false);
      if (kept.talk) {
        try {
          await load(kept.talk);
          frame();
          down();
        } catch {
          keep({ talk: null });
        }
      }
    })();
  else if (kept.talk)
    opener.addEventListener(
      'click',
      () => {
        if (!talk && !turns.length)
          load(kept.talk).then(
            () => {
              frame();
              down();
            },
            () => keep({ talk: null }),
          );
      },
      { once: true },
    );
})();
