/**
 * A directed scene on its page: a moment that waits, the acts its player may tap, and the
 * tap told to the game before the scene is told anything. The vendors' code is stood in
 * for, as in walk-world.test.tsx: nothing here has been seen to play.
 */
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react-native';

import WalkScreen from '@/app/walk';
import * as oyster from '@/lib/oyster';
import * as pageWalk from '@/lib/walk';
import * as projector from '@/lib/projector';
import {
  CAN,
  isBuilt,
  isDirected,
  isWorld,
  keepFrame,
  type Opened,
  markFrom,
  shownFrom,
  soundLabel,
  soundNow,
  tapFrom,
} from '@/lib/walk';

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
    /** Whether a sound track has reached the page, and how many have come so far. */
    sound: boolean;
    nth: number;
    /** What the model answers when asked to pause, and to go on: nothing, or why not. */
    pauses: Promise<string>;
    resumes: string;
    /** Whether this browser can record a clip, and what it hands over when it stops. */
    records: boolean;
    clip: Blob | null;
  } = {
    needs: null,
    left: 0,
    opens: null,
    takes: true,
    sound: false,
    nth: 1,
    pauses: Promise.resolve(''),
    resumes: '',
    records: true,
    clip: null,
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
            soundNth: () => state.nth,
            sound: (on) => void said.push(['sound', on]),
            pause: () => {
              said.push(['pause']);
              return state.pauses;
            },
            resume: async () => {
              said.push(['resume']);
              return state.resumes;
            },
            record: () => {
              said.push(['record']);
              return state.records;
            },
            recorded: async () => state.clip,
            leave: async () => {
              state.left += 1;
            },
          });
      }),
  );
  return { said, state };
}

const QUICK = { beat: 60, tick: 20, settle: 40, keep: 10, rest: 0 };
const pause = (ms: number) => act(() => new Promise<void>((resolve) => setTimeout(resolve, ms)));
const sent = (calls: { url: string; body?: unknown }[], path: string) =>
  calls.filter((c) => c.url.endsWith(path)).map((c) => c.body as Record<string, unknown>);

/**
 * Open a directed scene and bring it to where its picture is open and its moment waits.
 * ``sound``: whether a sound track has reached its page by then.
 */
async function waiting(
  more: Answers = {},
  body: Record<string, unknown> = opened.body,
  sound = false,
  timing: Record<string, number> = QUICK,
) {
  const shown = standIn();
  shown.state.sound = sound;
  const made = game({
    'POST /v1/walk/open': [{ status: 200, body }],
    'POST /v1/walk/enter': [go, go],
    'POST /v1/walk/beat': Array(80).fill(live),
    'POST /v1/walk/leave': [done, done],
    ...more,
  });
  await render(<WalkScreen api={made.api} pass={PASS} wait={async () => undefined} timing={timing} />);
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
  expect(tapFrom(TAP)).toEqual({ ...TAP, story: false, pause: false, clip: false });
  // A clip of the act is recorded only where the game says so, with a plain yes.
  expect(tapFrom({ ...TAP, clip: true })?.clip).toBe(true);
  for (const other of ['yes', 1, null, {}]) expect(tapFrom({ ...TAP, clip: other })?.clip).toBe(false);
  // The model's own pause holds a moment only where the game says so, in its one word.
  expect(tapFrom({ ...TAP, hold: 'pause' })?.pause).toBe(true);
  for (const other of ['words', 'Pause', true, 1, null]) expect(tapFrom({ ...TAP, hold: other })?.pause).toBe(false);
  // A scene that is a story's last decision says so, and nothing else is taken for it.
  expect(tapFrom({ ...TAP, story: true })?.story).toBe(true);
  expect(tapFrom({ ...TAP, story: 'yes' })?.story).toBe(false);
  // Words are trimmed, and a scene that asks nothing still has its acts.
  expect(tapFrom({ deeds: [{ label: ' A ', does: ' x. ' }, { label: 'B', does: 'y.' }], more: 1 })).toEqual({
    asks: '',
    story: false,
    pause: false,
    clip: false,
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
    { instruction: RING, start_time: 12.2, end_time: 16, status: 'PENDING' },
  ]);
  // With them goes the model's own word for how that sentence stands, as it last said.
  await waitFor(() => expect(lastDid(calls)).toBe('~|||sound=none,shown=12-16,mark=pending'));
  await told([
    { instruction: 'An opening.', start_time: 0, end_time: 4, status: 'executed' },
    { instruction: RING, start_time: 12.2, end_time: 16, status: 'EXECUTED' },
  ]);
  await waitFor(() => expect(lastDid(calls)).toBe('~|||sound=none,shown=12-16,mark=executed'));
});

test('the model’s word for a sentence is carried only as a plain word of its own', () => {
  expect(markFrom([{ status: 'EXECUTED' }])).toBe('executed');
  expect(markFrom([{ status: 'executed' }, { status: 'un_known' }])).toBe('un_known');
  for (const odd of ['', 'two words', 'done.', 'a'.repeat(17), '已执行', 7, null, undefined, {}])
    expect(markFrom([{ status: odd }])).toBe('');
  for (const nothing of [null, undefined, 'told', {}, [], [null], ['x']]) expect(markFrom(nothing)).toBe('');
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

test('a new sound track is a new question to the browser: a tap from before it proves nothing', async () => {
  const { state } = await waiting({}, opened.body, true);
  await waitFor(() => expect(screen.queryByText('Tap for sound')).not.toBeNull());
  await fireEvent.press(screen.getByTestId('walk-sound'));
  expect(screen.getByText('Sound on')).toBeTruthy();
  // The scene drops its connection and makes another, as a paused one does when it goes on.
  state.nth = 2;
  await waitFor(() => expect(screen.queryByText('Tap for sound')).not.toBeNull());
  await fireEvent.press(screen.getByTestId('walk-sound'));
  expect(screen.getByText('Sound on')).toBeTruthy();
});

// -- a moment held by the model's own pause -----------------------------------------------------------

const held = { ...opened.body, tap: { ...TAP, hold: 'pause' } };
const SLOW = { ...QUICK, settle: 150 }; // room to say what the model will answer before it is asked

test('as the game ships a moment is held by its words: the model is never asked to pause', async () => {
  const { said } = await waiting({ 'POST /v1/walk/act': [acted(0)] });
  await pause(150);
  expect(said).toEqual([]);
  await fireEvent.press(screen.getByTestId('walk-deed-0'));
  await waitFor(() => expect(said).toEqual([['direct', RING]]));
  await pause(80);
  expect(said).toEqual([['direct', RING]]); // and there is nothing to let go on
});

test('a moment set to be held by the pause asks for it once, when its opening shot has settled', async () => {
  const { said, calls } = await waiting({}, held, false, SLOW);
  await pause(60);
  expect(said).toEqual([]); // not the instant the picture opens: the opening shot is seen first
  await waitFor(() => expect(said).toEqual([['pause']]));
  await waitFor(() => expect(lastDid(calls)).toBe('~|||sound=none,held=pause'));
  await pause(200);
  expect(said).toEqual([['pause']]);
});

test('a tap on a paused moment lets the scene go on, and tells it its sentence once it is running', async () => {
  const { said, calls } = await waiting({ 'POST /v1/walk/act': [acted(1)] }, held);
  await waitFor(() => expect(lastDid(calls)).toBe('~|||sound=none,held=pause'));
  await fireEvent.press(screen.getByTestId('walk-deed-1'));
  await waitFor(() => expect(said).toEqual([['pause'], ['resume'], ['direct', LEAVE]]));
  expect(screen.getByTestId('walk-chosen').props.children).toBe('Leave it silent');
  expect(sent(calls, '/v1/walk/act')).toEqual([{ token: 'page-token', deed: 1 }]);
});

test('a pause that has only just held is given its rest before the scene is asked to go on', async () => {
  const RESTED = { ...QUICK, rest: 400 };
  const { said, calls } = await waiting({ 'POST /v1/walk/act': [acted(0)] }, held, false, RESTED);
  await waitFor(() => expect(lastDid(calls)).toBe('~|||sound=none,held=pause'));
  await fireEvent.press(screen.getByTestId('walk-deed-0'));
  // The game has the choice at once. The scene is left alone until the rest is over.
  await waitFor(() => expect(sent(calls, '/v1/walk/act')).toHaveLength(1));
  await pause(150);
  expect(said).toEqual([['pause']]);
  await waitFor(() => expect(said).toEqual([['pause'], ['resume'], ['direct', RING]]), { timeout: 2000 });
  await screen.unmount();
  // One that held long before the tap goes on at once.
  const later = await waiting({ 'POST /v1/walk/act': [acted(0)] }, held, false, RESTED);
  await waitFor(() => expect(lastDid(later.calls)).toBe('~|||sound=none,held=pause'));
  await pause(450);
  await fireEvent.press(screen.getByTestId('walk-deed-0'));
  await pause(150);
  expect(later.said).toEqual([['pause'], ['resume'], ['direct', RING]]);
});

test('a tap that comes before the pause is asked for needs none: the scene simply goes on', async () => {
  const { said, calls } = await waiting({ 'POST /v1/walk/act': [acted(0)] }, held, false, SLOW);
  await fireEvent.press(screen.getByTestId('walk-deed-0'));
  await waitFor(() => expect(said).toEqual([['direct', RING]]));
  await pause(300);
  expect(said).toEqual([['direct', RING]]);
  expect(lastDid(calls)).toBe('~|||sound=none'); // and nothing is said of a pause there never was
});

test('a tap while the pause is on its way is the game’s at once, and the scene’s once it has stopped and gone on', async () => {
  let stopped: (refused: string) => void = () => undefined;
  const { said, calls, state } = await waiting({ 'POST /v1/walk/act': [acted(0)] }, held, false, SLOW);
  state.pauses = new Promise((resolve) => {
    stopped = resolve;
  });
  await waitFor(() => expect(said).toEqual([['pause']]));
  await fireEvent.press(screen.getByTestId('walk-deed-0'));
  await waitFor(() => expect(sent(calls, '/v1/walk/act')).toEqual([{ token: 'page-token', deed: 0 }]));
  await pause(80);
  expect(said).toEqual([['pause']]); // a scene still stopping is not told to go on, nor anything else
  await act(async () => stopped(''));
  await waitFor(() => expect(said).toEqual([['pause'], ['resume'], ['direct', RING]]));
});

test('a model that will not pause leaves the moment to its words, and the game is told', async () => {
  const { said, calls, state } = await waiting({ 'POST /v1/walk/act': [acted(0)] }, held, false, SLOW);
  state.pauses = Promise.resolve('PAUSE_UNAVAILABLE');
  await waitFor(() => expect(lastDid(calls)).toBe('~|||sound=none,held=no'));
  await fireEvent.press(screen.getByTestId('walk-deed-0'));
  await waitFor(() => expect(said).toEqual([['pause'], ['direct', RING]]));
  await pause(80);
  expect(said).toEqual([['pause'], ['direct', RING]]); // nothing was paused, so nothing is let go on
  expect(screen.getByTestId('walk-chosen').props.children).toBe('Ring the bell');
});

test('a paused scene that will not go on says the act could not be shown, and the choice still stands', async () => {
  const { said, calls, state } = await waiting({ 'POST /v1/walk/act': [acted(0)] }, held, false, SLOW);
  state.resumes = 'RESUME_TIMEOUT';
  await waitFor(() => expect(lastDid(calls)).toBe('~|||sound=none,held=pause'));
  await fireEvent.press(screen.getByTestId('walk-deed-0'));
  await waitFor(() =>
    expect(screen.getByTestId('walk-chosen').props.children).toBe('Ring the bell. The scene could not show it.'),
  );
  expect(said).toEqual([['pause'], ['resume']]); // and a scene that is not running is told nothing
  await waitFor(() => expect(lastDid(calls)).toBe('~||RESUME_TIMEOUT=1|sound=none,held=stuck'));
  expect(sent(calls, '/v1/walk/act')).toEqual([{ token: 'page-token', deed: 0 }]);
});

test('the picture is kept from the asking until the scene goes on, and no longer', async () => {
  const keeps = jest.spyOn(pageWalk, 'keepFrame');
  try {
    const { said, calls } = await waiting({ 'POST /v1/walk/act': [acted(0)] }, held, false, SLOW);
    expect(keeps).not.toHaveBeenCalled(); // nothing is kept of a scene that is simply playing
    await waitFor(() => expect(lastDid(calls)).toBe('~|||sound=none,held=pause'));
    await waitFor(() => expect(keeps.mock.calls.length).toBeGreaterThan(3)); // and it goes on being kept while paused
    await fireEvent.press(screen.getByTestId('walk-deed-0'));
    await waitFor(() => expect(said).toEqual([['pause'], ['resume'], ['direct', RING]]));
    await pause(40);
    const kept = keeps.mock.calls.length;
    await pause(120);
    expect(keeps.mock.calls.length).toBe(kept);
  } finally {
    keeps.mockRestore();
  }
});

test('a model that will not pause has nothing kept of its picture, and one that will not go on keeps it', async () => {
  const keeps = jest.spyOn(pageWalk, 'keepFrame');
  try {
    const refused = await waiting({}, held, false, SLOW);
    refused.state.pauses = Promise.resolve('PAUSE_UNAVAILABLE');
    await waitFor(() => expect(lastDid(refused.calls)).toBe('~|||sound=none,held=no'));
    await pause(40);
    const kept = keeps.mock.calls.length;
    await pause(120);
    expect(keeps.mock.calls.length).toBe(kept);
    await screen.unmount();
    keeps.mockClear();
    // A scene that paused and will not go on: its last picture is all there is to show.
    const stuck = await waiting({ 'POST /v1/walk/act': [acted(0)] }, held);
    stuck.state.resumes = 'RESUME_TIMEOUT';
    await waitFor(() => expect(lastDid(stuck.calls)).toBe('~|||sound=none,held=pause'));
    await fireEvent.press(screen.getByTestId('walk-deed-0'));
    await waitFor(() => expect(lastDid(stuck.calls)).toBe('~||RESUME_TIMEOUT=1|sound=none,held=stuck'));
    const then = keeps.mock.calls.length;
    await waitFor(() => expect(keeps.mock.calls.length).toBeGreaterThan(then + 2));
    // Until the page is left.
    await fireEvent.press(screen.getByTestId('walk-leave'));
    await waitFor(() => expect(screen.queryByTestId('walk-status')).not.toBeNull());
    await pause(40);
    const last = keeps.mock.calls.length;
    await pause(120);
    expect(keeps.mock.calls.length).toBe(last);
  } finally {
    keeps.mockRestore();
  }
});

test('the name the vendor gives a scene’s place is handed on to the game, and as the page leaves', async () => {
  const { calls, state } = await waiting();
  await pause(150);
  expect(sent(calls, '/v1/walk/beat').some((beat) => 'place' in beat)).toBe(false); // none heard, none said
  await act(async () => state.needs?.watch.onPlace?.('wld_a-kept-place-0001'));
  await waitFor(() => expect(sent(calls, '/v1/walk/beat').at(-1)).toMatchObject({ place: 'wld_a-kept-place-0001' }));
  await fireEvent.press(screen.getByTestId('walk-leave'));
  await waitFor(() => expect(sent(calls, '/v1/walk/leave').length).toBeGreaterThan(0));
  expect(sent(calls, '/v1/walk/leave')[0]).toMatchObject({ place: 'wld_a-kept-place-0001' });
});

test('a page that is left before the pause is asked for never asks', async () => {
  const { said } = await waiting({}, held, false, SLOW);
  await fireEvent.press(screen.getByTestId('walk-leave'));
  await waitFor(() => expect(screen.queryByTestId('walk-status')).not.toBeNull());
  await pause(300);
  expect(said).toEqual([]);
});

test('a frame is kept on a canvas of the picture’s own size, and only when there is a picture', () => {
  const drawn: unknown[][] = [];
  const sized: string[] = [];
  const size = { width: 300, height: 150 };
  const canvas = {
    get width() {
      return size.width;
    },
    set width(wide: number) {
      sized.push(`width=${wide}`);
      size.width = wide;
    },
    get height() {
      return size.height;
    },
    set height(high: number) {
      sized.push(`height=${high}`);
      size.height = high;
    },
    getContext: () => ({ drawImage: (...given: unknown[]) => void drawn.push(given) }),
  };
  const video = { videoWidth: 1280, videoHeight: 720 };
  expect(keepFrame(video, canvas)).toBe(true);
  expect(sized).toEqual(['width=1280', 'height=720']);
  expect(drawn).toEqual([[video, 0, 0]]);
  // Kept again, the canvas is not sized again: sizing one wipes it.
  expect(keepFrame(video, canvas)).toBe(true);
  expect(sized).toHaveLength(2);
  expect(drawn).toHaveLength(2);
  // No picture, a black speck where one should be, or nothing to keep it on: nothing is
  // drawn, and what was kept stays.
  expect(keepFrame({ videoWidth: 2, videoHeight: 2 }, canvas)).toBe(false);
  expect(keepFrame({}, canvas)).toBe(false);
  expect(keepFrame(null, canvas)).toBe(false);
  expect(keepFrame(video, null)).toBe(false);
  expect(keepFrame(video, { ...size, getContext: () => null })).toBe(false);
  const fails = () => {
    throw new Error('a canvas that cannot be drawn on');
  };
  expect(keepFrame(video, { ...size, getContext: fails })).toBe(false);
  expect(keepFrame(video, { ...size, getContext: () => ({ drawImage: fails }) })).toBe(false);
  expect(drawn).toHaveLength(2);
  expect(sized).toHaveLength(2);
});

// -- a clip of the act, recorded where it played ------------------------------------------------------

const kept = { ...opened.body, tap: { ...TAP, clip: true } };
const FILM = new Blob(['a recording'], { type: 'video/mp4' });
const clipKept = { status: 200, body: { kept: true } };
const clipUnsent = { status: 200, body: { kept: false } };
const handed = (calls: { url: string; file?: unknown; kind?: string; auth: string }[]) =>
  calls.filter((call) => call.url.endsWith('/v1/walk/clip'));

/** Tap the first act of a scene that keeps a clip, and let the scene run to its end. */
async function actedOut(
  clip: Blob | null,
  answer: { status: number; body: unknown } = clipKept,
  body: Record<string, unknown> = kept,
) {
  const shown = await waiting({ 'POST /v1/walk/act': [acted(0, 0)], 'POST /v1/walk/clip': [answer] }, body);
  shown.state.clip = clip;
  await fireEvent.press(screen.getByTestId('walk-deed-0'));
  await waitFor(() => expect(screen.queryByTestId('walk-status')).not.toBeNull(), { timeout: 3000 });
  return shown;
}

test('where a clip is kept the act is recorded from when it is shown, and handed over as the scene ends', async () => {
  const { said, calls } = await actedOut(FILM);
  expect(said).toEqual([['direct', RING], ['record']]); // recorded once the scene has been told
  await waitFor(() => expect(handed(calls)).toHaveLength(1));
  // The file itself, as a video, by the page's own token: after the game was told the scene is over.
  expect(handed(calls)[0]).toMatchObject({ file: FILM, kind: 'video/mp4', auth: 'Bearer page-token' });
  const order = calls.map((call) => call.url.replace('http://game/v1/walk/', ''));
  expect(order.indexOf('clip')).toBeGreaterThan(order.indexOf('leave'));
  await waitFor(() => expect(screen.queryByText('A clip of it is in your chat.')).not.toBeNull());
  expect(screen.getByTestId('walk-status').props.children).toBe('You chose: Ring the bell. You can close this page.');
});

test('while the clip is being handed over the page says so, and asks to be kept open', async () => {
  let answer: (said: boolean) => void = () => undefined;
  const shown = await waiting({ 'POST /v1/walk/act': [acted(0, 0)] }, kept);
  shown.state.clip = FILM;
  const handing = jest.spyOn(shown.api, 'walkClip').mockImplementation(
    () => new Promise((resolve) => {
      answer = resolve;
    }),
  );
  await fireEvent.press(screen.getByTestId('walk-deed-0'));
  await waitFor(() => expect(handing).toHaveBeenCalledWith('page-token', FILM), { timeout: 3000 });
  expect(screen.getByTestId('walk-clip').props.children).toBe(
    'A clip of it is on its way to your chat. Keep this page open a moment.',
  );
  // A page that asks to be kept open does not say, in the line above, that it can be closed.
  expect(screen.getByTestId('walk-status').props.children).toBe('You chose: Ring the bell.');
  await act(async () => answer(true));
  expect(screen.getByTestId('walk-clip').props.children).toBe('A clip of it is in your chat.');
  expect(screen.getByTestId('walk-status').props.children).toBe('You chose: Ring the bell. You can close this page.');
});

test('a clip the game could not send on is not said to be anywhere', async () => {
  const { calls } = await actedOut(FILM, clipUnsent);
  await waitFor(() => expect(handed(calls)).toHaveLength(1));
  await pause(60);
  expect(screen.queryByTestId('walk-clip')).toBeNull();
  // Nor one the game never answered for.
  await screen.unmount();
  const lost = await actedOut(FILM, { status: 500, body: {} });
  await waitFor(() => expect(handed(lost.calls)).toHaveLength(1));
  await pause(60);
  expect(screen.queryByTestId('walk-clip')).toBeNull();
  // Nor one handed to a game that could not be reached.
  await screen.unmount();
  const away = await waiting({ 'POST /v1/walk/act': [acted(0, 0)] }, kept);
  away.state.clip = FILM;
  await fireEvent.press(screen.getByTestId('walk-deed-0'));
  await waitFor(() => expect(handed(away.calls)).toHaveLength(1), { timeout: 3000 });
  await pause(60);
  expect(screen.queryByTestId('walk-clip')).toBeNull();
});

test('a browser that recorded nothing hands nothing over, and nothing is said of a clip', async () => {
  const { said, calls } = await actedOut(null);
  expect(said).toEqual([['direct', RING], ['record']]);
  await pause(100);
  expect(handed(calls)).toEqual([]);
  expect(screen.queryByTestId('walk-clip')).toBeNull();
});

test('where no clip is kept nothing is recorded, and an act the scene could not show is not recorded either', async () => {
  const plain = await actedOut(FILM, clipKept, opened.body);
  expect(plain.said).toEqual([['direct', RING]]);
  await screen.unmount();
  // The scene would not take the sentence: there is no act being shown to record.
  const refusing = await waiting({ 'POST /v1/walk/act': [acted(0, 30)] }, kept);
  refusing.state.takes = false;
  await fireEvent.press(screen.getByTestId('walk-deed-0'));
  await waitFor(() =>
    expect(screen.getByTestId('walk-chosen').props.children).toBe('Ring the bell. The scene could not show it.'),
  );
  expect(refusing.said).toEqual([['direct', RING]]);
});

test('in a scene held by the pause the recording begins once the scene has gone on', async () => {
  const both = { ...opened.body, tap: { ...TAP, hold: 'pause', clip: true } };
  const { said, calls } = await waiting({ 'POST /v1/walk/act': [acted(0, 30)] }, both);
  await waitFor(() => expect(lastDid(calls)).toBe('~|||sound=none,held=pause'));
  await fireEvent.press(screen.getByTestId('walk-deed-0'));
  await waitFor(() => expect(said).toEqual([['pause'], ['resume'], ['direct', RING], ['record']]));
});

