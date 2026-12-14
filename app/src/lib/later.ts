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

export type Follower = { start: () => void; cancel: () => void };

export function follower(look: () => Promise<unknown>, gaps: readonly number[] = AFTER_A_MOVE): Follower {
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
    const step = (index: number) => {
      if (mine !== round || index >= gaps.length) return;
      pending = setTimeout(() => {
        pending = null;
        void look()
          .catch(() => undefined)
          .finally(() => step(index + 1));
      }, gaps[index]);
    };
    step(0);
  };
  return { start, cancel };
}
