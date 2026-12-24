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

// The kit is packed for a browser's bundler and has no form this test runner can load:
// it is stood in for by name.
jest.mock(
  '@reactor-models/happy-oyster',
  () => ({
    HappyOysterModel: class {
      worldState = { phase: 'ready' };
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

beforeEach(() => {
  mockHeld.length = 0;
  mockRefusals.length = 0;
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
