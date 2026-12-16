import { fireEvent, render, screen, waitFor } from '@testing-library/react-native';
import { router } from 'expo-router';
import { Linking, Platform, Text } from 'react-native';

import SettingsScreen from '@/app/settings';
import StoryScreen from '@/app/story';
import SupportPage from '@/app/support';
import type { Home, Reply } from '@/lib/api';
import * as apple from '@/lib/apple';
import { SessionProvider, useSession } from '@/lib/session';

import { game } from './support';

const mockKept = new Map<string, string>();

jest.mock('@/lib/store', () => ({
  read: async (key: string) => mockKept.get(key) ?? null,
  write: async (key: string, value: string) => {
    mockKept.set(key, value);
  },
  forget: async (key: string) => {
    mockKept.delete(key);
  },
  installSecret: async () => {
    mockKept.set('paracosm.install', 'f'.repeat(64));
    return 'f'.repeat(64);
  },
}));
// What only a phone can say is stood in for: what the app does with the answer is tested.
jest.mock('@/lib/apple', () => ({
  canSignInWithApple: jest.fn(async () => true),
  appleIdentityToken: jest.fn(async () => 'apple.signed.token'),
  declaredAge: jest.fn(async () => ({ is: 'unknown' })),
}));
jest.mock('@/components/apple-button', () => {
  const { Pressable, Text: Words } = jest.requireActual('react-native');
  return {
    AppleButton: ({ onPress }: { onPress: () => void }) => (
      <Pressable testID="apple" accessibilityRole="button" onPress={onPress}>
        <Words>Sign in with Apple</Words>
      </Pressable>
    ),
  };
});
jest.mock('@/lib/telegram', () => ({ telegramInitData: () => '', startCode: () => '', startParam: () => '' }));
jest.mock('expo-router', () => ({ router: { navigate: jest.fn() } }));
jest.mock('react-native-safe-area-context', () => {
  const { View } = jest.requireActual('react-native');
  return { SafeAreaView: View };
});

const phone = apple as jest.Mocked<typeof apple>;

const home: Home = {
  version: '0.1.0',
  player: { new: false, stories_finished: 1, plan: 'Visitor', founder: null, linked: ['app'] },
  open: { title: 'The Drowned Light', goal: 'Relight the lamp', status: 'Chapter 1 of 3', turn: 2, form: 'short', place: '' },
  worlds: [],
  daily: null,
  news: [],
  last_seq: 2,
  words: { welcome: '', adults: '' },
};
const HOME = { status: 200, body: home };
const SITE = { status: 200, body: { version: '0.1.0', telegram: 'https://t.me/the_bot', ios: '', devices: true } };

function reply(over: Partial<Reply>): Reply {
  return {
    kind: 'notice', text: '', dice: '', status: '', hint: '', say: '', pin: '', title: '', goal: '',
    hero: '', stats: '', round: '', aside: false, toast: '', ask: false, placeholder: '', media: '',
    url: '', open: '', choices: [],
    ...over,
  };
}

function done(over: Partial<Reply>, seq?: number) {
  return { status: 200, body: { id: 'x', seq, status: 'done', reply: reply(over) } };
}

function Ready({ children }: { children: React.ReactNode }) {
  const { state, problem } = useSession();
  if (state === 'ready') return <>{children}</>;
  return <Text testID="state">{[state, problem].filter(Boolean).join(' | ')}</Text>;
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

beforeEach(() => {
  jest.clearAllMocks();
  mockKept.clear();
  mockKept.set('paracosm.agreed', '1');
  mockKept.set('paracosm.token', 'tok-kept');
  mockKept.set('paracosm.install', 'f'.repeat(64));
  phone.canSignInWithApple.mockResolvedValue(true);
  phone.appleIdentityToken.mockResolvedValue('apple.signed.token');
  phone.declaredAge.mockResolvedValue({ is: 'unknown' });
});

// -- deleting -----------------------------------------------------------------------------------

test('deleting the account clears everything the app kept on the device', async () => {
  const yes = { key: 'delete:yes', label: 'Delete everything', emoji: '🗑', url: '', data: 'c1:0:delete:yes' };
  await open(<SettingsScreen />, {
    'GET /v1/home': [HOME],
    'GET /v1/site': [SITE],
    'POST /v1/turns': [
      done({ kind: 'card', text: 'You: a Visitor.' }),
      done({ kind: 'card', text: 'This deletes your stories and your account for good.', choices: [yes] }),
      done({ text: 'Your stories and your account are being deleted now.', open: 'deleted' }),
    ],
  });
  // It says, before anything is deleted, what deleting cannot do.
  await screen.findByText(/A plan bought in the App Store is not ended by deleting/);
  await fireEvent.press(screen.getByLabelText('Delete my account and everything in it'));
  await fireEvent.press(await screen.findByTestId('choice-delete:yes'));
  await waitFor(() => expect(router.navigate).toHaveBeenCalledWith('/'));
  // The sign-in, the install's own secret, and what was agreed to: all gone.
  expect([...mockKept.keys()]).toEqual([]);
  // So the next thing it is, is a first screen: it asks nothing of a deleted account.
  await screen.findByTestId('state');
  expect(screen.getByTestId('state').props.children).toMatch(/^consent|^landing/);
});

// -- reporting a scene ----------------------------------------------------------------------------

test('every scene can be reported from where it is read, and the player chooses what is sent', async () => {
  const attach = { key: 'report:scene', label: 'Attach the scene and send', emoji: '', url: '', data: 'c1:0:report:scene' };
  const { calls } = await open(<StoryScreen />, {
    'GET /v1/home': [HOME, HOME],
    'GET /v1/feed?after=0': [
      {
        status: 200,
        body: {
          last_seq: 2,
          turns: [
            { id: '', seq: 1, status: 'done', reply: reply({ kind: 'ending', text: 'Rain comes sideways off the sea.' }) },
            // What follows an ending is a card to pass on: the scene can still be reported.
            { id: '', seq: 2, status: 'done', reply: reply({ kind: 'card', aside: true, text: 'A card to pass on' }) },
          ],
        },
      },
    ],
    'GET /v1/feed?after=2': [{ status: 200, body: { last_seq: 2, turns: [] } }, { status: 200, body: { last_seq: 2, turns: [] } }],
    'POST /v1/turns': [done({ kind: 'card', aside: true, text: 'Report the last scene? I can attach the scene.', choices: [attach] })],
  });
  await screen.findByText('Rain comes sideways off the sea.');
  await fireEvent.press(screen.getByTestId('report'));
  await screen.findByText('Report the last scene? I can attach the scene.');
  expect(calls.find((call) => call.method === 'POST')?.body).toMatchObject({ kind: 'command', name: 'report' });
  expect(screen.getByTestId('choice-report:scene')).toBeTruthy();
});

// -- a way to write to a person ---------------------------------------------------------------------

test('the help page gives the address the maker set, and none when there is none', async () => {
  const withAddress = { status: 200, body: { ...SITE.body, legal: { contact: 'hello@paracosm.example' } } };
  await open(<SupportPage />, { 'GET /v1/home': [HOME], 'GET /v1/site': [withAddress] });
  await fireEvent.press(await screen.findByTestId('write'));
  expect(Linking.openURL).toHaveBeenCalledWith('mailto:hello@paracosm.example');
  expect(screen.getByText(/Report this scene/)).toBeTruthy();
});

test('on a phone the help page speaks of the app alone, and in a browser of both places', async () => {
  const site = { status: 200, body: { ...SITE.body, legal: { contact: 'hello@paracosm.example' } } };
  await open(<SupportPage />, { 'GET /v1/home': [HOME], 'GET /v1/site': [site] });
  await screen.findByTestId('write');
  expect(screen.queryByText(/Telegram/)).toBeNull();
  expect(screen.getByText(/More, then Settings/)).toBeTruthy();
  await screen.unmount();
  const os = jest.replaceProperty(Platform, 'OS', 'web');
  await open(<SupportPage />, { 'GET /v1/home': [HOME], 'GET /v1/site': [site] });
  await screen.findByTestId('write');
  expect(screen.getAllByText(/Telegram/).length).toBeGreaterThan(0);
  os.restore();
});

test('until an address is set, the help page offers the ways that work', async () => {
  const unset = { status: 200, body: { ...SITE.body, legal: { contact: '/support in the game' } } };
  await open(<SupportPage />, { 'GET /v1/home': [HOME], 'GET /v1/site': [unset] });
  await screen.findByText(/A\s+person reads every note and answers/);
  expect(screen.queryByTestId('write')).toBeNull();
});

// -- Sign in with Apple -----------------------------------------------------------------------------

/** What the Settings screen asks of the game as it opens. Fresh each time: answers are used up. */
const settings = () => ({
  'GET /v1/home': [HOME, HOME],
  'POST /v1/turns': [done({ kind: 'card', text: 'You: a Visitor.' }), done({ kind: 'card', text: 'You: a Visitor.' })],
  'GET /v1/session/nonce': [{ status: 200, body: { nonce: 'made-for-this-install' } }],
});

test('an account is kept with an Apple ID, and Apple is asked for nothing but its answer', async () => {
  const { calls } = await open(<SettingsScreen />, {
    ...settings(),
    'POST /v1/session/apple': [{ status: 200, body: { kept: true, found: false } }],
  });
  await fireEvent.press(await screen.findByTestId('apple'));
  await screen.findByText(/This account is kept with your Apple ID/);
  expect(phone.appleIdentityToken).toHaveBeenCalledWith('made-for-this-install');
  const sent = calls.find((call) => call.url.endsWith('/v1/session/apple'));
  expect(sent?.body).toEqual({ identity_token: 'apple.signed.token' });
});

test('on a new phone the account it finds is this phone’s account from then on', async () => {
  const { calls } = await open(<SettingsScreen />, {
    ...settings(),
    'POST /v1/session/apple': [{ status: 200, body: { kept: true, found: true, stories: 'here' } }],
  });
  const before = calls.filter((call) => call.url.endsWith('/v1/home')).length;
  await fireEvent.press(await screen.findByTestId('apple'));
  // Everything is asked for afresh, as the account that was found.
  await waitFor(() => expect(calls.filter((call) => call.url.endsWith('/v1/home')).length).toBe(before + 1));
});

test('stories begun on this phone before signing in stay here, and the app says so', async () => {
  await open(<SettingsScreen />, {
    ...settings(),
    'POST /v1/session/apple': [{ status: 200, body: { kept: true, found: true, stories: 'apart' } }],
  });
  await fireEvent.press(await screen.findByTestId('apple'));
  await screen.findByText(/The stories begun on this phone stay on this phone/);
});

test('closing Apple’s sheet sends nothing, and a refusal is said plainly', async () => {
  phone.appleIdentityToken.mockResolvedValueOnce('');
  const { calls } = await open(<SettingsScreen />, {
    ...settings(),
    'GET /v1/session/nonce': [{ status: 200, body: { nonce: 'n' } }, { status: 200, body: { nonce: 'n' } }],
    'POST /v1/session/apple': [{ status: 401, body: { error: 'bad_apple_token', message: 'that did not come from Apple, or is old' } }],
  });
  await fireEvent.press(await screen.findByTestId('apple'));
  await waitFor(() => expect(phone.appleIdentityToken).toHaveBeenCalledTimes(1));
  expect(calls.some((call) => call.url.endsWith('/v1/session/apple'))).toBe(false);
  await fireEvent.press(screen.getByTestId('apple'));
  await screen.findByText('that did not come from Apple, or is old');
});

test('where the phone cannot sign in with Apple, it is not offered', async () => {
  phone.canSignInWithApple.mockResolvedValue(false);
  await open(<SettingsScreen />, settings());
  await screen.findByText('The small print');
  expect(screen.queryByTestId('apple')).toBeNull();
});

// -- the age the phone declares ---------------------------------------------------------------------

test('a phone that says its holder is under 18 is told, and the game is told', async () => {
  phone.declaredAge.mockResolvedValue({ is: 'minor', lower: 13 });
  const words = 'Paracosm is only for adults, 18 and over. This device says the person using it is under 18.';
  const { calls } = await open(<Text>the game</Text>, {
    'GET /v1/home': [HOME],
    'POST /v1/session/age': [{ status: 200, body: { adult: false, message: words } }],
  });
  await waitFor(() => expect(screen.getByTestId('state').props.children).toBe(`adults | ${words}`));
  expect(calls.find((call) => call.url.endsWith('/v1/session/age'))?.body).toEqual({ lower: 13 });
  expect(mockKept.get('paracosm.age')).toBe('minor');
  expect(screen.queryByText('the game')).toBeNull();
});

test('an adult is asked once and never again, and where nothing is known the player’s own word stands', async () => {
  phone.declaredAge.mockResolvedValue({ is: 'adult' });
  const first = await open(<Text>the game</Text>, { 'GET /v1/home': [HOME] });
  await screen.findByText('the game');
  expect(mockKept.get('paracosm.age')).toBe('adult');
  expect(first.calls.some((call) => call.url.endsWith('/v1/session/age'))).toBe(false);
  // The next time the app opens, the phone is not asked.
  await open(<Text>the game again</Text>, { 'GET /v1/home': [HOME] });
  await screen.findByText('the game again');
  expect(phone.declaredAge).toHaveBeenCalledTimes(1);
  // Unknown: nothing is kept, nothing is sent, and the game opens.
  mockKept.delete('paracosm.age');
  phone.declaredAge.mockResolvedValue({ is: 'unknown' });
  await open(<Text>the game a third time</Text>, { 'GET /v1/home': [HOME] });
  await screen.findByText('the game a third time');
  expect(mockKept.has('paracosm.age')).toBe(false);
});
