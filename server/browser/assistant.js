// The assistant, as an office uses it. journey.js runs this at its end. The AI service is the
// stand-in from offices/tests/ai_service.py, so the real one is never asked.
// SHOTS names a folder for pictures of the panel.
const { spawn } = require('child_process'),
  path = require('path');

exports.start = (python, server, port) => {
  const service = spawn(python, ['-m', 'offices.tests.ai_service', String(port)], {
    cwd: server,
    stdio: 'ignore',
  });
  // Invented settings. The prices are only there because spending is counted.
  const env = {
    APP_CHAT_KEY: 'journey-key-never-shown',
    APP_CHAT_MODEL: 'stand-in',
    APP_CHAT_URL: `http://127.0.0.1:${port}`,
    APP_CHAT_PRICE_IN: '1',
    APP_CHAT_PRICE_OUT: '5',
    APP_CHAT_MONTH: '50',
  };
  return { env, stop: () => service.kill() };
};

exports.check = async ({ ok, site, staff, officer, viewer, admin }) => {
  const { page } = staff;
  const shot = async (name, from = page) => {
    if (process.env.SHOTS) await from.screenshot({ path: path.join(process.env.SHOTS, name + '.png') });
  };
  const size = (width, height = 768, from = page) => from.setViewportSize({ width, height });
  const ends = (from = page) =>
    from.waitForFunction(
      () =>
        document.querySelector('#chat .send:not([hidden])') &&
        !document.querySelector('#chat .stop:not([hidden])'),
      null,
      { timeout: 30000 },
    );
  const send = async (text, from = page) => {
    await from.fill('#chat-box', text);
    await from.press('#chat-box', 'Enter');
  };
  const text = (at, from = page) => from.locator(at).last().textContent();
  const hides = () =>
    page.evaluate(() => {
      // what of the page lies under the panel
      const at = document.getElementById('chat').getBoundingClientRect(),
        under = [];
      for (const x of document.querySelectorAll('.stickybar button,.savebar button,main .btn,iframe.sheet')) {
        const r = x.getBoundingClientRect();
        if (
          r.width &&
          r.right > at.left + 1 &&
          r.left < at.right - 1 &&
          r.bottom > at.top + 1 &&
          r.top < at.bottom - 1 &&
          (x.matches('iframe') || x.closest('.stickybar'))
        )
          under.push(x.textContent.trim() || x.tagName);
      }
      return under;
    });

  // ---- Off until the administrator switches it on ----
  await size(1366);
  await page.goto(site + '/dashboard/');
  ok('no assistant before the office is switched on', (await page.locator('#ask,#chat').count()) === 0);
  await admin.page.goto(site + '/admin/');
  await admin.page.click('text=Demo Registrar Office');
  await admin.page.click('#assistant button');
  ok(
    'switching it on needs the agreement',
    (await admin.page.locator('#assistant .tag').textContent()) === 'Off',
  );
  await admin.page.check('#assistant [name=agreed]');
  await admin.page.click('#assistant button');
  await admin.page.waitForLoadState();
  ok('then it is on', (await admin.page.locator('#assistant .tag').textContent()) === 'On');
  await shot('admin-1366', admin.page);
  ok('administrators have no assistant themselves', (await admin.page.locator('#ask').count()) === 0);

  // ---- A question in English, beside a form that is being filled in ----
  await page.goto(site + '/lease/new/');
  await page.fill('[name=lessor]', 'Half typed');
  await page.click('#ask');
  ok(
    'the panel opens with the box ready',
    (await page.evaluate(() => document.activeElement.id)) === 'chat-box',
  );
  await shot('empty-en-1366');
  await page.evaluate(() => {
    window.seen = [];
    new MutationObserver(() => {
      const x = [...document.querySelectorAll('#chat .text')].at(-1)?.textContent.length || 0;
      if (x !== seen.at(-1)) seen.push(x);
    }).observe(document.getElementById('chat'), { childList: true, subtree: true, characterData: true });
    window.told = [];
    new MutationObserver(() => {
      const x = document.querySelector('#chat [role=status]').textContent;
      if (x) told.push(x);
    }).observe(document.querySelector('#chat [role=status]'), { childList: true });
  });
  await send('How do I approve a lease?');
  await ends();
  await page.waitForTimeout(200);
  const grew = await page.evaluate(() => seen),
    told = await page.evaluate(() => told);
  ok('the answer appears as it is written', grew.length > 8, grew);
  ok(
    'and is read out once, when it is complete',
    told.filter(x => x.includes('Only an officer')).length === 1 &&
      told.every(x => !x.includes('Only an officer') || x.includes('with a reason')),
    told,
  );
  ok(
    'it has steps and bold words',
    (await page.locator('#chat .text ol li').count()) === 3 &&
      (await page.locator('#chat .text b').count()) >= 2,
  );
  ok(
    'HTML, pictures and links of an answer stay text',
    (await page.locator('#chat .text :is(img,a)').count()) === 0 &&
      (await text('#chat .text')).includes('<img src=x onerror=alert(1)>'),
  );
  const link = page.locator('#chat .sources a');
  const [source] = await Promise.all([staff.context.waitForEvent('page'), link.click()]);
  await source.waitForLoadState();
  ok(
    'the source opens in the guide, in another tab',
    /\/guide\/#how-approving/.test(source.url()) &&
      (await source.locator('#how-approving-locking-and-reopening h2').isVisible()),
    source.url(),
  );
  await size(1366, 768, source);
  await shot('guide-1366', source);
  await source.close();
  ok(
    'what was typed on the page is still there',
    (await page.inputValue('[name=lessor]')) === 'Half typed' && !staff.asked.includes('beforeunload'),
  );
  await shot('answer-en-1366');
  ok('the panel covers nothing at 1366 px', !(await hides()).length, await hides());
  await staff.context.grantPermissions(['clipboard-read', 'clipboard-write'], { origin: site });
  await page.click('#chat >> text="Copy"');
  await page.waitForFunction(() =>
    [...document.querySelectorAll('#chat .turn button')].some(b => b.textContent === 'Copied'),
  );
  const copied = await page.evaluate(() => navigator.clipboard.readText());
  ok(
    'Copy takes the answer and its source',
    copied.startsWith('Only an officer') && /Source: Approving/.test(copied) && !copied.includes('**'),
    copied,
  );

  // ---- The same in Tamil, on another page ----
  await page.goto(site + '/records/');
  await page.waitForSelector('#chat .turn');
  ok('the chat goes along to the next page', (await text('#chat .question')) === 'How do I approve a lease?');
  await page.click('#chat [lang=ta]');
  ok(
    'the panel speaks Tamil',
    (await page.locator('#chat h2').textContent()) === 'உதவியாளர்' &&
      (await page.locator('#chat').getAttribute('lang')) === 'ta',
  );
  await send('குத்தகையை approve செய்வது எப்படி?');
  await ends();
  ok(
    'and so does the answer',
    /அலுவலர் மட்டுமே/.test(await text('#chat .text')) &&
      (await page.locator('#chat .text').last().getAttribute('lang')) === 'ta',
  );
  await shot('answer-ta-1366');
  await page.goto(site + '/dashboard/');
  await page.waitForSelector('#chat .turn');
  ok('the language is kept', (await page.locator('#chat h2').textContent()) === 'உதவியாளர்');

  // ---- Stop, try again, failures: what was typed is never lost ----
  await page.click('#chat [lang=en]');
  await send('SLOW please');
  await page.waitForFunction(
    () => [...document.querySelectorAll('#chat .text')].at(-1).textContent.length > 20,
  );
  await page.click('#chat .stop');
  await ends();
  ok(
    'Stop ends the answer and says so',
    (await text('#chat .fail')).startsWith('Stopped'),
    await text('#chat .fail'),
  );
  await send('BUSY now?');
  await ends();
  ok('a busy service has words', (await text('#chat .fail')).startsWith('The AI service is busy'));
  ok('and the question is back in the box', (await page.inputValue('#chat-box')) === 'BUSY now?');
  await shot('busy-en-1366');
  await page.fill('#chat-box', '');
  const before = await page.locator('#chat .turn').count();
  await page.click('#chat >> text="Try again"');
  await ends();
  ok(
    'Try again asks the same once more',
    (await page.locator('#chat .turn').count()) === before && (await text('#chat .question')) === 'BUSY now?',
  );
  await send('SPENT now?');
  await ends();
  ok(
    'a used-up limit at the service has its own words',
    /limit at the AI service is used up\. Tell your administrator/.test(await text('#chat .fail')) &&
      (await page.locator('#chat .turn').last().locator('text="Try again"').count()) === 0,
  );
  await page.fill('#chat-box', '');
  await send('REFUSE this');
  await ends();
  ok(
    'a refused question has words, and nothing half',
    (await text('#chat .fail')).startsWith('The AI service did not answer') &&
      (await text('#chat .text')) === '',
  );
  await staff.context.setOffline(true);
  await send('Is anybody there?');
  await ends();
  ok(
    'no connection has words',
    (await text('#chat .fail')).startsWith('There is no connection') &&
      (await page.inputValue('#chat-box')) === 'Is anybody there?',
  );
  await staff.context.setOffline(false);
  const cookies = await staff.context.cookies();
  await staff.context.clearCookies({ name: 'sessionid' });
  await page.click('#chat >> text="Try again"');
  await ends();
  ok(
    'signed out has words',
    (await text('#chat .fail')).startsWith('You were signed out') &&
      (await page.inputValue('#chat-box')) === 'Is anybody there?',
    await text('#chat .fail'),
  );
  await staff.context.addCookies(cookies);

  // ---- Earlier chats and deleting ----
  await page.fill('#chat-box', '');
  await page.click('#chat >> text="New chat"');
  ok(
    'a new chat is empty and has examples',
    (await page.locator('#chat .turn').count()) === 0 &&
      (await page.locator('#chat .examples button').count()) === 3,
  );
  await page.click('#chat >> text="Earlier chats"');
  await page.waitForSelector('#chat .talks li');
  await shot('chats-en-1366');
  await page.click('#chat .talks .open');
  await page.waitForSelector('#chat .turn');
  ok(
    'an earlier chat opens again',
    (await page.locator('#chat .question').first().textContent()) === 'How do I approve a lease?',
  );
  await page.click('#chat >> text="Earlier chats"');
  await page.click('#chat .talks .danger');
  await page.click('#confirm-yes');
  await page.waitForSelector('#chat >> text=No earlier chats.');
  ok('a chat can be deleted, after a question', (await page.locator('#chat .talks li').count()) === 0);
  await page.press('#chat', 'Escape');
  ok(
    'Escape closes the panel and goes back to the button',
    (await page.isHidden('#chat')) && (await page.evaluate(() => document.activeElement.id)) === 'ask',
  );

  // ---- Beside the full sheet, and on small screens ----
  await staff.sheet();
  await page.click('#ask');
  for (const [width, height] of [
    [1366, 768],
    [1200, 700],
    [1199, 768],
    [768, 1024],
  ]) {
    await size(width, height);
    await page.waitForTimeout(200);
    const under = await hides();
    ok(`beside the full sheet it covers nothing at ${width} px`, !under.length, under);
    if (width === 1366 || width === 768) {
      if (width === 1366) {
        await send('How do I approve a lease?');
        await ends();
      }
      await shot(`sheet-en-${width}`);
    }
  }
  await size(360, 740);
  await page.waitForTimeout(200);
  ok(
    'on a phone it takes the whole screen and the page rests',
    await page.evaluate(() => {
      const r = document.getElementById('chat').getBoundingClientRect();
      return (
        r.top === 0 &&
        r.width === innerWidth &&
        r.height === innerHeight &&
        document.getElementById('main').inert
      );
    }),
  );
  await shot('answer-en-360');
  await staff.frame.evaluate(() => {
    document.getElementById('srvState').style.color = 'red';
  });
  await page.waitForSelector('#chat .unsaved:not([hidden])');
  ok('and says when the sheet is NOT SAVED', true);
  await staff.frame.evaluate(() => {
    document.getElementById('srvState').style.color = '';
  });
  await page.click('#chat [lang=ta]');
  await page.waitForSelector('#chat .unsaved', { state: 'hidden' });
  await page.click('#chat .tools button');
  await shot('empty-ta-360');
  await send('குத்தகையை approve செய்வது எப்படி?');
  await ends();
  await shot('answer-ta-360');
  const wide = [],
    tiny = [];
  for (const code of ['en', 'ta'])
    for (const [width, height] of [
      [320, 640],
      [360, 740],
      [683, 384],
      [768, 1024],
      [1200, 700],
      [1366, 768],
    ]) {
      await size(width, height);
      await page.click(`#chat [lang=${code}]`);
      await page.waitForTimeout(60);
      const over = await page.evaluate(() => {
        const p = document.getElementById('chat'),
          b = p.querySelector('.body');
        return [
          document.documentElement.scrollWidth - innerWidth,
          p.scrollWidth - p.clientWidth,
          b.scrollWidth - b.clientWidth,
          b.clientHeight,
        ];
      });
      if (Math.max(...over.slice(0, 3)) > 0) wide.push([code, width, ...over]);
      if (over[3] < 110) tiny.push([code, width, over[3]]);
      if (width === 320) await shot(`answer-${code}-320`);
    }
  ok('it fits from 320 to 1366 px in both languages', !wide.length, wide);
  ok('and always leaves room to read', !tiny.length, tiny);
  await size(1366);
  await page.click('#chat .close');
  await page.click('#chat [lang=en]', { timeout: 500 }).catch(() => {});

  // ---- Colours, keyboard, and people of the same office ----
  await viewer.page.goto(site + '/dashboard/');
  await viewer.page.click('#ask');
  ok('others do not see the chats', (await viewer.page.locator('#chat .turn').count()) === 0);
  await viewer.page.click('#chat >> text="Earlier chats"');
  await viewer.page.waitForSelector('#chat >> text=No earlier chats.');
  await viewer.page.click('#chat >> text="Back"');
  await send('CUT this', viewer.page);
  await ends(viewer.page);
  const poor = await viewer.page.evaluate(() => {
    // contrast of every text in the panel
    const light = c => {
      const [r, g, b] = c
        .match(/[\d.]+/g)
        .map(x => ((x /= 255) <= 0.04045 ? x / 12.92 : ((x + 0.055) / 1.055) ** 2.4));
      return 0.2126 * r + 0.7152 * g + 0.0722 * b;
    };
    return [...document.querySelectorAll('#chat *,#ask')]
      .filter(e => [...e.childNodes].some(n => n.nodeType === 3 && n.data.trim()) && e.checkVisibility())
      .filter(e => {
        let at = e;
        while (/, 0(\.\d+)?\)$/.test(getComputedStyle(at).backgroundColor)) at = at.parentElement;
        const a = light(getComputedStyle(e).color),
          b = light(getComputedStyle(at).backgroundColor);
        return (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05) < 4.5;
      })
      .map(e => e.textContent.slice(0, 40));
  });
  ok('every text in the panel can be read (contrast 4.5)', !poor.length, poor);
  const names = await viewer.page.evaluate(
    () =>
      [...document.querySelectorAll('#chat :is(button,a,textarea)')].filter(
        e =>
          e.checkVisibility() &&
          !(e.getAttribute('aria-label') || e.textContent.trim() || e.labels?.[0]?.textContent),
      ).length,
  );
  ok('and every button has a name', names === 0, names);
  const order = [];
  await viewer.page.focus('#chat-box');
  for (let i = 0; i < 9; i++) {
    order.push(
      await viewer.page.evaluate(() => {
        const e = document.activeElement;
        return e.closest('#chat') ? e.className + e.id : 'page';
      }),
    );
    await viewer.page.keyboard.press('Shift+Tab');
  }
  ok(
    'the keyboard reaches every part',
    ['body', 'link', 'close'].every(x => order.some(y => y.includes(x))),
    order,
  );
  ok(
    'nothing is kept in the browser for good',
    (await viewer.page.evaluate(() => localStorage.length)) === 0,
  );

  await officer.page.setViewportSize({ width: 1366, height: 768 });
  await officer.page.goto(site + '/history/?action=Asked+the+assistant');
  const history = await officer.page.textContent('table');
  ok(
    'the history says who asked and what was read, not what was asked',
    /Demo Staff/.test(history) && /Read: Approving, locking/.test(history) && !/How do I|SLOW/.test(history),
    history.slice(0, 300),
  );
  await admin.page.goto(site + '/admin/');
  await admin.page.click('text=Demo Registrar Office');
  await admin.page.click('#assistant button');
  await admin.page.waitForLoadState();
  await send('How do I approve a lease?', viewer.page);
  await ends(viewer.page);
  ok(
    'switched off, an open panel says so at once',
    (await text('#chat .fail', viewer.page)).startsWith('The assistant was switched off'),
  );
  await viewer.page.reload();
  ok('and the next page has none', (await viewer.page.locator('#ask').count()) === 0);
};
