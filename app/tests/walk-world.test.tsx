import { act, fireEvent, render, screen, waitFor } from '@testing-library/react-native';

import WalkScreen from '@/app/walk';
import * as oyster from '@/lib/oyster';
import * as projector from '@/lib/projector';
import {
  aimFrom,
  asSentence,
  BUILT_BY_PAGE,
  buttonsFor,
  CAN,
  didLine,
  gazeFrom,
  gazeOfKeys,
  isWorld,
  keyOf,
  listedFrom,
  nothingDone,
  refusalCode,
  sentAs,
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
            direct: async (sentence) => {
              said.push(['direct', sentence]);
              return true;
            },
            hasSound: () => false,
            soundNth: () => 0,
            sound: () => undefined,
            pause: async () => '',
            resume: async () => '',
            record: () => false,
            recorded: async () => null,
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
  expect(sent(calls, '/v1/walk/enter')[0]).toEqual({ token: 'page-token', can: ['keys', 'world', 'directed'] });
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
    state.needs?.watch.onVerbs(['dash', 'jump', 'crouch', 'open_close_door', 'crouch', 'rm -rf /', 7]);
  });
  // Jumping has a button of its own, and so has what a world calls dashing (the kit's
  // "Sprint"); an action said twice is offered once; and a word that is not an action's
  // is not shown at all.
  expect(screen.getByLabelText('Door')).toBeTruthy();
  expect(screen.getAllByLabelText('Crouch')).toHaveLength(1);
  expect(screen.queryByTestId('walk-verb-jump')).toBeNull();
  expect(screen.queryByTestId('walk-verb-dash')).toBeNull();
  expect(screen.queryByTestId('walk-verb-rm -rf /')).toBeNull();
  await fireEvent(screen.getByTestId('walk-jump'), 'pressIn');
  await fireEvent(screen.getByTestId('walk-jump'), 'pressOut');
  await fireEvent(screen.getByTestId('walk-sprint'), 'pressIn');
  await fireEvent(screen.getByTestId('walk-sprint'), 'pressOut');
  await fireEvent(screen.getByTestId('walk-verb-open_close_door'), 'pressIn');
  // A world's own word for one of the four actions the kit has a key for goes out in the
  // kit's spelling: sent as the world spells it, the model does nothing with it.
  await fireEvent(screen.getByTestId('walk-verb-crouch'), 'pressIn');
  expect(said).toEqual([
    ['hold', 'Jump'], ['hold', ''], ['hold', 'Sprint'], ['hold', ''], ['act', 'open_close_door'], ['act', 'Crouch'],
  ]);
});

test('what a scene\'s buttons did is told to the game, with the rest of what the page says of itself', async () => {
  // The owner pressed the button for the one thing to do and nothing happened. A world's
  // picture goes straight to the phone, so nothing of that could be seen by anyone else.
  const { state, calls } = await playing();
  const told = () => sent(calls, '/v1/walk/beat').map((beat) => beat.did).filter(Boolean).at(-1);
  await pause(150);
  // A world that has said nothing, and nothing pressed: only how its sound stood is told.
  expect(told()).toBe('~|||sound=none');
  await act(async () => {
    state.needs?.watch.onVerbs(['dash', 'jump', 'crouch', 'attack', { name: 'attack' }]);
  });
  await waitFor(() => expect(told()).toBe('dash,jump,crouch,attack,?|||sound=none'));
  await fireEvent(screen.getByTestId('walk-verb-attack'), 'pressIn');
  await fireEvent(screen.getByTestId('walk-verb-attack'), 'pressIn');
  await fireEvent(screen.getByTestId('walk-jump'), 'pressIn');
  await fireEvent(screen.getByTestId('walk-jump'), 'pressOut');
  await act(async () => {
    state.needs?.watch.onRefused('10010001');
    state.needs?.watch.onRefused('10010001');
  });
  const all = 'dash,jump,crouch,attack,?|Attack=2,Jump=1|10010001=2|sound=none';
  await waitFor(() => expect(told()).toBe(all));
  await fireEvent.press(screen.getByTestId('walk-leave'));
  await waitFor(() => expect(screen.getByText('You are back')).toBeTruthy());
  expect(sent(calls, '/v1/walk/leave')).toEqual([{ token: 'page-token', at: 'picture', did: all }]);
});

test('the count of what buttons did has one form', () => {
  expect(didLine(nothingDone())).toBe('');
  expect(didLine({ ...nothingDone(), listed: [] })).toBe('-||');
  expect(didLine({ ...nothingDone(), pressed: { Jump: 2 } })).toBe('~|Jump=2|');
  expect(didLine({ listed: ['attack'], pressed: { Attack: 1200 }, refused: { unknown: 1 }, notes: {} })).toBe('attack|Attack=999|unknown=1');
  const many = Object.fromEntries(Array.from({ length: 12 }, (_, at) => [`verb_${'abcdefghijkl'[at]}`, 1]));
  expect(didLine({ listed: null, pressed: many, refused: many, notes: {} }).split('|').map((part) => part.split(',').length)).toEqual([1, 8, 4]);
  // What the page noted comes last, in a fixed order, and only words of the one form.
  expect(didLine({ ...nothingDone(), notes: { shown: '12-16', sound: 'on' } })).toBe('~|||sound=on,shown=12-16');
  expect(didLine({ ...nothingDone(), listed: [], notes: { sound: 'none' } })).toBe('-|||sound=none');
  expect(didLine({ ...nothingDone(), notes: { sound: 'on; drop table', shown: '' } })).toBe('');
  expect(listedFrom(['attack', 'Open Door', 7, null, '<b>', 'x'])).toEqual(['attack', 'Open Door', '?', '?', '?', '?']);
  expect(listedFrom('attack')).toEqual([]);
  expect(listedFrom(Array(40).fill('attack'))).toHaveLength(12);
  expect(refusalCode('10010001')).toBe('10010001');
  expect(refusalCode('')).toBe('unknown');
  expect(refusalCode('<b>no|way=1,2</b>')).toBe('bnoway12b');
  expect(refusalCode('x'.repeat(60))).toHaveLength(40);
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
  // The model's word for setting a hand to something is "Attack". Its button reads what
  // the thing is, and is there before the world has said what it can do: the page has
  // told the player there is a thing to do.
  expect(screen.getByLabelText('Ring the bell')).toBeTruthy();
  await fireEvent(screen.getByTestId('walk-verb-Attack'), 'pressIn');
  await act(async () => {
    shown.state.needs?.watch.onVerbs(['open_close_door', 'attack', 'crouch']);
  });
  // A world that lists the action gets no second button for it, and the thing to do
  // stays first.
  expect(screen.getAllByLabelText('Ring the bell')).toHaveLength(1);
  expect(screen.queryByLabelText('Attack')).toBeNull();
  expect(screen.queryByTestId('walk-verb-attack')).toBeNull();
  expect(screen.getByLabelText('Door')).toBeTruthy();
  await fireEvent(screen.getByTestId('walk-verb-Attack'), 'pressIn');
  // It is asked for in the kit's spelling, never the world's ("attack"), which the model
  // does nothing with: that is how the first such button did nothing on a real phone.
  expect(shown.said).toEqual([['act', 'Attack'], ['act', 'Attack']]);
  expect(buttonsFor(['open_close_door', 'attack', 'crouch'], aim)).toEqual(['Attack', 'open_close_door', 'crouch']);
  expect(buttonsFor(['a_a', 'b_b', 'c_c', 'd_d', 'e_e'], aim)).toEqual(['Attack', 'a_a', 'b_b', 'c_c', 'd_d']);
  expect(buttonsFor(['open_close_door', 'attack'], null)).toEqual(['open_close_door', 'attack']);
});

test('a world with nothing to do is the place it always was', async () => {
  const { state } = await playing();
  expect(screen.queryByTestId('walk-aim')).toBeNull();
  expect(screen.queryByLabelText('Attack')).toBeNull(); // nothing to do, and nothing listed: no button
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
  expect(sent(calls, '/v1/walk/leave')).toEqual([{ token: 'page-token', at: 'picture', did: '~|||sound=none' }]);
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

test('a new try counts its own buttons, and a page that is closed says what they did as it goes', async () => {
  const beacon = jest.fn((_url: string, _body: string) => true);
  const had = Object.getOwnPropertyDescriptor(globalThis, 'navigator');
  Object.defineProperty(globalThis, 'navigator', { value: { sendBeacon: beacon }, configurable: true });
  try {
    // A first try whose world said what it could do, and then could not be built.
    const { state, calls } = await building();
    await act(async () => {
      state.needs?.watch.onVerbs(['attack', 'crouch']);
      // Its place was built, and the vendor gave it a name, before the try came to nothing.
      state.needs?.watch.onPlace?.('wld_the-first-try-0001');
      state.fails?.(Object.assign(new Error('the picture was refused'), { code: '403005' }));
    });
    await waitFor(() => expect(screen.getByText('The scene is not open')).toBeTruthy());
    // The game is handed the name as the try is given up: its next start can open that place.
    expect(sent(calls, '/v1/walk/leave').at(-1)).toMatchObject({ place: 'wld_the-first-try-0001' });
    await fireEvent.press(screen.getByTestId('walk-again'));
    await waitFor(() => expect(world.travel).toHaveBeenCalledTimes(2));
    await act(async () => {
      state.needs?.watch.onStep('built');
      state.needs?.watch.onStep('started');
      state.opens?.();
    });
    await screen.findByTestId('walk-left');
    await pause(150);
    // The second try's world has said nothing yet: what the first one listed is not its.
    const live = sent(calls, '/v1/walk/beat').filter((beat) => beat.live === true);
    expect(live.length).toBeGreaterThan(0);
    expect(live.every((beat) => beat.did === undefined || beat.did === '~|||sound=none')).toBe(true);
    // Nor has it named its place yet: the first try's name is not handed on as this one's.
    expect(live.every((beat) => !('place' in beat))).toBe(true);
    await act(async () => {
      state.needs?.watch.onVerbs(['attack']);
      state.needs?.watch.onPlace?.('wld_the-second-try-02');
    });
    await waitFor(() =>
      expect(sent(calls, '/v1/walk/beat').at(-1)).toMatchObject({ place: 'wld_the-second-try-02' }),
    );
    await fireEvent(screen.getByTestId('walk-verb-attack'), 'pressIn');
    // The page is closed under the player's thumb: its parting word carries the count.
    expect(beacon).not.toHaveBeenCalled();
    await screen.unmount();
    expect(beacon).toHaveBeenCalledTimes(1);
    const [url, body] = beacon.mock.calls[0];
    expect(url).toBe('http://game/v1/walk/leave');
    expect(JSON.parse(body)).toEqual({
      token: 'page-token',
      at: 'picture',
      did: 'attack|Attack=1||sound=none',
      place: 'wld_the-second-try-02',
    });
  } finally {
    if (had) Object.defineProperty(globalThis, 'navigator', had);
    else delete (globalThis as { navigator?: unknown }).navigator;
  }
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
  // What a real world lists: dashing is the kit's "Sprint", which has its own button.
  expect(verbsFrom(['dash', 'jump', 'crouch', 'attack'])).toEqual(['crouch', 'attack']);
  expect(['dash', 'jump', 'crouch', 'attack', 'SPRINT', 'Attack'].map(sentAs)).toEqual(
    ['Sprint', 'Jump', 'Crouch', 'Attack', 'Sprint', 'Attack'],
  );
  // Anything else is a world's own, and goes as the world spells it.
  expect(['open_close_door', 'ride_horse', 'Swing Lantern'].map(sentAs)).toEqual(['open_close_door', 'ride_horse', 'Swing Lantern']);
  expect(verbsFrom(['a', 'b1', '', '<b>', 'x'.repeat(40)])).toEqual([]);
  expect(verbsFrom('dash')).toEqual([]);
  expect(verbsFrom(['one_a', 'two_b', 'three_c', 'four_d', 'five_e', 'six_f'])).toHaveLength(5);
});

test('the page knows which kind a scene is, and says where a world stopped', () => {
  expect(CAN).toEqual(['keys', 'world', 'directed']);
  expect(isWorld(opened.body as never)).toBe(true);
  expect(isWorld({ token: 't', title: '', seconds: 90, model: 'm', scene: {} } as never)).toBe(false);
  expect(stoppedAt('built', '')).toBe('The world was built, and its picture was never opened.');
  expect(stoppedAt('building', 'BUILD_FAILED')).toBe(
    'This page joined the scene, and its world was still being built when it stopped. Code: BUILD_FAILED.',
  );
  expect(asSentence('scenes are not open just now', 'x')).toBe('Scenes are not open just now.');
  expect(asSentence('  ', 'Nothing was said.')).toBe('Nothing was said.');
});
