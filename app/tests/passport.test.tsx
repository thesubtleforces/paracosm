import { fireEvent, render, screen, waitFor, within } from '@testing-library/react-native';
import { router } from 'expo-router';
import { StyleSheet, Text } from 'react-native';

import PassportScreen from '@/app/passport';
import type { Home, Look, PassportView } from '@/lib/api';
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
  installSecret: async () => 'f'.repeat(64),
}));
jest.mock('@/lib/telegram', () => ({ telegramInitData: () => '', startCode: () => '', startParam: () => '' }));
jest.mock('expo-router', () => ({ router: { navigate: jest.fn() } }));
jest.mock('react-native-safe-area-context', () => {
  const { View } = jest.requireActual('react-native');
  return { SafeAreaView: View };
});

const BELL: Look = {
  ground: '#0F1B2B', surface: '#182842', line: '#2A3F60', text: '#EAF0F6', muted: '#9FB0C4',
  accent: '#F2C879', on_accent: '#1A1508', light: false,
};

const words: PassportView['words'] = {
  line: 'Every ending you have found, and what you carried out of it.',
  count: 'Endings found · 2 of 16',
  not_yet: 'Not found yet',
  kept: 'What you kept',
  kept_how: 'One thing from each story you finish. The newest goes with your hero into the next.',
  kept_none: 'Nothing kept yet',
  kept_from: 'Kept from {title}',
  carried: 'The newest one goes with your hero into the next story.',
  empty: 'Your passport is empty. Finish a story and its ending is stamped here, with something to keep.',
  founder: '',
};

const book: PassportView = {
  founder: null,
  found: 2,
  of: 16,
  endings: [
    { world: 'silent-bell', story: 'The Silent Bell', title: 'The bell rings at dawn', turns: 17,
      art: '/v1/art/silent-bell/opening.jpg', look: BELL },
    // A story of the player's own: no picture, and no colours that are still known.
    { world: 'w_1a2b', story: 'The Lighthouse That Listened', title: 'Home by the long way', turns: 11, art: '', look: null },
  ],
  unfound: [
    { world: 'silent-bell', story: 'The Silent Bell', left: 2, data: 'c1:0:start:silent-bell',
      art: '/v1/art/silent-bell/opening.jpg', look: BELL },
  ],
  keepsakes: [{ item: 'a tuning fork, still humming', story: 'The Silent Bell', art: '/v1/art/silent-bell/opening.jpg', look: BELL }],
  // The shelf's other stories: a place each, until something is kept from them.
  to_keep: [
    { story: 'The Glass Ledger', art: '/v1/art/glass-ledger/opening.jpg', look: null },
    { story: 'Six Lights Below', art: '', look: null },
  ],
  words,
};

const home: Home = {
  version: '0.1.0',
  player: { new: false, stories_finished: 2, plan: 'Visitor', founder: null, linked: ['app'] },
  open: null,
  worlds: [],
  daily: null,
  news: [],
  last_seq: 9,
  words: { welcome: '', adults: '' },
};
const HOME = { status: 200, body: home };

function Ready({ children }: { children: React.ReactNode }) {
  const { state, problem } = useSession();
  if (state === 'ready') return <>{children}</>;
  return <Text testID="state">{[state, problem].filter(Boolean).join(' | ')}</Text>;
}

async function open(answers: Record<string, { status: number; body: unknown }[]>) {
  const made = game({ 'GET /v1/home': [HOME], ...answers });
  await render(
    <SessionProvider api={made.api}>
      <Ready>
        <PassportScreen />
      </Ready>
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
});

test('the passport is drawn: each ending found in an arch, the ones not found yet as empty ones, and what was kept', async () => {
  await open({ 'GET /v1/passport': [{ status: 200, body: book }] });
  await screen.findByText('Endings found · 2 of 16');
  expect(screen.getByText('Every ending you have found, and what you carried out of it.')).toBeTruthy();
  // Each ending by its own name, with its story under it.
  expect(screen.getAllByTestId('ending-found')).toHaveLength(2);
  expect(screen.getByText('The bell rings at dawn')).toBeTruthy();
  expect(screen.getByText('Home by the long way')).toBeTruthy();
  expect(screen.getByText('The Lighthouse That Listened')).toBeTruthy();
  // Two endings of The Silent Bell are still to find: an empty arch each.
  expect(screen.getAllByTestId('ending-unfound')).toHaveLength(2);
  expect(screen.getAllByLabelText('Not found yet: The Silent Bell')).toHaveLength(2);
  // What was kept is a collection: what a keepsake is, said once; each thing kept, under
  // an arch of its story's own light; and an empty place for each story on the shelf that
  // nothing has been kept from yet.
  expect(screen.getByText('One thing from each story you finish. The newest goes with your hero into the next.')).toBeTruthy();
  const kept = screen.getAllByTestId('keepsake');
  expect(kept).toHaveLength(1);
  expect(within(kept[0]).getByText('a tuning fork, still humming')).toBeTruthy();
  expect(within(kept[0]).getByText('The Silent Bell')).toBeTruthy();
  expect(screen.getByLabelText('a tuning fork, still humming. Kept from The Silent Bell')).toBeTruthy();
  const places = screen.getAllByTestId('keepsake-place');
  expect(places).toHaveLength(2);
  expect(within(places[0]).getByText('Nothing kept yet')).toBeTruthy();
  expect(within(places[0]).getByText('The Glass Ledger')).toBeTruthy();
  expect(screen.getByLabelText('Nothing kept yet: Six Lights Below')).toBeTruthy();
  // A keepsake's arch is smaller than an ending's, so the two are not taken for each other.
  const small = StyleSheet.flatten(kept[0].props.style).width;
  const large = StyleSheet.flatten(screen.getAllByTestId('ending-found')[0].props.style).width;
  expect(small).toBeLessThan(large);
  // No founder's badge for someone who is not one, and a story is never called a door.
  expect(screen.queryByTestId('founder')).toBeNull();
  expect(screen.queryByText(/door/i)).toBeNull();
});

test('an empty arch begins its story again', async () => {
  const { calls } = await open({
    'GET /v1/passport': [{ status: 200, body: book }],
    'POST /v1/turns': [{ status: 200, body: { id: 'x', seq: 10, status: 'done', reply: null } }],
  });
  await screen.findByText('Endings found · 2 of 16');
  await fireEvent.press(screen.getAllByTestId('ending-unfound')[0]);
  await waitFor(() => expect(router.navigate).toHaveBeenCalledWith('/story'));
  const sent = calls.find((call) => call.method === 'POST' && call.url.endsWith('/v1/turns'));
  expect(sent?.body).toMatchObject({ kind: 'tap', data: 'c1:0:start:silent-bell' });
});

test('an empty passport is the Game Master saying so, and a founder wears their number', async () => {
  const empty: PassportView = {
    ...book, found: 0, endings: [], unfound: [], keepsakes: [], founder: 7,
    words: { ...words, founder: 'Founder No. 7' },
  };
  await open({ 'GET /v1/passport': [{ status: 200, body: empty }] });
  expect(await screen.findByTestId('passport-empty')).toHaveTextContent(/^Your passport is empty\./);
  expect(screen.getByTestId('lantern')).toBeTruthy();
  expect(screen.getByTestId('founder')).toHaveTextContent('Founder No. 7');
  expect(screen.queryByTestId('passport-count')).toBeNull();
  expect(screen.queryByText('What you kept')).toBeNull();
});

test('a game from before the passport was drawn is asked for it as a card of words', async () => {
  const card = {
    kind: 'card', text: '🛂 Your passport\n\nEndings found:\n  • The Silent Bell: 1 of 3', dice: '', status: '', hint: '',
    say: '', pin: '', title: '', goal: '', hero: '', stats: '', round: '', aside: false, toast: '', ask: false,
    placeholder: '', media: '', url: '', open: '', choices: [],
  };
  const { calls } = await open({
    'GET /v1/passport': [{ status: 404, body: { error: { code: 'not_found', message: 'there is nothing at that address' } } }],
    'POST /v1/turns': [{ status: 200, body: { id: 'x', status: 'done', reply: card } }],
  });
  await screen.findByText('Your passport');
  expect(screen.getByText(/The Silent Bell: 1 of 3/)).toBeTruthy();
  expect(calls.some((call) => call.method === 'POST' && call.body?.name === 'passport')).toBe(true);
});

test('a game from before the collection still shows what was kept, and no empty places', async () => {
  const older: PassportView = {
    ...book,
    keepsakes: [{ item: 'a tuning fork, still humming', story: 'The Silent Bell' }],
    to_keep: undefined,
    words: { ...words, kept_how: undefined, kept_none: undefined },
  };
  await open({ 'GET /v1/passport': [{ status: 200, body: older }] });
  await screen.findByText('Endings found · 2 of 16');
  expect(screen.getAllByTestId('keepsake')).toHaveLength(1);
  expect(screen.queryByTestId('keepsake-place')).toBeNull();
  // What it used to say under the list stands where the new words would.
  expect(screen.getByText('The newest one goes with your hero into the next story.')).toBeTruthy();
});

test('with nothing kept yet, the places are shown all the same', async () => {
  const fresh: PassportView = { ...book, keepsakes: [] };
  await open({ 'GET /v1/passport': [{ status: 200, body: fresh }] });
  await screen.findByText('Endings found · 2 of 16');
  expect(screen.getByText('What you kept')).toBeTruthy();
  expect(screen.queryByTestId('keepsake')).toBeNull();
  expect(screen.getAllByTestId('keepsake-place')).toHaveLength(2);
});
