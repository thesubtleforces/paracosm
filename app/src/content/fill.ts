/**
 * The terms and notices as they ship inside the app, for when the game cannot be asked
 * for its own copy. The same rule as the game's: the note to the owner at the top is not
 * for players, and a blank the seller has not filled yet reads as plain words.
 */

const UNSET: Record<string, string> = {
  seller: 'the maker of Paracosm',
  address: 'address on request',
  contact: 'the Community screen in the app',
  privacy_contact: 'the Community screen in the app',
  law: 'the place where the seller is established',
  updated: 'not yet dated',
  version: 'the version the game shows',
};

export function fillLegal(text: string, values: Record<string, string> = {}): string {
  const lines = text.split('\n');
  const start = lines.findIndex((line) => line.startsWith('>'));
  if (start >= 0) {
    let end = start;
    while (end < lines.length && lines[end].startsWith('>')) end += 1;
    lines.splice(start, end - start);
    if (lines[start] !== undefined && !lines[start].trim()) lines.splice(start, 1);
  }
  return lines.join('\n').replace(/\{\{([a-z_]+)\}\}/g, (whole, name: string) => values[name] ?? UNSET[name] ?? whole);
}
