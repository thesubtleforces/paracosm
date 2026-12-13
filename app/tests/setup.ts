/**
 * What every screen test starts with. The phone's own players and its notification code
 * do not exist under the test runner, so each is stood in for here. A test that is about
 * one of them brings its own stand-in, which takes the place of these.
 */

jest.mock('expo-audio', () => ({
  useAudioPlayer: jest.fn(() => ({ play: jest.fn(), pause: jest.fn(), seekTo: jest.fn(async () => undefined) })),
  useAudioPlayerStatus: jest.fn(() => ({ playing: false, didJustFinish: false })),
  setAudioModeAsync: jest.fn(async () => undefined),
}));

jest.mock('expo-video', () => ({
  useVideoPlayer: jest.fn(() => ({ loop: false, play: jest.fn() })),
  VideoView: () => null,
}));

// As in a browser: there is no phone to tell, nobody is asked, nothing is sent.
jest.mock('@/lib/push', () => ({
  canNotify: false,
  pushPermission: jest.fn(async () => 'denied'),
  askToNotify: jest.fn(async () => ''),
  pushAddress: jest.fn(async () => ''),
  whenNotified: jest.fn(() => () => undefined),
}));
