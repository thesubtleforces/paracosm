import { fireEvent, render, screen, waitFor, within } from '@testing-library/react-native';
import { StyleSheet } from 'react-native';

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

test('the sheet says what each strength is, a line each, as the game orders them', async () => {
  // They stood in one row: "Might +0 · Agility +1". Nobody who had not played at a tabletop
  // knew what the words meant. The game now sends each with what it is, the best first.
  mockTelegram.startParam = '';
  const strengths = [
    { stat: 'Wits', value: 2, what: 'sharp eyes, quick thinking' },
    { stat: 'Agility', value: 1, what: 'speed and balance' },
    { stat: 'Might', value: -1, what: 'strength and force' },
  ];
  const told = {
    ...view,
    story: view.story && { ...view.story, party: false },
    heroes: [{ ...view.heroes![0], strengths }],
    words: { strengths: 'What each strength adds to a roll:' },
  };
  const { api } = game({
    'POST /v1/session/telegram': [SIGNED_IN],
    'GET /v1/table': [{ status: 200, body: told }],
  });
  await render(
    <SessionProvider api={api}>
      <Opened />
    </SessionProvider>,
  );
  await waitFor(() => screen.getByText('Mira Voss'));
  const list = within(screen.getByTestId('strengths'));
  expect(list.getByText('What each strength adds to a roll:')).toBeTruthy();
  const rows = list.getAllByTestId('strength');
  expect(rows).toHaveLength(3);
  expect(within(rows[0]).getByText('Wits +2')).toBeTruthy();
  expect(within(rows[0]).getByText('sharp eyes, quick thinking')).toBeTruthy();
  expect(within(rows[1]).getByText('Agility +1')).toBeTruthy();
  expect(within(rows[2]).getByText('Might -1')).toBeTruthy();
  expect(within(rows[2]).getByText('strength and force')).toBeTruthy();
  // The row of bare numbers is not said as well.
  expect(screen.queryByText(/Might \+0 · Agility \+1/)).toBeNull();
});

test('a game that sends the numbers alone has them in a row, as before', async () => {
  mockTelegram.startParam = '';
  const own = { ...view, story: view.story && { ...view.story, party: false }, heroes: view.heroes?.slice(0, 1) };
  const { api } = game({
    'POST /v1/session/telegram': [SIGNED_IN],
    'GET /v1/table': [{ status: 200, body: own }],
  });
  await render(
    <SessionProvider api={api}>
      <Opened />
    </SessionProvider>,
  );
  await waitFor(() => screen.getByText('Mira Voss'));
  expect(screen.getByText('Might +0 · Agility +1')).toBeTruthy();
  expect(screen.queryByTestId('strengths')).toBeNull();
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

const FACE = '/v1/face/drowned-light/0123456789abcdef0123456789abcdef.jpg';
const KEPT = '/v1/kept/cp_0123456789abcdef/fedcba9876543210fedcba9876543210.jpg';

async function opened(people: TableView['people']) {
  mockTelegram.startParam = '';
  const own = { ...view, story: view.story && { ...view.story, party: false }, heroes: view.heroes?.slice(0, 1) };
  const { api } = game({
    'POST /v1/session/telegram': [SIGNED_IN],
    'GET /v1/table': [{ status: 200, body: people === undefined ? own : { ...own, people } }],
  });
  await render(
    <SessionProvider api={api}>
      <Opened />
    </SessionProvider>,
  );
  await waitFor(() => screen.getByText('The Drowned Light'));
}

test('the table gathers who the story has met, each with their face where the game has one', async () => {
  await opened([
    { name: 'Orla Venn', who: 'the keeper of the light, ink on her fingers', where: 'Met: The lamp room, chapter 1', face: FACE },
    { name: 'Bram Holt', who: 'a young man in a patched coat', where: 'Met: The harbour, chapter 2', face: KEPT },
    { name: 'Old Tam', who: 'a ferryman with one oar', where: '', face: '' },
  ]);
  expect(screen.getByText('People you have met')).toBeTruthy();
  expect(screen.getAllByTestId('person')).toHaveLength(3);
  for (const words of ['Orla Venn', 'the keeper of the light, ink on her fingers', 'Met: The lamp room, chapter 1', 'Bram Holt', 'Old Tam']) {
    expect(screen.getByText(words)).toBeTruthy();
  }
  // In the one shape, from the game's own address made whole. A face is drawn a little
  // larger than its arch, so that the margin a hand-made style leaves falls outside it.
  const [orla, bram] = screen.getAllByTestId('person-face-picture');
  expect(orla.props.source).toEqual({ uri: `http://game${FACE}` });
  // Hung from the top of its arch, so that a head is never cut by the arch's curve.
  const hangs = StyleSheet.flatten(orla.props.style);
  expect(hangs.position).toBe('absolute');
  expect(hangs.width).toBeCloseTo(hangs.height);
  expect(hangs.top).toBeCloseTo(-hangs.height * 0.02);
  expect(hangs.top).toBeGreaterThan(-hangs.height * 0.05); // next to nothing is lost above
  // One drawn for this player's own story is theirs alone: it is asked for as them.
  expect(bram.props.source).toEqual({ uri: `http://game${KEPT}`, headers: { Authorization: 'Bearer tok-tg' } });
  // Whoever has no face still stands in the row, in an arch of the story's own light.
  expect(screen.getAllByTestId('person-face')).toHaveLength(3);
  expect(screen.getAllByTestId('person-face-picture')).toHaveLength(2);
  // A face is read out as who it is a picture of.
  expect(screen.getByLabelText('Orla Venn, the keeper of the light, ink on her fingers')).toBeTruthy();
});

test('the people stand two abreast on a phone and three where there is room, by the row’s own width', async () => {
  await opened([
    { name: 'Orla Venn', who: 'the keeper of the light', where: '', face: FACE },
    { name: 'Bram Holt', who: 'a young man', where: '', face: FACE },
    { name: 'Old Tam', who: 'a ferryman', where: '', face: '' },
  ]);
  const row = screen.getAllByTestId('person')[0].parent!;
  // Found by playing a real story in a browser: reckoned from the window, two faces were
  // two points too wide for the card and stood one above the other. The row is measured.
  await fireEvent(row, 'layout', { nativeEvent: { layout: { width: 324, height: 400 } } });
  const widths = () => screen.getAllByTestId('person').map((person) => StyleSheet.flatten(person.props.style).width);
  expect(widths()).toEqual([154, 154, 154]); // 154 + 16 + 154 = 324: two to a row
  await fireEvent(row, 'layout', { nativeEvent: { layout: { width: 576, height: 400 } } });
  expect(widths()).toEqual([181, 181, 181]); // three to a row, with two gaps of 16
});

test('where nobody has a face the people are a plain list, and where nobody is met there is no card', async () => {
  await opened([
    { name: 'Orla Venn', who: 'the keeper of the light', where: 'Met in chapter 1', face: '' },
    { name: 'Old Tam', who: '', where: '', face: '' },
  ]);
  expect(screen.getByText('People you have met')).toBeTruthy();
  expect(screen.getAllByTestId('person')).toHaveLength(2);
  expect(screen.getByText('the keeper of the light')).toBeTruthy();
  expect(screen.getByText('Met in chapter 1')).toBeTruthy();
  expect(screen.queryByTestId('person-face')).toBeNull(); // a row of the same glow says nothing
  await screen.unmount();

  await opened([]);
  expect(screen.queryByText('People you have met')).toBeNull();
  await screen.unmount();

  await opened(undefined); // a game too old to say who has been met
  expect(screen.queryByText('People you have met')).toBeNull();
});
