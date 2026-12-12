// Draws the app's own mark, a twenty-sided die with a star inside it, and writes every
// icon the builds need from that one drawing. Run it again after changing the drawing:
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

const DARK = '#0F1114';
const LAMP = '#E0B25A';

const at = (radius, degrees) => {
  const turn = (degrees * Math.PI) / 180;
  return [radius * Math.cos(turn), -radius * Math.sin(turn)].map((n) => n.toFixed(1)).join(' ');
};

/** The die: its outline, the face turned towards us, and the edges between them. */
function die({ ink, stroke, scale }) {
  const outer = 340;
  const inner = 176;
  const corners = [90, 30, 330, 270, 210, 150];
  const outline = corners.map((angle) => at(outer, angle)).join(' ');
  const edges = [90, 330, 210]
    .flatMap((angle) => [angle, angle + 60, angle - 60].map((to) => `M ${at(inner, angle)} L ${at(outer, to)}`))
    .join(' ');
  const face = `M ${at(inner, 90)} L ${at(inner, 330)} L ${at(inner, 210)} Z`;
  const star = 'M 0 -76 Q 15 -15 76 0 Q 15 15 0 76 Q -15 15 -76 0 Q -15 -15 0 -76 Z';
  return `
    <g transform="translate(512 518) scale(${scale})" stroke="${ink}" stroke-width="${stroke}"
       stroke-linejoin="round" stroke-linecap="round" fill="none">
      <polygon points="${outline}"/>
      <path d="${edges}"/>
      <path d="${face} ${star}" fill="${ink}" fill-rule="evenodd" stroke-width="${stroke * 0.6}"/>
    </g>`;
}

const room = `
  <defs>
    <radialGradient id="glow" cx="50%" cy="48%" r="62%">
      <stop offset="0" stop-color="#3B2F18"/>
      <stop offset="0.5" stop-color="#1B1D20"/>
      <stop offset="1" stop-color="${DARK}"/>
    </radialGradient>
  </defs>
  <rect width="1024" height="1024" fill="url(#glow)"/>`;

const svg = (inside) => `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1024 1024">${inside}</svg>`;

const pictures = [
  // The icon itself: a full square with no transparency, as the App Store asks.
  { name: 'icon.png', size: 1024, clear: false, art: svg(room + die({ ink: LAMP, stroke: 30, scale: 1 })) },
  // A browser tab is tiny: heavier lines, and the die fills the square.
  { name: 'favicon.png', size: 48, clear: false, art: svg(room + die({ ink: LAMP, stroke: 54, scale: 1.2 })) },
  // The first second of the app: the die alone, on the app's own background.
  { name: 'splash-icon.png', size: 512, clear: true, art: svg(die({ ink: LAMP, stroke: 30, scale: 1.3 })) },
  // Android cuts its icons to its own shapes, so the die stays inside the middle two thirds.
  { name: 'android-icon-foreground.png', size: 1024, clear: true, art: svg(die({ ink: LAMP, stroke: 30, scale: 0.8 })) },
  { name: 'android-icon-background.png', size: 1024, clear: false, art: svg(room) },
  { name: 'android-icon-monochrome.png', size: 1024, clear: true, art: svg(die({ ink: '#FFFFFF', stroke: 30, scale: 0.8 })) },
];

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
    const bytes = await page.screenshot({ omitBackground: picture.clear, type: 'png' });
    writeFileSync(path.join(out, picture.name), bytes);
    await page.close();
    console.log(`${picture.name}  ${picture.size}x${picture.size}`);
  }
} finally {
  await browser.close();
}
