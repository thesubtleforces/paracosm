import { act, fireEvent, render, screen, waitFor } from '@testing-library/react-native';
import { router } from 'expo-router';
import { StyleSheet } from 'react-native';

import HomeScreen from '@/app/index';
import { BLEED } from '@/components/arch';
import type { Home, Playable, Reply } from '@/lib/api';
import { SessionProvider, useSession } from '@/lib/session';

import { game } from './support';

jest.mock('@/lib/store', () => ({
  read: async (key: string) => (key === 'paracosm.agreed' ? '1' : key === 'paracosm.token' ? 'tok-kept' : null),
  write: async () => undefined,
  forget: async () => undefined,
  installSecret: async () => 'f'.repeat(64),
}));
const mockOpened = { code: '' };
jest.mock('@/lib/telegram', () => ({
  telegramInitData: () => '',
  startCode: () => mockOpened.code,
  startParam: () => '',
}));
jest.mock('expo-router', () => ({ router: { navigate: jest.fn() } }));
jest.mock('react-native-safe-area-context', () => {
  const { View } = jest.requireActual('react-native');
  return { SafeAreaView: View };
});

const home: Home = {
  version: '0.1.0',
  player: { new: true, stories_finished: 0, plan: 'Visitor', founder: null, linked: ['app'] },
  open: null,
  worlds: [
    {
      id: 'drowned-light', title: 'The Drowned Light', genre: 'storm-night mystery', emoji: '🌊', art: '',
      pitch: 'You are the keeper’s apprentice. Relight the lamp before a ship strikes the reef.',
      hook: 'The lamp went out an hour ago. There is a ship out there that does not know it.',
      data: 'c1:0:start:drowned-light',
    },
  ],
  daily: null,
  news: [],
  last_seq: 0,
  words: {
    welcome: 'There you are. I kept a light on.',
    adults: 'For adults.',
    shelf: 'One story is ready, and it has more than one ending. Begin it below, or describe a world of your own and I\u2019ll build it.',
    word: 'n. a richly detailed imaginary world.',
  },
};

function reply(over: Partial<Reply>): Reply {
  return {
    kind: 'notice', text: '', dice: '', status: '', hint: '', say: '', pin: '', title: '', goal: '',
    hero: '', stats: '', round: '', aside: false, toast: '', ask: false, placeholder: '', media: '',
    url: '', open: '', choices: [],
    ...over,
  };
}

function Opened() {
  const { state } = useSession();
  return state === 'ready' ? <HomeScreen /> : null;
}

async function open(turns: { status: number; body: unknown }[], body: unknown = home) {
  const made = game({
    'GET /v1/home': [{ status: 200, body }, { status: 200, body }, { status: 200, body }],
    'POST /v1/turns': turns,
  });
  await render(
    <SessionProvider api={made.api}>
      <Opened />
    </SessionProvider>,
  );
  await waitFor(() => screen.getByTestId('world-drowned-light'));
  return made;
}

test('a story on the shelf shows its picture with the bleed, in a frame that cuts it', async () => {
  // A picture's own edge is drawn outside its frame, on the shelf as in an arch: seen
  // for real, the edge of the paper a picture was drawn on was a gap down each side.
  const pictured: Home = { ...home, worlds: [{ ...home.worlds[0], art: '/v1/art/drowned-light/opening.jpg' }] };
  await open([], pictured);
  expect(screen.getByTestId('world-art')).toHaveStyle({ overflow: 'hidden', aspectRatio: 16 / 9 });
  const picture = screen.getByTestId('world-art-picture', { includeHiddenElements: true });
  expect(picture.props.source).toEqual({ uri: 'http://game/v1/art/drowned-light/opening.jpg' });
  expect(StyleSheet.flatten(picture.props.style)).toEqual({ width: '100%', height: '100%', transform: [{ scale: BLEED }] });
  expect(picture.props.resizeMode).toBe('cover');
});

test('a story with no picture has no frame for one', async () => {
  await open([]);
  expect(screen.queryByTestId('world-art')).toBeNull();
});

beforeEach(() => {
  jest.mocked(router.navigate).mockClear();
  mockOpened.code = '';
});

test('opened by an invitation, the app shows the shelf: the invitation has done its work', async () => {
  mockOpened.code = 'inv-abc123';
  const { calls } = await open([]);
  expect(screen.getByTestId('shelf')).toBeTruthy();
  expect(calls.filter((call) => call.method === 'POST')).toEqual([]); // nothing was begun for them
});

test('the first screen says what the stories are before it shows them, and what kind each is', async () => {
  await open([]);
  // From the live test: a blurb, then stories, and nothing to say what they were or that one is chosen.
  expect(screen.getByTestId('shelf').props.children).toContain('it has more than one ending');
  expect(screen.getByText('storm-night mystery')).toBeTruthy();
  expect(screen.getByText(/^You are the keeper’s apprentice\./)).toBeTruthy();
});

test('a game that does not yet send the line still has a heading over its stories', async () => {
  const { hook: _, ...older } = home.worlds[0];
  await open([], { ...home, worlds: [older], words: { welcome: 'Paracosm.', adults: 'For adults.' } });
  expect(screen.getByTestId('shelf').props.children).toContain('Choose a story');
  // And an older game sends no story lines and no word under the name: neither is made up.
  expect(screen.queryByTestId('hook-drowned-light')).toBeNull();
  expect(screen.queryByTestId('the-word')).toBeNull();
});

type Drawn = { type: string; props: Record<string, unknown>; children: (Drawn | string)[] | null };
type Tree = Drawn | Drawn[] | string | null;

/** Every piece of text under a part of the screen, in the order it is read: by its name
 *  where it has one, by its words where it has not. */
function texts(node: Tree, into: string[] = []): string[] {
  if (!node || typeof node === 'string') return into;
  if (Array.isArray(node)) node.forEach((each) => texts(each, into));
  else if (node.type === 'Text') into.push(String(node.props.testID ?? (node.children ?? []).join('')));
  else (node.children ?? []).forEach((child) => texts(child, into));
  return into;
}

/** The part of the screen with that name. */
function part(node: Tree, testID: string): Drawn | null {
  if (!node || typeof node === 'string') return null;
  if (Array.isArray(node)) return node.map((each) => part(each, testID)).find(Boolean) ?? null;
  if (node.props.testID === testID) return node;
  return part(node.children as Tree, testID);
}

const drawn = () => screen.toJSON() as Tree;

test('the shelf opens on the Game Master, with the word under the name and nothing above the welcome', async () => {
  await open([]);
  expect(screen.getByTestId('welcome').props.children).toBe('There you are. I kept a light on.');
  expect(screen.getByTestId('the-word').props.children).toBe('n. a richly detailed imaginary world.');
  expect(screen.getByText('Or tell me about a world of your own')).toBeTruthy();
  expect(screen.getByTestId('lantern')).toBeTruthy(); // the Game Master's face, beside what it says
  // From the private test: two lines of a story stood here, above who was speaking, with
  // nothing to say whose they were. "It comes out of nowhere."
  expect(screen.queryByTestId('epigraph')).toBeNull();
  // The name is drawn; the first words on the screen are the word under it, then the welcome.
  expect(texts(drawn()).slice(0, 2)).toEqual(['the-word', 'welcome']);
});

test('a story’s own two lines stand on its card, under its name and before who you are in it', async () => {
  await open([]);
  const lines = screen.getByTestId('hook-drowned-light');
  // A line each: where the first ends, the second begins. Read out, they are one sentence after another.
  expect(lines.props.children).toBe('The lamp went out an hour ago.\nThere is a ship out there that does not know it.');
  expect(lines.props.accessibilityLabel).toBe(home.worlds[0].hook);
  // In the story's face, at the size of the card and not of a page's head.
  expect(StyleSheet.flatten(lines.props.style)).toMatchObject({ fontFamily: 'Newsreader_400Regular_Italic', fontSize: 16.5 });
  expect(texts(part(drawn(), 'world-drowned-light'))).toEqual([
    'storm-night mystery',
    'The Drowned Light',
    'hook-drowned-light',
    'You are the keeper’s apprentice. Relight the lamp before a ship strikes the reef.',
  ]);
});

test('the stories are a part of the screen with a heading, and the line under it is the Game Master’s', async () => {
  await open([]);
  const heading = screen.getByTestId('shelf-heading');
  expect(heading.props.children).toBe('On the shelf');
  expect(heading.props.accessibilityRole).toBe('header');
  // Welcome, then the heading, then the line on what the stories are, then the stories.
  const order = texts(drawn());
  expect(order.indexOf('welcome')).toBeLessThan(order.indexOf('shelf-heading'));
  expect(order.indexOf('shelf-heading') + 1).toBe(order.indexOf('shelf'));
  expect(order.indexOf('shelf')).toBeLessThan(order.indexOf('hook-drowned-light'));
  // What the Game Master says is in the face it tells stories in, not a label's.
  expect(StyleSheet.flatten(screen.getByTestId('shelf').props.style).fontFamily).toBe(
    StyleSheet.flatten(screen.getByTestId('welcome').props.style).fontFamily,
  );
});

test('a story in progress comes first after the welcome, under a label like every other part’s', async () => {
  const story = { title: 'The Drowned Light', goal: 'Relight the lamp', status: 'Chapter 1 of 3', turn: 2, form: 'short', place: '' };
  await open([], { ...home, open: story });
  const label = screen.getByText('Your story');
  // The same small capitals as a story's kind and the Daily's name: one way of saying "this part is".
  expect(StyleSheet.flatten(label.props.style)).toMatchObject({ textTransform: 'uppercase', fontFamily: 'InstrumentSans_600SemiBold' });
  expect(StyleSheet.flatten(screen.getByText('storm-night mystery').props.style)).toMatchObject({ textTransform: 'uppercase', fontFamily: 'InstrumentSans_600SemiBold' });
  const order = texts(drawn());
  expect(order.slice(1, 4)).toEqual(['welcome', 'Your story', 'The Drowned Light']);
  expect(order.indexOf('Your story')).toBeLessThan(order.indexOf('shelf-heading'));
  await fireEvent.press(screen.getByTestId('continue'));
  expect(router.navigate).toHaveBeenCalledWith('/story');
});

test('opened by a card someone passed on, the app goes straight to what the card opens', async () => {
  mockOpened.code = 's_card123';
  const made = game({
    'GET /v1/home': [{ status: 200, body: home }, { status: 200, body: home }],
    'POST /v1/turns': [
      { status: 200, body: { id: 'x', seq: 1, status: 'done', reply: reply({ kind: 'card', text: 'A friend sent you this story.' }) } },
    ],
  });
  await render(
    <SessionProvider api={made.api}>
      <Opened />
    </SessionProvider>,
  );
  await screen.findByText('A friend sent you this story.');
  expect(made.calls.find((call) => call.method === 'POST')?.body).toMatchObject({ kind: 'start', payload: 's_card123' });
});

test('one tap on a world sends the button the shelf gave it, and a story that begins is the story screen’s', async () => {
  const { calls } = await open([
    { status: 200, body: { id: 'x', seq: 1, status: 'done', reply: reply({ kind: 'scene', text: 'Rain comes sideways.' }) } },
  ]);
  await fireEvent.press(screen.getByTestId('world-drowned-light'));
  await waitFor(() => expect(router.navigate).toHaveBeenCalledWith('/story'));
  const sent = calls.find((call) => call.method === 'POST');
  expect(sent?.body).toMatchObject({ kind: 'tap', data: 'c1:0:start:drowned-light' });
});

// -- who will you be? ------------------------------------------------------------------------------

function playable(n: number, name: string, concept: string, best: string, face = ''): Playable {
  return {
    name, concept, best, face,
    look: `how ${name} looks`,
    // A hero's button always names them, the first as much as any other.
    data: `c1:0:start:drowned-light:${n}`,
  };
}

const MIRA = playable(0, 'Mira Voss', 'the keeper’s apprentice', 'Wits');
const TOBIAS = playable(1, 'Tobias Kell', 'a pilot off the harbour boats', 'Might', '/v1/art/drowned-light/hero-2.jpg');

/** The shelf of a game that says who can be played, as a player who has played before sees it. */
function asking(heroes: Playable[], over: Partial<Home> = {}): Home {
  return {
    ...home,
    player: { ...home.player, new: false },
    worlds: [{ ...home.worlds[0], heroes, look: null }],
    words: {
      ...home.words,
      hero: {
        ask: 'Who will you be?',
        line: '{count} people it could happen to. The story is the same; what comes easily is not.',
        best: 'Best at {stat}',
        begin: 'Begin as {name}',
      },
    },
    ...over,
  };
}

const SCENE = { status: 200, body: { id: 'x', seq: 1, status: 'done', reply: reply({ kind: 'scene', text: 'Rain comes sideways.' }) } };

test('a story with several to play asks who first, and begins as the one chosen', async () => {
  const { calls } = await open([SCENE], asking([MIRA, TOBIAS]));
  await fireEvent.press(screen.getByTestId('world-drowned-light'));
  // Nothing has been asked of the game yet: this is the app's own question.
  expect(calls.some((call) => call.method === 'POST')).toBe(false);
  expect(screen.getByRole('header', { name: 'Who will you be?' })).toBeTruthy();
  expect(screen.getByText('Two people it could happen to. The story is the same; what comes easily is not.')).toBeTruthy();
  expect(screen.getByText('The Drowned Light')).toBeTruthy(); // which story this is
  expect(screen.queryByTestId('shelf')).toBeNull();
  // Each with who they are and the one thing they do best, in the game's own words.
  expect(screen.getByText('Mira Voss')).toBeTruthy();
  expect(screen.getByText('a pilot off the harbour boats')).toBeTruthy();
  expect(screen.getByText('Best at Wits')).toBeTruthy();
  expect(screen.getByText('Best at Might')).toBeTruthy();
  // A face where one was drawn, from the game's own address; the story's light where none was.
  const drawn = screen.getByTestId('hero-face-1-picture');
  expect(drawn.props.source).toEqual({ uri: 'http://game/v1/art/drowned-light/hero-2.jpg' });
  // Its arch is wider than it is tall, and a face is square: what is cut away is below
  // the shoulders. Fitted to the arch's middle, the crown of every head was cut instead.
  const hangs = StyleSheet.flatten(drawn.props.style);
  const frame = StyleSheet.flatten(screen.getByTestId('hero-face-1').props.style);
  expect(hangs.position).toBe('absolute');
  expect(hangs.width).toBeCloseTo(frame.width);
  expect(hangs.left).toBeCloseTo(0);
  expect(hangs.top).toBeCloseTo(-frame.width * 0.02);
  expect(hangs.height + hangs.top).toBeGreaterThan(frame.height); // and the arch is still filled
  expect(screen.getByTestId('hero-face-0')).toBeTruthy();
  expect(screen.queryByTestId('hero-face-0-picture')).toBeNull();
  // To a screen reader each is one thing to choose, said with how they look.
  expect(screen.getByRole('radio', { name: 'Tobias Kell, a pilot off the harbour boats. how Tobias Kell looks' })).toBeTruthy();
  // The first is chosen already, so a story is two taps away and no more.
  expect(screen.getByTestId('hero-0')).toBeSelected();
  expect(screen.getByTestId('hero-1')).not.toBeSelected();
  expect(screen.getByRole('button', { name: 'Begin as Mira' })).toBeTruthy();

  // A game that does not yet say what a strength is says nothing more: no line is made up.
  expect(screen.queryByTestId('best-means')).toBeNull();

  await fireEvent.press(screen.getByTestId('hero-1'));
  expect(screen.getByTestId('hero-1')).toBeSelected();
  expect(screen.getByTestId('hero-0')).not.toBeSelected();
  await fireEvent.press(screen.getByRole('button', { name: 'Begin as Tobias' }));
  await waitFor(() => expect(router.navigate).toHaveBeenCalledWith('/story'));
  const sent = calls.filter((call) => call.method === 'POST').map((call) => call.body);
  expect(sent).toEqual([expect.objectContaining({ kind: 'tap', data: 'c1:0:start:drowned-light:1' })]);
});

test('the one chosen is said to be best at something, and what that is in plain words', async () => {
  // From the private test: "Best at Presence" says little to anyone who never sat at a
  // tabletop. A tile has room for the name of a strength; the line by the button says what it is.
  const mira = { ...MIRA, means: 'Mira is best at Wits: sharp eyes, quick thinking.' };
  const tobias = { ...TOBIAS, means: 'Tobias is best at Might: strength and force.' };
  await open([SCENE], asking([mira, tobias]));
  await fireEvent.press(screen.getByTestId('world-drowned-light'));
  expect(screen.getByTestId('best-means').props.children).toBe('Mira is best at Wits: sharp eyes, quick thinking.');
  await fireEvent.press(screen.getByTestId('hero-1'));
  expect(screen.getByTestId('best-means').props.children).toBe('Tobias is best at Might: strength and force.');
  // It stands with the button that begins as them, which is always in view.
  const order = texts(drawn());
  expect(order.indexOf('best-means')).toBeGreaterThan(order.indexOf('Best at Might'));
  expect(order.indexOf('best-means') + 1).toBe(order.indexOf('Begin as Tobias'));
});

test('beginning as the first of them sends that hero’s own button, not the shelf’s', async () => {
  // The shelf's button names nobody, and in a chat the game may ask who is meant. Here
  // the player has been asked and has answered: what is sent says so.
  const { calls } = await open([SCENE], asking([MIRA, TOBIAS]));
  await fireEvent.press(screen.getByTestId('world-drowned-light'));
  await fireEvent.press(screen.getByTestId('begin-as'));
  await waitFor(() => expect(router.navigate).toHaveBeenCalledWith('/story'));
  expect(calls.find((call) => call.method === 'POST')?.body).toMatchObject({ kind: 'tap', data: 'c1:0:start:drowned-light:0' });
});

test('going back from the choice is the shelf again, and nothing was begun', async () => {
  const { calls } = await open([], asking([MIRA, TOBIAS]));
  await fireEvent.press(screen.getByTestId('world-drowned-light'));
  await fireEvent.press(screen.getByRole('button', { name: 'Back to the shelf' }));
  expect(screen.getByTestId('shelf')).toBeTruthy();
  expect(screen.queryByText('Who will you be?')).toBeNull();
  expect(calls.some((call) => call.method === 'POST')).toBe(false);
});

test('someone new is told under the button that beginning is their word that they are an adult', async () => {
  await open([], asking([MIRA, TOBIAS], { player: { ...home.player, new: true } }));
  await fireEvent.press(screen.getByTestId('world-drowned-light'));
  expect(screen.getByText('For adults.')).toBeTruthy();
});

test('someone who has played before is not told again', async () => {
  await open([], asking([MIRA, TOBIAS]));
  await fireEvent.press(screen.getByTestId('world-drowned-light'));
  expect(screen.getByText('Who will you be?')).toBeTruthy();
  expect(screen.queryByText('For adults.')).toBeNull();
});

test('a story with one to play begins at one tap, as a story of an older game does', async () => {
  const { calls } = await open([SCENE], asking([MIRA]));
  await fireEvent.press(screen.getByTestId('world-drowned-light'));
  await waitFor(() => expect(router.navigate).toHaveBeenCalledWith('/story'));
  expect(screen.queryByText('Who will you be?')).toBeNull();
  expect(calls.find((call) => call.method === 'POST')?.body).toMatchObject({ kind: 'tap', data: 'c1:0:start:drowned-light' });
});

test('up to four stand two abreast as they were drawn, and more stand three abreast', async () => {
  const widthOf = (testID: string) => (StyleSheet.flatten(screen.getByTestId(testID).props.style) as { width: number }).width;
  await open([], asking([MIRA, TOBIAS]));
  await fireEvent.press(screen.getByTestId('world-drowned-light'));
  const two = widthOf('hero-0');
  await screen.unmount();
  const six = ['Ilse', 'Matthias', 'Dova', 'Per', 'Greta', 'Lukas'].map((name, n) => playable(n, `${name} Brandt`, 'of Varnholt', 'Wits'));
  await open([], asking(six));
  await fireEvent.press(screen.getByTestId('world-drowned-light'));
  expect(screen.getByText('Six people it could happen to. The story is the same; what comes easily is not.')).toBeTruthy();
  expect(screen.getAllByRole('radio')).toHaveLength(6);
  const three = widthOf('hero-0');
  expect(two).toBeGreaterThan(three);
  expect(three * 3).toBeLessThanOrEqual(two * 2); // three of them fit where two stood
});

test('when the game says no to the one chosen, its words are shown, and the way back is the shelf', async () => {
  const closed = reply({ text: 'The doors are not open yet. This table is invite-only for now.' });
  await open([{ status: 200, body: { id: 'x', status: 'refused', reply: closed } }], asking([MIRA, TOBIAS]));
  await fireEvent.press(screen.getByTestId('world-drowned-light'));
  await fireEvent.press(screen.getByTestId('begin-as'));
  await waitFor(() => screen.getByText('The doors are not open yet. This table is invite-only for now.'));
  expect(router.navigate).not.toHaveBeenCalled();
  await fireEvent.press(screen.getByTestId('back-to-shelf'));
  await waitFor(() => screen.getByTestId('shelf'));
  expect(screen.queryByText('Who will you be?')).toBeNull();
});

test('when the game says no, its own words are shown where the player is, with a way back', async () => {
  const closed = reply({ text: 'The doors are not open yet. This table is invite-only for now.' });
  await open([{ status: 200, body: { id: 'x', status: 'refused', reply: closed } }]);
  await fireEvent.press(screen.getByTestId('world-drowned-light'));
  await waitFor(() => screen.getByText('The doors are not open yet. This table is invite-only for now.'));
  expect(router.navigate).not.toHaveBeenCalled(); // not sent to an empty story screen
  await fireEvent.press(screen.getByTestId('back-to-shelf'));
  await waitFor(() => screen.getByTestId('world-drowned-light'));
});

test('when the game asks something first, its buttons work here, and the story begins after', async () => {
  const lengths = reply({
    kind: 'card',
    text: 'How long a story?',
    choices: [
      { key: '1', label: 'A short story', emoji: '📖', url: '', data: 'c1:0:len:short' },
      { key: '2', label: 'A full-length story', emoji: '📚', url: '', data: 'c1:0:len:full' },
    ],
  });
  const { calls } = await open([
    { status: 200, body: { id: 'x', status: 'done', reply: lengths } },
    { status: 200, body: { id: 'y', seq: 1, status: 'done', reply: reply({ kind: 'scene', text: 'Rain.' }) } },
  ]);
  await fireEvent.press(screen.getByTestId('world-drowned-light'));
  await waitFor(() => screen.getByText('How long a story?'));
  await fireEvent.press(screen.getByTestId('choice-2'));
  await waitFor(() => expect(router.navigate).toHaveBeenCalledWith('/story'));
  const taps = calls.filter((call) => call.method === 'POST').map((call) => call.body?.data);
  expect(taps).toEqual(['c1:0:start:drowned-light', 'c1:0:len:full']);
});

// -- someone of your own ------------------------------------------------------------------------

const KEEPER: Playable = {
  name: 'Aldous Brine', concept: 'a retired keeper of the light', best: 'Wits', face: '',
  look: 'a heavy man of sixty in an oilskin coat', data: 'c1:0:start:drowned-light:99', own: true,
};
const OWN_WORDS = {
  yours: 'Yours', write: 'Describe someone of your own', write_again: 'Describe someone else',
  make: 'Make them', write_ask: 'Who would you play? Tell me in a sentence.',
  placeholder: 'A retired lighthouse keeper with a bad knee',
};

/** The shelf of a game that can make a hero from a sentence, with these to play. */
function making(heroes: Playable[]): Home {
  const told = asking(heroes);
  return { ...told, words: { ...told.words, hero: { ...told.words.hero!, ...OWN_WORDS } } };
}

/** Open the shelf of ``first`` and tap its story. The app reads the shelf twice as it
 *  opens (to see that it is signed in, and to show it); what it reads after is ``then``. */
async function openMaking(first: Home, then: Home[] = [], more: Record<string, { status: number; body: unknown }[]> = {}) {
  const made = game({
    'GET /v1/home': [first, first, ...then].map((body) => ({ status: 200, body })),
    ...more,
  });
  await render(
    <SessionProvider api={made.api}>
      <Opened />
    </SessionProvider>,
  );
  await waitFor(() => screen.getByTestId('world-drowned-light'));
  await fireEvent.press(screen.getByTestId('world-drowned-light'));
  return made;
}

test('under the faces is a line that opens a box, and a sentence written there becomes someone to play', async () => {
  const { calls } = await openMaking(making([MIRA, TOBIAS]), [making([MIRA, TOBIAS, KEEPER])], {
    'POST /v1/hero': [{ status: 200, body: { hero: KEEPER, words: '' } }],
    'POST /v1/turns': [SCENE],
  });
  // Shut until asked for: the story's own people are the first thing seen.
  expect(screen.queryByTestId('describe-input')).toBeNull();
  expect(screen.getByText('Describe someone of your own')).toBeTruthy();
  await fireEvent.press(screen.getByTestId('describe-own'));
  expect(screen.getByText('Who would you play? Tell me in a sentence.')).toBeTruthy();
  const box = screen.getByTestId('describe-input');
  expect(box.props.placeholder).toBe('A retired lighthouse keeper with a bad knee');
  expect(box.props.maxLength).toBe(300);
  // A word or two makes nobody: the button waits for a sentence.
  await fireEvent.changeText(box, 'a man');
  expect(screen.getByTestId('describe-make')).toBeDisabled();
  await fireEvent.changeText(box, '  a retired lighthouse keeper with a bad knee ');
  expect(screen.getByTestId('describe-make')).toBeEnabled();
  await fireEvent.press(screen.getByTestId('describe-make'));
  // The game is asked once, with the sentence as it was written.
  await waitFor(() => screen.getByTestId('hero-2'));
  // It is a move like any other, with an id of its own: sent twice, it is made once.
  const asked = calls.filter((call) => call.url.endsWith('/v1/hero'));
  expect(asked.map((call) => call.body)).toEqual([
    { id: expect.stringMatching(/^[A-Za-z0-9_-]{8,64}$/), sentence: 'a retired lighthouse keeper with a bad knee', agree: false },
  ]);
  expect(screen.queryByText('Make them (I am 18 or over)')).toBeNull();
  // They stand last, marked as theirs, and are the one chosen. The box has shut.
  expect(screen.getByText('Aldous Brine')).toBeTruthy();
  expect(screen.getByText('Yours · Best at Wits')).toBeTruthy();
  expect(screen.getByText('Best at Might')).toBeTruthy(); // the story's own are not marked
  await waitFor(() => expect(screen.getByTestId('hero-2')).toBeSelected());
  expect(screen.getByTestId('hero-0')).not.toBeSelected();
  expect(screen.queryByTestId('describe-input')).toBeNull();
  expect(screen.getByText('Describe someone else')).toBeTruthy();
  expect(screen.queryByTestId('hero-face-2-picture')).toBeNull(); // nobody drew them
  // And the story begins as them, by the button the game gave for them.
  await fireEvent.press(screen.getByRole('button', { name: 'Begin as Aldous' }));
  await waitFor(() => expect(router.navigate).toHaveBeenCalledWith('/story'));
  const sent = calls.filter((call) => call.url.endsWith('/v1/turns')).map((call) => call.body);
  expect(sent).toEqual([expect.objectContaining({ kind: 'tap', data: 'c1:0:start:drowned-light:99' })]);
});

test('when the game will not make them it says why in its own words, and the box stays open', async () => {
  const { calls } = await openMaking(making([MIRA, TOBIAS]), [], {
    'POST /v1/hero': [
      { status: 200, body: { hero: null, words: 'Heroes here are grown. Tell me about someone of eighteen or more.' } },
    ],
  });
  await fireEvent.press(screen.getByTestId('describe-own'));
  await fireEvent.changeText(screen.getByTestId('describe-input'), 'a brave child of nine');
  await fireEvent.press(screen.getByTestId('describe-make'));
  await waitFor(() => screen.getByTestId('describe-said'));
  expect(screen.getByTestId('describe-said')).toHaveTextContent(
    'Heroes here are grown. Tell me about someone of eighteen or more.',
  );
  expect(screen.getByTestId('describe-input').props.value).toBe('a brave child of nine'); // theirs to mend
  expect(screen.queryByTestId('hero-2')).toBeNull();
  expect(screen.getByTestId('hero-0')).toBeSelected();
  expect(calls.filter((call) => call.url.endsWith('/v1/home')).length).toBe(2); // nothing to read again
});

test('for someone who has yet to say they may play, the button says it and the game is told it was pressed', async () => {
  const fresh = making([MIRA, TOBIAS]);
  const unsaid: Home = {
    ...fresh,
    words: { ...fresh.words, hero: { ...fresh.words.hero!, make: 'Make them (I am 18 or over)', agree: true } },
  };
  const { calls } = await openMaking(unsaid, [making([MIRA, TOBIAS, KEEPER])], {
    'POST /v1/hero': [{ status: 200, body: { hero: KEEPER, words: '' } }],
  });
  await fireEvent.press(screen.getByTestId('describe-own'));
  await fireEvent.changeText(screen.getByTestId('describe-input'), 'a retired lighthouse keeper');
  // The game's own words for it, as a story's own button has: nothing is said for them.
  expect(screen.getByTestId('describe-make')).toHaveTextContent('Make them (I am 18 or over)');
  await fireEvent.press(screen.getByTestId('describe-make'));
  await waitFor(() => screen.getByTestId('hero-2'));
  const asked = calls.filter((call) => call.url.endsWith('/v1/hero')).map((call) => call.body);
  expect(asked).toEqual([expect.objectContaining({ sentence: 'a retired lighthouse keeper', agree: true })]);
});

test('what the game asks back about a sentence is asked in its words, and answered by its buttons', async () => {
  const which = { hero: null, words: 'Is that you, or the hero you would play?', ask: [
    { label: 'That is my hero', answer: 'hero' }, { label: 'That is me', answer: 'me' },
  ] };
  const grown = { hero: null, words: 'Heroes here are grown. Tell me about someone of eighteen or more.', ask: [] };
  const { calls } = await openMaking(making([MIRA, TOBIAS]), [], {
    'POST /v1/hero': [{ status: 200, body: which }, { status: 200, body: grown }],
  });
  await fireEvent.press(screen.getByTestId('describe-own'));
  expect(screen.queryByTestId('describe-answer-hero')).toBeNull(); // nothing is asked unasked
  await fireEvent.changeText(screen.getByTestId('describe-input'), "I'm sixteen, a squire with a stolen horse");
  await fireEvent.press(screen.getByTestId('describe-make'));
  await waitFor(() => screen.getByTestId('describe-answer-hero'));
  expect(screen.getByTestId('describe-said')).toHaveTextContent('Is that you, or the hero you would play?');
  expect(screen.getByTestId('describe-answer-hero')).toHaveTextContent('That is my hero');
  expect(screen.getByTestId('describe-answer-me')).toHaveTextContent('That is me');
  await fireEvent.press(screen.getByTestId('describe-answer-hero'));
  // Answered once: the game's word stands, the buttons are gone, the sentence is theirs to mend.
  await waitFor(() =>
    expect(screen.getByTestId('describe-said')).toHaveTextContent('Heroes here are grown. Tell me about someone of eighteen or more.'),
  );
  expect(screen.queryByTestId('describe-answer-hero')).toBeNull();
  expect(screen.queryByTestId('describe-answer-me')).toBeNull();
  expect(screen.getByTestId('describe-input').props.value).toBe("I'm sixteen, a squire with a stolen horse");
  const sent = calls.filter((call) => call.url.endsWith('/v1/hero')).map((call) => call.body);
  expect(sent).toEqual([
    expect.objectContaining({ sentence: "I'm sixteen, a squire with a stolen horse" }),
    { id: expect.stringMatching(/^[A-Za-z0-9_-]{8,64}$/), answer: 'hero' },
  ]);
  expect((sent[0] as { id: string }).id).not.toBe((sent[1] as { id: string }).id);
});

test('a new sentence puts an unanswered question away', async () => {
  const which = { hero: null, words: 'Is that you, or the hero you would play?', ask: [
    { label: 'That is my hero', answer: 'hero' }, { label: 'That is me', answer: 'me' },
  ] };
  await openMaking(making([MIRA, TOBIAS]), [], {
    'POST /v1/hero': [
      { status: 200, body: which },
      { status: 500, body: { error: 'failed', message: 'something went wrong here' } },
    ],
  });
  await fireEvent.press(screen.getByTestId('describe-own'));
  await fireEvent.changeText(screen.getByTestId('describe-input'), "I'm sixteen, a squire");
  await fireEvent.press(screen.getByTestId('describe-make'));
  await waitFor(() => screen.getByTestId('describe-answer-me'));
  // They write someone else, and this time the game cannot be reached: the old question
  // is not left standing under what went wrong.
  await fireEvent.changeText(screen.getByTestId('describe-input'), 'a retired lighthouse keeper');
  await fireEvent.press(screen.getByTestId('describe-make'));
  await waitFor(() => expect(screen.getByTestId('describe-said')).not.toHaveTextContent('Is that you'));
  expect(screen.queryByTestId('describe-answer-me')).toBeNull();
  expect(screen.queryByTestId('describe-answer-hero')).toBeNull();
});

const THEIR_FACE = '/v1/kept/hero/0123456789abcdef0123456789abcdef.jpg';

/** Let this much time go by on a clock the test holds, a little at a time: what a look
 *  at the shelf brings back is on screen before the next one is due. */
async function passing(ms: number) {
  for (let gone = 0; gone < ms; gone += 250) {
    await act(async () => {
      await jest.advanceTimersByTimeAsync(250);
    });
  }
}

test('a hero of their own has their face where their plan draws one, and it is asked for as them', async () => {
  await openMaking(making([MIRA, TOBIAS, { ...KEEPER, face: THEIR_FACE }]));
  // Theirs alone: fetched with their sign-in, as a picture kept beside one of their stories is.
  expect(screen.getByTestId('hero-face-2-picture').props.source).toEqual({
    uri: `http://game${THEIR_FACE}`, headers: { Authorization: 'Bearer tok-kept' },
  });
  // A story's own people are anyone's to see, and are asked for plainly.
  expect(screen.getByTestId('hero-face-1-picture').props.source).toEqual({
    uri: 'http://game/v1/art/drowned-light/hero-2.jpg',
  });
  // Theirs was drawn on the game's machine, margins and all, as the people of a story
  // are: it is shown a little larger than its arch, so that the margin falls outside. A
  // story's own heroes shipped trimmed, and fill theirs as they are.
  const arch = StyleSheet.flatten(screen.getByTestId('hero-face-2').props.style);
  const theirs = StyleSheet.flatten(screen.getByTestId('hero-face-2-picture').props.style);
  const shipped = StyleSheet.flatten(screen.getByTestId('hero-face-1-picture').props.style);
  expect(theirs.width).toBeCloseTo(arch.width * 1.19);
  expect(shipped.width).toBeCloseTo(arch.width);
});

test('while their face is being drawn the shelf is looked at again, and the face arrives where they are looking', async () => {
  jest.useFakeTimers();
  try {
    const coming = making([MIRA, TOBIAS, { ...KEEPER, coming: true }]);
    const drawn = making([MIRA, TOBIAS, { ...KEEPER, face: THEIR_FACE }]);
    const { calls } = await openMaking(coming, [coming, drawn]);
    const looks = () => calls.filter((call) => call.url.endsWith('/v1/home')).length;
    expect(looks()).toBe(2); // opening the shelf, and nothing since
    expect(screen.queryByTestId('hero-face-2-picture')).toBeNull();
    await act(async () => {
      await jest.advanceTimersByTimeAsync(2499);
    });
    expect(looks()).toBe(2);
    await act(async () => {
      await jest.advanceTimersByTimeAsync(1);
    });
    expect(looks()).toBe(3); // still being drawn: looked at once more
    expect(screen.queryByTestId('hero-face-2-picture')).toBeNull();
    await passing(3000);
    expect(looks()).toBe(4);
    expect(screen.getByTestId('hero-face-2-picture')).toBeTruthy();
    // It has come: nothing more is asked for.
    await passing(60_000);
    expect(looks()).toBe(4);
  } finally {
    jest.useRealTimers();
  }
});

test('a face that never comes is looked for six times, further and further apart, and no more', async () => {
  jest.useFakeTimers();
  try {
    const coming = making([MIRA, TOBIAS, { ...KEEPER, coming: true }]);
    const { calls } = await openMaking(coming, Array.from({ length: 20 }, () => coming));
    const looks = () => calls.filter((call) => call.url.endsWith('/v1/home')).length - 2;
    // Soon at first, when a face takes seconds; then less often, for a game that is busy.
    const seen: number[] = [];
    for (const until of [2500, 5000, 10_000, 20_000, 40_000, 80_000, 300_000]) {
      await passing(until - (seen.length ? [2500, 5000, 10_000, 20_000, 40_000, 80_000][seen.length - 1] : 0));
      seen.push(looks());
    }
    expect(seen).toEqual([1, 2, 3, 4, 5, 6, 6]);
  } finally {
    jest.useRealTimers();
  }
});

test('a look that fails is no fault, and the next is made all the same', async () => {
  jest.useFakeTimers();
  try {
    const coming = making([MIRA, TOBIAS, { ...KEEPER, coming: true }]);
    const drawn = making([MIRA, TOBIAS, { ...KEEPER, face: THEIR_FACE }]);
    const away = { status: 503, body: { error: { code: 'away', message: 'The game is away.' } } };
    // Two looks find the game away, and the third finds the face.
    const { calls } = await openMaking(coming, [], {
      'GET /v1/home': [{ status: 200, body: coming }, { status: 200, body: coming }, away, away, { status: 200, body: drawn }],
    });
    const looks = () => calls.filter((call) => call.url.endsWith('/v1/home')).length;
    await passing(5500);
    expect(looks()).toBe(4);
    expect(screen.getByRole('header', { name: 'Who will you be?' })).toBeTruthy(); // still choosing
    expect(screen.queryByTestId('hero-face-2-picture')).toBeNull();
    await passing(5000); // each wait is longer than the last
    expect(looks()).toBe(5);
    expect(screen.getByTestId('hero-face-2-picture')).toBeTruthy();
  } finally {
    jest.useRealTimers();
  }
});

test('gone back to the shelf, nothing more is looked for, and nothing is opened again', async () => {
  jest.useFakeTimers();
  try {
    const coming = making([MIRA, TOBIAS, { ...KEEPER, coming: true }]);
    const { calls } = await openMaking(coming, Array.from({ length: 20 }, () => coming));
    const looks = () => calls.filter((call) => call.url.endsWith('/v1/home')).length;
    await passing(1000);
    await fireEvent.press(screen.getByTestId('hero-back'));
    expect(screen.getByTestId('shelf')).toBeTruthy();
    await passing(30_000);
    expect(looks()).toBe(2);
    expect(screen.getByTestId('shelf')).toBeTruthy();
  } finally {
    jest.useRealTimers();
  }
});

test('a look that comes back after they have gone back to the shelf opens nothing', async () => {
  jest.useFakeTimers();
  try {
    const coming = making([MIRA, TOBIAS, { ...KEEPER, coming: true }]);
    const made = game({ 'GET /v1/home': Array.from({ length: 6 }, () => ({ status: 200, body: coming })) });
    // From here on the shelf takes a second to answer: long enough to go back in.
    const read = made.api.home.bind(made.api);
    let slow = false;
    made.api.home = async () => {
      const found = await read();
      if (slow) await new Promise((resolve) => setTimeout(resolve, 1000));
      return found;
    };
    await render(
      <SessionProvider api={made.api}>
        <Opened />
      </SessionProvider>,
    );
    await waitFor(() => screen.getByTestId('world-drowned-light'));
    await fireEvent.press(screen.getByTestId('world-drowned-light'));
    slow = true;
    await passing(2750); // the look has been asked for, and has not come back
    expect(made.calls.filter((call) => call.url.endsWith('/v1/home')).length).toBe(3);
    await fireEvent.press(screen.getByTestId('hero-back'));
    await passing(3000); // it comes back to someone who is at the shelf
    expect(screen.getByTestId('shelf')).toBeTruthy();
    expect(screen.queryByRole('header', { name: 'Who will you be?' })).toBeNull();
  } finally {
    jest.useRealTimers();
  }
});

/** A game whose shelf can be made slow to answer, and whose hero-maker can be too: long
 *  enough for something else to happen first. */
function slowly(answers: Parameters<typeof game>[0]) {
  const made = game(answers);
  const slow = { shelf: 0, maker: 0 };
  const read = made.api.home.bind(made.api);
  const describe = made.api.describeHero.bind(made.api);
  made.api.home = async () => {
    const wait = slow.shelf;
    const found = await read();
    if (wait) await new Promise((resolve) => setTimeout(resolve, wait));
    return found;
  };
  made.api.describeHero = async (sentence: string, agree: boolean) => {
    const wait = slow.maker;
    const told = await describe(sentence, agree);
    if (wait) await new Promise((resolve) => setTimeout(resolve, wait));
    return told;
  };
  return { ...made, slow };
}

const FERRYMAN: Playable = {
  name: 'Tomas Wren', concept: 'a ferryman with one good eye', best: 'Wits', face: '',
  look: 'a lean man of fifty in a tarred coat', data: 'c1:0:start:drowned-light:99', own: true,
};

test('a look that comes back late is not put over a newer reading of the shelf', async () => {
  jest.useFakeTimers();
  try {
    const first = making([MIRA, TOBIAS, { ...KEEPER, coming: true }]);
    const second = making([MIRA, TOBIAS, { ...FERRYMAN, coming: true }]);
    const made = slowly({
      // Opening reads the shelf twice. Then a look, asked for while the keeper was theirs;
      // then the reading that follows making the ferryman; then whatever looks follow.
      'GET /v1/home': [first, first, first, second, second, second].map((body) => ({ status: 200, body })),
      'POST /v1/hero': [{ status: 200, body: { hero: FERRYMAN, words: '' } }],
    });
    await render(
      <SessionProvider api={made.api}>
        <Opened />
      </SessionProvider>,
    );
    await waitFor(() => screen.getByTestId('world-drowned-light'));
    await fireEvent.press(screen.getByTestId('world-drowned-light'));
    expect(screen.getByText('Aldous Brine')).toBeTruthy();
    made.slow.shelf = 3000; // the look that is about to be asked for will be three seconds coming back
    await passing(2600);
    made.slow.shelf = 0;
    // Meanwhile they describe someone else, and the shelf read after that comes straight back.
    await fireEvent.press(screen.getByTestId('describe-own'));
    await fireEvent.changeText(screen.getByTestId('describe-input'), 'a ferryman with one good eye and a debt');
    await fireEvent.press(screen.getByTestId('describe-make'));
    await passing(500);
    expect(screen.getByText('Tomas Wren')).toBeTruthy();
    // The old look comes back now, saying the keeper is theirs. It is old news.
    await passing(3000);
    expect(screen.getByText('Tomas Wren')).toBeTruthy();
    expect(screen.queryByText('Aldous Brine')).toBeNull();
  } finally {
    jest.useRealTimers();
  }
});

test('someone made after they have gone back to the shelf opens nothing', async () => {
  jest.useFakeTimers();
  try {
    const before = making([MIRA, TOBIAS]);
    const after = making([MIRA, TOBIAS, KEEPER]);
    const made = slowly({
      'GET /v1/home': [before, before, after, after].map((body) => ({ status: 200, body })),
      'POST /v1/hero': [{ status: 200, body: { hero: KEEPER, words: '' } }],
    });
    await render(
      <SessionProvider api={made.api}>
        <Opened />
      </SessionProvider>,
    );
    await waitFor(() => screen.getByTestId('world-drowned-light'));
    await fireEvent.press(screen.getByTestId('world-drowned-light'));
    made.slow.maker = 2000; // the Game Master takes a moment over them
    await fireEvent.press(screen.getByTestId('describe-own'));
    await fireEvent.changeText(screen.getByTestId('describe-input'), 'a retired lighthouse keeper with a bad knee');
    await fireEvent.press(screen.getByTestId('describe-make'));
    await passing(500);
    await fireEvent.press(screen.getByTestId('hero-back'));
    expect(screen.getByTestId('shelf')).toBeTruthy();
    await passing(4000); // they are made, and the shelf is read again
    expect(made.calls.filter((call) => call.url.endsWith('/v1/home')).length).toBe(3);
    expect(screen.getByTestId('shelf')).toBeTruthy();
    expect(screen.queryByRole('header', { name: 'Who will you be?' })).toBeNull();
  } finally {
    jest.useRealTimers();
  }
});

test('a face that never came is looked for again when they come back to choose, or make someone else', async () => {
  jest.useFakeTimers();
  try {
    const coming = making([MIRA, TOBIAS, { ...KEEPER, coming: true }]);
    const { calls } = await openMaking(coming, Array.from({ length: 40 }, () => coming), {
      'POST /v1/hero': [{ status: 200, body: { hero: KEEPER, words: '' } }],
    });
    const looks = () => calls.filter((call) => call.url.endsWith('/v1/home')).length;
    await passing(90_000);
    expect(looks()).toBe(2 + 6);
    // Someone else in their place, while the first face is still not there: theirs is looked for.
    await fireEvent.press(screen.getByTestId('describe-own'));
    await fireEvent.changeText(screen.getByTestId('describe-input'), 'a ferryman with one good eye and a debt');
    await fireEvent.press(screen.getByTestId('describe-make'));
    await passing(250);
    expect(looks()).toBe(2 + 6 + 1); // the shelf, read again once they are made
    await passing(90_000);
    expect(looks()).toBe(2 + 6 + 1 + 6);
    // Back to the shelf and in again: looked for afresh.
    await fireEvent.press(screen.getByTestId('hero-back'));
    await fireEvent.press(screen.getByTestId('world-drowned-light'));
    await passing(90_000);
    expect(looks()).toBe(2 + 6 + 1 + 6 + 6);
  } finally {
    jest.useRealTimers();
  }
});

test('nobody whose face is being drawn, and the shelf is left alone', async () => {
  jest.useFakeTimers();
  try {
    const { calls } = await openMaking(making([MIRA, TOBIAS, KEEPER]), [making([MIRA, TOBIAS, KEEPER])]);
    await passing(60_000);
    expect(calls.filter((call) => call.url.endsWith('/v1/home')).length).toBe(2);
  } finally {
    jest.useRealTimers();
  }
});

test('a game that cannot make one offers nothing, and one that has made one offers another', async () => {
  // An older game: it sends who can be played, and no words for anyone else.
  await openMaking(asking([MIRA, TOBIAS]));
  expect(screen.getByTestId('hero-1')).toBeTruthy();
  expect(screen.queryByTestId('describe-own')).toBeNull();
  await screen.unmount();
  // Someone who has one already is offered another, in those words.
  await openMaking(making([MIRA, TOBIAS, KEEPER]));
  expect(screen.getByTestId('describe-own')).toHaveTextContent('Describe someone else');
  expect(screen.getByTestId('hero-0')).toBeSelected(); // the first is still who a tap begins as
});
