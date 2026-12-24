import { fireEvent, render, screen, waitFor } from '@testing-library/react-native';
import { StyleSheet, Text } from 'react-native';

import HomeScreen from '@/app/index';
import StoryScreen from '@/app/story';
import TableScreen from '@/app/table';
import { Arch, BLEED, FACE_TOP, hung } from '@/components/arch';
import { Body, Button, Card } from '@/components/ui';
import { Colors } from '@/constants/theme';
import type { Home, Look, Reply, TableView } from '@/lib/api';
import { WATCH } from '@/lib/later';
import { LookProvider, toward, useColours, useQuiet, useWear, wear } from '@/lib/look';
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

/** Snow blue and lantern gold: a dark page. */
const BELL: Look = {
  ground: '#0F1B2B', surface: '#182842', line: '#2A3F60', text: '#EAF0F6', muted: '#9FB0C4',
  accent: '#F2C879', on_accent: '#1A1508', light: false,
};
/** Sun on sand: the one light page. */
const SAFFRON: Look = {
  ground: '#F6EBD3', surface: '#FFF8E8', line: '#E0CFA8', text: '#2B2118', muted: '#6B5B48',
  accent: '#0B6E78', on_accent: '#FFFFFF', light: true,
};

// -- the colours themselves ----------------------------------------------------------------------

test('a story with no colours of its own wears the quiet look, and so does anything that is not seven colours', () => {
  expect(wear(null)).toBe(Colors);
  expect(wear(undefined)).toBe(Colors);
  expect(wear({ ...BELL, accent: 'gold' })).toBe(Colors);
  expect(wear({ ...BELL, muted: '#9FB0C' })).toBe(Colors);
  expect(wear({ ...BELL, text: undefined } as unknown as Look)).toBe(Colors);
  expect(wear({} as Look)).toBe(Colors);
});

test('a story’s colours are worn as the game sent them, each in its own place', () => {
  const worn = wear(BELL);
  expect(worn).toMatchObject({
    background: '#0F1B2B', surface: '#182842', line: '#2A3F60', text: '#EAF0F6', muted: '#9FB0C4',
    accent: '#F2C879', onAccent: '#1A1508', light: false, tile: '#182842',
  });
  expect(worn.danger).toBe(Colors.danger); // a mistake is still written as one
  // What stands a little forward is the card's own colour, moved toward the words.
  expect(worn.raised).toBe(toward('#182842', '#EAF0F6', 0.08));
  expect(toward('#000000', '#FFFFFF', 0.5)).toBe('#808080');
  expect(toward('#182842', '#EAF0F6', 0)).toBe('#182842');

  const sunlit = wear(SAFFRON);
  expect(sunlit.light).toBe(true);
  expect(sunlit.danger).not.toBe(Colors.danger); // the dark page's red could not be read on a light one
});

// -- one look at a time, for everything on the screen -----------------------------------------------

function Worn() {
  const colours = useColours();
  return <Text testID="worn">{`${colours.background} ${colours.accent} ${colours.light ? 'light' : 'dark'}`}</Text>;
}

function Wearing({ look, quiet = false }: { look: Look | null | undefined; quiet?: boolean }) {
  useWear(look);
  useQuiet(quiet);
  return null;
}

const worn = () => screen.getByTestId('worn').props.children as string;

test('a screen inside a story says what to wear, and everything under the provider is drawn in it', async () => {
  const view = await render(
    <LookProvider>
      <Wearing look={undefined} />
      <Worn />
      <Card>
        <Body testID="words">The bell is silent.</Body>
      </Card>
      <Button kind="accent" label="Ring it" onPress={() => undefined} />
    </LookProvider>,
  );
  expect(worn()).toBe(`${Colors.background} ${Colors.accent} dark`); // nothing said yet: the quiet look

  const again = (look: Look | null | undefined, quiet = false) =>
    view.rerender(
      <LookProvider>
        <Wearing look={look} quiet={quiet} />
        <Worn />
        <Card>
          <Body testID="words">The bell is silent.</Body>
        </Card>
        <Button kind="accent" label="Ring it" onPress={() => undefined} />
      </LookProvider>,
    );

  await again(BELL);
  expect(worn()).toBe('#0F1B2B #F2C879 dark');
  // The shared pieces follow: words in the story's own colour, a button in its light.
  expect(screen.getByTestId('words')).toHaveStyle({ color: '#EAF0F6' });
  expect(screen.getByRole('button', { name: 'Ring it' })).toHaveStyle({ backgroundColor: '#F2C879' });
  expect(screen.getByText('Ring it')).toHaveStyle({ color: '#1A1508' });

  await again(SAFFRON);
  expect(worn()).toBe('#F6EBD3 #0B6E78 light');
  expect(screen.getByTestId('words')).toHaveStyle({ color: '#2B2118' });

  // A screen that does not know yet changes nothing: the story's colours stay on.
  await again(undefined);
  expect(worn()).toBe('#F6EBD3 #0B6E78 light');
  // A story with none of its own, and the app by itself, are the quiet look.
  await again(null);
  expect(worn()).toBe(`${Colors.background} ${Colors.accent} dark`);
  await again(BELL);
  await again(undefined, true);
  expect(worn()).toBe(`${Colors.background} ${Colors.accent} dark`);
  expect(screen.getByTestId('words')).toHaveStyle({ color: Colors.text });
});

test('outside any provider everything is drawn in the quiet look', async () => {
  await render(
    <>
      <Worn />
      <Body testID="words">By itself.</Body>
    </>,
  );
  expect(worn()).toBe(`${Colors.background} ${Colors.accent} dark`);
  expect(screen.getByTestId('words')).toHaveStyle({ color: Colors.text });
});

// -- the story's own screens -----------------------------------------------------------------------

const home: Home = {
  version: '0.1.0',
  player: { new: false, stories_finished: 0, plan: 'Visitor', founder: null, linked: ['app'] },
  open: { title: 'The Silent Bell', goal: 'Ring the bell', status: 'Chapter 1 of 3', turn: 1, form: 'short', place: '' },
  worlds: [],
  daily: null,
  news: [],
  last_seq: 1,
  words: { welcome: '', adults: '' },
};

// The session asks for the shelf once as it starts, and the story screen once more.
const HOME = { status: 200, body: home };

function scene(text: string): Reply {
  return {
    kind: 'scene', text, dice: '', status: 'Chapter 1 of 3', hint: '', say: '', pin: '', title: '', goal: '',
    hero: '', stats: '', round: '', aside: false, toast: '', ask: false, placeholder: '', media: '',
    url: '', open: '', choices: [],
  };
}

function Ready({ children }: { children: React.ReactNode }) {
  const { state, problem } = useSession();
  if (state === 'ready') return <>{children}</>;
  return <Text testID="state">{[state, problem].filter(Boolean).join(' | ')}</Text>;
}

async function open(shown: React.ReactNode, answers: Record<string, { status: number; body: unknown }[]>) {
  const made = game(answers);
  await render(
    <SessionProvider api={made.api}>
      <LookProvider>
        <Ready>{shown}</Ready>
        <Worn />
      </LookProvider>
    </SessionProvider>,
  );
  return made;
}

// While a picture is owed the screen looks for it at three seconds, then every two and a
// half. Here it looks sooner, so that these are not three-second tests.
const realWatch = { ...WATCH };
beforeAll(() => {
  Object.assign(WATCH, { first: 400, every: 300 });
});
afterAll(() => {
  Object.assign(WATCH, realWatch);
});

beforeEach(() => {
  mockKept.clear();
  mockKept.set('paracosm.agreed', '1');
  mockKept.set('paracosm.token', 'tok-kept');
  mockKept.set('paracosm.install', 'f'.repeat(64));
});

const feed = (look?: Look | null) => ({
  status: 200,
  body: {
    last_seq: 1,
    turns: [{ id: '', seq: 1, status: 'done', reply: scene('Snowmelt drips from the eaves.') }],
    ...(look === undefined ? {} : { look }),
  },
});

test('the story screen wears the colours the game says the story has', async () => {
  await open(<StoryScreen />, { 'GET /v1/home': [HOME, HOME], 'GET /v1/feed?after=0': [feed(BELL)] });
  await screen.findByText('Snowmelt drips from the eaves.');
  await waitFor(() => expect(worn()).toBe('#0F1B2B #F2C879 dark'));
  // The scene itself is set in the story's own words-colour, on its own ground.
  expect(screen.getByText('Snowmelt drips from the eaves.')).toHaveStyle({ color: '#EAF0F6' });
});

test('a story with no colours of its own, and a game too old to say, leave the quiet look on', async () => {
  await open(<StoryScreen />, { 'GET /v1/home': [HOME, HOME], 'GET /v1/feed?after=0': [feed(null)] });
  await screen.findByText('Snowmelt drips from the eaves.');
  expect(worn()).toBe(`${Colors.background} ${Colors.accent} dark`);
});

test('an older game says nothing of colours, and the app stays quiet', async () => {
  await open(<StoryScreen />, { 'GET /v1/home': [HOME, HOME], 'GET /v1/feed?after=0': [feed()] });
  await screen.findByText('Snowmelt drips from the eaves.');
  expect(worn()).toBe(`${Colors.background} ${Colors.accent} dark`);
});

test('an ending on the story screen stands under the picture the game says the story has', async () => {
  const ended: Reply = {
    ...scene('The clapper swings home.'), kind: 'ending', title: 'The bell rings at dawn',
    stats: '17 turns · 10 of 14 rolls went your way', endings: { found: 1, of: 3, words: '1 of 3 endings' },
  };
  const told = {
    status: 200,
    body: {
      last_seq: 1, turns: [{ id: '', seq: 1, status: 'done', reply: ended }], look: BELL,
      art: '/v1/art/silent-bell/opening.jpg',
    },
  };
  await open(<StoryScreen />, { 'GET /v1/home': [HOME, HOME], 'GET /v1/feed?after=0': [told] });
  await screen.findByText('The clapper swings home.');
  // The picture's address is the game's own, made whole; the arch is the story's own ground.
  await waitFor(() =>
    expect(screen.getByTestId('ending-arch-picture').props.source).toEqual({ uri: 'http://game/v1/art/silent-bell/opening.jpg' }),
  );
  expect(screen.getByTestId('ending-arch')).toHaveStyle({ backgroundColor: '#0F1B2B' });
  expect(screen.getByText('1 of 3 endings · 17 turns · 10 of 14 rolls went your way')).toBeTruthy();
});

test('on the story screen a story opens under its picture, which is drawn once and not again below it', async () => {
  const picture = (url: string): Reply => ({ ...scene(''), kind: 'media', media: 'photo', url });
  const opening: Reply = {
    ...scene('Snowmelt drips from the eaves.'), title: 'The Silent Bell', goal: '🎯 Goal: ring the bell',
    say: '...or tell me what you’d rather do.',
  };
  const told = {
    status: 200,
    body: {
      last_seq: 4,
      turns: [
        { id: '', seq: 1, status: 'done', reply: opening },
        // In a chat the story's picture follows its opening as a message of its own.
        { id: '', seq: 2, status: 'done', reply: picture('/v1/art/silent-bell/opening.jpg') },
        { id: '', seq: 3, status: 'done', reply: { ...scene('The stair goes up.'), say: 'Say it your way' } },
        { id: '', seq: 4, status: 'done', reply: picture('/v1/media/stair.jpg') },
      ],
      look: BELL, art: '/v1/art/silent-bell/opening.jpg',
    },
  };
  await open(<StoryScreen />, { 'GET /v1/home': [HOME, HOME], 'GET /v1/feed?after=0': [told] });
  await screen.findByText('Snowmelt drips from the eaves.');
  await waitFor(() =>
    expect(screen.getByTestId('opening-arch-picture').props.source).toEqual({ uri: 'http://game/v1/art/silent-bell/opening.jpg' }),
  );
  expect(screen.getByRole('header', { name: 'The Silent Bell' })).toBeTruthy();
  // The opening's picture is over the opening and nowhere else. The next scene's picture
  // is that scene's, and stays where it came.
  const cards = screen.getAllByTestId('picture');
  expect(cards.map((card) => card.props.source)).toEqual([{ uri: 'http://game/v1/media/stair.jpg' }]);
  // The scene that is not the opening has no arch of its own.
  expect(screen.getAllByTestId('opening-arch')).toHaveLength(1);
  // The box to type in says what the scene being answered said, though a picture is the
  // newest thing on the page.
  expect(screen.getByTestId('say').props.placeholder).toBe('Say it your way');
});

test('a story someone described opens under the picture drawn for it, once that has come', async () => {
  // It has no picture on the shelf, so the feed names none: the one it opens under is the
  // one the game sent after its opening, which the game keeps for this player alone.
  const opening: Reply = { ...scene('The ice sings underfoot.'), title: 'The Frozen Market', goal: '🎯 Goal: find the lamp-seller' };
  const drawn: Reply = { ...scene(''), kind: 'media', media: 'photo', url: '/v1/kept/c_9/title.jpg' };
  const told = {
    status: 200,
    body: {
      last_seq: 2,
      turns: [{ id: '', seq: 1, status: 'done', reply: opening }, { id: '', seq: 2, status: 'done', reply: drawn }],
      look: BELL, art: '',
    },
  };
  await open(<StoryScreen />, { 'GET /v1/home': [HOME, HOME], 'GET /v1/feed?after=0': [told] });
  await screen.findByText('The ice sings underfoot.');
  await waitFor(() =>
    expect(screen.getByTestId('opening-arch-picture').props.source).toEqual({
      uri: 'http://game/v1/kept/c_9/title.jpg', headers: { Authorization: 'Bearer tok-kept' },
    }),
  );
  expect(screen.queryByTestId('picture')).toBeNull(); // over the opening, and not again below it
});

test('a story just begun and still owed its picture is looked at again with no move made, and the picture goes over its opening', async () => {
  const opening: Reply = { ...scene('The ice sings underfoot.'), title: 'The Frozen Market', goal: '🎯 Goal: find the lamp-seller' };
  const drawn: Reply = { ...scene(''), kind: 'media', media: 'photo', url: '/v1/kept/c_9/title.jpg' };
  const first = { status: 200, body: { last_seq: 1, turns: [{ id: '', seq: 1, status: 'done', reply: opening }], look: BELL, art: '' } };
  const later = { status: 200, body: { last_seq: 2, turns: [{ id: '', seq: 2, status: 'done', reply: drawn }], look: BELL, art: '' } };
  const { calls } = await open(<StoryScreen />, {
    'GET /v1/home': [HOME, HOME], 'GET /v1/feed?after=0': [first], 'GET /v1/feed?after=1': [later],
  });
  await screen.findByText('The ice sings underfoot.');
  // Until the picture has come, the arch is there and holds the story's own light: a
  // shade off the page, so that its shape is seen.
  expect(screen.getByTestId('opening-arch')).toHaveStyle({ backgroundColor: BELL.surface });
  expect(screen.queryByTestId('opening-arch-picture')).toBeNull();
  await waitFor(
    () =>
      expect(screen.getByTestId('opening-arch-picture').props.source).toEqual({
        uri: 'http://game/v1/kept/c_9/title.jpg', headers: { Authorization: 'Bearer tok-kept' },
      }),
    { timeout: 4000 },
  );
  const asked = calls.filter((call) => call.url.includes('/v1/feed')).map((call) => call.url);
  expect(asked).toEqual(['http://game/v1/feed?after=0', 'http://game/v1/feed?after=1']);
});

test('a screen that opens on a story owed nothing asks for it once, and does not look again', async () => {
  const { calls } = await open(<StoryScreen />, {
    'GET /v1/home': [HOME, HOME], 'GET /v1/feed?after=0': [feed(BELL)],
    'GET /v1/feed?after=1': [{ status: 200, body: { last_seq: 1, turns: [] } }],
  });
  await screen.findByText('Snowmelt drips from the eaves.');
  await new Promise((resolve) => setTimeout(resolve, 1900)); // longer than the first look after a move
  expect(calls.filter((call) => call.url.includes('/v1/feed')).map((call) => call.url)).toEqual(['http://game/v1/feed?after=0']);
});

test('an ending further up the page, from the story before this one, does not stand under this story’s picture', async () => {
  const ended: Reply = { ...scene('The lamp burns.'), kind: 'ending', title: 'The Light Returns' };
  const opening: Reply = { ...scene('Snowmelt drips from the eaves.'), title: 'The Silent Bell', goal: '🎯 Goal: ring the bell' };
  const told = {
    status: 200,
    body: {
      last_seq: 2,
      turns: [{ id: '', seq: 1, status: 'done', reply: ended }, { id: '', seq: 2, status: 'done', reply: opening }],
      look: BELL, art: '/v1/art/silent-bell/opening.jpg',
    },
  };
  await open(<StoryScreen />, { 'GET /v1/home': [HOME, HOME], 'GET /v1/feed?after=0': [told] });
  await screen.findByText('Snowmelt drips from the eaves.');
  await waitFor(() =>
    expect(screen.getByTestId('opening-arch-picture').props.source).toEqual({ uri: 'http://game/v1/art/silent-bell/opening.jpg' }),
  );
  // The picture is the story's that is at the table now, and the older ending is not that story's.
  expect(screen.queryByTestId('ending-arch-picture')).toBeNull();
});

test('the story screen shows the face the game sends for someone a scene has introduced', async () => {
  const face = '/v1/face/silent-bell/0123456789abcdef0123456789abcdef.jpg';
  const introduced: Reply = { ...scene('An old man looks you over.'), met: [{ name: 'Old Edric', who: 'the bell-ringer' }] };
  const told = {
    status: 200,
    body: {
      last_seq: 1, turns: [{ id: '', seq: 1, status: 'done', reply: introduced }], look: BELL,
      faces: { 'Old Edric': face },
    },
  };
  await open(<StoryScreen />, { 'GET /v1/home': [HOME, HOME], 'GET /v1/feed?after=0': [told] });
  await screen.findByText('An old man looks you over.');
  expect(screen.getByText('You have met')).toBeTruthy();
  await waitFor(() =>
    expect(screen.getByTestId('met-face-picture', { includeHiddenElements: true }).props.source).toEqual({
      uri: `http://game${face}`,
    }),
  );
});

test('an older game says nothing of a picture, and an ending stands without an arch', async () => {
  const ended: Reply = { ...scene('It ends.'), kind: 'ending', title: 'THE END', stats: '9 turns' };
  const told = { status: 200, body: { last_seq: 1, turns: [{ id: '', seq: 1, status: 'done', reply: ended }] } };
  await open(<StoryScreen />, { 'GET /v1/home': [HOME, HOME], 'GET /v1/feed?after=0': [told] });
  await screen.findByText('It ends.');
  expect(screen.queryByTestId('ending-arch')).toBeNull();
  expect(screen.getByText('9 turns')).toBeTruthy();
});

// -- a scene under its picture, its place kept from the start ---------------------------------------

const ART = '/v1/art/silent-bell/opening.jpg';
const begun: Reply = { ...scene('Snowmelt drips from the eaves.'), title: 'The Silent Bell', goal: '🎯 Goal: ring the bell' };
const picture = (url: string, of: number): Reply => ({ ...scene(''), kind: 'media', media: 'photo', url, of });
const done = (seq: number, reply: Reply) => ({ id: '', seq, status: 'done', reply });
const flat = (testID: string) => {
  const style = screen.getByTestId(testID).props.style;
  const { width, height } = Object.assign({}, ...[style].flat(4).filter(Boolean)) as { width: number; height: number };
  return { width, height };
};

test('a scene the game is making a picture for keeps its place from the start, and the picture comes into it with no move made', async () => {
  const stair: Reply = { ...scene('The stair goes up.'), pictured: true };
  const first = { status: 200, body: { last_seq: 2, turns: [done(1, begun), done(2, stair)], look: BELL, art: ART } };
  const later = {
    status: 200,
    body: { last_seq: 3, turns: [done(3, picture('https://files.example/stair.jpg', 2))], look: BELL, art: ART },
  };
  const { calls } = await open(<StoryScreen />, {
    'GET /v1/home': [HOME, HOME], 'GET /v1/feed?after=0': [first], 'GET /v1/feed?after=2': [later],
  });
  await screen.findByText('The stair goes up.');
  // The picture is not made yet. Its arch is there, in the story's own colours, and empty.
  expect(screen.getByTestId('scene-arch')).toHaveStyle({ backgroundColor: BELL.surface });
  expect(screen.queryByTestId('scene-arch-picture')).toBeNull();
  const kept = flat('scene-arch');
  expect(kept.height).toBeGreaterThan(100);

  // The screen looks again by itself, and the picture goes into the arch that waited.
  await waitFor(
    () => expect(screen.getByTestId('scene-arch-picture').props.source).toEqual({ uri: 'https://files.example/stair.jpg' }),
    { timeout: 4000 },
  );
  expect(flat('scene-arch')).toEqual(kept); // the arch is the size it was: nothing under it moved
  expect(screen.queryByTestId('picture')).toBeNull(); // and the picture is drawn once, not again as a card
  expect(screen.getAllByTestId('scene-arch')).toHaveLength(1);
  // The story's own picture is still the one it opened under.
  expect(screen.getByTestId('opening-arch-picture').props.source).toEqual({ uri: `http://game${ART}` });
  const asked = calls.filter((call) => call.url.includes('/v1/feed')).map((call) => call.url);
  expect(asked).toEqual(['http://game/v1/feed?after=0', 'http://game/v1/feed?after=2']);
});

test('while a scene’s picture is owed the story screen looks for it sooner than its first usual look', async () => {
  // The first of the usual looks is a second and a half after the screen opens. The close
  // look (set to 400 ms for these tests) finds the picture well before that.
  const stair: Reply = { ...scene('The stair goes up.'), pictured: true };
  const now = 1_800_000_000;
  await open(<StoryScreen />, {
    'GET /v1/home': [HOME, HOME],
    'GET /v1/feed?after=0': [
      { status: 200, body: { last_seq: 2, turns: [done(1, begun), { ...done(2, stair), at: now - 3 }], look: BELL, art: ART, now } },
    ],
    'GET /v1/feed?after=2': [
      { status: 200, body: { last_seq: 3, turns: [done(3, picture('https://files.example/stair.jpg', 2))], look: BELL, art: ART, now: now + 1 } },
    ],
  });
  await screen.findByText('The stair goes up.');
  // With only the usual looks nothing is asked for until a second and a half has passed.
  await waitFor(() => expect(screen.getByTestId('scene-arch-picture')).toBeTruthy(), { timeout: 1350, interval: 25 });
});

test('after a move the new scene keeps a place for its picture, and the scene before gives up one never filled', async () => {
  const up = { key: '1', label: 'Climb to the bell chamber', emoji: '', kind: '', url: '', data: 'c1:2:1', chance: null, risk: '' };
  const stair: Reply = { ...scene('The stair goes up.'), pictured: true, choices: [up] };
  const chamber: Reply = { ...scene('The bell hangs mute.'), pictured: true };
  // The stair was told ten minutes ago by the game's own clock, and no picture of it ever
  // came (the picture service was down, say). Its place is kept while it is the newest
  // scene, and nobody goes on looking for a picture that long overdue.
  const now = 1_800_000_000;
  const { calls } = await open(<StoryScreen />, {
    'GET /v1/home': [HOME, HOME],
    'GET /v1/feed?after=0': [
      {
        status: 200,
        body: { last_seq: 2, turns: [{ ...done(1, begun), at: now - 700 }, { ...done(2, stair), at: now - 600 }], look: BELL, art: ART, now },
      },
    ],
    'POST /v1/turns': [{ status: 200, body: done(3, chamber) }],
    'GET /v1/feed?after=2': [{ status: 200, body: { last_seq: 3, turns: [{ ...done(3, chamber), at: now }], look: BELL, art: ART, now } }],
  });
  await screen.findByText('The stair goes up.');
  expect(screen.getAllByTestId('scene-arch')).toHaveLength(1);
  expect(screen.queryByTestId('scene-arch-picture')).toBeNull();
  await waitFor(() => expect(screen.getByTestId('choice-1')).toBeTruthy());
  await new Promise((resolve) => setTimeout(resolve, 900)); // longer than two close looks would take
  expect(calls.filter((call) => call.url.includes('/v1/feed'))).toHaveLength(1); // asked for once, as the screen opened
  // The player moves on.
  await fireEvent.press(screen.getByTestId('choice-1'));
  await screen.findByText('The bell hangs mute.');
  // One place is kept, and it is the new scene's: the page has turned on the other.
  const arches = screen.getAllByTestId('scene-arch');
  expect(arches).toHaveLength(1);
  const drawn = JSON.stringify(screen.toJSON());
  expect(drawn.indexOf('The stair goes up.')).toBeLessThan(drawn.indexOf('"testID":"scene-arch"'));
  expect(drawn.indexOf('"testID":"scene-arch"')).toBeLessThan(drawn.indexOf('The bell hangs mute.'));
});

test('a setting typed in the player’s own words leaves the scene’s buttons, and they still work', async () => {
  const up = { key: '1', label: 'Climb to the bell chamber', emoji: '', kind: '', url: '', data: 'c1:1:1', chance: null, risk: '' };
  const stair: Reply = { ...scene('The stair goes up.'), say: '...or tell me what you’d rather do.', choices: [up] };
  const set: Reply = { ...scene('Pictures: more.'), kind: 'notice' };
  const { calls } = await open(<StoryScreen />, {
    'GET /v1/home': [HOME, HOME],
    'GET /v1/feed?after=0': [{ status: 200, body: { last_seq: 1, turns: [done(1, stair)], look: BELL, art: ART } }],
    'POST /v1/turns': [{ status: 200, body: done(2, set) }, { status: 200, body: done(3, scene('The bell hangs mute.')) }],
    'GET /v1/feed?after=1': [{ status: 200, body: { last_seq: 2, turns: [done(2, set)], look: BELL, art: ART } }],
    'GET /v1/feed?after=2': [{ status: 200, body: { last_seq: 3, turns: [done(3, scene('The bell hangs mute.'))], look: BELL, art: ART } }],
  });
  await screen.findByText('The stair goes up.');
  await fireEvent.changeText(screen.getByTestId('say'), 'ooc: more pictures');
  await fireEvent.press(screen.getByTestId('send'));
  await screen.findByText('Pictures: more.');
  // The scene still waits for its answer: its button is there, and the box says what the scene said.
  expect(screen.getByTestId('choice-1')).toBeTruthy();
  expect(screen.getByTestId('say').props.placeholder).toBe('...or tell me what you’d rather do.');
  await fireEvent.press(screen.getByTestId('choice-1'));
  const moves = () => calls.filter((call) => call.method === 'POST' && call.url.endsWith('/v1/turns')).map((call) => call.body);
  await waitFor(() => expect(moves()).toHaveLength(2));
  expect(moves()[0]).toMatchObject({ kind: 'text', text: 'ooc: more pictures' });
  expect(moves()[1]).toMatchObject({ kind: 'tap', data: 'c1:1:1' }); // the scene's own button, taken
});

test('a picture that came once the story had moved on is shown nowhere on the page', async () => {
  const stair: Reply = { ...scene('The stair goes up.'), pictured: true };
  const chamber = scene('The bell hangs mute.');
  const told = {
    status: 200,
    body: {
      last_seq: 4,
      turns: [done(1, begun), done(2, stair), done(3, chamber), done(4, picture('https://files.example/stair.jpg', 2))],
      look: BELL, art: ART,
    },
  };
  await open(<StoryScreen />, { 'GET /v1/home': [HOME, HOME], 'GET /v1/feed?after=0': [told] });
  await screen.findByText('The bell hangs mute.');
  expect(screen.queryByTestId('scene-arch')).toBeNull(); // not over the scene it is of, which was read without it
  expect(screen.queryByTestId('picture')).toBeNull(); // nor under the scene after, as if it were that one's
});

test('a scene whose picture has come stands under it however long ago that was', async () => {
  const stair: Reply = { ...scene('The stair goes up.'), pictured: true };
  const chamber = scene('The bell hangs mute.');
  const told = {
    status: 200,
    body: {
      last_seq: 4,
      turns: [done(1, begun), done(2, stair), done(3, picture('https://files.example/stair.jpg', 2)), done(4, chamber)],
      look: BELL, art: ART,
    },
  };
  await open(<StoryScreen />, { 'GET /v1/home': [HOME, HOME], 'GET /v1/feed?after=0': [told] });
  await screen.findByText('The bell hangs mute.');
  expect(screen.getByTestId('scene-arch-picture').props.source).toEqual({ uri: 'https://files.example/stair.jpg' });
  expect(screen.queryByTestId('picture')).toBeNull();
});

test('choosing who to play is the first thing done inside a story: the app wears its colours, and the shelf is quiet again', async () => {
  const shelf: Home = {
    ...home,
    open: null,
    worlds: [
      {
        id: 'silent-bell', title: 'The Silent Bell', pitch: 'Ring the bell.', emoji: '', art: '', look: BELL,
        data: 'c1:0:start:silent-bell',
        heroes: [
          { name: 'Ilse Brandt', concept: 'the ringer’s apprentice', look: 'a slight young woman', best: 'Wits', face: '', data: 'c1:0:start:silent-bell:0' },
          { name: 'Per Aldane', concept: 'the constable', look: 'a broad, tidy man', best: 'Presence', face: '', data: 'c1:0:start:silent-bell:1' },
        ],
      },
    ],
  };
  await open(<HomeScreen />, { 'GET /v1/home': [HOME, { status: 200, body: shelf }] });
  await screen.findByTestId('world-silent-bell');
  expect(worn()).toBe(`${Colors.background} ${Colors.accent} dark`); // the shelf is by itself
  await fireEvent.press(screen.getByTestId('world-silent-bell'));
  await waitFor(() => expect(worn()).toBe('#0F1B2B #F2C879 dark'));
  // The one chosen stands in a ring of the story's own light, and the button is that light.
  expect(screen.getByRole('button', { name: 'Begin as Ilse' })).toHaveStyle({ backgroundColor: '#F2C879' });
  expect(screen.getByText('Best at Wits')).toHaveStyle({ color: '#F2C879' });
  // A hero with no face drawn stands in an arch of the story's own ground.
  expect(screen.getByTestId('hero-face-0')).toHaveStyle({ backgroundColor: '#0F1B2B' });
  await fireEvent.press(screen.getByRole('button', { name: 'Back to the shelf' }));
  await waitFor(() => expect(worn()).toBe(`${Colors.background} ${Colors.accent} dark`));
});

const table = (look?: Look | null): TableView => ({
  story: {
    title: 'The Road to Saffron Gate', goal: 'Reach the gate', status: 'Chapter 1 of 3', turn: 3, form: 'short',
    place: '', stakes: 'the cargo', saga: '',
    chapter: { n: 1, of: 3, title: 'The standing glass', objectives: [{ label: 'waystations reached', done: 1, total: 2 }] },
    clock: null, here: 'The first waystation', places: ['The first waystation'], recap: [], ended: false, party: false,
    ...(look === undefined ? {} : { look }),
  },
  heroes: [],
});

test('a story’s table wears the story’s colours, light page and all', async () => {
  await open(<TableScreen />, { 'GET /v1/home': [HOME], 'GET /v1/table': [{ status: 200, body: table(SAFFRON) }] });
  await screen.findByText('The Road to Saffron Gate');
  await waitFor(() => expect(worn()).toBe('#F6EBD3 #0B6E78 light'));
  expect(screen.getByText('The Road to Saffron Gate')).toHaveStyle({ color: '#2B2118' });
});

test('a table whose story has none is quiet', async () => {
  await open(<TableScreen />, { 'GET /v1/home': [HOME], 'GET /v1/table': [{ status: 200, body: table() }] });
  await screen.findByText('The Road to Saffron Gate');
  expect(worn()).toBe(`${Colors.background} ${Colors.accent} dark`);
});

// -- a face in its arch ------------------------------------------------------------------------

test('a face is hung from the top of its arch, whatever the arch’s shape', () => {
  // Wider than tall, as where a hero is chosen: the square is as wide as the arch.
  expect(hung(100, 80)).toEqual({ width: 100, height: 100, left: 0, top: -100 * FACE_TOP });
  // Taller than wide, as beside a name: as tall as the arch, and centred from side to side.
  expect(hung(46, 54)).toEqual({ width: 54, height: 54, left: -4, top: -54 * FACE_TOP });
  // Drawn larger, it grows sideways and downward: the top stays where the head is.
  const large = hung(100, 94, 1.19);
  expect(large.width).toBeCloseTo(119);
  expect(large.left).toBeCloseTo(-9.5);
  expect(large.top).toBeCloseTo(-119 * FACE_TOP);
  expect(FACE_TOP).toBeLessThan(0.05);
});

test('a picture that is no face is fitted to the middle of its arch, with the bleed every picture has', async () => {
  // The owner's first play-through: "there's always some gaps in the margins, where it
  // doesn't perfectly cover the whole frame". A picture's own edge (a print's border, a
  // wash that stops short) is drawn outside the frame.
  await render(<Arch width={120} uri="http://game/v1/art/w/opening.jpg" testID="story" />);
  const picture = screen.getByTestId('story-picture', { includeHiddenElements: true });
  expect(StyleSheet.flatten(picture.props.style)).toEqual({ width: '100%', height: '100%', transform: [{ scale: BLEED }] });
  expect(BLEED).toBeGreaterThan(1.05);
  expect(BLEED).toBeLessThan(1.12); // and no more is let go than a margin is wide
  // The frame is what cuts it.
  expect(screen.getByTestId('story', { includeHiddenElements: true })).toHaveStyle({ overflow: 'hidden' });
  await screen.unmount();
  // Told how large to draw it, an arch draws it so.
  await render(<Arch width={120} uri="http://game/v1/art/w/opening.jpg" zoom={1.3} testID="story" />);
  const told = screen.getByTestId('story-picture', { includeHiddenElements: true });
  expect(StyleSheet.flatten(told.props.style).transform).toEqual([{ scale: 1.3 }]);
  await screen.unmount();
  // A picture that comes up in an arch that waited for it has the same bleed.
  await render(<Arch width={120} uri="http://game/v1/art/w/opening.jpg" rises testID="story" />);
  const risen = screen.getByTestId('story-picture', { includeHiddenElements: true });
  expect(StyleSheet.flatten(risen.props.style).transform).toEqual([{ scale: BLEED }]);
  await screen.unmount();
  // A face has a size of its own, and is hung: it is not scaled a second time.
  await render(<Arch width={120} uri="http://game/v1/art/w/hero-1.jpg" face testID="story" />);
  const face = screen.getByTestId('story-picture', { includeHiddenElements: true });
  expect(StyleSheet.flatten(face.props.style).transform).toBeUndefined();
});
