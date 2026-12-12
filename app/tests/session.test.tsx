import { fireEvent, render, screen, waitFor } from '@testing-library/react-native';
import { Text } from 'react-native';

import { Consent } from '@/components/consent';
import { Api } from '@/lib/api';
import { SessionProvider, useSession } from '@/lib/session';

const mockKept = new Map<string, string>();
const mockTelegram = { initData: '', startCode: '' };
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
}));
jest.mock('expo-router', () => ({ router: { navigate: jest.fn() } }));
jest.mock('react-native-safe-area-context', () => {
  const { View } = jest.requireActual('react-native');
  return { SafeAreaView: View };
});

type Call = { url: string; method: string; body: Record<string, unknown> | undefined; auth: string };

/** A game that answers by route, and remembers what it was asked. */
function game(answers: Record<string, { status: number; body: unknown }[]>) {
  const calls: Call[] = [];
  const fetcher = (async (url: string, init: RequestInit) => {
    const method = init.method ?? 'GET';
    const headers = init.headers as Record<string, string>;
    calls.push({
      url,
      method,
      body: init.body ? JSON.parse(String(init.body)) : undefined,
      auth: headers.Authorization ?? '',
    });
    const answer = answers[`${method} ${url.replace('http://game', '')}`]?.shift();
    if (!answer) throw new TypeError('no connection');
    return { ok: answer.status < 400, status: answer.status, json: async () => answer.body } as Response;
  }) as unknown as typeof fetch;
  return { api: new Api('http://game', fetcher), calls };
}

function Probe() {
  const { state, inTelegram, problem, code } = useSession();
  if (state === 'consent') return <Consent />;
  const said = [state, inTelegram ? 'in telegram' : '', state === 'ready' ? code : '', problem];
  return <Text testID="state">{said.filter(Boolean).join(' | ')}</Text>;
}

async function open(api: Api) {
  await render(
    <SessionProvider api={api}>
      <Probe />
    </SessionProvider>,
  );
}

beforeEach(() => {
  mockKept.clear();
  mockTelegram.initData = '';
  mockTelegram.startCode = '';
});

test('before the player agrees, nothing is sent anywhere, and the first screen names who their words go to', async () => {
  const { api, calls } = game({});
  await open(api);
  await waitFor(() => screen.getByTestId('agree'));
  expect(calls).toEqual([]);
  expect(screen.getByText('An AI writes the story.')).toBeTruthy();
  expect(screen.getByText(/Anthropic/)).toBeTruthy();
  expect(screen.getByText(/OpenRouter/)).toBeTruthy();
  expect(screen.getByText(/sent to fal/)).toBeTruthy();
  expect(screen.getByText('I agree, and I am 18 or over')).toBeTruthy();
});

test('one tap agrees, and this install signs in with a secret of its own and the code it was opened with', async () => {
  mockTelegram.startCode = 's_card123';
  const { api, calls } = game({
    'POST /v1/session/device': [{ status: 200, body: { token: 'tok-1', new: true } }],
  });
  await open(api);
  await fireEvent.press(await waitFor(() => screen.getByTestId('agree')));
  await waitFor(() => expect(screen.getByTestId('state').props.children).toBe('ready | s_card123'));
  expect(calls).toHaveLength(1);
  expect(calls[0].body).toEqual({ install: SECRET, source: 's_card123' });
  expect(mockKept.get('paracosm.agreed')).toBe('1');
  expect(mockKept.get('paracosm.token')).toBe('tok-1');
  expect(api.token).toBe('tok-1');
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
  expect(calls).toHaveLength(1);
  expect(calls[0].body).toEqual({ init_data: mockTelegram.initData });
  expect(mockKept.has('paracosm.token')).toBe(false); // a Telegram session is not kept on the device
  expect(mockKept.has('paracosm.install')).toBe(false);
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
