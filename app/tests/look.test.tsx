import { fireEvent, render, screen, waitFor } from '@testing-library/react-native';
import { Text } from 'react-native';

import HomeScreen from '@/app/index';
import StoryScreen from '@/app/story';
import TableScreen from '@/app/table';
import { Body, Button, Card } from '@/components/ui';
import { Colors } from '@/constants/theme';
import type { Home, Look, Reply, TableView } from '@/lib/api';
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
