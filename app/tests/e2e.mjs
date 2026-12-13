// The web build in a real browser, against the real engine on stand-in models. A visitor
// finds the front page while the app is not open to everyone; an invited one gets in. Then
// the maker opens the app, and a person with a phone plays a short story from the first
// screen to an ending. Last, the same build is opened the way Telegram opens a Mini App,
// with data signed by the test bot's token.
//
// The engine serves the pages itself, from the API's own address, as it does on a server.
//
// Run through scripts/e2e.sh, which builds the pages and starts the engine.
import { execFileSync } from 'node:child_process';
import { createHmac } from 'node:crypto';
import { mkdirSync } from 'node:fs';
import { createRequire } from 'node:module';
import { join } from 'node:path';

// Playwright is this machine's own, not one of the app's packages.
const { chromium } = createRequire(import.meta.url)('playwright');

const SHOTS = process.env.SHOTS_DIR;
const TOKEN = process.env.BOT_TOKEN;
const base = process.env.SITE_URL; // the engine: its pages and its API at one address

/** One of the maker's own commands, run against the same game the API is serving. */
function maker(...words) {
  return execFileSync(
    'python3',
    ['-m', 'paracosm', '--config', process.env.GAME_CONFIG, '--home', process.env.GAME_HOME, ...words],
    { cwd: process.env.ENGINE_DIR, env: { ...process.env, PYTHONPATH: 'src' }, encoding: 'utf8' },
  );
}

function check(condition, what) {
  if (!condition) throw new Error(`FAILED: ${what}`);
  console.log(`  ok  ${what}`);
}

function signedInitData(userId) {
  const fields = { auth_date: String(Math.floor(Date.now() / 1000)), query_id: 'AAE',
    user: JSON.stringify({ id: userId, first_name: 'Test' }) };
  const text = Object.keys(fields).sort().map((key) => `${key}=${fields[key]}`).join('\n');
  const key = createHmac('sha256', 'WebAppData').update(TOKEN).digest();
  fields.hash = createHmac('sha256', key).update(text).digest('hex');
  return new URLSearchParams(fields).toString();
}

const browser = await chromium.launch();
const failures = [];
try {
  if (SHOTS) mkdirSync(SHOTS, { recursive: true });
  const shot = async (page, name) => SHOTS && page.screenshot({ path: join(SHOTS, `${name}.png`) });

  // -- the engine hands the pages over itself ---------------------------------------------------
  const front = await fetch(base + '/');
  check(front.status === 200 && (front.headers.get('content-type') || '').startsWith('text/html'),
    'the engine serves the front page at its own address');
  const script = (await front.text()).match(/src="(\/_expo\/static\/js\/web\/entry-[0-9a-f]+\.js)"/);
  const bundle = script ? await fetch(base + script[1]) : null;
  check(bundle && bundle.status === 200 && (bundle.headers.get('cache-control') || '').includes('immutable'),
    'the app itself is a file named by its contents, kept by the browser for good');
  const lost = await fetch(base + '/no/such/../page');
  check(lost.status === 404 && (await lost.text()).includes('<html'),
    'an address with nothing at it gets the site\'s own page for that');
  check((await fetch(base + '/v1/health')).status === 200, 'and the API answers at the same address');

  // -- a visitor, while the app is not open to everyone ---------------------------------------
  const passing = await browser.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2 });
  await passing.route('https://t.me/**', (route) => route.fulfill({ status: 200, contentType: 'text/html', body: 'Telegram' }));
  const visitor = await passing.newPage();
  visitor.on('pageerror', (error) => failures.push(`front page error: ${error.message}`));
  await visitor.goto(base + '/');
  await visitor.getByTestId('play-telegram').waitFor();
  check(!(await visitor.getByTestId('agree').isVisible().catch(() => false)), 'where the app is not open yet, a visitor gets the front page and is asked nothing');
  check(await visitor.evaluate(() => window.localStorage.length === 0), 'and nothing is kept on their device');
  await shot(visitor, '0-front-page');
  const [telegram] = await Promise.all([passing.waitForEvent('page'), visitor.getByTestId('play-telegram').click()]);
  await telegram.waitForURL('https://t.me/**');
  check(telegram.url() === 'https://t.me/paracosm_test_bot', 'its button leads to the game in Telegram');
  await visitor.getByText('Terms', { exact: true }).click();
  await visitor.waitForURL('**/terms');
  await visitor.waitForFunction(() => document.body.innerText.length > 1500);
  check(true, 'the terms are a page of the site, for anyone');
  await visitor.getByText('This is a draft. It is not yet in force.').waitFor();
  const termsText = await visitor.locator('body').innerText();
  check(!termsText.includes('{{') && !termsText.includes('Draft for the owner'), "they are the game's own copy: every blank filled, and no note to the owner");
  await passing.close();

  // -- an invited one -------------------------------------------------------------------------
  const invitation = maker('invite', 'new').split('\n').find((line) => line.startsWith('The app:')).split(/\s+/).pop();
  check(invitation.startsWith(`${base}/?s=inv-`), 'an invitation is a link to the site');
  const invited = await browser.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2 });
  const guest = await invited.newPage();
  await guest.goto(invitation);
  await guest.getByTestId('agree').click();
  await guest.getByText('Choose a story').waitFor();
  check(true, 'the invitation lets its holder in, through the same first screen');
  await invited.close();
  const late = await browser.newContext({ viewport: { width: 390, height: 844 } });
  const second = await late.newPage();
  await second.goto(invitation);
  await second.getByTestId('agree').click();
  await second.getByTestId('landing-note').waitFor();
  check((await second.getByTestId('landing-note').innerText()).includes('already been used'), 'and nobody else: the next person with that link is told it has been used');
  await late.close();

  // -- the maker opens the app, and a new player comes on a phone -----------------------------
  maker('switch', 'app_devices', 'on');
  const phone = await browser.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2 });
  const page = await phone.newPage();
  page.on('pageerror', (error) => failures.push(`page error: ${error.message}`));
  page.on('console', (message) => message.type() === 'error' && failures.push(`console: ${message.text()}`));
  await page.goto(base + '/');
  await page.getByText('An AI writes the story.').waitFor();
  check(await page.getByText('Anthropic', { exact: false }).isVisible(), 'the first screen names who the words are sent to');
  await shot(page, '1-first-run');
  await page.getByTestId('agree').click();
  await page.getByText('Choose a story').waitFor();
  check(await page.getByText('The Drowned Light').first().isVisible(), 'the shelf shows the starter story');
  await shot(page, '2-home');

  await page.getByTestId('world-drowned-light').click();
  await page.getByText('Rain comes sideways').waitFor();
  const goal = page.getByTestId('goal');
  check((await goal.innerText()).includes('Relight the lamp'), 'the goal is at the top of the story screen');
  check((await goal.innerText()).includes('Chapter 1 of 3'), 'and so is where the story stands');
  await shot(page, '3-scene-one');

  // A tap, then a typed action, then taps to the ending. The goal stays in view throughout.
  await page.getByTestId('choice-2').last().click();
  await page.getByText('d20(').first().waitFor();
  check(await goal.isVisible(), 'the goal is still in view after a turn');
  await page.getByTestId('say').fill('search the stair for the keeper’s lantern');
  await page.getByTestId('send').click();
  await page.waitForFunction(() => document.body.innerText.split('d20(').length > 2);
  await shot(page, '4-after-typing');
  let ended = false;
  for (let turn = 0; turn < 30 && !ended; turn += 1) {
    const before = await page.locator('[data-testid^="choice-"]').count();
    await page.getByTestId('choice-1').last().click();
    await page.waitForFunction(
      (count) => document.body.innerText.includes('Tell another story')
        || document.querySelectorAll('[data-testid^="choice-"]').length !== count
        || !document.body.innerText.includes('The Game Master is writing'),
      before,
    );
    await page.waitForFunction(() => !document.body.innerText.includes('The Game Master is writing'));
    ended = await page.getByText('Tell another story').isVisible().catch(() => false);
  }
  check(ended, 'the story reaches a real ending, with a way on');
  await page.getByText('A card to pass on').waitFor({ timeout: 15000 });
  check(true, 'the card to pass on arrives after the ending, unasked');
  await shot(page, '5-ending');

  await page.getByTestId('tab-table').click();
  await page.getByText('Quest log').waitFor();
  check(await page.getByText('Mira Voss').first().isVisible(), 'the table shows the hero');
  check(await page.getByText('Map').first().isVisible(), 'and the map');
  await shot(page, '6-table');

  await page.getByTestId('tab-passport').click();
  await page.getByText('Endings found').waitFor();
  check(await page.getByText('The Drowned Light', { exact: false }).first().isVisible(), 'the passport holds the ending just reached');
  await shot(page, '7-passport');

  // Coming back later: the same install is the same player, with no sign-in screen.
  await page.goto(base + '/');
  await page.getByText('Choose a story').waitFor();
  check(!(await page.getByText('An AI writes the story.').isVisible().catch(() => false)), 'a returning player is not asked to agree again');

  // A scene can be reported from where it is read, and the player chooses what is sent.
  await page.getByTestId('tab-story').click();
  await page.getByTestId('report').click();
  await page.getByText('Report the last scene?').waitFor();
  await page.getByText('Send without the scene').click();
  await page.getByText('Reported. Thank you').waitFor();
  check(maker('desk', 'list').includes('report'), 'a scene reported from under it is on the maker\'s desk');

  // The plans have a screen of their own. In a browser there is no store, and it says so.
  await page.goto(base + '/plans');
  await page.getByText('Plans are not on sale in the app yet.').waitFor();
  check(await page.getByText('You are playing as a Visitor', { exact: false }).isVisible(), 'the plans screen says where the player stands');
  check(!(await page.getByText('Restore purchases').isVisible().catch(() => false)), 'and in a browser nothing is offered for sale');

  // Deleting the account clears the device too: what comes next is a first screen.
  await page.goto(base + '/settings');
  const signIn = await page.evaluate(() => window.localStorage.getItem('paracosm.token'));
  await page.getByText('Delete my account and everything in it').click();
  await page.getByText('Delete everything').click();
  await page.getByTestId('agree').waitFor({ timeout: 15000 });
  const left = await page.evaluate(() => Object.keys(window.localStorage).filter((key) => key.startsWith('paracosm.')));
  check(left.length === 0, `deleting the account leaves nothing of it on the device (${left.join(', ') || 'nothing'})`);
  let gone = 0;
  for (let tries = 0; tries < 20 && gone !== 401; tries += 1) {
    gone = (await fetch(base + '/v1/home', { headers: { Authorization: `Bearer ${signIn}` } })).status;
    if (gone !== 401) await new Promise((resolve) => setTimeout(resolve, 500));
  }
  check(Boolean(signIn) && gone === 401, 'and the game no longer knows the sign-in it had');
  await phone.close();

  // -- the same build, opened by Telegram as a Mini App ----------------------------------------
  const inside = await browser.newContext({ viewport: { width: 390, height: 700 }, deviceScaleFactor: 2 });
  const mini = await inside.newPage();
  mini.on('pageerror', (error) => failures.push(`mini app page error: ${error.message}`));
  await mini.goto(`${base}/#tgWebAppData=${encodeURIComponent(signedInitData(424242))}&tgWebAppVersion=9.0`);
  await mini.getByText('In Telegram, the story is played in your chat with the game.').waitFor();
  check(true, 'opened with data signed by the bot, it signs in as that Telegram user');
  check(!(await mini.getByText('An AI writes the story.').isVisible().catch(() => false)), 'and does not ask them to agree again');
  await mini.getByTestId('tab-table').click();
  await mini.getByText('No story is open.').waitFor();
  check(true, 'the table view opens inside Telegram');
  await shot(mini, '8-mini-app');
  await inside.close();

  // Data that Telegram did not sign opens nothing.
  const forged = await browser.newContext({ viewport: { width: 390, height: 700 } });
  const bad = await forged.newPage();
  await bad.goto(`${base}/#tgWebAppData=${encodeURIComponent('user=%7B%22id%22%3A1%7D&hash=abc')}`);
  await bad.getByText('The game cannot be reached').waitFor();
  check(true, 'data that Telegram did not sign signs nobody in');
  await forged.close();

  const real = failures.filter((line) => !line.includes('401') && !line.includes('Failed to load resource'));
  check(real.length === 0, `no errors in the browser's console (${real.join(' | ') || 'none'})`);
  console.log('\nall of it passed');
} finally {
  await browser.close();
}
