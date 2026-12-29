/**
 * A clip of a scene, recorded by the browser that shows it.
 *
 * The video vendor keeps no recording of a directed scene: its picture goes from the
 * model's maker straight to this page. So the only place a clip of an act can be made is
 * here. The browser records the scene's picture, and its sound where it has any, into the
 * kind of file a chat app plays, and the page hands the file to the game.
 *
 * A browser that cannot record that kind of file records nothing, and nobody is told: a
 * clip is a keepsake, and a scene is whole without one.
 */

/**
 * The kinds of file a chat app plays, best first. The picture is H.264 in each. The
 * sound is AAC where the browser can record it, and where it cannot, the kind it can.
 */
export const WITH_SOUND = [
  'video/mp4;codecs=avc1.42E01E,mp4a.40.2',
  'video/mp4;codecs=avc1,mp4a.40.2',
  'video/mp4;codecs=avc1,opus',
] as const;
export const PICTURE_ONLY = ['video/mp4;codecs=avc1.42E01E', 'video/mp4;codecs=avc1'] as const;

/** A second of picture, in bits: an act of twenty seconds is about three megabytes. */
export const CLIP_BITS = 1_200_000;
/** A recording nobody stopped is stopped here, in seconds. */
export const MOST_SECONDS = 60;
/** How long a recorder is given to hand over its last piece once it is told to stop. */
export const STOP_PATIENCE = 3000;

type Piece = { size: number };
type Recorder = {
  state: string;
  start: (every?: number) => void;
  stop: () => void;
  ondataavailable: ((event: { data?: Piece | null }) => void) | null;
  onstop: (() => void) | null;
  onerror: (() => void) | null;
};
export type RecordScope = {
  MediaRecorder?: (new (stream: unknown, how: { mimeType: string; videoBitsPerSecond: number }) => Recorder) & {
    isTypeSupported?: (kind: string) => boolean;
  };
  MediaStream?: new (tracks: unknown[]) => unknown;
  Blob?: new (parts: never[], how: { type: string }) => unknown;
};

export type Take = {
  /** Stop recording: the clip, or nothing when none was recorded. */
  stop: () => Promise<Blob | null>;
};

/**
 * Begin recording these tracks. Nothing comes back where the browser cannot record a
 * clip a chat plays, or there is no picture to record. With sound the browser cannot put
 * in such a file, the picture is recorded alone.
 */
export function record(
  picture: unknown[],
  sound: unknown[],
  scope: RecordScope = globalThis as RecordScope,
): Take | null {
  try {
    const Maker = scope.MediaRecorder;
    const can = (kind: string) => Maker?.isTypeSupported?.(kind) === true;
    if (!Maker || !scope.MediaStream || !scope.Blob || !picture.length) return null;
    const voiced = sound.length ? WITH_SOUND.find(can) : undefined;
    const kind = voiced ?? PICTURE_ONLY.find(can);
    if (!kind) return null;
    const stream = new scope.MediaStream(voiced ? [...picture, ...sound] : picture);
    const recorder = new Maker(stream, { mimeType: kind, videoBitsPerSecond: CLIP_BITS });
    const pieces: Piece[] = [];
    let over: (clip: Blob | null) => void = () => undefined;
    const ended = new Promise<Blob | null>((resolve) => {
      over = resolve;
    });
    const whole = () => (pieces.length ? (new scope.Blob!(pieces as never[], { type: 'video/mp4' }) as Blob) : null);
    recorder.ondataavailable = (event) => {
      if (event.data && event.data.size > 0) pieces.push(event.data);
    };
    recorder.onstop = () => over(whole());
    recorder.onerror = () => over(null);
    recorder.start(1000);
    const stop = () => {
      clearTimeout(limit);
      try {
        if (recorder.state === 'inactive') over(whole());
        else recorder.stop();
      } catch {
        over(null);
      }
      // A recorder that never says it has stopped is not waited for: what there is, is the clip.
      setTimeout(() => over(whole()), STOP_PATIENCE);
      return ended;
    };
    const limit = setTimeout(() => void stop(), MOST_SECONDS * 1000);
    return { stop };
  } catch {
    return null;
  }
}
