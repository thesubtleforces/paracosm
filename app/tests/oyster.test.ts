/**
 * The page's half of a real world, against a stand-in for the vendor's kit: what the kit
 * is asked to hold when a button is pressed, and what the page is told when the model
 * will not take it. The kit itself runs only in a browser, so until these the code that
 * speaks to it had never been run by a test: its first button did nothing on a real
 * phone, and a refusal was dropped where nobody could see it.
 */
import { travel } from '@/lib/oyster.web';

const mockHeld: Record<string, string>[] = [];
const mockRefusals: unknown[] = [];
// What the kit was made with, what it was told to build, and what it was told to show.
const mockMade: Record<string, unknown>[] = [];
const mockBuilt: Record<string, unknown>[] = [];
const mockTold: string[] = [];
const mockKit: {
  phase: string;
  accepts: boolean;
  says: ((state: unknown) => void) | null;
  joins: boolean;
  place: unknown;
} = {
  phase: 'ready',
  accepts: true,
  says: null,
  joins: true,
  place: undefined,
};

// The kit is packed for a browser's bundler and has no form this test runner can load:
// it is stood in for by name.
jest.mock(
  '@reactor-models/happy-oyster',
  () => ({
    HappyOysterModel: class {
      worldState = { phase: mockKit.phase, encrypted_world_id: mockKit.place };
      constructor(options: Record<string, unknown>) {
        mockMade.push(options);
      }
      async requestState() {
        return this.worldState;
      }
      async createWorld(asked: Record<string, unknown>) {
        mockBuilt.push(asked);
      }
      async instruct(content: string) {
        mockTold.push(content);
        const refusal = mockRefusals.shift();
        if (refusal) throw refusal;
        return { accepted: mockKit.accepts };
      }
      on() {}
      onActionError() {}
      onTravelError() {}
      onTravelState(handler: (state: unknown) => void) {
        mockKit.says = handler;
      }
      onTravelStatusChanged() {}
      onPhaseChanged() {}
      async connect() {
        if (!mockKit.joins) throw Object.assign(new Error('no way in'), { code: 'UNAUTHORIZED' });
      }
      async pause() {
        mockTold.push('(pause)');
        const refusal = mockRefusals.shift();
        if (refusal) throw refusal;
      }
      async resume() {
        mockTold.push('(resume)');
        const refusal = mockRefusals.shift();
        if (refusal) throw refusal;
      }
      async startTravel() {}
      async stop() {}
      async disconnect() {}
      async hold(command: Record<string, string>) {
        mockHeld.push(command);
        const refusal = mockRefusals.shift();
        if (refusal) throw refusal;
      }
    },
  }),
  { virtual: true },
);

const settled = () => new Promise<void>((resolve) => setImmediate(resolve));

async function aWorld() {
  const watch = {
    onStep: jest.fn(),
    onTrouble: jest.fn(),
    onVerbs: jest.fn(),
    onRefused: jest.fn(),
    onOver: jest.fn(),
    onTold: jest.fn(),
    onPlace: jest.fn(),
  };
  const world = await travel({
    go: { jwt: 'a.token.for-one-scene', session: 'sess-1' },
    words: { prompt: 'A lane with a bell tower at its end.', perspective: 'third_person' },
    video: {},
    still: async () => new Blob(),
    watch,
  });
  return { world, watch };
}

const MOMENT = {
  prompt: 'A woman stands at a bell rope, waiting.',
  layout: 'Stable',
  narrative: 'Normal',
  resolution: '720p',
};

async function aMoment(words: Record<string, string> = MOMENT) {
  const watch = {
    onStep: jest.fn(),
    onTrouble: jest.fn(),
    onVerbs: jest.fn(),
    onRefused: jest.fn(),
    onOver: jest.fn(),
    onTold: jest.fn(),
    onPlace: jest.fn(),
  };
  const scene = await travel({
    go: { jwt: 'a.token.for-one-scene', session: 'sess-1' },
    words: words as typeof MOMENT,
    video: {},
    still: async () => new Blob(),
    watch,
  });
  return { scene, watch };
}

beforeEach(() => {
  mockHeld.length = 0;
  mockRefusals.length = 0;
  mockMade.length = 0;
  mockBuilt.length = 0;
  mockTold.length = 0;
  mockKit.phase = 'ready';
  mockKit.accepts = true;
});

afterEach(() => {
  jest.useRealTimers();
});

test('a press is held for a moment and let go, one at a time, as the word the page hands over', async () => {
  const { world, watch } = await aWorld();
  expect(watch.onStep.mock.calls.map(([step]) => step)).toEqual(['ready', 'building', 'built', 'started']);
  jest.useFakeTimers();
  world.act('Attack');
  world.act('Attack'); // while the first is held, a second is not sent
  expect(mockHeld).toEqual([{ interaction: 'Attack' }]);
  jest.advanceTimersByTime(1199);
  expect(mockHeld).toHaveLength(1);
  jest.advanceTimersByTime(1);
  expect(mockHeld).toEqual([{ interaction: 'Attack' }, { interaction: 'None' }]);
  world.act('open_close_door');
  expect(mockHeld.at(-1)).toEqual({ interaction: 'open_close_door' });
  // What is held down is held until it is let go.
  world.hold('Jump');
  world.hold('');
  expect(mockHeld.slice(-2)).toEqual([{ interaction: 'Jump' }, { interaction: 'None' }]);
  world.steer('Front', 'Mouse_Left');
  expect(mockHeld.at(-1)).toEqual({ translation: 'Front', rotation: 'Mouse_Left' });
  expect(watch.onRefused).not.toHaveBeenCalled();
});

test("a press the model will not take is said, with the vendor's own code for why", async () => {
  const { world, watch } = await aWorld();
  mockRefusals.push(Object.assign(new Error('interaction is invalid'), { code: 10010001 }));
  world.act('attack');
  await settled();
  expect(watch.onRefused.mock.calls).toEqual([['10010001']]);
  // A refusal that carries no code is still one, and is counted as unknown.
  mockRefusals.push(new Error('no'));
  world.hold('Jump');
  await settled();
  expect(watch.onRefused.mock.calls).toEqual([['10010001'], ['unknown']]);
  // Walking and looking that fail to send are not presses, and neither is letting go:
  // they say nothing.
  mockRefusals.push(new Error('not now'));
  world.steer('Front', 'None');
  await settled();
  mockRefusals.push(new Error('not now'));
  world.hold('');
  await settled();
  expect(mockHeld.slice(-2)).toEqual([{ translation: 'Front', rotation: 'None' }, { interaction: 'None' }]);
  expect(watch.onRefused).toHaveBeenCalledTimes(2);
  await world.leave();
});

// -- a directed scene ------------------------------------------------------------------------------

test('a directed scene is joined in the directing way, and a world in the way it always was', async () => {
  await aMoment();
  expect(mockMade.at(-1)?.mode).toBe('directing');
  await aWorld();
  expect(mockMade.at(-1)?.mode).toBe('adventure');
});

test('a tapped act is told to the scene as its one sentence, and the page hears whether it was taken', async () => {
  const { scene, watch } = await aMoment();
  await expect(scene.direct('The woman in the grey coat hauls down on the rope.')).resolves.toBe(true);
  expect(mockTold).toEqual(['The woman in the grey coat hauls down on the rope.']);
  expect(mockHeld).toEqual([]); // nothing is steered there
  expect(watch.onRefused).not.toHaveBeenCalled();
  // A sentence the scene does not accept, and one it throws back, are both said.
  mockKit.accepts = false;
  await expect(scene.direct('She lets go.')).resolves.toBe(false);
  expect(watch.onRefused.mock.calls).toEqual([['NOT_ACCEPTED']]);
  mockRefusals.push(Object.assign(new Error('the instruction failed'), { code: 10020601 }));
  await expect(scene.direct('She lets go.')).resolves.toBe(false);
  expect(watch.onRefused.mock.calls).toEqual([['NOT_ACCEPTED'], ['10020601']]);
});

test('a page that has to build a directed scene itself asks for it as the game would', async () => {
  jest.useFakeTimers({ doNotFake: ['setImmediate'] });
  mockKit.phase = 'no_world';
  const making = aMoment();
  await jest.advanceTimersByTimeAsync(5000);
  const { watch } = await making;
  expect(watch.onTrouble.mock.calls).toEqual([['built_by_page']]);
  expect(Object.keys(mockBuilt[0]).sort()).toEqual(['firstFrameImage', 'layout', 'narrative', 'prompt', 'resolution']);
  expect(mockBuilt[0]).toMatchObject(MOMENT);
  // A word the model's maker does not know is not sent on.
  mockBuilt.length = 0;
  const odd = aMoment({ ...MOMENT, layout: 'Sideways', resolution: '4k' });
  await jest.advanceTimersByTimeAsync(5000);
  await odd;
  expect(mockBuilt[0].layout).toBeUndefined();
  expect(mockBuilt[0].resolution).toBeUndefined();
  expect(mockBuilt[0].narrative).toBe('Normal');
  // And a world is still asked for with its view, and none of a directed scene's words.
  mockBuilt.length = 0;
  const walked = aWorld();
  await jest.advanceTimersByTimeAsync(5000);
  await walked;
  expect(Object.keys(mockBuilt[0]).sort()).toEqual(['firstFrameImage', 'perspective', 'prompt']);
});

// -- a scene's sound, and its own timeline -------------------------------------------------------------

type Hear = (event: { track?: { kind: string; enabled: boolean; readyState: string } }) => void;

/** A stand-in for the browser's own connection, put where the browser keeps its own. */
class MockConnection {
  static made: MockConnection[] = [];
  hears: Hear[] = [];
  constructor() {
    MockConnection.made.push(this);
  }
  addEventListener(name: string, hear: Hear) {
    if (name === 'track') this.hears.push(hear);
  }
}
const page = globalThis as { RTCPeerConnection?: unknown };

test('a scene’s sound is watched for from before the page joins until it leaves', async () => {
  const before = page.RTCPeerConnection;
  page.RTCPeerConnection = MockConnection;
  MockConnection.made = [];
  try {
    const { scene: world } = await aMoment();
    expect(page.RTCPeerConnection).not.toBe(MockConnection);
    expect(world.hasSound()).toBe(false);
    expect(world.soundNth()).toBe(0);
    // The vendor's code opens its connection, and a sound track arrives on it.
    const opened = new (page.RTCPeerConnection as unknown as new () => MockConnection)();
    expect(opened).toBeInstanceOf(MockConnection);
    const track = { kind: 'audio', enabled: true, readyState: 'live' };
    opened.hears.forEach((hear) => hear({ track }));
    expect(world.hasSound()).toBe(true);
    expect(world.soundNth()).toBe(1);
    opened.hears.forEach((hear) => hear({ track: { kind: 'audio', enabled: true, readyState: 'live' } }));
    expect(world.soundNth()).toBe(2); // a second track, as a scene that goes on after a pause brings
    world.sound(false);
    expect(track.enabled).toBe(false);
    world.sound(true);
    expect(track.enabled).toBe(true);
    await world.leave();
    expect(page.RTCPeerConnection).toBe(MockConnection);
    expect(world.hasSound()).toBe(false);
  } finally {
    page.RTCPeerConnection = before;
  }
});

test('a scene that could not be joined leaves the browser as it was found', async () => {
  const before = page.RTCPeerConnection;
  page.RTCPeerConnection = MockConnection;
  mockKit.joins = false;
  try {
    await expect(aMoment()).rejects.toMatchObject({ code: 'UNAUTHORIZED' });
    expect(page.RTCPeerConnection).toBe(MockConnection);
  } finally {
    mockKit.joins = true;
    page.RTCPeerConnection = before;
  }
});

test('a directed scene’s own timeline of what it was told is handed on as it came, and a world’s is not', async () => {
  const timeline = [{ instruction: 'x', start_time: 8, end_time: 12, status: 'executed' }];
  const moment = await aMoment();
  mockKit.says?.({ user_instructions: timeline });
  expect(moment.watch.onTold).toHaveBeenCalledWith(timeline);
  mockKit.says?.(null);
  expect(moment.watch.onTold).toHaveBeenLastCalledWith(undefined);
  const walked = await aWorld();
  mockKit.says?.({ user_instructions: timeline, character_actions: ['jump'] });
  expect(walked.watch.onTold).not.toHaveBeenCalled();
  expect(walked.watch.onVerbs).toHaveBeenLastCalledWith(['jump']);
});

test('a directed scene is paused and let go on by the kit’s own word, and a refusal is its short code', async () => {
  const { scene } = await aMoment();
  expect(await scene.pause()).toBe('');
  expect(await scene.resume()).toBe('');
  expect(mockTold).toEqual(['(pause)', '(resume)']);
  // The model will not: the page is handed the vendor's code for why, and nothing is thrown.
  mockRefusals.push(Object.assign(new Error('Travel.pause is unavailable in this state'), { code: 'ACTION_UNAVAILABLE' }));
  expect(await scene.pause()).toBe('ACTION_UNAVAILABLE');
  mockRefusals.push(new Error('resumeTravel timeout: playback did not become ready within 30s'));
  expect(await scene.resume()).toBe('unknown');
});

test('the name the vendor gives a place is handed on once the place is there, before the scene begins', async () => {
  mockKit.place = 'wld_9f3c2a7e5b1d4c6f8a0b';
  try {
    const { watch } = await aMoment();
    expect(watch.onPlace).toHaveBeenCalledTimes(1);
    expect(watch.onPlace).toHaveBeenCalledWith('wld_9f3c2a7e5b1d4c6f8a0b');
    const steps = watch.onStep.mock.calls.map(([step]) => step);
    const order = [...watch.onStep.mock.invocationCallOrder, ...watch.onPlace.mock.invocationCallOrder];
    // After "built", and before "started".
    expect(watch.onPlace.mock.invocationCallOrder[0]).toBeGreaterThan(order[steps.indexOf('built')]);
    expect(watch.onPlace.mock.invocationCallOrder[0]).toBeLessThan(order[steps.indexOf('started')]);
    // A model that names no place, or names it with anything but a word, has none handed on.
    for (const none of [undefined, null, '', 7, { id: 'wld_x' }]) {
      mockKit.place = none;
      expect((await aMoment()).watch.onPlace).not.toHaveBeenCalled();
    }
  } finally {
    mockKit.place = undefined;
  }
});

test('a scene is recorded from the picture its page holds and the sound that came for it', async () => {
  // The browser's own recorder and stream, stood in for where the browser keeps them.
  const made: { tracks: unknown[]; kind: string }[] = [];
  const browser = globalThis as Record<string, unknown>;
  const before = { MediaRecorder: browser.MediaRecorder, MediaStream: browser.MediaStream, RTC: page.RTCPeerConnection };
  class Stream {
    constructor(public tracks: unknown[]) {}
  }
  class Recorder {
    static isTypeSupported = (kind: string) => kind === 'video/mp4;codecs=avc1,opus' || kind === 'video/mp4;codecs=avc1';
    state = 'recording';
    ondataavailable: ((event: { data: Blob }) => void) | null = null;
    onstop: (() => void) | null = null;
    onerror = null;
    constructor(stream: Stream, how: { mimeType: string }) {
      made.push({ tracks: stream.tracks, kind: how.mimeType });
    }
    start() {}
    stop() {
      this.state = 'inactive';
      this.ondataavailable?.({ data: new Blob(['the act']) });
      this.onstop?.();
    }
  }
  Object.assign(browser, { MediaRecorder: Recorder, MediaStream: Stream });
  page.RTCPeerConnection = MockConnection;
  try {
    const picture = { kind: 'video' };
    const watch = { onStep: jest.fn(), onTrouble: jest.fn(), onVerbs: jest.fn(), onRefused: jest.fn(), onOver: jest.fn() };
    const scene = await travel({
      go: { jwt: 'a.token.for-one-scene', session: 'sess-1' },
      words: MOMENT,
      video: { srcObject: { getVideoTracks: () => [picture] } },
      still: async () => new Blob(),
      watch,
    });
    // Nothing is handed over by a scene that was not being recorded.
    expect(await scene.recorded()).toBeNull();
    const sound = { kind: 'audio', enabled: true, readyState: 'live' };
    new (page.RTCPeerConnection as unknown as new () => MockConnection)().hears.forEach((hear) => hear({ track: sound }));
    expect(scene.record()).toBe(true);
    expect(made).toEqual([{ tracks: [picture, sound], kind: 'video/mp4;codecs=avc1,opus' }]);
    // Asked again while it records, it is the one recording still.
    expect(scene.record()).toBe(true);
    expect(made).toHaveLength(1);
    const clip = await scene.recorded();
    expect(clip).toBeInstanceOf(Blob);
    expect((clip as Blob).size).toBe(7);
    // And once it is handed over there is nothing more to hand over.
    expect(await scene.recorded()).toBeNull();
    await scene.leave();
    // A page with no picture to record says it cannot.
    const blind = await aMoment();
    expect(blind.scene.record()).toBe(false);
    expect(await blind.scene.recorded()).toBeNull();
  } finally {
    Object.assign(browser, { MediaRecorder: before.MediaRecorder, MediaStream: before.MediaStream });
    page.RTCPeerConnection = before.RTC;
  }
});

