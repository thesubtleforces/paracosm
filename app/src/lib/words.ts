/**
 * What the front of the app says before the game has been heard from.
 *
 * The game sends these words itself, from the one catalogue every platform reads
 * (engine/strings/en.toml), and those are what is shown. This copy stands in only while
 * the game cannot be reached, and a test on the game's side holds it to the catalogue,
 * word for word.
 */
export type FrontWords = {
  /** Two lines that have already begun a story. */
  opening: string;
  /** The Game Master's greeting. Its first breath says it is an AI. */
  welcome: string;
  /** Under the name, wherever the name stands by itself. */
  word: string;
  promise: string;
  promise_more: string;
  /** Plain: an AI writes the story, and who it is for. */
  plain: string;
};

export const FRONT: FrontWords = {
  opening: 'The ferryman said three coins. You have two.',
  welcome:
    "Welcome in. I'm the Game Master: an AI, which you should know. I tell a story and you play its hero: you say what you do, the dice have their say when it is risky, and we both find out how it ends.",
  word: 'n. a richly detailed imaginary world.',
  promise: 'Many endings. Find yours.',
  promise_more: 'What you choose, and how your luck runs, decides which ending you find.',
  plain: 'An AI writes the story. This game is for adults.',
};

/** Two lines of a story, each on a line of its own: where the first ends, the second begins. */
export function twoLines(text: string): string {
  return text.replace(/([.!?])\s+/, '$1\n');
}

/** The game's own words where it sent them, and this copy where it did not. */
export function frontWords(sent?: Partial<FrontWords> | null): FrontWords {
  const words = { ...FRONT };
  for (const key of Object.keys(FRONT) as (keyof FrontWords)[]) {
    const said = sent?.[key];
    if (typeof said === 'string' && said.trim()) words[key] = said;
  }
  return words;
}
