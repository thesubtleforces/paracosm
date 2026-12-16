import { fireEvent, render, screen, waitFor } from '@testing-library/react-native';
import { router } from 'expo-router';
import { StyleSheet } from 'react-native';

import HomeScreen from '@/app/index';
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
      data: 'c1:0:start:drowned-light',
    },
  ],
  daily: null,
  news: [],
  last_seq: 0,
  words: {
    opening: 'Someone has cut the clapper out of the great bell. The festival is in three days.',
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
  await open([], { ...home, words: { welcome: 'Paracosm.', adults: 'For adults.' } });
  expect(screen.getByTestId('shelf').props.children).toContain('Choose a story');
  // And an older game sends no story lines and no word under the name: neither is made up.
  expect(screen.queryByTestId('epigraph')).toBeNull();
  expect(screen.queryByTestId('the-word')).toBeNull();
});

test('the shelf opens on two lines of a story, then the Game Master, with the word under the name', async () => {
  await open([]);
  // A line each: where the first ends, the second begins.
  expect(screen.getByTestId('epigraph').props.children).toBe(
    'Someone has cut the clapper out of the great bell.\nThe festival is in three days.',
  );
  expect(screen.getByTestId('epigraph').props.accessibilityLabel).toBe(home.words.opening);
  expect(screen.getByTestId('welcome').props.children).toBe('There you are. I kept a light on.');
  expect(screen.getByTestId('the-word').props.children).toBe('n. a richly detailed imaginary world.');
  expect(screen.getByText('Or tell me about a world of your own')).toBeTruthy();
  expect(screen.getByTestId('lantern')).toBeTruthy(); // the Game Master's face, beside what it says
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
  expect(screen.getByTestId('hero-face-1-picture').props.source).toEqual({ uri: 'http://game/v1/art/drowned-light/hero-2.jpg' });
  expect(screen.getByTestId('hero-face-0')).toBeTruthy();
  expect(screen.queryByTestId('hero-face-0-picture')).toBeNull();
  // To a screen reader each is one thing to choose, said with how they look.
  expect(screen.getByRole('radio', { name: 'Tobias Kell, a pilot off the harbour boats. how Tobias Kell looks' })).toBeTruthy();
  // The first is chosen already, so a story is two taps away and no more.
  expect(screen.getByTestId('hero-0')).toBeSelected();
  expect(screen.getByTestId('hero-1')).not.toBeSelected();
  expect(screen.getByRole('button', { name: 'Begin as Mira' })).toBeTruthy();

  await fireEvent.press(screen.getByTestId('hero-1'));
  expect(screen.getByTestId('hero-1')).toBeSelected();
  expect(screen.getByTestId('hero-0')).not.toBeSelected();
  await fireEvent.press(screen.getByRole('button', { name: 'Begin as Tobias' }));
  await waitFor(() => expect(router.navigate).toHaveBeenCalledWith('/story'));
  const sent = calls.filter((call) => call.method === 'POST').map((call) => call.body);
  expect(sent).toEqual([expect.objectContaining({ kind: 'tap', data: 'c1:0:start:drowned-light:1' })]);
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
