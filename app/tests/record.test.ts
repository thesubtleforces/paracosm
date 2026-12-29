/**
 * Recording a scene in the browser that shows it, into the kind of file a chat plays. The
 * browser's recorder is stood in for here. The real one is run by the browser test, whose
 * recording the game then reads.
 */
import { CLIP_BITS, MOST_SECONDS, PICTURE_ONLY, record, type RecordScope, STOP_PATIENCE, WITH_SOUND } from '@/lib/record';

type Made = { stream: FakeStream; how: { mimeType: string; videoBitsPerSecond: number }; recorder: FakeRecorder };

class FakeStream {
  constructor(public tracks: unknown[]) {}
}

class FakeRecorder {
  state = 'inactive';
  every: number | undefined;
  ondataavailable: ((event: { data?: { size: number } | null }) => void) | null = null;
  onstop: (() => void) | null = null;
  onerror: (() => void) | null = null;
  /** What happens when it is told to stop: it says so (the usual), says nothing, or fails. */
  stops: 'says so' | 'says nothing' | 'throws' = 'says so';
  start(every?: number) {
    this.state = 'recording';
    this.every = every;
  }
  hands(size: number) {
    this.ondataavailable?.({ data: { size } });
  }
  stop() {
    if (this.stops === 'throws') throw new Error('the recorder is gone');
    this.state = 'inactive';
    if (this.stops === 'says so') this.onstop?.();
  }
}

/** A browser that can record the given kinds, and remembers what it was asked to record. */
function browser(kinds: readonly string[]) {
  const made: Made[] = [];
  const blobs: { parts: unknown[]; type: string }[] = [];
  const Recorder = function (this: unknown, stream: FakeStream, how: Made['how']) {
    const recorder = new FakeRecorder();
    made.push({ stream, how, recorder });
    return recorder;
  } as unknown as NonNullable<RecordScope['MediaRecorder']>;
  Recorder.isTypeSupported = (kind: string) => kinds.includes(kind);
  const scope: RecordScope = {
    MediaRecorder: Recorder,
    MediaStream: FakeStream,
    Blob: function (this: unknown, parts: unknown[], how: { type: string }) {
      const blob = { parts, type: how.type };
      blobs.push(blob);
      return blob;
    } as unknown as NonNullable<RecordScope['Blob']>,
  };
  return { scope, made, blobs };
}

const PICTURE = [{ kind: 'video' }];
const SOUND = [{ kind: 'audio' }];

beforeEach(() => jest.useFakeTimers());
afterEach(() => jest.useRealTimers());

test('picture and sound are recorded into the best kind of file the browser can make', () => {
  const all = browser([...WITH_SOUND, ...PICTURE_ONLY]);
  expect(record(PICTURE, SOUND, all.scope)).not.toBeNull();
  const [{ stream, how, recorder }] = all.made;
  expect(how).toEqual({ mimeType: 'video/mp4;codecs=avc1.42E01E,mp4a.40.2', videoBitsPerSecond: CLIP_BITS });
  expect(stream.tracks).toEqual([...PICTURE, ...SOUND]);
  expect(recorder.state).toBe('recording');
  expect(recorder.every).toBe(1000); // it hands its pieces over as it goes
  // A browser without the first kind of sound records the next it can.
  const some = browser(['video/mp4;codecs=avc1,opus', 'video/mp4;codecs=avc1']);
  record(PICTURE, SOUND, some.scope);
  expect(some.made[0].how.mimeType).toBe('video/mp4;codecs=avc1,opus');
});

test('sound the browser cannot put in such a file is left out, and the picture recorded alone', () => {
  const mute = browser(['video/mp4;codecs=avc1']);
  expect(record(PICTURE, SOUND, mute.scope)).not.toBeNull();
  expect(mute.made[0].how.mimeType).toBe('video/mp4;codecs=avc1');
  expect(mute.made[0].stream.tracks).toEqual(PICTURE);
  // A scene with no sound is recorded as a picture, whatever the browser could do with sound.
  const all = browser([...WITH_SOUND, ...PICTURE_ONLY]);
  record(PICTURE, [], all.scope);
  expect(all.made[0].how.mimeType).toBe('video/mp4;codecs=avc1.42E01E');
  expect(all.made[0].stream.tracks).toEqual(PICTURE);
});

test('a browser that cannot record a file a chat plays records nothing', () => {
  // It can record, but only kinds no phone's chat app plays.
  const other = browser(['video/webm;codecs=vp9,opus', 'video/mp4;codecs=vp9,opus']);
  expect(record(PICTURE, SOUND, other.scope)).toBeNull();
  expect(other.made).toEqual([]);
  // No picture, no recorder, no way to make a stream or a file, or a recorder that fails as it is made.
  const all = browser([...WITH_SOUND, ...PICTURE_ONLY]);
  expect(record([], SOUND, all.scope)).toBeNull();
  expect(record(PICTURE, SOUND, {})).toBeNull();
  expect(record(PICTURE, SOUND, { ...all.scope, MediaStream: undefined })).toBeNull();
  expect(record(PICTURE, SOUND, { ...all.scope, Blob: undefined })).toBeNull();
  const broken = function () {
    throw new Error('not allowed');
  } as unknown as NonNullable<RecordScope['MediaRecorder']>;
  broken.isTypeSupported = () => true;
  expect(record(PICTURE, SOUND, { ...all.scope, MediaRecorder: broken })).toBeNull();
  expect(all.made).toEqual([]);
});

test('stopped, the pieces it handed over are one clip, said to be a video', async () => {
  const all = browser([...WITH_SOUND, ...PICTURE_ONLY]);
  const take = record(PICTURE, SOUND, all.scope)!;
  const { recorder } = all.made[0];
  recorder.hands(4000);
  recorder.hands(0); // an empty piece is no piece
  recorder.ondataavailable?.({ data: null });
  recorder.hands(2500);
  const clip = await take.stop();
  expect(recorder.state).toBe('inactive');
  expect(clip).toEqual({ parts: [{ size: 4000 }, { size: 2500 }], type: 'video/mp4' });
  // Asked again, it is the same clip, and the recorder is not told to stop twice.
  const stop = jest.spyOn(recorder, 'stop');
  expect(await take.stop()).toBe(clip);
  expect(stop).not.toHaveBeenCalled();
});

test('a recording with nothing in it is no clip, and nor is one whose recorder failed', async () => {
  const empty = browser([...PICTURE_ONLY]);
  const nothing = record(PICTURE, [], empty.scope)!;
  expect(await nothing.stop()).toBeNull();
  const failing = browser([...PICTURE_ONLY]);
  const failed = record(PICTURE, [], failing.scope)!;
  failing.made[0].recorder.hands(900);
  failing.made[0].recorder.onerror?.();
  expect(await failed.stop()).toBeNull();
  // A recorder that cannot even be told to stop.
  const gone = browser([...PICTURE_ONLY]);
  const lost = record(PICTURE, [], gone.scope)!;
  gone.made[0].recorder.hands(900);
  gone.made[0].recorder.stops = 'throws';
  expect(await lost.stop()).toBeNull();
});

test('a recorder that never says it has stopped is not waited for: what there is, is the clip', async () => {
  const slow = browser([...PICTURE_ONLY]);
  const take = record(PICTURE, [], slow.scope)!;
  slow.made[0].recorder.hands(700);
  slow.made[0].recorder.stops = 'says nothing';
  let clip: unknown = 'not yet';
  void take.stop().then((found) => {
    clip = found;
  });
  await jest.advanceTimersByTimeAsync(STOP_PATIENCE - 1);
  expect(clip).toBe('not yet');
  await jest.advanceTimersByTimeAsync(2);
  expect(clip).toEqual({ parts: [{ size: 700 }], type: 'video/mp4' });
});

test('a recording nobody stops is stopped by itself after a minute', async () => {
  const left = browser([...PICTURE_ONLY]);
  record(PICTURE, [], left.scope);
  const { recorder } = left.made[0];
  await jest.advanceTimersByTimeAsync(MOST_SECONDS * 1000 - 1);
  expect(recorder.state).toBe('recording');
  await jest.advanceTimersByTimeAsync(2);
  expect(recorder.state).toBe('inactive');
  // One that was stopped in time is not stopped a second time when the minute is up.
  const stopped = browser([...PICTURE_ONLY]);
  const take = record(PICTURE, [], stopped.scope)!;
  await take.stop();
  const again = jest.spyOn(stopped.made[0].recorder, 'stop');
  await jest.advanceTimersByTimeAsync(MOST_SECONDS * 1000 + 5);
  expect(again).not.toHaveBeenCalled();
});

test('the browser’s own scope is used when none is named', () => {
  const all = browser([...PICTURE_ONLY]);
  const page = globalThis as unknown as RecordScope;
  const before = { MediaRecorder: page.MediaRecorder, MediaStream: page.MediaStream };
  Object.assign(page, { MediaRecorder: all.scope.MediaRecorder, MediaStream: all.scope.MediaStream });
  try {
    expect(record(PICTURE, [])).not.toBeNull();
    expect(all.made).toHaveLength(1);
  } finally {
    Object.assign(page, before);
  }
});

test('once it is stopped nothing of it is left waiting', async () => {
  const all = browser([...PICTURE_ONLY]);
  const take = record(PICTURE, [], all.scope)!;
  all.made[0].recorder.hands(900);
  await take.stop();
  jest.advanceTimersByTime(STOP_PATIENCE);
  expect(jest.getTimerCount()).toBe(0);
});

