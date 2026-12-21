import { set } from '@/lib/prose';

const words = (pieces: { words: string }[][]) => pieces.map((paragraph) => paragraph.map((piece) => piece.words).join(''));

test('a scene is set in its paragraphs, and not a word of it is changed', () => {
  const text = 'The lamp room is a ring of cold glass.\n\n"It was never the oil," he says.\n\n\nBelow, a lantern comes up the stair.';
  const pieces = set(text);
  expect(words(pieces)).toEqual([
    'The lamp room is a ring of cold glass.',
    '"It was never the oil," he says.',
    'Below, a lantern comes up the stair.',
  ]);
  expect(pieces.flat().some((piece) => piece.name)).toBe(false); // nobody is introduced: nothing is marked
  // One block stays one paragraph: the game sets a scene, and the app does not second-guess it.
  expect(set('One block. Still one.')).toEqual([[{ words: 'One block. Still one.', name: false }]]);
  expect(set('')).toEqual([]);
});

test('the name of someone a scene introduces is marked where it is first said, and only there', () => {
  const text = 'Aldous Brine, the keeper of the light, stands at the gear.\n\n"It was never the oil," Aldous Brine says. Below, Nell climbs the stair.';
  const pieces = set(text, ['Aldous Brine', 'Nell']);
  expect(pieces[0]).toEqual([
    { words: 'Aldous Brine', name: true },
    { words: ', the keeper of the light, stands at the gear.', name: false },
  ]);
  // Said again in the next paragraph, he is not marked again; she is, where she is first named.
  expect(pieces[1].filter((piece) => piece.name)).toEqual([{ words: 'Nell', name: true }]);
  expect(words(pieces).join('\n\n')).toBe(text);
});

test('a name is marked as a word of its own, never inside a longer one, and in the order the scene says them', () => {
  // "Nell" is not "Nellie", and is not the "nell" in "kennel".
  const text = 'Nellie keeps the kennel. Then Nell comes in, and Tam after her.';
  const pieces = set(text, ['Tam', 'Nell']); // told in another order than the scene says them
  expect(pieces[0].filter((piece) => piece.name).map((piece) => piece.words)).toEqual(['Nell', 'Tam']);
  expect(pieces[0][0]).toEqual({ words: 'Nellie keeps the kennel. Then ', name: false }); // marked where she is named
  expect(words(pieces)).toEqual([text]);
  // A name the scene never says marks nothing, and breaks nothing.
  expect(set('Nobody is here.', ['Orla Venn'])).toEqual([[{ words: 'Nobody is here.', name: false }]]);
  // Two people named in one breath are both marked.
  const both = set('Orla and Tam wait.', ['Orla', 'Tam'])[0];
  expect(both.map((piece) => [piece.words, piece.name])).toEqual([['Orla', true], [' and ', false], ['Tam', true], [' wait.', false]]);
});
