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
const mockKit: { phase: string; accepts: boolean } = { phase: 'ready', accepts: true };

// The kit is packed for a browser's bundler and has no form this test runner can load:
// it is stood in for by name.
jest.mock(
  '@reactor-models/happy-oyster',
  () => ({
    HappyOysterModel: class {
      worldState = { phase: mockKit.phase };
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
      onTravelState() {}
      onTravelStatusChanged() {}
      onPhaseChanged() {}
      async connect() {}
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
  const watch = { onStep: jest.fn(), onTrouble: jest.fn(), onVerbs: jest.fn(), onRefused: jest.fn(), onOver: jest.fn() };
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
  const watch = { onStep: jest.fn(), onTrouble: jest.fn(), onVerbs: jest.fn(), onRefused: jest.fn(), onOver: jest.fn() };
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
