import { render, screen, waitFor } from '@testing-library/react-native';

import { LegalPage } from '@/components/legal-page';
import { fillLegal } from '@/content/fill';
import { privacy, terms } from '@/content/legal';
import { SessionProvider } from '@/lib/session';

import { game } from './support';

jest.mock('@/lib/store', () => ({
  read: async () => null,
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

const SITE = { status: 200, body: { version: '0.1.0', telegram: '', ios: '', devices: false } };

test('the copy that ships with the app has no note to the owner and no blank left open', () => {
  for (const shipped of [terms, privacy]) {
    const text = fillLegal(shipped);
    expect(text).not.toMatch(/\{\{|Draft for the owner|\[VERIFY\]|\[[A-Z ]{6,}\]/);
    expect(text.startsWith('# Paracosm ')).toBe(true);
  }
  expect(fillLegal(terms)).toContain('offered by the maker of Paracosm');
  expect(fillLegal(terms, { seller: 'Lantern & Reed LLC' })).toContain('offered by Lantern & Reed LLC');
});

test("the page shows the game's own copy, which carries the seller's details", async () => {
  const fromGame = '# Paracosm terms of use\n\nOffered by Lantern & Reed LLC.\n\n## 1. What this is\n\nA game.\n';
  const { api, calls } = game({
    'GET /v1/site': [SITE],
    'GET /v1/legal/terms': [{ status: 200, body: { name: 'terms', title: 'Paracosm terms of use', markdown: fromGame, version: '2027-01', draft: false } }],
  });
  await render(
    <SessionProvider api={api}>
      <LegalPage name="terms" shipped={terms} />
    </SessionProvider>,
  );
  await waitFor(() => screen.getByText('Offered by Lantern & Reed LLC.'));
  expect(calls.some((call) => call.url === 'http://game/v1/legal/terms' && call.auth === '')).toBe(true);
});

test('when the game cannot be reached, the copy that shipped with the app is shown', async () => {
  const { api } = game({});
  await render(
    <SessionProvider api={api}>
      <LegalPage name="terms" shipped={terms} />
    </SessionProvider>,
  );
  await waitFor(() => screen.getByText('Paracosm terms of use'));
  expect(screen.getByText(/offered by the maker of Paracosm/)).toBeTruthy();
  expect(screen.queryByText(/Draft for the owner/)).toBeNull();
});
