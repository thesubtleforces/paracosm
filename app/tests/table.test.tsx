import { fireEvent, render, screen, waitFor, within } from '@testing-library/react-native';
import { StyleSheet } from 'react-native';

import TableScreen, { clockWords } from '@/app/table';
import { DARK, LIGHT, MAX_SIDE, NAME_GAP, NAME_WIDTH, SHOULDER, mapLabel } from '@/components/story-map';
import { Colors } from '@/constants/theme';
import type { StoryMap, TableView } from '@/lib/api';
import { LookProvider } from '@/lib/look';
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

test('the face of a hero of the player’s own is theirs alone, and is asked for as them', async () => {
  mockTelegram.startParam = '';
  const theirs = '/v1/kept/hero/0123456789abcdef0123456789abcdef.jpg';
  const drawn = {
    ...view,
    story: view.story && { ...view.story, party: false },
    heroes: [{ ...view.heroes![0], face: theirs, look: 'a heavy man of sixty in an oilskin coat' }],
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
  expect(screen.getByTestId('hero-face-picture').props.source).toEqual({
    uri: `http://game${theirs}`, headers: { Authorization: 'Bearer tok-tg' },
  });
  // Drawn on the game's machine, margins and all: shown a little larger than its arch.
  const arch = StyleSheet.flatten(screen.getByTestId('hero-face').props.style);
  const drawnFace = StyleSheet.flatten(screen.getByTestId('hero-face-picture').props.style);
  expect(drawnFace.width).toBeCloseTo(arch.width * 1.19);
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

// -- the map ----------------------------------------------------------------------------------------

const MAP = '/v1/map/drowned-light/00112233445566778899aabbccddeeff.jpg';
const KEPT_MAP = '/v1/kept/cp_0123456789abcdef/aabbccddeeff00112233445566778899.jpg';

/** A story four places wide: three found, one of them where it is now, and one not found. */
function chart(art: string): StoryMap {
  return {
    art,
    places: [
      { x: 0.5, y: 0.5, found: true, name: 'The lighthouse stair', here: false },
      { x: 0.5, y: 0.1667, found: true, name: 'The lamp room', here: true },
      { x: 0.1667, y: 0.5, found: false },
      { x: 0.8333, y: 0.8333, found: true, name: 'The cove', here: false },
    ],
    found: 3,
    of: 4,
    words: '3 of 4 places found',
    here: 'You are here: The lamp room, by the lens',
  };
}

async function charted(map: StoryMap | null | undefined, look?: NonNullable<TableView['story']>['look']) {
  mockTelegram.startParam = '';
  const story = view.story && { ...view.story, party: false, ...(map === undefined ? {} : { map }), ...(look ? { look } : {}) };
  const { api } = game({
    'POST /v1/session/telegram': [SIGNED_IN],
    'GET /v1/table': [{ status: 200, body: { ...view, story, heroes: view.heroes?.slice(0, 1) } }],
  });
  // Under the same roof as in the app, so that the table wears its story's colours.
  await render(
    <LookProvider>
      <SessionProvider api={api}>
        <Opened />
      </SessionProvider>
    </LookProvider>,
  );
  await waitFor(() => screen.getByText('The Drowned Light'));
}

const hidden = { includeHiddenElements: true };
/** Where a mark is, in the map's own hundredths, to the nearest hundredth of one. */
const at = (mark: { props: Record<string, unknown> }) =>
  [mark.props.cx, mark.props.cy].map((share) => Math.round(Number(share) * 100) / 100);
/** A colour as the drawing library holds it, to tell one from another. */
const colour = (mark: { props: Record<string, unknown> }, what: string) => JSON.stringify(mark.props[what]);

test('where the game drew a map, the table shows it dark, and lit where the story has been', async () => {
  await charted(chart(MAP));
  // The picture, from the game's own address made whole: every place is on it.
  expect(screen.getByTestId('story-map-picture', hidden).props.source).toEqual({ uri: `http://game${MAP}` });
  // A light for each place found, where the game says it lies; none for one that is not.
  const lights = screen.getAllByTestId('map-light', hidden);
  expect(lights.map(at)).toEqual([[50, 50], [50, 16.67], [83.33, 83.33]]);
  expect(lights.map((light) => Number(light.props.r))).toEqual([LIGHT * 100, LIGHT * 100, LIGHT * 100]);
  // The night lies over the whole picture and is cut away by the lights, each of them the
  // one soft light: whole at its heart and gone at its edge, so two that meet are one pool.
  const night = screen.getByTestId('map-night', hidden);
  const cut = screen.getByTestId('map-lights', hidden);
  expect(night.props.fillOpacity).toBe(DARK);
  expect(night.props.mask).toBe(cut.props.name);
  expect(night.props.mask).toBeTruthy();
  for (const light of lights) {
    expect(light.parent!.props.testID).toBe('map-lights');
    expect(light.props.fill.brushRef).toBeTruthy();
  }
  expect(new Set(lights.map((light) => light.props.fill.brushRef)).size).toBe(1);
  // A mark for each place: whole where found, a faint ring where not, and a ring round
  // the one the story is in now.
  expect(screen.getAllByTestId('map-found', hidden).map(at)).toEqual([[50, 50], [50, 16.67], [83.33, 83.33]]);
  expect(screen.getAllByTestId('map-unfound', hidden).map(at)).toEqual([[16.67, 50]]);
  expect(screen.getAllByTestId('map-here', hidden).map(at)).toEqual([[50, 16.67]]);
  // A name by each place found, and by no other: the game sent no other.
  expect(screen.getAllByTestId('map-name', hidden).map((name) => name.props.children)).toEqual([
    'The lighthouse stair',
    'The lamp room',
    'The cove',
  ]);
  // Under it: where the story is, and how much of the map is found, in the game's words.
  expect(screen.getByTestId('map-here-words').props.children).toBe('You are here: The lamp room, by the lens');
  expect(screen.getByTestId('map-count').props.children).toBe('3 of 4 places found');
  // The list it takes the place of is not shown beside it.
  expect(screen.queryByText(/2\. The lamp room/)).toBeNull();
  // Read out as one picture, with what a sighted player is shown and no more.
  const said = 'Map. 3 of 4 places found. Found: The lighthouse stair, The lamp room, The cove. You are here: The lamp room, by the lens';
  expect(mapLabel(chart(MAP))).toBe(said);
  expect(screen.getByLabelText(said)).toBeTruthy();
});

test('the map is as wide as its card, in the one shape, and a name never runs into the next column', async () => {
  await charted(chart(MAP));
  const side = () => StyleSheet.flatten(screen.getByTestId('story-map').props.style);
  const named = () => screen.getAllByTestId('map-named', hidden).map((name) => StyleSheet.flatten(name.props.style));
  await fireEvent(screen.getByTestId('map-drawn'), 'layout', { nativeEvent: { layout: { width: 322, height: 400 } } });
  expect([side().width, side().height]).toEqual([322, 322]);
  // A low arch: its shoulders round, its foot nearly square.
  const frame = StyleSheet.flatten(screen.getByTestId('story-map-frame', hidden).props.style);
  expect(frame.borderTopLeftRadius).toBe(Math.round(322 * SHOULDER));
  expect(frame.borderTopRightRadius).toBe(Math.round(322 * SHOULDER));
  expect(frame.overflow).toBe('hidden');
  // Each name is centred on its mark and no wider than a column of the map. It stands
  // under its mark, clear of the ring round it; in the bottom row it stands above.
  const wide = Math.floor(322 * NAME_WIDTH);
  const gap = Math.round(322 * NAME_GAP);
  const [stair, lamp, cove] = named();
  expect(wide).toBeLessThanOrEqual(322 / 3);
  expect([stair.width, lamp.width, cove.width]).toEqual([wide, wide, wide]);
  expect(stair.left).toBeCloseTo(0.5 * 322 - wide / 2);
  expect(stair.top).toBeCloseTo(0.5 * 322 + gap);
  expect(lamp.top).toBeCloseTo(0.1667 * 322 + gap);
  expect(cove.left).toBeCloseTo(0.8333 * 322 - wide / 2);
  expect(cove.left + cove.width).toBeLessThanOrEqual(322);
  expect(cove.top).toBeUndefined();
  expect(cove.bottom).toBeCloseTo(322 - 0.8333 * 322 + gap);
  expect(gap).toBeGreaterThan(Math.ceil(3.7 * 3.22)); // the ring round a place is 3.7 of the map's hundred
  // On a wide screen it stops growing.
  await fireEvent(screen.getByTestId('map-drawn'), 'layout', { nativeEvent: { layout: { width: 900, height: 900 } } });
  expect(side().width).toBe(MAX_SIDE);
});

test('a map is night whatever the story wears: a sunlit story marks its map in lamplight', async () => {
  const marks = () => screen.getAllByTestId('map-found', hidden).map((mark) => colour(mark, 'fill'));
  const ring = () => colour(screen.getAllByTestId('map-here', hidden)[0], 'stroke');
  const names = () => screen.getAllByTestId('map-name', hidden).map((name) => StyleSheet.flatten(name.props.style).color);
  // By itself the app is lamplight, and so are its marks.
  await charted(chart(MAP));
  const lamplight = marks()[0];
  expect(names()).toEqual(['#FFFFFF', Colors.accent, '#FFFFFF']); // where the story is, is named in the marks' colour
  await screen.unmount();
  // A dark story marks its map in its own accent: the marks, the ring, the name of where it is.
  const dark = { ground: '#101A2B', surface: '#16223A', line: '#26344F', text: '#E7EEF6', muted: '#9AA9C0', accent: '#FFC56B', on_accent: '#101A2B', light: false };
  await charted(chart(MAP), dark);
  await waitFor(() => expect(marks()[0]).not.toBe(lamplight));
  expect(new Set(marks()).size).toBe(1);
  expect(ring()).toBe(marks()[0]);
  expect(names()).toEqual(['#FFFFFF', '#FFC56B', '#FFFFFF']);
  await screen.unmount();
  // A sunlit story's accent is made to be read on a pale page, and would be lost on the
  // night: its map is marked in lamplight.
  const sunlit = { ground: '#FBF3E2', surface: '#FFF9EC', line: '#E6D6B5', text: '#2B2317', muted: '#6B5D45', accent: '#0E6B6B', on_accent: '#FFFFFF', light: true };
  await charted(chart(MAP), sunlit);
  // (Once the table is wearing the story: its heading is in the story's own ink.)
  await waitFor(() => expect(StyleSheet.flatten(screen.getByText('Map').props.style).color).toBe('#2B2317'));
  expect(marks()).toEqual([lamplight, lamplight, lamplight]);
  expect(ring()).toBe(lamplight);
  expect(names()).toEqual(['#FFFFFF', Colors.accent, '#FFFFFF']);
});

test('a place found with no name to give is lit and marked, and has no empty label', async () => {
  const told = chart(MAP);
  told.places.push({ x: 0.1667, y: 0.1667, found: true });
  await charted(told);
  expect(screen.getAllByTestId('map-light', hidden)).toHaveLength(4);
  expect(screen.getAllByTestId('map-found', hidden)).toHaveLength(4);
  expect(screen.getAllByTestId('map-name', hidden)).toHaveLength(3);
  expect(screen.getAllByTestId('map-named', hidden)).toHaveLength(3);
});

test('a map drawn for this player’s own story is asked for as them', async () => {
  await charted(chart(KEPT_MAP));
  expect(screen.getByTestId('story-map-picture', hidden).props.source).toEqual({
    uri: `http://game${KEPT_MAP}`,
    headers: { Authorization: 'Bearer tok-tg' },
  });
});

test('where no map was drawn the places are listed as they always were, with how many are found', async () => {
  await charted(chart(''));
  expect(screen.queryByTestId('story-map')).toBeNull();
  expect(screen.getByText(/1\. The causeway/)).toBeTruthy();
  expect(screen.getByText(/2\. The lamp room/)).toBeTruthy();
  expect(screen.getByTestId('map-count').props.children).toBe('3 of 4 places found');
  expect(screen.queryByTestId('map-here-words')).toBeNull(); // the list marks where the story is
  await screen.unmount();

  // A story whose plan lists no places, and a game too old to send a map: the list alone.
  for (const none of [null, undefined]) {
    await charted(none);
    expect(screen.queryByTestId('story-map')).toBeNull();
    expect(screen.getByText(/2\. The lamp room/)).toBeTruthy();
    expect(screen.queryByTestId('map-count')).toBeNull();
    await screen.unmount();
  }
});

test('a map whose picture cannot be fetched gives its place back to the list', async () => {
  await charted(chart(MAP));
  expect(screen.queryByText(/2\. The lamp room/)).toBeNull();
  await fireEvent(screen.getByTestId('story-map-picture', hidden), 'error');
  expect(screen.queryByTestId('story-map')).toBeNull();
  expect(screen.getByText(/2\. The lamp room/)).toBeTruthy();
  expect(screen.getByTestId('map-count').props.children).toBe('3 of 4 places found');
});
