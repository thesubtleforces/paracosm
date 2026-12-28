/**
 * A directed scene on its page: a moment that waits, the acts its player may tap, and the
 * tap told to the game before the scene is told anything. The vendors' code is stood in
 * for, as in walk-world.test.tsx: nothing here has been seen to play.
 */
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react-native';

import WalkScreen from '@/app/walk';
import * as oyster from '@/lib/oyster';
import * as projector from '@/lib/projector';
import { CAN, isBuilt, isDirected, isWorld, type Opened, shownFrom, soundLabel, soundNow, tapFrom } from '@/lib/walk';

import { game } from './support';

jest.mock('@/lib/oyster', () => ({ CAN_TRAVEL: true, travel: jest.fn() }));
jest.mock('@/lib/projector', () => ({ CAN_PROJECT: true, project: jest.fn() }));
jest.mock('@/lib/session', () => ({ API_URL: 'http://game' }));

const world = oyster as jest.Mocked<typeof oyster>;
const first = projector as jest.Mocked<typeof projector>;

const PROMPT = 'A young woman stands at a bell rope. From 0 to 180 seconds, she stays in place, waiting.';
const RING = 'The woman in the grey coat hauls down hard on the rope: the bell swings wide and rings.';
const LEAVE = 'The woman in the grey coat lets go of the rope and walks out of the tower.';
const ASKS = 'The rope is in your hands. Ring the bell, or leave it silent?';
const MODEL = 'reactor/happy-oyster-director';
const PASS = 'p'.repeat(32);
const TAP = {
  asks: ASKS,
  deeds: [
    { label: 'Ring the bell', does: RING },
    { label: 'Leave it silent', does: LEAVE },
  ],
};
const SCENE = { prompt: PROMPT, layout: 'Stable', narrative: 'Normal', resolution: '720p' };
const opened = {
  status: 200,
  body: { token: 'page-token', title: 'A test scene', seconds: 65, model: MODEL, kind: 'directed', scene: SCENE, tap: TAP },
};
const go = {
  status: 200,
  body: { status: 'go', kind: 'directed', jwt: 'jwt.for.one.scene', session: 'sess-1', model: MODEL, seconds: 65, left: 215 },
};
const live = { status: 200, body: { status: 'live', left: 45 } };
const done = { status: 200, body: { ok: true } };
const acted = (deed: number, left = 20) => ({ status: 200, body: { status: 'live', deed, left } });

type Needs = Parameters<typeof oyster.travel>[0];
type Answers = Record<string, { status: number; body: unknown }[]>;

/** The stand-in scene: what the page asked of it, and whether it takes what it is told. */
function standIn() {
  const said: unknown[][] = [];
  const state: {
    needs: Needs | null;
    left: number;
    opens: (() => void) | null;
    takes: boolean;
    /** Whether a sound track has reached the page. */
    sound: boolean;
  } = {
    needs: null,
    left: 0,
    opens: null,
    takes: true,
    sound: false,
  };
  world.travel.mockImplementation(
    (needs) =>
      new Promise((resolve) => {
        state.needs = needs;
        state.opens = () =>
          resolve({
            steer: (way, gaze) => void said.push(['steer', way, gaze]),
            hold: (action) => void said.push(['hold', action]),
            act: (verb) => void said.push(['act', verb]),
            rest: () => void said.push(['rest']),
            direct: async (sentence) => {
              said.push(['direct', sentence]);
              return state.takes;
            },
            hasSound: () => state.sound,
            sound: (on) => void said.push(['sound', on]),
            leave: async () => {
              state.left += 1;
            },
          });
      }),
  );
  return { said, state };
}

const QUICK = { beat: 60, tick: 20 };
const pause = (ms: number) => act(() => new Promise<void>((resolve) => setTimeout(resolve, ms)));
const sent = (calls: { url: string; body?: unknown }[], path: string) =>
  calls.filter((c) => c.url.endsWith(path)).map((c) => c.body as Record<string, unknown>);

/**
 * Open a directed scene and bring it to where its picture is open and its moment waits.
 * ``sound``: whether a sound track has reached its page by then.
 */
async function waiting(more: Answers = {}, body: Record<string, unknown> = opened.body, sound = false) {
  const shown = standIn();
  shown.state.sound = sound;
  const made = game({
    'POST /v1/walk/open': [{ status: 200, body }],
    'POST /v1/walk/enter': [go, go],
    'POST /v1/walk/beat': Array(80).fill(live),
    'POST /v1/walk/leave': [done, done],
    ...more,
  });
  await render(<WalkScreen api={made.api} pass={PASS} wait={async () => undefined} timing={QUICK} />);
  await waitFor(() => expect(world.travel).toHaveBeenCalled());
  await act(async () => {
    shown.state.needs?.watch.onStep('ready');
    shown.state.needs?.watch.onStep('building');
  });
  const building = {
    busy: screen.queryByLabelText('Setting the scene') !== null,
    status: String(screen.queryByTestId('walk-status')?.props.children ?? ''),
    soon: screen.queryByTestId('walk-asks-soon')?.props.children,
  };
  await act(async () => {
    shown.state.needs?.watch.onStep('built');
    shown.state.needs?.watch.onStep('started');
  });
  const opening = {
    status: String(screen.queryByTestId('walk-status')?.props.children ?? ''),
    soon: screen.queryByTestId('walk-asks-soon')?.props.children,
  };
  await act(async () => {
    shown.state.opens?.();
  });
  await screen.findByTestId('walk-deed-0');
  return { ...shown, ...made, building, opening };
}

beforeEach(() => {
  jest.clearAllMocks();
});

// -- what the page knows of the kinds --------------------------------------------------------------

test('the page says it can show a directed scene, and knows one when it is handed one', () => {
  expect([...CAN]).toEqual(['keys', 'world', 'directed']);
  const one = opened.body as unknown as Opened;
  expect(isDirected(one) && isBuilt(one)).toBe(true);
  expect(isWorld(one)).toBe(false);
  const walked = { ...opened.body, kind: 'world' } as unknown as Opened;
  expect(isBuilt(walked) && isWorld(walked) && !isDirected(walked)).toBe(true);
  expect(isBuilt({ ...opened.body, kind: 'keys' } as unknown as Opened)).toBe(false);
});

test('what may be tapped is shown only in the shape the page can show', () => {
  expect(tapFrom(TAP)).toEqual({ ...TAP, story: false });
  // A scene that is a story's last decision says so, and nothing else is taken for it.
  expect(tapFrom({ ...TAP, story: true })?.story).toBe(true);
  expect(tapFrom({ ...TAP, story: 'yes' })?.story).toBe(false);
  // Words are trimmed, and a scene that asks nothing still has its acts.
  expect(tapFrom({ deeds: [{ label: ' A ', does: ' x. ' }, { label: 'B', does: 'y.' }], more: 1 })).toEqual({
    asks: '',
    story: false,
    deeds: [
      { label: 'A', does: 'x.' },
      { label: 'B', does: 'y.' },
    ],
  });
  expect(tapFrom({ ...TAP, asks: `  ${'x'.repeat(300)}` })?.asks).toHaveLength(200);
  // Four acts are the most, and each may be as long as its limit and no longer.
  const four = [0, 1, 2, 3].map((n) => ({ label: `${n}`.padEnd(80, 'x'), does: 'y'.repeat(400) }));
  expect(tapFrom({ deeds: four })?.deeds).toHaveLength(4);
  const five = Array(5).fill(TAP.deeds[0]);
  for (const poor of [
    null,
    'acts',
    {},
    { deeds: 'two' },
    { deeds: [TAP.deeds[0]] }, // one act is no choice
    { deeds: five },
    { deeds: [TAP.deeds[0], { label: 'No sentence' }] },
    { deeds: [TAP.deeds[0], { label: '', does: 'x.' }] },
    { deeds: [TAP.deeds[0], { label: 'x'.repeat(81), does: 'x.' }] },
    { deeds: [TAP.deeds[0], { label: 'Long', does: 'x'.repeat(401) }] },
    { deeds: [TAP.deeds[0], null] },
  ]) {
    expect(tapFrom(poor)).toBeNull();
  }
});

// -- the scene -----------------------------------------------------------------------------------

test('a directed scene is joined with its own words, and says what it will ask while it is made', async () => {
  const { state, calls, building, opening } = await waiting();
  expect(first.project).not.toHaveBeenCalled();
  expect(sent(calls, '/v1/walk/enter')[0]).toEqual({ token: 'page-token', can: ['keys', 'world', 'directed'] });
  expect(state.needs?.words).toEqual(SCENE);
  expect(building.busy).toBe(true);
  expect(building.status).toBe('The moment is being made for you. This takes about half a minute.');
  expect(building.soon.join('')).toBe(`When it opens: ${ASKS}`);
  expect(opening.status).toBe('The scene is set. Its picture is on the way.');
  expect(opening.soon.join('')).toBe(`When it opens: ${ASKS}`);
});

test('its moment shows what it asks and an act to each button, with no sticks and no clock', async () => {
  const { calls, said } = await waiting();
  expect(screen.getByTestId('walk-asks').props.children).toBe(ASKS);
  expect(screen.getByLabelText('Ring the bell')).toBeTruthy();
  expect(screen.getByLabelText('Leave it silent')).toBeTruthy();
  expect(screen.queryByTestId('walk-deed-2')).toBeNull();
  for (const absent of ['walk-left', 'walk-stick-up', 'look-stick-left', 'walk-jump', 'walk-sprint', 'walk-aim']) {
    expect(screen.queryByTestId(absent)).toBeNull();
  }
  expect(screen.getByTestId('walk-leave')).toBeTruthy();
  // The game is told its picture arrived, as for any scene, and the scene is told nothing yet.
  expect(sent(calls, '/v1/walk/beat').find((beat) => beat.live === true)).toMatchObject({ live: true, at: 'picture' });
  expect(said).toEqual([]);
  expect(sent(calls, '/v1/walk/act')).toEqual([]);
});

test('a tap is told to the game first, and the scene is told the sentence of the act that stands', async () => {
  const { calls, said } = await waiting({ 'POST /v1/walk/act': [acted(0)] });
  await fireEvent.press(screen.getByTestId('walk-deed-0'));
  await waitFor(() => expect(said).toEqual([['direct', RING]]));
  expect(sent(calls, '/v1/walk/act')).toEqual([{ token: 'page-token', deed: 0 }]);
  // The acts are gone, and the one that was chosen is said in its own words.
  expect(screen.queryByTestId('walk-deed-0')).toBeNull();
  expect(screen.queryByTestId('walk-asks')).toBeNull();
  expect(screen.getByTestId('walk-chosen').props.children).toBe('Ring the bell');
});

test('the acts go from the screen at the tap, while the game is still being asked', async () => {
  const shown = await waiting();
  let answer: (said: { status: 'live'; deed: number; left: number }) => void = () => undefined;
  const asked = jest.spyOn(shown.api, 'walkAct').mockImplementation(
    () => new Promise((resolve) => {
      answer = resolve;
    }),
  );
  await fireEvent.press(screen.getByTestId('walk-deed-0'));
  expect(asked).toHaveBeenCalledWith('page-token', 0);
  expect(screen.queryByTestId('walk-deed-0')).toBeNull();
  expect(screen.queryByTestId('walk-deed-1')).toBeNull();
  expect(screen.getByTestId('walk-chosen').props.children).toBe('Ring the bell');
  expect(shown.said).toEqual([]); // and the scene is told nothing until the game has answered
  await act(async () => answer({ status: 'live', deed: 0, left: 20 }));
  await waitFor(() => expect(shown.said).toEqual([['direct', RING]]));
});

test('one tap is taken: a second in the same instant does nothing', async () => {
  const { calls, said } = await waiting({ 'POST /v1/walk/act': [acted(1), acted(1)] });
  // Two thumbs at once: both taps land before the page has drawn itself again.
  const taps = [1, 0].map((index) => {
    // A press, as the element itself hears it: the way a mouse click reaches a button.
    const click = screen.getByTestId(`walk-deed-${index}`).props.onClick as (event: object) => void;
    return () => click({ stopPropagation: () => undefined, preventDefault: () => undefined });
  });
  await act(async () => {
    taps[0]();
    taps[1]();
  });
  await waitFor(() => expect(said).toEqual([['direct', LEAVE]]));
  expect(sent(calls, '/v1/walk/act')).toEqual([{ token: 'page-token', deed: 1 }]);
});

test('the act the game says stands is the one shown, whatever was tapped last', async () => {
  // An earlier tap reached the game and its answer was lost: the game still has it.
  const { said } = await waiting({ 'POST /v1/walk/act': [acted(1, 12)] });
  await fireEvent.press(screen.getByTestId('walk-deed-0'));
  await waitFor(() => expect(said).toEqual([['direct', LEAVE]]));
  expect(screen.getByTestId('walk-chosen').props.children).toBe('Leave it silent');
});

test('a tap the game did not take chooses nothing, and the acts are there to tap again', async () => {
  const { calls, said } = await waiting({
    'POST /v1/walk/act': [{ status: 503, body: { error: 'busy', message: 'try again' } }, acted(0)],
  });
  await fireEvent.press(screen.getByTestId('walk-deed-0'));
  await waitFor(() => expect(sent(calls, '/v1/walk/act')).toHaveLength(1));
  await pause(30);
  expect(said).toEqual([]); // the scene was shown nothing the game had not taken
  expect(screen.queryByTestId('walk-chosen')).toBeNull();
  await fireEvent.press(await screen.findByTestId('walk-deed-0'));
  await waitFor(() => expect(said).toEqual([['direct', RING]]));
});

test('a tap on a scene the game says is over ends it here too, with nothing chosen', async () => {
  const { said, state } = await waiting({
    'POST /v1/walk/act': [{ status: 410, body: { error: 'over', message: 'this scene is not playing' } }],
  });
  await fireEvent.press(screen.getByTestId('walk-deed-1'));
  await waitFor(() => expect(screen.getByTestId('walk-status')).toBeTruthy());
  expect(screen.getByTestId('walk-status').props.children).toBe(
    'The moment went by, and nothing was chosen. You can close this page.',
  );
  expect(said).toEqual([]);
  expect(state.left).toBe(1);
});

test('a sentence the scene would not take is said, and the choice still stands', async () => {
  const shown = standIn();
  shown.state.takes = false;
  const made = game({
    'POST /v1/walk/open': [opened],
    'POST /v1/walk/enter': [go],
    'POST /v1/walk/beat': Array(80).fill(live),
    'POST /v1/walk/act': [acted(0)],
    'POST /v1/walk/leave': [done],
  });
  await render(<WalkScreen api={made.api} pass={PASS} wait={async () => undefined} timing={QUICK} />);
  await waitFor(() => expect(world.travel).toHaveBeenCalled());
  await act(async () => {
    shown.state.needs?.watch.onStep('started');
    shown.state.opens?.();
  });
  await fireEvent.press(await screen.findByTestId('walk-deed-0'));
  await waitFor(() =>
    expect(screen.getByTestId('walk-chosen').props.children).toBe('Ring the bell. The scene could not show it.'),
  );
});

test('the scene ends when the game says its act has played, and says what was chosen', async () => {
  // Twenty seconds are the game's word; here the game gives one, so the test need not wait.
  const { calls, state } = await waiting({ 'POST /v1/walk/act': [acted(0, 0)] });
  await fireEvent.press(screen.getByTestId('walk-deed-0'));
  await waitFor(() => expect(screen.queryByTestId('walk-status')).not.toBeNull(), { timeout: 3000 });
  expect(screen.getByTestId('walk-status').props.children).toBe('You chose: Ring the bell. You can close this page.');
  expect(state.left).toBe(1);
  expect(sent(calls, '/v1/walk/leave').length).toBeGreaterThan(0);
});

test('a moment nobody taps goes by when the game says its wait is over', async () => {
  const over = { status: 200, body: { status: 'over', left: 0 } };
  const { said, state } = await waiting({ 'POST /v1/walk/beat': [live, over, over, over] });
  await waitFor(() => expect(screen.queryByTestId('walk-status')).not.toBeNull(), { timeout: 3000 });
  expect(screen.getByTestId('walk-status').props.children).toBe(
    'The moment went by, and nothing was chosen. You can close this page.',
  );
  expect(said).toEqual([]);
  expect(state.left).toBe(1);
});

test('a scene the game sent with nothing to tap is not begun at all', async () => {
  standIn();
  const made = game({ 'POST /v1/walk/open': [{ status: 200, body: { ...opened.body, tap: { deeds: [] } } }] });
  await render(<WalkScreen api={made.api} pass={PASS} wait={async () => undefined} timing={QUICK} />);
  await screen.findByTestId('walk-status');
  expect(screen.getByTestId('walk-status').props.children).toBe(
    'This scene cannot be played on this page. Nothing was started, and nothing was taken for it.',
  );
  expect(world.travel).not.toHaveBeenCalled();
  expect(sent(made.calls, '/v1/walk/enter')).toEqual([]);
  expect(screen.queryByTestId('walk-again')).toBeNull();
});

// -- a story's last decision -----------------------------------------------------------------------

const inStory = { ...opened.body, title: 'The Silent Bell', tap: { ...TAP, story: true } };

test('in a story, the act that was tapped is the answer, and the page says where the story goes on', async () => {
  await waiting({ 'POST /v1/walk/act': [acted(1, 0)] }, inStory);
  await fireEvent.press(screen.getByTestId('walk-deed-1'));
  await waitFor(() => expect(screen.queryByTestId('walk-status')).not.toBeNull(), { timeout: 3000 });
  expect(screen.getByTestId('walk-status').props.children).toBe(
    'You chose: Leave it silent. The story goes on in the game. You can close this page.',
  );
});

test('a story answered where it is told, a moment before the tap, is said in the game’s own words', async () => {
  const { said, state } = await waiting(
    {
      'POST /v1/walk/act': [
        { status: 409, body: { error: 'answered', message: 'This moment has been answered in the game. The story has gone on from it.' } },
      ],
    },
    inStory,
  );
  await fireEvent.press(screen.getByTestId('walk-deed-0'));
  await waitFor(() => expect(screen.queryByTestId('walk-status')).not.toBeNull());
  expect(screen.getByTestId('walk-status').props.children).toBe(
    'This moment has been answered in the game. The story has gone on from it. You can close this page.',
  );
  expect(said).toEqual([]); // the scene was shown nothing
  expect(state.left).toBe(1);
});

test('a moment nobody taps in a story is still the player’s to answer, and says so as it passes', async () => {
  const passing = { status: 200, body: { status: 'live', left: 8 } };
  const over = { status: 200, body: { status: 'over', left: 0 } };
  await waiting({ 'POST /v1/walk/beat': [live, passing, passing, passing, over, over, over] }, inStory);
  expect(screen.queryByTestId('walk-passing')).toBeNull(); // not while there is time
  await waitFor(() => expect(screen.queryByTestId('walk-passing')).not.toBeNull(), { timeout: 3000 });
  expect(screen.getByTestId('walk-passing').props.children).toBe(
    'The moment is passing. Choose now, or answer in the game.',
  );
  await waitFor(() => expect(screen.queryByTestId('walk-status')).not.toBeNull(), { timeout: 3000 });
  expect(screen.getByTestId('walk-status').props.children).toBe(
    'The moment went by, and nothing was chosen. It is still yours to answer, in the game. You can close this page.',
  );
});

test('a scene the game ended because its story was answered says so, in the game’s own words', async () => {
  // It said the moment was "still yours to answer, in the game", to someone who had just answered it there.
  const answered = 'This moment has been answered in the game. The story has gone on from it.';
  const over = { status: 200, body: { status: 'over', left: 0, said: answered } };
  const { said } = await waiting({ 'POST /v1/walk/beat': [live, over, over, over] }, inStory);
  await waitFor(() => expect(screen.queryByTestId('walk-status')).not.toBeNull(), { timeout: 3000 });
  expect(screen.getByTestId('walk-status').props.children).toBe(`${answered} You can close this page.`);
  expect(said).toEqual([]);
});

test('a directed scene has no keys to walk by, and a page out of sight tells it nothing', async () => {
  type Heard = Record<string, ((event: unknown) => void)[]>;
  const page = globalThis as unknown as {
    addEventListener?: (name: string, handler: (event: unknown) => void) => void;
    removeEventListener?: (name: string, handler: (event: unknown) => void) => void;
  };
  const before = { add: page.addEventListener, remove: page.removeEventListener };
  const heard: Heard = {};
  page.addEventListener = (name, handler) => void (heard[name] ??= []).push(handler);
  page.removeEventListener = () => undefined;
  try {
    const { said } = await waiting({ 'POST /v1/walk/beat': [live] });
    expect(heard.pagehide?.length).toBeGreaterThan(0); // the page does listen for its own going
    for (const name of ['keydown', 'keyup', 'blur']) expect(heard[name] ?? []).toEqual([]);
    expect(said).toEqual([]);
  } finally {
    page.addEventListener = before.add;
    page.removeEventListener = before.remove;
  }
});

test('the test scene says its moment is passing too, with no story to go back to', async () => {
  const passing = { status: 200, body: { status: 'live', left: 9 } };
  await waiting({ 'POST /v1/walk/beat': [live, ...Array(40).fill(passing)] });
  await waitFor(() => expect(screen.queryByTestId('walk-passing')).not.toBeNull(), { timeout: 3000 });
  expect(screen.getByTestId('walk-passing').props.children).toBe('The moment is passing.');
});

// -- its sound, and when it showed the act ------------------------------------------------------------

/** What the page last told the game its buttons and its scene did. */
const lastDid = (calls: { url: string; body?: unknown }[]) =>
  sent(calls, '/v1/walk/beat')
    .map((beat) => beat.did)
    .filter(Boolean)
    .pop();

/** Stand in for the browser's own events: what the page listens for, and a tap anywhere on it. */
function browser() {
  const page = globalThis as unknown as {
    addEventListener?: (name: string, handler: () => void) => void;
    removeEventListener?: (name: string, handler: () => void) => void;
  };
  const before = { add: page.addEventListener, remove: page.removeEventListener };
  const heard: Record<string, (() => void)[]> = {};
  page.addEventListener = (name, handler) => void (heard[name] ??= []).push(handler);
  page.removeEventListener = (name, handler) => {
    heard[name] = (heard[name] ?? []).filter((one) => one !== handler);
  };
  return {
    heard,
    tap: (name: 'click' | 'touchstart') => act(async () => (heard[name] ?? []).forEach((handler) => handler())),
    close: () => {
      page.addEventListener = before.add;
      page.removeEventListener = before.remove;
    },
  };
}

test('how a scene’s sound stands is one of four things, and its button says which', () => {
  expect(soundNow(false, true, true)).toBe('none');
  expect(soundNow(true, true, false)).toBe('came');
  expect(soundNow(true, true, true)).toBe('on');
  expect(soundNow(true, false, true)).toBe('off');
  expect(soundNow(false, false, false)).toBe('none');
  expect((['none', 'came', 'on', 'off'] as const).map(soundLabel)).toEqual(['', 'Tap for sound', 'Sound on', 'Sound off']);
});

test('a scene with no sound has no button for it, and the game is told there was none', async () => {
  const { calls, said } = await waiting();
  await waitFor(() => expect(lastDid(calls)).toBe('~|||sound=none'));
  expect(screen.queryByTestId('walk-sound')).toBeNull();
  expect(said).toEqual([]);
});

test('sound that came to a page nobody has touched offers a tap, and claims no more', async () => {
  const { calls, said } = await waiting({}, opened.body, true);
  await waitFor(() => expect(screen.queryByTestId('walk-sound')).not.toBeNull());
  expect(screen.getByText('Tap for sound')).toBeTruthy();
  expect(screen.getByTestId('walk-sound').props.accessibilityLabel).toBe('Turn the sound on');
  await waitFor(() => expect(lastDid(calls)).toBe('~|||sound=came'));
  expect(said).toEqual([]); // the scene's own sound is left alone: it is not the page that plays it
});

test('sound that arrives after the picture is found a moment later', async () => {
  const { state } = await waiting();
  expect(screen.queryByTestId('walk-sound')).toBeNull();
  state.sound = true;
  await waitFor(() => expect(screen.queryByTestId('walk-sound')).not.toBeNull());
  state.sound = false; // and a track that ended takes its button with it
  await waitFor(() => expect(screen.queryByTestId('walk-sound')).toBeNull());
});

test('a tap anywhere, once the sound has come, is what a browser waits for', async () => {
  const page = browser();
  try {
    const { calls, state } = await waiting();
    expect(page.heard.click).toHaveLength(1);
    expect(page.heard.touchstart).toHaveLength(1);
    // A tap before any sound came proves nothing: the browser is asked when the sound is.
    await page.tap('click');
    state.sound = true;
    await waitFor(() => expect(screen.queryByText('Tap for sound')).not.toBeNull());
    await page.tap('touchstart');
    expect(screen.getByText('Sound on')).toBeTruthy();
    expect(screen.getByTestId('walk-sound').props.accessibilityLabel).toBe('Turn the sound off');
    await waitFor(() => expect(lastDid(calls)).toBe('~|||sound=on'));
    // The page listens only while the scene is on it.
    await fireEvent.press(screen.getByTestId('walk-leave'));
    await waitFor(() => expect(page.heard.click).toEqual([]));
    expect(page.heard.touchstart).toEqual([]);
  } finally {
    page.close();
  }
});

test('the sound’s button turns it on with its own tap, then off, then on again', async () => {
  const { calls, said } = await waiting({}, opened.body, true);
  await waitFor(() => expect(screen.queryByText('Tap for sound')).not.toBeNull());
  await fireEvent.press(screen.getByTestId('walk-sound'));
  expect(screen.getByText('Sound on')).toBeTruthy();
  expect(said).toEqual([['sound', true]]);
  await fireEvent.press(screen.getByTestId('walk-sound'));
  expect(screen.getByText('Sound off')).toBeTruthy();
  expect(screen.getByTestId('walk-sound').props.accessibilityLabel).toBe('Turn the sound on');
  expect(said).toEqual([['sound', true], ['sound', false]]);
  await waitFor(() => expect(lastDid(calls)).toBe('~|||sound=off'));
  await fireEvent.press(screen.getByTestId('walk-sound'));
  expect(screen.getByText('Sound on')).toBeTruthy();
  expect(said).toEqual([['sound', true], ['sound', false], ['sound', true]]);
});

test('the seconds in which the scene shows the act are kept for the game, in the scene’s own word', async () => {
  const { calls, state } = await waiting({ 'POST /v1/walk/act': [acted(0, 30)] });
  const told = (timeline: unknown) => act(async () => state.needs?.watch.onTold?.(timeline));
  // Before anything is tapped the scene has been told nothing of the player's: nothing is noted.
  await told([{ instruction: 'An opening.', start_time: 0, end_time: 4, status: 'executed' }]);
  await pause(150);
  expect(lastDid(calls)).toBe('~|||sound=none');
  await fireEvent.press(screen.getByTestId('walk-deed-0'));
  await waitFor(() => expect(screen.queryByTestId('walk-chosen')).not.toBeNull());
  await told([
    { instruction: 'An opening.', start_time: 0, end_time: 4, status: 'executed' },
    { instruction: RING, start_time: 12.2, end_time: 16, status: 'pending' },
  ]);
  await waitFor(() => expect(lastDid(calls)).toBe('~|||sound=none,shown=12-16'));
});

test('a timeline is read as the last sentence’s own seconds, and as nothing when it has none', () => {
  expect(shownFrom([{ start_time: 8, end_time: 12 }])).toBe('8-12');
  expect(shownFrom([{ start_time: 0, end_time: 4 }, { start_time: 7.6, end_time: 11.4 }])).toBe('8-11');
  // A sentence the scene took and has named no time for yet.
  expect(shownFrom([{ instruction: 'x', start_time: null, end_time: null }])).toBe('?');
  expect(shownFrom([{ start_time: 4, end_time: 'soon' }])).toBe('?');
  expect(shownFrom([{ start_time: -1, end_time: 3 }])).toBe('?');
  expect(shownFrom([{ start_time: 996, end_time: 1000 }])).toBe('?');
  for (const nothing of [null, undefined, 'told', {}, [], [null], ['x']]) expect(shownFrom(nothing)).toBe('');
});

