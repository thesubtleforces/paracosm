// Copies the terms and the privacy notice into the app as text, so that the site and the
// app show the same words as docs/legal. Run by `npm run legal` and before every export.
import { readFileSync, writeFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const here = dirname(fileURLToPath(import.meta.url));
const docs = join(here, '..', '..', 'docs', 'legal');
const pages = { terms: 'terms.md', privacy: 'privacy.md', content: 'content-policy.md', refunds: 'refunds.md' };
const out = ['// Made by scripts/legal.mjs from docs/legal. Do not edit by hand.', ''];
for (const [name, file] of Object.entries(pages)) {
  const text = readFileSync(join(docs, file), 'utf8');
  out.push(`export const ${name} = ${JSON.stringify(text)};`, '');
}
writeFileSync(join(here, '..', 'src', 'content', 'legal.ts'), out.join('\n'));
console.log('wrote src/content/legal.ts');
