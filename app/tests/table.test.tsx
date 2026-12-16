import { render, screen, waitFor } from '@testing-library/react-native';

import TableScreen, { clockWords } from '@/app/table';
import type { TableView } from '@/lib/api';
import { SessionProvider, useSession } from '@/lib/session';

import { game } from './support';

const mockTelegram = { initData: 'query_id=1&user=%7B%22id%22%3A42%7D&hash=abc', startParam: '' };

jest.mock('@/lib/store', () => ({
  read: async () => null,
  write: async () => undefined,
  forget: async () => undefined,
  installSecret: async () => 'f'.repeat(64),
}));
jest.mock('@/lib/telegram', () => ({
  telegramInitData: () => mockTelegram.initData,
  startCode: () => '',
  startParam: () => mockTelegram.startParam,
}));
jest.mock('react-native-safe-area-context', () => {
  const { View } = jest.requireActual('react-native');
  return { SafeAreaView: View };
});

const SIGNED_IN = { status: 200, body: { token: 'tok-tg', new: false } };

const view: TableView = {
  story: {
    title: 'The Drowned Light', goal: 'Relight the lamp before the fleet comes in', status: 'Chapter 1 of 3',
    turn: 3, form: 'short', place: 'Chapter 1 of 3', stakes: 'forty souls on the water', saga: '',
    chapter: { n: 1, of: 3, title: 'The dark tower', objectives: [{ label: 'lamp faults found', done: 1, total: 2 }] },
    clock: { left: 2, unit: 'hours', until: 'the fleet rounds the point' },
    here: 'The lamp room', places: ['The causeway', 'The lamp room'], recap: ['You crossed at low tide.'],
    ended: false, party: true,
  },
  heroes: [
    { name: 'Mira Voss', concept: 'a salvage diver', hp: 9, hp_max: 10, conditions: ['soaked'],
      stats: { might: 0, agility: 1 }, inventory: ['rope'], mine: true },
    { name: 'Tobias Kell', concept: 'a keeper’s apprentice', hp: 10, hp_max: 10, conditions: [],
      stats: { might: 1, agility: -1 }, inventory: [], mine: false },
  ],
};

function Opened() {
  const { state } = useSession();
  return state === 'ready' ? <TableScreen /> : null;
}

test('the clock is said as the game says it, and by the same rule for a game too old to', () => {
  const clock = { left: 1, unit: 'hours', until: 'the ship reaches the reef' };
  expect(clockWords({ ...clock, words: '1 hour until the ship reaches the reef' })).toBe('1 hour until the ship reaches the reef');
  expect(clockWords(clock)).toBe('1 hour until the ship reaches the reef'); // never "1 hours"
  expect(clockWords({ ...clock, left: 3 })).toBe('3 hours until the ship reaches the reef');
  expect(clockWords({ ...clock, left: 0 })).toBe('no hours left until the ship reaches the reef');
  expect(clockWords({ left: 1, unit: 'watch', until: 'dawn' })).toBe('1 watch until dawn');
});

test("opened from a group's chat, the table shown is that group's: its quest log, its map, every hero", async () => {
  mockTelegram.startParam = 'tb_0123456789abcdef';
  const { api, calls } = game({
    'POST /v1/session/telegram': [SIGNED_IN],
    'GET /v1/table?at=tb_0123456789abcdef': [{ status: 200, body: view }],
  });
  await render(
    <SessionProvider api={api}>
      <Opened />
    </SessionProvider>,
  );
  await waitFor(() => screen.getByText('The Drowned Light'));
  expect(calls.map((call) => `${call.method} ${call.url}`)).toEqual([
    'POST http://game/v1/session/telegram',
    'GET http://game/v1/table?at=tb_0123456789abcdef',
  ]);
  expect(screen.getByText('Relight the lamp before the fleet comes in')).toBeTruthy();
  expect(screen.getByTestId('icon-goal')).toBeTruthy(); // the app's own drawn flag, not an emoji
  expect(screen.getByText(/lamp faults found \(1 of 2\)/)).toBeTruthy();
  expect(screen.getByText(/2 hours until the fleet rounds the point/)).toBeTruthy();
  expect(screen.getByText(/2\. The lamp room/)).toBeTruthy();
  expect(screen.getByText('Mira Voss')).toBeTruthy();
  expect(screen.getByText('Tobias Kell (another player)')).toBeTruthy();
  expect(screen.getByTestId('group-note')).toBeTruthy();
});

test('someone with no seat at that table is told how to get one, and shown nothing of it', async () => {
  mockTelegram.startParam = 'tb_0123456789abcdef';
  const { api } = game({
    'POST /v1/session/telegram': [SIGNED_IN],
    'GET /v1/table?at=tb_0123456789abcdef': [
      { status: 404, body: { error: 'not_found', message: 'there is no such table for you' } },
    ],
  });
  await render(
    <SessionProvider api={api}>
      <Opened />
    </SessionProvider>,
  );
  await waitFor(() => screen.getByText(/Take a seat in the group’s chat/));
  expect(screen.queryByText('The Drowned Light')).toBeNull();
});

test("opened from the player's own chat, the table is their own and says nothing of a group", async () => {
  mockTelegram.startParam = '';
  const own = { ...view, story: view.story && { ...view.story, party: false }, heroes: view.heroes?.slice(0, 1) };
  const { api, calls } = game({
    'POST /v1/session/telegram': [SIGNED_IN],
    'GET /v1/table': [{ status: 200, body: own }],
  });
  await render(
    <SessionProvider api={api}>
      <Opened />
    </SessionProvider>,
  );
  await waitFor(() => screen.getByText('The Drowned Light'));
  expect(calls[1].url).toBe('http://game/v1/table');
  expect(screen.queryByTestId('group-note')).toBeNull();
  expect(screen.queryByText(/another player/)).toBeNull();
  // A hero whose face was never drawn, and any hero of an older game, has none here.
  expect(screen.queryByTestId('hero-face')).toBeNull();
});

test('the sheet shows the hero’s own face where one was drawn, and says how they look', async () => {
  mockTelegram.startParam = '';
  const drawn = {
    ...view,
    story: view.story && { ...view.story, party: false },
    heroes: [{ ...view.heroes![0], face: '/v1/art/drowned-light/hero-1.jpg', look: 'a wiry woman in oilskins, salt in her hair' }],
  };
  const { api } = game({
    'POST /v1/session/telegram': [SIGNED_IN],
    'GET /v1/table': [{ status: 200, body: drawn }],
  });
  await render(
    <SessionProvider api={api}>
      <Opened />
    </SessionProvider>,
  );
  await waitFor(() => screen.getByText('Mira Voss'));
  // In the one shape, from the game's own address, and read out as the look it is a picture of.
  expect(screen.getByTestId('hero-face-picture').props.source).toEqual({ uri: 'http://game/v1/art/drowned-light/hero-1.jpg' });
  expect(screen.getByLabelText('a wiry woman in oilskins, salt in her hair')).toBeTruthy();
});
