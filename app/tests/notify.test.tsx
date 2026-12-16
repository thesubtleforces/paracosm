import { act, fireEvent, render, screen, waitFor } from '@testing-library/react-native';
import { Linking, Text } from 'react-native';

import SettingsScreen from '@/app/settings';
import StoryScreen from '@/app/story';
import type { Home, PushState, Reply } from '@/lib/api';
import * as push from '@/lib/push';
import { SessionProvider, useSession } from '@/lib/session';

import { type Call, game } from './support';

const mockKept = new Map<string, string>();

jest.mock('@/lib/store', () => ({
  read: async (key: string) => mockKept.get(key) ?? null,
  write: async (key: string, value: string) => {
    mockKept.set(key, value);
  },
  forget: async (key: string) => {
    mockKept.delete(key);
  },
  installSecret: async () => 'f'.repeat(64),
}));
// The phone's own notification code runs only on a phone. Here it is stood in for: what
// the app asks of it, and what the app does with its answers, are what is tested.
jest.mock('@/lib/push', () => ({
  canNotify: true,
  pushPermission: jest.fn(async () => 'ask'),
  askToNotify: jest.fn(async () => 'ExponentPushToken[this-phone]'),
  pushAddress: jest.fn(async () => ''),
  whenNotified: jest.fn(() => () => undefined),
}));
jest.mock('@/lib/apple', () => ({
  canSignInWithApple: jest.fn(async () => false),
  appleIdentityToken: jest.fn(async () => ''),
  declaredAge: jest.fn(async () => ({ is: 'unknown' })),
}));
jest.mock('@/lib/telegram', () => ({ telegramInitData: () => '', startCode: () => '', startParam: () => '' }));
jest.mock('expo-router', () => ({ router: { navigate: jest.fn() } }));
jest.mock('react-native-safe-area-context', () => {
  const { View } = jest.requireActual('react-native');
  return { SafeAreaView: View };
});

const phone = push as jest.Mocked<typeof push>;
/** Whether this build has a phone to tell: true on the iPhone, false in a browser. */
const build = jest.requireMock<{ canNotify: boolean }>('@/lib/push');

const home: Home = {
  version: '0.1.0',
  player: { new: false, stories_finished: 1, plan: 'Visitor', founder: null, linked: ['app'] },
  open: null,
  worlds: [],
  daily: null,
  news: [],
  last_seq: 2,
  words: { welcome: '', adults: '' },
};
const HOME = { status: 200, body: home };
const ADDRESS = 'ExponentPushToken[this-phone]';

function reply(over: Partial<Reply>): Reply {
  return {
    kind: 'notice', text: '', dice: '', status: '', hint: '', say: '', pin: '', title: '', goal: '',
    hero: '', stats: '', round: '', aside: false, toast: '', ask: false, placeholder: '', media: '',
    url: '', open: '', choices: [],
    ...over,
  };
}

const says = (state: Partial<PushState>) => ({
  status: 200,
  body: { open: true, on: false, reminders: false, ...state },
});

/** A table whose story has, or has not, reached its ending. */
function feed(ended: boolean) {
  return {
    status: 200,
    body: {
      last_seq: 2,
      turns: [
        { id: '', seq: 1, status: 'done', reply: reply({ kind: 'scene', text: 'Rain comes sideways off the sea.' }) },
        {
          id: '',
          seq: 2,
          status: 'done',
          reply: reply(ended ? { kind: 'ending', text: 'The lamp turns again.' } : { kind: 'scene', text: 'The stair goes up.' }),
        },
      ],
    },
  };
}

function Ready({ children }: { children: React.ReactNode }) {
  const { state, tapped } = useSession();
  if (state !== 'ready') return <Text testID="state">{state}</Text>;
  return (
    <>
      <Text testID="tapped">{tapped}</Text>
      {children}
    </>
  );
}

async function open(screenToShow: React.ReactNode, answers: Record<string, { status: number; body: unknown }[]>) {
  const made = game(answers);
  await render(
    <SessionProvider api={made.api}>
      <Ready>{screenToShow}</Ready>
    </SessionProvider>,
  );
  return made;
}

const posts = (calls: Call[], path: string) =>
  calls.filter((call) => call.method === 'POST' && call.url.endsWith(path));

beforeEach(() => {
  jest.clearAllMocks();
  mockKept.clear();
  mockKept.set('paracosm.agreed', '1');
  mockKept.set('paracosm.token', 'tok-kept');
  build.canNotify = true;
  phone.pushPermission.mockResolvedValue('ask');
  phone.askToNotify.mockResolvedValue(ADDRESS);
  phone.pushAddress.mockResolvedValue('');
  phone.whenNotified.mockImplementation(() => () => undefined);
});

// -- asking, once, after an ending ------------------------------------------------------------------

test('after a story has ended the app asks once, and yes turns on notifications and reminders', async () => {
  const { calls } = await open(<StoryScreen />, {
    'GET /v1/home': [HOME, HOME],
    'GET /v1/feed?after=0': [feed(true)],
    'GET /v1/push': [says({})],
    'POST /v1/push': [says({ on: true, reminders: true })],
  });
  await screen.findByText('Hear from the game?');
  // It says what a notification can be, and that none carries a story's words.
  expect(screen.getByText(/three things, and nothing else/)).toBeTruthy();
  expect(screen.getByText(/None of a story's words are ever in a notification/)).toBeTruthy();
  expect(phone.askToNotify).not.toHaveBeenCalled(); // the phone asks nothing until they say yes here

  await fireEvent.press(screen.getByTestId('notify-yes'));
  await waitFor(() => expect(screen.queryByText('Hear from the game?')).toBeNull());
  expect(phone.askToNotify).toHaveBeenCalledTimes(1);
  expect(posts(calls, '/v1/push').map((call) => call.body)).toEqual([{ address: ADDRESS, reminders: true }]);
  expect(mockKept.get('paracosm.push.asked')).toBe('1');
});

test('not now asks the phone nothing, tells the game nothing, and is never asked again', async () => {
  const first = await open(<StoryScreen />, {
    'GET /v1/home': [HOME, HOME],
    'GET /v1/feed?after=0': [feed(true)],
    'GET /v1/push': [says({})],
  });
  await fireEvent.press(await screen.findByTestId('notify-no'));
  await waitFor(() => expect(screen.queryByText('Hear from the game?')).toBeNull());
  expect(phone.askToNotify).not.toHaveBeenCalled();
  expect(posts(first.calls, '/v1/push')).toEqual([]);
  expect(mockKept.get('paracosm.push.asked')).toBe('1');
  await screen.unmount();

  // The next time the story screen opens on an ending, nothing is asked, of anyone.
  const second = await open(<StoryScreen />, {
    'GET /v1/home': [HOME, HOME],
    'GET /v1/feed?after=0': [feed(true)],
  });
  await screen.findByText('The lamp turns again.');
  expect(screen.queryByText('Hear from the game?')).toBeNull();
  expect(second.calls.some((call) => call.url.endsWith('/v1/push'))).toBe(false);
});

test('saying no on the phone itself turns nothing on, and the card does not come back', async () => {
  phone.askToNotify.mockResolvedValue('');
  const { calls } = await open(<StoryScreen />, {
    'GET /v1/home': [HOME, HOME],
    'GET /v1/feed?after=0': [feed(true)],
    'GET /v1/push': [says({})],
  });
  await fireEvent.press(await screen.findByTestId('notify-yes'));
  await waitFor(() => expect(screen.queryByText('Hear from the game?')).toBeNull());
  expect(posts(calls, '/v1/push')).toEqual([]);
  expect(mockKept.get('paracosm.push.asked')).toBe('1');
});

test('nothing is asked before a story has ended', async () => {
  const { calls } = await open(<StoryScreen />, {
    'GET /v1/home': [HOME, HOME],
    'GET /v1/feed?after=0': [feed(false)],
  });
  await screen.findByText('The stair goes up.');
  expect(screen.queryByText('Hear from the game?')).toBeNull();
  expect(phone.pushPermission).not.toHaveBeenCalled();
  expect(calls.some((call) => call.url.endsWith('/v1/push'))).toBe(false);
});

test.each([
  ['the game tells no phones', 'ask', { open: false }],
  ['this phone is already told', 'ask', { on: true }],
  ['the phone has said yes already', 'granted', {}],
  ['the phone has said no already', 'denied', {}],
] as const)('nothing is asked when %s', async (_why, permission, state) => {
  phone.pushPermission.mockResolvedValue(permission);
  await open(<StoryScreen />, {
    'GET /v1/home': [HOME, HOME],
    'GET /v1/feed?after=0': [feed(true)],
    'GET /v1/push': [says(state)],
  });
  await screen.findByText('The lamp turns again.');
  await waitFor(() => expect(phone.pushPermission).toHaveBeenCalled());
  expect(screen.queryByText('Hear from the game?')).toBeNull();
  expect(phone.askToNotify).not.toHaveBeenCalled();
});

test('in a browser nothing is asked and nothing is offered', async () => {
  build.canNotify = false;
  const { calls } = await open(
    <>
      <StoryScreen />
      <SettingsScreen />
    </>,
    {
      'GET /v1/home': [HOME, HOME, HOME],
      'GET /v1/feed?after=0': [feed(true)],
      'POST /v1/turns': [{ status: 200, body: { id: 'x', status: 'done', reply: reply({ kind: 'card', text: 'You: a Visitor.' }) } }],
    },
  );
  await screen.findByText('The lamp turns again.');
  await screen.findByText('You: a Visitor.');
  expect(screen.queryByText('Hear from the game?')).toBeNull();
  expect(screen.queryByText('Notifications')).toBeNull();
  expect(calls.some((call) => call.url.endsWith('/v1/push'))).toBe(false);
});

// -- each time the app opens ------------------------------------------------------------------------

test('a phone that has said yes tells the game where it can be told, and nobody is asked', async () => {
  phone.pushAddress.mockResolvedValue(ADDRESS);
  const { calls } = await open(<Text>open</Text>, {
    'GET /v1/home': [HOME],
    'POST /v1/push': [says({ on: true })],
  });
  await screen.findByText('open');
  await waitFor(() =>
    expect(posts(calls, '/v1/push').map((call) => call.body)).toEqual([{ address: ADDRESS, reminders: false }]),
  );
  expect(phone.askToNotify).not.toHaveBeenCalled();
});

test('a phone that has not said yes tells the game nothing', async () => {
  const { calls } = await open(<Text>open</Text>, { 'GET /v1/home': [HOME] });
  await screen.findByText('open');
  await waitFor(() => expect(phone.pushAddress).toHaveBeenCalled());
  expect(posts(calls, '/v1/push')).toEqual([]);
});

// -- when one arrives --------------------------------------------------------------------------------

test('one that arrives while the app is open brings what the game said, and one that is tapped opens the story', async () => {
  let heard: (what: string, opened: boolean) => void = () => undefined;
  phone.whenNotified.mockImplementation((listener) => {
    heard = listener;
    return () => undefined;
  });
  const answer = {
    status: 200,
    body: {
      last_seq: 3,
      turns: [{ id: '', seq: 3, status: 'done', reply: reply({ aside: true, text: 'A note from the maker of the game:\n\nFixed.' }) }],
    },
  };
  await open(<StoryScreen />, {
    'GET /v1/home': [HOME, HOME],
    'GET /v1/feed?after=0': [feed(false)],
    'GET /v1/feed?after=2': [answer],
    'GET /v1/feed?after=3': [{ status: 200, body: { last_seq: 3, turns: [] } }],
  });
  await screen.findByText('The stair goes up.');
  expect(screen.queryByText(/A note from the maker/)).toBeNull();

  await act(async () => heard('answer', false));
  await screen.findByText(/A note from the maker of the game/);
  expect(screen.getByTestId('tapped').props.children).toBe(''); // nothing was tapped: nothing moves

  await act(async () => heard('answer', true));
  await waitFor(() => expect(screen.getByTestId('tapped').props.children).toBe('answer'));
});

// -- Settings ----------------------------------------------------------------------------------------

const settings = (state: Partial<PushState>) => ({
  'GET /v1/home': [HOME, HOME],
  'POST /v1/turns': [{ status: 200, body: { id: 'x', status: 'done', reply: reply({ kind: 'card', text: 'You: a Visitor.' }) } }],
  'GET /v1/push': [says(state)],
});

test('Settings says whether this phone is told, and one button turns it off', async () => {
  phone.pushPermission.mockResolvedValue('granted');
  const { calls } = await open(<SettingsScreen />, {
    ...settings({ on: true, reminders: true }),
    'POST /v1/push/off': [says({ on: false, reminders: true })],
  });
  await screen.findByText('Notifications');
  await waitFor(() => expect(screen.getByTestId('notify-state').props.children).toMatch(/on, with reminders/));
  await fireEvent.press(screen.getByTestId('notify-off'));
  await waitFor(() => expect(screen.getByTestId('notify-state').props.children).toBe('They are off.'));
  expect(posts(calls, '/v1/push/off')).toHaveLength(1);
  expect(screen.getByTestId('notify-said').props.children).toBe('Off. This phone will be told nothing.');
});

test('Settings turns them on without touching reminders', async () => {
  const { calls } = await open(<SettingsScreen />, {
    ...settings({}),
    'POST /v1/push': [says({ on: true })],
  });
  const turnOn = await screen.findByTestId('notify-on');
  phone.pushPermission.mockResolvedValue('granted'); // what the phone says once they have said yes
  await fireEvent.press(turnOn);
  await waitFor(() =>
    expect(screen.getByTestId('notify-state').props.children).toMatch(/on, without reminders/),
  );
  expect(posts(calls, '/v1/push').map((call) => call.body)).toEqual([{ address: ADDRESS, reminders: false }]);
});

test('when the phone itself has them turned off, Settings says where to turn them on', async () => {
  phone.pushPermission.mockResolvedValue('denied');
  const openSettings = jest.spyOn(Linking, 'openSettings').mockResolvedValue();
  const { calls } = await open(<SettingsScreen />, settings({}));
  await fireEvent.press(await screen.findByTestId('notify-on'));
  await waitFor(() =>
    expect(screen.getByTestId('notify-said').props.children).toMatch(/turned off in this phone's own Settings/),
  );
  expect(phone.askToNotify).not.toHaveBeenCalled();
  expect(posts(calls, '/v1/push')).toEqual([]);
  await fireEvent.press(screen.getByLabelText("Open this phone's Settings"));
  expect(openSettings).toHaveBeenCalled();
});

test('where the game tells no phones, Settings does not speak of notifications', async () => {
  await open(<SettingsScreen />, settings({ open: false }));
  await screen.findByText('You: a Visitor.');
  await waitFor(() => expect(phone.pushPermission).toHaveBeenCalled());
  expect(screen.queryByText('Notifications')).toBeNull();
});
