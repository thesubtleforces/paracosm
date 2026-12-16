// The App Store's pictures, made from the app itself: one real story, on the real models,
// with its real pictures, at the two sizes Apple names for current iPhones.
//
// Run through scripts/store-shots.sh, which starts the game. It plays one story to its
// ending and stops at eight moments, numbered in the order a player comes to them: the
// shelf, who to play, the story opening, a roll, someone met, the table, the ending, the
// passport. At each it takes the screen at both sizes, and sets it in a frame of the
// phone's own size, with the room a real iPhone leaves at the top and at the bottom, in
// the colour the app is wearing at that moment: its own quiet ground on the shelf, the
// story's own ground inside a story.
//
// Two of the eight are chosen from what the story happened to hold. The roll is the best
// of its rolls: one that worked cleanly if there was one, else a near miss that worked at
// a cost, else a failure. The table is taken at the end, when it holds everyone the story
// introduced.
//
// A scene the game draws a picture for stands under that picture, which comes some seconds
// after the scene's words. A moment inside the story is taken once the picture has come.
import { execFileSync } from 'node:child_process';
import { mkdirSync } from 'node:fs';
import { createRequire } from 'node:module';
import { join } from 'node:path';

const { chromium } = createRequire(import.meta.url)('playwright');

const base = process.env.SITE_URL;
const OUT = process.env.SHOTS_DIR;
const DRY = process.env.SHOTS_DRY === '1'; // the script tried on stand-in models: see store-shots.sh
const WORLD = process.env.SHOTS_WORLD || (DRY ? 'drowned-light' : 'silent-bell');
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

  /**
   * Every picture on the screen has arrived, and one that comes up in an arch that waited
   * for it has finished coming up.
   */
  const pictures = () =>
    page.waitForFunction(
      () =>
        [...document.images].every((one) => one.complete && one.naturalWidth > 0)
        && [...document.querySelectorAll('[data-testid$="-arch-picture"]')].every((one) => getComputedStyle(one).opacity === '1'),
      null,
      { timeout: 60000 },
    );
  /**
   * A scene the game is drawing a picture for stands under an empty arch until the picture
   * comes, some seconds after its words, and so does the opening of a story with no
   * picture on the shelf. A store's picture shows a scene as it is read, not as it waits:
   * so the picture is waited for. One that never comes is waited for once, and no longer.
   */
  const drawn = () =>
    page
      .waitForFunction(
        () =>
          [...document.querySelectorAll('[data-testid="scene-arch"], [data-testid="opening-arch"]')].every((arch) =>
            arch.querySelector('img'),
          ),
        null,
        { timeout: 45000 },
      )
      .then(() => true, () => false);
  /** Whether the newest roll's scene stands under its picture: the arch is right over the roll. */
  const rollUnderPicture = () =>
    page.evaluate(() => {
      const last = (testId) => [...document.querySelectorAll(`[data-testid="${testId}"]`)].pop();
      const [arch, bar] = [last('scene-arch'), last('roll-bar')];
      if (!arch || !bar || !arch.querySelector('img')) return false;
      const gap = bar.getBoundingClientRect().top - arch.getBoundingClientRect().bottom;
      return gap > 0 && gap < 80;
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
      // The page's own ground just now: the quiet look, or the colours of the story.
      const ground = await page.evaluate(() => getComputedStyle(document.body).backgroundColor);
      await frame.setViewportSize({ width, height });
      await frame.setContent(
        `<html><body style="margin:0;background:${ground}">` +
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

  /**
   * Put the last of something, found by its test id, where the eye falls on the screen.
   * `above` is how much room to leave over it when it is brought to the top.
   */
  const bringUp = (testId, block = 'center', above = 0) =>
    page.evaluate(
      ([wanted, where, room]) => {
        const all = [...document.querySelectorAll(`[data-testid="${wanted}"]`)];
        const last = all[all.length - 1];
        if (!last) return;
        last.scrollIntoView({ block: where });
        for (let box = last.parentElement; room && box; box = box.parentElement) {
          const how = getComputedStyle(box).overflowY;
          if ((how === 'auto' || how === 'scroll') && box.scrollHeight > box.clientHeight) {
            box.scrollTop -= room;
            break;
          }
        }
      },
      [testId, block, above],
    );
  const count = (testId) => page.locator(`[data-testid="${testId}"]`).count();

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
  await shot('1-worlds', toTop);

  // -- a story ---------------------------------------------------------------------------------
  await page.getByTestId(`world-${WORLD}`).click();
  // A story asks who will be played before it begins, with each hero's face.
  await page.getByTestId('begin-as').waitFor({ timeout: 60000 });
  await page.waitForTimeout(1200);
  await shot('2-who', toTop);
  await page.getByTestId('begin-as').click();
  await page.getByTestId('goal').waitFor({ timeout: 120000 });
  await writing();
  await choices().first().waitFor({ timeout: 120000 });
  await page.waitForTimeout(1500);
  // A story opens under its own picture and its name.
  await drawn();
  await shot('3-story', toTop);

  // The shelf, the choice of a hero and a story's opening ask nothing of any model: a
  // starter story's opening is written already and its picture drawn. SHOTS_UNTIL=story
  // stops here, so these three can be taken again for nothing when only the look changed.
  const toItsEnding = async () => {
    const over = async () => (await page.getByText('Tell another story').count()) > 0;
    /** How the newest roll on the screen came out: where its bar draws the die landing. */
    const lastRoll = () =>
      page.evaluate(() => {
        const bars = [...document.querySelectorAll('[data-testid="roll-bar"]')];
        const landed = bars.length ? bars[bars.length - 1].querySelector('[data-testid^="roll-landed-"]') : null;
        return landed ? landed.getAttribute('data-testid').replace('roll-landed-', '') : '';
      });
    // A roll that works cleanly shows the game at its plainest; a near miss that works at a
    // cost shows its one rule of its own; a failure shows that the dice are real.
    const WORTH = { clean: 3, close: 2, fails: 1 };
    const SAID = { clean: 'it worked, cleanly', close: 'close: it worked, at a cost', fails: 'it failed' };

    let bars = 0;
    let best = '';
    let met = false;
    let ended = false;
    for (let turn = 0; turn < 45 && !ended; turn += 1) {
      await choices().first().waitFor({ timeout: 120000 });
      // The first choice of the newest scene: the one that goes after the goal.
      const heard = page.waitForResponse(
        (answer) => answer.url().includes('/v1/turns') && answer.request().method() === 'POST',
        { timeout: 180000 },
      );
      await page.getByTestId('choice-1').last().click();
      await heard;
      // A scene takes some seconds to write. The game has the move; wait for the buttons
      // of the scene that answers it, not for a clock. (Two scenes may offer the same
      // choices in the same words, so what the buttons say is no sign of a new scene.)
      await page.waitForFunction(
        () => {
          const all = [...document.querySelectorAll('[data-testid^="choice-"]')];
          return all.length > 0 && !all.some((one) => one.getAttribute('aria-disabled') === 'true');
        },
        null,
        { timeout: 180000 },
      );
      await page.waitForTimeout(800);
      ended = await over();
      // A roll is drawn as a bar: the chance it had, what the die showed, what came of it.
      // The scene it belongs to is read from its top, so the bar leads the screen.
      const now = await count('roll-bar');
      if (now > bars && !ended) {
        bars = now;
        const how = await lastRoll();
        if ((WORTH[how] ?? 0) > (WORTH[best] ?? 0)) {
          best = how;
          // A scene with a picture is read from its picture: the arch, then the roll under
          // it. One with none is read from its roll.
          await drawn();
          const pictured = await rollUnderPicture();
          await shot('4-roll', () => (pictured ? bringUp('scene-arch', 'start', 14) : bringUp('roll-bar', 'start', 26)));
          console.log(`    (the roll: ${SAID[how]}${pictured ? ', under the scene’s picture' : ''})`);
        }
      }
      // The first scene that introduces someone.
      if ((await count('met')) > 0 && !met && !ended) {
        met = true;
        await drawn();
        await shot('5-met', () => bringUp('met'));
      }
      console.log(`  move ${turn + 1}${ended ? ' (the ending)' : ''}`);
    }
    if (!ended) throw new Error('the story did not reach its ending in forty-five moves');
    if (!best) console.log('  NOT TAKEN: 4-roll (nothing was rolled for before the ending)');
    if (!met) console.log('  NOT TAKEN: 5-met (nobody was introduced before the ending)');
    await page.getByText('A card to pass on').first().waitFor({ timeout: 60000 }).catch(() => undefined);
    // The ending's own picture is made after its words. Give it time, then look again.
    await page.waitForTimeout(25000);
    await page.reload();
    await page.getByText('Tell another story').first().waitFor({ timeout: 60000 });
    await page.waitForTimeout(1500);
    // An ending stands under its story's picture, in one wide arch.
    await shot('7-ending', () => bringUp('ending-arch', 'start'));

    // The table, at the end: it holds everyone the story introduced.
    await page.getByTestId('tab-table').click();
    await page.getByText('Quest log').waitFor({ timeout: 60000 });
    await page.waitForTimeout(1200);
    const people = await count('person');
    await shot('6-table', async () => {
      // One row of people sits in the middle of the screen. More than that begin under the
      // hero, so that as many of them as fit are seen.
      if (people > 2) await bringUp('hero-face', 'start', 30);
      else if (people) await bringUp('person-face', 'center');
    });
    console.log(`    (the table: ${people} met)`);

    await page.getByTestId('tab-passport').click();
    await page.getByText('Endings found').waitFor({ timeout: 60000 });
    await page.waitForTimeout(800);
    await shot('8-passport');
    console.log(best && met ? 'all eight taken' : 'taken, but not all eight: see above');
  };
  if (process.env.SHOTS_UNTIL === 'story') console.log('the first three taken: nothing was asked of a model');
  else await toItsEnding();
} finally {
  await browser.close();
}
