import { act, fireEvent, render, screen, waitFor } from '@testing-library/react-native';

import WalkScreen from '@/app/walk';
import * as oyster from '@/lib/oyster';
import * as projector from '@/lib/projector';
import {
  aimFrom,
  asSentence,
  BUILT_BY_PAGE,
  CAN,
  gazeFrom,
  gazeOfKeys,
  isWorld,
  keyOf,
  stoppedAt,
  verbLabel,
  verbsFrom,
  wayFrom,
  wayOfKeys,
  whyAfter,
} from '@/lib/walk';

import { game } from './support';

// The vendors' own code runs only in a browser. Here it is stood in for: what the page
// asks of it, and what the page does with what it says, are what is tested.
jest.mock('@/lib/oyster', () => ({ CAN_TRAVEL: true, travel: jest.fn() }));
jest.mock('@/lib/projector', () => ({ CAN_PROJECT: true, project: jest.fn() }));
jest.mock('@/lib/session', () => ({ API_URL: 'http://game' }));

const world = oyster as jest.Mocked<typeof oyster>;
const first = projector as jest.Mocked<typeof projector>;

const PROMPT =
  'Soft painted illustration. Third-person over-the-shoulder view, a slight bell-ringer in a long grey coat stands in a timber bell tower.';
const PASS = 'p'.repeat(32);
const opened = {
  status: 200,
  body: {
    token: 'page-token',
    title: 'The Silent Bell',
    seconds: 60,
    model: 'reactor/happy-oyster-adventure',
    kind: 'world',
    scene: { prompt: PROMPT, perspective: 'third_person' },
  },
};
const go = {
  status: 200,
  body: { status: 'go', kind: 'world', jwt: 'jwt.for.one.scene', session: 'sess-1', model: 'reactor/happy-oyster-adventure', seconds: 60, left: 210 },
};
const live = { status: 200, body: { status: 'live', left: 60 } };
const done = { status: 200, body: { ok: true } };

type Needs = Parameters<typeof oyster.travel>[0];

/**
 * The stand-in world: what the page asked of it, and a way to speak back as the vendor
 * would. ``opens`` settles the page's wait for the world's picture to be opened.
 */
function standIn() {
  const said: unknown[][] = [];
  const state: { needs: Needs | null; left: number; opens: (() => void) | null; fails: ((why: unknown) => void) | null } = {
    needs: null,
    left: 0,
    opens: null,
    fails: null,
  };
  world.travel.mockImplementation(
    (needs) =>
      new Promise((resolve, reject) => {
        state.needs = needs;
        state.fails = reject;
        state.opens = () =>
          resolve({
            steer: (way, gaze) => void said.push(['steer', way, gaze]),
            hold: (action) => void said.push(['hold', action]),
            act: (verb) => void said.push(['act', verb]),
            rest: () => void said.push(['rest']),
            leave: async () => {
              state.left += 1;
            },
          });
      }),
  );
  return { said, state };
}

/** The page's own pace, quickened: nothing here waits on a real clock for long. */
const QUICK = { beat: 60, tick: 20 };
const pause = (ms: number) => act(() => new Promise<void>((resolve) => setTimeout(resolve, ms)));

async function open(answers: Record<string, { status: number; body: unknown }[]>) {
  const made = game(answers);
  await render(<WalkScreen api={made.api} pass={PASS} wait={async () => undefined} timing={QUICK} />);
  return made;
}

/** Open a world and bring it to where its page has joined and its world is being built. */
async function building(more: Record<string, { status: number; body: unknown }[]> = {}) {
  const shown = standIn();
  const made = await open({
    'POST /v1/walk/open': [opened],
    'POST /v1/walk/enter': [go, go],
    'POST /v1/walk/beat': Array(80).fill(live),
    'POST /v1/walk/leave': [done, done],
    ...more,
  });
  await waitFor(() => expect(world.travel).toHaveBeenCalled());
  await act(async () => {
    shown.state.needs?.watch.onStep('ready');
    shown.state.needs?.watch.onStep('building');
  });
  return { ...shown, ...made };
}

/** And on to the moment its picture is open and the minute begins. */
async function playing(more: Record<string, { status: number; body: unknown }[]> = {}) {
  const shown = await building(more);
  await act(async () => {
    shown.state.needs?.watch.onStep('built');
    shown.state.needs?.watch.onStep('started');
    shown.state.opens?.();
  });
  await screen.findByTestId('walk-left');
  return shown;
}

const sent = (calls: { url: string; body?: unknown }[], path: string) =>
  calls.filter((c) => c.url.endsWith(path)).map((c) => c.body as Record<string, unknown>);

beforeEach(() => {
  jest.clearAllMocks();
});

// -- the page ------------------------------------------------------------------------------------

test('a world is joined with the scene the game started, and never by the first kind of page', async () => {
  const { state, calls } = await building();
  expect(first.project).not.toHaveBeenCalled();
  // It says which kinds of scene it can show, and joins with what it was handed.
  expect(sent(calls, '/v1/walk/enter')[0]).toEqual({ token: 'page-token', can: ['keys', 'world'] });
  expect(state.needs?.go).toEqual({ jwt: 'jwt.for.one.scene', session: 'sess-1', standin: false });
  expect(state.needs?.words).toEqual({ prompt: PROMPT, perspective: 'third_person' });
  // While its world is built it says so, and no clock runs.
  expect(screen.getByLabelText('Building your world')).toBeTruthy();
  expect(screen.getByTestId('walk-status').props.children).toContain('about half a minute');
  expect(screen.queryByTestId('walk-left')).toBeNull();
  await pause(150);
  const beats = sent(calls, '/v1/walk/beat');
  expect(beats.length).toBeGreaterThan(0);
  expect(beats.every((beat) => beat.live === false && beat.at === 'building')).toBe(true);
});

test('its minute begins when its picture is open, and the game is told at once', async () => {
  const { calls } = await playing();
  expect(screen.getByTestId('walk-left').props.children).toBe('1:00');
  const told = sent(calls, '/v1/walk/beat').find((beat) => beat.live === true);
  expect(told).toEqual({ token: 'page-token', live: true, at: 'picture' });
  expect(screen.getByTestId('walk-stick-up')).toBeTruthy();
  expect(screen.getByTestId('look-stick-left')).toBeTruthy();
  expect(screen.getByTestId('walk-jump')).toBeTruthy();
});

test('one thumb walks and the other looks, together, and each lets go by itself', async () => {
  const { said } = await playing();
  await fireEvent(screen.getByTestId('walk-stick-up'), 'pressIn');
  await fireEvent(screen.getByTestId('look-stick-left'), 'pressIn');
  await fireEvent(screen.getByTestId('walk-stick-up'), 'pressOut');
  await fireEvent(screen.getByTestId('look-stick-left'), 'pressOut');
  expect(said).toEqual([
    ['steer', 'Front', 'None'],
    ['steer', 'Front', 'Mouse_Left'],
    ['steer', 'None', 'Mouse_Left'],
    ['steer', 'None', 'None'],
  ]);
});

test('jumping and sprinting are held, and a world offers only the actions it says it has', async () => {
  const { said, state } = await playing();
  expect(screen.queryByTestId('walk-verb-open_close_door')).toBeNull();
  await act(async () => {
    state.needs?.watch.onVerbs(['dash', 'jump', 'open_close_door', 'dash', 'rm -rf /', 7]);
  });
  // Jumping has a button of its own; an action said twice is offered once; and a word
  // that is not an action's is not shown at all.
  expect(screen.getByLabelText('Door')).toBeTruthy();
  expect(screen.getByLabelText('Dash')).toBeTruthy();
  expect(screen.queryByTestId('walk-verb-jump')).toBeNull();
  expect(screen.queryByTestId('walk-verb-rm -rf /')).toBeNull();
  await fireEvent(screen.getByTestId('walk-jump'), 'pressIn');
  await fireEvent(screen.getByTestId('walk-jump'), 'pressOut');
  await fireEvent(screen.getByTestId('walk-sprint'), 'pressIn');
  await fireEvent(screen.getByTestId('walk-sprint'), 'pressOut');
  await fireEvent(screen.getByTestId('walk-verb-open_close_door'), 'pressIn');
  expect(said).toEqual([['hold', 'Jump'], ['hold', ''], ['hold', 'Sprint'], ['hold', ''], ['act', 'open_close_door']]);
});

test('a world with one thing to do says what it is, before it opens and while it is walked in', async () => {
  // The owner stepped into a scene and "could look and move around, but nothing happened
  // and there was no reason to stay". The game now hands the page the one thing to do.
  const aim = { line: 'Walk up to the bell tower and ring the bell.', label: 'Ring the bell' };
  const withAim = { status: 200, body: { ...opened.body, aim } };
  const shown = await building({ 'POST /v1/walk/open': [withAim] });
  expect(screen.getByTestId('walk-aim-soon').props.children.join('')).toBe(`When it opens: ${aim.line}`);
  await act(async () => {
    shown.state.needs?.watch.onStep('built');
  });
  expect(screen.getByTestId('walk-aim-soon')).toBeTruthy(); // still said while its picture is on the way
  await act(async () => {
    shown.state.needs?.watch.onStep('started');
    shown.state.opens?.();
  });
  await screen.findByTestId('walk-left');
  expect(screen.getByTestId('walk-aim').props.children).toBe(aim.line);
  expect(screen.queryByTestId('walk-aim-soon')).toBeNull();
  // The model's word for setting a hand to something is "attack". Its button reads what
  // the thing is, and asks the world for what the world itself named.
  await act(async () => {
    shown.state.needs?.watch.onVerbs(['attack', 'open_close_door']);
  });
  expect(screen.getByLabelText('Ring the bell')).toBeTruthy();
  expect(screen.queryByLabelText('Attack')).toBeNull();
  expect(screen.getByLabelText('Door')).toBeTruthy();
  await fireEvent(screen.getByTestId('walk-verb-attack'), 'pressIn');
  expect(shown.said).toEqual([['act', 'attack']]);
});

test('a world with nothing to do is the place it always was', async () => {
  const { state } = await playing();
  expect(screen.queryByTestId('walk-aim')).toBeNull();
  await act(async () => {
    state.needs?.watch.onVerbs(['attack']);
  });
  expect(screen.getByLabelText('Attack')).toBeTruthy();
  // What the game said there is to do is shown only in the shape the page knows.
  expect(aimFrom({ line: 'Ring it.', label: 'Ring the bell' })).toEqual({ line: 'Ring it.', label: 'Ring the bell' });
  expect(aimFrom({ line: '  Ring it. ', label: ' Ring ' })).toEqual({ line: 'Ring it.', label: 'Ring' });
  for (const poor of [null, undefined, 'ring', 7, {}, { line: 'Ring it.' }, { label: 'Ring' }, { line: '', label: 'Ring' },
    { line: 7, label: 'Ring' }, { line: 'x'.repeat(121), label: 'Ring' }, { line: 'Ring it.', label: 'x'.repeat(33) }]) {
    expect(aimFrom(poor)).toBeNull();
  }
  expect(verbLabel('attack')).toBe('Attack');
  expect(verbLabel('Attack', { line: 'Ring it.', label: 'Ring the bell' })).toBe('Ring the bell');
  expect(verbLabel('open_close_door', { line: 'Ring it.', label: 'Ring the bell' })).toBe('Door');
});

test('its time runs out by the game\'s clock, and the page lets go and says so', async () => {
  const { state, calls } = await playing({ 'POST /v1/walk/beat': [{ status: 200, body: { status: 'live', left: 0 } }] });
  await waitFor(() => expect(screen.getByText('You are back')).toBeTruthy());
  expect(state.left).toBe(1);
  expect(sent(calls, '/v1/walk/leave')).toEqual([{ token: 'page-token', at: 'picture' }]);
});

test('leaving early ends it at once', async () => {
  const { state, calls } = await playing();
  await fireEvent.press(screen.getByTestId('walk-leave'));
  await waitFor(() => expect(screen.getByText('You are back')).toBeTruthy());
  expect(state.left).toBe(1);
  expect(sent(calls, '/v1/walk/leave').length).toBe(1);
});

test('a world that cannot be built says how far it got, and may be tried again', async () => {
  const { state, calls } = await building();
  await act(async () => {
    state.needs?.watch.onTrouble('403005');
    state.fails?.(Object.assign(new Error('the picture was refused'), { code: '403005' }));
  });
  await waitFor(() => expect(screen.getByText('The scene is not open')).toBeTruthy());
  expect(screen.getByTestId('walk-status').props.children).toBe('The scene did not start. Nothing was taken for it.');
  expect(screen.getByTestId('walk-where').props.children).toBe(
    'This page joined the scene, and its world was still being built when it stopped. Code: 403005.',
  );
  // The game is told where it stopped, so that it can be placed afterwards.
  expect(sent(calls, '/v1/walk/leave')).toEqual([{ token: 'page-token', at: 'building', why: '403005' }]);
  // Trying again asks the game for the scene afresh.
  await fireEvent.press(screen.getByTestId('walk-again'));
  await waitFor(() => expect(sent(calls, '/v1/walk/enter').length).toBe(2));
});

test('a page that had to build the world itself says so, and a later trouble does not hide it', async () => {
  const { state, calls } = await building();
  await act(async () => {
    state.needs?.watch.onTrouble('built_by_page');
  });
  await waitFor(() =>
    expect(sent(calls, '/v1/walk/beat').some((beat) => beat.why === 'built_by_page')).toBe(true),
  );
  await act(async () => {
    state.fails?.(Object.assign(new Error('the picture was refused'), { code: '403005' }));
  });
  await waitFor(() => expect(screen.getByText('The scene is not open')).toBeTruthy());
  expect(sent(calls, '/v1/walk/leave')).toEqual([
    { token: 'page-token', at: 'building', why: 'built_by_page:403005' },
  ]);
  // The words that keep it are plain arithmetic: the newest trouble, with that in front.
  expect(whyAfter('', 'TRANSPORT_ERROR')).toBe('TRANSPORT_ERROR');
  expect(whyAfter('TRANSPORT_ERROR', '')).toBe('TRANSPORT_ERROR');
  expect(whyAfter('TRANSPORT_ERROR', 'WORLD_NOT_READY')).toBe('WORLD_NOT_READY');
  expect(whyAfter('TRANSPORT_ERROR', BUILT_BY_PAGE)).toBe('built_by_page');
  expect(whyAfter('built_by_page', BUILT_BY_PAGE)).toBe('built_by_page');
  expect(whyAfter('built_by_page:403005', 403001)).toBe('built_by_page:403001');
  // Nothing a vendor makes up is passed on: a code is short, and has no spaces in it.
  expect(whyAfter('built_by_page', 'a sentence with an address in it')).toBe('built_by_page');
  expect(whyAfter('built_by_page', 'X'.repeat(40))).toHaveLength(40);
});

test('a scene the game ended before it began is said to have cost nothing', async () => {
  await building({ 'POST /v1/walk/beat': [{ status: 200, body: { status: 'ready', left: 0 } }] });
  await waitFor(() => expect(screen.getByText('The scene is not open')).toBeTruthy());
  expect(screen.getByTestId('walk-status').props.children).toBe('The scene did not start. Nothing was taken for it.');
  expect(screen.getByTestId('walk-again')).toBeTruthy();
});

test('a page from before the game was brought up to date is told so in the game\'s own words', async () => {
  standIn();
  await open({
    'POST /v1/walk/open': [opened],
    'POST /v1/walk/enter': [
      { status: 409, body: { error: 'old_page', message: 'this page is from before the game was last brought up to date. Close it, and open your scene again from the game' } },
    ],
    'POST /v1/walk/leave': [done],
  });
  await waitFor(() => expect(screen.getByText('The scene is not open')).toBeTruthy());
  expect(screen.getByTestId('walk-status').props.children).toBe(
    'This page is from before the game was last brought up to date. Close it, and open your scene again from the game.',
  );
  expect(world.travel).not.toHaveBeenCalled();
  expect(screen.queryByTestId('walk-again')).toBeNull(); // the game's own word is final
});

test('while every place is taken it waits in line, and nothing is joined', async () => {
  const shown = standIn();
  const made = game({
    'POST /v1/walk/open': [opened],
    'POST /v1/walk/enter': [{ status: 200, body: { status: 'wait', ahead: 2, again_in: 1 } }, go],
    'POST /v1/walk/beat': Array(20).fill(live),
    'POST /v1/walk/leave': [done],
  });
  let moveOn: () => void = () => undefined;
  const wait = () => new Promise<void>((resolve) => (moveOn = resolve));
  await render(<WalkScreen api={made.api} pass={PASS} wait={wait} timing={QUICK} />);
  await waitFor(() => expect(screen.getByText('2 ahead of you')).toBeTruthy());
  expect(world.travel).not.toHaveBeenCalled();
  await act(async () => moveOn());
  await waitFor(() => expect(world.travel).toHaveBeenCalled());
  expect(shown.state.needs?.go.session).toBe('sess-1');
});

// -- its plain parts -------------------------------------------------------------------------------

test('a thumb on a stick means one of eight directions, and nothing near the middle', () => {
  expect(wayFrom(0, 0)).toBe('None');
  expect(wayFrom(5, -5)).toBe('None'); // within the dead middle
  expect(wayFrom(0, -40)).toBe('Front'); // up the screen is forward
  expect(wayFrom(0, 40)).toBe('Back');
  expect(wayFrom(-40, 0)).toBe('Left');
  expect(wayFrom(40, 0)).toBe('Right');
  expect(wayFrom(30, -30)).toBe('Front_Right');
  expect(wayFrom(-30, -30)).toBe('Front_Left');
  expect(wayFrom(-30, 30)).toBe('Back_Left');
  expect(wayFrom(30, 30)).toBe('Back_Right');
  expect(wayFrom(40, -10)).toBe('Right'); // nearer to the right than to the diagonal
  expect(gazeFrom(0, -40)).toBe('Mouse_Up');
  expect(gazeFrom(-30, 30)).toBe('Mouse_Down_Left');
  expect(gazeFrom(3, 3)).toBe('None');
});

test('keys held together mean what the vendor\'s own example takes them to mean', () => {
  expect(wayOfKeys([])).toBe('None');
  expect(wayOfKeys(['w'])).toBe('Front');
  expect(wayOfKeys(['w', 'a'])).toBe('Front_Left');
  expect(wayOfKeys(['a', 'w'])).toBe('Front_Left');
  expect(wayOfKeys(['w', 's'])).toBe('Back'); // opposite keys: the one pressed last
  expect(wayOfKeys(['w', 's', 'd'])).toBe('Back_Right');
  expect(gazeOfKeys(['arrowup', 'arrowright'])).toBe('Mouse_Up_Right');
  expect(gazeOfKeys(['arrowleft'])).toBe('Mouse_Left');
  expect(keyOf('W')).toBe('w');
  expect(keyOf('ArrowUp')).toBe('arrowup');
  expect(keyOf(' ')).toBe('space');
  expect(keyOf('Shift')).toBe('shift');
  expect(keyOf('q')).toBe('');
});

test('a world\'s own words for its actions become plain labels', () => {
  expect(verbLabel('open_close_door')).toBe('Door');
  expect(verbLabel('ride_horse')).toBe('Horse');
  expect(verbLabel('take_cover')).toBe('Take cover');
  expect(verbLabel('dash')).toBe('Dash');
  expect(verbLabel('swing_lantern')).toBe('Swing lantern'); // one the page was never told of
  expect(verbsFrom(['attack', 'crouch', 'Jump', 'sprint', 'attack'])).toEqual(['attack', 'crouch']);
  expect(verbsFrom(['a', 'b1', '', '<b>', 'x'.repeat(40)])).toEqual([]);
  expect(verbsFrom('dash')).toEqual([]);
  expect(verbsFrom(['one_a', 'two_b', 'three_c', 'four_d', 'five_e', 'six_f'])).toHaveLength(5);
});

test('the page knows which kind a scene is, and says where a world stopped', () => {
  expect(CAN).toEqual(['keys', 'world']);
  expect(isWorld(opened.body as never)).toBe(true);
  expect(isWorld({ token: 't', title: '', seconds: 90, model: 'm', scene: {} } as never)).toBe(false);
  expect(stoppedAt('built', '')).toBe('The world was built, and its picture was never opened.');
  expect(stoppedAt('building', 'BUILD_FAILED')).toBe(
    'This page joined the scene, and its world was still being built when it stopped. Code: BUILD_FAILED.',
  );
  expect(asSentence('scenes are not open just now', 'x')).toBe('Scenes are not open just now.');
  expect(asSentence('  ', 'Nothing was said.')).toBe('Nothing was said.');
});
