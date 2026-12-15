// Draws the app's own mark and writes every icon the builds need from that one drawing.
// The mark is "Passage": three arches of light, one inside another, each brighter, on ink.
// It is the same drawing the app draws for itself (src/components/mark.tsx). Run this
// again after changing it:
//
//     node scripts/icons.mjs
//
// It needs Playwright's Chromium to turn the drawing into pictures. The pictures it
// writes are kept in the repository, so nobody has to run this to build the app.

import { mkdirSync, writeFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const { chromium } = createRequire(import.meta.url)('playwright');
const here = path.dirname(fileURLToPath(import.meta.url));
const out = path.join(here, '..', 'assets', 'images');
const engineAssets = path.join(here, '..', '..', 'engine', 'assets'); // what the game itself carries

const INK = '#171A23'; // the ground the mark stands on
const GROUND = '#12141B'; // the app's own ground, behind the first second of the app
const LIGHT = '#F6DFA8';

/**
 * The three arches, on the mark's own 120 grid, drawn ``scale`` times its size about the
 * middle of the square. ``light`` is the colour of the light.
 */
function arches({ light = LIGHT, scale = 1 } = {}) {
  return `
    <g transform="translate(60 60) scale(${scale}) translate(-60 -60)">
      <path d="M26,94 V54 A34,34 0 0 1 94,54 V94 Z" fill="${light}" fill-opacity="0.16"/>
      <path d="M36,94 V58 A24,24 0 0 1 84,58 V94 Z" fill="${light}" fill-opacity="0.42"/>
      <path d="M46,94 V62 A14,14 0 0 1 74,62 V94 Z" fill="${light}"/>
    </g>`;
}

const ground = (colour) => `<rect width="120" height="120" fill="${colour}"/>`;
const svg = (inside) => `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 120 120">${inside}</svg>`;

const pictures = [
  // The icon itself: a full square with no transparency, as the App Store asks. The
  // phone rounds its corners; the drawing leaves them square.
  { name: 'icon.png', size: 1024, clear: false, art: svg(ground(INK) + arches({ scale: 1.08 })) },
  // A browser tab is tiny: the arches fill the square.
  { name: 'favicon.png', size: 48, clear: false, art: svg(ground(INK) + arches({ scale: 1.3 })) },
  // The first second of the app: the arches alone, on the app's own ground.
  { name: 'splash-icon.png', size: 512, clear: true, art: svg(arches({ scale: 1.25 })) },
  // Android cuts its icons to its own shapes, so the arches stay inside the middle two thirds.
  { name: 'android-icon-foreground.png', size: 1024, clear: true, art: svg(arches({ scale: 0.86 })) },
  { name: 'android-icon-background.png', size: 1024, clear: false, art: svg(ground(INK)) },
  { name: 'android-icon-monochrome.png', size: 1024, clear: true, art: svg(arches({ light: '#FFFFFF', scale: 0.86 })) },
  // The bot's own picture in Telegram, which `paracosm look` sets. Telegram cuts it to a
  // circle and takes a JPEG: the arches sit a little smaller, clear of the circle's edge.
  { name: 'bot.jpg', size: 640, clear: false, art: svg(ground(INK) + arches({ scale: 0.94 })), dir: engineAssets },
];
void GROUND;

mkdirSync(out, { recursive: true });
const browser = await chromium.launch();
try {
  for (const picture of pictures) {
    const page = await browser.newPage({
      viewport: { width: picture.size, height: picture.size },
      deviceScaleFactor: 1,
    });
    await page.setContent(
      `<style>html,body{margin:0;background:transparent}svg{display:block;width:100vw;height:100vh}</style>${picture.art}`,
    );
    const jpeg = picture.name.endsWith('.jpg');
    const bytes = await page.screenshot(
      jpeg ? { type: 'jpeg', quality: 92 } : { omitBackground: picture.clear, type: 'png' },
    );
    mkdirSync(picture.dir ?? out, { recursive: true });
    writeFileSync(path.join(picture.dir ?? out, picture.name), bytes);
    await page.close();
    console.log(`${picture.name}  ${picture.size}x${picture.size}`);
  }
} finally {
  await browser.close();
}
