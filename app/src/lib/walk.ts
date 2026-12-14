/**
 * A scene to step into: the parts of its page that are plain arithmetic and words.
 *
 * The engine builds a scene in layers (who stands where, how the frame holds them, how
 * they stand, how they walk, and a clause for each thing that can be made to happen) and
 * hands them to the page. The page puts them together again each time the player moves,
 * exactly as the engine does (engine/src/paracosm/media/walk_scene.py), so that the words
 * the model reads always match what it is being asked to show.
 */

export type Act = { label: string; clause: string };

export type SceneWords = {
  base: string;
  camera: { still: string; moving: string };
  idle: string;
  travel: string;
  acts: Act[];
};

/** What a pass is traded for: the page's own token, and what it needs to show the scene. */
export type Opened = { token: string; title: string; seconds: number; model: string; scene: SceneWords };

export type Entered =
  | { status: 'go'; jwt: string; session: string; model: string; seconds: number; left: number }
  | { status: 'wait'; ahead: number; again_in: number };

export type Beat = { status: 'live' | 'over' | 'ready'; left: number };

/** The vendor's model stops reading at about 2,000 characters. */
export const MAX_PROMPT = 1900;

/** The pass in a page's address, after the `#`. Anything that is not one is no pass. */
export function passFrom(hash: string): string {
  const found = hash.startsWith('#') ? hash.slice(1) : hash;
  return /^[A-Za-z0-9_-]{16,80}$/.test(found) ? found : '';
}

/**
 * Whether what a video element holds is the scene's picture. When a picture's connection
 * fails, a browser shows a black frame two pixels square in its place and reports that it
 * is "playing". Seen on a real run: the page took that for the scene having begun.
 */
export const SMALLEST_PICTURE = 64;

export function isPicture(video: { videoWidth?: number; videoHeight?: number } | null | undefined): boolean {
  return (video?.videoWidth ?? 0) >= SMALLEST_PICTURE && (video?.videoHeight ?? 0) >= SMALLEST_PICTURE;
}

/**
 * Whether the vendor's word that it has begun is the scene having begun. Where there is a
 * picture to look at (a browser), it is not: on a connection that cannot carry the picture
 * the vendor's word may still arrive, and only the picture itself is believed. Where the
 * picture is stood in for, the word is all there is.
 */
export function wordCounts(platform: string, video: Parameters<typeof isPicture>[0]): boolean {
  return platform !== 'web' || isPicture(video);
}

/**
 * Hand a video element its stream, once. Handing it the same stream again makes a browser
 * load it afresh, which shows as the picture catching every time the page redraws: and
 * the page redraws each second, to count the time down.
 */
export function showIn(video: { srcObject: unknown } | null | undefined, stream: unknown): void {
  if (video && stream && video.srcObject !== stream) video.srcObject = stream;
}

/** The one string the model reads, for a moment of play. */
export function compose(scene: SceneWords, moving: boolean, held: number[] = []): string {
  const parts = [scene.base, moving ? scene.camera.moving : scene.camera.still, moving ? scene.travel : scene.idle];
  for (const index of held) {
    const act = scene.acts[index];
    if (act) parts.push(act.clause);
  }
  return parts.join(' ').slice(0, MAX_PROMPT);
}

/** Seconds as a clock reads them: 85 is "1:25". */
export function clock(seconds: number): string {
  const whole = Math.max(0, Math.floor(seconds));
  return `${Math.floor(whole / 60)}:${String(whole % 60).padStart(2, '0')}`;
}
