import { fireEvent, render, screen, waitFor } from '@testing-library/react-native';
import { Linking, Platform, Text } from 'react-native';

import { Consent } from '@/components/consent';
import { Landing } from '@/components/landing';
import type { Api } from '@/lib/api';
import { pastedCode } from '@/lib/invite';
import { SessionProvider, useSession } from '@/lib/session';

import { game } from './support';

const mockKept = new Map<string, string>();
const mockTelegram = { initData: '', startCode: '', startParam: '' };
const SECRET = 'f'.repeat(64);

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
jest.mock('@/lib/telegram', () => ({
  telegramInitData: () => mockTelegram.initData,
  startCode: () => mockTelegram.startCode,
  startParam: () => mockTelegram.startParam,
}));
jest.mock('expo-router', () => ({ router: { navigate: jest.fn() } }));
jest.mock('react-native-safe-area-context', () => {
  const { View } = jest.requireActual('react-native');
  return { SafeAreaView: View };
});

function Probe() {
  const { state, inTelegram, problem, code, table } = useSession();
  if (state === 'consent') return <Consent />;
  if (state === 'landing') return <Landing />;
  const said = [state, inTelegram ? 'in telegram' : '', table, state === 'ready' ? code : '', problem];
  return <Text testID="state">{said.filter(Boolean).join(' | ')}</Text>;
}

async function open(api: Api) {
  await render(
    <SessionProvider api={api}>
      <Probe />
    </SessionProvider>,
  );
}

const OPEN = { status: 200, body: { version: '0.1.0', telegram: 'https://t.me/the_bot', ios: '', devices: true } };
const SHUT = { status: 200, body: { ...OPEN.body, devices: false } };

beforeEach(() => {
  mockKept.clear();
  mockTelegram.initData = '';
  mockTelegram.startCode = '';
  mockTelegram.startParam = '';
});

test('before the player agrees, nothing of theirs is sent anywhere, and the first screen names who their words go to', async () => {
  const { api, calls } = game({ 'GET /v1/site': [OPEN] });
  await open(api);
  await waitFor(() => screen.getByTestId('agree'));
  // All that has been asked is where the game can be played: no secret, no session, no words.
  expect(calls).toEqual([{ url: 'http://game/v1/site', method: 'GET', body: undefined, auth: '' }]);
  expect(mockKept.size).toBe(0);
  expect(screen.getByText('An AI writes the story.')).toBeTruthy();
  expect(screen.getByText(/Anthropic/)).toBeTruthy();
  expect(screen.getByText(/OpenRouter/)).toBeTruthy();
  expect(screen.getByText(/sent to fal/)).toBeTruthy();
  expect(screen.getByText('Sit down (I agree, and I am 18 or over)')).toBeTruthy();
});

test('the first screen opens on two lines of a story, and says the promise and what an AI does in plain words', async () => {
  const { api } = game({ 'GET /v1/site': [OPEN] });
  await open(api);
  await waitFor(() => screen.getByTestId('agree'));
  // The game is met as a story already begun, not as a list of what it has.
  expect(screen.getByTestId('epigraph').props.children).toBe('The ferryman said three coins.\nYou have two.');
  expect(screen.getByTestId('the-word').props.children).toBe('n. a richly detailed imaginary world.');
  expect(screen.getByTestId('promise').props.children).toBe('Many endings. Find yours.');
  expect(screen.getByText('An AI writes the story.')).toBeTruthy(); // plain, and still there
  expect(screen.queryByText(/real dice, it plays fair/)).toBeNull(); // the list of features is gone
});

test('the front page says the game\u2019s own words where the game sends them', async () => {
  const os = jest.replaceProperty(Platform, 'OS', 'web');
  const words = {
    opening: 'Twelve of you hold the bridge. Across the river they are still lighting campfires.',
    welcome: 'There you are. I\u2019m the Game Master: an AI, which you should know.',
    word: 'n. a world.',
    promise: 'Several endings. One is yours.',
    promise_more: 'Luck has a say.',
    plain: 'An AI writes it. Adults only.',
  };
  const { api } = game({ 'GET /v1/site': [{ status: 200, body: { ...SHUT.body, words } }] });
  await open(api);
  await waitFor(() => screen.getByTestId('play-telegram'));
  expect(screen.getByTestId('epigraph').props.children).toBe(
    'Twelve of you hold the bridge.\nAcross the river they are still lighting campfires.',
  );
  expect(screen.getByTestId('front-welcome').props.children).toBe(words.welcome);
  expect(screen.getByTestId('promise').props.children).toBe(words.promise);
  expect(screen.getByTestId('the-word').props.children).toBe(words.word);
  expect(screen.getByText(/^Luck has a say\. Take a story from the shelf/)).toBeTruthy();
  expect(screen.getByText('An AI writes it. Adults only.')).toBeTruthy();
  os.restore();
});

test('one tap agrees, and this install signs in with a secret of its own and the code it was opened with', async () => {
  mockTelegram.startCode = 's_card123';
  const { api, calls } = game({
    'GET /v1/site': [OPEN],
    'POST /v1/session/device': [{ status: 200, body: { token: 'tok-1', new: true } }],
  });
  await open(api);
  await fireEvent.press(await waitFor(() => screen.getByTestId('agree')));
  await waitFor(() => expect(screen.getByTestId('state').props.children).toBe('ready | s_card123'));
  expect(calls).toHaveLength(2);
  expect(calls[1].body).toEqual({ install: SECRET, source: 's_card123' });
  expect(mockKept.get('paracosm.agreed')).toBe('1');
  expect(mockKept.get('paracosm.token')).toBe('tok-1');
  expect(api.token).toBe('tok-1');
});

test('in a browser, where the app is not open yet, a visitor gets the front page: where to play, and nothing asked of them', async () => {
  const os = jest.replaceProperty(Platform, 'OS', 'web');
  const opened = jest.spyOn(Linking, 'openURL').mockResolvedValue(undefined);
  const { api, calls } = game({ 'GET /v1/site': [SHUT] });
  await open(api);
  await fireEvent.press(await waitFor(() => screen.getByTestId('play-telegram')));
  expect(opened).toHaveBeenCalledWith('https://t.me/the_bot');
  expect(screen.queryByTestId('agree')).toBeNull();
  expect(screen.queryByTestId('get-iphone')).toBeNull(); // no App Store address has been set
  expect(screen.queryByTestId('invitation')).toBeNull(); // in a browser an invitation is a link
  expect(screen.getByText('An AI writes the story. This game is for adults.')).toBeTruthy();
  // An older game sends no words of its own: the page says the same ones from its own copy.
  expect(screen.getByTestId('epigraph').props.children).toBe('The ferryman said three coins.\nYou have two.');
  expect(screen.getByTestId('front-welcome').props.children).toMatch(/^There you are\. I'm the Game Master: an AI, which you should know\./);
  expect(screen.getByTestId('promise').props.children).toBe('Many endings. Find yours.');
  expect(calls.map((call) => call.url)).toEqual(['http://game/v1/site']); // nobody was signed in
  expect(mockKept.size).toBe(0);
  opened.mockRestore();
  os.restore();
});

test('on a phone, where the app is not open yet, the front page takes an invitation and sends nobody elsewhere', async () => {
  const { api, calls } = game({
    'GET /v1/site': [SHUT, SHUT],
    'POST /v1/session/device': [{ status: 200, body: { token: 'tok-guest', new: true } }],
  });
  await open(api);
  await waitFor(() => screen.getByTestId('invitation'));
  // The app is the place to play: it does not point at another one.
  expect(screen.queryByTestId('play-telegram')).toBeNull();
  expect(screen.queryByTestId('get-iphone')).toBeNull();
  // What holds no invitation is said to hold none, and nothing is sent anywhere.
  await fireEvent.changeText(screen.getByTestId('invitation'), 'please let me in');
  await fireEvent.press(screen.getByTestId('use-invitation'));
  expect(screen.getByTestId('invitation-note')).toBeTruthy();
  expect(calls.map((call) => call.url)).toEqual(['http://game/v1/site']);
  // The whole link it came in will do: the code is found in it.
  await fireEvent.changeText(screen.getByTestId('invitation'), ' https://t.me/the_bot?start=inv-abc123 ');
  await fireEvent.press(screen.getByTestId('use-invitation'));
  await fireEvent.press(await waitFor(() => screen.getByTestId('agree')));
  await waitFor(() => expect(screen.getByTestId('state').props.children).toBe('ready | inv-abc123'));
  expect(calls[calls.length - 1].body).toEqual({ install: SECRET, source: 'inv-abc123' });
});

test('on a phone, an invitation the game will not take is answered on the same screen, and another can be tried', async () => {
  const refusal = { error: 'devices_closed', message: 'that invitation has been used, or has ended' };
  const { api, calls } = game({
    'GET /v1/site': [SHUT, SHUT, SHUT],
    'POST /v1/session/device': [
      { status: 403, body: refusal },
      { status: 200, body: { token: 'tok-second', new: true } },
    ],
  });
  await open(api);
  await fireEvent.changeText(await waitFor(() => screen.getByTestId('invitation')), 'inv-used');
  await fireEvent.press(screen.getByTestId('use-invitation'));
  await fireEvent.press(await waitFor(() => screen.getByTestId('agree')));
  await waitFor(() => screen.getByTestId('landing-note'));
  expect(screen.getByTestId('landing-note').props.children).toBe(
    'That invitation has already been used, or has ended.',
  );
  await fireEvent.changeText(screen.getByTestId('invitation'), 'inv-good');
  await fireEvent.press(screen.getByTestId('use-invitation'));
  // They agreed already, and are not asked twice.
  await waitFor(() => expect(screen.getByTestId('state').props.children).toBe('ready | inv-good'));
  expect(calls[calls.length - 1].body).toEqual({ install: SECRET, source: 'inv-good' });
});

test('a phone opened by a link of its own carries the invitation in it', async () => {
  const opened = jest.spyOn(Linking, 'getInitialURL').mockResolvedValue('paracosm://?s=inv-linked');
  const { api, calls } = game({
    'GET /v1/site': [SHUT],
    'POST /v1/session/device': [{ status: 200, body: { token: 'tok-linked', new: true } }],
  });
  await open(api);
  await fireEvent.press(await waitFor(() => screen.getByTestId('agree')));
  await waitFor(() => expect(screen.getByTestId('state').props.children).toBe('ready | inv-linked'));
  expect(calls[1].body).toEqual({ install: SECRET, source: 'inv-linked' });
  opened.mockRestore();
});

test('an invitation is found in whatever it was sent as, and in nothing else', () => {
  expect(pastedCode('inv-abc123')).toBe('inv-abc123');
  expect(pastedCode('  inv-Ab_9-z\n')).toBe('inv-Ab_9-z');
  expect(pastedCode('https://play.example/?s=inv-abc123')).toBe('inv-abc123');
  expect(pastedCode('https://t.me/the_bot?start=inv-abc123')).toBe('inv-abc123');
  expect(pastedCode('Here you go: inv-abc123, see you there')).toBe('inv-abc123');
  expect(pastedCode('')).toBe('');
  expect(pastedCode('s_card123')).toBe('');
  expect(pastedCode('invitation please')).toBe('');
});

test('an invitation in the address opens the first screen even where the app is not open yet', async () => {
  mockTelegram.startCode = 'inv-abc123';
  const { api, calls } = game({
    'GET /v1/site': [SHUT],
    'POST /v1/session/device': [{ status: 200, body: { token: 'tok-guest', new: true } }],
  });
  await open(api);
  await fireEvent.press(await waitFor(() => screen.getByTestId('agree')));
  await waitFor(() => expect(screen.getByTestId('state').props.children).toBe('ready | inv-abc123'));
  expect(calls[1].body).toEqual({ install: SECRET, source: 'inv-abc123' });
});

test('an invitation that has been used leads back to the front page, with the reason', async () => {
  mockTelegram.startCode = 'inv-used';
  const refusal = { error: 'devices_closed', message: 'that invitation has been used, or has ended' };
  const { api } = game({
    'GET /v1/site': [SHUT, SHUT],
    'POST /v1/session/device': [{ status: 403, body: refusal }],
  });
  await open(api);
  await fireEvent.press(await waitFor(() => screen.getByTestId('agree')));
  await waitFor(() => screen.getByTestId('landing-note'));
  expect(screen.getByTestId('landing-note').props.children).toBe(
    'That invitation has already been used, or has ended.',
  );
  expect(mockKept.has('paracosm.token')).toBe(false);
});

test('a player who comes back is not asked again and is not signed in a second time', async () => {
  mockKept.set('paracosm.agreed', '1');
  mockKept.set('paracosm.token', 'tok-kept');
  const { api, calls } = game({ 'GET /v1/home': [{ status: 200, body: {} }] });
  await open(api);
  await waitFor(() => expect(screen.getByTestId('state').props.children).toBe('ready'));
  expect(calls.map((call) => `${call.method} ${call.url} ${call.auth}`)).toEqual([
    'GET http://game/v1/home Bearer tok-kept',
  ]);
});

test('a session the game no longer knows is replaced without a word, by the same install', async () => {
  mockKept.set('paracosm.agreed', '1');
  mockKept.set('paracosm.token', 'tok-old');
  const { api, calls } = game({
    'GET /v1/home': [{ status: 401, body: { error: 'signed_out', message: 'Sign in again.' } }],
    'POST /v1/session/device': [{ status: 200, body: { token: 'tok-new', new: false } }],
  });
  await open(api);
  await waitFor(() => expect(screen.getByTestId('state').props.children).toBe('ready'));
  expect(calls.map((call) => `${call.method} ${call.url}`)).toEqual([
    'GET http://game/v1/home',
    'POST http://game/v1/session/device',
  ]);
  expect(calls[1].body).toEqual({ install: SECRET, source: '' });
  expect(mockKept.get('paracosm.token')).toBe('tok-new');
});

test("inside Telegram, Telegram's signed data signs the player in and no agreement is asked for here", async () => {
  mockTelegram.initData = 'query_id=1&user=%7B%22id%22%3A42%7D&hash=abc';
  const { api, calls } = game({
    'POST /v1/session/telegram': [{ status: 200, body: { token: 'tok-tg', new: false } }],
  });
  await open(api);
  await waitFor(() => expect(screen.getByTestId('state').props.children).toBe('ready | in telegram'));
  expect(calls).toHaveLength(1); // not even the front page's question: Telegram is the way in
  expect(calls[0].body).toEqual({ init_data: mockTelegram.initData });
  expect(mockKept.has('paracosm.token')).toBe(false); // a Telegram session is not kept on the device
  expect(mockKept.has('paracosm.install')).toBe(false);
});

test("opened from a group's chat, the app knows which table it was opened at", async () => {
  mockTelegram.initData = 'query_id=1&user=%7B%22id%22%3A42%7D&start_param=tb_0123456789abcdef&hash=abc';
  mockTelegram.startParam = 'tb_0123456789abcdef';
  const { api } = game({
    'POST /v1/session/telegram': [{ status: 200, body: { token: 'tok-tg', new: false } }],
  });
  await open(api);
  await waitFor(() =>
    expect(screen.getByTestId('state').props.children).toBe('ready | in telegram | tb_0123456789abcdef'),
  );
});

test('when the game cannot be reached, the player is told so in plain words', async () => {
  mockKept.set('paracosm.agreed', '1');
  const { api } = game({});
  await open(api);
  await waitFor(() =>
    expect(screen.getByTestId('state').props.children).toBe(
      'failed | The game cannot be reached just now. Check your connection.',
    ),
  );
});
