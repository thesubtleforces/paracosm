import { act, fireEvent, render, screen, waitFor } from '@testing-library/react-native';
import { Platform } from 'react-native';

import WalkScreen from '@/app/walk';
import * as projector from '@/lib/projector';
import {
  clock,
  codeOf,
  compose,
  isPicture,
  MAX_PROMPT,
  passFrom,
  readModel,
  SAYS_NOTHING,
  type SceneWords,
  showIn,
  stoppedAt,
  wordCounts,
} from '@/lib/walk';

import { game } from './support';

// The video vendor's own code runs only in a browser. Here it is stood in for: what the
// page asks of it, and what the page does with what it says, are what is tested.
jest.mock('@/lib/projector', () => ({ CAN_PROJECT: true, project: jest.fn() }));
jest.mock('@/lib/session', () => ({ API_URL: 'http://game' }));

const showing = projector as jest.Mocked<typeof projector>;

const scene: SceneWords = {
  base: 'A bell-ringer in a long grey coat in a timber bell tower at dusk.',
  camera: { still: 'Third-person view, the bell-ringer centred.', moving: 'Strict third-person rear view.' },
  idle: 'The bell-ringer stands on the worn boards, breath steaming.',
  travel: 'The bell-ringer walks on across the boards.',
  acts: [
    { label: 'Ring the bell', clause: 'The bell-ringer hauls the rope and the bell sounds once.' },
    { label: 'Raise the lantern', clause: 'The bell-ringer lifts the lantern high, then lowers it.' },
  ],
};
const PASS = 'p'.repeat(32);
const opened = { status: 200, body: { token: 'page-token', title: 'The Silent Bell', seconds: 90, model: 'reactor/lingbot-world-2', scene } };
const go = { status: 200, body: { status: 'go', jwt: 'jwt.for.one.scene', session: 'sess-1', model: 'reactor/lingbot-world-2', seconds: 90, left: 130 } };
const live = { status: 200, body: { status: 'live', left: 90 } };
const done = { status: 200, body: { ok: true } };

type Watching = Parameters<typeof projector.project>[1];

/** The stand-in picture: what the page told it, and a way to speak back as the vendor would. */
function picture() {
  const said: [string, Record<string, unknown> | undefined][] = [];
  const state: { watch: Watching | null; left: number } = { watch: null, left: 0 };
  showing.project.mockImplementation(async (_go, watch) => {
    state.watch = watch;
    return {
      command: async (name, data) => {
        said.push([name, data]);
      },
      leave: async () => {
        state.left += 1;
      },
    };
  });
  return { said, state };
}

/** The page's own pace, quickened: nothing here waits on a real clock for long. */
const QUICK = { beat: 60, tick: 20, prompt: 10, act: 120, start: 60, patience: 80 };
/** What the vendor's model says of itself once it has taken in its picture and its words. */
const ARMED = { has_image: true, has_prompt: true, started: false, running: false };
const pause = (ms: number) => act(() => new Promise<void>((resolve) => setTimeout(resolve, ms)));

async function open(answers: Record<string, { status: number; body: unknown }[]>, pass = PASS) {
  const made = game(answers);
  await render(<WalkScreen api={made.api} pass={pass} wait={async () => undefined} timing={QUICK} />);
  return made;
}

/** Open a scene and bring it to the moment its picture moves. */
async function playing(more: Record<string, { status: number; body: unknown }[]> = {}) {
  const shown = picture();
  const made = await open({
    'POST /v1/walk/open': [opened],
    'POST /v1/walk/enter': [go],
    'POST /v1/walk/beat': [live],
    'POST /v1/walk/leave': [done],
    ...more,
  });
  await waitFor(() => expect(showing.project).toHaveBeenCalled());
  // As the vendor speaks: the line is open, the model has what it needs, and, once told
  // to begin, it has begun.
  await act(async () => {
    shown.state.watch?.onStatus('ready');
    shown.state.watch?.onMessage('state', ARMED);
  });
  await waitFor(() => expect(shown.said).toEqual([['start', undefined]]));
  await act(async () => {
    shown.state.watch?.onMessage('generation_started', {});
  });
  await screen.findByTestId('walk-left');
  return { ...shown, ...made };
}

/** Open a scene and bring it to where its page has joined, and nothing has yet played. */
async function joined(more: Record<string, { status: number; body: unknown }[]> = {}) {
  const shown = picture();
  const made = await open({
    'POST /v1/walk/open': [opened],
    'POST /v1/walk/enter': [go, go],
    'POST /v1/walk/beat': Array(60).fill(live),
    'POST /v1/walk/leave': [done],
    ...more,
  });
  await waitFor(() => expect(showing.project).toHaveBeenCalled());
  await act(async () => {
    shown.state.watch?.onStatus('ready');
  });
  return { ...shown, ...made };
}

beforeEach(() => {
  jest.clearAllMocks();
});

test('a pass is traded once, the scene is joined, and its first frame starts the clock', async () => {
  const { said, calls } = await playing();
  expect(calls.map((c) => [c.url.replace('http://game', ''), c.body])).toEqual([
    ['/v1/walk/open', { pass: PASS }],
    // It says which kinds of scene it can show: a page from before a kind is turned away.
    ['/v1/walk/enter', { token: 'page-token', can: ['keys', 'world', 'directed'] }],
    // With its first frame it also says how far it has got: a picture is on the page.
    ['/v1/walk/beat', { token: 'page-token', live: true, at: 'picture' }],
  ]);
  // The page is nobody's session: what it holds goes in the body, never as a header.
  expect(calls.every((c) => c.auth === '')).toBe(true);
  // It joins the one scene its token reaches, and tells it to begin.
  expect(showing.project.mock.calls[0][0]).toMatchObject({ jwt: 'jwt.for.one.scene', session: 'sess-1' });
  expect(said).toEqual([['start', undefined]]);
  expect(screen.getByTestId('walk-left').props.children).toBe('1:30');
  expect(screen.getByText('Ring the bell')).toBeTruthy();
  expect(screen.getByText('Raise the lantern')).toBeTruthy();
});

test('the scene is told to begin once the model says it has its picture and its words', async () => {
  // The model refuses to begin before then, and the vendor's own example waits for its
  // word. The page used to say "start" the moment the line was open, once, and never
  // looked at the answer: a page that was early waited forty seconds for nothing.
  const { said, state } = await joined();
  expect(said).toEqual([]);
  await act(async () => state.watch?.onMessage('state', { has_image: false, has_prompt: true, started: false }));
  await pause(30);
  expect(said).toEqual([]); // its picture is not in yet
  await act(async () => state.watch?.onMessage('conditions_ready', { has_image: true, has_prompt: true }));
  expect(said).toEqual([['start', undefined]]);
  await act(async () => state.watch?.onMessage('generation_started', {}));
  await screen.findByTestId('walk-left');
  await pause(150);
  expect(said.filter(([name]) => name === 'start')).toHaveLength(1); // begun: not asked again
});

test('a start the model refuses is asked again, and what it said is kept', async () => {
  const { said, state, calls } = await joined();
  await act(async () => state.watch?.onMessage('state', ARMED));
  expect(said).toEqual([['start', undefined]]);
  // As the vendor reports a refused command: the call resolves, and an error is raised.
  await act(async () => state.watch?.onError({ operation: 'sendCommand', code: 'no_image' }));
  await waitFor(() => expect(said.filter(([name]) => name === 'start').length).toBeGreaterThan(1));
  // The game hears how far the page has got, and the vendor's own code for what is in the way.
  await waitFor(() =>
    expect(calls.filter((c) => c.url.endsWith('/beat')).at(-1)?.body).toEqual({
      token: 'page-token',
      live: false,
      at: 'armed',
      why: 'no_image',
    }),
  );
  await act(async () => state.watch?.onMessage('generation_started', {}));
  await screen.findByTestId('walk-left');
});

test('a model that says nothing of itself is told to begin anyway, after a moment', async () => {
  const { said } = await joined();
  expect(said).toEqual([]);
  await waitFor(() => expect(said).toContainEqual(['start', undefined]));
});

test('a scene the game ends as never begun says how far it had got', async () => {
  const never = { status: 200, body: { status: 'ready', left: 0 } };
  const { state } = await joined({ 'POST /v1/walk/beat': [live, live, never] });
  await act(async () => state.watch?.onMessage('state', { has_image: false, has_prompt: true }));
  await act(async () => state.watch?.onError({ operation: 'sendCommand', code: 'no_image' }));
  expect(await screen.findByText('The scene did not start. Nothing was taken for it.')).toBeTruthy();
  expect(screen.getByTestId('walk-where').props.children).toBe(
    'This page joined the scene, and the scene never said it had its picture. Code: no_image.',
  );
  expect(state.left).toBe(1); // the page's own line to the vendor is let go
  // Trying again begins with nothing said.
  await fireEvent.press(screen.getByTestId('walk-again'));
  await waitFor(() => expect(showing.project).toHaveBeenCalledTimes(2));
  expect(screen.queryByTestId('walk-where')).toBeNull();
});

test('in a browser, a scene that begins and never shows a picture says so, and is told to begin once', async () => {
  // What a connection that cannot carry the picture looks like from the page: the line
  // opens, the model begins, and no frame of real size ever arrives.
  const os = jest.replaceProperty(Platform, 'OS', 'web');
  // In a browser the page first looks at where it is. This one can receive live video,
  // and is nobody's app: the page goes straight on.
  const browser = globalThis as { RTCPeerConnection?: unknown };
  browser.RTCPeerConnection = function RTCPeerConnection() {};
  try {
    const never = { status: 200, body: { status: 'ready', left: 0 } };
    const { said, state, calls } = await joined({ 'POST /v1/walk/beat': [live, live, live, never] });
    await act(async () => state.watch?.onMessage('state', ARMED));
    await act(async () => state.watch?.onMessage('generation_started', {}));
    expect(screen.queryByTestId('walk-left')).toBeNull(); // the model's word alone is not the picture
    expect(await screen.findByText('The scene did not start. Nothing was taken for it.')).toBeTruthy();
    expect(screen.getByTestId('walk-where').props.children).toMatch(
      /^The scene began, and its picture did not reach this page\. That is usually the network/,
    );
    // A scene that has begun is not told to begin again while its picture is awaited.
    expect(said.filter(([name]) => name === 'start')).toHaveLength(1);
    expect(calls.filter((c) => c.url.endsWith('/beat')).at(-1)?.body).toMatchObject({ live: false, at: 'started' });
  } finally {
    os.restore();
    delete browser.RTCPeerConnection;
  }
});

test('walking, looking and acting are sent as the model takes them, and the words keep step', async () => {
  const { said } = await playing({ 'POST /v1/walk/beat': Array(40).fill(live) });
  said.length = 0;
  await fireEvent(screen.getByTestId('walk-forward'), 'pressIn');
  expect(said).toEqual([['set_move_longitudinal', { move_longitudinal: 'forward' }]]);
  await pause(40);
  expect(said[1]).toEqual(['set_prompt', { prompt: compose(scene, true) }]);
  await fireEvent(screen.getByTestId('look-left'), 'pressIn');
  await fireEvent(screen.getByTestId('look-left'), 'pressOut');
  expect(said.slice(2)).toEqual([
    ['set_look_horizontal', { look_horizontal: 'left' }],
    ['set_look_horizontal', { look_horizontal: 'idle' }],
  ]);
  await fireEvent(screen.getByTestId('walk-forward'), 'pressOut');
  await pause(40);
  expect(said.slice(-2)).toEqual([
    ['set_move_longitudinal', { move_longitudinal: 'idle' }],
    ['set_prompt', { prompt: compose(scene, false) }],
  ]);
  // A tapped action is in the words for a moment, and then out of them again.
  await fireEvent.press(screen.getByTestId('walk-act-1'));
  await pause(40);
  expect(said.at(-1)).toEqual(['set_prompt', { prompt: compose(scene, false, [1]) }]);
  await pause(200);
  expect(said.at(-1)).toEqual(['set_prompt', { prompt: compose(scene, false) }]);
});

test('with every place taken the page waits its turn and says how many are ahead', async () => {
  picture();
  const waits: (() => void)[] = [];
  const made = game({
    'POST /v1/walk/open': [opened],
    'POST /v1/walk/enter': [
      { status: 200, body: { status: 'wait', ahead: 2, again_in: 4 } },
      { status: 200, body: { status: 'wait', ahead: 0, again_in: 4 } },
      go,
    ],
  });
  await render(<WalkScreen api={made.api} pass={PASS} wait={() => new Promise<void>((next) => waits.push(next))} />);
  expect(await screen.findByText('2 ahead of you')).toBeTruthy();
  expect(showing.project).not.toHaveBeenCalled();
  await act(async () => waits.shift()?.());
  expect(await screen.findByText('You are next')).toBeTruthy();
  await act(async () => waits.shift()?.());
  await waitFor(() => expect(showing.project).toHaveBeenCalledTimes(1));
});

test('a pass that was used is answered in the game’s own words, and nothing more is asked', async () => {
  picture();
  const { calls } = await open({
    'POST /v1/walk/open': [{ status: 403, body: { error: 'pass_used', message: 'this link has been used, or a newer one has taken its place. In the game, tap “Step inside” for a fresh one' } }],
  });
  expect(await screen.findByText(/^This link has been used, or a newer one has taken its place\. .* for a fresh one\.$/)).toBeTruthy();
  expect(calls).toHaveLength(1);
  expect(showing.project).not.toHaveBeenCalled();
  expect(screen.queryByTestId('walk-again')).toBeNull();
});

test('a page opened with no pass says where it opens from, and asks the game nothing', async () => {
  picture();
  const { calls } = await open({}, '');
  expect(await screen.findByText(/This page opens from the game/)).toBeTruthy();
  expect(calls).toHaveLength(0);
});

test('trouble on the way to the picture takes nothing, and the scene can be tried again', async () => {
  const shown = picture();
  showing.project.mockRejectedValueOnce(new Error('ice failed'));
  const { calls } = await open({
    'POST /v1/walk/open': [opened],
    'POST /v1/walk/enter': [go, go],
    'POST /v1/walk/leave': [done],
  });
  expect(await screen.findByText('The scene did not start. Nothing was taken for it.')).toBeTruthy();
  // The game is told at once, so that the scene it started is not left running, and told
  // where the page had got to. An error's own sentence is never passed on.
  expect(calls.at(-1)).toMatchObject({ url: 'http://game/v1/walk/leave', body: { token: 'page-token', at: 'join' } });
  expect(screen.getByTestId('walk-where').props.children).toBe(
    'It stopped while this page was joining the scene.',
  );
  await fireEvent.press(screen.getByTestId('walk-again'));
  await waitFor(() => expect(showing.project).toHaveBeenCalledTimes(2));
  // The pass was traded once: trying again asks only for the scene to begin.
  expect(calls.filter((c) => c.url.endsWith('/open'))).toHaveLength(1);
  expect(shown.state.watch).not.toBeNull();
});

test('trouble joining the scene is said with the vendor’s own short code', async () => {
  picture();
  showing.project.mockRejectedValueOnce(Object.assign(new Error('403 from https://vendor/sessions/abc?token=jwt'), { code: 'UNAUTHORIZED' }));
  const { calls } = await open({
    'POST /v1/walk/open': [opened],
    'POST /v1/walk/enter': [go],
    'POST /v1/walk/leave': [done],
  });
  expect(await screen.findByText('The scene did not start. Nothing was taken for it.')).toBeTruthy();
  expect(screen.getByTestId('walk-where').props.children).toBe(
    'It stopped while this page was joining the scene. Code: UNAUTHORIZED.',
  );
  expect(calls.at(-1)?.body).toEqual({ token: 'page-token', at: 'join', why: 'UNAUTHORIZED' });
});

test('a scene the game will not start is said in its words, with no way to hammer at it', async () => {
  picture();
  await open({
    'POST /v1/walk/open': [opened],
    'POST /v1/walk/enter': [{ status: 503, body: { error: 'resting', message: 'Scenes are resting for today. Yours is kept: open it tomorrow.' } }],
  });
  expect(await screen.findByText('Scenes are resting for today. Yours is kept: open it tomorrow.')).toBeTruthy();
  expect(screen.queryByTestId('walk-again')).toBeNull();
  expect(screen.queryByTestId('walk-where')).toBeNull(); // the game's own word needs no placing
});

test('when its time runs out the page leaves, and says the story is as it was', async () => {
  // The game says two seconds are left, and goes on saying how long is left.
  const short = { status: 200, body: { status: 'live', left: 1 } };
  const { state, calls } = await playing({ 'POST /v1/walk/beat': [short, ...Array(30).fill(short)] });
  expect(screen.getByTestId('walk-left')).toBeTruthy();
  expect(await screen.findByText('You are back', {}, { timeout: 4000 })).toBeTruthy();
  expect(state.left).toBe(1);
  expect(calls.at(-1)).toMatchObject({ url: 'http://game/v1/walk/leave', body: { token: 'page-token' } });
});

test('when the game says the scene is over, the page believes it', async () => {
  const { state } = await playing({ 'POST /v1/walk/beat': [live, { status: 200, body: { status: 'over', left: 0 } }] });
  expect(await screen.findByText('You are back')).toBeTruthy();
  expect(state.left).toBe(1);
});

test('the player can leave before the time is up', async () => {
  const { state, calls } = await playing();
  await fireEvent.press(screen.getByTestId('walk-leave'));
  expect(await screen.findByText('You are back')).toBeTruthy();
  await waitFor(() => expect(calls.at(-1)?.url).toBe('http://game/v1/walk/leave'));
  expect(state.left).toBe(1);
});

test('the words are put together as the engine puts them together', () => {
  expect(compose(scene, false)).toBe(`${scene.base} ${scene.camera.still} ${scene.idle}`);
  expect(compose(scene, true, [1, 0])).toBe(
    `${scene.base} ${scene.camera.moving} ${scene.travel} ${scene.acts[1].clause} ${scene.acts[0].clause}`,
  );
  expect(compose(scene, false, [7])).toBe(compose(scene, false)); // no such action
  const long = { ...scene, base: 'x'.repeat(3000) };
  expect(compose(long, true)).toHaveLength(MAX_PROMPT);
});

test('a pass is read from the address only if it is one, and a clock reads as a clock', () => {
  expect(passFrom(`#${PASS}`)).toBe(PASS);
  expect(passFrom(PASS)).toBe(PASS);
  for (const bad of ['', '#', '#short', '#has spaces in it and more', `#${'p'.repeat(200)}`, '#<script>alert(1)</script>']) {
    expect(passFrom(bad)).toBe('');
  }
  expect([clock(90), clock(65.4), clock(9), clock(0), clock(-3)]).toEqual(['1:30', '1:05', '0:09', '0:00', '0:00']);
});

test('what the model says of itself is read, and nothing else is taken from it', () => {
  const armed = { hasImage: true, hasPrompt: true, started: false };
  expect(readModel('state', ARMED, SAYS_NOTHING)).toEqual(armed);
  expect(readModel('state', { has_image: true, has_prompt: true, running: true }, SAYS_NOTHING).started).toBe(true);
  expect(readModel('conditions_ready', { has_image: true, has_prompt: false }, SAYS_NOTHING)).toEqual({
    hasImage: true,
    hasPrompt: false,
    started: false,
  });
  expect(readModel('image_accepted', { width: 1664, height: 960 }, { ...SAYS_NOTHING, hasPrompt: true })).toEqual(armed);
  expect(readModel('prompt_accepted', {}, { ...SAYS_NOTHING, hasImage: true })).toEqual(armed);
  expect(readModel('chunk_complete', {}, SAYS_NOTHING).started).toBe(true);
  expect(readModel('generation_reset', {}, { ...armed, started: true })).toEqual(SAYS_NOTHING);
  // A message it does not know, or one that is not what it should be, changes nothing.
  expect(readModel('command_error', { reason: 'x' }, armed)).toBe(armed);
  expect(readModel('state', null, armed)).toEqual(SAYS_NOTHING);
  expect(readModel('state', 'has_image', armed)).toEqual(SAYS_NOTHING);
});

test('only the vendor’s short code is ever passed on, never an error’s own sentence', () => {
  expect(codeOf({ code: 'TRANSPORT_ERROR' })).toBe('TRANSPORT_ERROR');
  expect(codeOf({ code: 'no_image' })).toBe('no_image');
  for (const bad of [null, undefined, 'UNAUTHORIZED', {}, { code: 7 }, { code: '' }, { code: 'two words' }, { code: 'x'.repeat(41) }, { code: 'https://vendor/?token=jwt' }, new Error('ice failed')]) {
    expect(codeOf(bad)).toBe('');
  }
  expect(stoppedAt('started', 'TRANSPORT_ERROR')).toMatch(/^The scene began, and its picture did not reach this page\. .* Code: TRANSPORT_ERROR\.$/);
  expect(stoppedAt('armed', '')).toBe('The scene had its picture and its words, and would not begin.');
  expect(stoppedAt('', '<b>x</b>')).toBe('It stopped before this page could join the scene.');
  expect(stoppedAt('picture', 'x')).toBe(''); // a scene that played has nowhere it stopped
});

test('a black speck where the picture should be is not the scene having begun', () => {
  // What a browser shows, and calls "playing", when the picture's connection has failed.
  expect(isPicture({ videoWidth: 2, videoHeight: 2 })).toBe(false);
  expect(isPicture({ videoWidth: 0, videoHeight: 0 })).toBe(false);
  expect(isPicture({})).toBe(false);
  expect(isPicture(null)).toBe(false);
  // The scene itself, as the vendor sends it.
  expect(isPicture({ videoWidth: 832, videoHeight: 480 })).toBe(true);
});

test('in a browser the vendor’s word that it has begun is not believed without the picture', () => {
  // On a connection that cannot carry the picture, the word can still arrive.
  expect(wordCounts('web', { videoWidth: 2, videoHeight: 2 })).toBe(false);
  expect(wordCounts('web', null)).toBe(false);
  expect(wordCounts('web', { videoWidth: 832, videoHeight: 480 })).toBe(true);
  // Where the picture is stood in for, the word is all there is.
  expect(wordCounts('ios', null)).toBe(true);
});

test('a picture is handed its stream once, however often the page redraws', () => {
  let handed = 0;
  let held: unknown = null;
  const element = {
    get srcObject() {
      return held;
    },
    set srcObject(next: unknown) {
      handed += 1; // a browser loads a stream afresh each time it is handed one
      held = next;
    },
  };
  const stream = { id: 'the scene' };
  showIn(element, stream);
  showIn(element, stream);
  showIn(element, stream);
  expect(handed).toBe(1);
  showIn(element, null); // nothing to show yet: what is there is left alone
  showIn(null, stream);
  expect([handed, held]).toEqual([1, stream]);
  showIn(element, { id: 'another' });
  expect(handed).toBe(2);
});

test('a scene begun for a page that has gone is handed straight back', async () => {
  picture();
  const made = game({ 'POST /v1/walk/open': [opened], 'POST /v1/walk/leave': [done] });
  // The game takes a moment to start the scene, and the page is closed in that moment.
  let answer: (value: unknown) => void = () => undefined;
  const asked = jest.fn(() => new Promise((resolve) => (answer = resolve)));
  made.api.walkEnter = asked as unknown as typeof made.api.walkEnter;
  const shown = await render(
    <WalkScreen api={made.api} pass={PASS} wait={async () => undefined} timing={QUICK} />,
  );
  await waitFor(() => expect(asked).toHaveBeenCalled());
  await shown.unmount();
  expect(made.calls.some((c) => c.url.endsWith('/v1/walk/leave'))).toBe(false);

  await act(async () => answer(go.body));

  await waitFor(() =>
    expect(made.calls.filter((c) => c.url.endsWith('/v1/walk/leave')).map((c) => c.body)).toEqual([
      { token: 'page-token' },
    ]),
  );
  expect(showing.project).not.toHaveBeenCalled();
});

test('on a phone’s own build there is no vendor code: a scene opens in the browser', async () => {
  const real = jest.requireActual<typeof projector>('@/lib/projector');
  expect(real.CAN_PROJECT).toBe(false);
  await expect(real.project({ jwt: 'j', session: 's', model: 'm' }, {} as Watching)).rejects.toThrow(
    'A scene opens in a browser.',
  );
});
