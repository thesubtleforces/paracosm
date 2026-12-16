import { fireEvent, render, screen, waitFor } from '@testing-library/react-native';
import * as Audio from 'expo-audio';
import * as Haptics from 'expo-haptics';
import * as Video from 'expo-video';
import { Platform, Text } from 'react-native';

import StoryScreen from '@/app/story';
import { ReplyView } from '@/components/reply-view';
import type { Home, Reply } from '@/lib/api';
import { SessionProvider, useSession } from '@/lib/session';

import { game } from './support';

// What only a phone can do is stood in for: what the app asks of it is what is tested.
const mockVoice = { play: jest.fn(), pause: jest.fn(), seekTo: jest.fn(async () => undefined) };
const mockHeard = { playing: false, didJustFinish: false };
jest.mock('expo-audio', () => ({
  useAudioPlayer: jest.fn(() => mockVoice),
  useAudioPlayerStatus: jest.fn(() => mockHeard),
  setAudioModeAsync: jest.fn(async () => undefined),
}));
jest.mock('expo-video', () => {
  const { View } = jest.requireActual('react-native');
  return {
    useVideoPlayer: jest.fn((_source: string, setup?: (player: { loop: boolean; play: () => void }) => void) => {
      const player = { loop: true, play: jest.fn() };
      setup?.(player);
      return player;
    }),
    VideoView: (props: { testID?: string }) => <View testID={props.testID} />,
  };
});
jest.mock('expo-haptics', () => ({
  impactAsync: jest.fn(async () => undefined),
  ImpactFeedbackStyle: { Medium: 'medium' },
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

function reply(over: Partial<Reply>): Reply {
  return {
    kind: 'media', text: '', dice: '', status: '', hint: '', say: '', pin: '', title: '', goal: '',
    hero: '', stats: '', round: '', aside: true, toast: '', ask: false, placeholder: '', media: '',
    url: '', open: '', choices: [],
    ...over,
  };
}

const whole = (url: string) => `http://game${url.startsWith('/') ? url : `/${url}`}`;

beforeEach(() => {
  jest.clearAllMocks();
  mockHeard.playing = false;
  mockHeard.didJustFinish = false;
});

// -- pictures ---------------------------------------------------------------------------------------

test('a picture the game keeps for a player is asked for as that player', async () => {
  await render(
    <ReplyView
      reply={reply({ media: 'photo', url: '/v1/kept/cp_1/abc.jpg', text: '3 of 3 · How It Ended' })}
      absolute={(url) => `http://game${url}`}
      token="tok-kept"
    />,
  );
  expect(screen.getByTestId('picture').props.source).toEqual({
    uri: 'http://game/v1/kept/cp_1/abc.jpg',
    headers: { Authorization: 'Bearer tok-kept' },
  });
  expect(screen.getByText('3 of 3 · How It Ended')).toBeTruthy();
});

test('a picture anyone may see, and one from the picture service, carry no sign-in', async () => {
  for (const url of ['/v1/art/the-drowned-light/opening.jpg', 'https://v3b.fal.media/files/b/x.jpg']) {
    const shown = await render(
      <ReplyView reply={reply({ media: 'photo', url })} absolute={(given) => (given.startsWith('/') ? whole(given) : given)} token="tok-kept" />,
    );
    const source = screen.getByTestId('picture').props.source as { uri: string; headers?: unknown };
    expect(source.headers).toBeUndefined();
    expect(source.uri.endsWith(url)).toBe(true);
    await shown.unmount();
  }
});

test('in a browser, which cannot say who is asking for a picture, it is fetched with the sign-in', async () => {
  const os = jest.replaceProperty(Platform, 'OS', 'web');
  const asked: { url: string; auth: string }[] = [];
  const fetched = jest.spyOn(globalThis, 'fetch').mockImplementation((async (url: string, init?: RequestInit) => {
    asked.push({ url, auth: (init?.headers as Record<string, string>).Authorization });
    return { ok: true, blob: async () => ({ size: 3 }) } as unknown as Response;
  }) as typeof fetch);
  const made = jest.fn(() => 'blob:the-picture');
  const freed = jest.fn();
  const before = { create: URL.createObjectURL, revoke: URL.revokeObjectURL };
  URL.createObjectURL = made as typeof URL.createObjectURL;
  URL.revokeObjectURL = freed as typeof URL.revokeObjectURL;
  try {
    const shown = await render(
      <ReplyView reply={reply({ media: 'photo', url: '/v1/kept/cp_1/abc.jpg' })} absolute={whole} token="tok-kept" />,
    );
    await waitFor(() => expect(screen.getByTestId('picture').props.source).toEqual({ uri: 'blob:the-picture' }));
    expect(asked).toEqual([{ url: 'http://game/v1/kept/cp_1/abc.jpg', auth: 'Bearer tok-kept' }]);
    // What was fetched is let go of when the picture leaves the screen.
    await shown.unmount();
    expect(freed).toHaveBeenCalledWith('blob:the-picture');
  } finally {
    URL.createObjectURL = before.create;
    URL.revokeObjectURL = before.revoke;
    fetched.mockRestore();
    os.restore();
  }
});

// -- clips and voice ---------------------------------------------------------------------------------

test('a clip is not fetched until it is asked for, and then plays in the story', async () => {
  await render(<ReplyView reply={reply({ media: 'video', url: 'https://v3b.fal.media/files/b/clip.mp4' })} />);
  expect(Video.useVideoPlayer).not.toHaveBeenCalled();
  expect(screen.queryByTestId('clip')).toBeNull();
  await fireEvent.press(screen.getByTestId('watch'));
  expect(screen.getByTestId('clip')).toBeTruthy();
  const made = (Video.useVideoPlayer as jest.Mock).mock;
  expect(made.calls[0][0]).toBe('https://v3b.fal.media/files/b/clip.mp4');
  const player = made.results[0].value as { loop: boolean; play: jest.Mock };
  expect(player.loop).toBe(false);
  expect(player.play).toHaveBeenCalledTimes(1);
});

test('a scene read aloud plays when asked, even with the ringer off, and can be paused', async () => {
  const shown = await render(<ReplyView reply={reply({ media: 'voice', url: 'https://v3b.fal.media/files/b/voice.mp3' })} />);
  expect(Audio.useAudioPlayer).not.toHaveBeenCalled();
  await fireEvent.press(screen.getByTestId('listen'));
  expect(Audio.useAudioPlayer).toHaveBeenCalledWith('https://v3b.fal.media/files/b/voice.mp3');
  await waitFor(() => expect(mockVoice.play).toHaveBeenCalledTimes(1));
  expect(Audio.setAudioModeAsync).toHaveBeenCalledWith({ playsInSilentMode: true });

  mockHeard.playing = true;
  await shown.rerender(<ReplyView reply={reply({ media: 'voice', url: 'https://v3b.fal.media/files/b/voice.mp3' })} />);
  expect(screen.getByLabelText('Pause')).toBeTruthy();
  await fireEvent.press(screen.getByTestId('voice'));
  expect(mockVoice.pause).toHaveBeenCalledTimes(1);

  // Once it has been heard through, it can be heard again from the start.
  mockHeard.playing = false;
  mockHeard.didJustFinish = true;
  await shown.rerender(<ReplyView reply={reply({ media: 'voice', url: 'https://v3b.fal.media/files/b/voice.mp3' })} />);
  await fireEvent.press(screen.getByLabelText('Listen again'));
  expect(mockVoice.seekTo).toHaveBeenCalledWith(0);
  expect(mockVoice.play).toHaveBeenCalledTimes(2);
});

// -- the dice ----------------------------------------------------------------------------------------

const home: Home = {
  version: '0.1.0',
  player: { new: false, stories_finished: 0, plan: 'Visitor', founder: null, linked: ['app'] },
  open: { title: 'The Drowned Light', goal: 'Relight the lamp', status: 'Chapter 1 of 3', turn: 1, form: 'short', place: '' },
  worlds: [],
  daily: null,
  news: [],
  last_seq: 1,
  words: { welcome: '', adults: '' },
};

function Ready({ children }: { children: React.ReactNode }) {
  const { state } = useSession();
  return state === 'ready' ? <>{children}</> : <Text>{state}</Text>;
}

test('a roll of the dice is felt, and a move with no roll is not', async () => {
  const climb = { key: '1', label: 'Climb to the lamp room', emoji: '🪜', url: '', data: 'c1:1:1' };
  const scene = (seq: number, over: Partial<Reply>) => ({
    id: '',
    seq,
    status: 'done',
    reply: reply({ kind: 'scene', aside: false, choices: [climb], ...over }),
  });
  const empty = (last: number) => ({ status: 200, body: { last_seq: last, turns: [] } });
  const { api } = game({
    'GET /v1/home': [{ status: 200, body: home }, { status: 200, body: home }],
    'GET /v1/feed?after=0': [{ status: 200, body: { last_seq: 1, turns: [scene(1, { text: 'The stair goes up.' })] } }],
    'POST /v1/turns': [
      { status: 200, body: scene(2, { text: 'You climb.', dice: '🎲 14 + 2 against 12: it holds.' }) },
      { status: 200, body: scene(3, { text: 'The lamp room is dark.' }) },
    ],
    'GET /v1/feed?after=1': [
      { status: 200, body: { last_seq: 2, turns: [scene(2, { text: 'You climb.', dice: '🎲 14 + 2 against 12: it holds.' })] } },
    ],
    'GET /v1/feed?after=2': [
      { status: 200, body: { last_seq: 3, turns: [scene(3, { text: 'The lamp room is dark.' })] } },
      empty(3),
    ],
    'GET /v1/feed?after=3': [empty(3), empty(3)],
  });
  await render(
    <SessionProvider api={api}>
      <Ready>
        <StoryScreen />
      </Ready>
    </SessionProvider>,
  );
  await screen.findByText('The stair goes up.');
  expect(Haptics.impactAsync).not.toHaveBeenCalled();

  await fireEvent.press(screen.getByTestId('choice-1'));
  await screen.findByText('You climb.');
  expect(Haptics.impactAsync).toHaveBeenCalledTimes(1);
  expect(Haptics.impactAsync).toHaveBeenCalledWith('medium');

  await fireEvent.press(screen.getAllByTestId('choice-1').at(-1)!);
  await screen.findByText('The lamp room is dark.');
  expect(Haptics.impactAsync).toHaveBeenCalledTimes(1);
});
