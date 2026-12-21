/**
 * A scene's words, set: its paragraphs, and inside each the words that are someone's name
 * where the scene first says it.
 *
 * The game says which words those are (``named``, in the order they come): it knows who a
 * scene introduces and what the scene calls them. The app only finds them. A name is
 * marked once, where it is first said as a word of its own, and never inside a longer
 * word ("Nell" is not marked in "Nellie").
 */

export type Piece = { words: string; name: boolean };

const WORD = /[\p{L}\p{N}_]/u;

/** Where ``name`` first stands in ``text`` as words of its own, at or after ``from``. */
function found(text: string, name: string, from: number): number {
  let at = text.indexOf(name, from);
  while (at !== -1) {
    const before = at > 0 ? text[at - 1] : '';
    const after = text[at + name.length] ?? '';
    if (!WORD.test(before) && !WORD.test(after)) return at;
    at = text.indexOf(name, at + 1);
  }
  return -1;
}

/** ``text`` as paragraphs of pieces. Not a word is changed: joined, the pieces are the text. */
export function set(text: string, named: readonly string[] = []): Piece[][] {
  const left = named.filter(Boolean);
  return text
    .split(/\n\s*\n/)
    .map((paragraph) => paragraph.trim())
    .filter(Boolean)
    .map((paragraph) => {
      const pieces: Piece[] = [];
      let from = 0;
      while (left.length) {
        // The next name this paragraph says, whichever of those still unmarked comes first.
        let first = -1;
        let which = -1;
        left.forEach((name, index) => {
          const at = found(paragraph, name, from);
          if (at !== -1 && (first === -1 || at < first)) {
            first = at;
            which = index;
          }
        });
        if (which === -1) break;
        const [name] = left.splice(which, 1);
        if (first > from) pieces.push({ words: paragraph.slice(from, first), name: false });
        pieces.push({ words: name, name: true });
        from = first + name.length;
      }
      if (from < paragraph.length) pieces.push({ words: paragraph.slice(from), name: false });
      return pieces;
    });
}
