import { fireEvent, render, screen, waitFor } from '@testing-library/react-native';
import { Linking } from 'react-native';

import PlansScreen from '@/app/plans';
import type { PlansView } from '@/lib/api';
import * as store from '@/lib/purchases';
import { SessionProvider } from '@/lib/session';

import { game } from './support';

// The store's own code runs only on a phone. Here it is stood in for: what the screen asks
// of it, and what the screen does with its answers, are what is tested.
jest.mock('@/lib/purchases', () => ({
  canBuy: true,
  openStore: jest.fn(async () => undefined),
  storePrices: jest.fn(async () => ({
    'paracosm.resident.monthly': '$4.99',
    'paracosm.worldbuilder.monthly': '$14.99',
    'paracosm.chronicle': '$1.99',
  })),
  buy: jest.fn(async () => 'bought'),
  restore: jest.fn(async () => undefined),
}));
jest.mock('@/lib/store', () => ({
  read: async (key: string) => (key === 'paracosm.agreed' ? '1' : key === 'paracosm.token' ? 'tok-kept' : null),
  write: async () => undefined,
  forget: async () => undefined,
  installSecret: async () => 'f'.repeat(64),
}));
jest.mock('@/lib/telegram', () => ({ telegramInitData: () => '', startCode: () => '', startParam: () => '' }));
jest.mock('expo-router', () => ({ router: { navigate: jest.fn() } }));
jest.mock('react-native-safe-area-context', () => {
  const { View } = jest.requireActual('react-native');
  return { SafeAreaView: View };
});

const shop = store as jest.Mocked<typeof store>;

const visitor: PlansView = {
  selling: true,
  may_buy_plan: true,
  sandbox: false,
  store_user: 'su_0123456789abcdef01234567',
  sdk_key: 'appl_public_key',
  held: null,
  lines: ['You are playing as a Visitor: complete short stories, 2 new ones a week.'],
  plans: [
    { id: 'plan:resident', key: 'resident', name: 'Resident', rank: 1, usd: 4.99, apple: 'paracosm.resident.monthly', blurb: 'Full-length stories. 800 turns.' },
    { id: 'plan:worldbuilder', key: 'worldbuilder', name: 'Worldbuilder', rank: 2, usd: 14.99, apple: 'paracosm.worldbuilder.monthly', blurb: 'Epics. The premium Game Master.' },
  ],
  extras: [],
  manage: 'https://apps.apple.com/account/subscriptions',
  words: 'A plan renews every month through your Apple ID until you cancel it.',
};

const worldbuilder: PlansView = {
  ...visitor,
  held: { plan: 'worldbuilder', name: 'Worldbuilder', source: 'apple', platform: 'apple', state: 'active', date: '12 January' },
  lines: ['Your plan: Worldbuilder.', 'It renews on 12 January through the App Store, unless you stop it there.'],
};

const home = { status: 200, body: { version: '0.1.0', player: { new: false, stories_finished: 1, plan: 'Visitor', founder: null, linked: ['app'] }, open: null, worlds: [], daily: null, news: [], last_seq: 0, words: { welcome: '', adults: '' } } };

async function open(answers: Record<string, { status: number; body: unknown }[]>) {
  const made = game({ 'GET /v1/home': [home], ...answers });
  await render(
    <SessionProvider api={made.api}>
      <PlansScreen />
    </SessionProvider>,
  );
  return made;
}

beforeEach(() => {
  jest.clearAllMocks();
  shop.buy.mockResolvedValue('bought');
});

test('a plan is shown with what it gives from the game and what it costs from the store', async () => {
  const { calls } = await open({ 'GET /v1/plans': [{ status: 200, body: visitor }] });
  await screen.findByText('Resident · $4.99 a month');
  expect(screen.getByText('Full-length stories. 800 turns.')).toBeTruthy();
  expect(screen.getByText('Worldbuilder · $14.99 a month')).toBeTruthy();
  expect(screen.getByText(visitor.lines[0])).toBeTruthy();
  // The sentence Apple asks for, and the two links, are on the screen where the buying is.
  expect(screen.getByText(visitor.words)).toBeTruthy();
  expect(screen.getByLabelText('Terms')).toBeTruthy();
  expect(screen.getByLabelText('Privacy')).toBeTruthy();
  expect(screen.getByLabelText('Restore purchases')).toBeTruthy();
  // The store was opened for this buyer, under the name the game gave, and asked its prices.
  expect(shop.openStore).toHaveBeenCalledWith('appl_public_key', 'su_0123456789abcdef01234567');
  expect(shop.storePrices).toHaveBeenCalledWith(['paracosm.resident.monthly', 'paracosm.worldbuilder.monthly']);
  expect(calls.filter((call) => call.url.endsWith('/v1/plans')).length).toBe(1);
});

test('after a purchase the app decides nothing: it asks the game to look, and shows what it says', async () => {
  const { calls } = await open({
    'GET /v1/plans': [{ status: 200, body: visitor }],
    'POST /v1/store/sync': [{ status: 200, body: worldbuilder }],
  });
  await fireEvent.press(await screen.findByTestId('buy-worldbuilder'));
  await screen.findByText('Thank you. You are a Worldbuilder now.');
  expect(shop.buy).toHaveBeenCalledWith('paracosm.worldbuilder.monthly');
  expect(calls.some((call) => call.method === 'POST' && call.url.endsWith('/v1/store/sync'))).toBe(true);
  // It is their plan now: not offered again, and the way to change it is the store's.
  expect(screen.getByText('This is your plan.')).toBeTruthy();
  expect(screen.queryByTestId('buy-worldbuilder')).toBeNull();
  await fireEvent.press(screen.getByTestId('manage'));
  expect(Linking.openURL).toHaveBeenCalledWith('https://apps.apple.com/account/subscriptions');
});

test('closing the store sheet buys nothing and asks the game nothing', async () => {
  shop.buy.mockResolvedValue('cancelled');
  const { calls } = await open({ 'GET /v1/plans': [{ status: 200, body: visitor }] });
  await fireEvent.press(await screen.findByTestId('buy-resident'));
  await waitFor(() => expect(shop.buy).toHaveBeenCalledWith('paracosm.resident.monthly'));
  expect(calls.some((call) => call.url.endsWith('/v1/store/sync'))).toBe(false);
  expect(screen.queryByTestId('said')).toBeNull();
});

test('when the game cannot reach the store, the buyer is told their purchase is safe', async () => {
  await open({
    'GET /v1/plans': [{ status: 200, body: visitor }],
    'POST /v1/store/sync': [{ status: 503, body: { error: 'store_unreachable', message: 'the store could not be reached just now. Your purchase is safe, and will show here shortly' } }],
  });
  await fireEvent.press(await screen.findByTestId('buy-resident'));
  await screen.findByText(/Your purchase is safe/);
});

test('a purchase the store refuses is said plainly', async () => {
  shop.buy.mockRejectedValue(new Error('The purchase did not go through.'));
  const { calls } = await open({ 'GET /v1/plans': [{ status: 200, body: visitor }] });
  await fireEvent.press(await screen.findByTestId('buy-resident'));
  await screen.findByText('The purchase did not go through.');
  expect(calls.some((call) => call.url.endsWith('/v1/store/sync'))).toBe(false);
});

test('restoring asks the store, then the game', async () => {
  await open({
    'GET /v1/plans': [{ status: 200, body: visitor }],
    'POST /v1/store/sync': [{ status: 200, body: worldbuilder }],
  });
  await fireEvent.press(await screen.findByTestId('restore'));
  await screen.findByText('Found: Worldbuilder.');
  expect(shop.restore).toHaveBeenCalledTimes(1);
});

test('a plan held through Telegram is shown, and no second one is offered', async () => {
  const elsewhere: PlansView = {
    ...visitor,
    may_buy_plan: false,
    held: { plan: 'resident', name: 'Resident', source: 'stars', platform: 'telegram', state: 'active', date: '3 January' },
    lines: ['Your plan: Resident.'],
    extras: [{ id: 'chronicle', name: 'Illustrated chronicle', usd: 1.99, apple: 'paracosm.chronicle', about: 'Your finished story as an illustrated keepsake.' }],
    words: 'You have Resident through Telegram. It is changed or stopped there: send /plans to the bot.',
  };
  await open({ 'GET /v1/plans': [{ status: 200, body: elsewhere }] });
  await screen.findByText(elsewhere.words);
  expect(screen.getByText('This is your plan.')).toBeTruthy();
  expect(screen.queryByTestId('buy-worldbuilder')).toBeNull();
  expect(screen.queryByTestId('manage')).toBeNull(); // it is not the App Store's to manage
  // Something bought once can still be bought here.
  expect(screen.getByTestId('buy-chronicle')).toBeTruthy();
});

test('where nothing is on sale, nothing is offered and the store is never opened', async () => {
  const closed: PlansView = { ...visitor, selling: false, may_buy_plan: false, store_user: '', sdk_key: '', plans: [], words: 'Plans are not on sale in the app yet.' };
  await open({ 'GET /v1/plans': [{ status: 200, body: closed }] });
  await screen.findByText('Plans are not on sale in the app yet.');
  expect(shop.openStore).not.toHaveBeenCalled();
  expect(screen.queryByLabelText('Restore purchases')).toBeNull();
  expect(screen.getByText(visitor.lines[0])).toBeTruthy();
});

test('a product the store has no price for is not offered', async () => {
  shop.storePrices.mockResolvedValueOnce({ 'paracosm.resident.monthly': '$4.99' });
  await open({ 'GET /v1/plans': [{ status: 200, body: visitor }] });
  await screen.findByText('Resident · $4.99 a month');
  expect(screen.getByText('The store does not have this one just now.')).toBeTruthy();
  expect(screen.queryByTestId('buy-worldbuilder')).toBeNull();
});
