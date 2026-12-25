import { act, fireEvent, render, screen, waitFor } from '@testing-library/react-native';

import WalkScreen from '@/app/walk';
import { asksFirst, browserName, doorWords, insideOf, placeOf, sceneLink, type Seen, wayOut } from '@/lib/door';
import * as oyster from '@/lib/oyster';

import { game } from './support';

// A scene's link tapped in a chat opens in that app's own browser. Before its pass is
// traded, and so before anything is started, the page looks at where it is.
jest.mock('@/lib/oyster', () => ({ CAN_TRAVEL: true, travel: jest.fn() }));
jest.mock('@/lib/projector', () => ({ CAN_PROJECT: true, project: jest.fn() }));
jest.mock('@/lib/session', () => ({ API_URL: 'http://game' }));

const world = oyster as jest.Mocked<typeof oyster>;

// What each browser calls itself. Telegram's own, on both kinds of phone, calls itself
// what Safari or Chrome does: read from Telegram's published source on 15 December 2026.
const SAFARI =
  'Mozilla/5.0 (iPhone; CPU iPhone OS 18_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.5 Mobile/15E148 Safari/604.1';
const CHROME_ON_IPHONE =
  'Mozilla/5.0 (iPhone; CPU iPhone OS 18_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) CriOS/140.0.7339.101 Mobile/15E148 Safari/604.1';
const AN_APPS_VIEW_ON_IPHONE =
  'Mozilla/5.0 (iPhone; CPU iPhone OS 18_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Mobile/15E148';
const CHROME =
  'Mozilla/5.0 (Linux; Android 16; K) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/141.0.0.0 Mobile Safari/537.36';
const AN_APPS_VIEW_ON_ANDROID =
  'Mozilla/5.0 (Linux; Android 16; Pixel 9 Build/BP2A.250805.005; wv) AppleWebKit/537.36 (KHTML, like Gecko) Version/4.0 Chrome/141.0.0.0 Mobile Safari/537.36';
const INSTAGRAM = `${SAFARI} Instagram 398.0.0.20.80 (iPhone16,1; iOS 18_5; en_US)`;
const A_COMPUTER =
  'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/141.0.0.0 Safari/537.36';

const seen = (userAgent: string, more: Partial<Seen> = {}): Seen => ({ userAgent, proxy: false, rtc: true, ...more });

const PASS = 'p'.repeat(32);
const opened = {
  status: 200,
  body: {
    token: 'page-token',
    title: 'The Silent Bell',
    seconds: 60,
    model: 'reactor/happy-oyster-adventure',
    kind: 'world',
    scene: { prompt: 'Soft painted illustration. A bell tower.', perspective: 'third_person' },
  },
};
const wait = { status: 200, body: { status: 'wait', ahead: 2, again_in: 30 } };

type Globals = { location?: unknown; navigator?: unknown };
const globals = globalThis as unknown as Globals;
const kept = { location: globals.location, navigator: globals.navigator };

beforeEach(() => {
  jest.clearAllMocks();
  world.travel.mockImplementation(() => new Promise(() => undefined));
});

afterEach(() => {
  globals.location = kept.location;
  globals.navigator = kept.navigator;
});

test('a phone’s own browser is told from a browser inside an app', () => {
  // The phone's own browsers, whoever made them.
  for (const own of [SAFARI, CHROME_ON_IPHONE, CHROME, A_COMPUTER]) {
    expect(placeOf(seen(own)).where).toBe('browser');
    expect(asksFirst(placeOf(seen(own)))).toBe(false);
  }
  // Telegram's own browser calls itself Safari or Chrome. What tells it is the object it
  // gives every page.
  expect(placeOf(seen(SAFARI, { proxy: true }))).toEqual({ where: 'telegram', phone: 'ios', can: true });
  expect(placeOf(seen(CHROME, { proxy: true }))).toEqual({ where: 'telegram', phone: 'android', can: true });
  expect(placeOf(seen(A_COMPUTER, { proxy: true })).phone).toBe('other');
  // Any other app's browser, by the usual signs or by its own name.
  expect(placeOf(seen(AN_APPS_VIEW_ON_IPHONE))).toEqual({ where: 'app', phone: 'ios', can: true });
  expect(placeOf(seen(AN_APPS_VIEW_ON_ANDROID))).toEqual({ where: 'app', phone: 'android', can: true });
  expect(placeOf(seen(INSTAGRAM)).where).toBe('app');
  for (const inside of [seen(SAFARI, { proxy: true }), seen(AN_APPS_VIEW_ON_IPHONE), seen(INSTAGRAM)]) {
    expect(asksFirst(placeOf(inside))).toBe(true);
  }
  // A browser that cannot receive live video is asked about too, wherever it is.
  expect(asksFirst(placeOf(seen(SAFARI, { rtc: false })))).toBe(true);
  expect(insideOf(placeOf(seen(SAFARI)))).toBe('');
  expect(insideOf(placeOf(seen(SAFARI, { proxy: true })))).toBe('telegram');
  expect(insideOf(placeOf(seen(INSTAGRAM)))).toBe('app');
});

test('the way out is an address the phone itself answers to, with the whole link in it', () => {
  const link = sceneLink('https://play.test/', PASS);
  expect(link).toBe(`https://play.test/walk#${PASS}`);
  expect(wayOut('ios', link)).toBe(`x-safari-https://play.test/walk#${PASS}`);
  expect(wayOut('android', link)).toBe(`googlechrome://navigate?url=https%3A%2F%2Fplay.test%2Fwalk%23${PASS}`);
  expect(wayOut('other', link)).toBe('');
  // Only a link that is the game's own, over https, is ever handed on.
  expect(wayOut('ios', `http://play.test/walk#${PASS}`)).toBe('');
  expect(wayOut('android', 'javascript:alert(1)')).toBe('');
  expect(browserName('ios')).toBe('Safari');
  expect(browserName('android')).toBe('Chrome');
});

test('its words say where the page is, and that nothing has been started', () => {
  const telegram = doorWords(placeOf(seen(SAFARI, { proxy: true })));
  expect(telegram.title).toBe('Open this in Safari');
  expect(telegram.body).toBe(
    'This is the browser inside Telegram. A scene plays best in your phone’s own browser, Safari. Nothing has been started yet.',
  );
  expect(telegram.menu).toBe('You can also use this browser’s own menu, and choose “Open in Safari”.');
  expect(doorWords(placeOf(seen(AN_APPS_VIEW_ON_ANDROID))).title).toBe('Open this in Chrome');
  expect(doorWords(placeOf(seen(A_COMPUTER, { proxy: true }))).title).toBe('Open this in your browser');
  const cannot = doorWords(placeOf(seen(SAFARI, { rtc: false })));
  expect(cannot.title).toBe('This browser cannot show a scene');
  expect(cannot.menu).toBe('');
});

test('inside Telegram’s browser the page stops before its pass is traded, and offers the way out', async () => {
  const assigned: string[] = [];
  globals.location = {
    hash: '',
    pathname: '/walk',
    search: '',
    origin: 'https://play.test',
    set href(to: string) {
      assigned.push(to);
    },
  };
  const copies: string[] = [];
  globals.navigator = { clipboard: { writeText: async (text: string) => void copies.push(text) } };
  const made = game({ 'POST /v1/walk/open': [opened], 'POST /v1/walk/enter': [wait] });
  await render(
    <WalkScreen
      api={made.api}
      pass={PASS}
      wait={() => new Promise(() => undefined)}
      timing={{ tried: 20 }}
      seen={seen(SAFARI, { proxy: true })}
    />,
  );
  await waitFor(() => expect(screen.getByText('Open this in Safari')).toBeTruthy());
  // Nothing was asked of the game: the pass is still good, and nothing is started.
  expect(made.calls).toEqual([]);
  await fireEvent.press(screen.getByTestId('walk-out'));
  expect(assigned).toEqual([`x-safari-https://play.test/walk#${PASS}`]);
  // If the phone did not take it, the page is still being looked at, and says what else to do.
  await waitFor(() => expect(screen.getByTestId('walk-tried')).toBeTruthy());
  await fireEvent.press(screen.getByTestId('walk-copy'));
  await waitFor(() => expect(screen.getByTestId('walk-copied')).toBeTruthy());
  expect(copies).toEqual([`https://play.test/walk#${PASS}`]);
  expect(made.calls).toEqual([]);

  // The player may play it where they are. Then the pass is traded, and the game is told
  // where the page was opened, so that its maker can see where scenes play.
  await fireEvent.press(screen.getByTestId('walk-here'));
  await waitFor(() => expect(made.calls.map((c) => c.url.replace('http://game', ''))).toEqual(['/v1/walk/open', '/v1/walk/enter']));
  expect(made.calls[1].body).toEqual({ token: 'page-token', can: ['keys', 'world', 'directed'], in: 'telegram' });
});

test('in the phone’s own browser nothing is asked first, and nothing is said of where', async () => {
  const made = game({ 'POST /v1/walk/open': [opened], 'POST /v1/walk/enter': [wait] });
  await render(<WalkScreen api={made.api} pass={PASS} wait={() => new Promise(() => undefined)} seen={seen(SAFARI)} />);
  await waitFor(() => expect(made.calls.length).toBe(2));
  expect(screen.queryByTestId('walk-out')).toBeNull();
  expect(made.calls[1].body).toEqual({ token: 'page-token', can: ['keys', 'world', 'directed'] });
});

test('a browser that cannot receive live video is told so, and is not offered to play', async () => {
  globals.location = { hash: '', pathname: '/walk', search: '', origin: 'https://play.test', href: '' };
  const made = game({});
  await render(<WalkScreen api={made.api} pass={PASS} seen={seen(CHROME, { rtc: false })} />);
  await waitFor(() => expect(screen.getByText('This browser cannot show a scene')).toBeTruthy());
  expect(screen.queryByTestId('walk-here')).toBeNull();
  expect(screen.queryByTestId('walk-out')).toBeNull();
  expect(screen.getByTestId('walk-copy')).toBeTruthy();
  expect(made.calls).toEqual([]);
});

test('where the link cannot be copied the page says so, and the other ways out remain', async () => {
  globals.location = { hash: '', pathname: '/walk', search: '', origin: 'https://play.test', href: '' };
  globals.navigator = {};
  const made = game({});
  await render(<WalkScreen api={made.api} pass={PASS} seen={seen(AN_APPS_VIEW_ON_ANDROID)} />);
  await waitFor(() => expect(screen.getByText('Open this in Chrome')).toBeTruthy());
  await fireEvent.press(screen.getByTestId('walk-copy'));
  await waitFor(() => expect(screen.getByTestId('walk-copied').props.children).toBe('It could not be copied here.'));
  expect(screen.getByText('You can also use this browser’s own menu, and choose “Open in Chrome”.')).toBeTruthy();
  expect(screen.getByTestId('walk-here')).toBeTruthy();
  await act(async () => undefined);
});
