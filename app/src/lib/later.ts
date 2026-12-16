/**
 * Looking again for what the game says unasked.
 *
 * The game says things nobody asked for at that moment: a card after an ending, a picture,
 * "your scene is ready" about a minute after it was asked for. In a chat they arrive by
 * themselves. A screen has to look. So after each move it looks a few more times, further
 * and further apart, and then stops: about a minute and a half in all. A new move starts
 * the count again, and leaving the screen ends it.
 */

/** Milliseconds between one look and the next, after a move. */
export const AFTER_A_MOVE = [1500, 4500, 9000, 15000, 30000, 40000];

/**
 * While a scene is owed its picture, the screen looks for it more closely: the picture's
 * place over the scene stands empty until the screen has looked. The picture service
 * takes from two to ten seconds over a picture (2.2 to 9.5, on 16 December 2026), so the
 * first look is at three seconds and the rest come two and a half seconds apart, for
 * half a minute at most. Then, or as soon as the picture has come, the looking goes on as
 * it does after any move. A scene's picture nearly always comes by the first of these
 * looks, so a move with a picture asks the game for no more than a move without one.
 */
export const WATCH = { first: 3000, every: 2500, for: 30000 };

export type Follower = { start: () => void; cancel: () => void };

/**
 * `watching` says, each time it is asked, whether something is still owed that is worth
 * looking closely for. While it is, the looks are the close ones, and the ones that
 * follow a move wait their turn.
 */
export function follower(
  look: () => Promise<unknown>,
  gaps: readonly number[] = AFTER_A_MOVE,
  watching: () => boolean = () => false,
): Follower {
  let pending: ReturnType<typeof setTimeout> | null = null;
  let round = 0;
  const cancel = () => {
    round += 1; // a look that is in the air when this is called starts nothing after it
    if (pending) clearTimeout(pending);
    pending = null;
  };
  const start = () => {
    cancel();
    const mine = round;
    const began = Date.now();
    const step = (index: number) => {
      if (mine !== round) return;
      const elapsed = Date.now() - began;
      const close = elapsed < WATCH.for && watching();
      if (!close && index >= gaps.length) return;
      const wait = close ? (elapsed < WATCH.first ? WATCH.first - elapsed : WATCH.every) : gaps[index];
      pending = setTimeout(() => {
        pending = null;
        void look()
          .catch(() => undefined)
          .finally(() => step(close ? index : index + 1));
      }, wait);
    };
    step(0);
  };
  return { start, cancel };
}
