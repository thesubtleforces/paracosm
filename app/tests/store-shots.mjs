// The App Store's pictures, made from the app itself: one real story, on the real models,
// with its real pictures, at the two sizes Apple names for current iPhones.
//
// Run through scripts/store-shots.sh, which starts the game. It plays one story to its
// ending and stops at six moments. At each it takes the screen at both sizes, and sets it
// in a frame of the phone's own size, with the room a real iPhone leaves at the top and
// at the bottom.
import { execFileSync } from 'node:child_process';
import { mkdirSync } from 'node:fs';
import { createRequire } from 'node:module';
import { join } from 'node:path';

const { chromium } = createRequire(import.meta.url)('playwright');

const base = process.env.SITE_URL;
const OUT = process.env.SHOTS_DIR;
const WORLD = process.env.SHOTS_WORLD || 'silent-bell';
const BACKGROUND = '#12141B'; // the app's own, from src/constants/theme.ts
// What a current iPhone keeps clear, in points: under the island, and above the home bar.
const TOP = 59;
const BOTTOM = 34;
// Apple's two sizes for iPhones with a Dynamic Island, in points. Three pixels to a point.
const SIZES = { large: { width: 440, height: 956 }, medium: { width: 402, height: 874 } };
const SCALE = 3;

function maker(...words) {
  return execFileSync(
    'python3',
    ['-m', 'paracosm', '--config', process.env.GAME_CONFIG, '--home', process.env.GAME_HOME, ...words],
    { cwd: process.env.ENGINE_DIR, env: { ...process.env, PYTHONPATH: 'src' }, encoding: 'utf8' },
  );
}

const browser = await chromium.launch();
try {
  const first = SIZES.large;
  const phone = await browser.newContext({
    viewport: { width: first.width, height: first.height - TOP - BOTTOM },
    deviceScaleFactor: SCALE,
  });
  const frames = await browser.newContext({ viewport: first, deviceScaleFactor: SCALE });
  const frame = await frames.newPage();
  const page = await phone.newPage();
  page.on('pageerror', (error) => console.log(`  page error: ${error.message}`));

  /** Every picture on the screen has arrived. */
  const pictures = () =>
    page.waitForFunction(() => [...document.images].every((one) => one.complete && one.naturalWidth > 0), null, {
      timeout: 60000,
    });
  const writing = () =>
    page.waitForFunction(
      () => !/The Game Master is writing|Rolling|Opening the game/.test(document.body.innerText),
      null,
      { timeout: 120000 },
    );

  /** One moment, at both sizes, each set in a frame the size of the phone. */
  async function shot(name, settle) {
    for (const [size, { width, height }] of Object.entries(SIZES)) {
      await page.setViewportSize({ width, height: height - TOP - BOTTOM });
      await page.waitForTimeout(400);
      if (settle) await settle();
      await pictures();
      const screen = (await page.screenshot({ type: 'png' })).toString('base64');
      await frame.setViewportSize({ width, height });
      await frame.setContent(
        `<html><body style="margin:0;background:${BACKGROUND}">` +
          `<img src="data:image/png;base64,${screen}" style="position:absolute;left:0;top:${TOP}px;width:${width}px">` +
          '</body></html>',
      );
      await frame.waitForFunction(() => document.images[0].complete);
      mkdirSync(join(OUT, size), { recursive: true });
      // JPEG: Apple takes no picture with transparency in it, and these are a third the size.
      await frame.screenshot({ path: join(OUT, size, `${name}.jpg`), type: 'jpeg', quality: 90 });
    }
    console.log(`  took ${name}`);
  }

  /** Put the last of something at the top of the screen, under the goal. */
  const bringUp = (text) =>
    page.evaluate((wanted) => {
      const all = [...document.querySelectorAll('div, span')].filter(
        (one) => one.children.length === 0 && one.textContent.includes(wanted),
      );
      const last = all[all.length - 1];
      if (last) last.scrollIntoView({ block: 'center' });
    }, text);

  /** The story from its top: the scene's words first. */
  const toTop = () =>
    page.evaluate(() => {
      window.scrollTo(0, 0);
      for (const one of document.querySelectorAll('div')) {
        const how = getComputedStyle(one).overflowY;
        if ((how === 'auto' || how === 'scroll') && one.scrollHeight > one.clientHeight) one.scrollTop = 0;
      }
    });
  const choices = () => page.locator('[data-testid^="choice-"]');

  // -- in, by invitation, as a tester gets in -------------------------------------------------
  const invitation = maker('invite', 'new', '--note', 'store pictures')
    .split('\n')
    .find((line) => line.startsWith('The app:'))
    .split(/\s+/)
    .pop();
  await page.goto(invitation);
  await page.getByTestId('agree').click();
  await page.getByTestId(`world-${WORLD}`).waitFor({ timeout: 60000 });
  await page.waitForTimeout(1500);
  await shot('3-worlds', toTop);

  // -- a story ---------------------------------------------------------------------------------
  await page.getByTestId(`world-${WORLD}`).click();
  // A story asks who will be played before it begins: the first of them, here.
  await page.getByTestId('begin-as').click({ timeout: 60000 });
  await page.getByTestId('goal').waitFor({ timeout: 120000 });
  await writing();
  await choices().first().waitFor({ timeout: 120000 });
  await page.waitForTimeout(1500);
  await shot('1-story', toTop);

  /** The seq-free way to know a move has been answered: the newest scene's buttons changed. */
  const newest = () =>
    page.evaluate(() => {
      const all = [...document.querySelectorAll('[data-testid^="choice-"]')];
      return all.map((one) => one.textContent).join('|');
    });
  const over = async () => (await page.getByText('Tell another story').count()) > 0;

  let rolled = false;
  let tabled = false;
  let ended = false;
  for (let turn = 0; turn < 45 && !ended; turn += 1) {
    await choices().first().waitFor({ timeout: 120000 });
    const before = await newest();
    // The first choice of the newest scene: the one that goes after the goal.
    await page.getByTestId('choice-1').last().click();
    // A scene takes some seconds to write. Wait for its own buttons, not for a clock.
    await page.waitForFunction(
      (was) => {
        const all = [...document.querySelectorAll('[data-testid^="choice-"]')];
        const now = all.map((one) => one.textContent).join('|');
        const busy = all.some((one) => one.getAttribute('aria-disabled') === 'true');
        return !busy && now !== was;
      },
      before,
      { timeout: 180000 },
    );
    await page.waitForTimeout(800);
    ended = await over();
    const dice = (await page.locator('body').innerText()).includes('d20(');
    if (dice && !rolled && !ended) {
      rolled = true;
      await shot('2-dice', () => bringUp('d20('));
    }
    if (turn === 3 && !tabled && !ended) {
      tabled = true;
      await page.getByTestId('tab-table').click();
      await page.getByText('Quest log').waitFor({ timeout: 60000 });
      await page.waitForTimeout(800);
      await shot('4-table');
      await page.getByTestId('tab-story').click();
      await page.getByTestId('goal').waitFor();
      await choices().first().waitFor({ timeout: 120000 });
    }
    console.log(`  move ${turn + 1}${ended ? ' (the ending)' : ''}`);
  }
  if (!ended) throw new Error('the story did not reach its ending in forty-five moves');
  await page.getByText('A card to pass on').first().waitFor({ timeout: 60000 }).catch(() => undefined);
  // The ending's own picture is made after its words. Give it time, then look again.
  await page.waitForTimeout(25000);
  await page.reload();
  await page.getByText('Tell another story').first().waitFor({ timeout: 60000 });
  await page.waitForTimeout(1500);
  await shot('5-ending', () => bringUp('Tell another story'));

  await page.getByTestId('tab-passport').click();
  await page.getByText('Endings found').waitFor({ timeout: 60000 });
  await page.waitForTimeout(800);
  await shot('6-passport');
  console.log('all six taken');
} finally {
  await browser.close();
}
