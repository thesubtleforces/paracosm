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
import { createHash, createHmac } from 'node:crypto';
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

/**
 * As it is on a machine with a picture key: the face of one player's own hero, drawn and
 * kept. The stand-in vendor's pictures cannot be kept, so the play-through leaves one
 * where the game would have. ``install`` is the name the game knows the player's app by.
 */
function keepTheirFace(install) {
  const code = [
    'import sqlite3, sys',
    'from pathlib import Path',
    'from paracosm.paths import WORLDS_DIR',
    'from paracosm.store import mediastore',
    'home, install = Path(sys.argv[1]), sys.argv[2]',
    'face = (WORLDS_DIR / "silent-bell" / "hero-1.jpg").read_bytes()  # any drawn face will do',
    'name = mediastore.keep_face(home, face, "image/jpeg", install)',
    'db = sqlite3.connect(home / "main.db")',
    'done = db.execute("UPDATE heroes SET face = ? WHERE player_id = (SELECT player_id FROM identities"',
    '                  " WHERE platform = \'app\' AND external_id = ?)", (name, install))',
    'db.commit()',
    'assert done.rowcount == 1, "nobody of their own to give a face to"',
    'print(name)',
  ].join('\n');
  return execFileSync('python3', ['-c', code, process.env.GAME_HOME, install], {
    cwd: process.env.ENGINE_DIR,
    env: { ...process.env, PYTHONPATH: 'src' },
    encoding: 'utf8',
  }).trim();
}

/**
 * What the maker is told of scenes, once it says ``so``. A page tells the game that it has
 * left and does not wait to hear back, so the game may be a moment behind the page.
 */
async function scenesStand(so) {
  let said = '';
  for (let tries = 0; tries < 20; tries += 1) {
    said = maker('walks').replace(/\s+/g, ' ');
    if (so.test(said)) return said;
    await new Promise((resolve) => setTimeout(resolve, 500));
  }
  throw new Error(`FAILED: waited for the maker to be told ${so}, and was told: ${said}`);
}

/** The files a scene's moving picture needs. Nobody who does not step inside fetches them. */
const SCENE_FILES = /\/(walk|reactor_wasm|hls|mp4box|lib-[A-Z0-9]+)-[0-9a-f]+\.js$/;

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
  // The page does not describe the game, it begins one: two lines of a story, the Game
  // Master (an AI, said in its first breath), and the promise. The words are the game's own.
  check((await visitor.getByTestId('epigraph').innerText()) === 'The ferryman said three coins.\nYou have two.',
    'the front page opens on two lines of a story');
  check((await visitor.getByTestId('front-welcome').innerText()).startsWith("Welcome in. I'm the Game Master: an AI, which you should know."),
    'then the Game Master speaks, and says at once that it is an AI');
  check((await visitor.getByTestId('promise').innerText()) === 'Many endings. Find yours.', 'and the promise is the one that was chosen');
  check((await visitor.getByTestId('the-word').innerText()) === 'n. a richly detailed imaginary world.', "with the word's meaning under the name");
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
  const shelfSays = await guest.getByTestId('shelf').innerText();
  check(shelfSays.includes('ready') && shelfSays.includes('more than one ending') && shelfSays.includes('describe a world of your own'),
    'the first screen says what the stories are, and asks for one, before it shows them');
  check((await guest.getByTestId('welcome').innerText()).startsWith("Welcome in. I'm the Game Master: an AI, which you should know."),
    'the shelf opens on the Game Master, who says who it is to someone new');
  check((await guest.getByTestId('epigraph').count()) === 0, 'and nothing stands above it: no lines of a story that say nothing of whose they are');
  // Each story's own two lines are on its card, under its name and above who you are in it.
  const itsLines = guest.getByTestId('hook-drowned-light');
  check((await itsLines.innerText()) === 'The lamp has gone dark.\nOut past the reef, a ship is still coming.',
    'a story’s own two lines stand on its card, a line each');
  const heights = await guest.getByTestId('world-drowned-light').evaluate((card) => {
    const top = (found) => found.getBoundingClientRect().top;
    const named = (text) => [...card.querySelectorAll('div')].find((each) => each.children.length === 0 && each.textContent === text);
    const lines = card.querySelector('[data-testid="hook-drowned-light"]');
    return { name: top(named('The Drowned Light')), lines: top(lines), who: top([...card.querySelectorAll('div')].find((each) => each.children.length === 0 && each.textContent.startsWith('You are the lighthouse'))) };
  });
  check(heights.name < heights.lines && heights.lines < heights.who, 'under its name, and before who you are in it');
  check((await guest.getByTestId('shelf-heading').innerText()).toLowerCase() === 'on the shelf', 'and the stories have a heading of their own');
  check(true, 'the invitation lets its holder in, through the same first screen');
  // A story built from a sentence has had no card to say what it is. It says so under its
  // name, before its first scene: who its player is, and what has happened.
  await guest.getByTestId('idea').fill('A ferry that crosses only at night, and a passenger nobody saw come aboard');
  await guest.getByTestId('build').click();
  await guest.getByTestId('choice-begin').click(); // "Begin (I am 18 or over)"
  const saidFirst = guest.getByTestId('premise');
  await saidFirst.waitFor();
  check((await saidFirst.innerText()) === 'You are the one sent to see to it. A ferry that crosses only at night, and a passenger nobody saw come aboard.',
    'a story built from a sentence says first who its player is and what has happened');
  const aboveIt = await saidFirst.boundingBox();
  const itsPlace = await guest.getByTestId('place').boundingBox();
  check(aboveIt && itsPlace && aboveIt.y < itsPlace.y, 'above where its first scene is, and the scene');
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

  // Inside a story the app wears the story's own colours: the page itself, and the
  // words on it. By itself, on the shelf, it is the quiet look.
  const ground = () => page.evaluate(() => getComputedStyle(document.body).backgroundColor);
  const QUIET = 'rgb(18, 20, 27)';
  const STORM = 'rgb(13, 23, 26)'; // the demonstration story's own ground
  const wears = async (colour) => {
    for (let tries = 0; tries < 50; tries += 1) {
      if ((await ground()) === colour) return true;
      await new Promise((resolve) => setTimeout(resolve, 100));
    }
    return false;
  };
  check(await wears(QUIET), 'the shelf is the app by itself, in the quiet look');

  // A story from the shelf asks who will be played before it begins.
  await page.getByTestId('world-drowned-light').click();
  await page.getByText('Who will you be?').waitFor();
  check(await wears(STORM), 'choosing who to play is already inside the story: the app wears its colours');
  const told = await page.locator('body').innerText();
  check(told.includes('Two people it could happen to.'), 'it says how many there are to choose from');
  check(told.includes('Mira Voss') && told.includes('Tobias Kell'), 'and who they are');
  check(told.includes('Best at Wits') && told.includes('Best at Might'), 'each with the one thing they do best');
  check((await page.getByTestId('begin-as').innerText()).trim() === 'Begin as Mira', 'the first of them is chosen already');
  check((await page.getByTestId('best-means').innerText()) === 'Mira is best at Wits: sharp eyes, quick thinking.',
    'and by the button it says what she is best at, in plain words');
  check(told.includes('By choosing one you confirm you are 18 or older'), 'someone new is told there what beginning confirms');
  await page.getByTestId('hero-1').click();
  check((await page.getByTestId('begin-as').innerText()).trim() === 'Begin as Tobias', 'choosing another changes who the story begins as');
  check((await page.getByTestId('best-means').innerText()) === 'Tobias is best at Might: strength and force.',
    'and what is said of them');
  check((await page.getByTestId('hero-1').getAttribute('aria-checked')) === 'true', 'and says so to someone who is listening');
  await shot(page, '2b-who-will-you-be');
  await page.getByTestId('hero-back').click();
  await page.getByTestId('shelf').waitFor();
  check(await wears(QUIET), 'going back is the shelf again, quiet, with nothing begun');
  await page.getByTestId('world-drowned-light').click();
  await page.getByText('Who will you be?').waitFor();
  check((await page.getByTestId('begin-as').innerText()).trim() === 'Begin as Mira', 'asked again, the first is chosen again');

  // Someone of the player's own, from a sentence written under the faces.
  check((await page.getByTestId('describe-own').innerText()).trim() === 'Describe someone of your own',
    'under the faces is a line that offers someone of their own');
  await page.getByTestId('describe-own').click();
  // An age under 18, said as "I am": theirs, or the hero's? The game asks, in its own words.
  await page.getByTestId('describe-input').fill("I'm sixteen, a squire with a stolen horse");
  await page.getByTestId('describe-make').click();
  await page.getByTestId('describe-answer-hero').waitFor();
  check((await page.getByTestId('describe-said').innerText()).trim() === 'Is that you, or the hero you would play?'
    && (await page.getByTestId('describe-answer-me').innerText()).trim() === 'That is me',
    'an age under 18 said as "I am" is asked about, with a button for each answer');
  await shot(page, '2c-you-or-your-hero');
  await page.getByTestId('describe-answer-hero').click();
  await page.getByText('Heroes here are grown. Tell me about someone of eighteen or more.').waitFor();
  check((await page.getByTestId('describe-answer-hero').count()) === 0 && (await page.getByTestId('hero-2').count()) === 0,
    'the hero\u2019s, then: a hero is an adult, nobody is made, and the question is put away');
  await page.getByTestId('describe-input').fill('a retired lighthouse keeper with a bad knee');
  await shot(page, '2c-writing-someone');
  await page.getByTestId('describe-make').click();
  await page.getByTestId('hero-2').waitFor();
  check((await page.getByTestId('hero-2').getAttribute('aria-checked')) === 'true',
    'a sentence becomes someone to play, and they are the one chosen');
  const mine = await page.getByTestId('hero-2').innerText();
  check(mine.includes('a retired lighthouse keeper with a bad knee') && mine.includes('Yours · Best at Wits'),
    'they stand last, marked as theirs, with what they do best');
  check((await page.getByTestId('describe-own').innerText()).trim() === 'Describe someone else',
    'and another may be described in their place');
  check((await page.getByTestId('begin-as').innerText()).trim().startsWith('Begin as '), 'the story would begin as them');
  await shot(page, '2c-someone-of-your-own');
  // The rest of this play-through is Mira's, as it was.
  await page.getByTestId('hero-0').click();
  check((await page.getByTestId('begin-as').innerText()).trim() === 'Begin as Mira', 'and the story\u2019s own people are still to be chosen');

  await page.getByTestId('begin-as').click();
  await page.getByText('Rain comes sideways').waitFor();
  const goal = page.getByTestId('goal');
  check((await goal.innerText()).includes('Relight the lamp'), 'the goal is at the top of the story screen');
  check((await goal.innerText()).includes('Chapter 1 of 3'), 'and so is where the story stands');
  // Whether something is where a reader's eye begins: under the goal, in the upper part of
  // the screen. The page moves to it over a moment, so it is looked for until it is there.
  const atTheTop = async (locator) => {
    for (let tries = 0; tries < 40; tries += 1) {
      const [box, head] = [await locator.boundingBox(), await goal.boundingBox()];
      if (box && head && box.y >= head.y + head.height - 1 && box.y < 844 / 2) return true;
      await page.waitForTimeout(100);
    }
    return false;
  };
  // A story opens under the one shape, with its name under it: the way in. The
  // demonstration story has no picture of its own, so its arch holds its own light.
  const wayIn = page.getByTestId('opening-arch');
  check((await wayIn.count()) === 1, 'the story opens under the one shape, the arch');
  check(await page.getByText('The Drowned Light', { exact: true }).isVisible(), 'with its name under it');
  check(await atTheTop(wayIn), 'and it is entered there: the arch is the first thing under the goal');
  // Over its first words, where it opens: said again only when the story moves.
  const openedAt = page.getByTestId('place');
  check((await openedAt.count()) === 1 && (await openedAt.innerText()).toLowerCase() === 'the foot of the lighthouse stair',
    'the opening says where the story is, over its words');
  await shot(page, '3-scene-one');
  check(await wears(STORM), 'the story screen takes the story’s own colours');
  check(
    (await page.getByText('Rain comes sideways').evaluate((words) => getComputedStyle(words).color)) === 'rgb(231, 240, 238)',
    'and its words are set in them',
  );

  // Before anything is tapped, each choice says the chance that it works and what it
  // risks. One that is not rolled for says neither.
  const onButton = (key) => page.getByTestId(`choice-${key}`).last().innerText();
  check(/Climb to the lamp room\s+70%\s+risks harm$/.test(await onButton(1)), 'a choice says its chance and its risk');
  check(/\s75%\s+risks time$/.test(await onButton(2)), 'and so does the next, from the hero’s own skill');
  check(!(await onButton(3)).includes('%'), 'a choice that cannot fail shows no number');
  // Someone listening and not looking is told the same in one sentence, with no emoji read out.
  check((await page.getByTestId('choice-1').last().getAttribute('aria-label')) === 'Climb to the lamp room · 70% · risks harm',
    'and a screen reader is told it in one sentence');

  // Each choice is drawn as the kind of thing it is. A chat shows that as an emoji; the app
  // shows none, here or anywhere on the screen.
  const drawnAs = async (key, kind) =>
    (await page.getByTestId(`choice-${key}`).last().getByTestId(`icon-${kind}`).count()) === 1;
  check((await drawnAs(1, 'climb')) && (await drawnAs(2, 'search')) && (await drawnAs(3, 'use')),
    'each choice carries the drawing for its kind');
  check(!/\p{Extended_Pictographic}/u.test(await page.locator('body').innerText()),
    'and the story screen shows no emoji at all');

  // A tap, then a typed action, then taps to the ending. The goal stays in view throughout.
  await page.getByTestId('choice-2').last().click();
  const bar = page.getByTestId('roll-bar').first();
  await bar.waitFor();
  const drawn = await bar.innerText();
  check((await bar.getByTestId('roll-what').innerText()) === 'Search the keeper\'s quarters' && !/% chance|Wits/.test(drawn),
    'the roll opens on what was tried, in the words of the choice, and names no strength');
  check(/Needed 9 · rolled \d+/.test(drawn), 'then what the die had to show, and what it showed');
  // Whatever the die showed: a plain result, a near miss ("Close: it works, at a cost") or
  // a natural 20 or 1. One run in four is not a plain result, and this used to fail on it.
  check(/\bit (works|fails)/i.test(await bar.getByTestId('roll-verdict').innerText()), 'and what came of it, in plain words');
  const landed = await bar.locator('[data-testid^="roll-landed-"]').count();
  check(landed === 1, 'the bar marks the one face the die landed on');
  check(!(await page.locator('body').innerText()).includes('d20('), 'no tabletop notation is shown');
  check(await goal.isVisible(), 'the goal is still in view after a turn');
  check(await atTheTop(bar), 'the scene that answers a move is read from its top: its roll first');

  // That scene introduced someone. It says so under its words, with their face: the one
  // this machine drew when the story's plan was written, fetched from the game.
  const metRows = page.getByTestId('met');
  await metRows.first().waitFor();
  check((await metRows.first().innerText()).replace(/\s+/g, ' ').trim() === 'You have met Aldous Brine',
    'a scene that introduces someone says so under its words');
  // And in its words, his name is set a little heavier where it is first said.
  const heavier = page.getByTestId('named');
  check((await heavier.count()) === 1 && (await heavier.innerText()) === 'Aldous Brine'
    && (await heavier.evaluate((name) => getComputedStyle(name).fontFamily)).includes('Newsreader_500Medium'),
    'and sets his name a little heavier where it first says it');
  check((await page.getByTestId('place').count()) === 1, 'the story has not moved, so no place is said again');
  const drawnFace = metRows.first().locator('img');
  await page.waitForFunction(
    (img) => img && img.complete && img.naturalWidth > 0, await drawnFace.elementHandle(), { timeout: 15000 },
  );
  check(/\/v1\/face\/drowned-light\/[0-9a-f]{32}\.jpg$/.test(await drawnFace.getAttribute('src')),
    'with their face, from an address only someone who has met them is given');
  check((await metRows.first().getAttribute('aria-label')) === 'You have met Aldous Brine, the keeper of the light',
    'and a screen reader is told who they are');

  // The reader is at the top of a scene longer than the screen, and types. While the game
  // is writing, the page goes to its foot, where that is said. The answer is held back
  // here for a moment so that there is a while to look in.
  await page.route(
    '**/v1/turns',
    async (route) => {
      await new Promise((resolve) => setTimeout(resolve, 1500));
      await route.continue();
    },
    { times: 1 }, // this one move, and no other: the hold lets go of itself
  );
  await page.getByTestId('say').fill('search the stair for the keeper’s lantern');
  await page.getByTestId('send').click();
  const writing = page.getByText('The Game Master is writing');
  await writing.waitFor();
  let writingSeen = false;
  for (let tries = 0; tries < 12 && !writingSeen; tries += 1) {
    const box = await writing.boundingBox().catch(() => null);
    writingSeen = Boolean(box) && box.y > 95 && box.y + box.height < 720;
    if (!writingSeen) await page.waitForTimeout(100);
  }
  check(writingSeen, 'while the game is writing, the page goes to its foot, where that is said');
  await page.waitForFunction(() => document.querySelectorAll('[data-testid="roll-bar"]').length > 1);
  // The next scene introduces the other, whose face nobody has drawn: the arch holds the
  // story's own light in its place.
  await page.waitForFunction(() => document.querySelectorAll('[data-testid="met"]').length === 2);
  check((await metRows.nth(1).innerText()).replace(/\s+/g, ' ').trim() === 'You have met Nell Harrow',
    'the next scene introduces the next of them');
  check((await metRows.nth(1).locator('img').count()) === 0, 'and someone with no face stands under the story’s own light');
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
  check(/\d+ turns · \d+ of \d+ rolls went your way/.test(await page.locator('body').innerText()),
    'the ending says how the dice went, in plain words');
  check(await page.getByTestId('ending-arch').count() === 1, 'the ending stands under the one shape, the arch');
  // An ending is longer than a screen. It is entered where it begins, and not at the
  // buttons and the card under it, where the page used to go.
  check(await atTheTop(page.getByTestId('ending-arch')), 'and is entered at its top, with the arch in view');
  const counted = page.getByTestId('endings-count');
  check(/^1 of \d+ endings · /.test((await counted.innerText()).trim()), 'and says how many of the story’s endings are found now');
  const pipsFound = await counted.getByTestId('pip-found').count();
  const pipsLeft = await counted.getByTestId('pip-left').count();
  check(pipsFound === 1 && pipsLeft >= 1, 'with a small arch for each ending: the one found is lit, the rest wait');
  await page.getByText('A card to pass on').waitFor({ timeout: 15000 });
  check(true, 'the card to pass on arrives after the ending, unasked');
  await page.waitForTimeout(600); // long enough for a page that was going to move to have moved
  check(await atTheTop(page.getByTestId('ending-arch')), 'and takes nobody away from the ending they are reading');
  await shot(page, '5-ending');

  await page.getByTestId('tab-table').click();
  await page.getByText('Quest log').waitFor();
  check(await page.getByText('Mira Voss').first().isVisible(), 'the table shows the hero');
  const strengths = (await page.getByTestId('strength').allInnerTexts()).map((line) => line.replace(/\s+/g, ' ').trim());
  check(strengths.length === 5 && strengths[0] === 'Wits +2 sharp eyes, quick thinking' && strengths[4] === 'Presence +0 winning people over',
    `with each of her strengths on a line, the best first, and what it is in plain words (${strengths[0]})`);
  check(await page.getByText('Map').first().isVisible(), 'and the map');
  // The story's map: the picture this machine drew of its places, dark, and lit where the
  // story has been. A place it has come to is named; one it has not is a mark and no more.
  const map = page.getByTestId('story-map');
  await map.waitFor();
  const mapPicture = map.locator('img').first();
  check(/\/v1\/map\/drowned-light\/[0-9a-f]{32}\.jpg$/.test(await mapPicture.getAttribute('src')),
    'the map is the picture drawn beside the story’s plan, by an address nobody could guess');
  check(await mapPicture.evaluate((img) => img.complete && img.naturalWidth > 0), 'and the picture arrives');
  const mapCount = (await page.getByTestId('map-count').innerText()).trim();
  const [, foundSoFar, ofAll] = mapCount.match(/^(\d) of (\d) places found$/) ?? [];
  check(Number(ofAll) === 6 && Number(foundSoFar) >= 1 && Number(foundSoFar) < 6,
    `under it, how many of the story’s places have been found (${mapCount})`);
  const [lights, marksFound, marksNot, ringed, namesShown] = await Promise.all(
    ['map-light', 'map-found', 'map-unfound', 'map-here', 'map-name'].map((id) => map.locator(`[data-testid="${id}"]`).count()),
  );
  check(lights === Number(foundSoFar) && marksFound === Number(foundSoFar), 'a light and a mark for each place found');
  check(marksNot === 6 - Number(foundSoFar), 'a faint ring for each that is not');
  check(namesShown === Number(foundSoFar) && ringed <= 1, 'and a name by each place found, and by no other');
  const mapSays = await map.innerText();
  check(mapSays.includes('The lighthouse stair') && !mapSays.includes('The cove'),
    'where the story began is named on it, and somewhere it never went is not');
  const nights = await map.locator('svg mask').count();
  check(nights === 1 && (await map.locator('svg radialGradient').count()) === 1, 'the night over it is drawn, with one light the same for every place');
  const mapBox = await map.boundingBox();
  check(mapBox && Math.abs(mapBox.width - mapBox.height) < 1 && mapBox.width <= 358 && mapBox.width >= 300,
    'the map is square and as wide as its card');
  check((await page.getByText(/^1\. /).count()) === 0, 'and the list of places it takes the place of is not shown beside it');
  check((await page.getByTestId('map-here-words').innerText()).startsWith('You are here: '), 'with where the story is now, in words');
  check(await wears(STORM), 'the story’s table wears the story’s colours too');
  // Whoever the story introduced is gathered here, in the order they were met, and nobody else.
  const gathered = page.getByTestId('person');
  check(await page.getByText('People you have met').isVisible() && (await gathered.count()) === 2,
    'the table gathers the people the story has introduced');
  const keeperSaid = (await gathered.nth(0).innerText()).replace(/\s+/g, ' ').trim();
  check(/^Aldous Brine the keeper of the light Met: .+, chapter 1$/.test(keeperSaid),
    'each with who they are and where they were met');
  check((await gathered.nth(0).locator('img').count()) === 1 && (await gathered.nth(1).locator('img').count()) === 0,
    'and their face where this machine has drawn one');
  check((await gathered.nth(1).innerText()).includes('Nell Harrow'), 'in the order they were met');
  const [leftBox, rightBox] = [await gathered.nth(0).boundingBox(), await gathered.nth(1).boundingBox()];
  check(leftBox && rightBox && Math.abs(leftBox.y - rightBox.y) < 2 && rightBox.x > leftBox.x + leftBox.width,
    'two abreast on a phone');
  await shot(page, '6-table');

  // Back from the table, the story is where its newest scene begins, as it is whenever the
  // screen is opened: here that is the ending, with the card and the rest below it.
  await page.getByTestId('tab-story').click();
  await page.getByTestId('ending-arch').waitFor();
  await page.waitForTimeout(600);
  check(await atTheTop(page.getByTestId('ending-arch')), 'coming back to a story, the reader is put where its newest scene begins');

  await page.getByTestId('tab-passport').click();
  // The passport's own count is waited for, and not the words "Endings found": the ending
  // on the screen just left says them too, and is still there for a moment.
  await page.getByTestId('passport-count').waitFor();
  const stamped = page.getByTestId('ending-found').first();
  await stamped.waitFor();
  check((await stamped.innerText()).includes('The Drowned Light'), 'the passport holds the ending just reached');
  check(await wears(QUIET), 'away from the story the app is by itself again, in the quiet look');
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

  // -- a scene under its picture ------------------------------------------------------------------
  // Someone on a plan is drawn a picture of a scene as it is played. The picture is made
  // after the scene's words and comes some seconds later: here from a stand-in for the
  // picture vendor, three seconds on. Its place over the scene is kept from the start, so
  // nothing that is being read moves when it comes.
  const framed = await browser.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2 });
  const reader = await framed.newPage();
  reader.on('pageerror', (error) => failures.push(`reader page error: ${error.message}`));
  reader.on('console', (message) => message.type() === 'error' && failures.push(`reader console: ${message.text()}`));
  const asked = { count: 0, since: Date.now() };
  reader.on('request', (request) => {
    if (request.url().includes('/v1/')) asked.count += 1;
  });
  reader.on('response', (answer) => answer.status() >= 400 && failures.push(`the reader was answered ${answer.status()} for ${answer.url()}`));
  // Every answer of the game's that carries a picture of a scene can be held at the door,
  // so that the page is seen before the picture and after it, however fast either is.
  const door = { wait: null, open: () => undefined, held: 0 };
  const shutTheDoor = () => {
    door.held = 0;
    door.wait = new Promise((resolve) => {
      door.open = () => {
        door.wait = null;
        resolve();
      };
    });
  };
  await reader.route('**/v1/feed**', async (route) => {
    const answer = await route.fetch();
    const said = await answer.json().catch(() => ({}));
    const pictured = (said.turns || []).some((turn) => turn.reply && turn.reply.kind === 'media' && turn.reply.of);
    if (pictured && door.wait) {
      door.held += 1;
      await door.wait;
    }
    await route.fulfill({ response: answer });
  });
  await reader.goto(base + '/');
  await reader.getByTestId('agree').click();
  await reader.getByTestId('shelf').waitFor();
  // The maker gives this player a plan. An install is known to the game by a name made
  // from its own secret, which never leaves the device.
  const secret = await reader.evaluate(() => window.localStorage.getItem('paracosm.install'));
  const known = 'dev_' + createHash('sha256').update(`paracosm-device:${secret}`).digest('hex').slice(0, 32);
  check(maker('grant', 'give', known, 'resident', '--platform', 'app').includes('has Resident'), 'the maker gives a player a plan');

  const top = async (locator) => Math.round((await locator.boundingBox()).y);
  // The page moves to a new scene over a moment. Where things are is asked once it has
  // come to rest.
  const atRest = async (locator) => {
    let last = Number.NaN;
    for (let tries = 0; tries < 40; tries += 1) {
      const now = await top(locator);
      if (now === last) return now;
      last = now;
      await reader.waitForTimeout(200);
    }
    throw new Error('FAILED: the page never came to rest');
  };
  const loaded = (testId) =>
    reader.waitForFunction(
      (id) => {
        const all = document.querySelectorAll(`[data-testid="${id}"]`);
        const img = all.length ? all[all.length - 1].querySelector('img') : null;
        return Boolean(img && img.complete && img.naturalWidth > 0) && getComputedStyle(all[all.length - 1]).opacity === '1';
      },
      testId,
      { timeout: 20000 },
    );
  const underGoal = async (locator) => {
    const head = await reader.getByTestId('goal').boundingBox();
    for (let tries = 0; tries < 40; tries += 1) {
      const box = await locator.boundingBox();
      if (box && head && box.y >= head.y + head.height - 1 && box.y < 844 / 2) return true;
      await reader.waitForTimeout(100);
    }
    return false;
  };

  // The story opens, and its own picture has yet to be drawn.
  shutTheDoor();
  await reader.getByTestId('world-drowned-light').click();
  await reader.getByTestId('begin-as').click();
  const firstWords = reader.getByText('Rain comes sideways');
  await firstWords.waitFor();
  const doorway = reader.getByTestId('opening-arch');
  check((await doorway.count()) === 1 && (await reader.getByTestId('opening-arch-picture').count()) === 0,
    'a story whose picture is still being drawn opens under its arch, with the story’s own light in it');
  const [archAt, wordsAt] = [await atRest(doorway), await top(firstWords)];
  await until(() => door.held > 0);
  check((await reader.getByTestId('opening-arch-picture').count()) === 0 && (await top(firstWords)) === wordsAt,
    'the picture is drawn a while after the words, and the page waits as it was');
  await shot(reader, '7a-opening-kept');
  door.open();
  await loaded('opening-arch-picture');
  check((await top(doorway)) === archAt && (await top(firstWords)) === wordsAt,
    'the picture comes up in the arch that waited for it, and the words under it stay where they were');
  check((await reader.getByTestId('picture').count()) === 0, 'it is drawn once, over the opening, and not again as a card');
  await shot(reader, '7b-opening-pictured');

  // A picture for every scene, asked for in the player's own words. The game says it is
  // so, and the scene still waits for its answer: its buttons are where they were.
  const offered = () => reader.locator('[data-testid^="choice-"]').evaluateAll((all) => all
    .map((button) => `${button.dataset.testid}:${button.getAttribute('aria-disabled') === 'true' ? 'off' : 'on'}`).join(' '));
  const asOffered = await offered();
  await reader.getByTestId('say').fill('ooc: more pictures');
  await reader.getByTestId('send').click();
  await reader.getByText('Pictures: more.').waitFor();
  check(asOffered.includes('choice-1:on') && asOffered.includes('choice-2:on') && (await offered()) === asOffered,
    'a setting typed in the player’s own words leaves the scene’s buttons where they were');
  check((await reader.getByTestId('say').getAttribute('placeholder')) === '\u2026or tell me what you\'d rather do.',
    'and the box to type in still says what the scene said');
  // Then a move, by one of those buttons.
  shutTheDoor();
  await reader.getByTestId('choice-2').last().click();
  const kept = reader.getByTestId('scene-arch');
  await kept.waitFor();
  const rolled = reader.getByTestId('roll-bar').last();
  await rolled.waitFor();
  check((await kept.count()) === 1 && (await reader.getByTestId('scene-arch-picture').count()) === 0,
    'a scene the game is drawing a picture for has the picture’s place over it from the start');
  check(await underGoal(kept), 'and is read from its top: the arch first');
  const choices = reader.locator('[data-testid^="choice-"]').last();
  const before = { arch: await atRest(kept), roll: await top(rolled), choice: await top(choices) };
  check(before.arch < before.roll && before.roll < before.choice, 'the picture’s place, then how the dice fell, then the telling and what to do');
  const box = await kept.boundingBox();
  check(Math.round(box.width) === 358 && Math.abs(box.height - 161) <= 1, 'the place is the width of the page’s own column, and lower than the arch a story opens under');
  await until(() => door.held > 0);
  await reader.waitForTimeout(300);
  check((await reader.getByTestId('scene-arch-picture').count()) === 0
    && (await top(kept)) === before.arch && (await top(rolled)) === before.roll && (await top(choices)) === before.choice,
    'while the picture is being made the scene stands as it did');
  await shot(reader, '7c-scene-kept');
  door.open();
  await loaded('scene-arch-picture');
  const after = { arch: await top(kept), roll: await top(rolled), choice: await top(choices) };
  check(after.arch === before.arch && after.roll === before.roll && after.choice === before.choice,
    'when the picture comes it comes into that place, and nothing under it moves');
  check(/\/v1\/art\/[a-z-]+\/opening\.jpg$/.test(await reader.getByTestId('scene-arch-picture').locator('img').getAttribute('src')),
    'the picture is the one the game sent for that scene');
  check((await reader.getByTestId('picture').count()) === 0, 'and it is no card of its own under the scene');
  check((await reader.getByTestId('scene-arch').getAttribute('aria-label')) === 'A picture of the scene', 'someone listening is told there is a picture');
  await shot(reader, '7d-scene-pictured');

  // Two moves, one straight after the other. The first of the two scenes is left before
  // its picture could be made, and the game shows no picture of a scene once it has been
  // left: the place kept for it is given up as the page turns, and the newest scene has one.
  const move = async () => {
    const answered = reader.waitForResponse((answer) => answer.url().includes('/v1/turns') && answer.request().method() === 'POST');
    await reader.getByTestId('choice-1').last().click();
    await answered;
    await reader.getByText('The Game Master is writing').waitFor({ state: 'detached' });
  };
  shutTheDoor();
  await move();
  await move();
  const places = await reader.getByTestId('scene-arch').count();
  check(places === 2, `a scene left before its picture was made keeps no empty place (${places} places on the page, for 3 scenes)`);
  check((await reader.getByTestId('scene-arch-picture').count()) === 1,
    'the scene that has its picture keeps it, and the newest scene waits for its own');
  check(await underGoal(reader.getByTestId('scene-arch').last()), 'the newest scene is read from its top, under its place');
  await until(() => door.held > 0);
  door.open();
  await reader.waitForFunction(
    () => document.querySelectorAll('[data-testid="scene-arch-picture"] img').length === 2, null, { timeout: 20000 },
  );
  check((await reader.getByTestId('scene-arch').count()) === 2 && (await reader.getByTestId('picture').count()) === 0,
    'its picture comes into it, and no picture anywhere on the page is a card');

  // Coming back to the story later, each scene stands under the picture it was given.
  await reader.goto(base + '/');
  await reader.getByTestId('shelf').waitFor();
  await reader.getByTestId('tab-story').click();
  await reader.getByTestId('goal').waitFor();
  await reader.waitForFunction(() => document.querySelectorAll('[data-testid="scene-arch-picture"] img').length === 2);
  check((await reader.getByTestId('scene-arch').count()) === 2 && (await reader.getByTestId('picture').count()) === 0
    && (await reader.getByTestId('opening-arch-picture').count()) === 1,
    'opened again, the story is as it was left: each scene under its own picture');
  check(await underGoal(reader.getByTestId('scene-arch').last()), 'and the reader is put at the newest scene, under its picture');
  await shot(reader, '7e-scene-reopened');
  console.log(`  (the reader asked the game ${asked.count} times in ${Math.round((Date.now() - asked.since) / 1000)} seconds)`);
  const readersSignIn = await reader.evaluate(() => window.localStorage.getItem('paracosm.token'));
  await framed.close();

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
  // The game starts each scene itself, here at a stand-in for the video vendor, and a scene
  // is a world: built once, then walked, looked about and acted in. A game run on stand-ins
  // tells its page so, and the page draws a picture of its own, which answers what is held.
  // What is tried is everything else, through the pages the game serves: the pass, the
  // world's page, the two sticks under two thumbs at once, the buttons, the keys, the clock,
  // leaving, and the game's books afterwards.
  check(!playerFetched.some((url) => SCENE_FILES.test(url)),
    "a player who never steps inside fetched none of the video vendors' code");
  const can = await (await fetch(base + '/can.json')).json();
  check(Array.isArray(can.walk) && can.walk.includes('world'),
    'the pages say which kinds of scene they can show, and a world is one');
  maker('switch', 'walks', 'on');
  // Before it makes a link, the command runs the game's own half of a scene with nobody
  // watching. Run with the stand-in's key, it reaches a stand-in and never the vendor.
  const tried = maker('walks', 'try');
  check(tried.includes('yes  a scene was started with the token')
    && tried.includes('yes  the scene was told to build its world'),
    "trying a scene first runs the game's own half of one, and says each step that worked");
  const linkIn = (said) => (said.match(/\S+\/walk#\S+/) || [''])[0];
  const link = linkIn(tried);
  check(link.startsWith(`${base}/walk#`), "the maker's test scene is a link to the site, with a pass in it");

  // Everyone in this test comes from one machine, and the game counts what one address
  // asks in a minute. Each visitor here is given an address of their own, the way the
  // tunnel names each visitor's on a real server. Nothing off the game's own address is
  // let through, and what was asked for is written down.
  const visit = async (address, more = {}) => {
    const context = await browser.newContext({
      viewport: { width: 390, height: 844 }, deviceScaleFactor: 2,
      extraHTTPHeaders: { 'CF-Connecting-IP': address }, ...more,
    });
    const elsewhere = [];
    await context.route((url) => !url.href.startsWith(base), (route) => {
      elsewhere.push(new URL(route.request().url()).host);
      return route.abort();
    });
    const opened = await context.newPage();
    const fetched = [];
    const asked = [];
    opened.on('request', (request) => {
      fetched.push(request.url());
      if (request.url().includes('/v1/walk/')) {
        // What was asked, in what words, and how large it was (a clip is a file, not words).
        asked.push([request.url().split('/v1/walk/')[1], request.postData() || '', request.postDataBuffer()?.length ?? 0]);
      }
    });
    const times = (step) => asked.filter(([name]) => name === step).length;
    return { context, page: opened, fetched, asked, elsewhere, times };
  };

  // A phone held upright, with two thumbs.
  const play = await visit('203.0.113.9', { hasTouch: true });
  const scene = play.page;
  scene.on('pageerror', (error) => failures.push(`scene page error: ${error.message}`));
  scene.on('console', (message) => message.type() === 'error' && failures.push(`scene console: ${message.text()}`));
  await scene.goto(link);
  await scene.getByTestId('walk-left').waitFor();
  check(!scene.url().includes('#'), 'the pass is taken out of the address as soon as it is read');
  check(play.asked[0][0] === 'open' && play.asked[1][0] === 'enter', 'the page trades its pass once, then asks for its scene');
  check(JSON.parse(play.asked[1][1]).can.includes('world'), 'and says that it can show a world, so that an older page is turned away');
  check(!('in' in JSON.parse(play.asked[1][1])), "in a browser of the phone's own it is asked nothing first, and says nothing of where it is");
  check(/^(1:00|0:5\d)$/.test(await scene.getByTestId('walk-left').innerText()), 'its world is built and opened, and a minute begins to count down');
  check(await scene.getByTestId('walk-sound').count() === 0, 'a scene that no sound reaches has no button for sound');
  const toDo = await scene.getByTestId('walk-aim').innerText();
  check(/^Walk .+ and .+\.$/.test(toDo), `and the page says the one thing there is to do there (${toDo})`);
  await until(() => play.asked.some(([step, body]) => step === 'beat' && body.includes('"live":true') && body.includes('"at":"picture"')));
  check(true, 'the game is told at once that a picture is on the page: that is when the minute is counted from');
  check(await scene.evaluate(() => {
    const video = document.querySelector('video');
    return Boolean(video) && video.videoWidth >= 64 && !video.paused && video.playsInline && video.muted;
  }), 'the picture is playing in the page itself, muted and in line, as a phone asks');
  check(play.asked.every(([, body]) => !body.includes('rk_')) && !(await scene.content()).includes('rk_'),
    "the vendor's key is nowhere in what the page sends or holds");
  check(play.elsewhere.length === 0, `a world that is stood in for asks nothing of anyone but the game (${play.elsewhere.join(', ') || 'nothing'})`);
  check(await scene.getByTestId('walk-turn').isVisible(), 'held upright, the page says the picture is bigger with the phone on its side');
  await shot(scene, '9-world-upright');

  const said = () => scene.evaluate(() => globalThis.__sceneSaid || []);
  const last = async () => (await said()).at(-1) || [];
  /** The newest thing the world was asked for is this, within a few seconds. */
  const heard = async (want, what) => {
    try {
      await scene.waitForFunction(
        (wanted) => ((globalThis.__sceneSaid || []).at(-1) || []).join() === wanted, want, { timeout: 5000 },
      );
    } catch {
      throw new Error(`FAILED: ${what} (the world was last asked for: ${(await last()).join() || 'nothing'})`);
    }
    check(true, what);
  };
  const middle = async (id) => {
    const box = await scene.getByTestId(id).boundingBox();
    return { x: Math.round(box.x + box.width / 2), y: Math.round(box.y + box.height / 2) };
  };
  // Two thumbs at once, as the browser itself hears them.
  const hands = await play.context.newCDPSession(scene);
  const touch = (type, points) => hands.send('Input.dispatchTouchEvent', { type, touchPoints: points });
  const walkAt = await middle('walk-stick');
  const lookAt = await middle('look-stick');
  const one = { ...walkAt, id: 1 };
  const two = { ...lookAt, id: 2 };
  await touch('touchStart', [one]);
  await scene.waitForTimeout(150);
  check((await said()).length === 0, 'a thumb that only rests on a stick asks for nothing');
  one.y -= 44;
  await touch('touchMove', [one]);
  await heard('steer,Front,None', 'a thumb pushed up the walking stick walks forward');
  await touch('touchStart', [one, two]);
  two.x -= 44;
  await touch('touchMove', [one, two]);
  await heard('steer,Front,Mouse_Left', 'and the other thumb looks left while the first keeps walking');
  await shot(scene, '10-world-two-thumbs');
  one.x += 44;
  await touch('touchMove', [one, two]);
  await heard('steer,Front_Right,Mouse_Left', 'a thumb between two directions means the one between them');
  // The browser is told which thumb has lifted: the walking one.
  await touch('touchEnd', [one]);
  await heard('steer,None,Mouse_Left', 'a thumb that lifts lets go of its own stick, and of nothing else');
  await touch('touchEnd', [two]);
  await heard('steer,None,None', 'and with both lifted nothing is asked for');

  const jumpAt = { ...(await middle('walk-jump')), id: 3 };
  await touch('touchStart', [jumpAt]);
  await heard('hold,Jump', 'Jump is held for as long as a thumb is on it');
  check(await scene.getByTestId('walk-jump').getAttribute('aria-pressed') === 'true', 'and shows that it is held');
  await touch('touchEnd', [jumpAt]);
  await heard('hold,', 'and let go when the thumb lifts');
  // A world says which actions it has, in its own spelling. The stand-in lists what a real
  // one does: dashing, jumping, crouching, the model's word for setting a hand to
  // something, and a door.
  await scene.getByTestId('walk-verb-open_close_door').waitFor();
  check(await scene.getByTestId('walk-verb-crouch').isVisible()
    && await scene.getByTestId('walk-verb-jump').count() === 0 && await scene.getByTestId('walk-verb-dash').count() === 0,
    'the world names its own actions, and each gets a button: but not a second one for jumping or for sprinting');
  check((await scene.getByTestId('walk-verb-open_close_door').innerText()) === 'Door', 'in plain words');
  const deed = await scene.getByTestId('walk-verb-Attack').innerText();
  check(deed !== 'Attack' && /^[A-Z][a-z]+ the [a-z]+$/.test(deed) && await scene.getByTestId('walk-verb-attack').count() === 0,
    `and the one thing to do has one button, which reads what the thing is (${deed})`);
  // The first such button did nothing on a real phone: it asked in the world's spelling
  // ("attack"), which the model's kit passes on as a word and the model does nothing with.
  const deedAt = { ...(await middle('walk-verb-Attack')), id: 4 };
  await touch('touchStart', [deedAt]);
  await touch('touchEnd', [deedAt]);
  await heard('act,Attack', 'a tap on it asks the world in the spelling its kit has a key for');
  const doorAt = { ...(await middle('walk-verb-open_close_door')), id: 5 };
  await touch('touchStart', [doorAt]);
  await touch('touchEnd', [doorAt]);
  await heard('act,open_close_door', "and a tap on an action of the world's own asks for it in the world's word");

  // Where there is a keyboard, it steers too.
  await scene.keyboard.down('w');
  await heard('steer,Front,None', 'W walks forward');
  await scene.keyboard.down('a');
  await heard('steer,Front_Left,None', 'W and A together walk forward and left');
  await scene.keyboard.down('ArrowRight');
  await heard('steer,Front_Left,Mouse_Right', 'and an arrow looks, at the same time');
  await scene.keyboard.up('w');
  await scene.keyboard.up('a');
  await scene.keyboard.up('ArrowRight');
  await heard('steer,None,None', 'until the keys are let go');
  await scene.keyboard.down('Shift');
  await heard('hold,Sprint', 'Shift sprints');
  await scene.keyboard.up('Shift');
  await heard('hold,', 'for as long as it is held');
  // A key that is still down when the page is looked away from is never heard of again.
  await scene.keyboard.down('s');
  await heard('steer,Back,None', 'S walks backwards');
  await scene.evaluate(() => window.dispatchEvent(new Event('blur')));
  await heard('rest', 'and looking away from the page lets everything go');
  await scene.keyboard.up('s');

  // Turned on its side, as a scene is best seen.
  await scene.setViewportSize({ width: 844, height: 390 });
  await scene.waitForTimeout(300);
  const boxes = {};
  for (const id of ['walk-stick', 'look-stick', 'walk-jump', 'walk-sprint', 'walk-left', 'walk-leave', 'walk-verb-crouch', 'walk-verb-Attack', 'walk-aim']) {
    boxes[id] = await scene.getByTestId(id).boundingBox();
  }
  const within = (box) => box && box.x >= 0 && box.y >= 0 && box.x + box.width <= 844 && box.y + box.height <= 390;
  const apart = (a, b) => a.x + a.width <= b.x || b.x + b.width <= a.x || a.y + a.height <= b.y || b.y + b.height <= a.y;
  check(Object.values(boxes).every(within), 'on its side, every control is on the screen');
  const ids = Object.keys(boxes);
  const clashes = ids.flatMap((a, i) => ids.slice(i + 1).filter((b) => !apart(boxes[a], boxes[b])).map((b) => `${a}/${b}`));
  check(clashes.length === 0, `and none lies over another (${clashes.join(', ') || 'none'})`);
  check(boxes['walk-stick'].x < 422 && boxes['look-stick'].x > 422, 'one stick is under each thumb');
  const crouch = boxes['walk-verb-crouch'];
  check(crouch.y > 195 && crouch.x > boxes['walk-stick'].x + boxes['walk-stick'].width && crouch.x + crouch.width < boxes['look-stick'].x,
    "and the world's own actions sit between the sticks, along the bottom, out of the middle of the picture");
  check(await scene.getByTestId('walk-turn').count() === 0, 'and nothing asks for the phone to be turned');
  await shot(scene, '11-world-on-its-side');
  await scene.waitForFunction(
    () => /^0:[0-5]\d$/.test(document.querySelector('[data-testid="walk-left"]')?.textContent || ''),
  );
  check(true, `the clock counts down all the while (${await scene.getByTestId('walk-left').innerText()})`);

  await scene.setViewportSize({ width: 390, height: 844 });
  await scene.getByTestId('walk-leave').click();
  await scene.getByText('You are back').waitFor();
  await heard('leave', 'leaving ends it at once');
  await until(() => play.times('leave') === 1);
  check(true, 'and the game is told');
  // A world's picture goes straight from its maker to the phone: what its buttons did is
  // all the game's maker can ever read of a button that did nothing.
  const buttons = await scenesStand(/Its world listed dash, jump, crouch, attack, open_close_door; pressed: /);
  check(/pressed: Jump once, Attack once, open_close_door once[,.]/.test(buttons),
    `and its maker can read what its buttons did: what the world listed, and each press as it was sent (${(buttons.match(/Its world[^.]*\./) || [''])[0]})`);
  check(await scene.evaluate(() => window.localStorage.length === 0), 'and the page keeps nothing on the device');
  await shot(scene, '12-world-over');
  check(play.fetched.some((url) => /\/walk-[0-9a-f]+\.js$/.test(url)), "the scene's own page is what fetches the scene's code");
  check(!play.fetched.some((url) => /\/(reactor_wasm|lib-[A-Z0-9]+)-[0-9a-f]+\.js$/.test(url)),
    'and the heavy half of it, the live video, is fetched only when a real world is opened');
  let stood = await scenesStand(/your test scene: played\. \d+ seconds at the vendor/);
  check(stood.includes('Scenes: open.'), 'the maker is told what became of the scene: it played, for so many seconds');
  check(stood.includes('Held at the vendor now: 0 of'), 'and nothing was left running at the vendor');
  // The same link, opened again by anyone.
  const copied = await play.context.newPage();
  await copied.goto(link);
  await copied.getByText('This link has been used, or a newer one has taken its place.', { exact: false }).waitFor();
  check(true, 'the link works once: opened again, it is refused');
  await play.context.close();

  // -- a link tapped in a chat, which opens in the chat app's own browser ---------------------------
  // Telegram's browser calls itself Safari, and gives every page an object of its own:
  // that is what tells it. The page stops before its pass is traded, so before anything is
  // started, and offers the way to the phone's own browser. (The button that hands the
  // link to Safari is for a site with an https address, which this test's is not: the
  // screen tests hold that part.)
  const tapped = linkIn(maker('walks', 'try'));
  const chat = await visit('203.0.113.11', {
    userAgent: 'Mozilla/5.0 (iPhone; CPU iPhone OS 18_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.5 Mobile/15E148 Safari/604.1',
    permissions: ['clipboard-read', 'clipboard-write'],
  });
  await chat.context.addInitScript(() => {
    window.TelegramWebviewProxy = { postEvent() {} };
  });
  const inChat = chat.page;
  inChat.on('pageerror', (error) => failures.push(`scene page error: ${error.message}`));
  await inChat.goto(tapped);
  await inChat.getByText('Open this in Safari').waitFor();
  check((await inChat.getByTestId('walk-status').innerText()).startsWith('This is the browser inside Telegram.'),
    "opened in Telegram's own browser, the page says where it is and that a scene plays best in Safari");
  await inChat.waitForTimeout(400);
  check(chat.asked.length === 0, 'it asks nothing of the game first: its pass is not traded, and nothing is started');
  check(inChat.url() === tapped, "the pass stays in the address, so the browser's own “Open in Safari” carries it");
  await shot(inChat, '13-asked-first');
  await inChat.getByTestId('walk-copy').click();
  await inChat.getByTestId('walk-copied').waitFor();
  check(await inChat.evaluate(() => navigator.clipboard.readText()) === tapped, 'the link can be copied whole, to paste into Safari');
  check(chat.asked.length === 0, 'and copying it starts nothing either');
  // The player may play it where they are. The game is told where that was.
  await inChat.getByTestId('walk-here').click();
  await inChat.getByTestId('walk-left').waitFor();
  check(!inChat.url().includes('#'), 'once the player goes on, the pass is traded and taken out of the address');
  check(JSON.parse(chat.asked.find(([step]) => step === 'enter')[1]).in === 'telegram', 'the game is told that the page is inside Telegram');
  await inChat.getByTestId('walk-leave').click();
  await inChat.getByText('You are back').waitFor();
  // It is the maker's second try of the same place, so it opened the place the first one built.
  stood = await scenesStand(/your test scene: played\. \d+ seconds at the vendor, \$[\d.]+\. It opened the place the vendor had kept from an earlier try, with no building\. It was opened in the browser inside Telegram\./);
  check(true, "and the maker's line for the scene says so: that is how it is learned where scenes play");
  await chat.context.close();

  // -- a world whose picture cannot reach the page -------------------------------------------------
  // The same page with the vendors' own code doing the work, as it does for a player: this
  // visitor's page is not told that the vendor is stood in for. Nothing off the game's own
  // address is let through here, so the page cannot join its scene, which is what a network
  // that will not carry the picture looks like from inside.
  const again = linkIn(maker('walks', 'try'));
  check(again.startsWith(`${base}/walk#`) && again !== link, 'the maker may try a scene again, and is given a fresh link');
  const shut = await visit('203.0.113.10');
  await shut.context.route('**/v1/walk/enter', async (route) => {
    const answer = await route.fetch();
    const body = await answer.json();
    delete body.standin;
    await route.fulfill({ response: answer, json: body });
  });
  const dark = shut.page;
  dark.on('pageerror', (error) => failures.push(`scene page error: ${error.message}`));
  await dark.goto(again);
  await dark.getByText('The scene did not start. Nothing was taken for it.').waitFor({ timeout: 60000 });
  const where = await dark.getByTestId('walk-where').innerText();
  check(where.startsWith('It stopped while this page was joining the scene.'),
    `a scene that does not start says how far its page had got (${where})`);
  check(shut.elsewhere.length > 0 && shut.elsewhere.every((host) => /(^|\.)reactor\.inc$/.test(host)),
    `the page asked for its scene at the vendor, and for nothing of anyone else (${[...new Set(shut.elsewhere)].join(', ')})`);
  check(shut.asked.every(([, body]) => !body.includes('rk_')) && !(await dark.content()).includes('rk_'),
    "the vendor's key is nowhere in what this page sends or holds either");
  check(shut.asked.some(([step, body]) => step === 'leave' && body.includes('"at":"join"')),
    'a scene that cannot start is handed back to the game at once, with how far it got');
  await shot(dark, '14-world-did-not-start');
  // It took nothing, so it may be tried again: three starts in all, and then no more.
  for (let round = 2; round <= 3; round += 1) {
    await dark.getByTestId('walk-again').click();
    await until(() => shut.times('enter') >= round && shut.times('leave') >= round);
    await dark.getByText('The scene did not start. Nothing was taken for it.').waitFor({ timeout: 60000 });
  }
  check(shut.times('open') === 1, 'trying again asks only for the scene to begin: the pass was traded once');
  await dark.getByTestId('walk-again').click();
  await dark.getByText('This scene is over.').waitFor();
  check(!(await dark.getByTestId('walk-again').isVisible().catch(() => false)),
    'after three starts that came to nothing the game says the scene is over, and there is no fourth');
  stood = await scenesStand(/your test scene: did not play\. Its page could not join the scene at the vendor/);
  check(true, 'and the maker is told what became of it: its page could not join it, which places the fault in the browser');
  check(stood.includes('Held at the vendor now: 0 of'), 'and none of them was left running at the vendor');
  const madeUp = await shut.context.newPage();
  await madeUp.goto(`${base}/walk#${'x'.repeat(32)}`);
  await madeUp.getByText('This link has been used, or a newer one has taken its place.', { exact: false }).waitFor();
  await madeUp.goto(`${base}/walk`);
  await madeUp.getByText('This page opens from the game.', { exact: false }).waitFor();
  check(true, 'a made-up pass is refused, and the page with no pass says where it opens from');
  await shut.context.close();

  // -- a directed scene: a moment that waits, and the act its player taps ---------------------------
  // The other kind of scene, on its own model, which the maker may try while stories keep
  // the scene they have. Nothing is steered: the page shows what the moment asks and an act
  // to each button, tells the game which was tapped, and only then tells the scene, in that
  // act's one sentence. The game gives the act its time to play and then ends the scene.
  check(can.walk.includes('directed'), 'the pages say they can show a directed scene too');
  const triedAct = maker('walks', 'try', 'act');
  check(triedAct.includes('yes  the scene was told to build its world')
    && /two acts to choose between/.test(triedAct.replace(/\s+/g, ' ')),
    "trying a directed scene runs the game's own half first too, and says what there will be to tap");
  const actLink = linkIn(triedAct);
  const act = await visit('203.0.113.12', { hasTouch: true });
  const moment = act.page;
  moment.on('pageerror', (error) => failures.push(`moment page error: ${error.message}`));
  moment.on('console', (message) => message.type() === 'error' && failures.push(`moment console: ${message.text()}`));
  // This scene is given sound: the stand-in opens a real connection of the browser's own,
  // with a sound track on it, as the vendor's code does. The page plays no sound itself.
  // It watches for a track, offers a tap while the page is untouched, and can turn it off.
  await moment.addInitScript(() => { globalThis.__sceneSound = true; });
  await moment.goto(actLink);
  await moment.getByTestId('walk-deed-0').waitFor();
  await moment.getByTestId('walk-sound').waitFor({ timeout: 5000 });
  check(await moment.getByTestId('walk-sound').innerText() === 'Tap for sound',
    'a sound track on one of the browser’s own connections is heard of, and a page nobody has touched offers a tap for it');
  check(await moment.evaluate(() => {
    const made = new RTCPeerConnection();
    const real = made instanceof RTCPeerConnection && typeof made.createOffer === 'function'
      && typeof RTCPeerConnection.generateCertificate === 'function';
    made.close();
    return real;
  }), 'and while a scene is watched for sound, a connection the browser makes is its own in every way');
  check(JSON.parse(act.asked.find(([step]) => step === 'enter')[1]).can.includes('directed'),
    'the page says it can show a directed scene, so that an older page is turned away');
  const asks = await moment.getByTestId('walk-asks').innerText();
  check(asks.endsWith('?'), `the moment says what it asks (${asks})`);
  const labels = [await moment.getByTestId('walk-deed-0').innerText(), await moment.getByTestId('walk-deed-1').innerText()];
  check(labels[0] === 'Ring the bell' && labels[1] === 'Leave it silent' && await moment.getByTestId('walk-deed-2').count() === 0,
    `and there is a button for each of its acts, in the act's own words (${labels.join(' / ')})`);
  check(await moment.getByTestId('walk-stick').count() === 0 && await moment.getByTestId('look-stick').count() === 0
    && await moment.getByTestId('walk-jump').count() === 0 && await moment.getByTestId('walk-left').count() === 0,
    'there is nothing to steer with, and no clock runs on the screen');
  // This game holds a moment with the model's own pause. The page asks for it once the
  // opening shot has been on the screen a moment; a paused scene sends no picture at all,
  // and the page shows the last one it kept in its place.
  const momentSaid = () => moment.evaluate(() => globalThis.__sceneSaid || []);
  const pictureNow = () => moment.evaluate(() => {
    const video = document.querySelector('video');
    const kept = document.querySelector('[data-testid="walk-still"]');
    const shown = Boolean(kept) && getComputedStyle(kept).display !== 'none';
    let drawn = false;
    if (kept && kept.width >= 64) {
      const [red, green, blue] = kept.getContext('2d').getImageData(kept.width / 2, kept.height / 2, 1, 1).data;
      drawn = red + green + blue > 0;
    }
    return { sent: Boolean(video?.srcObject), shown, drawn, wide: kept ? kept.width : 0, high: kept ? kept.height : 0 };
  });
  await moment.waitForFunction(() => (globalThis.__sceneSaid || []).length === 1, null, { timeout: 8000 });
  check((await momentSaid())[0][0] === 'pause' && act.times('act') === 0,
    'once its opening shot has settled the scene is asked to hold still, and until an act is tapped it is told nothing else, and the game nothing');
  await moment.waitForFunction(() => {
    const kept = document.querySelector('[data-testid="walk-still"]');
    return kept && getComputedStyle(kept).display !== 'none' && !document.querySelector('video').srcObject;
  }, null, { timeout: 8000 });
  const heldStill = await pictureNow();
  check(!heldStill.sent && heldStill.shown && heldStill.drawn && heldStill.wide === 640 && heldStill.high === 360,
    `paused, the scene sends no picture, and the page shows the last one it kept, at the picture's own size (${heldStill.wide}x${heldStill.high})`);
  const upright = {};
  for (const id of ['walk-asks', 'walk-deed-0', 'walk-deed-1', 'walk-leave', 'walk-sound']) upright[id] = await moment.getByTestId(id).boundingBox();
  const onScreen = (box, wide, high) => box && box.x >= 0 && box.y >= 0 && box.x + box.width <= wide && box.y + box.height <= high;
  const clear = (a, b) => a.x + a.width <= b.x || b.x + b.width <= a.x || a.y + a.height <= b.y || b.y + b.height <= a.y;
  const names = Object.keys(upright);
  const over = (boxes) => names.flatMap((a, i) => names.slice(i + 1).filter((b) => !clear(boxes[a], boxes[b])).map((b) => `${a}/${b}`));
  check(Object.values(upright).every((box) => onScreen(box, 390, 844)) && over(upright).length === 0,
    `held upright, what it asks and its acts are on the screen and none lies over another (${over(upright).join(', ') || 'none'})`);
  check(upright['walk-deed-0'].height >= 48 && upright['walk-deed-1'].height >= 48, 'and each act is large enough for a thumb');
  await shot(moment, '15-moment-waits');
  await moment.setViewportSize({ width: 844, height: 390 });
  await moment.waitForTimeout(300);
  const sideways = {};
  for (const id of names) sideways[id] = await moment.getByTestId(id).boundingBox();
  check(Object.values(sideways).every((box) => onScreen(box, 844, 390)) && over(sideways).length === 0,
    `and on its side too (${over(sideways).join(', ') || 'none'})`);
  await shot(moment, '16-moment-on-its-side');
  await moment.setViewportSize({ width: 390, height: 844 });
  await moment.waitForTimeout(300);

  await moment.getByTestId('walk-deed-0').tap();
  const tappedAt = Date.now();
  await moment.getByTestId('walk-chosen').waitFor();
  await moment.waitForFunction(() => (globalThis.__sceneSaid || []).length === 3, null, { timeout: 12000 });
  check((await momentSaid())[1][0] === 'resume', 'a tap lets the paused scene go on');
  const toldScene = (await momentSaid())[2];
  check(toldScene[0] === 'direct' && /^The woman in the grey coat hauls down hard on the rope/.test(toldScene[1]),
    `and tells it the act's own sentence once it is running (${toldScene[1].slice(0, 48)}…)`);
  await moment.waitForFunction(() => {
    const kept = document.querySelector('[data-testid="walk-still"]');
    const video = document.querySelector('video');
    return getComputedStyle(kept).display === 'none' && video.videoWidth >= 64 && !video.paused;
  }, null, { timeout: 8000 });
  check(true, 'once it goes on its picture plays again, and the kept one is taken away');
  const steps = act.asked.map(([step]) => step);
  check(act.times('act') === 1 && JSON.parse(act.asked[steps.indexOf('act')][1]).deed === 0,
    'and the game was told which act was tapped: once, by its place in the list');
  check(await moment.getByTestId('walk-chosen').innerText() === 'Ring the bell'
    && await moment.getByTestId('walk-deed-0').count() === 0 && await moment.getByTestId('walk-asks').count() === 0,
    'the acts are gone from the screen, and the one that was chosen is named');
  // The tap on the act was a tap on the page, which is what a browser waits for.
  await moment.getByText('Sound on').waitFor({ timeout: 3000 });
  const tracksOn = () => moment.evaluate(() => globalThis.__sceneSoundTo.getReceivers().map((one) => one.track.enabled));
  check((await tracksOn()).join() === 'true', 'after a tap on the page the sound’s button says it is on');
  await moment.getByTestId('walk-sound').tap();
  await moment.getByText('Sound off').waitFor({ timeout: 3000 });
  check((await tracksOn()).join() === 'false', 'its button turns the sound off: the track itself is switched off');
  await moment.getByTestId('walk-sound').tap();
  await moment.getByText('Sound on').waitFor({ timeout: 3000 });
  check((await tracksOn()).join() === 'true', 'and on again');
  await shot(moment, '17-moment-chosen');
  // The act is left its time to play, which is the game's to say: twenty seconds.
  await moment.getByText('You chose: Ring the bell.', { exact: false }).waitFor({ timeout: 45000 });
  const played = Math.round((Date.now() - tappedAt) / 1000);
  check(played >= 15 && played <= 30, `the scene ends by itself once its act has had its time to play (${played} seconds)`);
  await until(() => act.times('leave') >= 1);
  await moment.waitForFunction(() => ((globalThis.__sceneSaid || []).at(-1) || [])[0] === 'leave', null, { timeout: 5000 });
  check(true, 'and the game is told, and the picture let go');
  stood = await scenesStand(/your test scene: played\. \d+ seconds at the vendor, \$[\d.]+\. Act 1 was tapped, \d+ seconds in\. The scene showed it from \d+ to \d+ seconds of its own picture\. The model's last word on that sentence was "executed"\. The moment was held by the model's own pause\. It had sound\. A clip of the act was recorded \((\d+) seconds, 640 by 360, with sound\), and was not sent to a chat\./);
  check(stood.includes('Held at the vendor now: 0 of'),
    'the maker can read which act was tapped and when, when the scene showed it and what the model said of it, that its pause held and that it had sound, and nothing was left running');
  // A clip of the act: the page's own browser recorded it as it played, picture and sound,
  // and handed the file to the game as the scene ended. The game made an ordinary video
  // file of it and read it back. This game has no chat to send it to, and says so.
  const handedOver = act.asked.filter(([step]) => step === 'clip');
  check(handedOver.length === 1 && handedOver[0][2] > 50000,
    `the page hands the game what its browser recorded of the act, once (${Math.round((handedOver[0] || [0, 0, 0])[2] / 1024)} KB)`);
  const clipSeconds = Number(/A clip of the act was recorded \((\d+) seconds/.exec(stood)[1]);
  check(clipSeconds >= 14 && clipSeconds <= 30, `the game reads it as a video of the act's own length, with its sound (${clipSeconds} seconds)`);
  check(await moment.getByTestId('walk-clip').count() === 0, 'and the page says nothing of a clip that was not sent to a chat');
  check(await moment.evaluate(() => {
    const made = new RTCPeerConnection();
    const own = Object.getPrototypeOf(made) === RTCPeerConnection.prototype && RTCPeerConnection.name === 'RTCPeerConnection';
    made.close();
    return own;
  }), 'and once the scene is over the browser’s own constructor is back as it was');
  await shot(moment, '18-moment-over');
  await act.context.close();

  // -- a place the vendor built is kept there, and the next try opens it ------------------------------
  // The scene's page is the only one that hears the vendor's name for the place it built,
  // so it hands the name on. The maker's next try of the same moment is started with that
  // name, and nothing is built for it.
  const triedAgain = maker('walks', 'try', 'act');
  check(/The vendor keeps the place a try builds\. Your next try opens it again, and is spared the half minute of building: about \$[\d.]+ less\./.test(triedAgain.replace(/\s+/g, ' ')),
    'the maker is told a later try is spared the building, and about how much that is');
  const next = await visit('203.0.113.13', { hasTouch: true });
  await next.page.goto(linkIn(triedAgain));
  await next.page.getByTestId('walk-deed-0').waitFor();
  await next.page.getByTestId('walk-leave').tap();
  await next.page.getByText('The moment went by', { exact: false }).waitFor();
  stood = await scenesStand(/It opened the place the vendor had kept from an earlier try, with no building\. No act was tapped\./);
  check(stood.includes('Held at the vendor now: 0 of'), 'the next try opens the place the first one built, and the maker can read that it did');
  await next.context.close();

  // -- the face of a hero of their own ------------------------------------------------------------
  // On a plan that keeps characters recognisable, a hero made of a sentence is drawn a
  // face behind the Game Master's answer. The app is told it is coming, and looks at the
  // shelf again until that is settled.
  const drawnFor = await browser.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2 });
  const owner = await drawnFor.newPage();
  owner.on('pageerror', (error) => failures.push(`owner page error: ${error.message}`));
  owner.on('console', (message) => message.type() === 'error' && failures.push(`owner console: ${message.text()}`));
  const shelfSaid = []; // of their own hero, each time the shelf was read
  owner.on('response', async (answer) => {
    if (!answer.url().endsWith('/v1/home') || answer.status() !== 200) return;
    const said = await answer.json().catch(() => null);
    const own = said ? said.worlds.flatMap((world) => world.heroes || []).find((hero) => hero.own) : null;
    shelfSaid.push(own ? { coming: Boolean(own.coming), face: own.face } : null);
  });
  await owner.goto(base + '/');
  await owner.getByTestId('agree').click();
  // The game lets one address sign in six times in a minute, and this play-through has been
  // many phones on one machine. Told to wait a minute, this one waits, and opens the app again.
  for (let tries = 0; tries < 16; tries += 1) {
    if (await owner.getByTestId('shelf').waitFor({ timeout: 5000 }).then(() => true, () => false)) break;
    await owner.goto(base + '/');
  }
  await owner.getByTestId('shelf').waitFor();
  const theirSecret = await owner.evaluate(() => window.localStorage.getItem('paracosm.install'));
  const theirs = 'dev_' + createHash('sha256').update(`paracosm-device:${theirSecret}`).digest('hex').slice(0, 32);
  check(maker('grant', 'give', theirs, 'worldbuilder', '--platform', 'app').includes('has Worldbuilder'),
    'the maker gives a player a plan that keeps characters recognisable');
  await owner.getByTestId('world-drowned-light').click();
  await owner.getByTestId('describe-own').click();
  await owner.getByTestId('describe-input').fill('a ferryman with one good eye and a debt');
  await owner.getByTestId('describe-make').click();
  await owner.getByTestId('hero-2').waitFor();
  await until(() => shelfSaid.some((own) => own && own.coming));
  await until(() => shelfSaid.length > 0 && shelfSaid[shelfSaid.length - 1] && !shelfSaid[shelfSaid.length - 1].coming);
  check(true, 'while their face is being drawn the app looks at the shelf again, until it is settled');
  const settled = shelfSaid.length;
  await owner.waitForTimeout(6000);
  check(shelfSaid.length === settled, 'and then asks no more');
  // The stand-in vendor's pictures are the game's own files, which the game does not take
  // for a vendor's and will not copy. So what was settled is that there is no face: they
  // stand in the plain arch, and are theirs to play all the same.
  check((await owner.getByTestId('hero-face-2').count()) === 1 && (await owner.getByTestId('hero-face-2-picture').count()) === 0,
    'a face that could not be kept leaves them in the plain arch');
  // As it is on a machine with a picture key: their face drawn, and kept for them.
  const faceName = keepTheirFace(theirs);
  await owner.goto(base + '/');
  await owner.getByTestId('shelf').waitFor();
  await owner.getByTestId('world-drowned-light').click();
  const shown = (page_, testId) =>
    page_.waitForFunction(
      (id) => {
        const img = document.querySelector(`[data-testid="${id}"] img`) || document.querySelector(`img[data-testid="${id}"]`);
        return Boolean(img && img.complete && img.naturalWidth > 0) && img.src.startsWith('blob:');
      },
      testId,
      { timeout: 20000 },
    );
  await shown(owner, 'hero-face-2-picture');
  check(true, 'their face is in their arch where a hero is chosen, fetched as them');
  await shot(owner, '2d-their-own-face');
  // Their own browser keeps the copy it was given and would answer from it. Anyone else
  // has to ask the game: here, signed out, and then signed in as the reader of before.
  const faceAt = `${base}/v1/kept/hero/${faceName}`;
  check((await fetch(faceAt)).status === 401, 'nobody signed out is handed it');
  check(Boolean(readersSignIn) && (await fetch(faceAt, { headers: { Authorization: `Bearer ${readersSignIn}` } })).status === 404,
    'and nobody else by its name');
  await owner.getByTestId('hero-2').click();
  await owner.getByTestId('begin-as').click();
  await owner.getByText('Rain comes sideways').waitFor();
  await owner.getByTestId('tab-table').click();
  await owner.getByText('Quest log').waitFor();
  await shown(owner, 'hero-face-picture');
  check(true, 'and on the table, in the story they are played in');
  await owner.getByTestId('hero-face').scrollIntoViewIfNeeded();
  await shot(owner, '2e-their-face-at-the-table');
  await drawnFor.close();


  const real = failures.filter((line) => !line.includes('401') && !line.includes('Failed to load resource'));
  check(real.length === 0, `no errors in the browser's console (${real.join(' | ') || 'none'})`);
  console.log('\nall of it passed');
} finally {
  await browser.close();
}
