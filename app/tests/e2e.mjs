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
    {
      cwd: process.env.ENGINE_DIR,
      // The maker's commands look for the video vendor's key before they speak of scenes.
      // The game under test talks to a stand-in for the vendor, and this is its key.
      env: { ...process.env, PYTHONPATH: 'src', REACTOR_API_KEY: 'rk_standin_the_games_own_key' },
      encoding: 'utf8',
    },
  );
}

/** The files a scene's moving picture needs. Nobody who does not step inside fetches them. */
const SCENE_FILES = /\/(walk|reactor_wasm|hls|mp4box)-[0-9a-f]+\.js$/;

function check(condition, what) {
  if (!condition) throw new Error(`FAILED: ${what}`);
  console.log(`  ok  ${what}`);
}

/** Wait until something is so, looking a few times a second, for at most fifteen seconds. */
async function until(so) {
  for (let tries = 0; tries < 150; tries += 1) {
    if (so()) return;
    await new Promise((resolve) => setTimeout(resolve, 100));
  }
  throw new Error(`FAILED: waited fifteen seconds for ${so}`);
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
  await guest.getByTestId('shelf').waitFor();
  check((await guest.getByTestId('shelf').innerText()).includes('written by the AI as you go'),
    'the first screen says what the stories are, and asks for one, before it shows them');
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
  const playerFetched = [];
  page.on('request', (request) => playerFetched.push(request.url()));
  page.on('pageerror', (error) => failures.push(`page error: ${error.message}`));
  page.on('console', (message) => message.type() === 'error' && failures.push(`console: ${message.text()}`));
  await page.goto(base + '/');
  await page.getByText('An AI writes the story.').waitFor();
  check(await page.getByText('Anthropic', { exact: false }).isVisible(), 'the first screen names who the words are sent to');
  await shot(page, '1-first-run');
  await page.getByTestId('agree').click();
  await page.getByTestId('shelf').waitFor();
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
  await page.getByTestId('shelf').waitFor();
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

  // -- a scene to step into -----------------------------------------------------------------------
  // The game starts each scene itself, here at a stand-in for the video vendor. The vendor's
  // own address is shut to this browser, so the moving picture never arrives: what is tried
  // is everything around it, through the pages the game serves.
  check(!playerFetched.some((url) => SCENE_FILES.test(url)),
    "a player who never steps inside fetched none of the video vendor's code");
  maker('switch', 'walks', 'on');
  // Before it makes a link, the command runs the game's own half of a scene with nobody
  // watching. Run with the stand-in's key, it reaches a stand-in and never the vendor.
  const tried = maker('walks', 'try');
  check(tried.includes("yes  a scene was started with the token")
    && tried.includes("yes  the vendor's recording shows it playing"),
    "trying a scene first runs the game's own half of one, and says each step that worked");
  const link = (tried.match(/\S+\/walk#\S+/) || [''])[0];
  check(link.startsWith(`${base}/walk#`), "the maker's test scene is a link to the site, with a pass in it");
  // Everyone in this test comes from one machine, and the game counts what one address
  // asks in a minute. This visitor is given an address of their own, the way the tunnel
  // names each visitor's on a real server.
  const stage = await browser.newContext({
    viewport: { width: 390, height: 844 }, deviceScaleFactor: 2,
    extraHTTPHeaders: { 'CF-Connecting-IP': '203.0.113.9' },
  });
  await stage.route(/reactor\.inc/, (route) => route.abort());
  const scene = await stage.newPage();
  scene.on('pageerror', (error) => failures.push(`scene page error: ${error.message}`));
  const sceneFetched = [];
  const asked = [];
  scene.on('request', (request) => {
    sceneFetched.push(request.url());
    if (request.url().includes('/v1/walk/')) asked.push([request.url().split('/v1/walk/')[1], request.postData() || '']);
  });
  await scene.goto(link);
  await scene.getByText('The scene did not start. Nothing was taken for it.').waitFor();
  check((await scene.getByTestId('walk-where').innerText()).startsWith('It stopped while this page was joining the scene.'),
    'a scene that does not start says how far its page had got');
  check(!scene.url().includes('#'), 'the pass is taken out of the address as soon as it is read');
  check(asked[0][0] === 'open' && asked[1][0] === 'enter', 'the page trades its pass once, then asks for its scene');
  check(asked.every(([, body]) => !body.includes('rk_')) && !(await scene.content()).includes('rk_'),
    "the vendor's key is nowhere in what the page sends or holds");
  check(sceneFetched.some((url) => /\/reactor_wasm-[0-9a-f]+\.js$/.test(url)),
    "the scene's own page is what fetches the vendor's code");
  check(asked.some(([step]) => step === 'leave'), 'a scene that cannot start is handed back to the game at once');
  check(await scene.evaluate(() => window.localStorage.length === 0), 'and the page keeps nothing on the device');
  await shot(scene, '9-scene-did-not-start');
  // It took nothing, so it may be tried again: three starts in all, and then no more.
  const times = (step) => asked.filter(([name]) => name === step).length;
  for (let again = 2; again <= 3; again += 1) {
    await scene.getByTestId('walk-again').click();
    await until(() => times('enter') >= again && times('leave') >= again);
    await scene.getByText('The scene did not start. Nothing was taken for it.').waitFor();
  }
  check(times('open') === 1, 'trying again asks only for the scene to begin: the pass was traded once');
  await scene.getByTestId('walk-again').click();
  await scene.getByText('This scene is over.').waitFor();
  check(!(await scene.getByTestId('walk-again').isVisible().catch(() => false)),
    'after three starts that came to nothing the game says the scene is over, and there is no fourth');
  const stood = maker('walks');
  check(stood.includes('Scenes: open.') && stood.includes('In the last day: 4 started'),
    'the maker is told how scenes stand: the rehearsal and three starts, and none is still held');
  check(/your test scene: did not play\. Its page could not join the scene at the vendor/.test(stood.replace(/\s+/g, ' ')),
    'and what became of the scene: its page could not join it, which places the fault in the browser');
  check(stood.includes('Held at the vendor now: 0 of'), 'and none of them was left running at the vendor');
  // The same link, opened again by anyone.
  const copied = await stage.newPage();
  await copied.goto(link);
  await copied.getByText('This link has been used, or a newer one has taken its place.', { exact: false }).waitFor();
  check(true, 'the link works once: opened again, it is refused');
  const madeUp = await stage.newPage();
  await madeUp.goto(`${base}/walk#${'x'.repeat(32)}`);
  await madeUp.getByText('This link has been used, or a newer one has taken its place.', { exact: false }).waitFor();
  await madeUp.goto(`${base}/walk`);
  await madeUp.getByText('This page opens from the game.', { exact: false }).waitFor();
  check(true, 'a made-up pass is refused, and the page with no pass says where it opens from');
  await stage.close();

  const real = failures.filter((line) => !line.includes('401') && !line.includes('Failed to load resource'));
  check(real.length === 0, `no errors in the browser's console (${real.join(' | ') || 'none'})`);
  console.log('\nall of it passed');
} finally {
  await browser.close();
}
